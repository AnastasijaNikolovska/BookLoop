from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User
from accounts.services import anonymize_student, block_student
from catalog.models import Book, Category, Listing
from catalog.saved import save_listing, saved_shelf
from orders.services import place_order

from .models import Exchange
from .services import (
    accept_exchange,
    close_exchange,
    complete_exchange,
    expire_pending_exchanges,
    propose_exchange,
)


class ExchangeTests(TestCase):
    def setUp(self):
        self.university = University.objects.create(name="Test", email_domain="test.mk")
        self.elena, self.marko, self.ana = map(self.student, ["elena", "marko", "ana"])
        self.wanted = self.sell(self.elena, "Databases", 18, deal="BOTH", wishes="Calculus")
        self.offered = self.sell(self.marko, "Calculus", 10)

    def student(self, name):
        return User.objects.create_user(
            email=f"{name}@test.mk", password="Xk29!sdfgh", first_name=name.title(),
            last_name="Test", student_index=name, university=self.university,
            email_verified_at=timezone.now(),
        )

    def sell(self, seller, title, price, **fields):
        book = Book.objects.create(title=title, category=Category.objects.get(name="Law"))
        return Listing.objects.create(
            book=book, seller=seller, price=price, book_condition="GOOD", **fields,
        )

    def propose(self, cash=8, **fields):
        return propose_exchange(self.marko, self.wanted.pk, self.offered.pk, cash, **fields)

    def statuses(self):
        return [
            Listing.objects.get(pk=listing.pk).status
            for listing in (self.wanted, self.offered)
        ]

    def last_news(self, user):
        return user.notifications.first().message

    def test_the_whole_exchange(self):
        exchange = self.propose(message="Swap?")
        self.assertEqual(self.statuses(), ["RESERVED", "RESERVED"])
        self.assertEqual(
            self.last_news(self.elena),
            "Marko T. wants to swap Calculus for your Databases: “Swap?”",
        )
        accept_exchange(exchange.pk, self.elena)
        self.assertEqual(
            self.last_news(self.marko), "Elena T. will swap Databases for your Calculus",
        )
        complete_exchange(exchange.pk, self.marko)
        self.assertEqual(self.statuses(), ["SOLD", "SOLD"])
        with self.assertRaises(ValidationError):
            close_exchange(exchange.pk, self.marko)

    def test_decline_and_take_back(self):
        exchange = close_exchange(self.propose().pk, self.elena, "No, sorry")
        self.assertEqual(exchange.status, "DECLINED")
        self.assertEqual(self.statuses(), ["AVAILABLE", "AVAILABLE"])
        self.assertIn(
            "declined the exchange for Databases: “No, sorry”", self.last_news(self.marko),
        )
        exchange = close_exchange(self.propose().pk, self.marko)
        self.assertEqual(exchange.status, "CANCELLED")
        self.assertEqual(self.statuses(), ["AVAILABLE", "AVAILABLE"])

    def test_offer_ends_after_48_hours(self):
        exchange = self.propose()
        self.assertEqual(expire_pending_exchanges(), 0)
        Exchange.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        with self.assertRaises(ValidationError):
            accept_exchange(exchange.pk, self.elena)
        self.assertEqual(expire_pending_exchanges(), 1)
        self.assertEqual(self.statuses(), ["AVAILABLE", "AVAILABLE"])
        self.assertIn("didn't answer in 48 hours", self.last_news(self.marko))

    def test_reserved_books_are_locked(self):
        self.propose()
        with self.assertRaises(ValidationError):
            place_order(self.ana, [self.wanted.pk])
        with self.assertRaises(ValidationError):
            self.propose()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Exchange.objects.create(
                proposer=self.ana, receiver=self.elena, wanted=self.wanted,
                offered=self.sell(self.ana, "Other", 5),
            )
        self.client.force_login(self.marko)
        self.client.post(reverse("catalog:remove_listing", args=[self.offered.pk]))
        self.assertEqual(self.statuses(), ["RESERVED", "RESERVED"])
        self.assertContains(
            self.client.get(reverse("catalog:my_listings")), "See the exchange",
        )

    def test_offers_that_are_not_allowed(self):
        only_money = self.sell(self.elena, "Physics", 10)
        mine = self.sell(self.marko, "Biology", 10, deal="SWAP")
        for wanted, offered, cash in [
            (only_money, self.offered, 0),      # not open to exchange
            (mine, self.offered, 0),            # own book
            (self.wanted, only_money, 0),       # somebody else's book
            (self.wanted, self.offered, 18.5),  # more than the book costs
            (self.wanted, self.offered, -10.5),
        ]:
            with self.assertRaises(ValidationError):
                propose_exchange(self.marko, wanted.pk, offered.pk, cash)
        block_student(self.elena, self.marko)
        with self.assertRaises(ValidationError):
            self.propose()
        self.assertFalse(Exchange.objects.exists())

    def test_only_the_right_student_can_answer(self):
        exchange = self.propose()
        for student in (self.marko, self.ana):
            with self.assertRaises(ValidationError):
                accept_exchange(exchange.pk, student)
        with self.assertRaises(ValidationError):
            close_exchange(exchange.pk, self.ana)
        self.client.force_login(self.ana)
        page = reverse("exchanges:detail", args=[exchange.pk])
        self.assertEqual(self.client.get(page).status_code, 404)

    def test_exchange_only_book_cannot_be_bought(self):
        Listing.objects.filter(pk=self.wanted.pk).update(deal="SWAP")
        with self.assertRaises(ValidationError):
            place_order(self.marko, [self.wanted.pk])
        self.client.force_login(self.marko)
        response = self.client.get(
            reverse("catalog:listing_detail", args=[self.wanted.pk]),
        )
        self.assertContains(response, reverse("exchanges:propose", args=[self.wanted.pk]))
        self.assertNotContains(response, reverse("orders:place_order"))

    def test_pages(self):
        self.client.force_login(self.marko)
        url = reverse("exchanges:propose", args=[self.wanted.pk])
        response = self.client.get(url)
        self.assertTrue(response.context["shelf"][0].is_wished)
        response = self.client.post(url, {"cash": "0"})
        self.assertIn("offered", response.context["form"].errors)
        response = self.client.post(
            url, {"offered": self.offered.pk, "cash": "8", "message": "Hi"}, follow=True,
        )
        self.assertEqual(response.context["exchange"].cash_long, "You add 8 €")

        self.client.force_login(self.elena)
        response = self.client.get(reverse("exchanges:list"))
        self.assertEqual(response.context["exchanges"][0].cash_long, "Marko adds 8 €")
        self.assertEqual(response.context["nav_counts"]["exchanges"], 1)
        exchange = Exchange.objects.get()
        for action, title in [("accept", "It is a swap!"), ("complete", "Swapped with Marko")]:
            response = self.client.post(
                reverse(f"exchanges:{action}", args=[exchange.pk]), follow=True,
            )
            self.assertEqual(response.context["exchange"].title, title)

    def test_deal_when_selling(self):
        self.client.force_login(self.elena)
        url = reverse("catalog:edit_listing", args=[self.wanted.pk])
        data = {"price": "18", "book_condition": "GOOD", "wishes": "Law"}
        for deal, wishes in [("SWAP", "Law"), ("MONEY", "")]:
            self.client.post(url, {**data, "deal": deal})
            self.wanted.refresh_from_db()
            self.assertEqual((self.wanted.deal, self.wanted.wishes), (deal, wishes))

    def test_saved_shelf_and_deleted_account(self):
        for student in (self.marko, self.ana):
            save_listing(student, self.wanted)
        self.propose(message="My number is 070 123 456")
        self.assertEqual(
            saved_shelf(self.marko)["shelf"][0].note, "You offered a book for it",
        )
        anonymize_student(self.marko)
        exchange = Exchange.objects.get()
        self.assertEqual((exchange.status, exchange.message), ("CANCELLED", ""))
        self.assertEqual(self.statuses(), ["AVAILABLE", "REMOVED"])
        self.assertIn("Deleted student cancelled", self.last_news(self.elena))
        self.assertEqual(
            self.last_news(self.ana), "Databases, which you saved, is available again",
        )