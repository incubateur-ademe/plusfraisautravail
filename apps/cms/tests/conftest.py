"""Fixtures partagées des tests du CMS."""

import pytest


@pytest.fixture
def no_catalog_cache(settings):
    """Chaque requête d'une page catalogue la rend, sans le cache des rendus
    (cms/pages/catalog.py) : pour compter ses requêtes ou lire ``response.context``."""
    settings.CACHES = {
        **settings.CACHES,
        "catalog": {"BACKEND": "django.core.cache.backends.dummy.DummyCache"},
    }
