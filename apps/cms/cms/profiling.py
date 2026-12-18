"""Profil d'une requête sur le serveur même, pour un superutilisateur connecté : ajouter
``?_profile=1`` à l'URL renvoie, à la place de la page, les fonctions où la requête a passé son
temps (cProfile), triées par temps propre (``?_profile=tottime``, par défaut) ou cumulé
(``?_profile=cumulative``). ``?_profile=time`` rend la page sans cProfile et ne garde que l'en-tête
de chaque profil : durée réelle, temps processeur du fil et du processus, passes du ramasse-miettes
(gc) et leur durée, et le temps où le conteneur a été privé de processeur (cgroup ``cpu.stat``).
Un temps processeur bien plus court que la durée réelle : le processus attendait la base, ou un
processeur que l'hébergeur ne lui donnait pas.

Le processeur et le réseau de Scaleway ne se reproduisent pas sur un poste de développement :
c'est le moyen de voir où part le temps d'une page en ligne (preview ou prod). Connecté, la page
n'est pas prise dans le cache des pages catalogue : le profil est celui d'un vrai rendu.
"""

import cProfile
import gc
import io
import os
import pstats
import resource
import time
from pathlib import Path

from django.http import HttpResponse

PARAM = "_profile"
SORTS = {"tottime", "cumulative"}
LINES = 60
CPU_STAT = Path("/sys/fs/cgroup/cpu.stat")
PROC_STAT = Path("/proc/stat")
CPUINFO = Path("/proc/cpuinfo")


def steal_ticks():
    """Temps « volé » à la machine virtuelle par l'hôte (ticks, /proc/stat) : None ailleurs."""
    try:
        fields = PROC_STAT.read_text().split("\n", 1)[0].split()
        return int(fields[8])
    except (OSError, ValueError, IndexError):
        return None


def cpu_model():
    try:
        for line in CPUINFO.read_text().splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return "?"


def calibrate():
    """Une boucle Python fixe : sa durée compare les processeurs (et leur partage)."""
    start = time.perf_counter()
    total = 0
    for i in range(200_000):
        total += i % 7
    return time.perf_counter() - start


def calibrate_memory():
    """De la mémoire neuve, prise puis rendue (~8 Mo) : coûteuse là où chaque page touchée
    pour la première fois passe par l'hôte (bac à sable comme gVisor)."""
    start = time.perf_counter()
    for _ in range(2):
        numbers = list(range(200_000))
        buffer = bytearray(4 << 20)
        del numbers, buffer
    return time.perf_counter() - start


def _deep(n):
    return _deep(n - 1) if n else 0


def calibrate_frames():
    """Des appels qui franchissent une limite de la pile des frames de CPython (blocs de 16 ko) :
    chaque franchissement fait un mmap et un munmap, coûteux en bac à sable. La profondeur de
    départ dépend de l'appelant : on en essaie plusieurs, on garde la plus lente."""
    worst = 0
    for depth in range(0, 400, 50):
        start = time.perf_counter()
        for _ in range(500):
            _deep(depth)
        worst = max(worst, time.perf_counter() - start)
    return worst


def cgroup_cpu():
    """Compteurs du cgroup (Linux, cgroup v2) : {} ailleurs."""
    try:
        return {k: int(v) for k, v in (line.split() for line in CPU_STAT.read_text().splitlines())}
    except (OSError, ValueError):
        return {}


class Clock:
    """Durée réelle, temps processeur et pauses du gc pendant un bloc."""

    def __enter__(self):
        self.calibration = calibrate()
        self.memory_calibration = calibrate_memory()
        self.frames_calibration = calibrate_frames()
        self.steal = steal_ticks()
        self.collections = []
        self._gc_start = None
        gc.callbacks.append(self._on_gc)
        self.cgroup = cgroup_cpu()
        self.faults = resource.getrusage(resource.RUSAGE_SELF).ru_minflt
        self.wall, self.thread, self.process = (
            time.perf_counter(),
            time.thread_time(),
            time.process_time(),
        )
        return self

    def _on_gc(self, phase, info):
        if phase == "start":
            self._gc_start = time.perf_counter()
        elif self._gc_start is not None:
            self.collections.append((info["generation"], time.perf_counter() - self._gc_start))
            self._gc_start = None

    def __exit__(self, *exc):
        self.wall = time.perf_counter() - self.wall
        self.thread = time.thread_time() - self.thread
        self.process = time.process_time() - self.process
        self.faults = resource.getrusage(resource.RUSAGE_SELF).ru_minflt - self.faults
        gc.callbacks.remove(self._on_gc)
        after = cgroup_cpu()
        self.cgroup = {k: after[k] - self.cgroup.get(k, 0) for k in after}
        steal = steal_ticks()
        self.steal = None if steal is None or self.steal is None else steal - self.steal

    def report(self):
        ms = lambda seconds: f"{seconds * 1000:.1f} ms"  # noqa: E731
        lines = [
            f"durée réelle {ms(self.wall)}, processeur : fil {ms(self.thread)}, "
            f"processus {ms(self.process)}, défauts de page {self.faults}",
            f"gc : {len(self.collections)} passes, {ms(sum(d for _, d in self.collections))}"
            + "".join(f", gén. {g} {ms(d)}" for g, d in self.collections if g == 2),
        ]
        lines.append(
            f"étalon (200 000 tours de boucle) {ms(self.calibration)}, "
            f"mémoire (2 × 8 Mo) {ms(self.memory_calibration)}, "
            f"pile (500 appels profonds) {ms(self.frames_calibration)}, "
            f"{os.cpu_count()} processeurs, {cpu_model()}"
            + ("" if self.steal is None else f", volé par l'hôte {self.steal} ticks")
        )
        if self.cgroup:
            usec = self.cgroup.get("throttled_usec", 0)
            lines.append(
                f"cgroup : {ms(self.cgroup.get('usage_usec', 0) / 1e6)} de processeur, "
                f"bridé {self.cgroup.get('nr_throttled', 0)} fois, {ms(usec / 1e6)}"
            )
        return "\n".join(lines) + "\n\n"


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

        profile = None if sort == "time" else cProfile.Profile()
        with Clock() as clock:
            if profile:
                profile.enable()
            response = self.get_response(request)
            if hasattr(response, "render") and not getattr(response, "is_rendered", True):
                response.render()
            if profile:
                profile.disable()

        out = io.StringIO(clock.report())
        out.seek(0, io.SEEK_END)
        if profile:
            stats = pstats.Stats(profile, stream=out)
            stats.sort_stats(sort if sort in SORTS else "tottime").print_stats(LINES)
        result = HttpResponse(out.getvalue(), content_type="text/plain; charset=utf-8")
        result["Cache-Control"] = "private, no-store"
        return result
