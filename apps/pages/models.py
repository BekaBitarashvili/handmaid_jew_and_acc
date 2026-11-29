from django.db import models
from django.urls import reverse
from django.utils.html import strip_tags
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _

from apps.core.fields import RichTextField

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


class Page(models.Model):
    """Legal and info pages (SPEC §5 pages). The owner provides the text (with a lawyer for
    the legal ones); until then the page says so — no invented legal text."""

    class Key(models.TextChoices):
        TERMS = "terms", _("Terms and conditions")
        PRIVACY = "privacy", _("Privacy policy")
        SHIPPING_RETURNS = "shipping_returns", _("Shipping and returns")
        COOKIES = "cookies", _("Cookie policy")

    # URL name of each page (footer, checkout and the sitemap link to them).
    URL_NAMES = {
        Key.TERMS: "pages:terms",
        Key.PRIVACY: "pages:privacy",
        Key.SHIPPING_RETURNS: "pages:shipping",
        Key.COOKIES: "pages:cookies",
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
        """No text yet in the active language (an editor's empty paragraph counts as none)."""
        return not strip_tags(self.text_for()).replace("&nbsp;", "").strip()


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
