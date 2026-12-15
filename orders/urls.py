from django.urls import path

from . import views

app_name = "orders"

urlpatterns = [
    path("", views.order_list, name="order_list"),
    path("place/", views.place_order, name="place_order"),
    path("<int:order_id>/", views.order_detail, name="order_detail"),
    path(
        "<int:order_id>/confirm/",
        views.confirm_order_view,
        name="confirm_order",
    ),
    path(
        "<int:order_id>/complete/",
        views.complete_order_view,
        name="complete_order",
    ),
    path(
        "<int:order_id>/cancel/",
        views.cancel_order_view,
        name="cancel_order",
    ),
    path(
        "<int:order_id>/review/",
        views.create_review_view,
        name="create_review",
    ),
]