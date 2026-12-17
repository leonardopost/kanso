"""A forecast's calibration reading, and the p its hold-out skill is judged by: the arithmetic
on arrays that the forecast gates read, over the scored origins of one window.

**Calibration.** Each functional has an identification function `V(y, f)` whose expectation is
nought under a forecast that reports it (`kanso.forecast.losses.identification`), and a relative
gap that says how far the mean of `V` is from nought in units the functional fixes:

| functional and support | `V` | relative gap |
|---|---|---|
| mean, real support | `y − f` | `abs(mean V) / mean abs(y)` |
| mean, positive or nonnegative | `y/f − 1` | `abs(mean V)` |
| quantile τ | `1{y < f} − τ` | `abs(mean V) / min(τ, 1 − τ)` |
| probability | `y − p` | `abs(mean V) / min(mean y, 1 − mean y)` |

At each horizon, `z = mean V / sqrt(var V · λ / n)` over the `n` origins read, `λ` the long-run
factor of `V` at the worst of the lags the caller names (`quantities.long_run_factor`), and
`p = erfc(abs(z) / √2)`. The gate names the ladder a skill's error is read at
(`kanso.criteria.skill.ladder`), 10, 15 and 58 over 3,265 origins at a deepest horizon of five:
rejection here fails the forecaster, so an error read short fails calibrated forecasters more
often than `min_p` says, and the ladder is declared by the window's length and its deepest
horizon before anything is read, so it is no lag chosen for the subject. Holm's step-down is
applied across the horizons at `min_p`, and the reading fails where some horizon rejects under
it *and* its relative gap exceeds `max_gap`: a miscalibration must be both significant and
material. So the rate of failing a calibrated forecaster is bounded near `min_p` as far as the
Newey–West test at those lags holds its size under the persistence `V` shows, and `max_gap` —
with the ladder, which reads every error at least as wide as its first lag does — is what the
power against a miscalibration is traded for.

Measured in December 2026 at 3,265 origins over horizons one to five, on targets read off a
latent AR(1) through sums over each horizon so that an origin's horizons overlap the next
origins', at `min_p` 0.05 and 0.01 with `max_gap` nought — a mean of a positive target, a five
per cent quantile, a probability, each read at the ladder and, on the same windows, at lag ten
alone:

* a forecaster that knows today's latent, the latent at 0.9, whose `V` overlaps and persists no
  further, failed 1.9%, 3.8% and 3.6% of 1,000 windows at 0.05 and 0.5%, 1.2% and 1.2% at 0.01;
  at lag ten, 2.6%, 4.9% and 3.8%, and 0.6%, 1.5% and 1.7%;
* one calibrated only on average, whose `V` persists as the latent does, failed 2.25%, 4.75% and
  2.75% of 400 windows at 0.05 with the latent at 0.5 (3.0%, 5.5% and 3.25% at lag ten), and at
  0.9 3.25%, 5.75% and 5.25% of 400, where lag ten failed 7.25%, 10.25% and 11.25%, past what a
  Bartlett window there recovers. At 0.01 and 0.9 the ladder failed 1.75%, 2.0% and 2.5% of
  them, and lag ten 4.75%, 6.0% and 6.5%: the ladder holds 0.05, within three of the draws'
  errors, where one lag does not, and at 0.01 it still fails such a forecaster more often than
  the level says. Nothing is measured at a `min_p` other than these two.

Miscalibrated by a relative gap of 0.2 under a `max_gap` of 0.1, the three passed 0%, 50% and
10.75% of 400 windows read at the ladder (0%, 47.25% and 5% at lag ten), and by 0.1 under 0.05,
0%, 87.25% and 68.75% (0%, 85.25% and 60.25%): the ladder buys its size with power, and a five
per cent quantile's `V` is an indicator of a rare outcome — a fifth of five per cent moves its
mean by a hundredth over a spread of 0.24 — so the reading has little power against a quantile's
miscalibration at any gap the toolbox admits.

A mean on positive support is identified by `y/f − 1`, not by the log of `y/f`: the log of a
calibrated mean forecast is biased low by Jensen's inequality — `E[ln y − ln f] = −Var(ln y)/2`
where `y` is lognormal — so a log-scale test refuses every calibrated forecaster once the sample
is large enough. `y/f − 1` is `y − f` weighed by `1/f`, an identification only where every
forecast is above nought; a horizon of a mean on positive or nonnegative support with a forecast
at or below nought — which only a squared loss admits — is read by `y − f` over the mean absolute
outcome, as a mean on real support is, and the reason names it and how many forecasts there were.
It is judged by the rule every horizon is, and never failed for the forecasts alone.

A quantile horizon with fewer than `EVENT_FLOOR` of the rarer of its hits and misses, or a
probability horizon with fewer than that of the rarer of its events and non-events, is skipped,
naming the horizon and the count: the test's normal approximation does not hold over a handful of
rare outcomes. A skipped horizon passes and is no member of Holm's family; a reading that skipped
every horizon fails, since a required reading that judged nothing must not pass. `EVENT_FLOOR` is
its own constant, a count of outcomes, and not the reality check's count of independent periods
(`reality.EFFECTIVE`): the outcomes of overlapping horizons cluster.

Three readings are reported beside the test and never judged: the Mincer–Zarnowitz regression of
the outcome on the forecast in levels, its intercept and slope, for a mean or a probability; the
reliability of the forecast in deciles of its rank — each tenth's mean forecast beside its mean
outcome, or its share of hits for a quantile; and, for a probability inside `(0, 1)`, the slope
and intercept of the logistic recalibration of the outcome on the forecast's log-odds, fitted by
iteratively reweighted least squares, one where the forecast is calibrated.

**The hold-out.** A forecaster's skill on its hold-out is the weighted mean of its atom `z`, one
value per origin — the mean over its horizons of its loss differential against its baseline,
each over the baseline's weighted loss `c_h` on the window — each origin weighed `1 / (F · n_k)`
by the fold of the window it falls in (`reality.Layout`). The test reads `z` itself: it is the
skill's first-order influence where the skill is nought, which is what the hold-out tests, so
the test is a Diebold–Mariano test of the loss differentials. It is not read off the linearised
atom `a = skill + u` a search's deflation resamples, `u = z − Σ_h S_h L(y, b) / (m c_h)` the
influence at the skill the window shows, though the two share their weighted mean: where the
loss differentials have heavy tails a positive skill over a short window is mostly the
baseline's own heavy losses, which `u` takes back out of its spread by `S_h L(y, b)`, so an error
read off `u` is short exactly where a forecaster no better than its naive reads ahead of it, and
the test passes more noise (below).

Its p is the worst of a ladder of readings, each widened for persistence by the two long-run
readings of `z` the reality check widens by (`reality.long_run_readings`): the Politis–White
flat-top window and the Kendall-corrected AR(1).

* At each lag `ℓ` the caller names, a Newey–West p, `1 − Φ(skill / SE_ℓ)`, with
  `SE_ℓ = sqrt(var z · λ_ℓ · Σ_k 1/n_k) / F` and `λ_ℓ` the largest of the Bartlett factor at `ℓ`
  and the two readings.
* At each block `β` the caller names, each held to at most a quarter of the origins, a
  stationary bootstrap-t of the mean of `z`: `RESAMPLES` draws, each of whose estimates is
  recentred at the window mean of `z` (`reality.PLUGINS`), its deviation widened for the
  persistence its blocks do not carry exactly as the reality check widens one
  (`reality.persistence`), and divided by the error the draw reads at the first lag; the subject's
  `t` is its skill over the error it reads at that lag, and `p_β = (1 + #{t* ≥ t}) / (RESAMPLES
  + 1)`, never under `1 / (RESAMPLES + 1)`.

The p is the largest of every entry, so it is never under a thousandth (`MIN_ATTAINABLE_P`), and
a level under that passes nothing whatever the skill. The lags, the blocks and the seed are the
caller's; dividing the level by the family's size is the gate's, and refusing a plan whose level
falls under the thousandth is the toolbox's (`kanso.criteria.library.plan_complaints`).

Its size is what the suite measures and nothing more, on forecasters no better than their naive —
one trial exchangeable with a library of one — at horizons one to five, the target's volatility a
HAR-type log-variance persisting at 0.95, read at the ladder of lags the origins give and at
blocks of the cube root of the origins, twice and four times it: QLIKE on a lognormal target,
pinball on a heavy-tailed return's five per cent quantile and Brier on an event. Over 250
windows of each of four designs — QLIKE whose forecasters' errors persist as an AR(1) at 0.9 over
150 origins and at 0.5 over 250, pinball at 0.5 over 189 and Brier at nought over 150 — it passed
2.8%, 4.0%, 3.2% and 2.4% of them at 0.05, 3.1% of the 1,000, and 1.2%, 1.6%, 0.4% and none at
0.01, 0.8% of them. Of the QLIKE windows at 0.9 over 150 origins it passed 2.8% of read off the
atom, it passed 4.4% read off the linearised atom, and 4.8% read off the atom unwidened — each
factor the Bartlett factor alone and each resampled deviation as drawn. `SIZES` counts what it
passed of the same 1,000 windows at other levels, and `size_at` names the row a level is read off.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import copysign, erfc, inf, sqrt
from statistics import NormalDist
from typing import TYPE_CHECKING, Final, Literal

import numpy as np
from numpy.typing import ArrayLike, NDArray

from kanso.criteria.quantities import long_run_factor, mean, variance, variances_of_means
from kanso.criteria.reality import (
    PLUGINS,
    RESAMPLES,
    Layout,
    long_run_readings,
    measure,
    persistence,
    stationary,
)
from kanso.errors import ValidationError
from kanso.forecast.losses import identification

if TYPE_CHECKING:
    from kanso.schemas.forecast import FunctionalKind, Support

__all__ = [
    "EVENT_FLOOR",
    "MIN_ATTAINABLE_P",
    "SIZES",
    "SIZE_WINDOWS",
    "Calibration",
    "Decile",
    "Entry",
    "HoldOut",
    "Horizon",
    "holdout",
    "holm",
    "holm_adjusted",
    "judge",
    "mincer_zarnowitz",
    "reading",
    "recalibration",
    "reliability",
    "size_at",
    "sized",
]

Array = NDArray[np.float64]

EVENT_FLOOR: Final = 15
"""The fewest of the rarer outcome — hits or misses for a quantile, events or non-events for a
probability — a horizon's calibration is judged on (module docstring)."""

MIN_ATTAINABLE_P: Final = 1 / (RESAMPLES + 1)
"""The smallest p a hold-out reads at the default resamples, a thousandth: a bootstrap entry's p
is never under it, and the hold-out's is the largest of its entries', so a level under it passes
nothing, whatever the skill."""

SIZE_WINDOWS: Final = 1000
"""How many windows of forecasters no better than their naive `SIZES` counts the passes of: 250 of
each of the four designs the module docstring names."""

SIZES: Final = (
    (0.1, 76),
    (0.05, 31),
    (0.03, 21),
    (0.02, 16),
    (0.0125, 8),
    (0.01, 8),
    (0.005, 5),
    (0.002, 1),
    (0.001, 1),
)
"""How many of `SIZE_WINDOWS` windows with no skill the hold-out's p passed at each level, the
levels falling from the largest `max_p` the toolbox admits to the smallest p the test reads."""

SIZED_LOSSES: Final = frozenset({"qlike", "pinball", "brier"})
"""The losses the windows `SIZES` counts are scored by."""

SIZED_ORIGINS: Final = (150, 250)
"""The fewest and the most scored origins those windows hold."""

SIZED_DEEPEST: Final = 5
"""Their deepest horizon, each of them forecasting every horizon from one to it."""

DECILES: Final = 10
"""How many groups of the forecast's rank the reliability table holds."""

ITERATIONS: Final = 100
"""The most Newton steps the logistic recalibration takes before it reports no fit."""

_NORMAL: Final = NormalDist()


@dataclass(frozen=True)
class Decile:
    """One tenth of a horizon's origins by the rank of its forecast: how many origins, their mean
    forecast, and their mean outcome — for a quantile, the share of them whose outcome fell under
    the forecast, which a calibrated forecast holds at τ."""

    origins: int
    forecast: float
    observed: float


@dataclass(frozen=True)
class Horizon:
    """One horizon's calibration: the origins it read; the mean of its identification function,
    the test's `z` and two-sided `p`, and its relative gap; the count of the rarer outcome, for a
    quantile or a probability; how many forecasts of a mean on positive or nonnegative support
    were at or below nought (`outside`), which sends the horizon to `y − f` (module docstring);
    why it was skipped, if it was; whether it rejected under Holm and whether it failed the
    reading; and the descriptive readings, never judged."""

    horizon: int
    origins: int
    mean: float
    z: float
    p: float
    gap: float
    rarer: int | None
    outside: int
    skipped: str | None
    rejected: bool
    failed: bool
    mincer_zarnowitz: tuple[float, float] | None
    reliability: tuple[Decile, ...]
    recalibration: tuple[float, float] | None


@dataclass(frozen=True)
class Calibration:
    """A forecast's calibration reading: each horizon's, whether it passed, and why."""

    horizons: tuple[Horizon, ...]
    passed: bool
    reason: str


def holm(p: Sequence[float], level: float) -> tuple[bool, ...]:
    """Which of the hypotheses whose p-values are `p` Holm's step-down rejects at `level`: in
    ascending order of p — ties in the order given — the `i`-th smallest of `m` is rejected while
    it and every smaller one is at most `level / (m − i + 1)`, and none after the first that is
    not. It bounds the chance of rejecting any true hypothesis at `level`, whatever their
    dependence."""
    order = sorted(range(len(p)), key=lambda i: p[i])
    rejected = [False] * len(p)
    for rank, i in enumerate(order):
        if p[i] > level / (len(p) - rank):
            break
        rejected[i] = True
    return tuple(rejected)


def holm_adjusted(p: Sequence[float], size: int) -> tuple[float, ...]:
    """Each of `p`, in the order given, adjusted for a family of `size` by Holm's step-down: the
    smallest level at which `holm` rejects it. The `i`-th smallest is multiplied by
    `size − i + 1`, held to at most one and to no less than the adjusted p of any smaller. A
    member of the family whose p is not among them counts as the largest, so none of these rises
    when its p comes in."""
    adjusted = [1.0] * len(p)
    running = 0.0
    for rank, i in enumerate(sorted(range(len(p)), key=lambda i: p[i])):
        running = max(running, min(1.0, (size - rank) * p[i]))
        adjusted[i] = running
    return tuple(adjusted)


def reading(
    outcomes: ArrayLike,
    forecasts: ArrayLike,
    horizons: Sequence[int],
    functional: FunctionalKind,
    support: Support,
    tau: float | None,
    lags: Sequence[int],
    min_p: float,
    max_gap: float,
) -> Calibration:
    """The calibration reading of `forecasts` of `outcomes` — scored origins by horizons, one
    column for each of `horizons` — reporting `functional` of a target of `support` (a quantile at
    level `tau`), each horizon's test read at the worst long-run factor over `lags`, judged under
    Holm at `min_p` with the relative gap held to `max_gap` (module docstring)."""
    y = np.asarray(outcomes, dtype=np.float64)
    f = np.asarray(forecasts, dtype=np.float64)
    if y.ndim != 2 or y.shape != f.shape or y.shape[1] != len(horizons) or not len(y):
        raise ValidationError(
            f"calibration reads origins by horizons: outcomes {y.shape} and forecasts {f.shape} "
            f"for horizons {list(horizons)}"
        )
    if not (np.isfinite(y).all() and np.isfinite(f).all()):
        raise ValidationError("calibration reads finite outcomes and forecasts only")
    if functional == "quantile" and (tau is None or not 0 < tau < 1):
        raise ValidationError(
            f"a quantile's calibration is read at a level inside (0, 1), not {tau}"
        )
    if not lags or min(lags) < 0:
        raise ValidationError(
            f"lags: {list(lags)} — calibration is read at one Newey–West lag at least, each "
            "nought or more"
        )
    read = [
        _horizon(h, y[:, at], f[:, at], functional, support, tau, tuple(lags))
        for at, h in enumerate(horizons)
    ]
    return judge(read, support, min_p, max_gap)


def judge(
    horizons: Sequence[Horizon], support: Support, min_p: float, max_gap: float
) -> Calibration:
    """The verdict on horizons already read of a target of `support`: Holm at `min_p` over those
    not skipped, each failing where it rejects and its relative gap exceeds `max_gap` (module
    docstring) — `reading`'s own judgement, which the same horizons may be put to at another
    level without being read again."""
    judged = [at for at, each in enumerate(horizons) if each.skipped is None]
    rejected = dict(zip(judged, holm([horizons[at].p for at in judged], min_p), strict=True))
    found = tuple(
        replace(
            each,
            rejected=rejected.get(at, False),
            failed=rejected.get(at, False) and each.gap > max_gap,
        )
        for at, each in enumerate(horizons)
    )
    return Calibration(found, *_verdict(found, support, min_p, max_gap))


def _horizon(
    h: int,
    y: Array,
    f: Array,
    functional: FunctionalKind,
    support: Support,
    tau: float | None,
    lags: tuple[int, ...],
) -> Horizon:
    """One horizon's test, before Holm has judged it beside the others."""
    n = len(y)
    rarer: int | None = None
    skipped: str | None = None
    if functional != "mean":
        happened = int(np.count_nonzero(y < f if functional == "quantile" else y == 1.0))
        rarer = min(happened, n - happened)
        if rarer < EVENT_FLOOR:
            outcome = "hits and misses" if functional == "quantile" else "events and non-events"
            skipped = (
                f"horizon {h}: {rarer} of the rarer of its {outcome}, under the floor of "
                f"{EVENT_FLOOR}"
            )
    mz = None if functional == "quantile" else mincer_zarnowitz(y, f)
    deciles = reliability(y, f, functional)
    slope = recalibration(y, f) if functional == "probability" else None
    outside = int(np.count_nonzero(f <= 0)) if functional == "mean" and support != "real" else 0
    read_as: Support = "real" if outside else support
    v = identification(functional, read_as, y, f, tau).tolist()
    centre = mean(v)
    spread = variances_of_means(v, (n,), lags)[0]
    z = centre / sqrt(spread) if spread > 0 else (copysign(inf, centre) if centre else 0.0)
    scale = _scale(y, functional, read_as, tau)
    gap = abs(centre) / scale if scale > 0 else (inf if centre else 0.0)
    p = erfc(abs(z) / sqrt(2))
    return Horizon(
        h, n, centre, z, p, gap, rarer, outside, skipped, False, False, mz, deciles, slope
    )


def _scale(y: Array, functional: FunctionalKind, support: Support, tau: float | None) -> float:
    """What a horizon's relative gap is the mean of its identification function over."""
    if functional == "quantile":
        assert tau is not None
        return min(tau, 1.0 - tau)
    if functional == "probability":
        rate = mean(y.tolist())
        return min(rate, 1.0 - rate)
    return mean(np.abs(y).tolist()) if support == "real" else 1.0


def _verdict(
    horizons: tuple[Horizon, ...], support: Support, min_p: float, max_gap: float
) -> tuple[bool, str]:
    """Whether the reading passed, and why, in words a planner reads: the horizons that failed,
    or that none did, and then each horizon skipped or read by `y − f`."""
    noted = [
        each.skipped
        if each.skipped is not None
        else (
            f"horizon {each.horizon}: {each.outside} forecast(s) at or below nought of a mean on "
            f"{support} support, so read by y − f over the mean absolute outcome"
        )
        for each in horizons
        if each.skipped is not None or each.outside
    ]
    failed = [
        f"horizon {each.horizon}: rejected under Holm at {min_p} (p {each.p:.3g}) with a "
        f"relative gap of {each.gap:.3g}, above {max_gap}"
        for each in horizons
        if each.failed
    ]
    if failed:
        return False, "; ".join([*failed, *noted])
    if all(each.skipped is not None for each in horizons):
        return False, (
            "every horizon was skipped, and a reading that judged nothing does not pass: "
            + "; ".join(noted)
        )
    found = (
        f"no horizon's calibration was rejected under Holm at {min_p} with a relative gap above "
        f"{max_gap}"
    )
    return True, "; ".join([found, *noted])


# --- the readings reported and never judged -------------------------------------------------


def mincer_zarnowitz(outcomes: ArrayLike, forecasts: ArrayLike) -> tuple[float, float] | None:
    """The intercept and slope of the least-squares regression of the outcomes on the forecasts,
    in levels — nought and one for a calibrated mean or probability forecast — or `None` where
    the forecast does not vary."""
    y = np.asarray(outcomes, dtype=np.float64)
    f = np.asarray(forecasts, dtype=np.float64)
    deviations = f - f.mean()
    spread = float(deviations @ deviations)
    if spread == 0.0:
        return None
    slope = float(deviations @ (y - y.mean())) / spread
    return float(y.mean()) - slope * float(f.mean()), slope


def reliability(
    outcomes: ArrayLike, forecasts: ArrayLike, functional: FunctionalKind
) -> tuple[Decile, ...]:
    """The forecasts' reliability: the origins in `DECILES` groups of the forecast's rank, ties in
    origin order, each group's mean forecast beside its mean outcome — or its share of outcomes
    under the forecast, for a quantile. A group holds a tenth of the origins, to one, and a window
    of fewer than ten origins holds as many groups as origins."""
    y = np.asarray(outcomes, dtype=np.float64)
    f = np.asarray(forecasts, dtype=np.float64)
    observed = (y < f).astype(np.float64) if functional == "quantile" else y
    groups = np.array_split(np.argsort(f, kind="stable"), DECILES)
    return tuple(
        Decile(len(group), float(f[group].mean()), float(observed[group].mean()))
        for group in groups
        if len(group)
    )


def recalibration(outcomes: ArrayLike, probabilities: ArrayLike) -> tuple[float, float] | None:
    """The intercept and slope of the logistic regression of a binary outcome on the forecast's
    log-odds, by iteratively reweighted least squares from the calibrated point, nought and one:
    a slope under one says the forecasts are too extreme, over one too timid. `None` where a
    forecast is not inside `(0, 1)` — it has no log-odds — or where the log-odds do not vary, and
    where no fit exists: the Newton steps do not settle within `ITERATIONS`, or one cannot be
    solved for, as when the log-odds separate the events from the non-events."""
    y = np.asarray(outcomes, dtype=np.float64)
    p = np.asarray(probabilities, dtype=np.float64)
    if not bool(((p > 0) & (p < 1)).all()):
        return None
    odds = np.log(p / (1 - p))
    if float(odds.max()) == float(odds.min()):
        return None
    design = np.column_stack([np.ones(len(p)), odds])
    coefficients = np.asarray([0.0, 1.0])
    with np.errstate(over="ignore", invalid="ignore"):
        for _ in range(ITERATIONS):
            fitted = 1 / (1 + np.exp(-(design @ coefficients)))
            weights = fitted * (1 - fitted)
            try:
                step = np.linalg.solve(
                    design.T @ (design * weights[:, None]), design.T @ (y - fitted)
                )
            except np.linalg.LinAlgError:
                return None
            coefficients = coefficients + step
            if float(np.abs(step).max()) < 1e-10:
                return float(coefficients[0]), float(coefficients[1])
    return None


# --- the hold-out ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    """One entry of a hold-out's ladder, with the variance ratio it was widened by: a Newey–West
    p at one lag, its error read at the largest of the Bartlett factor there and the two
    persistence readings, each a long-run variance over the variance; or a bootstrap p at one
    block, its resampled deviations widened by the root of the long-run variance over the
    variance the stationary bootstrap's draws at that block carry (`reality.persistence`). The
    ratio is recorded for both, never its root, so that the two kinds are in one unit."""

    kind: Literal["lag", "block"]
    length: int
    factor: float
    p: float


@dataclass(frozen=True)
class HoldOut:
    """A hold-out's skill, the error it reads at the first lag — the bootstrap's subject is its
    skill over that error — every entry of its ladder, and its p, the largest of them."""

    skill: float
    error: float
    entries: tuple[Entry, ...]
    p: float


def holdout(
    atom: ArrayLike,
    grid: Layout,
    lags: Sequence[int],
    blocks: Sequence[int],
    seed: int,
    resamples: int = RESAMPLES,
) -> HoldOut:
    """The p a hold-out's skill is judged by, from its atom `z` — one finite value per scored
    origin, in order, the mean over its horizons of its loss differentials over their baseline's
    window loss, and never the linearised atom a deflation resamples — laid out in folds by
    `grid`: the largest of a Newey–West p at each of `lags` and a bootstrap p at each of
    `blocks`, the bootstrap's draws seeded by `seed` and the block, so that each block's draws
    are its own (module docstring). The skill is the atom's weighted mean, and the influence the
    test reads is the atom less it.

    A lag below nought is refused, and so is a block below one, as the reality check refuses
    one; a block beyond a quarter of the origins is drawn at a quarter, or at one where the
    origins are fewer than four. A bootstrap p is never under `1 / (resamples + 1)`,
    `MIN_ATTAINABLE_P` at the default, so neither is the hold-out's: a level under it passes
    nothing.
    An atom that does not vary has no error, judges nothing and reads a p of one at every entry.
    """
    a = np.asarray(atom, dtype=np.float64)
    if a.ndim != 1 or len(a) != len(grid.folds) or not lags or not blocks:
        raise ValidationError(
            f"a hold-out reads one atom per origin of its grid ({len(grid.folds)}), at a lag and a "
            f"block at least: an atom of shape {a.shape}, lags {list(lags)}, blocks {list(blocks)}"
        )
    if not np.isfinite(a).all():
        raise ValidationError("a hold-out reads a finite atom at every origin")
    if min(lags) < 0 or min(blocks) < 1:
        raise ValidationError(
            f"a hold-out reads lags of nought or more and blocks of one or more, not lags "
            f"{list(lags)} and blocks {list(blocks)}"
        )
    row = a[None, None, :]
    first = replace(grid, lags=(lags[0],))
    estimate, whole = measure("skill", row, None, first)
    skill, error = float(estimate[0]), float(whole[0])
    influence = (a - skill).tolist()
    spread = variance(influence)
    if spread == 0.0 or not error > 0:
        entries = [Entry("lag", lag, 1.0, 1.0) for lag in lags] + [
            Entry("block", _held(block, len(a)), 1.0, 1.0) for block in blocks
        ]
        return HoldOut(skill, error, tuple(entries), 1.0)
    flat_top, model = (float(each) for each in long_run_readings(a - skill))
    inverse = float(np.sum(1.0 / np.asarray(grid.counts, dtype=np.float64)))
    found: list[Entry] = []
    for lag in lags:
        factor = max(long_run_factor(influence, (lag,)), flat_top, model)
        widened = sqrt(spread * factor * inverse) / len(grid.counts)
        found.append(Entry("lag", lag, factor, 1.0 - _NORMAL.cdf(skill / widened)))
    t = skill / error
    plugin = float(PLUGINS["skill"](row, None, first)[0])
    for block in blocks:
        length = _held(block, len(a))
        rng = np.random.default_rng((seed, length))
        drawn = np.stack([stationary(rng, len(a), length) for _ in range(resamples)])
        estimates, errors = measure("skill", a[drawn][:, None, :], None, first)
        held = persistence("skill", row, None, length)
        deviations = held.widened((estimates - plugin)[:, None], drawn)[:, 0]
        read = errors > 0
        drawn_t = np.where(read, deviations / np.where(read, errors, 1.0), -inf)
        p = (1 + int(np.count_nonzero(drawn_t >= t))) / (resamples + 1)
        found.append(Entry("block", length, held.common_widen**2, p))
    return HoldOut(skill, error, tuple(found), max(entry.p for entry in found))


def size_at(level: float) -> tuple[float, int]:
    """The row of `SIZES` a level is read off: the smallest level measured that is not under it,
    so what it says passed is no less than passed at the level itself."""
    return min(row for row in SIZES if row[0] >= level)


def sized(loss: str, origins: int, deepest: int) -> bool:
    """Whether a hold-out of this loss, this many scored origins and this deepest horizon is of a
    kind the windows `SIZES` counts are: elsewhere what it says passed was measured on other
    windows than the one judged."""
    fewest, most = SIZED_ORIGINS
    return loss in SIZED_LOSSES and fewest <= origins <= most and deepest <= SIZED_DEEPEST


def _held(block: int, origins: int) -> int:
    """`block` held to at most a quarter of the origins, and to at least one."""
    return max(1, min(block, origins // 4))
