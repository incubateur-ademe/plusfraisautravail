"""Content for AI agents (sites-conformes-ia): Markdown pages, llms.txt, WebMCP script,
search ranked by the Albert API."""

import json

import pytest
import requests
from django.core.management import call_command
from django.urls import reverse_lazy
from sites_conformes_ia.models import LlmsTxtSettings
from wagtail.models import Site

from cms.pages.models import ContentPage

pytestmark = pytest.mark.django_db

# "/recherche/" once the translations of sites-conformes are compiled, "/search/" in CI.
SEARCH_URL = str(reverse_lazy("cms_search"))


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
    settings.SF_PUBLIC_CACHE_MAX_AGE = 60


@pytest.fixture
def page():
    root = Site.objects.get(is_default_site=True).root_page
    page = ContentPage(
        title="Végétaliser",
        slug="vegetaliser",
        search_description="Planter pour rafraîchir.",
        body=[("paragraph", "<p>Les arbres font de l'<b>ombre</b>.</p>")],
    )
    root.add_child(instance=page)
    page.save_revision().publish()
    return page


def test_md_address_serves_the_page_as_markdown(client, page):
    response = client.get("/vegetaliser.md")

    assert response.status_code == 200
    assert response["Content-Type"] == "text/markdown; charset=utf-8"
    markdown = response.content.decode()
    assert "# Végétaliser" in markdown
    assert "Les arbres font de l'**ombre**." in markdown
    assert "<" not in markdown  # the content only: no header, menu or footer markup
    assert response["Link"] == '<http://testserver/vegetaliser/>; rel="canonical"'
    assert response["Cache-Control"] == "public, max-age=60"


def test_home_page_has_a_markdown_version(client):
    assert client.get("/index.md")["Content-Type"].startswith("text/markdown")


def test_accept_header_chooses_markdown(client, page):
    markdown = client.get(page.url, headers={"Accept": "text/markdown, text/html;q=0.5"})
    html = client.get(page.url, headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"})
    default = client.get(page.url)

    assert markdown["Content-Type"].startswith("text/markdown")
    assert html["Content-Type"].startswith("text/html")
    assert default["Content-Type"].startswith("text/html")
    # One address, two representations: caches must not mix them.
    assert "Accept" in html["Vary"] and "Accept" in markdown["Vary"]
    assert markdown["ETag"] != html["ETag"]


def test_html_etag_does_not_revalidate_the_markdown_version(client, page):
    etag = client.get(page.url)["ETag"]

    response = client.get(page.url, headers={"Accept": "text/markdown", "If-None-Match": etag})

    assert response.status_code == 200


def test_search_results_as_markdown(client, page):
    response = client.get(SEARCH_URL.rstrip("/") + ".md", {"q": "Végétaliser"})

    assert response["Content-Type"].startswith("text/markdown")
    assert "[Végétaliser](http://testserver/vegetaliser/)" in response.content.decode()


def test_missing_page_stays_a_404(client):
    assert client.get("/nulle-part.md").status_code == 404


def test_llms_txt_lists_published_public_pages(client, page):
    root = Site.objects.get(is_default_site=True).root_page
    root.add_child(instance=ContentPage(title="Brouillon", slug="brouillon", live=False))

    response = client.get("/llms.txt")

    assert response.status_code == 200
    assert response["Content-Type"] == "text/plain; charset=utf-8"
    text = response.content.decode()
    assert text.startswith("# ")
    assert "- [Végétaliser](http://localhost/vegetaliser.md): Planter pour rafraîchir." in text
    assert "(http://localhost/index.md)" in text
    assert "Brouillon" not in text


def test_pages_load_the_webmcp_tools(client, page):
    html = client.get(page.url).content.decode()

    assert 'src="/static/sites_conformes_ia/webmcp.js"' in html
    assert f'data-search-url="{SEARCH_URL}"' in html
    assert 'data-llms-url="/llms.txt"' in html


def test_each_feature_has_its_switch(client, page, settings):
    settings.SF_IA_MARKDOWN = settings.SF_IA_LLMS_TXT = settings.SF_IA_WEBMCP = False

    assert client.get("/vegetaliser.md").status_code == 404
    html = client.get(page.url, headers={"Accept": "text/markdown"})
    assert html["Content-Type"].startswith("text/html")
    assert "Accept" not in html.get("Vary", "")
    assert client.get("/llms.txt").status_code == 404
    assert "webmcp.js" not in html.content.decode()


def test_llms_txt_links_to_html_pages_without_markdown(client, page, settings):
    settings.SF_IA_MARKDOWN = False

    assert "(http://localhost/vegetaliser/)" in client.get("/llms.txt").content.decode()


class FakeAlbert:
    """Stands for the Albert API: records the calls, answers what the test sets."""

    def __init__(self):
        self.calls = []
        self.documents = []
        self.results = []
        self.down = False

    def request(self, method, url, **kwargs):
        if self.down:
            raise requests.ConnectionError("Albert is down")
        path = url.removeprefix("https://albert.api.etalab.gouv.fr/v1")
        self.calls.append((method, path, kwargs))
        response = requests.Response()
        response.status_code = 200
        body = {
            ("GET", "/documents"): {"data": self.documents},
            ("POST", "/documents"): {"id": 7},
            ("POST", "/collections"): {"id": 42},
            ("POST", "/search"): {
                "data": [{"chunk": {"metadata": {"page_id": pk}}} for pk in self.results]
            },
        }.get((method, path))
        response._content = json.dumps(body).encode() if body else b""
        return response

    def sent(self, method, path):
        return [kwargs for m, p, kwargs in self.calls if (m, p) == (method, path)]


@pytest.fixture
def albert(monkeypatch, settings):
    settings.SF_IA_SEMANTIC_SEARCH = True
    settings.ALBERT_API_KEY = "secret"
    settings.ALBERT_COLLECTION_ID = 42
    fake = FakeAlbert()
    monkeypatch.setattr(requests, "request", fake.request)
    return fake


def test_publishing_sends_the_page_to_albert_as_markdown(albert, page):
    albert.calls.clear()
    albert.documents = [{"id": 3, "name": f"page-{page.pk}"}]

    page.save_revision().publish()

    # The previous version goes first: Albert has no document update.
    assert albert.sent("DELETE", "/documents/3")
    (upload,) = albert.sent("POST", "/documents")
    assert upload["headers"] == {"Authorization": "Bearer secret"}
    assert upload["data"]["collection_id"] == 42
    assert json.loads(upload["data"]["metadata"]) == {"page_id": page.pk}
    assert "Les arbres font de l'**ombre**." in upload["files"]["file"][1].decode()


def test_unpublishing_removes_the_page_from_albert(albert, page):
    albert.documents = [{"id": 3, "name": f"page-{page.pk}"}]

    page.unpublish()

    assert albert.sent("DELETE", "/documents/3")


def test_publishing_works_when_albert_is_down(albert, page):
    albert.down = True

    page.save_revision().publish()

    assert page.live


def test_search_follows_albert_ranking_and_shows_public_pages_only(client, albert, page):
    root = Site.objects.get(is_default_site=True).root_page
    other = root.add_child(instance=ContentPage(title="Brumiser", slug="brumiser"))
    draft = root.add_child(instance=ContentPage(title="Brouillon", slug="brouillon", live=False))
    albert.results = [other.pk, draft.pk, page.pk, other.pk]

    response = client.get(SEARCH_URL, {"q": "se rafraîchir"})

    assert [p.title for p in response.context["object_list"]] == ["Brumiser", "Végétaliser"]
    (search,) = albert.sent("POST", "/search")
    assert search["json"]["query"] == "se rafraîchir"
    assert search["json"]["method"] == "hybrid"


def test_search_falls_back_to_the_default_one_when_albert_is_down(client, albert, page):
    albert.down = True

    response = client.get(SEARCH_URL, {"q": "Végétaliser"})

    assert [p.title for p in response.context["object_list"]] == ["Végétaliser"]


def test_albert_index_creates_the_collection_and_sends_every_page(albert, page, settings):
    settings.ALBERT_COLLECTION_ID = 0
    albert.calls.clear()

    call_command("albert_index")

    assert albert.sent("POST", "/collections")
    # The home page and the fixture page.
    assert len(albert.sent("POST", "/documents")) == 2


def test_llms_txt_includes_the_text_written_in_the_admin(client, page):
    site = Site.objects.get(is_default_site=True)
    LlmsTxtSettings.objects.create(site=site, content="Commencez par **Végétaliser**.\r\n")

    text = client.get("/llms.txt").content.decode()

    assert "\n\nCommencez par **Végétaliser**.\n\n## Pages\n" in text
