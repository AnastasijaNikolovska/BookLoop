from datetime import timedelta

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User
from accounts.services import anonymize_student
from orders.services import complete_order, confirm_order, place_order

from .models import Book, Category, Listing, SavedListing


class SavedBooksTests(TestCase):
    def setUp(self):
        self.university = University.objects.create(name="Test", email_domain="test.mk")
        self.seller, self.buyer, self.other = map(self.student, ["elena", "marko", "ana"])
        self.listing = self.sell("Linear Algebra", "Algebra")
        self.shelf = reverse("catalog:saved_books")
        self.client.force_login(self.buyer)

    def student(self, name):
        return User.objects.create_user(
            email=f"{name}@test.mk", password="Xk29!sdfgh", first_name=name.title(),
            last_name="Test", student_index=name, university=self.university,
            email_verified_at=timezone.now(),
        )

    def sell(self, title, subject, price=10):
        book = Book.objects.create(title=title, category=Category.objects.get(name=subject))
        return Listing.objects.create(
            book=book, seller=self.seller, price=price, book_condition="GOOD",
        )

    def save(self, saved="1", listing=None, accept="application/json", **data):
        url = reverse("catalog:save_book", args=[(listing or self.listing).pk])
        return self.client.post(url, {"saved": saved, **data}, headers={"Accept": accept})

    def test_save_twice_and_remove(self):
        self.assertEqual(self.save().json()["count"], 1)
        self.assertEqual(self.save().json()["count"], 1)
        self.assertContains(self.client.get(self.shelf), "Linear Algebra")
        self.assertEqual(self.save("0").json()["count"], 0)
        self.assertEqual(self.save("0").json()["count"], 0)
        self.assertEqual(self.client.get(self.shelf).context["shelf"], [])

    def test_the_database_refuses_duplicates(self):
        self.save()
        with self.assertRaises(IntegrityError), transaction.atomic():
            SavedListing.objects.create(user=self.buyer, listing=self.listing, price=1)

    def test_own_or_sold_book_cannot_be_saved(self):
        self.client.force_login(self.seller)
        self.assertEqual(self.save().status_code, 400)
        self.client.force_login(self.buyer)
        Listing.objects.update(status="SOLD")
        self.assertEqual(self.save().status_code, 400)
        self.assertFalse(SavedListing.objects.exists())

    def test_only_logged_in_students_and_only_with_the_button(self):
        url = reverse("catalog:save_book", args=[self.listing.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertRedirects(self.save(), f"{reverse('accounts:login')}?next={url}")
        self.assertContains(self.client.get(reverse("catalog:marketplace")), "Log in to save")

    def test_without_javascript(self):
        browse = reverse("catalog:marketplace")
        self.assertRedirects(self.save(accept="text/html", next=browse), browse)
        response = self.save(accept="text/html", next="https://evil.example/")
        self.assertRedirects(response, self.shelf)

    def test_a_removed_book_comes_back_as_it_was(self):
        self.save()
        SavedListing.objects.update(price=15, created_at=timezone.now() - timedelta(days=3))
        self.save("0")
        self.save("1")
        self.assertContains(self.client.get(self.shelf), "5 € cheaper than when you saved it")

    def test_the_shelf_shows_what_happened(self):
        def note(user):
            self.client.force_login(user)
            return self.client.get(self.shelf).context["shelf"][0].note

        for user in (self.buyer, self.other):
            self.client.force_login(user)
            self.save()
        self.assertEqual(note(self.buyer), "Saved today")
        Listing.objects.update(price=12)
        self.assertEqual(note(self.buyer), "2 € more than when you saved it")

        order = place_order(self.buyer, [self.listing.pk])
        self.assertEqual(note(self.buyer), "You asked to buy it")
        self.assertEqual(note(self.other), "Someone has asked to buy it")

        confirm_order(order.pk, self.seller)
        complete_order(order.pk, self.buyer)
        self.assertEqual(note(self.buyer), "You bought it")
        self.assertIn("Sold on", note(self.other))

        Listing.objects.update(status="REMOVED")
        self.assertEqual(note(self.other), "The seller took it off BookLoop")

    def test_picked_for_you(self):
        home = reverse("home")
        self.sell("Group Theory", "Algebra")
        self.assertNotContains(self.client.get(home), "Picked for you")
        self.save()
        response = self.client.get(home)
        self.assertContains(response, "Because you saved Linear Algebra")
        titles = [c["listing"].book.title for c in response.context["picked"]["cards"]]
        self.assertEqual(titles, ["Group Theory"])

    def test_deleted_account_has_no_saved_books(self):
        self.save()
        anonymize_student(self.buyer)
        self.assertFalse(SavedListing.objects.exists())