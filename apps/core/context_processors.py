from django.conf import settings
from django.http import HttpRequest
from django.utils.functional import SimpleLazyObject

from .models import SiteSettings


def site_settings(request: HttpRequest) -> dict:
    """Expose SiteSettings as `site_settings`; queried only if a template uses it."""
    return {"site_settings": SimpleLazyObject(SiteSettings.load)}


def cookie_consent(request: HttpRequest) -> dict:
    """`consent` (the visitor's choice) and whether the cookie bar is due."""
    from . import consent

    return {
        "consent": SimpleLazyObject(lambda: consent.read(request)),
        "cookie_banner_due": consent.banner_due(request),
        "analytics_enabled": settings.ANALYTICS_ENABLED,
    }
