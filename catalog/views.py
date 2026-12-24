from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from django.db.models import Q
from orders.services import get_seller_rating
from .models import Author, Book, BookAuthor, Listing, ListingImage
from .subjects import group_by_area, subjects_with_counts
from .templatetags.bookloop import MOTIFS, motif

from .forms import (
    BookForm,
    ExistingBookForm,
    ListingDetailsForm,
    ListingImagesForm,
)


@login_required
def create_listing(request):
    if request.method == "POST":
        book_choice = request.POST.get("book_choice")

        existing_book_form = ExistingBookForm()
        book_form = BookForm()
        listing_form = ListingDetailsForm(request.POST)
        images_form = ListingImagesForm(request.POST, request.FILES)

        if book_choice == "existing":
            existing_book_form = ExistingBookForm(request.POST)

            if (
                    existing_book_form.is_valid()
                    and listing_form.is_valid()
                    and images_form.is_valid()
            ):
                try:
                    with transaction.atomic():
                        listing = listing_form.save(commit=False)
                        listing.book = existing_book_form.cleaned_data["book"]
                        listing.seller = request.user
                        listing.full_clean()
                        listing.save()

                        for order, image in enumerate(
                                images_form.cleaned_data["images"],
                                start=1,
                        ):
                            ListingImage.objects.create(
                                listing=listing,
                                image=image,
                                display_order=order,
                            )

                    messages.success(
                        request,
                        "Your book listing has been created successfully.",
                    )
                    return redirect("catalog:marketplace")

                except ValidationError as error:
                    listing_form.add_error(None, error)

        elif book_choice == "new":
            book_form = BookForm(request.POST, request.FILES)

            if (
                    book_form.is_valid()
                    and listing_form.is_valid()
                    and images_form.is_valid()
            ):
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

                        for order, image in enumerate(
                                images_form.cleaned_data["images"],
                                start=1,
                        ):
                            ListingImage.objects.create(
                                listing=listing,
                                image=image,
                                display_order=order,
                            )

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
        images_form = ListingImagesForm()

    return render(
        request,
        "catalog/create_listing.html",
        {
            "existing_book_form": existing_book_form,
            "book_form": book_form,
            "listing_form": listing_form,
            "images_form": images_form,
            # For the drawing on the preview cover.
            "preview": {
                "motifs": {s.pk: motif(s) for s in subjects_with_counts()},
                "drawings": ["dots", *(name for name, words in MOTIFS)],
                "books": dict(Book.objects.values_list("pk", "category_id")),
            },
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

    # Ignore anything that is not a category number, e.g. ?category=abc
    if not (selected_category.isascii() and selected_category.isdigit()):
        selected_category = ""

    if search_query:
        listings = listings.filter(
            Q(book__title__icontains=search_query)
            | Q(book__isbn__icontains=search_query)
            | Q(book__authors__first_name__icontains=search_query)
            | Q(book__authors__last_name__icontains=search_query)
        )

    if selected_category:
        # An area shows the books of all its subjects.
        listings = listings.filter(
            Q(book__category_id=selected_category)
            | Q(book__category__parent_id=selected_category)
        )

    listings = listings.distinct().order_by("-created_at")

    # Only areas and subjects that have books, plus the chosen one.
    areas = group_by_area([
        subject for subject in subjects_with_counts()
        if subject.book_count
           or selected_category in (str(subject.pk), str(subject.area.pk))
    ])
    selected_area, area_subjects = next(
        (
            (area, subjects) for area, subjects in areas
            if selected_category in {str(c.pk) for c in [area, *subjects]}
        ),
        (None, []),
    )

    return render(
        request,
        "catalog/marketplace.html",
        {
            "listings": listings,
            "areas": [area for area, subjects in areas],
            "selected_area": selected_area,
            "area_subjects": [
                subject for subject in area_subjects
                if subject != selected_area
                   and (subject.book_count or str(subject.pk) == selected_category)
            ],
            "search_query": search_query,
            "selected_category": selected_category,
        },
    )


def listing_detail(request, listing_id):
    queryset = (
        Listing.objects
        .select_related(
            "book",
            "seller",
            "book__publisher",
            "book__category",
        )
        .prefetch_related(
            "book__authors",
            "images",
        )
    )

    # Everyone sees books that are on sale or reserved. Sold and removed
    # books stay visible to the students who took part.
    visible = Q(status__in=["AVAILABLE", "RESERVED"])

    if request.user.is_authenticated:
        visible |= (
                Q(seller=request.user)
                | Q(order_items__order__buyer=request.user)
                | Q(conversations__buyer=request.user)
        )

    queryset = queryset.filter(visible).distinct()

    listing = get_object_or_404(queryset, pk=listing_id)

    listing_images = listing.images.all()

    return render(
        request,
        "catalog/listing_detail.html",
        {
            "listing": listing,
            "listing_images": listing_images,
            "seller_rating": get_seller_rating(listing.seller),
        },
    )


@login_required
def my_listings(request):
    listings = (
        Listing.objects
        .filter(seller=request.user)
        .select_related("book", "book__category")
        .order_by("-created_at")
    )

    return render(
        request,
        "catalog/my_listings.html",
        {"listings": listings},
    )


@login_required
@transaction.atomic
def edit_listing(request, listing_id):
    listing = get_object_or_404(
        Listing.objects.select_for_update(),
        pk=listing_id,
        seller=request.user,
    )

    if listing.status != "AVAILABLE":
        messages.error(
            request,
            "Only books that are on sale can be edited.",
        )
        return redirect("catalog:my_listings")

    if request.method == "POST":
        form = ListingDetailsForm(request.POST, instance=listing)

        if form.is_valid():
            try:
                updated_listing = form.save(commit=False)
                updated_listing.full_clean()
                updated_listing.save()

                messages.success(
                    request,
                    "Your listing has been updated successfully.",
                )
                return redirect("catalog:my_listings")

            except ValidationError as error:
                form.add_error(None, error)
    else:
        form = ListingDetailsForm(instance=listing)

    return render(
        request,
        "catalog/edit_listing.html",
        {
            "form": form,
            "listing": listing,
        },
    )


@login_required
@require_POST
@transaction.atomic
def mark_listing_as_sold(request, listing_id):
    listing = get_object_or_404(
        Listing.objects.select_for_update(),
        pk=listing_id,
        seller=request.user,
    )

    if listing.status != "AVAILABLE":
        messages.error(request, "Only books that are on sale can be marked as sold.")
        return redirect("catalog:my_listings")

    listing.status = "SOLD"
    listing.save(update_fields=["status", "updated_at"])

    messages.success(request, "Your listing has been marked as sold.")

    return redirect("catalog:my_listings")


@login_required
@require_POST
@transaction.atomic
def remove_listing(request, listing_id):
    listing = get_object_or_404(
        Listing.objects.select_for_update(),
        pk=listing_id,
        seller=request.user,
    )
    if listing.status == "RESERVED":
        messages.error(
            request,
            "This book is part of an order. Finish or cancel the order first.",
        )
        return redirect("catalog:my_listings")

    if listing.status == "SOLD":
        messages.error(request, "A sold listing cannot be removed.")
        return redirect("catalog:my_listings")

    if listing.status == "REMOVED":
        messages.error(request, "This listing has already been removed.")
        return redirect("catalog:my_listings")

    listing.status = "REMOVED"
    listing.save(update_fields=["status", "updated_at"])

    messages.success(request, "Your listing has been removed.")

    return redirect("catalog:my_listings")
