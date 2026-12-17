import os

from django.core.wsgi import get_wsgi_application

import pfat_arena_cache

# Released frame-stack chunks and pymalloc arenas kept for reuse, before gunicorn forks its workers
# (--preload): no mmap/munmap and fresh pages per deep template render, which Scaleway's sandbox
# makes expensive (packages/pfat-arena-cache). ARENA_CACHE_MB=0 leaves CPython's allocator alone.
if arena_cache_mb := int(os.environ.get("ARENA_CACHE_MB", "32")):
    pfat_arena_cache.install(arena_cache_mb << 20)

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "cms.settings.production")

application = get_wsgi_application()
