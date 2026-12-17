"""Profil d'une requête sur le serveur même, pour un superutilisateur connecté : ajouter
``?_profile=1`` à l'URL renvoie, à la place de la page, les fonctions où la requête a passé son
temps (cProfile), triées par temps propre (``?_profile=tottime``, par défaut) ou cumulé
(``?_profile=cumulative``).

Le processeur et le réseau de Scaleway ne se reproduisent pas sur un poste de développement :
c'est le moyen de voir où part le temps d'une page en ligne (preview ou prod). Connecté, la page
n'est pas prise dans le cache des pages catalogue : le profil est celui d'un vrai rendu.
"""

import cProfile
import io
import pstats

from django.http import HttpResponse

PARAM = "_profile"
SORTS = {"tottime", "cumulative"}
LINES = 60


class ProfileMiddleware:
    """Après AuthenticationMiddleware : seul un superutilisateur connecté y a accès."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        sort = request.GET.get(PARAM)
        user = getattr(request, "user", None)
        if sort is None or not (user and user.is_active and user.is_superuser):
            return self.get_response(request)
        query = request.GET.copy()
        del query[PARAM]
        request.GET = query
        request.META["QUERY_STRING"] = query.urlencode()

        profile = cProfile.Profile()
        profile.enable()
        response = self.get_response(request)
        if hasattr(response, "render") and not getattr(response, "is_rendered", True):
            response.render()
        profile.disable()

        out = io.StringIO()
        stats = pstats.Stats(profile, stream=out)
        stats.sort_stats(sort if sort in SORTS else "tottime").print_stats(LINES)
        result = HttpResponse(out.getvalue(), content_type="text/plain; charset=utf-8")
        result["Cache-Control"] = "private, no-store"
        return result
