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
    # the canvas widget used to leave the canvas's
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
        # Charts are built lazily (v2.2.0): build them explicitly
        # before exercising the rebuild path.
        _app._ensure_charts()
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
        # Rebuilds must not leave stale canvas widgets behind
        # (v2.0.0): cancelling matplotlib's pending idle draw
        # from the wrong widget once left the old canvas's
        # destroy failing with "can't delete Tcl command", so
        # the dead widget stayed in the tree, swallowed by the
        # rebuild's try/except — and on_close() then crashed.
        check("rebuilds leave exactly one chart canvas widget",
              len([w for w in _app._scroll_inner.winfo_children()
                   if w.winfo_class() == "Canvas"]) == 1)
        # Fills are reused across ticks (v2.0.0): _redraw_charts
        # rewrites the vertices of the two PolyCollections created
        # in _rebuild_charts instead of removing and recreating
        # them with fill_between every tick (~5 ms/tick of object
        # churn for the pixel-identical picture). _redraw_charts
        # skips the repaint while the charts are off screen
        # (v2.2.0) — and this root is withdrawn, so nothing would
        # draw at all: show the window and scroll the charts into
        # view before checking what a redraw actually does.
        _root.deiconify()
        _app._scroll_canvas.yview_moveto(1.0)
        _root.update()
        _fills_before = {k: list(v) for k, v in _app.fills.items()}
        _app.times.append(1000.0)
        _app.times.append(1001.0)
        for _key in _app.history:
            _app.history[_key].append(20.0)
            _app.history[_key].append(25.0)
        _app._redraw_charts()
        _app._redraw_charts()
        check("fills are the same objects across redraws",
              all(_app.fills[k][i] is _fills_before[k][i]
                  for k in _fills_before for i in range(2)))
        check("fills are visible once points exist",
              all(f.get_visible() for k in _app.fills
                  for f in _app.fills[k]))
        # A Configure event at the same size must not invalidate
        # the cached chart background (v2.0.0): the startup layout
        # flurry used to force a ~150 ms full draw per event, and
        # _redraw_charts itself re-checks the figure size.
        _bg = _app._chart_bg
        check("a background is cached after redraws", _bg is not None)
        _app._on_chart_canvas_configure(None)
        check("same-size Configure keeps the cached background",
              _app._chart_bg is _bg)
        _root.update()
        check("background survives the queued idle repaint",
              _app._chart_bg is _bg)
        _app.on_close()

    if SKIPPED:
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
    else:
        print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
