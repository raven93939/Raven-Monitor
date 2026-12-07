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

from .alerts import (
    DEFAULT_CPU_THRESHOLD_C,
    DEFAULT_GPU_THRESHOLD_C,
    rules_from_dicts,
)
from .hotkey import DEFAULT_MINI_HOTKEY, MINI_HOTKEY_CHOICES
from .paths import project_root
from .themes import DEFAULT_THEME, theme_names

# FPS tracking is Windows-only (PresentMon, see fps.py). On Linux
# the FPS cards, FPS chart and FPS tracking row are removed from
# the app entirely, so their toggles are removed here too — the
# lists below are the single source of truth for what Customise
# view can show, and app.py builds its cards/charts from them.
FPS_SUPPORTED = platform.system() == "Windows"
FPS_CARD_KEYS = ("fps_now", "fps_avg", "fps_low", "fps_low01",
                 "fps_frame")
FPS_CHART_KEYS = ("fps_current", "frame_time_ms")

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
    ("cpu_cores", "CPU cores"),
    ("cpu_core_temp", "CPU core temp"),
    ("ram", "RAM used"),
    ("gpu", "GPU usage"),
    ("gpu_temp", "GPU temp"),
    ("gpu_hotspot", "GPU hotspot"),
    ("gpu_vram", "GPU VRAM"),
    ("gpu_clock", "GPU clock"),
    ("gpu_power", "GPU power"),
    ("gpu_fan", "GPU fan"),
    ("disk", "Disk read / write"),
    ("net", "Network down / up"),
    ("fps_now", "FPS now"),
    ("fps_avg", "Average FPS"),
    ("fps_low", "1% Low FPS"),
    ("fps_low01", "0.1% Low FPS"),
    ("fps_frame", "Frame time"),
]

CHART_ITEMS: list[tuple[str, str]] = [
    ("cpu_percent", "CPU usage"),
    ("cpu_temp_c", "CPU temperature"),
    ("gpu_util_percent", "GPU usage"),
    ("gpu_temp_c", "GPU temperature"),
    ("gpu_hotspot_c", "GPU hotspot"),
    ("ram_percent", "RAM usage"),
    ("fps_current", "FPS"),
    ("frame_time_ms", "Frame time"),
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
# would want it. "kind" is "bool" (a checkbox), "int" (a number
# box with min/max) or "choice" (a dropdown — "choices" lists the
# allowed values). "windows_only" entries are hidden entirely
# on Linux, the same way the FPS toggles are — a setting for a
# feature the platform does not have must never appear there.
# ---------------------------------------------------------------------------

FEATURE_SETTINGS: list[dict] = [
    {
        "key": "theme",
        "label": "Colour theme",
        "description": "The app's colour scheme — it applies "
                       "instantly everywhere: the main window, the "
                       "overlay, Mini Mode, the charts and the "
                       "share card. Graphite is the default "
                       "black/grey scheme with a soft green accent; "
                       "Emerald is green; "
                       "Sky is the original blue; Violet is purple "
                       "on near-black; Amber is warm gold on "
                       "charcoal; Crimson is red; Rose is pink; "
                       "Cyan is cyan; Lime is lime; Magenta is "
                       "pink-purple; Nord is blue-grey with a "
                       "frost-blue accent.",
        "kind": "choice",
        "choices": theme_names(),
        "default": DEFAULT_THEME,
    },
    {
        "key": "alerts_enabled",
        "label": "Temperature alerts",
        "description": "Warns you while you play when an alert rule "
                       "fires — for example when the GPU or CPU stays "
                       "too hot for 10 seconds, so you can act before "
                       "the hardware slows itself down. The rules "
                       "themselves (which sensors, which temperatures) "
                       "live under “Alert rules…” below.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "chart_window",
        "label": "Chart time window",
        "description": "How much history the charts show: the last "
                       "minute, 5 minutes or 30 minutes. Longer "
                       "windows show more of a session at a glance — "
                       "the charts are downsampled for display, so "
                       "the longer windows use barely any extra "
                       "memory.",
        "kind": "choice",
        "choices": ("1 minute", "5 minutes", "30 minutes"),
        "default": "1 minute",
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
        "key": "auto_start",
        "label": "Start Raven Monitor when my PC starts",
        "description": "Opens Raven Monitor automatically when you "
                       "log in, so it is already monitoring when "
                       "you start a game. On Windows this adds an "
                       "entry to your own startup list (no admin "
                       "needed); on Linux it adds a file to "
                       "~/.config/autostart. Turning it off removes "
                       "it again.",
        "kind": "bool",
        "default": False,
    },
    {
        "key": "check_updates",
        "label": "Check for updates on startup",
        "description": "When the app starts, it makes one anonymous "
                       "request to GitHub to see if a newer version is "
                       "out — if there is, a small note appears in the "
                       "corner of the bottom bar. It sends no data "
                       "about you or your PC. Turn off if you never "
                       "want the app to reach the internet on its own.",
        "kind": "bool",
        "default": True,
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
    {
        "key": "overlay_enabled",
        "label": "In-game overlay",
        "description": "Shows a small always-on-top window with live "
                       "readings (FPS, temperatures, usage) while you "
                       "play. It floats over borderless and windowed "
                       "games — it cannot draw over exclusive "
                       "fullscreen games. Turn off to hide it entirely.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "overlay_hotkey_enabled",
        "label": "Overlay shortcut",
        "description": "Lets the shortcut below open and close the "
                       "overlay at any time, even while you are in a "
                       "game. Turn off if you only want the Overlay "
                       "button in the app. Windows only — on Linux, "
                       "use the Overlay button instead.",
        "kind": "bool",
        "default": True,
        "windows_only": True,
    },
    {
        "key": "overlay_hotkey",
        "label": "Overlay shortcut key",
        "description": "The key combination that opens and closes the "
                       "overlay. Ctrl+Alt+O is the default because "
                       "Ctrl+Shift+O is taken by AMD Software and "
                       "Shift+Tab is Steam's overlay shortcut. If "
                       "another program already uses your pick, the "
                       "app says so in the status line and the button "
                       "still works.",
        "kind": "choice",
        "choices": ("Ctrl+Alt+O", "Ctrl+Alt+R",
                    "Ctrl+Shift+F9", "Ctrl+Alt+F9"),
        "default": "Ctrl+Alt+O",
        "windows_only": True,
    },
    {
        "key": "mini_enabled",
        "label": "Mini Mode",
        "description": "Shows a small always-on-top strip (FPS, "
                       "temperatures, usage) in a corner of the "
                       "screen while you play — the glanceable "
                       "version of the overlay, with no boxes to "
                       "manage. It floats over borderless and "
                       "windowed games — it cannot draw over "
                       "exclusive fullscreen games. Turn off to hide "
                       "it entirely.",
        "kind": "bool",
        "default": True,
    },
    {
        "key": "mini_hotkey_enabled",
        "label": "Mini Mode shortcut",
        "description": "Lets the shortcut below open and close Mini "
                       "Mode at any time, even while you are in a "
                       "game. Turn off if you only want the Mini Mode "
                       "button in the app. Windows only — on Linux, "
                       "use the Mini Mode button instead.",
        "kind": "bool",
        "default": True,
        "windows_only": True,
    },
    {
        "key": "mini_hotkey",
        "label": "Mini Mode shortcut key",
        "description": "The key combination that opens and closes "
                       "Mini Mode. Ctrl+Alt+M is the default — no "
                       "common game or overlay claims it, and it "
                       "sits next to the overlay's Ctrl+Alt+O. If "
                       "another program already uses your pick, the "
                       "app says so in the status line and the "
                       "button still works.",
        "kind": "choice",
        "choices": MINI_HOTKEY_CHOICES,
        "default": DEFAULT_MINI_HOTKEY,
        "windows_only": True,
    },
    {
        "key": "mini_opacity",
        "label": "Mini Mode opacity",
        "description": "How see-through the Mini Mode strip is, in "
                       "percent: 100 is fully solid, 70 is the most "
                       "transparent it goes, so the strip never gets "
                       "hard to read against a bright game.",
        "kind": "int",
        "min": 70,
        "max": 100,
        "unit": "%",
        "default": 90,
    },
    {
        "key": "mini_corner",
        "label": "Mini Mode corner",
        "description": "Where the strip sits when it opens: snapped "
                       "to a screen corner, or wherever you last "
                       "dragged it. Dragging the strip yourself "
                       "switches this back to “Where I dragged it”.",
        "kind": "choice",
        "choices": ("Where I dragged it", "Top-left", "Top-right",
                    "Bottom-left", "Bottom-right"),
        "default": "Where I dragged it",
    },
    {
        "key": "mini_click_through",
        "label": "Mini Mode click-through",
        "description": "Mouse clicks pass straight through the "
                       "strip to the game underneath, so it can "
                       "never get in the way of a click. While this "
                       "is on you cannot drag the strip or click "
                       "its ✕ — use the Mini Mode shortcut "
                       "(Ctrl+Alt+M) or the Mini Mode button to "
                       "close it, and turn this off in Settings. "
                       "Windows only.",
        "kind": "bool",
        "default": False,
        "windows_only": True,
    },
    {
        "key": "mini_auto_show",
        "label": "Show Mini Mode when FPS tracking starts",
        "description": "Opens the Mini Mode strip automatically "
                       "when FPS tracking starts, and closes it "
                       "again when tracking stops — so the strip "
                       "is there for a game and gone afterwards. "
                       "It never closes a strip you opened "
                       "yourself. Windows only, because FPS "
                       "tracking is Windows only.",
        "kind": "bool",
        "default": False,
        "windows_only": True,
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


# Chart time windows: the label the user picks in Settings, and
# the seconds of history it shows. The history itself is just
# trimmed to the window; the charts are downsampled for display
# (see app.py), so the longer windows cost little memory.
CHART_WINDOWS: dict[str, int] = {
    "1 minute": 60,
    "5 minutes": 300,
    "30 minutes": 1800,
}
DEFAULT_CHART_WINDOW_SECONDS = 60


def chart_window_seconds(choice: object) -> int:
    """Seconds of chart history for a Settings choice label."""
    if isinstance(choice, str):
        return CHART_WINDOWS.get(choice, DEFAULT_CHART_WINDOW_SECONDS)
    return DEFAULT_CHART_WINDOW_SECONDS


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
        elif entry["kind"] == "choice":
            # Only a value from the dropdown list is accepted — a
            # stale or hand-edited config value falls back to the
            # default instead of registering a random key.
            if value in entry.get("choices", ()):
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
    """Whole config file: {"visible": ..., "settings": ...,
    "overlay": ..., "mini_mode": ..., "alert_rules": ...}.

    Missing or corrupt file (or an old file with only "visible")
    falls back to defaults for whatever is missing. "overlay"
    is the raw saved overlay layout dict (or None when there is
    none yet); overlay.py validates it before use. "mini_mode"
    is the same for Mini Mode (minimode.py validates it).
    "alert_rules" is the validated list of alert rules — an old
    config without one gets the two built-in rules, with the old
    GPU/CPU threshold numbers carried over when the file has
    them, so updating never silently changes a user's alert levels.
    """
    path = path or default_config_path()
    try:
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    overlay = raw.get("overlay")
    mini_mode = raw.get("mini_mode")
    stored_settings = raw.get("settings")
    if not isinstance(stored_settings, dict):
        stored_settings = {}
    gpu_default = _old_threshold(
        stored_settings.get("alert_gpu_temp_c"),
        DEFAULT_GPU_THRESHOLD_C)
    cpu_default = _old_threshold(
        stored_settings.get("alert_cpu_temp_c"),
        DEFAULT_CPU_THRESHOLD_C)
    return {
        "visible": normalise_visibility(raw),
        "settings": normalise_settings(raw),
        "overlay": overlay if isinstance(overlay, dict) else None,
        "mini_mode": mini_mode if isinstance(mini_mode, dict) else None,
        "alert_rules": rules_from_dicts(
            raw.get("alert_rules"), gpu_default, cpu_default),
    }


def _old_threshold(value: object, fallback: float) -> float:
    """An old alert threshold from a config file, or the fallback.

    Clamped to the same 40–110 °C range the Settings number
    fields used, so a hand-edited file cannot smuggle in a
    temperature the rule could never reach (or could never
    stop reaching).
    """
    if isinstance(value, bool):
        return fallback
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return fallback
    return max(40.0, min(110.0, number))


def save_config(visibility: dict[str, bool], settings: dict,
                path: str | None = None, overlay: dict | None = None,
                alert_rules: list | None = None,
                mini_mode: dict | None = None) -> bool:
    """Save visibility and feature settings together.

    ``overlay`` is the overlay layout dict to save; when it is
    None, any overlay layout already in the file is kept (so
    saving visibility or settings from another window never
    wipes the user's box layout). ``mini_mode`` works the same
    way for the Mini Mode strip (metrics, position, opacity).
    ``alert_rules`` works the same way: None keeps whatever
    rules are already in the file, while an explicit list — even
    an empty one, which means "the user deleted every rule" —
    replaces them. Returns False (no crash) on failure.
    """
    path = path or default_config_path()
    if overlay is None or alert_rules is None or mini_mode is None:
        try:
            with open(path, encoding="utf-8") as fh:
                existing = json.load(fh)
        except (OSError, ValueError):
            existing = {}
        if isinstance(existing, dict):
            if overlay is None and isinstance(
                    existing.get("overlay"), dict):
                overlay = existing["overlay"]
            if mini_mode is None and isinstance(
                    existing.get("mini_mode"), dict):
                mini_mode = existing["mini_mode"]
            if alert_rules is None and isinstance(
                    existing.get("alert_rules"), list):
                # Keep the stored rules exactly as stored (they
                # are re-validated on load), so a save that only
                # touches visibility never rewrites them.
                alert_rules = existing["alert_rules"]
    data = {
        "visible": {key: bool(visibility.get(key, True))
                    for key in ALL_KEYS},
        "settings": normalise_settings({"settings": settings}),
    }
    if overlay is not None:
        data["overlay"] = overlay
    if mini_mode is not None:
        data["mini_mode"] = mini_mode
    if alert_rules is not None:
        data["alert_rules"] = [
            rule.to_dict() if hasattr(rule, "to_dict") else rule
            for rule in alert_rules]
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


def load_alert_rules(path: str | None = None) -> list:
    """Load the alert rules; built-in rules on missing/corrupt file.

    An old config without rules gets the two built-in rules, with
    its old GPU/CPU threshold numbers carried over (see
    ``load_config``) — updating never silently changes a user's
    alert levels.
    """
    return load_config(path)["alert_rules"]


def save_alert_rules(rules: list, path: str | None = None) -> bool:
    """Save just the alert rules, keeping visibility and settings.

    ``rules`` is a list of AlertRule objects (or plain dicts);
    an empty list means "no rules" and is saved as such.
    """
    config = load_config(path)
    return save_config(config["visible"], config["settings"], path,
                       alert_rules=rules)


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
