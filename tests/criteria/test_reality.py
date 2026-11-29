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
from datetime import timedelta
from math import sqrt

import numpy as np
import pytest

from kanso.criteria.objectives import REGISTRY
from kanso.criteria.reality import (
    atoms,
    block_length,
    layout,
    measure,
    reality_check,
    seed_of,
    stationary,
)
from kanso.criteria.run import CardRun
from tests.criteria.builders import START, at, build_run, trade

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
    included."""
    objective = REGISTRY[objective_id]
    run, host = a_run(periods, periods + folds, sparse=sparse), a_run(periods, 7 * periods)
    grid = layout(run, folds)
    assert grid is not None
    own = atoms(objective.statistic, run, grid)
    against = None if objective.mode == "absolute" else atoms(objective.statistic, host, grid)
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
    run = build_run((1.0,) * 8)
    grid = layout(run, 4)
    assert grid is not None and grid.counts == (2, 2, 2, 2)
    late = build_run((1.0,) * 8, trades=(trade(START + timedelta(days=9), pnl=1.0),))
    assert atoms("edge_bps", late, grid) is None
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
    """`trials` series of noise over `periods` periods, shaped as a review shaped them."""
    x = a_draw(rng, skew, (trials, periods))
    if design == "factor":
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


SEARCHES = 400
CEILING = 0.05 + 3 * sqrt(0.05 * 0.95 / SEARCHES)
"""The share of searches of noise the check may pass at 0.95 before 400 of them call it lax."""


def passed(
    statistic: str,
    design: str,
    skew: float,
    periods: int,
    folds: int,
    *,
    trials: int = 60,
    unstored: int = 0,
    seed: int,
) -> float:
    """The share of seeded searches of noise whose best the check passes at 0.95, on 199
    resamples. The best is the largest estimate among every trial, stored or not: `unstored`
    more are drawn and judged only through their count, as a trial the store never kept is."""
    rng = np.random.default_rng(seed)
    grid = layout(build_run((0.0,) * periods), folds)
    assert grid is not None
    hits = 0
    for search in range(SEARCHES):
        if statistic == "edge_bps":
            count = rng.poisson(1.2, (trials + unstored, periods)).astype(np.float64)
            edges = a_draw(rng, skew, (trials + unstored, periods)) * np.sqrt(count) * 10.0
            series = np.stack([edges, count], axis=1)
        else:
            series = a_search(rng, design, skew, trials + unstored, periods)[:, None, :] * 10.0
        estimates, errors = measure(statistic, series, None, grid)
        best = int(np.argmax(estimates))
        stored = np.concatenate(([best], np.setdiff1d(np.arange(trials + unstored), [best])))
        rows = series[stored[:trials]]
        if errors[best] <= 0:
            continue
        found = reality_check(
            statistic,
            rows,
            None,
            grid,
            float(estimates[best] / errors[best]),
            unstored,
            0.95,
            seed=search,
            resamples=199,
        )
        hits += found.probability >= 0.95
    return hits / SEARCHES


CONTRIBUTIONS = [
    *(
        (design, skew, 44)
        for design in ("independent", "twice", "clones", "factor", "scales", "cash")
        for skew in (0.0, -1.0)
    ),
    *((design, -1.0, 250) for design in ("independent", "clones", "factor")),
]
"""Every review's design over 44 periods, normal and skewed; the three that bore longest on
the rules before, skewed, over 250."""


@pytest.mark.parametrize(("design", "skew", "periods"), CONTRIBUTIONS)
def test_a_contribution_search_of_noise_passes_at_or_under_the_complement(
    design: str, skew: float, periods: int
) -> None:
    """A contribution over four folds, sixty trials, every one stored."""
    share = passed("contribution_bps", design, skew, periods, 4, seed=periods + len(design))
    assert share <= CEILING, share


@pytest.mark.parametrize("design", ["independent", "twice"])
@pytest.mark.parametrize("skew", [0.0, -1.0])
def test_a_twelve_fold_sharpe_search_of_noise_passes_at_or_under_the_complement(
    design: str, skew: float
) -> None:
    """A Sharpe over twelve folds of three years of weeks, where a mean of fold Sharpes on the
    window's degrees of freedom passed noise 0.063 to 0.079 of the time."""
    share = passed("sharpe", design, skew, 156, 12, seed=12 + len(design))
    assert share <= CEILING, share


@pytest.mark.parametrize("skew", [0.0, -1.0])
def test_a_per_trade_edge_search_of_noise_passes_at_or_under_the_complement(skew: float) -> None:
    """A per-trade edge over periods holding a Poisson count of trades each, some none."""
    share = passed("edge_bps", "independent", skew, 120, 4, seed=5)
    assert share <= CEILING, share


@pytest.mark.parametrize("skew", [0.0, -1.0])
def test_trials_the_store_never_kept_are_priced_at_or_under_the_complement(skew: float) -> None:
    """Half of a search of a hundred stored nowhere: the best of all of them is judged on
    the fifty rows the store kept and the count of the rest."""
    share = passed("contribution_bps", "independent", skew, 44, 4, trials=50, unstored=50, seed=9)
    assert share <= CEILING, share
