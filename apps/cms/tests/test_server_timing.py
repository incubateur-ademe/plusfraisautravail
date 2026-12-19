"""Server-Timing header (cms/server_timing.py)."""

import re

import pytest
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db

HEADER = re.compile(r'^app;dur=(\d+\.\d), db;dur=(\d+\.\d);desc="(\d+) queries"$')


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def test_page_tells_its_app_and_database_time(client):
    root = Site.objects.get(is_default_site=True).root_page
    page = ContentPage(title="Chaleur", slug="chaleur")
    root.add_child(instance=page)
    page.save_revision().publish()

    response = client.get(page.url)

    assert response.status_code == 200
    app, db, queries = HEADER.match(response["Server-Timing"]).groups()
    assert int(queries) > 0
    assert float(db) <= float(app)


def test_not_found_is_timed_too(client):
    response = client.get("/nulle-part/")
    assert response.status_code == 404
    assert HEADER.match(response["Server-Timing"])
