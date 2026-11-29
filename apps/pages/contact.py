"""Contact messages (SPEC §6.1, pulled forward into 1f): store, then email the owner and
send the customer an auto-reply, both by huey after the transaction commits."""

from django.db import transaction

from apps.orders.models import Order

from .models import ContactMessage


def receive(data: dict, language: str) -> ContactMessage:
    number = data.get("order_number", "")
    message = ContactMessage.objects.create(
        name=data["name"],
        email=data["email"],
        phone=data.get("phone", ""),
        order_number=number,
        order=Order.objects.filter(number=number).first() if number else None,
        message=data["message"],
        language=language,
    )
    from .tasks import send_contact_emails

    message_id = message.pk
    transaction.on_commit(lambda: send_contact_emails(message_id))
    return message


def mark_handled(message: ContactMessage) -> None:
    from django.utils import timezone

    if message.handled_at is None:
        message.handled_at = timezone.now()
        message.save(update_fields=["handled_at"])


def anonymize_message(message: ContactMessage) -> None:
    """Remove the sender's details and the text (on request, SPEC §11)."""
    from django.utils import timezone

    if message.anonymized_at is not None:
        return
    message.name = "—"
    message.email = f"anonymized-{message.pk}@example.invalid"
    message.phone = ""
    message.message = ""
    message.anonymized_at = timezone.now()
    message.save(update_fields=["name", "email", "phone", "message", "anonymized_at"])
