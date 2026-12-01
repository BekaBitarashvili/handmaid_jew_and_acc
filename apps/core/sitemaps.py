"""XML sitemaps (SPEC §12, Phase 2): one file per section and language, listed by
/sitemap.xml. Every URL carries its translated-slug alternates (ka, en, x-default = ka).

A page is listed in a language only when that language's page is indexable — the same
conditions the views use for `noindex` (placeholder legal / About text, an FAQ without
questions, unpublished products). Pages that are always noindex (cart, checkout,
wishlists, order pages, account, cookie settings) are never listed.
"""

from collections.abc import Callable
from dataclasses import dataclass

from django.contrib.sitemaps import Sitemap
from django.urls import reverse
from django.utils import translation

from apps.catalog.models import Category, Product
from apps.core.seo import DEFAULT_LANGUAGE, LANGUAGES


class LanguageSitemap(Sitemap):
    """A sitemap of one language. Subclasses give `items()`, `shown(item, lang)` and
    `path(item)` (called with the language active)."""

    def __init__(self, language: str):
        self.language = language

    def shown(self, item, language: str) -> bool:
        return True

    def path(self, item) -> str:
        raise NotImplementedError

    def lastmod(self, item):
        return getattr(item, "updated_at", None)

    def _location(self, item, language: str, domain: str, protocol: str) -> str:
        with translation.override(language):
            return f"{protocol}://{domain}{self.path(item)}"

    def get_urls(self, page=1, site=None, protocol=None):
        protocol = self.get_protocol(protocol)
        domain = self.get_domain(site)
        urls = []
        for item in self.paginator.page(page).object_list:
            if not self.shown(item, self.language):
                continue
            languages = [lang for lang in LANGUAGES if self.shown(item, lang)]
            alternates = [
                {"lang_code": lang, "location": self._location(item, lang, domain, protocol)}
                for lang in languages
            ]
            if DEFAULT_LANGUAGE in languages:
                alternates.append(
                    {
                        "lang_code": "x-default",
                        "location": self._location(item, DEFAULT_LANGUAGE, domain, protocol),
                    }
                )
            urls.append(
                {
                    "item": item,
                    "location": self._location(item, self.language, domain, protocol),
                    "lastmod": self.lastmod(item),
                    "changefreq": None,
                    "priority": None,
                    "alternates": alternates,
                }
            )
        return urls


@dataclass(frozen=True)
class StaticPage:
    url_name: str
    shown_in: Callable[[str], bool] | None = None
    updated_at: object = None


def _page_indexable(key: str) -> Callable[[str], bool]:
    def check(language: str) -> bool:
        from apps.pages.models import Page

        page = Page.objects.filter(key=key).prefetch_related("sections").first()
        if page is None:
            return False
        with translation.override(language):
            return not page.is_placeholder

    return check


def _sale_running(language: str) -> bool:
    """The Sale page only while a sale has listed pieces (otherwise it is an empty page)."""
    from apps.catalog.queries import (
        COLLECTION_SALE,
        ProductFilters,
        filter_products,
        listed_products,
    )

    return filter_products(listed_products(), ProductFilters(), collection=COLLECTION_SALE).exists()


def _has_faq(language: str) -> bool:
    from apps.pages.services import has_faq

    return has_faq()


class PagesSitemap(LanguageSitemap):
    def items(self):
        from apps.pages.models import Page

        pages = [
            StaticPage("pages:home"),
            StaticPage("catalog:shop"),
            StaticPage("catalog:new"),
            StaticPage("catalog:sale", _sale_running),
            StaticPage("pages:about", _page_indexable(Page.Key.ABOUT)),
            StaticPage("pages:contact"),
            StaticPage("pages:commission"),
            StaticPage("pages:faq", _has_faq),
        ]
        pages += [
            StaticPage(Page.URL_NAMES[key], _page_indexable(key))
            for key in (
                Page.Key.TERMS,
                Page.Key.PRIVACY,
                Page.Key.SHIPPING_RETURNS,
                Page.Key.COOKIES,
            )
        ]
        return pages

    def shown(self, item: StaticPage, language: str) -> bool:
        return item.shown_in is None or item.shown_in(language)

    def path(self, item: StaticPage) -> str:
        return reverse(item.url_name)


class CategorySitemap(LanguageSitemap):
    def items(self):
        return Category.objects.filter(is_active=True).order_by("sort_order", "pk")

    def lastmod(self, item):
        return None

    def path(self, item: Category) -> str:
        return item.get_absolute_url()


class ProductSitemap(LanguageSitemap):
    """Active and sold pieces (a sold page stays live, SPEC §6.2)."""

    def items(self):
        return Product.objects.filter(
            status__in=(Product.Status.ACTIVE, Product.Status.SOLD)
        ).order_by("pk")

    def lastmod(self, item: Product):
        return item.updated_at

    def path(self, item: Product) -> str:
        return item.get_absolute_url()


SECTIONS = {"pages": PagesSitemap, "categories": CategorySitemap, "products": ProductSitemap}

# "pages-ka", "pages-en", "categories-ka", …
SITEMAPS = {
    f"{name}-{language}": cls(language) for name, cls in SECTIONS.items() for language in LANGUAGES
}
