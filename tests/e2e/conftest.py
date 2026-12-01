"""Browser tests (Playwright, SPEC §12): a keyboard-only purchase with the fake provider,
focus handling of the menu and cart drawer, reduced motion, and axe (WCAG 2.1 AA).

Not part of the default run (they need a browser): `uv run pytest -m e2e`. CI installs
Chromium; locally `--browser-channel msedge` (or chrome) uses an installed browser.
The CSS must be built first: `uv run python scripts/tailwind.py build`.
"""

import json
import os
from pathlib import Path

import pytest
from django.utils import translation

from apps.catalog.models import Product
from apps.core.models import SiteSettings
from apps.orders.models import DeliveryOption
from apps.pages.models import FAQGroup, FAQItem, Page
from tests.catalog.factories import CategoryFactory, ProductFactory, ProductImageFactory

FOCUS_LOG = os.environ.get("E2E_FOCUS_LOG")  # write the Tab order here (a11y report)


def pytest_collection_modifyitems(config, items):
    here = Path(__file__).parent
    for item in items:
        if here in Path(str(item.fspath)).parents:
            item.add_marker(pytest.mark.e2e)


@pytest.fixture(scope="session")
def _e2e_media(tmp_path_factory):
    return tmp_path_factory.mktemp("e2e-media")


@pytest.fixture(autouse=True)
def _isolated_media(settings, _e2e_media):
    """One media folder for the whole browser session: the live server thread outlives
    each test, and a per-test MEDIA_ROOT (tests/conftest.py) left it reading photos from
    the previous test's folder."""
    settings.MEDIA_ROOT = _e2e_media


@pytest.fixture(scope="session", autouse=True)
def _allow_sync_orm_in_playwright():
    # Playwright's sync API runs an event loop in this thread; the ORM calls made by the
    # tests between browser steps (and the test database setup) are still plain
    # synchronous code. Session-wide, but only active when e2e tests run.
    previous = os.environ.get("DJANGO_ALLOW_ASYNC_UNSAFE")
    os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"
    yield
    if previous is None:
        os.environ.pop("DJANGO_ALLOW_ASYNC_UNSAFE", None)
    else:
        os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = previous


@pytest.fixture
def shop(transactional_db):
    """A small shop: one category, two available pieces with photos, a sold piece, two
    delivery options, an FAQ question and a Terms text."""
    site = SiteSettings.load()
    site.brand_name = "Atelier"
    site.contact_email = "shop@example.com"
    site.owner_notification_email = "owner@example.com"
    site.save()
    category = CategoryFactory(name_en="Necklaces", name_ka="ყელსაბამები")
    pieces = []
    for n in range(2):
        product = ProductFactory(
            category=category,
            status=Product.Status.ACTIVE,
            name_en=f"Amber necklace {n}",
            name_ka=f"ქარვის ყელსაბამი {n}",
        )
        ProductImageFactory(product=product, alt_en="Amber on linen", alt_ka="ქარვა")
        pieces.append(product)
    sold = ProductFactory(category=category, status=Product.Status.SOLD, name_en="Sold piece")
    DeliveryOption.objects.create(
        code="courier_regions", name_en="Courier", name_ka="კურიერი", price=600, sort_order=0
    )
    DeliveryOption.objects.create(
        code="pickup",
        name_en="Pickup",
        name_ka="გატანა",
        price=0,
        sort_order=1,
        requires_address=False,
    )
    group = FAQGroup.objects.create(title_en="Care", title_ka="მოვლა")
    FAQItem.objects.create(
        group=group,
        question_en="How?",
        question_ka="როგორ?",
        answer_en="<p>Gently.</p>",
        answer_ka="<p>ფრთხილად.</p>",
    )
    Page.objects.filter(key="terms").update(body_en="<p>Terms.</p>", body_ka="<p>წესები.</p>")
    return {"pieces": pieces, "sold": sold, "category": category}


def url_of(obj, lang: str) -> str:
    with translation.override(lang):
        return obj.get_absolute_url()


FOCUS_INFO = """() => {
  const el = document.activeElement;
  if (!el || el === document.body) return {tag: 'body', name: '', ring: false};
  const ring = (node) => {
    if (!node) return false;
    const s = getComputedStyle(node);
    return (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none';
  };
  const label = el.closest('label');
  const labelText = el.labels && el.labels[0] && el.labels[0].innerText;
  const name = (el.getAttribute('aria-label') || labelText || el.innerText || el.value
    || el.name || el.id || '').trim().replace(/\\s+/g, ' ').slice(0, 60);
  return {tag: el.tagName.toLowerCase(), type: el.type || '', name,
          ring: ring(el) || ring(label) || ring(el.parentElement)};
}"""


class KeyboardWalk:
    """Moves with Tab (and Shift+Tab) only, records every stop and whether it shows a
    focus ring."""

    def __init__(self, page, title: str):
        self.page = page
        self.title = title
        self.stops: list[dict] = []

    def stop(self) -> dict:
        info = self.page.evaluate(FOCUS_INFO)
        info["url"] = self.page.url
        self.stops.append(info)
        return info

    def tab_to(self, selector: str, limit: int = 120, back: bool = False) -> None:
        target = self.page.locator(selector).first
        target.wait_for(state="attached")
        for _ in range(limit):
            self.page.keyboard.press("Shift+Tab" if back else "Tab")
            self.stop()
            if target.evaluate("el => el === document.activeElement"):
                return
        raise AssertionError(f"{selector!r} not reachable with the keyboard on {self.page.url}")

    def missing_rings(self) -> list[dict]:
        return [s for s in self.stops if s["tag"] != "body" and not s["ring"]]

    def save(self) -> None:
        if not FOCUS_LOG:
            return
        path = Path(FOCUS_LOG)
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        data[self.title] = self.stops
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


@pytest.fixture
def walk(page):
    walks = []

    def make(title: str) -> KeyboardWalk:
        walks.append(KeyboardWalk(page, title))
        return walks[-1]

    yield make
    for item in walks:
        item.save()
