"""Catalogues synthétiques pour e2e/tests/catalog-filters.spec.ts, lu par `manage.py shell`.

Ajoutés à la base e2e (dump de prod restauré, ou base vide migrée). Les slugs sont préfixés
« e2e- » et les noms « E2E » : Category.name et Tag.name sont uniques dans toute la base, et le dump
a déjà ses « BTP » ou « Organisation ». Tout est recréé à chaque exécution, dans une transaction :
si la création échoue, les catalogues de l'exécution précédente restent en place.
Deux catalogues : sélection multiple (cases à cocher) et unique
(boutons radio), avec deux groupes de catégories, des sous-catégories et une étiquette dont le
nom contient du HTML. Les catalogues ont un contenu, et « E2E Industrie » sa propre description,
affichée à sa place quand elle est seule choisie.
"""

from django.db import transaction
from sites_conformes.core.models import CatalogIndexPage, Category, Tag
from wagtail.models import Site

from cms.pages.models import ContentPage

PREFIX = "E2E "
root = Site.objects.get(is_default_site=True).root_page
locale = root.locale


def catalogue(slug, title, mode):
    page = CatalogIndexPage(
        title=title,
        slug=slug,
        filter_selection=mode,
        multiple_filter_operator=CatalogIndexPage.AND_OPERATOR,
        posts_per_page=8,
        body=[("paragraph", "<p>Contenu du catalogue e2e.</p>")],
    )
    root.add_child(instance=page)
    page.save_revision().publish()
    return page


def category(name, slug, parent=None, description=""):
    return Category.objects.create(
        name=PREFIX + name,
        slug=f"e2e-{slug}",
        parent=parent,
        locale=locale,
        description=description,
    )


def tag(name, slug):
    return Tag.objects.create(name=PREFIX + name, slug=f"e2e-{slug}")


def seed():
    for page in CatalogIndexPage.objects.filter(slug__startswith="e2e-catalogue-"):
        page.delete()
    Category.objects.filter(slug__startswith="e2e-").delete()
    Tag.objects.filter(slug__startswith="e2e-").delete()

    sectors = category("Secteurs", "secteurs")
    size = category("Taille", "taille")
    btp = category("BTP", "btp", sectors)
    leaves = [
        btp,
        category("Agriculture", "agriculture", sectors),
        category("Logistique", "logistique", sectors),
        category("Industrie", "industrie", sectors, "<p>Description de l’industrie e2e.</p>"),
        category("Commerce", "commerce", sectors),
        category("Gros œuvre", "gros-oeuvre", btp),
        category("Second œuvre", "second-oeuvre", btp),
    ]
    sizes = [category("TPE", "tpe", size), category("PME", "pme", size)]
    tags = [
        tag("Chaleur", "chaleur"),
        tag("Organisation", "organisation"),
        tag('<b>x</b> "q"', "balise"),
    ]

    for slug, title, mode in [
        ("e2e-catalogue-multiple", "Catalogue e2e multiple", CatalogIndexPage.MULTIPLE_FILTERS),
        ("e2e-catalogue-unique", "Catalogue e2e unique", CatalogIndexPage.SINGLE_FILTER),
    ]:
        page = catalogue(slug, title, mode)
        for i in range(20):
            entry = page.add_child(
                instance=ContentPage(title=f"Fiche {i + 1}", slug=f"{slug}-{i + 1}")
            )
            entry.categories.add(leaves[i % len(leaves)], sizes[i % 2])
            entry.tags.add(tags[i % len(tags)])
            entry.save_revision().publish()


with transaction.atomic():
    seed()
print("seeded")
