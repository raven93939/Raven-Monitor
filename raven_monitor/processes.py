"""Raven Monitor — top processes, like Task Manager's Processes tab.

Lists the hungriest processes by CPU or memory, so the user can
see what is eating the PC while a game runs. Pure logic, no
tkinter and no new dependencies (psutil only), so it can be
tested headless. The UI in ``app.py`` owns the window; this
module owns the listing, the sorting and the refresh throttle.

Cost: enumerating every process is far heavier than one sensor
tick, so the listing is cached — a refresh only re-enumerates
when the cache is older than ``PROCESS_REFRESH_SECONDS`` (5 s),
and the Processes window refreshes on that same cadence, never
on the 1 s tick. One enumeration of a typical desktop is a few
milliseconds; the refresh duration is recorded so the window
can show it if needed.

CPU % note: psutil reports a process's CPU % since its last
``cpu_percent()`` call for that process, and the first call for
a new process object always returns 0.0. So the very first
snapshot after opening the window may show 0.0% CPU for every
process — the next refresh (5 s later) shows real numbers.
The window says so, rather than pretending the first numbers
are meaningful.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import psutil

# How long a snapshot stays valid. Five seconds keeps the list
# live enough to catch a runaway process without paying the
# enumeration cost every second.
PROCESS_REFRESH_SECONDS = 5.0

# How many processes the window shows.
DEFAULT_TOP_N = 10

# Sort keys the window offers.
SORT_CPU = "cpu"
SORT_MEMORY = "memory"


@dataclass
class ProcessInfo:
    """One process, as the window shows it."""

    pid: int
    name: str
    cpu_percent: float
    memory_mb: float
    memory_percent: float


def _enumerate_processes() -> list[ProcessInfo]:
    """One fresh snapshot of all processes (unsorted).

    Processes that vanish mid-enumeration, or that cannot be
    read (access denied), are skipped silently — the list is
    best-effort, never a crash.
    """
    out: list[ProcessInfo] = []
    for proc in psutil.process_iter(
            ["pid", "name", "memory_info", "memory_percent"]):
        try:
            info = proc.info
            memory = info.get("memory_info")
            out.append(ProcessInfo(
                pid=int(info["pid"]),
                name=str(info.get("name") or "?"),
                cpu_percent=float(proc.cpu_percent(interval=None)),
                memory_mb=(memory.rss / (1024 * 1024)
                           if memory is not None else 0.0),
                memory_percent=float(info.get("memory_percent") or 0.0),
            ))
        except (psutil.NoSuchProcess, psutil.AccessDenied,
                psutil.ZombieProcess, TypeError, ValueError):
            continue
    return out


class TopProcesses:
    """Cached top-process listing.

    ``fetch`` and ``now`` are injectable so tests can drive the
    throttle without real processes or waiting. ``refresh()``
    returns the top ``limit`` processes sorted by ``sort_by``
    ("cpu" or "memory"); a refresh inside the cache window
    returns the same list object without re-enumerating.
    """

    def __init__(self, limit: int = DEFAULT_TOP_N,
                 cache_seconds: float = PROCESS_REFRESH_SECONDS,
                 fetch=None, now=None) -> None:
        self.limit = limit
        self.cache_seconds = cache_seconds
        self._fetch = fetch or _enumerate_processes
        self._now = now or time.monotonic
        self._cached: list[ProcessInfo] = []
        self._cached_at: float | None = None
        # How long the last real enumeration took (ms), for the
        # window to show and for tests to assert the cost stays low.
        self.last_refresh_ms: float | None = None

    def refresh(self, sort_by: str = SORT_CPU) -> list[ProcessInfo]:
        """Top processes, sorted; re-enumerates only when stale."""
        now = self._now()
        if (self._cached_at is not None
                and now - self._cached_at < self.cache_seconds):
            return self._sorted(self._cached, sort_by)
        started = self._now()
        rows = self._fetch()
        self.last_refresh_ms = (self._now() - started) * 1000.0
        self._cached = rows
        self._cached_at = now
        return self._sorted(rows, sort_by)

    def _sorted(self, rows: list[ProcessInfo],
                sort_by: str) -> list[ProcessInfo]:
        """Top ``limit`` rows, highest first, by the chosen key."""
        if sort_by == SORT_MEMORY:
            ordered = sorted(rows, key=lambda p: p.memory_mb,
                             reverse=True)
        else:
            ordered = sorted(rows, key=lambda p: p.cpu_percent,
                             reverse=True)
        return ordered[:self.limit]

    @property
    def total_count(self) -> int:
        """How many processes the last enumeration saw."""
        return len(self._cached)
