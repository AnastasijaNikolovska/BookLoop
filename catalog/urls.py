from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("", views.marketplace, name="marketplace"),
    path("create/", views.create_listing, name="create_listing"),
    path("listing/<int:listing_id>/", views.listing_detail, name="listing_detail", ),

    path("listing/<int:listing_id>/save/", views.save_book, name="save_book"),
    path("saved/", views.saved_books, name="saved_books"),

    path("my-listings/", views.my_listings, name="my_listings"),
    path("listing/<int:listing_id>/edit/", views.edit_listing, name="edit_listing", ),
    path("listing/<int:listing_id>/mark-sold/", views.mark_listing_as_sold, name="mark_listing_as_sold", ),
    path("listing/<int:listing_id>/remove/", views.remove_listing, name="remove_listing",),
]
