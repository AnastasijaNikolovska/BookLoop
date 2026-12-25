from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q

from accounts.models import StudentBlock
from catalog.models import Listing
from notifications import events

from .models import Conversation, Message


@transaction.atomic
def start_conversation(buyer, listing):
    """Returns the existing conversation or creates a new one."""
    if not (buyer.is_active and buyer.is_email_verified):
        raise ValidationError(
            'Only active students with a verified e-mail address '
            'can start conversations.'
        )
    if listing.seller_id == buyer.pk:
        raise ValidationError('You cannot message yourself.')
    if listing.status == Listing.Status.REMOVED:
        raise ValidationError('This listing is no longer available.')
    if StudentBlock.exists_between(buyer, listing.seller):
        raise ValidationError(
            'Conversations are not possible between these students.'
        )

    conversation, _ = Conversation.objects.get_or_create(
        listing=listing, buyer=buyer,
    )
    return conversation


@transaction.atomic
def send_message(conversation, sender, text):
    text = (text or '').strip()
    if not text:
        raise ValidationError('The message cannot be empty.')
    if not conversation.has_participant(sender):
        raise ValidationError('You are not a participant in this conversation.')
    if not sender.is_active:
        raise ValidationError('Deactivated accounts cannot send messages.')
    if StudentBlock.exists_between(conversation.buyer, conversation.seller):
        raise ValidationError('Messaging is not possible between these students.')

    message = Message.objects.create(
        conversation=conversation, sender=sender, text=text,
    )
    Conversation.objects.filter(
        pk=conversation.pk, last_message_at__lt=message.sent_at,
    ).update(last_message_at=message.sent_at)
    events.message_sent(message)
    return message


def mark_as_read(conversation, user):
    """Marks the messages sent by the other student as read."""
    return conversation.messages.filter(is_read=False).exclude(
        sender=user,
    ).update(is_read=True)


def unread_count(user):
    return Message.objects.filter(is_read=False).filter(
        Q(conversation__buyer=user) | Q(conversation__listing__seller=user)
    ).exclude(sender=user).count()