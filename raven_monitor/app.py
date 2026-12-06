"""Raven Monitor — tkinter + matplotlib user interface.

Dark-themed live dashboard with a refreshed modern look: softer
layered panels, a blue-to-sky gradient accent, and gradient-style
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
import uuid
from collections import deque

import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .advisor import analyse as analyse_session, too_short_for_advice
from .alerts import (
    ALERT_SENSORS,
    MAX_CONDITIONS_PER_RULE,
    AlertEngine,
    AlertRule,
    Condition,
    default_alert_rules,
)
from .collector import Collector, open_log_file, write_log_row
from .compare import compare_sessions
from .hotkey import DEFAULT_HOTKEY, HotkeyManager
from .overlay import OverlayLayout, OverlayWindow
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
from .tray import TrayController, tray_available
from .paths import project_root

# ---------------------------------------------------------------------------
# Theme — refreshed modern look (same layout, softer layered palette)
#
# tkinter has no CSS: there are no true gradients, rounded corners or
# drop shadows for frames. The modern feel here is therefore done with
# what tkinter / matplotlib can actually do: a slightly lighter,
# layered panel colour, a softer border, a blue-to-sky accent pair
# (ACCENT -> ACCENT_SKY) used as a two-tone title and a 1-D gradient
# bar drawn on a Canvas, per-metric top accents on the cards, and
# layered alpha fills under the chart lines.
# ---------------------------------------------------------------------------

BG = "#151a21"
PANEL = "#1e242e"
PANEL_HOVER = "#252c38"
PANEL_BORDER = "#323c4a"
TEXT = "#eef1f6"
MUTED = "#a3adb9"
ACCENT = "#4da3ff"
ACCENT_SKY = "#38bdf8"
GREEN = "#3ddc84"
AMBER = "#ffb020"
RED = "#ff5c5c"
PURPLE = "#b57edc"

CARD_FONT = ("Segoe UI", 10)
# 15 pt, not 16: the longest values ("17.00 MB/s / 221.2 KB/s",
# "7.52 / 7.7 GB (97 %)") were being clipped at the right edge of
# their cards at 16 pt on the default window width.
VALUE_FONT = ("Segoe UI", 15, "bold")
TITLE_FONT = ("Segoe UI", 17, "bold")
SUBTITLE_FONT = ("Segoe UI", 9)

# Top-accent colour for each stat card, matching its chart colour
# where it has one, so cards and charts read as one system.
CARD_COLOURS = {
    "cpu": ACCENT,
    "cpu_temp": RED,
    "cpu_clock": ACCENT_SKY,
    "cpu_cores": ACCENT,
    "cpu_core_temp": RED,
    "ram": PURPLE,
    "gpu": GREEN,
    "gpu_temp": AMBER,
    "gpu_hotspot": "#ff8c42",
    "gpu_vram": GREEN,
    "gpu_clock": ACCENT_SKY,
    "gpu_power": AMBER,
    "gpu_fan": GREEN,
    "disk": ACCENT,
    "net": PURPLE,
    "fps_now": GREEN,
    "fps_avg": ACCENT_SKY,
    "fps_low": AMBER,
    "fps_low01": "#e879f9",
    "fps_frame": PURPLE,
}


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
# the same PresentMon frame times as the FPS chart.
CHARTS = [
    ("cpu_percent", "CPU usage", "%", ACCENT, 100),
    ("cpu_temp_c", "CPU temperature", "°C", RED, 100),
    ("gpu_util_percent", "GPU usage", "%", GREEN, 100),
    ("gpu_temp_c", "GPU temperature", "°C", AMBER, 100),
    ("gpu_hotspot_c", "GPU hotspot", "°C", "#ff8c42", 100),
    ("ram_percent", "RAM usage", "%", PURPLE, 100),
    ("fps_current", "FPS", "FPS", GREEN, 240),
    ("frame_time_ms", "Frame time", "ms", "#e879f9", 50),
]

# On Linux there is no FPS tracking (no PresentMon), so the FPS
# chart and the frame-time chart are dropped from the chart list
# entirely — history, the chart grid and _redraw_charts all
# follow this list, so nothing else needs a special case for it.
if not FPS_SUPPORTED:
    CHARTS = [chart for chart in CHARTS
              if chart[0] not in ("fps_current", "frame_time_ms")]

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

# Chart lookup by key, built once: _redraw_charts used to rebuild
# this dict from CHARTS on every 1 s tick.
_CHART_BY_KEY = {c[0]: c[1:] for c in CHARTS}

# The header gradient bar's 120 blended colours, computed once at
# import: _draw_gradient_bar used to re-blend all 120 on every
# window resize.
_GRADIENT_STEPS = 120
_GRADIENT_COLOURS = tuple(
    _blend_hex(ACCENT, ACCENT_SKY, i / (_GRADIENT_STEPS - 1))
    for i in range(_GRADIENT_STEPS)
)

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


def fmt_uptime(seconds: float) -> str:
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days}d {hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

class RavenMonitorApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Raven Monitor")
        self.root.geometry("1180x980")
        self.root.configure(bg=BG)
        # Small windows are usable too: the middle content scrolls
        # and the controls / FPS rows are pinned to the bottom, so
        # nothing essential is ever clipped off-screen.
        self.root.minsize(900, 700)

        # On Linux there is no FPS tracker at all (PresentMon is
        # Windows-only), so the collector's FPS fields stay None and
        # no FPS UI is built. On Windows behaviour is unchanged.
        self.collector = Collector(
            fps_tracker=FpsTracker() if FPS_SUPPORTED else None)
        self.fps_tracker = self.collector.fps_tracker
        self._fps_btn: tk.Button | None = None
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
        self._session_btn: tk.Button | None = None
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
        # True while a _redraw_charts is already queued on idle
        # (see _on_chart_canvas_configure): resize drags fire
        # many Configure events, and each must not queue another.
        self._chart_redraw_pending = False
        self._card_vars: dict[str, tk.StringVar] = {}
        self._overview_vars: dict[str, tk.StringVar] = {}
        self._status_var = tk.StringVar(value="● LIVE — updating every 1 s")

        # Visibility toggles ("Customise view") and feature
        # settings (Settings window). Both live in config.json;
        # everything is visible / default on first run or if the
        # file is missing/corrupt (see settings.py).
        self._config_path = default_config_path()
        _config = load_config(self._config_path)
        self._visibility: dict[str, bool] = _config["visible"]
        self._settings: dict = _config["settings"]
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
        self._latest_sample = None
        # Top processes (see processes.py): the cached listing and
        # the window showing it (None while closed).
        self._processes = TopProcesses()
        self._processes_window: tk.Toplevel | None = None
        self._sensor_window: tk.Toplevel | None = None
        self._alerts_window: tk.Toplevel | None = None
        self._view_vars: dict[str, tk.BooleanVar] = {}
        self._card_frames: dict[str, tk.Frame] = {}
        self._card_rows: list[tuple[tk.Frame, list[str]]] = []
        self._overview_frame: tk.Frame | None = None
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

    def _save_config(self) -> bool:
        """Save visibility + feature settings + overlay layout."""
        layout = getattr(self, "_overlay_layout", None)
        return save_config(
            self._visibility, self._settings, self._config_path,
            overlay=layout.to_dict() if layout is not None else None)

    def _build_alert_banner(self) -> None:
        """Red alert banner under the header (hidden by default).

        Two buttons: "Resume normal" clears latched rules (the
        alert stays active until the user presses it — a rule
        that has fired does not clear itself the moment the
        temperature dips for a second), and "Dismiss" only hides
        the banner for rules that are not latched. The Resume
        button is only shown while a latched rule is waiting.
        """
        banner = tk.Frame(self.root, bg="#3d1d1d",
                          highlightbackground=RED,
                          highlightthickness=1, bd=0)
        self._alert_banner = banner
        tk.Label(banner, text="⚠", font=("Segoe UI", 12, "bold"),
                 bg="#3d1d1d", fg=RED).pack(side="left", padx=(12, 4))
        tk.Label(banner, textvariable=self._alert_banner_var,
                 font=("Segoe UI", 10, "bold"), bg="#3d1d1d",
                 fg=TEXT, wraplength=900, justify="left").pack(
                     side="left", fill="x", expand=True, pady=6)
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

    def _resume_alerts(self) -> None:
        """User pressed "Resume normal": clear latched rules."""
        self._alerts.resume_all()
        if self._alert_banner is not None:
            self._alert_banner.pack_forget()

    # -- layout ------------------------------------------------------------

    def _build_ui(self) -> None:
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

        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=16, pady=(14, 2))
        # Two-tone title: blue -> sky, echoing the preview's gradient
        # title. tkinter text cannot itself be gradient-filled.
        tk.Label(header, text="Raven", font=TITLE_FONT,
                 bg=BG, fg=ACCENT).pack(side="left")
        tk.Label(header, text=" Monitor", font=TITLE_FONT,
                 bg=BG, fg=ACCENT_SKY).pack(side="left")
        tk.Label(header, text="Real-time PC hardware monitor",
                 font=SUBTITLE_FONT, bg=BG, fg=MUTED).pack(
                     side="left", padx=(12, 0), pady=(7, 0))
        # Pill-style uptime badge.
        uptime_badge = tk.Frame(header, bg=PANEL,
                                highlightbackground=PANEL_BORDER,
                                highlightthickness=1, bd=0)
        uptime_badge.pack(side="right", pady=(4, 0))
        self._uptime_var = tk.StringVar(value="Uptime: —")
        tk.Label(uptime_badge, textvariable=self._uptime_var,
                 font=SUBTITLE_FONT, bg=PANEL, fg=MUTED).pack(
                     padx=10, pady=3)

        # Thin blue-to-sky gradient bar under the header, drawn on a
        # Canvas (the closest tkinter gets to a CSS gradient).
        self._gradient_bar = tk.Canvas(self.root, height=3, bg=BG,
                                       highlightthickness=0, bd=0)
        self._gradient_bar.pack(fill="x", padx=16, pady=(6, 2))
        self._gradient_bar.bind("<Configure>",
                                lambda _e: self._draw_gradient_bar())
        self._draw_gradient_bar()

        # Temperature-alert banner: hidden until an alert fires,
        # then it sits under the header where it cannot be missed.
        self._build_alert_banner()

        # Bottom bars are pinned: pack them (side="bottom") before
        # the scrolling middle, so Refresh / Pause / FPS tracking
        # are always reachable even in a small window.
        self._bottom_frame = tk.Frame(self.root, bg=BG)
        self._bottom_frame.pack(side="bottom", fill="x")
        self._build_scroll_area()

        self._build_view_panel()
        self._build_overview()
        self._build_cards()
        self._build_charts()
        self._build_controls()
        self._apply_visibility(save=False)
        self._update_scroll_region()

    def _build_scroll_area(self) -> None:
        """Scrollable middle area (view panel, overview, cards, charts).

        A tk.Canvas holding one interior frame, with a vertical
        scrollbar. The interior's <Configure> keeps the scrollregion
        in step as sections are shown/hidden or charts are rebuilt,
        and the canvas <Configure> keeps the interior as wide as
        the window so nothing wraps sideways.
        """
        self._scroll_canvas = tk.Canvas(
            self.root, bg=BG, highlightthickness=0, bd=0)
        scrollbar = ttk.Scrollbar(
            self.root, orient="vertical",
            command=self._scroll_canvas.yview)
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
        """Paint a horizontal ACCENT -> ACCENT_SKY gradient on the bar."""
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
                            fill=colour, width=3)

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
        """Show/hide overview, cards and charts to match _visibility.

        Cards: hidden cards are packed away and their row is hidden
        when it has nothing left, so the remaining cards reflow with
        no blank gaps. Charts: if the visible set changed, the
        figure is rebuilt with a grid sized to the visible charts;
        if none are visible the chart area shows a short note.
        """
        # Overview.
        if self._overview_frame is not None:
            if is_visible(self._visibility, "overview"):
                self._overview_frame.pack(fill="x", padx=16, pady=8)
            else:
                self._overview_frame.pack_forget()
        # Cards, row by row, in display order.
        for row_frame, keys in self._card_rows:
            visible_in_row = False
            for key in keys:
                frame = self._card_frames.get(key)
                if frame is None:
                    continue
                if is_visible(self._visibility, key):
                    frame.pack(side="left", fill="both", expand=True,
                               padx=5, pady=5)
                    visible_in_row = True
                else:
                    frame.pack_forget()
            if visible_in_row:
                row_frame.pack(fill="x", padx=12)
            else:
                row_frame.pack_forget()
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

    def _show_settings(self) -> None:
        window = tk.Toplevel(self.root)
        window.title("Settings")
        window.configure(bg=BG)
        window.geometry("640x780")
        window.transient(self.root)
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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="bottom",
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

        def _on_bool(key: str, var: tk.BooleanVar) -> None:
            self._settings[key] = bool(var.get())
            self._save_config()
            _sync()
            self._apply_settings_to_ui()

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
            self._apply_settings_to_ui()

        groups: dict[str, list[dict]] = {}
        for entry in settings_for_platform():
            groups.setdefault(
                "Alerts" if entry["key"].startswith("alert")
                else "Charts" if entry["key"] == "chart_window"
                else "System tray" if entry["key"] == "tray_enabled"
                else "Sessions" if entry["key"] in (
                    "record_sessions", "show_session_summary",
                    "advisor_enabled")
                else "Overlay" if entry["key"].startswith("overlay")
                else "Game detection", []).append(entry)
        order = ["Alerts", "Charts", "System tray", "Sessions",
                 "Game detection", "Overlay"]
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
                        command=lambda _v, k=key, v=var: _on_choice(
                            k, v, entry["choices"]))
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
                        lambda _e, k=key, v=var, b=box: _on_int(
                            k, v, b, entry["default"], entry["min"],
                            entry["max"]))
                    box.bind(
                        "<Return>",
                        lambda _e, k=key, v=var, b=box: _on_int(
                            k, v, b, entry["default"], entry["min"],
                            entry["max"]))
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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="left")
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
                 font=("Segoe UI", 10, "bold"), bg=BG, fg=ACCENT_SKY,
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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="left")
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
        self._update_hotkey()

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
                              padx=8, pady=6)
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
        # edge (long OS / disk strings used to be cut off).
        frame.columnconfigure(1, weight=1)
        for i, (label, value) in enumerate(rows):
            tk.Label(frame, text=label, font=("Segoe UI", 9, "bold"),
                     bg=PANEL, fg=MUTED, width=12, anchor="w").grid(
                         row=i, column=0, sticky="w", padx=10, pady=1)
            var = tk.StringVar(value=value)
            self._overview_vars[label] = var
            tk.Label(frame, textvariable=var, font=CARD_FONT,
                     bg=PANEL, fg=TEXT, anchor="w", justify="left",
                     wraplength=900).grid(
                         row=i, column=1, sticky="w", padx=4, pady=1)

    def _card(self, parent: tk.Frame, title: str, key: str) -> None:
        accent = CARD_COLOURS.get(key, ACCENT)
        frame = tk.Frame(parent, bg=PANEL, highlightbackground=PANEL_BORDER,
                         highlightthickness=1, bd=0)
        self._card_frames[key] = frame
        frame.pack(side="left", fill="both", expand=True, padx=5, pady=5)
        # Subtle gradient-style top accent in the card's metric colour.
        tk.Frame(frame, bg=accent, height=3).pack(fill="x")
        title_label = tk.Label(frame, text=title, font=("Segoe UI", 9),
                               bg=PANEL, fg=MUTED)
        title_label.pack(anchor="w", padx=12, pady=(10, 0))
        var = tk.StringVar(value="—")
        self._card_vars[key] = var
        value_label = tk.Label(frame, textvariable=var, font=VALUE_FONT,
                               bg=PANEL, fg=TEXT)
        value_label.pack(anchor="w", padx=12, pady=(2, 10))
        # Gentle hover lift (tkinter has no CSS hover/shadow, so this
        # just lightens the panel slightly while the pointer is over it).
        hover_widgets = (frame, title_label, value_label)

        def _on_enter(_event: object) -> None:
            frame.configure(bg=PANEL_HOVER)
            title_label.configure(bg=PANEL_HOVER)
            value_label.configure(bg=PANEL_HOVER)

        def _on_leave(_event: object) -> None:
            frame.configure(bg=PANEL)
            title_label.configure(bg=PANEL)
            value_label.configure(bg=PANEL)

        for widget in hover_widgets:
            widget.bind("<Enter>", _on_enter)
            widget.bind("<Leave>", _on_leave)

    def _build_cards(self) -> None:
        # Row 1: CPU. Row 2: CPU cores + RAM + GPU. Row 3: GPU
        # hotspot + VRAM + clock + power. Row 4: GPU fan + disk /
        # network. Row 5: FPS — Windows only. On Linux the FPS
        # row is not built at all, so there are 15 cards, not 20.
        rows = [
            [("CPU usage", "cpu"), ("CPU temp", "cpu_temp"),
             ("CPU clock", "cpu_clock"), ("CPU cores", "cpu_cores")],
            [("CPU core temp", "cpu_core_temp"), ("RAM used", "ram"),
             ("GPU usage", "gpu"), ("GPU temp", "gpu_temp")],
            [("GPU hotspot", "gpu_hotspot"), ("GPU VRAM", "gpu_vram"),
             ("GPU clock", "gpu_clock"), ("GPU power", "gpu_power")],
            [("GPU fan", "gpu_fan"),
             ("Disk read / write", "disk"), ("Network down / up", "net")],
        ]
        if FPS_SUPPORTED:
            rows.append(
                [("FPS now", "fps_now"), ("Average FPS", "fps_avg"),
                 ("1% Low FPS", "fps_low"),
                 ("0.1% Low FPS", "fps_low01"),
                 ("Frame time", "fps_frame")])
        for row_keys in rows:
            row = tk.Frame(self._scroll_inner, bg=BG)
            row.pack(fill="x", padx=12)
            keys = [key for _title, key in row_keys]
            self._card_rows.append((row, keys))
            for title, key in row_keys:
                self._card(row, title, key)

    def _build_charts(self) -> None:
        plt.rcParams.update({
            "figure.facecolor": PANEL,
            "axes.facecolor": PANEL,
            "axes.edgecolor": PANEL_BORDER,
            "axes.labelcolor": MUTED,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "text.color": TEXT,
        })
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
        self._rebuild_charts()

    def _rebuild_charts(self) -> None:
        """Rebuild the chart figure for the currently visible charts.

        The grid is sized to the visible set (1 chart → 1×1, 2–3 →
        one row, 4–6 → two rows of three, 7–8 → two rows of four),
        so hiding a chart never leaves an empty cell behind.
        Existing history is kept and redrawn.
        """
        # Tear down the old figure/canvas first.
        old_canvas = self.canvas
        if self._canvas_widget is not None:
            try:
                self._canvas_widget.pack_forget()
                self._canvas_widget.destroy()
            except tk.TclError:
                pass
            self._canvas_widget = None
        if self.fig is not None:
            try:
                plt.close(self.fig)
            except Exception:
                pass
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

        # Figure height is capped: the old 6.2" figure (620 px) plus
        # header / overview / cards already exceeded a 980 px window,
        # and the canvas was packed with expand=True, so it absorbed
        # the extra space and pushed the controls and FPS row
        # off-screen. Each row is now ~2.3" tall — still readable —
        # and the canvas is packed fill="x" only, never expanding.
        by_key = {c[0]: c[1:] for c in CHARTS}
        n = len(visible)
        if n == 1:
            nrows, ncols, figsize = 1, 1, (12, 2.6)
        elif n <= 3:
            nrows, ncols, figsize = 1, n, (12, 2.8)
        elif n == 4:
            nrows, ncols, figsize = 2, 2, (12, 5.0)
        elif n <= 6:
            nrows, ncols, figsize = 2, 3, (12, 5.4)
        else:
            # 7–8 charts (Windows with the FPS and frame-time
            # charts): two rows of four. A 2×3 grid would only
            # have six cells and silently drop the last charts.
            nrows, ncols, figsize = 2, 4, (12, 5.4)
        self.fig, axes = plt.subplots(nrows, ncols, figsize=figsize)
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
            ax.set_title(title, fontsize=11, color=TEXT, pad=8)
            ax.set_ylim(0, ymax)
            ax.set_xlim(0, self._history_seconds)
            ax.set_xlabel("seconds ago", fontsize=8)
            ax.set_ylabel(unit, fontsize=8)
            ax.grid(True, color=PANEL_BORDER, linewidth=0.5, alpha=0.5)
            for spine in ax.spines.values():
                spine.set_color(PANEL_BORDER)
                spine.set_linewidth(0.8)
            ax.tick_params(labelsize=8)
            (line,) = ax.plot([], [], color=colour, linewidth=2.0)
            # Animated artists are skipped by a full figure draw:
            # _redraw_charts paints them itself with draw_artist
            # (see the blitting note there). That is what lets a
            # tick re-render only the lines and fills instead of
            # the whole figure.
            line.set_animated(True)
            self.lines[key] = line
            self.fills[key] = []
            self._chart_limits[key] = (0, self._history_seconds, 0, ymax)

        self.canvas = FigureCanvasTkAgg(self.fig, master=self._scroll_inner)
        self._canvas_widget = self.canvas.get_tk_widget()
        # A window resize makes matplotlib resize the figure and
        # redraw it on idle (background only, since the data
        # artists are animated). Invalidate the cached background
        # and repaint with data right away, so the chart is never
        # left showing empty axes.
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

        Destroying the canvas widget and plt.close(fig) are not
        enough on their own: matplotlib's FigureCanvasTk binds a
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
        """Canvas resized: the cached background is stale.

        The figure is re-rendered on the next _redraw_charts.
        A repaint is queued on idle — in the same idle batch as
        matplotlib's own resize draw — so the chart is repainted
        with its data before the screen refreshes and no
        empty-axes frame is ever shown. At most one repaint is
        queued, however many Configure events a resize drag
        fires. (A 100 ms debounce was tried instead: it saved
        one full draw during the startup layout flurry, but left
        the charts visibly empty for that 100 ms after every
        resize, so it was reverted.)
        """
        self._chart_bg = None
        self._chart_bg_size = None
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

    def _build_controls(self) -> None:
        # Pinned to the bottom of the window (see _build_ui): these
        # bars are always visible, never scrolled away or clipped.
        bar = tk.Frame(self._bottom_frame, bg=BG)
        bar.pack(fill="x", padx=16, pady=(6, 0))

        tk.Label(bar, text="Refresh:", bg=BG, fg=MUTED).pack(side="left")
        menu = tk.OptionMenu(bar, self.interval_s, 1, 2, 5,
                             command=self._on_interval_change)
        menu.configure(bg=PANEL, fg=TEXT, activebackground=PANEL_BORDER,
                       highlightthickness=0)
        menu.pack(side="left", padx=(4, 12))
        tk.Label(bar, text="s", bg=BG, fg=MUTED).pack(side="left")

        self._pause_btn = tk.Button(bar, text="Pause", command=self._toggle_pause,
                                    bg=ACCENT, fg="#ffffff", relief="flat",
                                    padx=14, pady=6,
                                    activebackground=ACCENT_SKY,
                                    activeforeground="#ffffff")
        self._pause_btn.pack(side="left", padx=8)
        tk.Button(bar, text="Clear history", command=self._clear_history,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left")
        # Gaming sessions: hand-start one on any platform (this is
        # how Linux gets session summaries, since it has no FPS
        # tracking), and open the history of finished sessions.
        self._session_btn = tk.Button(
            bar, text="Start session", command=self._toggle_session,
            bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
            activebackground=PANEL_HOVER, activeforeground=TEXT)
        self._session_btn.pack(side="left", padx=8)
        tk.Button(bar, text="Sessions",
                  command=self._show_session_history,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left")
        tk.Button(bar, text="Settings",
                  command=self._show_settings,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=6,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=8)
        tk.Checkbutton(bar, text="Log to CSV", variable=self.logging_enabled,
                       command=self._toggle_logging, bg=BG, fg=TEXT,
                       selectcolor=PANEL, activebackground=BG).pack(
                           side="left", padx=12)
        # Pill-style status badge, matching the uptime badge above.
        status_badge = tk.Frame(bar, bg=PANEL,
                                highlightbackground=PANEL_BORDER,
                                highlightthickness=1, bd=0)
        status_badge.pack(side="right")
        self._status_label = tk.Label(status_badge,
                                      textvariable=self._status_var, bg=PANEL,
                                      fg=GREEN, font=SUBTITLE_FONT)
        self._status_label.pack(padx=10, pady=3)

        # -- Tools row -----------------------------------------------------
        # Overlay, top processes and sensor details: all three open
        # on demand and live on both platforms (the overlay shows
        # hardware boxes only on Linux, like the rest of the app).
        tools_bar = tk.Frame(self._bottom_frame, bg=BG)
        tools_bar.pack(fill="x", padx=16, pady=(0, 2))
        tk.Button(tools_bar, text="Overlay",
                  command=self._toggle_overlay,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=(0, 8))
        tk.Button(tools_bar, text="Processes",
                  command=self._show_processes,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=(0, 8))
        tk.Button(tools_bar, text="Sensor details",
                  command=self._show_sensor_details,
                  bg=PANEL, fg=TEXT, relief="flat", padx=14, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left")
        tk.Label(tools_bar,
                 text="Overlay shortcut: "
                      f"{self._settings.get('overlay_hotkey', DEFAULT_HOTKEY)}"
                      if FPS_SUPPORTED else
                      "Overlay shortcut: Windows only — use the Overlay button",
                 bg=BG, fg=MUTED, font=SUBTITLE_FONT).pack(
                     side="left", padx=12)

        # -- FPS tracking row ------------------------------------------------
        # Windows only: PresentMon captures frames for the target
        # process. Any process name can be typed — no game is assumed.
        # On Linux this whole row is skipped — _fps_btn stays None.
        if not FPS_SUPPORTED:
            return
        fps_bar = tk.Frame(self._bottom_frame, bg=BG)
        fps_bar.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(fps_bar, text="Game / process:", bg=BG,
                 fg=MUTED).pack(side="left")
        self._fps_entry = tk.Entry(fps_bar,
                                   textvariable=self.fps_target_var,
                                   bg=PANEL, fg=TEXT, width=24,
                                   relief="flat", insertbackground=TEXT)
        self._fps_entry.pack(side="left", padx=(4, 6))
        tk.Button(fps_bar, text="Detect", command=self._on_fps_detect,
                  bg=PANEL, fg=TEXT, relief="flat", padx=10, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=2)
        tk.Button(fps_bar, text="Browse...", command=self._on_fps_browse,
                  bg=PANEL, fg=TEXT, relief="flat", padx=10, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=2)
        tk.Button(fps_bar, text="Games", command=self._show_steam_games,
                  bg=PANEL, fg=TEXT, relief="flat", padx=10, pady=4,
                  activebackground=PANEL_HOVER,
                  activeforeground=TEXT).pack(side="left", padx=2)
        self._fps_btn = tk.Button(fps_bar, text="Start FPS tracking",
                                  command=self._toggle_fps_tracking,
                                  bg=ACCENT, fg="#ffffff", relief="flat",
                                  padx=12, pady=4,
                                  activebackground=ACCENT_SKY,
                                  activeforeground="#ffffff")
        self._fps_btn.pack(side="left", padx=6)
        tk.Label(fps_bar, textvariable=self._fps_status_var, bg=BG,
                 fg=MUTED, font=SUBTITLE_FONT).pack(side="left", padx=8)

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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=14, pady=6,
                  activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="left", padx=(0, 6))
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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="right")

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
                                 bg=ACCENT, fg="#ffffff", relief="flat",
                                 padx=14, pady=6,
                                 activebackground=ACCENT_SKY,
                                 activeforeground="#ffffff")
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
                  bg=ACCENT, fg="#ffffff", relief="flat",
                  padx=16, pady=6, activebackground=ACCENT_SKY,
                  activeforeground="#ffffff").pack(side="bottom",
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
                # A running session records every tick.
                if self._session_recorder is not None:
                    self._session_recorder.add_sample(sample)
                # Alert rules: sustained conditions only, never a
                # one-second spike (see alerts.py for the timing
                # and latching). Readings are the latest sample;
                # a sensor that is missing (None) can never alert.
                if self._settings.get("alerts_enabled", True):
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
                 f"avg {avg_core:.0f} % · max {max(s.cpu_per_core):.0f} %")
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
        if getattr(self, "canvas", None) is None:
            return
        # x is seconds since the oldest point in the window.
        x = [t - self.times[0] for t in self.times]
        x_max = max(self._history_seconds,
                    x[-1] if x else self._history_seconds)

        # Update every visible chart's line and fills, and work out
        # the limits each one wants. The fills are rebuilt each tick
        # (they follow the line) and marked animated, so a full
        # draw never paints them into the background.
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
            # Remove the previous gradient-style fill before drawing a
            # fresh one, so fills never stack up over time.
            for fill in self.fills[key]:
                fill.remove()
            self.fills[key] = []
            if points:
                xs, ys = zip(*points)
                line.set_data(xs, ys)
                # Gradient-style fill: layered alpha fills under the
                # line, fading from the metric colour at the line down
                # to almost transparent at the axis — the closest
                # matplotlib gets to a CSS vertical gradient fill
                # without an image/clip-path hack.
                self.fills[key] = [
                    ax.fill_between(xs, ys, 0, color=colour,
                                    alpha=0.20, linewidth=0),
                    ax.fill_between(xs, ys, [y * 0.55 for y in ys],
                                    color=colour, alpha=0.12, linewidth=0),
                ]
                for fill in self.fills[key]:
                    fill.set_animated(True)
            else:
                line.set_data([], [])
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
        # The global hotkey must be unregistered before the app
        # exits, and the overlay window closed (it is a separate
        # top-level window — destroying the root would take it
        # anyway, but closing it first also saves its layout).
        self._stop_hotkey()
        self._close_overlay()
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
