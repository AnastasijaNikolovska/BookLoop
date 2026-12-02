from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from datetime import timedelta


class University(models.Model):
    name = models.CharField(max_length=200, unique=True)
    email_domain = models.CharField(
        max_length=100,
        unique=True,
        validators=[RegexValidator(
            r'^[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}$',
            'Enter a lowercase domain, for example: ukim.mk',
        )],
        help_text='Students must register with an e-mail address from this '
                  'domain or one of its subdomains, e.g. ukim.mk',
    )

    class Meta:
        verbose_name_plural = 'universities'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.email_domain = self.email_domain.strip().lower()
        super().save(*args, **kwargs)

    def matches_email(self, email):
        email_domain = (email or '').strip().lower().rsplit('@', 1)[-1]
        return (
                email_domain == self.email_domain
                or email_domain.endswith('.' + self.email_domain)
        )


class UserManager(BaseUserManager):
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError('The e-mail address is required.')
        email = self.normalize_email(email).lower()
        user = self.model(email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('email_verified_at', timezone.now())
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    """
    A student. One account acts as both buyer and seller.
    Login is by e-mail (there is no username).
    """
    username = None
    email = models.EmailField(max_length=150, unique=True)
    university = models.ForeignKey(
        University,
        on_delete=models.PROTECT,
        related_name='students',
        null=True,
        blank=True,  # only staff/admin accounts may have no university
    )
    student_index = models.CharField(max_length=30, null=True, blank=True)
    phone_number = models.CharField(max_length=20, blank=True)
    share_phone_after_confirmation = models.BooleanField(default=False)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    anonymized_at = models.DateTimeField(null=True, blank=True)

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['first_name', 'last_name']

    objects = UserManager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['university', 'student_index'],
                name='uq_user_university_student_index',
            ),
            models.CheckConstraint(
                condition=Q(anonymized_at__isnull=True) | Q(is_active=False),
                name='chk_user_anonymized_is_inactive',
            ),
        ]

    def __str__(self):
        return self.email

    @property
    def is_email_verified(self):
        return self.email_verified_at is not None

    def clean(self):
        super().clean()
        if self.anonymized_at:
            return
        self.email = (self.email or '').strip().lower()
        self.student_index = (self.student_index or '').strip() or None

        if self.is_staff:
            return
        if not self.university_id:
            raise ValidationError({'university': 'University is required.'})

        if not self.university.matches_email(self.email):
            raise ValidationError({
                'email': 'Use your university e-mail address '
                         f'(domain: {self.university.email_domain}).'
            })


class StudentBlock(models.Model):
    """A block stops messages and new orders between two students."""
    blocker = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='blocks_made',
    )
    blocked = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='blocks_received',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['blocker', 'blocked'], name='uq_student_block',
            ),
            models.CheckConstraint(
                condition=~Q(blocker=models.F('blocked')),
                name='chk_student_block_not_self',
            ),
        ]

    def __str__(self):
        return f'{self.blocker} blocked {self.blocked}'

    @classmethod
    def exists_between(cls, user_a, user_b):
        """True if either student has blocked the other."""
        return cls.objects.filter(
            Q(blocker=user_a, blocked=user_b)
            | Q(blocker=user_b, blocked=user_a)
        ).exists()

def default_token_expiry():
    """A verification link is valid for 24 hours."""
    return timezone.now() + timedelta(hours=24)


class EmailVerificationToken(models.Model):
    """Only a SHA-256 hash of the token is stored (64 hex characters)."""
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='verification_tokens',
    )
    token_hash = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=default_token_expiry)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(expires_at__gt=models.F('created_at')),
                name='chk_token_expiry_after_creation',
            ),
        ]

    def __str__(self):
        return f'Token for {self.user}'


class Report(models.Model):
    """
    A student reports another student, optionally about a specific listing.
    Handled by moderators in the admin.
    """

    class Reason(models.TextChoices):
        SPAM = 'SPAM', 'Spam'
        FRAUD = 'FRAUD', 'Fraud'
        HARASSMENT = 'HARASSMENT', 'Harassment'
        INAPPROPRIATE_CONTENT = 'INAPPROPRIATE_CONTENT', 'Inappropriate content'
        COUNTERFEIT = 'COUNTERFEIT', 'Counterfeit'
        OTHER = 'OTHER', 'Other'

    class Status(models.TextChoices):
        OPEN = 'OPEN', 'Open'
        REVIEWING = 'REVIEWING', 'Reviewing'
        RESOLVED = 'RESOLVED', 'Resolved'
        DISMISSED = 'DISMISSED', 'Dismissed'

    CLOSED_STATUSES = ('RESOLVED', 'DISMISSED')

    reporter = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='reports_made',
    )
    reported_student = models.ForeignKey(
        User, on_delete=models.PROTECT, related_name='reports_received',
    )
    listing = models.ForeignKey(
        'catalog.Listing', on_delete=models.PROTECT,
        null=True, blank=True, related_name='reports',
    )
    reason = models.CharField(max_length=30, choices=Reason.choices)
    details = models.TextField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.CheckConstraint(
                condition=~Q(reporter=models.F('reported_student')),
                name='chk_report_not_self',
            ),
            # resolved_at is set exactly when the report is closed.
            models.CheckConstraint(
                condition=(
                    Q(status__in=['RESOLVED', 'DISMISSED'],
                      resolved_at__isnull=False)
                    | (~Q(status__in=['RESOLVED', 'DISMISSED'])
                       & Q(resolved_at__isnull=True))
                ),
                name='chk_report_resolved_at_matches_status',
            ),
        ]
        indexes = [
            models.Index(
                fields=['created_at'],
                condition=Q(status__in=['OPEN', 'REVIEWING']),
                name='idx_report_open',
            ),
        ]

    def __str__(self):
        return f'Report #{self.pk}: {self.get_reason_display()}'

    def clean(self):
        super().clean()
        if self.listing_id and self.listing.seller_id != self.reported_student_id:
            raise ValidationError(
                {'listing': 'The listing must belong to the reported student.'}
            )

    def save(self, *args, **kwargs):
        if self.status in self.CLOSED_STATUSES:
            self.resolved_at = self.resolved_at or timezone.now()
        else:
            self.resolved_at = None
        super().save(*args, **kwargs)
