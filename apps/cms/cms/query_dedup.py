"""Requêtes SQL identiques répétées au cours d'une même page, faites une seule fois.

- ``Locale.get_active()`` interroge la base à chaque appel : les menus de sites-conformes
  l'appellent chacun (haut de page, menu principal, bas de page). Le résultat est gardé le temps de
  la requête HTTP, puis oublié : un Locale modifié dans l'admin compte dès la requête suivante,
  dans tous les processus. Hors requête (commandes, tests qui l'appellent directement), rien ne
  change.
- ``Page.get_view_restrictions()`` (deux requêtes) est appelé par le contrôle d'accès de Wagtail,
  puis à nouveau par le gabarit (page_visibility.html), sur la même page. Il est gardé sur
  l'instance de la page, chargée pour cette seule requête.
"""

from asgiref.local import Local
from django.core.signals import request_finished, request_started
from wagtail.models import Page
from wagtail.models.i18n import LocaleManager, get_supported_content_language_variant

_upstream_get_for_language = LocaleManager.get_for_language
_upstream_get_view_restrictions = Page.get_view_restrictions
_request = Local()


def get_for_language(self, language_code):
    locales = getattr(_request, "locales", None)
    if locales is None:
        return _upstream_get_for_language(self, language_code)
    code = get_supported_content_language_variant(language_code)
    if code not in locales:
        locales[code] = _upstream_get_for_language(self, code)
    return locales[code]


def _start(**kwargs):
    _request.locales = {}


def _finish(**kwargs):
    _request.locales = None


def get_view_restrictions(self):
    # Évalué une fois : un queryset rempli sert aussi .first() et les boucles suivantes.
    if "_view_restrictions" not in self.__dict__:
        restrictions = _upstream_get_view_restrictions(self)
        len(restrictions)
        self.__dict__["_view_restrictions"] = restrictions
    return self.__dict__["_view_restrictions"]


def patch_repeated_queries():
    """Appelé une fois, au démarrage (PagesConfig.ready)."""
    LocaleManager.get_for_language = get_for_language
    request_started.connect(_start, dispatch_uid="cms.query_dedup.start")
    request_finished.connect(_finish, dispatch_uid="cms.query_dedup.finish")
    Page.get_view_restrictions = get_view_restrictions
