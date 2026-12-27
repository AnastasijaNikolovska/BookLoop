from django.conf import settings
from django.db import models
from django.db.models import F, Q

from orders.models import default_order_expiry


class Exchange(models.Model):
    """
    The proposer offers one of their books for a book of the receiver.

    Status flow:
        PENDING  -> ACCEPTED | DECLINED | CANCELLED
        ACCEPTED -> COMPLETED | CANCELLED
    Status changes go through exchanges/services.py.
    """

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Waiting for an answer'
        ACCEPTED = 'ACCEPTED', 'Accepted'
        COMPLETED = 'COMPLETED', 'Completed'
        DECLINED = 'DECLINED', 'Declined'
        CANCELLED = 'CANCELLED', 'Cancelled'

    # Both books are reserved while the exchange is open.
    OPEN = (Status.PENDING, Status.ACCEPTED)

    proposer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='swaps_proposed',
    )
    receiver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='swaps_received',
    )
    offered = models.ForeignKey(
        'catalog.Listing', on_delete=models.PROTECT, related_name='swaps_offered',
    )
    wanted = models.ForeignKey(
        'catalog.Listing', on_delete=models.PROTECT, related_name='swaps_wanted',
    )
    # Above zero: the proposer adds money. Below zero: the receiver does.
    cash = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    message = models.TextField(max_length=500, blank=True)

    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=default_order_expiry)
    accepted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # NULL in a closed exchange means that the time ran out.
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        null=True, blank=True, related_name='+',
    )
    reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=~Q(proposer=F('receiver')),
                name='chk_exchange_two_students',
            ),
            models.CheckConstraint(
                condition=~Q(offered=F('wanted')),
                name='chk_exchange_two_books',
            ),
            # A book can be in at most one open exchange.
            models.UniqueConstraint(
                fields=['offered'],
                condition=Q(status__in=['PENDING', 'ACCEPTED']),
                name='uq_exchange_open_offered',
            ),
            models.UniqueConstraint(
                fields=['wanted'],
                condition=Q(status__in=['PENDING', 'ACCEPTED']),
                name='uq_exchange_open_wanted',
            ),
        ]
        indexes = [
            models.Index(fields=['expires_at'],
                         condition=Q(status='PENDING'),
                         name='idx_exchange_pending_expiry'),
        ]

    def __str__(self):
        return f'Exchange #{self.pk} ({self.get_status_display()})'

    @property
    def listings(self):
        return [self.offered, self.wanted]