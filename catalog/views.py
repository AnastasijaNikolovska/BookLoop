from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from django.db.models import Q
from .models import Author, BookAuthor, Category, Listing

from .forms import (
    BookForm,
    ExistingBookForm,
    ListingDetailsForm,
)


@login_required
def create_listing(request):
    if request.method == "POST":
        book_choice = request.POST.get("book_choice")

        existing_book_form = ExistingBookForm()
        book_form = BookForm()
        listing_form = ListingDetailsForm(request.POST)

        if book_choice == "existing":
            existing_book_form = ExistingBookForm(request.POST)

            if existing_book_form.is_valid() and listing_form.is_valid():
                book = existing_book_form.cleaned_data["book"]

                listing = listing_form.save(commit=False)
                listing.book = book
                listing.seller = request.user
                listing.full_clean()
                listing.save()

                messages.success(
                    request,
                    "Your book listing has been created successfully.",
                )
                return redirect("catalog:marketplace")

        elif book_choice == "new":
            book_form = BookForm(request.POST)

            if book_form.is_valid() and listing_form.is_valid():
                try:
                    with transaction.atomic():
                        book = book_form.save(commit=False)
                        book.created_by = request.user
                        book.full_clean()
                        book.save()

                        for order, author_data in enumerate(
                            book_form.cleaned_data["authors"],
                            start=1,
                        ):
                            author = Author.objects.filter(
                                first_name__iexact=author_data["first_name"],
                                last_name__iexact=author_data["last_name"],
                            ).first()

                            if author is None:
                                author = Author.objects.create(**author_data)

                            BookAuthor.objects.create(
                                book=book,
                                author=author,
                                author_order=order,
                            )

                        listing = listing_form.save(commit=False)
                        listing.book = book
                        listing.seller = request.user
                        listing.full_clean()
                        listing.save()

                    messages.success(
                        request,
                        "Your new book and listing have been created successfully.",
                    )
                    return redirect("catalog:marketplace")

                except ValidationError as error:
                    listing_form.add_error(None, error)

        else:
            messages.error(request, "Please select a book option.")

    else:
        existing_book_form = ExistingBookForm()
        book_form = BookForm()
        listing_form = ListingDetailsForm()

    return render(
        request,
        "catalog/create_listing.html",
        {
            "existing_book_form": existing_book_form,
            "book_form": book_form,
            "listing_form": listing_form,
            "selected_choice": (
                request.POST.get("book_choice", "existing")
                if request.method == "POST"
                else "existing"
            ),
        },
    )

def marketplace(request):
    listings = (
        Listing.objects
        .filter(status="AVAILABLE")
        .select_related(
            "book",
            "seller",
            "book__publisher",
            "book__category",
        )
        .prefetch_related("book__authors")
    )

    search_query = request.GET.get("q", "").strip()
    selected_category = request.GET.get("category", "")

    if search_query:
        listings = listings.filter(
            Q(book__title__icontains=search_query)
            | Q(book__isbn__icontains=search_query)
            | Q(book__authors__first_name__icontains=search_query)
            | Q(book__authors__last_name__icontains=search_query)
        )

    if selected_category:
        listings = listings.filter(
            book__category_id=selected_category
        )

    listings = listings.distinct().order_by("-created_at")

    return render(
        request,
        "catalog/marketplace.html",
        {
            "listings": listings,
            "categories": Category.objects.order_by("name"),
            "search_query": search_query,
            "selected_category": selected_category,
        },
    )

def listing_detail(request, listing_id):
    listing = get_object_or_404(
        Listing.objects
        .filter(status="AVAILABLE")
        .select_related(
            "book",
            "seller",
            "book__publisher",
            "book__category",
        )
        .prefetch_related("book__authors"),
        pk=listing_id,
    )

    return render(
        request,
        "catalog/listing_detail.html",
        {"listing": listing},
    )