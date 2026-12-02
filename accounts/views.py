from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import send_mail
from django.core.exceptions import ValidationError
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse

from .forms import StudentRegistrationForm
from .services import create_verification_token
from .services import verify_email


def register(request):
    if request.method == "POST":
        form = StudentRegistrationForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                user = form.save()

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

            messages.success(
                request,
                "Registration successful. Check your email "
                "to verify your account.",
            )
            return redirect("accounts:register")

    else:
        form = StudentRegistrationForm()

    return render(request, "accounts/register.html", {"form": form})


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
        {"user": user},
    )

def home(request):
    return render(request, "accounts/home.html")

@login_required
def profile(request):
    return render(
        request,
        "accounts/profile.html",
        {"user": request.user},
    )