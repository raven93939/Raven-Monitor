"""Raven Monitor — start when the PC starts (optional).

One setting, two platform mechanisms, no admin rights
needed for either:

- Windows: a per-user entry in the HKCU Run key
  (``Software\\Microsoft\\Windows\\CurrentVersion\\Run``),
  pointing at the frozen exe when frozen, or at
  ``pythonw.exe main.py`` when run from source (pythonw so
  no console window pops up at login).
- Linux: a ``raven-monitor.desktop`` file in
  ``~/.config/autostart/``, with the same target as its Exec
  line (the frozen binary when frozen, else the interpreter
  plus main.py).

Both directions are reversible and idempotent: turning it
on twice writes the same entry, turning it off removes it,
and turning it off when there is nothing there is a no-op.
Nothing here ever raises — failures return False so the
Settings checkbox can revert and say why.

The Windows registry path cannot be tested on this Linux
VM (there is no registry here); it is implemented against
the documented winreg API and the Linux path is fully
tested in tests/test_autostart.py.
"""

from __future__ import annotations

import os
import platform
import sys

APP_NAME = "Raven Monitor"
RUN_VALUE_NAME = "Raven Monitor"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
DESKTOP_FILENAME = "raven-monitor.desktop"


def _is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _target_command() -> str:
    """Command line that starts this copy of the app, quoted.

    Frozen: the exe itself. From source: the interpreter
    (pythonw on Windows, so no console window) plus main.py.
    """
    if _is_frozen():
        return f'"{os.path.abspath(sys.executable)}"'
    main_py = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "main.py")
    exe = sys.executable
    if platform.system() == "Windows":
        # pythonw.exe lives next to python.exe and runs without
        # a console window — the right interpreter for a login
        # entry. Fall back to python.exe when it is not there.
        candidate = os.path.join(
            os.path.dirname(exe), "pythonw.exe")
        if os.path.isfile(candidate):
            exe = candidate
    return f'"{exe}" "{main_py}"'


def _autostart_dir() -> str:
    """``~/.config/autostart`` (Linux)."""
    return os.path.join(os.path.expanduser("~"), ".config", "autostart")


def _desktop_path() -> str:
    return os.path.join(_autostart_dir(), DESKTOP_FILENAME)


def _desktop_contents() -> str:
    """The .desktop file, in full."""
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={APP_NAME}\n"
        f"Exec={_target_command()}\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        f"Comment={APP_NAME} — real-time PC hardware monitor\n"
    )


def autostart_enabled() -> bool:
    """True when an auto-start entry exists for this app."""
    if platform.system() == "Windows":
        try:
            import winreg
        except ImportError:
            return False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY,
                                0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, RUN_VALUE_NAME)
        except OSError:
            return False
        return True
    return os.path.isfile(_desktop_path())


def set_autostart(enabled: bool) -> bool:
    """Create or remove the auto-start entry. False on failure."""
    if platform.system() == "Windows":
        try:
            import winreg
        except ImportError:
            return False
        try:
            if enabled:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY,
                                    0, winreg.KEY_SET_VALUE) as key:
                    winreg.SetValueEx(key, RUN_VALUE_NAME, 0,
                                      winreg.REG_SZ, _target_command())
            else:
                try:
                    with winreg.OpenKey(
                            winreg.HKEY_CURRENT_USER, RUN_KEY,
                            0, winreg.KEY_SET_VALUE) as key:
                        winreg.DeleteValue(key, RUN_VALUE_NAME)
                except FileNotFoundError:
                    pass  # already gone — that is the goal
        except OSError:
            return False
        return True
    try:
        if enabled:
            os.makedirs(_autostart_dir(), exist_ok=True)
            with open(_desktop_path(), "w", encoding="utf-8") as fh:
                fh.write(_desktop_contents())
        else:
            try:
                os.remove(_desktop_path())
            except FileNotFoundError:
                pass  # already gone — that is the goal
    except OSError:
        return False
    return True
