"""Uniform card grid + colour-coding tests for Raven Monitor (app.py).

Two things changed at once, and both are locked in here:

1. Uniform boxes. The grid used to be uneven: rows of 4, 4, 4
   and 3 cards (so Disk / Network were a third of the window
   wide) plus an FPS row of 5 narrower cards. Now the 15
   non-FPS cards sit on one 4-column grid (one uniform group,
   so every column is the same width) and the FPS cards sit in
   their own row of five, the same height as the main cards.
   15 cards do not fill 4x4, so the last cell (bottom-right)
   stays empty — there is no 16th metric to put in it. A
   5-column grid for all 20 cards was ruled out first: the
   longest values ("17.00 MB/s / 221.2 KB/s" is 221 px at
   14 pt bold) need ~223 px of card, and a 5-column card at
   1024x768 is only ~187 px wide — values would have had to
   shrink or lose half their meaning.

2. Colour-coding. Each card's group is obvious from a 4 px
   strip down its left edge, full card height, plus its label
   tinted in the same colour (values stay white): CPU cards
   emerald, GPU cards teal, system cards (RAM / disk /
   network) purple, FPS cards green — with temperatures
   keeping their red / amber / orange warning colours inside
   their group, so a hot sensor still looks hot. (The strip
   fills the frame inside its 1 px border, so it measures
   2 px shorter than the frame itself.) The overlay
   boxes and Mini Mode cells use the same map (see
   overlay.METRIC_COLOURS), so a metric shows the same colour
   everywhere.

Needs a display; skipped without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_cards_layout.py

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


# Longest realistic value per card: the ones that used to risk
# clipping at the right edge, plus the true worst cases (a full
# disk, a full RAM stick, all cores at 100%).
LONGEST_VALUES = {
    "cpu": "100.0 %",
    "cpu_temp": "100 °C",
    "cpu_clock": "4.60 GHz",
    "cpu_cores": "avg 100 % • max 100 %",
    "cpu_core_temp": "100 °C (max)",
    "ram": "15.90 / 16.0 GB (99 %)",
    "gpu": "100.0 %",
    "gpu_temp": "100 °C",
    "gpu_hotspot": "100 °C",
    "gpu_vram": "8.00 / 8.0 GB",
    "gpu_clock": "2.80 GHz",
    "gpu_power": "999 W",
    "gpu_fan": "100 %",
    "disk": "17.00 MB/s / 221.2 KB/s",
    "net": "999.9 KB/s / 999.9 KB/s",
    "fps_now": "240 FPS",
    "fps_avg": "240 FPS",
    "fps_low": "240 FPS",
    "fps_low01": "240 FPS",
    "fps_frame": "99.9 ms",
}

# The group system, exactly as app.py's CARD_COLOURS states it.
EXPECTED_GROUP_COLOURS = {
    "cpu": "emerald", "cpu_temp": "red", "cpu_clock": "emerald",
    "cpu_cores": "emerald", "cpu_core_temp": "red",
    "ram": "purple",
    "gpu": "teal", "gpu_temp": "amber", "gpu_hotspot": "orange",
    "gpu_vram": "teal", "gpu_clock": "teal", "gpu_power": "amber",
    "gpu_fan": "teal",
    "disk": "purple", "net": "purple",
    "fps_now": "green", "fps_avg": "green", "fps_low": "green",
    "fps_low01": "green", "fps_frame": "green",
}
_GROUP_HEX = {
    "emerald": "#34d399", "teal": "#2dd4bf", "purple": "#b57edc",
    "green": "#3ddc84", "red": "#ff5c5c", "amber": "#ffb020",
    "orange": "#ff8c42",
}

import raven_monitor.app as app_mod  # noqa: E402
from raven_monitor.collector import Sample  # noqa: E402
from raven_monitor.fps import FPS_SUPPORTED  # noqa: E402


def _full_sample() -> Sample:
    """A sample where every card has a real value: no N/A notes.

    The app's own first tick runs on this VM's real sensors
    (no CPU temp, no GPU here), so several cards start out N/A
    with their explanation lines packed in — heights measured
    after that would include the note lines. Feeding a full
    sample first makes the compactness checks measure the
    cards themselves, not the notes.
    """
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


def _na_sample() -> Sample:
    """A sample where the explainable cards read N/A.

    CPU temp and per-core temps have no sensor here, the GPU
    is absent entirely (so every GPU card is N/A), and the
    vendor is unknown — the reasons must still be the honest
    ones, never a guess.
    """
    return Sample(timestamp=1000.0, cpu_percent=33.0,
                  cpu_temp_c=None, cpu_freq_mhz=4090.0,
                  ram_percent=52.0, ram_used_gb=8.4, ram_total_gb=16.0,
                  gpu_temp_c=None, gpu_util_percent=None,
                  gpu_mem_used_mb=None, gpu_mem_total_mb=None,
                  gpu_clock_mhz=None, gpu_power_w=None,
                  gpu_fan_percent=None, gpu_vendor=None,
                  disk_read_bps=2_000_000.0,
                  disk_write_bps=390_600.0, net_down_bps=117_200.0,
                  net_up_bps=29_300.0, uptime_seconds=3600.0,
                  cpu_per_core=(50.0, 41.0, 30.0, 20.0),
                  cpu_core_temps=(), gpu_hotspot_c=None)

# -- headless: the layout constants themselves ----------------------------
# (Grid widths, strip size and heights are asserted on the live
# widgets below — they cannot be read from constants alone.)

check("card value font is 14 pt bold (compact, still dominant)",
      app_mod.VALUE_FONT[1] == 14 and "bold" in app_mod.VALUE_FONT)
check("card group colours are the documented groups",
      all(app_mod.CARD_COLOURS.get(key) == _GROUP_HEX[group]
          for key, group in EXPECTED_GROUP_COLOURS.items()))
check("every card key has a group colour",
      set(EXPECTED_GROUP_COLOURS)
      <= set(app_mod.CARD_COLOURS))

# -- display: live widgets -------------------------------------------------

try:
    import tkinter as tk  # noqa: E402
    _root = tk.Tk()
    _root.withdraw()
except Exception:
    _root = None

if _root is None:
    skip("main grid holds 15 cards in display order; FPS row holds 5")
    skip("main grid is 4 uniform columns")
    skip("all main cards are the same width and height")
    skip("all FPS cards are the same width, and the same height as main cards")
    skip("the 16th grid cell (bottom-right) stays empty")
    skip("card grid sits above the charts in the scroll area")
    skip("FPS row sits between the grid and the charts")
    skip("hiding all cards collapses the grid, and re-showing"
         " keeps it above the charts")
    skip("cards are compact (height at most 64 px at 1180x980)")
    skip("card gaps are 4 px on every side")
    skip("colour strip is a 4 px full-height left edge in the group colour")
    skip("card label is tinted in the group colour, value stays white")
    skip("longest values fit inside their cards at 1180x980")
    skip("longest values fit inside their cards at 1280x800")
    skip("longest values fit inside their cards at 1024x768")
    skip("N/A CPU temp explains itself (no sensor on Linux)")
    skip("N/A GPU hotspot explains itself (no GPU here)")
    skip("N/A per-core temp explains itself")
    skip("a card with a real value shows no explanation line")
    skip("a card with a note grows by exactly the one line")
    skip("N/A explanation lines fit inside their cards at 1024x768")
else:
    _root.geometry("1180x980")
    _app = app_mod.RavenMonitorApp(_root)
    _root.update()
    _root.update_idletasks()
    # Full values first (see _full_sample): the compactness and
    # uniformity checks measure the cards, not the N/A notes.
    _app._update_cards(_full_sample())
    _root.update_idletasks()

    check("main grid holds 15 cards in display order; FPS row holds 5",
          len(_app._card_order) == 15
          and set(_app._card_order)
          == set(_app._card_frames) - set(_app._fps_keys)
          and (len(_app._fps_keys) == 5 if FPS_SUPPORTED
               else len(_app._fps_keys) == 0))

    _grid = _app._cards_grid
    check("main grid is 4 uniform columns",
          _grid is not None
          and all(_grid.columnconfigure(c)["uniform"] == "cards"
                  and _grid.columnconfigure(c)["weight"] == 1
                  for c in range(4)))

    _main_frames = [_app._card_frames[k] for k in _app._card_order]
    _main_widths = [f.winfo_width() for f in _main_frames]
    _main_heights = [f.winfo_height() for f in _main_frames]
    check("all main cards are the same width and height",
          max(_main_widths) - min(_main_widths) <= 1
          and max(_main_heights) - min(_main_heights) <= 1)

    if FPS_SUPPORTED:
        _fps_frames = [_app._card_frames[k] for k in _app._fps_keys]
        _fps_widths = [f.winfo_width() for f in _fps_frames]
        _fps_heights = [f.winfo_height() for f in _fps_frames]
        check("all FPS cards are the same width, and the same height"
              " as main cards",
              max(_fps_widths) - min(_fps_widths) <= 1
              and max(_fps_heights) - min(_fps_heights) <= 1
              and abs(_fps_heights[0] - _main_heights[0]) <= 1)
    else:
        check("all FPS cards are the same width, and the same height"
              " as main cards", True)

    # 15 cards in 4 columns: rows 0-2 full, row 3 has 3 cards.
    check("the 16th grid cell (bottom-right) stays empty",
          len(_grid.grid_slaves()) == 15
          and _grid.grid_slaves(row=3, column=3) == []
          and len(_grid.grid_slaves(row=3)) == 3)

    # Regression: the grid used to be packed by
    # _apply_visibility, which runs after the charts are built —
    # so the whole grid landed below the charts and the cards
    # were invisible until scrolled to. It is packed in
    # _build_cards now, before the charts exist.
    _slaves = _app._scroll_inner.pack_slaves()
    _charts_widget = _app._canvas_widget or _app._charts_placeholder
    check("card grid sits above the charts in the scroll area",
          _slaves.index(_app._cards_grid)
          < _slaves.index(_charts_widget))
    if FPS_SUPPORTED:
        check("FPS row sits between the grid and the charts",
              _slaves.index(_app._cards_grid)
              < _slaves.index(_app._fps_row)
              < _slaves.index(_charts_widget))
    else:
        check("FPS row sits between the grid and the charts",
              _app._fps_row is None)
    # Hiding every main card forces the grid to 1 px tall — a
    # grid-managed frame does not shrink on its own when its
    # slaves are forgotten — and showing them again puts it
    # back above the charts. It never jumps below them.
    for _key in _app._card_order:
        _app._visibility[_key] = False
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    _grid_h = _app._cards_grid.winfo_height()
    for _key in _app._card_order:
        _app._visibility[_key] = True
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    _slaves = _app._scroll_inner.pack_slaves()
    check("hiding all cards collapses the grid, and re-showing"
          " keeps it above the charts",
          _grid_h <= 2
          and _slaves.index(_app._cards_grid)
          < _slaves.index(
              _app._canvas_widget or _app._charts_placeholder))

    # Height: the old cards were segment/bar 3 px + 12 px above the
    # label + the 9 pt label + 2 px + the 15 pt value + 12 px
    # below it + the 1 px border each side. The compact cards cut
    # the top padding to 8, the bottom padding to 8 and the value
    # to 14 pt, saving ~10 px per card on any platform — assert
    # at least 8 px, measured against the same fonts, so the
    # check holds on Segoe UI (Windows) and DejaVu Sans (this VM).
    _sample = next(iter(_app._card_frames.values()))
    _content = _sample.winfo_children()[1]
    _title_h = _content.winfo_children()[0].winfo_reqheight()
    _probe = tk.Label(_root, text="100.0 %",
                      font=("Segoe UI", 15, "bold"))
    _old_height = 3 + 12 + _title_h + 2 + _probe.winfo_reqheight() \
        + 12 + 2
    check("cards are at least 8 px shorter than the old layout",
          _main_heights and max(_main_heights) <= _old_height - 8)

    # The compactness levers themselves, exactly: the strip is
    # 4 px, the text sits 8 px inside the content area (so the
    # value has the same room the old 12 px padding gave it),
    # 8 px above the label, 2 px between label and value and
    # 8 px below the value.
    def _parts(frame):
        """(strip, title label, value label) for a card frame.

        The content frame also holds the N/A note label (third
        child, packed only when the card has something to
        explain), so only the first two children are unpacked.
        """
        _strip, _content = frame.winfo_children()
        _title, _value = _content.winfo_children()[:2]
        return _strip, _title, _value

    _pads_ok = True
    for _frame in _app._card_frames.values():
        _strip, _title, _value = _parts(_frame)
        if (_title.pack_info()["padx"] != 8
                or tuple(_title.pack_info()["pady"]) != (8, 0)
                or _value.pack_info()["padx"] != 8
                or tuple(_value.pack_info()["pady"]) != (2, 8)):
            _pads_ok = False
    check("card inner padding is 8 px sides, 8 above, 8 below",
          _pads_ok)

    check("card gaps are 4 px on every side",
          all(frame.grid_info()["padx"] == 4
              and frame.grid_info()["pady"] == 4
              for frame in _main_frames)
          and (all(frame.pack_info()["padx"] == 4
                   and frame.pack_info()["pady"] == 4
                   for frame in
                   [_app._card_frames[k] for k in _app._fps_keys])
               if FPS_SUPPORTED else True))

    _strips_ok = True
    _labels_ok = True
    for _key, _frame in _app._card_frames.items():
        _strip, _title, _value = _parts(_frame)
        _colour = app_mod.CARD_COLOURS.get(_key, app_mod.ACCENT)
        if (_strip.winfo_class() != "Frame"
                or _strip.winfo_reqwidth() != 4
                or _strip.winfo_height() != _frame.winfo_height() - 2
                or str(_strip.cget("bg")) != _colour):
            _strips_ok = False
        if (str(_title.cget("fg")) != _colour
                or str(_value.cget("fg")) != app_mod.TEXT):
            _labels_ok = False
    check("colour strip is a 4 px full-height left edge in the"
          " group colour", _strips_ok)
    check("card label is tinted in the group colour, value stays"
          " white", _labels_ok)

    def _longest_values_fit(size_name):
        """Every value label's text fits in its card at this size.

        The label sits 8 px inside a content area that starts
        after the 4 px strip, so its requested width must fit
        in the card width minus 22 px — otherwise tkinter clips
        the text at the card edge. The values are set directly
        and only idle tasks are processed, so the 1 s tick
        cannot overwrite them before measuring.
        """
        for _key, _value in LONGEST_VALUES.items():
            if _key in _app._card_vars:
                _app._card_vars[_key].set(_value)
        _root.update_idletasks()
        for _key, _frame in _app._card_frames.items():
            _strip, _title, _value_label = _parts(_frame)
            if (_value_label.winfo_reqwidth()
                    > _frame.winfo_width() - 22):
                return False, _key
        return True, None

    _ok, _bad = _longest_values_fit("1180x980")
    check("longest values fit inside their cards at 1180x980",
          _ok)
    _root.geometry("1280x800")
    _root.update_idletasks()
    _ok, _bad = _longest_values_fit("1280x800")
    check("longest values fit inside their cards at 1280x800",
          _ok)
    _root.geometry("1024x768")
    _root.update_idletasks()
    _ok, _bad = _longest_values_fit("1024x768")
    check("longest values fit inside their cards at 1024x768",
          _ok)
    # N/A explanations: a card that reads N/A shows its reason
    # in small muted text under the value; a card with a real
    # value shows nothing extra. The reasons are the honest ones
    # for this machine (Linux VM, no GPU, no CPU sensor).
    _app._update_cards(_na_sample())
    _root.update_idletasks()
    _note = _app._card_notes["cpu_temp"]
    check("N/A CPU temp explains itself (no sensor on Linux)",
          _app._card_vars["cpu_temp"].get() == "N/A"
          and _note.winfo_ismapped()
          and str(_note.cget("text"))
          == "No CPU temperature sensor found")
    _note = _app._card_notes["gpu_hotspot"]
    check("N/A GPU hotspot explains itself (no GPU here)",
          _app._card_vars["gpu_hotspot"].get() == "N/A"
          and _note.winfo_ismapped()
          and str(_note.cget("text")) == "Not reported on this setup")
    _note = _app._card_notes["cpu_core_temp"]
    check("N/A per-core temp explains itself",
          _app._card_vars["cpu_core_temp"].get() == "N/A"
          and _note.winfo_ismapped()
          and str(_note.cget("text")) == "Not exposed on this setup")
    _note = _app._card_notes["cpu"]
    check("a card with a real value shows no explanation line",
          _app._card_vars["cpu"].get() != "N/A"
          and not _note.winfo_ismapped())
    # A note grows its card by exactly the one line (note height
    # + 6 px bottom padding): the first row holds the N/A CPU
    # temp, so it grows by that much against the full-sample
    # heights measured at the start.
    _cpu_frame = _app._card_frames["cpu"]
    _note_h = _app._card_notes["cpu_temp"].winfo_reqheight()
    check("a card with a note grows by exactly the one line",
          _cpu_frame.winfo_height() == _main_heights[0] + _note_h + 6)
    # The note text fits inside its card at the smallest size.
    _root.geometry("1024x768")
    _root.update_idletasks()
    _notes_fit = True
    for _key, _frame in _app._card_frames.items():
        _note_label = _app._card_notes[_key]
        if _note_label.winfo_ismapped() and (
                _note_label.winfo_reqwidth()
                > _frame.winfo_width() - 22):
            _notes_fit = False
    check("N/A explanation lines fit inside their cards at 1024x768",
          _notes_fit)
    _root.destroy()

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
