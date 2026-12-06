"""Raven Monitor — minimise to system tray (optional).

The tray is deliberately optional: it needs ``pystray`` (plus a
system tray to show the icon in), which is not installed by
default and is not available on every desktop. Everything here
therefore degrades gracefully:

- :func:`tray_available` is False when ``pystray`` cannot be
  imported — the app then minimises normally and the Settings
  window explains why the tray option is off.
- :class:`TrayController.start` returns False (never raises) when
  the icon cannot be created — e.g. there is no system tray on
  this desktop — and the app falls back to a normal minimise.

When the tray is up, its menu has exactly two items: Show (bring
the window back) and Quit (exit properly). Callbacks run on
pystray's own thread, so they are routed through the ``schedule``
callable (``root.after`` in the app) back onto the tkinter main
thread — tkinter widgets must never be touched from the tray
thread.

The icon itself is drawn with PIL (already a dependency via
matplotlib): a dark rounded square with an emerald monitor
glyph, in the app's own colours. No icon file is needed.
"""

from __future__ import annotations


try:
    import pystray as _pystray
except Exception:  # pystray missing, or its backend unavailable
    _pystray = None


def tray_available() -> bool:
    """True when the optional tray backend can be imported."""
    return _pystray is not None


# Icon colours, kept in step with the active theme (see
# themes.py): dark background, accent monitor glyph.
_ICON_BG = (11, 18, 16)
_ICON_ACCENT = (52, 211, 153)


def set_theme(theme: dict) -> None:
    """Apply a theme dict (see themes.py) to the icon colours.

    The icon itself is redrawn by refresh_icon() on the
    controller; this just updates the colours it draws with.
    """
    global _ICON_BG, _ICON_ACCENT

    def _rgb(hex_colour: str) -> tuple[int, int, int]:
        hex_colour = hex_colour.lstrip("#")
        return tuple(int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))

    _ICON_BG = _rgb(theme["bg"])
    _ICON_ACCENT = _rgb(theme["accent"])


def make_icon_image(size: int = 64):
    """PIL image for the tray icon: dark square, monitor glyph."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (size, size), _ICON_BG)
    draw = ImageDraw.Draw(image)
    margin = size // 8
    # Monitor screen: accent outline, dark inside.
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin - size // 6],
        radius=size // 8, outline=_ICON_ACCENT,
        width=max(3, size // 16))
    # Monitor stand.
    mid = size // 2
    draw.line([mid, size - margin - size // 6, mid, size - margin],
              fill=_ICON_ACCENT, width=max(3, size // 16))
    draw.line([mid - size // 6, size - margin, mid + size // 6,
               size - margin],
              fill=_ICON_ACCENT, width=max(3, size // 16))
    return image


class TrayController:
    """Owns the tray icon, if the backend allows one.

    ``schedule`` routes callbacks onto the UI thread (pass
    ``root.after``); ``on_show`` / ``on_quit`` are the app's
    restore and real-quit actions.
    """

    def __init__(self, schedule, on_show, on_quit) -> None:
        self._schedule = schedule
        self._on_show = on_show
        self._on_quit = on_quit
        self._icon = None
        self._notified = False

    @property
    def running(self) -> bool:
        """True while the tray icon is up."""
        return self._icon is not None

    def start(self) -> bool:
        """Show the tray icon. False when it cannot be created."""
        if self._icon is not None or _pystray is None:
            return self._icon is not None
        try:
            menu = _pystray.Menu(
                _pystray.MenuItem(
                    "Show", lambda: self._schedule(0, self._on_show)),
                _pystray.MenuItem(
                    "Quit", lambda: self._schedule(0, self._on_quit)),
            )
            icon = _pystray.Icon(
                "Raven Monitor", make_icon_image(), "Raven Monitor",
                menu)
            # run_detached() starts its own thread and returns;
            # the plain run() call would block the UI.
            if hasattr(icon, "run_detached"):
                icon.run_detached()
            else:  # very old pystray: run it on a thread ourselves
                import threading
                thread = threading.Thread(target=icon.run, daemon=True)
                thread.start()
            self._icon = icon
            return True
        except Exception:
            self._icon = None
            return False

    def stop(self) -> None:
        """Remove the tray icon, if one is up."""
        if self._icon is None:
            return
        try:
            self._icon.stop()
        except Exception:
            pass
        self._icon = None

    def refresh_icon(self) -> None:
        """Redraw the tray icon in the current theme colours.

        Only when the icon is actually up; a no-op otherwise.
        pystray lets the icon image be replaced live.
        """
        if self._icon is None:
            return
        try:
            self._icon.icon = make_icon_image()
        except Exception:
            pass

    def notify_once(self, title: str, message: str) -> None:
        """One balloon notification per tray session (not per hide).

        Tells the user the app is still running in the tray the
        first time they hide it, so closing the window never looks
        like the app vanished.
        """
        if self._icon is None or self._notified:
            return
        self._notified = True
        try:
            self._icon.notify(message, title)
        except Exception:
            pass

    def notify(self, title: str, message: str) -> None:
        """A balloon notification for a fired alert rule.

        Only when the tray icon is actually running — minimised
        to tray is the only time the user is not looking at the
        app, so a balloon when the window is open would just be
        noise on top of the banner. Safe no-op without pystray
        or without the icon up.
        """
        if self._icon is None:
            return
        try:
            self._icon.notify(message, title)
        except Exception:
            pass
