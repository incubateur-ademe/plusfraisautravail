"""Pages catalogue de sites-conformes (CatalogIndexPage, /inspirations/ et /solutions/) :
pagination et nombre de requêtes.

``CatalogIndexPage.get_context`` pagine les fiches puis remet la liste complète par-dessus
(``**filtered_data`` contient aussi ``entries``) : toutes les fiches étaient chargées et affichées,
sans pagination. Corrigé ici en attendant sites-conformes, en reprenant la page demandée sur le
même paginateur (``posts_per_page`` réglé dans l'admin). Les liens de pagination gardent les
filtres (``url_remplace_params`` de django-dsfr) ; le formulaire des filtres n'envoie pas ``page``,
donc changer de filtre revient à la première page.

La carte de chaque fiche lit son image dans l'en-tête (``entry.cover``, premier bloc du StreamField
``hero``) : Wagtail charge les images bloc par bloc, une requête par fiche. Les en-têtes des fiches
affichées sont convertis ensemble, une requête par type de bloc pour toute la page.

Les étiquettes proposées (``get_tags``, avec le nombre de pages de chacune) étaient recalculées à
chaque ``page.show_filters`` du gabarit : elles sont gardées sur la page le temps de la requête.
"""

from collections import defaultdict

from django.core.paginator import Page as PaginatorPage
from sites_conformes.core.models import CatalogIndexPage
from wagtail.blocks import StreamValue


def prefetch_stream_blocks(entries, field_name="hero"):
    """Convertit le StreamField ``field_name`` de toutes les fiches comme Wagtail le fait pour une
    seule (``StreamValue._prefetch_blocks``) : un ``bulk_to_python`` par type de bloc, pour toutes
    les fiches à la fois."""
    pending = defaultdict(list)
    for entry in entries:
        stream = getattr(entry, field_name, None)
        if not isinstance(stream, StreamValue) or not stream.is_lazy:
            continue
        for i, raw in enumerate(stream._raw_data):
            block = stream.stream_block.child_blocks.get(raw["type"])
            if stream._bound_blocks[i] is None and block is not None:
                # Les blocs définissent __eq__ sans __hash__ : groupés par identité.
                pending[id(block)].append((block, stream, i, raw))
    for items in pending.values():
        block = items[0][0]
        values = block.bulk_to_python([raw["value"] for *_, raw in items])
        for (_, stream, i, raw), value in zip(items, values, strict=True):
            stream._bound_blocks[i] = StreamValue.StreamChild(block, value, id=raw.get("id"))


_upstream_get_context = CatalogIndexPage.get_context
_upstream_get_tags = CatalogIndexPage.get_tags


def get_tags(self):
    tags = self.__dict__.get("_request_tags")
    return _upstream_get_tags(self) if tags is None else tags


def get_context(self, request, *args, **kwargs):
    # Le même queryset pour le contexte et chaque page.show_filters : évalué une seule fois.
    self._request_tags = _upstream_get_tags(self)
    context = _upstream_get_context(self, request, *args, **kwargs)
    entries = context["entries"]
    if not isinstance(entries, PaginatorPage):
        # Le paginateur de sites-conformes, sur les fiches déjà filtrées. get_page ramène une
        # page invalide (?page=abc) à la première et une page hors limites à la dernière.
        entries = context["paginator"].get_page(request.GET.get("page"))
        context["entries"] = entries
    entries.object_list = list(entries.object_list)
    prefetch_stream_blocks(entries.object_list)
    return context


def patch_catalog_index_page():
    """Appelé une fois, au démarrage (PagesConfig.ready)."""
    CatalogIndexPage.get_context = get_context
    CatalogIndexPage.get_tags = get_tags
