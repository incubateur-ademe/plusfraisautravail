/* Keeps the blocks CPython gives back to its arena allocator (16 KiB chunks of the frame stack,
 * pymalloc arenas) and hands them out again, instead of one munmap then one mmap per release and
 * reuse. Up to a limit: above it, blocks go back to the system as before.
 *
 * CPython calls its arena allocator with the GIL held: no lock here. Not for free-threaded builds.
 */
#define PY_SSIZE_T_CLEAN
#include <Python.h>

#ifdef Py_GIL_DISABLED
#error "pfat-arena-cache relies on the GIL: not for free-threaded CPython"
#endif

typedef struct cached { struct cached *next; size_t size; } cached;

static PyObjectArenaAllocator upstream;
static cached *blocks = NULL;
static size_t held = 0, limit = 0;
static unsigned long long reused = 0, kept = 0, released = 0;

static void *arena_alloc(void *ctx, size_t size)
{
    for (cached **p = &blocks; *p; p = &(*p)->next) {
        if ((*p)->size == size) {
            cached *block = *p;
            *p = block->next;
            held -= size;
            reused++;
            return block;
        }
    }
    return upstream.alloc(upstream.ctx, size);
}

static void arena_free(void *ctx, void *ptr, size_t size)
{
    if (ptr != NULL && size >= sizeof(cached) && held + size <= limit) {
        cached *block = ptr;
        block->size = size;
        block->next = blocks;
        blocks = block;
        held += size;
        kept++;
        return;
    }
    released++;
    upstream.free(upstream.ctx, ptr, size);
}

static PyObject *install(PyObject *self, PyObject *args)
{
    Py_ssize_t bytes;
    if (!PyArg_ParseTuple(args, "n", &bytes))
        return NULL;
    if (bytes < 0) {
        PyErr_SetString(PyExc_ValueError, "limit must be >= 0");
        return NULL;
    }
    if (upstream.alloc == NULL) {
        PyObjectArenaAllocator ours = {NULL, arena_alloc, arena_free};
        PyObject_GetArenaAllocator(&upstream);
        PyObject_SetArenaAllocator(&ours);
    }
    /* A lower limit applies to the next releases: blocks already kept stay until reused. */
    limit = (size_t)bytes;
    Py_RETURN_NONE;
}

static PyObject *stats(PyObject *self, PyObject *noargs)
{
    return Py_BuildValue("{s:n,s:n,s:K,s:K,s:K}", "held", (Py_ssize_t)held, "limit",
                         (Py_ssize_t)limit, "reused", reused, "kept", kept, "released", released);
}

static PyMethodDef methods[] = {
    {"install", install, METH_VARARGS, "install(limit_bytes): keep freed arena blocks up to limit."},
    {"stats", stats, METH_NOARGS, "Counters since install."},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_arena_cache", NULL, -1, methods};

PyMODINIT_FUNC PyInit__arena_cache(void) { return PyModule_Create(&module); }
