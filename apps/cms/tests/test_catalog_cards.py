"""Pages catalogue : ce que les cartes chargent. Les fiches sans leur contenu ni leurs catégories
et étiquettes, les filtres d'image analysés une fois, et la réponse partielle sans le contenu de la
page."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from sites_conformes.core.models import CatalogIndexPage, Category
from wagtail.images.exceptions import InvalidFilterSpecError
from wagtail.images.models import Filter
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def plain_static(settings, no_catalog_cache):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def catalog():
    """Quatre fiches : deux catégories pour la première, une pour les autres."""
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="Solutions",
        slug="solutions",
        posts_per_page=10,
        filter_selection=CatalogIndexPage.MULTIPLE_FILTERS,
    )
    root.add_child(instance=page)
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=page.locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=page.locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=page.locale
    )
    for i in range(4):
        entry = page.add_child(instance=ContentPage(title=f"Fiche {i}", slug=f"fiche-{i}"))
        entry.categories.add(*([btp, agri] if i == 0 else [agri if i % 2 else btp]))
        entry.save_revision().publish()
    return page


def test_posts_are_one_query_without_the_entry_body(catalog):
    with CaptureQueriesContext(connection) as queries:
        entries = list(catalog.posts)

    entry_queries = [q["sql"] for q in queries if 'FROM "cms_pages_contentpage"' in q["sql"]]
    assert len(entry_queries) == 1, entry_queries  # plus de requête .specific()
    assert '"cms_pages_contentpage"."body"' not in entry_queries[0]
    assert all(type(e) is ContentPage for e in entries)


def test_cards_show_neither_categories_nor_tags_and_do_not_load_them(client, catalog):
    """La maquette des filtres : titre, description, flèche. Les catégories et étiquettes de
    chaque fiche ne sont plus chargées pour les cartes (les filtres les lisent en SQL)."""
    html = client.get(catalog.url).content.decode()

    results = html[html.index('id="posts-list"') :]
    assert results.count("fr-card__title") == 4
    assert "fr-tag" not in results
    assert "fr-card__start" not in results
    assert catalog.posts._prefetch_related_lookups == ()


def test_image_filters_parse_a_spec_once():
    first, second = Filter("fill-400x300|format-webp"), Filter("fill-400x300|format-webp")

    assert first.operations is second.operations
    assert [type(op).__name__ for op in first.operations] == [
        "FillOperation",
        "FormatOperation",
    ]
    with pytest.raises(InvalidFilterSpecError):  # comme sans le partage
        _ = Filter("nothing-1").operations


def test_fragment_leaves_out_the_page_body_and_keeps_its_place(client, catalog):
    catalog.body = [("paragraph", "<p>Texte du catalogue</p>")]
    catalog.save_revision().publish()

    page = client.get(catalog.url).content.decode()
    fragment = client.get(catalog.url, {"fragment": "1"}).content.decode()

    assert "Texte du catalogue" in page
    assert "data-catalog-body" in page
    assert "Texte du catalogue" not in fragment
    assert 'data-catalog-keep="body"' in fragment


def test_fragment_still_has_the_description_of_a_category(client, catalog):
    Category.objects.filter(slug="btp").update(description="<p>Le BTP au frais</p>")

    fragment = client.get(catalog.url, {"category": "btp", "fragment": "1"}).content.decode()

    assert "Le BTP au frais" in fragment
    assert "data-catalog-keep" not in fragment
