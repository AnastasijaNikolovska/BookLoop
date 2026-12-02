from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models import F, Q, Sum
from django.utils import timezone
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator


def default_order_expiry():
    """The seller has 48 hours to confirm a pending order."""
    return timezone.now() + timedelta(hours=48)


class Order(models.Model):
    """
    One buyer, one seller, one or more listings of that seller.

    Status flow:
        PENDING   -> CONFIRMED | CANCELLED
        CONFIRMED -> COMPLETED | CANCELLED
    Status changes go through orders/services.py.
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        CONFIRMED = 'CONFIRMED', 'Confirmed'
        COMPLETED = 'COMPLETED', 'Completed'
        CANCELLED = 'CANCELLED', 'Cancelled'

    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='purchases',
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='sales',
    )
    order_date = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING,
    )
    expires_at = models.DateTimeField(default=default_order_expiry)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    # NULL means "cancelled by the system" (expiry).
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='cancelled_orders',
    )
    cancellation_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ['-order_date']
        constraints = [
            models.CheckConstraint(
                condition=~Q(buyer=F('seller')),
                name='chk_order_buyer_not_seller',
            ),
            models.CheckConstraint(
                condition=Q(expires_at__gt=F('order_date')),
                name='chk_order_expiry_after_date',
            ),
            # The status and the audit timestamps must always agree.
            models.CheckConstraint(
                condition=(
                    Q(status='PENDING', confirmed_at__isnull=True,
                      completed_at__isnull=True, cancelled_at__isnull=True)
                    | Q(status='CONFIRMED', confirmed_at__isnull=False,
                        completed_at__isnull=True, cancelled_at__isnull=True)
                    | Q(status='COMPLETED', confirmed_at__isnull=False,
                        completed_at__isnull=False, cancelled_at__isnull=True)
                    | Q(status='CANCELLED', completed_at__isnull=True,
                        cancelled_at__isnull=False)
                ),
                name='chk_order_state_timestamps',
            ),
            models.CheckConstraint(
                condition=(
                    Q(cancelled_by__isnull=True)
                    | Q(status='CANCELLED',
                        cancelled_by=F('buyer'))
                    | Q(status='CANCELLED',
                        cancelled_by=F('seller'))
                ),
                name='chk_order_cancelled_by_participant',
            ),
        ]
        indexes = [
            models.Index(fields=['buyer', '-order_date'],
                         name='idx_order_buyer_date'),
            models.Index(fields=['seller', '-order_date'],
                         name='idx_order_seller_date'),
            models.Index(fields=['expires_at'],
                         condition=Q(status='PENDING'),
                         name='idx_order_pending_expiry'),
        ]

    def __str__(self):
        return f'Order #{self.pk} ({self.get_status_display()})'

    @property
    def total_amount(self):
        """Calculated from the items instead of being stored redundantly."""
        return self.items.aggregate(
            total=Sum('price_at_purchase'))['total'] or 0


class OrderItem(models.Model):
    """
    Links an order with a purchased listing and stores the price at the
    moment of purchase. Rows are historical records and are never deleted.
    When an order is cancelled its items are released (is_active = False),
    which frees the listing for a new order.
    """
    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name='items',
    )
    listing = models.ForeignKey(
        'catalog.Listing', on_delete=models.PROTECT,
        related_name='order_items',
    )
    price_at_purchase = models.DecimalField(max_digits=10, decimal_places=2)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['order', 'listing'], name='uq_order_item_listing',
            ),
            # A listing can have at most ONE active item at any time.
            models.UniqueConstraint(
                fields=['listing'],
                condition=Q(is_active=True),
                name='uq_order_item_active_listing',
            ),
            models.CheckConstraint(
                condition=Q(price_at_purchase__gte=0),
                name='chk_order_item_price_positive',
            ),
        ]

    def __str__(self):
        return f'{self.listing} in order #{self.order_id}'

class Review(models.Model):
    """
    One review per completed order. The reviewer is always the buyer and
    the reviewed student is always the seller of that order, so neither is
    stored again here. This prevents inconsistent reviews and rating
    inflation by multi-item orders.
    """
    order = models.OneToOneField(
        Order, on_delete=models.PROTECT, related_name='review',
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(rating__gte=1, rating__lte=5),
                name='chk_review_rating_range',
            ),
        ]

    def __str__(self):
        return f'{self.rating}/5 for order #{self.order_id}'

    @property
    def reviewer(self):
        return self.order.buyer

    @property
    def seller(self):
        return self.order.seller

    def clean(self):
        super().clean()
        if self.order_id and self.order.status != Order.Status.COMPLETED:
            raise ValidationError('Only completed purchases can be reviewed.')