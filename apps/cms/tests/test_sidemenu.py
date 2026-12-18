"""The optional in-page side menu of ContentPage: one entry per H2 of the body, in order,
each pointing at an anchor that exists once on the page."""

import re
from collections import Counter
from unittest import mock

import pytest
from bs4 import BeautifulSoup
from wagtail import rich_text
from wagtail.models import Site

from cms.pages.models import ContentPage
from cms.pages.templatetags.page_sidemenu import anchor_h2s

pytestmark = pytest.mark.django_db

BODY = [
    (
        "paragraph",
        "<h2>Qu'est-ce que le rafraîchissement adiabatique ?</h2><p>Texte.</p>"
        "<h3>Sous-titre</h3><h2>Avantages</h2>",
    ),
    (
        "accordions",
        [
            ("title", "Questions fréquentes"),
            ("accordion", {"title": "Q", "content": "<p>R</p>"}),
        ],
    ),
    ("html", '<h2 id="mon-ancre">Titre avec ancre</h2><p id="avantages">Déjà pris</p>'),
    ("paragraph", "<h2>Avantages</h2><h2><b>Limites</b> &amp; risques</h2>"),
]

TITLES = [
    "Qu'est-ce que le rafraîchissement adiabatique ?",
    "Avantages",
    "Questions fréquentes",
    "Titre avec ancre",
    "Avantages",
    "Limites & risques",
]


@pytest.fixture(autouse=True)
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def make_page(show_sidemenu, body=BODY):
    root = Site.objects.get(is_default_site=True).root_page
    page = ContentPage(title="Solution", slug="solution", show_sidemenu=show_sidemenu)
    page.body = body
    root.add_child(instance=page)
    page.save_revision().publish()
    return page


def get_soup(client, page):
    return BeautifulSoup(client.get(page.url).content.decode(), "html.parser")


def test_default_is_off():
    assert ContentPage(title="x").show_sidemenu is False


def test_off_no_menu(client):
    soup = get_soup(client, make_page(False))
    assert soup.select(".fr-sidemenu") == []
    # The body renders as before: no id added to the H2s.
    ids = [h2.get("id") for h2 in soup.select("main h2")]
    assert ids == [None, None, None, "mon-ancre", None, None]


def test_on_lists_h2s_in_order_with_unique_anchors(client):
    soup = get_soup(client, make_page(True))
    links = soup.select("nav.fr-sidemenu a.fr-sidemenu__link")
    assert [a.get_text() for a in links] == TITLES

    ids = [a["href"].removeprefix("#") for a in links]
    assert ids == [
        "quest-ce-que-le-rafraichissement-adiabatique",
        "avantages-2",  # "avantages" is already a <p> id in the body
        "questions-frequentes",
        "mon-ancre",  # kept
        "avantages-3",
        "limites-risques",
    ]
    all_ids = Counter(el["id"] for el in soup.find_all(id=True))
    for anchor in ids:
        assert all_ids[anchor] == 1, anchor
        assert soup.find(id=anchor).name == "h2"
    assert [h2.get_text() for h2 in soup.select("main .fr-col-md-8 h2")] == TITLES


def test_on_without_h2_renders_body_without_menu(client):
    soup = get_soup(client, make_page(True, body=[("paragraph", "<h3>Seul</h3>")]))
    assert soup.select(".fr-sidemenu") == []
    assert soup.select_one("main h3").get_text() == "Seul"


def test_anchor_h2s_only_touches_h2_start_tags():
    html = (
        '<div class="a">\n<h2 class="fr-h3">Un</h2>\n<script>var s = "<h2>x</h2>";</script>'
        "\n  <H2>Deux</H2><h2></h2>"
    )
    out, items = anchor_h2s(html)
    assert items == [{"id": "un", "text": "Un"}, {"id": "deux", "text": "Deux"}]
    assert out == (
        '<div class="a">\n<h2 id="un" class="fr-h3">Un</h2>\n<script>var s = "<h2>x</h2>";</script>'
        '\n  <H2 id="deux">Deux</H2><h2></h2>'
    )
    assert re.sub(r' id="[^"]+"', "", out) == html


def test_anchor_h2s_avoids_page_level_ids():
    _, items = anchor_h2s("<h2>Content</h2><h2>Footer</h2>")
    assert [i["id"] for i in items] == ["content-2", "footer-2"]


def test_anchor_h2s_unclosed_h2_ends_like_in_browsers():
    # An H2 left open ends with the element around it, or at the next heading.
    out, items = anchor_h2s(
        "<div><h2>Ouvert</div><p>bla</p><h2>Deux<h3>Trois</h3><h2><b>Quatre</h2>"
    )
    assert items == [
        {"id": "ouvert", "text": "Ouvert"},
        {"id": "deux", "text": "Deux"},
        {"id": "quatre", "text": "Quatre"},
    ]
    assert out.count(" id=") == 3


def test_anchor_h2s_replaces_empty_ids():
    out, items = anchor_h2s('<h2 id="" class="x">Vide</h2><h2 class=y id>Sans valeur</h2>')
    assert [i["id"] for i in items] == ["vide", "sans-valeur"]
    assert out == '<h2 id="vide" class="x">Vide</h2><h2 id="sans-valeur" class=y>Sans valeur</h2>'


def test_anchor_h2s_many_h2s():
    html = "\n".join(f"<h2>Titre {n}</h2><p>texte</p>" for n in range(500))
    out, items = anchor_h2s(html)
    assert [i["id"] for i in items] == [f"titre-{n}" for n in range(500)]
    assert re.sub(r' id="[^"]+"', "", out) == html


@pytest.mark.parametrize("body", [[("paragraph", "<p>Seul</p>")], BODY])
def test_on_renders_body_once(client, body):
    # The body's rich text is expanded as many times with the menu as without.
    counts = []
    for show in (False, True):
        page = make_page(show, body=body)
        with mock.patch.object(
            rich_text, "expand_db_html", wraps=rich_text.expand_db_html
        ) as expand:
            assert client.get(page.url).status_code == 200
        counts.append(expand.call_count)
        page.delete()
    assert counts[0] == counts[1] > 0
