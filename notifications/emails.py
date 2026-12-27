"""The emails that belong to notifications."""
import logging
from smtplib import SMTPException
from threading import Thread

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from catalog.models import Listing
from catalog.templatetags.bookloop import euro, person, tone
from exchanges.models import Exchange
from orders.models import Order

from .models import Notification

logger = logging.getLogger(__name__)
Kind = Notification.Kind

BANDS = {
    Kind.MESSAGE: "#a9ddf3",
    Kind.ORDER: "#ffc22e",
    Kind.EXCHANGE: "#ffb8c9",
    Kind.SAVED: "#ffb8c9",
    Kind.REVIEW: "#a9ddf3",
}
REASONS = {
    Kind.MESSAGE: "You get this email because a student wrote to you.",
    Kind.ORDER: "You get this email because you are part of this order.",
    Kind.EXCHANGE: "You get this email because you are part of this exchange.",
    Kind.SAVED: "You get this email because you saved this book.",
    Kind.REVIEW: "You get this email because a buyer rated you.",
}
# Background and text of the drawn cover, the same colours as on the site.
COVERS = {
    "plum": ("#35163f", "#ffffff"),
    "marigold": ("#ffc22e", "#35163f"),
    "tomato": ("#d6331f", "#ffffff"),
    "sky": ("#a9ddf3", "#35163f"),
    "pink": ("#ffb8c9", "#35163f"),
    "teal": ("#0c6b69", "#ffffff"),
}


def _seller_text(seller):
    from orders.services import get_seller_rating

    rating = get_seller_rating(seller)
    count = rating["review_count"]
    if not count:
        return person(seller)
    reviews = "review" if count == 1 else "reviews"
    return f"{person(seller)}, {rating['average_rating']:.1f} from {count} {reviews}"


def _order_facts(user, order):
    if order is None:
        return []
    selling = order.seller_id == user.pk
    facts = [
        ("Price" if selling else "You pay when you meet", euro(order.total_amount)),
        ("Buyer", person(order.buyer)) if selling
        else ("Seller", _seller_text(order.seller)),
    ]
    if order.status == Order.Status.PENDING:
        until = timezone.localtime(order.expires_at)
        facts.append(("Answer before", f"{until.day} {until:%B}, {until.hour}:{until:%M}"))
    return [*facts, ("Order", f"No. {order.pk}")]

def _exchange_facts(user, exchange):
    is_mine = exchange.proposer_id == user.pk
    give, get = exchange.offered, exchange.wanted
    if not is_mine:
        give, get = get, give
    facts = [("You give", give.book.title), ("You get", get.book.title)]
    i_add = exchange.cash if is_mine else -exchange.cash
    if i_add:
        facts.append(("You add" if i_add > 0 else "They add", euro(abs(i_add))))
    if exchange.status == Exchange.Status.PENDING:
        until = timezone.localtime(exchange.expires_at)
        facts.append(("Answer before", f"{until.day} {until:%B}, {until.hour}:{until:%M}"))
    return facts

def _listing_facts(listing):
    return [
        ("Price", euro(listing.price)),
        ("Condition", listing.get_book_condition_display()),
        ("Seller", _seller_text(listing.seller)),
    ]


def _send(email):
    try:
        email.send()
    except (SMTPException, OSError):
        logger.exception("A notification email could not be sent.")


def send_after_commit(notification, headline, quote="", intro=""):
    """
    Sends the email once the change is really saved in the database.
    It is sent in the background, so nobody waits for the mail server.
    """
    def send():
        user, kind = notification.user, notification.kind
        subject_id = notification.about.split(":")[1]
        facts = []

        if kind == Kind.SAVED:
            listing = Listing.objects.select_related("seller").get(pk=subject_id)
            if listing.status == Listing.Status.AVAILABLE:
                facts = _listing_facts(listing)
            elif listing.status != Listing.Status.SOLD:
                return  # already reserved or removed again
        elif kind == Kind.EXCHANGE:
            facts = _exchange_facts(user, Exchange.objects.get(pk=subject_id))
        elif kind in (Kind.ORDER, Kind.REVIEW):
            facts = _order_facts(user, Order.objects.filter(pk=subject_id).first())

        book = notification.book
        background, ink = COVERS.get(tone(book.pk), COVERS["plum"])
        band = BANDS[kind]
        context = {
            "headline": headline,
            "name": user.first_name,
            "intro": intro,
            "quote": quote,
            "facts": facts,
            "action": notification.action,
            "link": settings.SITE_URL + notification.url,
            "settings_link": settings.SITE_URL + reverse("notifications:choices"),
            "reason": REASONS[kind],
            "band": band,
            "title": book.title,
            "author": ", ".join(a.full_name for a in book.authors.all()[:2]),
            "cover": "#ffffff" if background == band else background,
            "ink": ink,
        }
        email = EmailMultiAlternatives(
            subject=" ".join(headline.split()),
            body=render_to_string("notifications/email.txt", context),
            to=[user.email],
        )
        email.attach_alternative(
            render_to_string("notifications/email.html", context), "text/html",
        )
        if settings.EMAIL_IN_BACKGROUND:
            Thread(target=_send, args=[email]).start()
        else:
            _send(email)

    # robust: a problem with an email must never break the page.
    transaction.on_commit(send, robust=True)