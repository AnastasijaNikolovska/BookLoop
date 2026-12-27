"""Saved books: the hearts, the saved shelf and "Picked for you"."""
from django.core.exceptions import ValidationError
from django.utils import timezone

from exchanges.models import Exchange
from orders.models import Order, OrderItem

from .models import Listing, SavedListing
from .similar import similar_books
from .templatetags.bookloop import euro


def save_listing(user, listing, before=None):
    """
    Puts a book on the shelf. Saving it twice changes nothing.
    `before` is what unsave_listing returned, to put a book back as it was.
    """
    if listing.seller_id == user.pk:
        raise ValidationError("You can't save your own book.")
    if listing.status not in (Listing.Status.AVAILABLE, Listing.Status.RESERVED):
        raise ValidationError("This book is no longer on sale.")
    SavedListing.objects.get_or_create(
        user=user, listing=listing, defaults=before or {"price": listing.price},
    )


def unsave_listing(user, listing):
    saved = SavedListing.objects.filter(user=user, listing=listing).first()
    if saved is None:
        return None
    saved.delete()
    return {"price": str(saved.price), "created_at": saved.created_at.isoformat()}


def _days_ago(moment):
    days = (timezone.localdate() - timezone.localdate(moment)).days
    return {0: "today", 1: "yesterday"}.get(days, f"{days} days ago")


def _note(saved, my_orders, my_swaps):
    """One sentence about what happened to a saved book."""
    listing = saved.listing
    mine = listing.pk in my_orders
    if listing.pk in my_swaps:
        if listing.status == Listing.Status.RESERVED:
            return "You offered a book for it"
        if listing.status == Listing.Status.SOLD:
            return "You got it in an exchange"
    if listing.status == Listing.Status.RESERVED:
        return "You asked to buy it" if mine else "Someone has asked to buy it"
    if listing.status == Listing.Status.SOLD:
        sold = timezone.localdate(listing.updated_at)
        return "You bought it" if mine else f"Sold on {sold.day} {sold:%B}"
    if listing.status == Listing.Status.REMOVED:
        return "The seller took it off BookLoop"
    if listing.price != saved.price:
        change = "cheaper" if listing.price < saved.price else "more"
        return f"{euro(abs(listing.price - saved.price))} {change} than when you saved it"
    return f"Saved {_days_ago(saved.created_at)}"


def saved_shelf(user):
    """Everything the page with the saved books shows."""
    shelf = list(
        SavedListing.objects
        .filter(user=user)
        .select_related("listing__book__category", "listing__seller")
        .prefetch_related("listing__book__authors")
    )
    my_orders = set(
        OrderItem.objects
        .filter(order__buyer=user, listing__in=[saved.listing_id for saved in shelf])
        .exclude(order__status=Order.Status.CANCELLED)
        .values_list("listing_id", flat=True)
    )
    my_swaps = set(
        Exchange.objects
        .filter(proposer=user, status__in=[*Exchange.OPEN, Exchange.Status.COMPLETED])
        .values_list("wanted_id", flat=True)
    )
    counts = {"AVAILABLE": 0, "RESERVED": 0, "GONE": 0}
    for saved in shelf:
        status = saved.listing.status
        saved.kind = status if status in counts else "GONE"
        saved.note = _note(saved, my_orders, my_swaps)
        counts[saved.kind] += 1

    return {
        "shelf": shelf,
        "tabs": [
            ("all", "All", len(shelf)),
            ("AVAILABLE", "Available", counts["AVAILABLE"]),
            ("RESERVED", "Reserved", counts["RESERVED"]),
            ("GONE", "No longer on sale", counts["GONE"]),
        ],
    }


def picked_for(user, how_many=5):
    """Books similar to the two that the student saved last."""
    if not user.is_authenticated:
        return {}

    saved_ids = set(user.saved_listings.values_list("listing_id", flat=True))
    latest = (
        user.saved_listings
        .select_related("listing__book__category__parent")
        .prefetch_related("listing__book__authors")[:2]
    )
    rows = []
    for saved in latest:
        cards = [
            card for group in similar_books(saved.listing, user)
            for card in group["cards"]
            if card["listing"].pk not in saved_ids
        ]
        if cards:
            rows.append((saved.listing.book.title, cards))

    # Take turns, so both saved books count.
    picks, seen = [], set()
    longest = max((len(cards) for title, cards in rows), default=0)
    for index in range(longest):
        for title, cards in rows:
            card = cards[index] if index < len(cards) else None
            if card and card["listing"].book_id not in seen:
                seen.add(card["listing"].book_id)
                picks.append(card)

    return {
        "cards": picks[:how_many],
        "because": " and ".join(dict.fromkeys(title for title, cards in rows)),
    }