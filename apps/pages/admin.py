from urllib.parse import quote, urlencode

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.forms.models import BaseInlineFormSet
from django.http import FileResponse, Http404
from django.template.defaultfilters import linebreaksbr
from django.urls import path, reverse
from django.utils import translation
from django.utils.html import format_html, format_html_join
from django.utils.text import Truncator
from django.utils.timezone import localtime
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from modeltranslation.admin import TabbedTranslationAdmin, TranslationStackedInline
from unfold.decorators import display

from apps.catalog.images import admin_thumb
from apps.catalog.services.images import InvalidImageError, process_upload
from apps.core.admin_base import BaseModelAdmin, BaseStackedInline
from apps.core.phones import format_phone

from .commission import anonymize_request
from .contact import anonymize_message, mark_handled
from .models import (
    BudgetRange,
    CommissionPhoto,
    CommissionRequest,
    ContactMessage,
    FAQGroup,
    FAQItem,
    HeroSlide,
    Page,
    PageSection,
)
from .services import full_width_count, save_page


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


class PageSectionFormSet(BaseInlineFormSet):
    """SPEC §9.4: one full-width photo per page at most."""

    def clean(self):
        super().clean()
        kept = [f for f in self.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]
        if full_width_count(f.cleaned_data.get("layout") for f in kept) > 1:
            raise forms.ValidationError(gettext("Only one full-width photo per page."))


class PageSectionInline(BaseStackedInline, TranslationStackedInline):
    model = PageSection
    formset = PageSectionFormSet
    extra = 0
    fields = ("layout", "preview", "image", "alt", "heading", "body", "sort_order")
    readonly_fields = ("preview",)
    ordering_field = "sort_order"
    hide_ordering_field = True
    verbose_name = _("section")
    verbose_name_plural = _("sections — drag to reorder")

    @display(description=_("preview"))
    def preview(self, obj: PageSection):
        thumb = admin_thumb(obj.image) if obj.image else None
        if not thumb:
            return "—"
        return format_html('<img src="{}" alt="" width="96">', thumb.url)


@admin.register(Page)
class PageAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    """The legal pages and About exist from the start (footer and checkout link to them);
    the owner pastes the lawyer-approved text. They can't be added or deleted here. A text
    change is a new version (orders record the accepted terms / privacy version). About
    uses the text as its intro and adds sections (photo + text blocks)."""

    list_display = ("title", "has_text_ka", "has_text_en", "version", "text_updated_at")
    readonly_fields = ("version", "text_updated_at")

    def get_fields(self, request, obj=None):
        if obj is not None and obj.key == Page.Key.ABOUT:
            return ("title", "body")
        return ("title", "body", "version", "text_updated_at")

    def get_inlines(self, request, obj):
        return [PageSectionInline] if obj is not None and obj.key == Page.Key.ABOUT else []

    def get_form(self, request, obj=None, **kwargs):
        # modeltranslation asks with fields=None (= every model field); keep ours.
        if kwargs.get("fields") is None:
            kwargs["fields"] = self.replace_orig_field(
                [name for name in self.get_fields(request, obj) if name not in self.readonly_fields]
            )
        form = super().get_form(request, obj, **kwargs)
        if obj is not None and obj.key == Page.Key.ABOUT:
            for name in ("body_ka", "body_en"):
                if name in form.base_fields:
                    form.base_fields[name].help_text = gettext(
                        "The intro under the title. The story itself goes into the sections."
                    )
        return form

    def save_model(self, request, obj, form, change):
        save_page(obj, form.changed_data)

    def save_formset(self, request, form, formset, change):
        if formset.model is not PageSection:
            return super().save_formset(request, form, formset, change)
        instances = formset.save(commit=False)
        for obj in formset.deleted_objects:
            obj.delete()
        changed = [id(f.instance) for f in formset.forms if "image" in f.changed_data]
        queued = []
        for section in instances:
            if id(section) in changed and section.image:
                try:
                    processed = process_upload(section.image.file)
                except InvalidImageError:
                    messages.error(
                        request,
                        gettext("“%(name)s” is not a readable image and was skipped.")
                        % {"name": section.image.name},
                    )
                    continue
                section.image = processed.file
                if processed.below_recommended:
                    messages.warning(
                        request,
                        gettext(
                            "A photo is %(w)s×%(h)s px — below the recommended 2000px; it "
                            "may look soft on large screens."
                        )
                        % {"w": processed.width, "h": processed.height},
                    )
                queued.append(section)
            section.save()
        formset.save_m2m()
        from .tasks import generate_section_renditions

        for section in queued:
            pk = section.pk
            transaction.on_commit(lambda pk=pk: generate_section_renditions(pk))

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


@admin.register(BudgetRange)
class BudgetRangeAdmin(BaseModelAdmin, TabbedTranslationAdmin):
    """The budget choices on the commission form."""

    list_display = ("label", "is_active")
    ordering_field = "sort_order"
    hide_ordering_field = True
    fields = ("label", "is_active")


class CommissionInboxFilter(admin.SimpleListFilter):
    """Opens on the requests still open (new or in talks)."""

    title = _("show")
    parameter_name = "view"

    def lookups(self, request, model_admin):
        return (
            ("accepted", _("Accepted")),
            ("declined", _("Declined")),
            ("all", _("All requests")),
        )

    def choices(self, changelist):
        yield {
            "selected": self.value() is None,
            "query_string": changelist.get_query_string(remove=[self.parameter_name]),
            "display": _("Open"),
        }
        for value, label in self.lookup_choices:
            yield {
                "selected": self.value() == value,
                "query_string": changelist.get_query_string({self.parameter_name: value}),
                "display": label,
            }

    def queryset(self, request, queryset):
        value = self.value()
        if value == "all":
            return queryset
        if value in ("accepted", "declined"):
            return queryset.filter(status=value)
        return queryset.filter(status__in=CommissionRequest.OPEN)


STATUS_LABELS = {
    "new": "warning",
    "in_talks": "info",
    "accepted": "success",
    "declined": "danger",
}


@admin.register(CommissionRequest)
class CommissionRequestAdmin(BaseModelAdmin):
    """Inbox like the contact messages: the request is read-only; the owner answers by email
    or phone (Reply-To is the customer in the notification email too) and moves the status
    on. Reference photos are private: they open through `photo_view` (staff only)."""

    list_display = ("sender", "snippet", "reference", "received", "state")
    list_filter = (CommissionInboxFilter,)
    search_fields = ("name", "email", "phone", "description", "reference_sku")
    actions = ("anonymize",)
    readonly_fields = (
        "received",
        "reply",
        "call",
        "reference_link",
        "budget_label",
        "description_text",
        "photo_gallery",
        "language",
    )
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "description_text",
                    "photo_gallery",
                    "reference_link",
                    "budget_label",
                    "received",
                    "language",
                )
            },
        ),
        (_("Answer"), {"fields": ("reply", "call", "status", "internal_notes")}),
    )

    def has_add_permission(self, request):
        return False

    def get_urls(self):
        return [
            path(
                "<int:pk>/photo/<int:photo_pk>/",
                self.admin_site.admin_view(self.photo_view),
                name="pages_commissionrequest_photo",
            ),
            *super().get_urls(),
        ]

    def photo_view(self, request, pk: int, photo_pk: int):
        """Stream one private reference photo to staff (never a public URL)."""
        if not self.has_view_permission(request):
            raise PermissionDenied
        photo = CommissionPhoto.objects.filter(pk=photo_pk, request_id=pk).first()
        if photo is None:
            raise Http404
        try:
            handle = photo.image.open("rb")
        except FileNotFoundError as error:
            raise Http404 from error
        response = FileResponse(handle, content_type="image/jpeg")
        response["Cache-Control"] = "private, no-store"
        response["Content-Disposition"] = f'inline; filename="reference-{pk}-{photo_pk}.jpg"'
        return response

    @admin.action(description=_("Remove personal data (on the sender's request)"))
    def anonymize(self, request, queryset):
        for item in queryset:
            anonymize_request(item)
        self.message_user(request, _("Personal data removed."))

    @display(description=_("from"))
    def sender(self, obj: CommissionRequest):
        return format_html("{}<br><small>{}</small>", obj.name, obj.email)

    @display(description=_("description"))
    def snippet(self, obj: CommissionRequest):
        return Truncator(obj.description).chars(80)

    @display(description=_("reference piece"))
    def reference(self, obj: CommissionRequest):
        return obj.reference_sku or "—"

    @display(description=_("received"))
    def received(self, obj: CommissionRequest):
        return localtime(obj.created_at).strftime("%d.%m.%Y %H:%M")

    @display(description=_("status"), label=STATUS_LABELS)
    def state(self, obj: CommissionRequest):
        return obj.status, obj.get_status_display()

    @display(description=_("description"))
    def description_text(self, obj: CommissionRequest):
        return format_html(
            '<div class="contact-message">{}</div>', linebreaksbr(obj.description or "—")
        )

    @display(description=_("reference photos"))
    def photo_gallery(self, obj: CommissionRequest):
        photos = list(obj.photos.all())
        if not photos:
            return "—"
        links = format_html_join(
            "",
            '<a href="{0}" target="_blank" rel="noopener" class="commission-photo">'
            '<img src="{0}" alt="{1}" loading="lazy"></a>',
            (
                (
                    reverse("admin:pages_commissionrequest_photo", args=[obj.pk, photo.pk]),
                    _("Reference photo %(number)s") % {"number": index},
                )
                for index, photo in enumerate(photos, start=1)
            ),
        )
        return format_html('<div class="commission-photos">{}</div>', links)

    @display(description=_("reference piece"))
    def reference_link(self, obj: CommissionRequest):
        product = obj.reference_product
        if product is None:
            return obj.reference_sku or "—"
        url = reverse("admin:catalog_product_change", args=[product.pk])
        first = product.images.first()
        thumb = admin_thumb(first.image) if first else None
        if thumb:
            return format_html(
                '<a class="link commission-reference" href="{}"><img src="{}" alt="" width="64">'
                "<span>{} · {}</span></a>",
                url,
                thumb.url,
                product.name,
                product.sku,
            )
        return format_html('<a class="link" href="{}">{} · {}</a>', url, product.name, product.sku)

    @display(description=_("email"))
    def reply(self, obj: CommissionRequest):
        if obj.anonymized_at:
            return "—"
        subject = urlencode({"subject": _("Re: your commission request")}, quote_via=quote)
        return format_html(
            '<a class="order-btn" href="mailto:{}?{}">{} {}</a>',
            obj.email,
            subject,
            _("Reply to"),
            obj.email,
        )

    @display(description=_("phone"))
    def call(self, obj: CommissionRequest):
        if not obj.phone:
            return "—"
        return format_html(
            '<a class="order-btn" href="tel:{}">{}</a>', obj.phone, format_phone(obj.phone)
        )
