"""The quantities every objective and gate shares, defined once.

Nothing in the toolbox is allowed its own definition of a return, an annualisation, a
drawdown or a sample statistic, because a number that means two things cannot be compared
across cards, certificates and stages. The definitions are the shipped defaults of the
workspace's research settings:

* a **return** is the mark-to-market equity change over one return period containing at
  least one data event, in the account currency. The runner produces the series; this
  module never re-derives it;
* a **return on equity** is that change over the equity the period opened on — the equity
  struck at the end before it, after any reset's transfer, or the capital for a window's
  first — and a **return on room** the change over the lesser of the capital and that
  equity, the room an entry is sized off (`on_equity`, `on_room`). A Sharpe set against a hold
  reads the strategy on its room and the hold on its equity: an entry is sized off the room,
  so a strategy's positions stop growing once its balance passes the capital, while the hold
  keeps the quantity it bought and its book compounds. In the currency the hold's periods
  weigh as much as its book had grown to, and the strategy's as much as its room; per unit
  of what each was sized off, a book long all its room every period earns what the hold earns
  on its equity;
* **annualisation** is observed, not assumed: the number of return periods the window
  actually held, per year. A round-the-clock series and a five-session week are therefore
  each scaled by their own calendar, and no constant is hard-coded. A workspace that pins
  a constant instead passes it as `annualisation`;
* a **drawdown** is peak-to-trough equity over the window as a percentage of starting
  capital — the same base the hypothesis's maximum-drawdown limit is expressed in — with
  the peak seeded at the capital the window opened with, so a run that only ever loses
  still reports the loss it made; on a monthly-reset book the peak starts again at each
  month's first end, so a drawdown is bounded by the month it fell in;
* **sample statistics use one degree of freedom**. A series too short for that reports a
  zero dispersion rather than raising, so a fold with nothing in it cannot crash a card;
* a **trade** is a closed position, so a per-trade quantity averages over closed positions
  only and a window that closed nothing has no edge to report;
* the **error of a mean** is read off the series the mean is taken of — the per-period
  returns, the per-trade edges — never off a handful of summaries of it, and is widened, and
  never narrowed, for the serial correlation the series shows (`long_run_factor`).

A year is 365.25 days: the average Gregorian year, which is what makes an observed count
of periods per year comparable between a calendar with weekends in it and one without.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from math import cos, floor, fsum, pi, sin, sqrt, tan

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.run import BPS, CardRun, Held, day_of

DAYS_PER_YEAR = 365.25
AUTO = "auto"
"""Annualisation from the observed periods per year rather than a fixed constant."""


def years(window: tuple[date, date]) -> float:
    """The window's length in years, counting both end days."""
    return ((window[1] - window[0]).days + 1) / DAYS_PER_YEAR


def mean(values: Sequence[float]) -> float:
    """The arithmetic mean; an empty sample has none, and reports zero."""
    if not values:
        return 0.0
    return fsum(values) / len(values)


def stdev(values: Sequence[float]) -> float:
    """The sample standard deviation with one degree of freedom; zero below two points."""
    n = len(values)
    if n < 2:
        return 0.0
    m = mean(values)
    return sqrt(fsum((v - m) ** 2 for v in values) / (n - 1))


def variance(values: Sequence[float]) -> float:
    """The sample variance with one degree of freedom."""
    return stdev(values) ** 2


def standard_error(values: Sequence[float]) -> float:
    """The standard error of the mean: the dispersion divided by the root of the count."""
    if not values:
        return 0.0
    return stdev(values) / sqrt(len(values))


def student_t_quantile(probability: float, df: int) -> float:
    """The `probability` quantile of a Student's t of `df` degrees of freedom, `df` at least one.

    For a whole number of degrees of freedom the chance `P(|T| ≤ √df · tan θ)` is a finite sum
    in `θ` (Abramowitz and Stegun 26.7.3 and 26.7.4), so the quantile is that sum inverted by
    bisection on `θ` in `[0, π/2)`, to the float's resolution, with nothing beyond the
    standard library: at one degree of freedom it is the Cauchy's `tan(π(p − ½))`, and as
    `df` grows it falls to the normal's. The distribution is symmetric, so a probability
    below a half is the negative of its complement's quantile, and a half is zero exactly.
    """
    if probability < 0.5:
        return -student_t_quantile(1.0 - probability, df)
    target = 2.0 * probability - 1.0
    low, high = 0.0, pi / 2
    for _ in range(64):
        middle = (low + high) / 2
        if _t_central(middle, df) < target:
            low = middle
        else:
            high = middle
    return sqrt(df) * tan(low)


def _t_central(theta: float, df: int) -> float:
    """`P(|T| ≤ √df · tan θ)` for a Student's t of `df` degrees of freedom: for an even `df`,
    `sin θ` times `1 + ½cos²θ + (1·3)/(2·4)cos⁴θ + …` to the power `df − 2`; for an odd one,
    `(2/π)(θ + sin θ (cos θ + ⅔cos³θ + (2·4)/(3·5)cos⁵θ + …))` to the power `df − 2`."""
    sine, cosine = sin(theta), cos(theta)
    squared = cosine * cosine
    if df % 2 == 0:
        term = total = 1.0
        for j in range(1, df // 2):
            term *= (2 * j - 1) / (2 * j) * squared
            total += term
        return sine * total
    term, total = cosine, 0.0
    for j in range((df - 1) // 2):
        total += term
        term *= (2 * j + 2) / (2 * j + 3) * squared
    return 2 / pi * (theta + sine * total)


def long_run_factor(values: Sequence[float], lags: Sequence[int] = ()) -> float:
    """How much wider serial correlation makes the error of this series' mean; at least one.

    The Newey–West ratio of the long-run variance to the variance: one plus twice the
    Bartlett-weighted autocovariances over the variance, `1 + 2 Σ (1 − l/(L+1)) γ_l / γ_0`,
    at the customary lag `L = floor(4 (n/100)^(2/9))` — four at a hundred periods, eleven at
    ten thousand trades. It is floored at one: a series whose neighbours disagree more than
    chance would have them is not taken as evidence that its mean is better known than an
    independent series of that length says, so the allowance only ever widens an error.

    The error it widens replaced the spread of four fold means, which was, without saying
    so, robust to correlation inside a fold — a batch-means estimator, with three degrees of
    freedom. Read off the series, the error has the degrees of freedom the series has, and
    this factor is what keeps the robustness: a strategy whose returns persist from one
    period to the next does not have its error divided by the root of a count of periods
    that were not independent. Below three points there is nothing to estimate and the
    factor is one.

    Given `lags`, a ladder of lags, the factor is the largest of the factors at each of them —
    each held to at most `n − 1`, as the customary lag is — and the customary lag is not among
    them unless it is listed: a series whose dependence outlasts the customary lag, a loss
    differential of forecasts whose horizons overlap and whose errors persist, is read at the
    worst of the lags its caller names, since a Bartlett window recovers only part of a long-run
    variance at any one lag and an error read short passes noise. With none, the customary lag
    alone.
    """
    n = len(values)
    if n < 3:
        return 1.0
    deviations = np.asarray(values, dtype=float) - mean(values)
    base = float(deviations @ deviations)
    if base == 0.0:
        return 1.0
    ladder = lags or (floor(4 * (n / 100) ** (2 / 9)),)
    return max(1.0, *(_bartlett(deviations, base, min(n - 1, lag)) for lag in ladder))


def _bartlett(deviations: NDArray[np.float64], base: float, lags: int) -> float:
    """`1 + 2 Σ (1 − l/(L+1)) γ_l / γ_0` of a series' `deviations` at the lag `L` = `lags`."""
    weighted = fsum(
        (1 - lag / (lags + 1)) * float(deviations[lag:] @ deviations[:-lag])
        for lag in range(1, lags + 1)
    )
    return 1 + 2 * weighted / base


def variances_of_means(
    series: Sequence[float], counts: Sequence[int], lags: Sequence[int] = ()
) -> list[float]:
    """The sampling variance of each fold's mean, for a series `counts` cuts into folds.

    The dispersion is the whole window's — every fold's points are draws of one series, and a
    fold of three sessions has no dispersion of its own worth the name — widened by
    `long_run_factor` at `lags` (its customary lag where none are given), over each fold's own
    count. A fold that holds nothing scores the constant zero, which varies by nothing.
    """
    spread = variance(series) * long_run_factor(series, lags)
    return [spread / n if n else 0.0 for n in counts]


def sharpe_variance(
    returns: Sequence[float],
    window: tuple[date, date],
    factor: float,
    shape: tuple[float, float] | None,
) -> float:
    """The sampling variance of one fold's annualised Sharpe, in annualised units squared.

    Mertens' expression for the Sharpe of non-normal returns, the one `deflated_sharpe` has
    always deflated by: `(1 − γ₃·SR + (γ₄ − 1)/4·SR²) / (n − 1)` for a per-period `SR` over `n`
    periods, `γ₃` the skewness and `γ₄` the non-excess kurtosis — `shape`, read off the whole
    window, since a fold's few periods place a fourth moment nowhere — scaled by the periods
    per year the fold observed and by `factor`, the window's `long_run_factor`. Where `shape`
    is `None` or the expression is not positive it is the normal one, `1 + SR²/2`. A fold whose
    Sharpe is the constant zero — fewer than two periods, or a return that never varied —
    varies by nothing.
    """
    dispersion = stdev(returns)
    if dispersion == 0.0:
        return 0.0
    n = len(returns)
    ratio = mean(returns) / dispersion
    spread = 1 + ratio**2 / 2
    if shape is not None:
        skewness, kurtosis = shape
        shaped = 1 - skewness * ratio + (kurtosis - 1) / 4 * ratio**2
        spread = shaped if shaped > 0 else spread
    return n / years(window) * factor * spread / (n - 1)


def sharpe_difference_variance(
    own: Sequence[float],
    against: Sequence[float],
    window: tuple[date, date],
    factor: float,
    rho: float,
) -> float:
    """The sampling variance of one fold's difference of two annualised Sharpes on paired
    returns: the same periods, one return of each run in each, both of which vary.

    Memmel's correction of the Jobson–Korkie statistic, `(2(1 − ρ) + ½(SR_a² + SR_b² −
    2·SR_a·SR_b·ρ²)) / (n − 1)` per period, `ρ` the correlation of the two series over the
    window, scaled by the periods per year the fold observed and by `factor`. The pairing is
    the point: a modifier that moves its host's Sharpe a little has a difference far better
    known than either Sharpe, because most of what varies is the host, and it varies in both.
    The expression is never negative; the floor only absorbs a correlation rounded past one.
    """
    n = len(own)
    a = mean(own) / stdev(own)
    b = mean(against) / stdev(against)
    spread = 2 * (1 - rho) + (a**2 + b**2 - 2 * a * b * rho**2) / 2
    return n / years(window) * factor * max(spread, 0.0) / (n - 1)


def periods_per_year(run: CardRun, annualisation: float | str = AUTO) -> float:
    """The observed number of return periods per year, or the constant that replaces it."""
    if annualisation != AUTO:
        return float(annualisation)
    return len(run.returns) / years(run.window)


def on_equity(run: CardRun) -> CardRun:
    """`run` with each return read as a fraction of the equity the period opened on.

    That equity is the equity struck at the end before the period, which on a monthly-reset
    book is the book after that end's transfer, and for the first period the capital — or, for
    a span cut out of a longer run, the equity that run struck before the span
    (`CardRun.opened`) — so a fold, a rolling window and a forward span read each period
    exactly as the whole run does. A period opened on no equity, at or below zero, has none to
    earn a return on and reads zero; the period that took the book there read its whole loss.

    Only the returns are restated, and a Sharpe reads nothing else: its value and its error
    are read off the returns and the periods the window held. The equity, the capital and the
    trades stay the run's own, so restating a restated run would divide its fractions again:
    the objective that reads a run this way restates it once (`Objective.basis`).
    """
    return _over(run, _opened_on(run))


def on_room(run: CardRun) -> CardRun:
    """`run` with each return read as a fraction of the room the period opened with: the lesser
    of the capital and the equity `on_equity` reads it over, what an entry is sized off.

    Below the capital it is the return on equity; at or above it, the return on the capital,
    which is the currency change scaled by a constant and reads the same Sharpe. A position
    that grew past the room it was sized off is read as more than that room at work, which it
    is. Restated once, as `on_equity` is.
    """
    return _over(run, tuple(min(run.capital, base) for base in _opened_on(run)))


def _opened_on(run: CardRun) -> tuple[float, ...]:
    """The equity each period opened on: the capital, or the equity before a span, then each
    end's."""
    return (run.capital if run.opened is None else run.opened, *run.equity)[: len(run.returns)]


def _over(run: CardRun, bases: Sequence[float]) -> CardRun:
    """`run` with each return over its base, and zero over a base at or below zero."""
    return replace(
        run,
        returns=tuple(
            made / base if base > 0 else 0.0 for made, base in zip(run.returns, bases, strict=True)
        ),
    )


def sharpe(run: CardRun, annualisation: float | str = AUTO) -> float:
    """Annualised Sharpe of the net return series at a zero risk-free rate."""
    dispersion = stdev(run.returns)
    if dispersion == 0.0:
        return 0.0
    return mean(run.returns) / dispersion * sqrt(periods_per_year(run, annualisation))


def edge_series(run: CardRun) -> tuple[float, ...]:
    """Net profit per closed trade in basis points of the position opened, in the order the
    trades closed: the series `edge_bps` is the mean of, and its error is read off."""
    closed = sorted((t for t in run.trades if t.notional > 0), key=lambda t: t.closed_ns)
    return tuple(t.pnl_net / t.notional * BPS for t in closed)


def edge_bps(run: CardRun) -> float:
    """Mean net profit per closed trade, in basis points of the position opened."""
    return mean(edge_series(run))


def contribution_series(run: CardRun) -> tuple[float, ...]:
    """Each period's net return in basis points of the capital: the series a contribution is
    the mean of, and its error is read off."""
    return tuple(r / run.capital * BPS for r in run.returns)


def contribution_bps(run: CardRun) -> float:
    """Mean net return per return period, in basis points of the capital: what the book
    earned per period on the capital it was given, the unit a P&L target is stated in.

    A period in cash contributes zero, so a strategy that trades less contributes less; a
    per-trade edge cannot say that, and a Sharpe cannot say how much of the capital was
    put to work. Not annualised: the period is the workspace's own return period. A run's
    capital is positive by construction (`CardRun`), so the quotient always exists.
    """
    return mean(run.returns) / run.capital * BPS


def drawdown_pct(run: CardRun) -> float:
    """Peak-to-trough equity over the window, as a percentage of starting capital.

    On a book a monthly reset returns to its capital — a run that carries `cushion` — a
    drawdown is bounded by the month it fell in. Each end is judged twice: on the equity
    struck before that end's transfer, against the peak so far, and on the book after it.
    At the first end of a month, and at a run's first end, which a restart may have reset,
    the peak is then taken back to the higher of the capital and the book after the
    transfer. A surplus swept into the cushion is therefore never read as a loss, a loss
    the cushion restored ends with its month, and a loss it could not restore carries into
    the next month as a drawdown from the capital.
    """
    peak = run.capital
    worst = 0.0
    if not run.cushion:
        for value in run.equity:
            peak = max(peak, value)
            worst = max(worst, peak - value)
        return worst / run.capital * 100.0
    previous_equity = run.capital
    previous_month: tuple[int, int] | None = None
    for end, made, value in zip(run.period_ends_ns, run.returns, run.equity, strict=True):
        struck = previous_equity + made
        peak = max(peak, struck)
        worst = max(worst, peak - struck)
        day = day_of(end)
        if previous_month != (day.year, day.month):
            peak = max(run.capital, value)
        peak = max(peak, value)
        worst = max(worst, peak - value)
        previous_equity, previous_month = value, (day.year, day.month)
    return worst / run.capital * 100.0


def fill_path_drawdown_pct(run: CardRun) -> tuple[float, int | None]:
    """Peak-to-trough equity read after every fill as well as at every period end, as a
    percentage of starting capital, and the instant of the trough.

    `drawdown_pct` samples the equity where the runner struck it, at the period ends, so a
    position opened and closed inside one period is never seen falling: a book that trades
    many times a day and is flat at the close reads as flat at every sample. This path adds
    a point at each fill — cash after the fill and its cost, plus every open position marked
    at the price it last traded at, or at the runner's mark at the last period end when no
    fill of its name has come since — and re-anchors at each period end to the equity the
    runner struck there, so what the runner books at an end and a fill does not carry — a
    funding payment, a carry, a reset's transfer — enters the path where the runner booked
    it and the path meets `run.equity` at every end. The peak is never under the capital, as
    it is not for `drawdown_pct`. A run with no fills is the period-end path alone, so the
    two agree there; on a reset book the period-end rule's month-by-month peak is not
    applied between ends, where the book has not been reset, so the fall read here is never
    the shallower of the two. The instant is `None` when nothing fell.

    **What the path holds is what the runner holds.** A split the venue applied
    (`run.adjustments`) changes a quantity no fill changed, so it is replayed at the instant
    the runner booked it, the instant the venue applied it, where the venue applied it among
    the fills of its name at that instant: after the ones it had matched before it
    (`Adjustment.fills_before`), which are struck in the old shares — an order in flight
    lands behind the instant's first point, another venue's, and a point published then can
    come before the one that applies the split — and before the rest. The quantity changes by
    what the split changed it, the last price is divided by the ratio of the split the
    adjustment names into the new shares, and what it paid in lieu goes into cash; replayed
    before a fill the venue matched ahead of it, the path took the split's shares from what it
    held and then marked the new count at the old fill's price, 9.91% of the capital lost on
    a book that lost its costs. Replaying the fills alone kept the shares a reverse split took
    away and re-marked them at every later fill of the name: four-fifths of what was bought
    through a one-for-five, valued at every later restatement's price, measured on a card at a
    fall of 1,560.67% of its capital where its period ends fell 116.64%. And at each period end,
    before the re-anchor, every position is replaced by what the runner held there
    (`run.held`) — its quantity, valued at its notional over that quantity, the runner's
    mark times the multiplier, under zero where the runner's mark was (`Held.below_zero`) —
    and a name it did not hold is dropped, so a fill after the end moves the path by the move
    since the runner's mark and not again by the move from the name's last fill to that
    mark, which the re-anchor already holds: bought at 10, marked at 12 at an end and sold at
    12, the book never fell, and the path read a fall of 2 a share.

    A run recorded before runs kept their adjustments carries none, so its path keeps the
    shares a split took away from the split to the next period end, where the runner's
    holdings replace them; one recorded before runs kept their holdings (before 0.3.0)
    carries none of those either, and its path keeps the quantities its fills leave. One
    recorded before holdings said whether their mark was under zero reads every holding as
    at or above it, so a position marked under zero at an end is set to the same price above
    it, and the next fill of its name moves the path by twice that price on every unit held
    that the book never moved; only a contract that can print under zero, a future's, meets
    it.
    """
    marks: dict[str, tuple[float, float, float]] = {}
    cash = run.capital
    offset = 0.0
    peak = run.capital
    worst = 0.0
    trough_at: int | None = None
    ends = list(zip(run.period_ends_ns, run.equity, strict=True))
    fills = sorted(run.fills, key=lambda f: f.ts_ns)
    waiting = sorted(run.adjustments, key=lambda a: a.ts_ns)
    held_at: dict[int, list[Held]] | None = None
    if run.held:
        held_at = {}
        for item in run.held:
            held_at.setdefault(item.ts_ns, []).append(item)
    index = 0
    booked: dict[str, int] = {}
    """Each name's fills booked at the instant of the last fill (`booked_at`)."""
    booked_at: int | None = None

    def equity_now() -> float:
        return cash + fsum(qty * px * mult for qty, px, mult in marks.values()) + offset

    def adjust(until: int, *, whole: bool) -> None:
        """Replay every split applied before `until`, and those applied at it — all of them,
        `whole`, or only those whose name has booked the fills the venue matched before it."""
        nonlocal cash
        at = 0
        while at < len(waiting) and waiting[at].ts_ns <= until:
            made = waiting[at]
            if (
                not whole
                and made.ts_ns == until
                and booked.get(made.instrument_id, 0) < made.fills_before
            ):
                at += 1
                continue
            del waiting[at]
            mark = marks.get(made.instrument_id)
            if mark is None:  # a position this path never saw opened: a fold's, say
                continue
            qty, px, mult = mark
            restated = px if made.ratio is None else px / made.ratio
            marks[made.instrument_id] = (qty + made.qty, restated, mult)
            cash += made.paid

    def close(end_ns: int, struck: float) -> None:
        nonlocal marks, offset, peak, worst, trough_at
        adjust(end_ns, whole=True)
        if held_at is not None:
            marks = {
                item.instrument_id: (
                    item.qty,
                    (-item.notional if item.below_zero else item.notional) / abs(item.qty),
                    1.0,
                )
                for item in held_at.get(end_ns, ())
            }
        offset += struck - equity_now()
        peak = max(peak, struck)
        if peak - struck > worst:
            worst, trough_at = peak - struck, end_ns

    for fill in fills:
        while index < len(ends) and ends[index][0] < fill.ts_ns:
            close(*ends[index])
            index += 1
        if fill.ts_ns != booked_at:
            booked.clear()
            booked_at = fill.ts_ns
        adjust(fill.ts_ns, whole=False)
        booked[fill.instrument_id] = booked.get(fill.instrument_id, 0) + 1
        signed = fill.qty if fill.side == "BUY" else -fill.qty
        cash -= signed * fill.px * fill.multiplier + fill.cost
        qty, _, _ = marks.get(fill.instrument_id, (0.0, fill.px, fill.multiplier))
        marks[fill.instrument_id] = (qty + signed, fill.px, fill.multiplier)
        value = equity_now()
        peak = max(peak, value)
        if peak - value > worst:
            worst, trough_at = peak - value, fill.ts_ns
    for end_ns, struck in ends[index:]:
        close(end_ns, struck)
    return worst / run.capital * 100.0, trough_at


def correlation(left: Sequence[float], right: Sequence[float]) -> float | None:
    """Pearson correlation of two paired samples; `None` when either cannot vary."""
    if len(left) < 2:
        return None
    spread_left, spread_right = stdev(left), stdev(right)
    if spread_left == 0.0 or spread_right == 0.0:
        return None
    mean_left, mean_right = mean(left), mean(right)
    covariance = fsum(
        (a - mean_left) * (b - mean_right) for a, b in zip(left, right, strict=True)
    ) / (len(left) - 1)
    return covariance / (spread_left * spread_right)


def moments(values: Sequence[float]) -> tuple[float, float] | None:
    """Sample skewness and (non-excess) kurtosis; `None` when the sample cannot vary."""
    dispersion = stdev(values)
    if dispersion == 0.0:
        return None
    m = mean(values)
    third = fsum((v - m) ** 3 for v in values) / len(values)
    fourth = fsum((v - m) ** 4 for v in values) / len(values)
    return third / dispersion**3, fourth / dispersion**4
