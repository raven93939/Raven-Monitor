"""Raven Monitor — sensor collection.

All hardware reading lives here. The UI in ``app.py`` only displays
what this module returns, so the collector can be tested headless.

Rules:
- Never invent a reading. If a sensor is unavailable, return ``None``.
- GPUs are read vendor-first: NVIDIA with ``nvidia-smi`` (ships with
  the NVIDIA driver), AMD with ``amd-smi`` (or the older ``rocm-smi``
  on Linux), Intel with ``xpu-smi`` (Intel XPU Manager). On Windows,
  LibreHardwareMonitor over WMI is a best-effort fallback for
  AMD/Intel live stats, and ``Win32_VideoController`` gives the GPU
  name/VRAM when no vendor tool is present. No hard dependency on
  ``pynvml`` or any vendor SDK.
- CPU temperature on Windows needs a hardware-monitor driver:
  LibreHardwareMonitor (or OpenHardwareMonitor) exposed over WMI,
  or the optional ``wmi`` package. Without it the value is ``None``
  and the UI shows "N/A" — that is honest, not a bug.
- On Linux, ``psutil.sensors_temperatures()`` is used where available.
"""

from __future__ import annotations

import csv
import io
import json
import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime

import psutil


# ---------------------------------------------------------------------------
# Data containers
# ---------------------------------------------------------------------------

@dataclass
class SystemInfo:
    """Static (mostly) information about this machine."""

    os_name: str = "Unknown"
    cpu_model: str = "Unknown"
    cpu_cores: int = 0
    cpu_threads: int = 0
    ram_total_gb: float = 0.0
    gpu_vendor: str | None = None
    gpu_name: str | None = None
    gpu_vram_total_mb: int | None = None
    motherboard: str | None = None
    disks: list[dict] = field(default_factory=list)


@dataclass
class Sample:
    """One reading, taken once per refresh tick."""

    timestamp: float = 0.0
    cpu_percent: float | None = None
    cpu_temp_c: float | None = None
    cpu_freq_mhz: float | None = None
    ram_percent: float | None = None
    ram_used_gb: float | None = None
    ram_total_gb: float = 0.0
    gpu_temp_c: float | None = None
    gpu_util_percent: float | None = None
    gpu_mem_used_mb: int | None = None
    gpu_mem_total_mb: int | None = None
    gpu_clock_mhz: int | None = None
    gpu_power_w: float | None = None
    gpu_fan_percent: int | None = None
    gpu_vendor: str | None = None
    fps_current: float | None = None
    fps_avg: float | None = None
    fps_1pct_low: float | None = None
    fps_01pct_low: float | None = None
    frame_time_ms: float | None = None
    disk_read_bps: float = 0.0
    disk_write_bps: float = 0.0
    net_down_bps: float = 0.0
    net_up_bps: float = 0.0
    uptime_seconds: float = 0.0
    # Sensor depth (v1.3.0): per-core CPU usage (always available
    # via psutil), per-core CPU temperatures (where the platform
    # exposes them — Intel coretemp on Linux, LibreHardwareMonitor
    # on Windows; AMD on Linux has no per-core temp sensor, so it
    # stays None there), and GPU hotspot / memory-junction
    # temperature (AMD via amd-smi/rocm-smi "junction", Windows via
    # LibreHardwareMonitor "GPU Hot Spot"; nvidia-smi does not
    # expose a hotspot reading, so NVIDIA stays None there — see
    # README "Sensor depth"). All None when unavailable: never
    # invented, never zero-filled.
    cpu_per_core: tuple[float, ...] | None = None
    cpu_core_temps: tuple[float, ...] | None = None
    gpu_hotspot_c: float | None = None


# ---------------------------------------------------------------------------
# Static system info
# ---------------------------------------------------------------------------

def _cpu_model_linux() -> str:
    """Best-effort CPU name from /proc/cpuinfo on Linux."""
    try:
        with open("/proc/cpuinfo", encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return ""


def _cpu_model_windows() -> str:
    """CPU name via WMI on Windows, if the optional ``wmi`` package exists."""
    try:
        import wmi  # type: ignore

        c = wmi.WMI()
        for cpu in c.Win32_Processor():
            if cpu.Name:
                return str(cpu.Name).strip()
    except Exception:
        pass
    return ""


def _motherboard_windows() -> str | None:
    """Motherboard product/manufacturer via WMI on Windows."""
    try:
        import wmi  # type: ignore

        c = wmi.WMI()
        for board in c.Win32_BaseBoard():
            product = str(board.Product or "").strip()
            maker = str(board.Manufacturer or "").strip()
            if product:
                return f"{maker} {product}".strip()
    except Exception:
        pass
    return None


def _motherboard_linux() -> str | None:
    """Motherboard from DMI files on Linux (may need root to read)."""
    try:
        base = "/sys/devices/virtual/dmi/id"
        with open(os.path.join(base, "board_vendor"), encoding="utf-8") as fh:
            vendor = fh.read().strip()
        with open(os.path.join(base, "board_name"), encoding="utf-8") as fh:
            name = fh.read().strip()
        if name:
            return f"{vendor} {name}".strip()
    except OSError:
        pass
    return None


# ---------------------------------------------------------------------------
# GPU tools — one small runner per vendor CLI, then vendor detection,
# parsing helpers, and the WMI fallbacks (Windows only).
#
# Live stats always use the same keys:
#   temp_c, util_percent, mem_used_mb, mem_total_mb, clock_mhz,
#   power_w, fan_percent
# Any field a vendor/tool cannot provide reliably stays None.
# ---------------------------------------------------------------------------

_GPU_LIVE_KEYS = (
    "temp_c",
    "util_percent",
    "mem_used_mb",
    "mem_total_mb",
    "clock_mhz",
    "power_w",
    "fan_percent",
    # GPU hotspot / memory-junction temperature. Only the backends
    # that actually expose it fill it in (AMD junction, LHM
    # "GPU Hot Spot"); nvidia-smi has no such field, so NVIDIA
    # stays None — see the README, never a guessed value.
    "hotspot_c",
)


def _empty_gpu_live() -> dict:
    """All-None live GPU fields."""
    return {key: None for key in _GPU_LIVE_KEYS}


def _all_none(fields: dict) -> bool:
    return all(value is None for value in fields.values())


def _run_tool(exe_name: str, *args: str, timeout: int = 5) -> str | None:
    """Run a vendor CLI and return stdout, or None if unavailable.

    The executable must be on PATH; a missing tool, a non-zero exit
    code, a timeout, or empty output all mean "not available here".
    """
    exe = shutil.which(exe_name)
    if not exe:
        return None
    try:
        result = subprocess.run(
            [exe, *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _nvidia_smi(*args: str) -> str | None:
    """Run nvidia-smi and return stdout, or None if it is unavailable."""
    return _run_tool("nvidia-smi", *args)


def _amd_smi(*args: str) -> str | None:
    """Run amd-smi and return stdout, or None if it is unavailable."""
    return _run_tool("amd-smi", *args)


def _rocm_smi(*args: str) -> str | None:
    """Run rocm-smi (older AMD tool, Linux) or None if unavailable."""
    return _run_tool("rocm-smi", *args)


def _xpu_smi(*args: str) -> str | None:
    """Run xpu-smi (Intel) and return stdout, or None if unavailable."""
    return _run_tool("xpu-smi", *args)


# --- numeric helpers for the vendor parsers -------------------------------

_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")


def _to_float(value: object) -> float | None:
    """Best-effort float from a number, "45", "45 C" or "N/A" (None)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _NUM_RE.search(str(value))
    if not match:
        return None
    try:
        return float(match.group(0))
    except ValueError:
        return None


def _to_int(value: object) -> int | None:
    parsed = _to_float(value)
    return int(parsed) if parsed is not None else None


def _norm_key(key: str) -> str:
    """Normalise a header/key for comparison: lower-case, alphanumerics."""
    return "".join(ch for ch in key.lower() if ch.isalnum())


def _find_one(data: object, name: str) -> object:
    """First scalar value stored under key ``name`` in nested data.

    Keys are compared after normalisation, so "gfx_activity",
    "GFX Activity" and "gfxActivity" all match. Dict/list values are
    searched through, never returned themselves.
    """
    want = _norm_key(name)
    stack: list[object] = [data]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if _norm_key(str(key)) == want:
                    if isinstance(value, (int, float, str, bool)):
                        return value
                stack.append(value)
        elif isinstance(item, list):
            stack.extend(item)
    return None


def _find_key(data: object, *names: str) -> object:
    """First scalar found for any of ``names`` (in preference order)."""
    for name in names:
        value = _find_one(data, name)
        if value is not None:
            return value
    return None


# --- LibreHardwareMonitor / OpenHardwareMonitor (Windows, WMI) -------------

def _lhm_sensor_rows() -> list[dict]:
    """All LibreHardwareMonitor / OpenHardwareMonitor sensors, or [].

    Each row is {"identifier", "sensor_type", "name", "value"}.
    Returns [] when the ``wmi`` package is missing or neither monitor
    is running. The identifier encodes the hardware, e.g.
    "/amdgpu/0/temperature/0" or "/nvidiagpu/0/load/0".

    Every failure updates :func:`lhm_diagnosis` with the stage it
    failed at, instead of one silent [] for all of them — the UI
    reports the stage (see app._na_reason), so a user whose
    monitor IS running gets a real cause instead of "needs
    LibreHardwareMonitor running" for every possible failure.
    """
    try:
        import wmi  # type: ignore
    except ImportError as exc:
        _set_lhm_diagnosis(
            "wmi_missing",
            f"the 'wmi' package could not be imported ({exc})",
            lhm_running=None)
        return []
    connected = False
    saw_empty_namespace = False
    last_error = ""
    for namespace in (r"root\LibreHardwareMonitor", r"root\OpenHardwareMonitor"):
        try:
            c = wmi.WMI(namespace=namespace)
            sensors = c.Sensor()
        except Exception as exc:
            last_error = str(exc)
            continue
        connected = True
        rows: list[dict] = []
        for sensor in sensors:
            try:
                rows.append(
                    {
                        "identifier": str(getattr(sensor, "Identifier", "") or ""),
                        "sensor_type": str(getattr(sensor, "SensorType", "") or ""),
                        "name": str(getattr(sensor, "Name", "") or ""),
                        "value": float(getattr(sensor, "Value")),
                    }
                )
            except (AttributeError, TypeError, ValueError):
                continue
        if rows:
            _set_lhm_diagnosis(_lhm_rows_stage(rows), "", lhm_running=True)
            return rows
        saw_empty_namespace = True
    if not connected:
        _set_lhm_diagnosis(
            "namespace_missing",
            last_error
            or "neither root\\LibreHardwareMonitor nor "
               "root\\OpenHardwareMonitor exists in WMI",
            lhm_running=_lhm_process_running())
        return []
    # A namespace answered, but it publishes no sensors at all.
    # The usual cause is LibreHardwareMonitor running without
    # elevation: its WMI provider then has nothing to publish.
    # (Its kernel driver needs admin rights.)
    _set_lhm_diagnosis(
        "no_sensors",
        "the WMI namespace exists but publishes no sensors",
        lhm_running=_lhm_process_running())
    return []


def _lhm_rows_stage(rows: list[dict]) -> str:
    """Diagnosis stage for a non-empty sensor list.

    "ok" when a CPU temperature sensor is among the rows, else
    "no_cpu_temp" — the monitor is running and publishing, but
    nothing in it is a CPU temperature (the "CPU Package" /
    "CPU Core" rows _cpu_temp_windows_wmi reads).
    """
    for row in rows:
        if row["sensor_type"] != "Temperature":
            continue
        if "CPU Package" in row["name"] or "CPU Core" in row["name"]:
            return "ok"
    return "no_cpu_temp"


def _set_lhm_diagnosis(stage: str, detail: str,
                       lhm_running: bool | None) -> None:
    """Record the latest LibreHardwareMonitor failure stage."""
    _LHM_DIAGNOSIS["stage"] = stage
    _LHM_DIAGNOSIS["detail"] = detail
    _LHM_DIAGNOSIS["lhm_running"] = lhm_running


# Last LibreHardwareMonitor diagnosis, set by _lhm_sensor_rows on
# every read: {"stage", "detail", "lhm_running"}. Stages:
#   "not_checked"       — no read has happened yet
#   "ok"                — sensors present, incl. a CPU temperature
#   "wmi_missing"       — the 'wmi' package could not be imported
#   "namespace_missing" — neither WMI namespace exists
#   "no_sensors"        — a namespace exists but publishes nothing
#   "no_cpu_temp"       — sensors exist, but no CPU temperature
# "lhm_running" is True when a LibreHardwareMonitor /
# OpenHardwareMonitor process was seen running, False when none
# was, None when that was not checked.
_LHM_DIAGNOSIS: dict = {
    "stage": "not_checked", "detail": "", "lhm_running": None,
}


def lhm_diagnosis() -> dict:
    """Last LibreHardwareMonitor failure stage (see _LHM_DIAGNOSIS)."""
    return dict(_LHM_DIAGNOSIS)


_LHM_PROCESS_CACHE: dict = {"at": 0.0, "running": False}


def _lhm_process_running() -> bool:
    """True when LibreHardwareMonitor / OpenHardwareMonitor is running.

    Best-effort process scan (psutil), cached for 10 s so a
    failing WMI read does not rescan the process list on every
    tick. Never raises.
    """
    now = time.monotonic()
    if now - _LHM_PROCESS_CACHE["at"] < 10.0:
        return _LHM_PROCESS_CACHE["running"]
    running = False
    try:
        for proc in psutil.process_iter(["name", "exe"]):
            try:
                name = (proc.info.get("name") or "").lower()
                exe = (proc.info.get("exe") or "").lower()
            except Exception:
                continue
            if ("librehardwaremonitor" in name
                    or "openhardwaremonitor" in name
                    or "librehardwaremonitor" in exe
                    or "openhardwaremonitor" in exe):
                running = True
                break
    except Exception:
        pass
    _LHM_PROCESS_CACHE["at"] = now
    _LHM_PROCESS_CACHE["running"] = running
    return running


# LibreHardwareMonitor rows are read by three places per tick
# (CPU temperature, per-core CPU temperatures, GPU sensors).
# One WMI Sensor() enumeration per second is enough — the values
# only change once a second anyway — so the rows are cached for
# 1 s. Without this, the per-core work would have tripled the
# WMI cost of every tick on Windows.
_LHM_ROWS_CACHE: dict = {"at": 0.0, "rows": []}


def _lhm_sensor_rows_cached(max_age_s: float = 1.0) -> list[dict]:
    """LibreHardwareMonitor rows, cached for up to ``max_age_s``.

    Same rows as :func:`_lhm_sensor_rows`, just not re-read from
    WMI on every call within the same tick. Never raises.
    """
    now = time.monotonic()
    if (_LHM_ROWS_CACHE["rows"]
            and now - _LHM_ROWS_CACHE["at"] < max_age_s):
        return _LHM_ROWS_CACHE["rows"]
    rows = _lhm_sensor_rows()
    _LHM_ROWS_CACHE["at"] = now
    _LHM_ROWS_CACHE["rows"] = rows
    return rows


def reset_lhm_rows_cache() -> None:
    """Forget the cached rows (for tests only)."""
    _LHM_ROWS_CACHE["at"] = 0.0
    _LHM_ROWS_CACHE["rows"] = []
    _LHM_DIAGNOSIS["stage"] = "not_checked"
    _LHM_DIAGNOSIS["detail"] = ""
    _LHM_DIAGNOSIS["lhm_running"] = None
    _LHM_PROCESS_CACHE["at"] = 0.0
    _LHM_PROCESS_CACHE["running"] = False


def _lhm_cpu_core_temps() -> tuple[float, ...]:
    """Per-core CPU temperatures from LibreHardwareMonitor.

    Sensors are named "CPU Core #1", "CPU Core #2", … — returned
    sorted by core number. Empty when LibreHardwareMonitor is
    not running (Windows) — never a guessed value.
    """
    temps: dict[int, float] = {}
    for row in _lhm_sensor_rows_cached():
        if row["sensor_type"] != "Temperature":
            continue
        match = re.match(r"CPU Core #(\d+)", row["name"])
        if match:
            temps[int(match.group(1))] = row["value"]
    return tuple(temps[i] for i in sorted(temps))


def _vendor_from_gpu_name(name: str) -> str | None:
    """NVIDIA / AMD / Intel from a GPU marketing name, or None."""
    low = name.lower()
    if any(k in low for k in ("nvidia", "geforce", "quadro", "rtx", "gtx", "tesla")):
        return "NVIDIA"
    if any(k in low for k in ("amd", "radeon", " vega")) or " rx " in f" {low} ":
        return "AMD"
    if any(k in low for k in ("intel", "arc", "iris", " uhd", " xe ")):
        return "Intel"
    return None


def _vendor_from_lhm_identifier(identifier: str) -> str | None:
    """GPU vendor from a LibreHardwareMonitor identifier, or None."""
    low = identifier.lower()
    if "nvidiagpu" in low:
        return "NVIDIA"
    if "amdgpu" in low:
        return "AMD"
    if "inteligpu" in low or "intelgpu" in low:
        return "Intel"
    return None


def _lhm_gpu_sensors() -> tuple[dict, str | None]:
    """GPU readings from LibreHardwareMonitor, plus an inferred vendor.

    Sensor names vary by card and driver, so matching is loose:
    Temperature "GPU Core", Load "GPU Core", Clock "GPU Core",
    Power "GPU Package", Control "GPU Fan" (a percentage), and Data
    "GPU Memory Used" / "GPU Memory Total" (reported in GB by LHM,
    converted to MiB). A Fan sensor reports RPM, not %, so it is only
    used as a percentage when its value is <= 100.
    Returns (fields_dict, vendor_or_None).
    """
    fields = _empty_gpu_live()
    vendor: str | None = None
    for row in _lhm_sensor_rows_cached():
        identifier = row["identifier"]
        stype = row["sensor_type"]
        name = row["name"]
        value = row["value"]
        if "GPU" not in name and "GPU" not in identifier:
            continue
        if vendor is None:
            vendor = _vendor_from_lhm_identifier(identifier) or _vendor_from_gpu_name(name)
        # Hot spot first: "GPU Hot Spot" also contains "GPU", so
        # the generic temperature branch below would otherwise
        # swallow it as the edge temperature.
        if stype == "Temperature" and "Hot Spot" in name:
            if fields["hotspot_c"] is None:
                fields["hotspot_c"] = value
        elif stype == "Temperature" and "GPU" in name:
            if fields["temp_c"] is None or name == "GPU Core":
                fields["temp_c"] = value
        elif stype == "Load" and "GPU Core" in name:
            if fields["util_percent"] is None:
                fields["util_percent"] = value
        elif stype == "Clock" and "GPU Core" in name:
            if fields["clock_mhz"] is None:
                fields["clock_mhz"] = int(value)
        elif stype == "Power" and "GPU" in name:
            if fields["power_w"] is None or "Package" in name:
                fields["power_w"] = value
        elif stype == "Control" and "Fan" in name and "GPU" in name:
            if fields["fan_percent"] is None:
                fields["fan_percent"] = int(value)
        elif stype == "Fan" and "GPU" in name:
            if fields["fan_percent"] is None and value <= 100:
                fields["fan_percent"] = int(value)
        elif stype == "Data" and "GPU Memory Used" in name:
            if fields["mem_used_mb"] is None:
                fields["mem_used_mb"] = int(value * 1024)
        elif stype == "Data" and "GPU Memory Total" in name:
            if fields["mem_total_mb"] is None:
                fields["mem_total_mb"] = int(value * 1024)
    return fields, vendor


def _win32_video_controller_info() -> tuple[str | None, int | None, str | None]:
    """(name, vram_mib, vendor) from Win32_VideoController, or Nones.

    Windows only, needs the optional ``wmi`` package. Skips the
    Microsoft Basic / Remote Display Adapter. AdapterRAM is a 32-bit
    value and wraps on cards with more than 4 GiB, so a value at the
    32-bit ceiling is treated as unreliable and returned as None.
    """
    if platform.system() != "Windows":
        return None, None, None
    try:
        import wmi  # type: ignore
    except ImportError:
        return None, None, None
    try:
        controllers = wmi.WMI().Win32_VideoController()
    except Exception:
        return None, None, None
    for ctrl in controllers:
        try:
            name = str(getattr(ctrl, "Name", "") or "").strip()
        except Exception:
            continue
        if not name or "Microsoft Basic Display" in name or "Microsoft Remote Display" in name:
            continue
        vendor = _vendor_from_gpu_name(name)
        vram: int | None = None
        try:
            ram_bytes = int(getattr(ctrl, "AdapterRAM", 0) or 0)
        except (TypeError, ValueError):
            ram_bytes = 0
        if 0 < ram_bytes < 0xFFFFFFFF:
            vram = ram_bytes // (1024 * 1024)
        return name or None, vram, vendor
    return None, None, None


# --- vendor detection -------------------------------------------------------
# Detected once per process: probing every vendor CLI on every 1 s tick
# would spawn several subprocesses a second. The cache is module-level
# so get_system_info() and get_gpu_live() agree on the vendor.

_GPU_VENDOR_CACHE: dict = {"done": False, "vendor": None}


def reset_gpu_vendor_cache() -> None:
    """Forget the cached vendor (for tests only)."""
    _GPU_VENDOR_CACHE["done"] = False
    _GPU_VENDOR_CACHE["vendor"] = None


def detect_gpu_vendor() -> str | None:
    """Detect the primary GPU vendor, cached for the process.

    Order: NVIDIA (nvidia-smi answers) -> AMD (amd-smi or rocm-smi
    answers) -> Intel (xpu-smi answers) -> Windows video-controller
    name -> LibreHardwareMonitor GPU sensors. Returns "NVIDIA",
    "AMD", "Intel", or None when no GPU can be identified.
    """
    if _GPU_VENDOR_CACHE["done"]:
        return _GPU_VENDOR_CACHE["vendor"]
    vendor: str | None = None
    if _nvidia_smi("--query-gpu=name", "--format=csv,noheader,nounits"):
        vendor = "NVIDIA"
    elif _amd_smi("metric", "--json") or _rocm_smi("--showproductname", "--csv"):
        vendor = "AMD"
    elif _xpu_smi("--list-gpus") or _xpu_smi(
        "--query-gpu=name", "--format=csv,noheader,nounits"
    ):
        vendor = "Intel"
    else:
        _name, _vram, vc_vendor = _win32_video_controller_info()
        if vc_vendor:
            vendor = vc_vendor
        else:
            _fields, lhm_vendor = _lhm_gpu_sensors()
            vendor = lhm_vendor
    _GPU_VENDOR_CACHE["done"] = True
    _GPU_VENDOR_CACHE["vendor"] = vendor
    return vendor


# --- AMD parsing helpers ----------------------------------------------------
# amd-smi's JSON/CSV shapes vary by version, so the parsers below look
# fields up by name instead of by position, and treat every value as
# optional. amd-smi reports VRAM in MiB in used_vram/total_vram.

def parse_amd_smi_metric_json(text: str) -> dict:
    """Parse ``amd-smi metric --json`` output into live GPU fields."""
    fields = _empty_gpu_live()
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return fields
    fields["temp_c"] = _to_float(_find_key(data, "edge", "gfx_temperature"))
    # Hotspot / junction temperature: amd-smi reports it as
    # "junction" alongside "edge". nvidia-smi has no equivalent
    # field, so NVIDIA stays None — see the README.
    fields["hotspot_c"] = _to_float(
        _find_key(data, "junction", "junction_temperature", "hotspot"))
    fields["util_percent"] = _to_float(
        _find_key(data, "gfx_activity", "gfx_utilization", "gpu_activity")
    )
    fields["mem_used_mb"] = _to_int(_find_key(data, "used_vram", "vram_used"))
    fields["mem_total_mb"] = _to_int(_find_key(data, "total_vram", "vram_total"))
    fields["clock_mhz"] = _to_int(_find_key(data, "gfx_clock", "sclk", "current_clock"))
    fields["power_w"] = _to_float(
        _find_key(data, "socket_power", "average_socket_power")
    )
    fields["fan_percent"] = _to_int(_find_key(data, "fan_speed"))
    return fields


def parse_amd_smi_metric_csv(text: str) -> dict:
    """Parse ``amd-smi metric --csv`` output into live GPU fields.

    Columns seen in the wild include gpu, edge, gfx_activity,
    umc_activity, used_vram, total_vram, socket_power, gfx_clock and
    fan_speed. Matched by header name, never by position.
    """
    fields = _empty_gpu_live()
    try:
        rows = list(csv.DictReader(io.StringIO(text.strip())))
    except Exception:
        return fields
    if not rows:
        return fields
    row = {
        _norm_key(k): v for k, v in rows[0].items() if k is not None
    }
    fields["temp_c"] = _to_float(row.get("edge"))
    fields["util_percent"] = _to_float(row.get("gfxactivity"))
    fields["mem_used_mb"] = _to_int(row.get("usedvram"))
    fields["mem_total_mb"] = _to_int(row.get("totalvram"))
    fields["clock_mhz"] = _to_int(row.get("gfxclock") or row.get("sclk"))
    fields["power_w"] = _to_float(row.get("socketpower") or row.get("averagesocketpower"))
    fields["fan_percent"] = _to_int(row.get("fanspeed"))
    return fields


def parse_rocm_smi_csv(text: str) -> dict:
    """Parse ``rocm-smi ... --csv`` output into live GPU fields.

    rocm-smi builds its header from the union of keys present, so
    columns are matched by name, never by position. VRAM is reported
    in bytes and converted to MiB. Example header:
    ``device,Temperature (Sensor edge) (C),GPU use (%),VRAM Total
    Memory (B),VRAM Total Used Memory (B),Average Graphics Package
    Power (W),Fan Speed (%)``.
    """
    fields = _empty_gpu_live()
    try:
        rows = list(csv.DictReader(io.StringIO(text.strip())))
    except Exception:
        return fields
    if not rows:
        return fields
    row = rows[0]

    def col(*needles: str) -> object:
        for header, value in row.items():
            if header is None:
                continue
            low = header.lower()
            if all(needle in low for needle in needles):
                return value
        return None

    fields["temp_c"] = _to_float(col("temp"))
    # Junction (hotspot) temperature: rocm-smi lists it as a
    # separate "Temperature (Sensor junction)" column. col("temp")
    # above matches the edge column first (it comes first in
    # rocm-smi output), so this is a different reading.
    fields["hotspot_c"] = _to_float(col("junction"))
    fields["util_percent"] = _to_float(col("gpu use"))
    total_b = _to_float(col("vram total memory"))
    used_b = _to_float(col("vram total used"))
    if total_b is not None:
        fields["mem_total_mb"] = int(total_b // (1024 * 1024))
    if used_b is not None:
        fields["mem_used_mb"] = int(used_b // (1024 * 1024))
    fields["power_w"] = _to_float(col("power"))
    fields["fan_percent"] = _to_int(col("fan"))
    fields["clock_mhz"] = _to_int(col("sclk"))
    return fields


def _amd_static_info() -> tuple[str | None, int | None]:
    """(name, total VRAM in MiB) for an AMD GPU, or (None, None)."""
    name: str | None = None
    vram: int | None = None
    out = _amd_smi("list", "--json")
    if out:
        try:
            data = json.loads(out)
        except (ValueError, TypeError):
            data = None
        if data is not None:
            found = _find_key(data, "market_name", "product_name", "card_model")
            if isinstance(found, str) and found.strip():
                name = found.strip()
    if not name:
        out = _amd_smi("list", "--csv")
        if out:
            try:
                rows = list(csv.DictReader(io.StringIO(out.strip())))
            except Exception:
                rows = []
            if rows:
                row = rows[0]
                for header, value in row.items():
                    if header and "market" in header.lower() and value:
                        name = str(value).strip()
                        break
    if vram is None:
        out = _amd_smi("metric", "--json")
        if out:
            try:
                data = json.loads(out)
            except (ValueError, TypeError):
                data = None
            if data is not None:
                vram = _to_int(_find_key(data, "total_vram", "vram_total"))
    if not name or vram is None:
        out = _rocm_smi("--showproductname", "--showmeminfo", "vram", "--csv")
        if out:
            try:
                rows = list(csv.DictReader(io.StringIO(out.strip())))
            except Exception:
                rows = []
            if rows:
                row = rows[0]
                for header, value in row.items():
                    if header is None:
                        continue
                    low = header.lower()
                    if not name and "card model" in low and value:
                        name = str(value).strip()
                    if vram is None and "vram total memory" in low:
                        total_b = _to_float(value)
                        if total_b is not None:
                            vram = int(total_b // (1024 * 1024))
    return name, vram


def _get_amd_live() -> dict:
    """Live AMD stats: amd-smi first, rocm-smi as the older fallback."""
    fields = _empty_gpu_live()
    out = _amd_smi("metric", "--json")
    if out:
        fields = parse_amd_smi_metric_json(out)
    if _all_none(fields):
        out = _amd_smi("metric", "--csv")
        if out:
            fields = parse_amd_smi_metric_csv(out)
    if _all_none(fields):
        out = _rocm_smi(
            "--showtemp", "--showuse", "--showmemuse",
            "--showmeminfo", "vram", "--showpower", "--showfan",
            "--showclkfrq", "--csv",
        )
        if out:
            fields = parse_rocm_smi_csv(out)
    return fields


# --- Intel parsing helpers --------------------------------------------------
# xpu-smi's --query-gpu fields mirror nvidia-smi's (name, memory.used,
# memory.total, temperature.gpu, utilization.gpu, power.draw). Clock
# and fan are not standard --query-gpu fields, so they come from
# `xpu-smi stats -d 0 -j` when the driver exposes them — on some
# consumer Arc drivers utilisation, clock and fan read N/A, which is
# a driver telemetry limit, not a bug.

def parse_xpu_smi_query_csv(text: str) -> dict:
    """Parse ``xpu-smi --query-gpu=... --format=csv,noheader,nounits``.

    Expected order: name, memory.used, memory.total, temperature.gpu,
    utilization.gpu, power.draw. A header row, if present, is skipped.
    Memory is MiB, temperature °C, utilisation %, power W.
    """
    fields = _empty_gpu_live()
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return fields
    cells = [c.strip() for c in lines[0].split(",")]
    if cells and cells[0].lower() in ("name", "device", "gpu"):
        lines = lines[1:]
        if not lines:
            return fields
        cells = [c.strip() for c in lines[0].split(",")]
    # First cell is the GPU name; the rest are the metrics, in order.
    values = cells[1:]
    if len(values) >= 1:
        fields["mem_used_mb"] = _to_int(values[0])
    if len(values) >= 2:
        fields["mem_total_mb"] = _to_int(values[1])
    if len(values) >= 3:
        fields["temp_c"] = _to_float(values[2])
    if len(values) >= 4:
        fields["util_percent"] = _to_float(values[3])
    if len(values) >= 5:
        fields["power_w"] = _to_float(values[4])
    return fields


def parse_xpu_smi_stats_json(text: str) -> dict:
    """Parse ``xpu-smi stats -d 0 -j`` output (best effort).

    The JSON shape varies by xpu-smi version; fields are found by
    key search. Mainly useful for clock and fan, which --query-gpu
    does not expose — anything unparseable stays None.
    """
    fields = _empty_gpu_live()
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return fields
    fields["clock_mhz"] = _to_int(
        _find_key(data, "frequency", "gpu_frequency", "core_frequency", "clock")
    )
    fields["fan_percent"] = _to_int(_find_key(data, "fan_speed", "fan"))
    fields["temp_c"] = _to_float(
        _find_key(data, "core_temperature", "temperature")
    )
    fields["util_percent"] = _to_float(
        _find_key(data, "gpu_utilization", "utilization")
    )
    fields["power_w"] = _to_float(_find_key(data, "power_draw", "power"))
    fields["mem_used_mb"] = _to_int(
        _find_key(data, "memory_used", "used_memory")
    )
    fields["mem_total_mb"] = _to_int(
        _find_key(data, "memory_total", "total_memory")
    )
    return fields


def _intel_static_info() -> tuple[str | None, int | None]:
    """(name, total VRAM in MiB) for an Intel GPU, or (None, None)."""
    out = _xpu_smi(
        "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"
    )
    if out:
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        if len(parts) >= 2:
            return parts[0] or None, _to_int(parts[1])
        if parts:
            return parts[0] or None, None
    out = _xpu_smi("--list-gpus")
    if out:
        for line in out.splitlines():
            match = re.search(r"(Intel\s.*)", line)
            if match:
                return match.group(1).strip().split("  ")[0], None
    return None, None


def _get_intel_live() -> dict:
    """Live Intel stats: --query-gpu first, stats JSON for clock/fan."""
    fields = _empty_gpu_live()
    out = _xpu_smi(
        "--query-gpu=name,memory.used,memory.total,temperature.gpu,"
        "utilization.gpu,power.draw",
        "--format=csv,noheader,nounits",
    )
    if out:
        fields = parse_xpu_smi_query_csv(out)
    out = _xpu_smi("stats", "-d", "0", "-j")
    if out:
        extra = parse_xpu_smi_stats_json(out)
        for key, value in extra.items():
            if fields.get(key) is None and value is not None:
                fields[key] = value
    return fields


# --- NVIDIA (unchanged behaviour) -------------------------------------------

def _nvidia_static_info() -> tuple[str | None, int | None]:
    """GPU name and total VRAM (MiB) from nvidia-smi, or (None, None)."""
    out = _nvidia_smi(
        "--query-gpu=name,memory.total",
        "--format=csv,noheader,nounits",
    )
    if not out:
        return None, None
    # First line only; this app monitors the primary GPU.
    first = out.splitlines()[0]
    parts = [p.strip() for p in first.split(",")]
    if len(parts) < 2:
        return None, None
    try:
        vram = int(float(parts[1]))
    except ValueError:
        vram = None
    return parts[0] or None, vram


def _get_nvidia_live() -> dict:
    """Live NVIDIA stats from nvidia-smi, or all-None values if no GPU."""
    fields = _empty_gpu_live()
    out = _nvidia_smi(
        "--query-gpu=temperature.gpu,utilization.gpu,memory.used,"
        "memory.total,clocks.sm,power.draw,fan.speed",
        "--format=csv,noheader,nounits",
    )
    if not out:
        return fields
    parts = [p.strip() for p in out.splitlines()[0].split(",")]
    if len(parts) < 7:
        return fields
    return {
        "temp_c": _parse_float(parts[0]),
        "util_percent": _parse_float(parts[1]),
        "mem_used_mb": _parse_int(parts[2]),
        "mem_total_mb": _parse_int(parts[3]),
        "clock_mhz": _parse_int(parts[4]),
        "power_w": _parse_float(parts[5]),
        "fan_percent": _parse_int(parts[6]),
        # nvidia-smi has no hotspot field (see the README): None,
        # filled in from LibreHardwareMonitor on Windows if it
        # reports one (see get_gpu_live below).
        "hotspot_c": None,
    }


def _gpu_static_info(vendor: str | None = None) -> tuple[str | None, str | None, int | None]:
    """(vendor, name, total VRAM in MiB) for the primary GPU.

    Tries the vendor tool for the detected vendor, then falls back
    to Win32_VideoController (Windows) for name/VRAM only.
    """
    if vendor is None:
        vendor = detect_gpu_vendor()
    name, vram = None, None
    if vendor == "NVIDIA":
        name, vram = _nvidia_static_info()
    elif vendor == "AMD":
        name, vram = _amd_static_info()
    elif vendor == "Intel":
        name, vram = _intel_static_info()
    if not name:
        wc_name, wc_vram, wc_vendor = _win32_video_controller_info()
        if wc_name:
            name = wc_name
            if vram is None:
                vram = wc_vram
            if vendor is None:
                vendor = wc_vendor
    return vendor, name, vram


def get_system_info() -> SystemInfo:
    """Collect the static overview shown at the top of the app."""
    cpu_model = ""
    if platform.system() == "Windows":
        cpu_model = _cpu_model_windows()
    elif platform.system() == "Linux":
        cpu_model = _cpu_model_linux()
    if not cpu_model:
        cpu_model = platform.processor() or platform.machine() or "Unknown"

    motherboard = None
    if platform.system() == "Windows":
        motherboard = _motherboard_windows()
    elif platform.system() == "Linux":
        motherboard = _motherboard_linux()

    gpu_vendor, gpu_name, gpu_vram = _gpu_static_info()
    ram_total_gb = psutil.virtual_memory().total / (1024 ** 3)

    disks: list[dict] = []
    seen_mounts: set[str] = set()
    for part in psutil.disk_partitions(all=False):
        if part.mountpoint in seen_mounts:
            continue
        seen_mounts.add(part.mountpoint)
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except (OSError, PermissionError):
            continue
        disks.append(
            {
                "device": part.device,
                "mountpoint": part.mountpoint,
                "total_gb": usage.total / (1024 ** 3),
                "used_gb": usage.used / (1024 ** 3),
                "percent": usage.percent,
            }
        )

    os_name = f"{platform.system()} {platform.release()} ({platform.version()})"
    return SystemInfo(
        os_name=os_name,
        cpu_model=cpu_model,
        cpu_cores=psutil.cpu_count(logical=False) or 0,
        cpu_threads=psutil.cpu_count(logical=True) or 0,
        ram_total_gb=ram_total_gb,
        gpu_vendor=gpu_vendor,
        gpu_name=gpu_name,
        gpu_vram_total_mb=gpu_vram,
        motherboard=motherboard,
        disks=disks,
    )


# ---------------------------------------------------------------------------
# Live sensors
# ---------------------------------------------------------------------------

def _cpu_temps_linux() -> tuple[float | None, tuple[float, ...]]:
    """(package temp, per-core temps) from psutil on Linux.

    Per-core temperatures only exist where the kernel exposes
    them — Intel "coretemp" reports "Core 0", "Core 1", …; AMD
    "k10temp" reports only a package (Tctl/Tdie) reading, so the
    per-core tuple is empty on AMD. Empty tuple means "no
    per-core sensor", never a guessed value. An entry whose
    current reading is missing (None) is skipped, never
    float(None)'d — a sensor that cannot be read must read as
    missing, not crash the tick.
    """
    try:
        temps = psutil.sensors_temperatures()
    except (AttributeError, NotImplementedError):
        return None, ()
    if not temps:
        return None, ()
    package: float | None = None
    # Preferred sensor families, in order.
    for family in ("k10temp", "coretemp", "cpu_thermal", "zenpower", "acpitz"):
        entries = temps.get(family)
        if entries:
            for entry in entries:
                if "package" in entry.label.lower() or "tctl" in entry.label.lower():
                    package = _safe_temp(entry.current)
                    if package is not None:
                        break
            if package is None:
                package = _safe_temp(entries[0].current)
            break
    if package is None:
        # Fall back to any sensor whose label mentions CPU / package / core.
        for entries in temps.values():
            for entry in entries:
                label = entry.label.lower()
                if "cpu" in label or "package" in label or "core" in label:
                    package = _safe_temp(entry.current)
                    if package is not None:
                        break
            if package is not None:
                break
    core_temps: dict[int, float] = {}
    for entry in temps.get("coretemp", []):
        match = re.match(r"Core (\d+)", entry.label)
        value = _safe_temp(entry.current)
        if match and value is not None:
            core_temps[int(match.group(1))] = value
    return package, tuple(core_temps[i] for i in sorted(core_temps))


def _safe_temp(value: object) -> float | None:
    """A sensor reading as a float, or None when it has none.

    psutil's temperature entries normally always carry a number,
    but a sensor that cannot be read reports None — float(None)
    would raise and take the whole tick down with it.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _cpu_temp_linux() -> float | None:
    """CPU temperature from psutil on Linux, if any sensor reports one."""
    return _cpu_temps_linux()[0]


def _cpu_temp_windows_wmi() -> float | None:
    """CPU temperature via LibreHardwareMonitor / OpenHardwareMonitor over WMI.

    LibreHardwareMonitor must be running. It exposes sensors under the
    ``root\\LibreHardwareMonitor`` WMI namespace (older OpenHardwareMonitor
    uses ``root\\OpenHardwareMonitor``). Returns None if it is not running
    or the ``wmi`` package is not installed — never a guessed value.
    """
    package_temp: float | None = None
    core_temp: float | None = None
    for row in _lhm_sensor_rows_cached():
        if row["sensor_type"] != "Temperature":
            continue
        name = row["name"]
        value = row["value"]
        if "CPU Package" in name:
            package_temp = value
        elif "CPU Core" in name and core_temp is None:
            core_temp = value
    return package_temp if package_temp is not None else core_temp


def get_cpu_temps() -> tuple[float | None, tuple[float, ...]]:
    """(package temp, per-core temps) from a single sensor pass.

    The tick used to call get_cpu_temp() and get_cpu_core_temps()
    separately, and on Linux each one re-ran psutil's temperature
    scan — two /sys walks per tick for the same numbers. One call
    here reads the sensors once and returns both.
    """
    if platform.system() == "Windows":
        temp = _cpu_temp_windows_wmi()
        if temp is None:
            # psutil rarely reports temperatures on Windows, but
            # try anyway.
            try:
                temps = psutil.sensors_temperatures()
                for entries in temps.values():
                    if entries:
                        value = _safe_temp(entries[0].current)
                        if value is not None:
                            temp = value
                            break
            except (AttributeError, NotImplementedError):
                pass
        return temp, _lhm_cpu_core_temps()
    return _cpu_temps_linux()


def get_cpu_core_temps() -> tuple[float, ...]:
    """Per-core CPU temperatures, or () when no sensor exposes them.

    Windows: LibreHardwareMonitor "CPU Core #N" sensors. Linux:
    Intel coretemp "Core N" entries. AMD on Linux has no per-core
    temperature sensor, so this is empty there — the package
    temperature (get_cpu_temp) is still reported.
    """
    return get_cpu_temps()[1]


def get_cpu_temp() -> float | None:
    """CPU temperature in °C, or None if no sensor is available."""
    return get_cpu_temps()[0]


def _parse_float(value: str) -> float | None:
    value = value.strip()
    if value in ("", "[N/A]", "N/A", "N/A "):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _parse_int(value: str) -> int | None:
    parsed = _parse_float(value)
    return int(parsed) if parsed is not None else None


def get_gpu_live(vendor: str | None = None) -> dict:
    """Live GPU stats for the detected vendor, or all-None if no GPU.

    Dispatches on vendor (NVIDIA -> nvidia-smi, AMD -> amd-smi /
    rocm-smi, Intel -> xpu-smi). On Windows, LibreHardwareMonitor
    fills in any fields the vendor tool could not provide. Any field
    that cannot be read reliably stays None.

    Keys: temp_c, util_percent, mem_used_mb, mem_total_mb,
    clock_mhz, power_w, fan_percent, hotspot_c.
    """
    if vendor is None:
        vendor = detect_gpu_vendor()
    if vendor == "NVIDIA":
        fields = _get_nvidia_live()
    elif vendor == "AMD":
        fields = _get_amd_live()
    elif vendor == "Intel":
        fields = _get_intel_live()
    else:
        fields = _empty_gpu_live()
    if platform.system() == "Windows":
        lhm_fields, _lhm_vendor = _lhm_gpu_sensors()
        for key, value in lhm_fields.items():
            if fields.get(key) is None and value is not None:
                fields[key] = value
    return fields


# ---------------------------------------------------------------------------
# Sensor min / max / average — tracked since the app started (or
# since "Clear history", which resets them). Shown in the Sensor
# details window. A sensor with no readings yet has no entry at
# all — missing data is never shown as zero.
# ---------------------------------------------------------------------------

SENSOR_STAT_KEYS = (
    "cpu_percent",
    "cpu_temp_c",
    "gpu_util_percent",
    "gpu_temp_c",
    "gpu_hotspot_c",
    "ram_percent",
    "fps_current",
)


class SensorStats:
    """Running minimum / average / maximum per sensor.

    Feed it one :class:`Sample` per tick with :meth:`update`;
    :meth:`snapshot` returns ``{key: (min, avg, max, count)}`` for
    keys that have at least one real reading, and None for keys
    with none. ``None`` readings (a missing sensor) are skipped,
    never counted as zero.
    """

    def __init__(self) -> None:
        # key -> [min, sum, count, max]
        self._data: dict[str, list] = {
            key: [None, 0.0, 0, None] for key in SENSOR_STAT_KEYS}

    def update(self, sample: Sample) -> None:
        """Fold one sample's readings into the running stats."""
        for key in SENSOR_STAT_KEYS:
            value = getattr(sample, key, None)
            if value is None:
                continue
            entry = self._data[key]
            entry[0] = value if entry[0] is None else min(entry[0], value)
            entry[1] += float(value)
            entry[2] += 1
            entry[3] = value if entry[3] is None else max(entry[3], value)

    def snapshot(self) -> dict[str, tuple[float, float, float, int] | None]:
        """Current stats: {key: (min, avg, max, count) or None}."""
        out: dict[str, tuple[float, float, float, int] | None] = {}
        for key, (low, total, count, high) in self._data.items():
            out[key] = ((low, total / count, high, count)
                        if count else None)
        return out

    def reset(self) -> None:
        """Forget everything (Clear history)."""
        for key in SENSOR_STAT_KEYS:
            self._data[key] = [None, 0.0, 0, None]


# ---------------------------------------------------------------------------
# Collector — keeps the previous disk / network counters so rates work
# ---------------------------------------------------------------------------

class Collector:
    """Samples live stats. Create one instance and call ``sample()``.

    Pass an ``FpsTracker`` (from ``fps.py``) to include FPS stats in
    each sample; without one, the FPS fields stay None.
    """

    def __init__(self, fps_tracker=None) -> None:
        self.info = get_system_info()
        self.fps_tracker = fps_tracker
        self._prev_disk = psutil.disk_io_counters()
        self._prev_net = psutil.net_io_counters()
        self._prev_time = time.monotonic()
        # Boot time never changes while the app runs: read it once
        # instead of asking psutil on every 1 s tick.
        self._boot_time = psutil.boot_time()
        # Min / max / average per sensor, since the app started
        # (reset by Clear history). Fed by sample(), read by the
        # Sensor details window.
        self.sensor_stats = SensorStats()
        # Prime psutil's CPU percentage (first call always returns 0.0).
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)

    def sample(self) -> Sample:
        now = time.monotonic()
        elapsed = max(now - self._prev_time, 0.001)

        disk = psutil.disk_io_counters()
        net = psutil.net_io_counters()
        disk_read_bps = (disk.read_bytes - self._prev_disk.read_bytes) / elapsed
        disk_write_bps = (disk.write_bytes - self._prev_disk.write_bytes) / elapsed
        net_down_bps = (net.bytes_recv - self._prev_net.bytes_recv) / elapsed
        net_up_bps = (net.bytes_sent - self._prev_net.bytes_sent) / elapsed
        self._prev_disk, self._prev_net, self._prev_time = disk, net, now

        freq = psutil.cpu_freq()
        mem = psutil.virtual_memory()
        gpu = get_gpu_live(self.info.gpu_vendor)
        # Per-core CPU usage (cheap — one /proc/stat read) and
        # the CPU temperatures in a single sensor pass (see
        # get_cpu_temps: package + per-core together, not two
        # scans). Empty per-core temps become None: no sensor,
        # no number.
        per_core = psutil.cpu_percent(interval=None, percpu=True)
        cpu_temp, core_temps = get_cpu_temps()
        # One wall-clock read per tick: the sample timestamp and
        # the uptime share it (they used to call time.time() twice).
        now_wall = time.time()

        # FPS stats come from the FpsTracker, if one was supplied and
        # is running; otherwise all FPS fields stay None (N/A).
        fps_current = fps_avg = fps_1pct_low = fps_01pct_low = None
        frame_time_ms = None
        if self.fps_tracker is not None:
            try:
                fps = self.fps_tracker.stats()
                fps_current = fps.current_fps
                fps_avg = fps.average_fps
                fps_1pct_low = fps.low_1pct_fps
                fps_01pct_low = fps.low_01pct_fps
                frame_time_ms = fps.frame_time_ms
            except Exception:
                pass

        sample = Sample(
            timestamp=now_wall,
            cpu_percent=psutil.cpu_percent(interval=None),
            cpu_temp_c=cpu_temp,
            cpu_freq_mhz=float(freq.current) if freq else None,
            ram_percent=float(mem.percent),
            ram_used_gb=mem.used / (1024 ** 3),
            ram_total_gb=mem.total / (1024 ** 3),
            gpu_temp_c=gpu["temp_c"],
            gpu_util_percent=gpu["util_percent"],
            gpu_mem_used_mb=gpu["mem_used_mb"],
            gpu_mem_total_mb=gpu["mem_total_mb"],
            gpu_clock_mhz=gpu["clock_mhz"],
            gpu_power_w=gpu["power_w"],
            gpu_fan_percent=gpu["fan_percent"],
            gpu_vendor=self.info.gpu_vendor,
            cpu_per_core=tuple(per_core) if per_core else None,
            cpu_core_temps=core_temps if core_temps else None,
            gpu_hotspot_c=gpu["hotspot_c"],
            fps_current=fps_current,
            fps_avg=fps_avg,
            fps_1pct_low=fps_1pct_low,
            fps_01pct_low=fps_01pct_low,
            frame_time_ms=frame_time_ms,
            disk_read_bps=max(disk_read_bps, 0.0),
            disk_write_bps=max(disk_write_bps, 0.0),
            net_down_bps=max(net_down_bps, 0.0),
            net_up_bps=max(net_up_bps, 0.0),
            uptime_seconds=now_wall - self._boot_time,
        )
        # Feed the running min / max / average tracker before the
        # sample leaves (Sensor details window reads it).
        self.sensor_stats.update(sample)
        return sample


# ---------------------------------------------------------------------------
# CSV logging
# ---------------------------------------------------------------------------

CSV_HEADER = [
    "timestamp",
    "cpu_percent",
    "cpu_temp_c",
    "cpu_freq_mhz",
    "ram_percent",
    "ram_used_gb",
    "gpu_temp_c",
    "gpu_util_percent",
    "gpu_mem_used_mb",
    "gpu_mem_total_mb",
    "gpu_clock_mhz",
    "gpu_power_w",
    "gpu_fan_percent",
    "fps_current",
    "fps_avg",
    "fps_1pct_low",
    "frame_time_ms",
    "disk_read_bps",
    "disk_write_bps",
    "net_down_bps",
    "net_up_bps",
]

# FPS columns are PresentMon-dependent, so the Linux build — which
# has no FPS tracking at all — omits them from its CSV logs rather
# than writing a column of empty values. Windows logs are unchanged.
FPS_CSV_COLUMNS = ("fps_current", "fps_avg", "fps_1pct_low", "frame_time_ms")


def csv_header() -> list[str]:
    """CSV header for this platform: no FPS columns on Linux."""
    if platform.system() == "Windows":
        return list(CSV_HEADER)
    return [column for column in CSV_HEADER if column not in FPS_CSV_COLUMNS]


def open_log_file(logs_dir: str) -> tuple[object, str]:
    """Create a timestamped CSV log file and return (file, path)."""
    os.makedirs(logs_dir, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(logs_dir, f"raven_monitor_{stamp}.csv")
    fh = open(path, "w", newline="", encoding="utf-8")
    writer = csv.writer(fh)
    writer.writerow(csv_header())
    fh.flush()
    return fh, path


def write_log_row(fh, sample: Sample) -> None:
    """Append one sample to an open CSV log file.

    Values are written in csv_header() order, so on Linux the row
    simply has no FPS columns — the header and rows always agree.
    """
    values = {
        "timestamp": datetime.fromtimestamp(sample.timestamp).isoformat(timespec="seconds"),
        "cpu_percent": sample.cpu_percent,
        "cpu_temp_c": sample.cpu_temp_c,
        "cpu_freq_mhz": sample.cpu_freq_mhz,
        "ram_percent": sample.ram_percent,
        "ram_used_gb": round(sample.ram_used_gb, 2) if sample.ram_used_gb is not None else None,
        "gpu_temp_c": sample.gpu_temp_c,
        "gpu_util_percent": sample.gpu_util_percent,
        "gpu_mem_used_mb": sample.gpu_mem_used_mb,
        "gpu_mem_total_mb": sample.gpu_mem_total_mb,
        "gpu_clock_mhz": sample.gpu_clock_mhz,
        "gpu_power_w": sample.gpu_power_w,
        "gpu_fan_percent": sample.gpu_fan_percent,
        "fps_current": sample.fps_current,
        "fps_avg": sample.fps_avg,
        "fps_1pct_low": sample.fps_1pct_low,
        "frame_time_ms": sample.frame_time_ms,
        "disk_read_bps": round(sample.disk_read_bps, 1),
        "disk_write_bps": round(sample.disk_write_bps, 1),
        "net_down_bps": round(sample.net_down_bps, 1),
        "net_up_bps": round(sample.net_up_bps, 1),
    }
    writer = csv.writer(fh)
    writer.writerow([values[column] for column in csv_header()])
    fh.flush()
