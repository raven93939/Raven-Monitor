"""Headless tests for Raven Monitor frame-time depth (fps.py).

Covers the 0.1% Low FPS (including its 1,000-frame minimum),
stutter counting (frames over twice the median frame time),
frame-time percentiles, and the 10,000-frame store bound.
No PresentMon, no sensors — frames are fed through
``FrameStats.add_frame`` with explicit timestamps. Run with:

    python3 tests/test_frame_times.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.fps import (
    STUTTER_MEDIAN_MULTIPLE,
    FrameStats,
    _MAX_SESSION_FRAMES,
    _MIN_FRAMES_FOR_01PCT_LOW,
    _MIN_FRAMES_FOR_1PCT_LOW,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def feed(stats, frame_ms, count, start=1000.0, step=0.0167):
    """Feed ``count`` frames of ``frame_ms`` at regular intervals."""
    for i in range(count):
        stats.add_frame(frame_ms, start + i * step)


def main():
    check("1% low minimum is 100 frames",
          _MIN_FRAMES_FOR_1PCT_LOW == 100)
    check("0.1% low minimum is 1000 frames",
          _MIN_FRAMES_FOR_01PCT_LOW == 1000)
    check("stutter rule is twice the median",
          STUTTER_MEDIAN_MULTIPLE == 2.0)
    check("frame store is capped at 10000",
          _MAX_SESSION_FRAMES == 10_000)

    # -- empty: nothing is guessed ------------------------------------
    stats = FrameStats()
    empty = stats.stats(now=1000.0)
    check("empty: all FPS values are None",
          empty.current_fps is None
          and empty.average_fps is None
          and empty.low_1pct_fps is None
          and empty.low_01pct_fps is None)
    check("empty: all frame times are None",
          empty.frame_time_ms is None
          and empty.frame_time_avg_ms is None
          and empty.frame_time_median_ms is None
          and empty.frame_time_p95_ms is None
          and empty.frame_time_p99_ms is None)
    check("empty: no stutters, no rate",
          empty.stutter_count == 0 and empty.stutter_rate is None)
    check("empty: zero frames",
          empty.frames_total == 0)

    # -- too few frames: the lows stay N/A -----------------------------
    stats = FrameStats()
    feed(stats, 16.7, 99)
    few = stats.stats(now=1002.0)
    check("99 frames: 1% low is N/A",
          few.low_1pct_fps is None)
    check("99 frames: 0.1% low is N/A",
          few.low_01pct_fps is None)
    check("99 frames: percentiles still reported",
          few.frame_time_median_ms == 16.7
          and few.frame_time_p95_ms == 16.7
          and few.frame_time_p99_ms == 16.7)
    check("99 frames: average still reported",
          few.average_fps is not None
          and abs(few.average_fps - 1000.0 / 16.7) < 0.01)

    # -- 100 frames: 1% low appears, 0.1% low does not ---------------
    stats = FrameStats()
    feed(stats, 16.7, 100)
    hundred = stats.stats(now=1002.0)
    check("100 frames: 1% low appears",
          hundred.low_1pct_fps is not None
          and abs(hundred.low_1pct_fps - 1000.0 / 16.7) < 0.01)
    check("100 frames: 0.1% low is still N/A",
          hundred.low_01pct_fps is None)

    # -- 999 frames: 0.1% low still N/A --------------------------------
    stats = FrameStats()
    feed(stats, 16.7, 999)
    almost = stats.stats(now=1020.0)
    check("999 frames: 0.1% low is still N/A",
          almost.low_01pct_fps is None)
    check("999 frames: 1% low appears",
          almost.low_1pct_fps is not None)

    # -- 1000 frames, one slow frame: 0.1% low catches it ------------
    stats = FrameStats()
    feed(stats, 16.7, 999)
    stats.add_frame(100.0, 1017.0)
    full = stats.stats(now=1018.0)
    check("1000 frames: 0.1% low is the slow frame's FPS",
          full.low_01pct_fps is not None
          and abs(full.low_01pct_fps - 10.0) < 0.01)
    check("1000 frames: 1% low ignores one slow frame",
          full.low_1pct_fps is not None
          and abs(full.low_1pct_fps - 1000.0 / 16.7) < 0.01)
    check("1000 frames: average is near 60 FPS",
          full.average_fps is not None
          and 59.0 < full.average_fps < 60.0)
    check("1000 frames: median is the typical frame",
          full.frame_time_median_ms == 16.7)
    check("1000 frames: p95/p99 ignore one slow frame",
          full.frame_time_p95_ms == 16.7
          and full.frame_time_p99_ms == 16.7)
    check("1000 frames: one stutter counted",
          full.stutter_count == 1)
    check("1000 frames: stutter rate is 1 in 1000",
          full.stutter_rate is not None
          and abs(full.stutter_rate - 0.001) < 1e-9)

    # -- stutter: five slow frames in 105 ------------------------------
    stats = FrameStats()
    feed(stats, 16.7, 100)
    feed(stats, 50.0, 5, start=1001.7)
    stuttered = stats.stats(now=1002.0)
    check("5 slow frames counted as stutters",
          stuttered.stutter_count == 5)
    check("stutter rate is 5 in 105",
          stuttered.stutter_rate is not None
          and abs(stuttered.stutter_rate - 5 / 105) < 1e-9)
    check("1% low catches the slow frames",
          stuttered.low_1pct_fps is not None
          and abs(stuttered.low_1pct_fps - 20.0) < 0.01)
    check("0.1% low is N/A under 1000 frames",
          stuttered.low_01pct_fps is None)

    # -- exactly twice the median is not a stutter ----------------------
    stats = FrameStats()
    feed(stats, 16.7, 10)
    stats.add_frame(33.4, 1000.2)
    edge = stats.stats(now=1001.0)
    check("a frame at exactly twice the median is not a stutter",
          edge.stutter_count == 0 and edge.stutter_rate == 0.0)
    stats.add_frame(33.5, 1000.3)
    edge = stats.stats(now=1001.0)
    check("33.5 ms over a 16.7 ms median stutters",
          edge.stutter_count == 1)

    # -- percentiles on a spread of frame times -------------------------
    stats = FrameStats()
    feed(stats, 10.0, 50)
    feed(stats, 20.0, 40, start=1000.9)
    feed(stats, 40.0, 10, start=1001.6)
    spread = stats.stats(now=1002.0)
    check("median is the typical frame (10 ms)",
          spread.frame_time_median_ms == 10.0)
    check("p95 reaches the slow tail (40 ms)",
          spread.frame_time_p95_ms == 40.0)
    check("p99 reaches the slow tail (40 ms)",
          spread.frame_time_p99_ms == 40.0)
    check("1% low is the slowest frame's FPS (25 FPS)",
          spread.low_1pct_fps is not None
          and abs(spread.low_1pct_fps - 25.0) < 0.01)
    check("slow tail stutters: 10 frames over twice the median",
          spread.stutter_count == 10)
    check("slow tail stutter rate is 10%",
          spread.stutter_rate is not None
          and abs(spread.stutter_rate - 0.10) < 1e-9)

    # -- smooth session: no stutters at all ------------------------------
    stats = FrameStats()
    feed(stats, 16.7, 200)
    smooth = stats.stats(now=1004.0)
    check("smooth session: zero stutters, zero rate",
          smooth.stutter_count == 0 and smooth.stutter_rate == 0.0)

    # -- current FPS is the frames in the last second --------------------
    stats = FrameStats()
    feed(stats, 16.7, 30, start=1000.0)
    check("30 frames in the last second read 30 FPS",
          stats.stats(now=1000.6).current_fps == 30.0)
    check("one frame in the last second reads N/A",
          FrameStats().stats(now=1000.0).current_fps is None)

    # -- the frame store stays bounded -------------------------------------
    stats = FrameStats()
    feed(stats, 16.7, 12_000, start=1000.0, step=0.001)
    bounded = stats.stats(now=1013.0)
    check("12000 frames: only the latest 10000 are kept",
          len(stats._session_times) == 10_000)
    check("12000 frames: the total is still counted",
          bounded.frames_total == 12_000)
    check("12000 frames: stats still compute",
          bounded.average_fps is not None
          and bounded.low_1pct_fps is not None
          and bounded.low_01pct_fps is not None)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
