import hashlib
import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from .models import EmailVerificationToken, StudentBlock, User


def _hash_token(raw_token):
    return hashlib.sha256(raw_token.encode()).hexdigest()


def create_verification_token(user):
    """
    Returns the RAW token, to be put in the e-mailed link. Only its hash
    is stored in the database.
    """
    raw_token = secrets.token_urlsafe(32)
    EmailVerificationToken.objects.create(
        user=user, token_hash=_hash_token(raw_token),
    )
    return raw_token


@transaction.atomic
def verify_email(raw_token):
    """Marks the student's e-mail as verified. Returns the User."""
    now = timezone.now()
    token = (
        EmailVerificationToken.objects
        .select_for_update(of=('self',))
        .select_related('user')
        .filter(
            token_hash=_hash_token(raw_token),
            used_at__isnull=True,
            expires_at__gt=now,
        )
        .first()
    )
    if token is None:
        raise ValidationError('Invalid or expired verification token.')

    token.used_at = now
    token.save(update_fields=['used_at'])

    user = token.user
    if user.email_verified_at is None:
        user.email_verified_at = now
        user.is_active = True
        user.save(update_fields=['email_verified_at', 'is_active'])
    return user


@transaction.atomic
def change_email(user, new_email):
    """
    Changing the e-mail address requires a new verification.
    Returns the RAW token for the new verification link.
    """
    user.email = new_email
    user.email_verified_at = None
    user.full_clean()  # also checks the university domain
    user.save(update_fields=['email', 'email_verified_at'])
    user.verification_tokens.all().delete()
    return create_verification_token(user)


def block_student(blocker, blocked):
    if blocker.pk == blocked.pk:
        raise ValidationError('You cannot block yourself.')
    StudentBlock.objects.get_or_create(blocker=blocker, blocked=blocked)


def unblock_student(blocker, blocked):
    StudentBlock.objects.filter(blocker=blocker, blocked=blocked).delete()


@transaction.atomic
def anonymize_student(user):
    """
    Right-to-erasure path. A student is never deleted, because orders,
    reviews and messages of other students refer to them. Instead:
      * open orders of the student are cancelled
      * personal data is wiped and the account is deactivated
      * the student's listings are removed and their text/images cleared
      * the student's messages and review comments are redacted
      * verification tokens and blocks are deleted
    Image files in storage must be removed by the application.
    """
    # Imported here to avoid circular imports between apps.
    from catalog.models import Listing, ListingImage
    from messaging.models import Message
    from orders import services as order_services
    from orders.models import Order, Review

    try:
        user = User.objects.select_for_update().get(
            pk=user.pk, anonymized_at__isnull=True,
        )
    except User.DoesNotExist:
        raise ValidationError('Student does not exist or is already anonymized.')

    open_orders = Order.objects.filter(
        status__in=[Order.Status.PENDING, Order.Status.CONFIRMED],
    ).filter(buyer=user) | Order.objects.filter(
        status__in=[Order.Status.PENDING, Order.Status.CONFIRMED],
        seller=user,
    )
    for order_id in open_orders.order_by('pk').values_list('pk', flat=True):
        order_services.cancel_order(
            order_id, user, 'The student deleted their account.',
        )

    now = timezone.now()
    user.first_name = 'Deleted'
    user.last_name = 'User'
    user.email = f'deleted+{user.pk}@invalid.local'
    user.set_unusable_password()
    user.student_index = None
    user.phone_number = ''
    user.share_phone_after_confirmation = False
    user.email_verified_at = None
    user.is_active = False
    user.anonymized_at = now
    user.save()

    Listing.objects.filter(
        seller=user, status=Listing.Status.AVAILABLE,
    ).update(status=Listing.Status.REMOVED, updated_at=now)

    removed = Listing.objects.filter(
        seller=user, status=Listing.Status.REMOVED,
    )
    ListingImage.objects.filter(listing__in=removed).delete()
    removed.update(description='', updated_at=now)

    Message.objects.filter(sender=user).update(text='[message removed]')
    Review.objects.filter(order__buyer=user).update(comment='')

    user.verification_tokens.all().delete()
    StudentBlock.objects.filter(blocker=user).delete()
    StudentBlock.objects.filter(blocked=user).delete()
    return user