"""Subjects are categories inside an area, for example Algebra in Maths."""
from itertools import groupby

from django.db.models import Count, Q

from .models import Book, Category


def subjects_with_counts():
    """Every subject a book can be in, with the number of books on sale."""
    categories = Category.objects.select_related("parent").annotate(
        book_count=Count(
            "books__listings",
            filter=Q(books__listings__status="AVAILABLE"),
        )
    )
    # An empty area is only a heading, so nobody can pick it.
    subjects = [c for c in categories if c.parent_id or c.is_other or c.book_count]
    return sorted(
        subjects,
        key=lambda c: (c.area.is_other, c.area.name.lower(), c.name.lower()),
    )


def group_by_area(subjects):
    """[(area, [subject, subject, ...]), ...]"""
    return [(area, list(group)) for area, group in groupby(subjects, lambda c: c.area)]


def subject_choices():
    """Choices for a select field, grouped by area."""
    choices = [("", "Choose a subject")]
    for area, subjects in group_by_area(subjects_with_counts()):
        choices.append((area.name, [
            (c.pk, "It doesn't fit any of these" if c.is_other else c.name)
            for c in subjects
        ]))
    return choices


def move_suggested_books(category):
    """Move books whose suggested subject now exists. Returns how many."""
    return Book.objects.filter(
        category__name=Category.OTHER,
        suggested_subject__iexact=category.name,
    ).exclude(category=category).update(category=category, suggested_subject="")