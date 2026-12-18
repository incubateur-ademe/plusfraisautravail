"""Pages catalogue : le nombre de requêtes SQL ne dépend ni du nombre de fiches ni du nombre de
catégories, filtrées ou non (/inspirations/, /solutions/)."""

import re
from collections import Counter

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from sites_conformes.core.models import CatalogIndexPage, Category, Tag
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def plain_storages(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture(autouse=True)
def _rendered_every_time(no_catalog_cache):
    """Le coût du rendu, pas celui d'un rendu gardé (test_catalog_cache.py)."""


def hero(block_type, image):
    """Un en-tête du type donné, avec l'image en couverture de la carte (``entry.cover``)."""
    block = ContentPage._meta.get_field("hero").stream_block.child_blocks[block_type]
    image_value = {"image": image.pk, "decorative": True, "alt_text": ""}
    raw = {
        "old_hero": {"header_image": image_value},
        "hero_text_image": {"image": image_value, "buttons": []},
        # L'image de ces deux en-têtes est un bloc qui contient l'image et son cadrage.
        "hero_text_wide_image": {"image": {"image": image_value}, "buttons": []},
        "hero_text_background_image": {"image": {"image": image_value}, "buttons": []},
    }[block_type]
    return [(block_type, block.to_python(raw))]


def build_catalog(n, selection=CatalogIndexPage.MULTIPLE_FILTERS, hero_type="old_hero"):
    """Comme /inspirations/ : trois groupes de catégories, des étiquettes, une image par fiche.
    Plus de fiches, c'est aussi plus de catégories (jusqu'à 6 par groupe) et d'étiquettes."""
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="Catalogue", slug="catalogue", filter_selection=selection, posts_per_page=100
    )
    root.add_child(instance=page)
    locale = page.locale
    groups = []
    for g in range(3):
        head = Category.objects.create(name=f"Groupe {g}", slug=f"groupe-{g}", locale=locale)
        children = [
            Category.objects.create(
                name=f"Catégorie {g}-{c}", slug=f"cat-{g}-{c}", parent=head, locale=locale
            )
            for c in range(min(n, 6))
        ]
        groups.append(children)
    tags = [Tag.objects.create(name=f"Étiquette {t}", slug=f"tag-{t}") for t in range(min(n, 5))]
    image = get_image_model().objects.create(title="Couverture", file=get_test_image_file())
    for i in range(n):
        entry = ContentPage(
            title=f"Fiche {i}",
            slug=f"fiche-{i}",
            search_description="Une fiche",
            hero=hero(hero_type, image),
        )
        page.add_child(instance=entry)
        for children in groups:
            entry.categories.add(children[i % len(children)])
        entry.tags.add(tags[i % len(tags)], tags[(i + 1) % len(tags)])
        entry.save_revision().publish()
    return page


def normalize(sql):
    return re.sub(r"\b\d+\b", "?", re.sub(r"'[^']*'", "?", sql))


def count_queries(client, url):
    client.get(url)  # Rendus des images et caches de Wagtail chauds, comme en production.
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    assert response.status_code == 200
    return response, [q["sql"] for q in ctx.captured_queries]


MAX_QUERIES = 41

SCENARIOS = {
    "sans filtre": "",
    "catégorie": "?category=groupe-0&category=cat-0-1",
    "étiquette": "?tag=tag-1",
    "catégorie et étiquette": "?category=cat-1-2&tag=tag-2",
}


@pytest.mark.parametrize("query", SCENARIOS.values(), ids=SCENARIOS.keys())
@pytest.mark.parametrize(
    "selection", [CatalogIndexPage.MULTIPLE_FILTERS, CatalogIndexPage.SINGLE_FILTER]
)
def test_query_count_does_not_grow_with_entries(client, query, selection):
    counts = {}
    for n in (3, 15):
        catalog = build_catalog(n, selection)
        response, queries = count_queries(client, catalog.url + query)
        assert response.context["entries"]
        counts[n] = queries
        catalog.delete()
        Category.objects.all().delete()
        Tag.objects.all().delete()

    # Les requêtes en double disent où est le N+1.
    dupes = Counter(normalize(q) for q in counts[15]).most_common(5)
    report = "\n".join(f"{c}x {sql[:300]}" for sql, c in dupes)
    assert len(counts[3]) == len(counts[15]), f"{len(counts[3])} != {len(counts[15])}\n{report}"
    # En-tête, menus et pied de page compris (40 ou 41 avec un filtre d'étiquettes).
    assert len(counts[15]) <= MAX_QUERIES, report


@pytest.mark.parametrize(
    "hero_type",
    ["old_hero", "hero_text_image", "hero_text_wide_image", "hero_text_background_image"],
)
def test_query_count_does_not_grow_with_entries_whatever_the_header(client, hero_type):
    counts = {}
    for n in (3, 15):
        catalog = build_catalog(n, hero_type=hero_type)
        response, queries = count_queries(client, catalog.url)
        # La carte montre bien l'image de l'en-tête.
        assert response.content.decode().count('class="fr-card__img"') == n
        counts[n] = queries
        catalog.delete()
        Category.objects.all().delete()
        Tag.objects.all().delete()

    dupes = Counter(normalize(q) for q in counts[15]).most_common(5)
    report = "\n".join(f"{c}x {sql[:300]}" for sql, c in dupes)
    assert len(counts[3]) == len(counts[15]), f"{len(counts[3])} != {len(counts[15])}\n{report}"
    assert len(counts[15]) <= MAX_QUERIES, report
