"""Overview value wrapping tests for Raven Monitor (app.py).

Regression: the System overview value labels used a fixed
wraplength of 900 px. At a 1024x768 window the value column
only has ~840 px before the panel edge (and ~720 px at the
900 px minimum width), so a long disk list could run past the
right edge of the panel whenever a wrapped line filled the
900 px wrap width. The wrap width now follows the panel
(_wrap_overview_values, bound to the panel's <Configure>), so
every value stays inside the panel at any window size. The
alert banner's message had the same fixed 900 px wrap and is
width-bound the same way (_wrap_alert_banner).

Needs a display; skipped without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_overview_wrap.py

from the project root. Every check is a plain assert; the
runner prints a pass count and exits non-zero on the first
failure.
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


# A long disk list: 12 drives, as on a machine with many
# partitions — long enough that wrapped lines fill the wrap
# width, which is what used to push past the panel edge.
LONG_DISKS = ", ".join(
    f"{chr(67 + i)}: {900 + i * 100} GB ({40 + i * 3}% used)"
    for i in range(12))


def _overview_fits(root, app, geometry):
    """True when every overview value ends inside the panel."""
    root.geometry(geometry)
    root.update()
    root.update_idletasks()
    frame = app._overview_frame
    frame_right = frame.winfo_x() + frame.winfo_width()
    for row in range(6):
        labels = frame.grid_slaves(row=row, column=1)
        assert labels, f"no value label in overview row {row}"
        value = labels[0]
        right = value.winfo_x() + value.winfo_width()
        # winfo_x is relative to the frame here, so compare
        # against the frame's own width, not the window.
        if right > frame.winfo_width():
            return False, (row, right, frame.winfo_width())
    return True, None


try:
    import tkinter as tk  # noqa: E402
    # No withdraw(): a withdrawn window does not get resize
    # <Configure> events, so the wrap width would never update
    # and the shrink check below would read a stale value.
    _root = tk.Tk()
except Exception:
    _root = None

if _root is None:
    skip("long disk list stays inside the overview panel at 1180x980")
    skip("long disk list stays inside the overview panel at 1024x768")
    skip("long disk list stays inside the overview panel at 900x700")
    skip("wrap width follows the panel when the window shrinks")
    skip("wrapping still holds after a theme rebuild")
else:
    import raven_monitor.app as app_mod  # noqa: E402

    _root.geometry("1180x980")
    _root.update()
    _app = app_mod.RavenMonitorApp(_root)
    _root.update()
    _root.update_idletasks()
    _app._overview_vars["Disks"].set(LONG_DISKS)
    _root.update_idletasks()

    for _geom in ("1180x980", "1024x768", "900x700"):
        _ok, _bad = _overview_fits(_root, _app, _geom)
        check(f"long disk list stays inside the overview panel at {_geom}",
              _ok)
        if not _ok:
            print(f"    overflow in row {_bad[0]}: right {_bad[1]}"
                  f" vs panel {_bad[2]}")

    # The wrap width must actually track the panel, not just
    # happen to fit this one string: shrinking the window must
    # shrink the wraplength.
    _root.geometry("1180x980")
    _root.update()
    _root.update_idletasks()
    _root.update()
    _wide = _app._overview_frame.grid_slaves(row=5, column=1)[0].cget(
        "wraplength")
    _root.geometry("900x700")
    _root.update()
    _root.update_idletasks()
    _root.update()
    _narrow = _app._overview_frame.grid_slaves(row=5, column=1)[0].cget(
        "wraplength")
    check("wrap width follows the panel when the window shrinks",
          _narrow < _wide and _narrow <= 720)

    # The alert banner's message wraps the same way: its label
    # used a fixed wraplength of 900 px, which let a long alert
    # run past the banner's right edge in a narrow window. The
    # wrap width now follows the banner instead. Paused first:
    # the 1 s tick hides a banner the alert engine did not
    # fire, which would un-pack it mid-measurement.
    import types as _types
    _app.paused = True
    _alert = _types.SimpleNamespace(
        message="Alert: GPU too hot. " * 30, latched=False)
    _root.geometry("1180x980")
    _root.update()
    _root.update_idletasks()
    _app._show_alert_banner(_alert)
    _root.update()
    _root.update_idletasks()
    _banner_wide = _app._alert_banner_label.cget("wraplength")
    _root.geometry("900x700")
    _root.update()
    _root.update_idletasks()
    _banner_narrow = _app._alert_banner_label.cget("wraplength")
    check("alert banner wrap width follows the banner",
          _banner_narrow < _banner_wide and _banner_narrow <= 700)
    check("alert banner message fits inside the banner at 900x700",
          _app._alert_banner_label.winfo_reqwidth()
          <= _app._alert_banner.winfo_width())
    _app.paused = False

    # A theme switch rebuilds every widget (_rebuild_ui): the
    # wrap binding must survive it, not just the first build.
    _app._rebuild_ui()
    _root.update()
    _root.update_idletasks()
    _app._overview_vars["Disks"].set(LONG_DISKS)
    _root.update_idletasks()
    _ok, _bad = _overview_fits(_root, _app, "1024x768")
    check("wrapping still holds after a theme rebuild", _ok)

    _root.destroy()

print(f"\n{PASSED} passed, {SKIPPED} skipped")
