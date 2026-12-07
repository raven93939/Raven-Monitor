"""Benchmark mode tests for Raven Monitor (benchmark.py and
app.py's Benchmark window).

One click runs a ~60-second load — CPU single-core and
all-cores, memory, disk — then scores this PC, watches
temperatures / clocks / power for throttling, and saves the
run for before/after comparisons. Scores only compare with
other Raven Monitor runs on the same machine, and there is
no 3D/GPU score. The run happens in a background thread, so
the UI and the 1-second tick never block, and Cancel stops
the load promptly.

Needs a display for the widget part; that part is skipped
without one. Run under Xvfb:

    xvfb-run -a python3 tests/test_benchmark.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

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


import raven_monitor.app as app_mod  # noqa: E402
import raven_monitor.benchmark as bench  # noqa: E402
from raven_monitor.benchmark import (  # noqa: E402
    BenchmarkResult,
    BenchmarkRunner,
    BenchmarkStore,
    compare_results,
    disk_throughput,
    hash_throughput,
    memory_throughput,
    overall_score,
    score_from_throughput,
    throttling_suspected,
)

# -- scoring math -----------------------------------------------------------

check("score is one point per MB/s, rounded",
      score_from_throughput(123.4) == 123
      and score_from_throughput(123.6) == 124)
check("score is None when nothing was measured",
      score_from_throughput(None) is None
      and score_from_throughput(0) is None
      and score_from_throughput(-5) is None)

check("overall is the geometric mean of the parts",
      overall_score([100, 400, 900, 1600]) == 490)
check("overall uses only the parts that were measured",
      overall_score([100, None, None, None]) == 100)
check("overall is None when nothing was measured",
      overall_score([None, None]) is None
      and overall_score([]) is None)
check("overall ignores a zero part instead of zeroing out",
      overall_score([100, 0, 400]) == 200)

check("throttling needs heat AND a sag",
      throttling_suspected(95.0, None, 500.0, 400.0) is True)
check("heat alone is not throttling",
      throttling_suspected(95.0, None, 500.0, 480.0) is False)
check("a sag alone is not throttling",
      throttling_suspected(70.0, None, 500.0, 400.0) is False)
check("a GPU at 85 C counts as hot",
      throttling_suspected(None, 85.0, 500.0, 400.0) is True)
check("missing halves mean cannot tell",
      throttling_suspected(95.0, None, None, 400.0) is False
      and throttling_suspected(95.0, None, 500.0, None) is False)
check("a 10% drop is the line, not a 9% one",
      throttling_suspected(95.0, None, 500.0, 450.0) is False
      and throttling_suspected(95.0, None, 500.0, 449.0) is True)

_made = BenchmarkResult(
    cpu_single_score=100, cpu_multi_score=200, memory_score=300,
    disk_score=400, overall_score=200)
_before = BenchmarkResult(
    cpu_single_score=50, cpu_multi_score=200, memory_score=300,
    disk_score=800, overall_score=200)
_deltas = compare_results(_made, _before)
check("comparison is a percentage change per part",
      _deltas["cpu_single_score"] == 100.0
      and _deltas["cpu_multi_score"] == 0.0
      and _deltas["disk_score"] == -50.0
      and _deltas["overall_score"] == 0.0)
check("comparison is None without a previous run",
      all(v is None for v in compare_results(_made, None).values()))
_one_sided = compare_results(
    BenchmarkResult(cpu_single_score=100), BenchmarkResult())
_other_sided = compare_results(
    BenchmarkResult(), BenchmarkResult(cpu_single_score=100))
check("comparison is None for a part with no score either side",
      _one_sided["cpu_single_score"] is None
      and _other_sided["cpu_single_score"] is None)

# -- result storage ---------------------------------------------------------

_round = BenchmarkResult(
    cpu_single_score=123, cpu_multi_score=456, memory_score=789,
    disk_score=101, overall_score=300, cpu_single_mbs=123.4,
    peak_cpu_temp_c=81.0, throttling_suspected=True,
    cpu_model="Test CPU", cpu_cores=6, cpu_threads=12,
    gpu_name="Test GPU", ram_total_gb=16.0)
_back = BenchmarkResult.from_dict(_round.to_dict())
check("result survives a save/load round trip",
      _back.overall_score == 300 and _back.cpu_model == "Test CPU"
      and _back.cpu_threads == 12
      and _back.throttling_suspected is True
      and _back.peak_cpu_temp_c == 81.0)
check("a corrupt dict becomes an empty result, never a crash",
      BenchmarkResult.from_dict({"overall_score": "sixty"}).overall_score
      is None
      and BenchmarkResult.from_dict(
          {"overall_score": 100, "cpu_cores": "six"}).cpu_cores == 0
      and BenchmarkResult.from_dict(None).overall_score is None
      and BenchmarkResult.from_dict("junk").overall_score is None)
check("a bad date label never raises",
      BenchmarkResult(started_at=float("nan")).started_label == "—")

with tempfile.TemporaryDirectory() as _td:
    _path = os.path.join(_td, "benchmarks.json")
    _store = BenchmarkStore(_path)
    check("an empty store loads as no history", _store.load() == [])
    check("a saved run loads back", _store.save(_round)
          and len(_store.load()) == 1
          and _store.load()[0].overall_score == 300)
    for _i in range(25):
        _store.save(BenchmarkResult(overall_score=_i))
    check("history is capped at 20, oldest first",
          len(_store.load()) == 20
          and _store.load()[0].overall_score == 5
          and _store.load()[-1].overall_score == 24)
    with open(_path, "w", encoding="utf-8") as _fh:
        _fh.write("{not json")
    check("a corrupt history file reads as empty",
          _store.load() == [])
    with open(_path, "w", encoding="utf-8") as _fh:
        _fh.write("[1, 2, 3]")
    check("a history of the wrong shape reads as empty",
          _store.load() == [])
    _store2 = BenchmarkStore(os.path.join(_td, "no-dir", "b.json"))
    check("a failed write returns False instead of raising",
          _store2.save(_round) is False)

# -- workloads: fast, real stages -------------------------------------------
# Tiny durations: the point is that the work runs and measures
# something positive, not the numbers themselves.

_single = hash_throughput(0.5, 1)
check("single-core hashing measures a positive throughput",
      _single[0] > 0 and _single[1] > 0 and _single[2] > 0)
_multi = hash_throughput(0.5, 2)
check("multi-thread hashing measures a positive throughput",
      _multi[0] > 0)
if os.cpu_count() and os.cpu_count() > 1:
    check("multi-thread hashing beats single-thread hashing "
          "on this multi-core machine",
          _multi[0] > _single[0])
check("memory copying measures a positive throughput",
      memory_throughput(0.5) > 0)

with tempfile.TemporaryDirectory() as _td:
    _before_files = set(os.listdir(_td))
    _read, _write = disk_throughput(0.5, tmpdir=_td)
    check("disk read/write measure positive throughputs",
          _read is not None and _read > 0
          and _write is not None and _write > 0)
    check("the disk stage cleans up its temp file",
          set(os.listdir(_td)) == _before_files)
check("a disk stage with no usable temp dir fails honestly",
      disk_throughput(0.5, tmpdir="/definitely/not/a/dir") == (None, None))

_stop = threading.Event()
_stop.set()
_t0 = time.monotonic()
hash_throughput(5.0, 1, _stop)
check("a cancel set before a stage returns at once",
      time.monotonic() - _t0 < 1.0)
_stop2 = threading.Event()


def _stop_soon():
    time.sleep(0.3)
    _stop2.set()


threading.Thread(target=_stop_soon, daemon=True).start()
_t0 = time.monotonic()
hash_throughput(5.0, 1, _stop2)
check("a stage stops promptly when cancelled mid-run",
      time.monotonic() - _t0 < 1.0)

# -- the runner, end to end (short stages) ----------------------------------

_tiny = {"cpu_single": 0.4, "cpu_multi": 0.4, "memory": 0.4, "disk": 0.4}


class _FakeSample:
    cpu_temp_c = 72.0
    gpu_temp_c = 65.0
    gpu_clock_mhz = 1800
    gpu_power_w = 120.0


_seen = []


def _progress(label, elapsed, total):
    _seen.append((label, elapsed, total))


_runner = BenchmarkRunner(sample_fn=lambda: _FakeSample(),
                          durations=_tiny)
_t0 = time.monotonic()
_result = _runner.run(progress=_progress)
_took = time.monotonic() - _t0
check("a short run finishes with all four scores",
      _result is not None
      and _result.cpu_single_score is not None
      and _result.cpu_multi_score is not None
      and _result.memory_score is not None
      and _result.disk_score is not None
      and _result.overall_score is not None)
check("a short run takes about the sum of its stages",
      1.0 < _took < 6.0)
check("the run reports progress through every stage",
      {label for label, _, _ in _seen}
      == {"CPU (single core)", "CPU (all cores)", "Memory", "Disk"})
check("the run watched the tick sample's temperatures",
      _result.peak_cpu_temp_c == 72.0
      and _result.peak_gpu_temp_c == 65.0
      and _result.avg_gpu_clock_mhz == 1800
      and _result.peak_gpu_power_w == 120.0)
check("a cool, steady run is not flagged as throttling",
      _result.throttling_suspected is False)
check("the run records its hardware labels",
      _result.cpu_cores > 0 and _result.ram_total_gb > 0)
check("the run tolerates a sample function that gives nothing",
      BenchmarkRunner(sample_fn=lambda: None,
                      durations=_tiny).run() is not None)
check("the run tolerates a sample function that raises",
      BenchmarkRunner(sample_fn=lambda: 1 / 0,
                      durations=_tiny).run() is not None)

_cancel = threading.Event()
_cancel_runner = BenchmarkRunner(durations={
    "cpu_single": 5.0, "cpu_multi": 5.0, "memory": 5.0, "disk": 5.0})


def _cancel_soon():
    time.sleep(0.3)
    _cancel.set()


threading.Thread(target=_cancel_soon, daemon=True).start()
_t0 = time.monotonic()
check("a cancelled run returns None promptly and saves nothing",
      _cancel_runner.run(cancel=_cancel) is None
      and time.monotonic() - _t0 < 3.0)

# -- display: sidebar item, dialog, run, cancel -----------------------------

_DISPLAY_CHECKS = [
    "sidebar has a Benchmark item under Tools",
    "benchmark dialog opens with a Run button and history",
    "a run completes and shows its scores in the dialog",
    "the tick keeps running while a benchmark runs",
    "cancel stops a run promptly and saves nothing",
    "closing the dialog mid-run cancels the run",
    "results view says scores only compare within Raven Monitor",
]

try:
    import tkinter as tk  # noqa: E402
    _probe = tk.Tk()
    _probe.withdraw()
    _probe.destroy()
    _have_display = True
except Exception:
    _have_display = False

if not _have_display:
    for _name in _DISPLAY_CHECKS:
        skip(_name)
else:
    def _pump_until(root, condition, timeout=10.0):
        """Pump the event loop until condition() or the timeout."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            root.update()
            root.update_idletasks()
            if condition():
                return True
            time.sleep(0.02)
        root.update()
        root.update_idletasks()
        return condition()

    def _make_app():
        root = tk.Tk()
        root.withdraw()
        root.geometry("1400x980")
        return root, app_mod.RavenMonitorApp(root)

    def _walk(widget, found):
        for child in widget.winfo_children():
            found.append(child)
            _walk(child, found)

    def _find_label(window, text):
        found = []
        _walk(window, found)
        for widget in found:
            if (widget.winfo_class() == "Label"
                    and text in str(widget.cget("text"))):
                return widget
        return None

    with tempfile.TemporaryDirectory() as _td:
        _store_path = os.path.join(_td, "benchmarks.json")
        _root, _app = _make_app()
        _app._benchmark_store = BenchmarkStore(_store_path)
        try:
            check("sidebar has a Benchmark item under Tools",
                  "benchmark" in _app._sidebar_items
                  and "Benchmark" in str(
                      _app._sidebar_items["benchmark"]["btn"].cget(
                          "text")))
            _app._show_benchmark()
            _win = _app._benchmark_window
            check("benchmark dialog opens with a Run button and history",
                  _win is not None and _win.winfo_exists()
                  and _app._benchmark_run_btn is not None
                  and str(_app._benchmark_run_btn.cget("text"))
                  == "Run benchmark"
                  and _find_label(_win, "No runs yet") is not None)
            # Short stages for the UI run, restored afterwards.
            _saved_durations = dict(bench.DEFAULT_DURATIONS)
            bench.DEFAULT_DURATIONS = dict(_tiny)
            try:
                _app._benchmark_run_btn.invoke()
                _pump_until(
                    _root,
                    lambda: _app._benchmark_result is not None,
                    timeout=15.0)
                check("a run completes and shows its scores in the dialog",
                      _app._benchmark_result is not None
                      and _app._benchmark_result.overall_score is not None
                      and _find_label(_win, "Overall score") is not None
                      and "Finished in" in
                      _app._benchmark_stage_var.get())
                check("results view says scores only compare "
                      "within Raven Monitor",
                      _find_label(
                          _win,
                          "only mean something compared with other "
                          "Raven Monitor runs") is not None)
                check("a finished run is saved to history",
                      len(_app._benchmark_store.load()) == 1)
                # A second run, watched while it is in flight.
                bench.DEFAULT_DURATIONS = {
                    "cpu_single": 2.0, "cpu_multi": 2.0,
                    "memory": 2.0, "disk": 2.0}
                _app._benchmark_run_btn.invoke()
                _saw_progress = _pump_until(
                    _root,
                    lambda: _app._benchmark_stage_var is not None
                    and "CPU (single core)" in
                    _app._benchmark_stage_var.get(),
                    timeout=5.0)
                _stage_first = _app._benchmark_stage_var.get()
                time.sleep(1.0)
                _root.update()
                _stage_later = _app._benchmark_stage_var.get()
                check("the tick keeps running while a benchmark runs",
                      _saw_progress
                      and _stage_first != _stage_later
                      and _app._latest_sample is not None
                      and _app.root.winfo_exists())
                _app._benchmark_cancel_btn.invoke()
                _pump_until(
                    _root,
                    lambda: not _app._benchmark_running,
                    timeout=5.0)
                check("cancel stops a run promptly and saves nothing",
                      not _app._benchmark_running
                      and "cancelled" in
                      _app._benchmark_stage_var.get().lower()
                      and len(_app._benchmark_store.load()) == 1)
                # Close mid-run cancels the run behind it.
                _app._benchmark_run_btn.invoke()
                _pump_until(
                    _root,
                    lambda: _app._benchmark_running,
                    timeout=5.0)
                _app._close_benchmark_window()
                _pump_until(
                    _root,
                    lambda: not _app._benchmark_running,
                    timeout=5.0)
                check("closing the dialog mid-run cancels the run",
                      not _app._benchmark_running
                      and _app._benchmark_window is None
                      and len(_app._benchmark_store.load()) == 1)
            finally:
                bench.DEFAULT_DURATIONS = _saved_durations
        finally:
            _root.destroy()

print(f"\n{PASSED} checks passed, {SKIPPED} skipped, 0 failed.")
sys.exit(0 if PASSED > 0 else 1)
