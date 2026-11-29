"""`{% consent_allows "analytics" %} … {% endconsent_allows %}`: rendered only when
analytics is switched on for the site and the visitor allowed it."""

from django import template
from django.conf import settings

from apps.core import consent

register = template.Library()


class ConsentNode(template.Node):
    def __init__(self, category, nodelist):
        self.category = category
        self.nodelist = nodelist

    def render(self, context):
        request = context.get("request")
        category = self.category.resolve(context)
        if request is None or not settings.ANALYTICS_ENABLED:
            return ""
        return self.nodelist.render(context) if consent.read(request).allows(category) else ""


@register.tag
def consent_allows(parser, token):
    try:
        _tag, category = token.split_contents()
    except ValueError as error:
        raise template.TemplateSyntaxError('Usage: {% consent_allows "analytics" %}') from error
    nodelist = parser.parse(("endconsent_allows",))
    parser.delete_first_token()
    return ConsentNode(parser.compile_filter(category), nodelist)
