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

from raven_monitor.settings import (
    default_settings,
    load_config,
    load_settings,
    load_visibility,
    normalise_settings,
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
    check("GPU alert default is 85C", defaults["alert_gpu_temp_c"] == 85)
    check("CPU alert default is 90C", defaults["alert_cpu_temp_c"] == 90)
    check("tray off by default", defaults["tray_enabled"] is False)
    check("game prompt on by default",
          defaults["game_prompt_enabled"] is True)
    check("recording on by default", defaults["record_sessions"] is True)
    check("summary popup on by default",
          defaults["show_session_summary"] is True)
    check("advisor on by default", defaults["advisor_enabled"] is True)

    # -- platform filtering --------------------------------------------
    keys = [entry["key"] for entry in settings_for_platform()]
    check("game prompt hidden on Linux",
          "game_prompt_enabled" not in keys)
    check("alerts present on Linux", "alerts_enabled" in keys)
    check("tray present on Linux", "tray_enabled" in keys)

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
            "alert_gpu_temp_c": 200,  # clamped to max
            "alert_cpu_temp_c": 5,    # clamped to min
            "tray_enabled": True,
        }})
        check("string bool ignored, default kept",
              dirty["alerts_enabled"] is True)
        check("GPU threshold clamped to 110",
              dirty["alert_gpu_temp_c"] == 110)
        check("CPU threshold clamped to 40",
              dirty["alert_cpu_temp_c"] == 40)
        check("valid bool stored", dirty["tray_enabled"] is True)
        check("non-dict settings fall back to defaults",
              normalise_settings({"settings": "nope"}) == defaults)
        check("non-dict input falls back to defaults",
              normalise_settings("nope") == defaults)

        # -- round-trip: settings and visibility survive together ------
        visibility = load_visibility(path)
        visibility["cpu"] = False
        settings = default_settings()
        settings["tray_enabled"] = True
        settings["alert_gpu_temp_c"] = 80
        check("save_config succeeds",
              save_config(visibility, settings, path) is True)
        config = load_config(path)
        check("round-trip: visibility kept",
              config["visible"]["cpu"] is False)
        check("round-trip: tray setting kept",
              config["settings"]["tray_enabled"] is True)
        check("round-trip: threshold kept",
              config["settings"]["alert_gpu_temp_c"] == 80)

        # -- save_visibility must not wipe settings --------------------
        visibility["ram"] = False
        check("save_visibility succeeds",
              save_visibility(visibility, path) is True)
        config = load_config(path)
        check("save_visibility keeps the tray setting",
              config["settings"]["tray_enabled"] is True)
        check("save_visibility keeps the threshold",
              config["settings"]["alert_gpu_temp_c"] == 80)
        check("save_visibility stores the new visibility",
              config["visible"]["ram"] is False)

        # -- save_settings must not wipe visibility --------------------
        settings["advisor_enabled"] = False
        check("save_settings succeeds",
              save_settings(settings, path) is True)
        config = load_config(path)
        check("save_settings keeps visibility",
              config["visible"]["ram"] is False
              and config["visible"]["cpu"] is False)
        check("save_settings stores the advisor switch",
              config["settings"]["advisor_enabled"] is False)
        check("save_settings keeps other settings",
              config["settings"]["tray_enabled"] is True)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
