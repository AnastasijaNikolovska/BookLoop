"""Every change of an exchange. Both books always change together."""
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import StudentBlock
from catalog.models import Listing
from notifications import events

from .models import Exchange

Status = Exchange.Status


def _lock_exchange(exchange_id):
    try:
        return Exchange.objects.select_for_update().get(pk=exchange_id)
    except Exchange.DoesNotExist:
        raise ValidationError('Exchange does not exist.')


def _lock_listings(*ids):
    """Always in the same order, so two students can't block each other."""
    found = Listing.objects.select_for_update().filter(pk__in=ids).order_by('pk')
    return {listing.pk: listing for listing in found}


def _set_status(listings, status):
    for listing in listings:
        listing.status = status
        listing.save(update_fields=['status', 'updated_at'])


def _is_participant(exchange, user):
    return user.pk in (exchange.proposer_id, exchange.receiver_id)


@transaction.atomic
def propose_exchange(proposer, wanted_id, offered_id, cash=0, message=''):
    """Creates a PENDING exchange and reserves both books."""
    if not (proposer.is_active and proposer.is_email_verified):
        raise ValidationError(
            'Only active students with a verified e-mail address '
            'can propose exchanges.'
        )

    listings = _lock_listings(wanted_id, offered_id)
    wanted, offered = listings.get(wanted_id), listings.get(offered_id)

    if wanted is None or offered is None or offered.seller_id != proposer.pk:
        raise ValidationError('Pick one of your books to offer.')
    if wanted.seller_id == proposer.pk:
        raise ValidationError('This is your own book.')

    receiver = wanted.seller
    if not receiver.is_active:
        raise ValidationError('This student is no longer on BookLoop.')
    if StudentBlock.exists_between(proposer, receiver):
        raise ValidationError('Exchanges are not possible between these students.')
    if not wanted.can_swap:
        raise ValidationError(f'"{wanted.book.title}" is only for sale.')
    for listing in (wanted, offered):
        if listing.status != Listing.Status.AVAILABLE:
            raise ValidationError(f'"{listing.book.title}" is no longer available.')

    cash = Decimal(str(cash))
    if cash > wanted.price or -cash > offered.price:
        raise ValidationError(
            "The extra money can't be more than the price of the book."
        )

    exchange = Exchange.objects.create(
        proposer=proposer, receiver=receiver, wanted=wanted, offered=offered,
        cash=cash, message=message.strip()[:500],
    )
    _set_status([wanted, offered], Listing.Status.RESERVED)
    events.exchange_proposed(exchange)
    return exchange


@transaction.atomic
def accept_exchange(exchange_id, actor):
    """Receiver only: PENDING -> ACCEPTED."""
    exchange = _lock_exchange(exchange_id)

    if actor.pk != exchange.receiver_id:
        raise ValidationError('Only the student who got the offer can accept it.')
    if exchange.status != Status.PENDING:
        raise ValidationError('This offer has already been answered.')
    if exchange.expires_at <= timezone.now():
        raise ValidationError('The 48 hours are over, so the offer is no longer valid.')

    exchange.status = Status.ACCEPTED
    exchange.accepted_at = timezone.now()
    exchange.save(update_fields=['status', 'accepted_at'])
    events.exchange_accepted(exchange)
    return exchange


@transaction.atomic
def complete_exchange(exchange_id, actor):
    """Either student: ACCEPTED -> COMPLETED."""
    exchange = _lock_exchange(exchange_id)

    if not _is_participant(exchange, actor):
        raise ValidationError('You are not part of this exchange.')
    if exchange.status != Status.ACCEPTED:
        raise ValidationError('Only an accepted exchange can be completed.')

    listings = _lock_listings(exchange.offered_id, exchange.wanted_id).values()
    _set_status(listings, Listing.Status.SOLD)

    exchange.status = Status.COMPLETED
    exchange.completed_at = timezone.now()
    exchange.save(update_fields=['status', 'completed_at'])
    events.exchange_completed(exchange, actor)
    return exchange


def _close(exchange, status, actor, reason=''):
    """Ends an open exchange and puts both books back on sale."""
    exchange.status = status
    exchange.closed_at = timezone.now()
    exchange.closed_by = actor
    exchange.reason = reason.strip()[:500]
    exchange.save(update_fields=['status', 'closed_at', 'closed_by', 'reason'])

    listings = _lock_listings(exchange.offered_id, exchange.wanted_id).values()
    _set_status(
        [listing for listing in listings if listing.status == Listing.Status.RESERVED],
        Listing.Status.AVAILABLE,
    )
    events.exchange_closed(exchange)


@transaction.atomic
def close_exchange(exchange_id, actor, reason=''):
    """
    The receiver declines a new offer, the proposer takes it back.
    An accepted exchange can be cancelled by both.
    """
    exchange = _lock_exchange(exchange_id)

    if not _is_participant(exchange, actor):
        raise ValidationError('You are not part of this exchange.')
    if exchange.status not in Exchange.OPEN:
        raise ValidationError('This exchange is already finished.')

    declined = exchange.status == Status.PENDING and actor.pk == exchange.receiver_id
    _close(exchange, Status.DECLINED if declined else Status.CANCELLED, actor, reason)
    return exchange


def expire_pending_exchanges():
    """Cancels offers that nobody answered in 48 hours. Returns how many."""
    late = Exchange.objects.filter(
        status=Status.PENDING, expires_at__lte=timezone.now(),
    )
    count = 0
    for exchange_id in list(late.values_list('pk', flat=True)):
        with transaction.atomic():
            exchange = late.select_for_update().filter(pk=exchange_id).first()
            if exchange:
                _close(exchange, Status.CANCELLED, None)
                count += 1
    return count


def swaps_of(listings):
    """{listing id: exchange id} for books in an open exchange."""
    ids = [listing.pk for listing in listings]
    swaps = {}
    for exchange in Exchange.objects.filter(
        Q(offered__in=ids) | Q(wanted__in=ids), status__in=Exchange.OPEN,
    ):
        swaps[exchange.offered_id] = swaps[exchange.wanted_id] = exchange.pk
    return swaps


def forget_student(user):
    """For a deleted account: ends open exchanges and removes what they wrote."""
    mine = Exchange.objects.filter(Q(proposer=user) | Q(receiver=user))
    for exchange_id in list(mine.filter(status__in=Exchange.OPEN).values_list('pk', flat=True)):
        close_exchange(exchange_id, user, 'The student deleted their account.')
    mine.filter(proposer=user).update(message='')