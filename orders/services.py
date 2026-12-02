from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from accounts.models import StudentBlock, User
from catalog.models import Listing

from django.db.models import Avg, Count
from .models import Order, OrderItem, Review


def _lock_order(order_id):
    try:
        return Order.objects.select_for_update().get(pk=order_id)
    except Order.DoesNotExist:
        raise ValidationError('Order does not exist.')


def _is_participant(order, user):
    return user.pk in (order.buyer_id, order.seller_id)


def _cancel(order, cancelled_by, reason):
    """Cancels the order, releases its items and frees the listings."""
    now = timezone.now()
    order.status = Order.Status.CANCELLED
    order.cancelled_at = now
    order.cancelled_by = cancelled_by
    order.cancellation_reason = (reason or '')[:500]
    order.save(update_fields=[
        'status', 'cancelled_at', 'cancelled_by', 'cancellation_reason',
    ])

    active_items = order.items.filter(is_active=True)
    listing_ids = list(active_items.values_list('listing_id', flat=True))
    active_items.update(is_active=False)
    Listing.objects.filter(
        pk__in=listing_ids, status=Listing.Status.RESERVED,
    ).update(status=Listing.Status.AVAILABLE, updated_at=now)


@transaction.atomic
def place_order(buyer, listing_ids):
    """
    Creates a PENDING order with one or more listings of a single seller
    and reserves them. Returns the new Order.
    """
    ids = sorted(set(listing_ids))
    if not ids:
        raise ValidationError('An order must contain at least one listing.')
    if not (buyer.is_active and buyer.is_email_verified):
        raise ValidationError(
            'Only active students with a verified e-mail address '
            'can place orders.'
        )

    # Locked in a stable order (by id) to avoid deadlocks. A second buyer
    # of the same listing waits here and then sees it as RESERVED.
    listings = list(
        Listing.objects.select_for_update().filter(pk__in=ids).order_by('pk')
    )
    if len(listings) != len(ids):
        raise ValidationError('One or more listings do not exist.')

    if len({listing.seller_id for listing in listings}) != 1:
        raise ValidationError(
            'An order can only contain listings from a single seller.'
        )

    seller = User.objects.get(pk=listings[0].seller_id)
    if seller.pk == buyer.pk:
        raise ValidationError('You cannot buy your own listing.')
    if not seller.is_active:
        raise ValidationError('The seller account is not active.')
    if StudentBlock.exists_between(buyer, seller):
        raise ValidationError('Orders are not possible between these students.')

    for listing in listings:
        if listing.status != Listing.Status.AVAILABLE:
            raise ValidationError(
                f'"{listing.book.title}" is no longer available.'
            )

    order = Order.objects.create(buyer=buyer, seller=seller)
    for listing in listings:
        OrderItem.objects.create(
            order=order,
            listing=listing,
            price_at_purchase=listing.price,  # price snapshot
        )
        listing.status = Listing.Status.RESERVED
        listing.save(update_fields=['status', 'updated_at'])
    return order


@transaction.atomic
def confirm_order(order_id, actor):
    """Seller only: PENDING -> CONFIRMED."""
    order = _lock_order(order_id)
    if actor.pk != order.seller_id:
        raise ValidationError('Only the seller can confirm an order.')
    if order.status != Order.Status.PENDING:
        raise ValidationError('Only a pending order can be confirmed.')
    if order.expires_at <= timezone.now():
        raise ValidationError(
            'The order has expired and can no longer be confirmed.'
        )
    if not order.items.filter(is_active=True).exists():
        raise ValidationError('An empty order cannot be confirmed.')

    order.status = Order.Status.CONFIRMED
    order.confirmed_at = timezone.now()
    order.save(update_fields=['status', 'confirmed_at'])
    return order


@transaction.atomic
def complete_order(order_id, actor):
    """
    Buyer or seller: CONFIRMED -> COMPLETED, after the book was handed over.
    Either side may close it, so an order never gets stuck.
    """
    order = _lock_order(order_id)
    if not _is_participant(order, actor):
        raise ValidationError(
            'Only the buyer or the seller can complete an order.'
        )
    if order.status != Order.Status.CONFIRMED:
        raise ValidationError('Only a confirmed order can be completed.')

    now = timezone.now()
    order.status = Order.Status.COMPLETED
    order.completed_at = now
    order.save(update_fields=['status', 'completed_at'])

    Listing.objects.filter(
        order_items__order=order,
        order_items__is_active=True,
        status=Listing.Status.RESERVED,
    ).update(status=Listing.Status.SOLD, updated_at=now)
    return order


@transaction.atomic
def cancel_order(order_id, actor, reason=''):
    """Buyer or seller: PENDING/CONFIRMED -> CANCELLED."""
    order = _lock_order(order_id)
    if not _is_participant(order, actor):
        raise ValidationError(
            'Only the buyer or the seller can cancel an order.'
        )
    if order.status not in (Order.Status.PENDING, Order.Status.CONFIRMED):
        raise ValidationError('This order can no longer be cancelled.')

    _cancel(order, actor, reason)
    return order


def expire_pending_orders():
    """
    Cancels every PENDING order whose confirmation deadline has passed
    and releases its listings. Returns the number of cancelled orders.
    """
    now = timezone.now()
    expired_ids = list(
        Order.objects.filter(
            status=Order.Status.PENDING, expires_at__lte=now,
        ).values_list('pk', flat=True)
    )
    count = 0
    for order_id in expired_ids:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order_id)
            if order.status == Order.Status.PENDING and order.expires_at <= now:
                _cancel(order, None,
                        'Expired: the seller did not confirm in time.')
                count += 1
    return count

@transaction.atomic
def create_review(order_id, actor, rating, comment=''):
    """The buyer reviews the seller of a completed order (once)."""
    order = _lock_order(order_id)
    if actor.pk != order.buyer_id:
        raise ValidationError('Only the buyer can review this order.')
    if order.status != Order.Status.COMPLETED:
        raise ValidationError('Only completed purchases can be reviewed.')
    if Review.objects.filter(order=order).exists():
        raise ValidationError('This order has already been reviewed.')

    review = Review(order=order, rating=rating, comment=comment)
    review.full_clean()
    review.save()
    return review


def get_seller_rating(seller):
    """Returns {'review_count': int, 'average_rating': float or None}."""
    data = Review.objects.filter(order__seller=seller).aggregate(
        review_count=Count('pk'), average_rating=Avg('rating'),
    )
    if data['average_rating'] is not None:
        data['average_rating'] = round(data['average_rating'], 2)
    return data