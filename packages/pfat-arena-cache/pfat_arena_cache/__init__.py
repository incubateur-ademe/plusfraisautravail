"""Fewer system calls and page faults per request: CPython's released memory blocks kept for reuse.

CPython 3.11+ gives each thread a frame stack in 16 KiB chunks. When a call crosses into a new
chunk it mmaps it, and munmaps it as soon as the call returns below it: a deep, recursive render
(Django templates) that keeps crossing the same boundary makes two system calls and touches four
fresh pages each time. pymalloc's arenas follow the same path. Cheap on an ordinary kernel, both
are expensive in a sandbox such as gVisor (Scaleway's serverless containers), where a catalogue
fragment spent most of its 400 ms there.

``install(limit_bytes)`` replaces CPython's arena allocator by one that keeps released blocks, up
to ``limit_bytes``, and reuses one of the same size before asking the system for memory. Call it
once, early (cms/wsgi.py: before gunicorn forks its workers, which inherit it).
"""

from ._arena_cache import install, stats

__all__ = ["install", "stats"]
