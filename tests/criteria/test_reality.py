"""The search correction's reality check: the objective's arithmetic on resampled periods, the
stationary bootstrap that draws them, and the level the check holds.

What is under test first is that a resample reads a trial exactly as the objective reads it:
on the identity resample, `measure` is `objective.compute` for every objective in the registry,
on windows cut into four and twelve folds, with folds that close no trade. Then that the draws
are the stationary bootstrap and are seeded, so a null reproduces bit for bit. Then the level:
seeded simulated searches of noise built on the designs three reviews of the rule this replaced
broke it with — independent trials, trials of twice the exposure, a block of trials repeating
one book, trials sharing a factor, trials of differing scale, trials mostly in cash, returns
skewed to −1, short and long windows, a twelve-fold Sharpe, a per-trade edge, and trials the
store never kept — whose best, chosen by estimate as the keep rule chooses, the check passes at
or under the threshold's complement within the draws' error.
"""

from __future__ import annotations

import random
import warnings
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import timedelta
from functools import partial
from importlib import import_module
from math import ceil, floor, sqrt
from statistics import NormalDist, variance
from typing import Any

import numpy as np
import pytest

from kanso.criteria import skill as skill_objectives
from kanso.criteria.context import ForecastReading, TrialSeries
from kanso.criteria.gates import (
    deflated_contribution,
    deflated_sharpe,
    expected_maximum,
    robust_variance,
)
from kanso.criteria.gates import forecast as forecast_gates
from kanso.criteria.gates.forecast import deflated_skill
from kanso.criteria.objectives import REGISTRY
from kanso.criteria.quantities import variances_of_means
from kanso.criteria.reality import (
    EFFECTIVE,
    PLUGINS,
    TAIL,
    UNSTORED_ROWS,
    Layout,
    Persistence,
    atoms,
    block_length,
    layout,
    long_run_readings,
    measure,
    persistence,
    reality_check,
    seed_of,
    stationary,
)
from kanso.criteria.run import CardRun, ForecastRun, midnight_ns
from kanso.errors import ValidationError
from kanso.forecast.losses import LOSSES
from kanso.forecast.reference import Reference
from tests.criteria.builders import START, at, build_run, context, make_hyp, trade
from tests.criteria.forecasts import a_reference, make_forecast_hyp
from tests.criteria.forecasts import a_run as answered

# --- the objective's arithmetic ------------------------------------------------------------


def a_run(periods: int, seed: int, *, sparse: bool = False) -> CardRun:
    """A daily run of `periods` returns and zero to three trades a day; `sparse` leaves whole
    stretches without a trade, so some folds close none."""
    rng = random.Random(seed)
    returns = tuple(rng.gauss(0.0, 50.0) for _ in range(periods))
    trades = tuple(
        trade(
            START + timedelta(days=day),
            pnl=rng.gauss(5.0, 30.0),
            notional=rng.choice((5_000.0, 10_000.0)),
        )
        for day in range(periods)
        for _ in range(rng.choice((0, 0, 1, 2, 3)))
        if not (sparse and day % 9 < 4)
    )
    return build_run(returns, trades=trades)


@pytest.mark.parametrize("objective_id", sorted(REGISTRY))
@pytest.mark.parametrize(("periods", "folds"), [(44, 4), (61, 12), (250, 4)])
@pytest.mark.parametrize("sparse", [False, True])
def test_a_resample_reads_a_trial_as_the_objective_does(
    objective_id: str, periods: int, folds: int, sparse: bool
) -> None:
    """On the identity resample, every row's estimate and error is `objective.compute`'s, fold
    arithmetic, Mertens and Memmel, the period-by-period influences and the long-run factor
    included, each run's atoms read off the run as the objective reads it (`basis`,
    `against_basis`), as `records.trial_series` reads them."""
    objective = REGISTRY[objective_id]
    run, host = a_run(periods, periods + folds, sparse=sparse), a_run(periods, 7 * periods)
    grid = layout(run, folds)
    assert grid is not None
    own = atoms(objective.statistic, objective.basis(run), grid)
    against = (
        None
        if objective.mode == "absolute"
        else atoms(objective.statistic, objective.against_basis(host), grid)
    )
    assert own is not None

    estimate, error = measure(objective.statistic, own[None], against, grid)

    expected = objective.compute(run, folds, host, host)
    assert float(estimate[0]) == pytest.approx(expected[0], rel=1e-12, abs=1e-12)
    assert float(error[0]) == pytest.approx(expected[1], rel=1e-12, abs=1e-12)


def test_a_grid_a_resample_cannot_keep_has_no_layout_or_atoms() -> None:
    """A fold holding no period, or a trade closing in no fold, cannot be stood for by a
    position, so the check falls back rather than guess; a run of other periods is not on the
    grid."""
    short = build_run((1.0, 2.0, 3.0), days=40)
    assert layout(short, 4) is None, "four folds of forty days, three periods in the first"
    outside = build_run((1.0, 2.0), ends=(at(START - timedelta(days=1), 10), at(START, 10)))
    assert layout(outside, 1) is None, "a period ending outside the window's bounds"
    run = build_run((1.0,) * 8)
    grid = layout(run, 4)
    assert grid is not None and grid.counts == (2, 2, 2, 2)
    late = build_run((1.0,) * 8, trades=(trade(START + timedelta(days=9), pnl=1.0),))
    assert atoms("edge_bps", late, grid) is None
    zero_notional = build_run(
        (1.0,) * 8,
        trades=(trade(START + timedelta(days=1), pnl=1.0, notional=0.0),),
    )
    empty_edges = atoms("edge_bps", zero_notional, grid)
    assert empty_edges is not None and float(empty_edges.sum()) == 0.0
    assert atoms("sharpe", build_run((1.0,) * 9), grid) is None
    assert atoms("contribution_bps", run, grid) is not None


def test_a_trade_is_held_by_its_own_fold_s_period() -> None:
    """A trade closing after its fold's last period end stays in its fold, at its last
    period, as `objectives._influence` holds it."""
    ends = tuple(at(START + timedelta(days=day), 10) for day in range(8))
    run = build_run((1.0,) * 8, ends=ends, trades=(trade(START + timedelta(days=1), pnl=2.0),))
    grid = layout(run, 4)
    assert grid is not None
    found = atoms("edge_bps", run, grid)
    assert found is not None
    assert found[1].tolist() == [0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]


def test_a_run_holds_no_atoms_for_a_forecast_s_skill() -> None:
    """A forecast's skill atom is read off its forecasts and their reference, which a card's
    run does not carry, so a run asked for one is refused, never read as a per-trade edge."""
    run = build_run((1.0,) * 8, trades=(trade(START + timedelta(days=1), pnl=2.0),))
    grid = layout(run, 4)
    assert grid is not None
    with pytest.raises(ValidationError, match="skill: a card's run holds no atoms"):
        atoms("skill", run, grid)


# --- the lags a grid is read at, the block a check draws, and what they leave alone ---------


def fixed_searches() -> list[tuple[str, np.ndarray, np.ndarray | None, Layout]]:
    """Six fixed searches, each statistic alone and against a run: a contribution of returns
    that persist, a twelve-fold Sharpe and a per-trade edge of Poisson counts, seeded."""
    rng = np.random.default_rng(20261213)
    four = layout(build_run((0.0,) * 60), 4)
    twelve = layout(build_run((0.0,) * 156), 12)
    assert four is not None and twelve is not None
    returns = rng.standard_normal((6, 60))
    returns[:, 1:] += 0.6 * returns[:, :-1]
    contribution = returns[:, None, :] * 10.0
    host = rng.standard_normal((1, 60)) * 10.0
    sharpe = (rng.standard_normal((5, 156)) * 0.01 + 0.001)[:, None, :]
    hold = rng.standard_normal((1, 156)) * 0.01
    count = rng.poisson(1.2, (5, 60)).astype(np.float64)
    edge = np.stack([rng.standard_normal((5, 60)) * np.sqrt(count) * 10.0, count], axis=1)
    their_count = rng.poisson(1.0, (1, 60)).astype(np.float64)
    theirs = np.concatenate(
        [rng.standard_normal((1, 60)) * np.sqrt(their_count) * 10.0, their_count]
    )
    return [
        ("contribution_bps", contribution, None, four),
        ("contribution_bps", contribution, host, four),
        ("sharpe", sharpe, None, twelve),
        ("sharpe", sharpe, hold, twelve),
        ("edge_bps", edge, None, four),
        ("edge_bps", edge, theirs, four),
    ]


FIXED_MEASURES = (
    (
        [4.596244158627448, 1.7941567860074599, 3.0860522771742076, -1.0003984745802788],
        [1.4299277546260596, 2.1001168497373435, 2.262305945392051, 1.8968074533455188],
    ),
    (
        [5.005324794348599, 2.2032374217286117, 3.495132912895359, -0.5913178388591271],
        [1.6811576884729362, 2.2824089123411495, 2.5185962941560422, 2.272327268084105],
    ),
    (
        [-0.013005165869493407, 0.9868069082947416, 1.366302593511602, 2.6269511908862557],
        [1.7363912731052613, 1.619878760274613, 1.7817786062792556, 1.6895423209607336],
    ),
    (
        [-2.2308297044026806, -1.2310176302384452, -0.8515219450215857, 0.4091266523530681],
        [2.54250946655755, 2.459779459942255, 2.62313667061291, 2.347015803812299],
    ),
    (
        [-2.5941977387396924, 1.2277732728932536, 0.5454038609862709, 0.01195045515215154],
        [1.2501806136784934, 1.4842110147379195, 1.1925508929689854, 1.1140736461417224],
    ),
    (
        [-1.4956782041287031, 2.326292807504243, 1.6439233955972608, 1.1104699897631412],
        [1.9700424536531382, 2.0181337724273307, 1.740133778721972, 1.867933489313171],
    ),
)
"""The first four rows' estimates and errors of each fixed search, read on main at 87422303,
before a grid carried lags."""

FIXED_CHECKS = (
    (0.5276381909547738, 3.159288370369233, 4, 9, 21.666842685412217, 1.1598081922003316),
    (0.011049291699283413, 3.8500181337709347, 4, 1, 21.666842685412217, 1.1598081922003316),
    (0.6482412060301508, 2.475650400088821, 4, 9, 21.0802494670828, 1.1653793412649984),
    (0.02352183824525294, 3.3159320411324855, 4, 1, 21.0802494670828, 1.1653793412649984),
    (0.6030150753768844, 2.3951964410057505, 6, 10, 142.81652639999538, 1.0076302555213594),
    (0.007286401549388052, 3.0729834552096307, 6, 1, 142.81652639999538, 1.0076302555213594),
    (0.7688442211055276, 2.5016008261074707, 6, 12, 122.00415948765308, 1.0215300268536194),
    (0.024645987617586004, 3.0529252813910985, 6, 1, 122.00415948765308, 1.0215300268536194),
    (0.678391959798995, 2.407826026638637, 4, 9, 47.16744227944768, 1.0322921009623884),
    (0.03362215169795059, 3.136157983482231, 4, 1, 47.16744227944768, 1.0322921009623884),
    (0.7889447236180904, 2.4699702451835885, 4, 9, 48.237201010483126, 1.029206502598274),
    (0.04964799639608002, 3.4150130204284657, 4, 1, 48.237201010483126, 1.029206502598274),
)
"""Each fixed search's check of a subject at t 1.5 with no unstored draw and with forty, at 0.95
over 199 resamples: its probability, bar, block, tail, independent periods and widest widening,
read on main at 87422303, before a check took a block."""


@pytest.mark.parametrize("index", range(6))
def test_no_lags_and_no_block_read_every_statistic_as_before_either_existed(index: int) -> None:
    """Every estimate, error and check of the fixed searches is the value read before a grid
    carried lags or a check took a block — to 1e-12, since two hosts' matrix products may
    round a last bit apart, and counts exactly — and a check that names the cube root of its
    periods is the check that names no block, to the last bit."""
    statistic, own, against, grid = fixed_searches()[index]
    estimates, errors = measure(statistic, own, against, grid)
    assert estimates[:4].tolist() == pytest.approx(FIXED_MEASURES[index][0], rel=1e-12)
    assert errors[:4].tolist() == pytest.approx(FIXED_MEASURES[index][1], rel=1e-12)
    for offset, unstored in enumerate((0, 40)):
        found = reality_check(
            statistic, own, against, grid, 1.5, unstored, 0.95, seed=7 + index, resamples=199
        )
        probability, bar, block, tail, effective, widest = FIXED_CHECKS[2 * index + offset]
        assert (found.block, found.tail, found.seed, found.resamples) == (
            block,
            tail,
            7 + index,
            199,
        )
        assert [found.probability, found.bar, found.effective, found.widest] == pytest.approx(
            [probability, bar, effective, widest], rel=1e-12
        )
        named = reality_check(
            statistic,
            own,
            against,
            grid,
            1.5,
            unstored,
            0.95,
            seed=7 + index,
            resamples=199,
            block=block_length(own.shape[-1]),
        )
        assert named == found


@pytest.mark.parametrize("index", range(6))
def test_a_grid_s_lags_read_each_long_run_factor_at_the_worst_of_them(index: int) -> None:
    """A ladder moves no estimate, and every error it reads is the largest its lags read one
    at a time — each lag held to a row's periods less one, a per-trade edge's to the periods
    that closed a trade — while a whole-window row read at its customary lag named is the row
    read at none, to the last bit."""
    statistic, own, against, grid = fixed_searches()[index]
    periods = own.shape[-1]
    customary = floor(4 * (periods / 100) ** (2 / 9))
    estimates, errors = measure(statistic, own, against, grid)
    ladder = (customary + 5, 2, periods // 4, 10 * periods)
    each = [measure(statistic, own, against, replace(grid, lags=(lag,)))[1] for lag in ladder]
    laddered, widest = measure(statistic, own, against, replace(grid, lags=ladder))
    assert laddered.tolist() == estimates.tolist()
    assert widest.tolist() == np.max(each, axis=0).tolist()
    assert widest.tolist() != errors.tolist()
    if statistic != "edge_bps":
        named = measure(statistic, own, against, replace(grid, lags=(customary,)))
        assert named[1].tolist() == errors.tolist()


@dataclass(frozen=True)
class Origins:
    """A forecast's decision instants as a grid reads its periods: the window's bounds and the
    instant of each origin, in order — no run, no returns."""

    bounds: tuple[int, int]
    period_ends_ns: tuple[int, ...]


def origins(periods: int, folds: int, short: float = 0.0) -> Origins:
    """`periods` decision instants a day apart at 20:00 UTC in a window of `folds` equal spans,
    the second span lacking `short` of its days — sessions the calendar opened and the catalog
    left empty — so its fold holds fewer origins than the others."""
    per = ceil(periods / (folds - short))
    span = per * folds
    days = [day for day in range(span) if not per <= day < per + round(short * per)][:periods]
    ends = tuple(at(START + timedelta(days=day), 20) for day in days)
    return Origins((midnight_ns(START), midnight_ns(START + timedelta(days=span))), ends)


def test_a_grid_is_laid_out_from_anything_with_bounds_and_period_ends() -> None:
    """A run's grid and the grid of its bounds and period ends alone are one grid, and a window
    whose second fold lost six of its ten days holds four origins there."""
    run = build_run((0.0,) * 61)
    assert layout(Origins(run.bounds, run.period_ends_ns), 4) == layout(run, 4)
    grid = layout(origins(34, 4, short=0.6), 4)
    assert grid is not None
    assert grid.counts == (10, 4, 10, 10) and grid.lags == ()
    assert replace(grid, lags=(10, 9)).counts == grid.counts


def test_a_check_draws_blocks_of_the_mean_length_it_is_given() -> None:
    """A named block is the one the draws and the widening are read at: over 250 periods of
    returns that persist as an AR(1) at 0.8, blocks of 28 carry more of the dependence than
    the cube root's 7, so the widening is smaller, and the draws are others."""
    grid = layout(build_run((0.0,) * 250), 4)
    assert grid is not None
    own = a_search(np.random.default_rng(2), "ar8", 0.0, 30, 250)[:, None, :] * 10.0
    cube = reality_check("contribution_bps", own, None, grid, 2.0, 0, 0.95, seed=3, resamples=199)
    long = reality_check(
        "contribution_bps", own, None, grid, 2.0, 0, 0.95, seed=3, resamples=199, block=28
    )
    assert (cube.block, long.block) == (7, 28)
    assert 1.0 < long.widest < cube.widest
    assert long.effective == cube.effective, "the independent periods are the window's"
    assert long.bar != cube.bar


def test_a_check_refuses_a_block_it_could_not_draw_a_null_from() -> None:
    """A mean block below one period starts no block after the first, of nought divides by
    nothing, and beyond a quarter of the periods leaves each resample a rotation or two of the
    window, whose null collapses onto the subject's reading: each is refused, naming the block
    and the periods, and a quarter of them is drawn."""
    grid = layout(build_run((0.0,) * 250), 4)
    assert grid is not None
    own = np.random.default_rng(4).standard_normal((20, 1, 250))
    for block in (0, -1, 63, 500):
        with pytest.raises(ValidationError, match=rf"block: {block} is not .* 250 periods \(62\)"):
            reality_check("skill", own, None, grid, 2.0, 0, 0.95, seed=1, resamples=99, block=block)
    edge = reality_check("skill", own, None, grid, 2.0, 0, 0.95, seed=1, resamples=99, block=62)
    assert edge.block == 62


# --- a forecast's skill ---------------------------------------------------------------------


T4_FIVE_PERCENT = -2.131846786326649 / sqrt(2.0)
"""The five per cent quantile of a Student's t of four degrees of freedom scaled to spread one."""


@dataclass(frozen=True)
class Forecast:
    """One design of forecast search: the loss it is scored by, how its trials relate, the
    persistence of every forecaster's errors (`phi`) and of the target's volatility (`vol`), its
    origins, deepest horizon and folds — the second fold lacking `short` of its days — the
    library its strongest naive is chosen from after the fact, how many trials it holds and how
    many of them are stored; and how its deflation reads it: at blocks of these multiples of the
    cube root of the origins, each at most a quarter of them, the grid and the subject's error
    at the ladder of lags or at the customary lag."""

    loss: str
    design: str = "independent"
    phi: float = 0.5
    vol: float = 0.95
    periods: int = 250
    deepest: int = 5
    folds: int = 4
    short: float = 0.0
    library: int = 1
    trials: int = 20
    stored: int = 0
    skew: float = 0.0
    resamples: int = 199
    blocks: tuple[int, ...] = (1, 2, 4)
    laddered: bool = True
    subject_laddered: bool = True


def persisting(rng: np.random.Generator, phi: float, shape: tuple[int, ...], skew: float) -> Any:
    """Noise of mean zero and spread one (`a_draw`), an AR(1) at `phi` along its last axis."""
    x = a_draw(rng, skew, shape)
    shock = x.copy()
    for step in range(1, shape[-1]):
        x[..., step] = phi * x[..., step - 1] + sqrt(1 - phi * phi) * shock[..., step]
    return x


def volatility(rng: np.random.Generator, sessions: int, vol: float) -> Any:
    """A HAR-type log-variance: each session's is `vol` times a blend of the last session's,
    the last week's and the last month's, plus a shock — after 300 sessions of burn-in, scaled
    to a spread of a half."""
    burn = 300
    x = np.zeros(sessions + burn)
    shocks = rng.standard_normal(sessions + burn)
    for s in range(22, sessions + burn):
        blend = 0.5 * x[s - 1] + 0.3 * x[s - 5 : s].mean() + 0.2 * x[s - 22 : s].mean()
        x[s] = vol * blend + shocks[s]
    x = x[burn:]
    return 0.5 * x / x.std()


def a_reading(rng: np.random.Generator, cell: Forecast) -> tuple[Any, Any, Any, float | None]:
    """One reading of a search shaped as `cell`: the outcomes (origins by horizons), the
    library's and the trials' forecasts of them (forecasters by origins by horizons) and the
    quantile level a pinball loss reads.

    Every forecaster — each library member and each trial — reports the target's functional
    under an error of one law, `0.35 (ζ + ν/2)`: `ζ` its own error on each target session, an
    AR(1) at `phi` across sessions shared by every origin that forecasts that session, so the
    horizons overlap, and `ν` its error at each origin and horizon. A mean is scaled by its
    `exp`, a quantile moved by the volatility times it, a probability's log-odds moved by it
    (at 0.6 in place of 0.35). So no trial is better than a library member in expectation, and
    the strongest member, chosen after the fact, is at least as good. The target is a lognormal
    of mean one times the variance for a mean (for `squared`, a gap that is nothing on three
    sessions in ten), a Student's t of four degrees times the volatility for a quantile, and an
    event whose log-odds follow the log-variance for a probability."""
    origins_n, deepest = cell.periods, cell.deepest
    sessions = origins_n + deepest
    target = np.arange(origins_n)[:, None] + np.arange(1, deepest + 1)[None, :]
    log_variance = volatility(rng, sessions, cell.vol)
    sigma = np.exp(log_variance / 2)
    functional = LOSSES[cell.loss].functional
    if functional == "mean":
        shock = np.exp(0.9 * rng.standard_normal(sessions) - 0.405)
        if cell.loss == "squared":
            shock = np.where(rng.random(sessions) < 0.3, 0.0, shock / 0.7)
        outcome, truth = sigma**2 * shock, sigma**2
    elif functional == "quantile":
        outcome = sigma * rng.standard_t(4, sessions) / sqrt(2.0)
        truth = sigma * T4_FIVE_PERCENT
    else:
        truth = -2.2 + 1.5 * log_variance
        outcome = (rng.random(sessions) < 1 / (1 + np.exp(-truth))).astype(np.float64)
    spread = 0.6 if functional == "probability" else 0.35
    shared = persisting(rng, cell.phi, (sessions,), cell.skew) if cell.design == "factor" else None

    def errors(count: int, factor: Any = None) -> Any:
        own = persisting(rng, cell.phi, (count, sessions), cell.skew)
        if factor is not None:
            own = sqrt(0.5) * own + sqrt(0.5) * factor
        return spread * (own[:, target] + 0.5 * a_draw(rng, cell.skew, (count, *target.shape)))

    def forecast(error: Any) -> Any:
        if functional == "mean":
            return truth[target] * np.exp(error)
        if functional == "quantile":
            return truth[target] + sigma[target] * error
        return 1 / (1 + np.exp(-(truth[target] + error)))

    naive = errors(cell.library, shared)
    if cell.design == "correlated":
        tried = errors(cell.trials, persisting(rng, cell.phi, (sessions,), cell.skew))
        naive = np.concatenate(
            [
                errors(1, persisting(rng, cell.phi, (sessions,), cell.skew))
                for _ in range(cell.library)
            ]
        )
    else:
        tried = errors(cell.trials, shared)
    forecasts = forecast(tried)
    if cell.design == "clones":
        clones = int(0.45 * cell.trials)
        forecasts[cell.trials - clones :] = forecasts[cell.trials - clones]
    elif cell.design in ("sparse", "scales"):
        share = (
            np.full(cell.trials, 0.2)
            if cell.design == "sparse"
            else np.exp(rng.uniform(np.log(0.05), 0.0, cell.trials))
        )
        moved = rng.random((cell.trials, origins_n, 1)) < share[:, None, None]
        forecasts = np.where(moved, forecasts, forecast(naive[0]))
    elif cell.design == "far":
        third = cell.trials // 3
        forecasts[:third] = forecast(2.5 * naive[0] + 0.2 * tried[:third])
        forecasts[third : 2 * third] = forecast(2.0 * tried[third : 2 * third])
    tau = 0.05 if functional == "quantile" else None
    return outcome[target], forecast(naive), forecasts, tau


@dataclass(frozen=True)
class Scored:
    """One reading of a forecast search as the product scores it: the reference the trials'
    answers are scored against, their runs, each trial's skill and error and its linearised
    atom (`kanso.criteria.skill`), on the reference's grid read at the ladder of lags."""

    reference: Reference
    runs: tuple[ForecastRun, ...]
    skill: np.ndarray
    error: np.ndarray
    atoms: np.ndarray
    grid: Layout


SKILLS_BY_LOSS = {found.loss: found for found in skill_objectives.REGISTRY.values()}
"""The skill objective of each loss."""


def scored(cell: Forecast, y: Any, naive: Any, forecasts: Any, tau: float | None) -> Scored:
    """A reading of `cell`'s search scored as a forecast is scored: the library's answers
    struck into a reference after the fact (`naive.strongest`, `fold_weights`), each trial's
    answers a run against it, its skill and error the objective's, its atom `skill.atoms`."""
    reference = a_reference(
        y,
        {f"m{index}": member for index, member in enumerate(naive)},
        loss=cell.loss,
        tau=tau,
        folds=cell.folds,
        short=cell.short,
    )
    runs = tuple(answered(reference, answers) for answers in forecasts)
    grid = skill_objectives.grid(runs[0], cell.folds)
    assert grid is not None
    objective = SKILLS_BY_LOSS[cell.loss]
    computed = np.asarray([objective.compute(run, reference) for run in runs])
    found = [skill_objectives.atoms(run, reference, grid) for run in runs]
    assert all(row is not None for row in found)
    return Scored(
        reference,
        runs,
        computed[:, 0],
        computed[:, 1],
        np.vstack([row for row in found if row is not None]),
        grid,
    )


def a_forecast_grid(cell: Forecast) -> Layout:
    """`cell`'s grid of origins, read at its ladder of lags (`skill.ladder`)."""
    grid = layout(origins(cell.periods, cell.folds, cell.short), cell.folds)
    assert grid is not None
    return replace(grid, lags=skill_objectives.ladder(cell.periods, cell.deepest))


@pytest.mark.parametrize("loss", sorted(LOSSES))
def test_a_resample_reads_a_forecast_s_skill_as_its_computation_does(loss: str) -> None:
    """On the identity resample, the skill statistic on each trial's linearised atom is the
    skill objective's computation — the skill, the mean of its per-horizon shares, and its
    error, the variance of the influence times its long-run factor at the worst of the ladder,
    over each fold's count, `sqrt(Σ_k s² λ / n_k) / F` — on folds of 89, 36, 89 and 86 origins,
    the baseline chosen after the fact from a library of four."""
    cell = Forecast(loss, library=4, periods=300, short=0.6, trials=6)
    y, naive, forecasts, tau = a_reading(np.random.default_rng(11), cell)
    read = scored(cell, y, naive, forecasts, tau)
    assert read.grid.counts == (89, 36, 89, 86) and read.grid.lags == (10, 9, 18)
    assert read.grid == a_forecast_grid(cell), "a forecast's grid is a card's, at the ladder"
    weights = read.reference.weights[read.reference.scored]
    influence = read.atoms - read.skill[:, None]
    assert np.abs(influence @ weights).max() < 1e-12, "the weights sum the influence to nought"

    estimate, error = measure("skill", read.atoms[:, None, :], None, read.grid)

    assert estimate.tolist() == pytest.approx(read.skill.tolist(), rel=1e-12, abs=1e-12)
    assert error.tolist() == pytest.approx(read.error.tolist(), rel=1e-12)
    expected = [
        sqrt(sum(variances_of_means(row.tolist(), read.grid.counts, read.grid.lags)))
        / len(read.grid.counts)
        for row in influence
    ]
    assert error.tolist() == pytest.approx(expected, rel=1e-12)


def test_a_forecast_s_skill_is_a_contribution_s_arithmetic_on_its_one_channel() -> None:
    """The skill statistic is a contribution's on its channel, the atom: its estimate and error
    to the last bit, recentred at the window's mean, read for persistence off the channel
    itself, and checked against the same null."""
    grid = a_forecast_grid(Forecast("qlike", periods=120, short=0.6))
    atom = np.random.default_rng(12).standard_normal((5, 1, 120))
    skill = measure("skill", atom, None, grid)
    contribution = measure("contribution_bps", atom, None, grid)
    assert [part.tolist() for part in skill] == [part.tolist() for part in contribution]
    assert PLUGINS["skill"](atom, None, grid).tolist() == atom[:, 0, :].mean(axis=-1).tolist()
    by_skill, by_contribution = (
        persistence(statistic, atom, None, 5) for statistic in ("skill", "contribution_bps")
    )
    assert by_skill.common.tolist() == by_contribution.common.tolist()
    assert by_skill.own_widen.tolist() == by_contribution.own_widen.tolist()
    checks = [
        reality_check(statistic, atom, None, grid, 2.0, 3, 0.95, seed=4, resamples=99, block=8)
        for statistic in ("skill", "contribution_bps")
    ]
    assert checks[0] == checks[1]


def test_a_series_long_run_variance_is_read_the_two_ways_the_widening_reads_it() -> None:
    """Four AR(1) series at 0.8 over 20,000 periods, whose long-run variance is nine times
    their variance, read about nine both ways; white noise about one; a series whose
    neighbours disagree reads under one by its flat-top window and one as an AR(1), whose
    autocorrelation is held at nought or above; and a series that does not vary, one."""
    rng = np.random.default_rng(13)
    flat_top, model = long_run_readings(a_search(rng, "ar8", 0.0, 4, 20_000))
    assert flat_top.tolist() == pytest.approx([9.0] * 4, rel=0.15)
    assert model.tolist() == pytest.approx([9.0] * 4, rel=0.1)
    flat_top, model = long_run_readings(rng.standard_normal((3, 20_000)))
    assert flat_top.tolist() == pytest.approx([1.0] * 3, abs=0.1)
    assert model.tolist() == pytest.approx([1.0] * 3, abs=0.1)
    flat_top, model = long_run_readings(np.asarray([[1.0, -1.0] * 100, [2.0] * 200]))
    assert flat_top[0] < 1.0 == model[0]
    assert (flat_top[1], model[1]) == (1.0, 1.0)


def test_a_hold_out_s_one_series_is_read_alone_and_rows_against_one_another() -> None:
    """One series by its periods reads one value each way, the value it reads as the only row;
    passed beside a series a billion times wider, it varies by under a trillionth of that
    one's variance and reads as a series that does not vary."""
    series = a_search(np.random.default_rng(14), "ar8", 0.0, 1, 2_000)[0]
    alone = long_run_readings(series)
    as_row = long_run_readings(series[None, :])
    assert [part.shape for part in alone] == [(), ()]
    assert [float(part) for part in alone] == [float(part[0]) for part in as_row]
    assert float(alone[1]) > 4.0
    beside = long_run_readings(np.stack([series * 1e9, series]))
    assert [float(part[1]) for part in beside] == [1.0, 1.0]
    assert [float(part[0]) for part in beside] == pytest.approx([float(p) for p in alone])


# --- the draws ------------------------------------------------------------------------------


def test_the_stationary_bootstrap_draws_blocks_of_its_mean_length() -> None:
    rng = np.random.default_rng(3)
    drawn = np.stack([stationary(rng, 200, 7) for _ in range(400)])
    assert drawn.min() >= 0 and drawn.max() < 200
    breaks = np.count_nonzero(np.diff(drawn, axis=1) % 200 != 1) + len(drawn)
    assert breaks / len(drawn) == pytest.approx(200 / 7, rel=0.08), "a block every seven"
    counts = np.bincount(drawn.ravel(), minlength=200)
    assert counts.min() > 0.7 * counts.mean(), "every period drawn about as often"
    assert [block_length(n) for n in (1, 44, 250, 700)] == [1, 4, 7, 9]


def test_the_seed_names_the_rows_and_the_draws() -> None:
    first = seed_of(("a", "b"), "sharpe", 999, 4)
    assert first == seed_of(("a", "b"), "sharpe", 999, 4)
    assert (
        len({first, seed_of(("b", "a"), "sharpe", 999, 4), seed_of(("a",), "sharpe", 999, 4)}) == 3
    )
    assert first != seed_of(("a", "b"), "edge_bps", 999, 4) != seed_of(("a", "b"), "sharpe", 499, 4)


def noise(rows: int, periods: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).standard_normal((rows, 1, periods)) * 10.0


def test_a_check_reproduces_and_its_bar_is_where_its_probability_reaches_the_level() -> None:
    grid = layout(build_run((0.0,) * 60), 4)
    assert grid is not None
    own = noise(30, 60, 1)
    first = reality_check("contribution_bps", own, None, grid, 3.0, 0, 0.95, seed=11, resamples=199)
    again = reality_check("contribution_bps", own, None, grid, 3.0, 0, 0.95, seed=11, resamples=199)
    assert first == again, "seeded: the lane, the child and the certificate read one null"
    above = reality_check(
        "contribution_bps", own, None, grid, first.bar + 1e-9, 0, 0.95, seed=11, resamples=199
    )
    below = reality_check(
        "contribution_bps", own, None, grid, first.bar - 1e-6, 0, 0.95, seed=11, resamples=199
    )
    assert above.probability >= 0.95 > below.probability
    priced = reality_check(
        "contribution_bps", own, None, grid, 3.0, 50, 0.95, seed=11, resamples=199
    )
    assert priced.stored == first.stored and priced.unstored < 1.0 == first.unstored
    assert priced.probability == pytest.approx(priced.stored * priced.unstored)
    assert priced.bar > first.bar, "fifty more draws raise the bar"


def test_a_row_whose_fold_closed_no_trade_is_read_without_a_warning() -> None:
    """A trial that traded in one fold of four has no periods of trades in the other three, and
    the error of each of those folds' edges is read over no lag at all, without dividing by
    nothing on the way."""
    grid = layout(build_run((0.0,) * 40), 4)
    assert grid is not None
    rng = np.random.default_rng(4)
    own = np.zeros((2, 2, 40))
    own[:, 1, :] = rng.poisson(1.5, (2, 40))
    own[1, 1, 10:] = 0.0
    own[:, 0, :] = rng.standard_normal((2, 40)) * np.sqrt(own[:, 1, :])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        reality_check("edge_bps", own, None, grid, 2.0, 0, 0.95, seed=3, resamples=99)
        reality_check("edge_bps", own, own[0], grid, 2.0, 0, 0.95, seed=3, resamples=19)
    for periods, folds in ((2, 1), (4, 2)):
        tiny = layout(build_run((0.0,) * periods), folds)
        assert tiny is not None
        checked = reality_check(
            "contribution_bps", noise(2, periods, 1), None, tiny, 1.0, 0, 0.95, seed=1, resamples=19
        )
        assert checked.effective < EFFECTIVE


def test_a_row_that_reads_little_or_no_error_on_a_resample_does_not_set_the_bar() -> None:
    """Two trials of a recorded search that traded on a handful of periods of seven hundred
    and twenty and lost on them overall. The first, drawn without either of its two periods —
    a third of the resamples — reads nought with no error, above its window's mean by nothing
    it could be studentized by: it has no t there, as a card with no error is never a subject a
    deflation judges, where read as infinity it set a recorded search's bar at 43 errors. The
    second, drawn with its small loss and without its large one, reads an error a twentieth of
    its own over a deviation the large loss made: its t is struck over a quarter of its row's
    error, where over its own it set a recorded search's bar at 9.7."""
    grid = layout(build_run((0.0,) * 720), 4)
    assert grid is not None
    own = noise(28, 720, 3)
    sparse = np.zeros((2, 1, 720))
    sparse[0, 0, 100], sparse[0, 0, 500] = 241.6, -489.0
    sparse[1, 0, [50, 250, 400, 650]] = (151.7, -21.5, -60.7, -407.5)
    alone = reality_check("contribution_bps", own, None, grid, 3.45, 0, 0.95, seed=5)
    beside = reality_check(
        "contribution_bps", np.concatenate([own, sparse]), None, grid, 3.45, 0, 0.95, seed=5
    )

    assert beside.bar < 4.0 and abs(beside.bar - alone.bar) < 0.3
    assert beside.probability >= 0.95


def test_the_deflation_gate_falls_back_where_the_rows_or_the_window_cannot_price_the_search() -> (
    None
):
    """The gate resamples at any row count when `unstored == 0` and at twenty or more rows with
    `tail >= 10` when `unstored > 0`; it falls back to `expected_maximum` with `resampled`
    naming why on no reader, no series, `< 15` periods, `< 20` rows beside unstored draws,
    `< 15` independent periods under persistence, or `tail < 10`."""
    rng = np.random.default_rng(7)
    hyp = make_hyp(
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    runs = [
        build_run(
            tuple(float(v) * 20.0 + (6.0 if row == 0 else 0.0) for v in rng.standard_normal(44))
        )
        for row in range(25)
    ]
    subject = runs[0]
    grid = layout(subject, 4)
    assert grid is not None
    stacked = np.concatenate([atoms("contribution_bps", r, grid)[None] for r in runs], axis=0)
    metrics = measure("contribution_bps", stacked, None, grid)[0].tolist()

    def series_of(own: np.ndarray, *, covered: int | None = None) -> TrialSeries:
        keys = tuple(f"sha_{i}" for i in range(len(own)))
        return TrialSeries(
            statistic="contribution_bps",
            own=own,
            against=None,
            layout=grid,
            subject=0,
            keys=keys,
            covered=len(own) if covered is None else covered,
            excluded={},
        )

    def evaluate(**overrides: Any) -> Any:
        defaults: dict[str, Any] = {
            "hyp": hyp,
            "stage": "cert",
            "params": {"min_probability": 0.95},
            "research_run": subject,
            "research_folds": 4,
            "trial_metrics": metrics,
        }
        return deflated_contribution.evaluate(context(subject, **{**defaults, **overrides}))

    no_reader = evaluate(trials=25)
    assert no_reader.evidence["method"] == "expected_maximum"
    assert "no reader" in str(no_reader.evidence["resampled"])

    no_series = evaluate(trials=25, trial_series=lambda _f: None)
    assert no_series.evidence["method"] == "expected_maximum"
    assert "kept no measurement" in str(no_series.evidence["resampled"])

    short_run = build_run(tuple(float(v) * 20.0 + 6.0 for v in rng.standard_normal(12)))
    short_grid = layout(short_run, 4)
    assert short_grid is not None
    short_atoms = atoms("contribution_bps", short_run, short_grid)
    assert short_atoms is not None
    short_ts = TrialSeries(
        statistic="contribution_bps",
        own=np.stack([short_atoms, short_atoms * 0.5]),
        against=None,
        layout=short_grid,
        subject=0,
        keys=("s0", "s1"),
        covered=2,
        excluded={},
    )
    too_short = deflated_contribution.evaluate(
        context(
            short_run,
            hyp=hyp,
            stage="cert",
            params={"min_probability": 0.95},
            research_run=short_run,
            research_folds=4,
            trial_metrics=metrics[:2],
            trials=2,
            trial_series=lambda _f: short_ts,
        )
    )
    assert too_short.evidence["method"] == "expected_maximum"
    assert "12 periods, fewer than 15" in str(too_short.evidence["resampled"])

    two_stored_all_covered = evaluate(
        trial_metrics=metrics[:2],
        trials=2,
        trial_series=lambda _f: series_of(stacked[:2]),
    )
    assert two_stored_all_covered.evidence["method"] == "reality_check"
    assert two_stored_all_covered.evidence["unstored"] == 0

    few_rows_unstored = evaluate(
        trial_metrics=metrics[:5],
        trials=9,
        trial_series=lambda _f: series_of(stacked[:5]),
    )
    assert few_rows_unstored.evidence["method"] == "expected_maximum"
    assert "5 stored rows, fewer than 20" in str(few_rows_unstored.evidence["resampled"])

    thin_tail = evaluate(
        trial_metrics=metrics[:20],
        trials=500,
        trial_series=lambda _f: series_of(stacked[:20]),
    )
    assert thin_tail.evidence["method"] == "expected_maximum"
    assert "fewer than 10" in str(thin_tail.evidence["resampled"])

    backed_unstored = evaluate(
        trials=30,
        trial_series=lambda _f: series_of(stacked),
    )
    assert backed_unstored.evidence["method"] == "reality_check"
    assert backed_unstored.evidence["unstored"] == 5
    assert float(str(backed_unstored.evidence["unstored_probability"])) < 1.0

    persistent = a_search(np.random.default_rng(9), "ar9", 0.0, 20, 44)[:, None, :] * 20.0
    persistent_ts = series_of(persistent)
    persisting = evaluate(
        trial_metrics=measure("contribution_bps", persistent, None, grid)[0].tolist(),
        trials=20,
        trial_series=lambda _f: persistent_ts,
    )
    assert persisting.evidence["method"] == "expected_maximum"
    assert "independent periods, fewer than 15" in str(persisting.evidence["resampled"])

    sharpe_hyp = make_hyp(
        horizon="1d", objective={"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    sharpe_own = np.concatenate([atoms("sharpe", r, grid)[None] for r in runs[:4]], axis=0)
    sharpe_ts = TrialSeries(
        statistic="sharpe",
        own=sharpe_own,
        against=None,
        layout=grid,
        subject=0,
        keys=("k0", "k1", "k2", "k3"),
        covered=4,
        excluded={},
    )
    sharpe_checked = deflated_sharpe.evaluate(
        context(
            subject,
            hyp=sharpe_hyp,
            stage="cert",
            params={"min_dsr": 0.95},
            research_run=subject,
            research_folds=4,
            trial_metrics=measure("sharpe", sharpe_own, None, grid)[0].tolist(),
            trials=4,
            trial_series=lambda _f: sharpe_ts,
        )
    )
    assert sharpe_checked.evidence["method"] == "reality_check"


# --- the level ------------------------------------------------------------------------------


def a_draw(rng: np.random.Generator, skew: float, shape: tuple[int, ...]) -> np.ndarray:
    """Noise of mean zero and spread one: normal, or a negated centred gamma of skewness
    `skew`, as a book that collects small gains and takes rare large losses."""
    if skew == 0.0:
        return rng.standard_normal(shape)
    k = 4.0 / skew**2
    return -(rng.standard_gamma(k, shape) - k) / sqrt(k)


def a_search(
    rng: np.random.Generator,
    design: str,
    skew: float,
    trials: int,
    periods: int,
) -> np.ndarray:
    """`trials` series of noise over `periods` periods, shaped as a review shaped them: `arN`
    makes each trial's own series an AR(1) at φ 0.N, before any factor joins it."""
    x = a_draw(rng, skew, (trials, periods))
    if "ar" in design:
        phi = int(design[design.index("ar") + 2]) / 10
        shock = x.copy()
        for period in range(1, periods):
            x[:, period] = phi * x[:, period - 1] + sqrt(1 - phi * phi) * shock[:, period]
    if design.startswith("factor"):
        x = sqrt(0.5) * x + sqrt(0.5) * a_draw(rng, skew, (1, periods))
    elif design == "cash":
        x = x * (rng.random((trials, periods)) < 0.3)
    elif design == "scales":
        x = x * np.exp(rng.normal(0.0, 0.5, (trials, 1)))
    elif design == "twice":
        x[: int(0.45 * trials)] *= 2.0
    elif design == "clones":
        clones = int(0.45 * trials)
        x[trials - clones :] = x[trials - clones : trials - clones + 1]
    return x


def gate_passes(
    statistic: str,
    series: np.ndarray,
    grid: Layout,
    *,
    stored: int,
    seed: int,
    resamples: int,
) -> tuple[bool, bool]:
    """Whether the correction passes the best of a search at 0.95, and whether it judged by
    the reality check rather than the fallback, decided as the gate decides it: every trial of
    `series` a draw of the search, `stored` of them — the best among them — the rows the store
    kept and the rest priced by their count; the reality check at blocks of the cube root of
    the periods, or, where the rows' windows hold too few independent periods or cannot price
    the rest, the expected maximum of the search from the spread of every trial's estimate
    (`variance` for a Sharpe, `robust_variance` else). A forecast's search is judged by the
    gate itself (`skill_passes`)."""
    estimates, errors = measure(statistic, series, None, grid)
    best = int(np.argmax(estimates))
    if not errors[best] > 0:
        return False, False
    order = np.concatenate(([best], np.setdiff1d(np.arange(len(series)), [best])))
    unstored = len(series) - stored

    def expected() -> tuple[bool, bool]:
        spread = (variance if statistic == "sharpe" else robust_variance)(estimates.tolist())
        bar = expected_maximum(spread, len(series))
        return NormalDist().cdf((float(estimates[best]) - bar) / float(errors[best])) >= 0.95, False

    if unstored and stored < UNSTORED_ROWS:
        return expected()
    found = reality_check(
        statistic,
        series[order[:stored]],
        None,
        grid,
        float(estimates[best] / errors[best]),
        unstored,
        0.95,
        seed=seed,
        resamples=resamples,
    )
    if found.effective < EFFECTIVE or (unstored and found.tail < TAIL):
        return expected()
    return found.probability >= 0.95, True


@dataclass(frozen=True)
class Cell:
    """One design of search: its objective, its shape and how many of its trials are stored."""

    statistic: str
    design: str
    skew: float
    periods: int
    folds: int = 4
    trials: int = 60
    stored: int = 0
    resamples: int = 199


def passes(cell: Cell, searches: int, seed: int) -> tuple[int, int]:
    """How many of `searches` seeded searches of noise shaped as `cell` the gate passes, and
    how many of them the reality check judged rather than the fallback."""
    rng = np.random.default_rng(seed)
    grid = layout(build_run((0.0,) * cell.periods), cell.folds)
    assert grid is not None
    hits = resampled = 0
    for search in range(searches):
        if cell.statistic == "edge_bps":
            count = rng.poisson(1.2, (cell.trials, cell.periods)).astype(np.float64)
            edges = a_draw(rng, cell.skew, (cell.trials, cell.periods)) * np.sqrt(count) * 10.0
            series = np.stack([edges, count], axis=1)
        else:
            drawn = a_search(rng, cell.design, cell.skew, cell.trials, cell.periods)
            series = drawn[:, None, :] * 10.0
        passed, by_rows = gate_passes(
            cell.statistic,
            series,
            grid,
            stored=cell.stored or cell.trials,
            seed=search,
            resamples=cell.resamples,
        )
        hits += passed
        resampled += by_rows
    return hits, resampled


def skill_passes(cell: Forecast, searches: int, seed: int) -> tuple[int, int]:
    """How many of `searches` seeded searches of null forecasters shaped as `cell` the
    product's `deflated_skill` passes at 0.95, and how many of them it judged by the reality
    check rather than the fallback: each search's answers scored against its reference, its
    best by skill the subject, every trial a draw and `stored` of them — the best among them —
    the rows the store kept, read at `resamples` per block.

    A cell departing from the product says so and is read through the product's own seams:
    `blocks` other than the ladder's multiples (`forecast.MULTIPLES`), a null read at the
    customary lag (`laddered`, the rows' grid), or a subject whose error is read there
    (`subject_laddered`, `skill.ladder`)."""
    rng = np.random.default_rng(seed)
    hyp = make_forecast_hyp(
        objective={"id": SKILLS_BY_LOSS[cell.loss].id, "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    toolbox = import_module("kanso.criteria.gates")
    hits = resampled = 0
    with pytest.MonkeyPatch.context() as patch:
        if cell.resamples != toolbox.RESAMPLES:
            patch.setattr(toolbox, "RESAMPLES", cell.resamples)
            patch.setattr(
                toolbox, "reality_check", partial(reality_check, resamples=cell.resamples)
            )
        patch.setattr(forecast_gates, "MULTIPLES", cell.blocks)
        for search in range(searches):
            y, naive, forecasts, tau = a_reading(rng, cell)
            with pytest.MonkeyPatch.context() as laddering:
                read = scored(cell, y, naive, forecasts, tau)
                rows = read.grid if cell.laddered else replace(read.grid, lags=())
                if not cell.subject_laddered:
                    laddering.setattr(skill_objectives, "ladder", lambda _periods, _deepest: ())
                best = int(np.argmax(read.skill))
                order = [best, *(row for row in range(cell.trials) if row != best)]
                kept = order[: cell.stored or cell.trials]
                series = TrialSeries(
                    statistic=skill_objectives.STATISTIC,
                    own=read.atoms[kept][:, None, :],
                    against=None,
                    layout=rows,
                    subject=0,
                    keys=tuple(f"{seed}:{search}:{row}" for row in kept),
                    covered=len(kept),
                    excluded={},
                )
                result = deflated_skill.evaluate(
                    context(
                        read.runs[best].card(),
                        hyp=hyp,
                        construct="forecast",
                        stage="cert",
                        params={"min_probability": 0.95},
                        research_folds=cell.folds,
                        research_forecast=ForecastReading(read.runs[best], read.reference),
                        trial_metrics=tuple(read.skill.tolist()),
                        trials=cell.trials,
                        trial_series=lambda _folds, held=series: held,
                    )
                )
            hits += bool(result.passed)
            resampled += result.evidence["method"] == "reality_check"
    return hits, resampled


def held(
    cells: Sequence[Cell | Forecast],
    searches: int,
    *,
    min_resampled: float = 0.0,
    max_resampled: float = 1.0,
) -> None:
    """Every cell passes noise at or under 0.05 within three of its draws' errors, and all of
    them together at or under it within 2.33 of the pooled error — one-sided at 0.99."""
    outcomes = [
        skill_passes(cell, searches, seed=index)
        if isinstance(cell, Forecast)
        else passes(cell, searches, seed=index)
        for index, cell in enumerate(cells)
    ]
    for cell, (count, resampled) in zip(cells, outcomes, strict=True):
        assert min_resampled <= resampled / searches <= max_resampled, (cell, resampled)
        assert count / searches <= 0.05 + 3 * sqrt(0.05 * 0.95 / searches), (cell, count)
    counts = [count for count, _ in outcomes]
    total = searches * len(cells)
    pooled = sum(counts) / total
    assert pooled <= 0.05 + 2.33 * sqrt(0.05 * 0.95 / total), (pooled, counts)


SEARCHES = 400
"""Searches of noise per cell of the designs the reviews built."""

CONTRIBUTIONS = [
    *(
        Cell("contribution_bps", design, skew, 44)
        for design in ("independent", "twice", "clones", "factor", "scales", "cash")
        for skew in (0.0, -1.0)
    ),
    *(
        Cell("contribution_bps", design, -1.0, 250)
        for design in ("independent", "clones", "factor")
    ),
]
"""Every review's design over 44 periods, normal and skewed; the three that bore longest on
the rules before, skewed, over 250."""


def test_contribution_searches_of_noise_pass_at_or_under_the_complement() -> None:
    """A contribution over four folds, sixty trials, every one stored: fifteen designs, each
    at or under 0.083 of 400 searches and all 6,000 together at or under 0.057."""
    held(CONTRIBUTIONS, SEARCHES)


def test_twelve_fold_sharpe_searches_of_noise_pass_at_or_under_the_complement() -> None:
    """A Sharpe over twelve folds of three years of weeks, where a mean of fold Sharpes on the
    window's degrees of freedom passed noise 0.063 to 0.079 of the time."""
    held(
        [
            Cell("sharpe", design, skew, 156, 12)
            for design in ("independent", "twice")
            for skew in (0.0, -1.0)
        ],
        SEARCHES,
    )


def test_per_trade_edge_searches_of_noise_pass_at_or_under_the_complement() -> None:
    """A per-trade edge over periods holding a Poisson count of trades each, some none."""
    held([Cell("edge_bps", "independent", skew, 120) for skew in (0.0, -1.0)], SEARCHES)


def test_trials_the_store_never_kept_are_priced_at_or_under_the_complement() -> None:
    """Half of a search of a hundred stored nowhere: the best of all of them is judged on
    the fifty rows the store kept and the count of the rest."""
    held(
        [
            Cell("contribution_bps", "independent", skew, 44, trials=100, stored=50)
            for skew in (0.0, -1.0)
        ],
        SEARCHES,
    )


FEW = [
    *(
        Cell(
            "contribution_bps",
            "independent",
            skew,
            periods,
            trials=trials,
            stored=stored,
            resamples=999,
        )
        for stored in (1, 2, 5, 20)
        for trials in (200, 1000)
        for periods in (44, 250)
        for skew in (0.0, -1.0)
    ),
    *(
        Cell(
            "contribution_bps",
            "independent",
            -1.0,
            44,
            trials=stored + rest,
            stored=stored,
            resamples=999,
        )
        for stored, rest in ((1, 4), (5, 20))
    ),
]
"""A best stored among too few rows (`< 20`), or among rows whose pooled t cannot reach the bar
the unstored draws set, at the resamples the gate draws: every cell falls back."""


def test_a_search_the_store_kept_few_rows_of_passes_at_or_under_the_complement() -> None:
    """With one stored row of 200 trials over 44 skewed periods, the normal's tail priced the
    rest and noise passed 0.22; with five, 0.096; with one of five or five of twenty-five, the
    selected best thinned the pooled right tail (0.084 and 0.075). Each of 34 cells falls back
    and stays at or under 0.115 of 100 searches, all 3,400 at or under 0.059."""
    held(FEW, 100, max_resampled=0.0)


EDGE_OF_TAIL = [
    Cell(
        "contribution_bps",
        "independent",
        -1.0,
        44,
        trials=stored + rest,
        stored=stored,
        resamples=999,
    )
    for stored, rest in ((20, 80), (30, 120), (40, 160))
]
"""Twenty or more stored rows whose pooled resamples just reach the bar the unstored draws set:
priced by the rows, not the fallback."""


def test_unstored_draws_the_rows_can_just_price_pass_at_or_under_the_complement() -> None:
    held(EDGE_OF_TAIL, 300, min_resampled=0.8)


PERSISTING = [
    *(
        Cell("contribution_bps", f"ar{phi}", 0.0, periods)
        for phi in (3, 5, 8)
        for periods in (44, 250)
    ),
    Cell("contribution_bps", "factor_ar3", 0.0, 44),
    Cell("contribution_bps", "factor_ar2", 0.0, 250),
    *(Cell("sharpe", f"ar{phi}", 0.0, 156, 12) for phi in (3, 5)),
]
"""Trials whose returns persist — AR(1) at φ 0.3, 0.5 and 0.8 — alone, and beside a factor
every trial shares, where each trial's own dependence is diluted out of sight."""


def test_searches_whose_returns_persist_pass_at_or_under_the_complement() -> None:
    """Resampled in blocks of the cube root of the window, an AR(1) at φ 0.5 passed noise 0.08
    over 44 periods and at φ 0.8 0.21 to 0.27; beside a shared factor, at φ 0.5, 0.098."""
    held(PERSISTING, 300)


SKILLS = [
    Forecast("qlike", phi=0.0),
    Forecast("qlike", phi=0.95),
    Forecast("qlike", "factor", phi=0.9),
    Forecast("qlike", "correlated", skew=-1.0, short=0.6),
    Forecast("qlike", "clones", skew=-1.0, short=0.6),
    Forecast("qlike", "scales", short=0.6),
    Forecast("qlike", "far", library=4),
    Forecast("qlike", "sparse", phi=0.9),
]
"""Searches of null forecasters scored by QLIKE over 250 origins at horizons one to five, the
target's volatility persisting at 0.95: independent trials whose errors persist not at all and
at 0.95; trials beside a factor every forecaster shares at 0.9; trials sharing a factor of
their own, a block of clones, and trials that leave the naive on a share of origins from a
twentieth to all, so of unequal scale — those three on folds one of which lost three-fifths of
its origins, the first two skewed to −1; a third of trials amplifying the first naive's error
and a third twice as wide, far from a skill of nought on both sides of the covariance of their
differentials with the baseline's loss, the baseline the strongest of four chosen after the
fact; and sparse trials, each leaving the naive on a fifth of origins, whose errors persist at
0.9."""

SKILL_LOSSES = [
    Forecast("squared", "far"),
    Forecast("squared", phi=0.9),
    Forecast("pinball", phi=0.9),
    Forecast("brier", phi=0.9),
    Forecast("log", phi=0.9, deepest=10),
]
"""The other losses, their errors persisting at 0.9: a squared gap that is nothing on three
sessions in ten — far from nought and alone — a five per cent quantile of a heavy-tailed
return, and an event scored by Brier at horizons one to five and by log at one to ten."""

SKILL_SEARCHES = 120
"""Searches of null forecasters per cell: each reads three blocks of 199 resamples."""


def test_skill_searches_of_null_forecasters_pass_at_or_under_the_complement() -> None:
    """Deflated as a forecast's deflation reads it — the reality check at blocks of the cube
    root of the origins, twice and four times it, the smallest probability of the three, the
    grid and the subject read at the ladder of lags — every design of null search passes at or
    under the complement. At 120 searches a cell, `held` bounds each cell at 0.110 and the
    eight together at 0.066, so these cells catch a deflation that passes noise grossly; the
    ladder's own design, below, catches one that reads the ladder short."""
    held(SKILLS, SKILL_SEARCHES, min_resampled=0.9)


def test_skill_under_every_loss_passes_at_or_under_the_complement() -> None:
    """Every other loss, deflated the same way, passes at or under the complement: at 120
    searches a cell, `held` bounds each cell at 0.110 and the five together at 0.071."""
    held(SKILL_LOSSES, SKILL_SEARCHES, min_resampled=0.9)


LADDER_HOLDS = Forecast("qlike", phi=0.95, deepest=10)
"""Searches of null forecasters scored by QLIKE over 250 origins at horizons one to ten, every
forecaster's errors and the target's volatility persisting at 0.95: the design whose loss
differentials persist farthest past the customary lag, where the ladder of lags (20, 14 and 16
there), and not the blocks, is what holds the level."""

LADDER_SEARCHES = 1_000
"""Searches of that design: enough to tell a deflation that passes noise about 0.03 from one
that passes it about 0.07 by the level between them, which lies 3.7 of the first's draws'
errors above it and 2.5 of the second's below."""


def test_where_errors_outlast_the_customary_lag_the_ladder_holds_the_level() -> None:
    """Deflated as a forecast's deflation reads it, these searches pass at or under the level
    itself — not within three errors of it, as the cells above may — and the same searches
    deflated at the customary lag, the grid and the subject alike, pass over it: so the suite
    fails where the ladder stops reaching an error, or where a deflation reads it short. At
    seed 3, through the gate, they passed 29 and 73 of 1,000; one check at the cube root's blocks
    alone passed 31 and 76 of them, so the blocks move the rate little."""
    count, resampled = skill_passes(LADDER_HOLDS, LADDER_SEARCHES, seed=3)
    short, _ = skill_passes(
        replace(LADDER_HOLDS, laddered=False, subject_laddered=False), LADDER_SEARCHES, seed=3
    )
    assert resampled >= 0.9 * LADDER_SEARCHES, resampled
    assert count <= 0.05 * LADDER_SEARCHES < short, (count, short)


def test_skill_trials_the_store_never_kept_are_priced_at_or_under_the_complement() -> None:
    """Twenty stored trials of sixty, the rest priced by their count, at the 999 resamples the
    gate draws, whose pooled tail reaches the bar where 199 do not."""
    held([Forecast("qlike", trials=60, stored=20, resamples=999)], 100, min_resampled=0.8)


def test_a_check_that_does_not_carry_the_persistence_fails_the_suite(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The suite can fail. Drawn at one block of the cube root of the origins and read at the
    customary lag, with its resampled deviations no longer widened for the persistence the
    blocks do not carry, the check passes searches of null forecasters whose errors persist at
    0.95 over horizons one to ten more often than any cell above may; widened, one block at
    the customary lag passed 76 of the 1,000 searches the ladder's design reads above."""
    monkeypatch.setattr(Persistence, "widened", lambda self, deviations, drawn: deviations)
    cell = Forecast(
        "qlike", phi=0.95, deepest=10, blocks=(1,), laddered=False, subject_laddered=False
    )
    count, _ = skill_passes(cell, 300, seed=1)
    assert count / 300 > 0.05 + 3 * sqrt(0.05 * 0.95 / 300), count


def test_a_subject_read_short_of_its_null_fails_the_suite() -> None:
    """The suite can fail. A subject whose error is read at the customary lag, judged against
    a null read at the ladder, passes searches of null forecasters whose errors persist at 0.95
    over horizons one to ten more often than any cell above may: the card's error and the check
    must read one ladder, which `measure` on the identity resample holds them to."""
    cell = Forecast("qlike", phi=0.95, deepest=10, blocks=(1,), subject_laddered=False)
    count, _ = skill_passes(cell, 400, seed=2)
    assert count / 400 > 0.05 + 3 * sqrt(0.05 * 0.95 / 400), count
