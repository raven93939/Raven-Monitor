"""Left navigation sidebar tests for Raven Monitor (app.py).

The sidebar is modelled on the CTRL+Z app John liked (dark
sidebar, small caps section headers, icon + label rows,
Settings pinned at the bottom) but in this app's own Graphite
theme. What is locked in here:

1. Structure. The sidebar exists next to the main content,
   with sections MONITOR / TRACKING / TOOLS / SYSTEM and one
   button per real feature — Overview, Charts, Top Processes,
   Sessions, Overlay, Mini Mode, Benchmark, Alerts, Customise
   view, Settings — plus FPS Tracking and Steam Games on
   Windows only (they are omitted on Linux, like the FPS row,
   so there is never a dead menu item).
2. Navigation. Overview scrolls to the top, Charts scrolls
   to the charts, Customise view opens the view panel, and
   every other item opens the existing dialog or toggles the
   existing feature.
3. Width rule. The sidebar follows the window width —
   expanded (200 px) at >= 1300 px, an icon rail (56 px) at
   1150-1299 px, hidden below 1150 px — because the longest
   card value (225 px at 14 pt bold) needs its card to stay
   wide. The ☰ button in the header overrides the rule for
   the session.
4. No regressions. The cards still fit at 1400 (expanded)
   and 1180 (rail) with a mapped window, and at 1024 the
   sidebar hides so the fit is no worse than the pre-sidebar
   baseline (measured -11 px on the disk card on this VM —
   a pre-existing marginal fit, not a sidebar regression).

Needs a display; skipped without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_sidebar.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


# Longest realistic value per card (same worst cases as
# test_cards_layout.py — the disk value is the widest).
LONGEST_VALUES = {
    "cpu": "100.0 %", "cpu_temp": "100 °C", "cpu_clock": "4.60 GHz",
    "cpu_cores": "avg 100% · max 100%",
    "cpu_core_temp": "100 °C (max)",
    "ram": "15.90 / 16.0 GB (99 %)", "gpu": "100.0 %",
    "gpu_temp": "100 °C", "gpu_hotspot": "100 °C",
    "gpu_vram": "8.00 / 8.0 GB", "gpu_clock": "2.80 GHz",
    "gpu_power": "999 W", "gpu_fan": "100 %",
    "disk": "17.00 MB/s / 221.2 KB/s",
    "net": "999.9 KB/s / 999.9 KB/s",
    "fps_now": "240 FPS", "fps_avg": "240 FPS", "fps_low": "240 FPS",
    "fps_low01": "240 FPS", "fps_frame": "99.9 ms",
}

import raven_monitor.app as app_mod  # noqa: E402
from raven_monitor.collector import Sample  # noqa: E402
from raven_monitor.fps import FPS_SUPPORTED  # noqa: E402


def _full_sample() -> Sample:
    """A sample where every card has a real value: no N/A notes."""
    return Sample(
        timestamp=1000.0, cpu_percent=33.0, cpu_temp_c=59.0,
        cpu_freq_mhz=4090.0, ram_percent=52.0, ram_used_gb=8.4,
        ram_total_gb=16.0, gpu_temp_c=73.0, gpu_util_percent=85.6,
        gpu_mem_used_mb=5300, gpu_mem_total_mb=8192,
        gpu_clock_mhz=2520, gpu_power_w=134.0, gpu_fan_percent=57,
        gpu_vendor="NVIDIA", disk_read_bps=2_000_000.0,
        disk_write_bps=390_600.0, net_down_bps=117_200.0,
        net_up_bps=29_300.0, uptime_seconds=3600.0,
        cpu_per_core=(50.0, 41.0, 30.0, 20.0),
        cpu_core_temps=(63.0, 60.0, 58.0, 57.0),
        gpu_hotspot_c=80.0)


# -- headless: the width rule itself --------------------------------------
# (The thresholds are what keep the longest card values fitting;
# the live behaviour is asserted on the widgets below.)

check("sidebar is 200 px expanded, 56 px as a rail",
      app_mod.SIDEBAR_WIDTH == 200
      and app_mod.SIDEBAR_RAIL_WIDTH == 56)
check("expand threshold is above the rail threshold",
      app_mod.SIDEBAR_EXPAND_MIN_WIDTH == 1300
      and app_mod.SIDEBAR_RAIL_MIN_WIDTH == 1150)

# -- display: live widgets -------------------------------------------------
# A mapped window (deiconified, not withdrawn): the old tests
# run withdrawn, where geometry changes do not reflow the
# layout and widths measure stale — the sidebar's width rule
# only shows up in a real mapped window.

try:
    import tkinter as tk  # noqa: E402
    _root = tk.Tk()
except Exception:
    _root = None

if _root is None:
    skip("sidebar exists next to the main content")
    skip("sidebar has the expected sections and items")
    skip("FPS items exist only on Windows")
    skip("no bottom-bar button duplicates a sidebar item")
    skip("bottom bars keep only controls with no sidebar home")
    skip("Overview is the active item at launch")
    skip("sidebar follows the window width (expanded/rail/hidden)")
    skip("Overview click scrolls to the top")
    skip("Charts click scrolls to the charts")
    skip("Sessions click opens the session history")
    skip("Settings click opens Settings")
    skip("Processes click opens the processes window")
    skip("Alerts click opens the alert rules window")
    skip("Overlay click opens and closes the overlay")
    skip("Mini Mode click opens and closes the strip")
    skip("Customise view click opens the view panel")
    skip("☰ toggle collapses to the rail and back")
    skip("longest values fit at 1400 (sidebar expanded)")
    skip("longest values fit at 1180 (sidebar is a rail)")
    skip("sidebar hides at 1024 and the fit is no worse than before")
    skip("theme rebuild keeps the sidebar")
else:
    _root.geometry("1400x980")
    _root.deiconify()
    _app = app_mod.RavenMonitorApp(_root)
    _root.update()
    _app._update_cards(_full_sample())
    _root.update_idletasks()

    def _toplevels():
        return [w for w in _root.winfo_children()
                if isinstance(w, tk.Toplevel)]

    def _close_toplevels():
        for w in _toplevels():
            try:
                w.destroy()
            except Exception:
                pass
        _root.update()

    check("sidebar exists next to the main content",
          _app._body_frame is not None
          and _app._sidebar_frame is not None
          and _app._right_frame is not None
          and _app._sidebar_frame.master is _app._body_frame
          and _app._right_frame.master is _app._body_frame)
    check("default window is 1400x980 so the sidebar shows expanded",
          _root.winfo_width() == 1400
          and _app._sidebar_mode == "expanded"
          and _app._sidebar_frame.winfo_width() == 200)

    _labels = {k: v["label"]
               for k, v in _app._sidebar_items.items()}
    _expected = {"overview": "Overview", "charts": "Charts",
                 "processes": "Top Processes",
                 "sessions": "Sessions", "overlay": "Overlay",
                 "mini": "Mini Mode", "benchmark": "Benchmark",
                 "alerts": "Alerts",
                 "customise": "Customise view",
                 "settings": "Settings"}
    if FPS_SUPPORTED:
        _expected["fps"] = "FPS Tracking"
        _expected["games"] = "Steam Games"
    check("sidebar has the expected sections and items",
          _labels == _expected)
    check("FPS items exist only on Windows",
          ("fps" in _labels) == FPS_SUPPORTED
          and ("games" in _labels) == FPS_SUPPORTED)

    # Navigation lives in the sidebar alone: no bottom-bar
    # button may duplicate a sidebar action. The old bottom
    # buttons were Sessions, Settings, Overlay, Mini Mode,
    # Processes and (Windows-only) Games; the bottom bars now
    # keep only the controls with no sidebar home — Pause,
    # Clear history, Start session, Sensor details (plus the
    # FPS entry / Detect / Browse / Start row on Windows).
    def _bottom_button_texts(widget):
        out = []

        def walk(w):
            for child in w.winfo_children():
                if child.winfo_class() == "TButton":
                    out.append(str(child.cget("text")))
                walk(child)

        walk(widget)
        return out

    _bottom_texts = set(_bottom_button_texts(_app._bottom_frame))
    _duplicated = {"Sessions", "Settings", "Overlay", "Mini Mode",
                   "Processes", "Games"}
    check("no bottom-bar button duplicates a sidebar item",
          not (_bottom_texts & _duplicated)
          and "Top Processes" not in _bottom_texts)
    check("bottom bars keep only controls with no sidebar home",
          _bottom_texts ==
          {"Pause", "Clear history", "Start session",
           "Sensor details"}
          | ({"Detect", "Browse...", "Start FPS tracking"}
             if FPS_SUPPORTED else set()))
    _section_texts = [s["header"].cget("text")
                      for s in _app._sidebar_sections]
    check("sidebar sections are MONITOR / TRACKING / TOOLS / SYSTEM",
          _section_texts == ["MONITOR", "TRACKING", "TOOLS", "SYSTEM"])
    check("Overview is the active item at launch",
          _app._sidebar_active == "overview"
          and str(_app._sidebar_items["overview"]["btn"].cget("fg"))
          == app_mod.ACCENT)
    _header_btns = [w for w in _app._header_frame.winfo_children()
                    if w.winfo_class() == "Button"
                    and str(w.cget("text")) == "☰"]
    check("header has a ☰ button to toggle the sidebar",
          len(_header_btns) == 1)

    # Width rule, driven by real resizes of the mapped window.
    _root.geometry("1180x980")
    _root.update()
    check("sidebar becomes a 56 px rail at 1180",
          _app._sidebar_mode == "rail"
          and _app._sidebar_frame.winfo_width() == 56
          and str(_app._sidebar_brand.cget("text")) == "R")
    _root.geometry("1400x980")
    _root.update()
    check("sidebar expands again at 1400",
          _app._sidebar_mode == "expanded"
          and _app._sidebar_frame.winfo_width() == 200
          and str(_app._sidebar_brand.cget("text")) == "Raven Monitor")
    _root.geometry("1024x768")
    _root.update()
    check("sidebar hides below 1150 px",
          _app._sidebar_mode == "hidden"
          and not _app._sidebar_frame.winfo_ismapped())
    _root.geometry("1400x980")
    _root.update()
    check("sidebar comes back when the window widens again",
          _app._sidebar_mode == "expanded"
          and _app._sidebar_frame.winfo_ismapped())

    # Navigation: Overview / Charts move the page and mark
    # the active view; the rest open the existing dialogs.
    _app._nav_charts()
    _root.update_idletasks()
    check("Charts click scrolls to the charts",
          _app._sidebar_active == "charts"
          and _app._scroll_canvas.yview()[0] > 0)
    _app._nav_overview()
    _root.update_idletasks()
    check("Overview click scrolls to the top",
          _app._sidebar_active == "overview"
          and _app._scroll_canvas.yview()[0] == 0.0)
    _app._sidebar_items["sessions"]["btn"].invoke()
    _root.update()
    check("Sessions click opens the session history",
          len(_toplevels()) == 1)
    _close_toplevels()
    _app._sidebar_items["settings"]["btn"].invoke()
    _root.update()
    check("Settings click opens Settings",
          len(_toplevels()) == 1)
    _close_toplevels()
    _app._sidebar_items["processes"]["btn"].invoke()
    _root.update()
    check("Processes click opens the processes window",
          len(_toplevels()) == 1)
    _close_toplevels()
    _app._sidebar_items["alerts"]["btn"].invoke()
    _root.update()
    check("Alerts click opens the alert rules window",
          len(_toplevels()) == 1)
    _close_toplevels()
    _app._sidebar_items["overlay"]["btn"].invoke()
    _root.update()
    check("Overlay click opens the overlay",
          _app._overlay_window is not None)
    _app._sidebar_items["overlay"]["btn"].invoke()
    _root.update()
    check("Overlay click again closes the overlay",
          _app._overlay_window is None)
    _app._sidebar_items["mini"]["btn"].invoke()
    _root.update()
    check("Mini Mode click opens the strip",
          _app._mini_window is not None)
    _app._sidebar_items["mini"]["btn"].invoke()
    _root.update()
    check("Mini Mode click again closes the strip",
          _app._mini_window is None)
    if _app._view_expanded:
        _app._toggle_view_panel()
        _root.update_idletasks()
    _app._sidebar_items["customise"]["btn"].invoke()
    _root.update_idletasks()
    check("Customise view click opens the view panel",
          _app._view_expanded)

    # Manual toggle: the ☰ button (and the sidebar's own
    # Collapse button) flip expanded <-> rail, and resizing
    # leaves a manual choice alone.
    _app._toggle_sidebar()
    _root.update()
    check("☰ toggle collapses to the rail",
          _app._sidebar_mode == "rail"
          and _app._sidebar_frame.winfo_width() == 56)
    _root.geometry("1280x800")
    _root.update()
    check("a manual collapse survives a resize",
          _app._sidebar_mode == "rail")
    _app._toggle_sidebar()
    _root.update()
    check("☰ toggle again expands the sidebar",
          _app._sidebar_mode == "expanded"
          and _app._sidebar_frame.winfo_width() == 200)
    _app._sidebar_manual = False
    _root.geometry("1400x980")
    _root.update()

    def _longest_values_fit():
        """Worst row slack at the current size (mapped window).

        A row holds its label on the left and its value on the
        right, so the slack is the row width less both labels'
        requested widths and the row padding (12 px each side).
        The RAM row is the donut panel: its value is the caption
        under the donut, measured the same way.
        """
        for _key, _value in LONGEST_VALUES.items():
            if _key in _app._card_vars:
                _app._card_vars[_key].set(_value)
        _root.update_idletasks()
        _worst = None
        for _key, _frame in _app._card_frames.items():
            if _key == "ram":
                _value_label = _frame.winfo_children()[1]
                _slack = (_frame.winfo_width() - 24
                          - _value_label.winfo_reqwidth())
            else:
                _top = _frame.winfo_children()[0]
                _title, _value_label = _top.winfo_children()[:2]
                _slack = (_frame.winfo_width() - 24
                          - _title.winfo_reqwidth()
                          - _value_label.winfo_reqwidth())
            if _worst is None or _slack < _worst:
                _worst = _slack
        return _worst

    _root.geometry("1400x980")
    _root.update()
    check("longest values fit at 1400 (sidebar expanded)",
          _longest_values_fit() >= 0)
    _root.geometry("1180x980")
    _root.update()
    check("longest values fit at 1180 (sidebar is a rail)",
          _longest_values_fit() >= 0)
    _root.geometry("1024x768")
    _root.update()
    check("sidebar hides at 1024 and the fit is no worse than before",
          _app._sidebar_mode == "hidden"
          and _longest_values_fit() >= -12)

    # A theme switch rebuilds the whole main window: the
    # sidebar must survive it, in the right mode, still working.
    _root.geometry("1400x980")
    _root.update()
    _app._apply_theme("Sky")
    _root.update()
    check("theme rebuild keeps the sidebar",
          _app._sidebar_frame is not None
          and _app._sidebar_mode == "expanded"
          and _app._sidebar_frame.winfo_width() == 200
          and set(_app._sidebar_items)
          == set(_expected)
          and _app._sidebar_active == "overview")
    _app._apply_theme("Graphite")
    _root.update()
    check("switching back to Graphite keeps the sidebar",
          _app._sidebar_frame is not None
          and _app._sidebar_mode == "expanded")
    _root.destroy()

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
