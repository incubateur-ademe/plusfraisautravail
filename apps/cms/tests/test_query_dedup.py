"""Requêtes identiques d'une même page faites une seule fois (cms/query_dedup.py, fil d'Ariane,
logos des partenaires du pied de page), sans rien changer à ce qui s'affiche."""

import re

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from wagtail.images import get_image_model
from wagtail.images.tests.utils import get_test_image_file
from wagtail.models import Locale, PageViewRestriction, Site

from cms.pages.models import ContentPage
from sites_conformes_footer_partners.models import FooterPartnersSettings, PartnerLogo

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def plain_storages(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def page():
    """Une page sous une rubrique : un fil d'Ariane Accueil > Rubrique > Page."""
    root = Site.objects.get(is_default_site=True).root_page
    section = root.add_child(instance=ContentPage(title="Rubrique", slug="rubrique"))
    section.save_revision().publish()
    page = section.add_child(instance=ContentPage(title="Chaleur", slug="chaleur"))
    page.save_revision().publish()
    return page


def queries_of(client, url):
    client.get(url)  # caches de Wagtail chauds
    with CaptureQueriesContext(connection) as ctx:
        response = client.get(url)
    return response, [q["sql"] for q in ctx.captured_queries]


def count(queries, pattern):
    return sum(1 for sql in queries if re.search(pattern, sql))


def test_locale_is_looked_up_once_per_request(client, page):
    response, queries = queries_of(client, page.url)
    assert response.status_code == 200
    assert count(queries, r'WHERE "wagtailcore_locale"\."language_code" =') <= 1


def test_locale_outside_a_request_is_looked_up_as_before():
    assert Locale.get_active() == Locale.objects.get(language_code="fr")


def test_view_restrictions_are_read_once_and_still_enforced(client, page):
    _, queries = queries_of(client, page.url)
    assert count(queries, r'FROM "wagtailcore_pageviewrestriction"') == 1

    PageViewRestriction.objects.create(
        page=page, restriction_type=PageViewRestriction.PASSWORD, password="secret"
    )
    response = client.get(page.url)
    assert "Chaleur</p>" not in response.content.decode()  # le formulaire du mot de passe
    assert response.templates[0].name == "wagtailcore/password_required.html"


def test_breadcrumb_without_a_query_per_ancestor(client, page):
    response, queries = queries_of(client, page.url)
    html = response.content.decode()
    breadcrumb = html[html.index('class="fr-breadcrumb__list"') :]
    breadcrumb = breadcrumb[: breadcrumb.index("</ol>")]
    assert re.findall(r'class="fr-breadcrumb__link"[^>]*>([^<]+)<', breadcrumb) == [
        "Accueil",
        "Rubrique",
        "Chaleur",
    ]
    assert count(queries, r'SELECT .* AS "a" FROM "wagtailcore_site"') == 0


def test_partner_logos_in_one_query(client, page):
    site = Site.objects.get(is_default_site=True)
    partners = FooterPartnersSettings.for_site(site)
    partners.title = "Ils nous soutiennent"
    partners.save()
    for i in range(3):
        image = get_image_model().objects.create(title=f"Logo {i}", file=get_test_image_file())
        PartnerLogo.objects.create(settings=partners, logo=image, alt=f"Partenaire {i}")

    response, queries = queries_of(client, page.url)
    html = response.content.decode()
    assert [f'alt="Partenaire {i}"' in html for i in range(3)] == [True] * 3
    assert count(queries, r'FROM "sites_conformes_footer_partners_partnerlogo"') == 1
