from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from django.utils import timezone

from .utils import is_valid_isbn13, normalize_isbn


class Category(models.Model):
    # Books that fit no other subject go here.
    OTHER = 'Other subjects'

    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True)
    parent = models.ForeignKey(
        'self', on_delete=models.PROTECT,
        null=True, blank=True, related_name='subjects',
        verbose_name='area',
        help_text='The area this subject belongs to. Leave empty to make an area.',
    )

    class Meta:
        verbose_name_plural = 'categories'
        ordering = ['name']

    def __str__(self):
        return self.name

    @property
    def is_other(self):
        return self.name == self.OTHER

    @property
    def area(self):
        return self.parent or self

    def clean(self):
        super().clean()
        if self.parent_id is None:
            return
        if self.parent_id == self.pk or self.parent.parent_id:
            raise ValidationError({'parent': 'Choose an area, not a subject.'})
        if self.is_other or (self.pk and self.subjects.exists()):
            raise ValidationError(
                {'parent': 'This is an area, so it cannot be inside another one.'}
            )


class Publisher(models.Model):
    name = models.CharField(max_length=150, unique=True)
    website = models.URLField(max_length=255, blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Author(models.Model):
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)

    class Meta:
        ordering = ['last_name', 'first_name']

    def __str__(self):
        return self.full_name

    @property
    def full_name(self):
        return f'{self.first_name} {self.last_name}'


class Book(models.Model):
    """
    General publication data. Not an individual physical copy
    (that is a Listing). The ISBN is optional (local course materials
    often have none) and is normalized to ISBN-13.
    """
    title = models.CharField(max_length=200)
    isbn = models.CharField(max_length=20, unique=True, null=True, blank=True)
    edition = models.CharField(max_length=50, blank=True)
    publication_year = models.PositiveSmallIntegerField(null=True, blank=True)
    publisher = models.ForeignKey(
        Publisher, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='books',
    )
    category = models.ForeignKey(
        Category, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='books',
    )
    # What the student typed when no subject fits. A moderator can add it.
    suggested_subject = models.CharField(max_length=60, blank=True)
    description = models.TextField(blank=True)
    cover_image = models.ImageField(upload_to="book_covers/", blank=True, null=True)
    authors = models.ManyToManyField(
        Author, through='BookAuthor', related_name='books',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='created_books',
    )
    # Marks entries reviewed by a moderator.
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['title']
        constraints = [
            models.CheckConstraint(
                condition=Q(publication_year__isnull=True)
                | Q(publication_year__gte=1450, publication_year__lte=2100),
                name='chk_book_publication_year',
            ),
            # Books without an ISBN cannot be exact duplicates
            # (same title and edition).
            models.UniqueConstraint(
                models.functions.Lower('title'),
                models.functions.Lower('edition'),
                condition=Q(isbn__isnull=True),
                name='uq_book_identity_without_isbn',
            ),
        ]

    def __str__(self):
        if self.edition:
            return f'{self.title} ({self.edition})'
        return self.title

    def clean(self):
        super().clean()
        self.title = (self.title or '').strip()
        self.edition = (self.edition or '').strip()
        self.isbn = normalize_isbn(self.isbn)
        if self.isbn and not is_valid_isbn13(self.isbn):
            raise ValidationError({'isbn': 'Enter a valid ISBN-10 or ISBN-13.'})

    def save(self, *args, **kwargs):
        self.title = (self.title or '').strip()
        self.edition = (self.edition or '').strip()
        self.isbn = normalize_isbn(self.isbn)
        super().save(*args, **kwargs)


class BookAuthor(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE)
    author = models.ForeignKey(Author, on_delete=models.PROTECT)
    author_order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ['book', 'author_order']
        constraints = [
            models.UniqueConstraint(
                fields=['book', 'author'], name='uq_book_author',
            ),
            # Deferred, so the order can be rearranged inside a transaction.
            models.UniqueConstraint(
                fields=['book', 'author_order'],
                name='uq_book_author_order',
                deferrable=models.Deferrable.DEFERRED,
            ),
            models.CheckConstraint(
                condition=Q(author_order__gt=0),
                name='chk_book_author_order_positive',
            ),
        ]

    def __str__(self):
        return f'{self.book} - {self.author}'


class Listing(models.Model):
    """
    One individual physical copy of a book offered for sale by a student.
    Prices are in the platform currency (single-currency marketplace).
    """

    class Condition(models.TextChoices):
        NEW = 'NEW', 'New'
        LIKE_NEW = 'LIKE_NEW', 'Like new'
        VERY_GOOD = 'VERY_GOOD', 'Very good'
        GOOD = 'GOOD', 'Good'
        ACCEPTABLE = 'ACCEPTABLE', 'Acceptable'

    class Status(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        RESERVED = 'RESERVED', 'Reserved'
        SOLD = 'SOLD', 'Sold'
        REMOVED = 'REMOVED', 'Removed'

    class Deal(models.TextChoices):
        MONEY = 'MONEY', 'Money'
        SWAP = 'SWAP', 'Another book'
        BOTH = 'BOTH', 'Either one'

    book = models.ForeignKey(
        Book, on_delete=models.PROTECT, related_name='listings',
    )
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name='listings',
    )
    price = models.DecimalField(
        max_digits=10, decimal_places=2,
        validators=[MinValueValidator(0)],
    )
    book_condition = models.CharField(max_length=20, choices=Condition.choices)
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.AVAILABLE,
    )
    # What the seller takes for the book.
    deal = models.CharField(
        max_length=10, choices=Deal.choices, default=Deal.MONEY,
    )
    # Books the seller would like in an exchange.
    wishes = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=Q(price__gte=0), name='chk_listing_price_positive',
            ),
        ]
        indexes = [
            # Browsing only ever looks at available listings.
            models.Index(
                fields=['price'],
                condition=Q(status='AVAILABLE'),
                name='idx_listing_available_price',
            ),
            models.Index(
                fields=['book', 'price'],
                condition=Q(status='AVAILABLE'),
                name='idx_listing_available_book',
            ),
            models.Index(
                fields=['seller', 'status'],
                name='idx_listing_seller_status',
            ),
        ]

    def __str__(self):
        return f'{self.book.title} - {self.get_status_display()}'

    @property
    def can_buy(self):
        return self.deal != self.Deal.SWAP

    @property
    def can_swap(self):
        return self.deal != self.Deal.MONEY

    def clean(self):
        super().clean()
        if self._state.adding:
            if self.status != self.Status.AVAILABLE:
                raise ValidationError('A new listing must start as available.')
            seller = self.seller if self.seller_id else None
            if seller and not (seller.is_active and seller.is_email_verified):
                raise ValidationError(
                    'Only active students with a verified e-mail address '
                    'can create listings.'
                )


class ListingImage(models.Model):
    listing = models.ForeignKey(
        Listing, on_delete=models.CASCADE, related_name='images',
    )
    image = models.ImageField(upload_to='listings/%Y/%m/')
    display_order = models.PositiveSmallIntegerField(default=1)

    class Meta:
        ordering = ['listing', 'display_order']
        constraints = [
            models.UniqueConstraint(
                fields=['listing', 'display_order'],
                name='uq_listing_image_order',
            ),
            models.CheckConstraint(
                condition=Q(display_order__gt=0),
                name='chk_listing_image_order_positive',
            ),
        ]

    def __str__(self):
        return f'Image {self.display_order} of listing #{self.listing_id}'


class SavedListing(models.Model):
    """A book that a student has put on their saved shelf."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='saved_listings',
    )
    listing = models.ForeignKey(
        Listing, on_delete=models.CASCADE, related_name='saves',
    )
    # The price on the day it was saved, to show if it has changed.
    price = models.DecimalField(max_digits=10, decimal_places=2)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'listing'], name='uq_saved_listing',
            ),
        ]

    def __str__(self):
        return f'{self.user} saved {self.listing}'