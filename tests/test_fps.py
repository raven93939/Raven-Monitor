"""Regression tests for FpsTracker start/stop/exit behaviour (fps.py).

Bug A (Reddit user JustForkIt1111one, Windows 11, public v1.4.0):
FPS tracking stopped instantly on start, every time, even with
PresentMon in tools/. The app guessed "run as administrator" while
PresentMon's real error — printed on stderr, which nobody read —
was lost, and the FPS cards hid the failure behind
"Start FPS tracking".

Covers, with a fake PresentMon process (no Windows, no PresentMon
needed — nothing here launches a real process):
- start() is inert on non-Windows (False, not_available, no launch);
- the pre-flight ETW check refuses to launch when the process is
  neither elevated nor in "Performance Log Users";
- the stderr drain: a zero-frame exit reports PresentMon's actual
  first stderr line in status_message, and a one-line
  failure_reason for the FPS cards' N/A note;
- a zero-frame exit with empty stderr falls back to the generic hint;
- an exit after frames is "the game may have exited", not an error;
- stop() on an idle tracker is a no-op;
- the reader loop still parses a CSV header + rows into frames.

Run with:

    python3 tests/test_fps.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import io
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import raven_monitor.fps as fps_mod
from raven_monitor.fps import (
    FpsTracker,
    _short_failure_reason,
    etw_allowed,
    in_performance_log_users,
    is_elevated,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


class _FakeProc:
    """Stand-in for subprocess.Popen: StringIO stdout/stderr."""

    def __init__(self, stdout_lines=(), stderr_lines=()):
        self.stdout = io.StringIO("".join(stdout_lines))
        self.stderr = io.StringIO("".join(stderr_lines))
        self._terminated = False

    def poll(self):
        return None if not self._terminated else 0

    def terminate(self):
        self._terminated = True

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self._terminated = True


def _run_reader(tracker, proc):
    """Drive both reader threads to completion, as start() would."""
    tracker.status = "running"
    tracker.target = "game.exe"
    err = threading.Thread(target=tracker._stderr_loop, args=(proc,))
    tracker._stderr_thread = err
    err.start()
    tracker._reader_loop(proc)
    err.join(timeout=2)


def main():
    # -- elevation helpers: nothing to elevate on Linux --------------
    check("is_elevated is False on non-Windows",
          is_elevated() is False)
    check("in_performance_log_users is False on non-Windows",
          in_performance_log_users() is False)
    check("etw_allowed is False on non-Windows",
          etw_allowed() is False)

    # -- start() is inert on non-Windows, and launches nothing ------
    launched = []

    class _ExplodingPopen:
        def __init__(self, *args, **kwargs):
            launched.append(args)
            raise AssertionError("Popen must not be called on Linux")

    real_popen = fps_mod.subprocess.Popen
    fps_mod.subprocess.Popen = _ExplodingPopen
    try:
        tracker = FpsTracker()
        check("start() returns False on non-Windows",
              tracker.start("game.exe") is False)
        check("start() reports not_available on non-Windows",
              tracker.status == "not_available")
        check("start() launched no process on non-Windows",
              launched == [])
        check("tracker is not running after a refused start",
              tracker.running is False)
    finally:
        fps_mod.subprocess.Popen = real_popen

    # -- pre-flight check: no ETW rights, no launch ------------------
    # Simulate Windows with no rights: platform says Windows,
    # PresentMon "exists", but etw_allowed() says no. Popen must
    # never be called, and the message must name the fix.
    real_system = fps_mod.platform.system
    real_find = fps_mod.find_presentmon
    real_etw = fps_mod.etw_allowed
    real_popen = fps_mod.subprocess.Popen
    launched.clear()
    fps_mod.platform.system = lambda: "Windows"
    fps_mod.find_presentmon = lambda: r"C:\tools\PresentMon.exe"
    fps_mod.etw_allowed = lambda: False

    class _RecordingPopen(_FakeProc):
        def __init__(self, args, **kwargs):
            launched.append(args)
            super().__init__()

    fps_mod.subprocess.Popen = _RecordingPopen
    try:
        tracker = FpsTracker()
        check("pre-flight refusal: start() returns False",
              tracker.start("game.exe") is False)
        check("pre-flight refusal: PresentMon is never launched",
              launched == [])
        check("pre-flight refusal: status is error",
              tracker.status == "error")
        check("pre-flight refusal: message names administrator",
              "administrator" in tracker.status_message.lower())
        check("pre-flight refusal: one-line reason for the cards",
              tracker.failure_reason == "Needs administrator rights")
    finally:
        fps_mod.platform.system = real_system
        fps_mod.find_presentmon = real_find
        fps_mod.etw_allowed = real_etw
        fps_mod.subprocess.Popen = real_popen

    # -- zero-frame exit: PresentMon's real stderr line is quoted ---
    tracker = FpsTracker()
    proc = _FakeProc(
        stdout_lines=[],
        stderr_lines=["failed to start trace session (access denied)\n"])
    _run_reader(tracker, proc)
    check("zero-frame exit: status is error",
          tracker.status == "error")
    check("zero-frame exit: status quotes PresentMon's stderr line",
          "failed to start trace session (access denied)"
          in tracker.status_message)
    check("zero-frame exit: no guessed cause without evidence",
          "Run Raven Monitor as administrator"
          in tracker.status_message)
    check("zero-frame exit: card reason names the fix",
          tracker.failure_reason == "Needs administrator rights")

    # -- zero-frame exit, other error: the line is quoted, not guessed
    tracker = FpsTracker()
    proc = _FakeProc(
        stdout_lines=[],
        stderr_lines=["failed to find process 'game.exe'\n"])
    _run_reader(tracker, proc)
    check("other stderr error: status quotes the line",
          "failed to find process 'game.exe'" in tracker.status_message)
    check("other stderr error: card reason quotes the line",
          tracker.failure_reason.startswith("PresentMon error: failed"))

    # -- zero-frame exit, empty stderr: generic hint, not a crash ----
    tracker = FpsTracker()
    proc = _FakeProc(stdout_lines=[], stderr_lines=[])
    _run_reader(tracker, proc)
    check("empty stderr: status is still error",
          tracker.status == "error")
    check("empty stderr: message falls back to the generic hint",
          "without capturing frames" in tracker.status_message)
    check("empty stderr: card reason points at the status label",
          tracker.failure_reason == "PresentMon stopped — see FPS status")

    # -- exit after frames: game exiting, not an error ---------------
    tracker = FpsTracker()
    header = "Application,ProcessID,Dropped,TimeInSeconds,MsBetweenPresents\n"
    rows = [
        "game.exe,1234,0,0.0,16.7\n",
        "game.exe,1234,0,0.0167,16.6\n",
        "game.exe,1234,0,0.0333,16.8\n",
    ]
    proc = _FakeProc(stdout_lines=[header] + rows, stderr_lines=[])
    _run_reader(tracker, proc)
    check("frames parsed from the CSV stream",
          tracker.stats().frames_total == 3)
    check("exit after frames: status is idle, not error",
          tracker.status == "idle")
    check("exit after frames: message says the game may have exited",
          "game may have exited" in tracker.status_message)
    check("exit after frames: no failure reason is recorded",
          tracker.failure_reason is None)

    # -- stop() on an idle tracker is a no-op ------------------------
    tracker = FpsTracker()
    tracker.stop()
    check("stop() on an idle tracker does not raise",
          tracker.status == "idle" and tracker.running is False)

    # -- the short-reason helper --------------------------------------
    check("short reason: access denied names the fix",
          _short_failure_reason("failed to start (access denied)")
          == "Needs administrator rights")
    check("short reason: other errors are quoted and capped",
          _short_failure_reason("x" * 100).startswith("PresentMon error: ")
          and len(_short_failure_reason("x" * 100)) <= 80)
    check("short reason: empty error points at the status label",
          _short_failure_reason("")
          == "PresentMon stopped — see FPS status")

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
