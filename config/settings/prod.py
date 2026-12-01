"""Production settings. Every secret is required; a missing one fails at startup."""

import sentry_sdk

from .base import *  # noqa: F403
from .base import ADMIN_CONTENT_SECURITY_POLICY, CONTENT_SECURITY_POLICY, LOGGING, REDIS_URL, env

DEBUG = False
SECRET_KEY = env("DJANGO_SECRET_KEY")
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["CONN_MAX_AGE"] = env.int("DB_CONN_MAX_AGE", default=60)
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

# --- HTTPS (TLS terminates at Caddy/Nginx) ----------------------------------
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^healthz/$"]  # container healthchecks use plain HTTP
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
# Start low; raise to 31536000 (1 year) once HTTPS is confirmed working on the domain.
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=3600)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
# HTTPS only: any stray http:// link on a page is fetched over https. (Off only for the
# local production-like stack over plain HTTP: compose's `app` profile.)
if env.bool("CSP_UPGRADE_INSECURE_REQUESTS", default=True):
    CONTENT_SECURITY_POLICY["DIRECTIVES"]["upgrade-insecure-requests"] = True
    ADMIN_CONTENT_SECURITY_POLICY["DIRECTIVES"]["upgrade-insecure-requests"] = True
# Caddy in front of Django (apps/core/ratelimit.py).
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=1)

# --- Storage: S3-compatible media, WhiteNoise static ------------------------
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "access_key": env("AWS_ACCESS_KEY_ID"),
            "secret_key": env("AWS_SECRET_ACCESS_KEY"),
            "bucket_name": env("AWS_STORAGE_BUCKET_NAME"),
            "endpoint_url": env("AWS_S3_ENDPOINT_URL", default=None),
            "region_name": env("AWS_S3_REGION_NAME", default=None),
            "custom_domain": env("AWS_S3_CUSTOM_DOMAIN", default=None),
            # "path" for S3 servers without per-bucket host names (the local SeaweedFS).
            "addressing_style": env("AWS_S3_ADDRESSING_STYLE", default=None),
            "url_protocol": env("AWS_S3_URL_PROTOCOL", default="https:"),
            "file_overwrite": False,
            # Uploads and renditions never change in place (a new upload gets a new name):
            # browsers and CDNs may keep them for a year (SPEC §12).
            "object_parameters": {"CacheControl": "public, max-age=31536000, immutable"},
            # Product images are public. Private uploads (commission references,
            # Phase 2) will get their own storage with signed URLs.
            "querystring_auth": False,
        },
    },
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
STORAGES["easy_thumbnails"] = STORAGES["default"]
# Commission reference photos: a separate bucket with no public access. Staff open them
# through the admin, which streams the file (apps/core/storage.py) — no public URL at all.
STORAGES["private"] = {
    "BACKEND": "storages.backends.s3.S3Storage",
    "OPTIONS": {
        **STORAGES["default"]["OPTIONS"],
        "bucket_name": env("AWS_PRIVATE_BUCKET_NAME"),
        "custom_domain": None,
        "querystring_auth": True,
        "object_parameters": {"CacheControl": "private, no-store"},
    },
}

# --- Cache: Redis, separate database number from the huey queue ------------
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("REDIS_CACHE_URL", default="redis://redis:6379/1"),
    }
}

# --- Background jobs --------------------------------------------------------
HUEY = {
    "huey_class": "huey.RedisHuey",
    "name": "shop",
    "immediate": False,
    "connection": {"url": env("REDIS_URL", default=REDIS_URL)},
    "consumer": {"workers": 2, "worker_type": "thread"},
}

# CI runs `check --deploy` with these settings before the real payment providers exist
# (Phase 1e) and silences only payments.E001 there; production leaves this empty.
SILENCED_SYSTEM_CHECKS = env.list("SILENCED_SYSTEM_CHECKS", default=[])

# --- Logging: structured JSON to stdout -------------------------------------
LOGGING["handlers"]["console"]["formatter"] = "json"

# --- Sentry -----------------------------------------------------------------
if SENTRY_DSN := env("SENTRY_DSN", default=""):
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        environment=env("SENTRY_ENVIRONMENT", default="production"),
        send_default_pii=False,
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0),
    )
