"""Cookie consent (SPEC §11): essential cookies only by default; analytics only after the
visitor allows it. The choice lives in one cookie, `{"v": 1, "analytics": true|false}`;
raising CONSENT_VERSION (for example when a new kind of cookie is added) asks again.

No analytics is wired yet: `ANALYTICS_ENABLED` stays off, so the bar is not shown, but
"Cookie settings" in the footer already works and `{% consent_allows "analytics" %}` is
the hook later scripts go into (templates/components/analytics.html).
"""

import json
from dataclasses import dataclass

from django.conf import settings
from django.http import HttpRequest, HttpResponse

from .cookies import CONSENT_COOKIE

CONSENT_VERSION = 1
MAX_AGE = 365 * 24 * 60 * 60  # 12 months
CATEGORIES = ("analytics",)


@dataclass(frozen=True)
class Consent:
    decided: bool = False
    analytics: bool = False

    def allows(self, category: str) -> bool:
        return category in CATEGORIES and self.decided and getattr(self, category)


def read(request: HttpRequest) -> Consent:
    cached = getattr(request, "_consent", None)
    if cached is not None:
        return cached
    try:
        data = json.loads(request.COOKIES.get(CONSENT_COOKIE, ""))
    except ValueError:
        data = None
    if isinstance(data, dict) and data.get("v") == CONSENT_VERSION:
        consent = Consent(decided=True, analytics=data.get("analytics") is True)
    else:
        consent = Consent()
    request._consent = consent
    return consent


def remember(request: HttpRequest, response: HttpResponse, *, analytics: bool) -> Consent:
    consent = Consent(decided=True, analytics=analytics)
    request._consent = consent
    response.set_cookie(
        CONSENT_COOKIE,
        json.dumps({"v": CONSENT_VERSION, "analytics": analytics}, separators=(",", ":")),
        max_age=MAX_AGE,
        httponly=True,
        samesite="Lax",
        secure=settings.SESSION_COOKIE_SECURE,
    )
    return consent


def banner_due(request: HttpRequest) -> bool:
    """The bar shows only while there is something optional to ask about."""
    return settings.ANALYTICS_ENABLED and not read(request).decided
