"""Auto-start tests for Raven Monitor (autostart.py).

The Linux path is fully testable here: enabling writes
~/.config/autostart/raven-monitor.desktop with the right
Exec line, disabling removes it, and toggling twice is
idempotent. The tests run against a fake HOME so they never
touch the real one. The Windows registry path cannot be
tested on this Linux VM (there is no registry here) — it is
skipped, and the report says so.

Run from the project root; every check is a plain assert.
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile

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
    print(f"  skip — {name} (not testable here)")


import raven_monitor.autostart as autostart_mod  # noqa: E402


def main():
    if platform.system() == "Windows":
        skip("Linux .desktop file: not applicable on Windows")
        skip("Windows registry: needs a real Windows machine")
        print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
        sys.exit(0 if PASSED > 0 else 1)

    check("target command runs this copy (main.py) when not frozen",
          "main.py" in autostart_mod._target_command())
    check("desktop file name is raven-monitor.desktop",
          autostart_mod.DESKTOP_FILENAME == "raven-monitor.desktop")

    with tempfile.TemporaryDirectory() as home:
        old_home = os.environ.get("HOME")
        os.environ["HOME"] = home
        try:
            check("auto-start is off with no desktop file",
                  autostart_mod.autostart_enabled() is False)
            check("enabling writes the desktop file",
                  autostart_mod.set_autostart(True) is True
                  and os.path.isfile(autostart_mod._desktop_path()))
            contents = open(autostart_mod._desktop_path(),
                            encoding="utf-8").read()
            check("desktop file is a valid autostart entry",
                  "[Desktop Entry]" in contents
                  and "Type=Application" in contents
                  and "Name=Raven Monitor" in contents
                  and "X-GNOME-Autostart-enabled=true" in contents)
            check("desktop Exec line starts this copy",
                  f"Exec={autostart_mod._target_command()}" in contents)
            check("desktop file does not open a terminal",
                  "Terminal=false" in contents)
            check("auto-start reads back as on",
                  autostart_mod.autostart_enabled() is True)
            check("enabling twice is idempotent (same file)",
                  autostart_mod.set_autostart(True) is True
                  and open(autostart_mod._desktop_path(),
                           encoding="utf-8").read() == contents)
            check("disabling removes the desktop file",
                  autostart_mod.set_autostart(False) is True
                  and not os.path.exists(autostart_mod._desktop_path()))
            check("auto-start reads back as off",
                  autostart_mod.autostart_enabled() is False)
            check("disabling twice is a no-op, not an error",
                  autostart_mod.set_autostart(False) is True)
        finally:
            if old_home is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old_home


if __name__ == "__main__":
    main()
    print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
    sys.exit(0 if PASSED > 0 else 1)
