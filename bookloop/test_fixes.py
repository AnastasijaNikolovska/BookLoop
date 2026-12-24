"""Tests for bugs that were found and fixed."""
from datetime import timedelta
from smtplib import SMTPException
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Report, StudentBlock, University, User
from catalog.models import Book, Listing
from messaging.models import Conversation, Message
from orders.models import Order
from orders.services import complete_order, confirm_order, place_order


class FixTests(TestCase):
    def setUp(self):
        cache.clear()
        self.university = University.objects.create(
            name="Test University", email_domain="test.mk",
        )
        self.seller = self.student("elena")
        self.buyer = self.student("marko")
        self.other = self.student("ana")
        self.listing = Listing.objects.create(
            book=Book.objects.create(title="Linear Algebra"),
            seller=self.seller, price=12, book_condition="GOOD",
        )

    def student(self, name):
        return User.objects.create_user(
            email=f"{name}@test.mk", password="Xk29!sdfgh",
            first_name=name.title(), last_name="Test",
            university=self.university, student_index=name,
            email_verified_at=timezone.now(),
        )

    def post(self, user, name, *args, **data):
        self.client.force_login(user)
        return self.client.post(reverse(name, args=args), data, follow=True)

    def listing_status(self):
        self.listing.refresh_from_db()
        return self.listing.status

    # Messages

    def test_blocked_students_cannot_send_messages(self):
        chat = Conversation.objects.create(listing=self.listing, buyer=self.buyer)
        StudentBlock.objects.create(blocker=self.seller, blocked=self.buyer)
        for user in (self.buyer, self.seller):
            response = self.post(user, "messaging:conversation_detail", chat.pk, text="Hi")
            self.assertContains(response, "Messaging is not possible")
        self.assertEqual(Message.objects.count(), 0)

    def test_blocked_student_cannot_start_a_conversation(self):
        StudentBlock.objects.create(blocker=self.seller, blocked=self.buyer)
        response = self.post(self.buyer, "messaging:start_conversation", self.listing.pk)
        self.assertContains(response, "Conversations are not possible")
        self.assertEqual(Conversation.objects.count(), 0)

    def test_conversation_starts_only_with_the_button(self):
        self.client.force_login(self.buyer)
        url = reverse("messaging:start_conversation", args=[self.listing.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.post(self.buyer, "messaging:start_conversation", self.listing.pk)
        self.assertEqual(Conversation.objects.count(), 1)

    # Orders

    def test_expired_order_is_cancelled_by_itself(self):
        order = place_order(self.buyer, [self.listing.pk])
        now = timezone.now()
        Order.objects.filter(pk=order.pk).update(
            order_date=now - timedelta(days=3), expires_at=now - timedelta(days=1),
        )
        self.client.get(reverse("home"))
        order.refresh_from_db()
        self.assertEqual(order.status, "CANCELLED")
        self.assertEqual(self.listing_status(), "AVAILABLE")

    def test_reserved_listing_cannot_be_changed(self):
        order = place_order(self.buyer, [self.listing.pk])
        for name in ("mark_listing_as_sold", "remove_listing", "edit_listing"):
            self.post(
                self.seller, f"catalog:{name}", self.listing.pk,
                price=99, book_condition="NEW",
            )
        self.assertEqual(self.listing_status(), "RESERVED")
        self.assertEqual(self.listing.price, 12)
        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)
        self.assertEqual(self.listing_status(), "SOLD")

    def test_who_can_open_a_book_page(self):
        def status(user):
            self.client.force_login(user)
            url = reverse("catalog:listing_detail", args=[self.listing.pk])
            return self.client.get(url).status_code

        order = place_order(self.buyer, [self.listing.pk])
        self.client.force_login(self.other)
        response = self.client.get(
            reverse("catalog:listing_detail", args=[self.listing.pk])
        )
        self.assertContains(response, "This book is reserved")
        self.assertNotContains(response, "Request to buy")
        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)
        self.assertEqual(status(self.buyer), 200)
        self.assertEqual(status(self.seller), 200)
        self.assertEqual(status(self.other), 404)

    def test_strange_numbers_do_not_crash(self):
        self.assertEqual(
            self.post(self.buyer, "orders:place_order", listing_ids="²").status_code, 200,
        )
        order = place_order(self.buyer, [self.listing.pk])
        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)
        response = self.post(self.buyer, "orders:create_review", order.pk, rating="²")
        self.assertContains(response, "Please select a valid rating")

    # Accounts

    def register(self, **changes):
        data = {
            "first_name": "Iva", "last_name": "Markova", "email": "iva@test.mk",
            "university": self.university.pk, "student_index": "77",
            "password1": "Xk29!sdfgh", "password2": "Xk29!sdfgh", **changes,
        }
        return self.client.post(reverse("accounts:register"), data)

    def test_failed_email_does_not_crash_or_leave_an_account(self):
        with (
            patch("accounts.views.send_mail", side_effect=SMTPException),
            self.assertLogs("accounts.views", level="ERROR"),
        ):
            response = self.register()
        self.assertContains(response, "send the verification email")
        self.assertFalse(User.objects.filter(email="iva@test.mk").exists())
        self.assertEqual(self.register().status_code, 302)

    def test_name_is_required(self):
        self.assertContains(self.register(first_name=""), "This field is required")

    def test_same_listing_is_reported_once(self):
        for _ in range(2):
            response = self.post(
                self.buyer, "accounts:create_report", self.listing.pk, reason="SPAM",
            )
        self.assertContains(response, "already reported")
        self.assertEqual(Report.objects.count(), 1)
        self.post(self.other, "accounts:create_report", self.listing.pk, reason="SPAM")
        self.assertEqual(Report.objects.count(), 2)