"""Raven Monitor — alert rules: live, multi-condition alerts.

An alert *rule* is a small plain-English sentence: one or more
conditions on live sensor readings, joined by AND ("all of
these") or OR ("any of these"), each condition with its own
sensor, Above/Below direction and threshold. For example:
"Alert when GPU temp is above 80 °C and GPU usage is above
90%".

How a rule fires:
- Every condition is checked against the latest tick's readings.
  A reading of None ("N/A" — no sensor) makes its condition
  false, so a missing sensor can never alert.
- The combined condition (all / any) must hold continuously for
  ``SUSTAIN_SECONDS`` before anything fires — a one-second spike
  fires nothing, exactly as the old temperature alerts behaved.
- When a rule fires it becomes *latched* (unless the rule says
  otherwise): it stays active — banner up, waiting for the user
  — until the user presses "Resume normal". While latched it
  cannot fire again. After resuming, it starts over: if the
  condition is still true it must hold for another full sustain
  period before it can fire again; if it has cleared, the rule
  is armed immediately.
- A rule with latching off behaves the old way: it fires once,
  and re-arms as soon as its condition clears, so the next
  sustained crossing can alert again. Its banner hides itself
  when the condition clears (or when the user dismisses it).

The two built-in rules are the old single-threshold alerts,
unchanged in behaviour and defaults: "GPU too hot" (GPU temp
above 85 °C) and "CPU too hot" (CPU temp above 90 °C). They are
ordinary rules — the user can edit, disable or delete them in
the alert-rules window, just like any rule they add.

Actions: every fired rule shows the banner (and is recorded, so
a session summary can count alerts). A rule can also ask for a
tray notification, shown through the tray icon's balloon when
the tray is running — the only extra action, because a sound
is not reliably available cross-platform and run-a-program /
email actions are out of scope.

Pure logic, no tkinter and no new dependencies, so it can be
tested headless. The UI in ``app.py`` owns the banner and the
rule editor; this module owns the rules, the timing and the
latching.

Threshold defaults are deliberately conservative: most graphics
cards are built to run up to about 85–90 °C and most desktop
CPUs into the low 90s, so warning at 85 °C (GPU) and 90 °C (CPU)
leaves a margin before the hardware starts slowing itself down
to protect itself.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

# Default alert lines (°C). Tunable per rule in the alert-rules
# window (the built-in rules carry these as their thresholds).
DEFAULT_GPU_THRESHOLD_C = 85.0
DEFAULT_CPU_THRESHOLD_C = 90.0

# How long (seconds) a rule's combined condition must hold before
# the rule fires. Ten seconds is long enough that a loading spike
# or a brief hotspot does not alert, and short enough that a
# genuinely overheating card is caught while it still matters.
SUSTAIN_SECONDS = 10.0

# Maximum conditions in one rule. Four is enough for any
# sensible rule ("hot AND busy AND low FPS AND ...") and keeps
# the editor — and the plain-English sentence — readable.
MAX_CONDITIONS_PER_RULE = 4


# ---------------------------------------------------------------------------
# Sensors a condition can watch. Key -> (label, unit, default
# threshold, minimum, maximum). The sample attribute a rule reads
# is the key itself (see app.py's readings dict), except that the
# labels here are what the user sees.
# ---------------------------------------------------------------------------

ALERT_SENSORS: dict[str, tuple[str, str, float, float, float]] = {
    "gpu_temp": ("GPU temp", "°C", 85.0, 40.0, 110.0),
    "cpu_temp": ("CPU temp", "°C", 90.0, 40.0, 110.0),
    "gpu_hotspot": ("GPU hotspot", "°C", 95.0, 40.0, 120.0),
    "gpu_util": ("GPU usage", "%", 95.0, 1.0, 100.0),
    "cpu_util": ("CPU usage", "%", 95.0, 1.0, 100.0),
    "ram": ("RAM usage", "%", 90.0, 1.0, 100.0),
    "fps": ("FPS", "FPS", 30.0, 1.0, 1000.0),
    "frame_time": ("Frame time", "ms", 33.0, 1.0, 1000.0),
}

DIRECTIONS = ("above", "below")
COMBINES = ("all", "any")


def _fmt_threshold(sensor: str, threshold: float) -> str:
    """Threshold with its unit, e.g. 85 °C / 95 % / 30 FPS."""
    _label, unit, _d, _lo, _hi = ALERT_SENSORS[sensor]
    if unit in ("°C", "%", "ms"):
        return f"{threshold:.0f} {unit}"
    return f"{threshold:.0f} {unit}"


@dataclass
class Condition:
    """One condition: a sensor, a direction, a threshold."""

    sensor: str = "gpu_temp"
    direction: str = "above"  # "above" | "below"
    threshold: float = 85.0

    def describe(self) -> str:
        """Plain English, e.g. "GPU temp is above 85 °C"."""
        label = ALERT_SENSORS.get(self.sensor, (self.sensor,))[0]
        return (f"{label} is {self.direction} "
                f"{_fmt_threshold(self.sensor, self.threshold)}")

    def evaluate(self, readings: dict) -> bool:
        """True when the reading satisfies the condition.

        A missing reading (None, or the sensor absent) is False:
        a sensor the PC does not have can never alert.
        """
        value = readings.get(self.sensor)
        if value is None:
            return False
        try:
            value = float(value)
        except (TypeError, ValueError):
            return False
        if self.direction == "above":
            return value >= self.threshold
        return value < self.threshold

    def to_dict(self) -> dict:
        return {"sensor": self.sensor, "direction": self.direction,
                "threshold": self.threshold}

    @classmethod
    def from_dict(cls, data: object) -> "Condition | None":
        """Validated condition, or None when the data is unusable."""
        if not isinstance(data, dict):
            return None
        sensor = data.get("sensor")
        if sensor not in ALERT_SENSORS:
            return None
        direction = data.get("direction")
        if direction not in DIRECTIONS:
            return None
        try:
            threshold = float(data.get("threshold"))
        except (TypeError, ValueError):
            return None
        _label, _unit, _default, low, high = ALERT_SENSORS[sensor]
        threshold = max(low, min(high, threshold))
        return cls(sensor=sensor, direction=direction,
                   threshold=threshold)


@dataclass
class AlertRule:
    """One alert rule: conditions, how they combine, and behaviour."""

    id: str = ""
    name: str = "Alert rule"
    combine: str = "all"  # "all" (AND) | "any" (OR)
    conditions: list = field(default_factory=list)
    sustain_seconds: float = SUSTAIN_SECONDS
    latching: bool = True
    enabled: bool = True
    tray_action: bool = False

    def describe(self) -> str:
        """The rule as one plain-English sentence."""
        if not self.conditions:
            return f"{self.name} — no conditions set."
        parts = [c.describe() for c in self.conditions]
        joiner = " and " if self.combine == "all" else " or "
        return f"Alert when {joiner.join(parts)}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "combine": self.combine,
            "conditions": [c.to_dict() for c in self.conditions],
            "sustain_seconds": self.sustain_seconds,
            "latching": self.latching,
            "enabled": self.enabled,
            "tray_action": self.tray_action,
        }

    @classmethod
    def from_dict(cls, data: object) -> "AlertRule | None":
        """Validated rule, or None when the data is unusable.

        A rule with no usable conditions is not a rule at all —
        it is dropped rather than kept as a rule that can never
        fire (or, worse, one that fires on nothing).
        """
        if not isinstance(data, dict):
            return None
        name = data.get("name")
        if not isinstance(name, str) or not name.strip():
            name = "Alert rule"
        combine = data.get("combine")
        if combine not in COMBINES:
            combine = "all"
        conditions = []
        raw_conditions = data.get("conditions")
        if isinstance(raw_conditions, list):
            for raw in raw_conditions[:MAX_CONDITIONS_PER_RULE]:
                condition = Condition.from_dict(raw)
                if condition is not None:
                    conditions.append(condition)
        if not conditions:
            return None
        try:
            sustain = float(data.get("sustain_seconds", SUSTAIN_SECONDS))
        except (TypeError, ValueError):
            sustain = SUSTAIN_SECONDS
        sustain = max(1.0, min(120.0, sustain))
        rule_id = data.get("id")
        if not isinstance(rule_id, str) or not rule_id.strip():
            rule_id = "rule-" + uuid.uuid4().hex[:8]
        return cls(
            id=rule_id,
            name=name.strip(),
            combine=combine,
            conditions=conditions,
            sustain_seconds=sustain,
            latching=bool(data.get("latching", True)),
            enabled=bool(data.get("enabled", True)),
            tray_action=bool(data.get("tray_action", False)),
        )


def default_alert_rules(gpu_threshold: float = DEFAULT_GPU_THRESHOLD_C,
                        cpu_threshold: float = DEFAULT_CPU_THRESHOLD_C,
                        ) -> list[AlertRule]:
    """The two built-in rules — the old temperature alerts, as rules.

    Stable ids ("gpu_hot", "cpu_hot") so a rule the user edited
    keeps its identity across saves.
    """
    return [
        AlertRule(
            id="gpu_hot", name="GPU too hot", combine="all",
            conditions=[Condition("gpu_temp", "above", gpu_threshold)],
            latching=True, enabled=True),
        AlertRule(
            id="cpu_hot", name="CPU too hot", combine="all",
            conditions=[Condition("cpu_temp", "above", cpu_threshold)],
            latching=True, enabled=True),
    ]


def rules_from_dicts(raw: object,
                     gpu_threshold: float = DEFAULT_GPU_THRESHOLD_C,
                     cpu_threshold: float = DEFAULT_CPU_THRESHOLD_C,
                     ) -> list[AlertRule]:
    """Validated rules from loaded data.

    A missing list (no "alert_rules" key at all — an old config,
    or a fresh install) falls back to the two built-in rules.
    A list that is present is honoured as-is, even when empty:
    a user who deletes every rule on purpose gets silence, not
    resurrected defaults. Broken entries inside a list are
    dropped; if every entry is broken, the result is no rules.
    """
    if raw is None:
        return default_alert_rules(gpu_threshold, cpu_threshold)
    if not isinstance(raw, list):
        return default_alert_rules(gpu_threshold, cpu_threshold)
    rules: list[AlertRule] = []
    seen: set[str] = set()
    for item in raw:
        rule = AlertRule.from_dict(item)
        if rule is None:
            continue
        if rule.id in seen:  # keep ids unique — first one wins
            rule.id = "rule-" + uuid.uuid4().hex[:8]
        seen.add(rule.id)
        rules.append(rule)
    return rules


def rules_to_dicts(rules: list[AlertRule]) -> list[dict]:
    """Rules as plain dicts for config.json."""
    return [rule.to_dict() for rule in rules]


@dataclass
class AlertEvent:
    """One fired alert: which rule, why, and when."""

    rule_id: str
    rule_name: str
    message: str
    detail: str
    fired_at: float  # sample timestamp (seconds since the epoch)
    latched: bool = True
    tray_action: bool = False
    # Legacy fields, filled for single-condition rules so the old
    # TemperatureAlerts API keeps its shape (sensor / temp /
    # threshold). None for multi-condition rules.
    sensor: str | None = None
    temp_c: float | None = None
    threshold_c: float | None = None

    @property
    def title(self) -> str:
        """Short title for the banner, e.g. "GPU too hot"."""
        return self.rule_name

    @property
    def condition_text(self) -> str:
        """The rule's plain-English condition, for the banner."""
        return self.detail


class AlertEngine:
    """Live alert-rule state machine.

    Call :meth:`update` once per refresh tick with the latest
    readings (a dict of sensor key -> value, None when the sensor
    is missing) and their timestamp. It returns the rules that
    fired on that tick (usually none). Firing needs the rule's
    combined condition to hold for ``sustain_seconds`` first.
    """

    def __init__(self, rules: list[AlertRule] | None = None) -> None:
        self._rules: list[AlertRule] = []
        self._above_since: dict[str, float | None] = {}
        self._armed: dict[str, bool] = {}
        self._latched: dict[str, bool] = {}
        self._banner: set[str] = set()
        self.set_rules(rules if rules is not None
                       else default_alert_rules())

    # -- rules ---------------------------------------------------------------

    @property
    def rules(self) -> list[AlertRule]:
        """The current rules (the engine's own list — do not mutate)."""
        return list(self._rules)

    def set_rules(self, rules: list[AlertRule]) -> None:
        """Replace the rules; state for dropped rules is forgotten.

        State for rules that survive (same id) is kept, so
        editing a rule's threshold in Settings does not reset a
        heat timer that is already running.
        """
        keep = {rule.id for rule in rules}
        self._rules = list(rules)
        for rule_id in list(self._above_since):
            if rule_id not in keep:
                del self._above_since[rule_id]
                self._armed.pop(rule_id, None)
                self._latched.pop(rule_id, None)
                self._banner.discard(rule_id)
        for rule in self._rules:
            self._above_since.setdefault(rule.id, None)
            self._armed.setdefault(rule.id, True)
            self._latched.setdefault(rule.id, False)

    # -- evaluation ----------------------------------------------------------

    def _combined(self, rule: AlertRule,
                  readings: dict) -> bool:
        """The rule's combined condition right now."""
        results = [c.evaluate(readings) for c in rule.conditions]
        if not results:
            return False
        if rule.combine == "any":
            return any(results)
        return all(results)

    def update(self, readings: dict,
               now: float) -> list[AlertEvent]:
        """Check one tick's readings; return any rules that fired."""
        fired: list[AlertEvent] = []
        for rule in self._rules:
            if not rule.enabled:
                continue
            combined = self._combined(rule, readings)
            if not combined:
                # Condition cleared: the timer restarts from
                # scratch, and the rule re-arms — but a latched
                # rule stays latched (and its banner stays up)
                # until the user resumes it.
                self._above_since[rule.id] = None
                self._armed[rule.id] = True
                if not rule.latching:
                    self._banner.discard(rule.id)
                continue
            if self._latched.get(rule.id):
                continue  # already fired and waiting for the user
            if self._above_since.get(rule.id) is None:
                self._above_since[rule.id] = now
            if not self._armed.get(rule.id, True):
                continue
            since = self._above_since[rule.id]
            if since is not None and now - since >= rule.sustain_seconds:
                self._armed[rule.id] = False
                self._latched[rule.id] = bool(rule.latching)
                self._banner.add(rule.id)
                fired.append(self._make_event(rule, readings, now))
        return fired

    def _make_event(self, rule: AlertRule, readings: dict,
                    now: float) -> AlertEvent:
        """The fired event, in plain English, with the numbers.

        The message names the rule and the live values that
        tripped it, with each threshold beside its value, e.g.
        "GPU too hot — GPU temp is 87 °C (above 85 °C)". The
        rule's full sentence is in ``detail``.
        """
        detail = rule.describe()
        # Show the live values that tripped it, where they exist:
        # "GPU temp is 87 °C (above 85 °C)".
        live = []
        for cond in rule.conditions:
            value = readings.get(cond.sensor)
            if value is None:
                continue
            label = ALERT_SENSORS[cond.sensor][0]
            _l, unit, _d, _lo, _hi = ALERT_SENSORS[cond.sensor]
            if unit == "FPS":
                shown = f"{value:.0f} FPS"
                limit = f"{cond.threshold:.0f} FPS"
            elif unit == "ms":
                shown = f"{value:.1f} ms"
                limit = f"{cond.threshold:.1f} ms"
            elif unit == "%":
                shown = f"{value:.0f}%"
                limit = f"{cond.threshold:.0f}%"
            else:
                shown = f"{value:.0f} {unit}"
                limit = f"{cond.threshold:.0f} {unit}"
            live.append(f"{label} is {shown} "
                        f"({cond.direction} {limit})")
        message = detail
        if live:
            message = f"{rule.name} — {', '.join(live)}"
        sensor = temp_c = threshold_c = None
        if len(rule.conditions) == 1:
            cond = rule.conditions[0]
            sensor = {"gpu_temp": "gpu", "cpu_temp": "cpu"}.get(
                cond.sensor)
            value = readings.get(cond.sensor)
            if value is not None:
                try:
                    temp_c = float(value)
                except (TypeError, ValueError):
                    temp_c = None
            threshold_c = cond.threshold
        return AlertEvent(
            rule_id=rule.id, rule_name=rule.name, message=message,
            detail=detail, fired_at=now, latched=bool(rule.latching),
            tray_action=bool(rule.tray_action),
            sensor=sensor, temp_c=temp_c, threshold_c=threshold_c)

    # -- latching / banner ---------------------------------------------------

    def latched_rules(self) -> list[AlertRule]:
        """Rules currently fired and waiting for the user."""
        return [rule for rule in self._rules
                if self._latched.get(rule.id)]

    @property
    def is_alerting(self) -> bool:
        """True while any rule is latched and waiting."""
        return bool(self.latched_rules())

    def banner_active(self) -> bool:
        """True while the banner should stay up for any rule."""
        return bool(self._banner)

    def banner_rule_ids(self) -> set[str]:
        """Rule ids the banner is currently showing."""
        return set(self._banner)

    def resume_all(self) -> None:
        """User pressed "Resume normal": clear every latched rule.

        A rule whose condition is still true starts a fresh
        sustain window from the next tick — it can fire again
        after holding for the full sustain period. A rule whose
        condition has cleared is armed immediately.
        """
        for rule in self._rules:
            self._latched[rule.id] = False
            self._armed[rule.id] = True
            self._above_since[rule.id] = None
            self._banner.discard(rule.id)

    def dismiss(self) -> None:
        """User dismissed the banner for non-latched rules.

        Latched rules are untouched — only "Resume normal"
        clears those, so dismissing the banner can never
        silently drop a latched alert.
        """
        for rule in self._rules:
            if not rule.latching:
                self._banner.discard(rule.id)

    @property
    def is_hot(self) -> bool:
        """True while any rule's combined condition holds right now."""
        return any(
            self._above_since.get(rule.id) is not None
            for rule in self._rules)


class TemperatureAlerts:
    """Backwards-compatible wrapper: the old two-threshold API.

    The built-in rules are the old GPU/CPU alerts, so code that
    used ``TemperatureAlerts().update(gpu, cpu, now)`` keeps
    working exactly as before — same thresholds, same 10 s
    sustain, same re-arming. New code should use AlertEngine
    with rules instead.
    """

    def __init__(self, gpu_threshold: float = DEFAULT_GPU_THRESHOLD_C,
                 cpu_threshold: float = DEFAULT_CPU_THRESHOLD_C,
                 sustain_seconds: float = SUSTAIN_SECONDS) -> None:
        self._sustain = sustain_seconds
        self.gpu_threshold = gpu_threshold
        self.cpu_threshold = cpu_threshold
        self.sustain_seconds = sustain_seconds
        self._engine = AlertEngine(self._make_rules())

    def _make_rules(self) -> list[AlertRule]:
        rules = default_alert_rules(
            self.gpu_threshold, self.cpu_threshold)
        for rule in rules:
            rule.sustain_seconds = self._sustain
        return rules

    def set_thresholds(self, gpu_threshold: float,
                       cpu_threshold: float) -> None:
        """New thresholds from Settings; timers are left running."""
        self.gpu_threshold = gpu_threshold
        self.cpu_threshold = cpu_threshold
        self._engine.set_rules(self._make_rules())

    def update(self, gpu_temp_c: float | None,
               cpu_temp_c: float | None,
               now: float) -> list[AlertEvent]:
        """Check one tick's readings; return any alerts fired."""
        return self._engine.update(
            {"gpu_temp": gpu_temp_c, "cpu_temp": cpu_temp_c}, now)

    def resume_all(self) -> None:
        """Clear latched alerts ("Resume normal").

        The built-in rules latch (see AlertEngine), so after a
        rule fires, dropping below its threshold does not re-arm
        it — this does. After resuming, a rule whose condition
        is still true needs another full sustain period before
        it can fire again.
        """
        self._engine.resume_all()

    def dismiss(self) -> None:
        """Dismiss the banner for non-latched rules (a no-op here —
        the built-in rules latch, so only resume_all clears them)."""
        self._engine.dismiss()

    @property
    def is_alerting(self) -> bool:
        """True while any rule is latched and waiting."""
        return self._engine.is_alerting

    @property
    def is_hot(self) -> bool:
        """True while any sensor is currently above its threshold."""
        return self._engine.is_hot
