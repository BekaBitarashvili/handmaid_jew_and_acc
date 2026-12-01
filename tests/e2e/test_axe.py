"""axe-core (WCAG 2.0 / 2.1, levels A and AA) on the shop's pages, in both languages and
at phone and desktop width."""

import pytest
from axe_playwright_python.sync_playwright import Axe

from .conftest import url_of

WCAG = {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}
axe = Axe()


def pages(shop, lang: str) -> dict[str, str]:
    return {
        "home": f"/{lang}/",
        "shop": f"/{lang}/shop/",
        "product": url_of(shop["pieces"][0], lang),
        "sold product": url_of(shop["sold"], lang),
        "about": f"/{lang}/about/",
        "contact": f"/{lang}/contact/",
        "commission": f"/{lang}/commission/?product={shop['sold'].sku}",
        "faq": f"/{lang}/faq/",
        "terms": f"/{lang}/terms/",
        "privacy (placeholder)": f"/{lang}/privacy/",
        "cart (empty)": f"/{lang}/cart/",
        "wishlist (empty)": f"/{lang}/wishlist/",
        "search": f"/{lang}/shop/?q=amber",
        "404": f"/{lang}/no-such-page/",
    }


def violations(page) -> list[str]:
    result = axe.run(page, options=WCAG)
    return [
        f"{v['id']} ({v['impact']}): {v['help']} — "
        + "; ".join(node["target"][0] for node in v["nodes"][:3])
        for v in result.response["violations"]
    ]


@pytest.mark.parametrize("width", [375, 1280])
@pytest.mark.parametrize("lang", ["ka", "en"])
def test_pages_have_no_wcag_violations(page, live_server, shop, lang, width):
    page.set_viewport_size({"width": width, "height": 900})
    found = {}
    for name, path in pages(shop, lang).items():
        page.goto(f"{live_server.url}{path}")
        if problems := violations(page):
            found[name] = problems
    assert found == {}


@pytest.mark.parametrize("lang", ["ka", "en"])
def test_states_after_interaction(page, live_server, shop, lang):
    """Open drawer, checkout with errors, the mobile menu, a contact form with errors."""
    found = {}
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(f"{live_server.url}{url_of(shop['pieces'][0], lang)}")
    page.locator(f'main form[action="/{lang}/cart/add/"] button.btn-dark').click()
    page.locator("dialog.cart-drawer[open]").wait_for()
    found["drawer"] = violations(page)

    page.goto(f"{live_server.url}/{lang}/checkout/")
    page.locator('main form button[type="submit"].btn-dark').click()
    page.locator("#checkout-errors").wait_for()
    found["checkout errors"] = violations(page)

    page.goto(f"{live_server.url}/{lang}/contact/")
    page.locator('#contact-form button[type="submit"]').click()
    page.locator('#contact-form [role="alert"]').wait_for()
    found["contact errors"] = violations(page)

    page.set_viewport_size({"width": 375, "height": 740})
    page.goto(f"{live_server.url}/{lang}/")
    page.locator('header button[aria-controls="mobile-menu"]').click()
    page.locator('header button[aria-expanded="true"]').wait_for()
    found["mobile menu"] = violations(page)
    assert {k: v for k, v in found.items() if v} == {}


@pytest.mark.parametrize("lang", ["ka", "en"])
def test_reflow_at_320_px(page, live_server, shop, lang):
    """WCAG 1.4.10: content fits 320 CSS px (= 400% zoom of a 1280 px window) without
    scrolling sideways."""
    page.set_viewport_size({"width": 320, "height": 640})
    too_wide = {}
    for name, path in pages(shop, lang).items():
        page.goto(f"{live_server.url}{path}")
        width = page.evaluate("document.documentElement.scrollWidth")
        if width > 320:
            too_wide[name] = width
    assert too_wide == {}
