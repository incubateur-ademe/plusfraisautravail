"""Page layout overrides of sites-conformes templates: breadcrumb above the hero, no filtered
categories after a catalog's title, accordions aligned with the text around them."""

import re

import pytest
from sites_conformes.blog.models import Category
from sites_conformes.core.models import CatalogIndexPage
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db

HERO = [("old_hero", {"header_with_title": True, "header_color_class": "blue-france"})]


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def publish(parent, page):
    parent.add_child(instance=page)
    page.save_revision().publish()
    return page


@pytest.fixture
def root():
    return Site.objects.get(is_default_site=True).root_page


def content_page(parent, title, **kwargs):
    return publish(parent, ContentPage(title=title, slug=title.lower().replace(" ", "-"), **kwargs))


def breadcrumb_count(html):
    return html.count('class="fr-breadcrumb"')


def test_breadcrumb_above_the_hero(client, root):
    parent = content_page(root, "Solutions")
    page = content_page(parent, "Adiabatique", hero=HERO)
    html = client.get(page.url).content.decode()
    assert breadcrumb_count(html) == 1
    assert html.index('class="fr-breadcrumb"') < html.index("cmsfr-hero")


def test_breadcrumb_kept_without_hero(client, root):
    parent = content_page(root, "Solutions")
    page = content_page(parent, "Adiabatique")
    html = client.get(page.url).content.decode()
    assert breadcrumb_count(html) == 1
    assert html.index('class="fr-breadcrumb"') < html.index("<h1")


def test_catalog_title_without_filtered_categories(client, root):
    category = Category.objects.create(name="Agriculture", slug="agriculture")
    catalog = publish(root, CatalogIndexPage(title="Inspirations", slug="inspirations", hero=HERO))
    entry = content_page(catalog, "Ferme")
    entry.categories.add(category)
    entry.save_revision().publish()

    html = client.get(f"{catalog.url}?category=agriculture").content.decode()
    h1 = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S).group(1)
    assert "Agriculture" not in h1
    assert "Inspirations" in h1
    assert "Agriculture" in re.search(r"<title>(.*?)</title>", html, re.S).group(1)


def test_accordions_have_no_offset(client, root):
    body = [("accordions", [("accordion", {"title": "Une question", "content": "<p>Oui.</p>"})])]
    page = content_page(root, "Reglementation", body=body)
    html = client.get(page.url).content.decode()
    assert "Une question" in html
    assert "fr-col-offset-md-2" not in html
