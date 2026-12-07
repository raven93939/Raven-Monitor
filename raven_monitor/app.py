"""Raven Monitor — tkinter + matplotlib user interface.

Dark-themed live dashboard with a grouped, spacious look:
near-black panels, one restrained accent, and gradient-style
fills under the charts. All sensor reading is done by
``collector.Collector``; FPS tracking is done by ``fps.FpsTracker``
(PresentMon on Windows). This module only displays values, draws
the scrolling charts, and handles the controls (refresh rate,
pause/resume, clear history, CSV logging, FPS target, the
"Customise view" visibility toggles and the Settings window in
``settings``), the live temperature alerts (``alerts``), the
system tray (``tray``), the session share / compare windows
(``share`` / ``compare``), the in-game overlay (``overlay``,
toggled by the global hotkey in ``hotkey``), the top-processes
window (``processes``) and the sensor details window (min / max /
average per sensor, tracked by the collector).

FPS tracking is Windows-only. On Linux the FPS cards, the FPS
chart, the FPS tracking row and the FPS toggles are removed
entirely (gated on ``fps.FPS_SUPPORTED``), instead of being shown
as N/A. No MangoHud or other Linux FPS replacement is included.
"""

from __future__ import annotations

import os
import queue
import threading
import uuid
import webbrowser
from collections import deque

# matplotlib (and numpy, which it pulls in) is the app's biggest
# single memory cost — roughly 40 MB of the ~104 MB steady state —
# so it is imported lazily, the first time the charts are actually
# built, instead of at startup (see _load_matplotlib /
# _ensure_charts). Nothing at module level or in __init__ touches
# it; the only sites that need it are _rebuild_charts (via the
# loader below) and apply_theme, which skips its rcParams update
# until matplotlib exists.
_mpl = None
_Figure = None
_FigureCanvasTkAgg = None


def _load_matplotlib():
    """Import matplotlib on first use.

    Returns (mpl, Figure, FigureCanvasTkAgg). The TkAgg backend is
    selected before anything else touches matplotlib, exactly as
    the old top-level import did. Importing twice is a no-op.
    """
    global _mpl, _Figure, _FigureCanvasTkAgg
    if _mpl is None:
        import matplotlib

        matplotlib.use("TkAgg")
        import matplotlib as mpl
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

        _mpl, _Figure, _FigureCanvasTkAgg = mpl, Figure, FigureCanvasTkAgg
    return _mpl, _Figure, _FigureCanvasTkAgg

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .advisor import analyse as analyse_session, too_short_for_advice
from .alerts import (
    ALERT_SENSORS,
    MAX_CONDITIONS_PER_RULE,
    AlertEngine,
    AlertRule,
    Condition,
    default_alert_rules,
)
from .autostart import autostart_enabled, set_autostart
from .benchmark import (
    BenchmarkResult,
    BenchmarkRunner,
    BenchmarkStore,
    compare_results,
)
from .collector import Collector, lhm_diagnosis, open_log_file, write_log_row
from .compare import compare_sessions
from .hotkey import (
    DEFAULT_HOTKEY,
    DEFAULT_MINI_HOTKEY,
    MINI_HOTKEY_CHOICES,
    HotkeyManager,
)
from .minimode import (
    DEFAULT_MINI_CORNER,
    DEFAULT_MINI_OPACITY,
    MiniModeState,
    MiniModeWindow,
    available_metrics,
    coerce_corner,
)
import raven_monitor.minimode as minimode_mod
from .overlay import OverlayLayout, OverlayWindow
import raven_monitor.overlay as overlay_mod
from .processes import (
    PROCESS_REFRESH_SECONDS,
    SORT_CPU,
    SORT_MEMORY,
    TopProcesses,
)
from .fps import (
    FPS_SUPPORTED,
    FpsTracker,
    auto_detect_target,
    detect_running_game,
    exe_name_from_path,
    presentmon_available,
)
from .session import SessionRecorder, SessionStore, SessionSummary, format_duration
from .settings import (
    CARD_ITEMS,
    CHART_ITEMS,
    chart_window_seconds,
    default_config_path,
    is_visible,
    load_config,
    save_alert_rules,
    save_config,
    settings_for_platform,
    visible_charts,
)
from .steam import (
    SteamGame,
    find_installed_games,
    find_steam_install,
    game_name_for_exe,
    is_process_running,
    pick_game_exe,
)
from .share import render_share_card, share_text
import raven_monitor.share as share_mod
from .themes import (
    AMBER,
    DEFAULT_THEME,
    GREEN,
    PURPLE,
    RED,
    TEAL,
    get_theme,
    theme_names,
)
from .tray import TrayController, tray_available
import raven_monitor.tray as tray_mod
from .paths import project_root
from .update_checker import (
    RELEASES_PAGE_URL,
    fetch_latest_version,
    is_newer,
)

# ---------------------------------------------------------------------------
# Theme — five colour schemes from one table (see themes.py).
#
# tkinter has no CSS: there are no true gradients, rounded corners or
# drop shadows for frames. The modern feel here is therefore done with
# what tkinter / matplotlib can actually do: three depths of dark
# charcoal (background < panel < card), soft borders, an accent pair
# (ACCENT -> ACCENT_LIGHT) used as a two-tone title and a 1-D
# gradient bar drawn on a Canvas, one restrained accent for the
# grouped readings (a soft green bar under each row in the default
# Graphite scheme — see CARD_COLOURS), and layered alpha fills
# under the chart lines. Rounded corners were tried and left out:
# tkinter frames are rectangles, and faking rounded cards on a
# canvas would have made the hover effect and the dynamic layout
# fragile for no real gain — a clean flat design with a clear
# depth hierarchy instead.
#
# The active theme's values live in the module constants below
# (BG, PANEL, ...), which is what every widget builder in this
# module reads. apply_theme(name) swaps them all at once — and
# the copies in overlay.py, minimode.py, share.py and tray.py —
# and the app then rebuilds the main window, so switching in
# Settings applies instantly with no restart. Graphite is the
# default; Emerald is the green scheme the app shipped since
# v1.4.0; Sky is the original sky-blue scheme; Violet is
# purple on near-black; Amber is warm gold on charcoal;
# Crimson is red, Rose is pink, Cyan is cyan, Lime is lime,
# Magenta is pink-purple, and Nord is blue-grey with a
# frost-blue accent.
#
# Primary buttons carry the accent fill with DARK text (the
# background colour): white text on a bright accent is only
# ~1.9:1 contrast, dark text is ~9.9:1 on Emerald. The
# per-metric colours stay distinguishable from the accent: GPU
# lines are teal #2dd4bf, FPS stays bright green #3ddc84, temps
# stay red / amber / orange, RAM purple and frame time fuchsia.
# The card group colours (CARD_COLOURS) are a separate system
# from the chart colours: in the older themes a card's colour
# says which group it belongs to, a chart line's colour says
# which line it is. In Graphite every group colour is the one
# accent, so the grouped layout reads as black/grey with green
# highlights and no colour-coding at all.
# ---------------------------------------------------------------------------

# The theme the module constants below describe (Graphite until
# apply_theme is called, e.g. at startup from the saved setting).
THEME_NAME = DEFAULT_THEME
_ACTIVE_THEME = get_theme(DEFAULT_THEME)

BG = _ACTIVE_THEME["bg"]
PANEL = _ACTIVE_THEME["panel"]
# Cards sit one step lighter than panels, so the window reads in
# three depths: background < panel < card.
CARD = _ACTIVE_THEME["card"]
CARD_HOVER = _ACTIVE_THEME["card_hover"]
PANEL_HOVER = _ACTIVE_THEME["panel_hover"]
PANEL_BORDER = _ACTIVE_THEME["panel_border"]
TEXT = _ACTIVE_THEME["text"]
MUTED = _ACTIVE_THEME["muted"]
ACCENT = _ACTIVE_THEME["accent"]
ACCENT_LIGHT = _ACTIVE_THEME["accent_light"]

CARD_FONT = ("Segoe UI", 10)
# Bottom control bars: the buttons are ttk.Buttons on the "clam"
# theme (forced in _build_ui), because clam is Tk's own
# cross-platform theme — it honours background, border colour and
# padding identically on Windows and Linux, where the native
# themes ignore most of those options. The raw tk.Buttons the
# bars used to use ignored the ttk styles entirely, which is why
# they rendered as flat, borderless text boxes in the platform
# default font, with three different paddings across the rows.
BTN_FONT = ("Segoe UI", 10)
BTN_FONT_BOLD = ("Segoe UI", 10, "bold")
# Disabled buttons keep a panel background and muted text, so a
# greyed-out button still reads as a button rather than text.
BTN_DISABLED_BG = _ACTIVE_THEME["btn_disabled_bg"]
BTN_PRIMARY_DISABLED_BG = _ACTIVE_THEME["btn_primary_disabled_bg"]
BTN_PRIMARY_DISABLED_FG = _ACTIVE_THEME["btn_primary_disabled_fg"]
# 14 pt, not 15: the grouped rows below leave plenty of room,
# and 14 pt still keeps the longest values ("17.00 MB/s /
# 221.2 KB/s", "7.52 / 7.7 GB (97 %)") fitting inside their
# rows at 1024x768 (see tests/test_cards_layout.py) while
# staying clearly dominant.
VALUE_FONT = ("Segoe UI", 14, "bold")
TITLE_FONT = ("Segoe UI", 18, "bold")
SUBTITLE_FONT = ("Segoe UI", 9)

# Left navigation sidebar (see _build_sidebar).
#
# The sidebar is 200 px wide when expanded and 56 px as an
# icon rail when collapsed; below a narrow window it hides
# entirely, leaving the ☰ button in the header as the way back.
# The widths are not arbitrary: the longest row value
# ("17.00 MB/s / 221.2 KB/s", 225 px at 14 pt bold) needs its
# group column to stay wide, and every sidebar pixel costs a
# third of a pixel of column width (three groups across the
# top row). Measured on this VM, the worst row has ample slack
# at 1180x980 and at 1024x768 (the 1024 case already clipped
# by 11 px without any sidebar in the old card grid — a
# pre-existing marginal fit, see tests/test_sidebar.py). So the
# expanded sidebar needs a window of at least ~1300 px and
# the rail needs ~1150 px (see the thresholds below).
# Below 1150 the sidebar hides, so the layout at 1024x768 is
# exactly the pre-sidebar one — no worse.
SIDEBAR_WIDTH = 200
SIDEBAR_RAIL_WIDTH = 56
SIDEBAR_EXPAND_MIN_WIDTH = 1300
SIDEBAR_RAIL_MIN_WIDTH = 1150
SIDEBAR_FONT = ("Segoe UI", 10)
SIDEBAR_HEADER_FONT = ("Segoe UI", 8, "bold")

# Group colour for each stat row — the colour the row's bar
# (and, in the overlay / Mini Mode, the metric's label) is
# drawn in. In the older themes this was the colour-coding the
# card grid was read by (CPU emerald, GPU teal, system purple,
# FPS green, temps red / amber / orange). In the default
# Graphite theme every entry is the one soft-green accent, so
# the grouped layout has no colour-coding at all — just
# black/grey with green bars. The map is mutated in place by
# apply_theme (never rebound), so anything holding a reference
# to it stays valid.
CARD_COLOURS = dict(_ACTIVE_THEME["card_colours"])


def _hex_to_rgb(hex_colour: str) -> tuple[int, int, int]:
    hex_colour = hex_colour.lstrip("#")
    return tuple(int(hex_colour[i : i + 2], 16) for i in (0, 2, 4))


def _blend_hex(start: str, end: str, t: float) -> str:
    """Linear blend between two hex colours; t=0 gives start, t=1 end."""
    r1, g1, b1 = _hex_to_rgb(start)
    r2, g2, b2 = _hex_to_rgb(end)
    return "#%02x%02x%02x" % (
        round(r1 + (r2 - r1) * t),
        round(g1 + (g2 - g1) * t),
        round(b1 + (b2 - b1) * t),
    )

# Charts shown, in order: (key, title, unit, colour, max value)
# The FPS chart's max is a display ceiling, not a target: any PC
# can exceed it and the axis rescales in _redraw_charts. The
# frame-time chart plots the per-frame time (ms) of the most
# recent frame each tick — the slow tail shows up as spikes, which
# is exactly what a stutter looks like on a chart. It is fed by
# the same PresentMon frame times as the FPS chart. Colours come
# from the active theme's chart_colours, so switching themes
# re-colours the lines too.
def _charts_for_theme(theme: dict) -> list:
    colours = theme["chart_colours"]
    charts = [
        ("cpu_percent", "CPU usage", "%", colours["cpu_percent"], 100),
        ("cpu_temp_c", "CPU temperature", "°C", colours["cpu_temp_c"], 100),
        ("gpu_util_percent", "GPU usage", "%",
         colours["gpu_util_percent"], 100),
        ("gpu_temp_c", "GPU temperature", "°C",
         colours["gpu_temp_c"], 100),
        ("gpu_hotspot_c", "GPU hotspot", "°C",
         colours["gpu_hotspot_c"], 100),
        ("ram_percent", "RAM usage", "%", colours["ram_percent"], 100),
        ("fps_current", "FPS", "FPS", colours["fps_current"], 240),
        ("frame_time_ms", "Frame time", "ms",
         colours["frame_time_ms"], 50),
    ]
    # On Linux there is no FPS tracking (no PresentMon), so the FPS
    # chart and the frame-time chart are dropped from the chart list
    # entirely — history, the chart grid and _redraw_charts all
    # follow this list, so nothing else needs a special case for it.
    if not FPS_SUPPORTED:
        charts = [chart for chart in charts
                  if chart[0] not in ("fps_current", "frame_time_ms")]
    return charts


CHARTS = _charts_for_theme(_ACTIVE_THEME)

# Chart time windows, in seconds (the Settings choice labels are
# the keys of CHART_WINDOWS in settings.py). The default is 60 s,
# exactly as before — a longer window only applies when the user
# picks it. History is stored as one sample per second and
# trimmed to the window, so the longest window holds 1,800
# samples: about 14 KB per metric in the deque, and the charts
# are downsampled for display (see _downsample) so drawing
# stays fast.
DEFAULT_HISTORY_SECONDS = 60
MAX_HISTORY_SECONDS = 1800
MAX_HISTORY_SAMPLES = MAX_HISTORY_SECONDS + 2
# The charts draw at most this many points per line. Longer
# windows are downsampled to this, so a 30-minute window costs
# no more drawing time than a 1-minute one.
MAX_CHART_POINTS = 300

# Fired-alert history (see _tick / _end_session) is only ever
# read to count the alerts inside one session. _end_session
# prunes everything up to the session it just closed, but a
# flapping rule with no session ever running could still grow
# the list for the whole run — cap it as a backstop (2,000
# events is a few hundred KB at most).
MAX_ALERT_EVENTS = 2000

# Chart lookup by key, built once: _redraw_charts used to rebuild
# this dict from CHARTS on every 1 s tick.
_CHART_BY_KEY = {c[0]: c[1:] for c in CHARTS}

# The header gradient bar's 120 blended colours, computed once at
# import: _draw_gradient_bar used to re-blend all 120 on every
# window resize.
_GRADIENT_STEPS = 120
_GRADIENT_COLOURS = tuple(
    _blend_hex(ACCENT, ACCENT_LIGHT, i / (_GRADIENT_STEPS - 1))
    for i in range(_GRADIENT_STEPS)
)


def apply_theme(name: object) -> str:
    """Swap the active theme to ``name``; returns the resolved name.

    Unknown names fall back to the default theme (Graphite).
    Updates every module constant above (surfaces, accent,
    button greys), the card group colours (mutated in place, so
    references stay valid), the chart list and the gradient
    colours, the copies in overlay.py / minimode.py / share.py /
    tray.py, and the matplotlib colours (the next figure is
    built from them). Headless-safe: it touches no widgets and
    needs no display — the app rebuilds its windows afterwards
    (see RavenMonitorApp._apply_theme). Widgets that already
    exist keep their old colours until that rebuild.
    """
    global THEME_NAME, _ACTIVE_THEME
    global BG, PANEL, CARD, CARD_HOVER, PANEL_HOVER, PANEL_BORDER
    global TEXT, MUTED, ACCENT, ACCENT_LIGHT
    global BTN_DISABLED_BG, BTN_PRIMARY_DISABLED_BG
    global BTN_PRIMARY_DISABLED_FG, CHARTS, _CHART_BY_KEY
    global _GRADIENT_COLOURS
    resolved = name if isinstance(name, str) and name in theme_names() \
        else DEFAULT_THEME
    theme = get_theme(resolved)
    THEME_NAME = resolved
    _ACTIVE_THEME = theme
    BG = theme["bg"]
    PANEL = theme["panel"]
    CARD = theme["card"]
    CARD_HOVER = theme["card_hover"]
    PANEL_HOVER = theme["panel_hover"]
    PANEL_BORDER = theme["panel_border"]
    TEXT = theme["text"]
    MUTED = theme["muted"]
    ACCENT = theme["accent"]
    ACCENT_LIGHT = theme["accent_light"]
    BTN_DISABLED_BG = theme["btn_disabled_bg"]
    BTN_PRIMARY_DISABLED_BG = theme["btn_primary_disabled_bg"]
    BTN_PRIMARY_DISABLED_FG = theme["btn_primary_disabled_fg"]
    CARD_COLOURS.clear()
    CARD_COLOURS.update(theme["card_colours"])
    CHARTS = _charts_for_theme(theme)
    _CHART_BY_KEY = {c[0]: c[1:] for c in CHARTS}
    _GRADIENT_COLOURS = tuple(
        _blend_hex(ACCENT, ACCENT_LIGHT, i / (_GRADIENT_STEPS - 1))
        for i in range(_GRADIENT_STEPS))
    overlay_mod.set_theme(theme)
    minimode_mod.set_theme(theme)
    share_mod.set_theme(theme)
    tray_mod.set_theme(theme)
    # Only once matplotlib exists (lazy — see _load_matplotlib):
    # before the charts are first built there is nothing to
    # recolour, and _rebuild_charts re-applies these same values
    # from the current theme when it builds the figure.
    if _mpl is not None:
        _mpl.rcParams.update({
            "figure.facecolor": PANEL,
            "axes.facecolor": PANEL,
            "axes.edgecolor": PANEL_BORDER,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": TEXT,
        })
    return resolved

# Blitting (see _redraw_charts): axis limits are only re-applied
# when they move by more than these tolerances, so the cached
# chart background stays valid across ticks and the figure is
# re-rendered only when something actually changed. The
# differences this allows are far below what the eye can see
# (half a second on a 60 s axis, 5% on a temperature axis),
# and the tick labels never change because of them.
_XLIM_EXTEND_TOLERANCE_S = 0.5
_XLIM_SHRINK_TOLERANCE_S = 2.0
_YLIM_REL_TOLERANCE = 0.05
_YLIM_MIN_TOLERANCE = 1.0

_SEGOE_UI_CACHE: bool | None = None


def _has_segoe_ui(root) -> bool:
    """True when the "Segoe UI" font is installed (Windows).

    Asked through tkinter's font list, not matplotlib's
    font_manager — importing that costs ~0.35 s at startup for
    a question Tk can already answer. Cached per process.
    """
    global _SEGOE_UI_CACHE
    if _SEGOE_UI_CACHE is None:
        try:
            import tkinter.font as _tkfont
            _SEGOE_UI_CACHE = (
                "Segoe UI" in _tkfont.families(root))
        except Exception:
            _SEGOE_UI_CACHE = False
    return _SEGOE_UI_CACHE


# ---------------------------------------------------------------------------
# Formatting helpers — "N/A" is always shown for missing sensors
# ---------------------------------------------------------------------------

def fmt_temp(value: float | None) -> str:
    return f"{value:.0f} °C" if value is not None else "N/A"


def fmt_percent(value: float | None) -> str:
    return f"{value:.1f} %" if value is not None else "N/A"


def fmt_mhz(value: float | None) -> str:
    if value is None:
        return "N/A"
    return f"{value / 1000:.2f} GHz" if value >= 1000 else f"{value:.0f} MHz"


def fmt_gb(value: float | None) -> str:
    return f"{value:.2f} GB" if value is not None else "N/A"


def fmt_watts(value: float | None) -> str:
    return f"{value:.0f} W" if value is not None else "N/A"


def fmt_fps(value: float | None) -> str:
    return f"{value:.0f} FPS" if value is not None else "N/A"


def fmt_frame_ms(value: float | None) -> str:
    return f"{value:.1f} ms" if value is not None else "N/A"


def fmt_rate(bytes_per_sec: float) -> str:
    """Human-readable B/s, KB/s or MB/s."""
    if bytes_per_sec >= 1024 * 1024:
        return f"{bytes_per_sec / (1024 * 1024):.2f} MB/s"
    if bytes_per_sec >= 1024:
        return f"{bytes_per_sec / 1024:.1f} KB/s"
    return f"{bytes_per_sec:.0f} B/s"


def _fmt_score(score: int | None, throughput: float | None,
               unit: str) -> str:
    """A benchmark part as "1,234  (845.7 MB/s)" — or "—" if unmeasured."""
    if score is None:
        return "—"
    if throughput is None:
        return f"{score:,}"
    return f"{score:,}  ({throughput:,.1f} {unit})"


def fmt_uptime(seconds: float) -> str:
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _lhm_na_reason() -> str:
    """One-line CPU-temperature N/A reason, from the LHM diagnosis.

    The old blanket "Needs LibreHardwareMonitor running" was
    wrong whenever the monitor WAS running: the usual case is
    LibreHardwareMonitor open but not elevated, so its WMI
    provider publishes no sensors at all. Short on purpose —
    the card note has no wraplength.
    """
    try:
        diag = lhm_diagnosis()
    except Exception:
        return "Needs LibreHardwareMonitor running"
    stage = diag.get("stage")
    running = bool(diag.get("lhm_running"))
    if stage == "wmi_missing":
        return "WMI bridge unavailable"
    if stage == "namespace_missing":
        if running:
            return ("LibreHardwareMonitor is running — "
                    "run it as administrator")
        return "LibreHardwareMonitor not running"
    if stage == "no_sensors":
        if running:
            return ("No sensors from LibreHardwareMonitor — "
                    "run it as administrator")
        return "LibreHardwareMonitor not running"
    if stage == "no_cpu_temp":
        return "No CPU temperature sensor reported"
    if stage == "ok":
        return "Not reported on this setup"
    return "Needs LibreHardwareMonitor running"


def _lhm_diagnostics_text() -> str:
    """Plain-English LibreHardwareMonitor diagnostics, or "".

    For the Sensor details window (Windows only): the failure
    stage, what to do about it, and the PowerShell check that
    shows what WMI actually publishes. Not gated on platform
    here — the window only shows it on Windows — so the text
    stays testable on Linux.
    """
    try:
        diag = lhm_diagnosis()
    except Exception:
        return ""
    stage = diag.get("stage")
    running = bool(diag.get("lhm_running"))
    check = ("Check in PowerShell: Get-CimInstance -Namespace "
             "root/LibreHardwareMonitor -ClassName Sensor | "
             "Where-Object SensorType -eq Temperature")
    if stage == "ok":
        return ("LibreHardwareMonitor: connected, CPU temperature "
                "available.")
    if stage == "wmi_missing":
        return ("LibreHardwareMonitor: the 'wmi' bridge could not "
                "be imported. The app bundles it, so reinstall if "
                "this persists; when running from source, "
                "pip install wmi.")
    if stage == "namespace_missing":
        seen = ("LibreHardwareMonitor looks running, but " if running
                else "")
        return (f"LibreHardwareMonitor: {seen}no WMI namespace "
                "found. Download LibreHardwareMonitor, run it as "
                "administrator and keep it open, then restart "
                f"Raven Monitor. {check}")
    if stage == "no_sensors":
        return ("LibreHardwareMonitor is running, but its WMI "
                "provider publishes no sensors — it was probably "
                "not started as administrator. Close it, "
                "right-click it and choose 'Run as administrator', "
                "and keep it open. " + check)
    if stage == "no_cpu_temp":
        return ("LibreHardwareMonitor is running, but it reports "
                "no CPU temperature sensor on this PC. " + check)
    return ("LibreHardwareMonitor: CPU temperature needs "
            "LibreHardwareMonitor running as administrator. " + check)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

class RavenMonitorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Raven Monitor")
        # 1400 wide by default: the left sidebar (see
        # _build_sidebar) takes 200 px, and the card grid still
        # needs its full width — at the old 1180 default the
        # sidebar would have squeezed the longest card values.
        self.root.geometry("1400x980")
        self.root.configure(bg=BG)
        # Small windows are usable too: the middle content scrolls
        # and the controls / FPS rows are pinned to the bottom, so
        # nothing essential is ever clipped off-screen.
        self.root.minsize(900, 700)
        # The sidebar follows the window width (see
        # _on_root_configure): expanded at >= 1300 px, an icon
        # rail at 1150-1299 px, hidden below 1150 px. The ☰
        # button in the header overrides it for the session.
        self.root.bind("<Configure>", self._on_root_configure)

        # On Linux there is no FPS tracker at all (PresentMon is
        # Windows-only), so the collector's FPS fields stay None and
        # no FPS UI is built. On Windows behaviour is unchanged.
        self.collector = Collector(
            fps_tracker=FpsTracker() if FPS_SUPPORTED else None)
        self.fps_tracker = self.collector.fps_tracker
        self._fps_btn: ttk.Button | None = None
        self._fps_entry: tk.Entry | None = None
        self.fps_target_var = tk.StringVar(value="")
        self._fps_status_var = tk.StringVar(
            value=self._fps_status_text())
        self.interval_s = tk.IntVar(value=1)
        self.paused = False
        self.logging_enabled = tk.BooleanVar(value=False)
        self._log_fh = None
        self._log_path: str | None = None

        # Gaming sessions (see session.py / advisor.py): the recorder
        # is None when no session is running. The store is the
        # sessions.json history.
        self._session_recorder: SessionRecorder | None = None
        self._session_store = SessionStore()
        self._session_btn: ttk.Button | None = None
        # "Game detected?" prompt: asked at most once per app run.
        self._game_prompt_asked = False

        # Alert rules (see alerts.py): the engine is fed every
        # tick. Fired alerts are recorded with their timestamps
        # so the session summary can count them. The rules
        # themselves are loaded with the config, below.
        self._alert_rules: list[AlertRule] = []
        self._alerts = AlertEngine()
        self._alert_events: list = []
        self._alert_banner: tk.Frame | None = None
        self._alert_banner_var = tk.StringVar(value="")
        self._alert_resume_btn: tk.Button | None = None
        # System tray (see tray.py): optional — the controller
        # degrades to "not available" without pystray installed.
        self._tray = TrayController(
            self.root.after, self._restore_from_tray,
            self._quit_from_tray)
        self._really_quitting = False
        # Set when the tray icon could not be created: the next
        # close then quits for real instead of minimising again
        # (otherwise the app could never be closed at all).
        self._tray_failed = False

        # Scrolling history: timestamps + one deque per charted metric.
        # The deques are hard-bounded to the longest window (30 min
        # plus a spare sample), so a longer chart window can never
        # grow memory without limit — _append_history also trims
        # to the window the user picked.
        self.times: deque[float] = deque(maxlen=MAX_HISTORY_SAMPLES)
        self.history: dict[str, deque] = {
            key: deque(maxlen=MAX_HISTORY_SAMPLES) for key, *_ in CHARTS
        }

        # Card labels: last formatted string per card, so
        # _update_cards only touches a label when its text actually
        # changed (setting a StringVar re-renders its label even
        # when the text is identical).
        self._card_last: dict[str, str] = {}

        # Chart blitting (see _redraw_charts): the cached
        # background (axes, grid, labels — everything except the
        # lines and fills), the figure size it was captured at,
        # and the axis limits currently applied per chart.
        self._chart_bg = None
        self._chart_bg_size: tuple[float, float] | None = None
        self._chart_limits: dict[str, tuple[float, float, float, float]] = {}
        # True once the charts have been built (lazy — see
        # _ensure_charts): matplotlib is only imported and the
        # figure only created the first time the user looks at
        # the charts, so a run that never scrolls down never
        # pays their ~55 MB.
        self._charts_built = False
        # True when a tick skipped the chart repaint because the
        # charts were not on screen (see _charts_visible): the
        # next scroll back to them repaints immediately instead
        # of waiting for the next tick.
        # True while a _redraw_charts is already queued on idle
        # (see _on_chart_canvas_configure): resize drags fire
        # many Configure events, and each must not queue another.
        self._chart_redraw_pending = False
        self._card_vars: dict[str, tk.StringVar] = {}
        # One-line N/A reasons (see _na_reason): the label per
        # card, and the reason last shown per card, so packing
        # only changes when the reason changes.
        self._card_notes: dict[str, tk.Label] = {}
        self._card_note_last: dict[str, str | None] = {}
        self._overview_vars: dict[str, tk.StringVar] = {}
        self._overview_value_labels: list = []
        self._status_var = tk.StringVar(value="● LIVE — updating every 1 s")

        # Visibility toggles ("Customise view") and feature
        # settings (Settings window). Both live in config.json;
        # everything is visible / default on first run or if the
        # file is missing/corrupt (see settings.py).
        self._config_path = default_config_path()
        _config = load_config(self._config_path)
        self._visibility: dict[str, bool] = _config["visible"]
        self._settings: dict = _config["settings"]
        # Theme (Settings > "Colour theme"): applied before the
        # UI is built, so the first paint is already in the right
        # scheme. An unknown saved name falls back to the default
        # theme (see apply_theme).
        apply_theme(self._settings.get("theme", DEFAULT_THEME))
        self._settings["theme"] = THEME_NAME
        # Auto-start (Settings > "Start Raven Monitor when my PC
        # starts"): the checkbox shows the truth — if the entry
        # was removed outside the app, the setting follows it.
        self._settings["auto_start"] = autostart_enabled()
        # Alert rules from the same config (built-in GPU/CPU rules
        # on first run, or migrated from the old threshold numbers
        # — see settings.py).
        self._alert_rules = list(_config["alert_rules"])
        self._alerts.set_rules(list(self._alert_rules))
        # Chart time window (Settings > "Chart time window"):
        # how much history the charts keep. Default 60 s, exactly
        # as before — a longer window only applies when the user
        # picks it (see _append_history / _redraw_charts).
        self._history_seconds = chart_window_seconds(
            self._settings.get("chart_window", "1 minute"))
        # In-game overlay (see overlay.py / hotkey.py): the saved
        # box layout (or the platform defaults on first run), the
        # open window (None while closed) and the global hotkey
        # manager (None until _apply_settings_to_ui starts it).
        # The overlay shows the latest sample from the main tick —
        # it never samples anything itself.
        self._overlay_layout = OverlayLayout.from_dict(
            _config.get("overlay"), FPS_SUPPORTED)
        self._overlay_window: OverlayWindow | None = None
        self._hotkey_manager: HotkeyManager | None = None
        # Mini Mode (see minimode.py): the compact strip's saved
        # metrics / position / opacity, the open strip (None
        # while closed) and its own global hotkey manager (its
        # own Win32 hotkey id, so it never interferes with the
        # overlay's). Like the overlay it shows the latest
        # sample from the main tick — it never samples itself.
        self._mini_state = MiniModeState.from_dict(
            _config.get("mini_mode"), FPS_SUPPORTED)
        self._mini_window: MiniModeWindow | None = None
        self._mini_hotkey_manager: HotkeyManager | None = None
        # True while the strip is open because auto-show opened
        # it for FPS tracking: only then does stopping tracking
        # close it again (a strip the user opened themselves is
        # never closed for them).
        self._mini_auto_opened = False
        # The Settings window, while open (None otherwise) — the
        # theme switch rebuilds it so it repaints in the new
        # scheme instead of keeping the old colours.
        self._settings_window: tk.Toplevel | None = None
        # Update checker (see update_checker.py): the version a
        # check found (None when none found yet) and the corner
        # label showing it — the label is created in
        # _build_controls and rebuilt with the window on a theme
        # switch, while the found version survives the rebuild.
        self._update_available_version: str | None = None
        self._update_label: tk.Label | None = None
        # The Settings window's manual-check result line, while
        # that window is open (None otherwise).
        self._update_status_var: tk.StringVar | None = None
        # The background check posts (latest, status_var) tuples
        # here; _poll_update_result on the main thread picks them
        # up. _update_pending counts checks still in flight.
        self._update_queue: queue.Queue = queue.Queue()
        self._update_pending = 0
        # Benchmark mode (see benchmark.py): the store for past
        # runs, the run state, and the dialog's widgets (None
        # while the dialog is closed). The worker thread posts
        # ("progress", ...) and ("done", ...) tuples here; the
        # main thread applies them with _poll_benchmark — the
        # worker never touches tkinter itself.
        self._benchmark_store = BenchmarkStore()
        self._benchmark_running = False
        self._benchmark_queue: queue.Queue = queue.Queue()
        self._benchmark_cancel: threading.Event | None = None
        self._benchmark_window: tk.Toplevel | None = None
        self._benchmark_result: BenchmarkResult | None = None
        self._benchmark_previous_result: BenchmarkResult | None = None
        self._benchmark_stage_var: tk.StringVar | None = None
        self._benchmark_bar: ttk.Progressbar | None = None
        self._benchmark_run_btn: ttk.Button | None = None
        self._benchmark_cancel_btn: ttk.Button | None = None
        self._benchmark_body: tk.Frame | None = None
        self._latest_sample = None
        # Top processes (see processes.py): the cached listing and
        # the window showing it (None while closed).
        self._processes = TopProcesses()
        self._processes_window: tk.Toplevel | None = None
        self._sensor_window: tk.Toplevel | None = None
        self._alerts_window: tk.Toplevel | None = None
        self._view_vars: dict[str, tk.BooleanVar] = {}
        self._card_frames: dict[str, tk.Frame] = {}
        # Grouped layout (see _build_cards): one frame per group
        # (CPU / GPU / Memory / System / FPS), each holding its
        # metric rows in display order (_group_rows). _card_frames
        # maps every metric key to its row frame (the RAM "row"
        # is the donut panel). _card_order is the non-FPS keys in
        # display order; _fps_keys the FPS keys (Windows only).
        # _apply_visibility packs / forgets the rows and grids /
        # ungrids the groups, so hiding metrics reflows with no
        # blank gaps. _cards_grid is kept as an alias for the
        # groups container, and _fps_row for the FPS group frame
        # (None on Linux), so older references keep working.
        self._groups_frame: tk.Frame | None = None
        self._groups_top: tk.Frame | None = None
        self._groups_bottom: tk.Frame | None = None
        self._group_frames: dict[str, tk.Frame] = {}
        self._group_rows: dict[str, list[str]] = {}
        self._card_bars: dict[str, tk.Frame] = {}
        self._card_bar_frac: dict[str, float] = {}
        self._core_detail_labels: dict[str, tk.Label] = {}
        self._core_detail_last: dict[str, str] = {}
        self._ram_donut_canvas: tk.Canvas | None = None
        self._ram_donut_var: tk.StringVar | None = None
        self._ram_donut_last: float | None = None
        self._cards_grid: tk.Frame | None = None
        self._card_order: list[str] = []
        self._fps_row: tk.Frame | None = None
        self._fps_keys: list[str] = []
        self._overview_frame: tk.Frame | None = None
        # Main-window chrome, rebuilt by _rebuild_ui on a theme
        # switch (see _apply_theme): the header frame, the scroll
        # canvas + scrollbar, and the pinned bottom bar.
        self._header_frame: tk.Frame | None = None
        self._scrollbar: ttk.Scrollbar | None = None
        # Left navigation sidebar (see _build_sidebar): the body
        # frame holds the sidebar and the right-hand column; the
        # sidebar's mode is "expanded" (200 px), "rail" (56 px,
        # icons only) or "hidden". _sidebar_manual is set by the
        # ☰ toggle and makes resizes leave the mode alone for
        # the rest of the session; _sidebar_active is the one
        # view item ("overview" / "charts") highlighted as the
        # current view.
        self._body_frame: tk.Frame | None = None
        self._right_frame: tk.Frame | None = None
        self._sidebar_frame: tk.Frame | None = None
        self._sidebar_items: dict = {}
        self._sidebar_sections: list = []
        self._sidebar_brand: tk.Label | None = None
        self._sidebar_collapse_btn: tk.Button | None = None
        self._sidebar_mode: str = "expanded"
        self._sidebar_manual: bool = False
        self._sidebar_last_width: int | None = None
        self._sidebar_active: str | None = "overview"
        self._view_panel: tk.Frame | None = None
        self._visible_chart_keys: tuple[str, ...] = tuple(
            visible_charts(self._visibility))
        self._view_body: tk.Frame | None = None
        self._view_expanded = False
        self._view_toggle_btn: tk.Button | None = None
        self._charts_placeholder: tk.Label | None = None

        self._after_id: str | None = None
        self._build_ui()
        self._apply_settings_to_ui()
        self._tick()
        # Shortly after launch, offer to track a game that is
        # already running (Windows only, once per run — see
        # _maybe_prompt_running_game). The delay keeps it out of
        # the way of the app starting up.
        self.root.after(1500, self._maybe_prompt_running_game)
        # Update checker: one anonymous request to GitHub in a
        # background thread, only when the setting is on. It can
        # never block startup or the tick — the result is applied
        # on the main thread, and a failed check just shows
        # nothing (see _check_for_updates).
        if self._settings.get("check_updates", True):
            self._check_for_updates()

    def _save_config(self) -> bool:
        """Save visibility + feature settings + overlay layout."""
        layout = getattr(self, "_overlay_layout", None)
        mini = getattr(self, "_mini_state", None)
        return save_config(
            self._visibility, self._settings, self._config_path,
            overlay=layout.to_dict() if layout is not None else None,
            mini_mode=mini.to_dict() if mini is not None else None)

    def _build_alert_banner(self) -> None:
        """Red alert banner under the header (hidden by default).

        Two buttons: "Resume normal" clears latched rules (the
        alert stays active until the user presses it — a rule
        that has fired does not clear itself the moment the
        temperature dips for a second), and "Dismiss" only hides
        the banner for rules that are not latched. The Resume
        button is only shown while a latched rule is waiting.
        """
        banner = tk.Frame(self._right_frame, bg="#3d1d1d",
                          highlightbackground=RED,
                          highlightthickness=1, bd=0)
        self._alert_banner = banner
        tk.Label(banner, text="⚠", font=("Segoe UI", 12, "bold"),
                 bg="#3d1d1d", fg=RED).pack(side="left", padx=(12, 4))
        # The message wraps to the banner's width (see
        # _wrap_alert_banner): a fixed wraplength here used to
        # let a long alert run past the banner's right edge in a
        # narrow window, the same way the overview values used
        # to before they were width-bound.
        self._alert_banner_label = tk.Label(
            banner, textvariable=self._alert_banner_var,
            font=("Segoe UI", 10, "bold"), bg="#3d1d1d",
            fg=TEXT, wraplength=600, justify="left")
        self._alert_banner_label.pack(
            side="left", fill="x", expand=True, pady=6)
        banner.bind("<Configure>", self._wrap_alert_banner)
        self._alert_resume_btn = tk.Button(
            banner, text="Resume normal",
            command=self._resume_alerts,
            bg="#3d1d1d", fg=TEXT, relief="flat", padx=10,
            activebackground="#4d2424", activeforeground=TEXT)
        self._alert_resume_btn.pack(side="right", padx=8)
        tk.Button(banner, text="Dismiss",
                  command=self._hide_alert_banner,
                  bg="#3d1d1d", fg=MUTED, relief="flat", padx=10,
                  activebackground="#4d2424",
                  activeforeground=TEXT).pack(side="right", padx=8)

    def _show_alert_banner(self, event) -> None:
        """Show the banner for a fired alert (latest one wins).

        The banner names the rule and why it fired, in plain
        English. When the rule is latched it says so, and the
        "Resume normal" button is shown — dismissing the banner
        does not clear a latched rule.
        """
        if self._alert_banner is None:
            return
        text = event.message
        if event.latched:
            text += " — waiting for you to resume normal."
        self._alert_banner_var.set(text)
        if self._alert_resume_btn is not None:
            if event.latched:
                self._alert_resume_btn.pack(side="right", padx=8)
            else:
                self._alert_resume_btn.pack_forget()
        # Packed before the scroll canvas: the canvas is packed
        # side="left" and would otherwise leave the banner only
        # the narrow strip of cavity to its right, instead of
        # the full-width strip under the header it is meant to
        # be (pack order decides, and the banner is only packed
        # when an alert fires — long after the canvas).
        _canvas = getattr(self, "_scroll_canvas", None)
        if _canvas is not None:
            self._alert_banner.pack(fill="x", padx=16, pady=(2, 4),
                                    before=_canvas)
        else:
            self._alert_banner.pack(fill="x", padx=16, pady=(2, 4))

    def _hide_alert_banner(self) -> None:
        """Dismiss the banner (the alert state itself is unchanged).

        Latched rules stay latched — and the banner comes back
        on the next tick while one is still waiting — so
        dismissing can never silently drop a latched alert.
        """
        self._alerts.dismiss()
        if self._alerts.banner_active():
            return
        if self._alert_banner is not None:
            self._alert_banner.pack_forget()

    def _wrap_alert_banner(self, event) -> None:
        """Keep the alert message inside the banner at any width.

        The label sits after the ⚠ icon, with the Resume /
        Dismiss buttons on the right, so the wrap width is the
        banner width less ~230 px for those. Guarded against
        repeat sets, like _wrap_overview_values.
        """
        label = getattr(self, "_alert_banner_label", None)
        if label is None or not label.winfo_exists():
            return
        width = max(200, event.width - 230)
        if label.cget("wraplength") != width:
            label.configure(wraplength=width)

    def _resume_alerts(self) -> None:
        """User pressed "Resume normal": clear latched rules."""
        self._alerts.resume_all()
        if self._alert_banner is not None:
            self._alert_banner.pack_forget()

    # -- layout ------------------------------------------------------------

    def _configure_styles(self) -> None:
        """ttk styles for the active theme (called by _build_ui
        and again by _rebuild_ui after a theme switch — the style
        values are read from the module constants at call time,
        so re-running this re-themes every ttk widget)."""
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("TButton", background=PANEL, foreground=TEXT,
                        borderwidth=1, relief="flat", padding=8)
        style.configure("TCheckbutton", background=BG, foreground=TEXT)
        style.configure("TOptionMenu", background=PANEL, foreground=TEXT)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Treeview", background=PANEL, foreground=TEXT,
                        fieldbackground=PANEL)
        style.configure("Treeview.Heading", background=PANEL,
                        foreground=TEXT)

        # Bottom-bar buttons: one shared look for every button in
        # the pinned controls, tools and FPS rows — same font and
        # padding (so every button is the same height), a 1 px
        # border in PANEL_BORDER, and a hover state. Primary
        # actions (Pause, Start FPS tracking) carry the accent in
        # bold dark text; everything else stays neutral.
        style.configure("Bar.TButton", background=PANEL,
                        foreground=TEXT, font=BTN_FONT,
                        borderwidth=1, bordercolor=PANEL_BORDER,
                        relief="flat", padding=(14, 6),
                        focuscolor=PANEL_BORDER)
        style.map("Bar.TButton",
                  background=[("active", PANEL_HOVER),
                              ("disabled", BTN_DISABLED_BG)],
                  foreground=[("disabled", MUTED)])
        style.configure("BarPrimary.TButton", background=ACCENT,
                        foreground=BG, font=BTN_FONT_BOLD,
                        borderwidth=1, bordercolor=ACCENT_LIGHT,
                        relief="flat", padding=(14, 6),
                        focuscolor=ACCENT_LIGHT)
        style.map("BarPrimary.TButton",
                  background=[("active", ACCENT_LIGHT),
                              ("disabled", BTN_PRIMARY_DISABLED_BG)],
                  foreground=[("disabled", BTN_PRIMARY_DISABLED_FG)])
        style.configure("Bar.TCheckbutton", background=BG,
                        foreground=TEXT, font=BTN_FONT)
        style.map("Bar.TCheckbutton",
                  foreground=[("disabled", MUTED)])
        style.configure("Bar.TMenubutton", background=PANEL,
                        foreground=TEXT, font=BTN_FONT,
                        borderwidth=1, bordercolor=PANEL_BORDER,
                        relief="flat", padding=(10, 5),
                        focuscolor=PANEL_BORDER)
        style.map("Bar.TMenubutton",
                  background=[("active", PANEL_HOVER)],
                  foreground=[("disabled", MUTED)])

    def _build_ui(self) -> None:
        self._configure_styles()

        # Two columns: the navigation sidebar on the left and
        # everything else on the right. The sidebar is built
        # first so it keeps the left edge when it is re-packed
        # after being hidden (see _set_sidebar_mode).
        self._body_frame = tk.Frame(self.root, bg=BG)
        self._body_frame.pack(fill="both", expand=True)
        self._build_sidebar()
        self._right_frame = tk.Frame(self._body_frame, bg=BG)
        self._right_frame.pack(side="left", fill="both", expand=True)

        header = tk.Frame(self._right_frame, bg=BG)
        header.pack(fill="x", padx=16, pady=(16, 2))
        self._header_frame = header
        # ☰ shows / hides the sidebar (see _toggle_sidebar):
        # it is the only way back when the sidebar is hidden at
        # a narrow window width, so it lives in the header.
        tk.Button(header, text="☰", command=self._toggle_sidebar,
                  bg=BG, fg=MUTED, relief="flat", padx=8, pady=2,
                  font=BTN_FONT, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=(0, 4))
        # Two-tone title: accent -> light accent, echoing the preview's gradient
        # title. tkinter text cannot itself be gradient-filled.
        tk.Label(header, text="Raven", font=TITLE_FONT,
                 bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(header, text=" Monitor", font=TITLE_FONT,
                 bg=BG, fg=ACCENT_LIGHT).pack(side="left")
        tk.Label(header, text="Real-time PC hardware monitor",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED).pack(
                     side="left", padx=(12, 0), pady=(8, 0))
        # Pill-style uptime badge.
        uptime_badge = tk.Frame(header, bg=PANEL,
                                highlightbackground=PANEL_BORDER,
                                highlightthickness=1, bd=0)
        uptime_badge.pack(side="right", pady=(4, 0))
        self._uptime_var = tk.StringVar(value="Uptime: —")
        tk.Label(uptime_badge, textvariable=self._uptime_var,
                 font=SUBTITLE_FONT, bg=PANEL, fg=MUTED).pack(
                     padx=12, pady=4)

        # Thin accent gradient bar under the header, drawn on a
        # Canvas (the closest tkinter gets to a CSS gradient).
        self._gradient_bar = tk.Canvas(self._right_frame, height=4,
                                       bg=BG, highlightthickness=0, bd=0)
        self._gradient_bar.pack(fill="x", padx=16, pady=(8, 2))
        self._gradient_bar.bind("<Configure>",
                                lambda _e: self._draw_gradient_bar())
        self._draw_gradient_bar()

        # Temperature-alert banner: hidden until an alert fires,
        # then it sits under the header where it cannot be missed.
        self._build_alert_banner()

        # Bottom bars are pinned: pack them (side="bottom") before
        # the scrolling middle, so Refresh / Pause / FPS tracking
        # are always reachable even in a small window.
        self._bottom_frame = tk.Frame(self._right_frame, bg=BG)
        self._bottom_frame.pack(side="bottom", fill="x")
        self._build_scroll_area()

        self._build_view_panel()
        self._build_overview()
        self._build_cards()
        self._build_charts()
        self._build_controls()
        self._apply_visibility(save=False)
        self._update_scroll_region()
        # First layout: the sidebar follows the current window
        # width (expanded at the 1400 default).
        self._apply_sidebar_auto(self._root_width())

    # -- Left navigation sidebar -----------------------------------------
    # Modelled on the CTRL+Z app John liked (dark sidebar, small
    # caps section headers, icon + label rows, Settings pinned
    # at the bottom) but in this app's own Graphite theme: panel
    # background, muted section headers, soft-green accent for
    # the active item. Every item does something real — it scrolls
    # to a section, focuses a control, or opens the existing
    # dialog for that feature. There are no dead menu items.
    #
    # Width follows the window (see _on_root_configure):
    # expanded (200 px) at >= 1300 px, an icon rail (56 px) at
    # 1150-1299 px, hidden below 1150 px. The thresholds are
    # set by the card-fit budget in the SIDEBAR_* constants
    # above: a wider sidebar at a small window would squeeze
    # the longest card values. The ☰ button in the header
    # overrides the width rule for the session.

    def _build_sidebar(self) -> None:
        frame = tk.Frame(self._body_frame, bg=PANEL, bd=0,
                         highlightthickness=0, width=SIDEBAR_WIDTH)
        frame.pack(side="left", fill="y")
        # Fixed width: the right column takes the rest, the
        # sidebar never grows or shrinks with its content.
        frame.pack_propagate(False)
        self._sidebar_frame = frame
        self._sidebar_items = {}
        self._sidebar_sections = []

        # Brand row: the app name, like the header's title.
        brand = tk.Frame(frame, bg=PANEL)
        brand.pack(fill="x", padx=12, pady=(16, 8))
        self._sidebar_brand = tk.Label(
            brand, text="Raven Monitor", font=("Segoe UI", 11, "bold"),
            bg=PANEL, fg=TEXT, anchor="w")
        self._sidebar_brand.pack(side="left")

        sections: list[tuple[str, list[tuple]]] = [
            ("MONITOR", [
                ("overview", "Overview", "▦", self._nav_overview),
                ("charts", "Charts", "▧", self._nav_charts),
                ("processes", "Top Processes", "☰",
                 self._show_processes),
            ]),
            ("TRACKING", [
                ("sessions", "Sessions", "◷",
                 self._show_session_history),
            ]),
            ("TOOLS", [
                ("overlay", "Overlay", "▢", self._toggle_overlay),
                ("mini", "Mini Mode", "▬", self._toggle_mini_mode),
                ("benchmark", "Benchmark", "▤", self._show_benchmark),
                ("alerts", "Alerts", "⚠", self._nav_alerts),
                ("customise", "Customise view", "✎",
                 self._nav_customise),
            ]),
        ]
        if FPS_SUPPORTED:
            # FPS tracking and the Steam picker are Windows-only,
            # like the FPS row and cards — no dead items on Linux.
            sections[1][1][0:0] = [
                ("fps", "FPS Tracking", "▶", self._nav_fps),
                ("games", "Steam Games", "◆", self._show_steam_games),
            ]
        for title, items in sections:
            group = tk.Frame(frame, bg=PANEL)
            group.pack(fill="x")
            header = tk.Label(group, text=title,
                              font=SIDEBAR_HEADER_FONT, bg=PANEL,
                              fg=MUTED, anchor="w")
            header.pack(fill="x", padx=12, pady=(10, 2))
            first_row = None
            for key, label, glyph, command in items:
                self._sidebar_item(group, key, label, glyph, command)
                if first_row is None:
                    first_row = self._sidebar_items[key]["row"]
            # Remember where the header belongs: hiding it with
            # pack_forget and re-packing it later would append
            # it after its items (pack order), so it is
            # re-packed before its first item row.
            self._sidebar_sections.append(
                {"header": header, "anchor": first_row,
                 "pady": (10, 2)})

        # Bottom group, pinned like the reference app's
        # Settings: a divider, a SYSTEM header, Settings, then
        # the collapse toggle.
        bottom = tk.Frame(frame, bg=PANEL)
        bottom.pack(side="bottom", fill="x", pady=(0, 10))
        tk.Frame(bottom, bg=PANEL_BORDER, height=1).pack(
            fill="x", padx=12, pady=(0, 6))
        system_header = tk.Label(bottom, text="SYSTEM",
                                 font=SIDEBAR_HEADER_FONT, bg=PANEL,
                                 fg=MUTED, anchor="w")
        system_header.pack(fill="x", padx=12, pady=(0, 2))
        self._sidebar_item(bottom, "settings", "Settings", "⚙",
                           self._show_settings)
        self._sidebar_sections.append(
            {"header": system_header,
             "anchor": self._sidebar_items["settings"]["row"],
             "pady": (0, 2)})
        self._sidebar_collapse_btn = tk.Button(
            bottom, text="«  Collapse", command=self._toggle_sidebar,
            bg=PANEL, fg=MUTED, font=SIDEBAR_FONT, relief="flat",
            anchor="w", padx=14, pady=6,
            activebackground=PANEL_HOVER, activeforeground=TEXT,
            highlightthickness=0, bd=0)
        self._sidebar_collapse_btn.pack(fill="x", padx=8, pady=(4, 0))
        self._set_sidebar_active(self._sidebar_active or "overview")

    def _sidebar_item(self, parent: tk.Frame, key: str, label: str,
                      glyph: str, command) -> tk.Button:
        """One sidebar row: an accent strip plus a flat button.

        The strip is invisible until the item is the active
        view; the button carries the icon + label. Hover is a
        panel tint — the active item keeps its accent instead.
        """
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill="x", padx=8, pady=1)
        strip = tk.Frame(row, width=3, bg=PANEL)
        strip.pack(side="left", fill="y")
        btn = tk.Button(row, text=f"{glyph}  {label}", anchor="w",
                        command=command, bg=PANEL, fg=TEXT,
                        font=SIDEBAR_FONT, relief="flat", padx=6,
                        pady=6, activebackground=PANEL_HOVER,
                        activeforeground=TEXT, highlightthickness=0,
                        bd=0)
        btn.pack(side="left", fill="x", expand=True)
        btn.bind("<Enter>",
                 lambda _e, b=btn, k=key: self._sidebar_hover(b, k, True))
        btn.bind("<Leave>",
                 lambda _e, b=btn, k=key: self._sidebar_hover(b, k, False))
        self._sidebar_items[key] = {
            "row": row, "btn": btn, "strip": strip,
            "label": label, "glyph": glyph,
        }
        return btn

    def _sidebar_hover(self, btn: tk.Button, key: str,
                       inside: bool) -> None:
        """Hover tint for a sidebar item (not the active one)."""
        if key == self._sidebar_active:
            return
        try:
            btn.configure(bg=PANEL_HOVER if inside else PANEL)
        except tk.TclError:
            pass

    def _set_sidebar_active(self, key: str | None) -> None:
        """Highlight one view item as current (Overview/Charts).

        Action items (dialogs, toggles) do not change the
        active view — opening Settings does not un-highlight
        the section you were looking at.
        """
        self._sidebar_active = key
        for item_key, item in self._sidebar_items.items():
            try:
                active = item_key == key
                item["strip"].configure(
                    bg=ACCENT if active else PANEL)
                item["btn"].configure(
                    fg=ACCENT if active else TEXT,
                    bg=PANEL_HOVER if active else PANEL)
            except tk.TclError:
                pass

    def _root_width(self) -> int:
        """Current window width (requested geometry if unmapped)."""
        try:
            width = self.root.winfo_width()
        except tk.TclError:
            width = 0
        if width <= 1:
            try:
                width = int(str(self.root.geometry()).split("x")[0])
            except (ValueError, tk.TclError):
                width = SIDEBAR_EXPAND_MIN_WIDTH
        return width

    def _on_root_configure(self, event) -> None:
        """Window resized: re-apply the width rule (unless the
        user overrode it with the ☰ toggle this session)."""
        if event.widget is not self.root:
            return
        if getattr(self, "_sidebar_frame", None) is None:
            return
        width = event.width
        if width == self._sidebar_last_width:
            return
        self._sidebar_last_width = width
        if self._sidebar_manual:
            return
        self._apply_sidebar_auto(width)

    def _apply_sidebar_auto(self, width: int) -> None:
        """Pick the sidebar mode for a window width."""
        if width >= SIDEBAR_EXPAND_MIN_WIDTH:
            self._set_sidebar_mode("expanded")
        elif width >= SIDEBAR_RAIL_MIN_WIDTH:
            self._set_sidebar_mode("rail")
        else:
            self._set_sidebar_mode("hidden")

    def _set_sidebar_mode(self, mode: str) -> None:
        """Show the sidebar expanded, as an icon rail, or hidden.

        Re-packing uses before= the right column so the sidebar
        keeps the left edge after being hidden — pack order
        decides side placement, and the right column was packed
        after it.
        """
        frame = getattr(self, "_sidebar_frame", None)
        if frame is None or getattr(self, "_right_frame", None) is None:
            return
        if mode == self._sidebar_mode and frame.winfo_ismapped():
            return
        self._sidebar_mode = mode
        if mode == "hidden":
            frame.pack_forget()
            return
        frame.pack(side="left", fill="y", before=self._right_frame)
        frame.configure(
            width=SIDEBAR_WIDTH if mode == "expanded"
            else SIDEBAR_RAIL_WIDTH)
        for section in self._sidebar_sections:
            header = section["header"]
            if mode == "expanded":
                header.pack(fill="x", padx=12,
                            pady=section["pady"],
                            before=section["anchor"])
            else:
                header.pack_forget()
        for item in self._sidebar_items.values():
            if mode == "expanded":
                item["btn"].configure(
                    text=f"{item['glyph']}  {item['label']}",
                    anchor="w")
            else:
                item["btn"].configure(text=item["glyph"],
                                      anchor="center")
        if self._sidebar_brand is not None:
            # Rail: a single accent "R" reads as a logo mark.
            self._sidebar_brand.configure(
                text="Raven Monitor" if mode == "expanded" else "R",
                fg=TEXT if mode == "expanded" else ACCENT)
        if self._sidebar_collapse_btn is not None:
            self._sidebar_collapse_btn.configure(
                text="«  Collapse" if mode == "expanded" else "»")

    def _toggle_sidebar(self) -> None:
        """☰ button: flip expanded <-> collapsed, manually.

        Manual mode sticks for the session — resizing no
        longer re-applies the width rule — until the next
        theme rebuild. Collapsing at a narrow window hides
        the sidebar outright (a 56 px rail would still squeeze
        the cards there); at a normal width it becomes the
        icon rail.
        """
        self._sidebar_manual = True
        if self._sidebar_mode == "expanded":
            width = self._root_width()
            self._set_sidebar_mode(
                "hidden" if width < SIDEBAR_RAIL_MIN_WIDTH else "rail")
        else:
            self._set_sidebar_mode("expanded")

    # -- Sidebar navigation -------------------------------------------
    # Views scroll the page (Overview = top, Charts = the chart
    # area); everything else opens the existing dialog or
    # toggles the existing feature. Nothing here is new
    # behaviour — the sidebar is a second way to reach it.

    def _scroll_to_widget(self, widget) -> None:
        """Scroll the page so a widget sits at the top."""
        canvas = getattr(self, "_scroll_canvas", None)
        if canvas is None or widget is None:
            return
        try:
            canvas.update_idletasks()
            region = canvas.bbox("all")
            if not region:
                return
            total = max(1, region[3] - region[1])
            # The widget's parent is _scroll_inner, placed at
            # (0, 0) in the canvas, so its y is already in
            # canvas-content coordinates.
            canvas.yview_moveto(
                max(0.0, min(1.0, widget.winfo_y() / total)))
            self._redraw_stale_charts()
        except tk.TclError:
            pass

    def _nav_overview(self) -> None:
        self._set_sidebar_active("overview")
        canvas = getattr(self, "_scroll_canvas", None)
        if canvas is not None:
            try:
                canvas.yview_moveto(0.0)
            except tk.TclError:
                pass

    def _nav_charts(self) -> None:
        self._set_sidebar_active("charts")
        # First visit builds the charts (lazy — see
        # _ensure_charts); afterwards this is a no-op.
        if not getattr(self, "_charts_built", False):
            self._ensure_charts()
        target = self._canvas_widget
        if target is None:
            target = self._charts_placeholder
        self._scroll_to_widget(target)

    def _nav_fps(self) -> None:
        # The FPS row is pinned at the bottom and always
        # visible, so the useful action is putting the cursor
        # in the target box.
        if self._fps_entry is not None:
            try:
                self._fps_entry.focus_set()
            except tk.TclError:
                pass

    def _nav_alerts(self) -> None:
        self._show_alert_rules(self.root)

    def _nav_customise(self) -> None:
        if not self._view_expanded:
            self._toggle_view_panel()
        self._scroll_to_widget(self._view_panel)

    def _rebuild_ui(self) -> None:
        """Destroy and rebuild the main window (theme switch).

        Everything that lives on the app object survives: the
        samples and chart history, the session recorder, the FPS
        tracker, the alert engine, visibility and settings. Only
        the widgets are rebuilt, from the (new) module theme
        constants. The scroll position is kept, and the cards
        are refreshed from the latest sample right away so no
        label sits at "—". Open Toplevels (the Settings window,
        dialogs) are not touched — Settings is reopened
        separately by _apply_theme, and other dialogs read the
        theme when they are next opened.
        """
        # The chart canvas holds a matplotlib figure: free it the
        # same way _rebuild_charts does before its widgets die
        # (destroying the canvas widget alone would leak the
        # figure — see the v1.3.1 fix in _dispose_chart_canvas).
        old_canvas = self.canvas
        if self._canvas_widget is not None:
            try:
                self._canvas_widget.pack_forget()
                self._canvas_widget.destroy()
            except tk.TclError:
                pass
            self._canvas_widget = None
        # No pyplot registry to close the figure from (the figure
        # is built directly — see _rebuild_charts): dropping the
        # reference is enough, and _dispose_chart_canvas below
        # frees the canvas's renderer and photo image.
        self.fig = None
        self.canvas = None
        self._dispose_chart_canvas(old_canvas)
        self._chart_bg = None
        self._chart_bg_size = None
        self._chart_limits = {}

        # Scroll position, to restore after the rebuild.
        try:
            scroll_pos = self._scroll_canvas.yview()[0]
        except Exception:
            scroll_pos = 0.0

        # Destroy the main window's own widgets — every Frame /
        # Canvas packed into the root — but never a Toplevel
        # (the Settings window and any open dialog outlive this).
        for child in list(self.root.winfo_children()):
            if child.winfo_class() != "Toplevel":
                try:
                    child.destroy()
                except tk.TclError:
                    pass
        # The builders below recreate these; the old StringVars
        # died with their widgets, so the "last value" caches
        # must be cleared or _update_cards would think nothing
        # changed and leave every new label at "—".
        self._card_frames = {}
        self._card_vars = {}
        self._card_last = {}
        self._card_notes = {}
        self._card_note_last = {}
        self._overview_vars = {}
        self._overview_value_labels = []
        self._view_vars = {}
        self._cards_grid = None
        self._groups_frame = None
        self._groups_top = None
        self._groups_bottom = None
        self._group_frames = {}
        self._group_rows = {}
        self._card_bars = {}
        self._card_bar_frac = {}
        self._core_detail_labels = {}
        self._core_detail_last = {}
        self._ram_donut_canvas = None
        self._ram_donut_var = None
        self._ram_donut_last = None
        self._fps_row = None
        self._overview_frame = None
        self._header_frame = None
        self._body_frame = None
        self._right_frame = None
        self._sidebar_frame = None
        self._sidebar_items = {}
        self._sidebar_sections = []
        self._sidebar_brand = None
        self._sidebar_collapse_btn = None
        self._sidebar_mode = "expanded"
        self._sidebar_manual = False
        self._sidebar_last_width = None
        self._sidebar_active = "overview"
        self._view_panel = None
        self._scrollbar = None
        self._scroll_canvas = None
        self._scroll_inner = None
        self._scroll_window = None
        self._bottom_frame = None
        self._gradient_bar = None
        self._alert_banner = None
        self._alert_banner_label = None
        self._alert_resume_btn = None
        self._charts_placeholder = None
        self._view_body = None
        self._view_toggle_btn = None
        self._session_btn = None
        self._update_label = None
        self._fps_btn = None
        self._fps_entry = None
        self.root.configure(bg=BG)
        self._build_ui()
        self._apply_settings_to_ui()
        try:
            self._scroll_canvas.yview_moveto(scroll_pos)
        except Exception:
            pass
        if self._latest_sample is not None:
            try:
                self._update_cards(self._latest_sample)
            except Exception:
                pass

    def _apply_theme(self, name: str) -> None:
        """Switch the colour theme, live, everywhere.

        Applies the theme to every module (see apply_theme),
        rebuilds the main window, reopens the overlay and Mini
        Mode strips if they were open (their layout / position
        is kept — only their colours change), redraws the tray
        icon, and reopens the Settings window so it repaints in
        the new scheme too. The Settings reopen is deferred
        with after(0): the theme choice that triggered this runs
        inside the Settings window, and destroying it from its
        own callback would be unsafe.
        """
        resolved = apply_theme(name)
        self._settings["theme"] = resolved
        self._rebuild_ui()
        if self._overlay_window is not None:
            self._close_overlay()
            self._toggle_overlay()
        if self._mini_window is not None:
            # _close_mini_mode clears the auto-opened flag (a
            # strip closed by hand is not auto-shown again), so
            # keep it across the theme reopen: the strip is still
            # the one auto-show opened.
            auto_opened = self._mini_auto_opened
            self._close_mini_mode()
            self._open_mini_mode()
            self._mini_auto_opened = auto_opened
        try:
            self._tray.refresh_icon()
        except Exception:
            pass
        if self._settings_window is not None:
            window = self._settings_window
            self._settings_window = None
            self.root.after(0, lambda: self._reopen_settings(window))

    def _reopen_settings(self, old_window) -> None:
        """Close the old Settings window and open a fresh one.

        Only used after a theme switch: the old window was
        built in the previous scheme, and rebuilding it is the
        only way to repaint it. A no-op when the old window is
        already gone (the user closed it in the meantime).
        """
        try:
            if old_window.winfo_exists():
                old_window.destroy()
        except Exception:
            pass
        try:
            self._show_settings()
        except Exception:
            pass

    def _build_scroll_area(self) -> None:
        """Scrollable middle area (view panel, overview, cards, charts).

        A tk.Canvas holding one interior frame, with a vertical
        scrollbar. The interior's <Configure> keeps the scrollregion
        in step as sections are shown/hidden or charts are rebuilt,
        and the canvas <Configure> keeps the interior as wide as
        the window so nothing wraps sideways.
        """
        self._scroll_canvas = tk.Canvas(
            self._right_frame, bg=BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(
            self._right_frame, orient="vertical",
            command=self._on_scrollbar)
        self._scrollbar = scrollbar
        self._scroll_canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self._scroll_canvas.pack(side="left", fill="both", expand=True)
        self._scroll_inner = tk.Frame(self._scroll_canvas, bg=BG)
        self._scroll_window = self._scroll_canvas.create_window(
            (0, 0), window=self._scroll_inner, anchor="nw")
        self._scroll_inner.bind(
            "<Configure>", self._on_scroll_inner_configure)
        self._scroll_canvas.bind(
            "<Configure>", self._on_scroll_canvas_configure)
        # Mouse wheel: Windows/macOS (<MouseWheel>) and Linux
        # (Button-4/5). Bound on the root so scrolling works over
        # the cards and charts too, not just the scrollbar.
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)
        self.root.bind_all("<Button-4>", self._on_mousewheel)
        self.root.bind_all("<Button-5>", self._on_mousewheel)

    def _on_scroll_inner_configure(self, _event: object) -> None:
        self._update_scroll_region()

    def _on_scroll_canvas_configure(self, event: object) -> None:
        self._scroll_canvas.itemconfigure(
            self._scroll_window, width=event.width)
        self._update_scroll_region()

    def _update_scroll_region(self) -> None:
        if getattr(self, "_scroll_canvas", None) is None:
            return
        self._scroll_canvas.configure(
            scrollregion=self._scroll_canvas.bbox("all"))

    def _on_scrollbar(self, *args) -> None:
        """Scrollbar drag / click: scroll, then repaint stale charts.

        The scrollbar's command used to be the canvas's yview
        directly; wrapping it lets a drag back to the charts
        repaint them at once (see _redraw_stale_charts) instead of
        leaving the stale picture until the next tick.
        """
        try:
            self._scroll_canvas.yview(*args)
        except tk.TclError:
            return
        self._redraw_stale_charts()

    def _on_mousewheel(self, event: object) -> None:
        if getattr(self, "_scroll_canvas", None) is None:
            return
        if getattr(event, "num", None) == 4:
            delta = -1
        elif getattr(event, "num", None) == 5:
            delta = 1
        else:
            delta = -int(getattr(event, "delta", 0) / 120) or -1
        self._scroll_canvas.yview_scroll(delta, "units")
        self._redraw_stale_charts()

    def _scrollable_area(self, window: tk.Toplevel) -> tk.Frame:
        """Scrollable content area for a dialog window.

        Returns the inner frame to pack the dialog's content
        into. The content scrolls when it is taller than the
        window, so a fixed-size dialog can never squeeze its
        buttons to nothing — the buttons are packed at the
        bottom first (the same pattern as the main window's
        pinned bottom bars), and the content scrolls above them.
        The mouse wheel scrolls this area and stops here, so the
        main window behind the dialog does not scroll too.
        """
        canvas = tk.Canvas(window, bg=BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(window, orient="vertical",
                                  command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg=BG)
        window_id = canvas.create_window((0, 0), window=inner,
                                         anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(
            scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(
            window_id, width=event.width))

        def _on_wheel(event: object) -> str:
            if getattr(event, "num", None) == 4:
                delta = -1
            elif getattr(event, "num", None) == 5:
                delta = 1
            else:
                delta = -int(getattr(event, "delta", 0) / 120) or -1
            canvas.yview_scroll(delta, "units")
            return "break"

        window.bind("<MouseWheel>", _on_wheel)
        window.bind("<Button-4>", _on_wheel)
        window.bind("<Button-5>", _on_wheel)
        return inner

    def _draw_gradient_bar(self) -> None:
        """Paint a horizontal ACCENT -> ACCENT_LIGHT gradient on the bar."""
        bar = self._gradient_bar
        width = bar.winfo_width()
        if width <= 1:
            width = 1180
        bar.delete("all")
        # Colours are pre-blended once at import (see
        # _GRADIENT_COLOURS); only the line positions depend on
        # the current width.
        step_w = max(width / _GRADIENT_STEPS, 1)
        for i, colour in enumerate(_GRADIENT_COLOURS):
            bar.create_line(i * step_w, 0, (i + 1) * step_w, 0,
                            fill=colour, width=4)

    # -- "Customise view" visibility toggles ---------------------------
    # A collapsible panel, collapsed by default so it adds no clutter
    # to the normal view, with one obvious button to open it. Inside:
    # one checkbox per card, per chart, and for the overview, plus
    # "Show all" / "Reset view". Every change applies immediately
    # and is saved to config.json.

    def _build_view_panel(self) -> None:
        panel = tk.Frame(self._scroll_inner, bg=PANEL,
                         highlightbackground=PANEL_BORDER,
                         highlightthickness=1, bd=0)
        self._view_panel = panel
        panel.pack(fill="x", padx=16, pady=(2, 6))
        header = tk.Frame(panel, bg=PANEL)
        header.pack(fill="x", padx=8, pady=6)
        self._view_toggle_btn = tk.Button(
            header, text="▸  Customise view — choose what to show",
            command=self._toggle_view_panel, bg=PANEL, fg=TEXT,
            relief="flat", padx=8, pady=2, anchor="w",
            activebackground=PANEL_HOVER, activeforeground=TEXT)
        self._view_toggle_btn.pack(side="left")
        tk.Button(header, text="Show all",
                  command=self._show_all_view, bg=PANEL, fg=MUTED,
                  relief="flat", padx=8, pady=2,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right", padx=2)
        tk.Button(header, text="Reset view",
                  command=self._show_all_view, bg=PANEL, fg=MUTED,
                  relief="flat", padx=8, pady=2,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right", padx=2)
        tk.Label(header, text="Your choices are saved and remembered",
                 font=SUBTITLE_FONT, bg=PANEL, fg=MUTED).pack(
                     side="right", padx=8)

        body = tk.Frame(panel, bg=PANEL)
        self._view_body = body
        # Group 1: system overview.
        self._add_view_group(body, "System", [("overview", "System overview")])
        # Group 2: cards, in the same order as they appear on screen.
        self._add_view_group(body, "Cards", CARD_ITEMS)
        # Group 3: charts, in the same order as they appear on screen.
        self._add_view_group(body, "Charts", CHART_ITEMS)

    def _add_view_group(self, parent: tk.Frame, title: str,
                        items: list[tuple[str, str]]) -> None:
        group = tk.LabelFrame(parent, text=title, bg=PANEL, fg=MUTED,
                              bd=1, relief="solid",
                              highlightbackground=PANEL_BORDER,
                              padx=8, pady=4)
        group.pack(fill="x", padx=8, pady=4)
        for i, (key, label) in enumerate(items):
            var = tk.BooleanVar(value=is_visible(self._visibility, key))
            self._view_vars[key] = var
            cb = tk.Checkbutton(
                group, text=label, variable=var, bg=PANEL, fg=TEXT,
                selectcolor=PANEL, activebackground=PANEL,
                activeforeground=TEXT,
                command=lambda k=key: self._on_view_toggle(k))
            # Four checkbuttons per row, so the panel stays compact.
            cb.grid(row=i // 4, column=i % 4, sticky="w", padx=6, pady=1)
            group.columnconfigure(i % 4, weight=1)

    def _toggle_view_panel(self) -> None:
        self._view_expanded = not self._view_expanded
        if self._view_body is None:
            return
        if self._view_expanded:
            self._view_body.pack(fill="x", padx=8, pady=(0, 6))
            if self._view_toggle_btn is not None:
                self._view_toggle_btn.configure(
                    text="▾  Customise view — choose what to show")
        else:
            self._view_body.pack_forget()
            if self._view_toggle_btn is not None:
                self._view_toggle_btn.configure(
                    text="▸  Customise view — choose what to show")

    def _on_view_toggle(self, _key: str) -> None:
        """One checkbox changed: sync state, reflow, save."""
        for key, var in self._view_vars.items():
            self._visibility[key] = bool(var.get())
        self._apply_visibility(save=True)

    def _show_all_view(self) -> None:
        """Show everything again (also the Reset view action)."""
        for key in self._visibility:
            self._visibility[key] = True
        for var in self._view_vars.values():
            var.set(True)
        self._apply_visibility(save=True)

    def _apply_visibility(self, save: bool = True) -> None:
        """Show/hide overview, grouped rows and charts to match
        _visibility.

        Rows: the visible ones are re-packed in display order
        inside their group, so hiding rows reflows with no blank
        gaps. Groups: a group with no visible rows is un-gridded
        entirely, and the visible groups in each row re-grid
        from column 0, so an empty group never leaves a blank
        column behind. The groups container itself stays packed
        (an empty one is just short), so it can never be
        re-packed below the charts. Charts: if the visible set
        changed, the figure is rebuilt with a grid sized to the
        visible charts; if none are visible the chart area shows
        a short note.
        """
        # Overview.
        if self._overview_frame is not None:
            if is_visible(self._visibility, "overview"):
                self._overview_frame.pack(fill="x", padx=16, pady=8)
            else:
                self._overview_frame.pack_forget()
        # Grouped rows, re-packed in display order per group.
        for group_key, keys in self._group_rows.items():
            for key in keys:
                frame = self._card_frames.get(key)
                if frame is not None:
                    if is_visible(self._visibility, key):
                        frame.pack(fill="x", padx=12, pady=4)
                    else:
                        frame.pack_forget()
        # Groups, re-gridded from column 0 in each row, in
        # uniform columns so the groups in a row are always the
        # same width. Columns beyond the visible groups are
        # taken out of the uniform group (weight 0), so the
        # visible groups stretch to fill the row instead of
        # leaving a blank third behind. A row whose last group
        # is forgotten keeps its old requested height (Tk only
        # shrinks a parent while it still has slaves), so an
        # emptied row — and the groups frame when both rows are
        # empty — is forced to 1 px tall, exactly as the old
        # card grid did; height 0 means natural size again when
        # groups return.
        _any_visible = False
        for row_keys, container, uniform in (
                (("cpu", "gpu", "ram"), self._groups_top,
                 "groups_top"),
                (("system", "fps"), self._groups_bottom,
                 "groups_bot")):
            if container is None:
                continue
            visible_groups = [
                key for key in row_keys
                if key in self._group_frames
                and any(is_visible(self._visibility, k)
                        for k in self._group_rows.get(key, ()))]
            _any_visible = _any_visible or bool(visible_groups)
            for col, key in enumerate(row_keys):
                frame = self._group_frames.get(key)
                if frame is None:
                    continue
                if key in visible_groups:
                    container.columnconfigure(
                        visible_groups.index(key), weight=1,
                        uniform=uniform)
                    frame.grid(row=0,
                               column=visible_groups.index(key),
                               sticky="nsew", padx=5)
                else:
                    frame.grid_forget()
            for col in range(len(visible_groups), len(row_keys)):
                container.columnconfigure(
                    col, weight=0, uniform="", minsize=0)
            container.configure(height=0 if visible_groups else 1)
        if self._groups_frame is not None:
            self._groups_frame.configure(
                height=0 if _any_visible else 1)
        # Charts.
        new_keys = tuple(visible_charts(self._visibility))
        if new_keys != self._visible_chart_keys:
            self._visible_chart_keys = new_keys
            self._rebuild_charts()
        if save:
            self._save_config()

    # -- Settings window --------------------------------------------------
    # One place to turn features on/off and see what each one does,
    # so the app never throws features at people with no
    # explanation. Every change applies immediately and is saved to
    # config.json. The "Customise view" panel (cards/charts) stays
    # where it is — Settings links to it instead of duplicating it.

    def _forget_settings_window(self, event, window) -> None:
        """The Settings window was destroyed: forget the reference.

        <Destroy> fires for every child widget too (the toplevel
        is in each child's bindtags), so only the window itself
        clears the reference — destroying a checkbox inside it
        must not.
        """
        if event.widget is window:
            self._settings_window = None

    def _show_settings(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("Settings")
        window.configure(bg=BG)
        window.geometry("640x780")
        window.transient(self.root)
        # Remembered so a theme switch can rebuild this window
        # in the new scheme (see _apply_theme / _reopen_settings).
        self._settings_window = window
        window.bind("<Destroy>",
                    lambda event: self._forget_settings_window(
                        event, window))
        tk.Label(window, text="Settings", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(window,
                 text="Turn features on or off. Every change applies "
                      "immediately and is saved.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=600,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))

        # Close is pinned to the bottom first, and the settings
        # themselves scroll above it: the window is a fixed size
        # but the settings list is longer than it, and the groups
        # at the bottom (Overlay, "What you see") used to be
        # clipped away entirely, along with the Close button.
        tk.Button(window, text="Close", command=window.destroy,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="bottom",
                                                  pady=(0, 14))
        # The inner frame is already placed inside the scroll
        # canvas by _scrollable_area — it is not packed here.
        body = self._scrollable_area(window)

        widgets: dict[str, object] = {}

        def _sync() -> None:
            """Enable/disable controls that depend on other settings."""
            summary_cb = widgets.get("show_session_summary_cb")
            if summary_cb is not None:
                state = ("normal" if self._settings.get(
                    "record_sessions", True) else "disabled")
                summary_cb.configure(state=state)
            # The overlay shortcut only means something while the
            # overlay itself is on, and the key picker only while
            # the shortcut is on — grey them out otherwise, so the
            # window never offers a control that does nothing.
            # Mini Mode's shortcut is greyed out the same way.
            overlay_on = bool(self._settings.get(
                "overlay_enabled", True))
            hotkey_cb = widgets.get("overlay_hotkey_enabled_cb")
            if hotkey_cb is not None:
                hotkey_cb.configure(
                    state="normal" if overlay_on else "disabled")
            hotkey_menu = widgets.get("overlay_hotkey_menu")
            if hotkey_menu is not None:
                hotkey_on = bool(self._settings.get(
                    "overlay_hotkey_enabled", True))
                hotkey_menu.configure(
                    state="normal"
                    if overlay_on and hotkey_on else "disabled")
            mini_on = bool(self._settings.get(
                "mini_enabled", True))
            mini_hotkey_cb = widgets.get("mini_hotkey_enabled_cb")
            if mini_hotkey_cb is not None:
                mini_hotkey_cb.configure(
                    state="normal" if mini_on else "disabled")
            mini_hotkey_menu = widgets.get("mini_hotkey_menu")
            if mini_hotkey_menu is not None:
                mini_hotkey_on = bool(self._settings.get(
                    "mini_hotkey_enabled", True))
                mini_hotkey_menu.configure(
                    state="normal"
                    if mini_on and mini_hotkey_on else "disabled")
            # Click-through, auto-show and the corner snap only
            # mean something while Mini Mode itself is on.
            for sub_key in ("mini_click_through_cb",
                            "mini_auto_show_cb"):
                sub_cb = widgets.get(sub_key)
                if sub_cb is not None:
                    sub_cb.configure(
                        state="normal" if mini_on else "disabled")
            corner_menu = widgets.get("mini_corner_menu")
            if corner_menu is not None:
                corner_menu.configure(
                    state="normal" if mini_on else "disabled")

        def _on_bool(key: str, var: tk.BooleanVar) -> None:
            wanted = bool(var.get())
            if key == "auto_start":
                # The checkbox is the entry itself: creating or
                # removing it can fail (a locked registry, a
                # read-only home), so a failure reverts the box
                # and says so in the status line instead of
                # saving a lie.
                if not set_autostart(wanted):
                    var.set(not wanted)
                    self._settings[key] = not wanted
                    self._status_var.set(
                        "Could not change start-on-login — check "
                        "the app can write to your startup list")
                    return
            self._settings[key] = wanted
            self._save_config()
            _sync()
            self._apply_settings_to_ui()
            if key == "check_updates":
                # Turning the checker on runs a check straight
                # away, so the corner note appears without a
                # restart; turning it off hides a note that is
                # already showing.
                if wanted:
                    self._check_for_updates()
                else:
                    self._hide_update_label()

        def _on_int(key: str, var: tk.StringVar, entry: tk.Entry,
                    default: int, minimum: int, maximum: int) -> None:
            """Validate a number box: bad input reverts, else save."""
            try:
                value = int(var.get().strip())
            except ValueError:
                var.set(str(self._settings.get(key, default)))
                return
            value = max(minimum, min(maximum, value))
            var.set(str(value))
            self._settings[key] = value
            self._save_config()
            self._apply_settings_to_ui()

        def _on_choice(key: str, var: tk.StringVar,
                       choices: tuple) -> None:
            """A dropdown changed: only a listed value can be picked.

            The OptionMenu can only pick from its list, so a bad
            value only ever arrives from a hand-edited config —
            it reverts to the saved value instead of saving.
            """
            value = var.get()
            if value not in choices:
                var.set(str(self._settings.get(key, choices[0])))
                return
            self._settings[key] = value
            self._save_config()
            if key == "theme":
                # Switching themes rebuilds the main window and
                # reopens this Settings window in the new scheme
                # (see _apply_theme) — _apply_settings_to_ui is
                # not needed for it.
                self._apply_theme(value)
                return
            self._apply_settings_to_ui()

        groups: dict[str, list[dict]] = {}
        for entry in settings_for_platform():
            groups.setdefault(
                "Appearance" if entry["key"] == "theme"
                else "Alerts" if entry["key"].startswith("alert")
                else "Charts" if entry["key"] == "chart_window"
                else "System tray" if entry["key"] == "tray_enabled"
                else "Startup" if entry["key"] == "auto_start"
                else "Updates" if entry["key"] == "check_updates"
                else "Sessions" if entry["key"] in (
                    "record_sessions", "show_session_summary",
                    "advisor_enabled")
                else "Overlay" if entry["key"].startswith("overlay")
                else "Mini Mode" if entry["key"].startswith("mini")
                else "Game detection", []).append(entry)
        order = ["Appearance", "Alerts", "Charts", "System tray",
                 "Startup", "Updates", "Sessions", "Game detection",
                 "Overlay", "Mini Mode"]
        for title in order:
            entries = groups.get(title)
            if not entries:
                continue
            frame = tk.LabelFrame(body, text=title, bg=PANEL, fg=MUTED,
                                  bd=1, relief="solid",
                                  highlightbackground=PANEL_BORDER,
                                  padx=10, pady=6)
            frame.pack(fill="x", pady=4)
            for entry in entries:
                key = entry["key"]
                if entry["kind"] == "bool":
                    var = tk.BooleanVar(
                        value=bool(self._settings.get(
                            key, entry["default"])))
                    cb = tk.Checkbutton(
                        frame, text=entry["label"], variable=var,
                        bg=PANEL, fg=TEXT, selectcolor=PANEL,
                        activebackground=PANEL, activeforeground=TEXT,
                        command=lambda k=key, v=var: _on_bool(k, v))
                    cb.pack(anchor="w")
                    widgets[f"{key}_cb"] = cb
                    if key == "tray_enabled" and not tray_available():
                        cb.configure(state="disabled")
                elif entry["kind"] == "choice":
                    row = tk.Frame(frame, bg=PANEL)
                    row.pack(fill="x", anchor="w")
                    tk.Label(row, text=entry["label"], bg=PANEL,
                             fg=TEXT).pack(side="left")
                    var = tk.StringVar(value=str(self._settings.get(
                        key, entry["default"])))
                    menu = tk.OptionMenu(
                        row, var, *entry["choices"],
                        command=lambda _v, k=key, v=var,
                        c=entry["choices"]: _on_choice(k, v, c))
                    menu.configure(bg=BG, fg=TEXT,
                                   activebackground=PANEL_BORDER,
                                   highlightthickness=0)
                    menu.pack(side="left", padx=6)
                    widgets[f"{key}_menu"] = menu
                else:
                    row = tk.Frame(frame, bg=PANEL)
                    row.pack(fill="x", anchor="w")
                    tk.Label(row, text=entry["label"], bg=PANEL,
                             fg=TEXT).pack(side="left")
                    var = tk.StringVar(value=str(self._settings.get(
                        key, entry["default"])))
                    box = tk.Entry(row, textvariable=var, width=6,
                                   bg=BG, fg=TEXT, relief="flat",
                                   insertbackground=TEXT)
                    box.pack(side="left", padx=6)
                    tk.Label(row, text=entry.get("unit", ""),
                             bg=PANEL, fg=MUTED).pack(side="left")
                    box.bind(
                        "<FocusOut>",
                        lambda _e, k=key, v=var, b=box,
                        d=entry["default"], mn=entry["min"],
                        mx=entry["max"]: _on_int(k, v, b, d, mn, mx))
                    box.bind(
                        "<Return>",
                        lambda _e, k=key, v=var, b=box,
                        d=entry["default"], mn=entry["min"],
                        mx=entry["max"]: _on_int(k, v, b, d, mn, mx))
                tk.Label(frame, text=entry["description"],
                         font=SUBTITLE_FONT, bg=PANEL, fg=MUTED,
                         wraplength=560, justify="left").pack(
                             anchor="w", padx=22, pady=(0, 6))
            if title == "Alerts":
                # The rules themselves live in their own window —
                # a rule is a sentence with conditions, which does
                # not fit a checkbox row.
                tk.Button(frame, text="Alert rules…",
                          command=lambda: self._show_alert_rules(window),
                          bg=BG, fg=TEXT, relief="flat", padx=12, pady=4,
                          activebackground=PANEL_HOVER,
                          activeforeground=TEXT).pack(anchor="w", padx=4)
            if title == "Updates":
                # Manual check: the same background check as
                # startup, but with the result written under the
                # button — it works even with the startup check
                # switched off.
                status_var = tk.StringVar(value="")
                self._update_status_var = status_var
                tk.Button(frame, text="Check for updates now",
                          command=lambda: self._check_for_updates(
                              status_var),
                          bg=BG, fg=TEXT, relief="flat", padx=12, pady=4,
                          activebackground=PANEL_HOVER,
                          activeforeground=TEXT).pack(anchor="w", padx=4)
                tk.Label(frame, textvariable=status_var,
                         font=SUBTITLE_FONT, bg=PANEL, fg=MUTED,
                         wraplength=560, justify="left").pack(
                             anchor="w", padx=22, pady=(0, 6))
            if title == "System tray" and not tray_available():
                tk.Label(frame,
                         text="Not available on this system — the tray "
                              "needs the optional pystray package "
                              "(see README). The app will minimise "
                              "normally instead.",
                         font=SUBTITLE_FONT, bg=PANEL, fg=AMBER,
                         wraplength=560, justify="left").pack(
                             anchor="w", padx=22, pady=(0, 6))
            if title == "Overlay" and not FPS_SUPPORTED:
                tk.Label(frame,
                         text="On Linux there is no global shortcut — "
                              "open and close the overlay with the "
                              "Overlay button in the main window. The "
                              "overlay shows hardware readings only "
                              "(no FPS), like the rest of the app.",
                         font=SUBTITLE_FONT, bg=PANEL, fg=AMBER,
                         wraplength=560, justify="left").pack(
                             anchor="w", padx=22, pady=(0, 6))
            if title == "Mini Mode":
                # Which cells the strip shows lives in its own
                # picker — a row of checkboxes does not fit the
                # one-setting-per-row shape of this window.
                tk.Button(frame, text="Mini Mode metrics…",
                          command=lambda: self._show_mini_metrics(window),
                          bg=BG, fg=TEXT, relief="flat", padx=12, pady=4,
                          activebackground=PANEL_HOVER,
                          activeforeground=TEXT).pack(anchor="w", padx=4)
            if title == "Mini Mode" and not FPS_SUPPORTED:
                tk.Label(frame,
                         text="On Linux there is no global shortcut — "
                              "open and close Mini Mode with the Mini "
                              "Mode button in the main window. The "
                              "strip shows hardware readings only "
                              "(no FPS), like the rest of the app.",
                         font=SUBTITLE_FONT, bg=PANEL, fg=AMBER,
                         wraplength=560, justify="left").pack(
                             anchor="w", padx=22, pady=(0, 6))

        # What you see: Customise view stays where it is.
        view_frame = tk.LabelFrame(body, text="What you see",
                                   bg=PANEL, fg=MUTED, bd=1,
                                   relief="solid",
                                   highlightbackground=PANEL_BORDER,
                                   padx=10, pady=6)
        view_frame.pack(fill="x", pady=4)
        tk.Label(view_frame,
                 text="Which cards, charts and the system overview are "
                      "shown lives in “Customise view” at the top of "
                      "the main window.",
                 font=SUBTITLE_FONT, bg=PANEL, fg=MUTED, wraplength=560,
                 justify="left").pack(anchor="w", padx=4, pady=(0, 6))

        def _open_customise() -> None:
            window.destroy()
            if not self._view_expanded:
                self._toggle_view_panel()
            self._scroll_canvas.yview_moveto(0)

        tk.Button(view_frame, text="Open Customise view",
                  command=_open_customise,
                  bg=BG, fg=TEXT, relief="flat", padx=12, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(anchor="w", padx=4)
        _sync()
        # The Close button is pinned to the bottom above, before
        # the scrollable body — see the top of this method.

    def _show_mini_metrics(self, parent) -> None:
        """Pick which cells the Mini Mode strip shows.

        One checkbox per metric the platform offers (FPS cells
        only on Windows). Changes apply immediately: the saved
        list is updated, and an open strip rebuilds itself on
        the spot. At least one cell always stays — the last
        checked box cannot be unchecked.
        """
        window = tk.Toplevel(parent)
        window.title("Mini Mode metrics")
        window.configure(bg=BG)
        window.geometry("340x400")
        window.transient(parent)
        tk.Label(window, text="Mini Mode metrics", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(window,
                 text="Choose what the strip shows. At least one "
                      "metric stays on.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=300,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))
        tk.Button(window, text="Close", command=window.destroy,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="bottom",
                                                  pady=(0, 14))

        def _on_toggle(key: str, var: tk.BooleanVar) -> None:
            # toggle_metric refuses the last removal, so the box
            # must match the state after the call, not the click.
            self._mini_state.toggle_metric(key, FPS_SUPPORTED)
            var.set(key in self._mini_state.metrics)
            self._on_mini_changed(self._mini_state)
            if self._mini_window is not None:
                try:
                    self._mini_window.rebuild()
                except Exception:
                    pass

        for metric in available_metrics(FPS_SUPPORTED):
            key = metric["key"]
            var = tk.BooleanVar(value=key in self._mini_state.metrics)
            tk.Checkbutton(window, text=metric["label"], variable=var,
                           bg=BG, fg=TEXT, selectcolor=PANEL,
                           activebackground=BG, activeforeground=TEXT,
                           command=lambda k=key, v=var: _on_toggle(k, v)
                           ).pack(anchor="w", padx=16)

    # -- alert rules ---------------------------------------------------------
    # The rule list and the rule editor (see alerts.py for the rule
    # model). Rules live in config.json ("alert_rules") and in the
    # engine; this window is the only place they are edited.

    def _apply_alert_rules(self, rules: list[AlertRule]) -> None:
        """Save new rules and hand them to the engine.

        Rules for deleted rules are forgotten by the engine, so a
        latched rule that is deleted stops showing its banner.
        """
        self._alert_rules = list(rules)
        self._alerts.set_rules(list(rules))
        save_alert_rules(list(rules), self._config_path)
        if not self._alerts.banner_active() and self._alert_banner:
            self._alert_banner.pack_forget()

    def _show_alert_rules(self, parent) -> None:
        """Alert rules window: list, enable/disable, edit, add."""
        if (self._alerts_window is not None
                and self._alerts_window.winfo_exists()):
            self._alerts_window.lift()
            return
        window = tk.Toplevel(self.root)
        self._alerts_window = window
        window.title("Alert rules")
        window.configure(bg=BG)
        window.geometry("680x560")
        window.transient(parent)
        tk.Label(window, text="Alert rules", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(window,
                 text="Each rule watches one or more readings and "
                      "alerts when they stay that way for 10 seconds. "
                      "A rule that fires stays active until you press "
                      "“Resume normal” — it does not clear itself "
                      "when the reading dips for a second.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=640,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))

        # The buttons are pinned to the bottom first, and the
        # rule list scrolls above them: with enough rules the
        # list used to squeeze the buttons (and the list's own
        # Edit / Delete buttons) to nothing.
        buttons = tk.Frame(window, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=16, pady=(0, 14))
        list_frame = self._scrollable_area(window)

        def _refresh() -> None:
            for child in list_frame.winfo_children():
                child.destroy()
            latched = {rule.id
                       for rule in self._alerts.latched_rules()}
            if not self._alert_rules:
                tk.Label(list_frame,
                         text="No alert rules — nothing will alert. "
                              "Add a rule, or restore the defaults.",
                         font=CARD_FONT, bg=BG, fg=MUTED,
                         wraplength=620, justify="left").pack(
                             anchor="w", pady=8)
                return
            for rule in self._alert_rules:
                row = tk.Frame(list_frame, bg=PANEL,
                               highlightbackground=PANEL_BORDER,
                               highlightthickness=1, bd=0)
                row.pack(fill="x", pady=4)
                enabled_var = tk.BooleanVar(value=rule.enabled)

                def _toggle(r=rule, v=enabled_var) -> None:
                    r.enabled = bool(v.get())
                    self._apply_alert_rules(self._alert_rules)

                tk.Checkbutton(row, variable=enabled_var,
                               command=_toggle, bg=PANEL, fg=TEXT,
                               selectcolor=PANEL,
                               activebackground=PANEL,
                               activeforeground=TEXT).pack(
                                   side="left", padx=(6, 0), pady=8)
                text = tk.Frame(row, bg=PANEL)
                text.pack(side="left", fill="x", expand=True, pady=6)
                tk.Label(text, text=rule.name,
                         font=("Segoe UI", 10, "bold"), bg=PANEL,
                         fg=TEXT, anchor="w").pack(anchor="w")
                tk.Label(text, text=rule.describe(),
                         font=SUBTITLE_FONT, bg=PANEL, fg=MUTED,
                         wraplength=460, justify="left",
                         anchor="w").pack(anchor="w")
                if rule.id in latched:
                    tk.Label(text,
                             text="Active — waiting for you to resume "
                                  "normal",
                             font=("Segoe UI", 9, "bold"), bg=PANEL,
                             fg=RED, anchor="w").pack(anchor="w")
                elif not rule.enabled:
                    tk.Label(text, text="Off",
                             font=SUBTITLE_FONT, bg=PANEL, fg=MUTED,
                             anchor="w").pack(anchor="w")
                tk.Button(row, text="Edit",
                          command=lambda r=rule: self._show_rule_editor(
                              window, r, _refresh),
                          bg=BG, fg=TEXT, relief="flat", padx=10,
                          activebackground=PANEL_HOVER,
                          activeforeground=TEXT).pack(
                              side="right", padx=4)
                tk.Button(row, text="Delete",
                          command=lambda r=rule: _delete(r),
                          bg=BG, fg=RED, relief="flat", padx=10,
                          activebackground=PANEL_HOVER,
                          activeforeground=RED).pack(
                              side="right", padx=4)

        def _delete(rule: AlertRule) -> None:
            if not messagebox.askyesno(
                    "Delete rule",
                    f"Delete the rule “{rule.name}”?",
                    parent=window):
                return
            self._alert_rules = [r for r in self._alert_rules
                                 if r.id != rule.id]
            self._apply_alert_rules(self._alert_rules)
            _refresh()

        def _add() -> None:
            self._show_rule_editor(window, None, _refresh)

        def _restore_defaults() -> None:
            if not messagebox.askyesno(
                    "Restore default rules",
                    "Replace all your rules with the two built-in "
                    "ones (GPU too hot, CPU too hot)?",
                    parent=window):
                return
            self._apply_alert_rules(default_alert_rules())
            _refresh()

        _refresh()
        # Buttons live in the frame pinned to the bottom above.
        tk.Button(buttons, text="Add rule", command=_add,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="left")
        tk.Button(buttons, text="Restore defaults",
                  command=_restore_defaults,
                  bg=PANEL, fg=TEXT, relief="flat",
                  padx=12, pady=6, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=8)
        tk.Button(buttons, text="Close", command=window.destroy,
                  bg=PANEL, fg=TEXT, relief="flat",
                  padx=16, pady=6, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right")

    def _show_rule_editor(self, parent, rule: AlertRule | None,
                          on_saved) -> None:
        """Editor for one alert rule (None = a new rule).

        Conditions are built as rows: sensor, above/below,
        threshold. The plain-English sentence at the bottom
        updates as the rows change, so the user always sees
        exactly what the rule means before saving.
        """
        window = tk.Toplevel(self.root)
        window.title("Edit alert rule" if rule else "New alert rule")
        window.configure(bg=BG)
        window.geometry("620x560")
        window.transient(parent)
        tk.Label(window, text="Edit alert rule" if rule else "New alert rule",
                 font=TITLE_FONT, bg=BG, fg=TEXT).pack(
                     anchor="w", padx=16, pady=(14, 2))

        # Save / Cancel are pinned to the bottom first, and the
        # editor body scrolls above them: with four conditions
        # the body is taller than the window, and the buttons
        # used to be squeezed away entirely.
        buttons = tk.Frame(window, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=16, pady=(0, 14))
        body = self._scrollable_area(window)

        sensor_labels = {key: label for key, (label, *_)
                         in ALERT_SENSORS.items()}
        label_to_key = {label: key
                        for key, label in sensor_labels.items()}

        tk.Label(body, text="Rule name", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        name_var = tk.StringVar(
            value=rule.name if rule else "Alert rule")
        tk.Entry(body, textvariable=name_var, width=40, bg=PANEL,
                 fg=TEXT, relief="flat",
                 insertbackground=TEXT).pack(anchor="w", pady=(0, 8))

        tk.Label(body, text="Alert when", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        combine_var = tk.StringVar(
            value=rule.combine if rule else "all")
        combine_frame = tk.Frame(body, bg=BG)
        combine_frame.pack(anchor="w", pady=(0, 4))
        tk.Radiobutton(combine_frame, text="all of these are true",
                       variable=combine_var, value="all",
                       bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT,
                       command=lambda: _refresh_preview()).pack(
                           side="left")
        tk.Radiobutton(combine_frame, text="any of these is true",
                       variable=combine_var, value="any",
                       bg=BG, fg=TEXT, selectcolor=PANEL,
                       activebackground=BG, activeforeground=TEXT,
                       command=lambda: _refresh_preview()).pack(
                           side="left", padx=(12, 0))

        cond_frame = tk.Frame(body, bg=BG)
        cond_frame.pack(fill="x", pady=4)
        # One row per condition: sensor, direction, threshold,
        # unit, remove. Rows are rebuilt when one is added or
        # removed, so the "Add condition" button and the combine
        # radios always match the row count.
        cond_rows: list[dict] = []

        def _build_rows() -> None:
            for child in cond_frame.winfo_children():
                child.destroy()
            for index, row in enumerate(cond_rows):
                frame = tk.Frame(cond_frame, bg=PANEL)
                frame.pack(fill="x", pady=2)
                sensor_menu = tk.OptionMenu(
                    frame, row["sensor_var"],
                    *sensor_labels.values(),
                    command=lambda _v, r=row: _sensor_changed(r))
                sensor_menu.configure(bg=BG, fg=TEXT,
                                      activebackground=PANEL_BORDER,
                                      highlightthickness=0)
                sensor_menu.pack(side="left", padx=4)
                dir_menu = tk.OptionMenu(
                    frame, row["dir_var"], "above", "below",
                    command=lambda _v: _refresh_preview())
                dir_menu.configure(bg=BG, fg=TEXT,
                                   activebackground=PANEL_BORDER,
                                   highlightthickness=0)
                dir_menu.pack(side="left", padx=4)
                entry = tk.Entry(frame, textvariable=row["thresh_var"],
                                 width=6, bg=BG, fg=TEXT, relief="flat",
                                 insertbackground=TEXT)
                entry.pack(side="left", padx=4)
                entry.bind("<KeyRelease>",
                           lambda _e: _refresh_preview())
                row["unit_var"].set(
                    ALERT_SENSORS[row["key"]][1])
                tk.Label(frame, textvariable=row["unit_var"],
                         bg=PANEL, fg=MUTED).pack(side="left")
                remove = tk.Button(frame, text="✕",
                                   command=lambda i=index: _remove(i),
                                   bg=PANEL, fg=MUTED, relief="flat",
                                   padx=8, activebackground=PANEL_HOVER,
                                   activeforeground=TEXT)
                remove.pack(side="right", padx=4)
                if len(cond_rows) == 1:
                    remove.configure(state="disabled")

        def _sensor_changed(row: dict) -> None:
            row["key"] = label_to_key[row["sensor_var"].get()]
            row["unit_var"].set(ALERT_SENSORS[row["key"]][1])
            _refresh_preview()

        def _add_condition(condition: Condition | None = None) -> None:
            if len(cond_rows) >= MAX_CONDITIONS_PER_RULE:
                return
            sensor = condition.sensor if condition else "gpu_temp"
            row = {
                "key": sensor,
                "sensor_var": tk.StringVar(
                    value=sensor_labels[sensor]),
                "dir_var": tk.StringVar(
                    value=condition.direction if condition else "above"),
                "thresh_var": tk.StringVar(value=str(
                    condition.threshold if condition
                    else ALERT_SENSORS[sensor][2])),
                "unit_var": tk.StringVar(
                    value=ALERT_SENSORS[sensor][1]),
            }
            cond_rows.append(row)
            _build_rows()
            _refresh_preview()

        def _remove(index: int) -> None:
            if len(cond_rows) <= 1:
                return
            del cond_rows[index]
            _build_rows()
            _refresh_preview()

        add_btn = tk.Button(body, text="Add another condition",
                            command=lambda: _add_condition(),
                            bg=PANEL, fg=TEXT, relief="flat",
                            padx=12, pady=4,
                            activebackground=PANEL_HOVER,
                            activeforeground=TEXT)
        add_btn.pack(anchor="w", pady=(4, 8))

        tk.Label(body, text="How long it must hold before alerting",
                 bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w")
        sustain_var = tk.StringVar(value=str(
            int(rule.sustain_seconds) if rule else 10))
        sustain_row = tk.Frame(body, bg=BG)
        sustain_row.pack(anchor="w", pady=(0, 8))
        tk.Entry(sustain_row, textvariable=sustain_var, width=6,
                 bg=PANEL, fg=TEXT, relief="flat",
                 insertbackground=TEXT).pack(side="left")
        tk.Label(sustain_row, text="seconds (1–120)",
                 bg=BG, fg=MUTED).pack(side="left", padx=6)

        latching_var = tk.BooleanVar(
            value=rule.latching if rule else True)
        tk.Checkbutton(body,
                       text="Stay active until I press “Resume normal” "
                            "(latching)",
                       variable=latching_var, bg=BG, fg=TEXT,
                       selectcolor=PANEL, activebackground=BG,
                       activeforeground=TEXT).pack(anchor="w")
        tk.Label(body,
                 text="When off, the alert clears itself once the "
                      "reading drops back below the threshold.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=560,
                 justify="left").pack(anchor="w", padx=22, pady=(0, 6))
        tray_var = tk.BooleanVar(
            value=rule.tray_action if rule else False)
        tk.Checkbutton(body,
                       text="Also show a tray notification when it "
                            "fires (needs the tray icon running)",
                       variable=tray_var, bg=BG, fg=TEXT,
                       selectcolor=PANEL, activebackground=BG,
                       activeforeground=TEXT).pack(anchor="w")

        preview_var = tk.StringVar(value="")
        tk.Label(body, text="This rule means:", bg=BG, fg=MUTED,
                 font=("Segoe UI", 9, "bold")).pack(
                     anchor="w", pady=(10, 0))
        tk.Label(body, textvariable=preview_var,
                 font=("Segoe UI", 10, "bold"), bg=BG, fg=ACCENT_LIGHT,
                 wraplength=560, justify="left").pack(anchor="w")

        def _refresh_preview() -> None:
            conditions = []
            for row in cond_rows:
                try:
                    threshold = float(row["thresh_var"].get())
                except ValueError:
                    threshold = ALERT_SENSORS[row["key"]][2]
                conditions.append(Condition(
                    sensor=row["key"],
                    direction=row["dir_var"].get(),
                    threshold=threshold))
            preview = AlertRule(
                name=name_var.get().strip() or "Alert rule",
                combine=combine_var.get(),
                conditions=conditions)
            preview_var.set(preview.describe())
            # The cap is four conditions per rule (see alerts.py):
            # the add button greys out at the cap. One condition
            # makes "all / any" meaningless — the radios stay
            # visible but do nothing, which is fine; the sentence
            # above already shows it.
            add_btn.configure(
                state="normal"
                if len(cond_rows) < MAX_CONDITIONS_PER_RULE
                else "disabled")

        # Populate the rows now that _refresh_preview exists —
        # _add_condition calls it, and it is defined above.
        if rule:
            for condition in rule.conditions:
                _add_condition(condition)
        else:
            _add_condition()

        name_var.trace_add("write", lambda *_: _refresh_preview())
        _refresh_preview()

        def _save() -> None:
            name = name_var.get().strip() or "Alert rule"
            conditions: list[Condition] = []
            for row in cond_rows:
                try:
                    threshold = float(row["thresh_var"].get())
                except ValueError:
                    messagebox.showerror(
                        "Bad threshold",
                        f"“{row['thresh_var'].get()}” is not a number — "
                        f"the {sensor_labels[row['key']]} threshold "
                        f"must be a number.",
                        parent=window)
                    return
                _label, _unit, _default, low, high = ALERT_SENSORS[
                    row["key"]]
                threshold = max(low, min(high, threshold))
                conditions.append(Condition(
                    sensor=row["key"],
                    direction=row["dir_var"].get(),
                    threshold=threshold))
            try:
                sustain = float(sustain_var.get())
            except ValueError:
                messagebox.showerror(
                    "Bad sustain time",
                    "The sustain time must be a number of seconds.",
                    parent=window)
                return
            sustain = max(1.0, min(120.0, sustain))
            if rule is not None:
                rule.name = name
                rule.combine = combine_var.get()
                rule.conditions = conditions
                rule.sustain_seconds = sustain
                rule.latching = bool(latching_var.get())
                rule.tray_action = bool(tray_var.get())
                saved = rule
            else:
                saved = AlertRule(
                    id="rule-" + uuid.uuid4().hex[:8],
                    name=name,
                    combine=combine_var.get(),
                    conditions=conditions,
                    sustain_seconds=sustain,
                    latching=bool(latching_var.get()),
                    enabled=True,
                    tray_action=bool(tray_var.get()))
                self._alert_rules.append(saved)
            self._apply_alert_rules(self._alert_rules)
            on_saved()
            window.destroy()

        # Buttons live in the frame pinned to the bottom above.
        tk.Button(buttons, text="Save rule", command=_save,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="left")
        tk.Button(buttons, text="Cancel", command=window.destroy,
                  bg=PANEL, fg=TEXT, relief="flat",
                  padx=16, pady=6, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right")

    def _session_recommendations(self, summary: SessionSummary) -> list:
        """Advisor recommendations for a summary, if enabled."""
        if not self._settings.get("advisor_enabled", True):
            return []
        if too_short_for_advice(summary):
            return []
        return analyse_session(summary)

    def _share_summary(self, parent, summary: SessionSummary,
                       alert_count: int = 0) -> None:
        """Share one session: save a card image, copy the text.

        The PNG goes wherever the user chooses in the save dialog
        (never into the repo unasked); the plain-text version is
        copied to the clipboard for pasting into Discord or chat.
        """
        recommendations = self._session_recommendations(summary)
        text = share_text(summary, recommendations, alert_count)
        copied = False
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            copied = True
        except Exception:
            copied = False
        path = filedialog.asksaveasfilename(
            parent=parent, title="Save session card",
            defaultextension=".png",
            filetypes=[("PNG image", "*.png")],
            initialfile=f"raven-session-{summary.started_label[:10]}.png")
        saved = ""
        if path:
            saved = render_share_card(summary, recommendations, path,
                                      alert_count)
        if saved and copied:
            messagebox.showinfo(
                "Shared",
                f"Session card saved to:\n{saved}\n\nThe text "
                f"version was also copied to the clipboard — paste "
                f"it into Discord or any chat.",
                parent=parent)
        elif saved:
            messagebox.showinfo(
                "Shared", f"Session card saved to:\n{saved}",
                parent=parent)
        elif copied:
            messagebox.showinfo(
                "Shared",
                "The text version was copied to the clipboard — "
                "paste it into Discord or any chat.\n\n(The image "
                "was not saved.)",
                parent=parent)
        else:
            messagebox.showwarning(
                "Could not share",
                "Neither the image nor the text could be saved on "
                "this system.",
                parent=parent)

    def _apply_settings_to_ui(self) -> None:
        """Apply settings that change live behaviour.

        Called after any Settings change and once at startup:
        the chart time window (a changed window rebuilds the
        charts with the new axis), whether the Start session
        button is usable (recording off means there is nothing
        to start), and the overlay global hotkey (started,
        restarted or stopped to match the current settings).
        Alert rules are applied by the rule editor, not here —
        they live in the engine, not in the settings dict.
        """
        wanted = chart_window_seconds(
            self._settings.get("chart_window", "1 minute"))
        if wanted != self._history_seconds:
            self._history_seconds = wanted
            if hasattr(self, "_chart_limits"):
                # A new window needs no new figure — only new axis
                # limits. Clearing the cached limits and background
                # makes the next tick re-apply them and re-render
                # the background once (see _redraw_charts).
                # Rebuilding the figure instead would also work
                # now that _dispose_chart_canvas frees the old
                # canvas (the leak it used to cause was fixed in
                # v1.3.1), but there is no reason to rebuild when
                # only the limits change.
                self._chart_limits = {}
                self._chart_bg = None
        if self._session_btn is not None:
            state = ("normal" if self._settings.get(
                "record_sessions", True) else "disabled")
            try:
                self._session_btn.configure(state=state)
            except tk.TclError:
                pass
        # An open Mini Mode strip follows the opacity setting at
        # once (the number box clamps 70–100, see settings.py).
        if self._mini_window is not None:
            try:
                self._mini_window.set_opacity(
                    self._settings.get("mini_opacity",
                                       DEFAULT_MINI_OPACITY))
            except Exception:
                pass
            # Click-through and the corner snap follow their
            # settings at once too, like opacity does. A drag
            # switches the corner setting back to "custom"
            # (see _on_mini_dragged), so a snapped strip is never
            # yanked back to its corner after the user moved it.
            try:
                self._mini_window.set_click_through(bool(
                    self._settings.get("mini_click_through", False)))
            except Exception:
                pass
            corner = coerce_corner(self._settings.get(
                "mini_corner", DEFAULT_MINI_CORNER))
            if corner != "custom":
                try:
                    self._mini_window.snap_to_corner(corner)
                except Exception:
                    pass
        self._update_hotkey()
        self._update_mini_hotkey()

    def _update_mini_hotkey(self) -> None:
        """Start / restart / stop the Mini Mode hotkey to match settings.

        Mirrors _update_hotkey, but with Mini Mode's own key and
        its own HotkeyManager (Win32 hotkey id 9002, so it never
        interferes with the overlay's 9001). A failed
        registration never raises — the reason goes in the status
        line and the Mini Mode button still works.
        """
        wanted = (
            FPS_SUPPORTED
            and bool(self._settings.get("mini_enabled", True))
            and bool(self._settings.get("mini_hotkey_enabled", True)))
        hotkey = str(self._settings.get(
            "mini_hotkey", DEFAULT_MINI_HOTKEY))
        if not wanted:
            self._stop_mini_hotkey()
            return
        current = self._mini_hotkey_manager
        if (current is not None and current.registered
                and current.hotkey == hotkey):
            return  # already running with the right key
        self._stop_mini_hotkey()
        manager = HotkeyManager(hotkey, self._on_mini_hotkey_pressed,
                                hotkey_id=9002,
                                choices=MINI_HOTKEY_CHOICES)
        ok, reason = manager.start()
        if ok:
            self._mini_hotkey_manager = manager
        else:
            self._mini_hotkey_manager = None
            if hasattr(self, "_status_var"):
                self._status_var.set(
                    f"Mini Mode shortcut unavailable: {reason}")

    def _stop_mini_hotkey(self) -> None:
        """Stop the Mini Mode hotkey manager, if one is running."""
        manager = self._mini_hotkey_manager
        self._mini_hotkey_manager = None
        if manager is not None:
            try:
                manager.stop()
            except Exception:
                pass

    def _on_mini_hotkey_pressed(self) -> None:
        """The Mini Mode hotkey fired (on its own thread)."""
        try:
            self.root.after(0, self._toggle_mini_mode)
        except Exception:
            pass

    def _update_hotkey(self) -> None:
        """Start / restart / stop the overlay hotkey to match settings.

        The hotkey only runs on Windows while the overlay and the
        shortcut are both switched on. Anything else stops it.
        A failed registration never raises — the reason goes in
        the status line and the Overlay button still works.
        """
        wanted = (
            FPS_SUPPORTED
            and bool(self._settings.get("overlay_enabled", True))
            and bool(self._settings.get("overlay_hotkey_enabled", True)))
        hotkey = str(self._settings.get("overlay_hotkey", DEFAULT_HOTKEY))
        if not wanted:
            self._stop_hotkey()
            return
        current = self._hotkey_manager
        if (current is not None and current.registered
                and current.hotkey == hotkey):
            return  # already running with the right key
        self._stop_hotkey()
        manager = HotkeyManager(hotkey, self._on_hotkey_pressed)
        ok, reason = manager.start()
        if ok:
            self._hotkey_manager = manager
        else:
            self._hotkey_manager = None
            if hasattr(self, "_status_var"):
                self._status_var.set(
                    f"Overlay shortcut unavailable: {reason}")

    def _stop_hotkey(self) -> None:
        """Stop the hotkey manager, if one is running."""
        manager = self._hotkey_manager
        self._hotkey_manager = None
        if manager is not None:
            try:
                manager.stop()
            except Exception:
                pass

    def _on_hotkey_pressed(self) -> None:
        """The global hotkey fired (on its own thread).

        tkinter widgets must only be touched from the main
        thread, so this just schedules the toggle there.
        """
        try:
            self.root.after(0, self._toggle_overlay)
        except Exception:
            pass

    # -- in-game overlay -------------------------------------------------
    # A separate always-on-top window (see overlay.py) showing live
    # readings while a game runs. It reads the latest sample from
    # the main tick — it never samples anything itself. The global
    # hotkey (hotkey.py) and the Overlay button both call
    # _toggle_overlay.

    def _toggle_overlay(self) -> None:
        """Open the overlay, or close it if it is already open."""
        if self._overlay_window is not None:
            self._close_overlay()
            return
        if not self._settings.get("overlay_enabled", True):
            self._status_var.set("Overlay is switched off in Settings")
            return
        try:
            self._overlay_window = OverlayWindow(
                self.root, self._overlay_layout, FPS_SUPPORTED,
                lambda: self._latest_sample,
                self._on_overlay_layout_changed,
                self._on_overlay_closed)
            self._status_var.set(
                "Overlay open — drag boxes to move them, + Add for more")
        except Exception as exc:
            self._overlay_window = None
            self._status_var.set(f"Could not open the overlay: {exc}")

    def _close_overlay(self) -> None:
        """Close the overlay window (its close saves the layout)."""
        window = self._overlay_window
        self._overlay_window = None
        if window is not None:
            try:
                window.close()
            except Exception:
                pass

    def _on_overlay_closed(self) -> None:
        """The overlay window was closed (button or ✕)."""
        self._overlay_window = None
        self._status_var.set("Overlay closed")

    def _on_overlay_layout_changed(self, layout: OverlayLayout) -> None:
        """A box was added, removed or dragged: save the layout."""
        self._overlay_layout = layout
        self._save_config()

    # -- Mini Mode -------------------------------------------------------
    # The compact always-on-top strip (see minimode.py): one row
    # of metric cells, draggable anywhere, with its own global
    # hotkey (Ctrl+Alt+M by default). Independent of the full
    # overlay — either, both or neither can be open, and their
    # hotkeys never interfere (separate Win32 hotkey ids).

    def _toggle_mini_mode(self) -> None:
        """Open Mini Mode, or close it if it is already open."""
        if self._mini_window is not None:
            self._close_mini_mode()
            return
        self._open_mini_mode()

    def _open_mini_mode(self) -> None:
        """Open the Mini Mode strip (no-op if already open)."""
        if self._mini_window is not None:
            return
        if not self._settings.get("mini_enabled", True):
            self._status_var.set("Mini Mode is switched off in Settings")
            return
        try:
            self._mini_window = MiniModeWindow(
                self.root, self._mini_state,
                lambda: self._latest_sample,
                self._on_mini_changed,
                self._on_mini_closed,
                opacity=self._settings.get(
                    "mini_opacity", DEFAULT_MINI_OPACITY),
                click_through=bool(self._settings.get(
                    "mini_click_through", False)),
                on_dragged=self._on_mini_dragged)
            # A corner setting snaps the strip there on open;
            # "custom" leaves it where it was dragged.
            corner = coerce_corner(
                self._settings.get("mini_corner", DEFAULT_MINI_CORNER))
            if corner != "custom":
                self._mini_window.snap_to_corner(corner)
            self._status_var.set(
                "Mini Mode open — drag the strip to move it")
        except Exception as exc:
            self._mini_window = None
            self._status_var.set(f"Could not open Mini Mode: {exc}")

    def _close_mini_mode(self) -> None:
        """Close the Mini Mode strip (its close saves the position)."""
        window = self._mini_window
        self._mini_window = None
        if window is not None:
            try:
                window.close()
            except Exception:
                pass

    def _on_mini_closed(self) -> None:
        """The Mini Mode strip was closed (button or ✕)."""
        self._mini_window = None
        # A strip the user closed by hand is not auto-shown
        # again, and stopping tracking must not try to close a
        # strip that is already gone.
        self._mini_auto_opened = False
        self._status_var.set("Mini Mode closed")

    def _on_mini_changed(self, state: MiniModeState) -> None:
        """The strip was dragged (or its metrics changed): save it."""
        self._mini_state = state
        self._save_config()

    def _on_mini_dragged(self) -> None:
        """The strip was dragged: it is no longer snapped to a corner.

        The corner setting follows the truth — dragging switches
        it back to "Where I dragged it" so Settings shows what
        the strip is actually doing.
        """
        if self._settings.get("mini_corner") != "custom":
            self._settings["mini_corner"] = "custom"
            self._save_config()

    # -- top processes ---------------------------------------------------
    # Like Task Manager's Processes tab: the hungriest processes
    # by CPU or memory (see processes.py). Enumerating processes
    # is far heavier than one sensor tick, so the listing is
    # cached and the window refreshes every 5 seconds, never on
    # the 1 s tick.

    def _show_processes(self) -> None:
        """Open (or raise) the top-processes window."""
        if (self._processes_window is not None
                and self._processes_window.winfo_exists()):
            self._processes_window.lift()
            return
        window = tk.Toplevel(self.root)
        self._processes_window = window
        window.title("Top processes")
        window.configure(bg=BG)
        window.geometry("520x420")
        window.transient(self.root)
        tk.Label(window, text="Top processes", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(window,
                 text="Refreshes every 5 seconds. CPU % may show 0.0% "
                      "on the first pass — the next refresh shows real "
                      "numbers. Click a column heading to sort.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=480,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))
        columns = ("name", "cpu", "memory")
        tree = ttk.Treeview(window, columns=columns, show="headings",
                            height=14)
        tree.heading("name", text="Process")
        tree.heading("cpu", text="CPU %")
        tree.heading("memory", text="Memory")
        tree.column("name", width=260, anchor="w")
        tree.column("cpu", width=100, anchor="e")
        tree.column("memory", width=120, anchor="e")
        tree.pack(fill="both", expand=True, padx=16)
        status_var = tk.StringVar(value="")
        tk.Label(window, textvariable=status_var, bg=BG, fg=MUTED,
                 font=SUBTITLE_FONT).pack(anchor="w", padx=16, pady=8)
        state = {"sort_by": SORT_CPU}

        def _refresh() -> None:
            if not window.winfo_exists():
                return
            rows = self._processes.refresh(state["sort_by"])
            tree.delete(*tree.get_children())
            for proc in rows:
                tree.insert("", "end", values=(
                    proc.name,
                    f"{proc.cpu_percent:.1f} %",
                    f"{proc.memory_mb:.0f} MB"))
            refresh_ms = self._processes.last_refresh_ms
            status_var.set(
                f"{self._processes.total_count} processes"
                + (f"  •  refresh took {refresh_ms:.0f} ms"
                   if refresh_ms is not None else ""))
            window.after(
                int(PROCESS_REFRESH_SECONDS * 1000), _refresh)

        def _set_sort(sort_by: str) -> None:
            state["sort_by"] = sort_by
            _refresh()

        tree.heading("cpu", command=lambda: _set_sort(SORT_CPU))
        tree.heading("memory", command=lambda: _set_sort(SORT_MEMORY))

        def _on_close() -> None:
            self._processes_window = None
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", _on_close)
        _refresh()

    # -- sensor details --------------------------------------------------
    # Min / average / max per sensor since the app started (or
    # since Clear history), plus per-core CPU usage and
    # temperatures. A sensor with no readings shows "—", never a
    # made-up zero.

    def _show_sensor_details(self) -> None:
        """Open (or raise) the sensor details window."""
        if (self._sensor_window is not None
                and self._sensor_window.winfo_exists()):
            self._sensor_window.lift()
            return
        window = tk.Toplevel(self.root)
        self._sensor_window = window
        window.title("Sensor details")
        window.configure(bg=BG)
        window.geometry("560x520")
        window.transient(self.root)
        tk.Label(window, text="Sensor details", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        tk.Label(window,
                 text="Minimum / average / maximum since the app started "
                      "(or since Clear history). A sensor with no "
                      "readings shows —, never a made-up number.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=520,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))

        # LibreHardwareMonitor diagnostics (Windows only): when
        # CPU temperature is N/A, this says which stage failed
        # and what to do — see _lhm_diagnostics_text. Hidden on
        # Linux, where CPU temperature comes from psutil instead.
        lhm_var = tk.StringVar(value="")
        lhm_label = tk.Label(window, textvariable=lhm_var,
                             font=SUBTITLE_FONT, bg=BG, fg=MUTED,
                             wraplength=520, justify="left")
        if FPS_SUPPORTED:
            lhm_label.pack(anchor="w", padx=16, pady=(0, 8))

        # The table and the per-core list scroll: a 16-core CPU
        # has more rows than the window is tall, and the cores at
        # the bottom used to be cut off with no way to reach them.
        body = self._scrollable_area(window)
        table = tk.Frame(body, bg=BG)
        table.pack(fill="x", padx=16)
        headers = ("Sensor", "Current", "Min", "Average", "Max")
        for col, text in enumerate(headers):
            tk.Label(table, text=text, font=("Segoe UI", 9, "bold"),
                     bg=BG, fg=MUTED).grid(row=0, column=col, sticky="w",
                                           padx=6, pady=2)
        # (key, label, formatter) — FPS only exists on Windows.
        rows_spec = [
            ("cpu_percent", "CPU usage", fmt_percent),
            ("cpu_temp_c", "CPU temp", fmt_temp),
            ("gpu_util_percent", "GPU usage", fmt_percent),
            ("gpu_temp_c", "GPU temp", fmt_temp),
            ("gpu_hotspot_c", "GPU hotspot", fmt_temp),
            ("ram_percent", "RAM usage", fmt_percent),
        ]
        if FPS_SUPPORTED:
            rows_spec.append(("fps_current", "FPS", fmt_fps))
        value_vars: dict[str, list[tk.StringVar]] = {}
        for row, (key, label, _fmt) in enumerate(rows_spec, start=1):
            tk.Label(table, text=label, bg=BG, fg=TEXT).grid(
                row=row, column=0, sticky="w", padx=6, pady=2)
            vars_row = []
            for col in range(1, 5):
                var = tk.StringVar(value="—")
                vars_row.append(var)
                tk.Label(table, textvariable=var, bg=BG, fg=TEXT).grid(
                    row=row, column=col, sticky="w", padx=6, pady=2)
            value_vars[key] = vars_row

        cores_title = tk.Label(body, text="Per-core CPU", font=TITLE_FONT,
                               bg=BG, fg=TEXT)
        cores_title.pack(anchor="w", padx=16, pady=(12, 2))
        cores_frame = tk.Frame(body, bg=BG)
        cores_frame.pack(fill="x", padx=16)

        def _format_stat(fmt, stats, key, index):
            """One cell of the stats table: value or —."""
            entry = stats.get(key)
            if entry is None:
                return "—"
            return fmt(entry[index])

        def _refresh() -> None:
            if not window.winfo_exists():
                return
            stats = self.collector.sensor_stats.snapshot()
            sample = self._latest_sample
            if FPS_SUPPORTED:
                lhm_var.set(_lhm_diagnostics_text())
            formatters = {key: fmt for key, _label, fmt in rows_spec}
            for key, vars_row in value_vars.items():
                fmt = formatters[key]
                current = (getattr(sample, key, None)
                           if sample is not None else None)
                vars_row[0].set(fmt(current) if current is not None else "—")
                vars_row[1].set(_format_stat(fmt, stats, key, 0))
                vars_row[2].set(_format_stat(fmt, stats, key, 1))
                vars_row[3].set(_format_stat(fmt, stats, key, 3))
            # Per-core rows: rebuilt each refresh (core count is
            # fixed per PC, but the values change every tick).
            for child in cores_frame.winfo_children():
                child.destroy()
            per_core = (sample.cpu_per_core
                        if sample is not None else None)
            core_temps = (sample.cpu_core_temps
                          if sample is not None else None)
            if per_core:
                for i, usage in enumerate(per_core):
                    temp = (core_temps[i] if core_temps is not None
                            and i < len(core_temps) else None)
                    tk.Label(cores_frame,
                             text=f"Core {i}:  {usage:.0f} %"
                                  + (f"  •  {temp:.0f} °C"
                                     if temp is not None else "  •  temp N/A"),
                             bg=BG, fg=TEXT).pack(anchor="w", padx=6)
            else:
                tk.Label(cores_frame,
                         text="Per-core usage not available on this system.",
                         bg=BG, fg=MUTED).pack(anchor="w", padx=6)
            window.after(2000, _refresh)

        def _on_close() -> None:
            self._sensor_window = None
            window.destroy()

        window.protocol("WM_DELETE_WINDOW", _on_close)
        _refresh()

    def _build_overview(self) -> None:
        info = self.collector.info
        frame = tk.LabelFrame(self._scroll_inner, text="System overview",
                              bg=PANEL, fg=MUTED, bd=1,
                              relief="solid", highlightbackground=PANEL_BORDER,
                              padx=10, pady=8)
        self._overview_frame = frame
        frame.pack(fill="x", padx=16, pady=8)

        gpu = info.gpu_name or "Not detected (no GPU tool found — see README)"
        if info.gpu_name and info.gpu_vendor and info.gpu_vendor.lower() not in gpu.lower():
            gpu = f"{gpu} ({info.gpu_vendor})"
        gpu_vram = (
            f"{info.gpu_vram_total_mb / 1024:.1f} GB"
            if info.gpu_vram_total_mb else "—"
        )
        rows = [
            ("CPU", f"{info.cpu_model}  •  {info.cpu_cores} cores / "
                    f"{info.cpu_threads} threads"),
            ("GPU", f"{gpu}  •  VRAM {gpu_vram}"),
            ("RAM", f"{info.ram_total_gb:.1f} GB"),
            ("OS", info.os_name),
            ("Motherboard", info.motherboard or "Not detected"),
            ("Disks", ", ".join(
                f"{d['device']} {d['total_gb']:.0f} GB ({d['percent']:.0f}% used)"
                for d in info.disks) or "None detected"),
        ]
        # The value column wraps instead of running off the right
        # edge (long OS / disk strings used to be cut off). The
        # wrap width follows the panel — see
        # _wrap_overview_values: a fixed wraplength (900 before)
        # forced the panel itself wider than a small window, so
        # a long disk list ran past the right edge.
        frame.columnconfigure(1, weight=1)
        self._overview_value_labels = []
        for i, (label, value) in enumerate(rows):
            tk.Label(frame, text=label, font=("Segoe UI", 9, "bold"),
                     bg=PANEL, fg=MUTED, width=12, anchor="w").grid(
                         row=i, column=0, sticky="w", padx=10, pady=1)
            var = tk.StringVar(value=value)
            self._overview_vars[label] = var
            value_label = tk.Label(frame, textvariable=var,
                                   font=CARD_FONT,
                                   bg=PANEL, fg=TEXT, anchor="w",
                                   justify="left", wraplength=600)
            value_label.grid(row=i, column=1, sticky="w", padx=4,
                             pady=1)
            self._overview_value_labels.append(value_label)
        frame.bind("<Configure>", self._wrap_overview_values)

    def _wrap_overview_values(self, event) -> None:
        """Keep overview values inside the panel at any width.

        The value labels start in column 1, about 123 px from
        the panel's left edge (label column + padding), so the
        wrap width is the panel width less that offset and the
        right padding. Guarded against repeat sets so a height
        change from wrapping does not queue another resize.
        """
        width = max(200, event.width - 150)
        for label in self._overview_value_labels:
            if label.winfo_exists() and label.cget("wraplength") != width:
                label.configure(wraplength=width)

    # Rows with a bar: the bar is the reading on a 0–100% scale
    # (a temperature against 100 °C, a clock against its
    # platform ceiling, power against 500 W, FPS against 240,
    # frame time against 50 ms). Disk and network have no
    # meaningful 0–100% scale — a throughput is not a fraction
    # of anything — so their rows show the value with no bar
    # rather than a bar on a made-up scale.
    _BAR_KEYS = frozenset({
        "cpu", "cpu_temp", "cpu_clock", "cpu_cores", "cpu_core_temp",
        "gpu", "gpu_temp", "gpu_hotspot", "gpu_vram",
        "gpu_clock", "gpu_power", "gpu_fan",
        "fps_now", "fps_avg", "fps_low", "fps_low01", "fps_frame",
    })

    def _card(self, parent: tk.Frame, title: str, key: str) -> tk.Frame:
        """Build one grouped row; the caller places it in its group.

        The Radiograph shape: a muted label on the left, a bold
        value on the right, and a thin soft-green bar underneath
        (the theme's group colour — in Graphite that is the one
        accent for every row, so there is no colour-coding).
        Values stay in the body text colour for readability.
        The bar fill is placed with a relative width, so it
        follows the row's width with no manual sizing
        (_update_cards only changes its relwidth).
        """
        accent = CARD_COLOURS.get(key, ACCENT)
        frame = tk.Frame(parent, bg=CARD, highlightbackground=PANEL_BORDER,
                         highlightthickness=1, bd=0)
        self._card_frames[key] = frame
        top = tk.Frame(frame, bg=CARD)
        top.pack(fill="x", padx=12,
                 pady=(10, 10 if key not in self._BAR_KEYS else 0))
        title_label = tk.Label(top, text=title, font=("Segoe UI", 10),
                               bg=CARD, fg=MUTED)
        title_label.pack(side="left")
        var = tk.StringVar(value="—")
        self._card_vars[key] = var
        value_label = tk.Label(top, textvariable=var, font=VALUE_FONT,
                               bg=CARD, fg=TEXT)
        value_label.pack(side="right")
        track = None
        fill = None
        if key in self._BAR_KEYS:
            track = tk.Frame(frame, bg=PANEL, height=6)
            track.pack(fill="x", padx=12, pady=(8, 10))
            fill = tk.Frame(track, bg=accent)
            fill.place(relx=0, rely=0, relwidth=0.0, relheight=1.0)
            self._card_bars[key] = fill
        # Short plain-English reason shown only when the value is
        # N/A (see _na_reason): "Needs LibreHardwareMonitor
        # running" beats a bare N/A, and a row with a real value
        # never shows this line — no extra clutter. The label is
        # created now and packed only when a reason exists, so a
        # row with no reason is exactly the height it was; a
        # row with a reason grows by one small line.
        note_label = tk.Label(frame, text="", font=("Segoe UI", 8),
                              bg=CARD, fg=MUTED)
        self._card_notes[key] = note_label
        # Per-core detail lines (CPU group only): the individual
        # core values behind the avg/max summary, packed under
        # the bar when there is anything to show. Their wrap
        # width follows the CPU group (see _wrap_group_details).
        detail_label = None
        if key in ("cpu_cores", "cpu_core_temp"):
            detail_label = tk.Label(
                frame, text="", font=("Segoe UI", 8), bg=CARD,
                fg=MUTED, anchor="w", justify="left", wraplength=320)
            self._core_detail_labels[key] = detail_label
        # Gentle hover lift (tkinter has no CSS hover/shadow, so
        # this just lightens the panel slightly while the pointer
        # is over it).
        hover_widgets = [frame, top, title_label, value_label,
                         note_label]
        if track is not None:
            hover_widgets.append(track)
        if fill is not None:
            hover_widgets.append(fill)
        if detail_label is not None:
            hover_widgets.append(detail_label)

        def _on_enter(_event: object) -> None:
            frame.configure(bg=CARD_HOVER)
            top.configure(bg=CARD_HOVER)
            title_label.configure(bg=CARD_HOVER)
            value_label.configure(bg=CARD_HOVER)
            note_label.configure(bg=CARD_HOVER)
            if detail_label is not None:
                detail_label.configure(bg=CARD_HOVER)

        def _on_leave(_event: object) -> None:
            frame.configure(bg=CARD)
            top.configure(bg=CARD)
            title_label.configure(bg=CARD)
            value_label.configure(bg=CARD)
            note_label.configure(bg=CARD)
            if detail_label is not None:
                detail_label.configure(bg=CARD)

        for widget in hover_widgets:
            widget.bind("<Enter>", _on_enter)
            widget.bind("<Leave>", _on_leave)
        return frame

    def _wrap_group_details(self, event) -> None:
        """Keep the per-core detail lines inside the CPU group.

        The detail labels sit two paddings inside the group, so
        the wrap width is the group width less that offset.
        Guarded against repeat sets so a height change from
        wrapping does not queue another resize.
        """
        width = max(100, event.width - 60)
        for label in self._core_detail_labels.values():
            if label.winfo_exists() and label.cget("wraplength") != width:
                label.configure(wraplength=width)

    def _draw_ram_donut(self, percent: float | None) -> None:
        """Redraw the Memory group's donut for ``percent`` (0–100)."""
        canvas = self._ram_donut_canvas
        if canvas is None or not canvas.winfo_exists():
            return
        canvas.delete("all")
        # Track: a full ring in the panel border colour.
        canvas.create_arc(14, 14, 136, 136, start=90, extent=-360,
                          style="arc", outline=PANEL_BORDER, width=12)
        if percent is not None:
            canvas.create_arc(14, 14, 136, 136, start=90,
                              extent=-max(0.0, min(100.0, percent)) * 3.6,
                              style="arc", outline=ACCENT, width=12)

    def _build_ram_donut(self, parent: tk.Frame) -> tk.Frame:
        """The Memory group's display: a donut, not a row.

        The Radiograph RAM card: a ring showing the used
        percentage with the number in the middle, and the
        used / total underneath (the same text the old RAM card
        showed, driven by the same _card_vars["ram"]). The N/A
        note label lives under the caption, like every other row.
        """
        frame = tk.Frame(parent, bg=CARD,
                         highlightbackground=PANEL_BORDER,
                         highlightthickness=1, bd=0)
        self._card_frames["ram"] = frame
        wrap = tk.Frame(frame, bg=CARD)
        wrap.pack(pady=(14, 0))
        canvas = tk.Canvas(wrap, width=150, height=150, bg=CARD,
                           highlightthickness=0, bd=0)
        canvas.pack()
        self._ram_donut_canvas = canvas
        self._draw_ram_donut(None)
        self._ram_donut_var = tk.StringVar(value="—")
        tk.Label(wrap, textvariable=self._ram_donut_var,
                 font=("Segoe UI", 20, "bold"), bg=CARD,
                 fg=TEXT).place(relx=0.5, rely=0.5, anchor="center")
        var = tk.StringVar(value="—")
        self._card_vars["ram"] = var
        tk.Label(frame, textvariable=var, font=VALUE_FONT,
                 bg=CARD, fg=TEXT).pack(pady=(8, 10))
        note_label = tk.Label(frame, text="", font=("Segoe UI", 8),
                              bg=CARD, fg=MUTED)
        self._card_notes["ram"] = note_label
        return frame

    def _build_cards(self) -> None:
        # Grouped layout, modelled on the Radiograph reference:
        # the readings live in spacious groups instead of a
        # tight grid of small cards. Top row, three groups
        # across — CPU (temp, clock, power, load, per-core
        # usage/temps), GPU (temp, hotspot, clock, power, load,
        # VRAM, fan) and Memory (the RAM donut). Bottom row —
        # System (disk, network) and, on Windows only, FPS
        # (now, average, 1% low, 0.1% low, frame time). Every
        # value the old 15-card grid showed is still shown, in
        # the same order inside its group — nothing is removed,
        # only regrouped (see _update_cards, which is unchanged
        # in what it computes). Placement is _apply_visibility's
        # job (called at the end of _build_ui): it packs the
        # visible rows and grids the visible groups.
        info = self.collector.info
        groups: list[tuple[str, str, str, list]] = [
            # Row titles are bare labels — the group header
            # already says CPU / GPU / FPS, so "CPU temp" would
            # repeat it (and the long "CPU cores" summary value
            # needs the room at 1024x768). Customise view keeps
            # the full "CPU temp" style labels (see CARD_ITEMS).
            ("cpu", "CPU", info.cpu_model or "", [
                ("Usage", "cpu"), ("Temperature", "cpu_temp"),
                ("Clock", "cpu_clock"), ("Cores", "cpu_cores"),
                ("Core temp", "cpu_core_temp"),
            ]),
            ("gpu", "GPU", info.gpu_name or "No GPU detected", [
                ("Usage", "gpu"), ("Temperature", "gpu_temp"),
                ("Hotspot", "gpu_hotspot"),
                ("VRAM", "gpu_vram"), ("Clock", "gpu_clock"),
                ("Power", "gpu_power"), ("Fan", "gpu_fan"),
            ]),
            ("ram", "Memory",
             f"{info.ram_total_gb:.1f} GB installed"
             if info.ram_total_gb else "", [
                ("RAM used", "ram"),
            ]),
            ("system", "System", "Disks & network", [
                ("Disk read / write", "disk"),
                ("Network down / up", "net"),
            ]),
        ]
        if FPS_SUPPORTED:
            groups.append(
                ("fps", "FPS", "PresentMon", [
                    ("Now", "fps_now"),
                    ("Average", "fps_avg"),
                    ("1% Low", "fps_low"),
                    ("0.1% Low", "fps_low01"),
                    ("Frame time", "fps_frame"),
                ]))
        self._groups_frame = tk.Frame(self._scroll_inner, bg=BG)
        # Packed here, before _build_charts packs the charts:
        # the pack order in _scroll_inner is the display order,
        # so the groups must be packed now, not later in
        # _apply_visibility (which runs after the charts exist
        # and would put the groups below them). It stays packed
        # permanently, so it can never be re-packed below the
        # charts.
        self._groups_frame.pack(fill="x", padx=16, pady=(4, 0))
        self._cards_grid = self._groups_frame
        top = tk.Frame(self._groups_frame, bg=BG)
        top.pack(fill="x")
        bottom = tk.Frame(self._groups_frame, bg=BG)
        bottom.pack(fill="x", pady=(12, 0))
        self._groups_top = top
        self._groups_bottom = bottom
        for col in range(3):
            top.columnconfigure(col, weight=1, uniform="groups_top")
        top.rowconfigure(0, weight=1)
        for col in range(2):
            bottom.columnconfigure(col, weight=1, uniform="groups_bot")
        bottom.rowconfigure(0, weight=1)
        self._group_frames = {}
        self._group_rows = {}
        self._card_order = []
        for group_key, title, subtitle, rows in groups:
            container = top if group_key in ("cpu", "gpu", "ram") \
                else bottom
            group = tk.Frame(container, bg=CARD,
                             highlightbackground=PANEL_BORDER,
                             highlightthickness=1, bd=0)
            self._group_frames[group_key] = group
            self._group_rows[group_key] = [key for _t, key in rows]
            if group_key != "fps":
                self._card_order.extend(
                    key for _t, key in rows)
            else:
                self._fps_keys = [key for _t, key in rows]
            header = tk.Frame(group, bg=CARD)
            header.pack(fill="x", padx=14, pady=(12, 6))
            tk.Label(header, text=title, font=("Segoe UI", 12, "bold"),
                     bg=CARD, fg=TEXT, anchor="w").pack(anchor="w")
            if subtitle:
                tk.Label(header, text=subtitle,
                         font=SUBTITLE_FONT, bg=CARD, fg=MUTED,
                         anchor="w").pack(anchor="w")
            for row_title, key in rows:
                if key == "ram":
                    self._build_ram_donut(group)
                else:
                    self._card(group, row_title, key)
            if group_key == "cpu":
                group.bind("<Configure>", self._wrap_group_details)
        # The FPS group is the bottom row's second group on
        # Windows; on Linux there is no FPS group at all, so
        # _fps_row stays None.
        self._fps_row = self._group_frames.get("fps")

    def _build_charts(self) -> None:
        """Create the chart area's state; the figure is built lazily.

        Called from _build_ui at startup and on every theme switch.
        It only creates the "all hidden" placeholder and resets the
        chart state — the matplotlib import and the figure itself
        happen in _ensure_charts, the first time the user actually
        looks at the charts (see there for the why: ~55 MB). The
        one exception is a theme switch after the charts were
        already built: _rebuild_ui tore the figure down, so it is
        rebuilt here at once, under the new theme, instead of
        waiting for the next view.
        """
        # Shown only when every chart is hidden, so the chart area
        # never leaves an empty blank space.
        self._charts_placeholder = tk.Label(
            self._scroll_inner,
            text="All charts are hidden — open “Customise view” above "
                 "to show them again.",
            font=SUBTITLE_FONT, bg=BG, fg=MUTED)
        self.fig = None
        self.axes: list = []
        self.lines: dict[str, object] = {}
        self.fills: dict[str, list] = {}
        self.canvas = None
        self._canvas_widget = None
        if getattr(self, "_charts_built", False):
            self._rebuild_charts()

    def _ensure_charts(self) -> bool:
        """Build the charts on first view; True when they are built.

        This is where the memory saving lives: importing matplotlib
        (~40 MB with numpy) and creating the figure, its axes and
        its raster buffers (~13 MB) happen here, not at startup.
        A run that stays on the Overview — or sits minimised in the
        tray — never pays for charts it never shows, and a run that
        does look at them pays exactly what it always did. History
        keeps appending from the first tick either way, so the
        charts draw the full window the moment they appear.
        Returns False when there is nothing to build (every chart
        hidden — the placeholder is shown instead) or the import
        failed; a failed build leaves _charts_built False so the
        next view retries.
        """
        if getattr(self, "_charts_built", False):
            return True
        if not self._visible_chart_keys:
            if self._charts_placeholder is not None:
                self._charts_placeholder.pack(fill="x", padx=16, pady=12)
            self._update_scroll_region()
            return False
        try:
            _load_matplotlib()
        except Exception:
            return False
        self._charts_built = True
        try:
            self._rebuild_charts()
        except Exception:
            self._charts_built = False
            return False
        if self.canvas is None:
            self._charts_built = False
            return False
        return True

    def _scrolled_to_bottom(self) -> bool:
        """True when the scroll position shows the bottom of the page.

        The charts live at the bottom, so reaching the bottom is
        the signal to build them (see _redraw_stale_charts). A
        canvas shorter than 100 px has not been laid out yet — the
        construction tick runs before the first paint — so it never
        counts, or the charts would build at startup on a guess.
        """
        scroll = getattr(self, "_scroll_canvas", None)
        if scroll is None:
            return False
        try:
            if scroll.winfo_height() < 100:
                return False
            _top, bottom = scroll.yview()
        except tk.TclError:
            return False
        return bottom >= 0.999

    def _rebuild_charts(self) -> None:
        """Rebuild the chart figure for the currently visible charts.

        The grid is sized to the visible set (1 chart → 1×1, 2–3 →
        one row, 4–6 → two rows of three, 7–8 → two rows of four),
        so hiding a chart never leaves an empty cell behind.
        Existing history is kept and redrawn.
        """
        if not getattr(self, "_charts_built", False):
            # Not built yet (lazy — see _ensure_charts): there is
            # no figure to rebuild, and importing matplotlib just
            # to rebuild nothing would throw the saving away. Keep
            # the "all hidden" placeholder in step with the visible
            # set so it never lies about the charts.
            if self._charts_placeholder is not None:
                if self._visible_chart_keys:
                    self._charts_placeholder.pack_forget()
                else:
                    self._charts_placeholder.pack(fill="x", padx=16, pady=12)
            self._update_scroll_region()
            return
        # Chart colours follow the active theme, re-applied on
        # every build/rebuild (theme switches and Customise-view
        # toggles both come through here). Chart text in Segoe UI
        # when it exists (Windows), so chart titles and labels
        # match the app's typography; on systems without it (this
        # Linux VM) matplotlib keeps its default DejaVu Sans and
        # no "font not found" warning is raised. The check goes
        # through tkinter's own font list instead of matplotlib's
        # font_manager: importing font_manager costs ~0.35 s at
        # startup, while the fonts Tk already knows are one cheap
        # query (cached per process).
        mpl = _load_matplotlib()[0]
        if _has_segoe_ui(self.root):
            mpl.rcParams["font.family"] = "Segoe UI"
        mpl.rcParams.update({
            "figure.facecolor": PANEL,
            "axes.facecolor": PANEL,
            "axes.edgecolor": PANEL_BORDER,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": TEXT,
        })
        # Tear down the old figure/canvas first.
        old_canvas = self.canvas
        if self._canvas_widget is not None:
            try:
                self._canvas_widget.pack_forget()
                self._canvas_widget.destroy()
            except tk.TclError:
                pass
            self._canvas_widget = None
        # No pyplot registry to close the figure from (the figure
        # is built directly, below): dropping the reference is
        # enough, and _dispose_chart_canvas frees the canvas's
        # renderer and photo image.
        self.fig = None
        self.canvas = None
        self._dispose_chart_canvas(old_canvas)
        self.lines = {}
        self.fills = {}
        # A new figure means a new background: nothing cached
        # from the old one is valid any more.
        self._chart_bg = None
        self._chart_bg_size = None
        self._chart_limits = {}

        visible = list(self._visible_chart_keys)
        if not visible:
            if self._charts_placeholder is not None:
                self._charts_placeholder.pack(fill="x", padx=16, pady=12)
            self.canvas = None
            self._update_scroll_region()
            return
        if self._charts_placeholder is not None:
            self._charts_placeholder.pack_forget()

        # Figure height: each row is ~2.9" tall — roomy enough to
        # read at a glance, matching the spacious grouped layout
        # above — and the canvas is packed fill="x" only, never
        # expanding (expanding is what used to squeeze the
        # controls and FPS row off the bottom of the window).
        by_key = {c[0]: c[1:] for c in CHARTS}
        n = len(visible)
        if n == 1:
            nrows, ncols, figsize = 1, 1, (12, 2.9)
        elif n <= 3:
            nrows, ncols, figsize = 1, n, (12, 3.1)
        elif n == 4:
            nrows, ncols, figsize = 2, 2, (12, 5.4)
        elif n <= 6:
            nrows, ncols, figsize = 2, 3, (12, 5.8)
        else:
            # 7–8 charts (Windows with the FPS and frame-time
            # charts): two rows of four. A 2×3 grid would only
            # have six cells and silently drop the last charts.
            nrows, ncols, figsize = 2, 4, (12, 5.8)
        self.fig = _Figure(figsize=figsize)
        axes = self.fig.subplots(nrows, ncols)
        # Extra vertical padding between rows so the second row's
        # titles never sit on the first row's "seconds ago" labels.
        self.fig.tight_layout(pad=2.0, h_pad=2.5)
        if n == 1:
            axes_flat = [axes]
        else:
            axes_flat = list(axes.flat)
        self.axes = axes_flat[:n]
        for extra_ax in axes_flat[n:]:
            extra_ax.set_visible(False)

        for key, ax in zip(visible, self.axes):
            title, unit, colour, ymax = by_key[key]
            ax.set_title(title, fontsize=11, color=TEXT, pad=10)
            ax.set_ylim(0, ymax)
            ax.set_xlim(0, self._history_seconds)
            ax.set_xlabel("seconds ago", fontsize=8)
            ax.set_ylabel(unit, fontsize=8)
            # Softer gridlines, and only the left/bottom spines:
            # the top/right frame lines add visual weight without
            # carrying any information.
            ax.grid(True, color=PANEL_BORDER, linewidth=0.5, alpha=0.35)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            for spine in (ax.spines["left"], ax.spines["bottom"]):
                spine.set_color(PANEL_BORDER)
                spine.set_linewidth(0.7)
            ax.tick_params(labelsize=8)
            (line,) = ax.plot([], [], color=colour, linewidth=2.0)
            # Animated artists are skipped by a full figure draw:
            # _redraw_charts paints them itself with draw_artist
            # (see the blitting note there). That is what lets a
            # tick re-render only the lines and fills instead of
            # the whole figure.
            line.set_animated(True)
            self.lines[key] = line
            # The two gradient-style fills are created once, here,
            # and _redraw_charts only rewrites their vertices
            # (PolyCollection.set_verts) each tick. Rebuilding
            # them with fill_between every tick cost ~5 ms per
            # tick in object churn for the identical picture —
            # the same polygon, drawn from the same points.
            self.fills[key] = [
                ax.fill_between([], [], color=colour, alpha=0.16,
                                linewidth=0),
                ax.fill_between([], [], color=colour, alpha=0.08,
                                linewidth=0),
            ]
            for fill in self.fills[key]:
                fill.set_animated(True)
                fill.set_visible(False)
            self._chart_limits[key] = (0, self._history_seconds, 0, ymax)

        self.canvas = _FigureCanvasTkAgg(self.fig, master=self._scroll_inner)
        self._canvas_widget = self.canvas.get_tk_widget()
        # A window resize makes matplotlib resize the figure and
        # queue its own idle redraw (background only, since the
        # data artists are animated). _on_chart_canvas_configure
        # queues our repaint with data instead, and cancels
        # matplotlib's pending one — see there.
        self._canvas_widget.bind(
            "<Configure>", self._on_chart_canvas_configure, add="+")
        # fill="x" only: never expand — expanding is what squeezed
        # the controls and FPS row off the bottom of the window.
        self._canvas_widget.pack(fill="x", padx=16, pady=6)
        self._update_scroll_region()
        # Redraw any history already collected for these charts.
        self._redraw_charts()

    def _dispose_chart_canvas(self, canvas) -> None:
        """Free everything a discarded chart canvas still holds.

        Destroying the canvas widget and dropping the figure are
        not enough on their own: matplotlib's FigureCanvasTk binds a
        <Destroy> handler on the root window whose closure keeps
        the canvas object alive for the life of the app, and
        through it the Tk photo image (the raster of the whole
        chart area), the figure and the cached Agg renderer (each
        a full RGBA buffer). Every Customise-view toggle leaked
        ~13 MB this way, with no plateau. Deleting the photo
        image from the Tk interpreter and dropping the canvas's
        references to the figure, the canvas widget and the
        renderer lets all of it go. Every step is guarded: a
        missing image or an already-destroyed interpreter must
        never raise here.
        """
        if canvas is None:
            return
        photo = getattr(canvas, "_tkphoto", None)
        if photo is not None:
            try:
                self.root.tk.call("image", "delete", str(photo))
            except Exception:
                pass
        for attr in ("_tkphoto", "_tkcanvas", "figure", "renderer"):
            try:
                setattr(canvas, attr, None)
            except Exception:
                pass

    def _on_chart_canvas_configure(self, _event: object) -> None:
        """Canvas resized: repaint with data at the new size.

        A repaint is queued on idle — in the same idle batch as
        matplotlib's own resize draw — so the chart is repainted
        with its data before the screen refreshes and no
        empty-axes frame is ever shown. At most one repaint is
        queued, however many Configure events a resize drag
        fires. (A 100 ms debounce was tried instead: it saved
        one full draw during the startup layout flurry, but left
        the charts visibly empty for that 100 ms after every
        resize, so it was reverted.)

        The cached background is deliberately NOT invalidated
        here: _redraw_charts re-checks the figure size itself
        and only takes the full-draw path when the size really
        changed. Invalidating on every Configure event meant the
        startup layout flurry (several Configure events at the
        same size, as the scrollbar appears and the window
        settles) forced a ~150 ms full draw per event. Likewise
        matplotlib's own pending idle draw is cancelled — the
        queued repaint below paints the same figure, with data,
        at the new size, so the extra draw is pure waste.
        """
        canvas = getattr(self, "canvas", None)
        if canvas is not None:
            idle_id = getattr(canvas, "_idle_draw_id", None)
            if idle_id:
                # Cancel on the canvas widget itself, not the
                # root: the idle draw was scheduled with
                # canvas._tkcanvas.after_idle, so only cancelling
                # there removes the callback command from that
                # widget's own list. Cancelling from the root
                # deletes the command globally but leaves the
                # canvas still listing it — and the canvas's
                # later destroy then fails with "can't delete
                # Tcl command" (the old widget even survives a
                # rebuild's destroy, swallowed by its try/except).
                tkcanvas = getattr(canvas, "_tkcanvas", None)
                if tkcanvas is not None:
                    try:
                        tkcanvas.after_cancel(idle_id)
                    except Exception:
                        pass
                try:
                    canvas._idle_draw_id = None
                except Exception:
                    pass
        if self._chart_redraw_pending:
            return
        self._chart_redraw_pending = True
        try:
            self.root.after_idle(self._redraw_charts_idle)
        except Exception:
            self._chart_redraw_pending = False

    def _redraw_charts_idle(self) -> None:
        """Idle-queued repaint after a resize (see above)."""
        self._chart_redraw_pending = False
        try:
            self._redraw_charts()
        except Exception:
            pass

    def _bar_button(self, parent, text, command, primary=False):
        """One consistently styled button for the bottom bars.

        A ttk.Button on the "Bar" styles (see _build_ui): same font
        and padding everywhere, a 1 px border, hover and disabled
        states. Primary actions get the accent style.
        """
        # ttk buttons default to a fixed width of 10 characters,
        # which would make "Pause" as wide as "Clear history" and
        # waste ~150 px across the row — width=0 sizes each
        # button to its own text instead.
        return ttk.Button(parent, text=text, command=command, width=0,
                          style="BarPrimary.TButton" if primary
                          else "Bar.TButton")

    def _build_controls(self) -> None:
        # Pinned to the bottom of the window (see _build_ui): these
        # bars are always visible, never scrolled away or clipped.
        # A hairline divider separates the control bars from the
        # scrolling content above, so the bottom reads as one
        # distinct control area instead of loose widgets.
        tk.Frame(self._bottom_frame, bg=PANEL_BORDER,
                 height=1).pack(fill="x")
        bar = tk.Frame(self._bottom_frame, bg=BG)
        bar.pack(fill="x", padx=16, pady=(8, 0))

        tk.Label(bar, text="Refresh:", bg=BG, fg=MUTED,
                 font=BTN_FONT).pack(side="left")
        menu = ttk.OptionMenu(bar, self.interval_s, 1, 2, 5,
                              command=self._on_interval_change,
                              style="Bar.TMenubutton")
        # ttk menubuttons default to a fixed 10-character width
        # (see _bar_button) — OptionMenu's constructor rejects a
        # width option, so set it after construction instead.
        try:
            menu.configure(width=0)
        except tk.TclError:
            pass
        menu.pack(side="left", padx=(4, 4))
        try:
            menu["menu"].configure(bg=PANEL, fg=TEXT,
                                   activebackground=PANEL_HOVER,
                                   activeforeground=TEXT)
        except tk.TclError:
            pass
        tk.Label(bar, text="s", bg=BG, fg=MUTED,
                 font=BTN_FONT).pack(side="left", padx=(0, 10))

        self._pause_btn = self._bar_button(
            bar, "Pause", self._toggle_pause, primary=True)
        self._pause_btn.pack(side="left", padx=(0, 6))
        self._bar_button(bar, "Clear history",
                         self._clear_history).pack(side="left", padx=(0, 6))
        # Gaming sessions: hand-start one on any platform (this is
        # how Linux gets session summaries, since it has no FPS
        # tracking). The finished-session history and Settings
        # both live in the sidebar, so there are no Sessions or
        # Settings buttons down here.
        self._session_btn = self._bar_button(
            bar, "Start session", self._toggle_session)
        self._session_btn.pack(side="left", padx=(0, 6))
        ttk.Checkbutton(bar, text="Log to CSV",
                        variable=self.logging_enabled,
                        command=self._toggle_logging,
                        style="Bar.TCheckbutton").pack(
                            side="left", padx=(6, 0))
        # Pill-style status badge, matching the uptime badge above.
        # Its padding matches the button height, so the badge sits
        # on the same baseline as the buttons beside it.
        status_badge = tk.Frame(bar, bg=PANEL,
                                highlightbackground=PANEL_BORDER,
                                highlightthickness=1, bd=0)
        status_badge.pack(side="right")
        self._status_label = tk.Label(status_badge,
                                      textvariable=self._status_var, bg=PANEL,
                                      fg=GREEN, font=SUBTITLE_FONT)
        self._status_label.pack(padx=10, pady=5)

        # -- Tools row -----------------------------------------------------
        # Sensor details is the one tool with no sidebar home,
        # so it stays down here; Overlay, Mini Mode and top
        # processes all live in the sidebar now. The shortcut
        # hint stays beside it.
        tools_bar = tk.Frame(self._bottom_frame, bg=BG)
        tools_bar.pack(fill="x", padx=16, pady=(2, 2))
        self._bar_button(tools_bar, "Sensor details",
                         self._show_sensor_details).pack(side="left")
        tk.Label(tools_bar,
                 text="Overlay shortcut: "
                      f"{self._settings.get('overlay_hotkey', DEFAULT_HOTKEY)}"
                      if FPS_SUPPORTED else
                      "Overlay shortcut: Windows only — use the Overlay button",
                 bg=BG, fg=MUTED, font=SUBTITLE_FONT).pack(
                     side="left", padx=12)
        # Update checker: a small note in the far-right corner of
        # the bottom bar, only while a newer version is available
        # (see _show_update_label). It is created here but not
        # packed — an empty label would still take up space, so
        # the corner stays empty when the app is up to date or
        # the check could not run. Clicking it opens the releases
        # page in the default browser.
        self._update_label = tk.Label(
            tools_bar, text="", bg=BG, fg=ACCENT,
            font=SUBTITLE_FONT, cursor="hand2")
        self._update_label.bind("<Button-1>", self._open_releases_page)
        self._update_label.bind(
            "<Enter>",
            lambda _e: self._update_label.configure(fg=ACCENT_LIGHT))
        self._update_label.bind(
            "<Leave>",
            lambda _e: self._update_label.configure(fg=ACCENT))
        if self._update_available_version is not None:
            # A theme switch rebuilt the window: put the note
            # back, so a found update is not lost by re-theming.
            self._show_update_label(self._update_available_version)

        # -- FPS tracking row ------------------------------------------------
        # Windows only: PresentMon captures frames for the target
        # process. Any process name can be typed — no game is assumed.
        # On Linux this whole row is skipped — _fps_btn stays None.
        if not FPS_SUPPORTED:
            return
        fps_bar = tk.Frame(self._bottom_frame, bg=BG)
        fps_bar.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(fps_bar, text="Game / process:", bg=BG,
                 fg=MUTED, font=BTN_FONT).pack(side="left")
        # A bordered entry with an accent focus ring, so the target
        # field reads as a proper input instead of a flat box.
        self._fps_entry = tk.Entry(fps_bar,
                                   textvariable=self.fps_target_var,
                                   bg=PANEL, fg=TEXT, width=24,
                                   relief="flat", insertbackground=TEXT,
                                   font=BTN_FONT, bd=0,
                                   highlightthickness=1,
                                   highlightbackground=PANEL_BORDER,
                                   highlightcolor=ACCENT)
        self._fps_entry.pack(side="left", padx=(4, 8))
        self._bar_button(fps_bar, "Detect",
                         self._on_fps_detect).pack(side="left", padx=(0, 6))
        self._bar_button(fps_bar, "Browse...",
                         self._on_fps_browse).pack(side="left", padx=(0, 6))
        # The Steam library picker lives in the sidebar
        # (Steam Games), not in this row.
        self._fps_btn = self._bar_button(
            fps_bar, "Start FPS tracking", self._toggle_fps_tracking,
            primary=True)
        self._fps_btn.pack(side="left", padx=(0, 6))
        tk.Label(fps_bar, textvariable=self._fps_status_var, bg=BG,
                 fg=MUTED, font=SUBTITLE_FONT).pack(side="left", padx=8)

    # -- Update checker ----------------------------------------------------

    def _check_for_updates(
        self, status_var: tk.StringVar | None = None,
    ) -> None:
        """Ask GitHub for a newer release, in a background thread.

        ``status_var`` is the Settings window's result line (None
        for the silent startup check). The network call never runs
        on the main thread, so it cannot slow startup or the
        1-second tick. The thread only fetches and puts the result
        in a queue — it never touches tkinter, which must only be
        called from the main thread (a widget call from the worker
        raises "main thread is not in main loop"). A poll on the
        main thread (see _poll_update_result) picks the result up
        and applies it. A failed check is silent for the startup
        path (no label, no error); the manual path reports it in
        the Settings window instead (see _on_update_checked).
        """
        self._update_pending += 1
        if self._update_pending == 1:
            self.root.after(200, self._poll_update_result)

        def _run() -> None:
            latest = fetch_latest_version()
            self._update_queue.put((latest, status_var))

        threading.Thread(target=_run, daemon=True).start()

    def _poll_update_result(self) -> None:
        """Apply finished update checks (main thread).

        Drains the queue of (latest, status_var) results and
        applies each with _on_update_checked. Keeps polling
        every 200 ms while a check is still in flight, and stops
        once every started check has reported back.
        """
        while True:
            try:
                latest, status_var = self._update_queue.get_nowait()
            except queue.Empty:
                break
            self._update_pending -= 1
            try:
                self._on_update_checked(latest, status_var)
            except tk.TclError:
                pass
        if self._update_pending > 0:
            try:
                self.root.after(200, self._poll_update_result)
            except tk.TclError:
                pass

    def _on_update_checked(
        self, latest: str | None,
        status_var: tk.StringVar | None = None,
    ) -> None:
        """Apply an update-check result (main thread).

        ``latest`` is the newest release version, or None when the
        check could not be completed. The distinction matters for
        the manual check: "up to date" and "could not check" are
        different answers, and the status line says which.
        """
        if latest is not None and is_newer(latest, __version__):
            self._show_update_label(latest)
            if status_var is not None:
                status_var.set(
                    f"Version {latest} is available — see the note "
                    "in the corner of the main window.")
        elif latest is not None:
            if status_var is not None:
                status_var.set(
                    f"You're up to date (version {__version__}).")
        else:
            if status_var is not None:
                status_var.set(
                    "Could not check for updates — are you online?")

    def _show_update_label(self, version: str) -> None:
        """Show the corner note: "v2.1.0 available"."""
        self._update_available_version = version
        label = self._update_label
        if label is None:
            return
        label.configure(text=f"v{version} available")
        label.pack(side="right", padx=(12, 0))

    def _hide_update_label(self) -> None:
        """Hide the corner note (update checks switched off)."""
        self._update_available_version = None
        label = self._update_label
        if label is not None:
            label.pack_forget()

    def _open_releases_page(self, _event: object = None) -> None:
        """Open the GitHub releases page in the default browser."""
        try:
            webbrowser.open(RELEASES_PAGE_URL)
        except Exception:
            pass

    # -- Benchmark mode ----------------------------------------------------
    # See benchmark.py: a one-click ~60 s load (CPU single-core,
    # CPU all-cores, memory, disk) that scores this PC. The load
    # runs in a background thread; the thread only posts progress
    # and the finished result to _benchmark_queue, and the main
    # thread applies them with _poll_benchmark — the worker never
    # touches tkinter (same rule as the update checker).

    def _show_benchmark(self) -> None:
        """Benchmark window: past runs, Run / Cancel, results.

        One window at a time: opening it again while a run is in
        progress just raises the window that is already there.
        Closing it mid-run cancels the run — a load the user can
        no longer see is a load that should stop.
        """
        if self._benchmark_window is not None:
            try:
                self._benchmark_window.lift()
                self._benchmark_window.focus_set()
                return
            except tk.TclError:
                self._benchmark_window = None
        window = tk.Toplevel(self.root)
        window.title("Benchmark")
        window.configure(bg=BG)
        window.geometry("540x640")
        window.transient(self.root)
        self._benchmark_window = window
        window.protocol("WM_DELETE_WINDOW", self._close_benchmark_window)
        tk.Label(window, text="Benchmark", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(
            window,
            text="A ~60-second load on your CPU, memory and disk, "
                 "then a score for this PC.",
            font=SUBTITLE_FONT, bg=BG, fg=MUTED).pack(
                anchor="w", padx=16, pady=(0, 8))

        # Run / Cancel / Close are pinned to the bottom first,
        # and the intro, progress, results and history scroll
        # above them (the session-summary pattern).
        buttons = tk.Frame(window, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=16, pady=(0, 14))
        body = self._scrollable_area(window)
        self._benchmark_body = body

        self._benchmark_stage_var = tk.StringVar(value="")
        tk.Label(body, textvariable=self._benchmark_stage_var,
                 font=CARD_FONT, bg=BG, fg=MUTED).pack(
                     anchor="w", padx=16, pady=(0, 4))
        self._benchmark_bar = ttk.Progressbar(
            body, orient="horizontal", length=480, mode="determinate")
        self._benchmark_bar.pack(fill="x", padx=16, pady=(0, 8))
        self._benchmark_bar.pack_forget()

        self._benchmark_run_btn = tk.Button(
            buttons, text="Run benchmark",
            command=self._start_benchmark,
            bg=ACCENT, fg=BG, relief="flat",
            padx=16, pady=6, activebackground=ACCENT_LIGHT,
            activeforeground=BG)
        self._benchmark_run_btn.pack(side="left")
        self._benchmark_cancel_btn = tk.Button(
            buttons, text="Cancel",
            command=self._cancel_benchmark,
            bg=PANEL, fg=TEXT, relief="flat",
            padx=16, pady=6, activebackground=PANEL_HOVER,
            activeforeground=TEXT, state="disabled")
        self._benchmark_cancel_btn.pack(side="left", padx=(8, 0))
        tk.Button(buttons, text="Close",
                  command=self._close_benchmark_window,
                  bg=PANEL, fg=TEXT, relief="flat",
                  padx=16, pady=6, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right")

        self._fill_benchmark_body()

    def _fill_benchmark_body(self) -> None:
        """Intro + results (if any) + past runs, inside the dialog."""
        body = self._benchmark_body
        if body is None:
            return
        for child in body.winfo_children():
            # The stage label and progress bar live at the top of
            # the body and are not part of the refillable content.
            if child is self._benchmark_bar:
                continue
            if isinstance(child, tk.Label) and child.cget(
                    "textvariable") == str(self._benchmark_stage_var):
                continue
            child.destroy()
        tk.Label(
            body,
            text="Scores only mean something compared with other "
                 "Raven Monitor runs on this PC — before and after "
                 "an upgrade, say. They are not comparable with "
                 "other benchmark tools. There is no 3D test: the "
                 "GPU section shows temperature, clock and power "
                 "during the run instead.",
            font=CARD_FONT, bg=BG, fg=MUTED, wraplength=480,
            justify="left", anchor="w").pack(
                anchor="w", padx=16, pady=(0, 8))
        if self._benchmark_result is not None:
            self._fill_benchmark_result(body, self._benchmark_result)
        self._fill_benchmark_history(body)

    def _fill_benchmark_result(self, body: tk.Frame,
                               result: BenchmarkResult) -> None:
        """The finished run's scores, thermals and comparison."""
        stats = tk.Frame(body, bg=BG)
        stats.pack(fill="x", padx=16, pady=4)
        stats.columnconfigure(1, weight=1)
        rows: list[tuple[str, str]] = [
            ("Overall score",
             f"{result.overall_score:,}"
             if result.overall_score is not None else "—"),
            ("CPU (single core)",
             _fmt_score(result.cpu_single_score,
                        result.cpu_single_mbs, "MB/s")),
            ("CPU (all cores)",
             _fmt_score(result.cpu_multi_score,
                        result.cpu_multi_mbs, "MB/s")),
            ("Memory",
             _fmt_score(result.memory_score,
                        result.memory_mbs, "MB/s")),
            ("Disk",
             _fmt_score(result.disk_score, None, "")
             if result.disk_read_mbs is None
             else f"{result.disk_score:,}  "
                  f"(read {result.disk_read_mbs:,.0f} MB/s, "
                  f"write {result.disk_write_mbs:,.0f} MB/s)"),
            ("Peak CPU temp", fmt_temp(result.peak_cpu_temp_c)),
            ("Peak GPU temp", fmt_temp(result.peak_gpu_temp_c)),
            ("Avg GPU clock", fmt_mhz(result.avg_gpu_clock_mhz)),
            ("Peak GPU power", fmt_watts(result.peak_gpu_power_w)),
        ]
        for i, (label, value) in enumerate(rows):
            tk.Label(stats, text=label, font=("Segoe UI", 9, "bold"),
                     bg=BG, fg=MUTED, width=16, anchor="w").grid(
                         row=i, column=0, sticky="w", padx=4, pady=2)
            tk.Label(stats, text=value, font=CARD_FONT,
                     bg=BG, fg=TEXT, anchor="w").grid(
                         row=i, column=1, sticky="w", padx=4, pady=2)
        if result.throttling_suspected:
            tk.Label(
                body,
                text="Possible throttling: the PC was hot and a CPU "
                     "stage slowed down in its second half. Check "
                     "cooling before trusting this run's scores.",
                font=CARD_FONT, bg=BG, fg=AMBER, wraplength=480,
                justify="left", anchor="w").pack(
                    anchor="w", padx=16, pady=(4, 0))
        previous = self._benchmark_previous_result
        if previous is not None:
            deltas = compare_results(result, previous)
            changed = [(part, delta) for part, delta in deltas.items()
                       if delta is not None]
            if changed:
                names = {
                    "cpu_single_score": "CPU single-core",
                    "cpu_multi_score": "CPU all-cores",
                    "memory_score": "Memory",
                    "disk_score": "Disk",
                    "overall_score": "Overall",
                }
                summary = ", ".join(
                    f"{names[part]} {delta:+.1f}%"
                    for part, delta in changed)
                tk.Label(
                    body,
                    text=f"vs previous run "
                         f"({previous.started_label}): {summary}",
                    font=CARD_FONT, bg=BG, fg=GREEN, wraplength=480,
                    justify="left", anchor="w").pack(
                        anchor="w", padx=16, pady=(4, 0))

    def _fill_benchmark_history(self, body: tk.Frame) -> None:
        """Past runs, newest first — the before/after comparison."""
        runs = self._benchmark_store.load()
        frame = tk.LabelFrame(body, text="Past runs",
                              bg=PANEL, fg=MUTED, bd=1, relief="solid",
                              highlightbackground=PANEL_BORDER,
                              padx=10, pady=8)
        frame.pack(fill="x", padx=16, pady=8)
        if not runs:
            tk.Label(frame,
                     text="No runs yet — run your first benchmark "
                          "above.",
                     font=CARD_FONT, bg=PANEL, fg=MUTED,
                     wraplength=460, justify="left").pack(
                         anchor="w", padx=4, pady=4)
            return
        for run in reversed(runs[-5:]):
            overall = (f"{run.overall_score:,}"
                       if run.overall_score is not None else "—")
            tk.Label(
                frame,
                text=f"{run.started_label}  •  Overall {overall}  •  "
                     f"CPU {run.cpu_multi_score or '—'}  •  "
                     f"Disk {run.disk_score or '—'}",
                font=CARD_FONT, bg=PANEL, fg=TEXT,
                anchor="w", justify="left").pack(
                    anchor="w", padx=4, pady=2)

    def _benchmark_previous(self) -> BenchmarkResult | None:
        """The most recent saved run (not the one just finished).

        Called before the new result is saved, so the comparison
        is against the previous run — never the run itself.
        """
        runs = self._benchmark_store.load()
        return runs[-1] if runs else None

    def _start_benchmark(self) -> None:
        """Start a run in a background thread (see benchmark.py)."""
        if self._benchmark_running:
            return
        self._benchmark_running = True
        self._benchmark_result = None
        self._benchmark_cancel = threading.Event()
        if self._benchmark_run_btn is not None:
            self._benchmark_run_btn.configure(state="disabled")
        if self._benchmark_cancel_btn is not None:
            self._benchmark_cancel_btn.configure(state="normal")
        if self._benchmark_bar is not None:
            self._benchmark_bar.configure(value=0)
            self._benchmark_bar.pack(fill="x", padx=16, pady=(0, 8))
        if self._benchmark_stage_var is not None:
            self._benchmark_stage_var.set("Starting…")
        self._fill_benchmark_body()

        runner = BenchmarkRunner(
            sample_fn=lambda: self._latest_sample)
        cancel = self._benchmark_cancel
        queue_ = self._benchmark_queue

        def _go() -> None:
            try:
                result = runner.run(
                    progress=lambda label, elapsed, total:
                    queue_.put(("progress", label, elapsed, total)),
                    cancel=cancel)
                queue_.put(("done", result, False))
            except Exception as exc:  # a failed run, not a cancel
                queue_.put(("done", None, str(exc)))

        threading.Thread(target=_go, daemon=True).start()
        self.root.after(200, self._poll_benchmark)

    def _cancel_benchmark(self) -> None:
        """Stop the load promptly; the run saves nothing."""
        if self._benchmark_cancel is not None:
            self._benchmark_cancel.set()
        if self._benchmark_cancel_btn is not None:
            self._benchmark_cancel_btn.configure(state="disabled")
        if self._benchmark_stage_var is not None:
            self._benchmark_stage_var.set("Cancelling…")

    def _poll_benchmark(self) -> None:
        """Apply finished benchmark progress / results (main thread)."""
        while True:
            try:
                item = self._benchmark_queue.get_nowait()
            except queue.Empty:
                break
            kind = item[0]
            if kind == "progress":
                _, label, elapsed, total = item
                if self._benchmark_stage_var is not None:
                    self._benchmark_stage_var.set(
                        f"{label} — {int(elapsed)}s of ~{int(total)}s")
                if self._benchmark_bar is not None:
                    self._benchmark_bar.configure(
                        maximum=max(total, 1.0), value=elapsed)
            elif kind == "done":
                _, result, error = item
                self._benchmark_running = False
                if self._benchmark_bar is not None:
                    self._benchmark_bar.pack_forget()
                if self._benchmark_run_btn is not None:
                    self._benchmark_run_btn.configure(state="normal")
                if self._benchmark_cancel_btn is not None:
                    self._benchmark_cancel_btn.configure(
                        state="disabled")
                if result is not None:
                    self._benchmark_result = result
                    # Capture the previous run BEFORE saving this
                    # one, or the comparison would be against
                    # itself (every delta 0%).
                    self._benchmark_previous_result = \
                        self._benchmark_previous()
                    self._benchmark_store.save(result)
                    if self._benchmark_stage_var is not None:
                        self._benchmark_stage_var.set(
                            f"Finished in "
                            f"{result.duration_seconds:.0f}s — "
                            f"overall {result.overall_score:,}"
                            if result.overall_score is not None
                            else "Finished.")
                elif isinstance(error, str):
                    if self._benchmark_stage_var is not None:
                        self._benchmark_stage_var.set(
                            f"Benchmark failed: {error}")
                else:
                    if self._benchmark_stage_var is not None:
                        self._benchmark_stage_var.set(
                            "Benchmark cancelled — no result saved.")
                self._fill_benchmark_body()
                return
        if self._benchmark_running:
            self.root.after(200, self._poll_benchmark)

    def _close_benchmark_window(self) -> None:
        """Close the dialog; a run in progress is cancelled first."""
        if self._benchmark_running:
            self._cancel_benchmark()
        window = self._benchmark_window
        self._benchmark_window = None
        self._benchmark_body = None
        self._benchmark_stage_var = None
        self._benchmark_bar = None
        self._benchmark_run_btn = None
        self._benchmark_cancel_btn = None
        if window is not None:
            try:
                window.destroy()
            except tk.TclError:
                pass

    # -- FPS controls ------------------------------------------------------

    def _fps_status_text(self) -> str:
        """Short FPS status for the controls bar."""
        import platform as _platform
        if _platform.system() != "Windows":
            return "FPS: Windows + PresentMon only"
        if not presentmon_available():
            return "FPS: PresentMon not found — see README"
        if self.fps_tracker is not None and self.fps_tracker.running:
            return f"FPS: tracking {self.fps_tracker.target}"
        return "FPS: not tracking"

    def _on_fps_detect(self) -> None:
        """Pre-fill the target field with the foreground process."""
        detected = auto_detect_target()
        if detected:
            self.fps_target_var.set(detected)
            self._fps_status_var.set(f"FPS: detected {detected}")
        else:
            self._fps_status_var.set(
                "FPS: could not detect a foreground process — type one")

    def _on_fps_browse(self) -> None:
        """Pick a game .exe in a file dialog; set the target field.

        Only the file's base name is used, since PresentMon matches
        by process name — the folder the game lives in does not
        matter. The user then clicks "Start FPS tracking" as usual.
        """
        path = filedialog.askopenfilename(
            parent=self.root,
            title="Choose a game executable",
            filetypes=[("Windows executables", "*.exe"),
                       ("All files", "*.*")],
        )
        if not path:
            return
        name = exe_name_from_path(path)
        if name:
            self.fps_target_var.set(name)
            self._fps_status_var.set(
                f"FPS: selected {name} — click Start FPS tracking")

    def _show_steam_games(self) -> None:
        """Steam library picker: choose an installed game to track.

        Lists the games Steam has installed on this PC, by name.
        Selecting one fills the FPS target field with that game's
        exe (picked by the heuristic in steam.pick_game_exe); if
        the game is running right now, the user is offered to
        start tracking it immediately, through the same path as
        "Start FPS tracking" (so the session starts too). Steam
        not installed, or no games installed, is said plainly —
        Detect / Browse / typing a name keep working as before.
        This window only exists on Windows (it lives in the FPS
        row, which Linux skips entirely).
        """
        window = tk.Toplevel(self.root)
        window.title("Steam games")
        window.configure(bg=BG)
        window.geometry("560x460")
        window.transient(self.root)
        tk.Label(window, text="Steam games", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        status_var = tk.StringVar(value="")

        try:
            steam_found = find_steam_install() is not None
        except Exception:
            steam_found = False
        if not steam_found:
            tk.Label(
                window,
                text="Steam was not found on this PC, so there is no "
                     "library to list. Install Steam, or pick a game "
                     "with Detect / Browse... — or just type a process "
                     "name in the “Game / process” field.",
                font=CARD_FONT, bg=BG, fg=MUTED, wraplength=500,
                justify="left").pack(anchor="w", padx=16, pady=8)
            tk.Button(window, text="Close", command=window.destroy,
                      bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                      activebackground=PANEL_HOVER,
                      activeforeground=TEXT).pack(side="right", padx=16,
                                                  pady=(0, 12))
            return

        try:
            games = find_installed_games()
        except Exception:
            games = []
        if not games:
            tk.Label(
                window,
                text="Steam is installed, but no installed games were "
                     "found in its libraries. Install a game through "
                     "Steam first — or pick one with Detect / Browse... "
                     "instead.",
                font=CARD_FONT, bg=BG, fg=MUTED, wraplength=500,
                justify="left").pack(anchor="w", padx=16, pady=8)
            tk.Button(window, text="Close", command=window.destroy,
                      bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                      activebackground=PANEL_HOVER,
                      activeforeground=TEXT).pack(side="right", padx=16,
                                                  pady=(0, 12))
            return

        tk.Label(window, text="Search:", font=CARD_FONT, bg=BG,
                 fg=MUTED).pack(anchor="w", padx=16)
        search_var = tk.StringVar(value="")
        search = tk.Entry(window, textvariable=search_var,
                          bg=PANEL, fg=TEXT, relief="flat",
                          insertbackground=TEXT)
        search.pack(fill="x", padx=16, pady=(2, 8))
        listbox = tk.Listbox(window, bg=PANEL, fg=TEXT, relief="flat",
                             highlightthickness=0, font=CARD_FONT,
                             selectmode="browse")
        listbox.pack(fill="both", expand=True, padx=16, pady=(0, 4))
        shown: list[SteamGame] = []

        def _refresh_list() -> None:
            query = search_var.get().strip().lower()
            shown.clear()
            listbox.delete(0, "end")
            for game in games:
                if query and query not in game.name.lower():
                    continue
                shown.append(game)
                line = game.name
                if game.display_size:
                    line += f"  —  {game.display_size}"
                listbox.insert("end", line)
            if shown:
                listbox.selection_set(0)

        # A write trace (not a KeyRelease binding) so pasting and
        # programmatic changes filter too — and so the filter
        # works even when the entry never gets keyboard focus.
        search_var.trace_add("write", lambda *_a: _refresh_list())
        _refresh_list()

        def _selected_game() -> SteamGame | None:
            picked = listbox.curselection()
            if not picked or picked[0] >= len(shown):
                return None
            return shown[picked[0]]

        def _select_game(_event: object = None) -> None:
            game = _selected_game()
            if game is None:
                return
            try:
                exe = pick_game_exe(game.install_dir, game.name)
            except Exception:
                exe = None
            if not exe:
                status_var.set(
                    f"Could not find an executable for {game.name} — "
                    "type a process name or use Browse... instead.")
                return
            self.fps_target_var.set(exe)
            self._fps_status_var.set(
                f"FPS: selected {exe} — click Start FPS tracking")
            start_now = False
            if (self.fps_tracker is not None
                    and not self.fps_tracker.running
                    and is_process_running(exe)):
                try:
                    start_now = messagebox.askyesno(
                        "Game running",
                        f"{game.name} is running — start tracking it now?",
                        parent=window,
                    )
                except Exception:
                    start_now = False
            window.destroy()
            if start_now:
                self._toggle_fps_tracking()

        tk.Label(window, textvariable=status_var, font=SUBTITLE_FONT,
                 bg=BG, fg=AMBER, wraplength=520,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 4))
        listbox.bind("<Double-Button-1>", _select_game)
        buttons = tk.Frame(window, bg=BG)
        buttons.pack(fill="x", padx=16, pady=(0, 12))
        tk.Button(buttons, text="Track this game", command=_select_game,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=14, pady=6,
                  activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="left", padx=(0, 6))
        tk.Button(buttons, text="Close", command=window.destroy,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=6)

    def _maybe_prompt_running_game(self) -> None:
        """Once, shortly after launch: offer to track a running game.

        Windows only, and only when PresentMon is available, nothing
        is already being tracked, and the user has not already typed
        a target. "No" dismisses it for the rest of this app run —
        it is never asked again until the app is restarted. "Yes"
        goes through the exact same path as the "Start FPS tracking"
        button, so the session starts too and its summary appears
        when the game closes.
        """
        if self._game_prompt_asked:
            return
        self._game_prompt_asked = True
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        if not self._settings.get("game_prompt_enabled", True):
            return
        if not FPS_SUPPORTED or self.fps_tracker is None:
            return
        if self.fps_tracker.running or not presentmon_available():
            return
        if self.fps_target_var.get().strip():
            return
        game = detect_running_game()
        if not game:
            return
        # Nice touch: when the running exe is a Steam game, show
        # its proper name ("Elden Ring") instead of the raw exe
        # name. The lookup is best-effort and never blocks the
        # prompt — on any failure the exe name is used as before.
        display = game
        try:
            steam_name = game_name_for_exe(game)
            if steam_name:
                display = steam_name
        except Exception:
            pass
        try:
            track = messagebox.askyesno(
                "Game detected",
                f"{display} is running — track it for this session?",
                parent=self.root,
            )
        except Exception:
            return
        if not track:
            self._fps_status_var.set(
                "FPS: not tracking — type a name, use Detect or Browse")
            return
        self.fps_target_var.set(game)
        self._toggle_fps_tracking()

    def _toggle_fps_tracking(self) -> None:
        """Start or stop PresentMon capture for the target process."""
        if self.fps_tracker is not None and self.fps_tracker.running:
            self.fps_tracker.stop()
            self._fps_btn.configure(text="Start FPS tracking")
            self._fps_status_var.set("FPS: stopped")
            # Ending tracking ends the session (and shows its summary).
            self._end_session()
            # Auto-show (Settings > Mini Mode): a strip that was
            # opened for this tracking session goes away with it —
            # but never one the user opened themselves.
            if self._mini_auto_opened:
                self._mini_auto_opened = False
                self._close_mini_mode()
            return
        target = self.fps_target_var.get().strip() or None
        if self.fps_tracker is None:
            self._fps_status_var.set("FPS: not available on this system")
            return
        if self.fps_tracker.start(target):
            self._fps_btn.configure(text="Stop FPS tracking")
            self._fps_status_var.set(self.fps_tracker.status_message)
            # A session starts with tracking, so the summary covers
            # exactly the tracked game.
            self._start_session(self.fps_tracker.target)
            # Auto-show: open the strip for this game when the
            # setting is on (and Mini Mode itself is on). The
            # flag remembers it was auto-opened, so stopping
            # tracking closes it again.
            if (self._settings.get("mini_auto_show", False)
                    and self._settings.get("mini_enabled", True)
                    and self._mini_window is None):
                self._open_mini_mode()
                self._mini_auto_opened = self._mini_window is not None
        else:
            self._fps_status_var.set(self.fps_tracker.status_message)

    # -- gaming sessions ---------------------------------------------------
    # A session starts automatically with FPS tracking on Windows,
    # or by hand with "Start session" on any platform (that is how
    # Linux gets session summaries, since it has no FPS tracking).
    # Ending one saves it to sessions.json and shows the summary
    # popup with the upgrade advisor's recommendations.

    def _start_session(self, process_name: str | None = None) -> None:
        """Begin recording a session (no-op if one is already running).

        No-op when session recording is off in Settings — then
        there is nothing to record, and no summary can appear.
        """
        if not self._settings.get("record_sessions", True):
            return
        if self._session_recorder is not None:
            # Already recording (e.g. hand-started, then FPS
            # tracking began): keep the session, just note the game.
            if not self._session_recorder.process_name and process_name:
                self._session_recorder.process_name = process_name
            return
        self._session_recorder = SessionRecorder(process_name=process_name)
        if self._session_btn is not None:
            self._session_btn.configure(text="End session")

    def _end_session(self, show_popup: bool = True) -> SessionSummary | None:
        """Finish the running session, save it, show its summary."""
        recorder = self._session_recorder
        self._session_recorder = None
        if self._session_btn is not None:
            self._session_btn.configure(text="Start session")
        if recorder is None:
            return None
        fps_stats = None
        if self.fps_tracker is not None:
            try:
                fps_stats = self.fps_tracker.stats()
            except Exception:
                fps_stats = None
        summary = recorder.finish(fps_stats)
        self._session_store.save(summary)
        # Alerts that fired during this session, for
        # the summary popup and the share card.
        alert_count = sum(
            1 for fired_at, _s, _t, _th in self._alert_events
            if summary.started_at <= fired_at <= summary.ended_at)
        # Events up to this session's end can never be counted by
        # a later session (later sessions start after this one
        # ends), so forget them instead of letting the list grow
        # for the whole run. Events after the session ended stay:
        # a session started later could still count them.
        self._alert_events = [
            event for event in self._alert_events
            if event[0] > summary.ended_at]
        if show_popup and self._settings.get(
                "show_session_summary", True):
            self._show_session_summary(summary, alert_count=alert_count)
        return summary

    def _toggle_session(self) -> None:
        """Start session button: start one, or end the running one."""
        if self._session_recorder is not None:
            self._end_session()
        else:
            self._start_session()

    def _show_session_summary(self, summary: SessionSummary,
                              alert_count: int = 0) -> None:
        """Session summary popup: stats, then advisor recommendations."""
        window = tk.Toplevel(self.root)
        window.title("Session summary")
        window.configure(bg=BG)
        window.geometry("540x640")
        window.transient(self.root)
        tk.Label(window, text="Session summary", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 0))
        tk.Label(
            window,
            text=(f"{summary.title}  •  {summary.started_label}  •  "
                  f"{format_duration(summary.duration_seconds)}"),
            font=SUBTITLE_FONT, bg=BG, fg=MUTED).pack(
                anchor="w", padx=16, pady=(0, 8))

        # Share / Close are pinned to the bottom first, and the
        # stats and recommendations scroll above them: a session
        # with three or more recommendations is taller than the
        # window, and the buttons used to be squeezed away
        # entirely.
        buttons = tk.Frame(window, bg=BG)
        buttons.pack(side="bottom", fill="x", padx=16, pady=(0, 14))
        body = self._scrollable_area(window)

        # Stats grid. FPS rows are Windows-only: on Linux the FPS
        # fields are always empty, so the rows are omitted rather
        # than shown as N/A. On Windows with no frames captured
        # they show N/A, like the live cards.
        stats = tk.Frame(body, bg=BG)
        stats.pack(fill="x", padx=16, pady=4)
        stats.columnconfigure(1, weight=1)
        rows: list[tuple[str, str]] = []
        if FPS_SUPPORTED:
            rows += [
                ("Average FPS", fmt_fps(summary.avg_fps)),
                ("1% Low FPS", fmt_fps(summary.low_1pct_fps)),
                ("0.1% Low FPS", fmt_fps(summary.low_01pct_fps)),
                ("Avg frame time", fmt_frame_ms(summary.avg_frame_time_ms)),
                ("Median frame time",
                 fmt_frame_ms(summary.frame_time_median_ms)),
                ("Frame time p95 / p99",
                 f"{fmt_frame_ms(summary.frame_time_p95_ms)} / "
                 f"{fmt_frame_ms(summary.frame_time_p99_ms)}"),
            ]
            if summary.stutter_rate is not None:
                rows.append((
                    "Stutter",
                    f"{summary.stutter_count} frames "
                    f"({summary.stutter_rate * 100:.1f}%) over twice "
                    f"the median frame time"))
        rows += [
            ("Avg GPU temp", fmt_temp(summary.avg_gpu_temp_c)),
            ("Peak GPU temp", fmt_temp(summary.peak_gpu_temp_c)),
            ("Avg CPU temp", fmt_temp(summary.avg_cpu_temp_c)),
            ("Peak CPU temp", fmt_temp(summary.peak_cpu_temp_c)),
            ("Avg GPU usage", fmt_percent(summary.avg_gpu_util_percent)),
            ("Avg CPU usage", fmt_percent(summary.avg_cpu_util_percent)),
            ("Peak RAM usage", fmt_percent(summary.peak_ram_percent)),
        ]
        if alert_count:
            rows.append(("Alerts",
                         f"{alert_count} during this session"))
        for i, (label, value) in enumerate(rows):
            tk.Label(stats, text=label, font=("Segoe UI", 9, "bold"),
                     bg=BG, fg=MUTED, width=16, anchor="w").grid(
                         row=i, column=0, sticky="w", padx=4, pady=2)
            tk.Label(stats, text=value, font=CARD_FONT,
                     bg=BG, fg=TEXT, anchor="w").grid(
                         row=i, column=1, sticky="w", padx=4, pady=2)

        # Recommendations from the advisor. A session under a minute
        # is too short to judge; a longer one with no flags gets a
        # clean bill of health instead of an empty panel.
        rec_frame = tk.LabelFrame(body, text="What stood out",
                                  bg=PANEL, fg=MUTED, bd=1, relief="solid",
                                  highlightbackground=PANEL_BORDER,
                                  padx=10, pady=8)
        rec_frame.pack(fill="x", padx=16, pady=8)
        if not self._settings.get("advisor_enabled", True):
            tk.Label(rec_frame,
                     text="Recommendations are turned off in Settings.",
                     font=CARD_FONT, bg=PANEL, fg=MUTED,
                     wraplength=460, justify="left").pack(
                         anchor="w", padx=4, pady=4)
        elif too_short_for_advice(summary):
            tk.Label(rec_frame,
                     text="Session was under a minute — too short for "
                          "recommendations. Play a little longer and "
                          "they'll appear here.",
                     font=CARD_FONT, bg=PANEL, fg=MUTED,
                     wraplength=460, justify="left").pack(
                         anchor="w", padx=4, pady=4)
        else:
            recommendations = analyse_session(summary)
            if not recommendations:
                tk.Label(rec_frame,
                         text="Nothing stood out — no sustained problems "
                              "this session.",
                         font=CARD_FONT, bg=PANEL, fg=GREEN,
                         wraplength=460, justify="left").pack(
                             anchor="w", padx=4, pady=4)
            for rec in recommendations:
                tk.Label(rec_frame, text=rec.title,
                         font=("Segoe UI", 10, "bold"), bg=PANEL,
                         fg=AMBER, anchor="w", justify="left").pack(
                             anchor="w", padx=4, pady=(6, 0))
                tk.Label(rec_frame, text=rec.text,
                         font=CARD_FONT, bg=PANEL, fg=TEXT,
                         wraplength=460, justify="left",
                         anchor="w").pack(
                             anchor="w", padx=4, pady=(0, 2))

        # Buttons live in the frame pinned to the bottom above.
        tk.Button(buttons, text="Share",
                  command=lambda: self._share_summary(
                      window, summary, alert_count),
                  bg=PANEL, fg=TEXT, relief="flat",
                  padx=16, pady=6, activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left")
        tk.Button(buttons, text="Close", command=window.destroy,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="right")

    def _show_session_history(self) -> None:
        """Past sessions window: view, share, or compare sessions.

        Select one session to view or share it; select exactly two
        to compare them side by side.
        """
        sessions = self._session_store.load()
        window = tk.Toplevel(self.root)
        window.title("Past sessions")
        window.configure(bg=BG)
        window.geometry("560x420")
        window.transient(self.root)
        tk.Label(window, text="Past sessions", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 4))
        if not sessions:
            tk.Label(window,
                     text="No finished sessions yet — start one with "
                          "“Start session”, or track a game on Windows.",
                     font=CARD_FONT, bg=BG, fg=MUTED, wraplength=500,
                     justify="left").pack(anchor="w", padx=16, pady=8)
        else:
            newest_first = list(reversed(sessions))
            listbox = tk.Listbox(window, bg=PANEL, fg=TEXT, relief="flat",
                                 highlightthickness=0, font=CARD_FONT,
                                 selectmode="extended")
            listbox.pack(fill="both", expand=True, padx=16, pady=8)
            for summary in newest_first:
                line = (f"{summary.started_label}  •  {summary.title}  •  "
                        f"{format_duration(summary.duration_seconds)}")
                if summary.has_fps and summary.avg_fps is not None:
                    line += f"  •  {summary.avg_fps:.0f} FPS avg"
                listbox.insert("end", line)

            def _selected() -> list:
                return [newest_first[i]
                        for i in listbox.curselection()]

            def _view_selected(_event: object = None) -> None:
                chosen = _selected()
                if len(chosen) == 1:
                    self._show_session_summary(chosen[0])

            def _share_selected() -> None:
                chosen = _selected()
                if len(chosen) == 1:
                    self._share_summary(window, chosen[0])

            def _compare_selected() -> None:
                chosen = _selected()
                if len(chosen) == 2:
                    older, newer = sorted(
                        chosen, key=lambda s: s.started_at)
                    self._show_session_compare(older, newer)

            listbox.bind("<Double-Button-1>", _view_selected)
            buttons = tk.Frame(window, bg=BG)
            buttons.pack(fill="x", padx=16, pady=(0, 12))
            view_btn = tk.Button(buttons, text="View session",
                                 command=_view_selected,
                                 bg=ACCENT, fg=BG, relief="flat",
                                 padx=14, pady=6,
                                 activebackground=ACCENT_LIGHT,
                                 activeforeground=BG)
            view_btn.pack(side="left", padx=(0, 6))
            share_btn = tk.Button(buttons, text="Share",
                                  command=_share_selected,
                                  bg=PANEL, fg=TEXT, relief="flat",
                                  padx=14, pady=6,
                                  activebackground=PANEL_HOVER,
                                  activeforeground=TEXT)
            share_btn.pack(side="left", padx=6)
            compare_btn = tk.Button(buttons, text="Compare",
                                    command=_compare_selected,
                                    bg=PANEL, fg=TEXT, relief="flat",
                                    padx=14, pady=6,
                                    activebackground=PANEL_HOVER,
                                    activeforeground=TEXT)
            compare_btn.pack(side="left", padx=6)

            def _on_select(_event: object = None) -> None:
                count = len(_selected())
                state_one = "normal" if count == 1 else "disabled"
                view_btn.configure(state=state_one)
                share_btn.configure(state=state_one)
                compare_btn.configure(
                    state="normal" if count == 2 else "disabled")

            listbox.bind("<<ListboxSelect>>", _on_select)
            _on_select()
        tk.Button(window, text="Close", command=window.destroy,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="right", padx=16,
                                              pady=(0, 12))

    def _show_session_compare(self, older: SessionSummary,
                              newer: SessionSummary) -> None:
        """Two sessions side by side, differences highlighted."""
        rows = compare_sessions(older, newer)
        window = tk.Toplevel(self.root)
        window.title("Compare sessions")
        window.configure(bg=BG)
        window.geometry("680x560")
        window.transient(self.root)
        tk.Label(window, text="Compare sessions", font=TITLE_FONT,
                 bg=BG, fg=TEXT).pack(anchor="w", padx=16, pady=(14, 2))
        # Close is pinned to the bottom first, and the table
        # scrolls above it: the table is taller than the window,
        # and the Close button used to be squeezed away entirely.
        tk.Button(window, text="Close", command=window.destroy,
                  bg=ACCENT, fg=BG, relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_LIGHT,
                  activeforeground=BG).pack(side="bottom",
                                                  pady=(8, 14))
        body = self._scrollable_area(window)
        tk.Label(body,
                 text=(f"A (older): {older.title}  •  "
                       f"{older.started_label}  •  "
                       f"{format_duration(older.duration_seconds)}\n"
                       f"B (newer): {newer.title}  •  "
                       f"{newer.started_label}  •  "
                       f"{format_duration(newer.duration_seconds)}"),
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED,
                 justify="left").pack(anchor="w", padx=16, pady=(0, 8))

        table = tk.Frame(body, bg=BG)
        table.pack(fill="x", padx=16)
        table.columnconfigure(0, weight=2)
        table.columnconfigure(1, weight=2)
        table.columnconfigure(2, weight=2)
        table.columnconfigure(3, weight=2)
        headers = ["Metric", "A (older)", "B (newer)", "Difference"]
        for col, text in enumerate(headers):
            tk.Label(table, text=text, font=("Segoe UI", 9, "bold"),
                     bg=BG, fg=MUTED, anchor="w").grid(
                         row=0, column=col, sticky="w", padx=6, pady=2)
        verdict_colours = {
            "better": GREEN, "worse": RED, "same": MUTED,
            "neutral": TEXT, "missing": AMBER,
        }
        for i, row in enumerate(rows, start=1):
            tk.Label(table, text=row.label, font=CARD_FONT,
                     bg=BG, fg=TEXT, anchor="w").grid(
                         row=i, column=0, sticky="w", padx=6, pady=2)
            tk.Label(table, text=row.a_text, font=CARD_FONT,
                     bg=BG, fg=TEXT, anchor="w").grid(
                         row=i, column=1, sticky="w", padx=6, pady=2)
            tk.Label(table, text=row.b_text, font=CARD_FONT,
                     bg=BG, fg=TEXT, anchor="w").grid(
                         row=i, column=2, sticky="w", padx=6, pady=2)
            tk.Label(table, text=row.delta_text,
                     font=("Segoe UI", 10, "bold"), bg=BG,
                     fg=verdict_colours.get(row.verdict, TEXT),
                     anchor="w").grid(
                         row=i, column=3, sticky="w", padx=6, pady=2)
        tk.Label(body,
                 text="Green is better for the newer session, red is "
                      "worse — for temperatures and frame times, lower "
                      "is better.",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED, wraplength=640,
                 justify="left").pack(anchor="w", padx=16, pady=(8, 0))
        # The Close button is pinned to the bottom above, before
        # the scrollable table — see the top of this method.

    # -- controls ----------------------------------------------------------

    def _on_interval_change(self, _value: str) -> None:
        self._status_var.set(
            f"{'❚❚ Paused' if self.paused else '● LIVE'} — "
            f"updating every {self.interval_s.get()} s"
            + (f"  •  logging to {self._log_path}" if self._log_fh else "")
        )
        if hasattr(self, "_status_label"):
            self._status_label.configure(
                fg=AMBER if self.paused else GREEN)

    def _toggle_pause(self) -> None:
        self.paused = not self.paused
        self._pause_btn.configure(text="Resume" if self.paused else "Pause")
        self._on_interval_change("")

    def _clear_history(self) -> None:
        self.times.clear()
        for values in self.history.values():
            values.clear()
        for fills in self.fills.values():
            for fill in fills:
                fill.remove()
            fills.clear()
        # Sensor min / max / average restart from here too.
        self.collector.sensor_stats.reset()
        self._redraw_charts()

    def _toggle_logging(self) -> None:
        if self.logging_enabled.get():
            logs_dir = os.path.join(project_root(), "logs")
            try:
                self._log_fh, self._log_path = open_log_file(logs_dir)
            except OSError as exc:
                self.logging_enabled.set(False)
                self._status_var.set(f"Could not start logging: {exc}")
                return
        else:
            if self._log_fh:
                self._log_fh.close()
            self._log_fh, self._log_path = None, None
        self._on_interval_change("")

    # -- live update -------------------------------------------------------

    def _tick(self) -> None:
        if not self.paused:
            try:
                sample = self.collector.sample()
            except Exception as exc:  # keep the UI alive on a sensor error
                self._status_var.set(f"Sensor error: {exc}")
                sample = None
            if sample is not None:
                # The overlay and the sensor details window read
                # this same sample — nothing is sampled twice.
                self._latest_sample = sample
                self._update_cards(sample)
                self._append_history(sample)
                self._redraw_charts()
                # Keep the overlay's boxes in step with the tick.
                if self._overlay_window is not None:
                    try:
                        self._overlay_window.update()
                    except Exception:
                        pass
                # And the Mini Mode strip's cells, the same way.
                if self._mini_window is not None:
                    try:
                        self._mini_window.update()
                    except Exception:
                        pass
                # A running session records every tick.
                if self._session_recorder is not None:
                    self._session_recorder.add_sample(sample)
                # Alert rules: sustained conditions only, never a
                # one-second spike (see alerts.py for the timing
                # and latching). Readings are the latest sample;
                # a sensor that is missing (None) can never alert.
                if self._settings.get("alerts_enabled", True):
                    # Backstop for the fired-alert history (see
                    # MAX_ALERT_EVENTS): _end_session prunes
                    # everything up to the session it just closed,
                    # but a flapping rule with no session ever
                    # running could still grow the list for the
                    # whole run. Oldest first — the newest events
                    # are the ones a session could still count.
                    if len(self._alert_events) > MAX_ALERT_EVENTS:
                        del self._alert_events[
                            :len(self._alert_events) - MAX_ALERT_EVENTS]
                    readings = {
                        "gpu_temp": sample.gpu_temp_c,
                        "cpu_temp": sample.cpu_temp_c,
                        "gpu_hotspot": sample.gpu_hotspot_c,
                        "gpu_util": sample.gpu_util_percent,
                        "cpu_util": sample.cpu_percent,
                        "ram": sample.ram_percent,
                        "fps": sample.fps_current,
                        "frame_time": sample.frame_time_ms,
                    }
                    for event in self._alerts.update(
                            readings, sample.timestamp):
                        self._alert_events.append(
                            (event.fired_at, event.sensor,
                             event.temp_c, event.threshold_c))
                        self._show_alert_banner(event)
                        if event.tray_action:
                            self._tray.notify(
                                "Raven Monitor — alert",
                                event.message)
                # A banner for a rule that is not latched hides
                # itself once its condition clears (a latched
                # rule's banner stays until "Resume normal").
                if (self._alert_banner is not None
                        and not self._alerts.banner_active()):
                    self._alert_banner.pack_forget()
                if self._log_fh:
                    write_log_row(self._log_fh, sample)
            # Keep the FPS button/status honest if PresentMon stopped
            # on its own (e.g. the game exited). On Linux there is
            # no FPS button, so this is skipped entirely.
            if (self._fps_btn is not None and self.fps_tracker is not None
                    and not self.fps_tracker.running):
                if self._fps_btn.cget("text") != "Start FPS tracking":
                    self._fps_btn.configure(text="Start FPS tracking")
                    self._fps_status_var.set(
                        self.fps_tracker.status_message)
                    # The game exiting ends the session — and shows
                    # its summary — just like stopping tracking.
                    self._end_session()
        self._after_id = self.root.after(
            self.interval_s.get() * 1000, self._tick)

    def _na_reason(self, key: str, s) -> str | None:
        """Why a card reads N/A, in plain English — or None.

        Only real, checkable causes: FPS cards look at the
        PresentMon tracker (missing, or not started yet, or
        still collecting frames for the low percentiles), CPU
        temperature on Windows comes only from
        LibreHardwareMonitor, the GPU hotspot is not exposed by
        NVIDIA, and per-core CPU temps do not exist on some
        setups. Anything else is "Not reported on this setup" —
        never a guess at a specific cause the app cannot see.
        """
        if key in ("fps_now", "fps_avg", "fps_low", "fps_low01",
                   "fps_frame"):
            tracker = self.fps_tracker
            if tracker is None or not tracker.available:
                return "PresentMon not found"
            if not tracker.running:
                # A failed start says why on the card itself, not
                # just the small status label: the tracker keeps
                # a one-line failure reason (the real PresentMon
                # error, or "Needs administrator rights") for
                # exactly this. A tracker that never failed still
                # says "Start FPS tracking".
                if (tracker.status == "error"
                        and tracker.failure_reason):
                    return tracker.failure_reason
                return "Start FPS tracking"
            # Tracking, but the number does not exist yet: the
            # live stats need frames to arrive, and the low
            # percentiles need enough of them (100 for 1% Low,
            # 1,000 for 0.1% Low).
            if key == "fps_now" and s.fps_current is None:
                return "Waiting for frames"
            if key == "fps_avg" and s.fps_avg is None:
                return "Waiting for frames"
            if key == "fps_frame" and s.frame_time_ms is None:
                return "Waiting for frames"
            try:
                frames = tracker.stats().frames_total
            except Exception:
                return None
            if key == "fps_low" and frames < 100:
                return "Needs more frames"
            if key == "fps_low01" and frames < 1000:
                return "Needs more frames"
            return None
        if key == "cpu_temp":
            if FPS_SUPPORTED:
                return _lhm_na_reason()
            return "No CPU temperature sensor found"
        if key == "cpu_core_temp":
            if FPS_SUPPORTED:
                return _lhm_na_reason()
            return "Not exposed on this setup"
        if key == "gpu_hotspot":
            vendor = s.gpu_vendor or (
                self.collector.info.gpu_vendor
                if getattr(self, "collector", None) is not None
                else None)
            if vendor == "NVIDIA":
                return "Not exposed by NVIDIA"
            return "Not reported on this setup"
        return "Not reported on this setup"

    def _update_cards(self, s) -> None:
        # Only set a label when its text actually changed: setting
        # a StringVar re-renders its label even for identical
        # text, and most values (disk / network at idle, RAM,
        # temperatures between ticks) repeat for several ticks.
        # The uptime label changes every second, so it is set
        # unconditionally below.
        setv = self._card_vars.__getitem__
        last = self._card_last

        def _set(key: str, text: str) -> None:
            if last.get(key) != text:
                last[key] = text
                setv(key).set(text)

        _set("cpu", fmt_percent(s.cpu_percent))
        _set("cpu_temp", fmt_temp(s.cpu_temp_c))
        _set("cpu_clock", fmt_mhz(s.cpu_freq_mhz))
        # Per-core CPU: average and busiest core — the two numbers
        # that say whether the load is spread out or one core is
        # pinned. N/A when the platform cannot report per-core
        # usage (it always can via psutil, but never assume it).
        if s.cpu_per_core:
            avg_core = sum(s.cpu_per_core) / len(s.cpu_per_core)
            _set("cpu_cores",
                 f"avg {avg_core:.0f}% · max {max(s.cpu_per_core):.0f}%")
        else:
            _set("cpu_cores", "N/A")
        # Hottest core — the number that matters for throttling.
        # No per-core sensor (AMD on Linux, for example) → N/A.
        if s.cpu_core_temps:
            _set("cpu_core_temp", f"{max(s.cpu_core_temps):.0f} °C (max)")
        else:
            _set("cpu_core_temp", "N/A")
        ram = (f"{s.ram_used_gb:.2f} / {s.ram_total_gb:.1f} GB "
               f"({s.ram_percent:.0f} %)" if s.ram_percent is not None else "N/A")
        _set("ram", ram)
        _set("gpu", fmt_percent(s.gpu_util_percent))
        _set("gpu_temp", fmt_temp(s.gpu_temp_c))
        # GPU hotspot / junction temperature: AMD and (via
        # LibreHardwareMonitor) Windows report it; NVIDIA's
        # nvidia-smi does not expose it, so it stays N/A there.
        _set("gpu_hotspot", fmt_temp(s.gpu_hotspot_c))
        if s.gpu_mem_used_mb is not None and s.gpu_mem_total_mb is not None:
            _set("gpu_vram",
                 f"{s.gpu_mem_used_mb / 1024:.2f} / "
                 f"{s.gpu_mem_total_mb / 1024:.1f} GB")
        else:
            _set("gpu_vram", "N/A")
        _set("gpu_clock", fmt_mhz(s.gpu_clock_mhz))
        _set("gpu_power", fmt_watts(s.gpu_power_w))
        _set("gpu_fan",
             f"{s.gpu_fan_percent:.0f} %" if s.gpu_fan_percent is not None else "N/A")
        _set("disk", f"{fmt_rate(s.disk_read_bps)} / {fmt_rate(s.disk_write_bps)}")
        _set("net", f"{fmt_rate(s.net_down_bps)} / {fmt_rate(s.net_up_bps)}")
        # FPS cards exist on Windows only; on Linux these keys are
        # absent from _card_vars, so the guard keeps this a no-op.
        if "fps_now" in self._card_vars:
            _set("fps_now", fmt_fps(s.fps_current))
            _set("fps_avg", fmt_fps(s.fps_avg))
            _set("fps_low", fmt_fps(s.fps_1pct_low))
            _set("fps_low01", fmt_fps(s.fps_01pct_low))
            _set("fps_frame", fmt_frame_ms(s.frame_time_ms))
        # Row bars: each bar's fill width follows the reading on
        # its 0–100% scale (see _BAR_KEYS). Only the relwidth
        # changes, and only when the fraction actually moved.
        def _frac(value, maximum):
            if value is None:
                return 0.0
            return max(0.0, min(1.0, value / maximum))

        _vram_frac = 0.0
        if (s.gpu_mem_used_mb is not None
                and s.gpu_mem_total_mb):
            _vram_frac = max(0.0, min(
                1.0, s.gpu_mem_used_mb / s.gpu_mem_total_mb))
        _fracs = {
            "cpu": _frac(s.cpu_percent, 100),
            "cpu_temp": _frac(s.cpu_temp_c, 100),
            "cpu_clock": _frac(s.cpu_freq_mhz, 6000),
            "cpu_cores": _frac(
                max(s.cpu_per_core) if s.cpu_per_core else None, 100),
            "cpu_core_temp": _frac(
                max(s.cpu_core_temps) if s.cpu_core_temps else None, 100),
            "gpu": _frac(s.gpu_util_percent, 100),
            "gpu_temp": _frac(s.gpu_temp_c, 100),
            "gpu_hotspot": _frac(s.gpu_hotspot_c, 100),
            "gpu_vram": _vram_frac,
            "gpu_clock": _frac(s.gpu_clock_mhz, 3000),
            "gpu_power": _frac(s.gpu_power_w, 500),
            "gpu_fan": _frac(s.gpu_fan_percent, 100),
            "fps_now": _frac(s.fps_current, 240),
            "fps_avg": _frac(s.fps_avg, 240),
            "fps_low": _frac(s.fps_1pct_low, 240),
            "fps_low01": _frac(s.fps_01pct_low, 240),
            "fps_frame": _frac(s.frame_time_ms, 50),
        }
        for _key, _frac_value in _fracs.items():
            if self._card_bar_frac.get(_key) != _frac_value:
                self._card_bar_frac[_key] = _frac_value
                _fill = self._card_bars.get(_key)
                if _fill is not None:
                    try:
                        _fill.place_configure(relwidth=_frac_value)
                    except tk.TclError:
                        pass
        # Per-core detail lines: the individual core values behind
        # the avg/max summaries, shown only while there is
        # anything to show.
        _core_usage = "  ·  ".join(
            f"Core {i}: {v:.0f}%" for i, v in enumerate(s.cpu_per_core)
        ) if s.cpu_per_core else ""
        _core_temps = "  ·  ".join(
            f"Core {i}: {v:.0f} °C"
            for i, v in enumerate(s.cpu_core_temps)
        ) if s.cpu_core_temps else ""
        for _key, _text in (("cpu_cores", _core_usage),
                            ("cpu_core_temp", _core_temps)):
            if self._core_detail_last.get(_key) != _text:
                self._core_detail_last[_key] = _text
                _label = self._core_detail_labels.get(_key)
                if _label is not None:
                    if _text:
                        _label.configure(text=_text)
                        _label.pack(anchor="w", padx=12, pady=(0, 8))
                    else:
                        _label.pack_forget()
        # RAM donut: the ring follows the used percentage, the
        # number in the middle is the same percentage.
        if self._ram_donut_canvas is not None:
            if s.ram_percent != self._ram_donut_last:
                self._ram_donut_last = s.ram_percent
                self._draw_ram_donut(s.ram_percent)
            if self._ram_donut_var is not None:
                _donut_text = (f"{s.ram_percent:.0f} %"
                               if s.ram_percent is not None else "—")
                if self._ram_donut_var.get() != _donut_text:
                    self._ram_donut_var.set(_donut_text)
        # N/A explanations: a card that reads N/A gets its reason
        # in small muted text under the value; a card with a real
        # value shows nothing extra. Packing only changes when
        # the reason changes, so the layout does not thrash every
        # tick — and a card only grows by the one line when it
        # actually has something to explain.
        for key, var in self._card_vars.items():
            reason = self._na_reason(key, s) \
                if var.get() == "N/A" else None
            if self._card_note_last.get(key) != reason:
                self._card_note_last[key] = reason
                note = self._card_notes.get(key)
                if note is not None:
                    if reason:
                        note.configure(text=reason)
                        note.pack(anchor="w", padx=12, pady=(0, 8))
                    else:
                        note.pack_forget()
        self._uptime_var.set(f"Uptime: {fmt_uptime(s.uptime_seconds)}")

    def _append_history(self, s) -> None:
        now = s.timestamp
        self.times.append(now)
        values = {
            "cpu_percent": s.cpu_percent,
            "cpu_temp_c": s.cpu_temp_c,
            "gpu_util_percent": s.gpu_util_percent,
            "gpu_temp_c": s.gpu_temp_c,
            "gpu_hotspot_c": s.gpu_hotspot_c,
            "ram_percent": s.ram_percent,
        }
        # FPS history only exists on Windows (the fps_current /
        # frame_time_ms charts are not in CHARTS / self.history
        # on Linux).
        if "fps_current" in self.history:
            values["fps_current"] = s.fps_current
            values["frame_time_ms"] = s.frame_time_ms
        for key, value in values.items():
            self.history[key].append(value)
        # Drop anything older than the chart window the user picked
        # (60 s by default). The deques are also hard-bounded at
        # MAX_HISTORY_SAMPLES, so this trim failing could never
        # grow memory without limit.
        window = min(self._history_seconds, MAX_HISTORY_SECONDS)
        while self.times and now - self.times[0] > window:
            self.times.popleft()
            for q in self.history.values():
                if q:
                    q.popleft()

    @staticmethod
    def _downsample(points: list, limit: int,
                    keep_max: bool = False) -> list:
        """Thin a point list to at most ``limit`` points, evenly.

        Longer chart windows would otherwise hand matplotlib
        1,800 points per line; drawing 300 evenly-spaced ones
        shows the same shape. Normally each bucket keeps its
        last point (the value at the end of that slice of time).
        The frame-time chart instead keeps the bucket's maximum:
        a stutter spike is the interesting part of that chart,
        and the last-point rule could hide a spike that fell
        mid-bucket.
        """
        if len(points) <= limit:
            return points
        step = len(points) / limit
        out = []
        for i in range(limit):
            bucket = points[int(i * step):int((i + 1) * step)]
            if bucket:
                out.append(max(bucket, key=lambda p: p[1])
                           if keep_max else bucket[-1])
        return out

    def _charts_visible(self) -> bool:
        """True when the chart canvas is actually on screen.

        The charts sit below the fold at the default window size
        — the Overview cards fill the first screen — so most ticks
        would repaint a picture nobody can see. A window that is
        minimised, or withdrawn to the tray, counts as not visible
        too. Deliberately cheap: a few winfo calls, no drawing.
        """
        try:
            if not self.root.winfo_viewable():
                return False
        except tk.TclError:
            return False
        widget = getattr(self, "_canvas_widget", None)
        scroll = getattr(self, "_scroll_canvas", None)
        if widget is None or scroll is None:
            return False
        try:
            top = widget.winfo_rooty()
            bottom = top + widget.winfo_height()
            vp_top = scroll.winfo_rooty()
            vp_bottom = vp_top + scroll.winfo_height()
        except tk.TclError:
            return False
        return bottom > vp_top and top < vp_bottom

    def _redraw_stale_charts(self) -> None:
        """Repaint the charts the moment they scroll back into view.

        Called after any scroll (wheel, scrollbar, sidebar nav):
        if a tick skipped the repaint while the charts were hidden,
        paint them now instead of leaving a stale picture until the
        next tick. A no-op when nothing was skipped. The idle
        update first is load-bearing: a scroll moves the inner
        frame, but winfo_rooty() still reports the old position
        until geometry is recomputed — without it the charts would
        still look hidden right after scrolling to them. The stale
        flag is re-checked afterwards, because that idle pass may
        itself have run the queued resize repaint already.
        """
        if not getattr(self, "_chart_stale", False):
            return
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return
        if not getattr(self, "_charts_built", False):
            # Charts not built yet (lazy — see _ensure_charts):
            # build them once the user has scrolled to the bottom
            # of the page, where they live, and jump to them.
            if self._scrolled_to_bottom():
                if self._ensure_charts() and self._canvas_widget is not None:
                    self._scroll_to_widget(self._canvas_widget)
            return
        if getattr(self, "_chart_stale", False) and self._charts_visible():
            try:
                self._redraw_charts()
            except Exception:
                pass

    def _redraw_charts(self) -> None:
        """Repaint the charts for the latest history.

        Fast path — blitting: a full figure draw re-renders every
        axis, grid line and tick label (~130-160 ms here), most of
        which never changes between ticks. Instead the background
        (axes, grid, labels) is rendered once and cached; each tick
        only repaints the lines and gradient fills on top of it
        (~15 ms). The picture is the same — the background pixels
        are literally the same render — up to sub-pixel
        antialiasing on the line/fill edges.

        The background is only valid while the axis limits and the
        figure size are unchanged, so limits are "sticky": they are
        re-applied only when they move by more than a small
        tolerance (half a second on the time axis, 5% on a value
        axis). Anything else — a rebuild, a resize, a real limit
        change, or a failed blit — takes the full-draw path, which
        is exactly what the app did before: render everything,
        then capture a fresh background.
        """
        # Nothing to draw when all charts are hidden, or before any
        # samples have arrived (e.g. right after a rebuild).
        if not self.times or not self._visible_chart_keys:
            return
        # The charts are below the fold at the default size (and
        # invisible while the window is minimised or in the tray):
        # skip the ~9 ms repaint and mark them stale, so the next
        # scroll back repaints immediately (see
        # _redraw_stale_charts). History keeps appending either
        # way — the next visible repaint draws all of it. This
        # check comes before the canvas check on purpose: charts
        # not built yet (lazy — see _ensure_charts) also count as
        # stale, so the first scroll to them builds them instead
        # of leaving the flag clear and the charts unbuilt. A
        # window tall enough to fit the whole page builds them
        # here instead — they would be on screen if they existed,
        # so there is no scroll to wait for.
        if not self._charts_visible():
            self._chart_stale = True
            if (not getattr(self, "_charts_built", False)
                    and self._scrolled_to_bottom()):
                self._ensure_charts()
            return
        if getattr(self, "canvas", None) is None:
            return
        self._chart_stale = False
        # x is seconds since the oldest point in the window.
        x = [t - self.times[0] for t in self.times]
        x_max = max(self._history_seconds,
                    x[-1] if x else self._history_seconds)

        # Update every visible chart's line and fills, and work out
        # the limits each one wants. The fills are reused across
        # ticks (only their vertices change) and marked animated,
        # so a full draw never paints them into the background.
        full_draw = self._chart_bg is None
        if self._chart_bg_size is not None:
            width, height = self.fig.bbox.width, self.fig.bbox.height
            if (width, height) != self._chart_bg_size:
                full_draw = True
        for key in self._visible_chart_keys:
            _title, _unit, colour, ymax = _CHART_BY_KEY[key]
            if key not in self.lines:
                continue
            line = self.lines[key]
            ax = line.axes
            # Skip missing values so gaps stay gaps instead of fake zeroes.
            points = [(xi, yi) for xi, yi in zip(x, self.history[key])
                      if yi is not None]
            # Downsample long windows for display: at most
            # MAX_CHART_POINTS points per line, so a 30-minute
            # window draws no slower than a 1-minute one.
            points = self._downsample(
                points, MAX_CHART_POINTS,
                keep_max=(key == "frame_time_ms"))
            # The fills are created once in _rebuild_charts and only
            # their vertices are rewritten here
            # (PolyCollection.set_verts): rebuilding them with
            # fill_between every tick cost ~5 ms per tick for the
            # pixel-identical picture, and churned a dozen
            # PolyCollections a second. A chart with no points hides
            # its fills instead of drawing a degenerate polygon.
            fills = self.fills.get(key)
            if not fills or len(fills) != 2:
                fills = [
                    ax.fill_between([], [], color=colour, alpha=0.16,
                                    linewidth=0),
                    ax.fill_between([], [], color=colour, alpha=0.08,
                                    linewidth=0),
                ]
                for fill in fills:
                    fill.set_animated(True)
                self.fills[key] = fills
            if points:
                xs, ys = zip(*points)
                line.set_data(xs, ys)
                # Gradient-style fill: layered alpha fills under the
                # line, fading from the metric colour at the line down
                # to almost transparent at the axis — the closest
                # matplotlib gets to a CSS vertical gradient fill
                # without an image/clip-path hack. The vertex lists
                # are the same polygons fill_between builds (up the
                # line, back along the lower edge); set_verts just
                # reuses the existing collections.
                fills[0].set_verts([[(x, y) for x, y in zip(xs, ys)]
                                    + [(x, 0.0) for x in reversed(xs)]])
                fills[0].set_visible(True)
                lower = [y * 0.55 for y in ys]
                fills[1].set_verts([[(x, y) for x, y in zip(xs, ys)]
                                    + [(x, v) for x, v in zip(
                                        reversed(xs), reversed(lower))]])
                fills[1].set_visible(True)
            else:
                line.set_data([], [])
                for fill in fills:
                    fill.set_visible(False)
            # Desired limits, exactly as before: the FPS and
            # frame-time ceilings are display scales, not targets
            # — rescale them if the PC runs faster (or slower)
            # than them. With no points the y-limits are left
            # exactly as they are (as before: no set_ylim call
            # happens for an empty chart); the x-limits still
            # follow the shared window.
            applied = self._chart_limits.get(key)
            if applied is None:
                full_draw = True
                self._chart_limits[key] = (
                    0, x_max, 0,
                    max(ymax, max(ys) * 1.1)
                    if points and key in ("fps_current", "frame_time_ms")
                    else ymax)
            else:
                _ax0, applied_xmax, _ay0, applied_ymax = applied
                x_changed = (
                    x_max > applied_xmax + _XLIM_EXTEND_TOLERANCE_S
                    or x_max < applied_xmax - _XLIM_SHRINK_TOLERANCE_S)
                y_changed = False
                y_max = applied_ymax
                if points:
                    y_max = (max(ymax, max(ys) * 1.1)
                             if key in ("fps_current", "frame_time_ms")
                             else ymax)
                    y_changed = (abs(y_max - applied_ymax)
                                 > max(_YLIM_MIN_TOLERANCE,
                                       _YLIM_REL_TOLERANCE
                                       * applied_ymax))
                if x_changed or y_changed:
                    full_draw = True
                    self._chart_limits[key] = (0, x_max, 0, y_max)
        if full_draw:
            for key in self._visible_chart_keys:
                if key not in self.lines:
                    continue
                _x0, xmax, _y0, ymax = self._chart_limits[key]
                ax = self.lines[key].axes
                ax.set_xlim(_x0, xmax)
                ax.set_ylim(_y0, ymax)
            self.canvas.draw()
            self._chart_bg = self.canvas.copy_from_bbox(self.fig.bbox)
            self._chart_bg_size = (self.fig.bbox.width,
                                   self.fig.bbox.height)
        # Paint the data on top of the background (freshly rendered
        # above, or restored from the cache) and push it to the
        # screen. Fills first, then the line — the same z-order a
        # full draw uses.
        try:
            self.canvas.restore_region(self._chart_bg)
            for key in self._visible_chart_keys:
                if key not in self.lines:
                    continue
                ax = self.lines[key].axes
                for fill in self.fills[key]:
                    ax.draw_artist(fill)
                ax.draw_artist(self.lines[key])
            self.canvas.blit(self.fig.bbox)
        except Exception:
            # Blitting failed (exotic — e.g. the canvas went away
            # mid-tick): fall back to the old full draw, which
            # re-renders everything and is always correct.
            self._chart_bg = None
            self.canvas.draw()

    def _restore_from_tray(self) -> None:
        """Tray menu "Show": bring the window back."""
        try:
            self.root.deiconify()
            self.root.lift()
        except Exception:
            pass

    def _quit_from_tray(self) -> None:
        """Tray menu "Quit": exit properly, not just hide again."""
        self._really_quitting = True
        self.on_close()

    def on_close(self) -> None:
        # Minimise to tray (when enabled and the tray is actually
        # available): closing the window hides it and leaves the
        # tray icon running, so monitoring continues. If the tray
        # cannot be created, fall back to a normal minimise to the
        # taskbar instead of quitting out from under the user.
        if (not self._really_quitting
                and not self._tray_failed
                and self._settings.get("tray_enabled", False)
                and tray_available()):
            if self._tray.start():
                self.root.withdraw()
                self._tray.notify_once(
                    "Raven Monitor",
                    "Still running in the tray — right-click the "
                    "icon to show Raven Monitor or quit.")
                return
            self._tray_failed = True
            self.root.iconify()
            self._status_var.set(
                "Tray unavailable — minimised to the taskbar instead; "
                "closing again will quit")
            return
        # Cancel the pending tick so it cannot fire after the
        # window (and its widgets) have been destroyed.
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        self._tray.stop()
        # The global hotkeys must be unregistered before the app
        # exits, and the overlay window and Mini Mode strip closed
        # (they are separate top-level windows — destroying the
        # root would take them anyway, but closing them first
        # also saves their layout / position).
        self._stop_hotkey()
        self._stop_mini_hotkey()
        self._close_overlay()
        self._close_mini_mode()
        if self.fps_tracker is not None:
            try:
                self.fps_tracker.stop()
            except Exception:
                pass
        # A session still running when the app closes is finished
        # and saved to history, without a popup on the way out.
        if self._session_recorder is not None:
            try:
                self._end_session(show_popup=False)
            except Exception:
                pass
        if self._log_fh:
            self._log_fh.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    app = RavenMonitorApp(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
