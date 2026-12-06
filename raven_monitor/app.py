"""Raven Monitor — tkinter + matplotlib user interface.

Dark-themed live dashboard with a refreshed modern look: softer
layered panels, a blue-to-sky gradient accent, and gradient-style
fills under the charts. All sensor reading is done by
``collector.Collector``; FPS tracking is done by ``fps.FpsTracker``
(PresentMon on Windows). This module only displays values, draws
the scrolling charts, and handles the controls (refresh rate,
pause/resume, clear history, CSV logging, FPS target, and the
"Customise view" visibility toggles in ``settings``).

FPS tracking is Windows-only. On Linux the FPS cards, the FPS
chart, the FPS tracking row and the FPS toggles are removed
entirely (gated on ``fps.FPS_SUPPORTED``), instead of being shown
as N/A. No MangoHud or other Linux FPS replacement is included.
"""

from __future__ import annotations

import os
import time
from collections import deque

import matplotlib

matplotlib.use("TkAgg")
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import tkinter as tk
from tkinter import ttk

from .collector import Collector, open_log_file, write_log_row
from .fps import FPS_SUPPORTED, FpsTracker, auto_detect_target, presentmon_available
from .settings import (
    CARD_ITEMS,
    CHART_ITEMS,
    default_config_path,
    is_visible,
    load_visibility,
    save_visibility,
    visible_charts,
)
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
    "ram": PURPLE,
    "gpu": GREEN,
    "gpu_temp": AMBER,
    "gpu_vram": GREEN,
    "gpu_clock": ACCENT_SKY,
    "gpu_power": AMBER,
    "gpu_fan": GREEN,
    "disk": ACCENT,
    "net": PURPLE,
    "fps_now": GREEN,
    "fps_avg": ACCENT_SKY,
    "fps_low": AMBER,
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
# can exceed it and the axis rescales in _redraw_charts.
CHARTS = [
    ("cpu_percent", "CPU usage", "%", ACCENT, 100),
    ("cpu_temp_c", "CPU temperature", "°C", RED, 100),
    ("gpu_util_percent", "GPU usage", "%", GREEN, 100),
    ("gpu_temp_c", "GPU temperature", "°C", AMBER, 100),
    ("ram_percent", "RAM usage", "%", PURPLE, 100),
    ("fps_current", "FPS", "FPS", GREEN, 240),
]

# On Linux there is no FPS tracking (no PresentMon), so the FPS
# chart is dropped from the chart list entirely — history, the
# chart grid and _redraw_charts all follow this list, so nothing
# else needs a special case for it.
if not FPS_SUPPORTED:
    CHARTS = [chart for chart in CHARTS if chart[0] != "fps_current"]

HISTORY_SECONDS = 60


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

        # Scrolling history: timestamps + one deque per charted metric.
        self.times: deque[float] = deque()
        self.history: dict[str, deque] = {
            key: deque() for key, *_ in CHARTS
        }

        self._card_vars: dict[str, tk.StringVar] = {}
        self._overview_vars: dict[str, tk.StringVar] = {}
        self._status_var = tk.StringVar(value="● LIVE — updating every 1 s")

        # Visibility toggles ("Customise view"). Loaded from
        # config.json if it exists; everything visible on first run
        # or if the file is missing/corrupt (see settings.py).
        self._config_path = default_config_path()
        self._visibility: dict[str, bool] = load_visibility(
            self._config_path)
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
        self._tick()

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

    def _draw_gradient_bar(self) -> None:
        """Paint a horizontal ACCENT -> ACCENT_SKY gradient on the bar."""
        bar = self._gradient_bar
        width = bar.winfo_width()
        if width <= 1:
            width = 1180
        bar.delete("all")
        steps = 120
        step_w = max(width / steps, 1)
        for i in range(steps):
            colour = _blend_hex(ACCENT, ACCENT_SKY, i / max(steps - 1, 1))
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
            save_visibility(self._visibility, self._config_path)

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
        # Row 1: CPU + RAM. Row 2: GPU. Row 3: disk / network.
        # Row 4: FPS — Windows only. On Linux the FPS row is not
        # built at all, so there are 12 cards, not 16.
        rows = [
            [("CPU usage", "cpu"), ("CPU temp", "cpu_temp"),
             ("CPU clock", "cpu_clock"), ("RAM used", "ram")],
            [("GPU usage", "gpu"), ("GPU temp", "gpu_temp"),
             ("GPU VRAM", "gpu_vram"), ("GPU clock", "gpu_clock")],
            [("GPU power", "gpu_power"), ("GPU fan", "gpu_fan"),
             ("Disk read / write", "disk"), ("Network down / up", "net")],
        ]
        if FPS_SUPPORTED:
            rows.append(
                [("FPS now", "fps_now"), ("Average FPS", "fps_avg"),
                 ("1% Low FPS", "fps_low"), ("Frame time", "fps_frame")])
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
        one row, 4–6 → two rows), so hiding a chart never leaves an
        empty cell behind. Existing history is kept and redrawn.
        """
        # Tear down the old figure/canvas first.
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
        self.lines = {}
        self.fills = {}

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
        else:
            nrows, ncols, figsize = 2, 3, (12, 5.4)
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
            ax.set_xlim(0, HISTORY_SECONDS)
            ax.set_xlabel("seconds ago", fontsize=8)
            ax.set_ylabel(unit, fontsize=8)
            ax.grid(True, color=PANEL_BORDER, linewidth=0.5, alpha=0.5)
            for spine in ax.spines.values():
                spine.set_color(PANEL_BORDER)
                spine.set_linewidth(0.8)
            ax.tick_params(labelsize=8)
            (line,) = ax.plot([], [], color=colour, linewidth=2.0)
            self.lines[key] = line
            self.fills[key] = []

        self.canvas = FigureCanvasTkAgg(self.fig, master=self._scroll_inner)
        self._canvas_widget = self.canvas.get_tk_widget()
        # fill="x" only: never expand — expanding is what squeezed
        # the controls and FPS row off the bottom of the window.
        self._canvas_widget.pack(fill="x", padx=16, pady=6)
        self._update_scroll_region()
        # Redraw any history already collected for these charts.
        self._redraw_charts()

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

    def _toggle_fps_tracking(self) -> None:
        """Start or stop PresentMon capture for the target process."""
        if self.fps_tracker is not None and self.fps_tracker.running:
            self.fps_tracker.stop()
            self._fps_btn.configure(text="Start FPS tracking")
            self._fps_status_var.set("FPS: stopped")
            return
        target = self.fps_target_var.get().strip() or None
        if self.fps_tracker is None:
            self._fps_status_var.set("FPS: not available on this system")
            return
        if self.fps_tracker.start(target):
            self._fps_btn.configure(text="Stop FPS tracking")
            self._fps_status_var.set(self.fps_tracker.status_message)
        else:
            self._fps_status_var.set(self.fps_tracker.status_message)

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
                self._update_cards(sample)
                self._append_history(sample)
                self._redraw_charts()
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
        self._after_id = self.root.after(
            self.interval_s.get() * 1000, self._tick)

    def _update_cards(self, s) -> None:
        setv = self._card_vars.__getitem__
        setv("cpu").set(fmt_percent(s.cpu_percent))
        setv("cpu_temp").set(fmt_temp(s.cpu_temp_c))
        setv("cpu_clock").set(fmt_mhz(s.cpu_freq_mhz))
        ram = (f"{s.ram_used_gb:.2f} / {s.ram_total_gb:.1f} GB "
               f"({s.ram_percent:.0f} %)" if s.ram_percent is not None else "N/A")
        setv("ram").set(ram)
        setv("gpu").set(fmt_percent(s.gpu_util_percent))
        setv("gpu_temp").set(fmt_temp(s.gpu_temp_c))
        if s.gpu_mem_used_mb is not None and s.gpu_mem_total_mb is not None:
            setv("gpu_vram").set(
                f"{s.gpu_mem_used_mb / 1024:.2f} / "
                f"{s.gpu_mem_total_mb / 1024:.1f} GB")
        else:
            setv("gpu_vram").set("N/A")
        setv("gpu_clock").set(fmt_mhz(s.gpu_clock_mhz))
        setv("gpu_power").set(fmt_watts(s.gpu_power_w))
        setv("gpu_fan").set(
            f"{s.gpu_fan_percent:.0f} %" if s.gpu_fan_percent is not None else "N/A")
        setv("disk").set(f"{fmt_rate(s.disk_read_bps)} / {fmt_rate(s.disk_write_bps)}")
        setv("net").set(f"{fmt_rate(s.net_down_bps)} / {fmt_rate(s.net_up_bps)}")
        # FPS cards exist on Windows only; on Linux these keys are
        # absent from _card_vars, so the guard keeps this a no-op.
        if "fps_now" in self._card_vars:
            setv("fps_now").set(fmt_fps(s.fps_current))
            setv("fps_avg").set(fmt_fps(s.fps_avg))
            setv("fps_low").set(fmt_fps(s.fps_1pct_low))
            setv("fps_frame").set(fmt_frame_ms(s.frame_time_ms))
        self._uptime_var.set(f"Uptime: {fmt_uptime(s.uptime_seconds)}")

    def _append_history(self, s) -> None:
        now = s.timestamp
        self.times.append(now)
        values = {
            "cpu_percent": s.cpu_percent,
            "cpu_temp_c": s.cpu_temp_c,
            "gpu_util_percent": s.gpu_util_percent,
            "gpu_temp_c": s.gpu_temp_c,
            "ram_percent": s.ram_percent,
        }
        # FPS history only exists on Windows (the fps_current chart
        # is not in CHARTS / self.history on Linux).
        if "fps_current" in self.history:
            values["fps_current"] = s.fps_current
        for key, value in values.items():
            self.history[key].append(value)
        # Drop anything older than 60 seconds.
        while self.times and now - self.times[0] > HISTORY_SECONDS:
            self.times.popleft()
            for q in self.history.values():
                if q:
                    q.popleft()

    def _redraw_charts(self) -> None:
        # Nothing to draw when all charts are hidden, or before any
        # samples have arrived (e.g. right after a rebuild).
        if not self.times or not self._visible_chart_keys:
            return
        if getattr(self, "canvas", None) is None:
            return
        now = self.times[-1]
        # x is seconds since the oldest point in the 60 s window.
        x = [t - self.times[0] for t in self.times]
        chart_by_key = {c[0]: c for c in CHARTS}
        for key in self._visible_chart_keys:
            _k, _title, _unit, colour, ymax = chart_by_key[key]
            if key not in self.lines:
                continue
            # Skip missing values so gaps stay gaps instead of fake zeroes.
            points = [(xi, yi) for xi, yi in zip(x, self.history[key])
                      if yi is not None]
            line = self.lines[key]
            ax = line.axes
            # Remove the previous gradient-style fill before drawing a
            # fresh one, so fills never stack up over time.
            for fill in self.fills[key]:
                fill.remove()
            self.fills[key] = []
            if points:
                xs, ys = zip(*points)
                line.set_data(xs, ys)
                # The FPS axis ceiling is a display scale, not a
                # target: rescale it if the PC runs faster than it.
                if key == "fps_current":
                    ax.set_ylim(0, max(ymax, max(ys) * 1.1))
                else:
                    ax.set_ylim(0, ymax)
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
            else:
                line.set_data([], [])
            ax.set_xlim(0, max(HISTORY_SECONDS, x[-1] if x else HISTORY_SECONDS))
        self.canvas.draw_idle()

    def on_close(self) -> None:
        # Cancel the pending tick so it cannot fire after the
        # window (and its widgets) have been destroyed.
        if self._after_id is not None:
            try:
                self.root.after_cancel(self._after_id)
            except Exception:
                pass
            self._after_id = None
        if self.fps_tracker is not None:
            try:
                self.fps_tracker.stop()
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
