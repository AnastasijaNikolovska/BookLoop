from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import University, User

from .models import Author, Book, BookAuthor, Category, Listing, Publisher


class FilterTests(TestCase):
    def setUp(self):
        self.url = reverse("catalog:marketplace")
        self.seller = User.objects.create_user(
            email="elena@test.mk", password="Xk29!sdfgh",
            first_name="Elena", last_name="Test", student_index="1",
            university=University.objects.create(name="Test", email_domain="test.mk"),
            email_verified_at=timezone.now(),
        )
        self.pearson = Publisher.objects.create(name="Pearson")
        self.martin = Author.objects.create(first_name="Robert", last_name="Martin")
        self.sell("Clean Code", 20, "NEW", "Programming", self.martin,
                  publisher=self.pearson, isbn="9780132350884")
        self.sell("Clean Water", 8, "GOOD", "Ecology",
                  Author.objects.create(first_name="Robert", last_name="Brown"))
        self.sell("Databases", 12, "GOOD", "Databases")

    def sell(self, title, price, condition, subject, author=None, **book):
        book = Book.objects.create(
            title=title, category=Category.objects.get(name=subject), **book,
        )
        if author:
            BookAuthor.objects.create(book=book, author=author)
        return Listing.objects.create(
            book=book, seller=self.seller, price=price, book_condition=condition,
        )

    def titles(self, **filters):
        page = self.client.get(self.url, filters).context["page"]
        return [listing.book.title for listing in page]

    def test_search(self):
        for query, expected in [
            ("robert martin", ["Clean Code"]),
            ("clean martin", ["Clean Code"]),
            ("robert", ["Clean Water", "Clean Code"]),
            ("978-0-13-235088-4", ["Clean Code"]),
            ("0-13-235088-2", ["Clean Code"]),
            ("nothing", []),
        ]:
            self.assertEqual(self.titles(q=query), expected, query)

    def test_each_filter(self):
        subject = Category.objects.get(name="Databases")
        for filters, expected in [
            ({"min": 10}, ["Databases", "Clean Code"]),
            ({"max": 12}, ["Databases", "Clean Water"]),
            ({"min": 15, "max": 10}, ["Databases"]),
            ({"condition": ["NEW"]}, ["Clean Code"]),
            ({"condition": ["NEW", "GOOD"]}, ["Databases", "Clean Water", "Clean Code"]),
            ({"author": self.martin.pk}, ["Clean Code"]),
            ({"publisher": self.pearson.pk}, ["Clean Code"]),
            ({"category": [subject.pk]}, ["Databases"]),
            ({"category": [subject.parent_id]}, ["Databases", "Clean Code"]),
            ({"category": [subject.pk], "condition": ["NEW"]}, []),
        ]:
            self.assertEqual(self.titles(**filters), expected, filters)

    def test_sorting(self):
        self.assertEqual(self.titles(sort="low"), ["Clean Water", "Databases", "Clean Code"])
        self.assertEqual(self.titles(sort="high"), ["Clean Code", "Databases", "Clean Water"])

    def test_pages_keep_the_filters(self):
        for number in range(13):
            self.sell(f"Law {number}", 5, "GOOD", "Law")
        law = Category.objects.get(name="Law").pk
        response = self.client.get(self.url, {"category": law})
        self.assertEqual(len(response.context["page"]), 12)
        self.assertContains(response, f"?category={law}&amp;page=2")
        self.assertEqual(len(self.titles(category=law, page=2)), 1)

    def test_strange_values_are_ignored(self):
        for name in ["category", "condition", "min", "max", "author", "publisher", "sort", "page"]:
            for value in ["abc", "-1", "99999999999999999999", "NaN", "\x00"]:
                response = self.client.get(self.url, {name: value})
                self.assertEqual(response.status_code, 200, (name, value))

    def test_only_books_on_sale(self):
        Listing.objects.filter(book__title="Clean Code").update(status="RESERVED")
        self.assertNotIn("Clean Code", self.titles())
        self.assertNotContains(self.client.get(self.url), "Pearson")

    def test_new_publisher_when_selling(self):
        self.client.force_login(self.seller)
        for title, publisher in [("One", "  pearson "), ("Two", "New  House"), ("Three", "")]:
            self.client.post(reverse("catalog:create_listing"), {
                "book_choice": "new", "title": title, "authors": "Ana Petrova",
                "category": Category.objects.get(name="Law").pk,
                "publisher_name": publisher, "price": "5", "book_condition": "GOOD",
            })
        self.assertEqual(Book.objects.get(title="One").publisher, self.pearson)
        self.assertEqual(Book.objects.get(title="Two").publisher.name, "New House")
        self.assertIsNone(Book.objects.get(title="Three").publisher)