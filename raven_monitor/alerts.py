"""Raven Monitor — live temperature alerts.

A small state machine over the live sensor readings: when the GPU
or CPU temperature stays at or above its alert threshold for a
sustained period, one alert fires. A one-second spike fires
nothing — the temperature has to hold for ``SUSTAIN_SECONDS``
before the alert goes off — and after firing, the sensor must
drop back below its threshold before it can alert again, so the
user is never spammed with one alert per second while the
hardware stays hot.

Pure logic, no tkinter and no new dependencies, so it can be
tested headless. The UI in ``app.py`` owns the banner; this
module owns the thresholds, the timing and the re-arming.

Threshold defaults are deliberately conservative: most graphics
cards are built to run up to about 85–90 °C and most desktop
CPUs into the low 90s, so warning at 85 °C (GPU) and 90 °C (CPU)
leaves a margin before the hardware starts slowing itself down
to protect itself. Both are user-settable in the Settings window.
"""

from __future__ import annotations

from dataclasses import dataclass

# Default alert lines (°C). Tunable per user in Settings.
DEFAULT_GPU_THRESHOLD_C = 85.0
DEFAULT_CPU_THRESHOLD_C = 90.0

# How long (seconds) the temperature must hold at or above its
# threshold before an alert fires. Ten seconds is long enough
# that a loading spike or a brief hotspot does not alert, and
# short enough that a genuinely overheating card is caught while
# it still matters.
SUSTAIN_SECONDS = 10.0


@dataclass
class AlertEvent:
    """One fired alert: which sensor, how hot, and when."""

    sensor: str  # "gpu" or "cpu"
    temp_c: float
    threshold_c: float
    fired_at: float  # sample timestamp (seconds since the epoch)

    @property
    def title(self) -> str:
        """Short title for the banner, e.g. "GPU temperature high"."""
        return ("GPU temperature high" if self.sensor == "gpu"
                else "CPU temperature high")

    @property
    def message(self) -> str:
        """One-line explanation with the numbers in it."""
        name = "GPU" if self.sensor == "gpu" else "CPU"
        return (f"{name} reached {self.temp_c:.0f} °C — above the "
                f"{self.threshold_c:.0f} °C alert level for "
                f"{SUSTAIN_SECONDS:.0f} seconds. Check airflow and "
                f"fan speed; the hardware may slow itself down if "
                f"it stays this hot.")


class TemperatureAlerts:
    """Sustained-temperature alert state machine.

    Call :meth:`update` once per refresh tick with the latest
    readings and their timestamp. It returns the alerts that fired
    on that tick (usually none, at most one per sensor). A reading
    of None means "no sensor" — it resets that sensor's timer
    without firing, so a missing sensor can never alert.
    """

    def __init__(self, gpu_threshold: float = DEFAULT_GPU_THRESHOLD_C,
                 cpu_threshold: float = DEFAULT_CPU_THRESHOLD_C,
                 sustain_seconds: float = SUSTAIN_SECONDS) -> None:
        self.gpu_threshold = gpu_threshold
        self.cpu_threshold = cpu_threshold
        self.sustain_seconds = sustain_seconds
        # Per sensor: timestamp the temperature first went above
        # the threshold (None when currently below it), and whether
        # the sensor is allowed to fire (False after firing, until
        # it drops back below the threshold).
        self._above_since: dict[str, float | None] = {
            "gpu": None, "cpu": None}
        self._armed: dict[str, bool] = {"gpu": True, "cpu": True}

    def set_thresholds(self, gpu_threshold: float,
                       cpu_threshold: float) -> None:
        """New thresholds from Settings; timers are left running."""
        self.gpu_threshold = gpu_threshold
        self.cpu_threshold = cpu_threshold

    def update(self, gpu_temp_c: float | None,
               cpu_temp_c: float | None,
               now: float) -> list[AlertEvent]:
        """Check one tick's readings; return any alerts fired."""
        fired: list[AlertEvent] = []
        fired += self._check("gpu", gpu_temp_c,
                             self.gpu_threshold, now)
        fired += self._check("cpu", cpu_temp_c,
                             self.cpu_threshold, now)
        return fired

    def _check(self, sensor: str, temp_c: float | None,
               threshold: float, now: float) -> list[AlertEvent]:
        # No reading: nothing to judge — reset the timer so a
        # sensor that comes back later starts from scratch.
        if temp_c is None:
            self._above_since[sensor] = None
            self._armed[sensor] = True
            return []
        if temp_c < threshold:
            # Below the line: re-arm, so the next sustained
            # crossing can alert again.
            self._above_since[sensor] = None
            self._armed[sensor] = True
            return []
        if self._above_since[sensor] is None:
            self._above_since[sensor] = now
        if not self._armed[sensor]:
            return []
        if now - self._above_since[sensor] >= self.sustain_seconds:
            self._armed[sensor] = False
            return [AlertEvent(sensor=sensor, temp_c=temp_c,
                               threshold_c=threshold, fired_at=now)]
        return []

    @property
    def is_hot(self) -> bool:
        """True while any sensor is currently above its threshold."""
        return any(value is not None
                   for value in self._above_since.values())
