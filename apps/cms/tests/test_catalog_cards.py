"""Pages catalogue : ce que les cartes chargent. Les fiches sans leur contenu, leurs catégories
reprises de celles des filtres, les filtres d'image analysés une fois, et la réponse partielle sans
le contenu de la page."""

import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from sites_conformes.core.models import CatalogIndexPage, Category
from wagtail.images.exceptions import InvalidFilterSpecError
from wagtail.images.models import Filter
from wagtail.models import Site

from cms.pages import catalog as catalog_module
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


def card_tags(html):
    """Les étiquettes de chaque carte, dans l'ordre des cartes."""
    cards = re.split(r'class="fr-card[ "]', html)[1:]
    return [re.findall(r'<p class="fr-tag">([^<]+)</p>', card) for card in cards]


def test_posts_are_one_query_without_the_entry_body(catalog):
    with CaptureQueriesContext(connection) as queries:
        entries = list(catalog.posts)

    entry_queries = [q["sql"] for q in queries if 'FROM "cms_pages_contentpage"' in q["sql"]]
    assert len(entry_queries) == 1, entry_queries  # plus de requête .specific()
    assert '"cms_pages_contentpage"."body"' not in entry_queries[0]
    assert all(type(e) is ContentPage for e in entries)


def categories_of_entries(queries):
    """Les requêtes qui chargent des catégories par fiche (une copie de chacune par fiche)."""
    sql = [q["sql"] for q in queries]
    return [q for q in sql if 'FROM "sites_conformes_core_category"' in q and "contentpage" in q]


def test_cards_reuse_the_categories_of_the_filters(client, catalog, monkeypatch):
    with CaptureQueriesContext(connection) as attached:
        html = client.get(catalog.url).content.decode()
    monkeypatch.setattr(catalog_module, "attach_categories", lambda *a: 1 / 0)
    with CaptureQueriesContext(connection) as prefetched:
        fallback = client.get(catalog.url).content.decode()

    assert card_tags(html) == [["BTP", "Agriculture"], ["Agriculture"], ["BTP"], ["Agriculture"]]
    assert card_tags(fallback) == card_tags(html)
    # Les catégories sont celles déjà lues pour les filtres, pas une copie par fiche.
    assert categories_of_entries(attached) == []
    assert len(categories_of_entries(prefetched)) == 1


def test_a_category_of_another_tree_falls_back_to_the_usual_loading(client, catalog):
    stray = Category.objects.create(name="Ailleurs", slug="ailleurs", locale=catalog.locale)
    entry = ContentPage.objects.child_of(catalog).first()
    entry.categories.add(stray)
    entry.save_revision().publish()
    entries = list(catalog.posts)
    filters = catalog.category_filters()
    filters.by_id.pop(stray.pk)

    catalog_module.attach_categories(entries, filters)

    with CaptureQueriesContext(connection) as queries:
        names = {e.pk: [c.name for c in e.categories.all()] for e in entries}
    assert not queries
    assert "Ailleurs" in names[entry.pk]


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
