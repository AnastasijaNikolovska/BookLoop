from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Listing

EDITABLE_FIELDS = ('book', 'price', 'book_condition', 'description')


def _get_own_listing(listing_id, actor):
    try:
        listing = Listing.objects.select_for_update().get(pk=listing_id)
    except Listing.DoesNotExist:
        raise ValidationError('Listing does not exist.')
    if listing.seller_id != actor.pk:
        raise ValidationError('You can only manage your own listings.')
    return listing


@transaction.atomic
def create_listing(seller, book, price, book_condition, description=''):
    listing = Listing(
        book=book, seller=seller, price=price,
        book_condition=book_condition, description=description,
    )
    listing.full_clean()  # a verified, active seller is checked in clean()
    listing.save()
    return listing


@transaction.atomic
def update_listing(listing_id, actor, **fields):
    listing = _get_own_listing(listing_id, actor)
    if listing.status in (Listing.Status.RESERVED, Listing.Status.SOLD):
        raise ValidationError(
            'A reserved or sold listing can no longer be edited.'
        )
    for name, value in fields.items():
        if name not in EDITABLE_FIELDS:
            raise ValueError(f'Field "{name}" cannot be edited.')
        setattr(listing, name, value)
    listing.full_clean()
    listing.save()
    return listing


@transaction.atomic
def remove_listing(listing_id, actor):
    """AVAILABLE -> REMOVED (seller action)."""
    listing = _get_own_listing(listing_id, actor)
    if listing.status != Listing.Status.AVAILABLE:
        raise ValidationError(
            'Only an available listing can be removed. A listing with an '
            'active order cannot be removed.'
        )
    listing.status = Listing.Status.REMOVED
    listing.save(update_fields=['status', 'updated_at'])
    return listing


@transaction.atomic
def relist_listing(listing_id, actor):
    """REMOVED -> AVAILABLE (seller action, active account only)."""
    listing = _get_own_listing(listing_id, actor)
    if listing.status != Listing.Status.REMOVED:
        raise ValidationError('Only a removed listing can be re-listed.')
    if not actor.is_active:
        raise ValidationError('The seller account is not active.')
    listing.status = Listing.Status.AVAILABLE
    listing.save(update_fields=['status', 'updated_at'])
    return listing