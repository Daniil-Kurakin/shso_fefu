from django import template
from django.utils.html import linebreaks
from django.utils.safestring import mark_safe

from apps.core.sanitizer import sanitize_html

register = template.Library()


@register.filter
def rich_text(value):
    rendered = (
        sanitize_html(value)
        if "<" in value and ">" in value
        else linebreaks(value, autoescape=True)
    )
    return mark_safe(rendered)  # noqa: S308 — HTML input was sanitized above.
