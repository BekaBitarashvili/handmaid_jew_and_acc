"""Remove a customer's personal data from closed orders on request (SPEC §11).

Kept: order number, dates, items, prices and totals, payment status, delivery method,
city, consents and their versions (what the shop's books and the bank's records refer
to). Removed: name, email, phone, street address, recipient, gift note, delivery notes,
notes (also in the status history, they may mention the person), IP and browser, personal
values in the stored bank data, and the text of contact messages about the order. The old
order-page link stops working. Emails already sent and the bank's own records can't be
reached from here.
"""

import uuid

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from ..models import Order
from .lifecycle import history

ANONYMIZED_NAME = "—"
# Keys in a bank's request / callback data that can hold personal values (any case,
# anywhere in the JSON). Whole objects under the "person" keys are dropped.
PERSONAL_KEYS = {
    "email", "phone", "phone_number", "mobile", "name", "first_name", "last_name",
    "full_name", "address", "address_line", "city", "ip", "ip_address", "user_agent",
    "card_holder", "cardholder", "cardholder_name", "pan", "masked_pan", "card_mask",
}  # fmt: skip
PERSON_KEYS = {"buyer", "payer", "customer", "shipping", "billing", "client"}
CLOSED = (Order.Status.DELIVERED, Order.Status.CANCELLED)


class CannotAnonymize(Exception):
    pass


def can_anonymize(order: Order) -> bool:
    return order.anonymized_at is None and order.status in CLOSED


def _scrub(value):
    if isinstance(value, dict):
        cleaned = {}
        for key, inner in value.items():
            lowered = str(key).lower()
            if lowered in PERSON_KEYS:
                continue
            cleaned[key] = "" if lowered in PERSONAL_KEYS else _scrub(inner)
        return cleaned
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    return value


@transaction.atomic
def anonymize_order(order: Order, by=None) -> Order:
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.anonymized_at is not None:
        return order  # already done: nothing more to remove
    if order.status not in CLOSED:
        raise CannotAnonymize(
            _(
                "Only delivered or cancelled orders can be anonymized (an open order still "
                "needs the address)."
            )
        )
    order.first_name = ANONYMIZED_NAME
    order.last_name = ""
    order.email = f"anonymized-{order.pk}@example.invalid"
    order.phone = ""
    order.address_line = ""
    order.delivery_notes = ""
    order.recipient_name = ""
    order.recipient_phone = ""
    order.gift_note = ""
    order.customer_note = ""
    order.internal_notes = ""
    order.attention_reason = ""
    order.ip_address = None
    order.user_agent = ""
    order.checkout_token = ""
    order.public_token = uuid.uuid4()  # the old link (in emails) stops showing anything
    order.anonymized_at = timezone.now()
    order.save()

    order.history.exclude(note="").update(note="")
    for payment in order.payments.all():
        payment.raw_request = _scrub(payment.raw_request)
        payment.raw_callbacks = _scrub(payment.raw_callbacks)
        payment.save(update_fields=["raw_request", "raw_callbacks", "updated_at"])
    from apps.pages.contact import anonymize_message

    for message in order.contact_messages.all():
        anonymize_message(message)

    history(order, order.status, note=_("Personal data removed on request."), by=by)
    return order
