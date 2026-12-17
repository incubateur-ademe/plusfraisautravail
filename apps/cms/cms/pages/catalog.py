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
chaque ``page.show_filters`` du gabarit : elles sont gardées sur la page de ``get_context`` jusqu'au
rendu de la réponse, puis oubliées.

Après un choix de filtre, cms/catalog_filters.js demande la même URL avec ``?fragment=1`` : la
réponse ne contient que les blocs qu'il remplace (cms/catalog_fragment.html), sans en-tête, menus ni
pied de page, la moitié du rendu. Le paramètre est retiré de ``request.GET`` avant tout : les liens
de pagination et des étiquettes, qui recopient la requête, ne le gardent pas.

Rendre une page catalogue prend de 0,7 à 1,5 s sur le processeur de la prod, pour l'essentiel en
Python (gabarits, ORM). Pour un visiteur anonyme, chaque rendu (page ou réponse partielle) est gardé
dans le cache ``catalog``, partagé par tous les processus, sous l'hôte, le chemin, les filtres et la
version du contenu (cms/site_version.py) : une modification dans l'admin ou un déploiement les
invalident tous. Le même rendu sert ensuite en une requête SQL. Une erreur du cache ne fait
que rendre la page comme sans lui.

Le jour où sites-conformes pagine lui-même, ``test_upstream_still_ignores_pagination`` échoue :
retirer alors la correction de la pagination d'ici.
"""

import hashlib
import logging
import zlib
from collections import defaultdict

import swapper
from django.conf import settings
from django.core.cache import caches
from django.core.paginator import Page as PaginatorPage
from django.db.models import prefetch_related_objects
from django.http import HttpResponse
from sites_conformes.core.models import CatalogIndexPage
from wagtail.blocks import StreamValue

logger = logging.getLogger(__name__)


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


# Ce qu'une carte ne montre pas : le contenu de la fiche (17 ko de JSON en moyenne sur
# /inspirations/, lus, transférés et décodés pour chaque fiche à chaque rendu).
CARD_DEFERRED_FIELDS = ("body", "header_cta_buttons")


def posts(self):
    """Les fiches du catalogue en une requête, sans leur contenu : celle de sites-conformes passe
    par ``.specific()`` (une requête pour les types, une pour les fiches) alors qu'elle interroge
    déjà le modèle des fiches, seul type permis sous un catalogue (``subpage_types``)."""
    entry_model = swapper.load_model("sites_conformes_core", "ContentPage")
    # Pendant le rendu du catalogue, les catégories des cartes sont reprises de celles déjà
    # chargées pour les filtres (attach_categories) : pas de prefetch_related.
    related = ("tags",) if self.__dict__.get("_attach_categories") else ("tags", "categories")
    return (
        entry_model.objects.child_of(self)
        .live()
        .defer(*CARD_DEFERRED_FIELDS)
        .prefetch_related(*related)
    )


def attach_categories(entries, category_filters):
    """Les catégories de chaque carte, prises parmi celles que les filtres ont déjà chargées
    (``CategoryFilters.by_id``) : une requête sur la table de liaison, deux entiers par ligne, au
    lieu d'une copie de chaque catégorie par fiche (une centaine d'objets sur /inspirations/).
    Dans l'ordre des catégories (celui des filtres), comme le ferait prefetch_related."""
    entries = list(entries)
    if not entries:
        return
    through = type(entries[0]).categories.through
    pairs = through.objects.filter(contentpage_id__in=[e.pk for e in entries]).values_list(
        "contentpage_id", "category_id"
    )
    by_id = category_filters.by_id
    rank = {pk: i for i, pk in enumerate(by_id)}
    chosen = defaultdict(list)
    for entry_id, category_id in pairs:
        if category_id not in by_id:
            # Une catégorie d'une autre langue : le chargement habituel.
            prefetch_related_objects(entries, "categories")
            return
        chosen[entry_id].append(by_id[category_id])
    for entry in entries:
        categories = entry.categories.get_queryset()
        categories._result_cache = sorted(chosen[entry.pk], key=lambda c: rank[c.pk])
        categories._prefetch_done = True
        entry.__dict__.setdefault("_prefetched_objects_cache", {})["categories"] = categories


_upstream_get_context = CatalogIndexPage.get_context
_upstream_get_tags = CatalogIndexPage.get_tags
_upstream_serve = CatalogIndexPage.serve
_upstream_serve_preview = CatalogIndexPage.serve_preview
_upstream_get_template = CatalogIndexPage.get_template
FRAGMENT_PARAM = "fragment"
FRAGMENT_TEMPLATE = "cms/catalog_fragment.html"
CACHE_ALIAS = "catalog"
_warned = set()


def warn_once(message):
    if message not in _warned:
        _warned.add(message)
        logger.warning(message)


def get_tags(self):
    tags = self.__dict__.get("_request_tags")
    return _upstream_get_tags(self) if tags is None else tags


def forget_request_tags(page):
    page.__dict__.pop("_request_tags", None)


def get_context(self, request, *args, **kwargs):
    # Le même queryset pour le contexte et chaque page.show_filters : évalué une seule fois.
    forget_request_tags(self)
    self._request_tags = _upstream_get_tags(self)
    self._attach_categories = True
    try:
        context = _upstream_get_context(self, request, *args, **kwargs)
    finally:
        self.__dict__.pop("_attach_categories", None)
    entries = context.get("entries")
    if not isinstance(entries, PaginatorPage):
        if "paginator" not in context:
            warn_once(
                "CatalogIndexPage.get_context sans paginator : fiches laissées telles quelles."
            )
            with_categories(entries, context)
            return context
        # Le paginateur de sites-conformes, sur les fiches déjà filtrées. get_page ramène une
        # page invalide (?page=abc) à la première et une page hors limites à la dernière.
        entries = context["paginator"].get_page(request.GET.get("page"))
        context["entries"] = entries
    try:
        # Parcourir la page de résultats la convertit en liste, comme le ferait le gabarit.
        prefetch_stream_blocks(entries)
    except Exception:
        # Les en-têtes se chargeront fiche par fiche, comme sans ce regroupement.
        logger.exception("Regroupement des en-têtes des fiches du catalogue impossible")
    with_categories(entries, context)
    context["catalog_fragment"] = getattr(request, "catalog_fragment", False)
    return context


def with_categories(entries, context):
    if entries is None:
        return
    category_filters = context.get("category_filters")
    try:
        if category_filters is None:
            raise LookupError("pas de CategoryFilters dans le contexte")
        attach_categories(entries, category_filters)
    except Exception:
        logger.exception("Catégories des cartes reprises des filtres impossible")
        prefetch_related_objects(list(entries), "categories")


def forget_tags_after(page, response):
    """Oublie les étiquettes une fois la réponse rendue : le gabarit les lit encore au rendu."""
    if hasattr(response, "add_post_render_callback"):
        response.add_post_render_callback(lambda _: forget_request_tags(page))
    else:
        forget_request_tags(page)
    return response


def take_fragment_param(request):
    """Retire ``?fragment=`` de la requête et note si la réponse partielle est demandée."""
    if FRAGMENT_PARAM in request.GET:
        query = request.GET.copy()
        request.catalog_fragment = query.pop(FRAGMENT_PARAM) == ["1"]
        request.GET = query
        # Ce que lisent les gabarits (url_remplace_params lit request.GET, d'autres la chaîne).
        request.META["QUERY_STRING"] = query.urlencode()


def get_template(self, request, *args, **kwargs):
    if getattr(request, "catalog_fragment", False):
        return FRAGMENT_TEMPLATE
    return _upstream_get_template(self, request, *args, **kwargs)


def cache_key(page, request):
    """La clé du rendu pour cette requête, ou None s'il ne doit pas être gardé : seulement pour un
    visiteur anonyme sans cookie de session ni message, quand SiteVersionMiddleware a calculé la
    version du site (une requête GET publique, comme celles que nginx garde)."""
    # Sans la date : les pages catalogue ne montrent rien qui change d'un jour à l'autre, leurs
    # rendus restent bons jusqu'à la prochaine modification ou au prochain déploiement.
    version = getattr(request, "content_version", None)
    if not version or request.method != "GET" or "messages" in request.COOKIES:
        return None
    if settings.SESSION_COOKIE_NAME in request.COOKIES:
        return None
    query = sorted((key, value) for key in request.GET for value in request.GET.getlist(key))
    parts = [
        version,
        page.pk,
        request.get_host(),
        request.path,
        query,
        bool(getattr(request, "catalog_fragment", False)),
    ]
    return "page:" + hashlib.sha256(repr(parts).encode()).hexdigest()


def cached_response(key):
    try:
        cached = caches[CACHE_ALIAS].get(key)
    except Exception:
        logger.exception("Lecture du cache des pages catalogue impossible")
        return None
    if cached is None:
        return None
    content_type, content = cached
    return HttpResponse(zlib.decompress(content), content_type=content_type)


def store_response(key, response):
    if response.status_code != 200 or response.streaming:
        return
    try:
        caches[CACHE_ALIAS].set(
            key, (response["Content-Type"], zlib.compress(response.content, level=6))
        )
    except Exception:
        logger.exception("Écriture du cache des pages catalogue impossible")


def serve(self, request, *args, **kwargs):
    take_fragment_param(request)
    key = cache_key(self, request)
    if key and (response := cached_response(key)):
        return response
    response = forget_tags_after(self, _upstream_serve(self, request, *args, **kwargs))
    if key:
        if hasattr(response, "add_post_render_callback"):
            response.add_post_render_callback(lambda rendered: store_response(key, rendered))
        else:
            store_response(key, response)
    return response


def serve_preview(self, request, *args, **kwargs):
    # RoutablePageMixin.serve_preview appelle la vue de la route sans passer par serve.
    return forget_tags_after(self, _upstream_serve_preview(self, request, *args, **kwargs))


def patch_catalog_index_page():
    """Appelé une fois, au démarrage (PagesConfig.ready)."""
    CatalogIndexPage.get_context = get_context
    CatalogIndexPage.get_tags = get_tags
    CatalogIndexPage.serve = serve
    CatalogIndexPage.serve_preview = serve_preview
    CatalogIndexPage.get_template = get_template
    if swapper.load_model("sites_conformes_core", "ContentPage").__subclasses__():
        # Une fiche d'un sous-type serait chargée sans ses champs propres : .specific() d'amont.
        warn_once("Sous-types de ContentPage : fiches du catalogue chargées par sites-conformes.")
    else:
        CatalogIndexPage.posts = property(posts)
