import hashlib
import secrets

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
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
    Anonymizes a student account while preserving historical records.
    """

    from catalog.models import Listing, ListingImage
    from exchanges.services import forget_student as forget_exchanges
    from messaging.models import Message
    from notifications.services import forget_student
    from orders import services as order_services
    from orders.models import Order, Review

    try:
        user = User.objects.select_for_update().get(
            pk=user.pk,
            anonymized_at__isnull=True,
        )
    except User.DoesNotExist:
        raise ValidationError(
            'Student does not exist or is already anonymized.'
        )

    # Cancel all pending and confirmed orders.
    open_orders = Order.objects.filter(
        status__in=[
            Order.Status.PENDING,
            Order.Status.CONFIRMED,
        ],
    ).filter(
        Q(buyer=user) | Q(seller=user)
    )

    for order_id in open_orders.order_by('pk').values_list('pk', flat=True):
        order_services.cancel_order(
            order_id,
            user,
            'The student deleted their account.',
        )

    forget_exchanges(user)

    now = timezone.now()

    # Remove all listings from the marketplace.
    listings = Listing.objects.filter(seller=user)

    listings.exclude(
        status=Listing.Status.SOLD,
    ).update(
        status=Listing.Status.REMOVED,
        description='',
        updated_at=now,
    )

    # Delete actual listing image files and their database records.
    images = ListingImage.objects.filter(listing__seller=user)

    for image in images:
        if image.image:
            image.image.delete(save=False)

    images.delete()

    # Clear the association between the student and books they created.
    from catalog.models import Book

    Book.objects.filter(created_by=user).update(created_by=None)

    # Redact messages written by the anonymized student.
    Message.objects.filter(sender=user).update(
        text='[message removed]'
    )

    # Remove comments while preserving historical ratings.
    Review.objects.filter(
        Q(order__buyer=user) | Q(order__seller=user)
    ).update(comment='')


    user.saved_listings.all().delete()
    forget_student(user)

    # Delete verification tokens and blocking relationships.
    user.verification_tokens.all().delete()
    StudentBlock.objects.filter(
        Q(blocker=user) | Q(blocked=user)
    ).delete()

    # Remove personal account information.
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

    return user