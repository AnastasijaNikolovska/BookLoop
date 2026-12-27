"""Creates notifications, sends their emails and marks them as read."""
from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.text import Truncator

from .emails import send_after_commit
from .models import Notification, NotificationChoice

# At most one email for each conversation in this time.
MESSAGE_EMAIL_PAUSE = 15 * 60


def choices_for(user):
    """{kind: (on the site, by email)} for one student."""
    choices = dict(NotificationChoice.DEFAULTS)
    for choice in NotificationChoice.objects.filter(user=user):
        choices[choice.kind] = (choice.on_site, choice.by_email)
    return choices


@transaction.atomic
def notify(user, kind, text, *, url, action, about, book=None, actor=None,
           replace=False, quote="", intro=""):
    """
    Tells one student about something, in the ways the student has chosen.
    With replace=True an unread notification about the same thing is
    replaced, so ten messages in one conversation are one notification.
    `quote` is what the other student wrote, `intro` is only for the email.
    """
    if not user.is_active:
        return None

    if replace:
        Notification.objects.filter(
            user=user, about=about, read_at__isnull=True,
        ).delete()

    on_site, by_email = choices_for(user)[kind]
    notification = Notification(
        user=user, kind=kind, text=text[:500], url=url, action=action,
        about=about, book=book, actor=actor,
    )

    if by_email and kind == Notification.Kind.MESSAGE:
        by_email = cache.add(f"emailed:{user.pk}:{about}", True, MESSAGE_EMAIL_PAUSE)
    if by_email:
        send_after_commit(notification, notification.message, quote, intro)

    if not on_site:
        return None
    if quote:
        notification.text = f"{text[:370]}: “{Truncator(quote).chars(120)}”"
    notification.save()
    return notification


def mark_as_read(user, about=None):
    """Marks everything as read, or only what is about one thing."""
    unread = Notification.objects.filter(user=user, read_at__isnull=True)
    if about:
        unread = unread.filter(about=about)
    return unread.update(read_at=timezone.now())


def forget_student(user):
    """For a deleted account: nothing personal stays in notifications."""
    user.notifications.all().delete()
    user.notification_choices.all().delete()
    Notification.objects.filter(
        actor=user, kind=Notification.Kind.MESSAGE,
    ).update(text="{name} sent you a message")
    # Their books are gone, so nobody should hear that they are available.
    Notification.objects.filter(
        read_at__isnull=True,
        about__in=[f"saved:{pk}" for pk in user.listings.values_list("pk", flat=True)],
    ).delete()