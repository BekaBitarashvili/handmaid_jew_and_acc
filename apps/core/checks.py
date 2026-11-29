"""Deployment checks (`manage.py check --deploy`, run in CI against the production settings)."""

from django.conf import settings
from django.core.checks import Error, Tags, register

GUESSABLE_ADMIN_URLS = {"admin/", "manage/", "manage-change-me/", "administrator/", "backend/"}


@register(Tags.security, deploy=True)
def admin_url_not_guessable(app_configs, **kwargs):
    if settings.ADMIN_URL.lower() in GUESSABLE_ADMIN_URLS:
        return [
            Error(
                f"The admin lives at the guessable path /{settings.ADMIN_URL}.",
                hint="Set ADMIN_URL in the environment to something only the staff know.",
                id="core.E001",
            )
        ]
    return []


@register(Tags.security, deploy=True)
def proxy_count_set(app_configs, **kwargs):
    if settings.TRUSTED_PROXY_COUNT < 1:
        return [
            Error(
                "TRUSTED_PROXY_COUNT is 0: behind Caddy every visitor would share one IP "
                "(rate limits and the admin lockout would hit everyone at once).",
                hint="Set TRUSTED_PROXY_COUNT=1 when Django runs behind one proxy.",
                id="core.E002",
            )
        ]
    return []
