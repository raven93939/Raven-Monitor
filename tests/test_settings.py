"""Headless tests for Raven Monitor feature settings (settings.py).

Covers load/save of config.json with the new "settings" section,
and backward compatibility with old config files that only have
a "visible" section. No tkinter — run with:

    python3 tests/test_settings.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.alerts import (
    AlertRule,
    Condition,
    default_alert_rules,
)
from raven_monitor.settings import (
    chart_window_seconds,
    default_settings,
    load_alert_rules,
    load_config,
    load_settings,
    load_visibility,
    normalise_settings,
    save_alert_rules,
    save_config,
    save_settings,
    save_visibility,
    settings_for_platform,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def main():
    # -- defaults ------------------------------------------------------
    defaults = default_settings()
    check("alerts on by default", defaults["alerts_enabled"] is True)
    check("chart window defaults to 1 minute",
          defaults["chart_window"] == "1 minute")
    check("tray off by default", defaults["tray_enabled"] is False)
    check("game prompt on by default",
          defaults["game_prompt_enabled"] is True)
    check("recording on by default", defaults["record_sessions"] is True)
    check("summary popup on by default",
          defaults["show_session_summary"] is True)
    check("advisor on by default", defaults["advisor_enabled"] is True)
    check("theme defaults to Graphite",
          defaults["theme"] == "Graphite")
    check("auto-start off by default",
          defaults["auto_start"] is False)
    check("mini click-through off by default",
          defaults["mini_click_through"] is False)
    check("mini auto-show off by default",
          defaults["mini_auto_show"] is False)
    check("mini corner defaults to where it was dragged",
          defaults["mini_corner"] == "Where I dragged it")

    # -- platform filtering --------------------------------------------
    keys = [entry["key"] for entry in settings_for_platform()]
    check("game prompt hidden on Linux",
          "game_prompt_enabled" not in keys)
    check("alerts present on Linux", "alerts_enabled" in keys)
    check("tray present on Linux", "tray_enabled" in keys)
    check("theme offered on Linux", "theme" in keys)
    check("auto-start offered on Linux", "auto_start" in keys)
    check("mini corner offered on Linux", "mini_corner" in keys)
    check("mini click-through hidden on Linux",
          "mini_click_through" not in keys)
    check("mini auto-show hidden on Linux (FPS is Windows-only)",
          "mini_auto_show" not in keys)

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "config.json")

        # -- missing file: everything default -------------------------
        config = load_config(path)
        check("missing file: defaults for settings",
              config["settings"] == defaults)
        check("missing file: all visible",
              all(config["visible"].values()))

        # -- old config (visible only): settings default, view kept ---
        write(path, json.dumps({"visible": {"cpu": False, "gpu": True}}))
        config = load_config(path)
        check("old config: settings fall back to defaults",
              config["settings"] == defaults)
        check("old config: saved visibility is kept",
              config["visible"]["cpu"] is False
              and config["visible"]["gpu"] is True)

        # -- corrupt file: everything default, no crash ----------------
        write(path, "{not json")
        config = load_config(path)
        check("corrupt file: settings default",
              config["settings"] == defaults)
        check("corrupt file: visibility default",
              all(config["visible"].values()))

        # -- non-dict file: everything default -------------------------
        write(path, "[1, 2, 3]")
        check("non-dict file: settings default",
              load_settings(path) == defaults)

        # -- normalise: unknown keys, wrong types, clamping ------------
        check("unknown keys ignored",
              normalise_settings(
                  {"settings": {"nope": True}}) == defaults)
        dirty = normalise_settings({"settings": {
            "alerts_enabled": "yes",  # wrong type: default kept
            "chart_window": "a week",  # not listed: default kept
            "tray_enabled": True,
        }})
        check("string bool ignored, default kept",
              dirty["alerts_enabled"] is True)
        check("unlisted chart window falls back to the default",
              dirty["chart_window"] == "1 minute")
        check("valid bool stored", dirty["tray_enabled"] is True)
        check("a listed chart window is kept",
              normalise_settings(
                  {"settings": {"chart_window": "30 minutes"}}
              )["chart_window"] == "30 minutes")
        check("a listed theme is kept",
              normalise_settings(
                  {"settings": {"theme": "Violet"}}
              )["theme"] == "Violet")
        check("an unlisted theme falls back to Graphite",
              normalise_settings(
                  {"settings": {"theme": "Neon"}}
              )["theme"] == "Graphite")
        check("a listed mini corner is kept",
              normalise_settings(
                  {"settings": {"mini_corner": "Top-right"}}
              )["mini_corner"] == "Top-right")
        check("an unlisted mini corner falls back to dragged",
              normalise_settings(
                  {"settings": {"mini_corner": "Middle"}}
              )["mini_corner"] == "Where I dragged it")
        check("auto-start bool is stored",
              normalise_settings(
                  {"settings": {"auto_start": True}}
              )["auto_start"] is True)
        check("non-dict settings fall back to defaults",
              normalise_settings({"settings": "nope"}) == defaults)
        check("non-dict input falls back to defaults",
              normalise_settings("nope") == defaults)

        # -- round-trip: settings and visibility survive together ------
        visibility = load_visibility(path)
        visibility["cpu"] = False
        settings = default_settings()
        settings["tray_enabled"] = True
        settings["chart_window"] = "30 minutes"
        check("save_config succeeds",
              save_config(visibility, settings, path) is True)
        config = load_config(path)
        check("round-trip: visibility kept",
              config["visible"]["cpu"] is False)
        check("round-trip: tray setting kept",
              config["settings"]["tray_enabled"] is True)
        check("round-trip: chart window kept",
              config["settings"]["chart_window"] == "30 minutes")

        # -- save_visibility must not wipe settings --------------------
        visibility["ram"] = False
        check("save_visibility succeeds",
              save_visibility(visibility, path) is True)
        config = load_config(path)
        check("save_visibility keeps the tray setting",
              config["settings"]["tray_enabled"] is True)
        check("save_visibility keeps the chart window",
              config["settings"]["chart_window"] == "30 minutes")
        check("save_visibility stores the new visibility",
              config["visible"]["ram"] is False)

        # -- overlay settings: defaults and choice validation ------------
        defaults = default_settings()
        check("overlay is on by default",
              defaults["overlay_enabled"] is True)
        check("overlay shortcut is on by default",
              defaults["overlay_hotkey_enabled"] is True)
        check("default overlay shortcut is Ctrl+Alt+O",
              defaults["overlay_hotkey"] == "Ctrl+Alt+O")
        check("a listed shortcut is kept",
              normalise_settings(
                  {"settings": {"overlay_hotkey": "Ctrl+Alt+R"}}
              )["overlay_hotkey"] == "Ctrl+Alt+R")
        check("a shortcut that is not listed falls back to the default",
              normalise_settings(
                  {"settings": {"overlay_hotkey": "Ctrl+Shift+O"}}
              )["overlay_hotkey"] == "Ctrl+Alt+O")
        check("a non-string shortcut falls back to the default",
              normalise_settings(
                  {"settings": {"overlay_hotkey": 42}}
              )["overlay_hotkey"] == "Ctrl+Alt+O")
        check("old configs without overlay settings get the defaults",
              normalise_settings({"settings": {}})["overlay_enabled"]
              is True
              and normalise_settings(
                  {"settings": {}})["overlay_hotkey"] == "Ctrl+Alt+O")

        # -- overlay layout section: round-trip and preservation --------
        overlay = {"geometry": "400x300+50+50",
                   "boxes": [{"metric": "gpu_temp", "x": 0, "y": 0}]}
        check("save_config with an overlay layout succeeds",
              save_config(visibility, settings, path, overlay=overlay)
              is True)
        config = load_config(path)
        check("round-trip: overlay layout kept",
              config["overlay"] == overlay)
        check("round-trip: settings still kept",
              config["settings"]["tray_enabled"] is True)
        # Saving visibility or settings must not wipe the layout.
        check("save_visibility keeps the overlay layout",
              save_visibility(visibility, path) is True
              and load_config(path)["overlay"] == overlay)
        check("save_settings keeps the overlay layout",
              save_settings(settings, path) is True
              and load_config(path)["overlay"] == overlay)
        # An old config with no overlay section loads fine.
        write(path, json.dumps({"visible": {"cpu": True}}))
        config = load_config(path)
        check("old config without an overlay section loads",
              config["overlay"] is None)
        check("old config still gets overlay setting defaults",
              config["settings"]["overlay_enabled"] is True)

        # -- alert rules: defaults, migration, round-trip --------------
        # A config with no rules gets the two built-in rules, with
        # the old temperature-alert thresholds (85 / 90 °C).
        write(path, json.dumps({"visible": {"cpu": True}}))
        rules = load_alert_rules(path)
        check("missing rules fall back to the two built-ins",
              len(rules) == 2
              and rules[0].id == "gpu_hot"
              and rules[1].id == "cpu_hot")
        check("built-in GPU rule is 85C",
              rules[0].conditions[0].threshold == 85.0)
        check("built-in CPU rule is 90C",
              rules[1].conditions[0].threshold == 90.0)
        check("built-in rules latch",
              all(rule.latching for rule in rules))
        # An old config that still has the threshold numbers
        # carries them into the built-in rules — updating never
        # silently changes a user's alert levels.
        write(path, json.dumps({"settings": {
            "alert_gpu_temp_c": 80, "alert_cpu_temp_c": 95}}))
        rules = load_alert_rules(path)
        check("old thresholds migrate into the built-in rules",
              rules[0].conditions[0].threshold == 80.0
              and rules[1].conditions[0].threshold == 95.0)
        # A hand-edited threshold outside the old range is clamped.
        write(path, json.dumps({"settings": {
            "alert_gpu_temp_c": 200, "alert_cpu_temp_c": 5}}))
        rules = load_alert_rules(path)
        check("migrated thresholds are clamped to 40–110C",
              rules[0].conditions[0].threshold == 110.0
              and rules[1].conditions[0].threshold == 40.0)
        # A multi-condition rule round-trips through save/load,
        # including latching and the tray action.
        custom = AlertRule(
            id="rule-test1", name="Hot and busy", combine="all",
            conditions=[Condition("gpu_temp", "above", 80.0),
                        Condition("gpu_util", "above", 90.0)],
            sustain_seconds=15.0, latching=False,
            enabled=True, tray_action=True)
        check("save_alert_rules succeeds",
              save_alert_rules([custom] + default_alert_rules(), path)
              is True)
        rules = load_alert_rules(path)
        check("round-trip: three rules kept",
              len(rules) == 3)
        check("round-trip: custom rule kept its conditions",
              rules[0].name == "Hot and busy"
              and len(rules[0].conditions) == 2
              and rules[0].conditions[1].sensor == "gpu_util")
        check("round-trip: non-latching and tray kept",
              rules[0].latching is False
              and rules[0].tray_action is True)
        check("round-trip: sustain kept",
              rules[0].sustain_seconds == 15.0)
        # Saving visibility or settings must not wipe the rules.
        check("save_visibility keeps the rules",
              save_visibility(visibility, path) is True
              and len(load_alert_rules(path)) == 3)
        check("save_settings keeps the rules",
              save_settings(settings, path) is True
              and len(load_alert_rules(path)) == 3)
        # A deliberately empty rule list stays empty — it is not
        # resurrected as the defaults on the next load.
        check("save_alert_rules([]) succeeds",
              save_alert_rules([], path) is True)
        check("an empty rule list loads as empty",
              load_alert_rules(path) == [])
        # Broken rule entries are dropped, not kept as rules that
        # can never fire (or fire on nothing).
        write(path, json.dumps({"alert_rules": [
            {"name": "Broken", "conditions": []},
            {"name": "Bad sensor", "conditions": [
                {"sensor": "nope", "direction": "above",
                 "threshold": 50}]},
            {"name": "Good", "conditions": [
                {"sensor": "ram", "direction": "above",
                 "threshold": 90}]},
        ]}))
        rules = load_alert_rules(path)
        check("broken rule entries are dropped",
              len(rules) == 1 and rules[0].name == "Good")

        # -- chart window labels ----------------------------------------
        check("chart window '1 minute' is 60s",
              chart_window_seconds("1 minute") == 60)
        check("chart window '5 minutes' is 300s",
              chart_window_seconds("5 minutes") == 300)
        check("chart window '30 minutes' is 1800s",
              chart_window_seconds("30 minutes") == 1800)
        check("unknown chart window falls back to 60s",
              chart_window_seconds("a week") == 60)

    # -- the 0.1% Low card is toggleable on Windows (v1.3.2) ------------
    # FPS_CARD_KEYS listed fps_low01, and app.py builds the card,
    # but CARD_ITEMS never included it — so on Windows the card
    # had no Customise-view checkbox and could never be hidden.
    # The toggle lists are built at import time, so reload the
    # module with platform.system() faked to Windows, then put
    # it back (this process is Linux; the reload is restored).
    import importlib
    import platform
    import raven_monitor.settings as _settings_module
    _real_system = platform.system
    try:
        platform.system = lambda: "Windows"
        _win_settings = importlib.reload(_settings_module)
        check("Windows: 0.1% Low FPS card is in CARD_KEYS",
              "fps_low01" in _win_settings.CARD_KEYS)
        check("Windows: 0.1% Low FPS card is toggleable (in ALL_KEYS)",
              "fps_low01" in _win_settings.ALL_KEYS)
        check("Windows: every FPS card key is toggleable",
              all(key in _win_settings.CARD_KEYS
                  for key in _win_settings.FPS_CARD_KEYS))
    finally:
        platform.system = _real_system
        importlib.reload(_settings_module)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
