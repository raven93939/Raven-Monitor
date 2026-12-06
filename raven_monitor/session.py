"""Raven Monitor — gaming session recording, summaries and history.

A "session" is one stretch of play (or one stretch of monitoring):
on Windows it starts automatically when FPS tracking starts and
ends when tracking stops or the game exits; on any platform the
user can also start and end one by hand with the "Start session"
button. Either way the recorder collects one entry per refresh
tick, and at the end produces a :class:`SessionSummary` — duration,
average / peak hardware readings, FPS statistics (Windows only)
and the "sustained share" of each reading that was in a problem
range, which the upgrade advisor in ``advisor.py`` works from.

Storage: finished sessions are kept in ``sessions.json`` next to
``config.json`` (the project root, frozen-aware — see
``paths.project_root``). The file is user data, git-ignored, and a
missing or corrupt file simply means "no history yet" — the app
never fails to start because of it.

Rules:
- Never invent a reading. A metric with no valid samples is None
  in the summary, and the advisor never recommends on missing data.
- FPS fields are only filled when FPS tracking actually captured
  frames. On Linux (no PresentMon) they stay None and the UI
  omits the FPS rows entirely — see app.py.
- Summaries are plain data: they can be built by hand in tests,
  saved to JSON, loaded back, and re-analysed by the advisor
  without the recorder.
"""

from __future__ import annotations

import json
import math
import os
import time
from array import array
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from .paths import project_root

SESSIONS_FILENAME = "sessions.json"

# How many finished sessions to keep in sessions.json. Old ones are
# dropped, oldest first — the file stays small and the history view
# stays a recent list, not an archive.
MAX_STORED_SESSIONS = 20

# --- Measurement thresholds -------------------------------------------------
# What counts as "hot", "pinned" or "nearly full" for one sample.
# These live here because the recorder measures the sustained share
# of samples past each line; advisor.py owns the decision thresholds
# (how large a share has to be before it is worth flagging).

HOT_GPU_TEMP_C = 80.0
HOT_CPU_TEMP_C = 85.0
PINNED_UTIL_PERCENT = 95.0
HIGH_RAM_PERCENT = 90.0


def _mean(values: Sequence[float]) -> float | None:
    """Mean of a list, or None when there are no values."""
    if not values:
        return None
    return sum(values) / len(values)


def _peak(values: Sequence[float]) -> float | None:
    """Maximum of a list, or None when there are no values."""
    if not values:
        return None
    return max(values)


def _share_at_or_above(values: Sequence[float], line: float) -> float:
    """Fraction of values at or above ``line`` (0.0 when no values)."""
    if not values:
        return 0.0
    return sum(1 for value in values if value >= line) / len(values)


def format_duration(seconds: float) -> str:
    """Short human duration: "2h 32m", "12m 05s" or "38s"."""
    total = max(int(seconds), 0)
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


@dataclass
class SessionSummary:
    """One finished session, ready to display, store and analyse.

    Every reading is None (and every share 0.0) when the session
    had no valid samples for that metric — never a guessed number.
    FPS fields are None on Linux and whenever no frames were
    captured; ``has_fps`` says whether any FPS data exists at all.
    """

    process_name: str | None = None
    started_at: float = 0.0
    ended_at: float = 0.0
    duration_seconds: float = 0.0
    sample_count: int = 0

    # FPS (Windows only, from the FpsTracker at session end).
    avg_fps: float | None = None
    low_1pct_fps: float | None = None
    low_01pct_fps: float | None = None
    avg_frame_time_ms: float | None = None
    frame_time_median_ms: float | None = None
    frame_time_p95_ms: float | None = None
    frame_time_p99_ms: float | None = None
    # Stutter: frames slower than twice the median frame time.
    stutter_count: int = 0
    stutter_rate: float | None = None
    frames_total: int = 0

    # Hardware: session means and peaks (valid samples only).
    avg_gpu_temp_c: float | None = None
    peak_gpu_temp_c: float | None = None
    avg_cpu_temp_c: float | None = None
    peak_cpu_temp_c: float | None = None
    avg_gpu_util_percent: float | None = None
    avg_cpu_util_percent: float | None = None
    peak_ram_percent: float | None = None

    # Sustained shares: fraction of valid samples at or above the
    # measurement lines in this module. The advisor reads these —
    # a brief spike cannot push a share over its decision line.
    gpu_temp_hot_share: float = 0.0
    cpu_temp_hot_share: float = 0.0
    cpu_pinned_share: float = 0.0
    gpu_pinned_share: float = 0.0
    ram_high_share: float = 0.0

    # How many valid samples each share is based on, so the advisor
    # can refuse to judge a metric it barely saw.
    gpu_temp_samples: int = 0
    cpu_temp_samples: int = 0
    cpu_util_samples: int = 0
    gpu_util_samples: int = 0
    ram_samples: int = 0

    @property
    def has_fps(self) -> bool:
        """True when the session captured any frames at all."""
        return self.frames_total > 0 and self.avg_fps is not None

    @property
    def started_label(self) -> str:
        """Local start time for display, e.g. "2026-12-06 14:32"."""
        if not self.started_at:
            return "—"
        try:
            return datetime.fromtimestamp(self.started_at).strftime(
                "%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            return "—"

    @property
    def title(self) -> str:
        """Short title for the history list, e.g. "game.exe"."""
        return self.process_name or "Hardware session"

    # -- JSON -----------------------------------------------------------------

    def to_dict(self) -> dict:
        """Plain dict for sessions.json (all values JSON-safe)."""
        return {
            "process_name": self.process_name,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "duration_seconds": round(self.duration_seconds, 1),
            "sample_count": self.sample_count,
            "avg_fps": self.avg_fps,
            "low_1pct_fps": self.low_1pct_fps,
            "low_01pct_fps": self.low_01pct_fps,
            "avg_frame_time_ms": self.avg_frame_time_ms,
            "frame_time_median_ms": self.frame_time_median_ms,
            "frame_time_p95_ms": self.frame_time_p95_ms,
            "frame_time_p99_ms": self.frame_time_p99_ms,
            "stutter_count": self.stutter_count,
            "stutter_rate": self.stutter_rate,
            "frames_total": self.frames_total,
            "avg_gpu_temp_c": self.avg_gpu_temp_c,
            "peak_gpu_temp_c": self.peak_gpu_temp_c,
            "avg_cpu_temp_c": self.avg_cpu_temp_c,
            "peak_cpu_temp_c": self.peak_cpu_temp_c,
            "avg_gpu_util_percent": self.avg_gpu_util_percent,
            "avg_cpu_util_percent": self.avg_cpu_util_percent,
            "peak_ram_percent": self.peak_ram_percent,
            "gpu_temp_hot_share": round(self.gpu_temp_hot_share, 4),
            "cpu_temp_hot_share": round(self.cpu_temp_hot_share, 4),
            "cpu_pinned_share": round(self.cpu_pinned_share, 4),
            "gpu_pinned_share": round(self.gpu_pinned_share, 4),
            "ram_high_share": round(self.ram_high_share, 4),
            "gpu_temp_samples": self.gpu_temp_samples,
            "cpu_temp_samples": self.cpu_temp_samples,
            "cpu_util_samples": self.cpu_util_samples,
            "gpu_util_samples": self.gpu_util_samples,
            "ram_samples": self.ram_samples,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "SessionSummary":
        """Rebuild a summary from a stored dict; bad data -> empty one.

        Every field is coerced to its type (or its default) first,
        so a hand-edited or half-written sessions.json can never
        crash the Sessions window, compare or share with a
        wrong-typed value — the worst a bad file does is show an
        empty session. Non-finite numbers (NaN / inf, which
        Python's json will happily read) are treated as missing.
        """
        if not isinstance(data, dict):
            return cls()
        name = data.get("process_name")
        known = {
            "process_name": (
                name.strip() if isinstance(name, str) and name.strip()
                else None),
        }
        # Timestamps and duration must be real numbers (0.0 when
        # missing or unusable); the metrics below may be None.
        for key in ("started_at", "ended_at", "duration_seconds"):
            known[key] = _as_float(data.get(key), 0.0)
        # Metrics: a number, or None when missing / unusable.
        for key in ("avg_fps", "low_1pct_fps", "low_01pct_fps",
                    "avg_frame_time_ms", "frame_time_median_ms",
                    "frame_time_p95_ms", "frame_time_p99_ms",
                    "stutter_rate", "avg_gpu_temp_c", "peak_gpu_temp_c",
                    "avg_cpu_temp_c", "peak_cpu_temp_c",
                    "avg_gpu_util_percent", "avg_cpu_util_percent",
                    "peak_ram_percent"):
            known[key] = _as_float(data.get(key))
        # Shares are fractions of the session: clamp them to 0..1.
        for key in ("gpu_temp_hot_share", "cpu_temp_hot_share",
                    "cpu_pinned_share", "gpu_pinned_share",
                    "ram_high_share"):
            known[key] = max(0.0, min(1.0, _as_float(data.get(key), 0.0)))
        # Counts are whole numbers, 0 when missing / unusable.
        for key in ("sample_count", "frames_total", "stutter_count",
                    "gpu_temp_samples", "cpu_temp_samples",
                    "cpu_util_samples", "gpu_util_samples",
                    "ram_samples"):
            known[key] = _as_int(data.get(key), 0)
        try:
            return cls(**known)
        except TypeError:
            return cls()


def _as_float(value: object, default: float | None = None) -> float | None:
    """A value as a finite float, or ``default`` when it is not one.

    Booleans are not numbers here (True is 1 in Python, but a
    "True" temperature is a corrupt file, not a reading).
    """
    if value is None or isinstance(value, bool):
        return default
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


def _as_int(value: object, default: int = 0) -> int:
    """A value as a whole number, or ``default`` when it is not one."""
    if value is None or isinstance(value, bool):
        return default
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    return number


class SessionRecorder:
    """Collects one session's samples and builds its summary.

    ``add_sample`` accepts anything with the same attributes as a
    ``collector.Sample`` (duck-typed, so tests can pass fakes and
    this module never imports the collector). Call ``finish`` once
    the session ends — with the tracker's final ``FpsStats`` on
    Windows, or nothing on Linux — and the recorder is done.
    """

    def __init__(self, process_name: str | None = None) -> None:
        self.process_name = process_name
        self._started_wall = time.time()
        self._started_mono = time.monotonic()
        # Compact C-double arrays, not lists of Python float
        # objects: a 3-hour session (10,800 ticks) keeps five
        # readings per tick, and arrays store those as 8 bytes
        # each instead of ~32 bytes per float object. Everything
        # that reads them (mean / peak / share) only iterates
        # them, so the change is invisible outside this class.
        self._cpu_temp: array = array("d")
        self._gpu_temp: array = array("d")
        self._cpu_util: array = array("d")
        self._gpu_util: array = array("d")
        self._ram_percent: array = array("d")
        self._sample_count = 0
        self._finished = False

    @property
    def running(self) -> bool:
        """True between construction and ``finish``."""
        return not self._finished

    @property
    def elapsed_seconds(self) -> float:
        """Seconds since the session started."""
        return time.monotonic() - self._started_mono

    def add_sample(self, sample) -> None:
        """Record one refresh tick's readings (None values skipped)."""
        if self._finished:
            return
        self._sample_count += 1
        if getattr(sample, "cpu_temp_c", None) is not None:
            self._cpu_temp.append(float(sample.cpu_temp_c))
        if getattr(sample, "gpu_temp_c", None) is not None:
            self._gpu_temp.append(float(sample.gpu_temp_c))
        if getattr(sample, "cpu_percent", None) is not None:
            self._cpu_util.append(float(sample.cpu_percent))
        if getattr(sample, "gpu_util_percent", None) is not None:
            self._gpu_util.append(float(sample.gpu_util_percent))
        if getattr(sample, "ram_percent", None) is not None:
            self._ram_percent.append(float(sample.ram_percent))

    def finish(self, fps_stats=None) -> SessionSummary:
        """Build the session summary. Safe to call twice (same result)."""
        if self._finished and hasattr(self, "_summary"):
            return self._summary
        self._finished = True
        ended_wall = time.time()
        duration = max(time.monotonic() - self._started_mono, 0.0)

        summary = SessionSummary(
            process_name=self.process_name,
            started_at=self._started_wall,
            ended_at=ended_wall,
            duration_seconds=duration,
            sample_count=self._sample_count,
            avg_gpu_temp_c=_mean(self._gpu_temp),
            peak_gpu_temp_c=_peak(self._gpu_temp),
            avg_cpu_temp_c=_mean(self._cpu_temp),
            peak_cpu_temp_c=_peak(self._cpu_temp),
            avg_gpu_util_percent=_mean(self._gpu_util),
            avg_cpu_util_percent=_mean(self._cpu_util),
            peak_ram_percent=_peak(self._ram_percent),
            gpu_temp_hot_share=_share_at_or_above(
                self._gpu_temp, HOT_GPU_TEMP_C),
            cpu_temp_hot_share=_share_at_or_above(
                self._cpu_temp, HOT_CPU_TEMP_C),
            cpu_pinned_share=_share_at_or_above(
                self._cpu_util, PINNED_UTIL_PERCENT),
            gpu_pinned_share=_share_at_or_above(
                self._gpu_util, PINNED_UTIL_PERCENT),
            ram_high_share=_share_at_or_above(
                self._ram_percent, HIGH_RAM_PERCENT),
            gpu_temp_samples=len(self._gpu_temp),
            cpu_temp_samples=len(self._cpu_temp),
            cpu_util_samples=len(self._cpu_util),
            gpu_util_samples=len(self._gpu_util),
            ram_samples=len(self._ram_percent),
        )
        if fps_stats is not None:
            summary.avg_fps = getattr(fps_stats, "average_fps", None)
            summary.low_1pct_fps = getattr(fps_stats, "low_1pct_fps", None)
            summary.low_01pct_fps = getattr(
                fps_stats, "low_01pct_fps", None)
            summary.avg_frame_time_ms = getattr(
                fps_stats, "frame_time_avg_ms", None)
            summary.frame_time_median_ms = getattr(
                fps_stats, "frame_time_median_ms", None)
            summary.frame_time_p95_ms = getattr(
                fps_stats, "frame_time_p95_ms", None)
            summary.frame_time_p99_ms = getattr(
                fps_stats, "frame_time_p99_ms", None)
            summary.stutter_count = int(
                getattr(fps_stats, "stutter_count", 0) or 0)
            summary.stutter_rate = getattr(
                fps_stats, "stutter_rate", None)
            summary.frames_total = int(
                getattr(fps_stats, "frames_total", 0) or 0)
        self._summary = summary
        return summary


# ---------------------------------------------------------------------------
# History storage — sessions.json in the project root
# ---------------------------------------------------------------------------

def default_sessions_path() -> str:
    """Path of ``sessions.json`` in the project root (next to config.json)."""
    return os.path.join(project_root(), SESSIONS_FILENAME)


class SessionStore:
    """Loads / saves finished sessions (newest last in the file).

    Every method is failure-tolerant: a missing or corrupt file
    reads as an empty history, and a failed write returns False
    instead of raising.
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_sessions_path()

    def load(self) -> list[SessionSummary]:
        """All stored sessions, oldest first; [] on missing/corrupt file."""
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [SessionSummary.from_dict(item) for item in data]

    def save(self, summary: SessionSummary) -> bool:
        """Append one session, keeping at most MAX_STORED_SESSIONS."""
        sessions = self.load()
        sessions.append(summary)
        sessions = sessions[-MAX_STORED_SESSIONS:]
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump([s.to_dict() for s in sessions], fh, indent=2)
                fh.write("\n")
        except OSError:
            return False
        return True
