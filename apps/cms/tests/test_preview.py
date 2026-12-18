import io
import urllib.request
from urllib.error import HTTPError

import pytest
from django.core.files.base import ContentFile
from django.http import HttpResponse

from cms import preview
from cms.preview import PreviewStorage
from cms.settings.preview import noindex

PRODUCTION = "https://production.test/media/"


def test_a_preview_asks_not_to_be_indexed(rf):
    response = noindex(lambda request: HttpResponse())(rf.get("/"))

    assert response["X-Robots-Tag"] == "noindex"


@pytest.fixture
def production(monkeypatch):
    """Files of production, keyed by URL: urlopen answers 404 for any other."""
    files = {}

    def urlopen(request, timeout):
        url = request if isinstance(request, str) else request.full_url
        if url not in files:
            raise HTTPError(url, 404, "Not Found", {}, None)
        return io.BytesIO(files[url])

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return files


@pytest.mark.django_db
def test_production_media_are_read_from_production(production):
    production[PRODUCTION + "original_images/a%20b.jpg"] = b"original"
    storage = PreviewStorage(PRODUCTION)

    assert storage.url("original_images/a b.jpg") == PRODUCTION + "original_images/a%20b.jpg"
    assert storage.exists("original_images/a b.jpg")
    assert storage.size("original_images/a b.jpg") == len(b"original")
    with storage.open("original_images/a b.jpg") as file:
        assert file.read() == b"original"


@pytest.mark.django_db
def test_an_upload_stays_in_the_preview_and_covers_no_production_file(production):
    production[PRODUCTION + "original_images/a.jpg"] = b"production"
    storage = PreviewStorage(PRODUCTION)

    name = storage.save("original_images/a.jpg", ContentFile(b"upload"))

    assert name != "original_images/a.jpg"
    assert storage.url(name).startswith("/storage/serve/")
    assert storage.open(name).read() == b"upload"
    assert not storage.exists("original_images/missing.jpg")


@pytest.mark.django_db
def test_during_a_request_the_names_of_the_preview_are_read_once(production):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    storage = PreviewStorage(PRODUCTION)
    held = storage.save("original_images/held.jpg", ContentFile(b"upload"))
    preview._start()  # request_started (request_finished would close the test's connection)
    try:
        with CaptureQueriesContext(connection) as queries:
            urls = [storage.url(held)] + [storage.url(f"images/{i}.jpg") for i in range(5)]
        assert len(queries) == 1
        assert urls[0].startswith("/storage/serve/")
        assert urls[1:] == [PRODUCTION + f"images/{i}.jpg" for i in range(5)]

        # Saved or deleted during the request: seen by the next URL.
        saved = storage.save("original_images/new.jpg", ContentFile(b"new"))
        assert storage.url(saved).startswith("/storage/serve/")
        storage.delete(held)
        assert storage.url(held) == PRODUCTION + held
    finally:
        preview._finish()
    with CaptureQueriesContext(connection) as queries:
        storage.url(held)
    assert len(queries) == 1  # outside a request: asked each time
