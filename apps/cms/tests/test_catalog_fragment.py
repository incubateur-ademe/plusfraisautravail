"""Pages catalogue : la réponse partielle (?fragment=1) que cms/catalog_filters.js demande après un
choix de filtre. Les mêmes blocs que la page complète, sans en-tête, menus ni pied de page, et avec
moins de requêtes."""

import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from sites_conformes.core.models import CatalogIndexPage, Category
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def catalog():
    """Trois fiches, une par page. Deux en BTP."""
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="Solutions",
        slug="solutions",
        posts_per_page=1,
        filter_selection=CatalogIndexPage.MULTIPLE_FILTERS,
    )
    root.add_child(instance=page)
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=page.locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=page.locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=page.locale
    )
    for i in range(3):
        entry = page.add_child(instance=ContentPage(title=f"Fiche {i}", slug=f"fiche-{i}"))
        entry.categories.add(agri if i == 2 else btp)
        entry.save_revision().publish()
    return page


def regions(html):
    return re.findall(r'data-catalog-region="([a-z]+)"', html)


def hrefs(html):
    return [unescape(href) for href in re.findall(r'href="([^"]*)"', html)]


def test_fragment_has_the_regions_of_the_page_and_nothing_else(client, catalog):
    page = client.get(catalog.url).content.decode()
    fragment = client.get(catalog.url, {"fragment": "1"}).content.decode()

    assert regions(fragment) == regions(page)
    assert {"filters", "active", "results"} <= set(regions(fragment))
    assert "<title>" in fragment
    assert "fr-header" in page and "fr-header" not in fragment
    assert "fr-footer" in page and "fr-footer" not in fragment


def test_fragment_is_filtered_and_paginated_like_the_page(client, catalog):
    query = {"category": "btp", "page": "2"}
    page = client.get(catalog.url, query)
    fragment = client.get(catalog.url, {**query, "fragment": "1"})

    assert [e.title for e in fragment.context["entries"]] == ["Fiche 1"]
    assert [e.title for e in page.context["entries"]] == ["Fiche 1"]
    html = fragment.content.decode()
    assert "2 résultats" in html
    assert re.search(r"Page 2\s+/ 2", html)  # <title>


def test_links_of_the_fragment_do_not_keep_the_parameter(client, catalog):
    html = client.get(catalog.url, {"category": "btp", "fragment": "1"}).content.decode()

    links = [parse_qs(urlsplit(href).query) for href in hrefs(html)]
    assert any(link.get("page") for link in links), "pas de pagination"
    assert not [link for link in links if "fragment" in link]
    assert "fragment" not in html.split("<body>", 1)[1].replace("catalog_fragment", "")


def test_fragment_needs_fewer_queries(client, catalog, no_catalog_cache):
    client.get(catalog.url)  # caches de rendus, d'emplacements… chauds pour les deux
    with CaptureQueriesContext(connection) as page:
        client.get(catalog.url)
    with CaptureQueriesContext(connection) as fragment:
        client.get(catalog.url, {"fragment": "1"})
    assert len(fragment) < len(page)


def test_other_fragment_values_serve_the_page(client, catalog):
    html = client.get(catalog.url, {"fragment": "0"}).content.decode()
    assert "fr-header" in html
    assert "fragment=" not in html
