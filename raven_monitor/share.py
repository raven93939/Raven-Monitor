"""Raven Monitor — shareable session reports.

Two formats, both built from one :class:`session.SessionSummary`
plus the advisor's recommendations for it:

- :func:`share_text`: a plain-text summary, ready to paste into
  Discord or any chat. No image needed.
- :func:`render_share_card`: a dark-themed PNG card in the app's
  own look (drawn with PIL, like the repo banner), ready to post
  as an image.

Pure functions (the card needs PIL, which ships with matplotlib
— already a dependency). Missing metrics are shown as "N/A",
never invented, and FPS lines are omitted entirely when the
session has no FPS data (Linux sessions).
"""

from __future__ import annotations

import os

from .session import SessionSummary, format_duration

CARD_WIDTH = 1200
CARD_HEIGHT = 700

BG = (11, 18, 16)
PANEL = (18, 28, 24)
BORDER = (36, 49, 41)
TEXT = (232, 240, 236)
MUTED = (147, 168, 158)
ACCENT = (52, 211, 153)
ACCENT_LIGHT = (110, 231, 183)
GREEN = (61, 220, 132)
AMBER = (255, 176, 32)


def _hex_to_rgb(hex_colour: str) -> tuple[int, int, int]:
    hex_colour = hex_colour.lstrip("#")
    return tuple(int(hex_colour[i:i + 2], 16) for i in (0, 2, 4))


def set_theme(theme: dict) -> None:
    """Apply a theme dict (see themes.py) to this module.

    The share card is rendered on demand, so updating the
    module palette is enough — the next render uses it.
    """
    global BG, PANEL, BORDER, TEXT, MUTED, ACCENT, ACCENT_LIGHT
    BG = _hex_to_rgb(theme["bg"])
    PANEL = _hex_to_rgb(theme["panel"])
    BORDER = _hex_to_rgb(theme["panel_border"])
    TEXT = _hex_to_rgb(theme["text"])
    MUTED = _hex_to_rgb(theme["muted"])
    ACCENT = _hex_to_rgb(theme["accent"])
    ACCENT_LIGHT = _hex_to_rgb(theme["accent_light"])


def _fmt_temp(value: float | None) -> str:
    return f"{value:.0f} °C" if value is not None else "N/A"


def _fmt_percent(value: float | None) -> str:
    return f"{value:.0f}%" if value is not None else "N/A"


def _fmt_fps(value: float | None) -> str:
    return f"{value:.0f} FPS" if value is not None else "N/A"


def _fmt_ms(value: float | None) -> str:
    return f"{value:.1f} ms" if value is not None else "N/A"


def share_text(summary: SessionSummary, recommendations=None,
               alert_count: int = 0) -> str:
    """Plain-text session report, ready to paste into a chat."""
    lines = [
        "Raven Monitor - Session summary",
        f"{summary.title}  |  {summary.started_label}  |  "
        f"{format_duration(summary.duration_seconds)}",
        "",
    ]
    if summary.has_fps:
        lines += [
            f"Average FPS: {_fmt_fps(summary.avg_fps)}  |  "
            f"1% Low: {_fmt_fps(summary.low_1pct_fps)}  |  "
            f"0.1% Low: {_fmt_fps(summary.low_01pct_fps)}",
            f"Frame time: {_fmt_ms(summary.avg_frame_time_ms)} "
            f"(median {_fmt_ms(summary.frame_time_median_ms)}, "
            f"p95 {_fmt_ms(summary.frame_time_p95_ms)}, "
            f"p99 {_fmt_ms(summary.frame_time_p99_ms)})",
        ]
        if summary.stutter_rate is not None:
            lines.append(
                f"Stutter: {summary.stutter_count} frames "
                f"({summary.stutter_rate * 100:.1f}% of frames) "
                f"took more than twice the median frame time.")
    lines += [
        f"Avg GPU temp: {_fmt_temp(summary.avg_gpu_temp_c)} "
        f"(peak {_fmt_temp(summary.peak_gpu_temp_c)})  |  "
        f"Avg CPU temp: {_fmt_temp(summary.avg_cpu_temp_c)} "
        f"(peak {_fmt_temp(summary.peak_cpu_temp_c)})",
        f"Avg GPU usage: {_fmt_percent(summary.avg_gpu_util_percent)}  |  "
        f"Avg CPU usage: {_fmt_percent(summary.avg_cpu_util_percent)}  |  "
        f"Peak RAM: {_fmt_percent(summary.peak_ram_percent)}",
    ]
    if alert_count:
        lines.append(
            f"Alerts: {alert_count} during this session.")
    if recommendations:
        lines += ["", "What stood out:"]
        for rec in recommendations:
            lines.append(f"- {rec.title}: {rec.text}")
    elif summary.duration_seconds >= 60:
        lines += ["", "What stood out: nothing - no sustained problems."]
    return "\n".join(lines)


def _load_font(bold: bool, size: int):
    """Best available font: DejaVu (ships with matplotlib), then
    common system fonts, then PIL's built-in bitmap font."""
    from PIL import ImageFont

    candidates = []
    # DejaVu ships inside matplotlib, which the app already
    # requires — so a TrueType font is available on any machine
    # that can run Raven Monitor at all.
    try:
        import matplotlib
        mpl_fonts = os.path.join(
            os.path.dirname(matplotlib.__file__),
            "mpl-data", "fonts", "ttf")
        candidates.append(os.path.join(
            mpl_fonts, "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"))
    except Exception:
        pass
    if bold:
        candidates += [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
        ]
    else:
        candidates += [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    for path in candidates:
        try:
            if os.path.isfile(path):
                return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _wrap(text: str, font, max_width: int, draw) -> list[str]:
    """Word-wrap text to fit max_width pixels."""
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def render_share_card(summary: SessionSummary, recommendations=None,
                      path: str = "", alert_count: int = 0) -> str:
    """Draw the session card PNG and save it to ``path``.

    Returns the path on success, "" on failure (never raises).
    """
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return ""
    try:
        image = Image.new("RGB", (CARD_WIDTH, CARD_HEIGHT), BG)
        draw = ImageDraw.Draw(image)
        # Accent bar across the top, emerald -> light emerald.
        steps = 120
        for i in range(steps):
            t = i / max(steps - 1, 1)
            colour = (
                round(ACCENT[0] + (ACCENT_LIGHT[0] - ACCENT[0]) * t),
                round(ACCENT[1] + (ACCENT_LIGHT[1] - ACCENT[1]) * t),
                round(ACCENT[2] + (ACCENT_LIGHT[2] - ACCENT[2]) * t),
            )
            x0 = i * CARD_WIDTH // steps
            x1 = (i + 1) * CARD_WIDTH // steps
            draw.rectangle([x0, 0, x1, 8], fill=colour)

        title_font = _load_font(True, 54)
        sub_font = _load_font(False, 28)
        label_font = _load_font(False, 26)
        value_font = _load_font(True, 34)
        note_font = _load_font(False, 26)

        draw.text((48, 34), "RAVEN MONITOR", font=title_font, fill=TEXT)
        subtitle = (
            f"{summary.title}  |  {summary.started_label}  |  "
            f"{format_duration(summary.duration_seconds)}")
        if alert_count:
            subtitle += (f"  |  {alert_count} temp alert"
                         f"{'s' if alert_count != 1 else ''}")
        draw.text((48, 104), subtitle, font=sub_font, fill=MUTED)

        # Stat grid: two columns, rows of label over value.
        stats: list[tuple[str, str]] = []
        if summary.has_fps:
            stats += [
                ("AVERAGE FPS", _fmt_fps(summary.avg_fps)),
                ("1% LOW FPS", _fmt_fps(summary.low_1pct_fps)),
                ("AVG FRAME TIME", _fmt_ms(summary.avg_frame_time_ms)),
                ("PEAK RAM USAGE", _fmt_percent(summary.peak_ram_percent)),
            ]
        stats += [
            ("AVG GPU TEMP", _fmt_temp(summary.avg_gpu_temp_c)),
            ("PEAK GPU TEMP", _fmt_temp(summary.peak_gpu_temp_c)),
            ("AVG CPU TEMP", _fmt_temp(summary.avg_cpu_temp_c)),
            ("PEAK CPU TEMP", _fmt_temp(summary.peak_cpu_temp_c)),
        ]
        if not summary.has_fps:
            stats += [
                ("AVG GPU USAGE", _fmt_percent(summary.avg_gpu_util_percent)),
                ("AVG CPU USAGE", _fmt_percent(summary.avg_cpu_util_percent)),
                ("PEAK RAM USAGE", _fmt_percent(summary.peak_ram_percent)),
            ]
        rows = (len(stats) + 1) // 2
        top = 170
        for i, (label, value) in enumerate(stats):
            col, row = i % 2, i // 2
            x = 48 + col * 560
            y = top + row * 80
            draw.text((x, y), label, font=label_font, fill=MUTED)
            draw.text((x, y + 30), value, font=value_font, fill=TEXT)

        # Bottom panel: advisor headline, or a clean bill of health.
        panel_y = top + rows * 80 + 18
        draw.rounded_rectangle(
            [48, panel_y, CARD_WIDTH - 48, CARD_HEIGHT - 48],
            radius=12, fill=PANEL, outline=BORDER, width=2)
        if recommendations:
            headline = recommendations[0]
            head = f"{headline.title}"
            body = headline.text
            colour = AMBER
        elif summary.duration_seconds >= 60:
            head = "Nothing stood out"
            body = "No sustained problems this session."
            colour = GREEN
        else:
            head = "Session summary"
            body = "Too short for recommendations."
            colour = MUTED
        draw.text((72, panel_y + 16), head, font=value_font, fill=colour)
        wrapped = _wrap(body, note_font, CARD_WIDTH - 144, draw)
        shown = wrapped[:2]
        if len(wrapped) > 2:
            shown[-1] = shown[-1].rstrip() + " …"
        for j, line in enumerate(shown):
            draw.text((72, panel_y + 62 + j * 34), line,
                      font=note_font, fill=TEXT)
        image.save(path, format="PNG")
        return path
    except Exception:
        return ""
