from django.contrib import admin, messages

from .models import (Author, Book, BookAuthor, Category, Listing, ListingImage, Publisher)
from .subjects import move_suggested_books

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'parent')
    list_filter = (('parent', admin.RelatedOnlyFieldListFilter),)
    search_fields = ('name',)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'parent':
            kwargs['queryset'] = Category.objects.filter(parent=None)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        moved = move_suggested_books(obj)
        if moved:
            messages.info(request, f'Books moved to this subject: {moved}.')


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
    list_display = ('title', 'edition', 'isbn', 'category',
                    'suggested_subject', 'is_verified')
    list_filter = ('is_verified',
                   ('suggested_subject', admin.EmptyFieldListFilter),
                   'category')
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