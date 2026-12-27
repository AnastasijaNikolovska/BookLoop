from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Avg, Count
from django.utils import timezone

from accounts.models import StudentBlock, User
from catalog.models import Listing
from notifications import events

from .models import Order, OrderItem, Review


def _lock_order(order_id):
    try:
        return Order.objects.select_for_update().get(pk=order_id)
    except Order.DoesNotExist:
        raise ValidationError('Order does not exist.')


def _is_participant(order, user):
    return user.pk in (order.buyer_id, order.seller_id)


def _get_active_order_listings(order):
    """
    Locks all listings belonging to active order items.
    Ensures every active item still references a RESERVED listing.
    """
    listing_ids = list(
        order.items.filter(is_active=True)
        .order_by('listing_id')
        .values_list('listing_id', flat=True)
    )

    if not listing_ids:
        raise ValidationError('The order has no active items.')

    listings = list(
        Listing.objects.select_for_update()
        .filter(pk__in=listing_ids)
        .order_by('pk')
    )

    if len(listings) != len(listing_ids):
        raise ValidationError('One or more order listings no longer exist.')

    for listing in listings:
        if listing.status != Listing.Status.RESERVED:
            raise ValidationError(
                f'"{listing.book.title}" is no longer reserved for this order.'
            )

    return listings


def _cancel(order, cancelled_by, reason):
    """Cancels the order, releases its items and frees reserved listings."""
    now = timezone.now()

    listing_ids = list(
        order.items.filter(is_active=True)
        .values_list('listing_id', flat=True)
    )

    # Lock listings before changing their status.
    listings = list(
        Listing.objects.select_for_update()
        .filter(pk__in=listing_ids)
        .order_by('pk')
    )

    order.status = Order.Status.CANCELLED
    order.cancelled_at = now
    order.cancelled_by = cancelled_by
    order.cancellation_reason = (reason or '')[:500]

    order.save(update_fields=[
        'status',
        'cancelled_at',
        'cancelled_by',
        'cancellation_reason',
    ])

    order.items.filter(is_active=True).update(is_active=False)

    for listing in listings:
        if listing.status == Listing.Status.RESERVED:
            listing.status = Listing.Status.AVAILABLE
            listing.save(update_fields=['status', 'updated_at'])

    events.order_cancelled(order, listings)


@transaction.atomic
def place_order(buyer, listing_ids):
    """
    Creates a PENDING order containing one or more listings
    from a single seller and reserves those listings.
    """
    ids = sorted(set(listing_ids))

    if not ids:
        raise ValidationError('An order must contain at least one listing.')

    if not (buyer.is_active and buyer.is_email_verified):
        raise ValidationError(
            'Only active students with a verified e-mail address '
            'can place orders.'
        )

    listings = list(
        Listing.objects.select_for_update()
        .filter(pk__in=ids)
        .order_by('pk')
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
        raise ValidationError(
            'Orders are not possible between these students.'
        )

    for listing in listings:
        if listing.status != Listing.Status.AVAILABLE:
            raise ValidationError(
                f'"{listing.book.title}" is no longer available.'
            )
        if not listing.can_buy:
            raise ValidationError(
                f'"{listing.book.title}" can only be exchanged for another book.'
            )

    order = Order.objects.create(
        buyer=buyer,
        seller=seller,
    )

    for listing in listings:
        OrderItem.objects.create(
            order=order,
            listing=listing,
            price_at_purchase=listing.price,
        )

        listing.status = Listing.Status.RESERVED
        listing.save(update_fields=['status', 'updated_at'])

    events.order_placed(order)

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

    _get_active_order_listings(order)

    order.status = Order.Status.CONFIRMED
    order.confirmed_at = timezone.now()

    order.save(update_fields=['status', 'confirmed_at'])

    events.order_confirmed(order)

    return order


@transaction.atomic
def complete_order(order_id, actor):
    """
    Buyer or seller: CONFIRMED -> COMPLETED.
    All active listings must still be RESERVED.
    """
    order = _lock_order(order_id)

    if not _is_participant(order, actor):
        raise ValidationError(
            'Only the buyer or the seller can complete an order.'
        )

    if order.status != Order.Status.CONFIRMED:
        raise ValidationError('Only a confirmed order can be completed.')

    listings = _get_active_order_listings(order)

    now = timezone.now()

    for listing in listings:
        listing.status = Listing.Status.SOLD
        listing.save(update_fields=['status', 'updated_at'])

    order.status = Order.Status.COMPLETED
    order.completed_at = now

    order.save(update_fields=['status', 'completed_at'])

    events.order_completed(order, actor, listings)

    return order


@transaction.atomic
def cancel_order(order_id, actor, reason=''):
    """Buyer or seller: PENDING/CONFIRMED -> CANCELLED."""
    order = _lock_order(order_id)

    if not _is_participant(order, actor):
        raise ValidationError(
            'Only the buyer or the seller can cancel an order.'
        )

    if order.status not in (
        Order.Status.PENDING,
        Order.Status.CONFIRMED,
    ):
        raise ValidationError('This order can no longer be cancelled.')

    _cancel(order, actor, reason)

    return order


def expire_pending_orders():
    """
    Cancels every expired PENDING order and releases its listings.
    Returns the number of cancelled orders.
    """
    now = timezone.now()

    expired_ids = list(
        Order.objects.filter(
            status=Order.Status.PENDING,
            expires_at__lte=now,
        ).values_list('pk', flat=True)
    )

    count = 0

    for order_id in expired_ids:
        with transaction.atomic():
            try:
                order = Order.objects.select_for_update().get(pk=order_id)
            except Order.DoesNotExist:
                continue

            if (
                order.status == Order.Status.PENDING
                and order.expires_at <= timezone.now()
            ):
                _cancel(
                    order,
                    None,
                    'Expired: the seller did not confirm in time.',
                )
                count += 1

    return count


@transaction.atomic
def create_review(order_id, actor, rating, comment=''):
    """The buyer reviews the seller of a completed order once."""
    order = _lock_order(order_id)

    if actor.pk != order.buyer_id:
        raise ValidationError('Only the buyer can review this order.')

    if order.status != Order.Status.COMPLETED:
        raise ValidationError(
            'Only completed purchases can be reviewed.'
        )

    if Review.objects.filter(order=order).exists():
        raise ValidationError('This order has already been reviewed.')

    review = Review(
        order=order,
        rating=rating,
        comment=comment,
    )

    review.full_clean()
    review.save()

    events.review_left(review)

    return review


def get_seller_rating(seller):
    """Returns review count and average seller rating."""
    data = Review.objects.filter(order__seller=seller).aggregate(
        review_count=Count('pk'),
        average_rating=Avg('rating'),
    )

    if data['average_rating'] is not None:
        data['average_rating'] = round(data['average_rating'], 2)

    return data