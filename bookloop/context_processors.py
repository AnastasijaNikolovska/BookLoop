from django.utils import timezone
from django.utils.functional import SimpleLazyObject

from messaging.services import unread_count
from orders.models import Order


def navigation(request):
    """Numbers shown in the navigation bar on every page."""
    user = getattr(request, "user", None)

    def load():
        if user is None or not user.is_authenticated:
            return {"messages": 0, "orders": 0, "notifications": 0, "exchanges": 0}

        return {
            "messages": unread_count(user),
            "notifications": user.notifications.filter(read_at__isnull=True).count(),
            # Offers that wait for this student's answer.
            "exchanges": user.swaps_received.filter(
                status="PENDING", expires_at__gt=timezone.now(),
            ).count(),
            # Orders that wait for this seller's answer.
            "orders": Order.objects.filter(
                seller=user,
                status=Order.Status.PENDING,
                expires_at__gt=timezone.now(),
            ).count(),
        }

    def load_saved():
        if user is None or not user.is_authenticated:
            return set()
        return set(user.saved_listings.values_list("listing_id", flat=True))

    def load_notifications():
        if user is None or not user.is_authenticated:
            return []
        return list(user.notifications.select_related("actor")[:5])

    # Lazy: the database is only used on pages that show the navigation.
    return {
        "nav_counts": SimpleLazyObject(load),
        "saved_ids": SimpleLazyObject(load_saved),
        "nav_notifications": SimpleLazyObject(load_notifications),
    }

