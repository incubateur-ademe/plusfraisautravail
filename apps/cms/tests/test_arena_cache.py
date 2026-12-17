"""packages/pfat-arena-cache : les blocs rendus par CPython (pile des frames, arènes de pymalloc)
gardés et réutilisés. Dans un processus à part : l'allocateur reste installé jusqu'à sa fin."""

import subprocess
import sys
import textwrap


def run(code):
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def test_frame_stack_chunks_are_reused_instead_of_unmapped():
    out = run(
        """
        import pfat_arena_cache

        def deep(n):
            return deep(n - 1) if n else 0

        pfat_arena_cache.install(1 << 20)
        for depth in range(0, 400, 25):
            for _ in range(200):
                deep(depth)
        stats = pfat_arena_cache.stats()
        print(stats["reused"] > 100, stats["released"], stats["held"] <= stats["limit"])
        """
    )
    assert out == "True 0 True"


def test_above_the_limit_blocks_go_back_to_the_system():
    out = run(
        """
        import pfat_arena_cache

        pfat_arena_cache.install(0)
        chunks = [list(range(100_000)) for _ in range(20)]  # des arènes de pymalloc
        del chunks
        stats = pfat_arena_cache.stats()
        print(stats["held"], stats["kept"], stats["released"] > 0)
        """
    )
    assert out == "0 0 True"


def test_a_negative_limit_is_refused():
    out = run(
        """
        import pfat_arena_cache

        try:
            pfat_arena_cache.install(-1)
        except ValueError as error:
            print(error)
        """
    )
    assert out == "limit must be >= 0"


WSGI = """
import os
os.environ["DJANGO_SECRET_KEY"] = "test"
os.environ.setdefault("DATABASE_URL", "postgresql:///cms")
import cms.wsgi, pfat_arena_cache
print(pfat_arena_cache.stats()["limit"])
"""


def test_wsgi_installs_it():
    assert run(WSGI) == str(32 << 20)


def test_wsgi_leaves_cpython_alone_when_turned_off(monkeypatch):
    monkeypatch.setenv("ARENA_CACHE_MB", "0")
    assert run(WSGI) == "0"  # jamais installé
