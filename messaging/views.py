from django.contrib import messages as django_messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from catalog.models import Listing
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
def start_conversation(request, listing_id):
    listing = get_object_or_404(
        Listing,
        pk=listing_id,
        status="AVAILABLE",
    )

    if listing.seller_id == request.user.id:
        django_messages.error(
            request,
            "You cannot message yourself.",
        )
        return redirect(
            "catalog:listing_detail",
            listing_id=listing.id,

        )

    conversation, created = Conversation.objects.get_or_create(
        listing=listing,
        buyer=request.user,
    )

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
            message = form.save(commit=False)
            message.conversation = conversation
            message.sender = request.user
            message.save()

            conversation.last_message_at = timezone.now()
            conversation.save(update_fields=["last_message_at"])

            return redirect(
                "messaging:conversation_detail",
                conversation_id=conversation.id,
            )
    else:
        form = MessageForm()

    conversation.messages.filter(
        is_read=False
    ).exclude(
        sender=request.user
    ).update(is_read=True)

    conversation_messages = conversation.messages.select_related(
        "sender"
    ).all()

    return render(
        request,
        "messaging/conversation_detail.html",
        {
            "conversation": conversation,
            "conversations": _conversations_for(request.user),
            "conversation_messages": conversation_messages,
            "form": form,
        },
    )