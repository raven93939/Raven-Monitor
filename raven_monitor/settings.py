"""Raven Monitor — visibility settings (which cards/charts to show).

Pure logic, no tkinter and no new dependencies, so it can be tested
headless. The UI in ``app.py`` owns the checkbuttons; this module
owns the list of toggleable items, the defaults, and loading/saving
the user's choices to a JSON file.

Storage: ``config.json`` in the project root (the folder containing
``main.py``). That is the simplest portable option for a public
Windows app: the file sits next to the code, it is easy to find and
delete, and it is git-ignored so one user's choices are never
committed. A missing or corrupt file is not an error — the app
simply falls back to showing everything.
"""

from __future__ import annotations

import json
import os
import platform

from .paths import project_root

# FPS tracking is Windows-only (PresentMon, see fps.py). On Linux
# the FPS cards, FPS chart and FPS tracking row are removed from
# the app entirely, so their toggles are removed here too — the
# lists below are the single source of truth for what Customise
# view can show, and app.py builds its cards/charts from them.
FPS_SUPPORTED = platform.system() == "Windows"
FPS_CARD_KEYS = ("fps_now", "fps_avg", "fps_low", "fps_frame")
FPS_CHART_KEYS = ("fps_current",)

# ---------------------------------------------------------------------------
# Toggleable items: (key, human-readable label)
#
# Card keys match the keys used by ``app.py``'s ``_card_vars`` /
# ``CARD_COLOURS``. Chart keys match ``app.py``'s ``CHARTS``. The
# overview is a separate toggle ("overview").
# ---------------------------------------------------------------------------

CARD_ITEMS: list[tuple[str, str]] = [
    ("cpu", "CPU usage"),
    ("cpu_temp", "CPU temp"),
    ("cpu_clock", "CPU clock"),
    ("ram", "RAM used"),
    ("gpu", "GPU usage"),
    ("gpu_temp", "GPU temp"),
    ("gpu_vram", "GPU VRAM"),
    ("gpu_clock", "GPU clock"),
    ("gpu_power", "GPU power"),
    ("gpu_fan", "GPU fan"),
    ("disk", "Disk read / write"),
    ("net", "Network down / up"),
    ("fps_now", "FPS now"),
    ("fps_avg", "Average FPS"),
    ("fps_low", "1% Low FPS"),
    ("fps_frame", "Frame time"),
]

CHART_ITEMS: list[tuple[str, str]] = [
    ("cpu_percent", "CPU usage"),
    ("cpu_temp_c", "CPU temperature"),
    ("gpu_util_percent", "GPU usage"),
    ("gpu_temp_c", "GPU temperature"),
    ("ram_percent", "RAM usage"),
    ("fps_current", "FPS"),
]

# On Linux, drop the FPS items so they never appear in Customise
# view, in saved config, or in visible_cards() / visible_charts().
if not FPS_SUPPORTED:
    CARD_ITEMS = [item for item in CARD_ITEMS if item[0] not in FPS_CARD_KEYS]
    CHART_ITEMS = [item for item in CHART_ITEMS if item[0] not in FPS_CHART_KEYS]

ALL_KEYS: list[str] = (
    ["overview"]
    + [key for key, _ in CARD_ITEMS]
    + [key for key, _ in CHART_ITEMS]
)

CARD_KEYS: list[str] = [key for key, _ in CARD_ITEMS]
CHART_KEYS: list[str] = [key for key, _ in CHART_ITEMS]

CONFIG_FILENAME = "config.json"


def default_config_path() -> str:
    """Path of ``config.json`` in the project root (next to main.py / the exe)."""
    return os.path.join(project_root(), CONFIG_FILENAME)


def default_visibility() -> dict[str, bool]:
    """Everything visible — the first-run default."""
    return {key: True for key in ALL_KEYS}


def normalise_visibility(raw: object) -> dict[str, bool]:
    """Coerce loaded data to a full visibility dict.

    Unknown keys are ignored, missing keys default to visible, and
    any non-boolean value is treated as visible. Anything that is
    not a dict at all falls back to all visible.
    """
    result = default_visibility()
    if not isinstance(raw, dict):
        return result
    visible = raw.get("visible")
    if not isinstance(visible, dict):
        return result
    for key, value in visible.items():
        if key in result and isinstance(value, bool):
            result[key] = value
    return result


def load_visibility(path: str | None = None) -> dict[str, bool]:
    """Load visibility choices; all visible on missing/corrupt file."""
    return load_config(path)["visible"]


def save_visibility(visibility: dict[str, bool],
                    path: str | None = None) -> bool:
    """Save visibility choices, keeping any saved feature settings.

    Returns False (no crash) on failure.
    """
    config = load_config(path)
    config["visible"] = {
        key: bool(visibility.get(key, True)) for key in ALL_KEYS}
    return save_config(config["visible"], config["settings"], path)


# ---------------------------------------------------------------------------
# Feature settings — the Settings window (see app.py).
#
# Each entry is one real switch or number, with a plain-English
# label and a one-line description of what it does and why you
# would want it. "kind" is "bool" (a checkbox) or "int" (a number
# box with min/max). "windows_only" entries are hidden entirely
# on Linux, the same way the FPS toggles are — a setting for a
# feature the platform does not have must never appear there.
# ---------------------------------------------------------------------------

FEATURE_SETTINGS: list[dict] = [
    {
        "key": "alerts_enabled",
        "label": "Temperature alerts",
        "description": "Warns you while you play when the GPU or CPU "
                       "stays too hot for 10 seconds — so you can act "
                       "before the hardware slows itself down.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "alert_gpu_temp_c",
        "label": "GPU alert temperature",
        "description": "GPU temperature that counts as too hot. Most "
                       "graphics cards are built to run up to about "
                       "85–90 °C, so 85 °C is a sensible warning line.",
        "kind": "int",
        "default": 85,
        "min": 40,
        "max": 110,
        "unit": "°C",
    },
    {
        "key": "alert_cpu_temp_c",
        "label": "CPU alert temperature",
        "description": "CPU temperature that counts as too hot. Most "
                       "desktop CPUs are fine into the low 90s, so "
                       "90 °C is a sensible warning line.",
        "kind": "int",
        "default": 90,
        "min": 40,
        "max": 110,
        "unit": "°C",
    },
    {
        "key": "tray_enabled",
        "label": "Minimise to tray",
        "description": "Closing the window hides Raven Monitor in the "
                       "system tray instead of quitting, so it keeps "
                       "monitoring while you play. Right-click the "
                       "tray icon to bring it back or quit.",
        "kind": "bool",
        "default": False,
    },
    {
        "key": "game_prompt_enabled",
        "label": "Ask about a running game",
        "description": "When the app opens and a game looks like it "
                       "is already running, ask whether to track it — "
                       "instead of making you type the game in.",
        "kind": "bool",
        "default": True,
        "windows_only": True,
    },
    {
        "key": "record_sessions",
        "label": "Record gaming sessions",
        "description": "Keeps a history of your finished sessions "
                       "(play time, FPS, temperatures) so you can "
                       "look back and compare them. Turn off if you "
                       "do not want any session history kept.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "show_session_summary",
        "label": "Show session summary when a session ends",
        "description": "Pops up the summary (stats and upgrade advice) "
                       "when a game closes. Turn off for a quiet "
                       "finish — sessions are still recorded and "
                       "listed under Sessions.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "advisor_enabled",
        "label": "Upgrade advisor recommendations",
        "description": "Adds plain-English upgrade advice to session "
                       "summaries, based on sustained problems in the "
                       "session. Turn off if you only want the raw "
                       "numbers.",
        "kind": "bool",
        "default": True,
    },
]


def settings_for_platform() -> list[dict]:
    """Feature settings that apply on this platform, in order.

    Windows-only settings (game prompt — FPS tracking is Windows
    only) are dropped on Linux, so they never appear in the
    Settings window there.
    """
    return [entry for entry in FEATURE_SETTINGS
            if not (entry.get("windows_only") and not FPS_SUPPORTED)]


def default_settings() -> dict:
    """First-run feature settings (the Settings window defaults)."""
    return {entry["key"]: entry["default"] for entry in FEATURE_SETTINGS}


def normalise_settings(raw: object) -> dict:
    """Coerce loaded data to a full settings dict.

    Unknown keys are ignored, missing keys take their defaults,
    wrong types fall back to the default, and numbers are clamped
    to their min/max. Anything that is not a dict at all falls
    back to all defaults — so an old config.json that only has a
    "visible" section (from before settings existed) still loads
    fine, with every feature at its default.
    """
    result = default_settings()
    if not isinstance(raw, dict):
        return result
    stored = raw.get("settings")
    if not isinstance(stored, dict):
        return result
    by_key = {entry["key"]: entry for entry in FEATURE_SETTINGS}
    for key, value in stored.items():
        entry = by_key.get(key)
        if entry is None:
            continue
        if entry["kind"] == "bool":
            if isinstance(value, bool):
                result[key] = value
        elif entry["kind"] == "int":
            if isinstance(value, bool):
                continue
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            result[key] = max(entry["min"], min(entry["max"], number))
    return result


def load_config(path: str | None = None) -> dict:
    """Whole config file: {"visible": ..., "settings": ...}.

    Missing or corrupt file (or an old file with only "visible")
    falls back to defaults for whatever is missing.
    """
    path = path or default_config_path()
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {
        "visible": normalise_visibility(raw),
        "settings": normalise_settings(raw),
    }


def save_config(visibility: dict[str, bool], settings: dict,
                path: str | None = None) -> bool:
    """Save visibility and feature settings together.

    Returns False (no crash) on failure.
    """
    path = path or default_config_path()
    data = {
        "visible": {key: bool(visibility.get(key, True))
                    for key in ALL_KEYS},
        "settings": normalise_settings({"settings": settings}),
    }
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
    except OSError:
        return False
    return True


def load_settings(path: str | None = None) -> dict:
    """Load feature settings; defaults on missing/corrupt file."""
    return load_config(path)["settings"]


def save_settings(settings: dict, path: str | None = None) -> bool:
    """Save feature settings, keeping any saved visibility choices."""
    config = load_config(path)
    config["settings"] = normalise_settings({"settings": settings})
    return save_config(config["visible"], config["settings"], path)


def visible_cards(visibility: dict[str, bool]) -> list[str]:
    """Card keys that are currently visible, in display order."""
    return [key for key in CARD_KEYS if visibility.get(key, True)]


def visible_charts(visibility: dict[str, bool]) -> list[str]:
    """Chart keys that are currently visible, in display order."""
    return [key for key in CHART_KEYS if visibility.get(key, True)]


def is_visible(visibility: dict[str, bool], key: str) -> bool:
    """True unless the user has explicitly hidden this key."""
    return bool(visibility.get(key, True))
