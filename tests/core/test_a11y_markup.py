"""Accessibility guards that need no browser (the Phase 2 audit's findings): ARIA
references and in-page links must point at elements that exist, ids must be unique."""

import re
from collections import Counter

import pytest

from tests.catalog.factories import ProductFactory
from tests.orders.helpers import courier, piece

pytestmark = pytest.mark.django_db

DESCRIBEDBY = re.compile(r'aria-describedby="([^"]*)"')
IDS = re.compile(r'\sid="([^"]+)"')


def check(html: str) -> None:
    ids = IDS.findall(html)
    duplicates = [name for name, count in Counter(ids).items() if count > 1]
    assert duplicates == [], f"duplicate ids: {duplicates}"
    for refs in DESCRIBEDBY.findall(html):
        for ref in refs.split():
            assert ref in ids, f"aria-describedby points to a missing #{ref}"


def test_contact_form_empty_and_with_errors(client, en):
    check(client.get("/en/contact/").content.decode())
    check(client.post("/en/contact/", {"email": "x"}).content.decode())


def test_commission_form_with_errors(client, en):
    check(client.post("/en/commission/", {"email": "x"}).content.decode())


def test_checkout_error_summary_links_lead_somewhere(client, en):
    variant = piece()
    courier()
    client.post("/en/cart/add/", {"variant": variant.pk})
    html = client.post("/en/checkout/", {}).content.decode()
    check(html)
    summary = html.split('id="checkout-errors"', 1)[1].split("</div>", 1)[0]
    targets = re.findall(r'href="#([^"]*)"', summary)
    assert targets and all(targets)
    ids = IDS.findall(html)
    assert [t for t in targets if t not in ids] == []
    assert 'id="id_delivery"' in html and 'id="id_payment_method"' in html


def test_photo_placeholder_without_text_is_hidden_from_screen_readers(client, en):
    from apps.catalog.models import Product

    sold = ProductFactory(status=Product.Status.SOLD)
    html = client.get(f"/en/commission/?product={sold.sku}").content.decode()
    assert 'role="img" aria-label=""' not in html
