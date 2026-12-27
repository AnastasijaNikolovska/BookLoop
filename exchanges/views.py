from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import Listing
from catalog.templatetags.bookloop import euro
from notifications.services import mark_as_read

from . import services
from .forms import ProposeForm
from .models import Exchange

Status = Exchange.Status


def _exchanges_of(user):
    return (
        Exchange.objects
        .filter(Q(proposer=user) | Q(receiver=user))
        .select_related(
            "proposer", "receiver",
            "offered__book__category", "wanted__book__category",
        )
        .prefetch_related("offered__book__authors", "wanted__book__authors")
    )


def _title(ex, user, name):
    """The big sentence at the top of the page."""
    if ex.has_expired or (ex.status == Status.CANCELLED and ex.closed_by_id is None):
        return "Nobody answered in time"
    if ex.status == Status.PENDING:
        return f"Offer sent to {name}" if ex.is_mine else f"{name} wants to swap"
    if ex.status == Status.ACCEPTED:
        return "It is a swap!"
    if ex.status == Status.COMPLETED:
        return f"Swapped with {name}"
    who = "You" if ex.closed_by_id == user.pk else name
    if ex.status == Status.DECLINED:
        return "You declined this offer" if who == "You" else f"{name} said no this time"
    return f"{who} cancelled this exchange"


def _describe(ex, user):
    """Adds what the pages show, seen by this student."""
    ex.is_mine = ex.proposer_id == user.pk
    ex.other = ex.receiver if ex.is_mine else ex.proposer
    ex.give, ex.get = (ex.offered, ex.wanted) if ex.is_mine else (ex.wanted, ex.offered)

    name = ex.other.first_name or "The other student"
    i_add = ex.cash if ex.is_mine else -ex.cash
    if not i_add:
        ex.cash_short, ex.cash_long = "Even", "No extra money"
    elif i_add > 0:
        ex.cash_short, ex.cash_long = f"+ {euro(i_add)}", f"You add {euro(i_add)}"
    else:
        ex.cash_short, ex.cash_long = f"− {euro(-i_add)}", f"{name} adds {euro(-i_add)}"

    ex.has_expired = ex.status == Status.PENDING and ex.expires_at <= timezone.now()
    ex.needs_you = ex.status == Status.PENDING and not ex.is_mine and not ex.has_expired
    ex.title = _title(ex, user, name)
    return ex


@login_required
def exchange_list(request):
    exchanges = [_describe(ex, request.user) for ex in _exchanges_of(request.user)]
    return render(request, "exchanges/exchange_list.html", {"exchanges": exchanges})


@login_required
def exchange_detail(request, exchange_id):
    exchange = get_object_or_404(_exchanges_of(request.user), pk=exchange_id)
    mark_as_read(request.user, about=f"exchange:{exchange.pk}")
    return render(
        request,
        "exchanges/exchange_detail.html",
        {"exchange": _describe(exchange, request.user)},
    )


@login_required
def propose(request, listing_id):
    wanted = get_object_or_404(
        Listing.objects
        .select_related("book__category", "seller")
        .prefetch_related("book__authors"),
        pk=listing_id,
    )
    if (
        wanted.status != Listing.Status.AVAILABLE
        or not wanted.can_swap
        or wanted.seller_id == request.user.pk
    ):
        messages.error(request, "This book can't be exchanged right now.")
        return redirect("catalog:marketplace")

    books = (
        Listing.objects
        .filter(seller=request.user, status=Listing.Status.AVAILABLE)
        .select_related("book__category")
        .prefetch_related("book__authors")
    )
    form = ProposeForm(request.POST or None, books=books)

    if request.method == "POST" and form.is_valid():
        try:
            exchange = services.propose_exchange(
                request.user, wanted.pk, form.cleaned_data["offered"].pk,
                form.cleaned_data["cash"] or 0, form.cleaned_data["message"],
            )
            messages.success(request, "Your offer is sent. Both books are reserved.")
            return redirect("exchanges:detail", exchange_id=exchange.pk)
        except ValidationError as error:
            form.add_error(None, error)

    # Books that the other student would like come first.
    wishes = wanted.wishes.lower()
    shelf = list(books)
    for listing in shelf:
        listing.is_wished = listing.book.title.lower() in wishes
    shelf.sort(key=lambda listing: not listing.is_wished)

    return render(
        request,
        "exchanges/propose.html",
        {"wanted": wanted, "shelf": shelf, "form": form},
    )


def _answer(request, exchange_id, action, text, *args):
    try:
        action(exchange_id, request.user, *args)
        messages.success(request, text)
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
    return redirect("exchanges:detail", exchange_id=exchange_id)


@login_required
@require_POST
def accept(request, exchange_id):
    return _answer(
        request, exchange_id, services.accept_exchange,
        "You accepted the exchange. Agree on a time to meet.",
    )


@login_required
@require_POST
def complete(request, exchange_id):
    return _answer(
        request, exchange_id, services.complete_exchange,
        "The exchange is completed.",
    )


@login_required
@require_POST
def close(request, exchange_id):
    return _answer(
        request, exchange_id, services.close_exchange,
        "The exchange is closed, and both books are back on sale.",
        request.POST.get("reason", ""),
    )