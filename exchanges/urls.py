from django.urls import path

from . import views

app_name = "exchanges"

urlpatterns = [
    path("", views.exchange_list, name="list"),
    path("new/<int:listing_id>/", views.propose, name="propose"),
    path("<int:exchange_id>/", views.exchange_detail, name="detail"),
    path("<int:exchange_id>/accept/", views.accept, name="accept"),
    path("<int:exchange_id>/complete/", views.complete, name="complete"),
    path("<int:exchange_id>/close/", views.close, name="close"),
]