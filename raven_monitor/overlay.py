"""Raven Monitor — in-game overlay with draggable metric boxes.

A separate always-on-top borderless window (tkinter Toplevel)
that shows live readings while a game runs. It contains small
boxes — one per metric — that the user can add from a picker,
remove, and drag anywhere inside the window. The layout (which
boxes, where) is saved in config.json under "overlay" and
restored on the next launch.

Honest limitation (also in the README): a tkinter topmost
window shows over borderless / windowed games, but it cannot
draw over exclusive-fullscreen games — that needs a hook into
the graphics API, which also risks anti-cheat blocks. The
overlay never claims otherwise.

The overlay reads the same live collector data as the main
window (the app passes it the latest sample on every tick) —
there is no second sampling loop.

On Linux the FPS metrics are hidden entirely (the app has no
FPS tracking there); only hardware boxes are offered.
"""

from __future__ import annotations

import copy
import re

# ---------------------------------------------------------------------------
# Metrics the overlay can show. "windows_only" metrics (FPS) are
# never offered on Linux, matching the rest of the app.
# ---------------------------------------------------------------------------

OVERLAY_METRICS = (
    {"key": "fps_now", "label": "FPS", "windows_only": True},
    {"key": "fps_avg", "label": "Avg FPS", "windows_only": True},
    {"key": "fps_frame", "label": "Frame time", "windows_only": True},
    {"key": "gpu_temp", "label": "GPU temp", "windows_only": False},
    {"key": "cpu_temp", "label": "CPU temp", "windows_only": False},
    {"key": "gpu", "label": "GPU usage", "windows_only": False},
    {"key": "cpu", "label": "CPU usage", "windows_only": False},
    {"key": "ram", "label": "RAM usage", "windows_only": False},
    {"key": "gpu_clock", "label": "GPU clock", "windows_only": False},
    {"key": "cpu_clock", "label": "CPU clock", "windows_only": False},
    {"key": "gpu_power", "label": "GPU power", "windows_only": False},
    {"key": "gpu_fan", "label": "GPU fan", "windows_only": False},
)

# Group colour for each metric box, kept in step with app.py's
# CARD_COLOURS (same keys, same values — tests/test_theme.py
# asserts they match). In the default Graphite theme every
# entry is the one soft-green accent, so a box shows its group
# with a 4 px strip down its left edge and a title tinted in
# the same colour, exactly like the main window's rows; the
# older themes keep their per-group colours here.
METRIC_COLOURS = {
    "cpu": "#4ade80",
    "cpu_temp": "#4ade80",
    "cpu_clock": "#4ade80",
    "gpu": "#4ade80",
    "gpu_temp": "#4ade80",
    "gpu_power": "#4ade80",
    "gpu_fan": "#4ade80",
    "gpu_clock": "#4ade80",
    "ram": "#4ade80",
    "fps_now": "#4ade80",
    "fps_avg": "#4ade80",
    "fps_frame": "#4ade80",
}

_METRIC_KEYS = {m["key"] for m in OVERLAY_METRICS}
_METRIC_LABELS = {m["key"]: m["label"] for m in OVERLAY_METRICS}

# Default boxes when the user has never opened the overlay.
DEFAULT_BOXES_WINDOWS = ("fps_now", "gpu_temp", "cpu_temp", "gpu")
DEFAULT_BOXES_LINUX = ("gpu_temp", "cpu_temp", "gpu", "ram")

# Default window size and position (top-left of the screen).
DEFAULT_GEOMETRY = "360x240+100+100"

# A saved geometry is only trusted when it parses as WxH+X+Y
# with a sane size: a hand-edited config with a garbage geometry
# used to stop the overlay opening at all, and a 1x1 window is
# no use to anyone. The position is left alone — a window on a
# second monitor can legitimately sit at a large (or negative)
# offset, so only the size is checked.
_GEOMETRY_RE = re.compile(r"^(\d+)x(\d+)([+-]\d+)?([+-]\d+)?$")
_MIN_GEOMETRY_W, _MAX_GEOMETRY_W = 200, 3840
_MIN_GEOMETRY_H, _MAX_GEOMETRY_H = 120, 2160


def _valid_geometry(geometry: object) -> str:
    """A saved geometry string, or the default when it is unusable."""
    if not isinstance(geometry, str):
        return DEFAULT_GEOMETRY
    match = _GEOMETRY_RE.match(geometry.strip())
    if not match:
        return DEFAULT_GEOMETRY
    width, height = int(match.group(1)), int(match.group(2))
    if not (_MIN_GEOMETRY_W <= width <= _MAX_GEOMETRY_W
            and _MIN_GEOMETRY_H <= height <= _MAX_GEOMETRY_H):
        return DEFAULT_GEOMETRY
    return geometry.strip()

# A box is this big; boxes are placed on a grid so a new box
# never lands exactly on top of an existing one.
BOX_WIDTH = 160
BOX_HEIGHT = 64
BOX_GAP = 12


def available_metrics(is_windows: bool) -> list[dict]:
    """Metrics the picker may offer on this platform."""
    return [m for m in OVERLAY_METRICS
            if is_windows or not m["windows_only"]]


def default_boxes(is_windows: bool) -> list[str]:
    """Default box keys for this platform."""
    return list(DEFAULT_BOXES_WINDOWS if is_windows
                else DEFAULT_BOXES_LINUX)


def metric_label(key: str) -> str:
    """Display label for a metric key ("GPU temp")."""
    return _METRIC_LABELS.get(key, key)


def format_box_value(key: str, sample) -> str:
    """The text a box shows for ``key`` from a live sample.

    Missing data shows "N/A" — never a guessed number — and a
    missing sample shows "—". Pure function, no tkinter.
    """
    if sample is None:
        return "—"

    def temp(value):
        return f"{value:.0f}°C" if value is not None else "N/A"

    def pct(value):
        return f"{value:.0f}%" if value is not None else "N/A"

    if key == "fps_now":
        return (f"{sample.fps_current:.0f} FPS"
                if sample.fps_current is not None else "N/A")
    if key == "fps_avg":
        return (f"{sample.fps_avg:.1f} FPS"
                if sample.fps_avg is not None else "N/A")
    if key == "fps_frame":
        return (f"{sample.frame_time_ms:.1f} ms"
                if sample.frame_time_ms is not None else "N/A")
    if key == "gpu_temp":
        return temp(sample.gpu_temp_c)
    if key == "cpu_temp":
        return temp(sample.cpu_temp_c)
    if key == "gpu":
        return pct(sample.gpu_util_percent)
    if key == "cpu":
        return pct(sample.cpu_percent)
    if key == "ram":
        return pct(sample.ram_percent)
    if key == "gpu_clock":
        return (f"{sample.gpu_clock_mhz:.0f} MHz"
                if sample.gpu_clock_mhz is not None else "N/A")
    if key == "cpu_clock":
        return (f"{sample.cpu_freq_mhz:.0f} MHz"
                if sample.cpu_freq_mhz is not None else "N/A")
    if key == "gpu_power":
        return (f"{sample.gpu_power_w:.0f} W"
                if sample.gpu_power_w is not None else "N/A")
    if key == "gpu_fan":
        return pct(sample.gpu_fan_percent)
    return "N/A"


class OverlayLayout:
    """Which boxes the overlay shows and where, in the window.

    Pure logic — no tkinter — so it can be tested headless and
    saved to / loaded from config.json. Coordinates are pixels
    from the top-left of the overlay window's content area.
    """

    def __init__(self, boxes=None, geometry: str = DEFAULT_GEOMETRY):
        self.boxes: list[dict] = []
        self.geometry = _valid_geometry(geometry)
        for box in boxes or []:
            self._append_valid(box)

    def _append_valid(self, box: dict) -> bool:
        """Add one box dict if it is well-formed; False if not."""
        if not isinstance(box, dict):
            return False
        key = box.get("metric")
        if key not in _METRIC_KEYS:
            return False
        if any(b["metric"] == key for b in self.boxes):
            return False  # one box per metric
        try:
            x = int(box.get("x", 0))
            y = int(box.get("y", 0))
        except (TypeError, ValueError):
            return False
        self.boxes.append({
            "metric": key,
            "x": max(0, x),
            "y": max(0, y),
        })
        return True

    def add_box(self, metric: str) -> bool:
        """Add a box for ``metric`` at the first free grid spot."""
        if metric not in _METRIC_KEYS:
            return False
        if any(b["metric"] == metric for b in self.boxes):
            return False
        used = {(b["x"], b["y"]) for b in self.boxes}
        x, y = 0, 0
        while (x, y) in used:
            x += BOX_WIDTH + BOX_GAP
            if x > BOX_WIDTH * 2:
                x = 0
                y += BOX_HEIGHT + BOX_GAP
        return self._append_valid({"metric": metric, "x": x, "y": y})

    def remove_box(self, metric: str) -> bool:
        """Remove the box for ``metric``; False if there was none."""
        before = len(self.boxes)
        self.boxes = [b for b in self.boxes if b["metric"] != metric]
        return len(self.boxes) != before

    def move_box(self, metric: str, x: int, y: int) -> bool:
        """Move a box; coordinates are clamped to >= 0."""
        for box in self.boxes:
            if box["metric"] == metric:
                box["x"] = max(0, int(x))
                box["y"] = max(0, int(y))
                return True
        return False

    def to_dict(self) -> dict:
        """Save form for config.json."""
        return {
            "geometry": self.geometry,
            "boxes": copy.deepcopy(self.boxes),
        }

    @classmethod
    def from_dict(cls, data, is_windows: bool) -> "OverlayLayout":
        """Load form from config.json; bad data falls back to defaults.

        FPS boxes in a Linux config (for example a config copied
        from a Windows machine) are dropped, not shown as N/A
        forever — the platform filter runs here, not in the UI.
        """
        if not isinstance(data, dict):
            return cls(cls.default_boxes_for(is_windows))
        boxes = []
        allowed = {m["key"] for m in available_metrics(is_windows)}
        for box in data.get("boxes", []) or []:
            if isinstance(box, dict) and box.get("metric") in allowed:
                boxes.append(box)
        if not boxes:
            boxes = cls.default_boxes_for(is_windows)
        geometry = _valid_geometry(data.get("geometry"))
        return cls(boxes, geometry)

    @staticmethod
    def default_boxes_for(is_windows: bool) -> list[dict]:
        """Default layout (grid along the top) for this platform."""
        return [{"metric": key, "x": i * (BOX_WIDTH + BOX_GAP), "y": 0}
                for i, key in enumerate(default_boxes(is_windows))]


# ---------------------------------------------------------------------------
# The window itself (tkinter). Kept in this module so app.py only
# has to create it, hand it samples, and ask it to close.
# ---------------------------------------------------------------------------

# Theme, kept in step with app.py (BG #0a0a0b, PANEL #141416,
# card #1e1e21, border #2e2e33, accent soft green #4ade80) —
# the Graphite defaults; set_theme replaces them at startup.
_BG = "#0a0a0b"
_PANEL = "#141416"
_CARD = "#1e1e21"
_BORDER = "#2e2e33"
_ACCENT = "#4ade80"
_TEXT = "#e8e8ea"
_MUTED = "#9a9aa0"


def set_theme(theme: dict) -> None:
    """Apply a theme dict (see themes.py) to this module.

    Updates the module constants in place — including
    METRIC_COLOURS, which is mutated rather than replaced so
    minimode.py's imported reference to the same dict stays
    valid. Windows created after this call use the new theme;
    an open window is closed and reopened by the app when the
    theme changes, so no live recolouring is needed here.
    """
    global _BG, _PANEL, _CARD, _BORDER, _ACCENT, _TEXT, _MUTED
    _BG = theme["bg"]
    _PANEL = theme["panel"]
    _CARD = theme["card"]
    _BORDER = theme["panel_border"]
    _ACCENT = theme["accent"]
    _TEXT = theme["text"]
    _MUTED = theme["muted"]
    for key in list(METRIC_COLOURS):
        if key in theme["card_colours"]:
            METRIC_COLOURS[key] = theme["card_colours"][key]


class OverlayWindow:
    """Always-on-top borderless window holding the metric boxes.

    ``parent`` is the main window; ``get_sample`` returns the
    latest :class:`~raven_monitor.collector.Sample` (or None);
    ``on_layout_changed`` is called with the layout after any
    add / remove / drag so the app can save it; ``on_close`` is
    called when the user closes the window.
    """

    def __init__(self, parent, layout: OverlayLayout, is_windows: bool,
                 get_sample, on_layout_changed, on_close) -> None:
        import tkinter as tk

        self._tk = tk
        self.layout = layout
        self.is_windows = is_windows
        self._get_sample = get_sample
        self._on_layout_changed = on_layout_changed
        self._on_close = on_close
        self._box_frames: dict[str, tk.Frame] = {}
        self._box_values: dict[str, tk.Label] = {}
        self._drag: dict | None = None

        self.window = tk.Toplevel(parent)
        self.window.title("Raven Monitor — Overlay")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=_BG)
        self.window.geometry(layout.geometry)
        self.window.minsize(200, 120)

        # Header bar: drags the whole window, holds the controls.
        header = tk.Frame(self.window, bg=_PANEL, height=28)
        header.pack(fill="x")
        header.pack_propagate(False)
        title = tk.Label(header, text="Raven Monitor",
                         bg=_PANEL, fg=_TEXT, font=("Segoe UI", 9, "bold"))
        title.pack(side="left", padx=8)
        hint = tk.Label(header, text="drag boxes to move them",
                        bg=_PANEL, fg=_MUTED, font=("Segoe UI", 8))
        hint.pack(side="left")
        close_btn = tk.Button(header, text="✕", bg=_PANEL, fg=_TEXT,
                              relief="flat", bd=0, font=("Segoe UI", 9),
                              command=self.close,
                              activebackground="#243029")
        close_btn.pack(side="right", padx=2)
        add_btn = tk.Button(header, text="+ Add", bg=_PANEL, fg=_ACCENT,
                            relief="flat", bd=0, font=("Segoe UI", 9, "bold"),
                            command=self._open_picker,
                            activebackground="#243029")
        add_btn.pack(side="right", padx=2)
        for widget in (header, title, hint):
            widget.bind("<Button-1>", self._start_window_drag)
            widget.bind("<B1-Motion>", self._do_window_drag)

        # Content area: boxes are placed absolutely inside it.
        self.content = tk.Frame(self.window, bg=_BG)
        self.content.pack(fill="both", expand=True)
        # Resize grip, bottom-right.
        grip = tk.Label(self.content, text="◢", bg=_BG, fg=_MUTED,
                        font=("Segoe UI", 9), cursor="sizing")
        grip.place(relx=1.0, rely=1.0, anchor="se")
        grip.bind("<Button-1>", self._start_resize)
        grip.bind("<B1-Motion>", self._do_resize)

        for box in self.layout.boxes:
            self._create_box(box["metric"], box["x"], box["y"])
        self.update()

    # -- boxes ------------------------------------------------------------

    def _create_box(self, metric: str, x: int, y: int) -> None:
        tk = self._tk
        colour = METRIC_COLOURS.get(metric, _ACCENT)
        frame = tk.Frame(self.content, bg=_CARD, relief="solid",
                         bd=1, highlightbackground=_BORDER)
        frame.place(x=x, y=y, width=BOX_WIDTH, height=BOX_HEIGHT)
        strip = tk.Frame(frame, bg=colour, width=4)
        strip.pack(side="left", fill="y")
        bar = tk.Frame(frame, bg=_CARD, height=18)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Label(bar, text=metric_label(metric), bg=_CARD, fg=colour,
                 font=("Segoe UI", 8, "bold")).pack(side="left", padx=6)
        remove = tk.Button(bar, text="✕", bg=_CARD, fg=_MUTED,
                           relief="flat", bd=0, font=("Segoe UI", 8),
                           command=lambda m=metric: self._remove_box(m),
                           activebackground="#243029")
        remove.pack(side="right", padx=2)
        value = tk.Label(frame, text="—", bg=_CARD, fg=_TEXT,
                         font=("Segoe UI", 14, "bold"))
        value.pack(fill="both", expand=True)
        # Dragging works from anywhere on the box except the ✕
        # button (the button's own command wins there). The value
        # label and the colour strip need their own bindings:
        # tkinter events do not bubble up from a child widget to
        # its parent frame.
        for widget in (frame, strip, bar, value):
            widget.bind("<Button-1>",
                        lambda e, m=metric: self._start_box_drag(e, m))
            widget.bind("<B1-Motion>", self._do_box_drag)
            widget.bind("<ButtonRelease-1>", self._end_box_drag)
        self._box_frames[metric] = frame
        self._box_values[metric] = value

    def _remove_box(self, metric: str) -> None:
        frame = self._box_frames.pop(metric, None)
        if frame is not None:
            frame.destroy()
        self._box_values.pop(metric, None)
        if self.layout.remove_box(metric):
            self._on_layout_changed(self.layout)

    def _open_picker(self) -> None:
        tk = self._tk
        shown = {b["metric"] for b in self.layout.boxes}
        choices = [m for m in available_metrics(self.is_windows)
                   if m["key"] not in shown]
        picker = tk.Toplevel(self.window)
        picker.title("Add a box")
        picker.configure(bg=_BG)
        picker.attributes("-topmost", True)
        picker.geometry("260x430")
        tk.Label(picker, text="Add a metric box", bg=_BG, fg=_TEXT,
                 font=("Segoe UI", 10, "bold")).pack(pady=8)
        if not choices:
            tk.Label(picker, text="All metrics are already shown.",
                     bg=_BG, fg=_MUTED, font=("Segoe UI", 9)).pack(pady=8)
        for metric in choices:
            tk.Button(picker, text=metric["label"], bg=_PANEL, fg=_TEXT,
                      relief="flat", bd=0, font=("Segoe UI", 10),
                      activebackground="#243029",
                      command=lambda m=metric["key"]: (
                          self._add_box_from_picker(m, picker)),
                      ).pack(fill="x", padx=12, pady=3)
        tk.Button(picker, text="Close", bg=_PANEL, fg=_MUTED,
                  relief="flat", bd=0, font=("Segoe UI", 9),
                  command=picker.destroy).pack(pady=10)

    def _add_box_from_picker(self, metric: str, picker) -> None:
        if self.layout.add_box(metric):
            box = next(b for b in self.layout.boxes
                       if b["metric"] == metric)
            self._create_box(metric, box["x"], box["y"])
            self.update()
            self._on_layout_changed(self.layout)
        picker.destroy()

    # -- dragging ---------------------------------------------------------

    def _start_window_drag(self, event) -> None:
        self._drag = {"kind": "window", "x": event.x_root,
                      "y": event.y_root,
                      "wx": self.window.winfo_x(),
                      "wy": self.window.winfo_y()}

    def _do_window_drag(self, event) -> None:
        if not self._drag or self._drag["kind"] != "window":
            return
        dx = event.x_root - self._drag["x"]
        dy = event.y_root - self._drag["y"]
        self.window.geometry(
            f"+{self._drag['wx'] + dx}+{self._drag['wy'] + dy}")

    def _start_box_drag(self, event, metric: str) -> None:
        current = next((b for b in self.layout.boxes
                        if b["metric"] == metric), None)
        if current is None:
            return
        self._drag = {"kind": "box", "metric": metric,
                      "x": event.x_root, "y": event.y_root,
                      "bx": current["x"], "by": current["y"]}

    def _do_box_drag(self, event) -> None:
        if not self._drag or self._drag["kind"] != "box":
            return
        metric = self._drag["metric"]
        frame = self._box_frames.get(metric)
        if frame is None:
            return
        x = max(0, self._drag["bx"] + event.x_root - self._drag["x"])
        y = max(0, self._drag["by"] + event.y_root - self._drag["y"])
        frame.place(x=x, y=y)

    def _end_box_drag(self, event) -> None:
        if not self._drag or self._drag["kind"] != "box":
            return
        metric = self._drag["metric"]
        frame = self._box_frames.get(metric)
        if frame is not None:
            x, y = frame.winfo_x(), frame.winfo_y()
            if self.layout.move_box(metric, x, y):
                self._on_layout_changed(self.layout)
        self._drag = None

    def _start_resize(self, event) -> None:
        self._drag = {"kind": "resize", "x": event.x_root,
                      "y": event.y_root,
                      "w": self.window.winfo_width(),
                      "h": self.window.winfo_height()}

    def _do_resize(self, event) -> None:
        if not self._drag or self._drag["kind"] != "resize":
            return
        width = max(200, self._drag["w"] + event.x_root - self._drag["x"])
        height = max(120, self._drag["h"] + event.y_root - self._drag["y"])
        self.window.geometry(f"{width}x{height}")

    # -- lifecycle --------------------------------------------------------

    def update(self) -> None:
        """Refresh every box's value from the latest sample."""
        sample = self._get_sample()
        for metric, label in self._box_values.items():
            label.config(text=format_box_value(metric, sample))

    def close(self) -> None:
        """Save the window geometry, then destroy the window."""
        try:
            self.layout.geometry = self.window.geometry()
        except Exception:
            pass
        self._on_layout_changed(self.layout)
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()
