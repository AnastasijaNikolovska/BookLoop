from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User
from accounts.services import anonymize_student
from catalog.models import Book, Category, Listing
from catalog.saved import save_listing
from messaging.services import send_message, start_conversation
from orders.services import cancel_order, confirm_order, place_order


@override_settings(EMAIL_IN_BACKGROUND=False, SITE_URL="https://bookloop.test")
class EmailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.university = University.objects.create(name="Test", email_domain="test.mk")
        self.seller, self.buyer, self.saver = map(self.student, ["elena", "marko", "ana"])
        self.listing = Listing.objects.create(
            book=Book.objects.create(
                title="Algebra <I>", category=Category.objects.get(name="Algebra"),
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

    def emails(self, action, *args):
        """Does something and returns {receiver: email} for the emails it sent."""
        mail.outbox.clear()
        with self.captureOnCommitCallbacks(execute=True):
            self.result = action(*args)
        return {email.to[0]: email for email in mail.outbox}

    def choose(self, user, *switches):
        self.client.force_login(user)
        self.client.post(reverse("notifications:choices"), dict.fromkeys(switches, "on"))

    def test_order_emails(self):
        sent = self.emails(place_order, self.buyer, [self.listing.pk])
        self.assertEqual(list(sent), [self.seller.email])
        email = sent[self.seller.email]
        self.assertEqual(email.subject, "Marko T. asked to buy Algebra <I>")
        link = "https://bookloop.test" + reverse("orders:order_detail", args=[self.result.pk])
        html = email.alternatives[0][0]
        for text in (link, "Answer before", "10 €"):
            self.assertIn(text, email.body)
            self.assertIn(text, html)
        self.assertIn("Algebra &lt;I&gt;", html)
        self.assertNotIn("Algebra <I>", html)

        sent = self.emails(confirm_order, self.result.pk, self.seller)
        self.assertEqual(list(sent), [self.buyer.email])

    def test_saved_book_is_available_again(self):
        order = place_order(self.buyer, [self.listing.pk])
        sent = self.emails(cancel_order, order.pk, self.buyer, "No time")
        self.assertEqual(set(sent), {self.seller.email, self.saver.email})
        self.assertIn("available again", sent[self.saver.email].subject)
        self.assertIn("No time", sent[self.seller.email].body)

    def test_no_email_about_a_book_of_a_deleted_student(self):
        place_order(self.buyer, [self.listing.pk])
        sent = self.emails(anonymize_student, self.seller)
        self.assertEqual(list(sent), [self.buyer.email])

    def test_messages_only_if_chosen_and_not_too_often(self):
        chat = start_conversation(self.buyer, self.listing)
        self.assertEqual(self.emails(send_message, chat, self.buyer, "Hello"), {})
        self.choose(self.seller, "MESSAGE-site", "MESSAGE-email")
        sent = self.emails(send_message, chat, self.buyer, "Are you there?")
        self.assertIn("Are you there?", sent[self.seller.email].body)
        self.assertEqual(self.emails(send_message, chat, self.buyer, "Hello?"), {})

    def test_every_combination_of_choices(self):
        for switches, on_site, by_email in [
            (["ORDER-site"], 1, 0), (["ORDER-email"], 0, 1), ([], 0, 0),
        ]:
            self.choose(self.seller, *switches)
            self.seller.notifications.all().delete()
            sent = self.emails(place_order, self.buyer, [self.listing.pk])
            self.assertEqual(self.seller.notifications.count(), on_site, switches)
            self.assertEqual(len(sent), by_email, switches)
            cancel_order(self.result.pk, self.buyer)

    def test_choices_page(self):
        self.client.force_login(self.seller)
        url = reverse("notifications:choices")

        def switches():
            return {
                row["kind"]: (row["on_site"], row["by_email"])
                for row in self.client.get(url).context["rows"]
            }

        self.assertEqual(switches()["ORDER"], (True, True))
        self.assertEqual(switches()["MESSAGE"], (True, False))
        self.choose(self.seller, "MESSAGE-email")
        self.assertEqual(switches()["ORDER"], (False, False))
        self.assertEqual(switches()["MESSAGE"], (False, True))

    def test_a_broken_mail_server_does_not_break_the_order(self):
        with (
            patch("notifications.emails.EmailMultiAlternatives.send", side_effect=OSError),
            self.assertLogs("notifications.emails", "ERROR"),
        ):
            self.emails(place_order, self.buyer, [self.listing.pk])
        self.assertEqual(self.seller.notifications.count(), 1)