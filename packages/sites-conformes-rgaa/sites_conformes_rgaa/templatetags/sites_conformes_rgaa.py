from django import template

from sites_conformes_rgaa.emoji_wrapping import wrap_emojis_in_html

register = template.Library()


@register.filter
def wrap_emojis(html):
    """Wrap the emojis of rendered rich text so screen readers skip them."""
    return wrap_emojis_in_html(str(html))[0]
