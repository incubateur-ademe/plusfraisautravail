"""Les opérations d'un filtre d'image (``width-400|format-webp``…) analysées une fois par processus.

``{% image %}`` et ``{% picture %}`` créent un ``Filter`` neuf à chaque rendu, et Wagtail en
analyse la spécification à chaque fois pour trouver le rendu déjà fait (``get_cache_key``) :
chaque opération vérifie ses arguments avec ``inspect.getcallargs``. Une page catalogue de 18
cartes à trois tailles en faisait une centaine par requête, pour des spécifications qui ne changent
jamais. Les opérations ne gardent que leurs arguments : partagées entre les filtres d'une même
spécification.
"""

from django.utils.functional import cached_property
from wagtail.images.models import Filter

_upstream_operations = Filter.operations.func
_operations = {}


def operations(self):
    try:
        return _operations[self.spec]
    except KeyError:
        # Une spécification invalide lève ici, comme avant, et n'est pas gardée.
        result = _operations[self.spec] = _upstream_operations(self)
        return result


def patch_image_filters():
    """Appelé une fois, au démarrage (PagesConfig.ready)."""
    patched = cached_property(operations)
    patched.__set_name__(Filter, "operations")
    Filter.operations = patched
