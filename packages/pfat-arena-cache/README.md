# pfat-arena-cache

Keeps the memory blocks CPython releases through its arena allocator (the 16 KiB chunks of each
thread's frame stack, pymalloc's arenas) and reuses them, instead of one `munmap` then one `mmap`
for each release and reuse.

Why: a Django template render goes deep and keeps crossing the same frame-stack chunk boundary.
Each crossing is two system calls and four fresh pages to fault in. On Scaleway's serverless
containers (a gVisor-like sandbox) that was most of the CPU time of a catalogue fragment: 877
page faults per request, 31 with this module (measured on gunicorn, `/inspirations/?fragment=1`).

```python
import pfat_arena_cache

pfat_arena_cache.install(32 << 20)  # keep up to 32 MiB of released blocks
pfat_arena_cache.stats()  # {"held": ..., "limit": ..., "reused": ..., "kept": ..., "released": ...}
```

A C extension: `uv sync` builds it (a C compiler is needed: Xcode's on macOS, gcc in the Docker
build stage). Not for free-threaded CPython.
