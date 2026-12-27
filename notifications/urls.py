from django.urls import path

from . import views

app_name = "notifications"

urlpatterns = [
    path("", views.notification_list, name="list"),
    path("choices/", views.notification_choices, name="choices"),
    path("read/", views.read_notifications, name="read"),
    path("<int:notification_id>/open/", views.open_notification, name="open"),
]