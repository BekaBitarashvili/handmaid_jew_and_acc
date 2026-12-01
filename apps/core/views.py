from csp.constants import UNSAFE_INLINE
from csp.decorators import csp_update
from django.conf import settings
from django.db import connection
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from . import consent
from .design_tokens import (
    DECORATIVE,
    SURFACES,
    TEXT,
    color_tokens,
    contrast,
    georgian_size_adjust,
)
from .ratelimit import limited, too_many
from .seo import simple_seo

GEORGIAN_SAMPLE = "ხელნაკეთი სამკაულები ბუნებრივი ქვებით"
LATIN_SAMPLE = "Handmade jewelry with natural stones"


@never_cache
@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness + database check for container healthchecks and uptime monitors."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return JsonResponse({"status": "error", "database": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


# Pages with no search value and private token URLs (SPEC §12). Pages that are merely
# noindex stay crawlable, so search engines can see their noindex.
ROBOTS_DISALLOWED = (
    ("cart:detail", {}),
    ("orders:checkout", {}),
    ("wishlist:shared", {"token": "x"}),
    ("orders:detail", {"token": "00000000-0000-0000-0000-000000000000"}),
)


@require_GET
def robots_txt(request: HttpRequest) -> HttpResponse:
    """robots.txt: the sitemap, and the cart / checkout / order and payment pages kept out.
    The admin path is deliberately not listed (that would publish it)."""
    from django.utils import translation

    from .seo import LANGUAGES

    lines = ["User-agent: *"]
    for lang in LANGUAGES:
        with translation.override(lang):
            for name, kwargs in ROBOTS_DISALLOWED:
                path = reverse(name, kwargs=kwargs or None)
                if kwargs:  # token URLs: block the whole folder
                    path = path.rstrip("/").rsplit("/", 1)[0] + "/"
                lines.append(f"Disallow: {path}")
            lines.append(f"Disallow: /{lang}/payments/")
    lines.append("Disallow: /payments/")
    lines.append(f"Sitemap: {request.build_absolute_uri(reverse('sitemap'))}")
    body = "\n".join(lines) + "\n"
    response = HttpResponse(body, content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=86400"
    return response


def _static_redirect(path: str):
    """Browsers and iOS request some icons at the site root; point them at static files.

    Temporary (302) redirect, cached for a day: the hashed static URL changes when
    the icon is replaced, so a permanent redirect would pin the old file.
    """

    @require_GET
    def view(request: HttpRequest) -> HttpResponse:
        response = redirect(static(path))
        response["Cache-Control"] = "public, max-age=86400"
        return response

    return view


favicon_ico = _static_redirect("brand/favicon.ico")
apple_touch_icon = _static_redirect("brand/apple-touch-icon.png")


def _swatches(names: tuple[str, ...]) -> list[dict]:
    tokens = color_tokens()
    linen, shell = tokens["linen"].hex, tokens["shell"].hex
    return [
        {
            "token": tokens[name],
            "on_linen": contrast(tokens[name].hex, linen),
            "on_shell": contrast(tokens[name].hex, shell),
        }
        for name in names
    ]


# DEBUG-only page whose swatches are coloured from the design tokens with style="" — the
# one page allowed inline style attributes (never in production: it 404s there).
@csp_update({"style-src-attr": [UNSAFE_INLINE]})
@require_GET
def styleguide(request: HttpRequest) -> HttpResponse:
    """Design-system reference for checking fonts, tokens and components (DEBUG only)."""
    if not settings.DEBUG:
        raise Http404
    context = {
        "georgian_sample": GEORGIAN_SAMPLE,
        "latin_sample": LATIN_SAMPLE,
        "surfaces": _swatches(SURFACES),
        "text_colors": _swatches(TEXT),
        "decorative_colors": _swatches(DECORATIVE),
        "weights": (300, 400, 500),
        # Candidate size-adjust values for Noto Serif Georgian next to Cormorant.
        "size_adjust_options": (86, 88, 90, 92, 94),
        "active_size_adjust": georgian_size_adjust(),
        "type_scale": (
            ("display", "display", "48–88px"),
            ("h1", "text-h1", "36–56px"),
            ("h2", "text-h2", "28–40px"),
            ("h3", "text-h3", "20–26px"),
            ("body", "text-body", "16–17px"),
            ("small", "text-small", "13–14px"),
        ),
    }
    return render(request, "core/styleguide.html", context)


CONSENT_WINDOW = 10 * 60
CONSENT_LIMIT = 30


def _back(request: HttpRequest) -> str:
    target = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return target
    return reverse("pages:home")


@require_POST
def cookie_consent(request: HttpRequest) -> HttpResponse:
    """Accept / Reject from the cookie bar. HTMX removes the bar; without JS, back to the
    page the visitor was on."""
    if limited(request, "consent", CONSENT_LIMIT, CONSENT_WINDOW):
        return too_many(request)
    choice = request.POST.get("choice")
    if choice not in ("accept", "reject"):
        return HttpResponse(status=400)
    response = HttpResponse("") if request.htmx else redirect(_back(request))
    consent.remember(request, response, analytics=choice == "accept")
    return response


@require_GET
def cookie_settings(request: HttpRequest) -> HttpResponse:
    """The footer's "Cookie settings": the bar again, with the current choice. HTMX puts it
    into the page; without JS it is a small page of its own."""
    context = {"reopened": True, "next": _back(request)}
    if request.htmx:
        return render(request, "components/cookie_banner.html", context)
    context["cookie_banner_due"] = False  # the page shows it already
    context["seo"] = simple_seo(request, "core:cookie_settings", _("Cookie settings"), noindex=True)
    return render(request, "core/cookie_settings.html", context)
