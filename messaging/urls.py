from django.urls import path
from . import views

app_name = "messaging"

urlpatterns = [
    path("", views.conversation_list, name="conversation_list"),
    path(
        "listing/<int:listing_id>/",
        views.start_conversation,
        name="start_conversation",
    ),
    path(
        "conversation/<int:conversation_id>/",
        views.conversation_detail,
        name="conversation_detail",
    ),
]