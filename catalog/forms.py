from django import forms
from django.core.exceptions import ValidationError

from .models import Book, Author, Listing, Publisher, Category
from .subjects import subject_choices
from .utils import normalize_isbn, is_valid_isbn13


class ListingForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = [
            "book",
            "price",
            "book_condition",
            "description",
        ]

        widgets = {
            "book": forms.Select(attrs={
                "class": "form-select",
            }),
            "price": forms.NumberInput(attrs={
                "class": "form-control",
                "placeholder": "Enter price",
                "step": "0.01",
                "min": "0",
            }),
            "book_condition": forms.Select(attrs={
                "class": "form-select",
            }),
            "description": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Describe the book's condition and any additional details...",
            }),
        }

        labels = {
            "book": "Book",
            "price": "Price",
            "book_condition": "Book condition",
            "description": "Description",
        }


class BookForm(forms.ModelForm):
    authors = forms.CharField(
        max_length=500,
        required=True,
        label="Author(s)",
        help_text="Enter multiple authors separated by commas.",
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "e.g. John Smith, Jane Doe",
        }),
    )

    publisher_name = forms.CharField(
        max_length=150,
        required=False,
        label="Publisher",
        widget=forms.TextInput(attrs={
            "placeholder": "e.g. Pearson",
            "list": "publishers",
        }),
    )

    class Meta:
        model = Book
        fields = [
            "title",
            "isbn",
            "edition",
            "publication_year",
            "category",
            "suggested_subject",
            "description",
            "cover_image",
        ]

        widgets = {
            "title": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "Enter book title",
            }),
            "isbn": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "ISBN-10 or ISBN-13 (optional)",
            }),
            "edition": forms.TextInput(attrs={
                "class": "form-control",
                "placeholder": "e.g. 2nd Edition",
            }),
            "publication_year": forms.NumberInput(attrs={
                "class": "form-control",
                "placeholder": "e.g. 2024",
            }),
            "category": forms.Select(attrs={
                "class": "form-select",
            }),
            "description": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 3,
            }),
            "cover_image": forms.ClearableFileInput(attrs={
                "class": "form-control",
                "accept": "image/*",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["category"].choices = subject_choices()
        self.fields["category"].required = True
        self.fields["category"].error_messages["required"] = "Choose a subject."
        self.fields["suggested_subject"].widget.attrs["placeholder"] = (
            "For example, Marine biology"
        )

    def clean(self):
        cleaned_data = super().clean()
        category = cleaned_data.get("category")
        suggestion = " ".join(cleaned_data.get("suggested_subject", "").split())

        if category and not category.is_other:
            suggestion = ""
        elif category and suggestion:
            # The suggested subject may already be in the list.
            existing = Category.objects.filter(
                name__iexact=suggestion, parent__isnull=False,
            ).first()
            if existing:
                cleaned_data["category"] = existing
                suggestion = ""

        cleaned_data["suggested_subject"] = suggestion

        if not cleaned_data.get("isbn") and Book.objects.filter(
                isbn__isnull=True,
                title__iexact=cleaned_data.get("title", ""),
                edition__iexact=cleaned_data.get("edition", ""),
        ).exists():
            self.add_error(
                "title",
                "This book is already on BookLoop. Choose “Yes, pick it” above.",
            )

        return cleaned_data

    def get_publisher(self):
        """The publisher with the typed name. A new one is added."""
        name = " ".join(self.cleaned_data["publisher_name"].split())
        if not name:
            return None
        found = Publisher.objects.filter(name__iexact=name).first()
        return found or Publisher.objects.create(name=name)

    def clean_isbn(self):
        isbn = normalize_isbn(self.cleaned_data.get("isbn"))

        if isbn and not is_valid_isbn13(isbn):
            raise ValidationError(
                "Enter a valid ISBN-10 or ISBN-13."
            )

        if isbn and Book.objects.filter(isbn=isbn).exists():
            raise ValidationError(
                "This ISBN already exists in the catalogue. "
                "Please select the existing book instead."
            )

        return isbn

    def clean_authors(self):
        raw_authors = self.cleaned_data["authors"]

        authors = []
        for name in raw_authors.split(","):
            name = " ".join(name.strip().split())

            if not name:
                continue

            parts = name.split()

            if len(parts) < 2:
                raise ValidationError(
                    "Enter each author's first and last name."
                )

            author = {
                "first_name": parts[0],
                "last_name": " ".join(parts[1:]),
            }

            if author not in authors:
                authors.append(author)

        if not authors:
            raise ValidationError("Enter at least one author.")

        return authors


class ListingDetailsForm(forms.ModelForm):
    class Meta:
        model = Listing
        fields = [
            "price",
            "book_condition",
            "description",
            "deal",
            "wishes",
        ]

        widgets = {
            "price": forms.NumberInput(attrs={
                "class": "form-control",
                "placeholder": "Enter price",
                "step": "0.01",
                "min": "0",
            }),
            "book_condition": forms.Select(attrs={
                "class": "form-select",
            }),
            "description": forms.Textarea(attrs={
                "class": "form-control",
                "rows": 4,
                "placeholder": "Describe the book's condition and additional details...",
            }),
            "wishes": forms.TextInput(attrs={
                "placeholder": "e.g. Calculus, Algorithms",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["deal"].required = False

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data["deal"] = cleaned_data.get("deal") or self.instance.deal
        if cleaned_data["deal"] == Listing.Deal.MONEY:
            cleaned_data["wishes"] = ""
        return cleaned_data


class ExistingBookForm(forms.Form):
    book = forms.ModelChoiceField(
        queryset=Book.objects.none(),
        label="Select an existing book",
        widget=forms.Select(attrs={
            "class": "form-select",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["book"].queryset = Book.objects.order_by("title")


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleImageInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [
                super(MultipleImageField, self).clean(image, initial)
                for image in data
            ]

        if data:
            return [super().clean(data, initial)]

        return []


class ListingImagesForm(forms.Form):
    images = MultipleImageField(
        required=False,
        label="Photos of your book",
        help_text="Upload up to 5 photos showing the actual condition of your copy.",
    )

    def clean_images(self):
        images = self.cleaned_data["images"]

        if len(images) > 5:
            raise forms.ValidationError(
                "You can upload a maximum of 5 photos."
            )

        return images
