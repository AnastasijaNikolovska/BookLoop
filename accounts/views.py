import logging
from datetime import timedelta
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.messages.views import SuccessMessageMixin
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.views.decorators.http import require_POST

from catalog.models import Listing

from catalog.saved import picked_for

from catalog.subjects import group_by_area, subjects_with_counts
from .forms import (
    ProfileForm,
    ReportForm,
    ResendVerificationForm,
    StudentRegistrationForm,
)
from .models import Report, StudentBlock, User
from .services import (
    anonymize_student,
    block_student,
    create_verification_token,
    unblock_student,
    verify_email,
)

logger = logging.getLogger(__name__)


def register(request):
    if request.method == "POST":
        form = StudentRegistrationForm(request.POST)

        if form.is_valid():
            try:
                # If the email fails, the account is not saved either.
                with transaction.atomic():
                    user = form.save()
                    _send_verification_email(request, user)
            except (SMTPException, OSError):
                logger.exception("Verification email could not be sent.")
                form.add_error(
                    None,
                    "We couldn't send the verification email, so your "
                    "account was not created. Please try again in a few "
                    "minutes.",
                )
            else:
                messages.success(
                    request,
                    "Registration successful. Check your email "
                    "to verify your account.",
                )
                return redirect("accounts:register")

    else:
        form = StudentRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


def _send_verification_email(request, user):
    raw_token = create_verification_token(user)

    verification_url = request.build_absolute_uri(
        reverse(
            "accounts:verify_email",
            kwargs={"raw_token": raw_token},
        )
    )

    send_mail(
        subject="Verify your BookLoop account",
        message=(
            f"Hello {user.first_name},\n\n"
            "Thank you for registering with BookLoop.\n"
            "Please verify your email address using this link:\n\n"
            f"{verification_url}\n\n"
            "This link expires in 24 hours."
        ),
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[user.email],
        fail_silently=False,
    )


def verify_email_view(request, raw_token):
    try:
        user = verify_email(raw_token)
    except ValidationError:
        return render(
            request,
            "accounts/verification_failed.html",
            status=400,
        )

    return render(
        request,
        "accounts/verification_success.html",
        {"verified_user": user},
    )


def home(request):
    available = (
        Listing.objects
        .filter(status=Listing.Status.AVAILABLE)
        .select_related("book", "book__category", "seller")
        .prefetch_related("book__authors")
        .order_by("-created_at")
    )
    shelf = list(available[:12])

    subjects = subjects_with_counts()
    popular = sorted(subjects, key=lambda s: (-s.book_count, s.name))[:11]

    return render(
        request,
        "accounts/home.html",
        {
            "shelf": shelf,
            "newest": shelf[:5],
            "picked": picked_for(request.user),
            "subjects": subjects,
            "areas": [area for area, group in group_by_area(subjects)],
            "popular": popular,
        },
    )


@login_required
def profile(request):
    # A separate copy, so a rejected name does not show in the navigation.
    student = User.objects.get(pk=request.user.pk)
    form = ProfileForm(request.POST or None, instance=student)

    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your profile has been saved.")
        return redirect("accounts:profile")

    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "blocks": (
                StudentBlock.objects
                .filter(blocker=request.user)
                .select_related("blocked")
                .order_by("-created_at")
            ),
        },
    )


@login_required
@require_POST
def block(request, user_id):
    student = get_object_or_404(User, pk=user_id, is_active=True)

    try:
        block_student(request.user, student)
        messages.success(
            request,
            f"You have blocked {student.first_name}. "
            "You can undo this in your profile.",
        )
    except ValidationError as error:
        messages.error(request, " ".join(error.messages))

    return redirect("accounts:profile")


@login_required
@require_POST
def unblock(request, user_id):
    student = get_object_or_404(User, pk=user_id)
    unblock_student(request.user, student)
    messages.success(request, f"You have unblocked {student.first_name}.")
    return redirect("accounts:profile")


def resend_verification(request):
    form = ResendVerificationForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        student = User.objects.filter(
            email__iexact=form.cleaned_data["email"],
            email_verified_at__isnull=True,
            anonymized_at__isnull=True,
        ).first()

        # At most one email every two minutes for each student.
        just_sent = student and student.verification_tokens.filter(
            created_at__gt=timezone.now() - timedelta(minutes=2),
        ).exists()

        if student and not just_sent:
            try:
                with transaction.atomic():
                    _send_verification_email(request, student)
            except (SMTPException, OSError):
                logger.exception("Verification email could not be sent.")

        # The same answer every time, so nobody can find out
        # which email addresses have an account.
        messages.success(
            request,
            "If this email has an account that is not verified yet, "
            "a new link is on its way.",
        )
        return redirect("accounts:login")

    return render(
        request,
        "accounts/resend_verification.html",
        {"form": form},
    )


class NewPasswordView(SuccessMessageMixin, auth_views.PasswordResetConfirmView):
    """The page behind the link in the password email."""

    template_name = "accounts/password_new.html"
    success_url = reverse_lazy("accounts:login")
    success_message = "Your new password is saved. You can log in now."


class ChangePasswordView(SuccessMessageMixin, auth_views.PasswordChangeView):
    template_name = "accounts/password_new.html"
    success_url = reverse_lazy("accounts:profile")
    success_message = "Your new password is saved."
    extra_context = {"validlink": True}


@login_required
def create_report(request, listing_id):
    if not request.user.is_active or not request.user.is_email_verified:
        messages.error(
            request,
            "You must have an active, verified account to submit a report."
        )
        return redirect("home")

    listing = get_object_or_404(
        Listing.objects.select_related("seller", "book"),
        pk=listing_id,
    )

    if listing.seller_id == request.user.id:
        messages.error(
            request,
            "You cannot report your own listing."
        )
        return redirect(
            "catalog:listing_detail",
            listing_id=listing.id,
        )

    already_reported = Report.objects.filter(
        reporter=request.user,
        listing=listing,
    ).exclude(status__in=Report.CLOSED_STATUSES).exists()

    if already_reported:
        messages.info(
            request,
            "You have already reported this listing. "
            "The moderators will look at it.",
        )
        return redirect(
            "catalog:listing_detail",
            listing_id=listing.id,
        )

    if request.method == "POST":
        form = ReportForm(
            request.POST,
            reporter=request.user,
            listing=listing,
        )

        if form.is_valid():
            try:
                form.save()

                messages.success(
                    request,
                    "Your report has been submitted successfully."
                )
                return redirect(
                    "catalog:listing_detail",
                    listing_id=listing.id,
                )

            except ValidationError as error:
                form.add_error(None, error)

    else:
        form = ReportForm(
            reporter=request.user,
            listing=listing,
        )

    return render(
        request,
        "accounts/create_report.html",
        {
            "form": form,
            "listing": listing,
        },
    )


@login_required
@require_POST
def delete_account(request):
    try:
        anonymize_student(request.user)

        logout(request)

        messages.success(
            request,
            "Your account has been successfully deleted."
        )

        return redirect("home")

    except ValidationError as error:
        messages.error(request, str(error))
        return redirect("accounts:profile")
