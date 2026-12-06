"""Raven Monitor — comparing two finished sessions side by side.

Pure logic, no tkinter and no new dependencies, so it can be
tested headless. Given two :class:`session.SessionSummary`
objects, :func:`compare_sessions` returns one row per metric:
what each session recorded, the difference, and whether the
difference is better, worse or neutral for the newer session
(session B is always the one being judged against session A).

Rules:
- Never invent a number. A metric missing from either session
  shows as "—" with the difference "only in A" / "only in B" /
  "no data" — never as zero.
- "Better" is per metric: more FPS is better, lower temperatures
  and frame times are better, usage and duration are neutral
  (a longer session is not better or worse, it is just longer).
- Differences smaller than the metric's display rounding are
  reported as "same".
"""

from __future__ import annotations

from dataclasses import dataclass

from .session import SessionSummary, format_duration


@dataclass
class CompareRow:
    """One metric, compared between two sessions."""

    label: str
    a_text: str  # session A (the older one, the baseline)
    b_text: str  # session B (the newer one, being judged)
    delta_text: str  # e.g. "+8 FPS", "-4 °C", "only in A", "—"
    verdict: str  # "better", "worse", "same", "neutral" or "missing"


def _fmt_fps(value: float | None) -> str:
    return f"{value:.0f} FPS" if value is not None else "—"


def _fmt_ms(value: float | None) -> str:
    return f"{value:.1f} ms" if value is not None else "—"


def _fmt_temp(value: float | None) -> str:
    return f"{value:.0f} °C" if value is not None else "—"


def _fmt_percent(value: float | None) -> str:
    return f"{value:.0f}%" if value is not None else "—"


def _fmt_frames(value: float | None) -> str:
    return f"{value:.0f}" if value is not None else "—"


def _delta_number(a: float | None, b: float | None, unit: str,
                  decimals: int = 0, higher_is_better: bool | None = True,
                  ) -> tuple[str, str]:
    """Difference text and verdict for one numeric metric.

    ``higher_is_better``: True when a bigger number is better
    (FPS), False when smaller is better (temperatures, frame
    time), None when the difference has no good/bad meaning
    (usage, duration).
    """
    if a is None and b is None:
        return "no data", "missing"
    if a is None:
        return "only in B", "missing"
    if b is None:
        return "only in A", "missing"
    diff = b - a
    if abs(diff) < 0.5 * (10 ** -decimals):
        return "same", "same"
    sign = "+" if diff > 0 else "-"
    text = f"{sign}{abs(diff):.{decimals}f} {unit}".strip()
    if higher_is_better is None:
        return text, "neutral"
    better = diff > 0 if higher_is_better else diff < 0
    return text, "better" if better else "worse"


# (label, getter, formatter, unit, decimals, higher_is_better)
_METRICS: list[tuple] = [
    ("Session length",
     lambda s: s.duration_seconds, None, "", 0, None),
    ("Average FPS",
     lambda s: s.avg_fps, _fmt_fps, "FPS", 0, True),
    ("1% Low FPS",
     lambda s: s.low_1pct_fps, _fmt_fps, "FPS", 0, True),
    ("0.1% Low FPS",
     lambda s: s.low_01pct_fps, _fmt_fps, "FPS", 0, True),
    ("Avg frame time",
     lambda s: s.avg_frame_time_ms, _fmt_ms, "ms", 1, False),
    ("Frame time p99",
     lambda s: s.frame_time_p99_ms, _fmt_ms, "ms", 1, False),
    ("Stuttered frames",
     lambda s: s.stutter_count if s.frames_total else None,
     _fmt_frames, "frames", 0, False),
    ("Avg GPU temp",
     lambda s: s.avg_gpu_temp_c, _fmt_temp, "°C", 0, False),
    ("Peak GPU temp",
     lambda s: s.peak_gpu_temp_c, _fmt_temp, "°C", 0, False),
    ("Avg CPU temp",
     lambda s: s.avg_cpu_temp_c, _fmt_temp, "°C", 0, False),
    ("Peak CPU temp",
     lambda s: s.peak_cpu_temp_c, _fmt_temp, "°C", 0, False),
    ("Avg GPU usage",
     lambda s: s.avg_gpu_util_percent, _fmt_percent, "%", 0, None),
    ("Avg CPU usage",
     lambda s: s.avg_cpu_util_percent, _fmt_percent, "%", 0, None),
    ("Peak RAM usage",
     lambda s: s.peak_ram_percent, _fmt_percent, "%", 0, False),
]


def compare_sessions(a: SessionSummary, b: SessionSummary,
                     ) -> list[CompareRow]:
    """Compare session B against session A, one row per metric."""
    rows: list[CompareRow] = []
    for label, getter, formatter, unit, decimals, higher_is_better in _METRICS:
        value_a = getter(a)
        value_b = getter(b)
        if label == "Session length":
            a_text = format_duration(value_a)
            b_text = format_duration(value_b)
            diff = value_b - value_a
            if abs(diff) < 1:
                delta_text, verdict = "same", "same"
            else:
                sign = "+" if diff > 0 else "-"
                delta_text = f"{sign}{format_duration(abs(diff))}"
                verdict = "neutral"
        else:
            a_text = formatter(value_a)
            b_text = formatter(value_b)
            delta_text, verdict = _delta_number(
                value_a, value_b, unit, decimals, higher_is_better)
        rows.append(CompareRow(label=label, a_text=a_text,
                               b_text=b_text, delta_text=delta_text,
                               verdict=verdict))
    return rows
