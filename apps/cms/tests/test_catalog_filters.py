"""Filtres des pages catalogue : une ligne de listes déroulantes au-dessus des résultats, trois
cartes par ligne, et le format des URL inchangé (?category=a&category=b&tag=c#posts-list)."""

import re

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
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="S'inspirer d'employeurs",
        slug="inspirations",
        filter_selection=CatalogIndexPage.MULTIPLE_FILTERS,
    )
    root.add_child(instance=page)
    locale = page.locale
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=locale
    )
    tag = Tag.objects.create(name="Chaleur", slug="chaleur")
    for title, category in [("Chantier", btp), ("Serre", agri), ("Vigne", agri)]:
        entry = page.add_child(instance=ContentPage(title=title, slug=title.lower()))
        entry.categories.add(category)
        if title == "Vigne":
            entry.tags.add(tag)
        entry.save_revision().publish()
    return page


def entry_titles(response):
    return sorted(entry.title for entry in response.context["entries"])


def test_filters_are_dropdowns_above_the_results(client, catalog):
    html = client.get(catalog.url).content.decode()

    assert "fr-sidemenu" not in html
    form = html.index('class="pfat-catalog-filters')
    assert form < html.index('id="posts-list"')
    # Une liste par groupe de catégories, une pour les étiquettes, en cases à cocher.
    assert 'aria-controls="catalog-filter-category-1"' in html
    assert 'aria-controls="catalog-filter-tag-0"' in html
    btp = r'type="checkbox"\s+id="catalog-filter-category-1-btp"\s+name="category"\s+value="btp"'
    assert re.search(btp, html)
    assert re.search(r'name="tag"\s+value="chaleur"', html)
    # Le formulaire s'envoie sans JS, vers l'ancre des résultats.
    assert f'action="{catalog.url}#posts-list"' in html
    assert '<button type="submit" class="fr-btn">Filtrer</button>' in html
    assert "cms/catalog_filters.js" in html


def test_three_cards_per_row_on_large_screens(client, catalog):
    html = client.get(catalog.url).content.decode()
    assert html.count('class="fr-col-12 fr-col-md-6 fr-col-lg-4"') == 3
    assert "3 résultats" in html


def test_selected_categories_filter_the_entries(client, catalog):
    response = client.get(catalog.url + "?category=secteurs&category=agriculture")
    assert entry_titles(response) == ["Serre", "Vigne"]
    html = response.content.decode()
    assert re.search(r'value="agriculture"\s+data-path="[^"]+"\s+checked', html)
    assert "1 sélectionné" in html
    assert "Réinitialiser les filtres" in html


def test_several_categories_and_a_tag_keep_the_url_format(client, catalog):
    response = client.get(catalog.url + "?category=secteurs&category=btp&category=agriculture")
    assert entry_titles(response) == ["Chantier", "Serre", "Vigne"]

    response = client.get(catalog.url + "?category=secteurs&category=agriculture&tag=chaleur")
    assert entry_titles(response) == ["Vigne"]
    assert re.search(r'value="chaleur"\s+checked', response.content.decode())


def test_single_selection_uses_radio_buttons(client, catalog):
    catalog.filter_selection = CatalogIndexPage.SINGLE_FILTER
    catalog.save()
    response = client.get(catalog.url + "?category=btp")
    assert entry_titles(response) == ["Chantier"]
    btp = r'type="radio"\s+id="catalog-filter-category-1-btp"\s+name="category"\s+value="btp"'
    btp += r"\s+checked"
    assert re.search(btp, response.content.decode())
