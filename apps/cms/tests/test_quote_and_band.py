"""Quote and full-width background blocks: the overrides of cms/templates, and the site's
stylesheet that goes with them."""

import hashlib
from pathlib import Path

import dsfr
import pytest
import sites_conformes
from django.contrib.staticfiles import finders
from django.template.loader import get_template
from sites_conformes.core.blocks import STREAMFIELD_COMMON_BLOCKS
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Site

from cms.pages.models import ContentPage

BLOCKS = dict(STREAMFIELD_COMMON_BLOCKS)

# The upstream templates that cms/templates copies (quote.html, full_width_background.html)
# or replaces (dsfr/quote.html), as of sites-conformes 214dbe5c and django-dsfr 3.5.2.
UPSTREAM = Path(sites_conformes.__file__).parent / "core/templates/sites_conformes_core/blocks"
UPSTREAM_TEMPLATES = {
    UPSTREAM / "quote.html": "8995b3ca6b4938aba2475d844ea9fb5e4ef6dd3f95fc40d48d2cffbd01c8e07a",
    UPSTREAM / "full_width_background.html": (
        "6c48429d989d4137525d330bee302aba7ab859b33eb65bdb7e0f5b3c796522c0"
    ),
    Path(dsfr.__file__).parent / "templates/dsfr/quote.html": (
        "9de9835f6efa4a8916764127299ea61300b1deb7edc1329e5aa7936e370cb5af"
    ),
}


@pytest.fixture(autouse=True)
def plain_storages(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def render_quote(**value):
    block = BLOCKS["quote"]
    return block.render(block.to_python({"quote": "Il fait trop chaud.", **value}))


def test_overrides_come_from_the_cms():
    for name in ("base.html", "blocks/quote.html", "blocks/full_width_background.html"):
        origin = get_template(f"sites_conformes_core/{name}").origin.name
        assert "/cms/templates/" in origin


@pytest.mark.parametrize("path", UPSTREAM_TEMPLATES, ids=lambda path: path.name)
def test_upstream_templates_are_the_ones_copied(path):
    """Fails on a repin that changes an upstream template: re-diff the copy in cms/templates
    against it (it may have fixed what the copy works around), then update the hash."""
    assert hashlib.sha256(path.read_bytes()).hexdigest() == UPSTREAM_TEMPLATES[path]


def test_quote_without_portrait_has_no_column_for_it():
    html = render_quote(author_name="Prénom Nom", author_title="Fonction, organisation")

    assert '<figure class="fr-quote">' in html
    assert "fr-quote--column" not in html
    assert "fr-quote__image" not in html


@pytest.mark.django_db
def test_quote_with_portrait_keeps_the_column():
    image = get_image_model().objects.create(title="Portrait", file=get_test_image_file())

    html = render_quote(image=image.pk, color="green-emeraude")

    assert '<figure class="fr-quote fr-quote--column fr-quote--green-emeraude">' in html
    assert '<div class="fr-quote__image">' in html


def test_quote_is_readable():
    html = render_quote(author_name="Prénom Nom", author_title="Fonction, organisation")

    assert "<p>Il fait trop chaud.</p>" in html
    assert '<p class="fr-quote__author">Prénom Nom</p>' in html
    assert '<ul class="fr-quote__source fr-text--md fr-text-default--grey fr-mb-0">' in html
    assert "<li>Fonction, organisation</li>" in html
    assert "<cite>" not in html


def test_quote_alone_has_no_empty_caption():
    assert "<figcaption>" not in render_quote()


def test_full_width_background_is_compact():
    block = BLOCKS["fullwidthbackground"]
    paragraph = {"type": "paragraph", "value": "<p>Court</p>"}
    value = block.to_python({"bg_color_class": "blue-france", "content": [paragraph]})

    html = block.render(value)

    classes = html.split('class="', 1)[1].split('"', 1)[0].split()
    assert {"fr-py-3w", "fr-py-md-4w", "cms-band-compact"} <= set(classes)
    assert "fr-py-5w" not in classes
    # the outer margins are still the block's own
    assert {"fr-mt-5w", "fr-mb-5w"} <= set(classes)


def test_stylesheet_is_found():
    css = finders.find("cms/css/site.css")

    assert css
    rules = Path(css).read_text()
    assert ":first-child" in rules and "margin-top: 0 !important" in rules
    assert ":last-child" in rules and "margin-bottom: 0 !important" in rules


@pytest.mark.django_db
def test_pages_link_the_stylesheet_after_the_dsfr(client, settings):
    settings.POSTHOG_KEY = "phc_test"
    root = Site.objects.get(is_default_site=True).root_page
    page = ContentPage(title="Citation", slug="citation")
    root.add_child(instance=page)

    html = client.get(page.url).content.decode()

    assert html.index("dsfr.min.css") < html.index('href="/static/cms/css/site.css"')
    # sites_conformes_posthog's override of base.html is still in the chain
    assert 'posthog.init("phc_test"' in html
