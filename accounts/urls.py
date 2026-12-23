from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path(
        "profile/",
        views.profile,
        name="profile"
    ),
    path(
        "delete-account/",
        views.delete_account,
        name="delete_account",
    ),
    path(
        "report/<int:listing_id>/",
        views.create_report,
        name="create_report",
    ),
    path(
        "register/",
        views.register,
        name="register",
    ),
    path(
        "verify/<str:raw_token>/",
        views.verify_email_view,
        name="verify_email",
    ),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="accounts/login.html",
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),
]