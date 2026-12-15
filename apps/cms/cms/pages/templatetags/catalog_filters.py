"""Filtres des pages catalogue : le nombre de choix cochés, affiché sur le bouton de chaque liste
(cms/catalog_filter_dropdown.html)."""

from django import template

register = template.Library()


@register.filter
def checked_count(chips) -> int:
    """Les FilterChip cochées d'un groupe (CategoryFilters.rows de sites-conformes)."""
    return sum(1 for chip in chips if chip.checked)


@register.filter
def selected_count(tags, selected_slugs) -> int:
    """Les étiquettes proposées dont le slug est dans ?tag=."""
    return sum(1 for tag in tags if tag.slug in selected_slugs)
