"""Settings shared by every environment. Environment-specific files import from here."""

from datetime import timedelta
from pathlib import Path

import environ
from csp.constants import NONCE, NONE, SELF, UNSAFE_EVAL, UNSAFE_INLINE
from django.utils.translation import gettext_lazy as _

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")

# SECRET_KEY, DEBUG and ALLOWED_HOSTS are set per environment.
DEBUG = False
ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS: list[str] = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

# The admin lives at a non-guessable path (SPEC §10).
ADMIN_URL: str = env("ADMIN_URL", default="manage/").strip("/") + "/"

# --- Applications -----------------------------------------------------------

INSTALLED_APPS = [
    # Must come before django.contrib.admin.
    "unfold",
    "unfold.contrib.forms",  # WYSIWYG editor for rich-text fields
    "modeltranslation",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "django.forms",  # built-in widget templates for FORM_RENDERER below
    # Third party
    "django_htmx",
    "huey.contrib.djhuey",
    "easy_thumbnails",
    "csp",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "axes",
    # Local
    "apps.core",
    "apps.catalog",
    "apps.cart",
    "apps.orders",
    "apps.payments",
    "apps.promotions",
    "apps.wishlist",
    "apps.pages",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.security.PermissionsPolicyMiddleware",
    "apps.core.security.SiteCSPMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    # HTML compression (SPEC §12). After WhiteNoise, which answers static files itself
    # (pre-compressed). Django's GZip pads responses against BREACH-style attacks.
    "django.middleware.gzip.GZipMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "apps.core.middleware.LocaleMiddleware",  # ignores Accept-Language
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    # Admin only: session timeout, then two-step sign-in (apps/core/admin_security.py).
    "apps.core.admin_security.AdminSessionTimeoutMiddleware",
    "apps.core.admin_security.AdminTwoFactorMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_htmx.middleware.HtmxMiddleware",
    "axes.middleware.AxesMiddleware",  # last (django-axes docs)
]

# Render form widgets with TEMPLATES (incl. templates/), so the project can
# override widget templates such as unfold's rich-text toolbar.
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.site_settings",
                "apps.core.context_processors.cookie_consent",
                "apps.cart.context_processors.cart",
                "apps.wishlist.context_processors.wishlist",
            ],
        },
    },
]

# --- Database ---------------------------------------------------------------

DATABASES = {
    "default": env.db("DATABASE_URL", default="postgres://shop:shop@127.0.0.1:5432/shop"),
}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Auth -------------------------------------------------------------------

# django-axes first: it refuses a locked-out username + IP before the password is checked.
AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# Admin hardening (SPEC §10, apps/core/admin_security.py).
# Lockout: 5 failures (wrong password or wrong code) for the same username from the same
# IP lock that pair for 1 hour; a successful sign-in resets the count.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(hours=1)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_CLIENT_IP_CALLABLE = "apps.core.ratelimit.client_ip_for_axes"
AXES_LOCKOUT_CALLABLE = "apps.core.admin_security.lockout_response"
AXES_HTTP_RESPONSE_CODE = 429
# Admin session: signed out after 60 minutes without admin activity, and 12 hours after
# signing in at the latest (the shopping cart in the same session stays).
ADMIN_IDLE_TIMEOUT = 60 * 60
ADMIN_MAX_SESSION = 12 * 60 * 60


def _totp_issuer(device) -> str:
    """The name the authenticator app shows next to the code."""
    from apps.core.models import SiteSettings

    return f"{SiteSettings.load().brand_name} admin"


OTP_TOTP_ISSUER = _totp_issuer

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalization (SPEC §3) -----------------------------------------

LANGUAGE_CODE = "ka"
LANGUAGES = [
    ("ka", _("Georgian")),
    ("en", _("English")),
]
LOCALE_PATHS = [
    BASE_DIR / "locale",  # ours (makemessages writes here)
    BASE_DIR / "locale_vendor",  # Georgian for unfold / Django admin UI strings
]
LANGUAGE_COOKIE_AGE = 60 * 60 * 24 * 365
TIME_ZONE = "Asia/Tbilisi"
USE_I18N = True
USE_TZ = True

MODELTRANSLATION_DEFAULT_LANGUAGE = "ka"
MODELTRANSLATION_LANGUAGES = ("ka", "en")
MODELTRANSLATION_FALLBACK_LANGUAGES = ("ka",)
# The admin's language tabs need jQuery UI; serve our copy, not Google's CDN (CSP).
JQUERY_UI_URL = "vendor/jquery-ui-1.14.2.min.js"

# --- Static & media ---------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Generated thumbnails live next to the originals (S3 in prod, see prod.py).
    "easy_thumbnails": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    # Customer uploads that must never be public (commission reference photos): outside
    # MEDIA_ROOT, streamed to staff by the admin only (apps/core/storage.py).
    "private": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": BASE_DIR / "private_media", "base_url": "/private-no-url/"},
    },
}

# --- Product images (SPEC §5): 4:5 crops at 400/800/1200/1800px, AVIF + WebP ---
# Formats are chosen per call in apps/catalog/images.py; this is only the fallback.
THUMBNAIL_EXTENSION = "webp"
THUMBNAIL_QUALITY = 80
THUMBNAIL_PRESERVE_EXTENSIONS = None
THUMBNAIL_TRANSPARENCY_EXTENSION = "webp"
THUMBNAIL_SUBDIR = "thumbs"

# --- Email ------------------------------------------------------------------

vars().update(env.email_url("EMAIL_URL", default="consolemail://"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="shop@example.com")
# Absolute links in emails (order page, admin), without a trailing slash.
SITE_URL = env("SITE_URL", default="http://127.0.0.1:8000").rstrip("/")
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# --- Cache -------------------------------------------------------------------
# Per-process memory cache by default; production uses Redis (prod.py).
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# --- Payments (SPEC §8) -----------------------------------------------------
# Payment method -> provider. Phase 1d: both banks go to the fake provider; 1e adds
# the real BOG / TBC providers. The fake one is refused outside dev/test (payments.E001).
PAYMENT_PROVIDERS = {"bog": "fake", "tbc": "fake"}
PAYMENTS_ALLOW_FAKE = False
CHECKOUT_RATE_LIMIT = 10  # orders per IP per 10 minutes (SPEC §12)
CONTACT_RATE_LIMIT = 5  # contact messages per IP per hour
COMMISSION_RATE_LIMIT = 5  # commission requests per IP per hour

# --- Cookie consent (SPEC §11) ----------------------------------------------
# Off until analytics exists: then the cookie bar asks (Accept / Reject). The footer's
# "Cookie settings" works either way (apps/core/consent.py).
ANALYTICS_ENABLED = env.bool("ANALYTICS_ENABLED", default=False)

# --- Client IP and rate limits (SPEC §12) -----------------------------------
# How many proxies of ours (Caddy) sit in front of Django and add themselves to
# X-Forwarded-For. 0 = use REMOTE_ADDR (dev). Production: 1. Rate limits, the admin
# lockout and the IP stored with orders all depend on it (apps/core/ratelimit.py).
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=0)

# --- Background jobs (huey) -------------------------------------------------

REDIS_URL = env("REDIS_URL", default="redis://127.0.0.1:6379/0")
HUEY = {
    "huey_class": "huey.RedisHuey",
    "name": "shop",
    "immediate": False,
    "connection": {"url": REDIS_URL},
    "consumer": {"workers": 2, "worker_type": "thread"},
}

# --- Security defaults (hardened further in prod.py) ------------------------

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"

# Content-Security-Policy (django-csp; apps/core/security.py explains both policies).
# MEDIA_HOST: where product photos are served from in production (S3 / CDN domain).
MEDIA_HOST = env("MEDIA_HOST", default="")
_report_uri = env("CSP_REPORT_URI", default="")  # e.g. the Sentry security endpoint
# A bare host means https; the local production-like stack passes "http://localhost:8333".
_media = [MEDIA_HOST if "://" in MEDIA_HOST else f"https://{MEDIA_HOST}"] if MEDIA_HOST else []
_report = {"report-uri": _report_uri} if _report_uri else {}
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": [SELF],
        "script-src": [SELF, NONCE],
        "style-src": [SELF],
        "img-src": [SELF, "data:", *_media],
        "font-src": [SELF],
        "connect-src": [SELF],
        "media-src": [SELF, *_media],
        # Phase 1e: the banks' payment pages must be added here — browsers also check
        # form-action on the redirect that follows the checkout form.
        "form-action": [SELF],
        "frame-ancestors": [NONE],
        "frame-src": [NONE],
        "base-uri": [SELF],
        "object-src": [NONE],
        "manifest-src": [SELF],
        **_report,
    }
}
ADMIN_CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": [SELF],
        "script-src": [SELF, UNSAFE_INLINE, UNSAFE_EVAL],
        "style-src": [SELF, UNSAFE_INLINE],
        "img-src": [SELF, "data:", "blob:", *_media],
        "font-src": [SELF, "data:"],
        "connect-src": [SELF],
        "form-action": [SELF],
        "frame-ancestors": [NONE],
        "base-uri": [SELF],
        "object-src": [NONE],
        **_report,
    }
}
SESSION_COOKIE_HTTPONLY = True
# HTMX gets the token from `hx-headers` rendered into <body>, so JS never reads the cookie.
CSRF_COOKIE_HTTPONLY = True

# --- Logging ----------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "{levelname} {asctime} {name}: {message}", "style": "{"},
        "json": {"()": "apps.core.logging.JsonFormatter"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # django-axes logs every sign-in at INFO; failures and lockouts are WARNING.
        "axes": {"handlers": ["console"], "level": "WARNING", "propagate": False},
    },
}

# --- Admin (django-unfold), SPEC §10 ----------------------------------------
# UI language follows the language cookie and defaults to Georgian; the header
# switcher (SHOW_LANGUAGES) flips it to English via /i18n/setlang/.


def _static(path: str) -> str:
    from django.templatetags.static import static

    return static(path)


def _admin_url(name: str):
    from django.urls import reverse_lazy

    return reverse_lazy(name)


UNFOLD = {
    "SITE_TITLE": "apps.core.admin_config.site_title",
    "SITE_HEADER": "apps.core.admin_config.site_title",
    "SITE_SUBHEADER": _("Shop admin"),
    "SITE_SYMBOL": "diamond",
    "SITE_URL": "/",
    "SITE_FAVICONS": [
        {"rel": "icon", "type": "image/svg+xml", "href": "/static/brand/favicon.svg"},
    ],
    "SHOW_LANGUAGES": True,
    # Password + the authenticator code (two-step sign-in, apps/core/admin_security.py).
    "LOGIN": {"form": "apps.core.admin_security.AdminLoginForm"},
    "SHOW_HISTORY": True,
    "SHOW_VIEW_ON_SITE": True,
    "BORDER_RADIUS": "2px",
    # Georgian in FiraGO + phone layout fix (static/css/admin.css).
    "STYLES": [lambda request: _static("css/admin.css")],
    # Brand palette (assets/css/main.css tokens converted to OKLCH).
    "COLORS": {
        "base": {
            "50": "oklch(97.4% .010 81.8)",  # ivory
            "100": "oklch(94.2% .018 81.3)",  # cream
            "200": "oklch(87.9% .031 76.9)",  # sand
            "300": "oklch(80% .036 74)",
            "400": "oklch(67.3% .043 69.4)",  # taupe
            "500": "oklch(52.4% .042 69.4)",  # taupe-text
            "600": "oklch(40.1% .042 54.9)",  # cocoa
            "700": "oklch(33% .035 52)",
            "800": "oklch(26.1% .024 49.6)",  # espresso
            "900": "oklch(21% .020 49)",
            "950": "oklch(14% .015 49)",
        },
        "primary": {
            "50": "oklch(97% .015 77)",
            "100": "oklch(94% .030 77)",
            "200": "oklch(88% .050 77)",
            "300": "oklch(80% .070 77)",
            "400": "oklch(66.4% .083 77.4)",  # gold
            "500": "oklch(58% .078 77)",
            "600": "oklch(52.4% .067 76.9)",  # gold-text
            "700": "oklch(45% .058 76)",
            "800": "oklch(38% .048 75)",
            "900": "oklch(31% .038 74)",
            "950": "oklch(22% .028 72)",
        },
    },
    "SIDEBAR": {
        "show_search": False,
        "show_all_applications": False,
        "navigation": [
            {
                "title": _("Catalog"),
                "items": [
                    {
                        "title": _("Products"),
                        "icon": "diamond",
                        "link": _admin_url("admin:catalog_product_changelist"),
                    },
                    {
                        "title": _("Categories"),
                        "icon": "category",
                        "link": _admin_url("admin:catalog_category_changelist"),
                    },
                    {
                        "title": _("Stones"),
                        "icon": "texture",
                        "link": _admin_url("admin:catalog_stone_changelist"),
                    },
                    {
                        "title": _("Materials"),
                        "icon": "layers",
                        "link": _admin_url("admin:catalog_material_changelist"),
                    },
                    {
                        "title": _("Sales"),
                        "icon": "sell",
                        "link": _admin_url("admin:promotions_sale_changelist"),
                    },
                ],
            },
            {
                "title": _("Pages"),
                "items": [
                    {
                        "title": _("Hero slides"),
                        "icon": "view_carousel",
                        "link": _admin_url("admin:pages_heroslide_changelist"),
                    },
                    {
                        "title": _("FAQ"),
                        "icon": "help",
                        "link": _admin_url("admin:pages_faqitem_changelist"),
                    },
                    {
                        "title": _("FAQ groups"),
                        "icon": "folder",
                        "link": _admin_url("admin:pages_faqgroup_changelist"),
                    },
                    {
                        "title": _("Budget ranges"),
                        "icon": "payments",
                        "link": _admin_url("admin:pages_budgetrange_changelist"),
                    },
                    {
                        "title": _("About and legal pages"),
                        "icon": "gavel",
                        "link": _admin_url("admin:pages_page_changelist"),
                    },
                ],
            },
            {
                "title": _("Orders"),
                "items": [
                    {
                        "title": _("Orders"),
                        "icon": "receipt_long",
                        "link": _admin_url("admin:orders_order_changelist"),
                    },
                    {
                        "title": _("Contact messages"),
                        "icon": "mail",
                        "link": _admin_url("admin:pages_contactmessage_changelist"),
                        "badge": "apps.pages.admin_badges.unhandled_messages",
                    },
                    {
                        "title": _("Commission requests"),
                        "icon": "draw",
                        "link": _admin_url("admin:pages_commissionrequest_changelist"),
                        "badge": "apps.pages.admin_badges.new_commissions",
                    },
                    {
                        "title": _("Delivery options"),
                        "icon": "local_shipping",
                        "link": _admin_url("admin:orders_deliveryoption_changelist"),
                    },
                ],
            },
            {
                "title": _("Settings"),
                "items": [
                    {
                        "title": _("Site settings"),
                        "icon": "tune",
                        "link": _admin_url("admin:core_sitesettings_changelist"),
                    },
                    {
                        "title": _("Users"),
                        "icon": "person",
                        "link": _admin_url("admin:auth_user_changelist"),
                    },
                    {
                        "title": _("Sign-in attempts"),
                        "icon": "shield_lock",
                        "link": _admin_url("admin:axes_accessattempt_changelist"),
                    },
                ],
            },
        ],
    },
}
