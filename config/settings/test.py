"""Settings for the pytest suite."""

import tempfile

from .base import *  # noqa: F403
from .base import STORAGES

# Private uploads go to a throwaway folder (the field's storage is fixed when models load,
# so the per-test MEDIA_ROOT fixture can't move it).
STORAGES["private"]["OPTIONS"]["location"] = tempfile.mkdtemp(prefix="shop-private-")

SECRET_KEY = "test-secret-key"
DEBUG = False
ALLOWED_HOSTS = ["testserver", "localhost"]

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
HUEY = {"immediate": True, "name": "shop-test"}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"}}
# Don't require a collectstatic run (STATIC_ROOT) before tests.
WHITENOISE_AUTOREFRESH = True

# Fake payment provider (success / failure / delay) is allowed here only.
PAYMENTS_ALLOW_FAKE = True
