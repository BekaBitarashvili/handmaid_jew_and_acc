"""Client IP behind our proxies, and a small cache-based rate limiter (SPEC §12).

In production Caddy sits in front of Django, so `REMOTE_ADDR` is the proxy for every
visitor. `TRUSTED_PROXY_COUNT` says how many proxies of ours add themselves to
`X-Forwarded-For`; the client is the entry that many places from the right. Anything left
of it was sent by the client and can be forged, so it is never used.
"""

import ipaddress

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _


def _valid(ip: str) -> str | None:
    try:
        return str(ipaddress.ip_address(ip.strip()))
    except ValueError:
        return None


def client_ip(request: HttpRequest) -> str | None:
    remote = request.META.get("REMOTE_ADDR") or None
    proxies = settings.TRUSTED_PROXY_COUNT
    if proxies <= 0:
        return remote
    chain = [part for part in request.META.get("HTTP_X_FORWARDED_FOR", "").split(",") if part]
    if len(chain) < proxies:  # not sent through our proxy (e.g. a container healthcheck)
        return remote
    return _valid(chain[-proxies]) or remote


def client_ip_for_axes(request: HttpRequest, *args, **kwargs) -> str | None:
    """django-axes calls this with extra arguments (AXES_CLIENT_IP_CALLABLE)."""
    return client_ip(request)


def limited(request: HttpRequest, scope: str, limit: int, window: int) -> bool:
    """Count this request against `limit` per `window` seconds for the client's IP; True
    once it goes over. Every call counts (also the ones that are refused)."""
    key = f"rate:{scope}:{client_ip(request)}"
    cache.add(key, 0, window)
    try:
        return cache.incr(key) > limit
    except ValueError:  # expired in between, or a dummy cache (tests): don't block
        return False


def too_many(request: HttpRequest) -> HttpResponse:
    """The polite "slow down" page (HTTP 429), in the shop's design."""
    return render(
        request,
        "core/too_many.html",
        {"message": _("Too many attempts. Please wait a few minutes and try again.")},
        status=429,
    )
