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
stored is the conservative assumption for draws that move together at zero or above. The rows
must be enough, and must reach as far as the bar the unstored draws set: on a short skewed
window, the subject — selected as the search's largest estimate, and always one of the stored
rows — makes up enough of a handful of rows to thin their pooled resamples' right tail (one
stored row of five passed noise 0.084 over 44 periods of skew −1 at 0.95, five of twenty-five
0.075, where twenty of a hundred and forty of two hundred held 0.050), and a short skewed
window's t has a far heavier right tail than the normal's — `P(t > 4)` 7.3e-4 over 44 periods
of skew −1, against 3.2e-5 — so where the bar lies past every pooled resample the cap prices
the rest too lightly, and one stored row among 200 trials passed noise 0.22 at 0.95. `tail`
counts the pooled t at or beyond the bar, or as many as a normal tail would put there where
that is more — a pooled sample that large would have shown a heavier tail had there been one —
and with fewer than `UNSTORED_ROWS` stored rows or `tail` below `TAIL` the gate does not price
the unstored draws here (`kanso.criteria.gates`).

**Returns that persist.** Blocks of the cube root of the window carry little of a dependence
that outlasts them, and a bootstrap-t whose resampled means vary less than the window's do
passes noise: an AR(1) at φ 0.5 over 44 periods passed 0.08 at 0.95, at φ 0.8 up to 0.27, and
beside a factor every trial shares, which dilutes each trial's own dependence out of what one
row shows, φ 0.5 passed 0.098. So each row's first-order series is split into the rows' common
part and its own (`persistence`), and each part's resampled deviations are widened by the root
of its long-run variance over the stationary bootstrap's own variance of its mean where the
second falls short — never narrowed. Each part is read both by the flat-top window over the
lags Politis and White's rule finds dependence at and as an AR(1) at its first autocorrelation
less Kendall's bias, the rows' own parts at their mean, since a short window shows none of a
dependence two hundred rows show together; a search of independent trials is widened by under
a hundredth. Where the windows hold fewer than
`EFFECTIVE` independent periods — of the common part, or of the median row's own — no
widening carries the dependence, and the gate does not resample them (`effective`); nor a
window of fewer periods than that.

**The lags and the block are the caller's.** Every error is read at the customary Newey–West
lag unless the grid names a ladder of lags (`Layout.lags`): then each long-run factor a
statistic reads is the worst of the ladder's (`quantities.long_run_factor`), on the identity
resample and on every resample alike, so the subject and its null are studentized by one rule.
A check draws blocks of mean length the cube root of the window unless its caller names a block,
which the widening is then read at too, and which the seed carries. No trading objective names
either, and each reads exactly what it read before either could be named.

**A forecast's skill.** A forecaster's skill against its strongest naive is a smooth function of
weighted mean losses, and its linearised atom — the skill plus each origin's first-order
influence on it — is a series whose mean is the skill and whose influence the weights sum to
nought. So `skill` is a contribution's arithmetic on that one channel: the mean of its fold
means, its error read off the series at the grid's lags, recentred at the window's mean, and
widened for persistence off the channel itself. Overlapping horizons and a persistent
volatility make the series persist far past the customary lag, and an error read there is
short, the subject's and every resample's alike. On 1,000 searches of twenty null forecasters
scored by QLIKE over 250 origins at horizons one to ten, the volatility and every
forecaster's errors persisting at 0.95, judged through `deflated_skill` at 199 resamples by
the smallest probability of checks at blocks of the cube root of the origins, twice and four
times it, the deflation passed noise 0.073 read at the customary lag and 0.029 read at the
ladder of lags 20, 14 and 16; one check at the cube root's blocks alone passed 0.076 and 0.031
of the same searches. So the ladder holds the level there and the blocks move it little, and a
caller deflating a skill names the ladder — the suite fails where these searches pass over the
level at the ladder, or at or under it at the customary lag — and `long_run_readings` gives a
hold-out the two readings the widening takes, so that it widens its own error by the same rule.

The draws are seeded from the subject and the rows (`seed_of`), so the lane's precheck, the
certification child and the certificate read one null to the last bit, and the evidence
reproduces.
"""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from hashlib import sha256
from math import ceil, log10, sqrt
from statistics import NormalDist
from typing import Final, Protocol

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.quantities import years
from kanso.criteria.run import BPS, CardRun, day_of
from kanso.errors import ValidationError

__all__ = [
    "EFFECTIVE",
    "RESAMPLES",
    "TAIL",
    "UNSTORED_ROWS",
    "Checked",
    "Layout",
    "Periods",
    "atoms",
    "block_length",
    "layout",
    "long_run_readings",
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

UNSTORED_ROWS: Final = 20
"""The fewest stored rows unstored draws may be priced off: with fewer on a short skewed
window, the subject selected into the stored set makes up enough of the pooled resamples to
thin their right tail (module docstring)."""

TAIL: Final = 10
"""The fewest pooled resampled t at or beyond the bar — found there, or that a normal tail would
put there — that unstored draws may be priced off (module docstring)."""

EFFECTIVE: Final = 15.0
"""The fewest independent periods a search's windows may hold to be resampled: of the common
part of its rows and the median row's own part, the fewer (module docstring)."""

BATCH: Final = 1 << 22
"""The most atoms one batch of resamples holds: where the rows are few and the objective is
absolute, resamples are measured together, the same draws in the same order."""

Array = NDArray[np.float64]


@dataclass(frozen=True)
class Layout:
    """How a grid's periods fall into its folds: the fold of each period, in the order the
    periods closed; how many periods each fold holds; each fold's periods per year, which
    annualise a fold's Sharpe as `periods_per_year` does on the fold; and the lags every
    long-run factor on the grid is read at, the worst of them (`quantities.long_run_factor`) —
    none, the default, for the customary lag, which is what every trading objective reads, and
    a forecast's ladder for its skill, set by its caller from the horizons and the origins."""

    folds: tuple[int, ...]
    counts: tuple[int, ...]
    annualise: tuple[float, ...]
    lags: tuple[int, ...] = ()

    @property
    def onehot(self) -> Array:
        """Periods by folds, one where the period falls in the fold."""
        found = np.zeros((len(self.folds), len(self.counts)))
        found[np.arange(len(self.folds)), np.asarray(self.folds)] = 1.0
        return found


class Periods(Protocol):
    """What a grid is laid out from: a window's half-open instant span `[opens, closes)` and the
    instant each of its periods ended, in order — a card's run (`CardRun`), or a forecast's
    origins, each period ending at its decision instant."""

    @property
    def bounds(self) -> tuple[int, int]: ...

    @property
    def period_ends_ns(self) -> Sequence[int]: ...


def layout(run: Periods, folds: int) -> Layout | None:
    """The layout of `run`'s periods in `folds` equal calendar spans of its window, cut as
    `CardRun.folds` cuts them, or `None` where a resample could not keep it: a period ending
    outside every fold, or a fold holding no period, which no position could stand for. The
    layout reads the customary lag; a caller that reads a ladder sets `lags` on it."""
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
    with no atoms, since no position could hold it.

    A card's run holds atoms for those three statistics alone: a forecast's skill atom is read
    off its forecasts and the reference they are scored against, which a run does not carry,
    so any other statistic is refused rather than read as a per-trade edge."""
    if statistic not in ("contribution_bps", "sharpe", "edge_bps"):
        raise ValidationError(f"{statistic}: a card's run holds no atoms for this statistic")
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


def _long_run(d: Array, lengths: NDArray[np.intp], ladder: tuple[int, ...]) -> Array:
    """`quantities.long_run_factor` of each row, from its deviations `d` — zero past the row's
    own length `lengths`, its periods packed first — at the row's own Newey–West lag, or, given
    a `ladder`, at the worst of its lags, each held to at most the row's length less one.

    Each lag's cross-products are taken once and weighted for every lag of the ladder that
    reaches it, in the order the customary lag alone sums them, so an empty ladder is the
    customary arithmetic to the last bit."""
    base = np.einsum("...i,...i->...", d, d)
    chosen = ladder or (np.floor(4 * (lengths / 100) ** (2 / 9)),)
    held = [np.maximum(np.minimum(lengths - 1, lag), 0).astype(np.intp) for lag in chosen]
    deepest = max(int(lags.max(initial=0)) for lags in held)
    products = [
        np.einsum("...i,...i->...", d[..., lag:], d[..., :-lag]) for lag in range(1, deepest + 1)
    ]
    factor = np.full_like(base, -np.inf)
    for lags in held:
        weighted = np.zeros_like(base)
        for lag in range(1, int(lags.max(initial=0)) + 1):
            weight = np.where(lag <= lags, 1 - lag / (lags + 1), 0.0)
            weighted += weight * products[lag - 1]
        each = np.where(base > 0, 1 + 2 * weighted / np.where(base > 0, base, 1.0), 1.0)
        factor = np.maximum(factor, each)
    return np.where(lengths < 3, 1.0, np.maximum(factor, 1.0))


def _whole_long_run(x: Array, ladder: tuple[int, ...]) -> Array:
    """`long_run_factor` of every row of `x` over all its periods, at `ladder`'s lags."""
    count = x.shape[-1]
    d = x - x.mean(axis=-1, keepdims=True)
    return _long_run(d, np.full(x.shape[:-1], count, dtype=np.intp), ladder)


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
    spread = _variance(series) * _whole_long_run(series, grid.lags)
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
    factor = _long_run(d, np.full(x.shape[:-1], x.shape[-1], dtype=np.intp), grid.lags)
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
    factor = np.maximum(_whole_long_run(x, grid.lags), _whole_long_run(h, grid.lags)[0])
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


def _packed_spread(series: Array, kept: NDArray[np.bool_], ladder: tuple[int, ...]) -> Array:
    """`variances_of_means`' spread — the variance times the long-run factor at `ladder`'s lags
    — of each row's series over its `kept` periods alone, taken in order as one series."""
    lengths = kept.sum(axis=-1)
    safe = np.maximum(lengths, 1)
    centre = np.where(kept, series, 0.0).sum(axis=-1) / safe
    d = np.where(kept, series - centre[..., None], 0.0)
    if not bool(kept.all()):
        order = np.argsort(~kept, axis=-1, kind="stable")
        d = np.take_along_axis(d, order, axis=-1)
    variance = np.einsum("...i,...i->...", d, d) / np.maximum(lengths - 1, 1)
    return np.where(lengths > 1, variance, 0.0) * _long_run(d, lengths, ladder)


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
    spread = _packed_spread(influence, traded, grid.lags)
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
    "skill": _plugin_contribution,
}
"""Each statistic's value in the resampling's own population, which a resample's estimate is
recentred at: for a forecast's skill, the window mean of its linearised atom."""


STATISTICS: Final = {
    "contribution_bps": _contribution,
    "sharpe": _sharpe,
    "edge_bps": _edge,
    "skill": _contribution,
}
"""Each per-fold statistic's arithmetic over a grid's rows: a trading objective's under the
name `objectives` gives its statistic, and a forecast's `skill`, which no trading objective
names, as a contribution's arithmetic on its one channel, the linearised atom (module
docstring): the mean of its fold means, and the error of that mean read off the series at the
grid's lags."""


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
    tail: int
    effective: float
    widest: float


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
    block: int | None = None,
) -> Checked:
    """The reality check of a subject whose t is `observed`, among the rows `own` — itself one
    of them — with `unstored` more trials priced as draws of the rows' null (module docstring),
    its resamples' blocks of mean length `block`, or the cube root of the periods
    (`block_length`) where none is named.

    A named block is refused below one period or beyond a quarter of the periods: a mean block
    of nought divides by nothing, one below it starts no block after the first, and a block
    that spans much of the window leaves each resample a rotation or two of the window itself,
    whose null collapses onto the subject's own reading and passes it — over sixty periods of
    twenty rows of noise, a subject at t 2 that the cube root's blocks put at 0.80 read 0.99 at
    a block of 59 and 1.0 at 500.
    """
    periods = own.shape[-1]
    if block is not None and not 1 <= block <= periods // 4:
        raise ValidationError(
            f"block: {block} is not a mean block length from 1 to a quarter of the "
            f"{periods} periods ({periods // 4})"
        )
    block = block_length(periods) if block is None else block
    estimates, errors, drawn = _resampled(statistic, own, against, grid, block, seed, resamples)
    held = persistence(statistic, own, against, block)
    deviations = held.widened(estimates - PLUGINS[statistic](own, against, grid), drawn)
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
    bar = _bar(chance, level, maxima)
    return Checked(
        probability=stored * rest,
        stored=stored,
        unstored=rest,
        bar=bar,
        resamples=resamples,
        block=block,
        seed=seed,
        tail=max(
            int(len(pooled) - np.searchsorted(pooled, bar, side="left")),
            int(len(pooled) * (1.0 - _NORMAL.cdf(bar))),
        ),
        effective=held.effective,
        widest=held.widest,
    )


# --- serial dependence ---------------------------------------------------------------------


@dataclass(frozen=True)
class Persistence:
    """How a search's rows persist: their common part — the mean of their first-order series —
    each row's loading on it, how far the common part's and each row's own part's resampled
    deviations are widened, and how many independent periods the windows hold."""

    common: Array
    loading: Array
    common_widen: float
    own_widen: Array
    effective: float

    @property
    def widest(self) -> float:
        """The most any part of any row is widened."""
        return max(self.common_widen, float(self.own_widen.max(initial=1.0)))

    def widened(self, deviations: Array, drawn: NDArray[np.intp]) -> Array:
        """Resampled deviations, resample by row, each split into the part that moves with the
        common part's resampled mean — its regression on it across the resamples — and the rest,
        each widened by its own factor."""
        moved = self.common[drawn].mean(axis=-1)
        spread = float(moved @ moved)
        share = deviations.T @ moved / spread if spread > 0 else np.zeros(deviations.shape[1])
        common = moved[:, None] * share[None, :]
        return np.asarray(
            self.common_widen * common + self.own_widen[None, :] * (deviations - common)
        )


def persistence(statistic: str, own: Array, against: Array | None, block: int) -> Persistence:
    """How a search's rows persist, for the serial dependence the stationary bootstrap at
    `block` does not carry (module docstring).

    Each row is read as the per-period series its statistic is a mean of, to first order — its
    atoms, its returns over their spread, or its edges less its edge on each period's trades —
    differenced against the shared run where the objective is relative, and split into the
    rows' common part, their mean, at the row's own loading on it, and the row's own part, the
    rest: a factor every trial shares dilutes each trial's own dependence out of what the whole
    row shows, and the split reads the two apart. Each part is widened, never narrowed, by the
    root of its long-run variance over the stationary bootstrap's own variance of its mean
    (`_widening`), and its independent periods are its periods times its variance over the
    larger of the two; the search's are the fewer of the common part's and the median row's.
    """
    z = _first_order(statistic, own, against)
    z = z - z.mean(axis=-1, keepdims=True)
    periods = z.shape[-1]
    common = z.mean(axis=0)
    weight = float(common @ common)
    loading = z @ common / weight if weight > 0 else np.zeros(z.shape[0])
    rest = z - loading[:, None] * common[None, :]
    own_widen, own_effective = _widening(rest, block, _kendall(rest, pooled=True))
    common_widen, common_effective = _widening(common[None, :], block, _kendall(common[None, :]))
    effective = min(float(common_effective[0]), float(np.median(own_effective)), float(periods))
    return Persistence(common, loading, float(common_widen[0]), own_widen, effective)


def _kendall(z: Array, *, pooled: bool = False) -> Array:
    """Each centred series' first autocorrelation less Kendall's bias, `ρ̂ + (1 + 4ρ̂)/n`, at
    least nought and at most 0.99 — or, `pooled`, the mean over the series that vary, the same
    for each: what many rows show together that a short window shows none of alone."""
    periods = z.shape[-1]
    base = np.einsum("ij,ij->i", z, z)
    varies = base > 1e-12 * max(float(base.max(initial=0.0)), 1e-300)
    first = np.einsum("ij,ij->i", z[:, 1:], z[:, :-1]) / np.where(varies, base, 1.0)
    if pooled:
        first = np.full(z.shape[0], float(first[varies].mean()) if varies.any() else 0.0)
    return np.asarray(np.where(varies, np.clip(first + (1 + 4 * first) / periods, 0.0, 0.99), 0.0))


def long_run_readings(z: Array) -> tuple[Array, Array]:
    """Each series' long-run variance in units of its variance, read the two ways `persistence`
    reads a part of a search's rows: by the flat-top window over the lags Politis and White's
    rule finds dependence at, and as an AR(1) at its own first autocorrelation less Kendall's
    bias, `(1 + ρ)/(1 − ρ)` (`_kendall`); both one for a series that does not vary.

    `z` is one series by its periods, for which each reading is a single value, or rows of
    series by their periods, for which each is one value a row. Each is read off the series'
    deviations from its own mean, and whether a row varies is judged as `persistence` judges a
    search's rows, against the others passed with it: a row whose variance is under a
    trillionth of the largest reads as one that does not vary, so a hold-out passes its series
    alone. The flat-top reading may fall under one where the series' neighbours disagree, and
    the AR(1)'s never does: a caller that widens an error by them takes the larger of each and
    its own factor, as the reality check widens its resampled deviations and never narrows
    them."""
    rows = np.atleast_2d(z)
    centred = rows - rows.mean(axis=-1, keepdims=True)
    _, _, varies, flat_top, model = _readings(centred, _kendall(centred))
    shape = np.shape(z)[:-1]
    return np.where(varies, flat_top, 1.0).reshape(shape), np.where(varies, model, 1.0).reshape(
        shape
    )


def _readings(
    z: Array, rho: Array
) -> tuple[Array, NDArray[np.intp], NDArray[np.bool_], Array, Array]:
    """Each centred series' autocovariances, its lag window `M = 2m̂` (`_politis_white`),
    whether it varies, and its two long-run readings in units of its variance: the flat-top
    window's, `(γ(0) + 2 Σ λ(k/M) γ(k)) / γ(0)`, and an AR(1)'s at `rho`, `(1 + ρ)/(1 − ρ)`."""
    periods = z.shape[-1]
    gamma = _autocovariances(z)
    window = 2 * _politis_white(gamma)
    lags = np.arange(1, periods)
    ratio = lags[None, :] / np.maximum(window, 1)[:, None]
    flat = np.where(ratio <= 0.5, 1.0, np.where(ratio <= 1.0, 2 * (1 - ratio), 0.0))
    flat = np.where(window[:, None] > 0, flat, 0.0)
    base = gamma[:, 0]
    varies = base > 1e-12 * max(float(base.max(initial=0.0)), 1e-300)
    scale = np.where(varies, base, 1.0)
    long_run = (base + 2 * np.sum(flat * gamma[:, 1:], axis=-1)) / scale
    return gamma, window, varies, long_run, (1 + rho) / (1 - rho)


def _widening(z: Array, block: int, rho: Array) -> tuple[Array, Array]:
    """Each centred series' widening and independent periods.

    Its autocovariances `γ(k)` give the lag window Politis and White (2004) choose: `M = 2m̂`,
    `m̂` the least lag after which `max(5, ⌈√log₁₀ n⌉)` autocorrelations all lie within
    `2√(log₁₀ n / n)`. Over those lags the long-run variance is the flat-top window's,
    `γ(0) + 2 Σ λ(k/M) γ(k)`, and the stationary bootstrap's own variance of the mean is Politis
    and Romano's, `γ(0) + 2 Σ [(1 − k/n)(1 − q)^k + (k/n)(1 − q)^(n−k)] γ(k)` at `q = 1/block`.
    Over a short window the lag window is short and the flat-top variance low, so each series is
    read as an AR(1) too, at `rho` (`_kendall`): long-run `(1 + ρ)/(1 − ρ)`, resampled
    `1 + 2 Σ w(k) ρ^k` at the same weights (`_readings` holds the two long-run readings). The
    widening is the root of the larger ratio where the bootstrap's falls short, one where it
    does not or no dependence is read; the independent periods are the periods over the larger
    long-run variance, in units of the variance. A series that does not vary has every one of
    its periods.
    """
    periods = z.shape[-1]
    gamma, window, varies, long_run, model = _readings(z, rho)
    lags = np.arange(1, periods)
    q = 1.0 / block
    held = (1 - lags / periods) * (1 - q) ** lags + (lags / periods) * (1 - q) ** (periods - lags)
    inside = lags[None, :] <= window[:, None]
    base = gamma[:, 0]
    scale = np.where(varies, base, 1.0)
    resampled = (
        base + 2 * np.sum(np.where(inside, held[None, :], 0.0) * gamma[:, 1:], axis=-1)
    ) / scale
    drawn = 1 + 2 * np.sum(held[None, :] * rho[:, None] ** lags[None, :], axis=-1)
    ratio = np.maximum(
        np.where(resampled > 0, long_run / np.where(resampled > 0, resampled, 1.0), 1.0),
        model / drawn,
    )
    widen = np.sqrt(np.where(varies, np.maximum(ratio, 1.0), 1.0))
    effective = np.where(varies, periods / np.maximum(np.maximum(long_run, model), 1.0), periods)
    return widen, np.asarray(effective, dtype=np.float64)


def _first_order(statistic: str, own: Array, against: Array | None) -> Array:
    """Each row's per-period series its statistic is a mean of, to first order: a forecast's
    skill is its one channel, the linearised atom, as a contribution is its returns."""
    if statistic == "edge_bps":
        return _edge_influence(own[:, 0, :], own[:, 1, :]) - (
            0.0 if against is None else _edge_influence(against[0:1], against[1:2])
        )
    series = own[:, 0, :]
    if statistic == "sharpe":
        series = _standardised(series)
        return series if against is None else series - _standardised(against[0:1])
    return series if against is None else series - against[0:1]


def _edge_influence(edges: Array, trades: Array) -> Array:
    """Each period's edges less the row's edge on that period's trades, over its mean trades."""
    count = trades.sum(axis=-1, keepdims=True)
    edge = edges.sum(axis=-1, keepdims=True) / np.where(count > 0, count, 1.0)
    mean = count / trades.shape[-1]
    return np.asarray((edges - edge * trades) / np.where(mean > 0, mean, 1.0))


def _standardised(series: Array) -> Array:
    """Each row over its own spread, a row that does not vary left as it is."""
    spread = series.std(axis=-1, keepdims=True)
    return np.asarray(series / np.where(spread > 0, spread, 1.0))


def _autocovariances(z: Array) -> Array:
    """`Σ z_t z_(t+k) / n` of each row at every lag `k` from 0 to `n − 1`, by the FFT."""
    periods = z.shape[-1]
    size = 1 << (2 * periods - 1).bit_length()
    spectrum = np.fft.rfft(z, size, axis=-1)
    return np.asarray(
        np.fft.irfft(spectrum * np.conj(spectrum), size, axis=-1)[:, :periods] / periods
    )


def _politis_white(gamma: Array) -> NDArray[np.intp]:
    """Each row's `m̂`: the least lag after which `K` autocorrelations in a row are
    insignificant, at most the lag window's cap."""
    periods = gamma.shape[-1]
    if periods < 3:
        return np.zeros(gamma.shape[0], dtype=np.intp)
    run = max(5, ceil(sqrt(log10(periods))))
    bound = 2 * sqrt(log10(periods) / periods)
    base = gamma[:, :1]
    rho = gamma / np.where(base > 0, base, 1.0)
    small = np.abs(rho[:, 1:]) < bound
    counted = np.concatenate([np.zeros((gamma.shape[0], 1)), np.cumsum(small, axis=-1)], axis=-1)
    if counted.shape[-1] <= run:
        return np.zeros(gamma.shape[0], dtype=np.intp)
    quiet = (counted[:, run:] - counted[:, :-run]) == run
    cap = min(quiet.shape[-1] - 1, ceil(min(3 * sqrt(periods), periods / 3)))
    quiet = quiet[:, : cap + 1]
    return np.asarray(np.where(quiet.any(axis=-1), quiet.argmax(axis=-1), cap), dtype=np.intp)


def _resampled(
    statistic: str,
    own: Array,
    against: Array | None,
    grid: Layout,
    block: int,
    seed: int,
    resamples: int,
) -> tuple[Array, Array, NDArray[np.intp]]:
    """Every row's estimate and error on each of `resamples` stationary-bootstrap draws of the
    period positions, seeded by `seed`, and the positions drawn: resample by resample, or, where
    the rows are few and nothing is differenced against, in batches of the same draws
    (`BATCH`)."""
    rows, width, periods = own.shape
    rng = np.random.default_rng(seed)
    drawn = [stationary(rng, periods, block) for _ in range(resamples)]
    estimates = np.empty((resamples, rows))
    errors = np.empty((resamples, rows))
    batch = BATCH // max(rows * width * periods, 1) if against is None else 1
    if batch > 1:
        for start in range(0, resamples, batch):
            at = np.stack(drawn[start : start + batch])
            stacked = np.moveaxis(own[:, :, at], 2, 0).reshape(-1, width, periods)
            found, spread = measure(statistic, stacked, None, grid)
            estimates[start : start + len(at)] = found.reshape(len(at), rows)
            errors[start : start + len(at)] = spread.reshape(len(at), rows)
        return estimates, errors, np.stack(drawn)
    for draw, at in enumerate(drawn):
        estimates[draw], errors[draw] = measure(
            statistic, own[..., at], None if against is None else against[..., at], grid
        )
    return estimates, errors, np.stack(drawn)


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
