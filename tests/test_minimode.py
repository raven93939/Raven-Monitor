"""Headless tests for Mini Mode (the compact always-on-top strip)
and its hotkey.

Covers MiniModeState (metric selection / validation, the Linux
platform filter that drops FPS cells, position save/load, and
opacity clamping), the Mini Mode hotkey choices (which are a
separate list from the overlay's, so the two shortcuts can
never be set to the same key), the two HotkeyManagers using
different Win32 hotkey ids, and the Mini Mode settings
round-trip through config.json. No tkinter for the logic part
— the strip window itself is only exercised under Xvfb. Run with:

    python3 tests/test_minimode.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.collector import Sample
from raven_monitor.hotkey import (
    DEFAULT_HOTKEY,
    DEFAULT_MINI_HOTKEY,
    HOTKEY_CHOICES,
    MINI_HOTKEY_CHOICES,
    HotkeyManager,
    is_valid_hotkey,
    parse_hotkey,
)
from raven_monitor.minimode import (
    DEFAULT_METRICS_LINUX,
    DEFAULT_METRICS_WINDOWS,
    DEFAULT_MINI_CORNER,
    DEFAULT_MINI_OPACITY,
    MINI_CORNERS,
    MiniModeState,
    available_metrics,
    clamp_opacity,
    coerce_corner,
    corner_position,
    default_metrics,
)
from raven_monitor.overlay import format_box_value
from raven_monitor.settings import (
    default_settings,
    load_config,
    normalise_settings,
    save_config,
)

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


def sample_with(**overrides):
    values = {
        "fps_current": 60.0,
        "fps_avg": 59.6,
        "frame_time_ms": 16.7,
        "cpu_percent": 38.0,
        "cpu_temp_c": 59.0,
        "gpu_temp_c": 69.0,
        "gpu_util_percent": 84.0,
        "ram_percent": 53.0,
        "gpu_clock_mhz": 2550.0,
        "cpu_freq_mhz": 3950.0,
        "gpu_power_w": 151.0,
        "gpu_fan_percent": 55.0,
    }
    values.update(overrides)
    return Sample(**values)


def main():
    # -- metric catalogue ----------------------------------------------
    check("FPS cells are Windows-only",
          all(m["windows_only"] for m in available_metrics(True)
              if m["key"] in ("fps_now", "fps_frame")))
    check("Linux offers no FPS cells",
          all(not m["windows_only"]
              for m in available_metrics(False)))
    check("Windows offers all eight cells",
          len(available_metrics(True)) == 8)
    check("Linux offers six cells",
          len(available_metrics(False)) == 6)
    check("default Windows metrics are FPS + temps + GPU usage",
          default_metrics(True) == list(DEFAULT_METRICS_WINDOWS))
    check("default Linux metrics are temps + GPU + RAM",
          default_metrics(False) == list(DEFAULT_METRICS_LINUX))

    # -- MiniModeState: construction ------------------------------------
    check("no metrics falls back to Windows defaults",
          MiniModeState().metrics == list(DEFAULT_METRICS_WINDOWS))
    check("no metrics falls back to Linux defaults",
          MiniModeState(
              is_windows=False).metrics == list(DEFAULT_METRICS_LINUX))
    check("unknown metrics are dropped",
          MiniModeState(["gpu_temp", "not_a_metric"]).metrics
          == ["gpu_temp"])
    check("duplicate metrics are dropped",
          MiniModeState(["gpu_temp", "gpu_temp"]).metrics == ["gpu_temp"])
    check("FPS metrics are dropped on Linux",
          MiniModeState(["fps_now", "gpu_temp"],
                        is_windows=False).metrics == ["gpu_temp"])
    check("a non-list metric value falls back to defaults",
          MiniModeState("gpu_temp").metrics  # type: ignore[arg-type]
          == list(DEFAULT_METRICS_WINDOWS))

    # -- MiniModeState: set_metrics --------------------------------------
    state = MiniModeState()
    state.set_metrics(["ram", "cpu", "ram", "bogus"], True)
    check("set_metrics keeps order, drops dupes and unknowns",
          state.metrics == ["ram", "cpu"])
    state.set_metrics(["fps_now", "gpu_temp"], False)
    check("set_metrics drops FPS keys on Linux",
          state.metrics == ["gpu_temp"])
    state.set_metrics([], True)
    check("an empty set_metrics falls back to defaults",
          state.metrics == list(DEFAULT_METRICS_WINDOWS))
    state.set_metrics(None, True)  # type: ignore[arg-type]
    check("a None set_metrics falls back to defaults",
          state.metrics == list(DEFAULT_METRICS_WINDOWS))

    # -- MiniModeState: toggle_metric ------------------------------------
    state = MiniModeState(["gpu_temp", "cpu_temp"])
    check("toggle adds a missing metric",
          state.toggle_metric("ram", True) is True
          and state.metrics == ["gpu_temp", "cpu_temp", "ram"])
    check("toggle removes a present metric",
          state.toggle_metric("ram", True) is True
          and state.metrics == ["gpu_temp", "cpu_temp"])
    check("toggle refuses an FPS metric on Linux",
          state.toggle_metric("fps_now", False) is False
          and "fps_now" not in state.metrics)
    state = MiniModeState(["gpu_temp"])
    check("toggle refuses to remove the last metric",
          state.toggle_metric("gpu_temp", True) is False
          and state.metrics == ["gpu_temp"])

    # -- MiniModeState: position -----------------------------------------
    state = MiniModeState()
    check("default position is top-left",
          state.position == (100, 100))
    state.set_position(1200, 40)
    check("set_position moves the strip",
          state.position == (1200, 40))
    state.set_position(-1920, 900)
    check("a second-monitor (negative) position is kept",
          state.position == (-1920, 900))
    state.set_position("abc", None)  # type: ignore[arg-type]
    check("a bad set_position leaves the strip where it was",
          state.position == (-1920, 900))

    # -- MiniModeState: save / load --------------------------------------
    state = MiniModeState(["fps_now", "gpu_temp"],
                          position=(300, 200))
    saved = state.to_dict()
    check("to_dict saves metrics and position",
          saved == {"metrics": ["fps_now", "gpu_temp"],
                    "x": 300, "y": 200})
    loaded = MiniModeState.from_dict(saved, True)
    check("from_dict round-trips",
          loaded.metrics == ["fps_now", "gpu_temp"]
          and loaded.position == (300, 200))
    check("garbage data falls back to defaults",
          MiniModeState.from_dict("nope", True).metrics  # type: ignore[arg-type]
          == list(DEFAULT_METRICS_WINDOWS))
    check("a missing metrics list falls back to defaults",
          MiniModeState.from_dict({"x": 50, "y": 60}, True).metrics
          == list(DEFAULT_METRICS_WINDOWS))
    check("a bad position falls back to the default",
          MiniModeState.from_dict(
              {"metrics": ["gpu_temp"], "x": "abc", "y": None},
              True).position == (100, 100))
    check("a saved FPS metric is dropped when loaded on Linux",
          MiniModeState.from_dict(
              {"metrics": ["fps_now", "gpu_temp"], "x": 0, "y": 0},
              False).metrics == ["gpu_temp"])

    # -- opacity clamping -------------------------------------------------
    check("opacity below 70 clamps to 70",
          clamp_opacity(55) == 70)
    check("opacity above 100 clamps to 100",
          clamp_opacity(101) == 100)
    check("opacity in range is kept",
          clamp_opacity(85) == 85)
    check("a non-number opacity falls back to the default",
          clamp_opacity("see-through") == DEFAULT_MINI_OPACITY)
    check("a bool opacity falls back to the default",
          clamp_opacity(True) == DEFAULT_MINI_OPACITY)
    check("a None opacity falls back to the default",
          clamp_opacity(None) == DEFAULT_MINI_OPACITY)

    # -- corner snapping -------------------------------------------------
    check("corner choices are the four corners plus free dragging",
          MINI_CORNERS == ("custom", "top-left", "top-right",
                           "bottom-left", "bottom-right"))
    check("the default corner is free dragging",
          DEFAULT_MINI_CORNER == "custom")
    check("top-left snaps to the margin",
          corner_position("top-left", 400, 48, 1920, 1080)
          == (12, 12))
    check("top-right snaps to the far edge minus the strip",
          corner_position("top-right", 400, 48, 1920, 1080)
          == (1508, 12))
    check("bottom-left snaps to the bottom margin",
          corner_position("bottom-left", 400, 48, 1920, 1080)
          == (12, 1020))
    check("bottom-right snaps to the far bottom corner",
          corner_position("bottom-right", 400, 48, 1920, 1080)
          == (1508, 1020))
    check("a corner snap never goes off screen",
          corner_position("bottom-right", 400, 48, 300, 200)
          == (0, 140))
    check("a bogus corner coerces to free dragging",
          coerce_corner("middle") == "custom"
          and coerce_corner(None) == "custom"
          and coerce_corner("top-left") == "top-left")

    # -- values shown in the strip (reuses the overlay formatter) --------
    sample = sample_with()
    check("the strip shows FPS from the same formatter",
          format_box_value("fps_now", sample) == "60 FPS")
    check("the strip shows GPU temp from the same formatter",
          format_box_value("gpu_temp", sample) == "69°C")
    check("a missing sensor shows N/A in the strip",
          format_box_value("gpu_temp", sample_with(gpu_temp_c=None))
          == "N/A")
    check("a missing sample shows a dash in the strip",
          format_box_value("gpu_temp", None) == "—")

    # -- Mini Mode hotkey choices -----------------------------------------
    check("default Mini Mode hotkey is Ctrl+Alt+M",
          DEFAULT_MINI_HOTKEY == "Ctrl+Alt+M")
    check("default Mini Mode hotkey is one of its choices",
          DEFAULT_MINI_HOTKEY in MINI_HOTKEY_CHOICES)
    check("Ctrl+Alt+M parses to Control+Alt+M",
          parse_hotkey("Ctrl+Alt+M", MINI_HOTKEY_CHOICES)
          == (0x0003, 0x4D))
    check("Ctrl+Alt+N parses",
          parse_hotkey("Ctrl+Alt+N", MINI_HOTKEY_CHOICES)
          == (0x0003, 0x4E))
    check("Ctrl+Shift+F10 parses",
          parse_hotkey("Ctrl+Shift+F10", MINI_HOTKEY_CHOICES)
          == (0x0006, 0x79))
    check("every Mini Mode choice parses",
          all(parse_hotkey(choice, MINI_HOTKEY_CHOICES) is not None
              for choice in MINI_HOTKEY_CHOICES))
    check("the overlay key is not a Mini Mode choice",
          parse_hotkey("Ctrl+Alt+O", MINI_HOTKEY_CHOICES) is None
          and not is_valid_hotkey("Ctrl+Alt+O", MINI_HOTKEY_CHOICES))
    check("the Mini Mode key is not an overlay choice",
          parse_hotkey("Ctrl+Alt+M") is None
          and not is_valid_hotkey("Ctrl+Alt+M"))
    check("the two choice lists do not overlap",
          not set(HOTKEY_CHOICES) & set(MINI_HOTKEY_CHOICES))
    check("the two defaults are different keys",
          DEFAULT_HOTKEY != DEFAULT_MINI_HOTKEY)

    # -- two managers, two Win32 hotkey ids --------------------------------
    overlay_manager = HotkeyManager(DEFAULT_HOTKEY, lambda: None)
    mini_manager = HotkeyManager(DEFAULT_MINI_HOTKEY, lambda: None,
                                 hotkey_id=9002)
    check("the overlay manager keeps id 9001",
          overlay_manager._hotkey_id == 9001)
    check("the Mini Mode manager uses id 9002",
          mini_manager._hotkey_id == 9002)
    check("the two managers are independent objects",
          overlay_manager is not mini_manager)
    # The Mini Mode manager must validate against the Mini Mode
    # list (v2.0.0): start() once used the overlay default, so
    # every Mini Mode key was rejected as "not a supported
    # shortcut" and the shortcut never registered on Windows.
    # Simulating Windows here (platform patched, RegisterHotKey
    # unreachable on Linux) must get past parsing — the failure
    # is then at registration, not at "not a supported shortcut".
    import raven_monitor.hotkey as hotkey_mod
    _real_system = hotkey_mod.platform.system
    hotkey_mod.platform.system = lambda: "Windows"
    try:
        _mini = HotkeyManager(DEFAULT_MINI_HOTKEY, lambda: None,
                              hotkey_id=9002,
                              choices=MINI_HOTKEY_CHOICES)
        check("Mini Mode manager validates against its own list",
              _mini._choices == MINI_HOTKEY_CHOICES)
        _ok, _reason = _mini.start()
        check("Mini Mode start() gets past parsing on Windows",
              _ok is False and _reason is not None
              and "not a supported shortcut" not in _reason)
        _wrong = HotkeyManager(DEFAULT_MINI_HOTKEY, lambda: None)
        _ok, _reason = _wrong.start()
        check("a Mini Mode key is still rejected by the overlay list",
              _ok is False and _reason is not None
              and "not a supported shortcut" in _reason)
    finally:
        hotkey_mod.platform.system = _real_system
    if sys.platform != "win32":
        check("Mini Mode manager reports unavailable off Windows",
              mini_manager.available is False)
        ok, reason = mini_manager.start()
        check("Mini Mode start() fails gracefully off Windows",
              ok is False and reason is not None
              and "Windows" in reason)

    # -- Mini Mode settings round-trip --------------------------------------
    settings = default_settings()
    check("Mini Mode is on by default",
          settings["mini_enabled"] is True)
    check("Mini Mode shortcut is on by default",
          settings["mini_hotkey_enabled"] is True)
    check("Mini Mode shortcut key defaults to Ctrl+Alt+M",
          settings["mini_hotkey"] == "Ctrl+Alt+M")
    check("Mini Mode opacity defaults to 90",
          settings["mini_opacity"] == 90)
    normalised = normalise_settings({"settings": {
        "mini_opacity": 40, "mini_hotkey": "Ctrl+Alt+O",
        "mini_enabled": "yes"}})
    check("an opacity below 70 is clamped on load",
          normalised["mini_opacity"] == 70)
    check("an overlay key is rejected as a Mini Mode key",
          normalised["mini_hotkey"] == DEFAULT_MINI_HOTKEY)
    check("a non-bool mini_enabled falls back to the default",
          normalised["mini_enabled"] is True)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "config.json")
        saved_settings = default_settings()
        saved_settings["mini_opacity"] = 75
        saved_settings["mini_hotkey"] = "Ctrl+Alt+N"
        state = MiniModeState(["gpu_temp", "ram"],
                              position=(1200, 40), is_windows=False)
        check("config saves with a mini_mode section",
              save_config({}, saved_settings, path,
                          mini_mode=state.to_dict()) is True)
        loaded_config = load_config(path)
        check("mini_mode survives a save/load round-trip",
              loaded_config["mini_mode"] == {
                  "metrics": ["gpu_temp", "ram"], "x": 1200, "y": 40})
        check("Mini Mode settings survive a save/load round-trip",
              loaded_config["settings"]["mini_opacity"] == 75
              and loaded_config["settings"]["mini_hotkey"]
              == "Ctrl+Alt+N")
        # Saving settings alone must not wipe the strip's saved
        # metrics and position (the same promise the overlay
        # layout already gets).
        save_config(loaded_config["visible"],
                    loaded_config["settings"], path)
        check("a settings-only save keeps the mini_mode section",
              load_config(path)["mini_mode"] == {
                  "metrics": ["gpu_temp", "ram"], "x": 1200, "y": 40})
        check("an old config without mini_mode loads as None",
              load_config(os.path.join(tmp, "missing.json"))
              ["mini_mode"] is None)

    # -- the strip window (needs a display) -------------------------------
    try:
        import tkinter as tk

        from raven_monitor.minimode import MiniModeWindow
    except Exception:  # pragma: no cover - no display
        skip("Mini Mode strip window (no display)")
        print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
        return
    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:  # pragma: no cover - no display
        skip("Mini Mode strip window (no display)")
        print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
        return

    state = MiniModeState(["fps_now", "gpu_temp", "cpu_temp"],
                          position=(300, 200))
    latest = {"sample": sample_with()}
    changed: list = []
    closed: list = []
    dragged: list = []
    strip = MiniModeWindow(
        root, state, lambda: latest["sample"],
        lambda s: changed.append(s.to_dict()),
        lambda: closed.append(True),
        on_dragged=lambda: dragged.append(True))
    try:
        root.update()
        check("the strip is a borderless topmost window",
              strip.window.overrideredirect() is True
              and "-topmost" in strip.window.attributes()
              and strip.window.attributes("-topmost") == 1)
        check("the strip sits at its saved position",
              (strip.window.winfo_x(), strip.window.winfo_y())
              == (300, 200))
        check("the strip shows one cell per metric",
              len(strip._value_labels) == 3)
        check("the strip shows live FPS",
              strip._value_labels["fps_now"].cget("text") == "60 FPS")
        check("the strip shows live GPU temp",
              strip._value_labels["gpu_temp"].cget("text") == "69°C")
        latest["sample"] = sample_with(gpu_temp_c=None)
        strip.update()
        check("a sensor going missing shows N/A in the strip",
              strip._value_labels["gpu_temp"].cget("text") == "N/A")
        # The hero cell: FPS leads the strip, much larger than
        # the supporting metrics, and wider.
        check("FPS is the hero cell: first, 20 pt, supporting cells"
              " 11 pt",
              list(strip._value_labels)[0] == "fps_now"
              and "20" in str(
                  strip._value_labels["fps_now"].cget("font"))
              and "11" in str(
                  strip._value_labels["gpu_temp"].cget("font")))
        check("the hero cell is wider than a supporting cell",
              strip.window.winfo_children()[0].winfo_width() == 116)
        check("the strip is 48 px tall",
              strip.window.winfo_height() == 48)
        check("click-through is a no-op on Linux (never breaks it)",
              strip.set_click_through(True) is None
              and strip.click_through is False)
        # Drag the strip: synthetic motion events move it, and
        # releasing the button saves the new position.
        strip.window.event_generate("<Button-1>", x=10, y=10)
        strip.window.event_generate("<B1-Motion>", x=60, y=40)
        strip.window.event_generate("<ButtonRelease-1>", x=60, y=40)
        root.update()
        check("dragging moves the strip",
              (strip.window.winfo_x(), strip.window.winfo_y())
              == (350, 230))
        check("releasing the drag saves the new position",
              changed and changed[-1]["x"] == 350
              and changed[-1]["y"] == 230)
        check("releasing the drag fires the on_dragged callback",
              dragged == [True])
        strip.snap_to_corner("bottom-right")
        root.update()
        check("corner snap moves the strip to the bottom-right",
              (strip.window.winfo_x(), strip.window.winfo_y())
              == corner_position(
                  "bottom-right", strip.window.winfo_width(),
                  strip.window.winfo_height(),
                  root.winfo_screenwidth(),
                  root.winfo_screenheight()))
        strip.set_opacity(70)
        check("opacity can be lowered to 70",
              strip.window.attributes("-alpha") == 0.7)
        strip.set_opacity(200)
        check("opacity above 100 clamps to fully opaque",
              strip.window.attributes("-alpha") == 1.0)
        state.set_metrics(["gpu_temp"], True)
        strip.rebuild()
        root.update()
        check("rebuilding after a metric change shows one cell",
              len(strip._value_labels) == 1)
        strip.close()
        check("closing the strip calls on_close",
              closed == [True])
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")


if __name__ == "__main__":
    main()
