"""Security headers (SPEC §12): Content-Security-Policy per area and Permissions-Policy.

Storefront policy (CONTENT_SECURITY_POLICY in settings): everything comes from our own
origin — scripts, styles, fonts, HTMX requests — plus product photos from the media host.
No 'unsafe-inline', no 'unsafe-eval': Alpine runs as its CSP build (no `new Function`),
HTMX has eval off (`htmx-config` meta), templates carry no inline <script> or style="".

Admin policy (ADMIN_CONTENT_SECURITY_POLICY): django-unfold ships Alpine's standard build
and inline scripts and styles, so the admin needs 'unsafe-inline' 'unsafe-eval'. It still
allows our own origin only (no outside hosts), may not be framed and posts only to itself;
it sits behind the staff login with 2FA.
"""

from csp.middleware import CSPMiddleware, PolicyParts
from csp.utils import default_config
from django.conf import settings
from django.http import HttpRequest, HttpResponseBase

PERMISSIONS_POLICY = ", ".join(
    f"{feature}=()"
    for feature in (
        "accelerometer",
        "camera",
        "display-capture",
        "geolocation",
        "gyroscope",
        "magnetometer",
        "microphone",
        "midi",
        "payment",
        "usb",
        "interest-cohort",
        "browsing-topics",
    )
)


def is_admin(request: HttpRequest) -> bool:
    return request.path_info.startswith(f"/{settings.ADMIN_URL}")


class SiteCSPMiddleware(CSPMiddleware):
    """django-csp with the admin's own policy (see the module docstring)."""

    def get_policy_parts(
        self, request: HttpRequest, response: HttpResponseBase, report_only: bool = False
    ) -> PolicyParts:
        parts = super().get_policy_parts(request, response, report_only=report_only)
        if not report_only and parts.config is None and is_admin(request):
            parts.config = default_config(settings.ADMIN_CONTENT_SECURITY_POLICY["DIRECTIVES"])
            parts.nonce = None  # a nonce would make browsers ignore 'unsafe-inline'
        return parts


class PermissionsPolicyMiddleware:
    """Switch off browser features the shop never uses (Django doesn't send this header)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request: HttpRequest):
        response = self.get_response(request)
        response.headers.setdefault("Permissions-Policy", PERMISSIONS_POLICY)
        return response
