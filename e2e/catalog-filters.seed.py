"""Catalogues synthétiques pour e2e/tests/catalog-filters.spec.ts, lu par `manage.py shell`.

Ajoutés à la base e2e (dump de prod restauré, ou base vide migrée) : tout est préfixé « e2e- » et
recréé à chaque exécution. Deux catalogues : sélection multiple (cases à cocher) et unique
(boutons radio), avec deux groupes de catégories, des sous-catégories et une étiquette dont le
nom contient du HTML.
"""

from sites_conformes.core.models import CatalogIndexPage, Category, Tag
from wagtail.models import Site

from cms.pages.models import ContentPage

root = Site.objects.get(is_default_site=True).root_page
for page in CatalogIndexPage.objects.filter(slug__startswith="e2e-catalogue-"):
    page.delete()
Category.objects.filter(slug__startswith="e2e-").delete()
Tag.objects.filter(slug__startswith="e2e-").delete()


def catalogue(slug, title, mode):
    page = CatalogIndexPage(
        title=title,
        slug=slug,
        filter_selection=mode,
        multiple_filter_operator=CatalogIndexPage.AND_OPERATOR,
        posts_per_page=8,
    )
    root.add_child(instance=page)
    page.save_revision().publish()
    return page


locale = root.locale


def category(name, slug, parent=None):
    return Category.objects.create(name=name, slug=f"e2e-{slug}", parent=parent, locale=locale)


sectors = category("Secteurs", "secteurs")
size = category("Taille", "taille")
btp = category("BTP", "btp", sectors)
leaves = [
    btp,
    category("Agriculture", "agriculture", sectors),
    category("Logistique", "logistique", sectors),
    category("Industrie", "industrie", sectors),
    category("Commerce", "commerce", sectors),
    category("Gros œuvre", "gros-oeuvre", btp),
    category("Second œuvre", "second-oeuvre", btp),
]
sizes = [category("TPE", "tpe", size), category("PME", "pme", size)]
tags = [
    Tag.objects.create(name="Chaleur", slug="e2e-chaleur"),
    Tag.objects.create(name="Organisation", slug="e2e-organisation"),
    Tag.objects.create(name='<b>x</b> "q"', slug="e2e-balise"),
]

for slug, title, mode in [
    ("e2e-catalogue-multiple", "Catalogue e2e multiple", CatalogIndexPage.MULTIPLE_FILTERS),
    ("e2e-catalogue-unique", "Catalogue e2e unique", CatalogIndexPage.SINGLE_FILTER),
]:
    page = catalogue(slug, title, mode)
    for i in range(20):
        entry = page.add_child(instance=ContentPage(title=f"Fiche {i + 1}", slug=f"{slug}-{i + 1}"))
        entry.categories.add(leaves[i % len(leaves)], sizes[i % 2])
        entry.tags.add(tags[i % len(tags)])
        entry.save_revision().publish()
print("seeded")
