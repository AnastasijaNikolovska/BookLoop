"""Similar books, shown at the bottom of a book's page."""
import re

from django.db.models import Q

from .models import Book, Listing
from .templatetags.bookloop import euro

PER_GROUP = 5
# Words that many textbooks have in the title say nothing about the book.
COMMON_WORDS = {
    "advanced", "applied", "basic", "basics", "beginners", "book", "concepts",
    "course", "edition", "elements", "essentials", "exercises", "first",
    "from", "fundamentals", "guide", "handbook", "into", "introduction",
    "introductory", "modern", "part", "practical", "practice", "principles",
    "problems", "second", "solutions", "student", "students", "studies",
    "textbook", "theory", "third", "using", "volume", "with", "workbook",
}


def _title_words(title):
    words = re.findall(r"\w+", title.lower())
    return [w for w in words if len(w) > 3 and not w.isdigit() and w not in COMMON_WORDS]


def _edition_number(book):
    found = re.match(r"\s*(\d{1,2})\D", book.edition + " ")
    return int(found[1]) if found else None


def _edition_text(book, other):
    """Is the other book an older or a newer edition of this one?"""
    for ours, theirs in [
        (book.publication_year, other.publication_year),
        (_edition_number(book), _edition_number(other)),
    ]:
        if ours and theirs and ours != theirs:
            return "Older edition" if theirs < ours else "Newer edition"
    return other.edition or "Other edition"


def _price_text(listing, other):
    difference = other.price - listing.price
    if not difference:
        return "same price"
    return f"{euro(abs(difference))} {'less' if difference < 0 else 'more'}"


def _cheapest_copies(listings):
    """One copy of each book, so one title does not fill the whole row."""
    best = {}
    for listing in listings:
        if listing.book_id not in best or listing.price < best[listing.book_id].price:
            best[listing.book_id] = listing
    return list(best.values())


def similar_books(listing, viewer):
    """[{"name": "Same author", "cards": [{"listing": ..., "why": ...}]}, ...]"""
    book, category = listing.book, listing.book.category
    author_ids = {author.pk for author in book.authors.all()}

    on_sale = (
        Listing.objects
        .filter(status="AVAILABLE")
        .exclude(pk=listing.pk)
        .select_related("book", "book__category", "seller")
        .prefetch_related("book__authors")
        .order_by("-created_at")
    )
    if viewer.is_authenticated:
        on_sale = on_sale.exclude(seller=viewer)

    def find(books):
        return list(on_sale.filter(book__in=books.values("pk"))[:40])

    others = Book.objects.exclude(pk=book.pk)

    # The same title is another edition, unless somebody else wrote it.
    editions = []
    for other in find(others.filter(title__iexact=book.title)):
        their_ids = {author.pk for author in other.book.authors.all()}
        if not author_ids or not their_ids or author_ids & their_ids:
            editions.append(other)
    edition_books = {other.book_id for other in editions}
    others = others.exclude(pk__in=edition_books)

    title = Q()
    for word in _title_words(book.title):
        title |= Q(title__icontains=word)

    subject = related = None
    if category and category.is_other:
        # Two books that fit nowhere are similar only with the same suggestion.
        if book.suggested_subject:
            subject = Q(category=category, suggested_subject__iexact=book.suggested_subject)
    elif category:
        subject = Q(category=category)
        if not category.area.is_other:
            related = Q(category__parent=category.area) | Q(category=category.area)

    copies = sorted(on_sale.filter(book=book)[:40], key=lambda other: other.price)
    groups = [
        ("Other editions", _cheapest_copies(editions),
         lambda o: f"{_edition_text(book, o.book)}, {_price_text(listing, o)}"),
        ("Other copies", copies,
         lambda o: f"Same book, {_price_text(listing, o)}"),
        ("Same author", _cheapest_copies(find(others.filter(authors__in=author_ids))) if author_ids else [],
         lambda o: "Same author"),
        ("Similar title", _cheapest_copies(find(others.filter(title))) if title else [],
         lambda o: "Similar title"),
        ("Same subject", _cheapest_copies(find(others.filter(subject))) if subject else [],
         lambda o: "Same subject"),
        ("Related subjects", _cheapest_copies(find(others.filter(related).exclude(category=category))) if related else [],
         lambda o: f"Related: {o.book.category.name}"),
    ]
    groups = [
        {"name": name, "cards": [{"listing": o, "why": why(o)} for o in found[:PER_GROUP]]}
        for name, found, why in groups if found
    ]
    if len(groups) < 2:
        return groups

    # The best matches: at most two from each group, then the rest.
    best, seen = [], set()
    ranked = [card for g in groups for card in g["cards"][:2]]
    ranked += [card for g in groups for card in g["cards"][2:]]
    for card in ranked:
        if card["listing"].pk not in seen:
            seen.add(card["listing"].pk)
            best.append(card)
    return [{"name": "Best matches", "cards": best[:PER_GROUP]}, *groups]