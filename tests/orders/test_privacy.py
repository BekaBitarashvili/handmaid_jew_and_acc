"""Anonymizing an order on the customer's request (SPEC §11)."""

import pytest
from django.urls import reverse

from apps.orders.models import Order
from apps.orders.services import (
    CannotAnonymize,
    anonymize_order,
    can_anonymize,
    change_status,
    confirm_payment,
)
from apps.pages.models import ContactMessage
from apps.payments.models import Payment

from .helpers import order_for, piece

pytestmark = pytest.mark.django_db
S = Order.Status


def delivered_order(**extra):
    order = order_for(
        piece(),
        recipient_name="Tamar",
        recipient_phone="+995599112233",
        gift_wrap=True,
        gift_note="Happy birthday",
        delivery_notes="Ring twice",
        **extra,
    )
    Payment.objects.create(
        order=order,
        provider="fake",
        provider_order_id="p-1",
        amount=order.total,
        status=Payment.Status.PAID,
        raw_request={
            "id": "p-1",
            "buyer": {"name": "Nino"},
            "email": "nino@example.com",
            "amount": order.total,
        },
        raw_callbacks=[{"status": "paid", "payer": {"phone": "+995555"}, "card_mask": "4111"}],
    )
    order = confirm_payment(order.pk)
    for step in (S.PROCESSING, S.SHIPPED, S.DELIVERED):
        order = change_status(order, step, note="Called Nino", customer_note="Tomorrow")
    Order.objects.filter(pk=order.pk).update(
        internal_notes="Nino prefers mornings", ip_address="203.0.113.5", user_agent="Firefox"
    )
    order.refresh_from_db()
    return order


class TestService:
    def test_removes_personal_data_and_keeps_the_books(self, en):
        order = delivered_order()
        old_token = order.public_token
        kept = (
            order.number,
            order.total,
            order.subtotal,
            order.created_at,
            order.paid_at,
            order.payment_status,
            order.delivery_name,
            order.city,
            order.consent_terms,
            order.terms_version,
        )
        items = list(order.items.values_list("product_name", "unit_price", "qty"))
        ContactMessage.objects.create(
            name="Nino",
            email="nino@example.com",
            message="Where?",
            order=order,
            order_number=order.number,
        )

        order = anonymize_order(order)

        assert order.first_name == "—" and order.last_name == ""
        assert order.email == f"anonymized-{order.pk}@example.invalid"
        for field in (
            "phone",
            "address_line",
            "delivery_notes",
            "recipient_name",
            "recipient_phone",
            "gift_note",
            "customer_note",
            "internal_notes",
            "user_agent",
        ):
            assert getattr(order, field) == "", field
        assert order.ip_address is None and order.anonymized_at is not None
        assert order.public_token != old_token
        assert (
            order.number,
            order.total,
            order.subtotal,
            order.created_at,
            order.paid_at,
            order.payment_status,
            order.delivery_name,
            order.city,
            order.consent_terms,
            order.terms_version,
        ) == kept
        assert list(order.items.values_list("product_name", "unit_price", "qty")) == items
        notes = list(order.history.values_list("note", flat=True))
        assert notes[-1] == "Personal data removed on request."
        assert all(note == "" for note in notes[:-1])
        payment = order.payments.get()
        assert payment.raw_request == {"id": "p-1", "email": "", "amount": order.total}
        assert payment.raw_callbacks == [{"status": "paid", "card_mask": ""}]
        message = ContactMessage.objects.get()
        assert (message.name, message.message, message.phone) == ("—", "", "")
        assert message.anonymized_at is not None

    def test_the_old_order_link_shows_nothing(self, client, en):
        order = delivered_order()
        url = order.get_absolute_url()
        anonymize_order(order)
        assert client.get(url).status_code == 404

    def test_open_orders_are_refused(self, en):
        order = order_for(piece())
        assert not can_anonymize(order)
        with pytest.raises(CannotAnonymize):
            anonymize_order(order)

    def test_cancelled_orders_can_be_anonymized(self, en):
        order = order_for(piece())
        order = change_status(order, S.CANCELLED)
        assert can_anonymize(order)
        assert anonymize_order(order).anonymized_at

    def test_twice_is_harmless(self, en):
        order = anonymize_order(delivered_order())
        when = order.anonymized_at
        again = anonymize_order(order)
        assert again.anonymized_at == when
        assert again.history.filter(note="Personal data removed on request.").count() == 1
        assert not can_anonymize(again)


class TestAdmin:
    def test_button_confirmation_and_result(self, admin_client, en):
        order = delivered_order()
        change = reverse("admin:orders_order_change", args=[order.pk])
        url = reverse("admin:orders_order_anonymize", args=[order.pk])
        assert url in admin_client.get(change).content.decode()
        page = admin_client.get(url).content.decode()
        assert "ამის გაუქმება შეუძლებელია." in page  # "This can't be undone." (Georgian admin)
        assert admin_client.post(url, {}).status_code == 200  # not confirmed: asks again
        order.refresh_from_db()
        assert order.anonymized_at is None
        assert admin_client.post(url, {"confirmed": "yes"}).url == change
        order.refresh_from_db()
        assert order.anonymized_at is not None
        html = admin_client.get(change).content.decode()
        assert "პერსონალური მონაცემები წაშლილია" in html and url not in html
        assert f"mailto:{order.email}" not in html and 'href="tel:"' not in html

    def test_no_button_for_open_orders(self, admin_client, en):
        order = order_for(piece())
        url = reverse("admin:orders_order_anonymize", args=[order.pk])
        html = admin_client.get(reverse("admin:orders_order_change", args=[order.pk]))
        assert url not in html.content.decode()
        assert admin_client.post(url, {"confirmed": "yes"}).status_code == 302
        order.refresh_from_db()
        assert order.anonymized_at is None

    def test_bulk_action_skips_open_orders(self, admin_client, en):
        done = delivered_order()
        open_order = order_for(piece())
        changelist = reverse("admin:orders_order_changelist") + "?view=all"
        data = {"action": "anonymize_selected", "_selected_action": [done.pk, open_order.pk]}
        confirm = admin_client.post(changelist, data).content.decode()
        assert done.number in confirm and open_order.number in confirm
        admin_client.post(changelist, {**data, "confirmed": "yes"})
        done.refresh_from_db()
        open_order.refresh_from_db()
        assert done.anonymized_at and open_order.anonymized_at is None

    def test_contact_message_action(self, admin_client):
        message = ContactMessage.objects.create(name="Nino", email="n@example.com", message="Hi")
        admin_client.post(
            reverse("admin:pages_contactmessage_changelist") + "?view=all",
            {"action": "anonymize", "_selected_action": [message.pk]},
        )
        message.refresh_from_db()
        assert message.anonymized_at and message.message == ""
