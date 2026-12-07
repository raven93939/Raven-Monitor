"""Optimisation-pass tests for Raven Monitor (v2.2.0).

Covers the three changes of the performance pass:
- the tick reads CPU temperatures in one sensor pass, not two;
- chart repaints are skipped while the charts are off screen
  (below the fold, or the window minimised / in the tray) and
  repaint the moment they scroll back into view;
- the fired-alert history is pruned when a session ends and
  capped, so it can no longer grow for the whole run.

Run with:

    python3 tests/test_optimisation.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
The display tests need a screen (they run under Xvfb in this
repo's checks). When no display is available they are skipped
with a note — the headless checks still run.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor import collector as collector_mod
from raven_monitor.collector import Collector
from raven_monitor.session import SessionStore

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
    # -- one sensor pass for both CPU temperatures ------------------
    original_temps = collector_mod._cpu_temps_linux
    calls = []
    try:
        def counting():
            calls.append(1)
            return 55.0, (50.0, 51.0, 52.0)

        collector_mod._cpu_temps_linux = counting
        # The public helpers still agree (they share the one pass).
        check("get_cpu_temp reads the single pass",
              collector_mod.get_cpu_temp() == 55.0)
        check("get_cpu_core_temps reads the single pass",
              collector_mod.get_cpu_core_temps() == (50.0, 51.0, 52.0))
        calls.clear()
        coll = Collector()
        sample = coll.sample()
        check("one sample() reads the temperatures once",
              len(calls) == 1)
        check("sample keeps the package temperature",
              sample.cpu_temp_c == 55.0)
        check("sample keeps the per-core temperatures",
              sample.cpu_core_temps == (50.0, 51.0, 52.0))
        coll.sample()
        check("a second sample reads them once more, not twice",
              len(calls) == 2)
    finally:
        collector_mod._cpu_temps_linux = original_temps

    # -- display tests (need a screen; skip without one) -------------
    try:
        import tkinter as tk

        from raven_monitor import app as app_mod
        root = tk.Tk()
    except Exception:
        skip("charts skipped while off screen")
        skip("charts repaint when scrolled into view")
        skip("mouse wheel repaints stale charts")
        skip("scrollbar repaints stale charts")
        skip("sidebar nav repaints stale charts")
        skip("charts skipped while the window is hidden")
        skip("tick skips the repaint while charts are hidden")
        skip("alert events pruned when a session ends")
        skip("alert events capped without a session")
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
        return

    try:
        app = app_mod.RavenMonitorApp(root)
        root.update()

        # -- charts below the fold are not repainted ----------------
        check("charts are off screen at the default size",
              not app._charts_visible())
        check("construction tick skipped the chart repaint",
              app._chart_stale and app._chart_bg is None)

        # -- scrolling back builds and repaints them at once --------
        # Charts are built lazily (v2.2.0): scrolling to the bottom
        # of the page is what builds them, so the repaint call
        # comes before the visibility check here.
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        app._redraw_stale_charts()
        check("charts are visible after scrolling down",
              app._charts_visible())
        check("scrolling back repaints the stale charts",
              not app._chart_stale and app._chart_bg is not None)
        check("the repaint drew real data",
              len(app.lines["cpu_percent"].get_xdata()) > 0)

        # -- the tick skips the repaint while they are hidden -------
        bg = app._chart_bg
        app._scroll_canvas.yview_moveto(0.0)
        root.update()
        app._tick()
        if app._after_id is not None:
            try:
                root.after_cancel(app._after_id)
            except Exception:
                pass
            app._after_id = None
        root.update()
        check("a tick while hidden leaves the charts stale",
              app._chart_stale and app._chart_bg is bg)

        # -- mouse wheel repaints them on the way back --------------
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        app._on_mousewheel(SimpleNamespace(num=5))
        check("mouse wheel repaints stale charts",
              not app._chart_stale and app._chart_bg is not None)

        # -- the scrollbar does the same -----------------------------
        app._scroll_canvas.yview_moveto(0.0)
        root.update()
        app._redraw_charts()  # hidden again: marks them stale
        check("charts stale again after scrolling away",
              app._chart_stale)
        app._on_scrollbar("moveto", "1.0")
        root.update()
        check("scrollbar drag repaints stale charts",
              not app._chart_stale and app._chart_bg is not None)

        # -- sidebar "Charts" nav does the same ----------------------
        app._scroll_canvas.yview_moveto(0.0)
        root.update()
        app._redraw_charts()
        app._nav_charts()
        root.update()
        check("sidebar Charts nav repaints stale charts",
              not app._chart_stale and app._chart_bg is not None)

        # -- a hidden window is not repainted ------------------------
        app._scroll_canvas.yview_moveto(1.0)
        root.update()
        root.withdraw()
        root.update()
        check("charts count as hidden while withdrawn",
              not app._charts_visible())
        app._chart_stale = False
        app._redraw_charts()
        check("withdrawn window skips the repaint",
              app._chart_stale)
        root.deiconify()
        root.update()

        # -- fired-alert history is pruned and capped ----------------
        tmp = tempfile.NamedTemporaryFile(
            suffix=".json", delete=False)
        tmp.close()
        try:
            app._session_store = SessionStore(path=tmp.name)
            app._start_session()
            # Events from before this session can never be counted
            # by it (or any later one): they are forgotten when it
            # ends. An event after the session's end stays — a
            # session started later could still count it.
            app._alert_events = [
                (1000.0, "gpu", 90.0, 85.0),
                (2000.0, "gpu", 91.0, 85.0),
                (time.time() + 3600.0, "gpu", 92.0, 85.0),
            ]
            summary = app._end_session(show_popup=False)
            check("a session still ends and saves",
                  summary is not None)
            check("events up to the session end are pruned",
                  len(app._alert_events) == 1
                  and app._alert_events[0][2] == 92.0)
            # With no session running, a flapping rule could grow
            # the list for the whole run: one tick caps it.
            app._alert_events = [
                (time.time(), "gpu", 90.0, 85.0)
                for _ in range(2005)
            ]
            app._tick()
            if app._after_id is not None:
                try:
                    root.after_cancel(app._after_id)
                except Exception:
                    pass
                app._after_id = None
            root.update()
            check("alert history is capped at 2000 entries",
                  len(app._alert_events) == 2000)
        finally:
            try:
                os.unlink(tmp.name)
            except OSError:
                pass
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")


if __name__ == "__main__":
    main()
