"""Grouped layout tests for Raven Monitor (app.py).

The tight 15-card grid is gone. The readings now live in
spacious groups, modelled on the Radiograph reference:

* Top row, three groups across — CPU (usage, temp, clock,
  cores, core temp), GPU (usage, temp, hotspot, VRAM, clock,
  power, fan) and Memory (a RAM donut: ring + % in the middle,
  used / total underneath).
* Bottom row — System (disk, network) and, on Windows only,
  FPS (now, average, 1% low, 0.1% low, frame time).

Each row is a muted label on the left, a bold value on the
right, and a thin soft-green bar underneath (the theme's one
accent — in Graphite there is no per-group colour-coding at
all: no strips, no tinted labels). Nothing was removed: every
value the old grid showed is still shown, in the same order
inside its group, with the same N/A explanations underneath
when a reading is missing. CPU rows also carry a per-core
detail line (the individual core values behind the avg/max
summary).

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


# Longest realistic value per row: the ones that used to risk
# clipping at the right edge, plus the true worst cases (a full
# disk, a full RAM stick, all cores at 100%).
LONGEST_VALUES = {
    "cpu": "100.0 %",
    "cpu_temp": "100 °C",
    "cpu_clock": "4.60 GHz",
    "cpu_cores": "avg 100% · max 100%",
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

# The groups, exactly as app.py builds them.
EXPECTED_GROUPS = {
    "cpu": ["cpu", "cpu_temp", "cpu_clock", "cpu_cores",
            "cpu_core_temp"],
    "gpu": ["gpu", "gpu_temp", "gpu_hotspot", "gpu_vram",
            "gpu_clock", "gpu_power", "gpu_fan"],
    "ram": ["ram"],
    "system": ["disk", "net"],
    "fps": ["fps_now", "fps_avg", "fps_low", "fps_low01",
            "fps_frame"],
}

import raven_monitor.app as app_mod  # noqa: E402
from raven_monitor.collector import Sample  # noqa: E402
from raven_monitor.fps import FPS_SUPPORTED  # noqa: E402


def _full_sample() -> Sample:
    """A sample where every row has a real value: no N/A notes.

    The app's own first tick runs on this VM's real sensors
    (no CPU temp, no GPU here), so several rows start out N/A
    with their explanation lines packed in — heights measured
    after that would include the note lines. Feeding a full
    sample first makes the compactness checks measure the
    rows themselves, not the notes.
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
    """A sample where the explainable rows read N/A.

    CPU temp and per-core temps have no sensor here, the GPU
    is absent entirely (so every GPU row is N/A), and the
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

check("row value font is 14 pt bold (still dominant)",
      app_mod.VALUE_FONT[1] == 14 and "bold" in app_mod.VALUE_FONT)
check("every card key has a group colour",
      set(EXPECTED_GROUPS["cpu"] + EXPECTED_GROUPS["gpu"]
          + EXPECTED_GROUPS["ram"] + EXPECTED_GROUPS["system"]
          + EXPECTED_GROUPS["fps"])
      <= set(app_mod.CARD_COLOURS))
check("disk and network rows have no bar (no 0-100% scale)",
      "disk" not in app_mod.RavenMonitorApp._BAR_KEYS
      and "net" not in app_mod.RavenMonitorApp._BAR_KEYS)
check("every row but RAM has a bar (RAM is the donut)",
      all(key in app_mod.RavenMonitorApp._BAR_KEYS
          for key in EXPECTED_GROUPS["cpu"] + EXPECTED_GROUPS["gpu"]
          + EXPECTED_GROUPS["fps"]))

# -- display: live widgets -------------------------------------------------

try:
    import tkinter as tk  # noqa: E402
    _root = tk.Tk()
    _root.withdraw()
except Exception:
    _root = None

if _root is None:
    skip("groups hold every metric, in the documented order")
    skip("groups sit above the charts in the scroll area")
    skip("top row is CPU / GPU / Memory, bottom row System / FPS")
    skip("groups in a row are the same width")
    skip("every row has a label, a value and a bar (except disk/net)")
    skip("no colour strip anywhere in the new look")
    skip("row labels are muted, values stay in body text")
    skip("row bars are the soft-green accent")
    skip("bar widths follow the readings")
    skip("RAM donut shows the used percentage")
    skip("per-core detail lines list every core")
    skip("rows are spacious (at least 50 px tall)")
    skip("longest values fit inside their rows at 1400x980")
    skip("longest values fit inside their rows at 1180x980")
    skip("longest values fit inside their rows at 1024x768")
    skip("N/A CPU temp explains itself (no sensor on Linux)")
    skip("N/A GPU hotspot explains itself (no GPU here)")
    skip("N/A per-core temp explains itself")
    skip("a row with a real value shows no explanation line")
    skip("a row with a note grows by exactly the one line")
    skip("N/A explanation lines fit inside their rows at 1024x768")
    skip("hiding one row leaves its group standing")
    skip("hiding a whole group removes it, and the rest reflow")
    skip("hiding all rows collapses the groups area")
else:
    _root.geometry("1400x980")
    _app = app_mod.RavenMonitorApp(_root)
    # The saved config in this working copy may name another
    # theme; the grouped look is asserted in Graphite, the
    # default.
    _app._apply_theme("Graphite")
    _root.update()
    _root.update_idletasks()
    # Charts are built lazily (v2.2.0): the layout checks below
    # need the real canvas, so build it explicitly first.
    _app._ensure_charts()
    _app._update_cards(_full_sample())
    _root.update_idletasks()

    _expected_rows = dict(EXPECTED_GROUPS)
    if not FPS_SUPPORTED:
        _expected_rows.pop("fps")
    check("groups hold every metric, in the documented order",
          _app._group_rows == _expected_rows
          and len(_app._card_order) == 15
          and set(_app._card_order)
          == set(_app._card_frames) - set(_app._fps_keys)
          and (len(_app._fps_keys) == 5 if FPS_SUPPORTED
               else len(_app._fps_keys) == 0
               and _app._fps_row is None))
    check("every metric key has a row frame, a value and a note",
          all(key in _app._card_frames
              and key in _app._card_vars
              and key in _app._card_notes
              for group in _expected_rows.values() for key in group))

    _slaves = _app._scroll_inner.pack_slaves()
    _charts_widget = _app._canvas_widget or _app._charts_placeholder
    check("groups sit above the charts in the scroll area",
          _slaves.index(_app._groups_frame)
          < _slaves.index(_charts_widget))
    check("groups sit below the overview",
          _slaves.index(_app._overview_frame)
          < _slaves.index(_app._groups_frame))

    _top_widths = [_app._group_frames[k].winfo_width()
                   for k in ("cpu", "gpu", "ram")]
    check("top row is CPU / GPU / Memory, all the same width",
          max(_top_widths) - min(_top_widths) <= 2)
    if FPS_SUPPORTED:
        _bot_widths = [_app._group_frames[k].winfo_width()
                       for k in ("system", "fps")]
        check("bottom row is System / FPS, both the same width",
              max(_bot_widths) - min(_bot_widths) <= 2)
    else:
        check("bottom row is System / FPS, both the same width",
              _app._group_frames["system"].winfo_width() > 500)

    def _row_parts(frame):
        """(top line, title label, value label) for a row frame."""
        _top = frame.winfo_children()[0]
        _title, _value = _top.winfo_children()[:2]
        return _top, _title, _value

    _no_strip = True
    _labels_ok = True
    _bars_ok = True
    for _key, _frame in _app._card_frames.items():
        if _key == "ram":
            continue
        for _child in _frame.winfo_children():
            if (_child.winfo_class() == "Frame"
                    and _child.winfo_reqwidth() == 4):
                _no_strip = False
        _top, _title, _value = _row_parts(_frame)
        if (str(_title.cget("fg")) != app_mod.MUTED
                or str(_value.cget("fg")) != app_mod.TEXT):
            _labels_ok = False
        if _key in app_mod.RavenMonitorApp._BAR_KEYS:
            _fill = _app._card_bars.get(_key)
            if (_fill is None
                    or str(_fill.cget("bg")) != app_mod.ACCENT
                    or str(_fill.master.cget("bg")) != app_mod.PANEL):
                _bars_ok = False
    check("no colour strip anywhere in the new look", _no_strip)
    check("row labels are muted, values stay in body text",
          _labels_ok)
    check("row bars are the soft-green accent on a panel track",
          _bars_ok)
    check("disk and network rows have no bar widget",
          "disk" not in _app._card_bars
          and "net" not in _app._card_bars)

    def _bar_frac(key):
        return float(_app._card_bars[key].place_info()["relwidth"])

    check("bar widths follow the readings",
          abs(_bar_frac("cpu") - 0.33) < 0.02
          and abs(_bar_frac("cpu_temp") - 0.59) < 0.02
          and abs(_bar_frac("gpu") - 0.856) < 0.02
          and abs(_bar_frac("gpu_vram") - 5300 / 8192) < 0.02
          and abs(_bar_frac("gpu_power") - 134 / 500) < 0.02)
    # RAM is the donut, not a bar row: the ring's centre number
    # and the caption under it carry the same reading.
    check("RAM donut shows the used percentage",
          _app._ram_donut_canvas is not None
          and _app._ram_donut_var is not None
          and _app._ram_donut_var.get() == "52 %"
          and _app._card_vars["ram"].get()
          == "8.40 / 16.0 GB (52 %)")
    check("per-core detail lines list every core",
          _app._core_detail_labels["cpu_cores"].winfo_ismapped()
          and "Core 0: 50%" in str(
              _app._core_detail_labels["cpu_cores"].cget("text"))
          and "Core 3: 20%" in str(
              _app._core_detail_labels["cpu_cores"].cget("text"))
          and _app._core_detail_labels["cpu_core_temp"].winfo_ismapped()
          and "Core 0: 63 °C" in str(
              _app._core_detail_labels["cpu_core_temp"].cget("text")))
    _row_heights = [_app._card_frames[k].winfo_height()
                    for k in _app._card_order if k != "ram"]
    check("rows are spacious (at least 50 px tall)",
          _row_heights and min(_row_heights) >= 50)

    def _longest_values_fit():
        """Every value label's text fits in its row at this size.

        A row holds its label left and its value right with
        12 px padding each side, so the two requested widths
        must fit in the row width minus 24 px. The RAM caption
        is centred under the donut, so it is measured alone.
        """
        for _key, _value in LONGEST_VALUES.items():
            if _key in _app._card_vars:
                _app._card_vars[_key].set(_value)
        _root.update_idletasks()
        for _key, _frame in _app._card_frames.items():
            if _key == "ram":
                _caption = _frame.winfo_children()[1]
                if (_caption.winfo_reqwidth()
                        > _frame.winfo_width() - 24):
                    return False, _key
                continue
            _top, _title, _value_label = _row_parts(_frame)
            if (_title.winfo_reqwidth()
                    + _value_label.winfo_reqwidth()
                    > _frame.winfo_width() - 24):
                return False, _key
        return True, None

    _ok, _bad = _longest_values_fit()
    check("longest values fit inside their rows at 1400x980",
          _ok)
    _root.geometry("1180x980")
    _root.update_idletasks()
    _ok, _bad = _longest_values_fit()
    check("longest values fit inside their rows at 1180x980",
          _ok)
    _root.geometry("1024x768")
    _root.update_idletasks()
    _ok, _bad = _longest_values_fit()
    check("longest values fit inside their rows at 1024x768",
          _ok)
    # N/A explanations: a row that reads N/A shows its reason
    # in small muted text under the value; a row with a real
    # value shows nothing extra. The reasons are the honest ones
    # for this machine (Linux VM, no GPU, no CPU sensor).
    _row_heights_before = {
        k: _app._card_frames[k].winfo_height()
        for k in _app._card_order}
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
    check("a row with a real value shows no explanation line",
          _app._card_vars["cpu"].get() != "N/A"
          and not _note.winfo_ismapped())
    # A note grows its row by exactly the one line (note height
    # + 8 px bottom padding).
    _note_h = _app._card_notes["cpu_temp"].winfo_reqheight()
    check("a row with a note grows by exactly the one line",
          _app._card_frames["cpu_temp"].winfo_height()
          == _row_heights_before["cpu_temp"] + _note_h + 8)
    # The note text fits inside its row at the smallest size.
    _root.geometry("1024x768")
    _root.update_idletasks()
    _notes_fit = True
    for _key, _frame in _app._card_frames.items():
        _note_label = _app._card_notes[_key]
        if _note_label.winfo_ismapped() and (
                _note_label.winfo_reqwidth()
                > _frame.winfo_width() - 24):
            _notes_fit = False
    check("N/A explanation lines fit inside their rows at 1024x768",
          _notes_fit)
    # Visibility: hiding one row leaves its group standing;
    # hiding a whole group removes it and the rest reflow;
    # hiding everything collapses the groups area, and
    # re-showing puts it back above the charts.
    _app._update_cards(_full_sample())
    _root.update_idletasks()
    _app._visibility["gpu_fan"] = False
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    check("hiding one row leaves its group standing",
          _app._group_frames["gpu"].winfo_ismapped()
          and not _app._card_frames["gpu_fan"].winfo_ismapped()
          and _app._card_frames["gpu_temp"].winfo_ismapped())
    _app._visibility["gpu_fan"] = True
    for _key in _expected_rows["gpu"]:
        _app._visibility[_key] = False
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    check("hiding a whole group removes it, and the rest reflow",
          not _app._group_frames["gpu"].winfo_ismapped()
          and _app._group_frames["cpu"].winfo_ismapped()
          and _app._group_frames["ram"].winfo_ismapped())
    for _key in _expected_rows["gpu"]:
        _app._visibility[_key] = True
    for _key in _app._card_order:
        _app._visibility[_key] = False
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    _groups_h = _app._groups_frame.winfo_height()
    for _key in _app._card_order:
        _app._visibility[_key] = True
    _app._apply_visibility(save=False)
    _root.update_idletasks()
    _slaves = _app._scroll_inner.pack_slaves()
    check("hiding all rows collapses the groups area, and"
          " re-showing keeps it above the charts",
          _groups_h <= 20
          and _slaves.index(_app._groups_frame)
          < _slaves.index(
              _app._canvas_widget or _app._charts_placeholder))
    _root.destroy()

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
