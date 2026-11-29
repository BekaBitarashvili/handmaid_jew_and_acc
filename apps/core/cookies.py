"""Every cookie the site sets (SPEC §11). The Cookie Policy page shows this list under the
owner's text, so it can't drift from what the code does. Add a cookie here when you add
one in code (tests/core/test_cookies.py compares it with what responses set)."""

from dataclasses import dataclass

from django.conf import settings
from django.utils.translation import gettext_lazy as _

ESSENTIAL = "essential"
ANALYTICS = "analytics"

CONSENT_COOKIE = "cookie_consent"


@dataclass(frozen=True)
class Cookie:
    name: str
    purpose: str
    lifetime: str
    category: str = ESSENTIAL

    @property
    def is_essential(self) -> bool:
        return self.category == ESSENTIAL


def site_cookies() -> list[Cookie]:
    return [
        Cookie(
            settings.SESSION_COOKIE_NAME,
            _("Keeps your cart and checkout between pages (and the shop's own sign-in)."),
            _("2 weeks"),
        ),
        Cookie(
            settings.CSRF_COOKIE_NAME,
            _("Security: makes sure forms are sent from this site."),
            _("1 year"),
        ),
        Cookie(
            settings.LANGUAGE_COOKIE_NAME,
            _("Remembers the language you chose."),
            _("1 year"),
        ),
        Cookie("wishlist", _("Remembers the pieces you saved with the heart."), _("1 year")),
        Cookie(
            "messages",
            _("Carries a short notice to the next page (for example, “Added to cart”)."),
            _("Until the notice is shown"),
        ),
        Cookie(CONSENT_COOKIE, _("Remembers your cookie choice."), _("12 months")),
    ]
