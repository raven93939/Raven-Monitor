"""Headless tests for the deeper sensors (collector.py).

Covers per-sensor min / max / average maths and the N/A
discipline (a missing sensor is never shown as zero), GPU
hotspot parsing from the AMD backends, LibreHardwareMonitor
hotspot / per-core temperature extraction, per-core CPU
temperatures on Linux, and per-core usage in a real sample.
Run with:

    python3 tests/test_sensors.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import json
import os
import sys
from collections import namedtuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psutil

import raven_monitor.collector as collector
from raven_monitor.collector import (
    SENSOR_STAT_KEYS,
    Collector,
    Sample,
    SensorStats,
    _lhm_cpu_core_temps,
    _lhm_gpu_sensors,
    parse_amd_smi_metric_json,
    parse_rocm_smi_csv,
    reset_lhm_rows_cache,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def main():
    # -- SensorStats maths ------------------------------------------------
    stats = SensorStats()
    check("a fresh tracker has no stats for any key",
          all(stats.snapshot()[key] is None
              for key in SENSOR_STAT_KEYS))
    stats.update(Sample(cpu_percent=10.0, cpu_temp_c=50.0))
    stats.update(Sample(cpu_percent=30.0, cpu_temp_c=60.0))
    stats.update(Sample(cpu_percent=20.0, cpu_temp_c=None))
    snap = stats.snapshot()
    check("min is the smallest reading",
          snap["cpu_percent"][0] == 10.0)
    check("average is the mean of the readings",
          snap["cpu_percent"][1] == 20.0)
    check("max is the largest reading",
          snap["cpu_percent"][2] == 30.0)
    check("count counts only real readings",
          snap["cpu_percent"][3] == 3)
    check("a None reading is skipped, not counted as zero",
          snap["cpu_temp_c"] == (50.0, 55.0, 60.0, 2))
    check("a sensor with no readings at all stays None",
          snap["gpu_hotspot_c"] is None)
    stats.reset()
    check("reset forgets everything",
          all(stats.snapshot()[key] is None
              for key in SENSOR_STAT_KEYS))

    # -- AMD hotspot: amd-smi JSON -----------------------------------------
    amd = json.dumps({"metric": {
        "edge": 65.0, "junction": 78.0, "gfx_activity": 42.0,
        "used_vram": 1024, "total_vram": 8192,
        "gfx_clock": 1800, "socket_power": 120.0, "fan_speed": 30}})
    fields = parse_amd_smi_metric_json(amd)
    check("amd-smi junction becomes the hotspot",
          fields["hotspot_c"] == 78.0)
    check("amd-smi edge stays the GPU temp",
          fields["temp_c"] == 65.0)
    amd_no_junction = json.dumps({"metric": {"edge": 65.0}})
    check("amd-smi without a junction field has no hotspot",
          parse_amd_smi_metric_json(amd_no_junction)["hotspot_c"] is None)

    # -- AMD hotspot: rocm-smi CSV ------------------------------------------
    rocm = ("device,Temperature (Sensor edge) (C),"
            "Temperature (Sensor junction) (C),GPU use (%),"
            "VRAM Total Memory (B),VRAM Total Used Memory (B),"
            "Average Graphics Package Power (W),Fan Speed (%)\n"
            "0,60.0,75.0,50.0,8589934592,1073741824,100.0,25")
    fields = parse_rocm_smi_csv(rocm)
    check("rocm-smi junction column becomes the hotspot",
          fields["hotspot_c"] == 75.0)
    check("rocm-smi edge column stays the GPU temp",
          fields["temp_c"] == 60.0)

    # -- LibreHardwareMonitor: hotspot + per-core temps ----------------------
    fake_rows = [
        {"identifier": "/amdgpu/0/temperature/0", "sensor_type": "Temperature",
         "name": "GPU", "value": 65.0},
        {"identifier": "/amdgpu/0/temperature/1", "sensor_type": "Temperature",
         "name": "GPU Hot Spot", "value": 79.0},
        {"identifier": "/amdgpu/0/load/0", "sensor_type": "Load",
         "name": "GPU Core", "value": 42.0},
        {"identifier": "/intelcpu/0/temperature/0",
         "sensor_type": "Temperature", "name": "CPU Package", "value": 58.0},
        {"identifier": "/intelcpu/0/temperature/1",
         "sensor_type": "Temperature", "name": "CPU Core #1", "value": 55.0},
        {"identifier": "/intelcpu/0/temperature/2",
         "sensor_type": "Temperature", "name": "CPU Core #2", "value": 57.0},
        {"identifier": "/intelcpu/0/temperature/3",
         "sensor_type": "Temperature", "name": "CPU Core #3", "value": 54.0},
    ]
    original_rows = collector._lhm_sensor_rows
    collector._lhm_sensor_rows = lambda: list(fake_rows)
    reset_lhm_rows_cache()
    try:
        gpu, _vendor = _lhm_gpu_sensors()
        check("LHM hot spot is not swallowed as the GPU temp",
              gpu["hotspot_c"] == 79.0)
        check("LHM GPU edge temp still reads correctly",
              gpu["temp_c"] == 65.0)
        check("LHM GPU load still reads correctly",
              gpu["util_percent"] == 42.0)
        cores = _lhm_cpu_core_temps()
        check("LHM per-core temps come back in core order",
              cores == (55.0, 57.0, 54.0))
        # Without a hot spot sensor, the field stays None.
        collector._lhm_sensor_rows = lambda: [
            r for r in fake_rows if r["name"] != "GPU Hot Spot"]
        reset_lhm_rows_cache()
        check("no hot spot sensor means no hotspot, not zero",
              _lhm_gpu_sensors()[0]["hotspot_c"] is None)
    finally:
        collector._lhm_sensor_rows = original_rows
        reset_lhm_rows_cache()

    # -- Linux per-core temperatures (fake coretemp) -------------------------
    Temp = namedtuple("Temp", ["label", "current"])
    # A PC has one CPU sensor family or the other, never both:
    # coretemp on Intel, k10temp on AMD. Test each on its own.
    fake_temps = {
        "coretemp": [Temp("Package id 0", 60.0),
                     Temp("Core 0", 55.0),
                     Temp("Core 1", 57.0)],
    }
    original_temps = psutil.sensors_temperatures
    psutil.sensors_temperatures = lambda: fake_temps
    try:
        check("coretemp per-core temps come back in core order",
              collector._cpu_temps_linux()[1] == (55.0, 57.0))
        check("package temp still reads from coretemp",
              collector._cpu_temps_linux()[0] == 60.0)
        # AMD k10temp has no per-core sensor: empty, not zeroes.
        psutil.sensors_temperatures = lambda: {
            "k10temp": [Temp("Tctl", 62.0)]}
        check("AMD k10temp has no per-core temps",
              collector._cpu_temps_linux()[1] == ())
        check("AMD package temp still reads",
              collector._cpu_temps_linux()[0] == 62.0)
        psutil.sensors_temperatures = lambda: {}
        check("no sensors at all means no per-core temps",
              collector._cpu_temps_linux() == (None, ()))
        # A sensor entry whose reading is missing (current None)
        # used to crash float(None) — taking the whole tick down
        # with it, so the app showed "Sensor error" forever and
        # never updated. Missing readings are skipped instead.
        psutil.sensors_temperatures = lambda: {
            "coretemp": [Temp("Core 0", None),
                         Temp("Package id 0", None)]}
        check("a None sensor reading reads as missing, not a crash",
              collector._cpu_temps_linux() == (None, ()))
        check("a None sensor reading never crashes get_cpu_temp",
              collector.get_cpu_temp() is None)
        psutil.sensors_temperatures = lambda: {
            "coretemp": [Temp("Core 0", None),
                         Temp("Core 1", 57.0),
                         Temp("Package id 0", 60.0)]}
        check("a readable core still reads when its neighbour is None",
              collector._cpu_temps_linux() == (60.0, (57.0,)))
    finally:
        psutil.sensors_temperatures = original_temps

    # -- a real sample carries the new fields --------------------------------
    live = Collector()
    sample = live.sample()
    check("sample carries per-core CPU usage",
          sample.cpu_per_core is not None
          and len(sample.cpu_per_core) == psutil.cpu_count())
    check("per-core usage values are percentages",
          all(0.0 <= value <= 100.0 for value in sample.cpu_per_core))
    check("this VM has no per-core temp sensor, so it is None",
          sample.cpu_core_temps is None)
    check("this VM has no GPU, so the hotspot is None",
          sample.gpu_hotspot_c is None)
    check("the collector feeds its own sensor stats",
          live.sensor_stats.snapshot()["cpu_percent"] is not None)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
