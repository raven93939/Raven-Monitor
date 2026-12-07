"""Raven Monitor — global hotkeys that open / close the overlay
and Mini Mode.

Windows only, via Win32 ``RegisterHotKey`` through ctypes — no
new dependency. On any other platform the manager reports
unavailable and the app falls back to the in-app buttons
(the Settings tab and the README say so).

Why these defaults: Ctrl+Shift+O is AMD Software's overlay and
Shift+Tab is Steam's, so both were ruled out. Ctrl+Alt+O is
not claimed by any common game or overlay, and is easy to
press with one hand. Ctrl+Alt+M is the Mini Mode default for
the same reason — no common game or overlay claims it — and
it sits next to the overlay key on the keyboard.

The hotkey never raises. If registration fails (another app
already owns the combination, for example), the caller gets
``False`` and shows the reason in the status line — the app
carries on with the in-app button.

Two managers can run at once (overlay + Mini Mode): each gets
its own Win32 hotkey id, so registering one never unregisters
the other.
"""

from __future__ import annotations

import ctypes
import platform
import threading

# Keys the user can pick in Settings. Short, deliberate list:
# every entry uses Ctrl+Alt or Ctrl+Shift so it cannot clash
# with plain game keys, and none of them is Steam's Shift+Tab
# or AMD's Ctrl+Shift+O.
HOTKEY_CHOICES = (
    "Ctrl+Alt+O",
    "Ctrl+Alt+R",
    "Ctrl+Shift+F9",
    "Ctrl+Alt+F9",
)
DEFAULT_HOTKEY = "Ctrl+Alt+O"

# Mini Mode's own list, for the same reasons. Kept separate
# from HOTKEY_CHOICES so the two shortcuts can never be set to
# the same key — each list only ever offers its own keys, and
# parse_hotkey validates against the list it is given.
MINI_HOTKEY_CHOICES = (
    "Ctrl+Alt+M",
    "Ctrl+Alt+N",
    "Ctrl+Shift+F10",
    "Ctrl+Alt+F10",
)
DEFAULT_MINI_HOTKEY = "Ctrl+Alt+M"

# Virtual-key codes for the keys a hotkey can end with.
_KEY_CODES = {
    "O": 0x4F,
    "R": 0x52,
    "M": 0x4D,
    "N": 0x4E,
    "F9": 0x78,
    "F10": 0x79,
}

_MODIFIERS = {
    "Ctrl": 0x0002,   # MOD_CONTROL
    "Alt": 0x0001,    # MOD_ALT
    "Shift": 0x0004,  # MOD_SHIFT
}


def parse_hotkey(text: str,
                 choices: tuple[str, ...] = HOTKEY_CHOICES,
                 ) -> tuple[int, int] | None:
    """Parse "Ctrl+Alt+O" into (modifiers, virtual-key code).

    Returns None for anything not in ``choices`` (the Settings
    dropdown only ever offers those), so a stale or hand-edited
    config value can never register a random key. The overlay
    validates against HOTKEY_CHOICES, Mini Mode against
    MINI_HOTKEY_CHOICES — the two lists are disjoint, so the
    shortcuts can never be set to the same key.
    """
    if not isinstance(text, str):
        return None
    if text not in choices:
        return None
    parts = [part.strip() for part in text.split("+")]
    if len(parts) < 2 or parts[-1] not in _KEY_CODES:
        return None
    modifiers = 0
    for part in parts[:-1]:
        code = _MODIFIERS.get(part)
        if code is None:
            return None
        modifiers |= code
    if modifiers == 0:
        return None
    return modifiers, _KEY_CODES[parts[-1]]


def is_valid_hotkey(text: str,
                    choices: tuple[str, ...] = HOTKEY_CHOICES) -> bool:
    """True if ``text`` is one of the keys the user may pick."""
    return text in choices


class HotkeyManager:
    """Owns one global hotkey; calls ``callback`` when pressed.

    ``callback`` runs on the hotkey thread, so a tkinter app
    must route it through ``root.after`` (the app's
    ``_on_hotkey`` does exactly that). ``start()`` returns
    (ok, reason): ``(True, None)`` when the key is registered,
    ``(False, reason)`` when it is not available on this
    platform or registration failed. ``stop()`` unregisters it.
    Safe to call on any platform; never raises.

    ``choices`` is the list the key is validated against: the
    overlay's list for the overlay manager, Mini Mode's list
    for the Mini Mode manager. The two lists are disjoint, so a
    manager must never validate against the other's list — the
    Mini Mode manager once used the overlay default here, so
    every Mini Mode key ("Ctrl+Alt+M" and friends) was
    rejected as "not a supported shortcut" and the shortcut
    never registered at all.
    """

    def __init__(self, hotkey: str, callback,
                 hotkey_id: int = 9001,
                 choices: tuple[str, ...] = HOTKEY_CHOICES) -> None:
        self.hotkey = hotkey
        self.callback = callback
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        # Each manager needs its own Win32 hotkey id: the overlay
        # uses 9001, Mini Mode 9002. Two managers sharing one id
        # would unregister each other.
        self._hotkey_id = hotkey_id
        self._choices = choices
        self.registered = False
        self.unavailable_reason: str | None = None

    @property
    def available(self) -> bool:
        """True only on Windows (RegisterHotKey exists there)."""
        return platform.system() == "Windows"

    def start(self) -> tuple[bool, str | None]:
        """Register the hotkey; (True, None) or (False, reason)."""
        if not self.available:
            self.unavailable_reason = (
                "Global hotkeys are only available on Windows — "
                "use the button in the main window instead.")
            return False, self.unavailable_reason
        parsed = parse_hotkey(self.hotkey, self._choices)
        if parsed is None:
            self.unavailable_reason = (
                f"'{self.hotkey}' is not a supported shortcut — "
                "pick one from the Settings list.")
            return False, self.unavailable_reason
        modifiers, vk = parsed
        try:
            user32 = ctypes.windll.user32
            if not user32.RegisterHotKey(None, self._hotkey_id,
                                         modifiers, vk):
                self.unavailable_reason = (
                    f"'{self.hotkey}' is already used by another "
                    "program — pick a different shortcut in Settings.")
                return False, self.unavailable_reason
        except Exception as exc:  # pragma: no cover - Windows only
            self.unavailable_reason = f"Could not register the shortcut: {exc}"
            return False, self.unavailable_reason
        self.registered = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()
        return True, None

    def _listen(self) -> None:  # pragma: no cover - Windows only
        """Wait for WM_HOTKEY messages until stop() is called.

        PeekMessage (not GetMessage) so the loop can notice the
        stop event: GetMessage blocks forever and there is no
        clean way to wake it from another thread. Polling every
        50 ms costs nothing measurable.
        """
        import time

        user32 = ctypes.windll.user32
        msg = ctypes.create_string_buffer(48)
        while not self._stop_event.is_set():
            if user32.PeekMessageW(msg, None, 0, 0, 0x0001):  # PM_REMOVE
                # MSG layout: hwnd(0), message(1), wParam(2), lParam(3).
                # wParam == the hotkey id we registered.
                wparam = ctypes.cast(
                    msg, ctypes.POINTER(ctypes.c_ulonglong))[2]
                if wparam == self._hotkey_id:
                    try:
                        self.callback()
                    except Exception:
                        pass  # a hotkey must never crash the app
            time.sleep(0.05)
        user32.UnregisterHotKey(None, self._hotkey_id)
        self.registered = False

    def stop(self) -> None:
        """Unregister the hotkey (no-op if never started).

        Waits (briefly) for the listener thread to unregister
        the key before returning, so a start() straight after a
        stop() — e.g. changing the shortcut in Settings — can
        never fail with "already used by another program" just
        because the old thread had not run yet. Never called
        from the listener thread itself, so the join cannot
        deadlock; the timeout keeps a stuck thread from hanging
        the UI.
        """
        if not self.registered:
            return
        self._stop_event.set()
        self.registered = False
        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.0)
