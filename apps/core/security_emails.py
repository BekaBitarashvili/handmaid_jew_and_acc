"""Security notices to the owner, in Georgian (the admin language): a login lockout, a new
two-step sign-in device, a reset of someone's two-step sign-in."""

import logging

from django.conf import settings
from django.utils import translation
from django.utils.translation import gettext as _

from .emails import base_context, owner_address
from .emails import send as send_email
from .models import SiteSettings

logger = logging.getLogger(__name__)

SUBJECTS = {
    "lockout": lambda c: _("Admin sign-in locked for %(username)s") % c,
    "new_device": lambda c: _("Two-step sign-in set up for %(username)s") % c,
    "reset": lambda c: _("Two-step sign-in reset for %(username)s") % c,
}


def send(kind: str, context: dict) -> int:
    site = SiteSettings.load()
    to = owner_address(site)
    if not to:
        logger.warning("no owner email in Site settings; security notice %s not sent", kind)
        return 0
    language = settings.LANGUAGE_CODE
    with translation.override(language):
        full = {**base_context(site, language), **context, "kind": kind}
        return send_email(f"security_{kind}", SUBJECTS[kind](context), to, full)
