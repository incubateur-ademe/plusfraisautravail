"""Full-width background block: the override of cms/templates, and the site's stylesheet
that goes with it."""

import hashlib
from pathlib import Path

import pytest
import sites_conformes
from django.contrib.staticfiles import finders
from django.template.loader import get_template
from sites_conformes.core.blocks import STREAMFIELD_COMMON_BLOCKS
from wagtail.models import Site

from cms.pages.models import ContentPage

BLOCKS = dict(STREAMFIELD_COMMON_BLOCKS)

# The upstream template that cms/templates copies, as of sites-conformes 36e2918c.
UPSTREAM = (
    Path(sites_conformes.__file__).parent
    / "core/templates/sites_conformes_core/blocks/full_width_background.html"
)
UPSTREAM_SHA256 = "a528e5e19f2f563a092cf3e99369916e76b1d9a5821625afb5e09e6ccc7cfe8b"


@pytest.fixture(autouse=True)
def plain_storages(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    settings.STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def test_overrides_come_from_the_cms():
    for name in ("base.html", "blocks/full_width_background.html"):
        origin = get_template(f"sites_conformes_core/{name}").origin.name
        assert "/cms/templates/" in origin


def test_upstream_template_is_the_one_copied():
    """Fails on a repin that changes the upstream template: re-diff the copy in cms/templates
    against it, then update the hash."""
    assert hashlib.sha256(UPSTREAM.read_bytes()).hexdigest() == UPSTREAM_SHA256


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
    page = ContentPage(title="Bandeau", slug="bandeau")
    root.add_child(instance=page)

    html = client.get(page.url).content.decode()

    assert html.index("dsfr.min.css") < html.index('href="/static/cms/css/site.css"')
    # sites_conformes_posthog's override of base.html is still in the chain
    assert 'posthog.init("phc_test"' in html
