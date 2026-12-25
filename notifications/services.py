"""Creates notifications and marks them as read."""
from django.db import transaction
from django.utils import timezone

from .models import Notification


@transaction.atomic
def notify(user, kind, text, *, url, action, about, book=None, actor=None, replace=False):
    """
    Tells one student about something.
    With replace=True an unread notification about the same thing is
    replaced, so ten messages in one conversation are one notification.
    """
    if not user.is_active:
        return None
    if replace:
        Notification.objects.filter(
            user=user, about=about, read_at__isnull=True,
        ).delete()
    return Notification.objects.create(
        user=user, kind=kind, text=text[:500], url=url, action=action,
        about=about, book=book, actor=actor,
    )


def mark_as_read(user, about=None):
    """Marks everything as read, or only what is about one thing."""
    unread = Notification.objects.filter(user=user, read_at__isnull=True)
    if about:
        unread = unread.filter(about=about)
    return unread.update(read_at=timezone.now())


def forget_student(user):
    """For a deleted account: nothing personal stays in notifications."""
    user.notifications.all().delete()
    Notification.objects.filter(
        actor=user, kind=Notification.Kind.MESSAGE,
    ).update(text="{name} sent you a message")
    # Their books are gone, so nobody should hear that they are available.
    Notification.objects.filter(
        read_at__isnull=True,
        about__in=[f"saved:{pk}" for pk in user.listings.values_list("pk", flat=True)],
    ).delete()