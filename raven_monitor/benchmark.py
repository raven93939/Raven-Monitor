"""Raven Monitor — benchmark mode.

A one-click, ~60-second load that scores this PC: CPU single-core
throughput, CPU multi-core throughput, memory bandwidth and disk
read/write, while the app's normal 1-second tick keeps watching
temperatures, clocks and power — so throttling shows up in the
result (a score that sags as the temperature climbs).

The scores are deliberately simple and documented here, because
a score nobody can explain is worse than no score:

- Each part score is just its measured throughput in MB/s,
  rounded to a whole number (hashing, copying, or reading and
  writing that many megabytes per second).
- The overall score is the geometric mean of the part scores
  (scale-free, so the memory number — thousands of MB/s — does
  not drown out the disk number — hundreds). Parts that could
  not be measured are left out of the mean.
- Scores only mean something compared with other Raven Monitor
  runs on the same machine (before and after a CPU upgrade, a
  cooler change, a settings tweak). They are NOT comparable
  with other benchmark tools, and the results view says so.

There is no 3D/GPU score on purpose: a Python tkinter app
cannot run a real 3D load, so inventing one would be a guess.
The GPU is still watched during the run — temperature, clock
and power are reported in the result instead.

How it runs: the load is pure standard library (``hashlib``
for CPU — hashing releases the GIL, so the multi-core stage
genuinely uses every core; ``bytearray`` copies for memory;
plain file writes and reads for disk). It runs in a background
thread (see app.py) and checks a cancel event often, so the UI
and the 1-second tick never block and Cancel stops the load
promptly. A cancelled run saves nothing.

Storage: finished runs are kept in ``benchmarks.json`` next to
``config.json`` (the project root, frozen-aware — see
``paths.project_root``). The file is user data, git-ignored,
and a missing or corrupt file simply means "no history yet".
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime

from .collector import get_system_info
from .paths import project_root

BENCHMARKS_FILENAME = "benchmarks.json"

# How many finished runs to keep in benchmarks.json. Old ones are
# dropped, oldest first — the file stays small and the results
# view stays a recent list, not an archive.
MAX_STORED_BENCHMARKS = 20

# Stage durations (seconds): about a minute of load in total.
# Tests pass a tiny dict instead — the runner takes durations
# as an argument, so a test never waits out a real run.
DEFAULT_DURATIONS = {
    "cpu_single": 12.0,
    "cpu_multi": 18.0,
    "memory": 15.0,
    "disk": 15.0,
}

STAGE_LABELS = {
    "cpu_single": "CPU (single core)",
    "cpu_multi": "CPU (all cores)",
    "memory": "Memory",
    "disk": "Disk",
}

# The work itself: a 64 KiB block hashed over and over (CPU), a
# 64 MiB buffer copied over and over (memory), a 64 MiB file
# written and read over and over (disk). Big enough that the
# per-iteration overhead is noise, small enough to fit anywhere.
HASH_BLOCK_BYTES = 64 * 1024
MEM_BLOCK_BYTES = 64 * 1024 * 1024
DISK_FILE_BYTES = 64 * 1024 * 1024

# Throttling: "hot" is a CPU at or over 90 C or a GPU at or over
# 85 C (the same lines the session recorder uses), and a "sag" is
# the second half of a CPU stage running at least 10% slower than
# the first half. Both together mean "possible throttling" — heat
# alone is not throttling, and a sag alone could be anything
# else stealing the CPU for a moment.
THROTTLE_CPU_TEMP_C = 90.0
THROTTLE_GPU_TEMP_C = 85.0
THROTTLE_DROP_FRACTION = 0.10


def score_from_throughput(mb_per_sec: float | None) -> int | None:
    """A throughput in MB/s as a score: one point per MB/s.

    None (or zero / negative, which means "not measured") stays
    None — a missing part is never scored as zero.
    """
    if mb_per_sec is None or mb_per_sec <= 0:
        return None
    return int(round(mb_per_sec))


def overall_score(part_scores: list[int | None]) -> int | None:
    """Geometric mean of the available part scores, or None.

    The mean is over the parts that were actually measured, so
    one failed part (a disk that could not be written, say)
    shrinks the mean's base instead of zeroing the whole run.
    """
    values = [s for s in part_scores if s is not None and s > 0]
    if not values:
        return None
    mean = math.exp(
        sum(math.log(value) for value in values) / len(values))
    return int(round(mean))


def throttling_suspected(
    peak_cpu_temp_c: float | None,
    peak_gpu_temp_c: float | None,
    first_half_mbs: float | None,
    second_half_mbs: float | None,
) -> bool:
    """True when the run was hot AND a CPU stage sagged.

    Either half missing means "cannot tell" — a cancelled or
    failed stage never accuses the cooling. See the module
    docstring for the lines used.
    """
    hot = (
        (peak_cpu_temp_c is not None
         and peak_cpu_temp_c >= THROTTLE_CPU_TEMP_C)
        or (peak_gpu_temp_c is not None
            and peak_gpu_temp_c >= THROTTLE_GPU_TEMP_C)
    )
    if not hot:
        return False
    if first_half_mbs is None or second_half_mbs is None:
        return False
    if first_half_mbs <= 0:
        return False
    return second_half_mbs < first_half_mbs * (1.0 - THROTTLE_DROP_FRACTION)


def _hash_loop(block: bytes, seconds: float,
               cancel: threading.Event) -> tuple[float, float, float]:
    """Hash ``block`` in a loop for ``seconds``.

    Returns (MB/s overall, MB/s first half, MB/s second half).
    The cancel event is checked every 64 iterations, so a
    cancel stops the loop within milliseconds. Returns zeros
    when cancelled before any work was done.
    """
    size = len(block)
    deadline = time.monotonic() + seconds
    halfway = time.monotonic() + seconds / 2.0
    count = 0
    half_count: int | None = None
    while time.monotonic() < deadline:
        hashlib.sha256(block).digest()
        count += 1
        if half_count is None and time.monotonic() >= halfway:
            half_count = count
        if count % 64 == 0 and cancel.is_set():
            break
    elapsed = max(time.monotonic() - (deadline - seconds), 0.001)
    if half_count is None:
        half_count = count
    total_mb = count * size / (1024 * 1024)
    first_mb = half_count * size / (1024 * 1024)
    second_mb = total_mb - first_mb
    overall = total_mb / elapsed
    first_half = first_mb / max(seconds / 2.0, 0.001)
    second_half = second_mb / max(seconds / 2.0, 0.001)
    return overall, first_half, second_half


def hash_throughput(seconds: float, threads: int = 1,
                    cancel: threading.Event | None = None
                    ) -> tuple[float, float, float]:
    """SHA-256 throughput in MB/s with ``threads`` workers.

    Hashing releases the GIL, so each thread genuinely runs on
    its own core. Returns (MB/s, first-half MB/s, second-half
    MB/s); the halves are the summed workers'. One thread is
    the single-core stage; ``os.cpu_count()`` threads is the
    multi-core stage.
    """
    stop = cancel if cancel is not None else threading.Event()
    threads = max(1, threads)
    block = b"RavenMonitor-benchmark" * (HASH_BLOCK_BYTES // 22 + 1)
    block = block[:HASH_BLOCK_BYTES]
    results: list[tuple[float, float, float] | None] = [None] * threads

    def _worker(index: int) -> None:
        results[index] = _hash_loop(block, seconds, stop)

    workers = [threading.Thread(target=_worker, args=(i,), daemon=True)
               for i in range(threads)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    done = [r for r in results if r is not None]
    if not done:
        return 0.0, 0.0, 0.0
    return (
        sum(r[0] for r in done),
        sum(r[1] for r in done),
        sum(r[2] for r in done),
    )


def memory_throughput(seconds: float,
                      cancel: threading.Event | None = None) -> float:
    """Sequential copy throughput in MB/s (64 MiB buffer)."""
    stop = cancel if cancel is not None else threading.Event()
    src = bytearray(b"\x5a" * MEM_BLOCK_BYTES)
    dst = bytearray(MEM_BLOCK_BYTES)
    deadline = time.monotonic() + seconds
    copies = 0
    while time.monotonic() < deadline:
        dst[:] = src
        copies += 1
        if stop.is_set():
            break
    elapsed = max(time.monotonic() - (deadline - seconds), 0.001)
    return copies * MEM_BLOCK_BYTES / (1024 * 1024) / elapsed


def disk_throughput(seconds: float,
                    cancel: threading.Event | None = None,
                    tmpdir: str | None = None
                    ) -> tuple[float | None, float | None]:
    """Write and read throughput in MB/s, or (None, None) on failure.

    Writes and reads a 64 MiB temp file in the system temp dir
    (or ``tmpdir``) until ``seconds`` pass, then deletes it.
    This measures the OS/filesystem path including the page
    cache, not raw device speed — it is a repeatable comparison
    on the same machine, not a drive review. Any failure (no
    space, read-only temp dir) is (None, None), never a raise.
    """
    stop = cancel if cancel is not None else threading.Event()
    try:
        fd, path = tempfile.mkstemp(prefix="raven-benchmark-",
                                    dir=tmpdir)
        os.close(fd)
    except OSError:
        return None, None
    chunk = b"\x5a" * (1024 * 1024)
    chunks = DISK_FILE_BYTES // len(chunk)
    written_bytes = 0
    read_bytes = 0
    write_seconds = 0.0
    read_seconds = 0.0
    try:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline and not stop.is_set():
            started = time.monotonic()
            with open(path, "wb") as fh:
                for _ in range(chunks):
                    fh.write(chunk)
                    written_bytes += len(chunk)
                    if stop.is_set():
                        break
                fh.flush()
            write_seconds += time.monotonic() - started
            if stop.is_set():
                break
            started = time.monotonic()
            with open(path, "rb") as fh:
                while True:
                    data = fh.read(1024 * 1024)
                    if not data:
                        break
                    read_bytes += len(data)
                    if stop.is_set():
                        break
            read_seconds += time.monotonic() - started
        if stop.is_set() and written_bytes == 0:
            return None, None
        write_mbs = (written_bytes / (1024 * 1024)
                     / max(write_seconds, 0.001))
        read_mbs = (read_bytes / (1024 * 1024)
                    / max(read_seconds, 0.001))
        return read_mbs, write_mbs
    except OSError:
        return None, None
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _as_float(value: object, default: float | None = None) -> float | None:
    """A value as a finite float, or ``default`` when it is not one."""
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


def _as_score(value: object) -> int | None:
    """A stored score as a positive whole number, or None.

    Missing, non-numeric, zero or negative values are all "no
    score" — a corrupt file can never store a 0 that the
    results view would print as a real score.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


@dataclass
class BenchmarkResult:
    """One finished benchmark run: scores, thermals, hardware labels.

    Every throughput / score is None when that part was not
    measured (disk failure, cancelled stage) — never a guessed
    number. ``throttling_suspected`` is the rule in this module,
    not a diagnosis.
    """

    started_at: float = 0.0
    duration_seconds: float = 0.0
    cpu_single_score: int | None = None
    cpu_multi_score: int | None = None
    memory_score: int | None = None
    disk_score: int | None = None
    overall_score: int | None = None
    cpu_single_mbs: float | None = None
    cpu_multi_mbs: float | None = None
    memory_mbs: float | None = None
    disk_read_mbs: float | None = None
    disk_write_mbs: float | None = None
    peak_cpu_temp_c: float | None = None
    peak_gpu_temp_c: float | None = None
    avg_gpu_clock_mhz: float | None = None
    peak_gpu_power_w: float | None = None
    throttling_suspected: bool = False
    cpu_model: str | None = None
    cpu_cores: int = 0
    cpu_threads: int = 0
    gpu_name: str | None = None
    ram_total_gb: float = 0.0

    @property
    def started_label(self) -> str:
        """Local start time for display, e.g. "2026-12-07 22:40"."""
        if not self.started_at:
            return "—"
        try:
            return datetime.fromtimestamp(self.started_at).strftime(
                "%Y-%m-%d %H:%M")
        except (OverflowError, OSError, ValueError):
            return "—"

    @property
    def title(self) -> str:
        """Short title for the history list, e.g. "Overall 1,234"."""
        if self.overall_score is None:
            return "Benchmark (no score)"
        return f"Overall {self.overall_score:,}"

    def to_dict(self) -> dict:
        """Plain dict for benchmarks.json (all values JSON-safe)."""
        return {
            "started_at": self.started_at,
            "duration_seconds": round(self.duration_seconds, 1),
            "cpu_single_score": self.cpu_single_score,
            "cpu_multi_score": self.cpu_multi_score,
            "memory_score": self.memory_score,
            "disk_score": self.disk_score,
            "overall_score": self.overall_score,
            "cpu_single_mbs": self.cpu_single_mbs,
            "cpu_multi_mbs": self.cpu_multi_mbs,
            "memory_mbs": self.memory_mbs,
            "disk_read_mbs": self.disk_read_mbs,
            "disk_write_mbs": self.disk_write_mbs,
            "peak_cpu_temp_c": self.peak_cpu_temp_c,
            "peak_gpu_temp_c": self.peak_gpu_temp_c,
            "avg_gpu_clock_mhz": self.avg_gpu_clock_mhz,
            "peak_gpu_power_w": self.peak_gpu_power_w,
            "throttling_suspected": bool(self.throttling_suspected),
            "cpu_model": self.cpu_model,
            "cpu_cores": self.cpu_cores,
            "cpu_threads": self.cpu_threads,
            "gpu_name": self.gpu_name,
            "ram_total_gb": self.ram_total_gb,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BenchmarkResult":
        """Rebuild a result from a stored dict; bad data -> empty one.

        Every field is coerced to its type (or its default), so a
        hand-edited or half-written benchmarks.json can never
        crash the results view with a wrong-typed value.
        """
        if not isinstance(data, dict):
            return cls()
        known: dict = {
            "started_at": _as_float(data.get("started_at"), 0.0),
            "duration_seconds": _as_float(data.get("duration_seconds"),
                                          0.0),
            "throttling_suspected": bool(
                data.get("throttling_suspected", False)),
            "cpu_model": (data.get("cpu_model")
                          if isinstance(data.get("cpu_model"), str)
                          else None),
            "gpu_name": (data.get("gpu_name")
                         if isinstance(data.get("gpu_name"), str)
                         else None),
        }
        for key in ("cpu_single_mbs", "cpu_multi_mbs", "memory_mbs",
                    "disk_read_mbs", "disk_write_mbs",
                    "peak_cpu_temp_c", "peak_gpu_temp_c",
                    "avg_gpu_clock_mhz", "peak_gpu_power_w",
                    "ram_total_gb"):
            known[key] = _as_float(data.get(key))
        for key in ("cpu_single_score", "cpu_multi_score",
                    "memory_score", "disk_score", "overall_score"):
            known[key] = _as_score(data.get(key))
        for key in ("cpu_cores", "cpu_threads"):
            known[key] = _as_int(data.get(key), 0)
        try:
            return cls(**known)
        except TypeError:
            return cls()


def compare_results(new: BenchmarkResult,
                    previous: BenchmarkResult | None
                    ) -> dict[str, float | None]:
    """Per-part percentage change of ``new`` vs ``previous``.

    +12.0 means the new run scored 12% higher on that part.
    None when there is no previous run, or either side has no
    score for that part (a missing score is not a 0% change).
    """
    parts = ("cpu_single_score", "cpu_multi_score", "memory_score",
             "disk_score", "overall_score")
    deltas: dict[str, float | None] = {}
    for part in parts:
        new_score = getattr(new, part, None)
        old_score = getattr(previous, part, None) \
            if previous is not None else None
        if new_score is None or old_score is None or old_score == 0:
            deltas[part] = None
        else:
            deltas[part] = (new_score - old_score) / old_score * 100.0
    return deltas


# ---------------------------------------------------------------------------
# History storage — benchmarks.json in the project root
# ---------------------------------------------------------------------------

def default_benchmarks_path() -> str:
    """Path of ``benchmarks.json`` in the project root."""
    return os.path.join(project_root(), BENCHMARKS_FILENAME)


class BenchmarkStore:
    """Loads / saves finished benchmark runs (newest last).

    Every method is failure-tolerant: a missing or corrupt file
    reads as an empty history, and a failed write returns False
    instead of raising.
    """

    def __init__(self, path: str | None = None) -> None:
        self.path = path or default_benchmarks_path()

    def load(self) -> list[BenchmarkResult]:
        """All stored runs, oldest first; [] on missing/corrupt file."""
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [BenchmarkResult.from_dict(item) for item in data
                if isinstance(item, dict)]

    def save(self, result: BenchmarkResult) -> bool:
        """Append one run, keeping at most MAX_STORED_BENCHMARKS."""
        runs = self.load()
        runs.append(result)
        runs = runs[-MAX_STORED_BENCHMARKS:]
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump([r.to_dict() for r in runs], fh, indent=2)
                fh.write("\n")
        except OSError:
            return False
        return True


# ---------------------------------------------------------------------------
# The run itself — background thread, progress by callback
# ---------------------------------------------------------------------------

class BenchmarkRunner:
    """Runs the four stages in order, watching the sensors.

    ``sample_fn`` returns the app's latest tick sample (or None)
    and is called about once a second from the run thread —
    only to read temperatures / clocks / power, never to take
    over sampling: the app's own tick keeps doing that, so a
    benchmark never disturbs the live cards, a session or FPS
    tracking. ``progress`` is called with (stage label, elapsed
    seconds, total seconds) a few times a second; the caller
    (app.py) only queues it for the main thread, like the
    update checker. ``run`` returns the finished result, or
    None when the run was cancelled.
    """

    def __init__(self, sample_fn=None,
                 durations: dict | None = None,
                 tmpdir: str | None = None) -> None:
        self.sample_fn = sample_fn
        self.durations = dict(durations or DEFAULT_DURATIONS)
        self.tmpdir = tmpdir
        self._peak_cpu_temp: float | None = None
        self._peak_gpu_temp: float | None = None
        self._gpu_clock_sum = 0.0
        self._gpu_clock_count = 0
        self._peak_gpu_power: float | None = None
        self._run_start = 0.0
        self._total_seconds = sum(
            max(float(self.durations.get(k, 0.0)), 0.0)
            for k in ("cpu_single", "cpu_multi", "memory", "disk"))

    def _watch(self) -> None:
        """Fold one tick sample into the run's thermal record."""
        if self.sample_fn is None:
            return
        try:
            sample = self.sample_fn()
        except Exception:
            return
        if sample is None:
            return
        cpu_temp = getattr(sample, "cpu_temp_c", None)
        if cpu_temp is not None:
            self._peak_cpu_temp = cpu_temp \
                if self._peak_cpu_temp is None \
                else max(self._peak_cpu_temp, cpu_temp)
        gpu_temp = getattr(sample, "gpu_temp_c", None)
        if gpu_temp is not None:
            self._peak_gpu_temp = gpu_temp \
                if self._peak_gpu_temp is None \
                else max(self._peak_gpu_temp, gpu_temp)
        gpu_clock = getattr(sample, "gpu_clock_mhz", None)
        if gpu_clock is not None:
            self._gpu_clock_sum += float(gpu_clock)
            self._gpu_clock_count += 1
        gpu_power = getattr(sample, "gpu_power_w", None)
        if gpu_power is not None:
            self._peak_gpu_power = gpu_power \
                if self._peak_gpu_power is None \
                else max(self._peak_gpu_power, gpu_power)

    def _run_stage(self, key: str, target, cancel: threading.Event,
                   progress) -> object:
        """Run one stage in its own thread, watching + reporting.

        The load runs in a worker thread while this thread joins
        it in short slices, so it can sample the sensors and
        report progress about twice a second. Returns the
        stage's value, or None when the run was cancelled.
        """
        label = STAGE_LABELS.get(key, key)
        seconds = max(float(self.durations.get(key, 0.0)), 0.0)
        box: dict = {}

        def _go() -> None:
            try:
                box["value"] = target(seconds, cancel)
            except Exception as exc:  # kept apart from a cancel
                box["error"] = exc

        worker = threading.Thread(target=_go, daemon=True)
        worker.start()
        while worker.is_alive():
            worker.join(timeout=0.5)
            self._watch()
            if progress is not None:
                progress(label,
                         time.monotonic() - self._run_start,
                         self._total_seconds)
            if cancel.is_set():
                worker.join(timeout=2.0)
                return None
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def run(self, progress=None,
            cancel: threading.Event | None = None
            ) -> BenchmarkResult | None:
        """Run all four stages; the finished result, or None if cancelled."""
        stop = cancel if cancel is not None else threading.Event()
        started_wall = time.time()
        self._run_start = time.monotonic()
        threads = max(1, os.cpu_count() or 1)

        single = self._run_stage(
            "cpu_single",
            lambda s, c: hash_throughput(s, 1, c),
            stop, progress)
        if single is None:
            return None
        single_mbs, single_first, single_second = single

        multi = self._run_stage(
            "cpu_multi",
            lambda s, c: hash_throughput(s, threads, c),
            stop, progress)
        if multi is None:
            return None
        multi_mbs, multi_first, multi_second = multi

        memory_mbs = self._run_stage(
            "memory",
            lambda s, c: memory_throughput(s, c),
            stop, progress)
        if memory_mbs is None:
            return None

        disk = self._run_stage(
            "disk",
            lambda s, c: disk_throughput(s, c, self.tmpdir),
            stop, progress)
        if disk is None:
            return None
        disk_read_mbs, disk_write_mbs = disk

        cpu_single_score = score_from_throughput(single_mbs)
        cpu_multi_score = score_from_throughput(multi_mbs)
        memory_score = score_from_throughput(memory_mbs)
        disk_score = None
        if disk_read_mbs is not None and disk_write_mbs is not None:
            disk_score = score_from_throughput(
                (disk_read_mbs + disk_write_mbs) / 2.0)
        overall = overall_score([cpu_single_score, cpu_multi_score,
                                 memory_score, disk_score])
        throttled = throttling_suspected(
            self._peak_cpu_temp, self._peak_gpu_temp,
            single_first, single_second) or throttling_suspected(
            self._peak_cpu_temp, self._peak_gpu_temp,
            multi_first, multi_second)

        try:
            info = get_system_info()
        except Exception:
            info = None
        duration = max(time.monotonic() - self._run_start, 0.0)
        avg_gpu_clock = None
        if self._gpu_clock_count:
            avg_gpu_clock = self._gpu_clock_sum / self._gpu_clock_count
        return BenchmarkResult(
            started_at=started_wall,
            duration_seconds=duration,
            cpu_single_score=cpu_single_score,
            cpu_multi_score=cpu_multi_score,
            memory_score=memory_score,
            disk_score=disk_score,
            overall_score=overall,
            cpu_single_mbs=round(single_mbs, 1),
            cpu_multi_mbs=round(multi_mbs, 1),
            memory_mbs=round(memory_mbs, 1),
            disk_read_mbs=None if disk_read_mbs is None
            else round(disk_read_mbs, 1),
            disk_write_mbs=None if disk_write_mbs is None
            else round(disk_write_mbs, 1),
            peak_cpu_temp_c=self._peak_cpu_temp,
            peak_gpu_temp_c=self._peak_gpu_temp,
            avg_gpu_clock_mhz=None if avg_gpu_clock is None
            else round(avg_gpu_clock),
            peak_gpu_power_w=self._peak_gpu_power,
            throttling_suspected=throttled,
            cpu_model=getattr(info, "cpu_model", None),
            cpu_cores=getattr(info, "cpu_cores", 0) or 0,
            cpu_threads=getattr(info, "cpu_threads", 0) or 0,
            gpu_name=getattr(info, "gpu_name", None),
            ram_total_gb=getattr(info, "ram_total_gb", 0.0) or 0.0,
        )
