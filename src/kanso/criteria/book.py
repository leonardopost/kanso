"""A sleeve book's arithmetic: its weights, its combined run, and the null its search is priced by.

A sleeve book (`docs/constructs.md`, `sleeve_book`) holds a fixed share of each member's run
at one capital. Three pure functions are all of it, and none of them runs or reads anything.

**`strike` strikes the weights** from the members' research runs, by the book's rule:
`inverse_vol` gives each member the inverse of the standard deviation of its per-period
returns, `equal` gives each one over the member count, and both sum to one. A member whose
returns do not vary has no volatility to invert, and is refused rather than given a weight
nothing measured.

**`combine` is the book's run of a window**: every additive part of every member's run scaled
by its weight and summed — the returns, the equity, each trade's and each fill's quantity,
cost and profit, the funding and the splits paid on what was held, the financing carried — and
what each name was worth at each period end summed into one holding per name. Nothing is
rescaled to the members that are active: a member that is flat holds its share in cash. The
members must have been run over one window, at one capital, in one currency, under one venue
model and with their periods ending at the same instants, since a combination period by period
is only one where the periods are; a combination of anything else is refused. The book keeps no
`worst_ratio`, which is a ratio of two sums no run keeps apart, and no `period_stops`, which
record a path and enter no return.

**`selection_null` prices the search the members were chosen from.** Each member is the best of
its own search, so the book's research t is a combination of selected maxima and reads high
under no edge at all. The null keeps that selection: every trial of every member's search whose
measurement lies on the book's grid is a column, centred on its own mean; one stationary
bootstrap (Politis and Romano) resamples every column together, so the dependence between
trials and between searches survives; in each resample each search picks its trial by the
rule its own search kept a best by (`PICKS`) — the largest mean for a contribution, the
largest mean over spread for a Sharpe — and its draws that kept no measurement on the grid
stand in as independent normal draws as dispersed as its most dispersed column, the largest a
draw can be expected to reach among draws that do not move against each other
(Sudakov–Fernique); and the picks are weighted by the book's own rule into a book whose mean
return per period is read as the observed book's is. `p = (1 + #{m* ≥ m}) / (1 + B)`,
multiplied by the book-level draws its caller counts (Bonferroni, which holds under any
dependence between them), is what the search correction judges. The resample count and the
block length are this module's, not a plan's: `RESAMPLES`, and a mean block one period longer
than the Newey–West lag the objectives' errors already widen for
(`quantities.long_run_factor`), so the null keeps as much serial dependence as the error it is
read against assumes. The seed is the caller's, struck from the subject, so the null
reproduces bit for bit.

A t here is the mean of a per-period return series over the objective's error of a mean —
its standard deviation widened by `long_run_factor`, over the root of its length: what the
evidence states of the observed book beside its mean. The books themselves are compared by
their means (`selection_null` says why).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import expm1, floor, fsum, isfinite, log, sqrt
from statistics import NormalDist
from typing import Final

import numpy as np

from kanso.criteria.quantities import long_run_factor
from kanso.criteria.run import Adjustment, CardRun, Fill, FundingPayment, Held, Trade
from kanso.errors import ValidationError

__all__ = [
    "EQUAL",
    "INVERSE_VOL",
    "MEAN",
    "PICKS",
    "RESAMPLES",
    "SHARPE",
    "Search",
    "SelectionNull",
    "block_length",
    "combine",
    "selection_null",
    "strike",
    "t_of",
]

INVERSE_VOL: Final = "inverse_vol"
EQUAL: Final = "equal"

MEAN: Final = "mean"
SHARPE: Final = "sharpe"

PICKS: Final = {"wf_contribution_bps": MEAN, "wf_sharpe_net": SHARPE}
"""How each objective a book may be scored on keeps its search's best: a contribution by its
mean return per period, a Sharpe by its mean over its spread. The null picks each search's
trial by the same rule."""

RESAMPLES: Final = 1999
"""The resamples the null is drawn from: `p` moves in steps of one in two thousand."""

_NORMAL: Final = NormalDist()
_TINY: Final = 5e-324


def strike(weighting: str, runs: Mapping[str, Sequence[float]]) -> dict[str, float]:
    """Each member's weight, by id, from its per-period returns over the research window."""
    if weighting == EQUAL:
        return {member: 1.0 / len(runs) for member in runs}
    if weighting != INVERSE_VOL:
        raise ValidationError(f"weighting: {weighting!r} is not one of {INVERSE_VOL}, {EQUAL}")
    raw: dict[str, float] = {}
    for member, returns in runs.items():
        spread = float(np.std(np.asarray(returns, dtype=float), ddof=1)) if len(returns) > 1 else 0
        if not spread > 0 or not isfinite(spread):
            raise ValidationError(
                f"members.{member}: its research returns do not vary, so it has no volatility "
                f"for {INVERSE_VOL} to weight it by"
            )
        raw[member] = 1.0 / spread
    total = fsum(raw.values())
    return {member: value / total for member, value in raw.items()}


def t_of(returns: Sequence[float] | np.ndarray) -> float:
    """The mean of a per-period series over the error of that mean, widened for serial
    correlation as every objective's error is; zero for a series that does not vary."""
    values = np.asarray(returns, dtype=float)
    n = len(values)
    if n < 2:
        return 0.0
    spread = float(np.std(values, ddof=1))
    if not spread > 0:
        return 0.0
    error = spread * sqrt(long_run_factor(values.tolist()) / n)
    return float(np.mean(values)) / error


def block_length(periods: int) -> float:
    """The stationary bootstrap's mean block: one more than the Newey–West lag an error of a
    mean of this many periods is widened over."""
    lags = min(max(periods - 1, 0), floor(4 * (periods / 100) ** (2 / 9))) if periods > 0 else 0
    return float(lags + 1)


# --- the combined run ---------------------------------------------------------


def combine(parts: Sequence[tuple[float, CardRun]]) -> CardRun:
    """The book's run of one window: every member's run scaled by its weight and summed."""
    if len(parts) < 2:
        raise ValidationError("a book combines two or more members' runs")
    first = parts[0][1]
    for _, run in parts[1:]:
        for name, mine, theirs in (
            ("window", run.window, first.window),
            ("period", run.period, first.period),
            ("capital", run.capital, first.capital),
            ("currency", run.currency, first.currency),
            ("venue model", dict(run.venue_model), dict(first.venue_model)),
            ("period ends", run.period_ends_ns, first.period_ends_ns),
        ):
            if mine != theirs:
                raise ValidationError(
                    f"a book combines runs struck alike, and two of its members' runs differ "
                    f"in their {name}"
                )
    weights = [weight for weight, _ in parts]
    runs = [run for _, run in parts]
    periods = len(first.period_ends_ns)
    returns = _summed(weights, [run.returns for run in runs], periods)
    equity = _summed(weights, [run.equity for run in runs], periods)
    splits = _splits(parts)
    fills = sorted(
        (
            (fill.ts_ns, _phase(splits, index, run, order, fill), index, order, _fill(fill, weight))
            for index, (weight, run) in enumerate(parts)
            for order, fill in enumerate(run.fills)
        ),
        key=lambda item: item[:4],
    )
    trades = sorted(
        (
            (trade.closed_ns, trade.opened_ns, index, order, _trade(trade, weight))
            for index, (weight, run) in enumerate(parts)
            for order, trade in enumerate(run.trades)
        ),
        key=lambda item: item[:4],
    )
    return CardRun(
        window=first.window,
        period=first.period,
        period_ends_ns=first.period_ends_ns,
        returns=returns,
        equity=equity,
        trades=tuple(item[-1] for item in trades),
        fills=tuple(item[-1] for item in fills),
        capital=first.capital,
        currency=first.currency,
        venue_model=first.venue_model,
        held=_held(parts),
        cushion=_optional(weights, [run.cushion for run in runs], periods, "cushion"),
        carry=_optional(weights, [run.carry for run in runs], periods, "carry"),
        funding=tuple(
            payment
            for _, _, payment in sorted(
                (
                    (payment.ts_ns, index, _funding(payment, weight))
                    for index, (weight, run) in enumerate(parts)
                    for payment in run.funding
                ),
                key=lambda item: item[:2],
            )
        ),
        adjustments=_merged_splits(splits, parts, [(item[0], item[1], item[4]) for item in fills]),
    )


def _summed(
    weights: Sequence[float], series: Sequence[Sequence[float]], n: int
) -> tuple[float, ...]:
    """The weighted sum of parallel series of length `n`."""
    return tuple(
        fsum(w * values[i] for w, values in zip(weights, series, strict=True)) for i in range(n)
    )


def _optional(
    weights: Sequence[float], series: Sequence[Sequence[float]], n: int, name: str
) -> tuple[float, ...]:
    """A series only some runs keep — a member with no `book` policy keeps no carry — summed as
    zeros where a run keeps none, and empty where none does."""
    if not any(series):
        return ()
    if any(values and len(values) != n for values in series):
        raise ValidationError(f"a member's {name} is not parallel to its period ends")
    return _summed(weights, [values or (0.0,) * n for values in series], n)


def _fill(fill: Fill, weight: float) -> Fill:
    return replace(fill, qty=fill.qty * weight, cost=fill.cost * weight)


def _trade(trade: Trade, weight: float) -> Trade:
    return replace(
        trade,
        qty=trade.qty * weight,
        pnl_net=trade.pnl_net * weight,
        cost=trade.cost * weight,
        funding=trade.funding * weight,
        fills=tuple(_fill(fill, weight) for fill in trade.fills),
    )


def _funding(payment: FundingPayment, weight: float) -> FundingPayment:
    return replace(payment, qty=payment.qty * weight, paid=payment.paid * weight)


_Split = tuple[str, int, float | None]
"""One split the venue applied, as every member that held through it booked it: the name, the
instant and the ratio."""


def _splits(parts: Sequence[tuple[float, CardRun]]) -> dict[tuple[str, int], list[_Split]]:
    """Every split any member booked, by the name and instant it was applied at, each once, in
    the order of the fewest fills any member had matched there before it."""
    found: dict[tuple[str, int], dict[_Split, int]] = {}
    for _, run in parts:
        for made in run.adjustments:
            key = (made.instrument_id, made.ts_ns)
            split = (made.instrument_id, made.ts_ns, made.ratio)
            held = found.setdefault(key, {})
            held[split] = min(held.get(split, made.fills_before), made.fills_before)
    return {
        key: [split for split, _ in sorted(held.items(), key=lambda item: item[1])]
        for key, held in found.items()
    }


def _phase(
    splits: Mapping[tuple[str, int], Sequence[_Split]],
    index: int,
    run: CardRun,
    order: int,
    fill: Fill,
) -> int:
    """How many of the splits applied to a fill's name at its own instant came before it, in
    the shares its own run struck it in.

    A member that booked those splits says so itself: its `fills_before`, counted among its
    fills of the name at the instant. One that booked none held nothing through them, so a fill
    of it there either closed a position opened earlier — struck before the splits, or it would
    have held through them — or opened one, struck after them. Zero for a fill at an instant no
    split was applied at, which is every fill of a book whose members booked none."""
    applied = splits.get((fill.instrument_id, fill.ts_ns))
    if not applied:
        return 0
    own = [
        made
        for made in run.adjustments
        if (made.instrument_id, made.ts_ns) == (fill.instrument_id, fill.ts_ns)
    ]
    if own:
        before = sum(
            1
            for other in run.fills[:order]
            if (other.instrument_id, other.ts_ns) == (fill.instrument_id, fill.ts_ns)
        )
        return sum(1 for made in own if made.fills_before <= before)
    closes = any(fill in trade.fills and trade.opened_ns < fill.ts_ns for trade in run.trades)
    return 0 if closes else len(applied)


def _merged_splits(
    splits: Mapping[tuple[str, int], Sequence[_Split]],
    parts: Sequence[tuple[float, CardRun]],
    fills: Sequence[tuple[int, int, Fill]],
) -> tuple[Adjustment, ...]:
    """One adjustment per split, its quantity and payment every member's scaled and summed, and
    `fills_before` the book's fills of the name at the instant whose own runs struck them before
    it — which the book's order (`_phase`) puts first."""
    made: list[Adjustment] = []
    for (name, ts_ns), applied in sorted(splits.items(), key=lambda item: (item[0][1], item[0][0])):
        at = [phase for when, phase, fill in fills if when == ts_ns and fill.instrument_id == name]
        for rank, (_, _, ratio) in enumerate(applied):
            booked = [
                (weight, adjustment)
                for weight, run in parts
                for adjustment in run.adjustments
                if (adjustment.instrument_id, adjustment.ts_ns, adjustment.ratio)
                == (name, ts_ns, ratio)
            ]
            made.append(
                Adjustment(
                    ts_ns=ts_ns,
                    instrument_id=name,
                    qty=fsum(weight * adjustment.qty for weight, adjustment in booked),
                    paid=fsum(weight * adjustment.paid for weight, adjustment in booked),
                    ratio=ratio,
                    fills_before=sum(1 for phase in at if phase <= rank),
                )
            )
    return tuple(made)


def _held(parts: Sequence[tuple[float, CardRun]]) -> tuple[Held, ...]:
    """What the book held in each name at each period end: each member's signed worth and
    quantity, scaled and summed into one holding per name, and none where they net to nothing."""
    summed: dict[tuple[int, str], list[float]] = {}
    for weight, run in parts:
        for held in run.held:
            worth = -held.notional if held.below_zero else held.notional
            sign = 1.0 if held.qty >= 0 else -1.0
            found = summed.setdefault((held.ts_ns, held.instrument_id), [0.0, 0.0])
            found[0] += weight * held.qty
            found[1] += weight * worth * sign
    made: list[Held] = []
    for (ts_ns, instrument), (qty, signed) in sorted(summed.items()):
        if qty == 0:
            continue
        worth = signed * (1.0 if qty >= 0 else -1.0)
        made.append(Held(ts_ns, instrument, qty, abs(worth), below_zero=worth < 0))
    return tuple(made)


# --- the null its search is priced by -----------------------------------------


@dataclass(frozen=True)
class Search:
    """One member's search, as the null reads it.

    `columns` holds one per-period return series per trial measured on the book's grid,
    `periods` long each — a matrix of `periods` rows — and `stand_ins` how many of its draws
    kept no measurement there: its crash-free cards under another objective or off the grid,
    and the settings its lineage declares tried outside kanso.
    """

    member: str
    columns: np.ndarray
    stand_ins: int

    @property
    def measured(self) -> int:
        """How many of its trials are columns."""
        return int(self.columns.shape[1])


@dataclass(frozen=True)
class SelectionNull:
    """What the null found: the observed book's mean return per period against the means of
    the books the null built, in the run's currency per period, with its t beside them."""

    observed: float
    observed_t: float
    null: tuple[float, ...]
    p: float
    own_draws: int
    block: float
    searches: tuple[Search, ...]

    @property
    def p_adjusted(self) -> float:
        """`p` over the book's own draws, at most one."""
        return min(1.0, self.p * max(self.own_draws, 1))

    @property
    def probability(self) -> float:
        """What the search correction judges: one less the adjusted `p`."""
        return 1.0 - self.p_adjusted

    def evidence(self) -> dict[str, object]:
        """The numbers a gate records."""
        values = np.asarray(self.null, dtype=float)
        return {
            "observed_mean": self.observed,
            "observed_t": self.observed_t,
            "null_mean": float(values.mean()),
            "null_p95": float(np.percentile(values, 95.0)),
            "null_max": float(values.max()),
            "resamples": len(self.null),
            "mean_block_periods": self.block,
            "p": self.p,
            "own_draws": self.own_draws,
            "p_adjusted": self.p_adjusted,
            "searches": [
                {"member": search.member, "columns": search.measured, "stand_ins": search.stand_ins}
                for search in self.searches
            ],
        }


def selection_null(
    observed: Sequence[float],
    searches: Sequence[Search],
    weighting: str,
    *,
    pick: str,
    own_draws: int,
    seed: int,
    resamples: int = RESAMPLES,
) -> SelectionNull:
    """The book's research mean return per period against the same book built from every
    search's pick under no edge.

    `observed` is the book's research returns per period. Each search holds at least one column
    on that grid — the member's own best is one — and every column is that grid's length.

    **Each search picks by the rule its own search kept by** (`pick`, `PICKS`): the largest
    mean return per period where the members' objective is a contribution, which the keep rule
    ranks by its mean, and the largest mean over spread where it is a Sharpe. A null that picked
    by anything else would not be the selection the members' bests came from: measured on
    planted books of searches whose trials' volatilities spread 0.3–3x, bests kept by mean
    passed 14.7% (`equal`) and 22.7% (`inverse_vol`) of no-edge books at 0.95 against a null
    that picked by t. A search's draws that kept no measurement on the grid stand in as
    independent normal draws, each as dispersed as the most dispersed column it measured — on
    the rule's own scale — so the largest of them is `z` of that column's error, `z` the largest
    of that many standard normals.

    The book the picks make is read by its mean, as the observed book is: not by a t of its
    own. A resample of blocks reads every series' error wider than the series has, so a t struck
    on each resample runs narrower than the sampling t it stands in for, and a book sums several
    searches' picks, so that narrowing compounds into a null too low to price a book of four
    searches; the mean carries no error to narrow. A resampled mean still varies a little less
    than the mean it stands in for over a short window — the stationary bootstrap's own variance
    of a mean (`_bootstrap_variance`) is struck from centred autocovariances — so each column's
    deviations are widened, where they fall short, until that variance is the objective's own
    error of the column's mean: the null is never narrower than the error every mean of the run
    is judged by. `tests/criteria/test_book.py` measures what that leaves on planted books whose
    bests were kept as kanso keeps them.
    """
    if pick not in (MEAN, SHARPE):
        raise ValidationError(f"pick: {pick!r} is not one of {MEAN}, {SHARPE}")
    book = np.asarray(observed, dtype=float)
    periods = len(book)
    if periods < 3:
        raise ValidationError("the book's research window holds too few periods to resample")
    if not searches:
        raise ValidationError("a book's null is struck over its members' searches, and has none")
    held: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for search in searches:
        columns = np.asarray(search.columns, dtype=float)
        if columns.ndim != 2 or columns.shape[0] != periods or columns.shape[1] < 1:
            raise ValidationError(
                f"{search.member}: its search holds no trial on the book's grid of "
                f"{periods} periods"
            )
        spread = np.std(columns, axis=0, ddof=1)
        factors = np.array(
            [long_run_factor(columns[:, j].tolist()) for j in range(columns.shape[1])]
        )
        error = spread * np.sqrt(factors / periods)
        deviations = columns - columns.mean(axis=0)
        resampled = np.sqrt(_bootstrap_variance(deviations, block_length(periods)))
        widen = np.where(
            resampled > 0, np.maximum(1.0, error / np.where(resampled > 0, resampled, 1.0)), 1.0
        )
        scale = np.ones_like(spread) if pick == MEAN else np.where(spread > 0, spread, np.inf)
        held.append((deviations * widen, error, spread, scale))
    rng = np.random.default_rng(seed)
    block = block_length(periods)
    drawn: list[float] = []
    for _ in range(resamples):
        index = _stationary(rng, periods, block)
        counts = np.bincount(index, minlength=periods).astype(float)
        means: list[float] = []
        spreads: list[float] = []
        for search, (matrix, error, spread, scale) in zip(searches, held, strict=True):
            resampled = counts @ matrix / periods
            scores = resampled / scale
            best = int(np.argmax(scores))
            mean, chosen = float(resampled[best]), float(spread[best])
            if search.stand_ins > 0:
                dispersed = error / scale
                widest = int(np.argmax(dispersed))
                stand_in = _max_normal(rng, search.stand_ins) * float(dispersed[widest])
                if stand_in > float(scores[best]):
                    mean = stand_in * float(scale[widest])
                    chosen = float(spread[widest])
            means.append(mean)
            spreads.append(chosen)
        weights = _weights(spreads, weighting)
        drawn.append(fsum(w * m for w, m in zip(weights, means, strict=True)))
    observed_mean = float(np.mean(book))
    above = sum(value >= observed_mean for value in drawn)
    return SelectionNull(
        observed=observed_mean,
        observed_t=t_of(book),
        null=tuple(drawn),
        p=(1 + above) / (1 + resamples),
        own_draws=max(own_draws, 1),
        block=block,
        searches=tuple(searches),
    )


def _weights(spreads: Sequence[float], weighting: str) -> list[float]:
    """The weights the book's own rule gives picks of these spreads."""
    if weighting == INVERSE_VOL:
        raw = [1.0 / spread if spread > 0 else 0.0 for spread in spreads]
    else:
        raw = [1.0] * len(spreads)
    total = fsum(raw) or 1.0
    return [value / total for value in raw]


def _bootstrap_variance(deviations: np.ndarray, block: float) -> np.ndarray:
    """The stationary bootstrap's own variance of each column's mean, exactly (Politis and
    Romano): `(γ(0) + 2 Σ_k [(1 − k/T)(1 − q)^k + (k/T)(1 − q)^(T−k)] γ(k)) / T` over the
    autocovariances `γ` of the centred columns, at `q = 1 / block`, the lags whose weight is
    below `1e-12` left out."""
    periods = deviations.shape[0]
    q = 1.0 / block
    total = np.sum(deviations * deviations, axis=0) / periods
    for lag in range(1, periods):
        weight = (1 - lag / periods) * (1 - q) ** lag + (lag / periods) * (1 - q) ** (periods - lag)
        if weight < 1e-12:
            continue
        total = total + 2 * weight * np.sum(deviations[lag:] * deviations[:-lag], axis=0) / periods
    return np.asarray(np.maximum(total, 0.0) / periods)


def _stationary(rng: np.random.Generator, n: int, block: float) -> np.ndarray:
    """One stationary-bootstrap resample of `n` indices at mean block `block`, wrapping."""
    starts = rng.integers(0, n, size=n)
    fresh = rng.random(n) < 1.0 / block
    fresh[0] = True
    opened = np.maximum.accumulate(np.where(fresh, np.arange(n), 0))
    return np.asarray((starts[opened] + np.arange(n) - opened) % n, dtype=np.intp)


def _max_normal(rng: np.random.Generator, count: int) -> float:
    """The largest of `count` independent standard normals, drawn at once from its own law:
    `P(max ≤ x) = Φ(x)^count`, so `x = −Φ⁻¹(1 − U^(1/count))`."""
    upper = -expm1(log(max(float(rng.random()), _TINY)) / count)
    return -_NORMAL.inv_cdf(min(max(upper, _TINY), 1.0 - 1e-16))
