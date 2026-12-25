"""What happens on BookLoop, and who hears about it."""
from django.urls import reverse
from django.utils.http import urlencode
from django.utils.text import Truncator

from catalog.models import SavedListing
from catalog.templatetags.bookloop import euro

from .models import Notification
from .services import notify

Kind = Notification.Kind


# Orders

def _tell_about_order(order, user, text, action, actor=None, kind=Kind.ORDER):
    """In the text, {book} is the title of the ordered book."""
    items = list(order.items.select_related("listing__book").order_by("pk"))
    title = items[0].listing.book.title
    if len(items) > 1:
        title += f" and {len(items) - 1} more"
    notify(
        user, kind, text.replace("{book}", title),
        url=reverse("orders:order_detail", args=[order.pk]), action=action,
        about=f"order:{order.pk}", book=items[0].listing.book, actor=actor,
    )


def order_placed(order):
    _tell_about_order(
        order, order.seller, "{name} asked to buy {book}", "Answer", order.buyer,
    )


def order_confirmed(order):
    _tell_about_order(
        order, order.buyer, "{name} confirmed your order for {book}",
        "See order", order.seller,
    )


def order_completed(order, actor, listings):
    text = "{name} marked the order for {book} as completed"
    if actor.pk == order.seller_id:
        _tell_about_order(order, order.buyer, text, "Rate the seller", actor)
    else:
        _tell_about_order(order, order.seller, text, "See order", actor)
    for listing in listings:
        book_sold(listing, buyer=order.buyer)


def order_cancelled(order, listings):
    """Called for a cancelled order and for one that has expired."""
    actor = order.cancelled_by
    if actor is None:
        _tell_about_order(
            order, order.buyer,
            "Your order for {book} was cancelled because it was not "
            "confirmed in 48 hours", "See order",
        )
        _tell_about_order(
            order, order.seller,
            "You didn't answer {name} in 48 hours, so {book} is back on sale",
            "See order", order.buyer,
        )
    else:
        other = order.seller if actor.pk == order.buyer_id else order.buyer
        text = "{name} cancelled the order for {book}"
        if order.cancellation_reason:
            text += f": “{Truncator(order.cancellation_reason).chars(120)}”"
        _tell_about_order(order, other, text, "See order", actor)

    for listing in listings:
        _tell_savers(
            listing, f"{listing.book.title}, which you saved, is available again",
            # The two students in the order already know.
            exclude=[order.buyer_id, order.seller_id],
        )


def review_left(review):
    order = review.order
    _tell_about_order(
        order, order.seller,
        f"{{name}} gave you {review.rating} out of 5 for {{book}}",
        "Read review", order.buyer, Kind.REVIEW,
    )


# Messages

def message_sent(message):
    conversation, sender = message.conversation, message.sender
    is_buyer = sender.pk == conversation.buyer_id
    notify(
        conversation.seller if is_buyer else conversation.buyer,
        Kind.MESSAGE,
        f"{{name}} sent you a message: “{Truncator(message.text).chars(120)}”",
        url=reverse("messaging:conversation_detail", args=[conversation.pk]),
        action="Reply", about=f"conversation:{conversation.pk}",
        book=conversation.listing.book, actor=sender, replace=True,
    )


# Saved books

def _tell_savers(listing, text, exclude=(), url=None, action="See book"):
    saves = SavedListing.objects.filter(listing=listing).exclude(user__in=exclude)
    for saved in saves.select_related("user"):
        notify(
            saved.user, Kind.SAVED, text,
            url=url or reverse("catalog:listing_detail", args=[listing.pk]),
            action=action, about=f"saved:{listing.pk}", book=listing.book,
            replace=True,
        )


def book_sold(listing, buyer=None):
    title = listing.book.title
    _tell_savers(
        listing, f"{title}, which you saved, was sold",
        exclude=[buyer.pk] if buyer else [],
        url=f"{reverse('catalog:marketplace')}?{urlencode({'q': title})}",
        action="Find another",
    )


def price_changed(listing, old_price):
    if listing.price < old_price:
        _tell_savers(
            listing,
            f"{listing.book.title}, which you saved, is now "
            f"{euro(old_price - listing.price)} cheaper",
        )