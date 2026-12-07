"""Headless tests for the system tray (tray.py).

Covers the graceful fallback when the optional pystray backend
is unavailable, and — with a fake pystray module injected — the
real wiring: Show / Quit menu items, start/stop, and the
once-only notification. No real tray is needed. Run with:

    python3 tests/test_tray.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


class FakeMenuItem:
    def __init__(self, text, action):
        self.text = text
        self.action = action


class FakeMenu(list):
    def __init__(self, *items):
        super().__init__(items)


class FakeIcon:
    instances = []

    def __init__(self, name, icon, title, menu):
        self.name = name
        self.icon = icon
        self.title = title
        self.menu = menu
        self.detached = False
        self.stopped = False
        self.notified = []
        FakeIcon.instances.append(self)

    def run_detached(self):
        self.detached = True

    def stop(self):
        self.stopped = True

    def notify(self, message, title):
        self.notified.append((title, message))


class FakePystray:
    Menu = FakeMenu
    MenuItem = FakeMenuItem
    Icon = FakeIcon


def main():
    # -- no backend here: everything degrades, nothing raises ---------
    # pystray is an optional dependency and it *is* installed in
    # the test venv, so "no backend" has to be forced: putting
    # None in sys.modules makes `import pystray` raise
    # ImportError inside tray.py, which then sets _pystray to
    # None — the same code path as pystray being absent.
    sys.modules["pystray"] = None
    import raven_monitor.tray as tray
    importlib.reload(tray)

    check("tray not available without pystray",
          tray.tray_available() is False)
    calls = []
    controller = tray.TrayController(
        lambda delay, fn: fn(), lambda: calls.append("show"),
        lambda: calls.append("quit"))
    check("controller starts not-running", controller.running is False)
    check("start() is False without a backend",
          controller.start() is False)
    check("still not running", controller.running is False)
    check("stop() on a dead controller is safe",
          controller.stop() is None)
    check("notify on a dead controller is safe",
          controller.notify_once("t", "m") is None)
    check("notify() on a dead controller is safe",
          controller.notify("t", "m") is None)

    # -- icon image draws without a backend ------------------------------
    image = tray.make_icon_image()
    check("tray icon image is 64x64", image.size == (64, 64))
    check("small icon image works too",
          tray.make_icon_image(32).size == (32, 32))

    # -- fake backend: the real wiring ------------------------------------
    sys.modules["pystray"] = FakePystray()
    importlib.reload(tray)
    try:
        check("tray available with the fake backend",
              tray.tray_available() is True)
        shown, quit_ = [], []
        controller = tray.TrayController(
            lambda delay, fn: fn(), lambda: shown.append(True),
            lambda: quit_.append(True))
        check("start() is True with a backend",
              controller.start() is True)
        check("controller is running", controller.running is True)
        icon = FakeIcon.instances[-1]
        check("icon ran detached", icon.detached is True)
        check("menu has Show and Quit",
              [item.text for item in icon.menu] == ["Show", "Quit"])
        icon.menu[0].action()
        check("Show calls back on the UI thread", shown == [True])
        icon.menu[1].action()
        check("Quit calls back on the UI thread", quit_ == [True])
        controller.notify_once("Raven Monitor", "Still running")
        controller.notify_once("Raven Monitor", "Still running")
        check("notify fires exactly once",
              icon.notified == [("Raven Monitor", "Still running")])
        # notify() is the per-alert balloon: it may fire every
        # time, unlike notify_once.
        controller.notify("Raven Monitor — alert", "GPU too hot")
        controller.notify("Raven Monitor — alert", "GPU too hot")
        check("notify() fires every time",
              icon.notified[-2:] == [
                  ("Raven Monitor — alert", "GPU too hot"),
                  ("Raven Monitor — alert", "GPU too hot")])
        check("second start() is a no-op success",
              controller.start() is True)
        controller.stop()
        check("stop() ends it", controller.running is False)
        check("icon was stopped", icon.stopped is True)
    finally:
        del sys.modules["pystray"]
        importlib.reload(tray)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
