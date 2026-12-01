import re
import time

from django import forms
from django.core import signing
from django.template.defaultfilters import filesizeformat
from django.utils.translation import gettext_lazy as _
from PIL import Image

from apps.core.phones import normalize_phone

MESSAGE_MAX = 2000
MIN_SECONDS = 3  # people need longer than this to write a message; bots don't wait
STAMP_SALT = "pages.contact.started"
STAMP_MAX_AGE = 7 * 24 * 60 * 60
ORDER_NUMBER = re.compile(r"^\d{2}-\d{4,}$")


def new_stamp() -> str:
    return signing.dumps(time.time(), salt=STAMP_SALT)


class SpamGuardMixin:
    """`website` is a honeypot (hidden from people, filled by bots); `started` is a signed
    timestamp of when the form was shown."""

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


class ContactForm(SpamGuardMixin, forms.Form):
    """Contact form (SPEC §6.1)."""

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


# --- Commission request (SPEC §5 pages) --------------------------------------------

DESCRIPTION_MAX = 2000
MAX_PHOTOS = 3
MAX_PHOTO_BYTES = 10 * 1024 * 1024
PHOTO_FORMATS = {"JPEG", "PNG", "WEBP"}
PHOTO_ACCEPT = "image/jpeg,image/png,image/webp"  # iPhones convert HEIC to JPEG for this


class MultiplePhotoInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class PhotosField(forms.FileField):
    """Up to MAX_PHOTOS JPEG / PNG / WebP files of at most 10 MB each. Only the header is
    read here; the full decode (rotation, metadata removal) happens after the bot and
    rate-limit checks (apps/pages/commission.py)."""

    widget = MultiplePhotoInput(attrs={"accept": PHOTO_ACCEPT})

    def clean(self, data, initial=None):
        files = [f for f in (data if isinstance(data, list | tuple) else [data]) if f]
        if not files:
            if self.required:
                raise forms.ValidationError(self.error_messages["required"], code="required")
            return []
        if len(files) > MAX_PHOTOS:
            raise forms.ValidationError(
                _("Up to %(count)s photos, please.") % {"count": MAX_PHOTOS}, code="too_many"
            )
        for upload in files:
            if upload.size > MAX_PHOTO_BYTES:
                raise forms.ValidationError(
                    _("“%(name)s” is larger than %(size)s.")
                    % {"name": upload.name, "size": filesizeformat(MAX_PHOTO_BYTES)},
                    code="too_large",
                )
            try:
                upload.seek(0)
                with Image.open(upload) as image:
                    kind = image.format
            except (OSError, SyntaxError, Image.DecompressionBombError):
                kind = None
            finally:
                upload.seek(0)
            if kind not in PHOTO_FORMATS:
                raise forms.ValidationError(
                    _("“%(name)s” is not a JPEG, PNG or WebP photo.") % {"name": upload.name},
                    code="format",
                )
        return files


class CommissionForm(SpamGuardMixin, forms.Form):
    """“Commission a similar piece”: what the customer has in mind, an optional budget
    range and up to three reference photos."""

    name = forms.CharField(label=_("Name"), max_length=150)
    email = forms.EmailField(label=_("Email"))
    phone = forms.CharField(label=_("Phone"), max_length=30, required=False)
    description = forms.CharField(
        label=_("What would you like?"),
        max_length=DESCRIPTION_MAX,
        widget=forms.Textarea,
        help_text=_("Stones, colours, length, the occasion — anything that helps."),
    )
    budget = forms.ModelChoiceField(
        label=_("Budget"), queryset=None, required=False, widget=forms.RadioSelect
    )
    photos = PhotosField(
        label=_("Reference photos"),
        required=False,
        help_text=_("Up to 3 photos (JPEG, PNG or WebP), up to 10 MB each."),
    )
    website = forms.CharField(required=False)
    started = forms.CharField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .models import BudgetRange

        self.fields["budget"].queryset = BudgetRange.objects.filter(is_active=True)

    def clean_phone(self) -> str:
        raw = self.cleaned_data["phone"].strip()
        return normalize_phone(raw) if raw else ""
