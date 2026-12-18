"""Quote block: the override of cms/templates, and the upstream templates it stands in for."""

import hashlib
from pathlib import Path

import dsfr
import pytest
import sites_conformes
from django.template.loader import get_template
from sites_conformes.core.blocks import STREAMFIELD_COMMON_BLOCKS
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file

BLOCKS = dict(STREAMFIELD_COMMON_BLOCKS)

# The upstream templates that cms/templates copies (sites-conformes quote.html) or replaces
# (django-dsfr dsfr/quote.html), as of sites-conformes 214dbe5c and django-dsfr 3.5.2.
UPSTREAM_TEMPLATES = {
    Path(sites_conformes.__file__).parent
    / "core/templates/sites_conformes_core/blocks/quote.html": (
        "8995b3ca6b4938aba2475d844ea9fb5e4ef6dd3f95fc40d48d2cffbd01c8e07a"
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


def test_override_comes_from_the_cms():
    origin = get_template("sites_conformes_core/blocks/quote.html").origin.name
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
