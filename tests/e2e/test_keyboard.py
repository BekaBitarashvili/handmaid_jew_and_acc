"""Keyboard-only walkthroughs (SPEC §9: keyboard navigable; WCAG 2.1.1, 2.4.3, 2.4.7)."""

import re

import pytest
from playwright.sync_api import expect

from apps.orders.models import Order

from .conftest import url_of

DESKTOP = {"width": 1280, "height": 900}
PHONE = {"width": 375, "height": 740}


@pytest.mark.parametrize("lang", ["en", "ka"])
def test_purchase_with_the_keyboard_only(page, live_server, shop, walk, lang):
    page.set_viewport_size(DESKTOP)
    piece = shop["pieces"][0]
    keys = walk(f"purchase-{lang}")
    page.goto(f"{live_server.url}/{lang}/")

    # The first Tab stop is the skip link, and it moves focus to the content.
    page.keyboard.press("Tab")
    first = keys.stop()
    assert first["tag"] == "a" and page.evaluate("document.activeElement.hash") == "#main"
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "main"

    # Header → Shop
    keys.tab_to(f'header nav a[href="/{lang}/shop/"]', back=True)
    page.keyboard.press("Enter")
    page.wait_for_url(f"**/{lang}/shop/")

    # Shop → the piece
    keys.tab_to(f'main a[href="{url_of(piece, lang)}"]:not([tabindex="-1"])')
    page.keyboard.press("Enter")
    page.wait_for_url(f"**{url_of(piece, lang)}")

    # Add to cart → the drawer opens with focus inside it
    keys.tab_to(f'main form[action="/{lang}/cart/add/"] button.btn-dark')
    page.keyboard.press("Enter")
    drawer = page.locator("dialog.cart-drawer")
    expect(drawer).to_have_attribute("open", "")
    assert page.evaluate("!!document.activeElement.closest('dialog.cart-drawer')")

    # Drawer → cart page → checkout
    keys.tab_to(f'dialog.cart-drawer a[href="/{lang}/cart/"]')
    page.keyboard.press("Enter")
    page.wait_for_url(f"**/{lang}/cart/")
    keys.tab_to(f'main a[href="/{lang}/checkout/"]')
    page.keyboard.press("Enter")
    page.wait_for_url(f"**/{lang}/checkout/")

    # Sending the empty form: the error summary takes focus and links to the fields.
    keys.tab_to('main form button[type="submit"].btn-dark')
    page.keyboard.press("Enter")
    expect(page.locator("#checkout-errors")).to_be_focused()
    expect(page.locator("#id_first_name")).to_have_attribute("aria-invalid", "true")
    dead_links = page.evaluate(
        """() => [...document.querySelectorAll('#checkout-errors a[href^="#"]')]
            .map(a => a.hash).filter(hash => !hash || !document.querySelector(hash))"""
    )
    assert dead_links == [], "error summary links that go nowhere"

    fields = {
        "#id_first_name": "Nino",
        "#id_last_name": "Beridze",
        "#id_email": "nino@example.com",
        "#id_phone": "555123456",
    }
    for selector, value in fields.items():
        keys.tab_to(selector)
        page.keyboard.press("Control+A")
        page.keyboard.type(value)

    # Delivery: Tab into the radio group, arrow keys to "pickup" (no address needed).
    keys.tab_to('input[name="delivery"]')
    pickup = page.locator('input[name="delivery"][data-address="0"]')
    for _ in range(4):
        if pickup.is_checked():
            break
        page.keyboard.press("ArrowDown")
    expect(pickup).to_be_checked()

    keys.tab_to('input[name="payment_method"]')
    page.keyboard.press("Space")
    expect(page.locator('input[name="payment_method"]').first).to_be_checked()

    for consent in ("#id_consent_terms", "#id_consent_privacy"):
        keys.tab_to(consent)
        page.keyboard.press("Space")
        expect(page.locator(consent)).to_be_checked()

    keys.tab_to('main form button[type="submit"].btn-dark')
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/payments/fake/"))

    # The (fake) bank page, then the order page.
    keys.tab_to('button[name="decision"][value="paid"]')
    page.keyboard.press("Enter")
    page.wait_for_url(re.compile(r"/order/"))
    order = Order.objects.get()
    assert order.payment_status == "paid" and order.email == "nino@example.com"
    expect(page.locator("main")).to_contain_text(order.number)

    assert keys.missing_rings() == [], "focus without a visible ring"


def test_mobile_menu_traps_focus_and_closes_with_escape(page, live_server, shop, walk):
    page.set_viewport_size(PHONE)
    keys = walk("mobile-menu")
    page.goto(f"{live_server.url}/en/")
    burger = 'header button[aria-controls="mobile-menu"]'
    keys.tab_to(burger)
    page.keyboard.press("Enter")
    expect(page.locator(burger)).to_have_attribute("aria-expanded", "true")
    for _ in range(25):  # focus never leaves the bar + menu
        page.keyboard.press("Tab")
        keys.stop()
        assert page.evaluate("!!document.activeElement.closest('header, #mobile-menu')")
    page.keyboard.press("Escape")
    expect(page.locator(burger)).to_have_attribute("aria-expanded", "false")
    assert page.evaluate(f"document.activeElement === document.querySelector('{burger}')"), (
        "focus returns to the menu button"
    )
    assert keys.missing_rings() == []


def test_cart_drawer_escape_returns_focus(page, live_server, shop, walk):
    page.set_viewport_size(DESKTOP)
    piece = shop["pieces"][1]
    keys = walk("cart-drawer")
    page.goto(f"{live_server.url}{url_of(piece, 'en')}")
    add = 'main form[action="/en/cart/add/"] button.btn-dark'
    keys.tab_to(add)
    page.keyboard.press("Enter")
    drawer = page.locator("dialog.cart-drawer")
    expect(drawer).to_have_attribute("open", "")
    for _ in range(15):  # a modal dialog: Tab stays inside (or goes to the browser UI)
        page.keyboard.press("Tab")
        info = keys.stop()
        if info["tag"] != "body":
            assert page.evaluate("!!document.activeElement.closest('dialog.cart-drawer')")
    page.keyboard.press("Escape")
    expect(drawer).not_to_have_attribute("open", "")
    # A one-of-a-kind piece: "Add to cart" turned into "In your cart"; focus goes there.
    returned = page.evaluate(
        """() => {
            const el = document.activeElement;
            return {inCart: el.hasAttribute('data-cart-return'), shown: el.checkVisibility()};
        }"""
    )
    assert returned == {"inCart": True, "shown": True}


def test_reduced_motion_turns_animation_off(page, live_server, shop):
    page.emulate_media(reduced_motion="reduce")
    page.set_viewport_size(PHONE)
    page.goto(f"{live_server.url}/en/")
    durations = page.evaluate(
        """() => [...document.querySelectorAll('*')].flatMap(el => {
            const s = getComputedStyle(el);
            return [s.transitionDuration, s.animationDuration]
              .flatMap(v => v.split(',').map(
                x => parseFloat(x) * (x.trim().endsWith('ms') ? 1 : 1000)));
        })"""
    )
    assert max(durations) <= 1, "a transition or animation still runs with reduced motion"
