"""Headless tests for Raven Monitor multi-condition alert rules
(alerts.py: AlertEngine, AlertRule, Condition).

Covers multi-condition evaluation (AND/OR, Above/Below, mixed),
latching (fires once, stays active until resumed, re-arms after
a full sustain), the non-latching option (the old re-arm
behaviour), the built-in single-threshold rules, and rule
serialisation. No tkinter, no sensors — readings are plain
dicts. Run with:

    python3 tests/test_alert_rules.py

from the project root. Every check is a plain assert; the runner
prints a pass count and exits non-zero on the first failure.
Timestamps here are plain seconds; the engine only cares about
differences between them.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from raven_monitor.alerts import (
    AlertEngine,
    AlertRule,
    Condition,
    default_alert_rules,
    rules_from_dicts,
    rules_to_dicts,
)

PASSED = 0


def check(name, condition):
    global PASSED
    assert condition, f"FAILED: {name}"
    PASSED += 1
    print(f"  ok — {name}")


def hot_and_busy(latching=True):
    """GPU temp above 80 AND GPU usage above 90."""
    return AlertRule(
        id="hot-busy", name="Hot and busy", combine="all",
        conditions=[Condition("gpu_temp", "above", 80.0),
                    Condition("gpu_util", "above", 90.0)],
        latching=latching)


def main():
    # -- conditions -----------------------------------------------------
    check("above: at the threshold counts",
          Condition("gpu_temp", "above", 80.0).evaluate(
              {"gpu_temp": 80.0}))
    check("above: below the threshold does not",
          not Condition("gpu_temp", "above", 80.0).evaluate(
              {"gpu_temp": 79.9}))
    check("below: under the threshold counts",
          Condition("fps", "below", 30.0).evaluate({"fps": 29.0}))
    check("below: at the threshold does not",
          not Condition("fps", "below", 30.0).evaluate({"fps": 30.0}))
    check("missing sensor (None) never satisfies a condition",
          not Condition("gpu_temp", "above", 80.0).evaluate(
              {"gpu_temp": None}))
    check("absent sensor never satisfies a condition",
          not Condition("gpu_temp", "above", 80.0).evaluate({}))
    check("a condition describes itself plainly",
          Condition("gpu_temp", "above", 80.0).describe()
          == "GPU temp is above 80 °C")
    check("a below condition describes itself plainly",
          Condition("fps", "below", 30.0).describe()
          == "FPS is below 30 FPS")

    # -- rule sentences ---------------------------------------------------
    rule = hot_and_busy()
    check("AND rule reads as one sentence",
          rule.describe() == "Alert when GPU temp is above 80 °C "
                             "and GPU usage is above 90 %")
    or_rule = AlertRule(
        id="or", name="Either", combine="any",
        conditions=[Condition("cpu_temp", "above", 90.0),
                    Condition("ram", "above", 90.0)])
    check("OR rule reads as one sentence",
          or_rule.describe() == "Alert when CPU temp is above 90 °C "
                                "or RAM usage is above 90 %")

    # -- AND: both conditions must hold ----------------------------------
    engine = AlertEngine([hot_and_busy()])
    check("AND: one condition true is not enough",
          engine.update({"gpu_temp": 85.0, "gpu_util": 50.0},
                        1000.0) == [])
    check("AND: the other alone is not enough either",
          engine.update({"gpu_temp": 50.0, "gpu_util": 95.0},
                        1001.0) == [])
    check("AND: both true starts the timer, no fire yet",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        1002.0) == [])
    check("AND: dropping one condition restarts the timer",
          engine.update({"gpu_temp": 85.0, "gpu_util": 50.0},
                        1005.0) == [])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 1006.0)
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          1016.0)
    check("AND: both held for 10s fires once", len(fired) == 1)
    check("fired event names the rule",
          fired[0].rule_name == "Hot and busy")
    check("fired event says why, with the numbers",
          "85" in fired[0].message and "95" in fired[0].message
          and "80" in fired[0].message and "90" in fired[0].message)
    check("fired event carries the plain-English rule",
          fired[0].detail == "Alert when GPU temp is above 80 °C "
                             "and GPU usage is above 90 %")
    check("fired event is latched", fired[0].latched is True)

    # -- OR: any one condition is enough ----------------------------------
    engine = AlertEngine([or_rule])
    engine.update({"cpu_temp": 50.0, "ram": 95.0}, 2000.0)
    fired = engine.update({"cpu_temp": 50.0, "ram": 95.0}, 2010.0)
    check("OR: one condition held for 10s fires", len(fired) == 1)
    check("OR: the fired event names the RAM rule",
          fired[0].rule_name == "Either")
    engine = AlertEngine([or_rule])
    check("OR: neither condition is silent",
          engine.update({"cpu_temp": 50.0, "ram": 50.0},
                        3000.0) == [])

    # -- mixed above/below in one rule -------------------------------------
    mixed = AlertRule(
        id="mixed", name="Slow and hot", combine="all",
        conditions=[Condition("fps", "below", 30.0),
                    Condition("gpu_temp", "above", 80.0)])
    engine = AlertEngine([mixed])
    engine.update({"fps": 25.0, "gpu_temp": 85.0}, 4000.0)
    fired = engine.update({"fps": 25.0, "gpu_temp": 85.0}, 4010.0)
    check("mixed above/below fires", len(fired) == 1)
    check("mixed rule reads plainly",
          fired[0].detail == "Alert when FPS is below 30 FPS "
                             "and GPU temp is above 80 °C")

    # -- latching: fires once, waits for the user ---------------------------
    engine = AlertEngine([hot_and_busy()])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 5000.0)
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 5010.0)
    check("latched rule reports as alerting",
          engine.is_alerting is True)
    check("latched rule is listed as waiting",
          [r.id for r in engine.latched_rules()] == ["hot-busy"])
    check("banner stays up while latched",
          engine.banner_active() is True)
    check("staying hot does not fire again",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        5020.0) == [])
    check("dropping below does not clear the latch",
          engine.update({"gpu_temp": 50.0, "gpu_util": 50.0},
                        5030.0) == []
          and engine.is_alerting is True
          and engine.banner_active() is True)
    check("dismiss does not clear a latched rule",
          (engine.dismiss() is None and engine.is_alerting is True))
    check("heating again while latched is silent",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        5040.0) == [])
    engine.resume_all()
    check("resume clears the latch and the banner",
          engine.is_alerting is False
          and engine.banner_active() is False)
    check("first hot tick after resume does not fire",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        5050.0) == [])
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          5060.0)
    check("a fresh 10s after resume fires again",
          len(fired) == 1)

    # -- non-latching: the old re-arm behaviour ------------------------------
    engine = AlertEngine([hot_and_busy(latching=False)])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 6000.0)
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          6010.0)
    check("non-latching rule fires", len(fired) == 1)
    check("non-latching event is not latched",
          fired[0].latched is False)
    check("non-latching rule is not waiting",
          engine.is_alerting is False)
    check("non-latching banner is up after firing",
          engine.banner_active() is True)
    check("dropping below hides a non-latched banner",
          engine.update({"gpu_temp": 50.0, "gpu_util": 50.0},
                        6011.0) == []
          and engine.banner_active() is False)
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 6020.0)
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          6030.0)
    check("non-latching rule re-arms on the drop and fires again",
          len(fired) == 1)

    # -- disabled rules never fire -------------------------------------------
    rule = hot_and_busy()
    rule.enabled = False
    engine = AlertEngine([rule])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 7000.0)
    check("a disabled rule never fires",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        7010.0) == [])

    # -- a missing sensor mid-heat restarts the timer -------------------------
    engine = AlertEngine([hot_and_busy()])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 8000.0)
    check("sensor vanishing mid-heat: no fire",
          engine.update({"gpu_temp": None, "gpu_util": 95.0},
                        8005.0) == [])
    check("sensor returning starts a fresh 10s",
          engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                        8010.0) == [])
    check("fresh 10s after return fires",
          len(engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                            8020.0)) == 1)

    # -- custom sustain ---------------------------------------------------------
    quick = AlertRule(
        id="quick", name="Quick", combine="all",
        conditions=[Condition("gpu_temp", "above", 80.0)],
        sustain_seconds=5.0)
    engine = AlertEngine([quick])
    engine.update({"gpu_temp": 85.0}, 9000.0)
    check("a 5s rule does not fire at 4s",
          engine.update({"gpu_temp": 85.0}, 9004.0) == [])
    check("a 5s rule fires at 5s",
          len(engine.update({"gpu_temp": 85.0}, 9005.0)) == 1)

    # -- the built-in rules are the old temperature alerts ----------------------
    builtins = default_alert_rules()
    check("two built-in rules", len(builtins) == 2)
    check("built-in GPU rule is 85C",
          builtins[0].id == "gpu_hot"
          and builtins[0].conditions[0].threshold == 85.0)
    check("built-in CPU rule is 90C",
          builtins[1].id == "cpu_hot"
          and builtins[1].conditions[0].threshold == 90.0)
    check("built-in rules are single-condition",
          all(len(r.conditions) == 1 for r in builtins))
    check("built-in rules latch",
          all(r.latching for r in builtins))
    engine = AlertEngine(default_alert_rules())
    engine.update({"gpu_temp": 87.0, "cpu_temp": None}, 10000.0)
    fired = engine.update({"gpu_temp": 87.0, "cpu_temp": None},
                          10010.0)
    check("old GPU alert still fires at 10s", len(fired) == 1)
    check("old GPU event keeps the legacy fields",
          fired[0].sensor == "gpu" and fired[0].temp_c == 87.0
          and fired[0].threshold_c == 85.0)
    engine = AlertEngine(default_alert_rules())
    engine.update({"gpu_temp": None, "cpu_temp": 95.0}, 11000.0)
    fired = engine.update({"gpu_temp": None, "cpu_temp": 95.0},
                          11010.0)
    check("old CPU alert still fires", len(fired) == 1
          and fired[0].sensor == "cpu")
    # Custom thresholds for the built-ins (the old migration path).
    engine = AlertEngine(default_alert_rules(70.0, 75.0))
    engine.update({"gpu_temp": 72.0, "cpu_temp": None}, 12000.0)
    fired = engine.update({"gpu_temp": 72.0, "cpu_temp": None},
                          12010.0)
    check("lowered built-in threshold fires at 72C",
          len(fired) == 1 and fired[0].threshold_c == 70.0)

    # -- tray action is carried on the event --------------------------------------
    rule = hot_and_busy()
    rule.tray_action = True
    engine = AlertEngine([rule])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 13000.0)
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          13010.0)
    check("tray action reaches the fired event",
          len(fired) == 1 and fired[0].tray_action is True)
    engine = AlertEngine([hot_and_busy()])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 14000.0)
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          14010.0)
    check("no tray action by default",
          len(fired) == 1 and fired[0].tray_action is False)

    # -- editing a rule keeps a running timer --------------------------------------
    engine = AlertEngine([hot_and_busy()])
    engine.update({"gpu_temp": 85.0, "gpu_util": 95.0}, 15000.0)
    edited = hot_and_busy()
    edited.conditions[0] = Condition("gpu_temp", "above", 84.0)
    engine.set_rules([edited])
    fired = engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                          15010.0)
    check("editing a rule's threshold does not reset its timer",
          len(fired) == 1)
    check("deleting a rule forgets it",
          (engine.set_rules([]) is None
           and engine.update({"gpu_temp": 85.0, "gpu_util": 95.0},
                             15020.0) == []))

    # -- serialisation --------------------------------------------------------------
    rule = hot_and_busy()
    rule.tray_action = True
    data = rules_to_dicts([rule])
    back = rules_from_dicts(data)
    check("a rule round-trips through dicts",
          len(back) == 1 and back[0].name == "Hot and busy"
          and back[0].combine == "all"
          and len(back[0].conditions) == 2
          and back[0].conditions[1].sensor == "gpu_util"
          and back[0].tray_action is True)
    check("missing rules fall back to the built-ins",
          len(rules_from_dicts(None)) == 2)
    check("a non-list falls back to the built-ins",
          len(rules_from_dicts("nope")) == 2)
    check("an explicitly empty list stays empty",
          rules_from_dicts([]) == [])
    check("broken entries are dropped, good ones kept",
          len(rules_from_dicts([
              {"name": "No conditions", "conditions": []},
              {"name": "Bad sensor", "conditions": [
                  {"sensor": "nope", "direction": "above",
                   "threshold": 50}]},
              {"name": "Bad direction", "conditions": [
                  {"sensor": "ram", "direction": "sideways",
                   "threshold": 90}]},
              {"name": "Bad threshold", "conditions": [
                  {"sensor": "ram", "direction": "above",
                   "threshold": "hot"}]},
              {"name": "Good", "conditions": [
                  {"sensor": "ram", "direction": "above",
                   "threshold": 90}]},
          ])) == 1)
    check("a rule with no usable conditions is dropped",
          AlertRule.from_dict(
              {"name": "Empty", "conditions": []}) is None)
    check("a threshold above the sensor range is clamped",
          Condition.from_dict(
              {"sensor": "gpu_temp", "direction": "above",
               "threshold": 200}).threshold == 110.0)
    check("a threshold below the sensor range is clamped",
          Condition.from_dict(
              {"sensor": "gpu_temp", "direction": "above",
               "threshold": 5}).threshold == 40.0)
    check("an unknown sensor is dropped",
          Condition.from_dict(
              {"sensor": "nope", "direction": "above",
               "threshold": 50}) is None)
    check("a rule caps at four conditions",
          len(AlertRule.from_dict({
              "name": "Many", "conditions": [
                  {"sensor": "ram", "direction": "above",
                   "threshold": 90}] * 6}).conditions) == 4)

    print(f"\n{PASSED} checks passed, 0 failed.")


if __name__ == "__main__":
    main()
