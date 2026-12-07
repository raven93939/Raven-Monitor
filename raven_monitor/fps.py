"""Raven Monitor — FPS tracking via Microsoft PresentMon.

FPS is captured from real frame-presentation events, not estimated
from GPU utilisation. On Windows, PresentMon (free, open source, MIT
licence, from Intel / GameTechDev) traces the ETW events raised every
time an application presents a frame, and reports one CSV row per
frame. Raven Monitor reads those rows live from PresentMon's stdout
and turns the per-frame times into FPS statistics.

PresentMon CSV format (verified against the PresentMon console-app
documentation, GameTechDev/PresentMon, README-ConsoleApplication.md):
- Launched with ``--v1_metrics`` the CSV has one row per presented
  frame, with columns including ``Application``, ``ProcessID``,
  ``Dropped``, ``TimeInSeconds`` and ``MsBetweenPresents``.
- ``MsBetweenPresents`` is the time, in milliseconds, between this
  Present() call and the previous one — i.e. the frame time. This is
  the value all FPS maths here is built on.
- ``Dropped`` is 1 for a frame that was rendered but never displayed;
  dropped frames are skipped for the statistics below, because they
  were never shown on screen.
- The first frame of a capture has no previous present, so its
  ``MsBetweenPresents`` is 0 / blank and is skipped.
- PresentMon 2.x default (v2) metrics use the same column names
  (``MsBetweenPresents`` etc.), so the parser matches column names
  case-insensitively and accepts either.
- PresentMon needs ETW access: run as administrator, or as a user in
  the "Performance Log Users" group, otherwise it fails with
  "failed to start trace session (access denied)".

Metric definitions used here (also documented in README.md):
- Current FPS: number of frames presented in the last 1.0 second.
  Needs at least 2 frames in that window, otherwise None.
- Average FPS: 1000 divided by the mean frame time over the
  session — the standard PresentMon way ("average the
  MsBetweenPresents column and invert it"). Needs at least 2
  frames, otherwise None.
- 1% Low FPS: the 1st percentile of per-frame FPS over the
  current session (since tracking started, up to the most recent
  10,000 frames). Each frame contributes its own FPS
  (1000 / its frame time in ms); the 1st percentile of those
  values is the FPS during the worst 1% of frames. Needs at
  least 100 frames, otherwise None — with fewer frames a
  percentile is not meaningful. (Taking the 99th percentile of
  frame times instead would miss a slow tail when exactly 1% of
  frames are slow, so the FPS percentile is used.)
- 0.1% Low FPS: the same idea for the worst 0.1% of frames.
  Needs at least 1,000 frames — 0.1% of 1,000 is one frame, so
  with fewer frames there is not even one frame in the tail to
  measure. Shows N/A until then.
- Frame-time percentiles: the median, 95th and 99th percentile
  frame times (ms) over the session. The median is the typical
  frame; p95/p99 show how bad the slow tail gets.
- Stutter: a frame counts as a stutter when its frame time is
  more than twice the session median frame time (the
  CapFrameX-style rule — a single hitch that takes twice as
  long as a typical frame is felt as a hitch). ``stutter_count``
  is how many frames stuttered, ``stutter_rate`` is their share
  of all frames in the window.
- Frame time (ms): the most recent frame's MsBetweenPresents, and
  the session mean is available as ``frame_time_avg_ms``.

Rules:
- Never invent FPS. If PresentMon is not installed, no game is
  running, the target process exits, or PresentMon errors, every
  FPS value is None and the UI shows "N/A".
- No game, process, hardware, resolution, refresh rate or FPS
  target is hardcoded anywhere here. The target process comes
  from the user (typed, or auto-detected from the foreground
  window), and all numbers come from live PresentMon rows.
- Windows only. On other platforms the tracker reports
  "not available" and all values stay None.
"""

from __future__ import annotations

import csv
import io
import math
import os
import platform
import shutil
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass

from .paths import project_root

# FPS tracking is Windows-only: it needs PresentMon, which traces
# Windows ETW frame-presentation events and has no Linux build.
# The Linux build of Raven Monitor omits every PresentMon-dependent
# feature (FPS cards, FPS chart, FPS tracking row, FPS toggles)
# instead of showing them as N/A — see app.py / settings.py.
# This is the one platform gate for that; nothing else in this
# module changes behaviour on Linux.
FPS_SUPPORTED = platform.system() == "Windows"


def fps_supported() -> bool:
    """True on Windows, where FPS tracking via PresentMon can work."""
    return FPS_SUPPORTED


def is_elevated() -> bool | None:
    """True when this process runs elevated (Windows admin).

    Returns None when the check cannot run at all (unexpected
    error) — the caller treats that as "unknown", not "no".
    False on non-Windows.
    """
    if platform.system() != "Windows":
        return False
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return None


def in_performance_log_users() -> bool | None:
    """True when the user is in "Performance Log Users" (Windows).

    PresentMon's ETW session needs either elevation or this
    group, so this is the second half of the pre-flight check.
    Checked with CheckTokenMembership against the well-known SID
    S-1-5-32-559, so it works whatever the group is called in
    the local language. None when the check cannot run.
    False on non-Windows.
    """
    if platform.system() != "Windows":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        advapi32 = ctypes.windll.advapi32
        # SECURITY_NT_AUTHORITY {0,0,0,0,0,5}, sub-authorities
        # SECURITY_BUILTIN_DOMAIN_RID (32) and
        # DOMAIN_ALIAS_RID_PERFLOG_USERS (559).
        authority = (ctypes.c_byte * 6)(0, 0, 0, 0, 0, 5)
        sid = wintypes.LPVOID()
        ok = advapi32.AllocateAndInitializeSid(
            ctypes.byref(authority), 2, 32, 559,
            0, 0, 0, 0, 0, 0, ctypes.byref(sid))
        if not ok or not sid:
            return None
        try:
            member = wintypes.BOOL()
            if not advapi32.CheckTokenMembership(
                    None, sid, ctypes.byref(member)):
                return None
            return bool(member.value)
        finally:
            try:
                advapi32.FreeSid(sid)
            except Exception:
                pass
    except Exception:
        return None


def etw_allowed() -> bool:
    """True when this process can start an ETW trace session.

    PresentMon needs elevation or "Performance Log Users"
    membership. When a check cannot run (None), fail open and
    launch anyway — PresentMon's own error, now captured from
    its stderr, is the backstop that says so. False on
    non-Windows, where ETW does not exist.
    """
    if platform.system() != "Windows":
        return False
    elevated = is_elevated()
    if elevated:
        return True
    plu = in_performance_log_users()
    if plu:
        return True
    # Either check undecided (None) — do not block the launch
    # on a check that could not run.
    return elevated is None or plu is None

# Frame times outside this range cannot be real presents (a frame
# faster than 0.1 ms would be >10,000 FPS; slower than 1000 ms
# would be <1 FPS for a whole second) — treat them as bad rows.
_MIN_FRAME_TIME_MS = 0.1
_MAX_FRAME_TIME_MS = 1000.0

# 1% Low needs at least this many frames in the session, otherwise
# the 99th percentile is not meaningful.
_MIN_FRAMES_FOR_1PCT_LOW = 100

# 0.1% Low needs at least this many frames: 0.1% of 1,000 frames
# is one frame, so with fewer frames there is not even one frame
# in the tail to measure — the value would be a guess.
_MIN_FRAMES_FOR_01PCT_LOW = 1000

# A frame counts as a stutter when it takes more than this many
# times the session median frame time (CapFrameX-style rule).
STUTTER_MEDIAN_MULTIPLE = 2.0

# How many frame times to keep for the session percentile. 10,000
# frames is ~3 minutes at 60 FPS; older frames are dropped from the
# percentile window (and noted in the docstring above as "the
# current session" — in practice the most recent 10,000 frames).
_MAX_SESSION_FRAMES = 10_000


def _short_failure_reason(first_error: str) -> str:
    """One-line failure reason for the FPS cards' N/A note.

    Short on purpose — the card note has no wraplength. An
    access-denied error names the fix; anything else quotes
    PresentMon's own first line (truncated); with no line at
    all, the note points at the FPS status label, where the
    full message lives.
    """
    lowered = first_error.lower()
    if "denied" in lowered or "admin" in lowered:
        return "Needs administrator rights"
    if first_error:
        return f"PresentMon error: {first_error[:60]}"
    return "PresentMon stopped — see FPS status"


# ---------------------------------------------------------------------------
# Pure parsing / statistics — no subprocess, no OS, fully testable
# ---------------------------------------------------------------------------

def _to_float(value: object) -> float | None:
    """Best-effort float from a CSV cell ("16.7", "N/A", "" -> None)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text or text.upper() in ("N/A", "NA", "NULL", "-"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _norm_header(name: str) -> str:
    """Normalise a CSV header for comparison: lower-case, alphanumerics."""
    return "".join(ch for ch in name.lower() if ch.isalnum())


def parse_presentmon_row(row: dict) -> float | None:
    """Frame time in ms from one PresentMon CSV row dict, or None.

    The row is a ``csv.DictReader`` row. Prefers ``MsBetweenPresents``
    (the frame time); falls back to ``MsBetweenDisplayChange`` only
    if MsBetweenPresents is absent. Skips dropped frames
    (``Dropped`` == 1) and the first frame of a capture
    (MsBetweenPresents == 0 / blank). Returns None for any row that
    cannot be used as a real frame time.
    """
    # Normalise keys once: {"msbetweenpresents": "16.7", ...}
    norm = {}
    for key, value in row.items():
        if key is None:
            continue
        norm[_norm_header(str(key))] = value

    dropped = _to_float(norm.get("dropped"))
    if dropped is not None and dropped != 0:
        return None

    frame_ms = _to_float(norm.get("msbetweenpresents"))
    if frame_ms is None:
        frame_ms = _to_float(norm.get("msbetweendisplaychange"))
    if frame_ms is None:
        return None
    if not (_MIN_FRAME_TIME_MS <= frame_ms <= _MAX_FRAME_TIME_MS):
        return None
    return frame_ms


def parse_presentmon_csv_text(text: str) -> list[float]:
    """All usable frame times (ms) from a block of PresentMon CSV text.

    Used for offline analysis and for tests. The header row is
    matched by name, so column order does not matter.
    """
    frame_times: list[float] = []
    try:
        reader = csv.DictReader(io.StringIO(text.strip()))
    except Exception:
        return frame_times
    for row in reader:
        frame_ms = parse_presentmon_row(row)
        if frame_ms is not None:
            frame_times.append(frame_ms)
    return frame_times


def percentile(sorted_values: list[float], pct: float) -> float | None:
    """Nearest-rank percentile of an already-sorted list, or None."""
    if not sorted_values:
        return None
    if not 0.0 <= pct <= 100.0:
        return None
    rank = math.ceil(pct / 100.0 * len(sorted_values))
    rank = max(1, min(rank, len(sorted_values)))
    return sorted_values[rank - 1]


@dataclass
class FpsStats:
    """One snapshot of FPS statistics; all None when unavailable."""

    current_fps: float | None = None
    average_fps: float | None = None
    low_1pct_fps: float | None = None
    low_01pct_fps: float | None = None
    frame_time_ms: float | None = None
    frame_time_avg_ms: float | None = None
    frame_time_median_ms: float | None = None
    frame_time_p95_ms: float | None = None
    frame_time_p99_ms: float | None = None
    stutter_count: int = 0
    stutter_rate: float | None = None
    frames_total: int = 0
    session_seconds: float = 0.0


class FrameStats:
    """Accumulates frame times and computes FPS statistics.

    Thread-safe: PresentMon's reader thread calls ``add_frame`` while
    the UI thread calls ``stats``.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        # (monotonic timestamp, frame time ms) for the last 1 s window
        # and for the session totals.
        self._recent: deque = deque()
        self._session_times: deque = deque(maxlen=_MAX_SESSION_FRAMES)
        self._frames_total = 0
        self._first_time: float | None = None
        self._last_time: float | None = None
        self._last_frame_ms: float | None = None

    def add_frame(self, frame_ms: float, timestamp: float | None = None) -> None:
        """Record one presented frame."""
        if frame_ms is None or not (
            _MIN_FRAME_TIME_MS <= frame_ms <= _MAX_FRAME_TIME_MS
        ):
            return
        now = timestamp if timestamp is not None else time.monotonic()
        with self._lock:
            self._recent.append((now, frame_ms))
            self._session_times.append(frame_ms)
            self._frames_total += 1
            if self._first_time is None:
                self._first_time = now
            self._last_time = now
            self._last_frame_ms = frame_ms

    def reset(self) -> None:
        """Clear all accumulated frames (new tracking session)."""
        with self._lock:
            self._recent.clear()
            self._session_times.clear()
            self._frames_total = 0
            self._first_time = None
            self._last_time = None
            self._last_frame_ms = None

    def stats(self, now: float | None = None) -> FpsStats:
        """Current / Average / 1% Low FPS from the frames recorded."""
        now = now if now is not None else time.monotonic()
        with self._lock:
            recent = [(t, ms) for t, ms in self._recent if now - t <= 1.0]
            # Drop stale entries so the deque does not grow unbounded.
            while self._recent and now - self._recent[0][0] > 1.0:
                self._recent.popleft()
            session = list(self._session_times)
            total = self._frames_total
            first = self._first_time
            last = self._last_time
            last_frame = self._last_frame_ms

        current: float | None = None
        if len(recent) >= 2:
            current = float(len(recent))

        average: float | None = None
        session_seconds = 0.0
        if total >= 2 and first is not None and last is not None:
            session_seconds = last - first

        low_1pct: float | None = None
        low_01pct: float | None = None
        frame_avg: float | None = None
        frame_median: float | None = None
        frame_p95: float | None = None
        frame_p99: float | None = None
        stutter_count = 0
        stutter_rate: float | None = None
        if session:
            frame_avg = sum(session) / len(session)
            # Average FPS = 1000 / mean frame time (the standard
            # PresentMon definition). Using frames / span instead
            # would read high for short sessions (2 frames over one
            # 16.7 ms interval would claim 120 FPS at 60 FPS).
            if total >= 2 and frame_avg > 0:
                average = 1000.0 / frame_avg
            # 1% Low = 1st percentile of per-frame FPS. Each frame
            # contributes 1000 / its frame time; the slowest 1% of
            # frames sit at the bottom of that distribution.
            sorted_times = sorted(session)
            frame_median = percentile(sorted_times, 50.0)
            frame_p95 = percentile(sorted_times, 95.0)
            frame_p99 = percentile(sorted_times, 99.0)
            # Stutter: frames taking more than twice the median
            # frame time. Strictly greater — a frame at exactly
            # twice the median is slow, but not a hitch.
            if frame_median is not None and frame_median > 0:
                limit = STUTTER_MEDIAN_MULTIPLE * frame_median
                stutter_count = sum(
                    1 for ms in session if ms > limit)
                stutter_rate = stutter_count / len(session)
            if len(session) >= _MIN_FRAMES_FOR_1PCT_LOW:
                per_frame_fps = sorted(1000.0 / ms for ms in session)
                low_1pct = percentile(per_frame_fps, 1.0)
                # 0.1% Low needs a thousand frames before the tail
                # it measures even exists (see the constant above).
                if len(session) >= _MIN_FRAMES_FOR_01PCT_LOW:
                    low_01pct = percentile(per_frame_fps, 0.1)

        return FpsStats(
            current_fps=current,
            average_fps=average,
            low_1pct_fps=low_1pct,
            low_01pct_fps=low_01pct,
            frame_time_ms=last_frame,
            frame_time_avg_ms=frame_avg,
            frame_time_median_ms=frame_median,
            frame_time_p95_ms=frame_p95,
            frame_time_p99_ms=frame_p99,
            stutter_count=stutter_count,
            stutter_rate=stutter_rate,
            frames_total=total,
            session_seconds=session_seconds,
        )


# ---------------------------------------------------------------------------
# PresentMon discovery and process targeting
# ---------------------------------------------------------------------------

def find_presentmon() -> str | None:
    """Full path to PresentMon, or None if it is not installed.

    Looks on PATH for the console executable (any of its common
    names) and in a ``tools/`` folder next to the project root, so
    users can drop PresentMon there without editing PATH. The
    executable is never downloaded by this app.
    """
    for name in ("PresentMon", "PresentMon-2.6.1-x64", "PresentMon-2.3.1-x64", "presentmon",
                 "PresentMon.exe", "presentmon.exe"):
        found = shutil.which(name)
        if found:
            return found
    root = project_root()
    for candidate in (
        os.path.join(root, "tools", "PresentMon.exe"),
        os.path.join(root, "tools", "presentmon.exe"),
        os.path.join(root, "tools", "PresentMon"),
        os.path.join(root, "tools", "presentmon"),
    ):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def presentmon_available() -> bool:
    """True when PresentMon can be found on this machine."""
    return find_presentmon() is not None


def _foreground_window_info():
    """Foreground window: (process name, window rect, monitor rect).

    Windows only, via Win32. Rects are (left, top, right, bottom).
    The monitor rect is the monitor the window is on, so a game
    fullscreen on a second monitor still counts as fullscreen.
    Returns None on other platforms or on any failure.
    """
    if platform.system() != "Windows":
        return None
    try:
        import ctypes
        import ctypes.wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = ctypes.wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value:
            return None
        import psutil

        name = psutil.Process(pid.value).name()
        rect = ctypes.wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return None
        window_rect = (rect.left, rect.top, rect.right, rect.bottom)
        # Monitor the window is on (MONITOR_DEFAULTTONEAREST = 2).
        monitor_rect = None
        monitor = user32.MonitorFromWindow(hwnd, 2)
        if monitor:
            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.wintypes.DWORD),
                    ("rcMonitor", ctypes.wintypes.RECT),
                    ("rcWork", ctypes.wintypes.RECT),
                    ("dwFlags", ctypes.wintypes.DWORD),
                ]

            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                r = info.rcMonitor
                monitor_rect = (r.left, r.top, r.right, r.bottom)
        if monitor_rect is None:
            # Fall back to the primary screen size.
            monitor_rect = (
                0,
                0,
                user32.GetSystemMetrics(0),
                user32.GetSystemMetrics(1),
            )
        return (name, window_rect, monitor_rect)
    except Exception:
        return None


def auto_detect_target() -> str | None:
    """Exe name of the foreground window's process, or None.

    Windows only, via the Win32 foreground window. This is only a
    suggestion to pre-fill the target field — any process can be a
    game, and the user can type any exe name instead. Returns None
    on other platforms or when the foreground process cannot be
    identified.
    """
    info = _foreground_window_info()
    return info[0] if info else None


# ---------------------------------------------------------------------------
# Game detection — is a game running right now?
#
# Heuristic (deliberately conservative — a wrong "track this?"
# prompt is worse than no prompt):
#   1. The foreground window's process must not be a known non-game
#      app (see _NON_GAME_PROCESSES: system shell, browsers,
#      launchers/stores, chat, editors, Raven Monitor itself).
#   2. The foreground window must cover (nearly) the whole monitor
#      it is on — a strong game signal for fullscreen / borderless
#      fullscreen games.
# Both must hold, otherwise detect_running_game() returns None and
# the app never prompts. No game name is ever hardcoded: anything
# fullscreen that is not on the exclusion list counts.
#
# Limits, by design:
# - Windowed games are NOT detected (their window does not cover
#   the screen). Use Detect, Browse or type the name for those.
# - A fullscreen non-game app that is not on the exclusion list
#   (e.g. a fullscreen slideshow) can still trigger a prompt —
#   which is why the prompt is a question, not an auto-start.
# - Only the foreground window is considered; a game running
#   behind another window is not detected.
# ---------------------------------------------------------------------------

_NON_GAME_PROCESSES = frozenset({
    # Windows shell / system
    "explorer.exe", "dwm.exe", "shellexperiencehost.exe",
    "startmenuexperiencehost.exe", "searchui.exe", "searchhost.exe",
    "taskmgr.exe", "sihost.exe", "textinputhost.exe",
    "applicationframehost.exe", "fontdrvhost.exe", "csrss.exe",
    "winlogon.exe", "wininit.exe", "services.exe", "lsass.exe",
    "smss.exe", "spoolsv.exe", "audiodg.exe",
    # Raven Monitor itself (and the interpreter when run from source)
    "ravenmonitor.exe", "python.exe", "pythonw.exe",
    # Browsers (a fullscreen video in a browser is not a game)
    "chrome.exe", "msedge.exe", "firefox.exe", "brave.exe",
    "opera.exe", "arc.exe", "vivaldi.exe", "whale.exe",
    # Game launchers / stores (the launcher is not the game)
    "steam.exe", "steamwebhelper.exe", "epicgameslauncher.exe",
    "origin.exe", "eaapp.exe", "eadesktop.exe", "battle.net.exe",
    "battlenet.exe", "ubisoftconnect.exe", "goggalaxy.exe",
    "riotclientservices.exe", "minecraftlauncher.exe",
    # Chat / media / streaming
    "discord.exe", "discordcanary.exe", "discordptb.exe",
    "spotify.exe", "slack.exe", "teams.exe", "telegram.exe",
    "whatsapp.exe", "zoom.exe", "obs64.exe", "obs32.exe",
    # Editors, office, documents, media players
    "code.exe", "notepad.exe", "notepad++.exe", "devenv.exe",
    "powerpnt.exe", "winword.exe", "excel.exe", "outlook.exe",
    "onenote.exe", "acrobat.exe", "acrord32.exe", "vlc.exe",
    "wmplayer.exe",
})

# A window counts as (nearly) fullscreen when it covers at least
# this share of its monitor's width and height. 0.95 leaves room
# for a visible taskbar / window border on borderless games.
_FULLSCREEN_COVERAGE = 0.95


def is_excluded_process(name: str | None) -> bool:
    """True when ``name`` is a known non-game process (or empty)."""
    if not name:
        return True
    return name.strip().lower() in _NON_GAME_PROCESSES


def is_fullscreen_rect(rect, monitor_rect) -> bool:
    """True when ``rect`` covers (nearly) all of ``monitor_rect``.

    Both are (left, top, right, bottom). Pure geometry, no OS calls.
    """
    try:
        left, top, right, bottom = rect
        mleft, mtop, mright, mbottom = monitor_rect
    except Exception:
        return False
    rect_w, rect_h = right - left, bottom - top
    mon_w, mon_h = mright - mleft, mbottom - mtop
    if rect_w <= 0 or rect_h <= 0 or mon_w <= 0 or mon_h <= 0:
        return False
    return (
        rect_w >= _FULLSCREEN_COVERAGE * mon_w
        and rect_h >= _FULLSCREEN_COVERAGE * mon_h
    )


def exe_name_from_path(path: str | None) -> str | None:
    """Exe name from a picked file path (PresentMon matches by name).

    Returns the base name, or None for an empty path.
    """
    if not path:
        return None
    name = os.path.basename(str(path)).strip()
    return name or None


def detect_running_game(foreground_info=None) -> str | None:
    """Exe name of a game that appears to be running, or None.

    With no argument, inspects the real foreground window on
    Windows (returns None on other platforms). ``foreground_info``
    is a test hook: a (name, window rect, monitor rect) tuple as
    returned by ``_foreground_window_info`` — when given, the
    heuristic runs on it without touching the OS, which is how the
    tests exercise it on non-Windows machines. A game counts only
    when the foreground process is not on the exclusion list AND
    its window is (nearly) fullscreen on its monitor.
    """
    if foreground_info is None:
        if platform.system() != "Windows":
            return None
        foreground_info = _foreground_window_info()
    if not foreground_info:
        return None
    name, rect, monitor_rect = foreground_info
    if not name or is_excluded_process(name):
        return None
    if not is_fullscreen_rect(rect, monitor_rect):
        return None
    return name


def list_candidate_processes() -> list[str]:
    """Exe names of currently running processes, de-duplicated.

    Best effort, for populating a target list. Returns [] on error.
    Only names ending in .exe (Windows) or with no extension
    filtering on other platforms are returned, sorted, unique.
    """
    try:
        import psutil

        names: set[str] = set()
        for proc in psutil.process_iter(["name"]):
            try:
                name = (proc.info.get("name") or "").strip()
            except Exception:
                continue
            if name:
                names.add(name)
        return sorted(names)
    except Exception:
        return []


# ---------------------------------------------------------------------------
# Live tracker — runs PresentMon as a subprocess and parses its stdout
# ---------------------------------------------------------------------------

class FpsTracker:
    """Runs PresentMon for one target process and computes FPS live.

    Usage:
        tracker = FpsTracker()
        tracker.start("game.exe")   # or tracker.start() to auto-detect
        stats = tracker.stats()     # FpsStats, all None until frames arrive
        tracker.stop()

    The tracker is inert on non-Windows platforms and when
    PresentMon is missing: ``start`` returns False and sets
    ``status_message``; ``stats`` stays all-None; nothing crashes.
    """

    def __init__(self) -> None:
        self._stats = FrameStats()
        self._proc: subprocess.Popen | None = None
        self._thread: threading.Thread | None = None
        self._stderr_thread: threading.Thread | None = None
        # PresentMon's stderr lines, in order (first 20): the
        # reader thread reports the first one when PresentMon
        # exits without a frame, instead of guessing why.
        self._stderr_lines: list[str] = []
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.target: str | None = None
        self.status: str = "idle"  # idle | running | not_available | error
        self.status_message: str = "FPS tracking not started."
        # One-line failure reason for the FPS cards' N/A note
        # (see app._na_reason): short, because the card note has
        # no wraplength. None while no failure is recorded.
        self.failure_reason: str | None = None
        self.presentmon_path: str | None = None

    # -- state ---------------------------------------------------------------

    @property
    def running(self) -> bool:
        """True while PresentMon is capturing frames for a target."""
        return self._proc is not None and self._proc.poll() is None

    @property
    def available(self) -> bool:
        """True when this machine can do FPS tracking at all."""
        return platform.system() == "Windows" and presentmon_available()

    def stats(self) -> FpsStats:
        """Latest FPS statistics (all None when nothing captured yet)."""
        return self._stats.stats()

    # -- control -------------------------------------------------------------

    def start(self, process_name: str | None = None) -> bool:
        """Start tracking ``process_name`` (or the foreground app).

        Returns True when PresentMon launched, False otherwise (with
        ``status`` / ``status_message`` explaining why). Starting
        again while running restarts tracking for the new target.
        """
        if self.running:
            self.stop()
        self._stats.reset()

        if platform.system() != "Windows":
            self.status = "not_available"
            self.status_message = (
                "FPS tracking needs Windows and PresentMon."
            )
            return False

        exe = find_presentmon()
        if not exe:
            self.status = "not_available"
            self.status_message = (
                "PresentMon not found. Download it from the "
                "GameTechDev/PresentMon releases and put "
                "PresentMon.exe on PATH or in the tools/ folder."
            )
            return False

        target = (process_name or "").strip() or auto_detect_target()
        if not target:
            self.status = "error"
            self.status_message = (
                "No game process to track. Type a process name "
                "(e.g. game.exe) or start a game first."
            )
            self.failure_reason = "No game process to track"
            return False

        # Pre-flight: PresentMon needs ETW access — elevation or
        # "Performance Log Users" membership. Without either it
        # exits at once with an access-denied error, which used
        # to look like "tracking stopped instantly for no
        # reason". Say so plainly instead of launching and
        # failing silently; the user can then restart Raven
        # Monitor as administrator. (PresentMon's own
        # --restart_as_admin flag is deliberately NOT used: it
        # re-launches PresentMon elevated via runas, which cannot
        # inherit this process's stdout pipe, so the live CSV
        # stream the tracker reads would be lost.)
        if not etw_allowed():
            self.status = "error"
            self.status_message = (
                "PresentMon needs administrator rights to capture "
                "frames (or membership in 'Performance Log Users'). "
                "Right-click Raven Monitor and choose 'Run as "
                "administrator', then try again."
            )
            self.failure_reason = "Needs administrator rights"
            return False

        # PresentMon console options (see README-ConsoleApplication.md):
        # --v1_metrics: stable CSV with MsBetweenPresents per frame.
        # --process_name: only record that exe.
        # --output_stdout: stream CSV to stdout for live parsing.
        # --no_console_stats: keep stdout purely CSV.
        # --stop_existing_session: reuse the "RavenMonitor" ETW
        #   session instead of failing if a previous run left one.
        # --terminate_on_proc_exit: stop when the game exits.
        # ETW needs admin rights or "Performance Log Users"
        # membership; without it PresentMon exits with an
        # access-denied error, which the reader thread reports.
        args = [
            exe,
            "--v1_metrics",
            "--process_name", target,
            "--output_stdout",
            "--no_console_stats",
            "--stop_existing_session",
            "--session_name", "RavenMonitor",
            "--terminate_on_proc_exit",
        ]
        try:
            proc = subprocess.Popen(
                args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        except OSError as exc:
            self.status = "error"
            self.status_message = f"Could not start PresentMon: {exc}"
            return False

        self._proc = proc
        self._stop.clear()
        self.target = target
        self.presentmon_path = exe
        self.status = "running"
        self.status_message = f"Tracking {target} — waiting for frames…"
        self.failure_reason = None
        with self._lock:
            self._stderr_lines = []
        self._thread = threading.Thread(
            target=self._reader_loop, args=(proc,), daemon=True
        )
        self._thread.start()
        # Drain stderr on its own thread: PresentMon reports its
        # failures there ("failed to start trace session (access
        # denied)", "failed to find process", …) and nobody was
        # reading it — a full pipe can even block the process.
        # The reader thread reports the first line on a
        # zero-frame exit (see _reader_loop).
        self._stderr_thread = threading.Thread(
            target=self._stderr_loop, args=(proc,), daemon=True
        )
        self._stderr_thread.start()
        return True

    def stop(self) -> None:
        """Stop PresentMon (if running) and keep the session stats."""
        self._stop.set()
        proc = self._proc
        self._proc = None
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        thread = self._thread
        self._thread = None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
        err_thread = self._stderr_thread
        self._stderr_thread = None
        if (err_thread is not None
                and err_thread is not threading.current_thread()):
            err_thread.join(timeout=2)
        if self.status == "running":
            self.status = "idle"
            self.status_message = "FPS tracking stopped."
        self.target = None

    # -- reader threads ------------------------------------------------------

    def _stderr_loop(self, proc: subprocess.Popen) -> None:
        """Drain PresentMon's stderr into ``_stderr_lines``.

        PresentMon reports its failures here, not on stdout:
        access denied, a missing target process, a session that
        could not start. Only the first lines are kept — the
        reader thread quotes the first one when PresentMon exits
        without capturing a frame.
        """
        try:
            stream = proc.stderr
            if stream is None:
                return
            for line in stream:
                line = line.strip()
                if not line:
                    continue
                with self._lock:
                    if len(self._stderr_lines) < 20:
                        self._stderr_lines.append(line)
        except Exception:
            pass

    def _reader_loop(self, proc: subprocess.Popen) -> None:
        """Parse PresentMon's stdout CSV lines into frame times."""
        header: dict[str, int] | None = None
        try:
            stdout = proc.stdout
            if stdout is None:
                return
            for line in stdout:
                if self._stop.is_set():
                    break
                line = line.strip()
                if not line:
                    continue
                # First non-empty line is the CSV header.
                if header is None:
                    try:
                        fields = next(csv.reader(io.StringIO(line)))
                    except Exception:
                        continue
                    header = {
                        _norm_header(name): i
                        for i, name in enumerate(fields)
                    }
                    if "msbetweenpresents" not in header:
                        # Not a PresentMon CSV header (e.g. an error
                        # line) — keep looking for the real header.
                        header = None
                    continue
                try:
                    cells = next(csv.reader(io.StringIO(line)))
                except Exception:
                    continue
                row = {}
                for name, idx in header.items():
                    if idx < len(cells):
                        row[name] = cells[idx]
                frame_ms = parse_presentmon_row(row)
                if frame_ms is not None:
                    self._stats.add_frame(frame_ms)
                    if self.status == "running":
                        self.status_message = (
                            f"Tracking {self.target}."
                        )
        except Exception:
            pass
        finally:
            # PresentMon exited. Give the stderr thread a moment
            # to deliver its last line (both streams hit EOF when
            # the process exits, so this is normally instant) and
            # then report what PresentMon actually said — not a
            # guess. If we never saw a frame, the first stderr
            # line is the cause: access denied, a target process
            # that never started, a session that could not start.
            err_thread = self._stderr_thread
            if (err_thread is not None
                    and err_thread is not threading.current_thread()):
                err_thread.join(timeout=0.5)
            with self._lock:
                first_error = (
                    self._stderr_lines[0] if self._stderr_lines else "")
            if self._stats.stats().frames_total == 0 and not self._stop.is_set():
                self.status = "error"
                detail = (f" PresentMon said: {first_error}"
                          if first_error else "")
                self.status_message = (
                    "PresentMon stopped without capturing frames."
                    + detail +
                    " Run Raven Monitor as administrator (or add "
                    "your user to 'Performance Log Users'), and "
                    "make sure the game is running."
                )
                self.failure_reason = _short_failure_reason(first_error)
            elif self.status == "running" and not self._stop.is_set():
                self.status = "idle"
                self.status_message = (
                    "PresentMon stopped (the game may have exited)."
                )
