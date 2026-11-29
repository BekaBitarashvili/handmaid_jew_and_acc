"""Pages: legal text versions (SPEC §11: orders record which terms / privacy text was
accepted) and the FAQ."""

from collections.abc import Iterable

from django.db.models import Prefetch
from django.utils import timezone

from .models import FAQGroup, FAQItem, Page


def save_page(page: Page, changed_fields: Iterable[str]) -> Page:
    """Save a page edited in the admin; a changed text (any language) is a new version."""
    if any(name == "body" or name.startswith("body_") for name in changed_fields):
        page.version += 1
        page.text_updated_at = timezone.now()
    page.save()
    return page


def accepted_versions() -> dict[str, int]:
    """Current versions of the texts a customer accepts at checkout (0 = no text yet)."""
    versions = dict(
        Page.objects.filter(key__in=(Page.Key.TERMS, Page.Key.PRIVACY)).values_list(
            "key", "version"
        )
    )
    return {
        "terms_version": versions.get(Page.Key.TERMS, 0),
        "privacy_version": versions.get(Page.Key.PRIVACY, 0),
    }


def faq_groups() -> list[FAQGroup]:
    """Groups with their shown questions, in the owner's order; empty groups left out."""
    shown = FAQItem.objects.filter(is_active=True).order_by("sort_order", "pk")
    groups = FAQGroup.objects.prefetch_related(Prefetch("items", queryset=shown, to_attr="shown"))
    return [group for group in groups if group.shown]


def has_faq() -> bool:
    return FAQItem.objects.filter(is_active=True).exists()
