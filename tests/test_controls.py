"""Display tests for Raven Monitor's bottom control bars (app.py).

The pinned Refresh / tools / FPS rows used to be plain tk.Buttons
with relief="flat": no border, the platform default font, and
three different paddings across the rows (pady 6 in the controls
row, 4 in the tools and FPS rows) with irregular gaps, so the
bottom read as a row of mismatched flat text boxes. The bars now
use ttk.Buttons on the "Bar" styles (clam theme, already forced
by the app): one font, one padding, a 1 px border, hover and
disabled states, with Pause and Start FPS tracking in the accent
primary style. A hairline divider separates the bars from the
scrolling content, the refresh control is a styled menubutton,
and the FPS entry has a bordered focus ring.

Needs a display; skipped without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_controls.py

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


def _close_toplevels(root, keep=()):
    """Destroy every Toplevel under ``root`` except ``keep``."""
    for w in root.winfo_children():
        if w.winfo_class() == "Toplevel" and w not in keep:
            try:
                w.destroy()
            except Exception:
                pass
    root.update()


def _check_bar(root, app, style, expected, theme):
    """Shared checks for one built app's bottom bars."""
    bottom = app._bottom_frame
    buttons = _find(bottom, "TButton")
    texts = sorted(str(b.cget("text")) for b in buttons)
    check("bottom bar has the expected buttons",
          texts == sorted(expected))
    heights = {b.winfo_height() for b in buttons}
    check("all bottom buttons are the same height",
          len(heights) == 1 and next(iter(heights)) > 1)
    widths = {b.winfo_width() for b in buttons}
    check("bottom buttons size to their own text (not one fixed width)",
          len(widths) > 1)
    for text, primary in (("Pause", True), ("Clear history", False),
                          ("Start session", False), ("Sessions", False),
                          ("Settings", False), ("Overlay", False),
                          ("Mini Mode", False),
                          ("Processes", False), ("Sensor details", False)):
        found = _find(bottom, "TButton", text)
        check(f"{text!r} button uses the "
              f"{'primary' if primary else 'secondary'} style",
              len(found) == 1 and found[0].cget("style") ==
              ("BarPrimary.TButton" if primary else "Bar.TButton"))
    # A hairline divider sits above the bars, in the theme border colour.
    dividers = [c for c in bottom.winfo_children()
                if c.winfo_class() == "Frame"
                and c.winfo_height() == 1
                and str(c.cget("background")) == theme.PANEL_BORDER]
    check("a 1 px divider separates the bars from the content",
          len(dividers) == 1)
    # The status pill sits on the same baseline as the buttons.
    pill = app._status_label.master
    check("status pill is bordered like the uptime badge",
          pill.cget("highlightthickness") == 1)
    check("status pill is about the same height as the buttons",
          abs(pill.winfo_height() - next(iter(heights))) <= 4)
    # The whole bottom area is inside the window.
    check("bottom frame is fully inside the window",
          _is_shown(bottom, root))
    for b in buttons:
        check(f"{str(b.cget('text'))!r} button is fully inside the window",
              _is_shown(b, root))
    # Style definitions: hover and disabled states read clearly.
    check("secondary hover is the panel hover colour",
          style.lookup("Bar.TButton", "background", ("active",))
          == theme.PANEL_HOVER)
    check("secondary disabled text is muted",
          style.lookup("Bar.TButton", "foreground", ("disabled",))
          == theme.MUTED)
    check("secondary disabled background stays panel-like",
          style.lookup("Bar.TButton", "background", ("disabled",))
          == theme.BTN_DISABLED_BG)
    check("primary hover is the light emerald accent",
          style.lookup("BarPrimary.TButton", "background", ("active",))
          == theme.ACCENT_LIGHT)
    check("primary disabled background is a muted dark green",
          style.lookup("BarPrimary.TButton", "background", ("disabled",))
          == theme.BTN_PRIMARY_DISABLED_BG)
    # Hover engages: entering a button makes it active.
    target = _find(bottom, "TButton", "Settings")[0]
    target.event_generate("<Enter>")
    root.update()
    check("hovering a button makes it active",
          "active" in target.state())
    target.event_generate("<Leave>")
    root.update()
    check("leaving a button clears the active state",
          "active" not in target.state())
    # A disabled button still reads as a button, not as text.
    session_btn = _find(bottom, "TButton", "Start session")[0]
    session_btn.configure(state="disabled")
    root.update()
    check("disabled button keeps its border and muted text",
          "disabled" in session_btn.state()
          and session_btn.cget("style") == "Bar.TButton")
    session_btn.configure(state="normal")
    root.update()


def main():
    try:
        import tkinter as tk
        from tkinter import ttk
        root = tk.Tk()
    except Exception:
        skip("bottom control bars need a display")
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
        return
    root.withdraw()
    from raven_monitor.app import RavenMonitorApp
    import raven_monitor.app as app_module
    style = ttk.Style()

    # -- Native (Linux) build: no FPS row -------------------------------
    app = RavenMonitorApp(root)
    root.update()
    root.deiconify()
    root.geometry("1180x980")
    root.update()
    check("FPS row is skipped on Linux (no FPS button)",
          app._fps_btn is None and app._fps_entry is None)
    _check_bar(root, app, style,
               ["Pause", "Clear history", "Start session", "Sessions",
                "Settings", "Overlay", "Mini Mode", "Processes",
                "Sensor details"],
               app_module)
    # The refresh control is a styled menubutton, not a raw widget.
    menus = _find(app._bottom_frame, "TMenubutton")
    check("refresh interval is a styled menubutton",
          len(menus) == 1
          and menus[0].cget("style") == "Bar.TMenubutton")
    check("Log to CSV is a styled checkbutton",
          len(_find(app._bottom_frame, "TCheckbutton", "Log to CSV")) == 1)

    # Clicks still do what they did before the restyle.
    pause = _find(app._bottom_frame, "TButton", "Pause")[0]
    pause.invoke()
    root.update()
    check("Pause click toggles to Resume",
          str(pause.cget("text")) == "Resume")
    pause.invoke()
    root.update()
    check("Resume click toggles back to Pause",
          str(pause.cget("text")) == "Pause")
    _find(app._bottom_frame, "TButton", "Settings")[0].invoke()
    root.update()
    settings = [w for w in root.winfo_children()
                if isinstance(w, tk.Toplevel)]
    check("Settings click opens the settings window",
          len(settings) == 1)
    _close_toplevels(root)
    before = len([w for w in root.winfo_children()
                  if isinstance(w, tk.Toplevel)])
    status_before = app._status_var.get()
    _find(app._bottom_frame, "TButton", "Overlay")[0].invoke()
    root.update()
    after = [w for w in root.winfo_children()
             if isinstance(w, tk.Toplevel)]
    check("Overlay click opens the overlay or reports its state",
          len(after) > before
          or app._status_var.get() != status_before)
    _close_toplevels(root)
    _find(app._bottom_frame, "TButton", "Processes")[0].invoke()
    root.update()
    procs = [w for w in root.winfo_children()
             if isinstance(w, tk.Toplevel)]
    check("Processes click opens the processes window",
          len(procs) == 1)
    _close_toplevels(root)

    # Smaller windows: the bars stay pinned and visible.
    for geometry in ("1280x800", "1024x768"):
        root.geometry(geometry)
        root.update()
        check(f"bottom frame is fully inside the window at {geometry}",
              _is_shown(app._bottom_frame, root))
        for b in _find(app._bottom_frame, "TButton"):
            check(f"{str(b.cget('text'))!r} is shown at {geometry}",
                  _is_shown(b, root))
        check(f"status pill is fully shown at {geometry}",
              _is_shown(app._status_label.master, root))
    root.geometry("1180x980")
    root.update()
    root.destroy()

    # -- Windows-simulated build: the FPS row appears -------------------
    # FPS_SUPPORTED is read at build time from the app module, so
    # flipping the module attribute is enough to build the row
    # here (the tracker itself stays inert without PresentMon).
    app_module.FPS_SUPPORTED = True
    try:
        root = tk.Tk()
        root.withdraw()
        win_app = RavenMonitorApp(root)
        root.update()
        root.deiconify()
        root.geometry("1180x980")
        root.update()
        _check_bar(root, win_app, style,
                   ["Pause", "Clear history", "Start session", "Sessions",
                    "Settings", "Overlay", "Mini Mode", "Processes",
                    "Sensor details",
                    "Detect", "Browse...", "Games", "Start FPS tracking"],
                   app_module)
        fps_btn = _find(win_app._bottom_frame, "TButton",
                        "Start FPS tracking")
        check("Start FPS tracking uses the primary style",
              len(fps_btn) == 1
              and fps_btn[0].cget("style") == "BarPrimary.TButton")
        check("FPS target entry has a bordered focus ring",
              win_app._fps_entry.cget("highlightthickness") == 1
              and str(win_app._fps_entry.cget("highlightcolor"))
              == app_module.ACCENT)
        root.destroy()
    finally:
        app_module.FPS_SUPPORTED = False

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
