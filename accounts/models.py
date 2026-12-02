from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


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
