from modeltranslation.translator import TranslationOptions, register

from .models import BudgetRange, FAQGroup, FAQItem, HeroSlide, Page, PageSection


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


@register(PageSection)
class PageSectionTranslationOptions(TranslationOptions):
    fields = ("alt", "heading", "body")


@register(BudgetRange)
class BudgetRangeTranslationOptions(TranslationOptions):
    fields = ("label",)
