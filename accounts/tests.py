import re
from datetime import timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Book, Listing
from messaging.models import Conversation
from orders.services import confirm_order, place_order

from .models import EmailVerificationToken, StudentBlock, University, User

PASSWORD = "Xk29!sdfgh"
NEW_PASSWORD = "Qw71?mnbvc"


class AccountTests(TestCase):
    def setUp(self):
        self.university = University.objects.create(
            name="Test University", email_domain="test.mk",
        )
        self.elena = self.student("elena")
        self.marko = self.student("marko")

    def student(self, name, verified=True):
        return User.objects.create_user(
            email=f"{name}@test.mk", password=PASSWORD,
            first_name=name.title(), last_name="Test",
            university=self.university, student_index=name,
            is_active=verified,
            email_verified_at=timezone.now() if verified else None,
        )

    def link_in_email(self):
        return re.search(r"http://testserver(/\S+)", mail.outbox[-1].body).group(1)

    def test_password_reset(self):
        self.client.post(reverse("accounts:password_reset"), {"email": self.elena.email})
        self.assertIn("Hello Elena", mail.outbox[0].body)
        link = self.link_in_email()
        page = self.client.get(link, follow=True)
        self.client.post(page.redirect_chain[-1][0], {
            "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        })
        self.assertTrue(self.client.login(email=self.elena.email, password=NEW_PASSWORD))
        self.client.logout()
        self.assertContains(self.client.get(link, follow=True), "work any more")

    def test_password_reset_does_not_reveal_accounts(self):
        answers = [
            self.client.post(
                reverse("accounts:password_reset"), {"email": email}, follow=True,
            ).content
            for email in (self.elena.email, "nobody@test.mk")
        ]
        self.assertEqual(*answers)
        self.assertEqual(len(mail.outbox), 1)

    def test_change_password(self):
        self.client.force_login(self.elena)
        response = self.client.post(reverse("accounts:password_change"), {
            "old_password": PASSWORD,
            "new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD,
        }, follow=True)
        self.assertContains(response, "Your new password is saved")
        self.elena.refresh_from_db()
        self.assertTrue(self.elena.check_password(NEW_PASSWORD))

    def test_new_verification_email(self):
        iva = self.student("iva", verified=False)
        url = reverse("accounts:resend_verification")
        for _ in range(2):  # the second one comes too soon
            self.client.post(url, {"email": iva.email})
        self.assertEqual(len(mail.outbox), 1)
        self.client.get(self.link_in_email())
        iva.refresh_from_db()
        self.assertTrue(iva.is_active and iva.is_email_verified)

        EmailVerificationToken.objects.update(
            created_at=timezone.now() - timedelta(hours=1),
        )
        for email in (iva.email, "nobody@test.mk"):
            self.client.post(url, {"email": email})
        self.assertEqual(len(mail.outbox), 1)

    def test_edit_profile(self):
        self.client.force_login(self.elena)
        url = reverse("accounts:profile")
        self.client.post(url, {
            "first_name": "Lena", "last_name": "New", "phone_number": "+389 70 123 456",
            "is_staff": "on", "email": "hacker@test.mk",
        })
        self.elena.refresh_from_db()
        self.assertEqual(self.elena.get_full_name(), "Lena New")
        self.assertEqual(self.elena.email, "elena@test.mk")
        self.assertFalse(self.elena.is_staff)
        response = self.client.post(url, {
            "first_name": "", "last_name": "New", "phone_number": "call me",
        })
        self.assertContains(response, "This field is required")
        self.assertContains(response, "Enter a phone number")

    def test_phone_is_shown_only_after_confirmation(self):
        User.objects.filter(pk=self.elena.pk).update(
            phone_number="070123456", share_phone_after_confirmation=True,
        )
        listing = Listing.objects.create(
            book=Book.objects.create(title="Algebra"), seller=self.elena,
            price=5, book_condition="GOOD",
        )
        order = place_order(self.marko, [listing.pk])
        self.client.force_login(self.marko)
        url = reverse("orders:order_detail", args=[order.pk])
        self.assertNotContains(self.client.get(url), "070123456")
        confirm_order(order.pk, self.elena)
        self.assertContains(self.client.get(url), "070123456")

    def test_block_and_unblock(self):
        listing = Listing.objects.create(
            book=Book.objects.create(title="Algebra"), seller=self.elena,
            price=5, book_condition="GOOD",
        )
        chat = Conversation.objects.create(listing=listing, buyer=self.marko)
        chat_url = reverse("messaging:conversation_detail", args=[chat.pk])
        self.client.force_login(self.elena)
        self.assertContains(self.client.get(chat_url), "data-chat")
        response = self.client.post(
            reverse("accounts:block", args=[self.marko.pk]), follow=True,
        )
        self.assertContains(response, "Marko T.")
        self.assertNotContains(self.client.get(chat_url), "data-chat")
        self.client.post(reverse("accounts:unblock", args=[self.marko.pk]))
        self.assertFalse(StudentBlock.objects.exists())
        self.client.post(reverse("accounts:block", args=[self.elena.pk]))
        self.assertFalse(StudentBlock.objects.exists())