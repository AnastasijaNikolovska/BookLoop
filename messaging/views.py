from django.contrib import messages as django_messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.models import StudentBlock
from catalog.models import Listing
from notifications.services import mark_as_read
from . import services
from .forms import MessageForm
from .models import Conversation, Message


def _conversations_for(user):
    """All conversations of this student, newest first."""
    latest_message = Message.objects.filter(
        conversation=OuterRef("pk")
    ).order_by("-sent_at")

    return (
        Conversation.objects
        .filter(Q(buyer=user) | Q(listing__seller=user))
        .select_related(
            "listing",
            "listing__book",
            "listing__book__category",
            "buyer",
            "listing__seller",
        )
        .annotate(
            latest_message_text=Subquery(
                latest_message.values("text")[:1]
            ),
            latest_message_sender_id=Subquery(
                latest_message.values("sender_id")[:1]
            ),
            unread_count=Count(
                "messages",
                filter=(
                        Q(messages__is_read=False)
                        & ~Q(messages__sender=user)
                ),
            ),
        )
        .order_by("-last_message_at")
    )


@login_required
def conversation_list(request):
    return render(
        request,
        "messaging/conversation_list.html",
        {"conversations": _conversations_for(request.user)},
    )


@login_required
@require_POST
def start_conversation(request, listing_id):
    listing = get_object_or_404(
        Listing.objects.select_related("seller"),
        pk=listing_id,
    )

    try:
        conversation = services.start_conversation(request.user, listing)
    except ValidationError as error:
        django_messages.error(request, " ".join(error.messages))
        return redirect("catalog:marketplace")

    return redirect(
        "messaging:conversation_detail",
        conversation_id=conversation.id,
    )


@login_required
def conversation_detail(request, conversation_id):
    conversation = get_object_or_404(
        Conversation.objects.select_related(
            "listing",
            "listing__book",
            "buyer",
            "listing__seller",
        ),
        pk=conversation_id,
    )

    if not conversation.has_participant(request.user):
        django_messages.error(
            request,
            "You do not have permission to access this conversation.",
        )
        return redirect("messaging:conversation_list")

    if request.method == "POST":
        form = MessageForm(request.POST)

        if form.is_valid():
            try:
                services.send_message(
                    conversation, request.user, form.cleaned_data["text"],
                )
                return redirect(
                    "messaging:conversation_detail",
                    conversation_id=conversation.id,
                )
            except ValidationError as error:
                form.add_error("text", error)
    else:
        form = MessageForm()

    conversation.messages.filter(
        is_read=False
    ).exclude(
        sender=request.user
    ).update(is_read=True)

    mark_as_read(request.user, about=f"conversation:{conversation.pk}")
    conversation_messages = conversation.messages.select_related(
        "sender"
    ).all()

    is_buyer = conversation.buyer_id == request.user.pk
    other = conversation.seller if is_buyer else conversation.buyer

    return render(
        request,
        "messaging/conversation_detail.html",
        {
            "conversation": conversation,
            "other": other,
            "is_blocked": StudentBlock.exists_between(request.user, other),
            "conversations": _conversations_for(request.user),
            "conversation_messages": conversation_messages,
            "form": form,
        },
    )
