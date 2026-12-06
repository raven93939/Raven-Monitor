"""Headless tests for Raven Monitor temperature alerts (alerts.py).

No tkinter, no sensors — run with:

    python3 tests/test_alerts.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
Timestamps here are plain seconds; the alert logic only cares
about differences between them.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.alerts import (
    SUSTAIN_SECONDS,
    TemperatureAlerts,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def main():
    # -- one-second spike: never fires -------------------------------
    alerts = TemperatureAlerts()
    check("spike does not fire",
          alerts.update(99.0, None, 1000.0) == [])
    check("spike is forgotten once temp drops",
          alerts.update(50.0, None, 1001.0) == [])

    # -- sustained heat: fires once, at the sustain line ------------
    alerts = TemperatureAlerts()
    check("first hot tick does not fire yet",
          alerts.update(87.0, None, 1000.0) == [])
    check("9s of heat does not fire yet",
          alerts.update(87.0, None, 1009.0) == [])
    fired = alerts.update(87.0, None, 1010.0)
    check("10s of heat fires exactly once", len(fired) == 1)
    check("fired event names the sensor", fired[0].sensor == "gpu")
    check("fired event carries the temperature",
          fired[0].temp_c == 87.0)
    check("fired event carries the threshold",
          fired[0].threshold_c == 85.0)
    check("fired event title reads plainly",
          fired[0].title == "GPU too hot")
    check("fired event message has the numbers",
          "87" in fired[0].message and "85" in fired[0].message)
    check("fired event says why, in plain English",
          "GPU temp is above 85" in fired[0].detail)

    # -- no spam while it stays hot ----------------------------------
    check("staying hot does not fire again",
          alerts.update(88.0, None, 1020.0) == [])
    check("still hot a minute later: still silent",
          alerts.update(90.0, None, 1080.0) == [])

    # -- latching: dropping below does NOT re-arm --------------------
    # The built-in rules latch (see alerts.py): once a rule fires
    # it stays active until the user presses "Resume normal", so
    # a dip below the line never silently re-arms it.
    check("dropping below does not re-arm a latched rule",
          alerts.update(60.0, None, 1081.0) == [])
    check("rule is still latched after the drop",
          alerts.is_alerting is True)
    check("heating again while latched: silent",
          alerts.update(87.0, None, 1100.0) == [])
    check("still silent after another 10s hot",
          alerts.update(87.0, None, 1110.0) == [])
    alerts.resume_all()
    check("resume clears the latch",
          alerts.is_alerting is False)
    check("first hot tick after resume does not fire",
          alerts.update(87.0, None, 1120.0) == [])
    check("second sustained crossing fires again",
          len(alerts.update(87.0, None, 1130.0)) == 1)

    # -- exactly at the threshold counts as hot ----------------------
    alerts = TemperatureAlerts()
    alerts.update(85.0, None, 2000.0)
    check("at-threshold counts as above the line",
          len(alerts.update(85.0, None, 2010.0)) == 1)
    check("just below the threshold never fires",
          TemperatureAlerts().update(84.9, None, 3000.0) == [])

    # -- CPU sensor is independent ------------------------------------
    alerts = TemperatureAlerts()
    fired = alerts.update(None, 95.0, 4000.0)
    check("CPU heat alone does not fire yet", fired == [])
    fired = alerts.update(None, 95.0, 4010.0)
    check("CPU sustained heat fires", len(fired) == 1)
    check("CPU event is labelled CPU", fired[0].sensor == "cpu")
    check("GPU stayed quiet", alerts.update(50.0, 95.0, 4020.0) == [])

    # -- both sensors at once -----------------------------------------
    alerts = TemperatureAlerts()
    alerts.update(90.0, 95.0, 5000.0)
    fired = alerts.update(90.0, 95.0, 5010.0)
    check("both sensors fire together", len(fired) == 2)
    check("both sensors named",
          {e.sensor for e in fired} == {"gpu", "cpu"})

    # -- missing sensor (N/A) never alerts ---------------------------
    alerts = TemperatureAlerts()
    check("no readings at all: silent",
          alerts.update(None, None, 6000.0) == [])
    check("sensor disappearing resets its timer",
          alerts.update(None, None, 6010.0) == [])
    alerts.update(90.0, None, 6020.0)
    check("sensor vanishing mid-heat: no fire",
          alerts.update(None, None, 6035.0) == [])
    check("sensor returning starts a fresh 10s",
          alerts.update(90.0, None, 6040.0) == [])
    check("fresh 10s after return fires",
          len(alerts.update(90.0, None, 6050.0)) == 1)

    # -- custom thresholds --------------------------------------------
    alerts = TemperatureAlerts()
    alerts.set_thresholds(70.0, 75.0)
    alerts.update(72.0, None, 7000.0)
    fired = alerts.update(72.0, None, 7010.0)
    check("lowered GPU threshold fires at 72C",
          len(fired) == 1 and fired[0].threshold_c == 70.0)
    check("sustain constant is 10s", SUSTAIN_SECONDS == 10.0)

    # -- is_hot reflects current state --------------------------------
    alerts = TemperatureAlerts()
    check("not hot at rest", alerts.is_hot is False)
    alerts.update(90.0, None, 8000.0)
    check("hot while above the line", alerts.is_hot is True)
    alerts.update(50.0, None, 8001.0)
    check("not hot once below again", alerts.is_hot is False)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
