"""Sending the shop's emails: HTML (templates/emails/, the linen look) + plain text."""

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

from .models import SiteSettings


def absolute(path: str) -> str:
    """A site path as a full link for emails (SITE_URL)."""
    if not path or path.startswith(("http://", "https://")):
        return path
    return f"{settings.SITE_URL}{path}"


def base_context(site: SiteSettings, language: str) -> dict:
    """What templates/emails/base.html needs."""
    return {
        "site": site,
        "brand": site.brand_name,
        "home_url": absolute(f"/{language}/"),
        "italic": language != "ka",  # Georgian has no italic (SPEC §9.3)
        "language": language,
    }


def owner_address(site: SiteSettings) -> str:
    return site.owner_notification_email or site.contact_email


def send(template: str, subject: str, to: str, context: dict, reply_to: str = "") -> int:
    html = render_to_string(f"emails/{template}.html", context)
    text = render_to_string(f"emails/{template}.txt", context)
    message = EmailMultiAlternatives(
        subject=subject,
        body=text,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to],
        reply_to=[reply_to] if reply_to else None,
    )
    message.attach_alternative(html, "text/html")
    return message.send()
