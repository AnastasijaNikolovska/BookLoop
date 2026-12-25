from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User

from .models import Author, Book, BookAuthor, Category, Listing
from .similar import similar_books


class SimilarBooksTests(TestCase):
    def setUp(self):
        self.university = University.objects.create(name="Test", email_domain="test.mk")
        self.seller, self.buyer = self.student("elena"), self.student("marko")
        self.petrova = Author.objects.create(first_name="Ana", last_name="Petrova")
        self.kostov = Author.objects.create(first_name="Riste", last_name="Kostov")
        self.listing = self.sell(
            "Linear Algebra", "Algebra", self.petrova,
            edition="2nd edition", publication_year=2015,
        )

    def student(self, name):
        return User.objects.create_user(
            email=f"{name}@test.mk", password="Xk29!sdfgh", first_name=name.title(),
            last_name="Test", student_index=name, university=self.university,
            email_verified_at=timezone.now(),
        )

    def sell(self, title, subject, author=None, price=10, seller=None, **book):
        book = Book.objects.create(
            title=title, category=Category.objects.get(name=subject), **book,
        )
        if author:
            BookAuthor.objects.create(book=book, author=author)
        return self.copy(book, price, seller)

    def copy(self, book, price, seller=None):
        return Listing.objects.create(
            book=book, seller=seller or self.seller, price=price, book_condition="GOOD",
        )

    def similar(self, listing=None, viewer=None):
        groups = similar_books(listing or self.listing, viewer or AnonymousUser())
        return {
            g["name"]: [(c["listing"].book.title, c["why"]) for c in g["cards"]]
            for g in groups
        }

    def test_editions(self):
        self.sell("linear algebra", "Algebra", self.petrova, 5, edition="1st edition", publication_year=2010)
        self.sell("Linear Algebra", "Algebra", self.petrova, 12.5, edition="3rd edition")
        self.sell("Linear Algebra", "Algebra", self.kostov, edition="1st")
        found = self.similar()
        self.assertCountEqual(found["Other editions"], [
            ("linear algebra", "Older edition, 5 € less"),
            ("Linear Algebra", "Newer edition, 2.50 € more"),
        ])
        # The same title by somebody else is a different book.
        self.assertEqual(found["Similar title"], [("Linear Algebra", "Similar title")])

    def test_author_title_subject_and_related_subject(self):
        self.sell("History of Skopje", "History", self.petrova)
        self.sell("Algebra for Engineers", "Civil engineering")
        self.sell("Group Theory", "Algebra")
        self.sell("Integrals", "Calculus")
        self.sell("Criminal Law", "Criminal law")
        found = self.similar()
        self.assertEqual(found["Same author"], [("History of Skopje", "Same author")])
        self.assertEqual(found["Similar title"], [("Algebra for Engineers", "Similar title")])
        self.assertEqual(found["Same subject"], [("Group Theory", "Same subject")])
        self.assertEqual(found["Related subjects"], [("Integrals", "Related: Calculus")])
        self.assertEqual(len(found["Best matches"]), 4)

    def test_other_copies_cheapest_first(self):
        self.copy(self.listing.book, 12)
        self.copy(self.listing.book, 8)
        self.assertEqual(self.similar()["Other copies"], [
            ("Linear Algebra", "Same book, 2 € less"),
            ("Linear Algebra", "Same book, 2 € more"),
        ])

    def test_common_words_do_not_count(self):
        first = self.sell("Introduction to Law", "Law")
        self.sell("Introduction to Nursing", "Nursing")
        self.assertEqual(self.similar(first), {})

    def test_books_without_a_subject(self):
        fish = self.sell("Fish", "Other subjects", suggested_subject="Marine biology")
        self.sell("Chess", "Other subjects")
        self.assertEqual(self.similar(fish), {})
        self.sell("Whales", "Other subjects", suggested_subject="marine biology")
        self.assertEqual(self.similar(fish)["Same subject"], [("Whales", "Same subject")])

    def test_only_books_the_student_can_buy(self):
        mine = self.sell("Group Theory", "Algebra", seller=self.buyer)
        self.assertEqual(self.similar(viewer=self.buyer), {})
        self.assertIn("Same subject", self.similar())
        Listing.objects.filter(pk=mine.pk).update(status="RESERVED")
        self.assertEqual(self.similar(), {})

    def test_book_page(self):
        url = reverse("catalog:listing_detail", args=[self.listing.pk])
        self.assertNotContains(self.client.get(url), "Similar books")
        self.sell("Group Theory", "Algebra")
        Listing.objects.filter(pk=self.listing.pk).update(status="RESERVED")
        response = self.client.get(url)
        self.assertContains(response, "Similar books")
        self.assertContains(response, "Group Theory")
        self.assertContains(response, 'href="#similar"')