from modeltranslation.translator import TranslationOptions, register

from .models import SiteSettings


@register(SiteSettings)
class SiteSettingsTranslationOptions(TranslationOptions):
    fields = (
        "announcement_bar",
        "intro_text",
        "contact_auto_reply_note",
        "commission_auto_reply_note",
    )
