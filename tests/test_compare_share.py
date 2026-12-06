"""Headless tests for session comparison (compare.py) and the
shareable session report (share.py).

No tkinter, no sensors — run with:

    python3 tests/test_compare_share.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.advisor import Recommendation
from raven_monitor.compare import compare_sessions
from raven_monitor.session import SessionSummary
from raven_monitor.share import render_share_card, share_text

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def by_label(rows):
    return {row.label: row for row in rows}


def summary(**overrides):
    base = dict(
        process_name="game.exe",
        started_at=1700000000.0,
        ended_at=1700000000.0 + 600,
        duration_seconds=600.0,
        sample_count=600,
        avg_fps=72.0,
        low_1pct_fps=50.0,
        low_01pct_fps=38.0,
        avg_frame_time_ms=13.9,
        frame_time_median_ms=13.5,
        frame_time_p95_ms=20.0,
        frame_time_p99_ms=25.0,
        stutter_count=120,
        stutter_rate=0.003,
        frames_total=43000,
        avg_gpu_temp_c=64.0,
        peak_gpu_temp_c=74.0,
        avg_cpu_temp_c=41.0,
        peak_cpu_temp_c=58.0,
        avg_gpu_util_percent=87.0,
        avg_cpu_util_percent=42.0,
        peak_ram_percent=76.0,
    )
    base.update(overrides)
    return SessionSummary(**base)


def main():
    better = summary(
        duration_seconds=660.0, avg_fps=80.0, low_1pct_fps=55.0,
        low_01pct_fps=44.0,
        avg_frame_time_ms=12.5, frame_time_p99_ms=20.0,
        stutter_count=40, stutter_rate=0.001,
        avg_gpu_temp_c=60.0, peak_gpu_temp_c=70.0,
        avg_cpu_temp_c=39.0, peak_cpu_temp_c=55.0,
        avg_gpu_util_percent=92.0, avg_cpu_util_percent=45.0,
        peak_ram_percent=71.0)
    rows = by_label(compare_sessions(summary(), better))

    # -- deltas and verdicts -------------------------------------------
    check("FPS up is better",
          rows["Average FPS"].delta_text == "+8 FPS"
          and rows["Average FPS"].verdict == "better")
    check("1% low up is better",
          rows["1% Low FPS"].delta_text == "+5 FPS"
          and rows["1% Low FPS"].verdict == "better")
    check("0.1% low up is better",
          rows["0.1% Low FPS"].delta_text == "+6 FPS"
          and rows["0.1% Low FPS"].verdict == "better")
    check("frame time down is better",
          rows["Avg frame time"].delta_text == "-1.4 ms"
          and rows["Avg frame time"].verdict == "better")
    check("p99 frame time down is better",
          rows["Frame time p99"].delta_text == "-5.0 ms"
          and rows["Frame time p99"].verdict == "better")
    check("fewer stuttered frames is better",
          rows["Stuttered frames"].delta_text == "-80 frames"
          and rows["Stuttered frames"].verdict == "better")
    check("GPU temp down is better",
          rows["Avg GPU temp"].delta_text == "-4 °C"
          and rows["Avg GPU temp"].verdict == "better")
    check("peak GPU temp down is better",
          rows["Peak GPU temp"].delta_text == "-4 °C"
          and rows["Peak GPU temp"].verdict == "better")
    check("duration delta is human, verdict neutral",
          rows["Session length"].delta_text == "+1m 00s"
          and rows["Session length"].verdict == "neutral")
    check("usage change is neutral, not good/bad",
          rows["Avg GPU usage"].verdict == "neutral")
    check("RAM down is better",
          rows["Peak RAM usage"].delta_text == "-5 %"
          and rows["Peak RAM usage"].verdict == "better")

    # -- worse direction -------------------------------------------------
    worse = summary(avg_fps=60.0, avg_gpu_temp_c=70.0)
    rows = by_label(compare_sessions(summary(), worse))
    check("FPS down is worse",
          rows["Average FPS"].delta_text == "-12 FPS"
          and rows["Average FPS"].verdict == "worse")
    check("GPU temp up is worse",
          rows["Avg GPU temp"].delta_text == "+6 °C"
          and rows["Avg GPU temp"].verdict == "worse")

    # -- same -------------------------------------------------------------
    rows = by_label(compare_sessions(summary(), summary()))
    check("identical sessions read same",
          all(row.delta_text == "same" and row.verdict == "same"
              for row in rows.values()))

    # -- missing metrics are never zero ----------------------------------
    no_fps = summary(avg_fps=None, low_1pct_fps=None,
                     low_01pct_fps=None, avg_frame_time_ms=None,
                     frame_time_p99_ms=None, stutter_rate=None,
                     frames_total=0)
    rows = by_label(compare_sessions(summary(), no_fps))
    check("FPS missing in B is 'only in A', never zero",
          rows["Average FPS"].a_text == "72 FPS"
          and rows["Average FPS"].b_text == "—"
          and rows["Average FPS"].delta_text == "only in A"
          and rows["Average FPS"].verdict == "missing")
    check("0.1% low missing in B is 'only in A'",
          rows["0.1% Low FPS"].delta_text == "only in A"
          and rows["0.1% Low FPS"].verdict == "missing")
    check("stutter missing in B is 'only in A', never zero",
          rows["Stuttered frames"].delta_text == "only in A"
          and rows["Stuttered frames"].verdict == "missing")
    rows = by_label(compare_sessions(no_fps, summary()))
    check("FPS missing in A is 'only in B'",
          rows["Average FPS"].delta_text == "only in B"
          and rows["Average FPS"].verdict == "missing")
    rows = by_label(compare_sessions(no_fps, no_fps))
    check("FPS missing in both is 'no data'",
          rows["Average FPS"].delta_text == "no data"
          and rows["Average FPS"].verdict == "missing")
    no_temps = summary(avg_gpu_temp_c=None, peak_gpu_temp_c=None)
    rows = by_label(compare_sessions(summary(), no_temps))
    check("temp missing shows a dash, not zero",
          rows["Avg GPU temp"].b_text == "—"
          and rows["Avg GPU temp"].delta_text == "only in A")

    # -- share text --------------------------------------------------------
    recs = [Recommendation(
        code="gpu_temp", title="GPU running hot",
        text="Your GPU was at or above 80 °C for 40% of the session.")]
    text = share_text(summary(), recs, alert_count=2)
    check("share text names the game and duration",
          "game.exe" in text and "10m 00s" in text)
    check("share text has the FPS line",
          "Average FPS: 72 FPS" in text)
    check("share text has the 0.1% low line",
          "0.1% Low: 38 FPS" in text)
    check("share text has the frame-time percentiles",
          "p95 20.0 ms" in text and "p99 25.0 ms" in text)
    check("share text has the stutter line",
          "Stutter: 120 frames (0.3% of frames)" in text)
    check("share text has the temps line",
          "Avg GPU temp: 64 °C (peak 74 °C)" in text)
    check("share text has the alert count",
          "Alerts: 2 during this session." in text)
    check("share text includes the recommendation",
          "GPU running hot" in text)
    check("share text has no advice when clean",
          "nothing - no sustained problems." in
          share_text(summary(), []))
    linux_text = share_text(no_fps, [])
    check("Linux session text never mentions FPS",
          "FPS" not in linux_text and "Frame time" not in linux_text)
    check("short session text has no 'what stood out'",
          "What stood out" not in share_text(
              summary(duration_seconds=30.0), []))

    # -- a corrupt stored session never crashes compare / share ---------
    # from_dict used to pass wrong-typed values straight through,
    # so a hand-edited sessions.json crashed compare (int("sixty"))
    # and share_text (started_label). Coerced values keep both
    # working — the worst a bad file does is compare as empty.
    corrupt = SessionSummary.from_dict({
        "process_name": "game.exe", "started_at": "not-a-timestamp",
        "duration_seconds": "sixty", "avg_fps": "fast",
        "avg_gpu_temp_c": "hot", "stutter_count": "five",
        "frames_total": "lots",
    })
    rows = compare_sessions(corrupt, summary())
    check("corrupt session compares without crashing",
          len(rows) == 14)
    text = share_text(corrupt)
    check("corrupt session shares as text without crashing",
          "Session summary" in text and "game.exe" in text)

    # -- share card image ---------------------------------------------------
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "card.png")
        saved = render_share_card(summary(), recs, path, alert_count=2)
        check("card renders to the chosen path", saved == path)
        check("card file exists and is a PNG",
              os.path.isfile(path)
              and open(path, "rb").read(8) == b"\x89PNG\r\n\x1a\n")
        from PIL import Image
        with Image.open(path) as image:
            check("card is 1200x700", image.size == (1200, 700))
        linux_path = os.path.join(tmp, "linux.png")
        check("Linux card renders too",
              render_share_card(no_fps, [], linux_path) == linux_path)
        check("card to a bad path fails softly, no raise",
              render_share_card(summary(), [], os.path.join(
                  tmp, "nope", "card.png")) == "")

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
