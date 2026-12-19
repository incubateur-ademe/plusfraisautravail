"""Filtres des pages catalogue : une ligne de listes déroulantes au-dessus des résultats, trois
cartes par ligne, les filtres actifs retirables, et le format des URL inchangé
(?category=a&category=b&tag=c#posts-list). La mise à jour sur place (cms/catalog_filters.js) est
couverte par e2e/tests/catalog-filters.spec.ts ; ici, ce que la page sert avec et sans JS."""

import re

import pytest
from sites_conformes.core.models import CatalogIndexPage, Category, Tag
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
def catalog():
    root = Site.objects.get(is_default_site=True).root_page
    page = CatalogIndexPage(
        title="S'inspirer d'employeurs",
        slug="inspirations",
        filter_selection=CatalogIndexPage.MULTIPLE_FILTERS,
    )
    root.add_child(instance=page)
    locale = page.locale
    sectors = Category.objects.create(name="Secteurs", slug="secteurs", locale=locale)
    btp = Category.objects.create(name="BTP", slug="btp", parent=sectors, locale=locale)
    agri = Category.objects.create(
        name="Agriculture", slug="agriculture", parent=sectors, locale=locale
    )
    gros_oeuvre = Category.objects.create(
        name="Gros œuvre", slug="gros-oeuvre", parent=btp, locale=locale
    )
    tag = Tag.objects.create(name="Chaleur", slug="chaleur")
    entries = [("Chantier", btp), ("Charpente", gros_oeuvre), ("Serre", agri), ("Vigne", agri)]
    for title, category in entries:
        entry = page.add_child(instance=ContentPage(title=title, slug=title.lower()))
        entry.categories.add(category)
        if title == "Vigne":
            entry.tags.add(tag)
        entry.save_revision().publish()
    return page


def pk(slug):
    """Les id des filtres sont faits de clés primaires : catalog-filter-category-<pk du groupe>,
    puis -c<pk> pour chaque catégorie."""
    return Category.objects.get(slug=slug).pk


def entry_titles(response):
    return sorted(entry.title for entry in response.context["entries"])


def test_filters_are_dropdowns_above_the_results(client, catalog):
    html = client.get(catalog.url).content.decode()

    assert "fr-sidemenu" not in html
    form = html.index('class="pfat-catalog-filters')
    assert form < html.index('id="posts-list"')
    # Une liste par groupe de catégories, une pour les étiquettes, en cases à cocher.
    group = f"catalog-filter-category-{pk('secteurs')}"
    assert f'aria-controls="{group}"' in html
    assert 'aria-controls="catalog-filter-tag-0"' in html
    btp = rf'type="checkbox"\s+id="{group}-c{pk("btp")}"\s+'
    btp += r'name="category"\s+value="btp"'
    assert re.search(btp, html)
    assert re.search(r'name="tag"\s+value="chaleur"', html)
    # Le formulaire s'envoie sans JS, vers l'ancre des résultats.
    assert f'action="{catalog.url}#posts-list"' in html
    assert "cms/catalog_filters.js" in html
    # Rien de choisi : « Tous », comme le premier choix d'une liste à choix unique.
    assert re.search(r'aria-controls="catalog-filter-tag-0"[^>]*>\s*Tous\s*</button>', html)
    # Un titre visible au-dessus des listes (maquette).
    assert (
        '<h2 class="fr-h6 fr-mb-2w" id="catalog-filters-title">Filtrer les résultats</h2>' in html
    )


def test_one_apply_button_without_js_and_a_live_region_with_js(client, catalog):
    html = client.get(catalog.url).content.decode()
    # Sans JS, un seul bouton sous la ligne ; le script le masque.
    assert html.count('type="submit"') == 1
    assert re.search(
        r'class="pfat-catalog-filters__submit[^"]*">\s*'
        r'<button type="submit" class="fr-btn">Appliquer les filtres</button>',
        html,
    )
    assert "Filtrer</button>" not in html
    assert "chaque sélection" not in html
    # Le nombre de résultats, visible, et annoncé après chaque mise à jour (RGAA 7.5).
    assert re.search(r'id="catalog-results-count" tabindex="-1">\s*4 résultats', html)
    assert (
        '<p class="fr-sr-only" id="catalog-results-status" role="status" aria-live="polite">'
        in html
    )
    # Le message d'état reste en place, hors des blocs que le script remplace.
    status = html.index('id="catalog-results-status"')
    assert html.index("</form>") < status < html.index('data-catalog-region="results"')
    assert html.index('data-catalog-region="active"') < status


def test_three_cards_per_row_on_large_screens(client, catalog):
    html = client.get(catalog.url).content.decode()
    assert html.count('class="fr-col-12 fr-col-md-6 fr-col-lg-4"') == 4
    assert "4 résultats" in html


def test_selected_categories_filter_the_entries(client, catalog):
    response = client.get(catalog.url + "?category=secteurs&category=agriculture")
    assert entry_titles(response) == ["Serre", "Vigne"]
    html = response.content.decode()
    assert re.search(r'value="agriculture"\s+data-path="[^"]+"\s+checked', html)
    assert "1 sélectionné" in html
    assert "Réinitialiser les filtres" in html


def test_several_categories_and_a_tag_keep_the_url_format(client, catalog):
    response = client.get(catalog.url + "?category=secteurs&category=btp&category=agriculture")
    assert entry_titles(response) == ["Chantier", "Charpente", "Serre", "Vigne"]

    response = client.get(catalog.url + "?category=secteurs&category=agriculture&tag=chaleur")
    assert entry_titles(response) == ["Vigne"]
    assert re.search(r'value="chaleur"\s+checked', response.content.decode())


def active_tags(html):
    """(requête envoyée par l'étiquette, libellé accessible) des filtres actifs."""
    tags = []
    for form in re.findall(
        r'<form method="get"[^>]*pfat-catalog-active__form">(.*?)</form>', html, re.S
    ):
        fields = re.findall(r'<input type="hidden" name="([^"]*)" value="([^"]*)">', form)
        button = re.search(
            r'<button type="submit" class="fr-tag fr-tag--dismiss" aria-label="([^"]*)">', form
        )
        tags.append(("&".join(f"{k}={v}" for k, v in fields), button.group(1)))
    return tags


def test_active_filters_are_dismissible_tags_with_their_removal_url(client, catalog):
    url = catalog.url
    html = client.get(
        url + "?category=secteurs&category=btp&category=gros-oeuvre&tag=chaleur"
    ).content.decode()
    # Des <button> du DSFR, chacun dans un formulaire vers les résultats, qui marche sans JS.
    assert (
        f'<form method="get" action="{url}#posts-list" class="pfat-catalog-active__form">' in html
    )
    # Le groupe « Secteurs », coché seulement par ses catégories, n'a pas d'étiquette.
    assert active_tags(html) == [
        # Retirer une catégorie retire aussi ses sous-catégories.
        ("tag=chaleur", "Retirer BTP"),
        ("category=btp&tag=chaleur", "Retirer Gros œuvre"),
        ("category=btp&category=gros-oeuvre", "Retirer Chaleur"),
    ]
    reset = re.search(r'pfat-catalog-filters__reset">\s*<a class="[^"]*" href="([^"]*)">', html)
    assert reset.group(1) == f"{url}#posts-list"
    assert "Réinitialiser les filtres</a>" in html


def test_a_group_linked_on_its_own_gets_a_tag(client, catalog):
    html = client.get(catalog.url + "?category=secteurs").content.decode()
    assert active_tags(html) == [("", "Retirer Secteurs")]


def test_no_active_filter_no_tags_but_the_reset_link_stays(client, catalog):
    html = client.get(catalog.url).content.decode()
    assert active_tags(html) == []
    # Au bout de la ligne des listes, dans le formulaire, comme sur la maquette.
    form = html[html.index('class="pfat-catalog-filters') : html.index("</form>")]
    assert f'href="{catalog.url}#posts-list">Réinitialiser les filtres</a>' in form
    assert form.index("Réinitialiser les filtres") > form.rindex("pfat-filter__toggle")


def test_links_in_the_filters_are_plain_links(client, catalog):
    """Ni aria-pressed ni type="button" sur un lien : ce sont des liens, lus comme tels."""
    html = client.get(catalog.url + "?category=btp&tag=chaleur").content.decode()
    filters = html[html.index('class="pfat-catalog-filters') : html.index('id="posts-list"')]
    for link in re.findall(r"<a\s[^>]*>", filters):
        assert "aria-pressed" not in link
        assert 'type="button"' not in link


def test_no_result_offers_to_reset_the_filters(client, catalog):
    response = client.get(catalog.url + "?category=btp&tag=chaleur")
    assert entry_titles(response) == []
    html = response.content.decode()
    assert "0 résultat" in html
    assert re.search(
        rf'<div class="fr-alert fr-alert--info">\s*<h3 class="fr-alert__title">Aucun résultat</h3>'
        rf'.*?href="{catalog.url}#posts-list">réinitialisez les filtres</a>',
        html,
        re.S,
    )


def test_changing_a_filter_goes_back_to_the_first_page(client, catalog):
    """Le formulaire n'a pas de champ page : l'envoyer (avec ou sans JS) ramène à la page 1."""
    html = client.get(catalog.url + "?category=btp&page=2").content.decode()
    form = html[html.index('class="pfat-catalog-filters') : html.index("</form>")]
    assert 'name="page"' not in form
    for query, _label in active_tags(html):
        assert "page" not in query


def single(catalog):
    catalog.filter_selection = CatalogIndexPage.SINGLE_FILTER
    catalog.save()
    return catalog


def test_single_selection_uses_radio_buttons(client, catalog):
    single(catalog)
    response = client.get(catalog.url + "?category=btp")
    assert entry_titles(response) == ["Chantier", "Charpente"]
    html = response.content.decode()
    btp = rf'type="radio"\s+id="catalog-filter-category-all-c{pk("btp")}"\s+'
    btp += r'name="category"\s+value="btp"'
    btp += r"\s+checked"
    assert re.search(btp, html)
    # Un seul groupe : la liste porte son nom, sans sous-titre.
    assert '<p class="fr-label" id="catalog-filter-category-all-label">Secteurs</p>' in html
    assert "pfat-filter__group" not in html
    # Toute l'arborescence dans une seule liste, les sous-catégories en retrait.
    assert re.search(
        r'pfat-filter__depth-1">\s*<div class="fr-radio-group fr-radio-group--sm">\s*'
        rf'<input type="radio"\s+id="catalog-filter-category-all-c{pk("gros-oeuvre")}"',
        html,
    )
    # « Tous » en tête de chaque liste, coché quand rien n'est choisi.
    assert re.search(
        r'id="catalog-filter-category-all-tous"\s+name="category"\s+value=""\s*>', html
    )
    assert re.search(r'id="catalog-filter-tag-0-tous"\s+name="tag"\s+value=""\s+checked', html)
    assert "1 sélectionné" in html


def test_single_selection_all_is_checked_without_filter(client, catalog):
    single(catalog)
    html = client.get(catalog.url).content.decode()
    assert re.search(
        r'id="catalog-filter-category-all-tous"\s+name="category"\s+value=""\s+checked', html
    )
    assert not re.search(r'name="category"\s+value="[^"]+"[^>]*\s+checked', html)


def test_single_selection_with_several_groups_is_one_radio_group(client, catalog):
    """Plusieurs groupes : une seule liste « Catégorie », un seul « Tous », les groupes en
    sous-titres décrivant leurs boutons (un fieldset par groupe couperait le groupe radio)."""
    single(catalog)
    size = Category.objects.create(name="Taille", slug="taille", locale=catalog.locale)
    tpe = Category.objects.create(name="TPE", slug="tpe", parent=size, locale=catalog.locale)
    entry = catalog.add_child(instance=ContentPage(title="Atelier", slug="atelier"))
    entry.categories.add(tpe)
    entry.save_revision().publish()

    html = client.get(catalog.url + "?category=tpe").content.decode()
    category_form = html[html.index('id="catalog-filter-category-all"') :]
    category_form = category_form[: category_form.index("</fieldset>")]
    assert html.count('aria-controls="catalog-filter-category-') == 1
    assert '<p class="fr-label" id="catalog-filter-category-all-label">Catégorie</p>' in html
    assert category_form.count("<fieldset") == 1
    assert category_form.count('value=""') == 1
    groups = re.findall(r'class="[^"]*pfat-filter__group" id="([^"]+)">([^<]+)</p>', category_form)
    assert groups == [
        (f"catalog-filter-group-{pk('secteurs')}", "Secteurs"),
        (f"catalog-filter-group-{size.pk}", "Taille"),
    ]
    assert re.search(
        rf'id="catalog-filter-category-all-c{tpe.pk}"\s+name="category"\s+value="tpe"\s+'
        rf'aria-describedby="catalog-filter-group-{size.pk}"\s+checked',
        category_form,
    )
    # « Tous » n'est coché que sans choix : un seul bouton coché dans le groupe.
    assert len(re.findall(r'name="category"[^>]*\schecked', category_form)) == 1


def test_single_selection_tags_only_the_chosen_category(client, catalog):
    """En sélection unique, l'étiquette du choix seulement, pas celles de ses parents."""
    single(catalog)
    html = client.get(catalog.url + "?category=gros-oeuvre&tag=chaleur").content.decode()
    assert active_tags(html) == [
        ("tag=chaleur", "Retirer Gros œuvre"),
        ("category=gros-oeuvre", "Retirer Chaleur"),
    ]


def test_subcategories_get_their_own_dropdown_at_the_end(client, catalog):
    """Cocher BTP ajoute « Sous-catégories de BTP » en fin de ligne ; les autres listes gardent
    leur place et leurs id."""
    before = client.get(catalog.url).content.decode()
    html = client.get(catalog.url + "?category=btp").content.decode()
    sub = f"catalog-filter-category-{pk('btp')}"
    toggles = re.findall(r'aria-controls="(catalog-filter-[^"]+)"', html)
    assert toggles == re.findall(r'aria-controls="(catalog-filter-[^"]+)"', before) + [sub]
    assert f'<p class="fr-label" id="{sub}-label">Sous-catégories de BTP</p>' in html
    assert re.search(rf'id="{sub}-c{pk("gros-oeuvre")}"\s+name="category"', html)


def test_names_are_escaped(client, catalog):
    """Les noms saisis dans l'admin, puis réinjectés par le script, restent du texte."""
    name = '<b>x</b> "q"'
    escaped = "&lt;b&gt;x&lt;/b&gt; &quot;q&quot;"
    Category.objects.filter(slug="secteurs").update(name="Secteurs " + name)
    Category.objects.filter(slug="btp").update(name="BTP " + name)
    Tag.objects.filter(slug="chaleur").update(name="Chaleur " + name)
    html = client.get(catalog.url + "?category=btp&tag=chaleur").content.decode()
    assert "<b>x</b>" not in html
    sectors, btp = pk("secteurs"), pk("btp")
    assert f'id="catalog-filter-category-{sectors}-label">Secteurs {escaped}</p>' in html
    assert f'id="catalog-filter-category-{btp}-label">Sous-catégories de BTP {escaped}</p>' in html
    assert f'aria-label="Retirer BTP {escaped}">BTP {escaped}</button>' in html
    assert f'aria-label="Retirer Chaleur {escaped}">Chaleur {escaped}</button>' in html
    assert f">BTP {escaped}</label>" in html


def test_names_are_escaped_in_single_selection(client, catalog):
    """Pareil en sélection unique : libellés des boutons radio et sous-titres des groupes."""
    single(catalog)
    name = '<b>x</b> "q"'
    escaped = "&lt;b&gt;x&lt;/b&gt; &quot;q&quot;"
    Category.objects.filter(slug="secteurs").update(name="Secteurs " + name)
    Category.objects.filter(slug="btp").update(name="BTP " + name)
    size = Category.objects.create(name="Taille " + name, slug="taille", locale=catalog.locale)
    tpe = Category.objects.create(name="TPE", slug="tpe", parent=size, locale=catalog.locale)
    entry = catalog.add_child(instance=ContentPage(title="Atelier", slug="atelier"))
    entry.categories.add(tpe)
    entry.save_revision().publish()
    html = client.get(catalog.url + "?category=btp").content.decode()
    assert "<b>x</b>" not in html
    assert f'id="catalog-filter-group-{pk("secteurs")}">Secteurs {escaped}</p>' in html
    assert f'id="catalog-filter-group-{size.pk}">Taille {escaped}</p>' in html
    assert f'for="catalog-filter-category-all-c{pk("btp")}">BTP {escaped}</label>' in html
    assert f'aria-label="Retirer BTP {escaped}">BTP {escaped}</button>' in html


def test_ids_do_not_depend_on_slugs(client, catalog):
    """Des slugs qui ressemblent aux suffixes des id (tous, label, toggle) ou qui en recomposent
    un autre (groupe « taille » + « pme » contre groupe « taille-pme ») ne créent pas de doublon."""
    locale = catalog.locale
    size = Category.objects.create(name="Taille", slug="taille", locale=locale)
    size_pme = Category.objects.create(name="Taille PME", slug="taille-pme", locale=locale)
    children = [
        Category.objects.create(name=name, slug=slug, parent=parent, locale=locale)
        for name, slug, parent in [
            ("PME", "pme", size),
            ("Tous", "tous", size),
            ("Libellé", "label", size),
            ("Bouton", "toggle", size),
            ("Une", "une", size_pme),
        ]
    ]
    for i, category in enumerate(children):
        entry = catalog.add_child(instance=ContentPage(title=f"E{i}", slug=f"e{i}"))
        entry.categories.add(category)
        entry.save_revision().publish()
    for mode in (CatalogIndexPage.MULTIPLE_FILTERS, CatalogIndexPage.SINGLE_FILTER):
        catalog.filter_selection = mode
        catalog.save()
        html = client.get(catalog.url + "?category=taille&category=pme").content.decode()
        ids = re.findall(r'\sid="([^"]+)"', html)
        duplicates = sorted({i for i in ids if ids.count(i) > 1})
        assert duplicates == [], mode
        # Chaque case a son libellé, et chaque bouton de liste sa liste.
        for input_id in re.findall(r'<input type="(?:checkbox|radio)"\s+id="([^"]+)"', html):
            assert html.count(f'for="{input_id}"') == 1
        for panel in re.findall(r'aria-controls="([^"]+)"', html):
            assert html.count(f'id="{panel}"') == 1


def test_empty_filter_values_are_dropped_by_a_redirect(client, catalog):
    """« Tous » sans JS envoie ?tag= : sites-conformes répondrait 404 en sélection unique."""
    single(catalog)
    response = client.get(catalog.url + "?category=&tag=")
    assert response.status_code == 302
    assert response["Location"] == catalog.url
    response = client.get(catalog.url + "?category=btp&tag=")
    assert response["Location"] == f"{catalog.url}?category=btp"
