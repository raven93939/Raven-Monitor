"""Regression tests for LibreHardwareMonitor failure-stage reporting
(collector.py).

Bug B (Reddit user JustForkIt1111one, Windows 11, public v1.4.0):
the app said it needs LibreHardwareMonitor running, but LHM WAS
running (and the user had pip-installed wmi). _lhm_sensor_rows
returned [] for EVERY failure mode — no logging, no diagnostic —
so the UI blamed the monitor for all of them. The most likely real
cause is LHM running without elevation, so its WMI provider
publishes no sensors.

Covers, with a fake ``wmi`` module injected into sys.modules (no
Windows, no LHM, no wmi package needed):
- each failure stage is reported distinctly: wmi_missing,
  namespace_missing, no_sensors, no_cpu_temp, ok;
- a namespace that answers but publishes nothing is "no_sensors",
  not "namespace_missing";
- the second namespace (OpenHardwareMonitor) is tried when the
  first fails;
- rows with an unreadable value are skipped, not fatal;
- lhm_diagnosis() returns a copy;
- app._lhm_na_reason() turns each stage into the short one-line
  reason the CPU-temperature card shows (including the
  "running but not elevated" wording when the process is seen).

Run with:

    python3 tests/test_lhm_diagnostics.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
"""

from __future__ import annotations

import os
import sys
import types
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import raven_monitor.app as app_mod
import raven_monitor.collector as collector_mod
from raven_monitor.collector import (
    _lhm_sensor_rows,
    _lhm_sensor_rows_cached,
    lhm_diagnosis,
    reset_lhm_rows_cache,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def _sensor(identifier, sensor_type, name, value):
    return SimpleNamespace(
        Identifier=identifier, SensorType=sensor_type,
        Name=name, Value=value)


def _install_fake_wmi(behaviour):
    """Install a fake ``wmi`` module.

    behaviour: dict namespace -> list of sensors, or an exception
    to raise for that namespace.
    """
    module = types.ModuleType("wmi")

    class _FakeConn:
        def __init__(self, namespace):
            self._namespace = namespace

        def Sensor(self):
            outcome = behaviour[self._namespace]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    class _FakeWMI:
        def __init__(self, namespace):
            if namespace not in behaviour:
                raise Exception(f"namespace {namespace} not found")
            self._conn = _FakeConn(namespace)

        def Sensor(self):
            return self._conn.Sensor()

    module.WMI = _FakeWMI
    sys.modules["wmi"] = module
    return module


def main():
    real_wmi = sys.modules.pop("wmi", None)
    real_running = collector_mod._lhm_process_running
    try:
        # -- no wmi package at all ----------------------------------
        reset_lhm_rows_cache()
        check("no wmi module: no rows", _lhm_sensor_rows() == [])
        check("no wmi module: stage is wmi_missing",
              lhm_diagnosis()["stage"] == "wmi_missing")
        check("no wmi module: card reason names the bridge",
              app_mod._lhm_na_reason() == "WMI bridge unavailable")

        # -- neither namespace exists -------------------------------
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": Exception("Invalid namespace"),
            r"root\OpenHardwareMonitor": Exception("Invalid namespace"),
        })
        collector_mod._lhm_process_running = lambda: False
        reset_lhm_rows_cache()
        check("no namespace: no rows", _lhm_sensor_rows() == [])
        check("no namespace: stage is namespace_missing",
              lhm_diagnosis()["stage"] == "namespace_missing")
        check("no namespace, not running: card says not running",
              app_mod._lhm_na_reason()
              == "LibreHardwareMonitor not running")
        check("no namespace: diagnostics mention administrator",
              "administrator" in
              app_mod._lhm_diagnostics_text().lower())

        # -- namespace exists but publishes nothing, monitor running
        #    (the Reddit bug: LHM open, unelevated, zero sensors) --
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": [],
            r"root\OpenHardwareMonitor": Exception("Invalid namespace"),
        })
        collector_mod._lhm_process_running = lambda: True
        reset_lhm_rows_cache()
        check("empty namespace: no rows", _lhm_sensor_rows() == [])
        check("empty namespace: stage is no_sensors, not missing",
              lhm_diagnosis()["stage"] == "no_sensors")
        check("empty namespace: the process is seen running",
              lhm_diagnosis()["lhm_running"] is True)
        check("empty namespace, running: card names the admin fix",
              app_mod._lhm_na_reason()
              == "No sensors from LibreHardwareMonitor — "
                 "run it as administrator")
        check("empty namespace: diagnostics name the admin fix",
              "as administrator" in
              app_mod._lhm_diagnostics_text())

        # -- sensors exist, but no CPU temperature ------------------
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": [
                _sensor("/nvidiagpu/0/temperature/0", "Temperature",
                        "GPU Core", 65.0),
                _sensor("/nvidiagpu/0/load/0", "Load",
                        "GPU Core", 42.0),
            ],
            r"root\OpenHardwareMonitor": Exception("Invalid namespace"),
        })
        reset_lhm_rows_cache()
        rows = _lhm_sensor_rows()
        check("GPU-only sensors: rows are returned", len(rows) == 2)
        check("GPU-only sensors: stage is no_cpu_temp",
              lhm_diagnosis()["stage"] == "no_cpu_temp")
        check("GPU-only sensors: card says no CPU sensor",
              app_mod._lhm_na_reason()
              == "No CPU temperature sensor reported")

        # -- CPU temperature present: ok ----------------------------
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": [
                _sensor("/intelcpu/0/temperature/0", "Temperature",
                        "CPU Package", 55.0),
                _sensor("/intelcpu/0/temperature/1", "Temperature",
                        "CPU Core #1", 52.0),
            ],
            r"root\OpenHardwareMonitor": Exception("Invalid namespace"),
        })
        reset_lhm_rows_cache()
        rows = _lhm_sensor_rows()
        check("CPU sensors: rows are returned", len(rows) == 2)
        check("CPU sensors: stage is ok",
              lhm_diagnosis()["stage"] == "ok")
        check("CPU sensors: cached read keeps the ok stage",
              _lhm_sensor_rows_cached() == rows
              and lhm_diagnosis()["stage"] == "ok")

        # -- first namespace fails, second answers ------------------
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": Exception("Invalid namespace"),
            r"root\OpenHardwareMonitor": [
                _sensor("/intelcpu/0/temperature/0", "Temperature",
                        "CPU Package", 55.0),
            ],
        })
        reset_lhm_rows_cache()
        rows = _lhm_sensor_rows()
        check("OHM fallback: rows come from the second namespace",
              len(rows) == 1
              and rows[0]["name"] == "CPU Package")
        check("OHM fallback: stage is ok",
              lhm_diagnosis()["stage"] == "ok")

        # -- unreadable sensor values are skipped, not fatal -------
        _install_fake_wmi({
            r"root\LibreHardwareMonitor": [
                _sensor("/intelcpu/0/temperature/0", "Temperature",
                        "CPU Package", None),
                _sensor("/intelcpu/0/temperature/1", "Temperature",
                        "CPU Core #1", 52.0),
            ],
            r"root\OpenHardwareMonitor": [],
        })
        reset_lhm_rows_cache()
        rows = _lhm_sensor_rows()
        check("bad value: the unreadable row is skipped",
              len(rows) == 1 and rows[0]["name"] == "CPU Core #1")
        check("bad value: stage is still ok",
              lhm_diagnosis()["stage"] == "ok")

        # -- diagnosis returns a copy -------------------------------
        diag = lhm_diagnosis()
        diag["stage"] = "tampered"
        check("diagnosis returns a copy, not the live dict",
              lhm_diagnosis()["stage"] == "ok")

        # -- diagnostics text covers the stages ---------------------
        reset_lhm_rows_cache()
        sys.modules.pop("wmi", None)
        _lhm_sensor_rows()
        check("diagnostics text: wmi_missing mentions pip install",
              "pip install wmi" in app_mod._lhm_diagnostics_text())
    finally:
        if real_wmi is not None:
            sys.modules["wmi"] = real_wmi
        else:
            sys.modules.pop("wmi", None)
        collector_mod._lhm_process_running = real_running
        reset_lhm_rows_cache()

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
