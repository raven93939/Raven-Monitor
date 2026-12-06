"""Display tests for Raven Monitor dialog windows (app.py).

Several fixed-size dialogs used to squeeze their buttons to
nothing when the content was taller than the window: the body
was packed with expand=True and the buttons after it, so Tk
shrank the buttons to 1 px high. Settings lost its whole Overlay
group and its Close button; a session summary with 3+ advice
items lost Share and Close; Compare lost Close; Sensor details
cut off the lowest cores; the alert-rules list lost its buttons
with 7+ rules; the rule editor lost Save/Cancel with 4
conditions. The content now scrolls and the buttons are pinned
to the bottom.

Needs a display; skipped without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_dialogs.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.alerts import AlertRule, Condition, default_alert_rules
from raven_monitor.session import SessionSummary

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


def _find(widget, cls, text=None):
    """Widgets of a class (and text) under ``widget``, recursively."""
    out = []

    def walk(w):
        for child in w.winfo_children():
            if child.winfo_class() == cls and (
                    text is None or str(child.cget("text")) == text):
                out.append(child)
            walk(child)

    walk(widget)
    return out


def _rel_y(widget, top):
    """A widget's y relative to the toplevel ``top``."""
    y = widget.winfo_y()
    parent = widget.master
    while parent is not None and parent is not top:
        y += parent.winfo_y()
        parent = parent.master
    return y


def _is_shown(widget, top):
    """True when a widget has real height inside its window."""
    height = widget.winfo_height()
    y = _rel_y(widget, top)
    return height > 1 and 0 <= y and y + height <= top.winfo_height()


def _scroll_to_bottom(window):
    """Scroll the dialog's scroll area to the bottom, if it has one."""
    for canvas in _find(window, "Canvas"):
        try:
            canvas.yview_moveto(1.0)
        except Exception:
            pass
    window.update()


def _content_height(window):
    """The full height of a dialog's scrollable content.

    A toplevel's own reqheight only measures its canvas widget,
    not what is scrolled inside it — so use the canvas's item
    bounding box instead.
    """
    for canvas in _find(window, "Canvas"):
        box = canvas.bbox("all")
        if box is not None:
            return box[3] - box[1]
    return 0


def _six_advice_session():
    """A session that earns six advisor recommendations."""
    return SessionSummary(
        process_name="game.exe", started_at=1700000000.0,
        ended_at=1700003600.0, duration_seconds=3600.0,
        sample_count=3600, avg_fps=45.0, low_1pct_fps=20.0,
        low_01pct_fps=10.0, frames_total=200000,
        avg_frame_time_ms=22.0, frame_time_median_ms=16.0,
        frame_time_p95_ms=40.0, frame_time_p99_ms=60.0,
        stutter_count=20000, stutter_rate=0.10,
        avg_gpu_temp_c=88.0, peak_gpu_temp_c=95.0,
        avg_cpu_temp_c=92.0, peak_cpu_temp_c=98.0,
        avg_gpu_util_percent=99.0, avg_cpu_util_percent=98.0,
        peak_ram_percent=96.0, gpu_temp_hot_share=0.9,
        cpu_temp_hot_share=0.9, cpu_pinned_share=0.9,
        gpu_pinned_share=0.9, ram_high_share=0.9,
        gpu_temp_samples=3600, cpu_temp_samples=3600,
        cpu_util_samples=3600, gpu_util_samples=3600, ram_samples=3600)


def main():
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        skip("dialog windows need a display")
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
        return
    root.withdraw()
    from raven_monitor.app import RavenMonitorApp
    app = RavenMonitorApp(root)
    root.update()
    root.deiconify()
    root.geometry("1180x980")
    root.update()

    # -- Settings: Overlay group and Close must be reachable ------------
    app._show_settings()
    root.update()
    settings = [w for w in root.winfo_children()
                if isinstance(w, tk.Toplevel)][-1]
    settings.update_idletasks()
    close = _find(settings, "Button", "Close")
    check("settings Close button is shown",
          len(close) == 1 and _is_shown(close[0], settings))
    check("settings content scrolls (taller than the window)",
          _content_height(settings) > settings.winfo_height())
    _scroll_to_bottom(settings)
    overlay_cb = _find(settings, "Checkbutton", "In-game overlay")
    check("settings Overlay group is reachable by scrolling",
          len(overlay_cb) == 1 and _is_shown(overlay_cb[0], settings))
    settings.destroy()
    root.update()

    # -- Session summary with six recommendations ------------------------
    app._show_session_summary(_six_advice_session(), alert_count=3)
    root.update()
    summary = [w for w in root.winfo_children()
               if isinstance(w, tk.Toplevel)
               and w.title() == "Session summary"][0]
    summary.update_idletasks()
    share = _find(summary, "Button", "Share")
    close = _find(summary, "Button", "Close")
    check("summary Share button is shown with six recommendations",
          len(share) == 1 and _is_shown(share[0], summary))
    check("summary Close button is shown with six recommendations",
          len(close) == 1 and _is_shown(close[0], summary))
    summary.destroy()
    root.update()

    # -- Compare sessions -------------------------------------------------
    other = SessionSummary(
        process_name="game2.exe", started_at=1700007200.0,
        ended_at=1700010800.0, duration_seconds=3600.0,
        sample_count=3600, avg_fps=120.0, low_1pct_fps=90.0,
        low_01pct_fps=80.0, frames_total=400000,
        avg_frame_time_ms=8.0, frame_time_median_ms=8.0,
        frame_time_p95_ms=10.0, frame_time_p99_ms=12.0,
        stutter_count=100, stutter_rate=0.001,
        avg_gpu_temp_c=65.0, peak_gpu_temp_c=70.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        avg_gpu_util_percent=80.0, avg_cpu_util_percent=50.0,
        peak_ram_percent=60.0, gpu_temp_samples=3600,
        cpu_temp_samples=3600, cpu_util_samples=3600,
        gpu_util_samples=3600, ram_samples=3600)
    app._show_session_compare(_six_advice_session(), other)
    root.update()
    compare = [w for w in root.winfo_children()
               if isinstance(w, tk.Toplevel)
               and w.title() == "Compare sessions"][0]
    compare.update_idletasks()
    close = _find(compare, "Button", "Close")
    check("compare Close button is shown",
          len(close) == 1 and _is_shown(close[0], compare))
    compare.destroy()
    root.update()

    # -- Sensor details with 16 cores --------------------------------------
    class _FakeSample:
        cpu_per_core = tuple([50.0] * 16)
        cpu_core_temps = tuple([60.0] * 16)
        cpu_percent = 50.0
        cpu_temp_c = 60.0
        gpu_util_percent = 10.0
        gpu_temp_c = 45.0
        gpu_hotspot_c = None
        ram_percent = 40.0
        fps_current = None

    app._latest_sample = _FakeSample()
    app._show_sensor_details()
    root.update()
    sensor = [w for w in root.winfo_children()
              if isinstance(w, tk.Toplevel)
              and w.title() == "Sensor details"][0]
    sensor.update_idletasks()
    check("sensor details content scrolls with 16 cores",
          _content_height(sensor) > sensor.winfo_height())
    _scroll_to_bottom(sensor)
    last_core = _find(sensor, "Label", "Core 15:  50 %  •  60 °C")
    check("sensor details last core is reachable by scrolling",
          len(last_core) == 1 and _is_shown(last_core[0], sensor))
    sensor.destroy()
    root.update()
    app._sensor_window = None

    # -- Alert rules with 12 rules -----------------------------------------
    rules = default_alert_rules() + [
        AlertRule(id=f"r{i}", name=f"Rule {i}",
                  conditions=[Condition("gpu_temp", "above", 80.0)])
        for i in range(10)]
    app._apply_alert_rules(rules)
    app._show_alert_rules(root)
    root.update()
    rules_win = [w for w in root.winfo_children()
                 if isinstance(w, tk.Toplevel)
                 and w.title() == "Alert rules"][0]
    rules_win.update_idletasks()
    for text in ("Add rule", "Restore defaults", "Close"):
        found = _find(rules_win, "Button", text)
        check(f"alert rules '{text}' button is shown with 12 rules",
              len(found) == 1 and _is_shown(found[0], rules_win))
    _scroll_to_bottom(rules_win)
    edits = _find(rules_win, "Button", "Edit")
    check("alert rules list scrolls (all Edit buttons reachable)",
          len(edits) == 12)
    check("alert rules last Edit button is reachable by scrolling",
          _is_shown(edits[-1], rules_win))
    rules_win.destroy()
    root.update()
    app._alerts_window = None

    # -- Rule editor with four conditions -----------------------------------
    rule = AlertRule(id="x", name="Test", conditions=[
        Condition("gpu_temp", "above", 80.0),
        Condition("cpu_temp", "above", 85.0),
        Condition("gpu_util", "above", 90.0),
        Condition("ram", "above", 90.0)])
    app._show_rule_editor(root, rule, lambda: None)
    root.update()
    editor = [w for w in root.winfo_children()
              if isinstance(w, tk.Toplevel)
              and w.title() == "Edit alert rule"][0]
    editor.update_idletasks()
    save = _find(editor, "Button", "Save rule")
    cancel = _find(editor, "Button", "Cancel")
    check("rule editor Save button is shown with four conditions",
          len(save) == 1 and _is_shown(save[0], editor))
    check("rule editor Cancel button is shown with four conditions",
          len(cancel) == 1 and _is_shown(cancel[0], editor))
    editor.destroy()
    root.update()

    app.on_close()
    if SKIPPED:
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
    else:
        print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
