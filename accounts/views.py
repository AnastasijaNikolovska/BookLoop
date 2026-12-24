import logging
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from catalog.models import Category, Listing
from .forms import ReportForm, StudentRegistrationForm

from .models import Report
from .services import create_verification_token, verify_email, anonymize_student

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

    categories = (
        Category.objects
        .annotate(
            book_count=Count(
                "books__listings",
                filter=Q(
                    books__listings__status=Listing.Status.AVAILABLE
                ),
            )
        )
        .order_by("name")
    )

    return render(
        request,
        "accounts/home.html",
        {
            "shelf": shelf,
            "newest": shelf[:5],
            "categories": categories,
        },
    )

@login_required
def profile(request):
    return render(
        request,
        "accounts/profile.html",
        {"user": request.user},
    )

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