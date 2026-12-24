"""Everything behind the filters on the Browse page."""
import re
from decimal import ROUND_CEILING, Decimal

from django import forms
from django.core.paginator import Paginator
from django.db.models import Max, Q

from .models import Author, Book, Category, Listing, Publisher
from .subjects import group_by_area, subjects_with_counts
from .templatetags.bookloop import euro
from .utils import normalize_isbn

PER_PAGE = 12
PRICE_BARS = 8
SORTS = {
    "new": ("Newest first", ["-created_at", "-pk"]),
    "low": ("Lowest price", ["price", "-created_at", "-pk"]),
    "high": ("Highest price", ["-price", "-created_at", "-pk"]),
}


class FilterForm(forms.Form):
    """Reads the address of the page. A value that makes no sense is ignored."""

    q = forms.CharField(required=False, max_length=200)
    category = forms.ModelMultipleChoiceField(Category.objects.all(), required=False)
    condition = forms.MultipleChoiceField(choices=Listing.Condition.choices, required=False)
    min = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2)
    max = forms.DecimalField(required=False, min_value=0, max_digits=10, decimal_places=2)
    author = forms.ModelChoiceField(Author.objects.all(), required=False)
    publisher = forms.ModelChoiceField(Publisher.objects.all(), required=False)
    sort = forms.ChoiceField(choices=[(key, key) for key in SORTS], required=False)


def search_books(query):
    """Books where every word is in the title or in an author's name, or the ISBN fits."""
    books = Book.objects.all()
    for word in query.split()[:8]:
        books = books.filter(
            Q(title__icontains=word)
            | Q(authors__first_name__icontains=word)
            | Q(authors__last_name__icontains=word)
        )
    found = Q(pk__in=books.values("pk"))

    # 978-0-13-235088-4 and 0132350882 are the same book.
    isbn = normalize_isbn(query) or ""
    if re.fullmatch(r"[0-9]{4,13}", isbn):
        found |= Q(isbn__contains=isbn)

    return Book.objects.filter(found)


def _price_bars(listings, low, high):
    """How many books there are in each price range, for the small chart."""
    highest = Listing.objects.filter(status="AVAILABLE").aggregate(top=Max("price"))["top"]
    step = int(((highest or 0) / PRICE_BARS).to_integral_value(ROUND_CEILING)) if highest else 1
    counts = [0] * PRICE_BARS
    for price in listings.order_by().values_list("price", flat=True):
        counts[min(int(price // step), PRICE_BARS - 1)] += 1

    tallest = max(counts) or 1
    bars = [
        {
            "height": 12 + count * 88 // tallest if count else 4,
            "on": (high is None or index * step <= high)
            and (low is None or (index + 1) * step > low),
        }
        for index, count in enumerate(counts)
    ]
    return bars, step * PRICE_BARS


def browse(params):
    """The books that fit the filters, and all the page needs to show them."""
    form = FilterForm(params)
    form.is_valid()
    chosen = form.cleaned_data

    query = chosen.get("q") or ""
    categories = list(chosen.get("category") or [])
    conditions = chosen.get("condition") or []
    author, publisher = chosen.get("author"), chosen.get("publisher")
    low, high = chosen.get("min"), chosen.get("max")
    sort = chosen.get("sort") or "new"

    if low is not None and high is not None and low > high:
        low, high = high, low

    available = Listing.objects.filter(status="AVAILABLE")
    listings = available

    if query:
        listings = listings.filter(book__in=search_books(query))
    if categories:
        # An area shows the books of all its subjects.
        listings = listings.filter(
            Q(book__category__in=categories)
            | Q(book__category__parent__in=categories)
        )
    if conditions:
        listings = listings.filter(book_condition__in=conditions)
    if author:
        listings = listings.filter(book__in=author.books.values("pk"))
    if publisher:
        listings = listings.filter(book__publisher=publisher)

    # The chart shows all prices, so it is made before the price filter.
    bars, top_price = _price_bars(listings, low, high)

    if low is not None:
        listings = listings.filter(price__gte=low)
    if high is not None:
        listings = listings.filter(price__lte=high)

    listings = (
        listings
        .select_related("book", "seller", "book__publisher", "book__category")
        .prefetch_related("book__authors")
        .order_by(*SORTS[sort][1])
    )
    page = Paginator(listings, PER_PAGE).get_page(params.get("page"))

    def link(remove=(), value=None):
        """The address of this page without some of the filters."""
        new = params.copy()
        for name in ["page", *remove]:
            keep = [v for v in new.getlist(name) if value is not None and v != str(value)]
            new.setlist(name, keep if name != "page" else [])
        return "?" + new.urlencode()

    chips = [(c.name, link(["category"], c.pk)) for c in categories]
    chips += [(Listing.Condition(c).label, link(["condition"], c)) for c in conditions]
    if low is not None or high is not None:
        text = (
            f"Up to {euro(high)}" if low is None
            else f"From {euro(low)}" if high is None
            else f"{euro(low)} to {euro(high)}"
        )
        chips.append((text, link(["min", "max"])))
    if author:
        chips.append((author.full_name, link(["author"])))
    if publisher:
        chips.append((publisher.name, link(["publisher"])))

    # Only subjects that have books, plus the chosen ones.
    picked = {c.pk for c in categories}
    groups = []
    for area, subjects in group_by_area(subjects_with_counts()):
        shown = [
            s for s in subjects
            if s != area and (s.book_count or s.pk in picked)
        ]
        total = sum(s.book_count for s in subjects)
        if total or shown or area.pk in picked:
            groups.append({"area": area, "total": total, "subjects": shown})

    on_sale = Q(books__listings__status="AVAILABLE")
    return {
        "page": page,
        "pages": page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1),
        "page_link": f"{link()}&page=".replace("?&", "?"),
        "query": query,
        "groups": groups,
        "picked": picked,
        "conditions": Listing.Condition.choices,
        "picked_conditions": conditions,
        "low": low,
        "high": high,
        "bars": bars,
        "top_price": top_price,
        "author": author,
        "authors": Author.objects.filter(on_sale | Q(pk=author.pk if author else None)).distinct(),
        "publisher": publisher,
        "publishers": Publisher.objects.filter(on_sale | Q(pk=publisher.pk if publisher else None)).distinct(),
        "sort": sort,
        "sorts": [(key, label) for key, (label, order) in SORTS.items()],
        "chips": chips,
        "clear_link": "?sort=" + sort,
    }