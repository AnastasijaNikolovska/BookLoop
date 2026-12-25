from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from notifications.services import mark_as_read
from .models import Order
from .services import (
    cancel_order,
    complete_order,
    confirm_order,
    create_review,
    get_seller_rating,
    place_order as place_order_service,
)


@login_required
@require_POST
def place_order(request):
    """
    Creates an order from one or more selected listings.

    Expected POST field:
        listing_ids: one or more listing IDs.
    """
    raw_listing_ids = request.POST.getlist("listing_ids")

    # Accept only positive integer IDs.
    if not raw_listing_ids or any(
            not value.isdecimal() or int(value) <= 0
            for value in raw_listing_ids
    ):
        messages.error(request, "Please select valid listings.")
        return redirect("catalog:marketplace")

    listing_ids = [int(value) for value in raw_listing_ids]

    try:
        order = place_order_service(
            buyer=request.user,
            listing_ids=listing_ids,
        )

        messages.success(
            request,
            "Your order has been placed. The seller has 48 hours to confirm it.",
        )

        return redirect(
            "orders:order_detail",
            order_id=order.pk,
        )

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))
        return redirect("catalog:marketplace")

def _describe(order, user):
    """Adds the short texts that the order list shows."""
    order.is_selling = order.seller_id == user.pk
    order.has_expired = (
        order.status == Order.Status.PENDING
        and order.expires_at <= timezone.now()
    )
    has_review = getattr(order, "review", None) is not None

    order.needs_you = False
    order.action_text = "See order"

    if order.has_expired:
        order.state_text = "Not confirmed in time"
    elif order.status == Order.Status.PENDING and order.is_selling:
        order.state_text = "Waiting for you"
        order.action_text = "Confirm or decline"
        order.needs_you = True
    elif order.status == Order.Status.PENDING:
        order.state_text = "Waiting for the seller"
    elif order.status == Order.Status.CONFIRMED:
        order.state_text = "Meet and hand over"
    elif (
        order.status == Order.Status.COMPLETED
        and not order.is_selling
        and not has_review
    ):
        order.state_text = "How was it?"
        order.action_text = "Rate the seller"
    else:
        order.state_text = order.get_status_display()

    return order


@login_required
def order_list(request):
    """
    Displays all orders in which the current student is a buyer or seller.
    """
    orders = (
        Order.objects
        .filter(
            Q(buyer=request.user) | Q(seller=request.user)
        )
        .select_related("buyer", "seller", "review")
        .prefetch_related(
            "items__listing__book__category",
        )
        .annotate(total=Sum("items__price_at_purchase"))
        .order_by("-order_date")
    )

    return render(
        request,
        "orders/order_list.html",
        {
            "orders": [
                _describe(order, request.user) for order in orders
            ],
        },
    )


@login_required
def order_detail(request, order_id):
    """
    Displays an order only to its buyer or seller.
    """
    order = get_object_or_404(
        Order.objects.filter(
            Q(buyer=request.user) | Q(seller=request.user)
        ).select_related(
            "buyer",
            "seller",
            "cancelled_by",
        ).prefetch_related(
            "items__listing__book__category",
        ),
        pk=order_id,
    )

    mark_as_read(request.user, about=f"order:{order.pk}")
    review = getattr(order, "review", None)

    seller_rating = get_seller_rating(order.seller)

    return render(
        request,
        "orders/order_detail.html",
        {
            "order": order,
            "items": order.items.all(),
            "review": review,
            "seller_rating": seller_rating,
            "is_buyer": request.user.pk == order.buyer_id,
            "is_seller": request.user.pk == order.seller_id,
            "is_expired": order.expires_at <= timezone.now(),
        },
    )

@login_required
@require_POST
def confirm_order_view(request, order_id):
    """
    Allows the seller to confirm a pending order.
    """
    try:
        confirm_order(
            order_id=order_id,
            actor=request.user,
        )

        messages.success(
            request,
            "The order has been confirmed.",
        )

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))

    return redirect(
        "orders:order_detail",
        order_id=order_id,
    )


@login_required
@require_POST
def complete_order_view(request, order_id):
    """
    Allows either participant to complete a confirmed order.
    """
    try:
        complete_order(
            order_id=order_id,
            actor=request.user,
        )

        messages.success(
            request,
            "The order has been marked as completed.",
        )

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))

    return redirect(
        "orders:order_detail",
        order_id=order_id,
    )


@login_required
@require_POST
def cancel_order_view(request, order_id):
    """
    Allows either participant to cancel a pending or confirmed order.
    """
    reason = request.POST.get("reason", "").strip()

    try:
        cancel_order(
            order_id=order_id,
            actor=request.user,
            reason=reason,
        )

        messages.success(
            request,
            "The order has been cancelled.",
        )

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))

    return redirect(
        "orders:order_detail",
        order_id=order_id,
    )


@login_required
@require_POST
def create_review_view(request, order_id):
    """
    Allows the buyer to review the seller after order completion.
    """
    rating = request.POST.get("rating", "").strip()
    comment = request.POST.get("comment", "").strip()

    try:
        if not rating.isdecimal():
            raise ValidationError("Please select a valid rating.")

        create_review(
            order_id=order_id,
            actor=request.user,
            rating=int(rating),
            comment=comment,
        )

        messages.success(
            request,
            "Your review has been submitted.",
        )

    except ValidationError as error:
        messages.error(request, " ".join(error.messages))

    return redirect(
        "orders:order_detail",
        order_id=order_id,
    )


