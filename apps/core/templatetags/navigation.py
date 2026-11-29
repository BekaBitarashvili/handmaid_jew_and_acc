"""Navigation helpers that only show links whose views exist yet.

Phase 1/2 add the shop, archive, stones and about pages; the header picks them
up automatically once their URL names resolve, without template edits.
"""

from dataclasses import dataclass

from django import template
from django.urls import NoReverseMatch, reverse
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

register = template.Library()

MAIN_NAV = (
    ("catalog:shop", _("Shop")),
    # Own context: Georgian uses a shorter word in the header than in page titles.
    ("catalog:new", pgettext_lazy("main nav", "New Arrivals")),
    ("catalog:sale", _("Sale")),
    ("pages:about", _("About")),
    ("pages:contact", _("Contact")),
)


@dataclass(frozen=True)
class NavItem:
    label: str
    url: str
    active: bool


def _reverse_or_none(name: str) -> str | None:
    try:
        return reverse(name)
    except NoReverseMatch:
        return None


@register.simple_tag(takes_context=True)
def main_nav(context) -> list[NavItem]:
    request = context.get("request")
    path = request.path if request else ""
    found = [(label, url) for name, label in MAIN_NAV if (url := _reverse_or_none(name))]
    # /shop/new/ also starts with /shop/: the longest matching URL wins.
    matches = [url for _label, url in found if path.startswith(url)]
    active = max(matches, key=len) if matches else None
    return [NavItem(label=str(label), url=url, active=url == active) for label, url in found]


@register.simple_tag
def faq_url() -> str:
    """The FAQ link once the owner has added questions ("" until then)."""
    from apps.pages.services import has_faq

    return reverse("pages:faq") if has_faq() else ""


@register.simple_tag
def url_if_exists(name: str) -> str:
    """`{% url_if_exists "cart:detail" as cart_url %}` -> "" when the view doesn't exist yet."""
    return _reverse_or_none(name) or ""
