"""Emojis are wrapped when rich text is rendered, never in the stored content."""

from django.template import Context, Template
from wagtail.rich_text import RichText

WRAPPED = '<span aria-hidden="true" class="sites-conformes-rgaa-emoji" role="img">✅</span>'


def test_rich_text_value_renders_its_emojis_wrapped():
    value = RichText("<p>✅ <b>Création de fraîcheur :</b> l'eau nourrit les plantes</p>")

    assert WRAPPED in str(value)
    assert "sites-conformes-rgaa-emoji" not in value.source


def test_richtext_filter_renders_emojis_wrapped():
    template = Template("{% load wagtailcore_tags %}{{ html|richtext }}")

    assert WRAPPED in template.render(Context({"html": "<p>✅ ok</p>"}))


def test_rich_text_without_emoji_is_left_untouched():
    assert str(RichText("<p>Rien à signaler</p>")) == "<p>Rien à signaler</p>"
