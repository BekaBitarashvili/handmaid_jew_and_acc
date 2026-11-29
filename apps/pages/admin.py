from urllib.parse import quote, urlencode

from django import forms
from django.contrib import admin
from django.template.defaultfilters import linebreaksbr
from django.urls import reverse
from django.utils import translation
from django.utils.html import format_html
from django.utils.text import Truncator
from django.utils.timezone import localtime
from django.utils.translation import gettext_lazy as _
from modeltranslation.admin import TabbedTranslationAdmin
from unfold.decorators import display

from apps.core.admin_base import BaseModelAdmin
from apps.core.phones import format_phone

from .contact import anonymize_message, mark_handled
from .models import ContactMessage, FAQGroup, FAQItem, HeroSlide, Page
from .services import save_page


@admin.register(HeroSlide)
class HeroSlideAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    list_display = ("preview", "title", "is_active")
    list_display_links = ("preview", "title")
    ordering_field = "sort_order"
    hide_ordering_field = True
    fieldsets = (
        (None, {"fields": ("title", "subtitle", "image", "image_mobile", "is_active")}),
        (
            _("Buttons"),
            {"fields": (("primary_text", "primary_link"), ("secondary_text", "secondary_link"))},
        ),
    )

    @display(description="")
    def preview(self, obj: HeroSlide):
        if not obj.image:
            return ""
        return format_html(
            '<img src="{}" alt="" style="width:96px;height:42px;object-fit:cover">', obj.image.url
        )


@admin.register(Page)
class PageAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    """The legal pages exist from the start (footer and checkout link to them); the owner
    pastes the lawyer-approved text. They can't be added or deleted here. A text change is
    a new version (orders record the accepted terms / privacy version)."""

    list_display = ("title", "has_text_ka", "has_text_en", "version", "text_updated_at")
    fields = ("title", "body", "version", "text_updated_at")
    readonly_fields = ("version", "text_updated_at")

    def save_model(self, request, obj, form, change):
        save_page(obj, form.changed_data)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @display(description=_("Georgian text"), boolean=True)
    def has_text_ka(self, obj: Page):
        with translation.override("ka"):
            return not obj.is_placeholder

    @display(description=_("English text"), boolean=True)
    def has_text_en(self, obj: Page):
        with translation.override("en"):
            return not obj.is_placeholder


@admin.register(FAQGroup)
class FAQGroupAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    list_display = ("title", "question_count")
    ordering_field = "sort_order"
    hide_ordering_field = True
    fields = ("title",)

    @display(description=_("questions"))
    def question_count(self, obj: FAQGroup):
        return obj.items.count()


@admin.register(FAQItem)
class FAQItemAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    list_display = ("question", "group", "is_active")
    list_filter = ("group", "is_active")
    search_fields = ("question_ka", "question_en")
    ordering_field = "sort_order"
    hide_ordering_field = True
    fields = ("group", "question", "answer", "is_active")


class InboxFilter(admin.SimpleListFilter):
    """Opens on the messages still waiting for an answer."""

    title = _("show")
    parameter_name = "view"

    def lookups(self, request, model_admin):
        return (("handled", _("Handled")), ("all", _("All messages")))

    def choices(self, changelist):
        yield {
            "selected": self.value() is None,
            "query_string": changelist.get_query_string(remove=[self.parameter_name]),
            "display": _("Waiting for an answer"),
        }
        for value, label in self.lookup_choices:
            yield {
                "selected": self.value() == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        if self.value() == "all":
            return queryset
        return queryset.filter(handled_at__isnull=self.value() != "handled")


class ContactMessageForm(forms.ModelForm):
    handled = forms.BooleanField(label=_("Handled"), required=False)

    class Meta:
        model = ContactMessage
        fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["handled"].initial = self.instance.is_handled


@admin.register(ContactMessage)
class ContactMessageAdmin(BaseModelAdmin):
    """Inbox: messages are read-only; the owner answers by email or phone (Reply-To is the
    customer in the notification email too) and ticks "Handled"."""

    form = ContactMessageForm
    list_display = ("sender", "snippet", "received", "state")
    list_filter = (InboxFilter,)
    search_fields = ("name", "email", "phone", "order_number", "message")
    actions = ("mark_as_handled", "anonymize")
    readonly_fields = ("received", "reply", "call", "order_link", "message_text", "language")
    fieldsets = (
        (None, {"fields": ("message_text", "received", "language")}),
        (_("Answer"), {"fields": ("reply", "call", "order_link", "handled")}),
    )

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        if form.cleaned_data.get("handled"):
            mark_handled(obj)
        elif obj.handled_at is not None:
            obj.handled_at = None
            obj.save(update_fields=["handled_at"])

    @admin.action(description=_("Mark as handled"))
    def mark_as_handled(self, request, queryset):
        for message in queryset.filter(handled_at__isnull=True):
            mark_handled(message)

    @admin.action(description=_("Remove personal data (on the sender's request)"))
    def anonymize(self, request, queryset):
        for message in queryset:
            anonymize_message(message)
        self.message_user(request, _("Personal data removed."))

    @display(description=_("from"))
    def sender(self, obj: ContactMessage):
        return format_html("{}<br><small>{}</small>", obj.name, obj.email)

    @display(description=_("message"))
    def snippet(self, obj: ContactMessage):
        return Truncator(obj.message).chars(80)

    @display(description=_("received"))
    def received(self, obj: ContactMessage):
        return localtime(obj.created_at).strftime("%d.%m.%Y %H:%M")

    @display(description=_("status"), label={_("New"): "warning", _("Handled"): "success"})
    def state(self, obj: ContactMessage):
        return _("Handled") if obj.is_handled else _("New")

    @display(description=_("message"))
    def message_text(self, obj: ContactMessage):
        return format_html('<div class="contact-message">{}</div>', linebreaksbr(obj.message))

    @display(description=_("email"))
    def reply(self, obj: ContactMessage):
        subject = urlencode({"subject": _("Re: your message")}, quote_via=quote)
        return format_html(
            '<a class="order-btn" href="mailto:{}?{}">{} {}</a>',
            obj.email,
            subject,
            _("Reply to"),
            obj.email,
        )

    @display(description=_("phone"))
    def call(self, obj: ContactMessage):
        if not obj.phone:
            return "—"
        return format_html(
            '<a class="order-btn" href="tel:{}">{}</a>', obj.phone, format_phone(obj.phone)
        )

    @display(description=_("order"))
    def order_link(self, obj: ContactMessage):
        if obj.order_id:
            url = reverse("admin:orders_order_change", args=[obj.order_id])
            return format_html('<a class="link" href="{}">{}</a>', url, obj.order_number)
        return f"{obj.order_number} ({_('not found')})" if obj.order_number else "—"
