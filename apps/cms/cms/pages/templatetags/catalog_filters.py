"""Filtres des pages catalogue (cms/catalog_filters.html) : le nombre de choix cochés affiché sur
chaque liste, les listes à choix unique, et les filtres actifs avec le lien qui retire chacun."""

from dataclasses import dataclass

from django import template
from django.utils.translation import gettext as _

register = template.Library()

RESULTS_ANCHOR = "#posts-list"


@register.filter
def checked_count(chips) -> int:
    """Les FilterChip cochées d'un groupe (CategoryFilters.rows de sites-conformes)."""
    return sum(1 for chip in chips if chip.checked)


@register.filter
def selected_count(tags, selected_slugs) -> int:
    """Les étiquettes proposées dont le slug est dans ?tag=."""
    return sum(1 for tag in tags if tag.slug in selected_slugs)


@dataclass
class Dropdown:
    """Une liste de catégories. key fait ses id (catalog-filter-category-<key>) : la clé primaire de
    sa catégorie parente, « 0 » pour les catégories sans groupe. Des clés primaires plutôt que des
    slugs : les id restent stables quand une autre liste apparaît, et sans ambiguïté avec les
    suffixes (-label, -toggle, -tous, -c<pk>, -t<pk>) quel que soit le slug."""

    key: str
    label: str
    chips: list


@register.filter
def multiple_choice_dropdowns(category_filters) -> tuple[list[Dropdown], list[Dropdown]]:
    """En sélection multiple : (une liste par groupe, une liste de sous-catégories par catégorie
    cochée qui en a). Les secondes vont en fin de ligne : les autres listes ne bougent pas quand
    elles apparaissent."""
    groups, subcategories = [], []
    for parent, chips in category_filters.rows:
        if parent is None:
            groups.append(Dropdown("0", _("Filter by category"), chips))
        elif parent.pk in category_filters.head_ids:
            groups.append(Dropdown(str(parent.pk), parent.name, chips))
        else:
            label = f"Sous-catégories de {parent.name}"
            subcategories.append(Dropdown(str(parent.pk), label, chips))
    return groups, subcategories


@dataclass
class Choice:
    category: object
    depth: int
    checked: bool
    group: str  # id du sous-titre du groupe, ou ""


@dataclass
class SingleChoice:
    label: str
    groups: list  # (id du sous-titre ou "", nom affiché ou "", [Choice])
    count: int


@register.filter
def single_choice_dropdown(category_filters) -> SingleChoice:
    """En sélection unique, une seule liste pour toutes les catégories : un seul groupe de boutons
    radio (sites-conformes ne garde qu'une catégorie), un seul « Tous », les groupes en sous-titres
    et les sous-catégories en retrait. Seule la catégorie la plus précise est cochée."""
    current = category_filters.current[0] if category_filters.current else None
    sections = [(head, category_filters.visible_children(head)) for head in category_filters.heads]
    if category_filters.loose:
        sections.append((None, category_filters.loose))
    several = len(sections) > 1

    def walk(categories, depth, group):
        for category in categories:
            yield Choice(category, depth, category == current, group)
            yield from walk(category_filters.visible_children(category), depth + 1, group)

    groups = []
    for head, categories in sections:
        name = (head.name if head else "Autres catégories") if several else ""
        group = f"catalog-filter-group-{head.pk if head else 0}" if several else ""
        groups.append((group, name, list(walk(categories, 0, group))))
    if several:
        label = "Catégorie"
    else:
        label = sections[0][0].name if sections and sections[0][0] else _("Filter by category")
    return SingleChoice(label, groups, int(current is not None))


@dataclass
class ActiveFilter:
    label: str
    params: list[tuple[str, str]]  # la requête sans ce filtre, en champs cachés


def _params(categories, tag_slugs) -> list[tuple[str, str]]:
    return [("category", c.slug) for c in categories] + [("tag", slug) for slug in tag_slugs]


@register.simple_tag(takes_context=True)
def active_filters(context) -> list[ActiveFilter]:
    """Les catégories et étiquettes appliquées, chacune avec la requête sans elle. Retirer une
    catégorie retire aussi ses sous-catégories ; un groupe coché seulement parce qu'une de ses
    catégories l'est (?category=secteurs&category=btp) n'a pas d'étiquette à lui. En sélection
    unique, seule la catégorie choisie, sans ses parents."""
    page = context["page"]
    category_filters = context.get("category_filters")
    tag_slugs = [slug for slug in context.get("selected_tag_slugs") or [] if slug]

    categories = []
    if category_filters is not None:
        current = category_filters.current
        if page.filter_selection == page.SINGLE_FILTER:
            categories = current[:1]
        else:
            categories = [
                c
                for c in category_filters.selected
                if c.pk not in category_filters.head_ids or c in current
            ]

    filters = []
    for category in categories:
        kept = [c for c in categories if category not in category_filters.ancestors(c)]
        filters.append(ActiveFilter(category.name, _params(kept, tag_slugs)))

    names = {tag.slug: tag.name for tag in context.get("tags") or []}
    for slug in tag_slugs:
        if slug in names:
            kept = [s for s in tag_slugs if s != slug]
            filters.append(ActiveFilter(names[slug], _params(categories, kept)))
    return filters


@register.simple_tag(takes_context=True)
def reset_filters_url(context) -> str:
    return context["page"].get_url(context.get("request")) + RESULTS_ANCHOR
