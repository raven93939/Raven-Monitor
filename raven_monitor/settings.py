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
    path = path or default_config_path()
    try:
        with open(path, encoding="utf-8") as fh:
            return normalise_visibility(json.load(fh))
    except (OSError, ValueError):
        return default_visibility()


def save_visibility(visibility: dict[str, bool],
                    path: str | None = None) -> bool:
    """Save visibility choices. Returns False (no crash) on failure."""
    path = path or default_config_path()
    data = {"visible": {key: bool(visibility.get(key, True))
                        for key in ALL_KEYS}}
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
            fh.write("\n")
    except OSError:
        return False
    return True


def visible_cards(visibility: dict[str, bool]) -> list[str]:
    """Card keys that are currently visible, in display order."""
    return [key for key in CARD_KEYS if visibility.get(key, True)]


def visible_charts(visibility: dict[str, bool]) -> list[str]:
    """Chart keys that are currently visible, in display order."""
    return [key for key in CHART_KEYS if visibility.get(key, True)]


def is_visible(visibility: dict[str, bool], key: str) -> bool:
    """True unless the user has explicitly hidden this key."""
    return bool(visibility.get(key, True))
