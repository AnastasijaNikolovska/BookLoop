from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification
from .services import mark_as_read

PER_PAGE = 20


@login_required
def notification_list(request):
    mine = request.user.notifications.all()
    kinds = set(mine.order_by().values_list("kind", flat=True).distinct())
    kind = request.GET.get("kind", "")
    shown = mine.filter(kind=kind) if kind in kinds else mine

    page = Paginator(
        shown.select_related("actor", "book__category"), PER_PAGE,
    ).get_page(request.GET.get("page"))

    return render(
        request,
        "notifications/notification_list.html",
        {
            "page": page,
            "pages": page.paginator.get_elided_page_range(page.number, on_each_side=1, on_ends=1),
            "kind": kind if kind in kinds else "",
            "kinds": [(value, label) for value, label in Notification.Kind.choices if value in kinds],
        },
    )


@login_required
def open_notification(request, notification_id):
    """Marks it as read and goes to the page it is about."""
    notification = get_object_or_404(request.user.notifications, pk=notification_id)
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=["read_at"])
    return redirect(notification.url)


@login_required
@require_POST
def read_notifications(request):
    """Marks one notification as read, or all of them."""
    chosen = request.POST.get("notification", "")
    if chosen.isdecimal():
        notification = get_object_or_404(request.user.notifications, pk=chosen)
        if notification.read_at is None:
            notification.read_at = timezone.now()
            notification.save(update_fields=["read_at"])
    else:
        mark_as_read(request.user)

    if request.headers.get("Accept") == "application/json":
        return JsonResponse({
            "unread": request.user.notifications.filter(read_at__isnull=True).count(),
        })
    return redirect("notifications:list")