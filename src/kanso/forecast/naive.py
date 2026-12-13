"""The naive library: the same-information forecasters every forecast is scored against, and the
rule that picks the strongest of them after the fact.

A forecaster's skill is the share of a baseline's loss it removes, so the baseline decides what
counts as skill. It is never a naive a model or an operator names. It is the strongest member of
this library on the window being read, chosen per horizon after the fact under the objective's
own weights, and every member holds the information a forecaster holds at its decision instant —
today's partial proxy of the target among it — so a forecaster earns nothing a naive with that
information would have had. The library is a framework catalogue, like the quantity catalogue:
one file per member in `library/naive/`, its arithmetic here and nowhere else.

**What a member reads.** Each declares it (`kanso.schemas.forecast.NaiveItem.reads`):

* *history* — the target's realised values known at `τ_t`. For a daily target, whose outcome at
  `h` is session `t+h`'s value of one daily series (`kanso.forecast.targets.daily`), these are
  the values of the sessions up to `t−1`, the same series at every horizon. For any other target —
  a `through` sum, a path event, a signal, a return from the decision price — they are the
  outcomes `y_{s,h}` with `s + h ≤ t − 1`, a series per horizon. Either way an undefined value —
  a session with no bar, or an outcome that reads one — is no value: a member reads the known
  values that are defined, so "the last `w`" reaches back past a missing session.
* *partial* — today's same-information proxy of the target, where its quantity has one.
* *scale* — `σ̂_t`, and the realised variance it is built from (`kanso.forecast.targets.scale`).

**The members**, by id, each forecasting at origin `t` and horizon `h` (`w` the window):

* `zero` — a mean of a real target: 0.
* `expanding_mean`, `trailing_mean_{5,22,66,250}` — a mean or a probability: the mean of all
  history, or of the last `w`.
* `last_value` — a mean of a daily target: the last history value.
* `partial_mean_{5,22}` — a mean: the mean of the last `w − 1` history values and today's partial.
* `ewma_{94,97}` — a mean: `λ·ewma_{t−1} + (1 − λ)·partial_t`, `ewma` run over the history from its
  first value, or `ewma_{t−1}` where the quantity has no partial.
* `expanding_quantile`, `trailing_quantile_{250,500}` — a τ-quantile: the empirical τ-quantile of
  all history, or of the last `w`.
* `scaled_quantile_{250,500}` — a τ-quantile: `σ̂_t · Q_τ{y_{o,h} / σ̂_o}` over the last `w`
  origins `o` known at `τ_t`, each outcome over the scale of the origin that would have forecast
  it.
* `ewma_scaled_quantile` — a τ-quantile: `√e_t · Q_τ{y_{o,h} / √e_o}` over every known origin,
  `e` the `ewma_94` arithmetic on `σ̂`'s realised variance and its partial.
* `trailing_rate_250` — a probability: the event share over origins `s ∈ [t − 250, t − h − 1]`
  whose outcome is known, with at least 50 known.
* `bucketed_rate_10` — a probability: the event share among known origins whose `σ̂_s` lies in
  `σ̂_t`'s decile of the known `σ̂_s`.
* `reflection_gauss` — a probability of a path event: `2Φ(ln(1 − thr) / (σ̂_t √h))` for a fall,
  `2Φ(−ln(1 + thr) / (σ̂_t √h))` for a rise.
* `reflection_empirical` — a probability of a path event: the share of the last 500 known
  standardised excursions `ln(min L / X_o) / (σ̂_o √h)` at or below `ln(1 − thr) / (σ̂_t √h)`; a
  rise mirrors it with `max H`, at or above.

A windowed member is defined once its window is full, an expanding one once it has a value, and a
member that reads the partial or the scale only where today's is defined; a scaled member reads
only the origins whose `σ̂` is defined and above zero. Quantiles are `np.quantile(...,
method="linear")`; deciles are cut at the nine linear quantiles of the known `σ̂_s`, a value on a
cut falling in the lower decile.

**Through targets.** Where a `through` target's value is the sum of a daily series' values —
realised variance, a log return from the origin's close: the quantities the catalogue declares
`additive`, read from no decision instant (`kanso.forecast.targets.daily`) — the partial and EWMA
members read that series and forecast `h ×` their day-level forecast. Any other `through` target
they do not serve.

**Inside every domain.** Every rate member — the means as probabilities, `trailing_rate_250`,
`bucketed_rate_10` — emits `(events + ½) / (count + 1)`, never 0 or 1, and the reflection members
are clipped into `[1/(2(n+1)), 1 − 1/(2(n+1))]`, the range a rate smoothed over their `n` = 500
counts spans, so every probability member lies inside `(0, 1)` under the log loss as under
Brier's. Unsmoothed, a rate of a rare event is 0 on a calm stretch, where the log loss cannot
score it, and a member the strongest would have been is lost to it.

**Causal by construction.** A member's forecast at `t` reads history known by `τ_t`, today's
partial and `σ̂_t` and nothing else, so over a panel cut at `τ_t` it is the same as over the whole
(a property test holds every member to it). `NAIVE_HISTORY + h` sessions before an origin, none of
them missing, define every member there at horizon `h`, and one fewer leaves the slowest
undefined: the library's longest window is 500 known values of origins whose `σ̂` is defined;
`σ̂` is first defined at the panel's sixth session, once four completed realised variances precede
it and the first session, whose variance has no previous close for its gap, is not among them;
and an outcome takes `h` sessions to become known.

**Structural and scored eligibility.** `offered` is what a member's file admits of a target — its
functional, support, quantity and shape, and a partial where it needs one — the same set on any
window, since it reads nothing of one. `eligibility` is what a window admits: a member is
eligible at `h` only where it is defined, finite and inside the objective's loss domain at every
scored origin, and a member that is not is listed with the reason.

**The strongest naive, after the fact.** For each horizon, `strongest` picks
`k*_h = argmin_k Σ_{t∈T} w_t L(y_{t,h}, n^k_{t,h})` over the eligible members, `w_t` the
objective's own weight on origin `t`, ties going to catalogue order, and `c_h`, that least
weighted loss, is the normaliser a skill is read in units of. Because the selection weighs origins
exactly as the objective does, a forecaster that copies any member scores at most zero, on any
folds; chosen by unweighted means instead, a copy of a member the selection passed over could
score above zero where folds hold unequal numbers of origins. Each weighted loss is summed with
`math.fsum`, correctly rounded whatever the order of the terms.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import TYPE_CHECKING, Final, Literal

import numpy as np
from numpy.typing import NDArray

from kanso.errors import ValidationError
from kanso.forecast import targets
from kanso.forecast.losses import LOSSES
from kanso.forecast.targets import Bars, Outcomes, Target

if TYPE_CHECKING:
    from kanso.schemas.forecast import NaiveItem

Array = NDArray[np.float64]
Ints = NDArray[np.int64]
Shape = Literal["day", "sum", "outcome"]
Member = Callable[["NaiveItem", "Inputs"], Array]

LIBRARY: Final = Path(__file__).resolve().parent / "library" / "naive"
"""One YAML file per member, named by its id."""

NAIVE_HISTORY: Final = 505
"""With the `h` sessions an outcome takes to become known, the sessions before an origin that
define every member there at horizon `h`, and no fewer do: the library's longest window, 500
known values of origins whose `σ̂` is defined, behind the five sessions before `σ̂` is first
defined — the four completed realised variances it averages, and the first session, which has no
previous close for its gap and so no variance. A reference is struck only on a window with
`NAIVE_HISTORY + h_m` sessions before it (`kanso.forecast.reference.build`)."""


@dataclass(frozen=True, eq=False)
class Inputs:
    """Everything the library reads, indexed by session: the resolved `target`; its outcomes `y`,
    sessions × horizons; its daily series `day`, for a daily target; today's `partial`, for a
    quantity with one; the scale `sigma`, `σ̂_t`; the realised variance `σ̂` is built from,
    `variance`, and its partial at each decision, `variance_partial`; and a path event's
    `excursion`, sessions × horizons."""

    target: Target
    y: Array
    day: Array | None
    partial: Array | None
    sigma: Array
    variance: Array
    variance_partial: Array
    excursion: Array | None

    @property
    def shape(self) -> Shape:
        """Whether the target is daily, a sum of a daily series, or neither."""
        return shape(self.target)


@dataclass(frozen=True, eq=False)
class Strongest:
    """The strongest eligible member at each horizon and what the window made of every member.

    `members[j]` is `k*_h` at the `j`-th horizon and `normaliser[j]` its weighted loss `c_h`,
    `None` and NaN where no member is eligible; `losses[id][j]` is each member's weighted loss
    there, `None` where it is not eligible, and `reasons[id][j]` why not, `None` where it is.
    """

    members: tuple[str | None, ...]
    normaliser: tuple[float, ...]
    losses: Mapping[str, tuple[float | None, ...]]
    reasons: Mapping[str, tuple[str | None, ...]]


@dataclass(frozen=True)
class _Known:
    """A realised series in the order its values became known: `origins` the session of each
    defined value, ascending, `values` the values, and `counts[t]` how many were known at origin
    `t`'s decision instant."""

    origins: Ints
    values: Array
    counts: Ints


@cache
def catalogue() -> dict[str, NaiveItem]:
    """Every shipped member, by id, in id order: the catalogue order ties go to."""
    from kanso.schemas import parse_yaml
    from kanso.schemas.forecast import NaiveItem

    items: dict[str, NaiveItem] = {}
    for path in sorted(LIBRARY.glob("*.yaml")):
        item = parse_yaml(NaiveItem, path.read_text(encoding="utf-8"), path.name)
        if item.id != path.stem:
            raise ValidationError(f"{path.name}: declares id {item.id!r}, so it is misfiled")
        items[item.id] = item
    return items


def shape(target: Target) -> Shape:
    """`day` where each outcome is one session's value of a daily series, `sum` where it is the
    sum of those values over the sessions ahead, `outcome` otherwise."""
    if not targets.daily(target):
        return "outcome"
    return "sum" if target.params.get("span") == "through" else "day"


def refusal(item: NaiveItem, target: Target) -> str | None:
    """Why `item`'s file does not admit `target`, or `None` where it does."""
    if target.functional not in item.functionals:
        return f"forecasts a {' or a '.join(item.functionals)}, not a {target.functional}"
    if target.support not in item.supports:
        return f"forecasts a {', '.join(item.supports)} target, not a {target.support} one"
    if item.quantities and target.quantity not in item.quantities:
        return f"reads only a {' or a '.join(item.quantities)} target, not a {target.quantity}"
    form = shape(target)
    if item.day_only and form != "day":
        return (
            f"reads a daily target's last value, and {target.quantity}'s outcome at a horizon "
            "is not one session's value"
        )
    if "partial" in item.reads:
        if target.params.get("span") == "through" and form != "sum":
            return f"{target.quantity}'s through value is not the sum of its day values"
        if not item.partial_optional and not targets.catalogue()[target.quantity].partial:
            return f"{target.quantity} has no partial at the decision instant"
    return None


def offered(target: Target) -> tuple[str, ...]:
    """The members whose files admit `target`, in catalogue order: what a forecaster is told."""
    return tuple(name for name, item in catalogue().items() if refusal(item, target) is None)


def refusals(target: Target) -> dict[str, str]:
    """Every member whose file does not admit `target`, with the reason."""
    found = {name: refusal(item, target) for name, item in catalogue().items()}
    return {name: reason for name, reason in found.items() if reason is not None}


def inputs(target: Target, bars: Bars, outcomes: Outcomes) -> Inputs:
    """What the library reads of `target` over `bars`, its outcomes already computed."""
    variance, variance_partial = targets.scale_variance(bars)
    excursion = targets.excursion(target, bars).y if target.quantity == "path_event" else None
    return Inputs(
        target=target,
        y=outcomes.y,
        day=targets.day_values(target, bars) if targets.daily(target) else None,
        partial=outcomes.partial,
        sigma=targets.scale(bars),
        variance=variance,
        variance_partial=variance_partial,
        excursion=excursion,
    )


def forecasts(read: Inputs, items: Sequence[NaiveItem] | None = None) -> dict[str, Array]:
    """Every member's forecast whose file admits the target, sessions × horizons, NaN where it is
    not defined, in the order given: the catalogue's unless `items` names others."""
    found: dict[str, Array] = {}
    for item in catalogue().values() if items is None else items:
        if refusal(item, read.target) is None:
            arithmetic: Member = getattr(sys.modules[__name__], item.impl.rsplit(".", 1)[1])
            found[item.id] = arithmetic(item, read)
    return found


def eligibility(
    naives: Mapping[str, NDArray[np.floating]],
    scored: NDArray[np.bool_],
    loss: str,
    days: Sequence[date],
) -> dict[str, tuple[str | None, ...]]:
    """Why each member is not eligible at each horizon — undefined, not finite or outside
    `loss`'s domain at some scored origin — or `None` where it is."""
    rule = LOSSES[loss]
    found: dict[str, tuple[str | None, ...]] = {}
    origins = np.flatnonzero(scored)
    for name, values in naives.items():
        reasons: list[str | None] = []
        for column in range(values.shape[1]):
            forecast = values[origins, column].astype(np.float64)
            outside = ~rule.inside(forecast)
            if not outside.any():
                reasons.append(None)
                continue
            first = days[int(origins[np.argmax(outside)])]
            undefined = np.isnan(forecast)
            what = (
                "undefined"
                if undefined[outside].all()
                else f"not finite or outside the {loss} loss's domain, {rule.domain},"
            )
            count = int(outside.sum())
            reasons.append(f"{what} at {count} of {len(origins)} scored origins, the first {first}")
        found[name] = tuple(reasons)
    return found


def strongest(
    y: Array,
    naives: Mapping[str, NDArray[np.floating]],
    scored: NDArray[np.bool_],
    weights: Array,
    loss: str,
    tau: float | None,
    days: Sequence[date],
) -> Strongest:
    """The eligible member of least weighted loss at each horizon, ties to the first in the
    order `naives` lists them; a horizon no member is eligible at has none, and `c_h` NaN.

    A scored outcome the loss cannot score raises `ValueError`: it is the caller's to refuse
    first, as `kanso.forecast.reference.build` does by name (`targets.check_outcomes`), so no
    hypothesis reaches it."""
    rule = LOSSES[loss]
    reasons = eligibility(naives, scored, loss, days)
    origins = np.flatnonzero(scored)
    weight = weights[origins]
    losses: dict[str, list[float | None]] = {name: [] for name in naives}
    members: list[str | None] = []
    normaliser: list[float] = []
    for column in range(y.shape[1]):
        best: str | None = None
        least = math.inf
        for name, values in naives.items():
            if reasons[name][column] is not None:
                losses[name].append(None)
                continue
            scores = rule(y[origins, column], values[origins, column].astype(np.float64), tau)
            if not np.isfinite(scores).all():
                raise ValueError(f"{name}: a scored outcome its loss cannot score")
            total = math.fsum((weight * scores).tolist())
            losses[name].append(total)
            if total < least:
                best, least = name, total
        members.append(best)
        normaliser.append(math.nan if best is None else least)
    return Strongest(
        members=tuple(members),
        normaliser=tuple(normaliser),
        losses={name: tuple(values) for name, values in losses.items()},
        reasons=reasons,
    )


def smoothed(events: Array, count: Array) -> Array:
    """`(events + ½) / (count + 1)`: a rate that is never 0 or 1."""
    return (events + 0.5) / (count + 1.0)


def zero(item: NaiveItem, read: Inputs) -> Array:
    """0 at every origin: no drift."""
    return np.zeros(read.y.shape)


def expanding_mean(item: NaiveItem, read: Inputs) -> Array:
    """The mean of all history, or as a probability its smoothed event share."""
    return _columns(read, lambda column: _mean(read, _history(read, column), None))


def trailing_mean(item: NaiveItem, read: Inputs) -> Array:
    """The mean of the last `window` history values, or their smoothed event share."""
    return _columns(read, lambda column: _mean(read, _history(read, column), item.window))


def last_value(item: NaiveItem, read: Inputs) -> Array:
    """The last history value of a daily target."""
    known = _history(read, 0)
    found = np.full(len(known.counts), np.nan)
    held = known.counts >= 1
    found[held] = known.values[known.counts[held] - 1]
    return _columns(read, lambda column: found)


def partial_mean(item: NaiveItem, read: Inputs) -> Array:
    """The mean of the last `window − 1` history values and today's partial."""
    window = _window(item)

    def level(known: _Known, partial: Array | None) -> Array:
        assert partial is not None
        sums = _sums(known)
        held = known.counts >= window - 1
        found = np.full(len(known.counts), np.nan)
        counts = known.counts[held]
        found[held] = (sums[counts] - sums[counts - (window - 1)] + partial[held]) / window
        return found

    return _levels(read, level)


def ewma(item: NaiveItem, read: Inputs) -> Array:
    """`λ·ewma_{t−1} + (1 − λ)·partial_t`, or `ewma_{t−1}` for a quantity with no partial."""
    decay = float(item.params["decay"])
    return _levels(read, lambda known, partial: _ewma(known, partial, decay))


def expanding_quantile(item: NaiveItem, read: Inputs) -> Array:
    """The empirical τ-quantile of all history."""
    tau = _tau(read)
    return _columns(read, lambda column: _quantiles(_history(read, column), None, tau))


def trailing_quantile(item: NaiveItem, read: Inputs) -> Array:
    """The empirical τ-quantile of the last `window` history values."""
    tau = _tau(read)
    return _columns(read, lambda column: _quantiles(_history(read, column), item.window, tau))


def scaled_quantile(item: NaiveItem, read: Inputs) -> Array:
    """`σ̂_t · Q_τ{y_{o,h} / σ̂_o}` over the last `window` origins known at `τ_t`: each outcome
    over the scale of the origin that would have forecast it."""
    tau = _tau(read)
    scale = np.where(read.sigma > 0, read.sigma, np.nan)

    def column(index: int) -> Array:
        h = read.target.horizons[index]
        standard = _known(_over(read.y[:, index], scale), h)
        return scale * _quantiles(standard, item.window, tau)

    return _columns(read, column)


def ewma_scaled_quantile(item: NaiveItem, read: Inputs) -> Array:
    """`√e_t · Q_τ{y_{o,h} / √e_o}` over every known origin, `e` the exponentially weighted
    realised variance, updated with today's partial."""
    tau = _tau(read)
    level = _ewma(_known(read.variance, 0), read.variance_partial, float(item.params["decay"]))
    scale = np.sqrt(np.where(level > 0, level, np.nan))

    def column(index: int) -> Array:
        h = read.target.horizons[index]
        return scale * _quantiles(_known(_over(read.y[:, index], scale), h), None, tau)

    return _columns(read, column)


def trailing_rate(item: NaiveItem, read: Inputs) -> Array:
    """The smoothed event share over origins `s ∈ [t − window, t − h − 1]` whose outcome is
    known, defined where at least `minimum` are."""
    window, minimum = _window(item), int(item.params["minimum"])

    def column(index: int) -> Array:
        known = _history(read, index)
        sums = _sums(known)
        first = np.searchsorted(known.origins, np.arange(len(known.counts)) - window, side="left")
        last = np.maximum(known.counts, first)
        count = last - first
        rate = smoothed(sums[last] - sums[first], count.astype(np.float64))
        return np.where(count >= minimum, rate, np.nan)

    return _columns(read, column)


def bucketed_rate(item: NaiveItem, read: Inputs) -> Array:
    """The smoothed event share among the known origins whose `σ̂_s` lies in `σ̂_t`'s bucket of
    `buckets` equal shares of the known `σ̂_s`."""
    buckets = int(item.params["buckets"])
    levels = np.linspace(0.0, 1.0, buckets + 1)[1:-1]

    def column(index: int) -> Array:
        h = read.target.horizons[index]
        known = _known(np.where(np.isfinite(read.sigma), read.y[:, index], np.nan), h)
        scales = read.sigma[known.origins]
        found = np.full(len(known.counts), np.nan)
        for t, count in enumerate(known.counts):
            if count < 1 or not np.isfinite(read.sigma[t]):
                continue
            cuts = np.quantile(scales[:count], levels, method="linear")
            inside = np.searchsorted(cuts, scales[:count]) == np.searchsorted(cuts, read.sigma[t])
            found[t] = (known.values[:count][inside].sum() + 0.5) / (inside.sum() + 1.0)
        return found

    return _columns(read, column)


def reflection_gauss(item: NaiveItem, read: Inputs) -> Array:
    """`2Φ(ln(1 − thr) / (σ̂_t √h))` for a fall, `2Φ(−ln(1 + thr) / (σ̂_t √h))` for a rise: the
    reflection principle for a driftless continuous path at today's scale."""
    border = _border(read)
    scale = np.where(read.sigma > 0, read.sigma, np.nan)

    def column(index: int) -> Array:
        z = -abs(border) / (scale * math.sqrt(read.target.horizons[index]))
        return _clip(2.0 * _normal(z), int(item.params["count"]))

    return _columns(read, column)


def reflection_empirical(item: NaiveItem, read: Inputs) -> Array:
    """The share of the last `window` known standardised excursions beyond today's standardised
    border: `ln(min L / X_o) / (σ̂_o √h)` at or below `ln(1 − thr) / (σ̂_t √h)` for a fall, and
    `ln(max H / X_o) / (σ̂_o √h)` at or above `ln(1 + thr) / (σ̂_t √h)` for a rise."""
    excursion = read.excursion
    assert excursion is not None
    window = _window(item)
    down = read.target.params["direction"] == "down"
    border = _border(read)
    scale = np.where(read.sigma > 0, read.sigma, np.nan)

    def column(index: int) -> Array:
        root = math.sqrt(read.target.horizons[index])
        h = read.target.horizons[index]
        known = _known(_over(excursion[:, index], scale * root), h)
        found = np.full(len(known.counts), np.nan)
        for t, count in enumerate(known.counts):
            if count < window or not np.isfinite(scale[t]):
                continue
            latest = np.sort(known.values[count - window : count])
            edge = border / (scale[t] * root)
            beyond = (
                np.searchsorted(latest, edge, side="right")
                if down
                else window - np.searchsorted(latest, edge, side="left")
            )
            found[t] = beyond / window
        return _clip(found, window)

    return _columns(read, column)


def _known(series: Array, lag: int) -> _Known:
    """`series[s]` as known at each origin `t`: once `s + lag ≤ t − 1` — a day value (`lag` 0)
    once its session closed before `t`, an outcome `y_{s,h}` (`lag` `h`) once its last session
    did."""
    origins = np.flatnonzero(np.isfinite(series))
    counts = np.searchsorted(origins, np.arange(len(series)) - lag, side="left")
    return _Known(origins.astype(np.int64), series[origins], counts.astype(np.int64))


def _history(read: Inputs, column: int) -> _Known:
    """The history at the `column`-th horizon: a daily target's day values, the same at every
    horizon, or the outcomes known at that horizon."""
    if read.shape == "day":
        assert read.day is not None
        return _known(read.day, 0)
    return _known(read.y[:, column], read.target.horizons[column])


def _levels(read: Inputs, level: Callable[[_Known, Array | None], Array]) -> Array:
    """A partial or EWMA member's forecast: its day-level arithmetic on a daily series and
    today's partial, `h` times that for a sum, and on each horizon's outcomes otherwise."""
    if read.shape == "outcome":
        return _columns(read, lambda column: level(_history(read, column), read.partial))
    assert read.day is not None
    daily = level(_known(read.day, 0), read.partial)
    times = read.shape == "sum"
    return _columns(read, lambda column: daily * (read.target.horizons[column] if times else 1))


def _columns(read: Inputs, column: Callable[[int], Array]) -> Array:
    return np.column_stack([column(index) for index in range(len(read.target.horizons))])


def _sums(known: _Known) -> Array:
    """`sums[k]`: the sum of the first `k` known values."""
    return np.concatenate([[0.0], np.cumsum(known.values)])


def _mean(read: Inputs, known: _Known, window: int | None) -> Array:
    """The mean of all known values, or of the last `window`, a smoothed share for a
    probability; defined once one value is known, or the whole window."""
    sums = _sums(known)
    counts = known.counts
    span = counts if window is None else np.full_like(counts, window)
    held = counts >= (1 if window is None else window)
    total = sums[counts] - sums[np.where(held, counts - span, 0)]
    if read.target.functional == "probability":
        value = smoothed(total, span.astype(np.float64))
    else:
        value = total / np.maximum(span, 1)
    return np.where(held, value, np.nan)


def _quantiles(known: _Known, window: int | None, tau: float) -> Array:
    """The τ-quantile of all known values, or of the last `window`; defined once one value is
    known, or the whole window."""
    found = np.full(len(known.counts), np.nan)
    cache: dict[int, float] = {}
    for t, count in enumerate(known.counts):
        if count < (1 if window is None else window):
            continue
        if count not in cache:
            start = 0 if window is None else count - window
            cache[count] = float(np.quantile(known.values[start:count], tau, method="linear"))
        found[t] = cache[count]
    return found


def _ewma(known: _Known, partial: Array | None, decay: float) -> Array:
    """`decay·ewma_{t−1} + (1 − decay)·partial_t`, `ewma` run over the known values from the
    first; `ewma_{t−1}` where there is no partial at all."""
    running = np.empty(len(known.values))
    for index, value in enumerate(known.values):
        running[index] = value if index == 0 else decay * running[index - 1] + (1 - decay) * value
    held = known.counts >= 1
    last = np.full(len(known.counts), np.nan)
    last[held] = running[known.counts[held] - 1]
    if partial is None:
        return last
    return decay * last + (1 - decay) * partial


def _over(values: Array, scale: Array) -> Array:
    """`values / scale` where both are defined and the scale is above zero, NaN elsewhere."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(np.isfinite(scale) & (scale > 0), values / scale, np.nan)


def _tau(read: Inputs) -> float:
    assert read.target.tau is not None
    return read.target.tau


def _window(item: NaiveItem) -> int:
    assert item.window is not None
    return item.window


def _border(read: Inputs) -> float:
    """A path event's border in log terms: `ln(1 − thr)` for a fall, `ln(1 + thr)` for a rise."""
    threshold = float(read.target.params["threshold"])
    down = read.target.params["direction"] == "down"
    return math.log(1.0 - threshold) if down else math.log(1.0 + threshold)


def _normal(z: Array) -> Array:
    """`Φ(z)`, NaN where `z` is."""
    return np.array([0.5 * math.erfc(-x / math.sqrt(2.0)) for x in z.tolist()], dtype=np.float64)


def _clip(rate: Array, count: int) -> Array:
    """Into `[1/(2(count+1)), 1 − 1/(2(count+1))]`, the range a rate smoothed over `count`
    counts spans; NaN stays NaN."""
    low = 0.5 / (count + 1)
    return np.clip(rate, low, 1.0 - low)


__all__ = [
    "LIBRARY",
    "NAIVE_HISTORY",
    "Inputs",
    "Strongest",
    "catalogue",
    "eligibility",
    "forecasts",
    "inputs",
    "offered",
    "refusal",
    "refusals",
    "shape",
    "smoothed",
    "strongest",
]
