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
        book_available_again(listing, [order.buyer_id, order.seller_id])


def review_left(review):
    order = review.order
    _tell_about_order(
        order, order.seller,
        f"{{name}} gave you {review.rating} out of 5 for {{book}}",
        "Read review", order.buyer, Kind.REVIEW,
        quote=review.comment,
    )

# Exchanges

def _tell_about_exchange(exchange, user, text, action, actor=None, **email):
    """{give} and {get} are the titles, seen by the student who is told."""
    give, get = exchange.offered.book, exchange.wanted.book
    if user.pk == exchange.receiver_id:
        give, get = get, give
    notify(
        user, Kind.EXCHANGE,
        text.replace("{give}", give.title).replace("{get}", get.title),
        url=reverse("exchanges:detail", args=[exchange.pk]), action=action,
        about=f"exchange:{exchange.pk}", book=get, actor=actor, **email,
    )


def exchange_proposed(exchange):
    _tell_about_exchange(
        exchange, exchange.receiver, "{name} wants to swap {get} for your {give}",
        "See offer", exchange.proposer, quote=exchange.message,
        intro="Both books are reserved until you answer.",
    )


def exchange_accepted(exchange):
    _tell_about_exchange(
        exchange, exchange.proposer, "{name} will swap {get} for your {give}",
        "See exchange", exchange.receiver,
        intro="Send a message to agree on where and when to meet.",
    )


def exchange_completed(exchange, actor):
    is_mine = actor.pk == exchange.proposer_id
    _tell_about_exchange(
        exchange, exchange.receiver if is_mine else exchange.proposer,
        "{name} marked your exchange for {get} as completed",
        "See exchange", actor, intro="Enjoy your new book.",
    )
    book_sold(exchange.wanted, buyer=exchange.proposer)
    book_sold(exchange.offered, buyer=exchange.receiver)


def exchange_closed(exchange):
    """Called for a declined, a cancelled and an expired exchange."""
    actor = exchange.closed_by
    released = "Your book is back on sale."
    if actor is None:
        _tell_about_exchange(
            exchange, exchange.proposer,
            "{name} didn't answer in 48 hours, so your offer for {get} has ended",
            "See exchange", exchange.receiver, intro=released,
        )
        _tell_about_exchange(
            exchange, exchange.receiver,
            "The offer of {get} for your {give} has ended after 48 hours",
            "See exchange", intro=released,
        )
    else:
        is_mine = actor.pk == exchange.proposer_id
        verb = "declined" if exchange.status == "DECLINED" else "cancelled"
        _tell_about_exchange(
            exchange, exchange.receiver if is_mine else exchange.proposer,
            "{name} " + verb + " the exchange for {get}",
            "See exchange", actor, quote=exchange.reason, intro=released,
        )
    for listing in exchange.listings:
        book_available_again(listing, [exchange.proposer_id, exchange.receiver_id])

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

def book_available_again(listing, participants):
    """The two students who had reserved it already know."""
    _tell_savers(
        listing, f"{listing.book.title}, which you saved, is available again",
        "It was reserved, and now you can ask for it.",
        exclude=participants,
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