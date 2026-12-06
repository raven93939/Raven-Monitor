"""Headless tests for the in-game overlay layout and the hotkey.

Covers OverlayLayout (add / remove / move / save / load, and the
Linux platform filter that drops FPS boxes), format_box_value
(including the N/A discipline), hotkey parsing / validation, and
the HotkeyManager reporting unavailable off Windows. No tkinter —
the window itself is only exercised under Xvfb. Run with:

    python3 tests/test_overlay.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.collector import Sample
from raven_monitor.hotkey import (
    DEFAULT_HOTKEY,
    HOTKEY_CHOICES,
    HotkeyManager,
    is_valid_hotkey,
    parse_hotkey,
)
from raven_monitor.overlay import (
    DEFAULT_GEOMETRY,
    OverlayLayout,
    available_metrics,
    default_boxes,
    format_box_value,
    metric_label,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def sample_with(**overrides):
    values = {
        "fps_current": 144.0,
        "fps_avg": 138.5,
        "frame_time_ms": 6.9,
        "cpu_percent": 42.0,
        "cpu_temp_c": 61.0,
        "gpu_temp_c": 68.0,
        "gpu_util_percent": 87.0,
        "ram_percent": 55.0,
        "gpu_clock_mhz": 1950.0,
        "cpu_freq_mhz": 4200.0,
        "gpu_power_w": 132.0,
        "gpu_fan_percent": 45.0,
    }
    values.update(overrides)
    return Sample(**values)


def main():
    # -- metric catalogue ----------------------------------------------
    check("FPS metrics are Windows-only",
          all(m["windows_only"] for m in available_metrics(True)
              if m["key"].startswith("fps")))
    check("Linux catalogue has no FPS metrics",
          all(not m["windows_only"]
              for m in available_metrics(False)))
    check("Linux defaults have no FPS boxes",
          all(key not in ("fps_now", "fps_avg", "fps_frame")
              for key in default_boxes(False)))
    check("Windows defaults include FPS",
          "fps_now" in default_boxes(True))
    check("metric_label falls back to the key",
          metric_label("not_a_metric") == "not_a_metric")

    # -- layout: add / remove / move ------------------------------------
    layout = OverlayLayout.from_dict(None, True)
    check("defaults load four boxes on Windows",
          len(layout.boxes) == 4)
    check("default geometry is used",
          layout.geometry == DEFAULT_GEOMETRY)
    check("adding a new box works",
          layout.add_box("ram") is True)
    check("adding the same box twice is refused",
          layout.add_box("ram") is False)
    check("adding an unknown metric is refused",
          layout.add_box("not_a_metric") is False)
    check("new box lands on a free grid spot",
          len({(b["x"], b["y"]) for b in layout.boxes})
          == len(layout.boxes))
    check("removing a box works",
          layout.remove_box("ram") is True)
    check("removing it again is refused",
          layout.remove_box("ram") is False)
    check("moving a box works",
          layout.move_box("gpu_temp", 120, 40) is True)
    moved = next(b for b in layout.boxes if b["metric"] == "gpu_temp")
    check("moved box is at the new position",
          (moved["x"], moved["y"]) == (120, 40))
    check("moving a box to negative clamps to zero",
          layout.move_box("gpu_temp", -50, -10) is True
          and next(b for b in layout.boxes
                   if b["metric"] == "gpu_temp")["x"] == 0)
    check("moving a missing box is refused",
          layout.move_box("ram", 0, 0) is False)

    # -- layout: save / load round-trip ---------------------------------
    saved = layout.to_dict()
    check("to_dict keeps boxes and geometry",
          saved["boxes"] == layout.boxes
          and saved["geometry"] == layout.geometry)
    reloaded = OverlayLayout.from_dict(saved, True)
    check("round-trip keeps the boxes",
          reloaded.boxes == layout.boxes)
    check("round-trip keeps the geometry",
          reloaded.geometry == layout.geometry)

    # -- layout: bad / foreign data --------------------------------------
    check("corrupt data falls back to defaults",
          len(OverlayLayout.from_dict("nope", True).boxes) == 4)
    check("empty dict falls back to defaults",
          len(OverlayLayout.from_dict({}, True).boxes) == 4)
    check("unknown metric in saved data is dropped",
          all(b["metric"] != "not_a_metric" for b in
              OverlayLayout.from_dict(
                  {"boxes": [{"metric": "not_a_metric", "x": 0, "y": 0},
                             {"metric": "gpu", "x": 0, "y": 0}]},
                  True).boxes))
    check("duplicate metric in saved data is kept once",
          len([b for b in OverlayLayout.from_dict(
              {"boxes": [{"metric": "gpu", "x": 0, "y": 0},
                         {"metric": "gpu", "x": 10, "y": 10}]},
              True).boxes]) == 1)
    check("FPS boxes from a Windows config are dropped on Linux",
          all(b["metric"] not in ("fps_now", "fps_avg", "fps_frame")
              for b in OverlayLayout.from_dict(
                  {"boxes": [{"metric": "fps_now", "x": 0, "y": 0},
                             {"metric": "gpu_temp", "x": 0, "y": 0}]},
                  False).boxes))
    check("a Linux config with only FPS boxes falls back to defaults",
          len(OverlayLayout.from_dict(
              {"boxes": [{"metric": "fps_now", "x": 0, "y": 0}]},
              False).boxes) == 4)

    # -- box values -------------------------------------------------------
    sample = sample_with()
    check("FPS box shows the live FPS",
          format_box_value("fps_now", sample) == "144 FPS")
    check("average FPS box shows one decimal",
          format_box_value("fps_avg", sample) == "138.5 FPS")
    check("frame time box shows milliseconds",
          format_box_value("fps_frame", sample) == "6.9 ms")
    check("GPU temp box shows degrees",
          format_box_value("gpu_temp", sample) == "68°C")
    check("CPU usage box shows percent",
          format_box_value("cpu", sample) == "42%")
    check("GPU clock box shows MHz",
          format_box_value("gpu_clock", sample) == "1950 MHz")
    check("GPU power box shows watts",
          format_box_value("gpu_power", sample) == "132 W")
    check("no sample shows an em dash, not a number",
          format_box_value("gpu_temp", None) == "—")
    # N/A discipline: a missing sensor is never shown as a number.
    missing = sample_with(gpu_temp_c=None, fps_current=None,
                          gpu_fan_percent=None)
    check("missing GPU temp shows N/A",
          format_box_value("gpu_temp", missing) == "N/A")
    check("missing FPS shows N/A",
          format_box_value("fps_now", missing) == "N/A")
    check("missing GPU fan shows N/A",
          format_box_value("gpu_fan", missing) == "N/A")
    check("unknown metric shows N/A",
          format_box_value("not_a_metric", sample) == "N/A")

    # -- hotkey parsing / validation --------------------------------------
    check("default hotkey is Ctrl+Alt+O",
          DEFAULT_HOTKEY == "Ctrl+Alt+O")
    check("default hotkey is one of the choices",
          DEFAULT_HOTKEY in HOTKEY_CHOICES)
    check("Ctrl+Alt+O parses to Control+Alt+O",
          parse_hotkey("Ctrl+Alt+O") == (0x0003, 0x4F))
    check("Ctrl+Shift+F9 parses",
          parse_hotkey("Ctrl+Shift+F9") == (0x0006, 0x78))
    check("Steam's Shift+Tab is not a valid choice",
          parse_hotkey("Shift+Tab") is None
          and not is_valid_hotkey("Shift+Tab"))
    check("AMD's Ctrl+Shift+O is not a valid choice",
          parse_hotkey("Ctrl+Shift+O") is None
          and not is_valid_hotkey("Ctrl+Shift+O"))
    check("a bare key with no modifier is rejected",
          parse_hotkey("O") is None)
    check("an unknown modifier is rejected",
          parse_hotkey("Super+O") is None)
    check("a non-string hotkey is rejected",
          parse_hotkey(None) is None)  # type: ignore[arg-type]
    check("every listed choice parses",
          all(parse_hotkey(choice) is not None
              for choice in HOTKEY_CHOICES))

    # -- hotkey manager off Windows ---------------------------------------
    if sys.platform != "win32":
        manager = HotkeyManager(DEFAULT_HOTKEY, lambda: None)
        check("manager reports unavailable off Windows",
              manager.available is False)
        ok, reason = manager.start()
        check("start() fails gracefully off Windows",
              ok is False and reason is not None
              and "Windows" in reason)
        check("stop() on a never-started manager is a no-op",
              manager.stop() is None)

    # -- stop() waits for the listener thread (v1.3.2) --------------------
    # stop() used to return at once while the listener thread was
    # still unregistering the key, so a start() straight after —
    # e.g. changing the shortcut in Settings — could fail with
    # "already used by another program". stop() now joins the
    # thread (with a timeout, and never from the thread itself).
    import threading
    _manager = HotkeyManager(DEFAULT_HOTKEY, lambda: None)
    _seen: list[bool] = []

    def _fake_listener():
        _manager._stop_event.wait(timeout=5)
        _seen.append(True)

    _thread = threading.Thread(target=_fake_listener)
    _manager._thread = _thread
    _manager.registered = True
    _thread.start()
    _manager.stop()
    check("stop() waits for the listener thread to finish",
          not _thread.is_alive() and _seen == [True])
    check("stop() clears the thread reference",
          _manager._thread is None)
    check("stop() is a no-op once stopped",
          _manager.stop() is None)

    # -- overlay geometry is validated on load (v1.3.2) -------------------
    # A hand-edited config with a garbage geometry used to make
    # the overlay fail to open at all (Tk rejects the geometry
    # string). Bad geometries now fall back to the default; a
    # valid size on a second monitor (large offset) is kept.
    _boxes = [{"metric": "gpu_temp", "x": 0, "y": 0}]
    check("garbage geometry falls back to the default",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": "garbage"},
              True).geometry == DEFAULT_GEOMETRY)
    check("a 1x1 geometry falls back to the default",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": "1x1+0+0"},
              True).geometry == DEFAULT_GEOMETRY)
    check("an absurdly large geometry falls back to the default",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": "5000x3000+0+0"},
              True).geometry == DEFAULT_GEOMETRY)
    check("a non-string geometry falls back to the default",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": 42},
              True).geometry == DEFAULT_GEOMETRY)
    check("a valid geometry on a second monitor is kept",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": "800x600+2000+100"},
              True).geometry == "800x600+2000+100")
    check("a geometry without a position is kept",
          OverlayLayout.from_dict(
              {"boxes": _boxes, "geometry": "800x600"},
              True).geometry == "800x600")
    check("a directly constructed bad geometry falls back too",
          OverlayLayout(geometry="nope").geometry == DEFAULT_GEOMETRY)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
