"""Update checker tests for Raven Monitor (update_checker.py,
app.py's corner label and the Settings "Updates" group).

The checker asks GitHub for the latest release (one anonymous
request) and shows a small "v2.1.0 available" note in the
far-right corner of the bottom bar when a newer version exists.
The check runs in a background thread at startup, so it can
never block startup or the 1-second tick, and it is silent when
the app is up to date or the network is down — nothing is shown,
nothing raises, nothing slows down. Settings has a "Check for
updates on startup" checkbox (on by default) and a "Check for
updates now" button that reports its result.

Needs a display for the widget part; that part is skipped
without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_update_checker.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error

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
    print(f"  skip — {name} (no display)")


import raven_monitor.app as app_mod  # noqa: E402
import raven_monitor.update_checker as uc  # noqa: E402
from raven_monitor import __version__ as CURRENT  # noqa: E402

# -- headless: version parsing ---------------------------------------------

check("parses a plain version",
      uc.parse_version("2.0.2") == (2, 0, 2))
check("parses a version with the v prefix",
      uc.parse_version("v2.1.0") == (2, 1, 0))
check("parses a short version",
      uc.parse_version("2.1") == (2, 1))
check("ignores surrounding space",
      uc.parse_version("  v2.1.0  ") == (2, 1, 0))
check("empty, bare v and trailing dot are malformed",
      uc.parse_version("") is None
      and uc.parse_version("v") is None
      and uc.parse_version("2.1.") is None)
check("a suffix is malformed",
      uc.parse_version("2.1.0-beta") is None)
check("a non-numeric part is malformed",
      uc.parse_version("2.x.0") is None
      and uc.parse_version("two") is None)
check("a non-string is malformed",
      uc.parse_version(None) is None
      and uc.parse_version(42) is None)

# -- headless: version comparison ------------------------------------------

check("a newer version is newer",
      uc.is_newer("2.1.0", "2.0.2") is True)
check("the same version is not newer",
      uc.is_newer("2.0.2", "2.0.2") is False)
check("an older version is not newer",
      uc.is_newer("2.0.1", "2.0.2") is False)
check("a major bump is newer",
      uc.is_newer("3.0.0", "2.9.9") is True)
check("2.1 and 2.1.0 count as the same version",
      uc.is_newer("2.1", "2.1.0") is False
      and uc.is_newer("2.1.0", "2.1") is False)
check("a malformed version is never newer",
      uc.is_newer("garbage", "2.0.2") is False
      and uc.is_newer("2.1.0", "garbage") is False)

# -- headless: fetching the latest release ---------------------------------

class _FakeResponse:
    """A urlopen result: a context manager with .read()."""

    def __init__(self, payload):
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self._payload


def _fake_urlopen(payload=None, error=None):
    """A urlopen fake that records its calls."""
    calls = []

    def _open(request, timeout=None):
        calls.append((request, timeout))
        if error is not None:
            raise error
        return _FakeResponse(payload)

    _open.calls = calls
    return _open


def _tag_payload(tag):
    return json.dumps({"tag_name": tag}).encode("utf-8")


_fake = _fake_urlopen(_tag_payload("v2.1.0"))
check("fetch returns the latest version without the v",
      uc.fetch_latest_version(urlopen=_fake) == "2.1.0")
check("fetch asks the releases/latest API with a User-Agent"
      " and a 5 second timeout",
      _fake.calls[0][0].full_url == uc.LATEST_RELEASE_URL
      and _fake.calls[0][0].get_header("User-agent") == "RavenMonitor"
      and _fake.calls[0][1] == 5)
check("fetch returns None for a malformed tag",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(_tag_payload("garbage"))) is None)
check("fetch returns None with no tag in the response",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(json.dumps({}).encode())) is None)
check("fetch returns None for a non-dict response",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(json.dumps([1, 2]).encode())) is None)
check("fetch returns None on a network error",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(
              error=urllib.error.URLError("no network"))) is None)
check("fetch returns None on an HTTP error",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(error=urllib.error.HTTPError(
              "https://example.invalid", 500, "boom", {}, None)))
      is None)
check("fetch returns None on a timeout",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(error=TimeoutError("slow"))) is None)
check("fetch returns None on bad JSON",
      uc.fetch_latest_version(
          urlopen=_fake_urlopen(b"this is not json")) is None)

# -- headless: the whole check ----------------------------------------------

check("check returns the newer version when one exists",
      uc.check_for_update("2.0.2",
                          urlopen=_fake_urlopen(_tag_payload("v9.9.9")))
      == "9.9.9")
check("check returns None when up to date",
      uc.check_for_update("2.1.0",
                          urlopen=_fake_urlopen(_tag_payload("v2.1.0")))
      is None)
check("check returns None when the latest is older",
      uc.check_for_update("2.1.0",
                          urlopen=_fake_urlopen(_tag_payload("v2.0.2")))
      is None)
check("check returns None when the fetch fails",
      uc.check_for_update("2.0.2",
                          urlopen=_fake_urlopen(
                              error=urllib.error.URLError("offline")))
      is None)

# -- display: the corner label and the Settings group ------------------------

_DISPLAY_CHECKS = [
    "startup check shows the corner label with the new version",
    "corner label sits at the far right of the bottom bar",
    "corner label is in the accent colour",
    "clicking the corner label opens the releases page",
    "hiding the corner label removes it",
    "settings window has the update checkbox",
    "unchecking the setting saves it and hides the label",
    "re-checking the setting saves it and shows the label again",
    "settings window has a manual check button",
    "manual check reports a newer version",
    "manual check reports up to date",
    "manual check reports a failed check honestly",
    "manual check shows the corner label for a newer version",
    "a theme switch keeps the corner label",
    "settings restored to their previous values",
    "no corner label when up to date at startup",
    "no corner label and no error when the check fails at startup",
    "the app stays alive when the check fails at startup",
    "no check runs at startup when the setting is off",
]

try:
    import tkinter as tk  # noqa: E402
    _probe = tk.Tk()
    _probe.withdraw()
    _probe.destroy()
    _have_display = True
except Exception:
    _have_display = False

if not _have_display:
    for _name in _DISPLAY_CHECKS:
        skip(_name)
else:
    import webbrowser  # noqa: E402

    def _pump_until(root, condition, timeout=5.0):
        """Pump the event loop until condition() or the timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root.update()
            root.update_idletasks()
            if condition():
                return True
            time.sleep(0.02)
        root.update()
        root.update_idletasks()
        return condition()

    def _make_app(fetch):
        """A live app with the network call faked.

        The app's startup check runs in __init__, so the fake
        must be installed before the app is built.
        """
        app_mod.fetch_latest_version = fetch
        root = tk.Tk()
        root.withdraw()
        root.geometry("1400x980")
        app = app_mod.RavenMonitorApp(root)
        return root, app

    def _walk(widget, found):
        for child in widget.winfo_children():
            found.append(child)
            _walk(child, found)

    def _find_button(window, text):
        found = []
        _walk(window, found)
        for widget in found:
            if (widget.winfo_class() == "Button"
                    and str(widget.cget("text")) == text):
                return widget
        return None

    def _find_checkbutton(window, text):
        found = []
        _walk(window, found)
        for widget in found:
            if (widget.winfo_class() == "Checkbutton"
                    and str(widget.cget("text")) == text):
                return widget
        return None

    # -- startup: a newer version shows the corner label -------------------
    # A fetch that returns None stands for every failure mode:
    # the real fetch_latest_version never raises, it returns
    # None on offline / timeout / bad response.
    _root_a, _app_a = _make_app(lambda: "9.9.9")
    _root_a.update()
    _pump_until(_root_a, lambda: _app_a._update_label.winfo_manager()
                == "pack")
    _label = _app_a._update_label
    check("startup check shows the corner label with the new version",
          _app_a._update_available_version == "9.9.9"
          and str(_label.cget("text")) == "v9.9.9 available")
    check("corner label sits at the far right of the bottom bar",
          _label.pack_info()["side"] == "right")
    check("corner label is in the accent colour",
          str(_label.cget("fg")) == app_mod.ACCENT)
    _opened = []
    _real_open = webbrowser.open
    webbrowser.open = lambda url: _opened.append(url)
    try:
        # The window must be mapped for generated events to
        # dispatch (the root is withdrawn for the rest of this
        # file), so deiconify it for this step.
        _root_a.deiconify()
        _root_a.update()
        _root_a.update_idletasks()
        _label.event_generate("<Button-1>")
        _root_a.update()
        _root_a.update_idletasks()
    finally:
        webbrowser.open = _real_open
    check("clicking the corner label opens the releases page",
          _opened == [uc.RELEASES_PAGE_URL])
    _app_a._hide_update_label()
    _root_a.update()
    check("hiding the corner label removes it",
          _label.winfo_manager() == ""
          and _app_a._update_available_version is None)

    # -- Settings: the checkbox and the manual check -----------------------
    _saved_settings = dict(_app_a._settings)
    _app_a._show_settings()
    _root_a.update()
    _root_a.update_idletasks()
    _win = _app_a._settings_window
    _cb = _find_checkbutton(_win, "Check for updates on startup")
    check("settings window has the update checkbox",
          _cb is not None)
    _cb.invoke()
    _root_a.update()
    _root_a.update_idletasks()
    check("unchecking the setting saves it and hides the label",
          _app_a._settings.get("check_updates") is False
          and _app_a._update_label.winfo_manager() == "")
    _cb.invoke()
    _pump_until(_root_a, lambda: _app_a._update_label.winfo_manager()
                == "pack")
    check("re-checking the setting saves it and shows the label again",
          _app_a._settings.get("check_updates") is True
          and _app_a._update_available_version == "9.9.9")
    _btn = _find_button(_win, "Check for updates now")
    check("settings window has a manual check button",
          _btn is not None)
    _status = _app_a._update_status_var
    app_mod.fetch_latest_version = lambda: "9.9.9"
    _btn.invoke()
    _pump_until(_root_a, lambda: "available" in _status.get())
    check("manual check reports a newer version",
          "9.9.9" in _status.get()
          and "available" in _status.get())
    _app_a._hide_update_label()
    app_mod.fetch_latest_version = lambda: CURRENT
    _btn.invoke()
    _pump_until(_root_a, lambda: "up to date" in _status.get())
    check("manual check reports up to date",
          _status.get() == f"You're up to date (version {CURRENT}).")
    app_mod.fetch_latest_version = lambda: None
    _btn.invoke()
    _pump_until(_root_a, lambda: "Could not check" in _status.get())
    check("manual check reports a failed check honestly",
          _status.get() == "Could not check for updates — "
          "are you online?")
    app_mod.fetch_latest_version = lambda: "9.9.9"
    _btn.invoke()
    _pump_until(_root_a, lambda: _app_a._update_label.winfo_manager()
                == "pack")
    check("manual check shows the corner label for a newer version",
          _app_a._update_available_version == "9.9.9"
          and str(_app_a._update_label.cget("text"))
          == "v9.9.9 available")

    # -- a theme switch keeps the corner label ------------------------------
    _win.destroy()
    _root_a.update()
    _app_a._apply_theme("Emerald")
    _root_a.update()
    _root_a.update_idletasks()
    _kept = (_app_a._update_label.winfo_manager() == "pack"
             and str(_app_a._update_label.cget("text"))
             == "v9.9.9 available")
    _app_a._apply_theme("Graphite")
    _root_a.update()
    _root_a.update_idletasks()
    check("a theme switch keeps the corner label",
          _kept
          and _app_a._update_label.winfo_manager() == "pack"
          and str(_app_a._update_label.cget("text"))
          == "v9.9.9 available")
    # Leave the settings as they were found.
    _app_a._settings.update(_saved_settings)
    _app_a._save_config()
    check("settings restored to their previous values",
          _app_a._settings.get("check_updates")
          == _saved_settings.get("check_updates")
          and _app_a._settings.get("theme")
          == _saved_settings.get("theme"))
    _root_a.destroy()

    # -- startup: up to date shows nothing ----------------------------------
    _root_b, _app_b = _make_app(lambda: CURRENT)
    _pump_until(_root_b, lambda: True, timeout=1.0)
    _root_b.update()
    check("no corner label when up to date at startup",
          _app_b._update_label.winfo_manager() == ""
          and _app_b._update_available_version is None)
    _root_b.destroy()

    # -- startup: a failed check shows nothing and breaks nothing -----------
    _root_c, _app_c = _make_app(lambda: None)
    _pump_until(_root_c, lambda: True, timeout=1.0)
    _root_c.update()
    check("no corner label and no error when the check fails at startup",
          _app_c._update_label.winfo_manager() == ""
          and _app_c._update_available_version is None)
    check("the app stays alive when the check fails at startup",
          _app_c.root.winfo_exists()
          and _app_c._status_var.get().startswith("● LIVE"))
    _root_c.destroy()

    # -- startup: the check does not run when the setting is off ------------
    from raven_monitor.settings import (  # noqa: E402
        default_config_path, load_config)
    _config_path = default_config_path()
    _config_bytes = open(_config_path, "rb").read()
    try:
        _config = load_config(_config_path)
        _config["settings"]["check_updates"] = False
        with open(_config_path, "w", encoding="utf-8") as _fh:
            json.dump({"visible": _config["visible"],
                       "settings": _config["settings"]}, _fh, indent=2)
        _calls = []
        _root_d, _app_d = _make_app(lambda: _calls.append(1) or "9.9.9")
        _pump_until(_root_d, lambda: True, timeout=1.0)
        _root_d.update()
        check("no check runs at startup when the setting is off",
              _calls == []
              and _app_d._update_label.winfo_manager() == "")
        _root_d.destroy()
    finally:
        open(_config_path, "wb").write(_config_bytes)

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
