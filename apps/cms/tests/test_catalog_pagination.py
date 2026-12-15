"""Pages catalogue : les fiches sont paginées selon « Fiches par page » (posts_per_page) de l'admin,
filtrées ou non ; les liens de pagination gardent les filtres, et changer de filtre revient à la
première page."""

import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest
from sites_conformes.core.models import CatalogIndexPage, Category, Tag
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
    """Cinq fiches, deux par page : trois pages. Quatre en agriculture, deux avec l'étiquette."""
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="Solutions",
        slug="solutions",
        posts_per_page=2,
        filter_selection=CatalogIndexPage.MULTIPLE_FILTERS,
    )
    root.add_child(instance=page)
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=page.locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=page.locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=page.locale
    )
    tag = Tag.objects.create(name="Chaleur", slug="chaleur")
    for i in range(5):
        entry = page.add_child(instance=ContentPage(title=f"Fiche {i}", slug=f"fiche-{i}"))
        entry.categories.add(btp if i == 0 else agri)
        if i % 2:
            entry.tags.add(tag)
        entry.save_revision().publish()
    return page


def titles(response):
    return [entry.title for entry in response.context["entries"]]


def results(html):
    """La région des résultats, que le filtrage sans rechargement remplace en entier."""
    return html[html.index('id="posts-list"') :]


def pagination_links(html):
    nav = re.search(r'<nav role="navigation"\s+class="fr-pagination".*?</nav>', html, re.S)
    assert nav, "pas de pagination"
    hrefs = re.findall(r'href="([^"]*)"', nav[0])
    return [parse_qs(urlsplit(unescape(href)).query) for href in hrefs]


def test_entries_are_paginated(client, catalog):
    response = client.get(catalog.url)
    assert titles(response) == ["Fiche 0", "Fiche 1"]
    html = response.content.decode()
    assert "5 résultats" in html
    assert re.search(r"Page 1\s+/ 3", html)  # <title>
    assert pagination_links(results(html))

    assert titles(client.get(catalog.url + "?page=2")) == ["Fiche 2", "Fiche 3"]
    assert titles(client.get(catalog.url + "?page=3")) == ["Fiche 4"]


@pytest.mark.parametrize(("page", "expected"), [("999", "Fiche 4"), ("abc", "Fiche 0")])
def test_invalid_page_numbers_do_not_fail(client, catalog, page, expected):
    response = client.get(catalog.url + f"?page={page}")
    assert response.status_code == 200
    assert expected in titles(response)


def test_page_zero_does_not_fail(client, catalog):
    assert client.get(catalog.url + "?page=0").status_code == 200


def test_filtered_entries_are_paginated_and_links_keep_the_filters(client, catalog):
    url = catalog.url + "?category=secteurs&category=agriculture&tag=chaleur"
    response = client.get(url)
    # Fiches 1 et 3 : en agriculture, avec l'étiquette.
    assert titles(response) == ["Fiche 1", "Fiche 3"]

    response = client.get(catalog.url + "?category=secteurs&category=agriculture")
    assert titles(response) == ["Fiche 1", "Fiche 2"]
    html = response.content.decode()
    assert "4 résultats" in html
    links = pagination_links(results(html))
    assert {"category": ["secteurs", "agriculture"], "page": ["2"]} in links

    response = client.get(catalog.url + "?category=secteurs&category=agriculture&page=2")
    assert titles(response) == ["Fiche 3", "Fiche 4"]


def test_changing_a_filter_goes_back_to_the_first_page(client, catalog):
    html = client.get(catalog.url + "?category=agriculture&page=2").content.decode()
    form = html[html.index('class="pfat-catalog-filters') : html.index("</form>")]
    # Le formulaire n'envoie que les filtres, la réinitialisation ramène à la page nue.
    assert 'name="page"' not in form
    assert f'action="{catalog.url}#posts-list"' in html
    assert f'href="{catalog.url}#posts-list">Réinitialiser les filtres' in html
    assert "page=" not in form
