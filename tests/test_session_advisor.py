"""Headless tests for Raven Monitor sessions (session.py) and the
upgrade advisor (advisor.py). No tkinter, no sensors, no files in
the repo — run with:

    python3 tests/test_session_advisor.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor import advisor
from raven_monitor.session import (
    SessionRecorder,
    SessionStore,
    SessionSummary,
    format_duration,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


class FakeSample:
    """Stand-in for collector.Sample (duck-typed attributes)."""

    def __init__(self, cpu_percent=None, cpu_temp_c=None,
                 gpu_temp_c=None, gpu_util_percent=None,
                 ram_percent=None):
        self.cpu_percent = cpu_percent
        self.cpu_temp_c = cpu_temp_c
        self.gpu_temp_c = gpu_temp_c
        self.gpu_util_percent = gpu_util_percent
        self.ram_percent = ram_percent


class FakeFpsStats:
    """Stand-in for fps.FpsStats."""

    def __init__(self, average_fps=None, low_1pct_fps=None,
                 low_01pct_fps=None, frame_time_avg_ms=None,
                 frame_time_median_ms=None, frame_time_p95_ms=None,
                 frame_time_p99_ms=None, stutter_count=0,
                 stutter_rate=None, frames_total=0):
        self.average_fps = average_fps
        self.low_1pct_fps = low_1pct_fps
        self.low_01pct_fps = low_01pct_fps
        self.frame_time_avg_ms = frame_time_avg_ms
        self.frame_time_median_ms = frame_time_median_ms
        self.frame_time_p95_ms = frame_time_p95_ms
        self.frame_time_p99_ms = frame_time_p99_ms
        self.stutter_count = stutter_count
        self.stutter_rate = stutter_rate
        self.frames_total = frames_total


def feed(recorder, count, **values):
    """Feed ``count`` identical fake samples to a recorder."""
    for _ in range(count):
        recorder.add_sample(FakeSample(**values))


def summary_with(**overrides):
    """A SessionSummary with sensible session defaults, overridden."""
    base = dict(
        process_name="game.exe",
        started_at=1700000000.0,
        ended_at=1700000000.0 + 600,
        duration_seconds=600.0,
        sample_count=600,
        gpu_temp_samples=600,
        cpu_temp_samples=600,
        cpu_util_samples=600,
        gpu_util_samples=600,
        ram_samples=600,
    )
    base.update(overrides)
    return SessionSummary(**base)


def codes(recommendations):
    return [rec.code for rec in recommendations]


def test_format_duration():
    print("format_duration")
    check("2h 32m", format_duration(2 * 3600 + 32 * 60) == "2h 32m")
    check("12m 05s", format_duration(12 * 60 + 5) == "12m 05s")
    check("38s", format_duration(38) == "38s")
    check("0s", format_duration(0) == "0s")


def test_empty_session():
    print("empty session")
    rec = SessionRecorder("game.exe")
    summary = rec.finish()
    check("no samples", summary.sample_count == 0)
    check("no fps", summary.has_fps is False)
    check("avg gpu temp None", summary.avg_gpu_temp_c is None)
    check("shares zero", summary.gpu_temp_hot_share == 0.0)
    check("no recommendations", advisor.analyse(summary) == [])
    check("too short", advisor.too_short_for_advice(summary) is True)


def test_all_na_sensors():
    print("all-N/A sensors")
    rec = SessionRecorder()
    feed(rec, 120)  # samples with every field None
    summary = rec.finish()
    check("120 samples counted", summary.sample_count == 120)
    check("every mean None", summary.avg_gpu_temp_c is None
          and summary.avg_cpu_util_percent is None
          and summary.peak_ram_percent is None)
    check("no valid samples", summary.gpu_temp_samples == 0)
    check("no recommendations from missing data",
          advisor.analyse(summary) == [])


def test_recorder_maths():
    print("recorder maths")
    rec = SessionRecorder("game.exe")
    feed(rec, 60, cpu_percent=50.0, gpu_temp_c=70.0, ram_percent=40.0)
    feed(rec, 40, cpu_percent=100.0, gpu_temp_c=85.0, ram_percent=95.0)
    summary = rec.finish()
    check("mean cpu util 70", summary.avg_cpu_util_percent == 70.0)
    check("mean gpu temp 76", summary.avg_gpu_temp_c == 76.0)
    check("peak gpu temp 85", summary.peak_gpu_temp_c == 85.0)
    check("peak ram 95", summary.peak_ram_percent == 95.0)
    check("gpu hot share 0.4", summary.gpu_temp_hot_share == 0.4)
    check("cpu pinned share 0.4", summary.cpu_pinned_share == 0.4)
    check("ram high share 0.4", summary.ram_high_share == 0.4)
    check("finish twice is stable",
          rec.finish() is summary)


def test_brief_spike_does_not_trigger():
    print("brief spike must NOT trigger")
    rec = SessionRecorder("game.exe")
    # 2-minute session: 110 normal seconds, 10 seconds at 90 °C
    # (8% of samples) and 10 seconds of CPU pinned (8%).
    feed(rec, 110, gpu_temp_c=65.0, cpu_percent=40.0,
         gpu_util_percent=50.0, ram_percent=50.0)
    feed(rec, 10, gpu_temp_c=90.0, cpu_percent=100.0,
         gpu_util_percent=50.0, ram_percent=50.0)
    summary = rec.finish(FakeFpsStats(average_fps=72.0, low_1pct_fps=60.0,
                                      frame_time_avg_ms=13.9,
                                      frames_total=8000))
    found = advisor.analyse(summary)
    check("no gpu_temp from 8% hot", "gpu_temp" not in codes(found))
    check("no cpu_bottleneck from 8% pinned",
          "cpu_bottleneck" not in codes(found))
    check("nothing at all", found == [])


def test_sustained_gpu_heat_triggers():
    print("sustained GPU heat MUST trigger")
    summary = summary_with(
        avg_gpu_temp_c=83.0, peak_gpu_temp_c=88.0,
        gpu_temp_hot_share=0.40,
        avg_cpu_temp_c=55.0, peak_cpu_temp_c=60.0,
        cpu_temp_hot_share=0.0,
        avg_gpu_util_percent=90.0, avg_cpu_util_percent=50.0,
        peak_ram_percent=60.0, ram_high_share=0.0,
        cpu_pinned_share=0.0, gpu_pinned_share=0.9,
    )
    found = advisor.analyse(summary)
    check("gpu_temp fires", "gpu_temp" in codes(found))
    rec = [r for r in found if r.code == "gpu_temp"][0]
    check("mentions 80 C", "80" in rec.text)
    check("mentions airflow", "airflow" in rec.text.lower())
    check("cpu_temp does not fire", "cpu_temp" not in codes(found))


def test_sustained_cpu_heat_triggers():
    print("sustained CPU heat MUST trigger")
    summary = summary_with(
        avg_cpu_temp_c=87.0, peak_cpu_temp_c=92.0,
        cpu_temp_hot_share=0.35,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        gpu_temp_hot_share=0.0,
    )
    found = advisor.analyse(summary)
    check("cpu_temp fires", "cpu_temp" in codes(found))


def test_cpu_bottleneck_triggers():
    print("CPU bottleneck MUST trigger")
    summary = summary_with(
        cpu_pinned_share=0.80, avg_cpu_util_percent=97.0,
        avg_gpu_util_percent=45.0, gpu_pinned_share=0.0,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("cpu_bottleneck fires", "cpu_bottleneck" in codes(found))
    rec = [r for r in found if r.code == "cpu_bottleneck"][0]
    check("says CPU is the bottleneck", "bottleneck" in rec.text.lower())


def test_cpu_bottleneck_needs_low_gpu():
    print("CPU pinned but GPU also busy: no bottleneck call")
    summary = summary_with(
        cpu_pinned_share=0.80, avg_cpu_util_percent=97.0,
        avg_gpu_util_percent=96.0, gpu_pinned_share=0.9,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("no cpu_bottleneck when GPU is busy",
          "cpu_bottleneck" not in codes(found))


def test_gpu_limit_triggers():
    print("GPU limit MUST trigger")
    summary = summary_with(
        gpu_pinned_share=0.85, avg_gpu_util_percent=99.0,
        avg_fps=42.0, low_1pct_fps=30.0, frames_total=20000,
        avg_frame_time_ms=23.8,
        avg_gpu_temp_c=70.0, peak_gpu_temp_c=75.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
        cpu_pinned_share=0.0,
    )
    found = advisor.analyse(summary)
    check("gpu_limit fires", "gpu_limit" in codes(found))
    check("low_fps suppressed when gpu_limit fires",
          "low_fps" not in codes(found))


def test_ram_high_triggers():
    print("RAM nearly full MUST trigger")
    summary = summary_with(
        ram_high_share=0.40, peak_ram_percent=96.0,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
    )
    found = advisor.analyse(summary)
    check("ram_high fires", "ram_high" in codes(found))


def test_stutter_triggers():
    print("stutter MUST trigger")
    summary = summary_with(
        avg_fps=72.0, low_1pct_fps=30.0, frames_total=20000,
        avg_frame_time_ms=13.9,
        avg_gpu_util_percent=80.0, gpu_pinned_share=0.0,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("stutter fires", "stutter" in codes(found))
    check("no low_fps at 72 avg", "low_fps" not in codes(found))


def test_stutter_needs_gap():
    print("1% low close to average: no stutter call")
    summary = summary_with(
        avg_fps=72.0, low_1pct_fps=65.0, frames_total=20000,
        avg_frame_time_ms=13.9,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("no stutter when 1% low is 90% of average",
          "stutter" not in codes(found))


def test_stutter_rate_triggers():
    print("measured stutter rate MUST trigger")
    # 1% Low is close to the average (no gap), but 8% of frames
    # took over twice the median frame time — the measured rate
    # is the evidence now, not the 1% Low gap.
    summary = summary_with(
        avg_fps=72.0, low_1pct_fps=65.0, frames_total=20000,
        avg_frame_time_ms=13.9,
        stutter_count=1600, stutter_rate=0.08,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("stutter fires on an 8% stutter rate",
          "stutter" in codes(found))
    rec = [r for r in found if r.code == "stutter"][0]
    check("stutter text names the rate", "8%" in rec.text)
    check("stutter text names the frame count", "1600" in rec.text)
    check("stutter fires only once for the same session",
          codes(found).count("stutter") == 1)


def test_stutter_rate_low_no_fire():
    print("a low measured stutter rate: no stutter call")
    summary = summary_with(
        avg_fps=72.0, low_1pct_fps=65.0, frames_total=20000,
        avg_frame_time_ms=13.9,
        stutter_count=200, stutter_rate=0.01,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("no stutter at a 1% stutter rate",
          "stutter" not in codes(found))


def test_stutter_fallback_old_session():
    print("old session without a measured rate: 1% low gap still works")
    # Sessions recorded before stutter rates existed have
    # stutter_rate None — the 1% Low gap judges them as before.
    summary = summary_with(
        avg_fps=72.0, low_1pct_fps=30.0, frames_total=20000,
        avg_frame_time_ms=13.9,
        stutter_count=0, stutter_rate=None,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
    )
    found = advisor.analyse(summary)
    check("stutter fires on the 1% low gap without a rate",
          "stutter" in codes(found))
    rec = [r for r in found if r.code == "stutter"][0]
    check("fallback text names the 1% low",
          "30 FPS" in rec.text)


def test_finish_copies_frame_time_depth():
    print("finish() copies 0.1% low, percentiles and stutter")
    rec = SessionRecorder("game.exe")
    feed(rec, 65, gpu_temp_c=70.0, cpu_percent=50.0)
    summary = rec.finish(FakeFpsStats(
        average_fps=72.0, low_1pct_fps=60.0, low_01pct_fps=45.0,
        frame_time_avg_ms=13.9, frame_time_median_ms=13.5,
        frame_time_p95_ms=20.0, frame_time_p99_ms=25.0,
        stutter_count=120, stutter_rate=0.003,
        frames_total=8000))
    check("0.1% low copied", summary.low_01pct_fps == 45.0)
    check("median frame time copied",
          summary.frame_time_median_ms == 13.5)
    check("p95 frame time copied", summary.frame_time_p95_ms == 20.0)
    check("p99 frame time copied", summary.frame_time_p99_ms == 25.0)
    check("stutter count copied", summary.stutter_count == 120)
    check("stutter rate copied", summary.stutter_rate == 0.003)


def test_low_fps_triggers():
    print("below-60 FPS MUST trigger (GPU not pinned)")
    summary = summary_with(
        avg_fps=45.0, low_1pct_fps=38.0, frames_total=20000,
        avg_frame_time_ms=22.2,
        avg_gpu_util_percent=60.0, gpu_pinned_share=0.1,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=65.0,
        avg_cpu_temp_c=60.0, peak_cpu_temp_c=65.0,
        peak_ram_percent=50.0, ram_high_share=0.0,
        cpu_pinned_share=0.0,
    )
    found = advisor.analyse(summary)
    check("low_fps fires", "low_fps" in codes(found))


def test_session_too_short_gets_nothing():
    print("short session: no advice even when hot")
    summary = summary_with(
        duration_seconds=30.0, sample_count=30,
        avg_gpu_temp_c=90.0, peak_gpu_temp_c=95.0,
        gpu_temp_hot_share=0.9,
    )
    check("too short", advisor.too_short_for_advice(summary) is True)
    check("no recommendations", advisor.analyse(summary) == [])


def test_linux_mode_no_fps():
    print("Linux mode: hardware rules work, FPS rules cannot fire")
    # No FPS data at all, but a hot GPU and full RAM.
    summary = summary_with(
        process_name=None,
        avg_gpu_temp_c=83.0, peak_gpu_temp_c=88.0,
        gpu_temp_hot_share=0.40,
        avg_cpu_temp_c=55.0, peak_cpu_temp_c=60.0,
        cpu_temp_hot_share=0.0,
        ram_high_share=0.40, peak_ram_percent=95.0,
        avg_gpu_util_percent=90.0, gpu_pinned_share=0.9,
        cpu_pinned_share=0.0,
    )
    check("has_fps False", summary.has_fps is False)
    found = advisor.analyse(summary)
    check("gpu_temp fires on Linux", "gpu_temp" in codes(found))
    check("ram_high fires on Linux", "ram_high" in codes(found))
    check("no FPS rule can fire",
          not {"gpu_limit", "stutter", "low_fps"} & set(codes(found)))


def test_few_valid_samples_no_rule():
    print("too few valid samples: rule skipped, not guessed")
    summary = summary_with(
        gpu_temp_samples=5, gpu_temp_hot_share=1.0,
        avg_gpu_temp_c=90.0, peak_gpu_temp_c=95.0,
    )
    found = advisor.analyse(summary)
    check("gpu_temp skipped on 5 samples",
          "gpu_temp" not in codes(found))


def test_corrupt_session_dict():
    """A sessions.json with wrong-typed values must not crash anything.

    from_dict used to pass stored values straight into the
    dataclass, so a hand-edited or half-written file with e.g.
    "duration_seconds": "sixty" crashed started_label,
    format_duration, the advisor, compare and share. Every field
    is now coerced to its type (or its default), so the worst a
    bad file does is show an empty session.
    """
    bad = SessionSummary.from_dict({
        "process_name": "game.exe", "started_at": "not-a-timestamp",
        "ended_at": "also-bad", "duration_seconds": "sixty",
        "sample_count": "ten", "avg_fps": "fast",
        "avg_gpu_temp_c": "hot", "peak_gpu_temp_c": None,
        "gpu_temp_hot_share": "lots", "gpu_temp_samples": "many",
        "stutter_count": "five", "frames_total": "lots",
        "ram_samples": 0, "cpu_temp_samples": 0, "cpu_util_samples": 0,
        "gpu_util_samples": 0,
    })
    check("corrupt started_at becomes 0.0 (label is —)",
          bad.started_at == 0.0 and bad.started_label == "—")
    check("corrupt duration becomes 0.0",
          bad.duration_seconds == 0.0
          and format_duration(bad.duration_seconds) == "0s")
    check("corrupt metrics become None",
          bad.avg_fps is None and bad.avg_gpu_temp_c is None)
    check("corrupt shares become 0.0",
          bad.gpu_temp_hot_share == 0.0)
    check("corrupt counts become 0",
          bad.sample_count == 0 and bad.stutter_count == 0
          and bad.frames_total == 0)
    check("corrupt session does not crash the advisor",
          advisor.analyse(bad) == [])
    check("a NaN duration is treated as missing",
          SessionSummary.from_dict(
              {"duration_seconds": float("nan")}).duration_seconds == 0.0)
    check("an out-of-range timestamp shows —, not a crash",
          SessionSummary.from_dict(
              {"started_at": 1e20}).started_label == "—")
    check("a numeric string still parses",
          SessionSummary.from_dict(
              {"duration_seconds": "600"}).duration_seconds == 600.0)
    check("a share above 1 is clamped",
          SessionSummary.from_dict(
              {"gpu_temp_hot_share": 5.0}).gpu_temp_hot_share == 1.0)


def test_history_store_round_trip():
    print("sessions.json round-trip")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "sessions.json")
        store = SessionStore(path)
        check("empty history", store.load() == [])
        rec = SessionRecorder("game.exe")
        feed(rec, 65, gpu_temp_c=70.0, cpu_percent=50.0)
        summary = rec.finish(FakeFpsStats(average_fps=72.0,
                                          low_1pct_fps=60.0,
                                          low_01pct_fps=45.0,
                                          frame_time_avg_ms=13.9,
                                          frame_time_median_ms=13.5,
                                          frame_time_p95_ms=20.0,
                                          frame_time_p99_ms=25.0,
                                          stutter_count=120,
                                          stutter_rate=0.003,
                                          frames_total=8000))
        check("save ok", store.save(summary) is True)
        loaded = store.load()
        check("one session back", len(loaded) == 1)
        back = loaded[0]
        check("process kept", back.process_name == "game.exe")
        check("fps kept", back.avg_fps == 72.0)
        check("has_fps after load", back.has_fps is True)
        check("0.1% low kept", back.low_01pct_fps == 45.0)
        check("p99 frame time kept", back.frame_time_p99_ms == 25.0)
        check("stutter kept",
              back.stutter_count == 120
              and back.stutter_rate == 0.003)
        check("mean kept", back.avg_gpu_temp_c == 70.0)
        # Corrupt file reads as empty history, never raises.
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        check("corrupt file -> []", store.load() == [])
        # Bad JSON shape also reads as empty.
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"not": "a list"}, fh)
        check("wrong shape -> []", store.load() == [])


def test_history_caps_at_20():
    print("history caps at 20 sessions")
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "sessions.json")
        store = SessionStore(path)
        for i in range(25):
            rec = SessionRecorder(f"game{i}.exe")
            feed(rec, 1, gpu_temp_c=60.0)
            store.save(rec.finish())
        loaded = store.load()
        check("20 kept", len(loaded) == 20)
        check("oldest dropped", loaded[0].process_name == "game5.exe")
        check("newest kept", loaded[-1].process_name == "game24.exe")


def main():
    tests = [
        test_format_duration,
        test_empty_session,
        test_all_na_sensors,
        test_recorder_maths,
        test_brief_spike_does_not_trigger,
        test_sustained_gpu_heat_triggers,
        test_sustained_cpu_heat_triggers,
        test_cpu_bottleneck_triggers,
        test_cpu_bottleneck_needs_low_gpu,
        test_gpu_limit_triggers,
        test_ram_high_triggers,
        test_stutter_triggers,
        test_stutter_needs_gap,
        test_stutter_rate_triggers,
        test_stutter_rate_low_no_fire,
        test_stutter_fallback_old_session,
        test_finish_copies_frame_time_depth,
        test_low_fps_triggers,
        test_session_too_short_gets_nothing,
        test_linux_mode_no_fps,
        test_few_valid_samples_no_rule,
        test_history_store_round_trip,
        test_corrupt_session_dict,
        test_history_caps_at_20,
    ]
    for test in tests:
        test()
    print(f"\n{PASSED} checks passed, 0 failed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
