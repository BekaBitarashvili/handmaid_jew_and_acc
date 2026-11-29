from modeltranslation.translator import TranslationOptions, register

from .models import FAQGroup, FAQItem, HeroSlide, Page


@register(HeroSlide)
class HeroSlideTranslationOptions(TranslationOptions):
    fields = ("title", "subtitle", "primary_text", "secondary_text")


@register(Page)
class PageTranslationOptions(TranslationOptions):
    fields = ("title", "body")


@register(FAQGroup)
class FAQGroupTranslationOptions(TranslationOptions):
    fields = ("title",)


@register(FAQItem)
class FAQItemTranslationOptions(TranslationOptions):
    fields = ("question", "answer")
