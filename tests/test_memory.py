"""Memory tests for Raven Monitor (v2.2.0 lazy-charts pass).

Covers the lazy chart construction that keeps the app's memory
down: matplotlib (~40 MB with numpy) is only imported and the
chart figure (~13 MB) only created the first time the user
actually looks at the charts, instead of at startup.

- matplotlib / numpy are not imported at construction and the
  charts are not built; ticks and a theme switch do not build
  them either;
- the charts build on first view — sidebar nav, scrolling to the
  bottom of the page, mouse wheel, scrollbar, and a tick when the
  whole page fits — and history collected before the build is
  drawn;
- hiding every chart shows the placeholder without importing
  matplotlib, and re-showing builds on the next view;
- a theme switch after the build rebuilds the figure; _rebuild_charts
  is a no-op before the first build.

Run with:

    python3 tests/test_memory.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
The display tests need a screen (they run under Xvfb in this
repo's checks). When no display is available they are skipped
with a note — the headless checks still run.
"""

from __future__ import annotations

import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor import app as app_mod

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


def _cancel_pending_tick(app, root):
    """Stop the tick _tick() scheduled for 1 s later."""
    if getattr(app, "_after_id", None) is not None:
        try:
            root.after_cancel(app._after_id)
        except Exception:
            pass
        app._after_id = None


def main():
    # -- headless: importing the app must not import matplotlib ----
    check("importing the app does not import matplotlib",
          "matplotlib" not in sys.modules)
    check("importing the app does not import numpy",
          "numpy" not in sys.modules)

    # -- display tests (need a screen; skip without one) -----------
    try:
        import tkinter as tk

        root = tk.Tk()
    except Exception:
        skip("charts unbuilt at construction")
        skip("ticks do not build the charts")
        skip("rebuild is a no-op before the first build")
        skip("theme switch does not build the charts")
        skip("hiding every chart needs no matplotlib")
        skip("sidebar nav builds the charts")
        skip("scrolling to the bottom builds the charts")
        skip("mouse wheel builds the charts at the bottom")
        skip("scrollbar builds the charts at the bottom")
        skip("a tick builds the charts when the page fits")
        skip("theme switch after the build rebuilds them")
        skip("matplotlib loader caches its import")
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
        return

    try:
        # -- lazy at construction ----------------------------------
        app = app_mod.RavenMonitorApp(root)
        root.update()
        check("charts are not built at construction",
              not app._charts_built
              and app.canvas is None
              and app.fig is None
              and app._canvas_widget is None)
        check("matplotlib is still not imported after construction",
              "matplotlib" not in sys.modules
              and "numpy" not in sys.modules)
        check("construction tick marked the charts stale, not built",
              app._chart_stale and app._chart_bg is None)

        # -- ticks do not build them -------------------------------
        app._tick()
        _cancel_pending_tick(app, root)
        root.update()
        app._tick()
        _cancel_pending_tick(app, root)
        root.update()
        check("ticks do not build the charts",
              not app._charts_built and app.canvas is None
              and "matplotlib" not in sys.modules)

        # -- rebuild is a no-op before the first build -------------
        app._rebuild_charts()
        root.update()
        check("rebuild before the first build changes nothing",
              not app._charts_built and app.canvas is None
              and "matplotlib" not in sys.modules)

        # -- a theme switch does not build them ---------------------
        app._apply_theme("Sky")
        root.update()
        check("theme switch does not build the charts",
              not app._charts_built and app.canvas is None
              and "matplotlib" not in sys.modules)
        app._apply_theme("Graphite")
        root.update()

        # -- hiding every chart needs no matplotlib -----------------
        chart_keys = [key for key, *_ in app_mod.CHARTS]
        for key in chart_keys:
            app._visibility[key] = False
        app._apply_visibility(save=False)
        root.update()
        check("hiding every chart leaves no visible charts",
              app._visible_chart_keys == ())
        check("hiding every chart does not build them",
              not app._ensure_charts()
              and "matplotlib" not in sys.modules)
        root.update()
        check("placeholder shows while every chart is hidden",
              app._charts_placeholder.winfo_ismapped())
        for key in chart_keys:
            app._visibility[key] = True
        app._apply_visibility(save=False)
        root.update()
        check("re-showing the charts hides the placeholder again",
              not app._charts_placeholder.winfo_ismapped())
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    # One fresh app per first-view trigger, so each proves the
    # build happens through that path alone.
    def _fresh_app():
        _root = tk.Tk()
        _app = app_mod.RavenMonitorApp(_root)
        _root.update()
        assert not _app._charts_built
        return _root, _app

    def _close(_root, _app):
        _cancel_pending_tick(_app, _root)
        try:
            _root.destroy()
        except Exception:
            pass

    # -- sidebar nav builds them -----------------------------------
    root, app = _fresh_app()
    try:
        app._nav_charts()
        root.update()
        check("sidebar Charts nav builds the charts",
              app._charts_built and app.canvas is not None
              and app.fig is not None)
        check("history from before the build is drawn",
              len(app.lines["cpu_percent"].get_xdata()) > 0)
    finally:
        _close(root, app)

    # -- scrolling to the bottom builds them ------------------------
    root, app = _fresh_app()
    try:
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        app._redraw_stale_charts()
        check("scrolling to the bottom builds the charts",
              app._charts_built and app.canvas is not None)
        check("scrolling to the bottom paints them",
              not app._chart_stale and app._chart_bg is not None)
    finally:
        _close(root, app)

    # -- mouse wheel builds them at the bottom ----------------------
    root, app = _fresh_app()
    try:
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        app._on_mousewheel(SimpleNamespace(num=5))
        check("mouse wheel builds the charts at the bottom",
              app._charts_built and app.canvas is not None)
    finally:
        _close(root, app)

    # -- scrollbar builds them at the bottom ------------------------
    root, app = _fresh_app()
    try:
        app._on_scrollbar("moveto", "1.0")
        root.update()
        check("scrollbar builds the charts at the bottom",
              app._charts_built and app.canvas is not None)
    finally:
        _close(root, app)

    # -- a tick builds them when the whole page fits ----------------
    root, app = _fresh_app()
    try:
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        check("scrolled to the bottom counts as the bottom",
              app._scrolled_to_bottom())
        app._tick()
        _cancel_pending_tick(app, root)
        root.update()
        check("a tick at the bottom builds the charts",
              app._charts_built and app.canvas is not None)
    finally:
        _close(root, app)

    # -- theme switch after the build rebuilds them -----------------
    root, app = _fresh_app()
    try:
        app._ensure_charts()
        old_canvas = app.canvas
        old_lines = dict(app.lines)
        app._apply_theme("Sky")
        root.update()
        check("theme switch after the build rebuilds the figure",
              app.canvas is not None and app.canvas is not old_canvas
              and app.lines and set(app.lines) == set(old_lines))
        app._apply_theme("Graphite")
        root.update()
        check("switching back keeps the charts built",
              app._charts_built and app.canvas is not None)
    finally:
        _close(root, app)

    # -- the matplotlib loader caches its import --------------------
    first = app_mod._load_matplotlib()
    second = app_mod._load_matplotlib()
    check("matplotlib loader returns the same modules twice",
          all(a is b for a, b in zip(first, second))
          and first[0] is not None)
    check("matplotlib is imported by now, only on first view",
          "matplotlib" in sys.modules)

    print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")


if __name__ == "__main__":
    main()
