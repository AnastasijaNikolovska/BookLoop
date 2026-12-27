from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Notification, NotificationChoice
from .services import choices_for, mark_as_read

PER_PAGE = 20

ABOUT = {
    Notification.Kind.MESSAGE: ("New messages", "When another student writes to you"),
    Notification.Kind.ORDER: ("Orders", "Requests, confirmations and cancellations"),
    Notification.Kind.EXCHANGE: ("Exchange offers", "New offers and answers"),
    Notification.Kind.SAVED: ("Saved books", "Back on sale, cheaper or sold"),
    Notification.Kind.REVIEW: ("New reviews", "When a buyer rates you"),
}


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


@login_required
def notification_choices(request):
    """The student chooses what to get on the site and by email."""
    if request.method == "POST":
        for kind in Notification.Kind.values:
            NotificationChoice.objects.update_or_create(
                user=request.user, kind=kind,
                defaults={
                    "on_site": f"{kind}-site" in request.POST,
                    "by_email": f"{kind}-email" in request.POST,
                },
            )
        if request.headers.get("Accept") == "application/json":
            return JsonResponse({"saved": True})
        messages.success(request, "Your choices are saved.")
        return redirect("notifications:choices")

    choices = choices_for(request.user)
    return render(
        request,
        "notifications/choices.html",
        {
            "rows": [
                {"kind": kind, "name": name, "help": text,
                 "on_site": choices[kind][0], "by_email": choices[kind][1]}
                for kind, (name, text) in ABOUT.items()
            ],
        },
    )