from django.contrib import admin

from .models import (Author, Book, BookAuthor, Category, Listing, ListingImage, Publisher)

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    search_fields = ('name',)


@admin.register(Publisher)
class PublisherAdmin(admin.ModelAdmin):
    search_fields = ('name',)


@admin.register(Author)
class AuthorAdmin(admin.ModelAdmin):
    list_display = ('last_name', 'first_name')
    search_fields = ('first_name', 'last_name')


class BookAuthorInline(admin.TabularInline):
    model = BookAuthor
    extra = 1
    autocomplete_fields = ('author',)


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ('title', 'edition', 'isbn', 'category', 'is_verified')
    list_filter = ('is_verified', 'category')
    search_fields = ('title', 'isbn')
    inlines = [BookAuthorInline]

class ListingImageInline(admin.TabularInline):
    model = ListingImage
    extra = 1

@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_display = ('book', 'seller', 'price', 'book_condition',
                    'status', 'created_at')
    list_filter = ('status', 'book_condition')
    search_fields = ('book__title', 'seller__email')
    inlines = [ListingImageInline]