"""What happens on BookLoop, and who hears about it."""
from django.urls import reverse
from django.utils.http import urlencode

from catalog.models import SavedListing
from catalog.templatetags.bookloop import euro

from .models import Notification
from .services import notify

Kind = Notification.Kind


# Orders

def _tell_about_order(order, user, text, action, actor=None, kind=Kind.ORDER, **email):
    """In the text, {book} is the title of the ordered book."""
    items = list(order.items.select_related("listing__book").order_by("pk"))
    title = items[0].listing.book.title
    if len(items) > 1:
        title += f" and {len(items) - 1} more"
    notify(
        user, kind, text.replace("{book}", title),
        url=reverse("orders:order_detail", args=[order.pk]), action=action,
        about=f"order:{order.pk}", book=items[0].listing.book, actor=actor,
        **email,
    )


def order_placed(order):
    _tell_about_order(
        order, order.seller, "{name} asked to buy {book}", "Answer", order.buyer,
        intro="The book is reserved for them until you answer. If you don't "
              "answer in time, it goes back on sale.",
    )


def order_confirmed(order):
    _tell_about_order(
        order, order.buyer, "{name} confirmed your order for {book}",
        "See order", order.seller,
        intro="Good news, the book is yours. Send the seller a message to "
              "agree on where and when to meet.",
    )


def order_completed(order, actor, listings):
    text = "{name} marked the order for {book} as completed"
    if actor.pk == order.seller_id:
        _tell_about_order(order, order.buyer, text, "Rate the seller", actor,
                          intro="We hope the book helps. Tell other students how it went.")
    else:
        _tell_about_order(order, order.seller, text, "See order", actor,
                          intro="Your book has found a new owner.")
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
            intro="You can look for another copy, or ask the seller again.",
        )
        _tell_about_order(
            order, order.seller,
            "You didn't answer {name} in 48 hours, so {book} is back on sale",
            "See order", order.buyer,
            intro="Other students can ask to buy it now.",
        )
    else:
        other = order.seller if actor.pk == order.buyer_id else order.buyer
        _tell_about_order(
            order, other, "{name} cancelled the order for {book}", "See order",
            actor, quote=order.cancellation_reason,
            intro="The book is back on sale." if other == order.seller
            else "You don't have to pay anything.",
        )

    for listing in listings:
        _tell_savers(
            listing, f"{listing.book.title}, which you saved, is available again",
            "It was reserved, and now you can ask to buy it.",
            # The two students in the order already know.
            exclude=[order.buyer_id, order.seller_id],
        )


def review_left(review):
    order = review.order
    _tell_about_order(
        order, order.seller,
        f"{{name}} gave you {review.rating} out of 5 for {{book}}",
        "Read review", order.buyer, Kind.REVIEW,
        quote=review.comment,
    )


# Messages

def message_sent(message):
    conversation, sender = message.conversation, message.sender
    is_buyer = sender.pk == conversation.buyer_id
    notify(
        conversation.seller if is_buyer else conversation.buyer,
        Kind.MESSAGE,
        "{name} sent you a message", quote=message.text,
        intro=f"It is about {conversation.listing.book.title}.",
        url=reverse("messaging:conversation_detail", args=[conversation.pk]),
        action="Reply", about=f"conversation:{conversation.pk}",
        book=conversation.listing.book, actor=sender, replace=True,
    )


# Saved books

def _tell_savers(listing, text, intro, exclude=(), url=None, action="See book"):
    saves = SavedListing.objects.filter(listing=listing).exclude(user__in=exclude)
    for saved in saves.select_related("user"):
        notify(
            saved.user, Kind.SAVED, text,
            url=url or reverse("catalog:listing_detail", args=[listing.pk]),
            action=action, about=f"saved:{listing.pk}", book=listing.book,
            replace=True, intro=intro,
        )


def book_sold(listing, buyer=None):
    title = listing.book.title
    _tell_savers(
        listing, f"{title}, which you saved, was sold",
        "Somebody else was faster, but there may be another copy.",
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
            "The seller has lowered the price.",
        )