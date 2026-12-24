from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User

from .models import Book, Category, Listing
from .templatetags.bookloop import motif


class SubjectTests(TestCase):
    def setUp(self):
        self.elena = User.objects.create_user(
            email="elena@test.mk", password="Xk29!sdfgh",
            first_name="Elena", last_name="Test", student_index="1",
            university=University.objects.create(name="Test", email_domain="test.mk"),
            email_verified_at=timezone.now(), is_staff=True, is_superuser=True,
        )
        self.client.force_login(self.elena)
        self.other = Category.objects.get(name=Category.OTHER)
        self.algebra = Category.objects.get(name="Algebra")

    def sell(self, title, category, suggestion=""):
        return self.client.post(reverse("catalog:create_listing"), {
            "book_choice": "new", "title": title, "authors": "Ana Petrova",
            "category": category, "suggested_subject": suggestion,
            "price": "5", "book_condition": "GOOD",
        })

    def test_every_subject_has_an_area_and_a_drawing(self):
        subjects = Category.objects.exclude(parent=None)
        self.assertGreater(subjects.count(), 90)
        self.assertEqual([s.name for s in subjects if motif(s) == "dots"], [])

    def test_sell_a_book_with_a_subject(self):
        self.sell("Algebra I", self.algebra.pk, "Ignored")
        book = Book.objects.get()
        self.assertEqual((book.category, book.suggested_subject), (self.algebra, ""))

    def test_subject_is_required(self):
        self.assertContains(self.sell("Algebra I", ""), "Choose a subject.")
        self.assertFalse(Book.objects.exists())

    def test_the_same_book_is_not_added_twice(self):
        self.sell("Algebra I", self.algebra.pk)
        response = self.sell("algebra i", self.algebra.pk)
        self.assertContains(response, "This book is already on BookLoop")
        self.assertEqual(Book.objects.count(), 1)

    def test_suggested_subject_moves_the_books(self):
        self.sell("Fish", self.other.pk, " Marine  biology ")
        self.sell("Whales", self.other.pk, "marine biology")
        fish = Book.objects.get(title="Fish")
        self.assertEqual((fish.category, fish.suggested_subject), (self.other, "Marine biology"))
        self.assertContains(self.client.get(reverse("catalog:marketplace")), "Whales")

        self.client.post(reverse("admin:catalog_category_add"), {
            "name": "Marine biology",
            "parent": Category.objects.get(name="Natural sciences").pk,
        })
        marine = Category.objects.get(name="Marine biology")
        self.assertEqual(marine.books.count(), 2)

    def test_suggestion_that_already_exists(self):
        self.sell("Algebra I", self.other.pk, "algebra")
        self.assertEqual(Book.objects.get().category, self.algebra)

    def test_an_area_shows_the_books_of_its_subjects(self):
        self.sell("Algebra I", self.algebra.pk)
        url = reverse("catalog:marketplace")
        law = Category.objects.get(name="Law")
        for category, visible in [
            (self.algebra, True), (self.algebra.parent, True),
            (law, False), (law.parent, False),
        ]:
            response = self.client.get(url, {"category": category.pk})
            self.assertEqual("Algebra I" in response.content.decode(), visible)

    def test_a_subject_cannot_hold_other_subjects(self):
        response = self.client.post(reverse("admin:catalog_category_add"), {
            "name": "Group theory", "parent": self.algebra.pk,
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Category.objects.filter(name="Group theory").exists())