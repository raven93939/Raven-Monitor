"""Raven Monitor — colour themes.

One table holds every colour the app uses, so the scheme is
never hardcoded in four places at once. Each theme carries
the surfaces (background < panel < card), the accent pair,
the button greys, the card group colours and the chart series
colours. ``app.py`` applies a theme by copying these values
into its module constants (and into overlay.py, minimode.py,
share.py and tray.py, which keep their own copies in step)
and rebuilding the main window — switching is instant, with
no restart.

Themes: Graphite is the default — a black/grey scheme with a
single soft-green accent, modelled on the Radiograph reference
(black/grey panels, soft green bars, one restrained highlight
colour and no rainbow colour-coding). Emerald is the green
scheme the app shipped since v1.4.0. Sky is the original
sky-blue-on-slate scheme, kept because some people prefer it.
Violet is the black-grey-and-purple scheme from the mock-up
shown to the user (flat near-black here — see the note below).
Amber is warm gold on charcoal. Crimson, Rose, Cyan, Lime and
Magenta are the same shape as Emerald (accent CPU, red temps,
teal GPU, purple system, green FPS) with the surfaces tinted
to their accent. Nord is blue-grey surfaces with a frost-blue
accent; like Graphite it has no per-group colour-coding, since
its lighter card is too light for the shared red/amber group
colours to read on it.

The Violet mock-up had a black-to-grey vertical gradient
background. tkinter frames are opaque rectangles, so a
gradient behind the panels would need every panel drawn on
a canvas — fragile for no real gain — and the flat near-black
ships instead. The purple still reads clearly against it.

Every theme is checked for readable contrast in
tests/test_theme.py (muted text and accent at least 4.5:1
where they are used, body text at least 7:1 on a card, dark
text on the accent at least 4.5:1) — a theme that fails those
checks is a bug, not a style choice.
"""

from __future__ import annotations

# The per-metric warning / series colours are the same in
# every theme: a hot sensor is red in all eleven schemes, and
# the chart lines need the same eight distinct colours.
RED = "#ff5c5c"
AMBER = "#ffb020"
ORANGE = "#ff8c42"
TEAL = "#2dd4bf"
GREEN = "#3ddc84"
PURPLE = "#b57edc"
FUCHSIA = "#e879f9"
BLUE = "#4da3ff"

THEMES: dict[str, dict] = {
    "Graphite": {
        # The default: near-black background, grey panels, one
        # soft-green accent (#4ade80, like Radiograph's bars) and
        # nothing else coloured. Every card/group colour is the
        # accent itself — there is no per-group colour-coding in
        # this scheme, so the main window, overlay and Mini Mode
        # all read as black/grey with green highlights. Chart
        # lines still need to be told apart, so they use muted
        # greys and green shades, with red / amber / orange kept
        # only for the temperature lines (a hot sensor still
        # looks hot on a chart).
        "bg": "#0a0a0b",
        "panel": "#141416",
        "card": "#1e1e21",
        "card_hover": "#26262a",
        "panel_hover": "#1c1c1f",
        "panel_border": "#2e2e33",
        "text": "#e8e8ea",
        "muted": "#9a9aa0",
        "accent": "#4ade80",
        "accent_light": "#86efac",
        "btn_disabled_bg": "#17171a",
        "btn_primary_disabled_bg": "#1d2b22",
        "btn_primary_disabled_fg": "#7a9a86",
        "card_colours": {
            key: "#4ade80" for key in (
                "cpu", "cpu_temp", "cpu_clock", "cpu_cores",
                "cpu_core_temp", "ram", "gpu", "gpu_temp",
                "gpu_hotspot", "gpu_vram", "gpu_clock", "gpu_power",
                "gpu_fan", "disk", "net", "fps_now", "fps_avg",
                "fps_low", "fps_low01", "fps_frame")
        },
        "chart_colours": {
            "cpu_percent": "#4ade80",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#86efac",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Emerald": {
        "bg": "#0b1210",
        "panel": "#121c18",
        "card": "#1a2b24",
        "card_hover": "#22332c",
        "panel_hover": "#22302a",
        "panel_border": "#243129",
        "text": "#e8f0ec",
        "muted": "#93a89e",
        "accent": "#34d399",
        "accent_light": "#6ee7b7",
        "btn_disabled_bg": "#16211c",
        "btn_primary_disabled_bg": "#1f3a2d",
        "btn_primary_disabled_fg": "#7fa08f",
        "card_colours": {
            "cpu": "#34d399",
            "cpu_temp": RED,
            "cpu_clock": "#34d399",
            "cpu_cores": "#34d399",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": TEAL,
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#34d399",
            "cpu_temp_c": RED,
            "gpu_util_percent": TEAL,
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": PURPLE,
            "fps_current": GREEN,
            "frame_time_ms": FUCHSIA,
        },
    },
    "Sky": {
        # The original scheme, with the refreshed depths from
        # the v1.4.0 visual polish (bg #0e1319, panel #1a212c,
        # card #212b38) rather than the very first flat values.
        "bg": "#0e1319",
        "panel": "#1a212c",
        "card": "#212b38",
        "card_hover": "#28323f",
        "panel_hover": "#2a3341",
        "panel_border": "#2b3542",
        "text": "#eef1f6",
        "muted": "#98a3b1",
        "accent": "#38bdf8",
        "accent_light": "#7dd3fc",
        "btn_disabled_bg": "#20262f",
        "btn_primary_disabled_bg": "#2c3e52",
        "btn_primary_disabled_fg": "#9fb2c8",
        "card_colours": {
            "cpu": BLUE,
            "cpu_temp": RED,
            "cpu_clock": "#38bdf8",
            "cpu_cores": BLUE,
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": GREEN,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": GREEN,
            "gpu_clock": "#38bdf8",
            "gpu_power": AMBER,
            "gpu_fan": GREEN,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": BLUE,
            "cpu_temp_c": RED,
            "gpu_util_percent": GREEN,
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": PURPLE,
            # FPS is a lighter green than the GPU line: the old
            # scheme used the same bright green for both, so the
            # two lines were indistinguishable where they crossed.
            "fps_current": "#4ade80",
            "frame_time_ms": FUCHSIA,
        },
    },
    "Violet": {
        # Near-black background, grey panels, violet accent —
        # the flat version of the black-grey gradient mock-up.
        "bg": "#0b0b10",
        "panel": "#16161b",
        "card": "#24242c",
        "card_hover": "#2e2e38",
        "panel_hover": "#1e1e26",
        "panel_border": "#383840",
        "text": "#f0eef5",
        "muted": "#a2a0b0",
        "accent": "#a78bfa",
        "accent_light": "#c4b5fd",
        "btn_disabled_bg": "#17171d",
        "btn_primary_disabled_bg": "#2a2140",
        "btn_primary_disabled_fg": "#9a8fc0",
        "card_colours": {
            "cpu": "#a78bfa",
            "cpu_temp": RED,
            "cpu_clock": "#c4b5fd",
            "cpu_cores": "#a78bfa",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#c4b5fd",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#a78bfa",
            "cpu_temp_c": RED,
            "gpu_util_percent": TEAL,
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#c4b5fd",
            "fps_current": GREEN,
            "frame_time_ms": FUCHSIA,
        },
    },
    "Amber": {
        # Warm gold accent on charcoal, from the swatch sheet.
        "bg": "#141210",
        "panel": "#1e1a16",
        "card": "#2a241d",
        "card_hover": "#352c20",
        "panel_hover": "#282219",
        "panel_border": "#3a3226",
        "text": "#f2ede6",
        "muted": "#a89e8d",
        "accent": "#fbbf24",
        "accent_light": "#fcd34d",
        "btn_disabled_bg": "#1c1813",
        "btn_primary_disabled_bg": "#3a2f16",
        "btn_primary_disabled_fg": "#a08c5f",
        "card_colours": {
            "cpu": "#fbbf24",
            "cpu_temp": RED,
            "cpu_clock": "#fcd34d",
            "cpu_cores": "#fbbf24",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#fcd34d",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#fbbf24",
            "cpu_temp_c": RED,
            "gpu_util_percent": TEAL,
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": PURPLE,
            "fps_current": GREEN,
            "frame_time_ms": FUCHSIA,
        },
    },
    "Crimson": {
        # Red accent on dark wine — the same shape as Emerald
        # (accent CPU, red temps, teal GPU, purple system,
        # green FPS) with the surfaces tinted red instead of
        # green, so the whole window reads warm and dark.
        "bg": "#120b0b",
        "panel": "#1a1010",
        "card": "#241515",
        "card_hover": "#2d1b1b",
        "panel_hover": "#201414",
        "panel_border": "#362020",
        "text": "#f5ecec",
        "muted": "#b39a9a",
        "accent": "#ef4444",
        "accent_light": "#f87171",
        "btn_disabled_bg": "#1a1212",
        "btn_primary_disabled_bg": "#331a1a",
        "btn_primary_disabled_fg": "#a07a7a",
        "card_colours": {
            "cpu": "#ef4444",
            "cpu_temp": RED,
            "cpu_clock": "#f87171",
            "cpu_cores": "#ef4444",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#f87171",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#ef4444",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#f87171",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Rose": {
        # Pink accent on dark plum — same group-colour shape
        # as Emerald, surfaces tinted pink.
        "bg": "#150b10",
        "panel": "#201016",
        "card": "#2c1a22",
        "card_hover": "#36202a",
        "panel_hover": "#28151d",
        "panel_border": "#40242f",
        "text": "#f8eef2",
        "muted": "#b89aa8",
        "accent": "#f472b6",
        "accent_light": "#f9a8d4",
        "btn_disabled_bg": "#1c1216",
        "btn_primary_disabled_bg": "#3a1e2a",
        "btn_primary_disabled_fg": "#a8879a",
        "card_colours": {
            "cpu": "#f472b6",
            "cpu_temp": RED,
            "cpu_clock": "#f9a8d4",
            "cpu_cores": "#f472b6",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#f9a8d4",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#f472b6",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#f9a8d4",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Cyan": {
        # Cyan accent on dark teal — same group-colour shape
        # as Emerald, surfaces tinted cyan.
        "bg": "#0a1214",
        "panel": "#101e22",
        "card": "#16282d",
        "card_hover": "#1c3138",
        "panel_hover": "#14262b",
        "panel_border": "#22383f",
        "text": "#eaf6f8",
        "muted": "#93b0b6",
        "accent": "#22d3ee",
        "accent_light": "#67e8f9",
        "btn_disabled_bg": "#10191c",
        "btn_primary_disabled_bg": "#16303a",
        "btn_primary_disabled_fg": "#7a9aa2",
        "card_colours": {
            "cpu": "#22d3ee",
            "cpu_temp": RED,
            "cpu_clock": "#67e8f9",
            "cpu_cores": "#22d3ee",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#67e8f9",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#22d3ee",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#67e8f9",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Lime": {
        # Lime accent on dark olive — same group-colour shape
        # as Emerald, surfaces tinted lime.
        "bg": "#0f120a",
        "panel": "#181e10",
        "card": "#222a16",
        "card_hover": "#2a331c",
        "panel_hover": "#1f2813",
        "panel_border": "#333d22",
        "text": "#f2f6e8",
        "muted": "#a8b08c",
        "accent": "#a3e635",
        "accent_light": "#bef264",
        "btn_disabled_bg": "#141a0e",
        "btn_primary_disabled_bg": "#2a3317",
        "btn_primary_disabled_fg": "#93a06e",
        "card_colours": {
            "cpu": "#a3e635",
            "cpu_temp": RED,
            "cpu_clock": "#bef264",
            "cpu_cores": "#a3e635",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#bef264",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#a3e635",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#bef264",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Magenta": {
        # Pink-purple accent on dark plum — the same shape as
        # Emerald, but a hotter pink-purple than Violet's
        # lavender, so the two are easy to tell apart.
        "bg": "#120b14",
        "panel": "#1c101f",
        "card": "#291a2c",
        "card_hover": "#322134",
        "panel_hover": "#231527",
        "panel_border": "#3a243d",
        "text": "#f5eef7",
        "muted": "#b39abd",
        "accent": "#e879f9",
        "accent_light": "#f0abfc",
        "btn_disabled_bg": "#181118",
        "btn_primary_disabled_bg": "#331a36",
        "btn_primary_disabled_fg": "#a07aa8",
        "card_colours": {
            "cpu": "#e879f9",
            "cpu_temp": RED,
            "cpu_clock": "#f0abfc",
            "cpu_cores": "#e879f9",
            "cpu_core_temp": RED,
            "ram": PURPLE,
            "gpu": TEAL,
            "gpu_temp": AMBER,
            "gpu_hotspot": ORANGE,
            "gpu_vram": TEAL,
            "gpu_clock": "#f0abfc",
            "gpu_power": AMBER,
            "gpu_fan": TEAL,
            "disk": PURPLE,
            "net": PURPLE,
            "fps_now": GREEN,
            "fps_avg": GREEN,
            "fps_low": GREEN,
            "fps_low01": GREEN,
            "fps_frame": GREEN,
        },
        "chart_colours": {
            "cpu_percent": "#e879f9",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#f0abfc",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d4d4d8",
            "fps_current": "#22c55e",
            "frame_time_ms": "#6b7280",
        },
    },
    "Nord": {
        # Blue-grey surfaces with a frost-blue accent, after
        # the Nord palette (bg #2e3440, frost #88c0d0). The
        # surfaces are lighter than the other themes' — too
        # light for the shared red/amber group colours to
        # read on the card — so like Graphite every group
        # colour is the one accent, and the window reads as
        # blue-grey with frost highlights and no colour-coding.
        # The chart lines keep the Graphite pattern (temps
        # red/amber/orange, the rest accent family and greys),
        # with Nord's own green #a3be8c for FPS.
        "bg": "#2e3440",
        "panel": "#343c4b",
        "card": "#3b4252",
        "card_hover": "#434c5e",
        "panel_hover": "#3a4252",
        "panel_border": "#4c566a",
        "text": "#eceff4",
        "muted": "#a8b4c4",
        "accent": "#88c0d0",
        "accent_light": "#a5d8e8",
        "btn_disabled_bg": "#2a2f3a",
        "btn_primary_disabled_bg": "#2e3d47",
        "btn_primary_disabled_fg": "#7d95a5",
        "card_colours": {
            key: "#88c0d0" for key in (
                "cpu", "cpu_temp", "cpu_clock", "cpu_cores",
                "cpu_core_temp", "ram", "gpu", "gpu_temp",
                "gpu_hotspot", "gpu_vram", "gpu_clock", "gpu_power",
                "gpu_fan", "disk", "net", "fps_now", "fps_avg",
                "fps_low", "fps_low01", "fps_frame")
        },
        "chart_colours": {
            "cpu_percent": "#88c0d0",
            "cpu_temp_c": RED,
            "gpu_util_percent": "#a5d8e8",
            "gpu_temp_c": AMBER,
            "gpu_hotspot_c": ORANGE,
            "ram_percent": "#d8dee9",
            "fps_current": "#a3be8c",
            "frame_time_ms": "#6b7280",
        },
    },
}

DEFAULT_THEME = "Graphite"

# Keys every theme must carry (checked by validate_theme and
# by tests/test_theme.py, so a half-written theme fails loudly
# instead of KeyErroring halfway through a rebuild).
_REQUIRED_KEYS = (
    "bg", "panel", "card", "card_hover", "panel_hover",
    "panel_border", "text", "muted", "accent", "accent_light",
    "btn_disabled_bg", "btn_primary_disabled_bg",
    "btn_primary_disabled_fg", "card_colours", "chart_colours",
)

# Card keys every theme's card_colours must cover (the same
# keys as settings.CARD_KEYS), and chart keys every theme's
# chart_colours must cover.
CARD_COLOUR_KEYS = (
    "cpu", "cpu_temp", "cpu_clock", "cpu_cores", "cpu_core_temp",
    "ram", "gpu", "gpu_temp", "gpu_hotspot", "gpu_vram",
    "gpu_clock", "gpu_power", "gpu_fan", "disk", "net",
    "fps_now", "fps_avg", "fps_low", "fps_low01", "fps_frame",
)
CHART_COLOUR_KEYS = (
    "cpu_percent", "cpu_temp_c", "gpu_util_percent", "gpu_temp_c",
    "gpu_hotspot_c", "ram_percent", "fps_current", "frame_time_ms",
)


def theme_names() -> tuple[str, ...]:
    """Theme names, in the order Settings lists them."""
    return tuple(THEMES)


def get_theme(name: object) -> dict:
    """A theme dict by name; unknown names fall back to the default
    (Graphite).

    The returned dict is the table's own — callers must not
    mutate it (app.py copies the values it needs).
    """
    if isinstance(name, str) and name in THEMES:
        return THEMES[name]
    return THEMES[DEFAULT_THEME]


def _relative_luminance(hex_colour: str) -> float:
    """WCAG relative luminance (linearised sRGB), 0 to 1."""
    hex_colour = hex_colour.lstrip("#")
    channels = []
    for i in (0, 2, 4):
        c = int(hex_colour[i:i + 2], 16) / 255.0
        channels.append(c / 12.92 if c <= 0.03928
                        else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = channels
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    """WCAG contrast ratio between two hex colours."""
    light = _relative_luminance(fg)
    dark = _relative_luminance(bg)
    hi, lo = max(light, dark), min(light, dark)
    return (hi + 0.05) / (lo + 0.05)


def validate_theme(name: str, theme: dict) -> list[str]:
    """Problems with one theme, or [] when it is sound.

    Checks the shape (every required key, every card/chart
    colour present, chart colours distinct) and the contrast
    that matters (muted text on card and panel, body text on
    card, accent on background, dark text on the accent, every
    group colour as label text on the card). Used by the tests;
    a theme that fails here must not ship.
    """
    problems: list[str] = []
    for key in _REQUIRED_KEYS:
        if key not in theme:
            problems.append(f"missing key {key!r}")
    if problems:
        return problems
    for key in CARD_COLOUR_KEYS:
        if key not in theme["card_colours"]:
            problems.append(f"missing card colour {key!r}")
    for key in CHART_COLOUR_KEYS:
        if key not in theme["chart_colours"]:
            problems.append(f"missing chart colour {key!r}")
    chart_colours = list(theme["chart_colours"].values())
    if len(set(chart_colours)) != len(chart_colours):
        problems.append("chart colours are not all distinct")
    bg, panel, card = theme["bg"], theme["panel"], theme["card"]
    if not (_relative_luminance(bg) < _relative_luminance(panel)
            < _relative_luminance(card)):
        problems.append("surfaces are not three depths (bg < panel < card)")
    if contrast_ratio(theme["muted"], card) < 4.5:
        problems.append("muted text on card is below 4.5:1")
    if contrast_ratio(theme["muted"], panel) < 4.5:
        problems.append("muted text on panel is below 4.5:1")
    if contrast_ratio(theme["text"], card) < 7.0:
        problems.append("body text on card is below 7:1")
    if contrast_ratio(theme["accent"], bg) < 4.5:
        problems.append("accent on background is below 4.5:1")
    if contrast_ratio(theme["accent_light"], bg) < 4.5:
        problems.append("light accent on background is below 4.5:1")
    # Primary buttons carry dark text (the background colour)
    # on the accent fill — the same check the old emerald-only
    # code made, for every theme now.
    if contrast_ratio(bg, theme["accent"]) < 4.5:
        problems.append("dark text on accent is below 4.5:1")
    for key, colour in theme["card_colours"].items():
        if contrast_ratio(colour, card) < 4.5:
            problems.append(
                f"group colour {key} {colour} on card is below 4.5:1")
    return problems
