from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Conversation(models.Model):
    """
    One conversation per buyer and listing.
    The seller is always the owner of the listing (listing.seller).
    """
    listing = models.ForeignKey(
        'catalog.Listing', on_delete=models.PROTECT,
        related_name='conversations',
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='buying_conversations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-last_message_at']
        constraints = [
            models.UniqueConstraint(
                fields=['listing', 'buyer'], name='uq_conversation_listing_buyer',
            ),
        ]
        indexes = [
            models.Index(fields=['buyer', '-last_message_at'],
                         name='idx_conv_buyer_recent'),
        ]

    def __str__(self):
        return f'{self.buyer} about "{self.listing.book.title}"'

    @property
    def seller(self):
        return self.listing.seller

    def has_participant(self, user):
        return user.pk in (self.buyer_id, self.listing.seller_id)

    def clean(self):
        super().clean()
        if self.listing_id and self.buyer_id == self.listing.seller_id:
            raise ValidationError('You cannot message yourself.')


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.PROTECT, related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='sent_messages',
    )
    text = models.TextField()
    sent_at = models.DateTimeField(auto_now_add=True)
    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ['sent_at']
        constraints = [
            models.CheckConstraint(
                condition=~Q(text=''), name='chk_message_text_not_empty',
            ),
        ]
        indexes = [
            models.Index(fields=['conversation', 'sent_at'],
                         name='idx_msg_conversation_date'),
            models.Index(fields=['conversation'],
                         condition=Q(is_read=False),
                         name='idx_msg_unread'),
        ]

    def __str__(self):
        return f'{self.sender}: {self.text[:30]}'