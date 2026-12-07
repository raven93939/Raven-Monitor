"""Theme tests for Raven Monitor's colour schemes (app.py,
overlay.py, minimode.py, share.py, tray.py, themes.py).

Eleven schemes from one table (themes.py): Graphite is the
default — three depths of near-black grey
(background #0a0a0b < panel #141416 < card #1e1e21) with a
single soft-green accent #4ade80 and a lighter green #86efac
as its second tone, and every group colour the accent itself
(no colour-coding). Emerald is the green scheme the app
shipped since v1.4.0. Sky is the original sky-blue-on-slate
scheme. Violet is purple on near-black. Amber is warm gold on
charcoal. Crimson, Rose, Cyan, Lime and Magenta are the same
shape as Emerald (accent CPU, red temps, teal GPU, purple
system, green FPS) with the surfaces tinted to their accent.
Nord is blue-grey surfaces with a frost-blue accent and, like
Graphite, no per-group colour-coding. Every theme is checked
the same way: palette order, readable contrast (WCAG ratios,
not just "lighter than") and distinct chart colours — and
switching themes via apply_theme must move every module's
constants together (app, overlay, Mini Mode, share card) and
back again.
Primary buttons carry the accent fill with dark text — white
on a bright accent is only ~1.9:1 contrast, dark text is
~9.9:1 on Emerald. These checks lock that styling in so a
later change cannot silently regress it: the palette order,
the exact accent values, readable contrast and fonts are
checked headlessly, and the widgets and chart styling under
a display.

Needs a display for the widget/chart part; that part is skipped
without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_theme.py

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


def _luminance(hex_colour):
    """Relative luminance, 0 (black) to 1 (white)."""
    hex_colour = hex_colour.lstrip("#")
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _rel_luminance(hex_colour):
    """WCAG relative luminance (linearised sRGB)."""
    hex_colour = hex_colour.lstrip("#")
    channels = []
    for i in (0, 2, 4):
        c = int(hex_colour[i:i + 2], 16) / 255.0
        channels.append(c / 12.92 if c <= 0.03928
                        else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(fg, bg):
    """WCAG contrast ratio between two hex colours."""
    light = _rel_luminance(fg)
    dark = _rel_luminance(bg)
    hi, lo = max(light, dark), min(light, dark)
    return (hi + 0.05) / (lo + 0.05)


def _hex_to_rgb(hex_colour):
    hex_colour = hex_colour.lstrip("#")
    return tuple(int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))


# -- headless: the theme table itself --------------------------------------

import raven_monitor.app as app_mod  # noqa: E402
import raven_monitor.minimode as minimode_mod  # noqa: E402
import raven_monitor.overlay as overlay_mod  # noqa: E402
import raven_monitor.share as share_mod  # noqa: E402
import raven_monitor.themes as themes_mod  # noqa: E402

check("eleven themes exist: Graphite, Emerald, Sky, Violet,"
      " Amber, Crimson, Rose, Cyan, Lime, Magenta, Nord",
      themes_mod.theme_names()
      == ("Graphite", "Emerald", "Sky", "Violet", "Amber",
          "Crimson", "Rose", "Cyan", "Lime", "Magenta", "Nord"))
check("all eleven accent colours are distinct",
      len({theme["accent"] for theme in themes_mod.THEMES.values()})
      == len(themes_mod.THEMES))
check("every new theme has all required keys and valid hex"
      " colours, and get_theme returns it",
      all(
          set(themes_mod._REQUIRED_KEYS) <= set(theme)
          and all(isinstance(theme[key], str)
                  and len(theme[key]) == 7
                  and theme[key].startswith("#")
                  and all(c in "0123456789abcdef"
                          for c in theme[key][1:].lower())
                  for key in themes_mod._REQUIRED_KEYS
                  if key not in ("card_colours", "chart_colours"))
          and all(isinstance(colour, str)
                  and len(colour) == 7
                  and colour.startswith("#")
                  and all(c in "0123456789abcdef"
                          for c in colour[1:].lower())
                  for colours in (theme["card_colours"],
                                  theme["chart_colours"])
                  for colour in colours.values())
          and themes_mod.get_theme(name) is theme
          for name, theme in themes_mod.THEMES.items()
          if name in ("Crimson", "Rose", "Cyan", "Lime",
                      "Magenta", "Nord")))
check("the new themes carry the documented accents",
      themes_mod.THEMES["Crimson"]["accent"] == "#ef4444"
      and themes_mod.THEMES["Rose"]["accent"] == "#f472b6"
      and themes_mod.THEMES["Cyan"]["accent"] == "#22d3ee"
      and themes_mod.THEMES["Lime"]["accent"] == "#a3e635"
      and themes_mod.THEMES["Magenta"]["accent"] == "#e879f9"
      and themes_mod.THEMES["Nord"]["accent"] == "#88c0d0"
      and themes_mod.THEMES["Nord"]["bg"] == "#2e3440")
check("Nord has no group colour-coding: every group colour"
      " is the one frost-blue accent",
      all(colour == "#88c0d0"
          for colour in themes_mod.THEMES["Nord"]["card_colours"].values()))
check("Magenta is pink-purple, distinct from Violet's"
      " lavender accent",
      themes_mod.THEMES["Magenta"]["accent"] !=
      themes_mod.THEMES["Violet"]["accent"])
check("Graphite is the default theme",
      themes_mod.DEFAULT_THEME == "Graphite")
check("every theme validates (shape, order, contrast)",
      all(themes_mod.validate_theme(name, theme) == []
          for name, theme in themes_mod.THEMES.items()))
for _name, _theme in themes_mod.THEMES.items():
    check(f"{_name}: muted text contrast on card and panel"
          " is at least 4.5:1",
          _contrast(_theme["muted"], _theme["card"]) >= 4.5
          and _contrast(_theme["muted"], _theme["panel"]) >= 4.5)
    check(f"{_name}: body text contrast on the card"
          " is at least 7:1",
          _contrast(_theme["text"], _theme["card"]) >= 7.0)
    check(f"{_name}: dark text on the accent is at least 4.5:1",
          _contrast(_theme["bg"], _theme["accent"]) >= 4.5)
    check(f"{_name}: accent and light accent read on the background",
          _contrast(_theme["accent"], _theme["bg"]) >= 4.5
          and _contrast(_theme["accent_light"], _theme["bg"]) >= 4.5)
    check(f"{_name}: every chart series colour is distinct",
          len(set(_theme["chart_colours"].values()))
          == len(_theme["chart_colours"]))
    check(f"{_name}: every group colour reads as tinted label"
          " text on the card",
          all(_contrast(colour, _theme["card"]) >= 4.5
              for colour in set(_theme["card_colours"].values())))
check("an unknown theme name falls back to Graphite",
      themes_mod.get_theme("No such theme") is themes_mod.THEMES["Graphite"])
check("the app starts on the default theme (Graphite)",
      app_mod.THEME_NAME == "Graphite"
      and app_mod.BG == "#0a0a0b" and app_mod.PANEL == "#141416"
      and app_mod.CARD == "#1e1e21")
check("the app's accent is soft green #4ade80 with a lighter"
      " green second tone",
      app_mod.ACCENT == "#4ade80"
      and app_mod.ACCENT_LIGHT == "#86efac")
check("text and muted match the graphite scheme",
      app_mod.TEXT == "#e8e8ea" and app_mod.MUTED == "#9a9aa0")
check("palette is three depths: BG < PANEL < CARD",
      _luminance(app_mod.BG) < _luminance(app_mod.PANEL)
      < _luminance(app_mod.CARD))
check("card hover is lighter than the card",
      _luminance(app_mod.CARD) < _luminance(app_mod.CARD_HOVER))
check("GPU chart uses a lighter green, not the accent itself",
      dict((key, colour) for key, _t, _u, colour, _m
           in app_mod.CHARTS)["gpu_util_percent"] == "#86efac")
check("title font is 18 pt bold",
      app_mod.TITLE_FONT[1] == 18 and "bold" in app_mod.TITLE_FONT)
check("card value font is 14 pt bold",
      app_mod.VALUE_FONT[1] == 14 and "bold" in app_mod.VALUE_FONT)
check("subtitle font is 9 pt",
      app_mod.SUBTITLE_FONT[1] == 9)
check("Graphite has no group colour-coding: every group colour"
      " is the one soft-green accent",
      all(colour == app_mod.ACCENT
          for colour in app_mod.CARD_COLOURS.values()))
check("Emerald keeps the documented groups: CPU emerald,"
      " GPU teal, system purple, FPS green, temps red / amber / orange",
      themes_mod.THEMES["Emerald"]["card_colours"]["cpu"] == "#34d399"
      and themes_mod.THEMES["Emerald"]["card_colours"]["cpu_clock"] == "#34d399"
      and themes_mod.THEMES["Emerald"]["card_colours"]["cpu_cores"] == "#34d399"
      and themes_mod.THEMES["Emerald"]["card_colours"]["cpu_temp"] == "#ff5c5c"
      and themes_mod.THEMES["Emerald"]["card_colours"]["cpu_core_temp"] == "#ff5c5c"
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu"] == app_mod.TEAL
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_vram"] == app_mod.TEAL
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_clock"] == app_mod.TEAL
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_fan"] == app_mod.TEAL
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_temp"] == "#ffb020"
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_power"] == "#ffb020"
      and themes_mod.THEMES["Emerald"]["card_colours"]["gpu_hotspot"] == "#ff8c42"
      and themes_mod.THEMES["Emerald"]["card_colours"]["ram"] == app_mod.PURPLE
      and themes_mod.THEMES["Emerald"]["card_colours"]["disk"] == app_mod.PURPLE
      and themes_mod.THEMES["Emerald"]["card_colours"]["net"] == app_mod.PURPLE
      and all(themes_mod.THEMES["Emerald"]["card_colours"][k] == app_mod.GREEN
              for k in ("fps_now", "fps_avg", "fps_low",
                        "fps_low01", "fps_frame")))
check("overlay metric colours match the app's card colours",
      all(overlay_mod.METRIC_COLOURS.get(key) == colour
          for key, colour in app_mod.CARD_COLOURS.items()
          if key in overlay_mod.METRIC_COLOURS)
      and set(overlay_mod.METRIC_COLOURS)
      <= set(app_mod.CARD_COLOURS))
check("mini mode uses the overlay's metric colour map, not a copy",
      minimode_mod.METRIC_COLOURS is overlay_mod.METRIC_COLOURS)
check("overlay theme is in step with the app",
      overlay_mod._BG == app_mod.BG
      and overlay_mod._PANEL == app_mod.PANEL
      and overlay_mod._CARD == app_mod.CARD
      and overlay_mod._BORDER == app_mod.PANEL_BORDER
      and overlay_mod._ACCENT == app_mod.ACCENT
      and overlay_mod._TEXT == app_mod.TEXT
      and overlay_mod._MUTED == app_mod.MUTED)
check("mini mode theme is in step with the app",
      minimode_mod._BG == app_mod.BG
      and minimode_mod._PANEL == app_mod.PANEL
      and minimode_mod._BORDER == app_mod.PANEL_BORDER
      and minimode_mod._ACCENT == app_mod.ACCENT
      and minimode_mod._TEXT == app_mod.TEXT
      and minimode_mod._MUTED == app_mod.MUTED)
check("share card palette is in step with the app",
      share_mod.BG == _hex_to_rgb(app_mod.BG)
      and share_mod.PANEL == _hex_to_rgb(app_mod.PANEL)
      and share_mod.BORDER == _hex_to_rgb(app_mod.PANEL_BORDER)
      and share_mod.TEXT == _hex_to_rgb(app_mod.TEXT)
      and share_mod.MUTED == _hex_to_rgb(app_mod.MUTED)
      and share_mod.ACCENT == _hex_to_rgb(app_mod.ACCENT)
      and share_mod.ACCENT_LIGHT == _hex_to_rgb(app_mod.ACCENT_LIGHT))

# -- headless: switching themes moves every module together ---------------

for _name in ("Emerald", "Sky", "Violet", "Amber",
              "Crimson", "Rose", "Cyan", "Lime", "Magenta", "Nord"):
    _resolved = app_mod.apply_theme(_name)
    _theme = themes_mod.THEMES[_name]
    # On Linux the FPS charts are not in CHARTS at all, so the
    # chart-colour comparison only covers the charts that exist.
    _chart_now = dict((key, colour) for key, _t, _u, colour, _m
                      in app_mod.CHARTS)
    check(f"apply_theme({_name}) resolves to {_name}",
          _resolved == _name and app_mod.THEME_NAME == _name)
    check(f"apply_theme({_name}) moves the app constants",
          app_mod.BG == _theme["bg"]
          and app_mod.PANEL == _theme["panel"]
          and app_mod.CARD == _theme["card"]
          and app_mod.ACCENT == _theme["accent"]
          and app_mod.ACCENT_LIGHT == _theme["accent_light"]
          and app_mod.CARD_COLOURS == _theme["card_colours"]
          and all(_chart_now[key] == colour
                  for key, colour in _theme["chart_colours"].items()
                  if key in _chart_now))
    check(f"apply_theme({_name}) moves the overlay, mini mode"
          " and share card with it",
          overlay_mod._BG == _theme["bg"]
          and overlay_mod._ACCENT == _theme["accent"]
          and minimode_mod._BG == _theme["bg"]
          and minimode_mod._ACCENT == _theme["accent"]
          and share_mod.BG == _hex_to_rgb(_theme["bg"])
          and share_mod.ACCENT == _hex_to_rgb(_theme["accent"])
          and all(overlay_mod.METRIC_COLOURS.get(key) == colour
                  for key, colour in _theme["card_colours"].items()
                  if key in overlay_mod.METRIC_COLOURS))
check("apply_theme back to Graphite restores the default scheme",
      app_mod.apply_theme("Graphite") == "Graphite"
      and app_mod.BG == "#0a0a0b" and app_mod.ACCENT == "#4ade80"
      and overlay_mod._BG == "#0a0a0b"
      and minimode_mod._BG == "#0a0a0b"
      and share_mod.BG == (10, 10, 11))
check("apply_theme with an unknown name falls back to Graphite",
      app_mod.apply_theme("Not a theme") == "Graphite"
      and app_mod.THEME_NAME == "Graphite")

# -- display: widgets and charts ------------------------------------------

try:
    import tkinter as tk  # noqa: E402
    _root = tk.Tk()
    _root.withdraw()
except Exception:
    _root = None

if _root is None:
    skip("group rows use the card colour")
    skip("groups container is aligned to the 16 px edge")
    skip("row title/value labels sit on the card colour")
    skip("row bar is the accent colour on a panel track")
    skip("header title uses the large title font")
    skip("header title uses the accent pair")
    skip("primary buttons use dark text on the accent fill")
    skip("chart figure uses the panel colour")
    skip("chart top/right spines are hidden, left/bottom shown")
    skip("chart grid is soft (alpha 0.35)")
    skip("switching themes repaints the live window")
else:
    _root.geometry("1180x980")
    _app = app_mod.RavenMonitorApp(_root)
    _root.update()
    _root.update_idletasks()
    # The colour checks below assume Graphite (in Sky the CPU
    # group colour #4da3ff is not the accent #38bdf8), but the
    # app starts in whatever theme the machine's config.json
    # says — so normalise to Graphite first, whatever is saved.
    _app._apply_theme("Graphite")
    _root.update()
    _root.update_idletasks()

    _frame = _app._card_frames["cpu"]
    check("group rows use the card colour",
          _frame.cget("bg") == app_mod.CARD)
    check("groups container is aligned to the 16 px edge",
          _app._groups_frame.pack_info()["padx"] == 16)
    _top = _frame.winfo_children()[0]
    _title = _top.winfo_children()[0]
    _value = _top.winfo_children()[1]
    check("row title/value labels sit on the card colour",
          _title.cget("bg") == app_mod.CARD
          and _value.cget("bg") == app_mod.CARD)
    check("row bar is the accent colour on a panel track",
          "cpu" in _app._card_bars
          and str(_app._card_bars["cpu"].cget("bg")) == app_mod.ACCENT
          and str(_app._card_bars["cpu"].master.cget("bg"))
          == app_mod.PANEL)
    # The header now lives inside the right-hand column
    # (next to the sidebar), so use the app's own reference
    # instead of "the first frame under root".
    _header = _app._header_frame
    _title_labels = [w for w in _header.winfo_children()
                     if w.winfo_class() == "Label"
                     and str(w.cget("text")) in ("Raven", " Monitor")]
    check("header title uses the large title font",
          len(_title_labels) == 2
          and all(str(w.cget("font")).startswith("Segoe UI 18")
                  or "18" in str(w.cget("font"))
                  for w in _title_labels))
    _raven = next(w for w in _title_labels
                  if str(w.cget("text")) == "Raven")
    _monitor = next(w for w in _title_labels
                    if str(w.cget("text")) == " Monitor")
    check("header title uses the accent pair",
          str(_raven.cget("fg")) == app_mod.ACCENT
          and str(_monitor.cget("fg")) == app_mod.ACCENT_LIGHT)
    from tkinter import ttk  # noqa: E402
    check("primary buttons use dark text on the accent fill",
          ttk.Style().lookup("BarPrimary.TButton", "foreground")
          == app_mod.BG)

    # Charts are built lazily (v2.2.0): the figure and rcParams
    # checks below need them built explicitly first.
    _app._ensure_charts()
    import matplotlib.pyplot as plt  # noqa: E402
    check("chart figure uses the panel colour",
          plt.rcParams["figure.facecolor"] == app_mod.PANEL)
    _ax = _app.axes[0]
    check("chart top/right spines are hidden, left/bottom shown",
          not _ax.spines["top"].get_visible()
          and not _ax.spines["right"].get_visible()
          and _ax.spines["left"].get_visible()
          and _ax.spines["bottom"].get_visible())
    _gridlines = _ax.yaxis.get_gridlines()
    check("chart grid is soft (alpha 0.35)",
          bool(_gridlines) and _gridlines[0].get_alpha() == 0.35)

    # Live switching: the whole window repaints in the new
    # scheme (header, a group row, the gradient bar) with no new
    # widgets left in the old colours, and switching back
    # restores Graphite exactly.
    _app._apply_theme("Violet")
    _root.update()
    _root.update_idletasks()
    check("switching themes repaints the live window",
          _root.cget("bg") == "#0b0b10"
          and _app._card_frames["cpu"].cget("bg") == "#24242c"
          and str(_app._card_bars["cpu"].cget("bg")) == "#a78bfa"
          and ttk.Style().lookup(
              "BarPrimary.TButton", "foreground") == "#0b0b10")
    _app._apply_theme("Graphite")
    _root.update()
    _root.update_idletasks()
    check("switching back restores the Graphite window",
          _root.cget("bg") == "#0a0a0b"
          and _app._card_frames["cpu"].cget("bg") == "#1e1e21"
          and str(_app._card_bars["cpu"].cget("bg")) == "#4ade80")

    # Settings dropdowns and number boxes must drive the same
    # switch: picking a theme in Settings saves it and repaints
    # the live window (regression: the dropdown callbacks closed
    # over the loop variable, so every dropdown validated its
    # pick against the LAST settings entry's choices instead of
    # its own — the theme pick was silently rejected and the box
    # snapped back to Graphite, and the opacity box raised
    # KeyError. The same late binding hit every choice dropdown
    # and the one number box, so they are covered here too).
    _saved_theme = _app._settings.get("theme", "Graphite")
    _saved_window = _app._settings.get("chart_window", "1 minute")
    _saved_opacity = _app._settings.get("mini_opacity", 90)

    def _find_menu(win, *labels):
        """The OptionMenu whose menu lists all of ``labels``."""
        found = []

        def _walk(widget):
            for child in widget.winfo_children():
                # An OptionMenu's widget class is "Menubutton".
                if child.winfo_class() == "Menubutton":
                    try:
                        menu = child["menu"]
                    except tk.TclError:
                        menu = None
                    if menu is not None:
                        names = [menu.entrycget(i, "label")
                                 for i in range(menu.index("end") + 1)]
                        if all(label in names for label in labels):
                            found.append((child, menu))
                _walk(child)

        _walk(win)
        return found[0] if found else (None, None)

    _app._show_settings()
    _root.update()
    _root.update_idletasks()
    _win = _app._settings_window
    _button, _menu = _find_menu(_win, "Graphite", "Sky")
    check("settings window has a theme dropdown",
          _button is not None and _menu is not None)
    _menu.invoke(_menu.index("Sky"))
    _root.update()
    _root.update_idletasks()
    check("picking Sky in Settings saves the theme and repaints",
          _app._settings.get("theme") == "Sky"
          and app_mod.THEME_NAME == "Sky"
          and _root.cget("bg") == "#0e1319")
    # A theme switch reopens the Settings window in the new
    # scheme (deferred with after(0)); the reopened window is
    # the one to use for the next picks.
    _win = _app._settings_window
    _button, _menu = _find_menu(_win, "1 minute", "5 minutes")
    check("settings window has a chart-window dropdown",
          _button is not None and _menu is not None)
    _menu.invoke(_menu.index("5 minutes"))
    _root.update()
    _root.update_idletasks()
    check("picking 5 minutes in Settings saves the chart window",
          _app._settings.get("chart_window") == "5 minutes")
    # Mini Mode opacity is the only number box in Settings.
    # The window must be mapped for focus events to dispatch
    # (the root is withdrawn for the rest of this file), so
    # deiconify it for this step.
    _root.deiconify()
    _root.update()
    _root.update_idletasks()
    _entry = None

    def _find_entry(widget):
        global _entry
        for child in widget.winfo_children():
            if child.winfo_class() == "Entry":
                _entry = child
            _find_entry(child)

    _find_entry(_app._settings_window)
    check("settings window has the opacity number box",
          _entry is not None)
    _entry.focus_set()
    _entry.delete(0, "end")
    _entry.insert(0, "80")
    _root.focus_set()
    _root.update()
    _root.update_idletasks()
    check("typing 80 in the opacity box saves it",
          _app._settings.get("mini_opacity") == 80)
    # Leave the settings as they were found.
    _button, _menu = _find_menu(_win, "Graphite", "Sky")
    _menu.invoke(_menu.index(_saved_theme))
    _root.update()
    _root.update_idletasks()
    _button, _menu = _find_menu(_app._settings_window,
                                "1 minute", "5 minutes")
    _menu.invoke(_menu.index(_saved_window))
    _root.update()
    _root.update_idletasks()
    _find_entry(_app._settings_window)
    _entry.focus_set()
    _entry.delete(0, "end")
    _entry.insert(0, str(_saved_opacity))
    _root.focus_set()
    _root.update()
    _root.update_idletasks()
    check("settings restored to their previous values",
          _app._settings.get("theme") == _saved_theme
          and _app._settings.get("chart_window") == _saved_window
          and _app._settings.get("mini_opacity") == _saved_opacity)
    _root.destroy()

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
