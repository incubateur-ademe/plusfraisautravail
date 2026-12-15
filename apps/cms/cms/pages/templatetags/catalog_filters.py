"""Filtres des pages catalogue (cms/catalog_filters.html) : le nombre de choix cochés affiché sur
chaque liste, les listes à choix unique, et les filtres actifs avec le lien qui retire chacun."""

from dataclasses import dataclass
from urllib.parse import urlencode

from django import template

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
class Choice:
    category: object
    depth: int
    checked: bool


@register.filter
def single_choice_rows(category_filters) -> list[tuple[object, list[Choice], int]]:
    """En sélection unique, une liste par groupe avec toute son arborescence (sous-catégories en
    retrait) : un seul groupe de boutons radio, au lieu d'une liste de plus par catégorie cochée
    dont les boutons, de même nom, se décocheraient l'un l'autre.

    Renvoie (groupe, choix, nombre sélectionné) ; seule la catégorie la plus précise est cochée."""
    current = category_filters.current[0] if category_filters.current else None
    selected_ids = category_filters.selected_ids

    def walk(categories, depth):
        for category in categories:
            yield Choice(category, depth, category == current)
            yield from walk(category_filters.visible_children(category), depth + 1)

    rows = [
        (head, list(walk(category_filters.visible_children(head), 0)))
        for head in category_filters.heads
    ]
    if category_filters.loose:
        rows.append((None, list(walk(category_filters.loose, 0))))
    return [
        (head, choices, int(any(c.category.pk in selected_ids for c in choices)))
        for head, choices in rows
    ]


@dataclass
class ActiveFilter:
    label: str
    url: str


def _filter_url(base: str, categories, tag_slugs) -> str:
    query = urlencode(
        [("category", c.slug) for c in categories] + [("tag", slug) for slug in tag_slugs]
    )
    return f"{base}{'?' + query if query else ''}{RESULTS_ANCHOR}"


@register.simple_tag(takes_context=True)
def active_filters(context) -> list[ActiveFilter]:
    """Les catégories et étiquettes appliquées, chacune avec l'URL sans elle. Retirer une catégorie
    retire aussi ses sous-catégories ; un groupe coché seulement parce qu'une de ses catégories
    l'est (?category=secteurs&category=btp) n'a pas d'étiquette à lui."""
    page = context["page"]
    base = page.get_url(context.get("request"))
    category_filters = context.get("category_filters")
    tag_slugs = [slug for slug in context.get("selected_tag_slugs") or [] if slug]

    categories = []
    if category_filters is not None:
        current = category_filters.current
        categories = [
            c
            for c in category_filters.selected
            if c.pk not in category_filters.head_ids or c in current
        ]

    filters = []
    for category in categories:
        kept = [c for c in categories if category not in category_filters.ancestors(c)]
        filters.append(ActiveFilter(category.name, _filter_url(base, kept, tag_slugs)))

    names = {tag.slug: tag.name for tag in context.get("tags") or []}
    for slug in tag_slugs:
        if slug in names:
            kept = [s for s in tag_slugs if s != slug]
            filters.append(ActiveFilter(names[slug], _filter_url(base, categories, kept)))
    return filters


@register.simple_tag(takes_context=True)
def reset_filters_url(context) -> str:
    return context["page"].get_url(context.get("request")) + RESULTS_ANCHOR
