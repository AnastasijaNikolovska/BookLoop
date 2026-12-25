from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User
from accounts.services import anonymize_student
from catalog.models import Book, Category, Listing
from catalog.saved import save_listing
from messaging.services import send_message, start_conversation
from orders.models import Order
from orders.services import (
    cancel_order,
    complete_order,
    confirm_order,
    create_review,
    expire_pending_orders,
    place_order,
)


class NotificationTests(TestCase):
    def setUp(self):
        self.university = University.objects.create(name="Test", email_domain="test.mk")
        self.seller, self.buyer, self.saver = map(self.student, ["elena", "marko", "ana"])
        self.listing = Listing.objects.create(
            book=Book.objects.create(
                title="Algebra I", category=Category.objects.get(name="Algebra"),
            ),
            seller=self.seller, price=10, book_condition="GOOD",
        )
        save_listing(self.saver, self.listing)

    def student(self, name):
        return User.objects.create_user(
            email=f"{name}@test.mk", password="Xk29!sdfgh", first_name=name.title(),
            last_name="Test", student_index=name, university=self.university,
            email_verified_at=timezone.now(),
        )

    def news(self, user):
        """New notifications of this student, oldest first. They become read."""
        unread = user.notifications.filter(read_at__isnull=True).order_by("pk")
        texts = [notification.message for notification in unread]
        unread.update(read_at=timezone.now())
        return texts

    def test_order_from_request_to_review(self):
        order = place_order(self.buyer, [self.listing.pk])
        self.assertEqual(self.news(self.seller), ["Marko T. asked to buy Algebra I"])
        self.assertEqual(self.news(self.buyer), [])

        confirm_order(order.pk, self.seller)
        self.assertEqual(self.news(self.buyer), ["Elena T. confirmed your order for Algebra I"])

        complete_order(order.pk, self.buyer)
        self.assertEqual(self.news(self.seller), ["Marko T. marked the order for Algebra I as completed"])
        self.assertEqual(self.news(self.saver), ["Algebra I, which you saved, was sold"])

        create_review(order.pk, self.buyer, 5)
        self.assertEqual(self.news(self.seller), ["Marko T. gave you 5 out of 5 for Algebra I"])
        self.assertEqual(self.news(self.buyer), [])

    def test_cancelled_order(self):
        order = place_order(self.buyer, [self.listing.pk])
        self.news(self.seller)
        cancel_order(order.pk, self.buyer, "Found it cheaper")
        self.assertEqual(self.news(self.seller), [
            "Marko T. cancelled the order for Algebra I: “Found it cheaper”",
        ])
        self.assertEqual(self.news(self.saver), ["Algebra I, which you saved, is available again"])
        self.assertEqual(self.news(self.buyer), [])

    def test_expired_order(self):
        order = place_order(self.buyer, [self.listing.pk])
        self.news(self.seller)
        long_ago = timezone.now() - timedelta(days=3)
        Order.objects.filter(pk=order.pk).update(
            order_date=long_ago, expires_at=long_ago + timedelta(days=2),
        )
        expire_pending_orders()
        self.assertIn("not confirmed in 48 hours", self.news(self.buyer)[0])
        self.assertIn("didn't answer Marko T.", self.news(self.seller)[0])
        self.assertEqual(len(self.news(self.saver)), 1)

    def test_messages_in_one_conversation_are_one_notification(self):
        chat = start_conversation(self.buyer, self.listing)
        send_message(chat, self.buyer, "Hello")
        send_message(chat, self.buyer, "Is it still on sale?")
        self.assertEqual(self.seller.notifications.count(), 1)
        self.client.force_login(self.seller)
        self.client.get(reverse("messaging:conversation_detail", args=[chat.pk]))
        self.assertEqual(self.news(self.seller), [])
        send_message(chat, self.seller, "Yes")
        self.assertEqual(self.news(self.buyer), ["Elena T. sent you a message: “Yes”"])

    def test_only_a_lower_price_is_news(self):
        self.client.force_login(self.seller)
        url = reverse("catalog:edit_listing", args=[self.listing.pk])
        for price, expected in [
            ("12", []),
            ("9.50", ["Algebra I, which you saved, is now 2.50 € cheaper"]),
            ("9.50", []),
        ]:
            self.client.post(url, {"price": price, "book_condition": "GOOD", "description": ""})
            self.assertEqual(self.news(self.saver), expected)

    def test_marked_as_sold(self):
        self.client.force_login(self.seller)
        self.client.post(reverse("catalog:mark_listing_as_sold", args=[self.listing.pk]))
        self.assertEqual(self.news(self.saver), ["Algebra I, which you saved, was sold"])

    def test_counter_history_and_reading(self):
        first = place_order(self.buyer, [self.listing.pk])
        cancel_order(first.pk, self.buyer)
        self.client.force_login(self.seller)
        page = reverse("notifications:list")
        response = self.client.get(page)
        self.assertEqual(response.context["nav_counts"]["notifications"], 2)
        self.assertContains(response, "asked to buy Algebra I")

        # Opening one goes to the order, and the order page marks the rest.
        newest = self.seller.notifications.first()
        self.assertRedirects(
            self.client.get(reverse("notifications:open", args=[newest.pk])),
            reverse("orders:order_detail", args=[first.pk]),
        )
        response = self.client.get(page)
        self.assertEqual(response.context["nav_counts"]["notifications"], 0)
        self.assertContains(response, "asked to buy Algebra I")

    def test_mark_as_read(self):
        order = place_order(self.buyer, [self.listing.pk])
        cancel_order(order.pk, self.buyer)
        self.client.force_login(self.seller)
        url = reverse("notifications:read")
        json = {"Accept": "application/json"}
        one = {"notification": self.seller.notifications.first().pk}
        self.assertEqual(self.client.post(url, one, headers=json).json(), {"unread": 1})
        self.assertEqual(self.client.post(url, headers=json).json(), {"unread": 0})

    def test_other_students_notifications_are_private(self):
        place_order(self.buyer, [self.listing.pk])
        theirs = self.seller.notifications.get()
        self.client.force_login(self.buyer)
        self.assertEqual(self.client.get(reverse("notifications:open", args=[theirs.pk])).status_code, 404)
        self.client.post(reverse("notifications:read"), {"notification": theirs.pk})
        self.client.post(reverse("notifications:read"))
        self.assertEqual(len(self.news(self.seller)), 1)

    def test_deleted_account(self):
        chat = start_conversation(self.buyer, self.listing)
        send_message(chat, self.seller, "My number is 070 123 456")
        place_order(self.buyer, [self.listing.pk])
        anonymize_student(self.seller)
        news = self.news(self.buyer)
        self.assertEqual(news[0], "Deleted student sent you a message")
        self.assertIn("Deleted student cancelled the order", news[1])
        self.assertEqual(self.news(self.saver), [])
        self.assertFalse(self.seller.notifications.exists())