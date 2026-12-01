"""Per-page SEO data (SPEC §12): title, description, canonical, hreflang, robots,
Open Graph and JSON-LD. Views build a `Seo`; templates/components/seo_head.html renders it."""

import json
from collections.abc import Callable
from dataclasses import dataclass, field

from django.http import HttpRequest
from django.urls import reverse, translate_url
from django.utils import translation
from django.utils.html import strip_tags
from django.utils.safestring import SafeString, mark_safe
from django.utils.text import Truncator
from django.utils.translation import gettext as _

LANGUAGES = ("ka", "en")
DEFAULT_LANGUAGE = "ka"  # x-default (SPEC §3)
OG_LOCALES = {"ka": "ka_GE", "en": "en_US"}


@dataclass
class Seo:
    title: str
    description: str = ""
    canonical: str = ""
    alternates: dict[str, str] = field(default_factory=dict)  # language -> absolute URL
    noindex: bool = False
    og_type: str = "website"
    og_image: str = ""
    og_image_alt: str = ""
    og_image_width: int = 0
    og_image_height: int = 0
    json_ld: list[dict] = field(default_factory=list)


def describe(*candidates: str, length: int = 155) -> str:
    """First non-empty candidate as plain text, cut at a word boundary."""
    for text in candidates:
        plain = " ".join(strip_tags(text or "").split())
        if plain:
            return Truncator(plain).chars(length)
    return ""


def alternates(request: HttpRequest, url_for: Callable[[], str]) -> dict[str, str]:
    """Absolute URL of the same page in every language (`url_for` runs per language)."""
    result = {}
    for lang in LANGUAGES:
        with translation.override(lang):
            result[lang] = request.build_absolute_uri(url_for())
    return result


def path_alternates(request: HttpRequest) -> dict[str, str]:
    """Fallback for pages without their own Seo: re-resolve the current path per language."""
    return {
        lang: request.build_absolute_uri(translate_url(request.path, lang)) for lang in LANGUAGES
    }


def json_ld(data: dict) -> SafeString:
    """JSON for <script type="application/ld+json">, safe against "</script>" in content."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for char, escape in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026")):
        text = text.replace(char, escape)
    return mark_safe(text)  # noqa: S308 (escaped above)


def breadcrumbs(request: HttpRequest, items: list[tuple[str, str]]) -> dict:
    """schema.org BreadcrumbList from (name, path) pairs."""
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": position,
                "name": name,
                "item": request.build_absolute_uri(path),
            }
            for position, (name, path) in enumerate(items, start=1)
        ],
    }


def simple_seo(
    request: HttpRequest, name: str, title: str, *, noindex: bool = False, **kwargs
) -> Seo:
    """SEO for a plain page addressed by URL name (About, Contact, Account, Cart, Wishlist)."""
    from apps.core.models import SiteSettings

    brand = SiteSettings.load().brand_name
    return Seo(
        title=f"{title} | {brand}",
        description=describe(_("Handmade jewelry with natural stones")),
        canonical=request.build_absolute_uri(reverse(name, kwargs=kwargs or None)),
        alternates=alternates(request, lambda: reverse(name, kwargs=kwargs or None)),
        noindex=noindex,
    )


OG_SIZE = (1200, 630)
OG_CACHE_SECONDS = 60 * 60 * 24


def default_og_image(request: HttpRequest) -> dict | None:
    """The image for pages without their own (SPEC §12): Site settings' photo for shared
    links, else the first hero slide; cropped to 1200×630 JPEG (the most widely read
    format). Cached per source file (a new upload gets a new name)."""
    from django.core.cache import cache
    from easy_thumbnails.files import get_thumbnailer

    from apps.core.models import SiteSettings
    from apps.pages.models import HeroSlide

    site = SiteSettings.load()
    source, alt = site.og_image, site.brand_name
    if not source:
        slide = HeroSlide.objects.filter(is_active=True).first()
        if slide is None:
            return None
        source, alt = slide.image, slide.title
    key = f"og-default:v1:{source.name}"
    data = cache.get(key)
    if data is None:
        thumbnailer = get_thumbnailer(source)
        thumbnailer.thumbnail_extension = "jpg"
        thumbnailer.thumbnail_quality = 85
        thumb = thumbnailer.get_thumbnail({"size": OG_SIZE, "crop": True, "upscale": True})
        data = {"url": thumb.url, "width": thumb.width, "height": thumb.height}
        cache.set(key, data, OG_CACHE_SECONDS)
    return {**data, "url": request.build_absolute_uri(data["url"]), "alt": alt}


def site_json_ld(request: HttpRequest) -> list[dict]:
    """Organization + WebSite for the home page (SPEC §12): name, logo, social profiles,
    contact. (Google retired the sitelinks search box in 2024, so no SearchAction.)"""
    from apps.core.models import SiteSettings

    site = SiteSettings.load()
    home = request.build_absolute_uri("/")
    organization = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": site.brand_name,
        "url": home,
    }
    if site.logo:
        organization["logo"] = request.build_absolute_uri(site.logo.url)
    profiles = [
        url
        for url in (site.instagram_url, site.facebook_url, site.pinterest_url, site.tiktok_url)
        if url
    ]
    if profiles:
        organization["sameAs"] = profiles
    contact = {
        k: v for k, v in (("email", site.contact_email), ("telephone", site.contact_phone)) if v
    }
    if contact:
        organization["contactPoint"] = {
            "@type": "ContactPoint",
            "contactType": "customer service",
            "availableLanguage": ["Georgian", "English"],
            **contact,
        }
    website = {
        "@context": "https://schema.org",
        "@type": "WebSite",
        "name": site.brand_name,
        "url": home,
        "inLanguage": ["ka", "en"],
    }
    return [organization, website]
