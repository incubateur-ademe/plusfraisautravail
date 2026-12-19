"""Pages catalogue : le rendu gardé pour les visiteurs anonymes (cache ``catalog``,
cms/pages/catalog.py), une fois par combinaison de filtres et par version du site."""

from datetime import timedelta

import pytest
from django.conf import settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from sites_conformes.core.models import CatalogIndexPage, Category
from wagtail.models import Site

from cms import site_version as site_version_module
from cms.pages import catalog as catalog_module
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
        title="Solutions", slug="solutions", filter_selection=CatalogIndexPage.MULTIPLE_FILTERS
    )
    root.add_child(instance=page)
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=page.locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=page.locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=page.locale
    )
    for i, category in enumerate([btp, agri]):
        entry = page.add_child(instance=ContentPage(title=f"Fiche {i}", slug=f"fiche-{i}"))
        entry.categories.add(category)
        entry.save_revision().publish()
    return page


# Avant la vue : version du site (2), site, page et restrictions d'accès de Wagtail ; puis la
# lecture du cache. Rendre la page en demande bien plus.
CACHED_MAX = 8


def get(client, url, data=None):
    with CaptureQueriesContext(connection) as queries:
        response = client.get(url, data)
    assert response.status_code == 200
    return response.content.decode(), len(queries)


def test_second_visit_is_served_from_the_cache(client, catalog):
    first, rendered = get(client, catalog.url, {"category": "btp"})
    again, cached = get(client, catalog.url, {"category": "btp"})

    assert again == first
    assert cached <= CACHED_MAX < rendered


def test_each_combination_and_the_fragment_have_their_own_render(client, catalog):
    btp, _ = get(client, catalog.url, {"category": "btp"})
    agri, _ = get(client, catalog.url, {"category": "agriculture"})
    fragment, _ = get(client, catalog.url, {"category": "btp", "fragment": "1"})

    assert "Fiche 0" in btp and "Fiche 1" not in btp
    assert "Fiche 1" in agri and "Fiche 0" not in agri
    assert "fr-header" in btp and "fr-header" not in fragment
    # Dans l'autre ordre : la page complète n'est pas prise pour la réponse partielle.
    assert "fr-header" in get(client, catalog.url, {"category": "btp"})[0]


def test_the_order_of_the_parameters_does_not_matter(client, catalog):
    get(client, catalog.url + "?category=btp&category=agriculture")
    _, cached = get(client, catalog.url + "?category=agriculture&category=btp")
    assert cached <= CACHED_MAX


def test_a_change_in_the_admin_is_shown_at_once(client, catalog):
    get(client, catalog.url)
    entry = ContentPage.objects.get(slug="fiche-0")
    entry.title = "Fiche renommée"
    entry.save_revision().publish()  # journalisé : la version du site change

    html, _ = get(client, catalog.url)
    assert "Fiche renommée" in html


def test_not_kept_with_a_session(client, catalog):
    client.cookies[settings.SESSION_COOKIE_NAME] = "une-session"
    get(client, catalog.url)
    _, again = get(client, catalog.url)
    assert again > CACHED_MAX


def test_a_broken_cache_only_means_a_render(client, catalog, monkeypatch):
    class Broken:
        def get(self, key):
            raise RuntimeError("cache indisponible")

        set = get

    monkeypatch.setattr(catalog_module, "caches", {catalog_module.CACHE_ALIAS: Broken()})
    html, _ = get(client, catalog.url)
    assert "Fiche 0" in html


def test_a_new_day_keeps_the_renders(client, catalog, monkeypatch):
    """La version du site change chaque jour (ETag), pas celle du contenu : rien dans une page
    catalogue ne dépend du jour."""
    get(client, catalog.url)
    tomorrow = timezone.localdate() + timedelta(days=1)
    monkeypatch.setattr(site_version_module.timezone, "localdate", lambda: tomorrow)

    _, cached = get(client, catalog.url)
    assert cached <= CACHED_MAX
