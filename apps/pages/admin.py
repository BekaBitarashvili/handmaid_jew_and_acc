from django.contrib import admin
from django.utils import translation
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from modeltranslation.admin import TabbedTranslationAdmin
from unfold.decorators import display

from apps.core.admin_base import BaseModelAdmin

from .models import HeroSlide, Page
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
