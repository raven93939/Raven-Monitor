"""Raven Monitor — upgrade advisor: plain-English recommendations
from a finished session.

A small rules engine over a :class:`session.SessionSummary`. Every
rule works on *sustained* behaviour — the share of the session a
condition held for — never on a single reading, so a three-second
spike to 83 °C or one busy second at 100 % CPU says nothing and
triggers nothing. The thresholds below are the whole policy: tune
them here and every session (new or from history) is judged the
same way.

Rules:
- Never recommend on missing data. A rule whose metric has no (or
  too few) valid samples is skipped, not guessed at.
- No specific products, prices or hardware are named — the advice
  is generic ("more case airflow", "a CPU upgrade") so it holds
  for any PC.
- A session under a minute, or with too few samples, gets no
  recommendations at all: there is not enough evidence to judge.
- FPS rules need captured frames, so on Linux (no FPS tracking)
  only the hardware rules can fire — the rest are skipped.
"""

from __future__ import annotations

from dataclasses import dataclass

from .session import (
    HIGH_RAM_PERCENT,
    HOT_CPU_TEMP_C,
    HOT_GPU_TEMP_C,
    PINNED_UTIL_PERCENT,
    SessionSummary,
)

# --- Decision thresholds ----------------------------------------------------
# How long / how much of a session a condition must hold before it
# is worth flagging. Shares are fractions of the session's valid
# samples for that metric (see session.py).

# Minimum session length and size before any advice is given.
MIN_SESSION_SECONDS = 60.0
MIN_SAMPLES = 30

# Minimum valid samples for a metric before its rule may fire.
MIN_VALID_SAMPLES = 20

# A temperature counts as "sustained high" when at or above the hot
# line for at least this share of the session.
HOT_SHARE = 0.25

# A component counts as "pinned" when at or above 95 % for at least
# this share of the session.
PINNED_SHARE = 0.50

# RAM counts as "nearly full" when at or above 90 % for at least
# this share of the session.
RAM_HIGH_SHARE = 0.25

# CPU bottleneck: CPU pinned while the GPU averaged below this.
GPU_LOW_UTIL_PERCENT = 70.0

# FPS target used by the GPU-limit and low-FPS rules: the frame rate
# a smooth session is judged against. This is a plain default, not
# a per-game or per-PC setting — it matches the 60 FPS most people
# aim for at 1080p, and it is one constant to change if it ever
# becomes a user setting.
FPS_TARGET = 60.0

# Stutter: the 1% Low FPS is this fraction (or less) of the average
# FPS, so the worst frames feel much slower than the session overall.
STUTTER_RATIO = 0.60

# Stutter, measured directly: this share (or more) of frames took
# over twice the median frame time. 5% of frames hitching is
# plainly felt in play; below that, hitches are rare enough to
# ignore.
STUTTER_RATE = 0.05

# Minimum frames for the FPS rules to mean anything.
MIN_FRAMES_FOR_FPS_RULES = 100


@dataclass
class Recommendation:
    """One piece of advice: a stable code, a title and plain text.

    ``text`` always says what was seen *and* what to do about it.
    """

    code: str
    title: str
    text: str


def _pct(share: float) -> str:
    """Share as a whole percent, e.g. 0.4 -> "40%"."""
    return f"{share * 100:.0f}%"


def too_short_for_advice(summary: SessionSummary) -> bool:
    """True when the session is too short / small to judge at all."""
    return (
        summary.duration_seconds < MIN_SESSION_SECONDS
        or summary.sample_count < MIN_SAMPLES
    )


def analyse(summary: SessionSummary) -> list[Recommendation]:
    """Recommendations for one finished session (possibly empty).

    Rules are checked in a fixed order — heat first, then
    bottlenecks, then memory, then frame smoothness — and every
    rule that applies is returned, so a session can flag more than
    one thing at once.
    """
    if too_short_for_advice(summary):
        return []

    found: list[Recommendation] = []

    # -- GPU running hot -------------------------------------------------
    if (
        summary.gpu_temp_samples >= MIN_VALID_SAMPLES
        and summary.gpu_temp_hot_share >= HOT_SHARE
        and summary.avg_gpu_temp_c is not None
    ):
        found.append(Recommendation(
            code="gpu_temp",
            title="GPU running hot",
            text=(
                f"Your GPU was at or above {HOT_GPU_TEMP_C:.0f} °C for "
                f"{_pct(summary.gpu_temp_hot_share)} of the session "
                f"(average {summary.avg_gpu_temp_c:.0f} °C, peak "
                f"{summary.peak_gpu_temp_c:.0f} °C). That much sustained "
                f"heat can make the card slow itself down to protect "
                f"itself. Try more case airflow, a stronger GPU fan "
                f"curve, and checking the case dust filters — and if "
                f"the card is a few years old, its thermal paste may "
                f"be dried out."
            ),
        ))

    # -- CPU running hot -------------------------------------------------
    if (
        summary.cpu_temp_samples >= MIN_VALID_SAMPLES
        and summary.cpu_temp_hot_share >= HOT_SHARE
        and summary.avg_cpu_temp_c is not None
    ):
        found.append(Recommendation(
            code="cpu_temp",
            title="CPU running hot",
            text=(
                f"Your CPU was at or above {HOT_CPU_TEMP_C:.0f} °C for "
                f"{_pct(summary.cpu_temp_hot_share)} of the session "
                f"(average {summary.avg_cpu_temp_c:.0f} °C, peak "
                f"{summary.peak_cpu_temp_c:.0f} °C). Check the CPU "
                f"cooler is mounted firmly with fresh thermal paste, "
                f"set a stronger CPU fan curve, and make sure the "
                f"case has fresh air reaching the cooler."
            ),
        ))

    # -- CPU bottleneck --------------------------------------------------
    # CPU pinned near 100 % for most of the session while the GPU
    # had headroom: the processor, not the graphics card, is the
    # limit — a GPU upgrade would not help this game.
    if (
        summary.cpu_util_samples >= MIN_VALID_SAMPLES
        and summary.gpu_util_samples >= MIN_VALID_SAMPLES
        and summary.cpu_pinned_share >= PINNED_SHARE
        and summary.avg_gpu_util_percent is not None
        and summary.avg_gpu_util_percent < GPU_LOW_UTIL_PERCENT
    ):
        found.append(Recommendation(
            code="cpu_bottleneck",
            title="CPU is holding the GPU back",
            text=(
                f"Your CPU was at or above {PINNED_UTIL_PERCENT:.0f}% "
                f"for {_pct(summary.cpu_pinned_share)} of the session "
                f"while your GPU averaged only "
                f"{summary.avg_gpu_util_percent:.0f}%. The processor "
                f"is the bottleneck here — a faster CPU would give "
                f"you more performance, while a better graphics card "
                f"would mostly sit idle."
            ),
        ))

    # -- GPU is the limit -------------------------------------------------
    # GPU pinned near 100 % and the frame rate below target: the
    # graphics card is doing all it can and still not keeping up.
    if (
        summary.gpu_util_samples >= MIN_VALID_SAMPLES
        and summary.gpu_pinned_share >= PINNED_SHARE
        and summary.has_fps
        and summary.avg_fps is not None
        and summary.avg_fps < FPS_TARGET
    ):
        found.append(Recommendation(
            code="gpu_limit",
            title="GPU is the limit",
            text=(
                f"Your GPU was at or above {PINNED_UTIL_PERCENT:.0f}% "
                f"for {_pct(summary.gpu_pinned_share)} of the session "
                f"and you averaged {summary.avg_fps:.0f} FPS. The "
                f"graphics card is maxed out — lowering settings is "
                f"the quick fix, and a graphics card upgrade is the "
                f"long-term one."
            ),
        ))

    # -- RAM nearly full --------------------------------------------------
    if (
        summary.ram_samples >= MIN_VALID_SAMPLES
        and summary.ram_high_share >= RAM_HIGH_SHARE
    ):
        found.append(Recommendation(
            code="ram_high",
            title="RAM is nearly full",
            text=(
                f"Your RAM was at or above {HIGH_RAM_PERCENT:.0f}% for "
                f"{_pct(summary.ram_high_share)} of the session "
                f"(peak {summary.peak_ram_percent:.0f}%). When memory "
                f"runs out the system leans on the drive instead, "
                f"which causes hitches — adding more RAM would help."
            ),
        ))

    # -- Stuttering --------------------------------------------------------
    # The worst 1% of frames run far below the average: the game
    # feels uneven even if the average frame rate looks fine.
    # Preferred evidence is the measured stutter rate (frames over
    # twice the median frame time); sessions recorded before that
    # existed fall back to the 1% Low ratio, so old history is
    # still judged the same way it always was.
    stutter_seen = False
    if (
        summary.has_fps
        and summary.frames_total >= MIN_FRAMES_FOR_FPS_RULES
        and summary.stutter_rate is not None
        and summary.stutter_rate >= STUTTER_RATE
    ):
        stutter_seen = True
        found.append(Recommendation(
            code="stutter",
            title="Stuttering — uneven frame times",
            text=(
                f"{_pct(summary.stutter_rate)} of your frames "
                f"({summary.stutter_count} frames) took more than "
                f"twice as long as a typical frame this session, "
                f"so the game hitches even though you averaged "
                f"{summary.avg_fps:.0f} FPS. Try lowering the most "
                f"demanding settings, closing background apps, and "
                f"checking the drive the game is installed on isn't "
                f"nearly full."
            ),
        ))
    if (
        not stutter_seen
        and summary.has_fps
        and summary.frames_total >= MIN_FRAMES_FOR_FPS_RULES
        and summary.avg_fps is not None
        and summary.low_1pct_fps is not None
        and summary.low_1pct_fps < STUTTER_RATIO * summary.avg_fps
    ):
        found.append(Recommendation(
            code="stutter",
            title="Stuttering — uneven frame times",
            text=(
                f"You averaged {summary.avg_fps:.0f} FPS, but the "
                f"worst 1% of frames ran at only "
                f"{summary.low_1pct_fps:.0f} FPS — the game feels "
                f"uneven even though the average looks fine. Try "
                f"lowering the most demanding settings, closing "
                f"background apps, and checking the drive the game "
                f"is installed on isn't nearly full."
            ),
        ))

    # -- Below the FPS target ---------------------------------------------
    # Averaging under target without the GPU being pinned: the limit
    # is elsewhere (settings, CPU, or the game itself), so the fix
    # starts with settings rather than a new part.
    if (
        summary.has_fps
        and summary.frames_total >= MIN_FRAMES_FOR_FPS_RULES
        and summary.avg_fps is not None
        and summary.avg_fps < FPS_TARGET
        and not any(rec.code == "gpu_limit" for rec in found)
    ):
        found.append(Recommendation(
            code="low_fps",
            title=f"Below {FPS_TARGET:.0f} FPS on average",
            text=(
                f"You averaged {summary.avg_fps:.0f} FPS this "
                f"session. Lowering settings — especially shadows, "
                f"reflections and draw distance — is the quickest "
                f"fix, and upscaling (DLSS / FSR, where the game "
                f"supports it) can recover a lot of performance "
                f"without buying anything."
            ),
        ))

    return found
