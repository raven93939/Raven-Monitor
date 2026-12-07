"""Raven Monitor — Mini Mode: a compact always-on-top strip.

The Nvidia Overlay / Razer Cortex-style glanceable strip: one
small horizontal bar that sits in a corner of the screen while
you play and shows just the essentials — FPS, temperatures,
usage — at a glance. Deliberately simpler than the full overlay
(overlay.py): no box management, no adding or dragging boxes
around inside the window, just a fixed row of metric cells.
Drag the strip itself to move it anywhere on screen.

The strip reads the same live collector data as the main
window (the app passes it the latest sample on every tick) —
there is no second sampling loop.

Honest limitation (also in the README): like the overlay, a
tkinter topmost window shows over borderless / windowed games,
but it cannot draw over exclusive-fullscreen games — that
needs a hook into the graphics API, which also risks
anti-cheat blocks. Mini Mode never claims otherwise.

On Linux the FPS metrics are hidden entirely (the app has no
FPS tracking there); only hardware cells are offered.
"""

from __future__ import annotations

import copy

from .overlay import METRIC_COLOURS, format_box_value, metric_label

# ---------------------------------------------------------------------------
# Metrics the strip can show. A subset of the overlay's metrics —
# the glanceable ones. "windows_only" metrics (FPS) are never
# offered on Linux, matching the rest of the app.
# ---------------------------------------------------------------------------

MINI_METRICS = (
    {"key": "fps_now", "label": "FPS", "windows_only": True},
    {"key": "fps_frame", "label": "Frame time", "windows_only": True},
    {"key": "gpu_temp", "label": "GPU temp", "windows_only": False},
    {"key": "cpu_temp", "label": "CPU temp", "windows_only": False},
    {"key": "gpu", "label": "GPU usage", "windows_only": False},
    {"key": "cpu", "label": "CPU usage", "windows_only": False},
    {"key": "ram", "label": "RAM usage", "windows_only": False},
    {"key": "gpu_clock", "label": "GPU clock", "windows_only": False},
)

_METRIC_KEYS = {m["key"] for m in MINI_METRICS}

# Default cells when the user has never opened Mini Mode.
DEFAULT_METRICS_WINDOWS = ("fps_now", "gpu_temp", "cpu_temp", "gpu")
DEFAULT_METRICS_LINUX = ("gpu_temp", "cpu_temp", "gpu", "ram")

# Default strip position (top-left of the screen). The width
# is computed from the metric count, so only the position is
# stored — a stored width would go stale the moment the user
# changes which metrics the strip shows.
DEFAULT_POSITION = (100, 100)
DEFAULT_MINI_OPACITY = 90
MIN_OPACITY = 70
MAX_OPACITY = 100

# One cell is this wide; the strip is one row of cells plus a
# close button, so the whole strip stays glanceable. The FPS
# cell is the hero: wider, with a much larger value (see
# _build_cells) — it is the number you glance at first, like
# the FPS counter in the Nvidia Overlay and Razer Cortex.
CELL_WIDTH = 84
HERO_CELL_WIDTH = 116
STRIP_HEIGHT = 48
CLOSE_WIDTH = 28

# Corner snap: where the strip sits when the user picks a
# corner in Settings. "custom" means "where I dragged it" —
# the saved position, untouched.
MINI_CORNERS = ("custom", "top-left", "top-right",
                "bottom-left", "bottom-right")
DEFAULT_MINI_CORNER = "custom"
_CORNER_MARGIN = 12


def corner_position(corner: str, width: int, height: int,
                    screen_w: int, screen_h: int) -> tuple[int, int]:
    """Top-left (x, y) for a corner snap, or the custom spot.

    Pure geometry, so it is testable headless. An unknown
    corner falls back to top-left; "custom" is not a position
    (the caller keeps the saved one), so it also falls back
    to top-left here and the caller must not call it for that.
    """
    margin = _CORNER_MARGIN
    if corner == "top-right":
        return (max(0, screen_w - width - margin), margin)
    if corner == "bottom-left":
        return (margin, max(0, screen_h - height - margin))
    if corner == "bottom-right":
        return (max(0, screen_w - width - margin),
                max(0, screen_h - height - margin))
    return (margin, margin)


def coerce_corner(value: object) -> str:
    """A corner name from config, or "custom" when it is not one."""
    if isinstance(value, str) and value in MINI_CORNERS:
        return value
    return DEFAULT_MINI_CORNER


def available_metrics(is_windows: bool) -> list[dict]:
    """Metrics the picker may offer on this platform."""
    return [m for m in MINI_METRICS
            if is_windows or not m["windows_only"]]


def default_metrics(is_windows: bool) -> list[str]:
    """Default metric keys for this platform."""
    return list(DEFAULT_METRICS_WINDOWS if is_windows
                else DEFAULT_METRICS_LINUX)


def clamp_opacity(value: object) -> int:
    """An opacity percent, clamped to 70–100.

    Anything that is not a plain number (a bool, a string, a
    missing value) falls back to the default — a hand-edited
    config can never make the strip invisible or fully opaque
    by accident.
    """
    if isinstance(value, bool):
        return DEFAULT_MINI_OPACITY
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_MINI_OPACITY
    return max(MIN_OPACITY, min(MAX_OPACITY, number))


class MiniModeState:
    """Which metrics the strip shows and where it sits.

    Pure logic — no tkinter — so it can be tested headless and
    saved to / loaded from config.json. (Opacity is not here:
    it is a feature setting in Settings, like the other Mini
    Mode switches, so there is exactly one place it lives.)
    The position is stored as x/y pixels (a window on a second
    monitor can legitimately sit at a large or negative offset,
    so it is not clamped); the width is computed from the
    metric count by the window, so it is never stored stale.
    """

    def __init__(self, metrics=None, position=None,
                 is_windows: bool = True):
        self._is_windows = is_windows
        self.metrics: list[str] = []
        for key in metrics or []:
            self._append_valid(key)
        if not self.metrics:
            # A strip with no cells is no use to anyone — an
            # empty or garbage metric list falls back to the
            # platform defaults (FPS cells only on Windows).
            self.metrics = default_metrics(is_windows)
        self.x, self.y = self._coerce_position(position)

    def _append_valid(self, key: object) -> bool:
        """Add one metric key if it is known, allowed on this
        platform, and not already shown."""
        if key not in _METRIC_KEYS:
            return False
        allowed = {m["key"] for m in available_metrics(self._is_windows)}
        if key not in allowed:
            return False
        if key in self.metrics:
            return False
        self.metrics.append(key)  # type: ignore[arg-type]
        return True

    def set_metrics(self, keys, is_windows: bool) -> None:
        """Replace the metric list with ``keys``, in order.

        Unknown keys and duplicates are dropped, and FPS keys
        are dropped on Linux (a config copied from a Windows
        machine must not show FPS cells that can never fill).
        An empty result falls back to the platform defaults —
        a strip with no cells is no use to anyone.
        """
        allowed = {m["key"] for m in available_metrics(is_windows)}
        chosen: list[str] = []
        for key in keys or []:
            if key in allowed and key not in chosen:
                chosen.append(key)
        self.metrics = chosen or default_metrics(is_windows)

    def toggle_metric(self, key: str, is_windows: bool) -> bool:
        """Add ``key`` if absent, remove it if present.

        Returns False when the key cannot be shown on this
        platform (an FPS key on Linux) or when removing it
        would leave the strip empty — at least one cell stays.
        """
        allowed = {m["key"] for m in available_metrics(is_windows)}
        if key not in allowed:
            return False
        if key in self.metrics:
            if len(self.metrics) <= 1:
                return False
            self.metrics.remove(key)
        else:
            self.metrics.append(key)
        return True

    def set_position(self, x: int, y: int) -> None:
        """Move the strip; bad values leave it where it was."""
        try:
            x, y = int(x), int(y)
        except (TypeError, ValueError):
            return
        self.x, self.y = x, y

    @staticmethod
    def _coerce_position(position) -> tuple[int, int]:
        """An (x, y) position from saved data, or the default.

        A window on a second monitor can legitimately sit at a
        large or negative offset, so the values are not clamped
        — anything that is not two numbers just falls back to
        the default top-left spot.
        """
        if (isinstance(position, (list, tuple)) and len(position) == 2):
            try:
                return int(position[0]), int(position[1])
            except (TypeError, ValueError):
                pass
        return DEFAULT_POSITION

    @property
    def position(self) -> tuple[int, int]:
        """The saved (x, y) position."""
        return self.x, self.y

    def to_dict(self) -> dict:
        """Save form for config.json."""
        return {
            "metrics": copy.deepcopy(self.metrics),
            "x": self.x,
            "y": self.y,
        }

    @classmethod
    def from_dict(cls, data, is_windows: bool) -> "MiniModeState":
        """Load form from config.json; bad data falls back to defaults."""
        if not isinstance(data, dict):
            return cls(is_windows=is_windows)
        state = cls(is_windows=is_windows)
        state.set_metrics(data.get("metrics"), is_windows)
        state.x, state.y = cls._coerce_position(
            (data.get("x"), data.get("y")))
        return state


# ---------------------------------------------------------------------------
# The window itself (tkinter). Kept in this module so app.py only
# has to create it, hand it samples, and ask it to close.
# ---------------------------------------------------------------------------

# Theme, kept in step with app.py (BG #0a0a0b, PANEL #141416,
# border #2e2e33, accent soft green #4ade80) — the Graphite
# defaults; set_theme replaces them at startup.
_BG = "#0a0a0b"
_PANEL = "#141416"
_BORDER = "#2e2e33"
_ACCENT = "#4ade80"
_TEXT = "#e8e8ea"
_MUTED = "#9a9aa0"


def set_theme(theme: dict) -> None:
    """Apply a theme dict (see themes.py) to this module.

    Windows created after this call use the new theme; an open
    strip is closed and reopened by the app when the theme
    changes, so no live recolouring is needed here.
    """
    global _BG, _PANEL, _BORDER, _ACCENT, _TEXT, _MUTED
    _BG = theme["bg"]
    _PANEL = theme["panel"]
    _BORDER = theme["panel_border"]
    _ACCENT = theme["accent"]
    _TEXT = theme["text"]
    _MUTED = theme["muted"]


class MiniModeWindow:
    """Always-on-top borderless strip showing a row of metrics.

    ``parent`` is the main window; ``get_sample`` returns the
    latest :class:`~raven_monitor.collector.Sample` (or None);
    ``on_changed`` is called with the state after any drag so
    the app can save it; ``on_close`` is called when the user
    closes the strip. ``opacity`` (70–100) comes from Settings,
    not from the saved strip state — there is one opacity
    setting, and it lives with the other feature settings.
    """

    def __init__(self, parent, state: MiniModeState,
                 get_sample, on_changed, on_close,
                 opacity: object = DEFAULT_MINI_OPACITY,
                 click_through: bool = False,
                 on_dragged=None) -> None:
        import tkinter as tk

        self._tk = tk
        self.state = state
        self._opacity = clamp_opacity(opacity)
        self._get_sample = get_sample
        self._on_changed = on_changed
        self._on_close = on_close
        # Called after a drag ends (not on close): the app uses
        # it to switch the corner setting back to "custom".
        self._on_dragged = on_dragged
        self._click_through = False
        self._value_labels: dict[str, tk.Label] = {}
        self._drag: dict | None = None

        self.window = tk.Toplevel(parent)
        self.window.title("Raven Monitor — Mini Mode")
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=_BG, highlightbackground=_BORDER,
                              highlightthickness=1)
        self._apply_opacity()
        x, y = state.position
        self.window.geometry(
            f"{self._strip_width()}x{STRIP_HEIGHT}+{x}+{y}")
        self._build_cells()
        if click_through:
            self.set_click_through(True)
        self.update()

    # -- layout -----------------------------------------------------------

    def _strip_width(self) -> int:
        """Width for the current metric list (cells + close button).

        The FPS cell is the hero and wider than the rest, so it
        counts double-ish: hero width + the other cells + close.
        """
        width = CLOSE_WIDTH + 8
        for key in self.state.metrics:
            width += HERO_CELL_WIDTH if key == "fps_now" else CELL_WIDTH
        return width

    def _ordered_metrics(self) -> list[str]:
        """Metrics with FPS first: it is the hero cell, so it
        leads the strip even when the user picked it later."""
        metrics = list(self.state.metrics)
        if "fps_now" in metrics:
            metrics.remove("fps_now")
            metrics.insert(0, "fps_now")
        return metrics

    def _build_cells(self) -> None:
        """(Re)build the row of metric cells from the state.

        FPS is the hero — first, wider, value in a much larger
        font — the way the Nvidia Overlay and Razer Cortex lead
        with the frame rate. The other cells are smaller and
        dimmer (11 pt values, muted labels) so the strip reads
        as one big number with supporting details, not a row of
        equals. Separators are thin 1 px dividers in the border
        colour.
        """
        tk = self._tk
        for child in self.window.winfo_children():
            child.destroy()
        self._value_labels = {}
        ordered = self._ordered_metrics()
        for i, key in enumerate(ordered):
            hero = key == "fps_now"
            cell = tk.Frame(self.window, bg=_BG,
                            width=HERO_CELL_WIDTH if hero else CELL_WIDTH)
            cell.pack(side="left", fill="y", padx=1)
            cell.pack_propagate(False)
            # Cell label tinted in the metric's group colour
            # (same map as the main window's cards and the
            # overlay boxes — see overlay.METRIC_COLOURS), so
            # the strip reads as the same colour code. The hero
            # label stays bright; the supporting labels are
            # muted, so the FPS number dominates.
            tk.Label(cell, text=metric_label(key), bg=_BG,
                     fg=METRIC_COLOURS.get(key, _ACCENT) if hero
                     else _MUTED,
                     font=("Segoe UI", 8, "bold")).pack(pady=(4, 0))
            value = tk.Label(cell, text="—", bg=_BG, fg=_TEXT,
                             font=("Segoe UI", 20, "bold") if hero
                             else ("Segoe UI", 11, "bold"))
            value.pack(pady=(0, 4))
            self._value_labels[key] = value
            if i < len(ordered) - 1:
                sep = tk.Frame(self.window, bg=_BORDER, width=1)
                sep.pack(side="left", fill="y", pady=8)
        close_btn = tk.Button(self.window, text="✕", bg=_BG, fg=_MUTED,
                              relief="flat", bd=0, font=("Segoe UI", 10),
                              command=self.close,
                              activebackground="#243029")
        close_btn.pack(side="right", padx=2)
        # Dragging works from anywhere on the strip except the ✕
        # button (the button's own command wins there). Child
        # widgets need their own bindings: tkinter events do not
        # bubble up from a child to its parent.
        for widget in [self.window] + self.window.winfo_children():
            if widget is close_btn:
                continue
            widget.bind("<Button-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._do_drag)
            widget.bind("<ButtonRelease-1>", self._end_drag)

    def rebuild(self) -> None:
        """Rebuild the cells after the metric list changed."""
        self._build_cells()
        x, y = self.state.position
        self.window.geometry(
            f"{self._strip_width()}x{STRIP_HEIGHT}+{x}+{y}")
        self.update()

    def _apply_opacity(self) -> None:
        """Apply the opacity; a platform that cannot do it just
        shows the strip fully opaque instead of failing."""
        try:
            self.window.attributes("-alpha", self._opacity / 100.0)
        except Exception:
            pass

    def set_opacity(self, value: object) -> None:
        """Change the opacity (clamped 70–100) and apply it."""
        self._opacity = clamp_opacity(value)
        self._apply_opacity()

    def snap_to_corner(self, corner: str) -> None:
        """Move the strip to a screen corner ("custom" does nothing).

        The position is saved like a drag, so it is remembered.
        The strip is measured first: a corner is computed from
        the strip's real size, not a guess.
        """
        if corner == "custom":
            return
        self.window.update_idletasks()
        width = self.window.winfo_width()
        height = self.window.winfo_height()
        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        x, y = corner_position(corner, width, height,
                               screen_w, screen_h)
        self.window.geometry(f"+{x}+{y}")
        try:
            self.state.set_position(x, y)
        except Exception:
            pass
        self._on_changed(self.state)

    def set_click_through(self, enabled: bool) -> None:
        """Make mouse clicks pass through the strip (Windows only).

        Adds WS_EX_TRANSPARENT to the window style, so clicks
        land on the game underneath instead of the strip. While
        it is on the strip cannot be dragged or closed with the
        mouse — the hotkey or the Mini Mode button still works.
        A no-op on Linux (the setting is Windows-only there)
        and a silent no-op if the Win32 call fails, so a
        failure can never break the strip.
        """
        import platform

        if platform.system() != "Windows":
            self._click_through = False
            return
        try:
            import ctypes
            hwnd = self.window.winfo_id()
            gwl_exstyle = -20
            ws_ex_layered = 0x80000
            ws_ex_transparent = 0x20
            style = ctypes.windll.user32.GetWindowLongW(
                hwnd, gwl_exstyle)
            if enabled:
                style |= ws_ex_layered | ws_ex_transparent
            else:
                style &= ~ws_ex_transparent
            ctypes.windll.user32.SetWindowLongW(
                hwnd, gwl_exstyle, style)
            self._click_through = bool(enabled)
        except Exception:
            pass

    @property
    def click_through(self) -> bool:
        """True while clicks pass through the strip."""
        return self._click_through

    # -- dragging ---------------------------------------------------------

    def _start_drag(self, event) -> None:
        self._drag = {"x": event.x_root, "y": event.y_root,
                      "wx": self.window.winfo_x(),
                      "wy": self.window.winfo_y()}

    def _do_drag(self, event) -> None:
        if not self._drag:
            return
        dx = event.x_root - self._drag["x"]
        dy = event.y_root - self._drag["y"]
        # Remember where the strip is heading: window.geometry()
        # is a request to the window manager, so winfo_x() still
        # reports the old spot until the move is processed — and
        # _end_drag runs in the same event batch as the last
        # motion, before the move has taken effect.
        self._drag["nx"] = self._drag["wx"] + dx
        self._drag["ny"] = self._drag["wy"] + dy
        self.window.geometry(f"+{self._drag['nx']}+{self._drag['ny']}")

    def _end_drag(self, event) -> None:
        if not self._drag:
            return
        x = self._drag.get("nx", self.window.winfo_x())
        y = self._drag.get("ny", self.window.winfo_y())
        self._drag = None
        try:
            self.state.set_position(x, y)
        except Exception:
            pass
        self._on_changed(self.state)
        # A drag means the strip is no longer snapped to a
        # corner: the app switches the corner setting back to
        # "custom" so Settings shows the truth.
        if self._on_dragged is not None:
            try:
                self._on_dragged()
            except Exception:
                pass

    # -- lifecycle --------------------------------------------------------

    def update(self) -> None:
        """Refresh every cell's value from the latest sample."""
        sample = self._get_sample()
        for key, label in self._value_labels.items():
            label.config(text=format_box_value(key, sample))

    def close(self) -> None:
        """Save the strip position, then destroy the window."""
        try:
            self.state.set_position(self.window.winfo_x(),
                                    self.window.winfo_y())
        except Exception:
            pass
        self._on_changed(self.state)
        try:
            self.window.destroy()
        except Exception:
            pass
        self._on_close()
