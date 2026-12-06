"""Headless tests for Raven Monitor chart windows (app.py).

Covers the chart time windows (1 / 5 / 30 minutes), the
downsampling that keeps long windows cheap to draw, the hard
bound on history (so a 30-minute window cannot grow memory
without limit), and the frame-time chart's place in the chart
lists. No display needed — only the pure helpers and constants
are used. Run with:

    python3 tests/test_charts.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
from collections import deque

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.app import (
    CHARTS,
    DEFAULT_HISTORY_SECONDS,
    MAX_CHART_POINTS,
    MAX_HISTORY_SAMPLES,
    MAX_HISTORY_SECONDS,
    RavenMonitorApp,
)
from raven_monitor.settings import FPS_CARD_KEYS, FPS_CHART_KEYS

PASSED = 0
SKIPPED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def skip(name):
    global SKIPPED
    SKIPPED += 1
    print(f"  skip — {name} (no display)")


def main():
    downsample = RavenMonitorApp._downsample

    # -- windows and bounds --------------------------------------------
    check("default window is 60s", DEFAULT_HISTORY_SECONDS == 60)
    check("longest window is 30 minutes",
          MAX_HISTORY_SECONDS == 1800)
    check("history is hard-bounded to the longest window",
          MAX_HISTORY_SAMPLES == 1802)
    check("charts draw at most 300 points per line",
          MAX_CHART_POINTS == 300)

    # -- the frame-time chart and card are in the key lists --------------
    check("FPS card keys include the 0.1% low card",
          "fps_low01" in FPS_CARD_KEYS)
    check("FPS chart keys include the frame-time chart",
          "frame_time_ms" in FPS_CHART_KEYS)

    # On Linux (this VM) the FPS and frame-time charts are gated
    # out of CHARTS entirely, exactly like the FPS chart was.
    import platform
    if platform.system() != "Windows":
        keys = [c[0] for c in CHARTS]
        check("Linux: no FPS chart", "fps_current" not in keys)
        check("Linux: no frame-time chart",
              "frame_time_ms" not in keys)

    # -- downsampling -------------------------------------------------------
    short = [(float(i), float(i)) for i in range(10)]
    check("a short list is unchanged",
          downsample(short, 300) == short)
    check("an empty list stays empty", downsample([], 300) == [])
    check("a single point stays a single point",
          downsample([(0.0, 5.0)], 300) == [(0.0, 5.0)])
    long_list = [(float(i), float(i)) for i in range(1800)]
    thinned = downsample(long_list, 300)
    check("1800 points thin to at most 300",
          len(thinned) == 300)
    check("thinned points stay in time order",
          all(thinned[i][0] < thinned[i + 1][0]
              for i in range(len(thinned) - 1)))
    check("thinning keeps the last point of each bucket",
          thinned[0] == (5.0, 5.0)
          and thinned[-1] == (1799.0, 1799.0))
    huge = [(float(i), float(i % 7)) for i in range(100_000)]
    check("100000 points still thin to 300",
          len(downsample(huge, 300)) == 300)
    # A stutter spike mid-bucket: the ordinary rule (last point)
    # can hide it, the frame-time rule (bucket maximum) keeps it.
    # With 600 points thinned to 300, buckets are pairs — the spike
    # sits at index 300, first in its pair, so the last-point rule
    # drops it.
    spiky = [(float(i), 16.7) for i in range(600)]
    spiky[300] = (300.0, 120.0)  # one huge frame, first in its pair
    ordinary = downsample(spiky, 300)
    check("ordinary thinning can hide a mid-bucket spike",
          all(y == 16.7 for _x, y in ordinary))
    kept = downsample(spiky, 300, keep_max=True)
    check("frame-time thinning keeps the spike",
          any(y == 120.0 for _x, y in kept))
    check("frame-time thinning still caps at 300",
          len(kept) == 300)

    # -- history bound, as the app constructs it ------------------------------
    times: deque = deque(maxlen=MAX_HISTORY_SAMPLES)
    history: deque = deque(maxlen=MAX_HISTORY_SAMPLES)
    for i in range(5000):
        times.append(float(i))
        history.append(float(i % 100))
    check("5000 ticks: history holds only the longest window",
          len(times) == MAX_HISTORY_SAMPLES
          and len(history) == MAX_HISTORY_SAMPLES)
    check("5000 ticks: the oldest kept tick is the window start",
          times[0] == 5000 - MAX_HISTORY_SAMPLES)

    # -- chart rebuild must not leak Tk images (v1.3.1) ----------------
    # Every Customise-view toggle rebuilds the chart figure. Destroying
    # the canvas widget and plt.close(fig) used to leave the canvas's
    # Tk photo image (plus its figure and cached Agg renderer) behind
    # — matplotlib keeps discarded canvases alive via a root <Destroy>
    # binding — leaking ~13 MB per toggle with no plateau. The rebuild
    # must now dispose the old canvas, so the Tk image count stays
    # flat and the charts keep rendering. Needs a display; skipped
    # without one.
    try:
        import tkinter as tk
        _root = tk.Tk()
    except Exception:
        skip("chart rebuild leak check")
    else:
        _root.withdraw()
        _app = RavenMonitorApp(_root)
        _root.update()
        # Count, not names: the live canvas legitimately replaces its
        # own photo image when it resizes (a new name, old one freed),
        # so the set of names can churn while the count stays flat.
        _images_before = len(_root.tk.call("image", "names"))
        _old = _app.canvas
        for _ in range(5):
            _app._rebuild_charts()
            _root.update()
        _images_after = len(_root.tk.call("image", "names"))
        check("rebuilds add no Tk images",
              _images_after == _images_before)
        check("disposed canvas drops its figure",
              getattr(_old, "figure", None) is None)
        check("disposed canvas drops its photo image",
              getattr(_old, "_tkphoto", None) is None)
        check("disposed canvas drops its Agg renderer",
              getattr(_old, "renderer", None) is None)
        check("charts still render after rebuilds",
              len(_app.axes) == len(_app._visible_chart_keys)
              and _app.canvas is not None)
        _app.on_close()

    if SKIPPED:
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
    else:
        print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
