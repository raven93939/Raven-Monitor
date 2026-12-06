"""Headless tests for the top-processes listing (processes.py).

Covers sorting by CPU / memory, the refresh cache (no
re-enumeration inside the 5 s window), the top-N limit, and the
real enumeration cost on this machine. Run with:

    python3 tests/test_processes.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.processes import (
    PROCESS_REFRESH_SECONDS,
    SORT_CPU,
    SORT_MEMORY,
    ProcessInfo,
    TopProcesses,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def make_rows():
    return [
        ProcessInfo(pid=1, name="idle-ish", cpu_percent=1.0,
                    memory_mb=10.0, memory_percent=0.1),
        ProcessInfo(pid=2, name="hungry", cpu_percent=80.0,
                    memory_mb=500.0, memory_percent=5.0),
        ProcessInfo(pid=3, name="ram-hog", cpu_percent=5.0,
                    memory_mb=2000.0, memory_percent=20.0),
        ProcessInfo(pid=4, name="mid", cpu_percent=20.0,
                    memory_mb=100.0, memory_percent=1.0),
    ]


def main():
    # -- sorting ----------------------------------------------------------
    listing = TopProcesses(fetch=lambda: make_rows())
    by_cpu = listing.refresh(SORT_CPU)
    check("CPU sort puts the hungriest process first",
          by_cpu[0].name == "hungry")
    check("CPU sort is descending",
          [p.cpu_percent for p in by_cpu]
          == sorted((p.cpu_percent for p in by_cpu), reverse=True))
    by_mem = listing.refresh(SORT_MEMORY)
    check("memory sort puts the biggest process first",
          by_mem[0].name == "ram-hog")
    check("memory sort is descending",
          [p.memory_mb for p in by_mem]
          == sorted((p.memory_mb for p in by_mem), reverse=True))
    check("an unknown sort key falls back to CPU",
          listing.refresh("bogus")[0].name == "hungry")

    # -- top-N limit -------------------------------------------------------
    limited = TopProcesses(limit=2, fetch=lambda: make_rows())
    check("only the top N processes are returned",
          len(limited.refresh(SORT_CPU)) == 2
          and limited.refresh(SORT_CPU)[0].name == "hungry")

    # -- caching / throttling ----------------------------------------------
    calls = {"n": 0}
    clock = {"now": 1000.0}

    def counting_fetch():
        calls["n"] += 1
        return make_rows()

    cached = TopProcesses(fetch=counting_fetch,
                          now=lambda: clock["now"])
    cached.refresh()
    check("first refresh enumerates once", calls["n"] == 1)
    cached.refresh()
    check("second refresh inside the window does not re-enumerate",
          calls["n"] == 1)
    clock["now"] += PROCESS_REFRESH_SECONDS - 0.1
    cached.refresh()
    check("still cached just before the window ends", calls["n"] == 1)
    clock["now"] += 0.2
    cached.refresh()
    check("refresh after the window re-enumerates", calls["n"] == 2)
    check("total_count reports the enumerated processes",
          cached.total_count == 4)
    check("refresh duration is recorded",
          cached.last_refresh_ms is not None
          and cached.last_refresh_ms >= 0.0)
    check("refresh interval is 5 seconds",
          PROCESS_REFRESH_SECONDS == 5.0)

    # -- real enumeration ---------------------------------------------------
    real = TopProcesses()
    started = time.monotonic()
    rows = real.refresh(SORT_CPU)
    elapsed_ms = (time.monotonic() - started) * 1000.0
    check("real enumeration finds processes",
          len(rows) > 0 and real.total_count >= len(rows))
    check("real enumeration finds this test process",
          any("python" in p.name.lower() for p in real._cached))
    check("real enumeration is fast enough for a 5 s cadence",
          elapsed_ms < 2000.0)
    print(f"      (real enumeration: {real.total_count} processes, "
          f"{elapsed_ms:.0f} ms)")
    check("real rows have sane values",
          all(p.cpu_percent >= 0.0 and p.memory_mb >= 0.0
              for p in rows))

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
