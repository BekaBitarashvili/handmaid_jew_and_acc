from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from apps.core.fields import RichTextField
from apps.core.storage import private_storage

LINK_HELP = _(
    "A shop path such as /shop/new/ (the language is added automatically) or a full "
    "https:// address."
)


def localized_link(link: str) -> str:
    """ "/shop/new/" -> "/ka/shop/new/" for the active language; other links unchanged."""
    if not link or not link.startswith("/") or link.startswith(("/ka/", "/en/")):
        return link
    return f"/{(get_language() or 'ka')[:2]}{link}"


class HeroSlide(models.Model):
    """A slide of the home-page hero (redesign). Manual slider: no autoplay (SPEC §9.6)."""

    image = models.ImageField(
        _("photo"),
        upload_to="hero/",
        help_text=_("Wide photo, at least 2400px across. The text sits on its left side."),
    )
    image_mobile = models.ImageField(
        _("phone photo"),
        upload_to="hero/",
        blank=True,
        help_text=_("Optional portrait version for phones; otherwise the wide photo is cropped."),
    )
    title = models.CharField(_("title"), max_length=80)
    subtitle = models.CharField(_("subtitle"), max_length=160, blank=True)
    primary_text = models.CharField(_("first button text"), max_length=40, blank=True)
    primary_link = models.CharField(
        _("first button link"), max_length=200, blank=True, help_text=LINK_HELP
    )
    secondary_text = models.CharField(_("second button text"), max_length=40, blank=True)
    secondary_link = models.CharField(
        _("second button link"), max_length=200, blank=True, help_text=LINK_HELP
    )
    sort_order = models.PositiveIntegerField(_("order"), default=0, db_index=True)
    is_active = models.BooleanField(_("shown"), default=True)

    class Meta:
        verbose_name = _("hero slide")
        verbose_name_plural = _("hero slides")
        ordering = ("sort_order", "pk")

    def __str__(self) -> str:
        return self.title

    @property
    def primary_url(self) -> str:
        return localized_link(self.primary_link)

    @property
    def secondary_url(self) -> str:
        return localized_link(self.secondary_link)


def _has_text(html: str) -> bool:
    """Rich text with something in it (an editor's empty paragraph counts as none)."""
    return bool(strip_tags(html or "").replace("&nbsp;", "").strip())


class Page(models.Model):
    """Legal and info pages (SPEC §5 pages). The owner provides the text (with a lawyer for
    the legal ones); until then the page says so — no invented legal text. The About page
    (Phase 2) uses `body` as its intro and adds `PageSection` blocks."""

    class Key(models.TextChoices):
        TERMS = "terms", _("Terms and conditions")
        PRIVACY = "privacy", _("Privacy policy")
        SHIPPING_RETURNS = "shipping_returns", _("Shipping and returns")
        COOKIES = "cookies", _("Cookie policy")
        ABOUT = "about", _("About")

    # URL name of each page (footer, checkout and the sitemap link to them).
    URL_NAMES = {
        Key.TERMS: "pages:terms",
        Key.PRIVACY: "pages:privacy",
        Key.SHIPPING_RETURNS: "pages:shipping",
        Key.COOKIES: "pages:cookies",
        Key.ABOUT: "pages:about",
    }

    key = models.CharField(_("page"), max_length=20, choices=Key.choices, unique=True)
    title = models.CharField(_("title"), max_length=150)
    body = RichTextField(_("text"), blank=True)
    is_legal = models.BooleanField(_("legal page"), default=True)
    version = models.PositiveIntegerField(
        _("version"),
        default=0,
        editable=False,
        help_text=_(
            "Goes up by one every time the text changes. Orders record the version of the "
            "terms and privacy policy the customer accepted."
        ),
    )
    text_updated_at = models.DateTimeField(_("text last changed"), null=True, editable=False)
    updated_at = models.DateTimeField(_("updated"), auto_now=True)

    class Meta:
        verbose_name = _("page")
        verbose_name_plural = _("pages")
        ordering = ("key",)

    def __str__(self) -> str:
        return self.title

    def get_absolute_url(self) -> str:
        return reverse(self.URL_NAMES[self.key])

    def text_for(self, language: str | None = None) -> str:
        """The body in one language, without falling back to the other one: a legal text
        is never shown in a language it wasn't written in."""
        language = (language or get_language() or "ka")[:2]
        return (getattr(self, f"body_{language}", None) or "").strip()

    @property
    def is_placeholder(self) -> bool:
        """No text yet in the active language (an editor's empty paragraph counts as none).
        The About page counts its sections' text too."""
        if _has_text(self.text_for()):
            return False
        if self.key == self.Key.ABOUT:
            language = (get_language() or "ka")[:2]
            return not any(section.has_text(language) for section in self.sections.all())
        return True


class PageSection(models.Model):
    """One block of the About page (SPEC §9.4: alternating image / text, at most one
    full-width image). Text shows only in the language it was written in; a block with a
    photo and no text at all shows in both."""

    class Layout(models.TextChoices):
        IMAGE_LEFT = "image_left", _("Photo left, text right")
        IMAGE_RIGHT = "image_right", _("Text left, photo right")
        FULL = "full", _("Full-width photo")
        TEXT = "text", _("Text only")

    page = models.ForeignKey(
        Page, verbose_name=_("page"), on_delete=models.CASCADE, related_name="sections"
    )
    layout = models.CharField(
        _("layout"), max_length=12, choices=Layout.choices, default=Layout.IMAGE_LEFT
    )
    image = models.ImageField(
        _("photo"),
        upload_to="pages/",
        blank=True,
        help_text=_(
            "Location data and other photo details are removed on upload. At least 2000px "
            "on the long side."
        ),
    )
    alt = models.CharField(
        _("description for screen readers"),
        max_length=200,
        blank=True,
        help_text=_("What the photo shows. Required in Georgian when there is a photo."),
    )
    heading = models.CharField(_("heading"), max_length=150, blank=True)
    body = RichTextField(_("text"), blank=True)
    sort_order = models.PositiveIntegerField(_("order"), default=0, db_index=True)

    class Meta:
        verbose_name = _("section")
        verbose_name_plural = _("sections")
        ordering = ("sort_order", "pk")

    def __str__(self) -> str:
        return self.heading or self.get_layout_display()

    def has_text(self, language: str) -> bool:
        return bool((getattr(self, f"heading_{language}", "") or "").strip()) or _has_text(
            getattr(self, f"body_{language}", "")
        )

    @property
    def has_any_text(self) -> bool:
        return self.has_text("ka") or self.has_text("en")

    def shown_in(self, language: str) -> bool:
        if self.has_text(language):
            return True
        return bool(self.image) and not self.has_any_text

    def clean(self) -> None:
        errors = {}
        if self.layout != self.Layout.TEXT and not self.image:
            errors["image"] = _("This layout needs a photo.")
        if self.image and not (self.alt_ka or "").strip():
            errors["alt_ka"] = _("Describe the photo in Georgian.")
        if self.layout == self.Layout.TEXT and not self.has_any_text:
            errors["heading_ka"] = _("A text-only section needs a heading or text.")
        if errors:
            raise ValidationError(errors)


class FAQGroup(models.Model):
    """A heading on the FAQ page (for example "Delivery", "Care")."""

    title = models.CharField(_("title"), max_length=80)
    sort_order = models.PositiveIntegerField(_("order"), default=0, db_index=True)

    class Meta:
        verbose_name = _("FAQ group")
        verbose_name_plural = _("FAQ groups")
        ordering = ("sort_order", "pk")

    def __str__(self) -> str:
        return self.title


class FAQItem(models.Model):
    """One question and its answer (SPEC §5 pages). The owner writes them."""

    group = models.ForeignKey(
        FAQGroup, verbose_name=_("group"), on_delete=models.PROTECT, related_name="items"
    )
    question = models.CharField(_("question"), max_length=200)
    answer = RichTextField(_("answer"))
    sort_order = models.PositiveIntegerField(_("order"), default=0, db_index=True)
    is_active = models.BooleanField(_("shown"), default=True)

    class Meta:
        verbose_name = _("question")
        verbose_name_plural = _("FAQ")
        ordering = ("group__sort_order", "group_id", "sort_order", "pk")

    def __str__(self) -> str:
        return self.question


class ContactMessage(models.Model):
    """A message sent through the contact form (SPEC §5 pages). The owner answers by email
    or phone and marks it handled."""

    name = models.CharField(_("name"), max_length=150)
    email = models.EmailField(_("email"))
    phone = models.CharField(_("phone"), max_length=20, blank=True)  # E.164
    order_number = models.CharField(_("order number"), max_length=20, blank=True)
    order = models.ForeignKey(
        "orders.Order",
        verbose_name=_("order"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="contact_messages",
    )
    message = models.TextField(_("message"))
    language = models.CharField(_("language"), max_length=5, default="ka")
    created_at = models.DateTimeField(_("received"), auto_now_add=True, db_index=True)
    handled_at = models.DateTimeField(_("handled"), null=True, blank=True)
    anonymized_at = models.DateTimeField(_("personal data removed"), null=True, blank=True)

    class Meta:
        verbose_name = _("contact message")
        verbose_name_plural = _("contact messages")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.name} — {self.created_at:%d.%m.%Y}"

    @property
    def is_handled(self) -> bool:
        return self.handled_at is not None


class BudgetRange(models.Model):
    """A budget choice on the commission form ("up to 100 ₾", …), edited by the owner."""

    label = models.CharField(_("label"), max_length=60)
    sort_order = models.PositiveIntegerField(_("order"), default=0, db_index=True)
    is_active = models.BooleanField(_("shown"), default=True)

    class Meta:
        verbose_name = _("budget range")
        verbose_name_plural = _("budget ranges")
        ordering = ("sort_order", "pk")

    def __str__(self) -> str:
        return self.label


class CommissionRequest(models.Model):
    """“Commission a similar piece” (SPEC §5 pages): a customer describes a piece, optionally
    starting from a sold one. The owner answers by email or phone."""

    class Status(models.TextChoices):
        NEW = "new", _("New")
        IN_TALKS = "in_talks", _("In talks")
        ACCEPTED = "accepted", _("Accepted")
        DECLINED = "declined", _("Declined")

    OPEN = (Status.NEW, Status.IN_TALKS)

    reference_product = models.ForeignKey(
        "catalog.Product",
        verbose_name=_("reference piece"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="commission_requests",
    )
    reference_sku = models.CharField(_("reference code"), max_length=20, blank=True)
    name = models.CharField(_("name"), max_length=150)
    email = models.EmailField(_("email"))
    phone = models.CharField(_("phone"), max_length=20, blank=True)  # E.164
    description = models.TextField(_("description"))
    budget = models.ForeignKey(
        BudgetRange,
        verbose_name=_("budget"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    # What the customer saw, kept even if the owner renames or deletes the range.
    budget_label = models.CharField(_("budget"), max_length=60, blank=True)
    language = models.CharField(_("language"), max_length=5, default="ka")
    status = models.CharField(
        _("status"), max_length=10, choices=Status.choices, default=Status.NEW, db_index=True
    )
    internal_notes = models.TextField(
        _("internal notes"), blank=True, help_text=_("Only you see these.")
    )
    created_at = models.DateTimeField(_("received"), auto_now_add=True, db_index=True)
    anonymized_at = models.DateTimeField(_("personal data removed"), null=True, blank=True)

    class Meta:
        verbose_name = _("commission request")
        verbose_name_plural = _("commission requests")
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.name} — {self.created_at:%d.%m.%Y}"


def commission_photo_path(instance: "CommissionPhoto", filename: str) -> str:
    return f"commissions/{instance.request_id}/{filename}"


class CommissionPhoto(models.Model):
    """A customer's reference photo: private storage, never a public URL (staff open it in
    the admin). Metadata (incl. GPS) is removed before it is stored."""

    request = models.ForeignKey(
        CommissionRequest,
        verbose_name=_("request"),
        on_delete=models.CASCADE,
        related_name="photos",
    )
    image = models.FileField(
        _("photo"), upload_to=commission_photo_path, storage=private_storage, max_length=200
    )
    sort_order = models.PositiveSmallIntegerField(_("order"), default=0)

    class Meta:
        verbose_name = _("reference photo")
        verbose_name_plural = _("reference photos")
        ordering = ("sort_order", "pk")

    def __str__(self) -> str:
        return self.image.name


@receiver(post_delete, sender=CommissionPhoto)
def _delete_photo_file(sender, instance: CommissionPhoto, **kwargs) -> None:
    """A deleted request (admin "Delete", cascade) or photo takes its private file with it:
    customers' photos never stay behind in storage."""
    if instance.image:
        instance.image.delete(save=False)
