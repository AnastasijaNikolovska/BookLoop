from django.utils import timezone
from django.utils.functional import SimpleLazyObject

from messaging.services import unread_count
from orders.models import Order


def navigation(request):
    """Numbers shown in the navigation bar on every page."""
    user = getattr(request, "user", None)

    def load():
        if user is None or not user.is_authenticated:
            return {"messages": 0, "orders": 0}

        return {
            "messages": unread_count(user),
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

    # Lazy: the database is only used on pages that show the navigation.
    return {
        "nav_counts": SimpleLazyObject(load),
        "saved_ids": SimpleLazyObject(load_saved),
    }

