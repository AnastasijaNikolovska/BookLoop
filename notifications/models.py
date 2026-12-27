from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from catalog.templatetags.bookloop import person


class Notification(models.Model):
    """One thing that happened and that a student should know about."""

    class Kind(models.TextChoices):
        MESSAGE = 'MESSAGE', 'Messages'
        ORDER = 'ORDER', 'Orders'
        EXCHANGE = 'EXCHANGE', 'Exchanges'
        SAVED = 'SAVED', 'Saved books'
        REVIEW = 'REVIEW', 'Reviews'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='notifications',
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    # {name} becomes the name of the actor, so a deleted student is not named.
    text = models.CharField(max_length=500)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )
    book = models.ForeignKey(
        'catalog.Book', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )
    url = models.CharField(max_length=500)
    action = models.CharField(max_length=40)
    # What it is about, for example "order:12".
    about = models.CharField(max_length=60)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        indexes = [
            models.Index(fields=['user', '-created_at'],
                         name='idx_notification_recent'),
            models.Index(fields=['user', 'about'],
                         condition=Q(read_at__isnull=True),
                         name='idx_notification_unread'),
        ]

    def __str__(self):
        return self.message

    @property
    def message(self):
        return self.text.replace('{name}', person(self.actor)) if self.actor else self.text

    @property
    def day(self):
        days = (timezone.localdate() - timezone.localdate(self.created_at)).days
        return {0: 'Today', 1: 'Yesterday'}.get(days, 'Earlier')

    @property
    def when(self):
        """Just now, 5 minutes ago, 9:02 or 16 December."""
        moment = timezone.localtime(self.created_at)
        minutes = int((timezone.now() - self.created_at).total_seconds() // 60)
        if minutes < 1:
            return 'Just now'
        if minutes < 60:
            return f'{minutes} minute{"" if minutes == 1 else "s"} ago'
        if self.day == 'Earlier':
            year = '' if moment.year == timezone.localdate().year else f' {moment.year}'
            return f'{moment.day} {moment:%B}{year}'
        return f'{moment.hour}:{moment:%M}'


class NotificationChoice(models.Model):
    """What a student wants to hear about. Without a row, DEFAULTS count."""

    # kind: (on the site, by email)
    DEFAULTS = {
        Notification.Kind.MESSAGE: (True, False),
        Notification.Kind.ORDER: (True, True),
        Notification.Kind.EXCHANGE: (True, True),
        Notification.Kind.SAVED: (True, True),
        Notification.Kind.REVIEW: (True, False),
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name='notification_choices',
    )
    kind = models.CharField(max_length=20, choices=Notification.Kind.choices)
    on_site = models.BooleanField()
    by_email = models.BooleanField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'kind'], name='uq_notification_choice',
            ),
        ]

    def __str__(self):
        return f'{self.user}: {self.get_kind_display()}'