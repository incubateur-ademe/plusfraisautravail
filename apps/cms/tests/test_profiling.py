"""Profil d'une requête pour un superutilisateur (cms/profiling.py)."""

import pytest
from django.contrib.auth import get_user_model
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
def page():
    root = Site.objects.get(is_default_site=True).root_page
    page = root.add_child(instance=ContentPage(title="Chaleur", slug="chaleur"))
    page.save_revision().publish()
    return page


def user(client, **flags):
    account = get_user_model().objects.create_user("profil", password="x", **flags)
    client.force_login(account)
    return account


def test_superuser_gets_the_profile(client, page):
    user(client, is_staff=True, is_superuser=True)
    response = client.get(page.url, {"_profile": "cumulative"})
    assert response["Content-Type"].startswith("text/plain")
    assert "Ordered by: cumulative time" in response.content.decode()
    assert response["Cache-Control"] == "private, no-store"


def test_time_alone_reports_wall_cpu_and_gc_without_cprofile(client, page):
    user(client, is_staff=True, is_superuser=True)
    text = client.get(page.url, {"_profile": "time"}).content.decode()

    assert text.startswith("durée réelle ")
    assert "processeur : fil " in text
    assert "défauts de page " in text
    assert "gc : " in text
    assert "étalon " in text
    assert "mémoire (2 × 8 Mo) " in text
    assert "pile (500 appels profonds) " in text
    assert "function calls" not in text


@pytest.mark.parametrize("flags", [{}, {"is_staff": True}])
def test_others_get_the_page(client, page, flags):
    if flags is not None:
        user(client, **flags)
    response = client.get(page.url, {"_profile": "1"})
    assert response["Content-Type"].startswith("text/html")
    assert "Chaleur" in response.content.decode()


def test_anonymous_gets_the_page(client, page):
    response = client.get(page.url, {"_profile": "1"})
    assert response["Content-Type"].startswith("text/html")
