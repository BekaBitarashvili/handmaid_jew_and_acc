from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps import views as sitemap_views
from django.urls import include, path

from apps.core import admin_2fa
from apps.core.sitemaps import SITEMAPS
from apps.core.views import apple_touch_icon, favicon_ico, healthz, robots_txt
from apps.payments.urls import api_urlpatterns as payment_api_urls

# Two-step sign-in setup for staff (apps/core/admin_2fa.py), next to the admin.
admin_2fa_urls = [
    path("setup/", admin_2fa.setup, name="setup"),
    path("backup-codes/", admin_2fa.backup_codes, name="backup_codes"),
]

# Language-neutral URLs.
urlpatterns = [
    path("healthz/", healthz, name="healthz"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path(
        "sitemap.xml",
        sitemap_views.index,
        {"sitemaps": SITEMAPS, "sitemap_url_name": "sitemap_section"},
        name="sitemap",
    ),
    path(
        "sitemap-<section>.xml",
        sitemap_views.sitemap,
        {"sitemaps": SITEMAPS},
        name="sitemap_section",
    ),
    path("favicon.ico", favicon_ico),
    path("apple-touch-icon.png", apple_touch_icon),
    path("i18n/", include("django.conf.urls.i18n")),  # POST /i18n/setlang/
    path("", include((payment_api_urls, "payments_api"))),
    path(f"{settings.ADMIN_URL}2fa/", include((admin_2fa_urls, "admin_2fa"))),
    path(settings.ADMIN_URL, admin.site.urls),
]

# Public site: /ka/... and /en/... (SPEC §3: default language is prefixed too).
urlpatterns += i18n_patterns(
    path("", include("apps.core.urls")),
    path("", include("apps.catalog.urls")),
    path("", include("apps.pages.urls")),
    path("", include("apps.cart.urls")),
    path("", include("apps.wishlist.urls")),
    path("", include("apps.payments.urls")),
    path("", include("apps.orders.urls")),
    prefix_default_language=True,
)

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if "debug_toolbar" in settings.INSTALLED_APPS:
    from debug_toolbar.toolbar import debug_toolbar_urls

    urlpatterns += debug_toolbar_urls()
