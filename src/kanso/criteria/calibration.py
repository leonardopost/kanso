"""A forecast's calibration reading: the arithmetic on arrays that a forecast gate reads, over
the scored origins of one window.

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
factor of `V` at the one lag the caller declares (`quantities.long_run_factor`), and
`p = erfc(abs(z) / √2)`. One lag, and never the worst over a ladder of them: rejection here fails
the forecaster, so the lag most favourable to the subject would be the one least likely to
reject it, which is the reverse of reading the worst p of a claim of skill; a lag the caller
declares beforehand reads neither way. Holm's step-down is applied across the horizons at
`min_p`, and the reading fails where some horizon rejects under it *and* its relative gap
exceeds `max_gap`: a miscalibration must be both significant and material. So the rate of
failing a calibrated forecaster is bounded near `min_p` as far as the Newey–West test at that
lag holds its size under the persistence `V` shows, and `max_gap` is what the power against a
miscalibration is traded for. Measured in December 2026 at 3,265 origins over horizons one to
five, read at lag ten, on targets read off a latent AR(1) at 0.9 through sums over each horizon
so that an origin's horizons overlap the next origins': a forecaster that knows today's latent,
whose `V` overlaps and persists no further, failed 2.6%, 4.9% and 3.8% of 1,000 windows at
`min_p` 0.05 — a mean of a positive target, a five per cent quantile, a probability — and 0.6%,
1.5% and 1.7% at 0.01, with `max_gap` nought; one calibrated only on average, whose `V` persists
as the latent does, failed 3.0% to 5.5% of 400 at 0.05 with the latent at 0.5, and 7.2% to 11.3%
at 0.9, past what a Bartlett window at lag ten recovers. Miscalibrated by a relative gap of 0.2
under a `max_gap` of 0.1, the three passed 0%, 47% and 5% of 400 windows: a five per cent
quantile's `V` is an indicator of a rare outcome, and a fifth of five per cent moves its mean by a
hundredth over a spread of 0.24.

A mean on positive support is identified by `y/f − 1`, not by the log of `y/f`: the log of a
calibrated mean forecast is biased low by Jensen's inequality — `E[ln y − ln f] = −Var(ln y)/2`
where `y` is lognormal — so a log-scale test refuses every calibrated forecaster once the sample
is large enough. A forecast at or below nought of a mean on positive support identifies no mean,
since such a mean is above nought, and its horizon fails, naming how many there were.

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
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from math import copysign, erfc, inf, sqrt
from typing import TYPE_CHECKING, Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

from kanso.criteria.quantities import mean, variances_of_means
from kanso.errors import ValidationError
from kanso.forecast.losses import identification

if TYPE_CHECKING:
    from kanso.schemas.forecast import FunctionalKind, Support

__all__ = [
    "EVENT_FLOOR",
    "Calibration",
    "Decile",
    "Horizon",
    "holm",
    "mincer_zarnowitz",
    "reading",
    "recalibration",
    "reliability",
]

Array = NDArray[np.float64]

EVENT_FLOOR: Final = 15
"""The fewest of the rarer outcome — hits or misses for a quantile, events or non-events for a
probability — a horizon's calibration is judged on (module docstring)."""

DECILES: Final = 10
"""How many groups of the forecast's rank the reliability table holds."""

ITERATIONS: Final = 100
"""The most Newton steps the logistic recalibration takes before it reports no fit."""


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
    the test's `z` and two-sided `p`, and its relative gap — each `None` where the forecasts leave
    the identification's domain (`outside` of them); the count of the rarer outcome, for a
    quantile or a probability; why it was skipped, if it was; whether it rejected under Holm and
    whether it failed the reading; and the descriptive readings, never judged."""

    horizon: int
    origins: int
    mean: float | None
    z: float | None
    p: float | None
    gap: float | None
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


def reading(
    outcomes: ArrayLike,
    forecasts: ArrayLike,
    horizons: Sequence[int],
    functional: FunctionalKind,
    support: Support,
    tau: float | None,
    lag: int,
    min_p: float,
    max_gap: float,
) -> Calibration:
    """The calibration reading of `forecasts` of `outcomes` — scored origins by horizons, one
    column for each of `horizons` — reporting `functional` of a target of `support` (a quantile at
    level `tau`), each horizon's test read at the long-run factor's `lag`, judged under Holm at
    `min_p` with the relative gap held to `max_gap` (module docstring)."""
    y = np.asarray(outcomes, dtype=np.float64)
    f = np.asarray(forecasts, dtype=np.float64)
    if y.ndim != 2 or y.shape != f.shape or y.shape[1] != len(horizons) or not len(y):
        raise ValidationError(
            f"calibration reads origins by horizons: outcomes {y.shape} and forecasts {f.shape} "
            f"for horizons {list(horizons)}"
        )
    if not (np.isfinite(y).all() and np.isfinite(f).all()):
        raise ValidationError("calibration reads finite outcomes and forecasts only")
    read = [
        _horizon(h, y[:, at], f[:, at], functional, support, tau, lag)
        for at, h in enumerate(horizons)
    ]
    judged = [at for at, each in enumerate(read) if each.skipped is None and not each.outside]
    rejected = dict(zip(judged, holm([_p(read[at]) for at in judged], min_p), strict=True))
    found = tuple(
        replace(
            each,
            rejected=rejected.get(at, False),
            failed=bool(each.outside) or (rejected.get(at, False) and _gap(each) > max_gap),
        )
        for at, each in enumerate(read)
    )
    return Calibration(found, *_verdict(found, min_p, max_gap))


def _p(horizon: Horizon) -> float:
    assert horizon.p is not None
    return horizon.p


def _gap(horizon: Horizon) -> float:
    assert horizon.gap is not None
    return horizon.gap


def _horizon(
    h: int,
    y: Array,
    f: Array,
    functional: FunctionalKind,
    support: Support,
    tau: float | None,
    lag: int,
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
    if outside:
        return Horizon(
            h, n, None, None, None, None, rarer, outside, skipped, False, True, mz, deciles, slope
        )
    v = identification(functional, support, y, f, tau).tolist()
    centre = mean(v)
    spread = variances_of_means(v, (n,), (lag,))[0]
    z = centre / sqrt(spread) if spread > 0 else (copysign(inf, centre) if centre else 0.0)
    scale = _scale(y, functional, support, tau)
    gap = abs(centre) / scale if scale > 0 else (inf if centre else 0.0)
    p = erfc(abs(z) / sqrt(2))
    return Horizon(h, n, centre, z, p, gap, rarer, 0, skipped, False, False, mz, deciles, slope)


def _scale(y: Array, functional: FunctionalKind, support: Support, tau: float | None) -> float:
    """What a horizon's relative gap is the mean of its identification function over."""
    if functional == "quantile":
        assert tau is not None
        return min(tau, 1.0 - tau)
    if functional == "probability":
        rate = mean(y.tolist())
        return min(rate, 1.0 - rate)
    return mean(np.abs(y).tolist()) if support == "real" else 1.0


def _verdict(horizons: tuple[Horizon, ...], min_p: float, max_gap: float) -> tuple[bool, str]:
    """Whether the reading passed, and why, in words a planner reads."""
    skipped = [each.skipped for each in horizons if each.skipped is not None]
    failed = [each for each in horizons if each.failed]
    if failed:
        return False, "; ".join(_failure(each, min_p, max_gap) for each in failed)
    if len(skipped) == len(horizons):
        return False, (
            "every horizon was skipped, and a reading that judged nothing does not pass: "
            + "; ".join(skipped)
        )
    found = (
        f"no horizon's calibration was rejected under Holm at {min_p} with a relative gap above "
        f"{max_gap}"
    )
    return True, "; ".join([found, *skipped])


def _failure(horizon: Horizon, min_p: float, max_gap: float) -> str:
    if horizon.outside:
        return (
            f"horizon {horizon.horizon}: {horizon.outside} forecast(s) at or below zero, which "
            "identify no mean of a target on positive support"
        )
    return (
        f"horizon {horizon.horizon}: rejected under Holm at {min_p} (p {horizon.p:.3g}) with a "
        f"relative gap of {horizon.gap:.3g}, above {max_gap}"
    )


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
