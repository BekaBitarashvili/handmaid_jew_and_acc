"""Contact emails: the auto-reply in the sender's language, the owner's notice in Georgian
with Reply-To set to the customer (pressing "Reply" answers them directly)."""

import logging

from django.conf import settings
from django.urls import NoReverseMatch, reverse
from django.utils import translation
from django.utils.translation import gettext as _

from apps.core.emails import absolute, base_context, owner_address, send
from apps.core.models import SiteSettings

from .models import ContactMessage

logger = logging.getLogger(__name__)


def _admin_url(message: ContactMessage) -> str:
    try:
        return absolute(reverse("admin:pages_contactmessage_change", args=[message.pk]))
    except NoReverseMatch:
        return ""


def send_contact_emails(message: ContactMessage) -> int:
    site = SiteSettings.load()
    sent = 0
    language = message.language if message.language in ("ka", "en") else "ka"
    with translation.override(language):
        context = {
            **base_context(site, language),
            "message": message,
            # The owner's extra line, only in this language (never the other one's text).
            "note": getattr(site, f"contact_auto_reply_note_{language}", "") or "",
        }
        sent += send(
            "contact_auto_reply",
            _("We received your message"),
            message.email,
            context,
            reply_to=site.contact_email,
        )

    owner = owner_address(site)
    if not owner:
        logger.warning("no owner email in Site settings; contact message %s not sent", message.pk)
        return sent
    language = settings.LANGUAGE_CODE
    with translation.override(language):
        context = {
            **base_context(site, language),
            "message": message,
            "admin_url": _admin_url(message),
            "order_url": _order_admin_url(message),
        }
        sent += send(
            "owner_contact",
            _("New message from %(name)s") % {"name": message.name},
            owner,
            context,
            reply_to=message.email,
        )
    return sent


def _order_admin_url(message: ContactMessage) -> str:
    if not message.order_id:
        return ""
    try:
        return absolute(reverse("admin:orders_order_change", args=[message.order_id]))
    except NoReverseMatch:
        return ""
