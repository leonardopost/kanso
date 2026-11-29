"""The search correction's resampled null: a reality check of the subject against the best a
search of its trials throws up when none of them has an edge, read off the trials' own stored
per-period measurements.

**A studentized reality check, by the stationary bootstrap.** White's (2000) reality check asks
whether the best of a search beats what the best of the same search would reach with no edge
anywhere; Hansen (2005) studentizes it. Here every trial the store kept on the subject's grid
is one row: its per-period atoms — each period's contribution, return, or the edges and count of
the trades closing in it — beside the run it is differenced against, which every row on one
grid shares. One resample draws period positions by the stationary bootstrap of Politis and
Romano (1994) — blocks of consecutive periods, wrapping at the window's end, of geometric
length with mean `block` — and the same positions for every row and for the shared run, so
whatever the trials and the market share period by period is drawn with them. Each position
keeps its fold, so the statistic on a resample is the objective's own arithmetic on the folds
the window has (`measure`): the mean of the fold values and the error of that mean, as
`objective.compute` reads them, which a test holds equal to it on the identity resample.

Each row's resampled estimate is recentred at the value the resampling's own population gives
it (`PLUGINS`) — the window's mean contribution, its mean over its population deviation scaled
as the folds annualise, its trade-weighted edge, each differenced against the shared run where
the objective is relative — so no row has an edge in the population the resamples are drawn
from, while a short fold's Sharpe keeps the small-sample bias a real one has; and it is divided
by the error that same resample reads, a bootstrap-t: the null of the search is the maximum of
those t over the rows, resample by resample, and the subject's t is its estimate over its own
error. The share of resamples whose maximum falls below it is the probability a deflation holds
to its threshold. Studentizing each resample by its own error is what keeps the level where the
trials' errors differ, where the error read off a skewed sample is short, and where a short
window's resamples understate the spread: prototyped in November 2026 at 0.95 on searches of
200 trials over 44 and 250 periods, the reality check left unstudentized passed noise up to
0.09 where trials were correlated or unequal in scale, studentized by each trial's fixed
resampled spread up to 0.73, and studentized per resample at or under the level within the
draws' error. Recentred at the mean of its resamples instead of the plug-in, a twelve-fold
Sharpe of skewed noise passed 0.18 at 0.95: the resamples' mean carries the bias of a mean of
short-fold Sharpes, the subject's estimate carries it too, and centring the null on it
subtracts it from the null alone.

**A resample's error is read as a card's would be.** A row that reads no error on a resample —
a trial that traded on two periods of seven hundred, drawn without either — has no t there and
is never that resample's maximum, as a card that reads no error is never a subject a deflation
judges: read as the infinity its deviation over nothing is, it was the maximum of a third of
the resamples of a recorded search (soxmr's `smr_bar_shape`, November 2026) and set the bar at
43 of the subject's errors. And a resample's error is held to no less than a quarter of the
error its row reads on the whole window (`FLOOR`): a resample that drew under a sixteenth of a
row's variance drew none of the moves that make it — a trial that traded on four periods, drawn
with its small loss and without its large one — and its recentred deviation over that remnant
is a steady earner no window of the trial could be: on soxmr's `smr_tape_confirm` search such
rows set the bar at 9.7 errors, the floor at 3.4. On searches of dense noise the floor changed
no verdict at all — skew −1 over 44 periods, independent, of two exposures and of unequal
scale, the same passes as without it — where half the row's error, as a floor, passed 0.058
where none passed 0.050.

**Trials with no stored series are priced, never dropped.** A card that kept no measurement, a
card on another grid or reading, a card scored under another objective and the settings a
family declares tried outside kanso were never resampled here. Each is priced as one more draw
of the stored rows' own null, independent of them: the probability is multiplied by `G(t)`
once per such draw, `G` the share of every stored row's resampled t below the subject's — the
rows' skew and scale carried with it — and never more than the normal's `Φ(t)`, which carries
the tail beyond the draws the resamples made. Independence of the unstored draws from the
stored is the conservative assumption for draws that move together at zero or above.

The draws are seeded from the subject and the rows (`seed_of`), so the lane's precheck, the
certification child and the certificate read one null to the last bit, and the evidence
reproduces.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from hashlib import sha256
from math import ceil
from statistics import NormalDist
from typing import Final

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.quantities import years
from kanso.criteria.run import BPS, CardRun, day_of

__all__ = [
    "RESAMPLES",
    "Checked",
    "Layout",
    "atoms",
    "block_length",
    "layout",
    "measure",
    "reality_check",
    "seed_of",
    "stationary",
]

RESAMPLES: Final = 999
"""How many resamples the null is drawn from: `(RESAMPLES + 1) × (1 − threshold)` is a whole
number at every threshold the toolbox admits to three places, from 0.9 to 0.999."""

FLOOR: Final = 0.25
"""The least share of a row's own error a resample's t is struck over (module docstring)."""

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Layout:
    """How a grid's periods fall into its folds: the fold of each period, in the order the
    periods closed; how many periods each fold holds; and each fold's periods per year, which
    annualise a fold's Sharpe as `periods_per_year` does on the fold."""

    folds: tuple[int, ...]
    counts: tuple[int, ...]
    annualise: tuple[float, ...]

    @property
    def onehot(self) -> Array:
        """Periods by folds, one where the period falls in the fold."""
        found = np.zeros((len(self.folds), len(self.counts)))
        found[np.arange(len(self.folds)), np.asarray(self.folds)] = 1.0
        return found


def layout(run: CardRun, folds: int) -> Layout | None:
    """The layout of `run`'s periods in `folds` equal calendar spans of its window, cut as
    `CardRun.folds` cuts them, or `None` where a resample could not keep it: a period ending
    outside every fold, or a fold holding no period, which no position could stand for."""
    opens, closes = run.bounds
    span = closes - opens
    edges = [opens + (span * i) // folds for i in range(folds + 1)]
    placed: list[int] = []
    for ends in run.period_ends_ns:
        at = next((i for i in range(folds) if edges[i] <= ends < edges[i + 1]), None)
        if at is None:
            return None
        placed.append(at)
    counts = tuple(placed.count(i) for i in range(folds))
    if not placed or min(counts) == 0:
        return None
    annualise = tuple(
        counts[i] / years((day_of(edges[i]), day_of(edges[i + 1] - 1))) for i in range(folds)
    )
    return Layout(folds=tuple(placed), counts=counts, annualise=annualise)


def atoms(statistic: str, run: CardRun, grid: Layout) -> Array | None:
    """`run`'s per-period atoms for `statistic`, one row each, positions in period order — a
    contribution's returns in basis points of the capital, a Sharpe's returns, and for a
    per-trade edge the summed edges and the count of the trades each period holds — or `None`
    where its periods are not the grid's.

    A trade is held by the period of its own fold that `objectives._influence` gives it — the
    first ending at or after its close, or the fold's last — and its fold is the one its close
    falls in, as `CardRun.folds` cuts trades; one closing outside every fold leaves the run
    with no atoms, since no position could hold it."""
    if len(run.period_ends_ns) != len(grid.folds):
        return None
    if statistic == "contribution_bps":
        return np.asarray([[r / run.capital * BPS for r in run.returns]], dtype=np.float64)
    if statistic == "sharpe":
        return np.asarray([run.returns], dtype=np.float64)
    opens, closes = run.bounds
    span = closes - opens
    count = len(grid.counts)
    edges = [opens + (span * i) // count for i in range(count + 1)]
    starts = [grid.folds.index(i) for i in range(count)]
    ends = run.period_ends_ns
    found = np.zeros((2, len(ends)))
    for trade in run.trades:
        if trade.notional <= 0:
            continue
        fold = next((i for i in range(count) if edges[i] <= trade.closed_ns < edges[i + 1]), None)
        if fold is None:
            return None
        first, width = starts[fold], grid.counts[fold]
        at = first + min(bisect_left(ends[first : first + width], trade.closed_ns), width - 1)
        found[0, at] += trade.pnl_net / trade.notional * BPS
        found[1, at] += 1.0
    return found


def block_length(periods: int) -> int:
    """The stationary bootstrap's mean block length: the cube root of the periods, rounded up —
    the rate at which a block bootstrap's error in a mean's variance is smallest (Hall, Horowitz
    and Jing, 1995) — four over 44 periods, seven over 250, nine over 700."""
    root: float = float(periods) ** (1 / 3)
    return max(1, ceil(root))


def stationary(rng: np.random.Generator, periods: int, block: int) -> NDArray[np.intp]:
    """One resample's period positions: blocks of consecutive positions from uniform starts,
    each block ending after any position with chance `1 / block`, wrapping at the window's
    end."""
    starts_new = rng.random(periods) < 1.0 / block
    starts_new[0] = True
    begins = rng.integers(0, periods, periods)
    step = np.arange(periods)
    anchor = np.maximum.accumulate(np.where(starts_new, step, 0))
    return np.asarray((begins[anchor] + (step - anchor)) % periods, dtype=np.intp)


def seed_of(keys: Sequence[str], statistic: str, resamples: int, block: int) -> int:
    """A seed for the draws from the rows' identities, in row order, the statistic, how many
    resamples and their mean block: the same search reads the same null wherever it is read."""
    text = "|".join((statistic, str(resamples), str(block), *keys))
    return int.from_bytes(sha256(text.encode("utf-8")).digest()[:8], "big")


# --- the objective's arithmetic, row by row ------------------------------------------------


def _variance(x: Array) -> Array:
    """The sample variance of each row, one degree of freedom spent."""
    count = x.shape[-1]
    d = x - x.mean(axis=-1, keepdims=True)
    return np.asarray(np.einsum("...i,...i->...", d, d) / max(count - 1, 1))


def _long_run(d: Array, lengths: NDArray[np.intp]) -> Array:
    """`quantities.long_run_factor` of each row, from its deviations `d` — zero past the row's
    own length `lengths`, its periods packed first — at the row's own Newey–West lag."""
    base = np.einsum("...i,...i->...", d, d)
    lags = np.minimum(lengths - 1, np.floor(4 * (lengths / 100) ** (2 / 9))).astype(np.intp)
    weighted = np.zeros_like(base)
    for lag in range(1, int(lags.max(initial=0)) + 1):
        weight = np.where(lag <= lags, 1 - lag / (lags + 1), 0.0)
        weighted += weight * np.einsum("...i,...i->...", d[..., lag:], d[..., :-lag])
    factor = np.where(base > 0, 1 + 2 * weighted / np.where(base > 0, base, 1.0), 1.0)
    return np.where(lengths < 3, 1.0, np.maximum(factor, 1.0))


def _whole_long_run(x: Array) -> Array:
    """`long_run_factor` of every row of `x` over all its periods."""
    count = x.shape[-1]
    d = x - x.mean(axis=-1, keepdims=True)
    return _long_run(d, np.full(x.shape[:-1], count, dtype=np.intp))


def _contribution(own: Array, against: Array | None, grid: Layout) -> tuple[Array, Array]:
    """A contribution: the mean of fold means, and the error of that mean read off the
    per-period series — of the paired differences, for a marginal one."""
    counts = np.asarray(grid.counts, dtype=np.float64)
    onehot = grid.onehot
    series = own[:, 0, :]
    values = series @ onehot / counts
    if against is not None:
        values = values - against[0] @ onehot / counts
        series = series - against[0]
    spread = _variance(series) * _whole_long_run(series)
    return values.mean(axis=-1), np.sqrt(spread * float(np.sum(1.0 / counts))) / len(counts)


def _fold_ratios(x: Array, grid: Layout) -> tuple[Array, Array]:
    """Each fold's per-period mean over its dispersion, zero where it does not vary, and that
    dispersion: one degree of freedom spent, deviations taken from the fold's own mean."""
    counts = np.asarray(grid.counts, dtype=np.float64)
    onehot = grid.onehot
    means = x @ onehot / counts
    d = x - means[..., np.asarray(grid.folds)]
    spread = np.sqrt((d * d) @ onehot / np.maximum(counts - 1, 1.0))
    spread = np.where(counts > 1, spread, 0.0)
    ratios = np.where(spread > 0, means / np.where(spread > 0, spread, 1.0), 0.0)
    return ratios, spread


def _shape(d: Array) -> tuple[Array, Array, NDArray[np.bool_]]:
    """Each row's skewness and non-excess kurtosis over all its periods, from its deviations
    `d`, and whether it varies at all — `quantities.moments`, `None` read as a row that does
    not."""
    count = d.shape[-1]
    squared = d * d
    dispersion = np.sqrt(squared.sum(axis=-1) / max(count - 1, 1))
    varies = dispersion > 0
    safe = np.where(varies, dispersion, 1.0)
    skewness = np.einsum("...i,...i->...", squared, d) / count / safe**3
    kurtosis = np.einsum("...i,...i->...", squared, squared) / count / safe**4
    return skewness, kurtosis, varies


def _sharpe_variances(x: Array, ratios: Array, spread: Array, grid: Layout) -> Array:
    """Each fold's Sharpe's variance by Mertens, as `quantities.sharpe_variance` reads it."""
    counts = np.asarray(grid.counts, dtype=np.float64)
    annualise = np.asarray(grid.annualise)
    d = x - x.mean(axis=-1, keepdims=True)
    skewness, kurtosis, varies = _shape(d)
    factor = _long_run(d, np.full(x.shape[:-1], x.shape[-1], dtype=np.intp))
    normal = 1 + ratios**2 / 2
    shaped = 1 - skewness[..., None] * ratios + (kurtosis[..., None] - 1) / 4 * ratios**2
    chosen = np.where(varies[..., None] & (shaped > 0), shaped, normal)
    each = annualise * factor[..., None] * chosen / np.maximum(counts - 1, 1.0)
    return np.where(spread > 0, each, 0.0)


def _sharpe(own: Array, against: Array | None, grid: Layout) -> tuple[Array, Array]:
    """A Sharpe: the mean of fold Sharpes, and the error of that mean by Mertens fold by fold —
    a paired difference's by Memmel, against a host or a hold, where both runs vary."""
    annualise = np.sqrt(np.asarray(grid.annualise))
    count = len(grid.counts)
    x = own[:, 0, :]
    ratios, spread = _fold_ratios(x, grid)
    values = ratios * annualise
    mine = _sharpe_variances(x, ratios, spread, grid)
    if against is None:
        return values.mean(axis=-1), np.sqrt(mine.sum(axis=-1)) / count
    h = against[0:1, :]
    theirs_ratios, theirs_spread = _fold_ratios(h, grid)
    values = values - theirs_ratios * annualise
    theirs = _sharpe_variances(h, theirs_ratios, theirs_spread, grid)
    periods = x.shape[-1]
    dx = x - x.mean(axis=-1, keepdims=True)
    dh = h - h.mean(axis=-1, keepdims=True)
    sx = np.sqrt((dx * dx).sum(axis=-1) / max(periods - 1, 1))
    sh = float(np.sqrt((dh * dh).sum() / max(periods - 1, 1)))
    paired = (sx > 0) & (sh > 0) & (periods >= 2)
    rho = np.where(
        paired, (dx * dh).sum(axis=-1) / max(periods - 1, 1) / np.where(paired, sx * sh, 1.0), 0.0
    )
    factor = np.maximum(_whole_long_run(x), _whole_long_run(h)[0])
    counts = np.asarray(grid.counts, dtype=np.float64)
    a, b = ratios, theirs_ratios
    rho_k = rho[..., None]
    memmel = np.maximum(2 * (1 - rho_k) + (a**2 + b**2 - 2 * a * b * rho_k**2) / 2, 0.0)
    difference = (
        np.asarray(grid.annualise) * factor[..., None] * memmel / np.maximum(counts - 1, 1.0)
    )
    both = paired[..., None] & (spread > 0) & (theirs_spread > 0)
    each = np.where(both, difference, mine + theirs)
    return values.mean(axis=-1), np.sqrt(each.sum(axis=-1)) / count


def _influences(
    edges: Array, trades: Array, grid: Layout
) -> tuple[Array, Array, NDArray[np.bool_]]:
    """Each fold's per-trade edge, each period's first-order influence on it, and whether its
    fold closed a trade: `objectives._influence` on every fold at once, against the run's edge
    over the whole window."""
    counts = np.asarray(grid.counts, dtype=np.float64)
    onehot = grid.onehot
    folds = np.asarray(grid.folds)
    summed, held = edges @ onehot, trades @ onehot
    traded = held > 0
    values = np.where(traded, summed / np.where(traded, held, 1.0), 0.0)
    total, number = edges.sum(axis=-1), trades.sum(axis=-1)
    ratio = np.where(number > 0, total / np.where(number > 0, number, 1.0), 0.0)
    per_period = held / counts
    scale = np.where(traded, per_period, 1.0)[..., folds]
    influence = (edges - ratio[..., None] * trades) / scale
    return values, influence, traded[..., folds]


def _packed_spread(series: Array, kept: NDArray[np.bool_]) -> Array:
    """`variances_of_means`' spread — the variance times the long-run factor — of each row's
    series over its `kept` periods alone, taken in order as one series."""
    lengths = kept.sum(axis=-1)
    safe = np.maximum(lengths, 1)
    centre = np.where(kept, series, 0.0).sum(axis=-1) / safe
    d = np.where(kept, series - centre[..., None], 0.0)
    if not bool(kept.all()):
        order = np.argsort(~kept, axis=-1, kind="stable")
        d = np.take_along_axis(d, order, axis=-1)
    variance = np.einsum("...i,...i->...", d, d) / np.maximum(lengths - 1, 1)
    return np.where(lengths > 1, variance, 0.0) * _long_run(d, lengths)


def _edge(own: Array, against: Array | None, grid: Layout) -> tuple[Array, Array]:
    """A per-trade edge: the mean of fold edges, and the error of that mean read off each
    period's influence on its fold's edge — the paired difference of two runs' influences,
    for a marginal one."""
    counts = np.asarray(grid.counts, dtype=np.float64)
    count = len(grid.counts)
    values, influence, traded = _influences(own[:, 0, :], own[:, 1, :], grid)
    if against is not None:
        theirs, their_influence, their_traded = _influences(against[0:1, :], against[1:2, :], grid)
        values = values - theirs
        influence = np.where(traded, influence, 0.0) - np.where(their_traded, their_influence, 0.0)
        traded = traded | their_traded
    spread = _packed_spread(influence, traded)
    weights = (traded @ grid.onehot > 0) / counts
    return values.mean(axis=-1), np.sqrt(spread * weights.sum(axis=-1)) / count


def _plugin_contribution(own: Array, against: Array | None, grid: Layout) -> Array:
    """A contribution's value in the resampling's own population: the window's mean, which
    every fold's mean estimates — less the run against's, for a marginal one."""
    value = own[:, 0, :].mean(axis=-1)
    return value if against is None else value - float(against[0].mean())


def _population_sharpe(x: Array, grid: Layout) -> Array:
    """The Sharpe each fold estimates in the resampling's own population, averaged over the
    folds: the window's mean over its population spread, annualised at each fold's own rate."""
    d = x - x.mean(axis=-1, keepdims=True)
    spread = np.sqrt((d * d).mean(axis=-1))
    ratio = np.where(spread > 0, x.mean(axis=-1) / np.where(spread > 0, spread, 1.0), 0.0)
    return ratio * float(np.sqrt(np.asarray(grid.annualise)).mean())


def _plugin_sharpe(own: Array, against: Array | None, grid: Layout) -> Array:
    value = _population_sharpe(own[:, 0, :], grid)
    return value if against is None else value - float(_population_sharpe(against[0:1], grid)[0])


def _population_edge(edges: Array, trades: Array) -> Array:
    """The per-trade edge every fold estimates in the resampling's own population: the
    window's edges over its trades, zero where it closed none."""
    number = trades.sum(axis=-1)
    return np.where(number > 0, edges.sum(axis=-1) / np.where(number > 0, number, 1.0), 0.0)


def _plugin_edge(own: Array, against: Array | None, grid: Layout) -> Array:
    value = _population_edge(own[:, 0, :], own[:, 1, :])
    if against is None:
        return value
    return value - float(_population_edge(against[0:1], against[1:2])[0])


PLUGINS: Final = {
    "contribution_bps": _plugin_contribution,
    "sharpe": _plugin_sharpe,
    "edge_bps": _plugin_edge,
}
"""Each statistic's value in the resampling's own population, which a resample's estimate is
recentred at."""


STATISTICS: Final = {"contribution_bps": _contribution, "sharpe": _sharpe, "edge_bps": _edge}
"""Each per-fold statistic's arithmetic over a grid's rows, named as `objectives` names it."""


def measure(statistic: str, own: Array, against: Array | None, grid: Layout) -> tuple[Array, Array]:
    """Each row's estimate and error — rows by atoms by periods in `own`, the shared run's
    atoms by periods in `against` — the objective's own fold arithmetic on these periods."""
    return STATISTICS[statistic](own, against, grid)


# --- the check -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Checked:
    """What a reality check found: the probability a deflation holds to its threshold — the
    share of resamples whose maximum t fell below the subject's, times one more draw's chance
    for every unstored trial — that probability's two parts, the subject's t that would have
    reached the threshold (`bar`), and how the null was drawn."""

    probability: float
    stored: float
    unstored: float
    bar: float
    resamples: int
    block: int
    seed: int


def reality_check(
    statistic: str,
    own: Array,
    against: Array | None,
    grid: Layout,
    observed: float,
    unstored: int,
    level: float,
    seed: int,
    resamples: int = RESAMPLES,
) -> Checked:
    """The reality check of a subject whose t is `observed`, among the rows `own` — itself one
    of them — with `unstored` more trials priced as draws of the rows' null (module docstring).
    """
    periods = own.shape[-1]
    block = block_length(periods)
    rng = np.random.default_rng(seed)
    estimates = np.empty((resamples, own.shape[0]))
    errors = np.empty((resamples, own.shape[0]))
    for draw in range(resamples):
        at = stationary(rng, periods, block)
        estimates[draw], errors[draw] = measure(
            statistic, own[..., at], None if against is None else against[..., at], grid
        )
    deviations = estimates - PLUGINS[statistic](own, against, grid)
    _, whole = measure(statistic, own, against, grid)
    errors = np.where(errors > 0, np.maximum(errors, FLOOR * whole), errors)
    read = (errors > 0) & np.isfinite(deviations)
    t = np.where(read, deviations / np.where(read, errors, 1.0), -np.inf)
    maxima = np.sort(t.max(axis=1))
    pooled = np.sort(t.ravel())

    def chance(x: float) -> tuple[float, float]:
        stored = float(np.searchsorted(maxima, x, side="left")) / len(maxima)
        each = min(float(np.searchsorted(pooled, x, side="left")) / len(pooled), _NORMAL.cdf(x))
        return stored, each**unstored if unstored else 1.0

    stored, rest = chance(observed)
    return Checked(
        probability=stored * rest,
        stored=stored,
        unstored=rest,
        bar=_bar(chance, level, maxima),
        resamples=resamples,
        block=block,
        seed=seed,
    )


_NORMAL: Final = NormalDist()


def _bar(chance: Callable[[float], tuple[float, float]], level: float, maxima: Array) -> float:
    """The least t whose probability reaches `level`, to well under a thousandth: bisected
    between the smallest resampled maximum and a bound no maximum reaches."""
    finite = maxima[np.isfinite(maxima)]
    low = float(finite.min(initial=0.0)) - 1.0
    high = max(float(finite.max(initial=0.0)), 0.0) + 40.0
    for _ in range(80):
        middle = (low + high) / 2
        stored, rest = chance(middle)
        if stored * rest >= level:
            high = middle
        else:
            low = middle
    return high
