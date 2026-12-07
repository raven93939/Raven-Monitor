"""Performance tests for Raven Monitor (v1.1.0 optimisation pass).

Run with:

    python3 tests/test_performance.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.

What is checked:
- the 1 s tick stays well inside its budget (collector sampling,
  card updates, chart repaints);
- history stays capped at the 60 s window no matter how many
  samples arrive, so memory cannot grow unboundedly;
- card labels are only re-set when their text actually changes;
- the chart blit path paints the same picture as a full draw;
- a 3-hour session's recorder storage stays compact.

The display tests need a screen (they run under Xvfb in this
repo's checks). When no display is available they are skipped
with a note — the headless checks still run. The time budgets
are deliberately generous (several times the measured values on
this VM) so a slower machine does not fail them: they exist to
catch regressions, not to benchmark hardware.
"""

from __future__ import annotations

import os
import statistics
import sys
import time
from array import array

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.collector import Collector, Sample
from raven_monitor.session import SessionRecorder

PASSED = 0
SKIPPED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def skip(name):
    global SKIPPED
    SKIPPED += 1
    print(f"  skip — {name} (no display)")


def _fake_sample(timestamp: float, cpu: float = 20.0) -> Sample:
    """One synthetic sample (no sensors needed)."""
    return Sample(timestamp=timestamp, cpu_percent=cpu, cpu_temp_c=None,
                  cpu_freq_mhz=3000.0, ram_percent=50.0, ram_used_gb=4.0,
                  ram_total_gb=8.0, gpu_temp_c=None, gpu_util_percent=None,
                  gpu_mem_used_mb=None, gpu_mem_total_mb=None,
                  gpu_clock_mhz=None, gpu_power_w=None,
                  gpu_fan_percent=None, disk_read_bps=0.0,
                  disk_write_bps=0.0, net_down_bps=0.0, net_up_bps=0.0,
                  uptime_seconds=100.0)


def _timeit(fn, repeats: int) -> list[float]:
    """Milliseconds per call of fn(), over repeats runs."""
    values = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        values.append((time.perf_counter() - start) * 1000.0)
    return values


def main():
    # -- collector: one tick's sampling is a few ms ------------------
    collector = Collector()
    sample_times = _timeit(collector.sample, 20)
    check("collector.sample mean well under 1 s tick",
          statistics.mean(sample_times) < 50.0)
    print(f"       (mean {statistics.mean(sample_times):.2f} ms, "
          f"max {max(sample_times):.2f} ms over 20 samples)")

    # -- session recorder: compact storage for a long session --------
    recorder = SessionRecorder(process_name="game.exe")
    for i in range(10800):  # 3 hours at 1 sample per second
        recorder.add_sample(_fake_sample(1000.0 + i, cpu=20.0 + i % 10))
    check("recorder keeps one value per sample per metric",
          len(recorder._cpu_util) == 10800
          and len(recorder._gpu_temp) == 0)  # no GPU temps in fakes
    check("recorder storage is compact C arrays, not float objects",
          isinstance(recorder._cpu_util, array)
          and recorder._cpu_util.typecode == "d")
    finish_times = _timeit(lambda: recorder.finish(), 5)
    summary = recorder.finish()
    check("recorder finish is fast even for a 3 h session",
          statistics.mean(finish_times) < 100.0)
    check("recorder summary still correct after 10,800 samples",
          summary.sample_count == 10800
          and summary.avg_cpu_util_percent is not None)

    # -- display tests (need a screen; skip without one) -------------
    try:
        import tkinter as tk

        from raven_monitor import app as app_mod
        root = tk.Tk()
    except Exception:
        skip("tick budget (live app)")
        skip("history stays capped")
        skip("card updates skip unchanged values")
        skip("chart redraw is fast")
        skip("blit matches a full draw")
        print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")
        return

    try:
        app = app_mod.RavenMonitorApp(root)
        # Charts are built lazily (v2.2.0): this suite measures the
        # real repaint, so build them explicitly first.
        app._ensure_charts()
        # Let a few real ticks run so the charts have data.
        end = time.time() + 4
        while time.time() < end:
            root.update()
            time.sleep(0.05)
        root.update()

        # -- a whole tick stays well inside the 1 s refresh ---------
        # Charts sit below the fold at the default size, and a tick
        # skips the repaint while they are off screen (v2.2.0):
        # scroll them into view so the timing and blit checks below
        # measure the real repaint, not the skip.
        app._scroll_canvas.yview_moveto(1.0)
        root.update()

        def _one_tick():
            app._tick()
            if app._after_id is not None:
                try:
                    root.after_cancel(app._after_id)
                except Exception:
                    pass
                app._after_id = None
            root.update()

        tick_times = _timeit(_one_tick, 10)
        check("whole tick mean well under the 1 s refresh",
              statistics.mean(tick_times) < 250.0)
        print(f"       (mean {statistics.mean(tick_times):.2f} ms, "
              f"max {max(tick_times):.2f} ms over 10 ticks)")

        # -- history never grows past the 60 s window ----------------
        # Samples must arrive in time order, as they do from the
        # live collector: out-of-order timestamps would defeat the
        # trim, which drops from the front of the window.
        now = time.time()
        for i in range(200):  # 200 s of samples, 1 s apart
            app._append_history(_fake_sample(now + i))
        check("history capped near 60 s after 200 samples",
              len(app.times) <= 62)
        check("every chart history matches the time window",
              all(len(values) == len(app.times)
                  for values in app.history.values()))
        print(f"       (times held: {len(app.times)})")

        # -- unchanged card values are not re-set --------------------
        sample = collector.sample()
        calls: list[int] = []
        wrapped = []
        for var in app._card_vars.values():
            original_set = var.set

            def counting(value, _orig=original_set):
                calls.append(1)
                return _orig(value)

            var.set = counting
            wrapped.append((var, original_set))
        try:
            app._update_cards(sample)
            calls.clear()
            app._update_cards(sample)
            check("identical sample re-sets no card labels",
                  len(calls) == 0)
        finally:
            for var, original_set in wrapped:
                var.set = original_set

        # -- chart repaints are fast (blit path) ---------------------
        redraw_times = _timeit(app._redraw_charts, 20)
        check("chart repaint mean well under the 1 s refresh",
              statistics.mean(redraw_times) < 150.0)
        print(f"       (mean {statistics.mean(redraw_times):.2f} ms, "
              f"max {max(redraw_times):.2f} ms over 20 repaints)")

        # -- blit paints the same picture as a full draw -------------
        app._redraw_charts()
        root.update()
        app._redraw_charts()
        root.update()
        blit_snap = bytes(app.canvas.buffer_rgba())
        app._chart_bg = None  # force the full-draw path
        app._redraw_charts()
        root.update()
        full_snap = bytes(app.canvas.buffer_rgba())
        width, height = int(app.fig.bbox.width), int(app.fig.bbox.height)
        total_px = len(blit_snap) // 4
        differing = 0
        over_five = 0
        worst = 0
        for i in range(0, len(blit_snap), 4):
            diff = max(abs(blit_snap[i + c] - full_snap[i + c])
                       for c in range(4))
            if diff:
                differing += 1
                worst = max(worst, diff)
                if diff > 5:
                    over_five += 1
        check("blit matches full draw (no dropped lines or fills)",
              over_five < 0.05 * total_px and worst <= 100)
        print(f"       ({over_five} px differ by >5 of {total_px}, "
              f"worst channel diff {worst})")
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    print(f"\n{PASSED} checks passed, 0 failed. ({SKIPPED} skipped)")


if __name__ == "__main__":
    main()
