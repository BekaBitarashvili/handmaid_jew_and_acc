import re
import time

from django import forms
from django.core import signing
from django.utils.translation import gettext_lazy as _

from apps.core.phones import normalize_phone

MESSAGE_MAX = 2000
MIN_SECONDS = 3  # people need longer than this to write a message; bots don't wait
STAMP_SALT = "pages.contact.started"
STAMP_MAX_AGE = 7 * 24 * 60 * 60
ORDER_NUMBER = re.compile(r"^\d{2}-\d{4,}$")


def new_stamp() -> str:
    return signing.dumps(time.time(), salt=STAMP_SALT)


class ContactForm(forms.Form):
    """Contact form (SPEC §6.1). `website` is a honeypot (hidden from people, filled by
    bots); `started` is a signed timestamp of when the form was shown."""

    name = forms.CharField(label=_("Name"), max_length=150)
    email = forms.EmailField(label=_("Email"))
    phone = forms.CharField(label=_("Phone"), max_length=30, required=False)
    order_number = forms.CharField(
        label=_("Order number"),
        max_length=20,
        required=False,
        help_text=_("If your message is about an order, for example 26-1001."),
    )
    message = forms.CharField(label=_("Message"), max_length=MESSAGE_MAX, widget=forms.Textarea)
    website = forms.CharField(required=False)
    started = forms.CharField(required=False)

    def clean_phone(self) -> str:
        raw = self.cleaned_data["phone"].strip()
        return normalize_phone(raw) if raw else ""

    def clean_order_number(self) -> str:
        number = self.cleaned_data["order_number"].strip().replace(" ", "")
        if number and not ORDER_NUMBER.match(number):
            raise forms.ValidationError(_("Order numbers look like 26-1001."))
        return number

    def is_bot(self) -> bool:
        """Filled the hidden field, sent no (or a forged) timestamp, or was too fast."""
        if self.data.get("website"):
            return True
        try:
            started = signing.loads(
                self.data.get("started", ""), salt=STAMP_SALT, max_age=STAMP_MAX_AGE
            )
        except signing.SignatureExpired:
            return False  # the page was open for days: a person, not a bot
        except signing.BadSignature:
            return True
        return time.time() - float(started) < MIN_SECONDS
