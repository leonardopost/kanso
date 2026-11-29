"""The search correction's arithmetic: the null maximum a deflation holds its estimate to, the
quantile that is its bar, and the price of the readings a search was judged at before.

What is under test is that a threshold means what it says. A deflation passes a search with
no edge with the threshold's complement — exactly, where its candidates are normals that are
independent or share one common part, and as the gates read the trials' spread from the
trials themselves — and the readings it prices hold that complement across every reading of a
search so far. Each simulation is seeded, so it is deterministic, and its band is wide enough
for the draws it makes and narrow enough to refuse the construction this replaced: the
expected maximum of the search plus a whole normal quantile of the estimate's error, which
at a threshold of 0.95 passed a search of independent noise three times in ten thousand.
"""

from __future__ import annotations

from math import exp, log, log1p, sqrt
from statistics import NormalDist, variance

import numpy as np
import pytest

from kanso.criteria.gates import (
    expected_maximum,
    null_maximum,
    null_quantile,
    priced_trials,
    robust_variance,
)

NORMAL = NormalDist()


# --- the closed forms -------------------------------------------------------------


@pytest.mark.parametrize("trials", [2, 7, 200, 1000, 3000, 10**9])
@pytest.mark.parametrize("spread", [1.0, 1.5, 7.6])
def test_independent_draws_are_the_maximum_of_independent_noise(trials: int, spread: float) -> None:
    """A spread at or above the error is that many independent draws of the spread, and the
    bar is their maximum's quantile in closed form."""
    for estimate in (0.5 * spread, 3.0 * spread, 6.0 * spread):
        tail = NORMAL.cdf(-estimate / spread)
        assert null_maximum(estimate, 1.0, spread, trials) == pytest.approx(
            exp(trials * log1p(-tail)), rel=1e-9, abs=1e-300
        )
    for level in (0.9, 0.95, 0.999):
        bar = null_quantile(level, 1.0, spread, trials)
        assert null_maximum(bar, 1.0, spread, trials) == pytest.approx(level, abs=1e-9)


def test_the_bar_is_the_maximum_s_quantile_and_about_one_error_under_the_old_one() -> None:
    """At a spread of one error, 0.95's bar is 3.47, 3.88 and 4.14 errors at 200, 1,000 and
    3,000 trials — the exact max-test — where the expected maximum plus a normal quantile of
    the error put it at 4.41, 4.90 and 5.20."""
    z = NORMAL.inv_cdf(0.95)
    bars = [round(null_quantile(0.95, 1.0, 1.0, n), 2) for n in (200, 1000, 3000)]
    replaced = [round(expected_maximum(1.0, n) + z, 2) for n in (200, 1000, 3000)]
    assert bars == [3.47, 3.88, 4.14]
    assert replaced == [4.41, 4.90, 5.20]


@pytest.mark.parametrize("trials", [1, 2, 1000, 10**9])
def test_a_search_of_clones_is_one_draw_however_often_it_was_drawn(trials: int) -> None:
    """Candidates that do not differ share their whole error: their best is one draw of it,
    and so is a search of one candidate at any spread within the error."""
    for estimate in (-1.0, 0.0, 1.645, 3.0):
        assert null_maximum(estimate, 2.0, 0.0, trials) == pytest.approx(
            NORMAL.cdf(estimate / 2.0), abs=1e-15
        )
        assert null_maximum(estimate, 2.0, 1.3, 1) == pytest.approx(
            NORMAL.cdf(estimate / 2.0), abs=1e-12
        )
    assert null_quantile(0.95, 2.0, 0.0, trials) == pytest.approx(2.0 * NORMAL.inv_cdf(0.95))


@pytest.mark.parametrize("trials", [2, 50, 1000, 10**6])
def test_the_null_maximum_is_continuous_where_the_spread_meets_the_error(trials: int) -> None:
    """The closed form above the error and the sum below it are one function."""
    for estimate in (1.0, 3.0, 5.0):
        at = null_maximum(estimate, 1.0, 1.0, trials)
        below = null_maximum(estimate, 1.0, 1.0 - 1e-9, trials)
        assert below == pytest.approx(at, rel=1e-6, abs=1e-12)
        assert null_maximum(estimate, 1.0, 1e-12, trials) == pytest.approx(
            NORMAL.cdf(estimate), abs=1e-9
        )


def test_the_bar_rises_with_the_search_and_falls_as_its_candidates_move_together() -> None:
    narrow, wide = (null_quantile(0.95, 1.0, 0.6, n) for n in (10, 1000))
    together, apart = (null_quantile(0.95, 1.0, s, 1000) for s in (0.2, 0.9))
    assert narrow < wide and together < apart
    assert NORMAL.inv_cdf(0.95) < together < apart < null_quantile(0.95, 1.0, 1.0, 1000)


@pytest.mark.parametrize(("trials", "spread"), [(2, 0.3), (20, 0.5), (200, 0.7), (200, 0.95)])
def test_the_null_maximum_is_the_cdf_of_simulated_searches_that_share_a_part(
    trials: int, spread: float
) -> None:
    """Equicorrelated noise: each candidate's error is one, `spread` of it differing between
    candidates and the rest common. The simulated best falls under each quantile the
    threshold says it does."""
    rng = np.random.default_rng(20261129 + trials)
    reps = 20_000
    common = sqrt(1.0 - spread**2)
    best = common * rng.standard_normal(reps) + spread * rng.standard_normal((reps, trials)).max(
        axis=1
    )
    for level in (0.9, 0.95, 0.99):
        under = float(np.mean(best <= null_quantile(level, 1.0, spread, trials)))
        assert under == pytest.approx(level, abs=0.006), (level, under)


# --- the size at the threshold --------------------------------------------------------

SIZES = [
    *(("robust", trials, rho) for trials in (10, 200, 1000) for rho in (0.0, 0.5, 0.9)),
    *(("plain", trials, rho) for trials, rho in ((10, 0.9), (200, 0.0), (200, 0.9))),
]


def sizes(reader: str, trials: int, rho: float) -> dict[float, float]:
    """The share of 1,200 simulated searches of noise whose best a deflation passes, at 0.95
    and at 0.9: each search `trials` draws of error one sharing `rho` of their variance, its
    best judged on its own error, the trials' spread read off the trials as the gate reads it
    — robustly for a mean, plainly for a Sharpe — and the count of draws."""
    rng = np.random.default_rng(trials * 10 + int(rho * 10) + (reader == "plain"))
    reps = 1_200
    draws = sqrt(rho) * rng.standard_normal((reps, 1)) + sqrt(1 - rho) * rng.standard_normal(
        (reps, trials)
    )
    read = robust_variance if reader == "robust" else variance
    found = [null_maximum(float(row.max()), 1.0, sqrt(read(row.tolist())), trials) for row in draws]
    return {level: float(np.mean([one >= level for one in found])) for level in (0.95, 0.9)}


@pytest.mark.parametrize(("reader", "trials", "rho"), SIZES)
def test_a_search_with_no_edge_passes_with_the_threshold_s_complement(
    reader: str, trials: int, rho: float
) -> None:
    """Independent and correlated alike, the share of searches of noise a deflation passes
    sits at the threshold's complement. The construction this replaced passed 0.002 to 0.02
    of these at 0.95 where the draws were independent and 0.01 to 0.04 where they shared half
    their variance, near the complement only where they shared nine tenths, so it fails here,
    as a drift either way does."""
    passed = sizes(reader, trials, rho)
    assert 0.032 <= passed[0.95] <= 0.072, passed
    assert 0.074 <= passed[0.9] <= 0.13, passed


def test_a_plain_spread_over_few_independent_trials_holds_noise_under_the_complement() -> None:
    """A Sharpe's spread is plain, and over ten independent trials the best widens it most
    when it is highest: at 0.95 such a search passes about one time in a hundred and thirty,
    not one in twenty. The direction is the safe one, and it is gone by two hundred trials."""
    passed = sizes("plain", 10, 0.0)
    assert passed[0.95] < 0.02 and passed[0.9] < 0.05, passed


# --- the readings ----------------------------------------------------------------------


def test_the_readings_price_the_share_of_the_search_each_read_first() -> None:
    assert priced_trials(400, ()) == (1, 400.0)
    assert priced_trials(400, (100, 200, 200, 0, -5)) == (3, 400 * (1 + 1 / 2 + 1 / 2))
    assert priced_trials(400, (400, 900)) == (1, 400.0), "no draw this reading does not read"
    count, priced = priced_trials(1000, range(100, 1000, 100))
    assert count == 10 and priced == pytest.approx(1000 * sum(1 / k for k in range(1, 11)))


READINGS = tuple(range(100, 1001, 100))
"""Ten readings of one growing search, a hundred draws apart."""


def running_maxima(reps: int, seed: int) -> np.ndarray:
    """The best of a search of independent standard normals at each of `READINGS`, drawn
    segment by segment: the best of `n` draws is `Φ⁻¹(U ** (1 / n))`."""
    rng = np.random.default_rng(seed)
    before, columns = 0, []
    for count in READINGS:
        width = count - before
        columns.append(
            [-NORMAL.inv_cdf(-np.expm1(log(u) / width)) for u in rng.random(reps).tolist()]
        )
        before = count
    return np.maximum.accumulate(np.array(columns).T, axis=1)


def test_every_reading_so_far_struck_at_this_one_s_level_passes_noise_at_the_complement() -> None:
    """The price is exact for the readings it prices: had every reading of a search been
    struck at the level its tenth is, a search of noise would pass one of them with the
    threshold's complement, 0.05 — where the maximum's quantile at each reading's own count,
    unpriced, passes one with 1 − 0.95 ** (1 + 1/2 + … + 1/10), 0.14."""
    best = running_maxima(20_000, 7)
    _, priced = priced_trials(READINGS[-1], READINGS[:-1])
    level = exp(log(0.95) * READINGS[-1] / priced)
    struck = np.array([null_quantile(level, 1.0, 1.0, count) for count in READINGS])
    unpriced = np.array([null_quantile(0.95, 1.0, 1.0, count) for count in READINGS])
    assert float(np.mean((best >= struck).any(axis=1))) == pytest.approx(0.05, abs=0.005)
    harmonic = sum(1 / k for k in range(1, 11))
    assert float(np.mean((best >= unpriced).any(axis=1))) == pytest.approx(
        1 - 0.95**harmonic, abs=0.008
    )


def test_a_search_s_readings_as_struck_pass_noise_under_their_stated_bound() -> None:
    """Earlier readings were struck at the lower level their own counts priced, so over the
    whole search a search of noise passes one with more than the complement, by the sum of
    each reading's new share of its price — under 1 − threshold ** (1 + ln S): 0.096 over
    these ten at 0.95, against 0.0054 for the construction this replaced."""
    best = running_maxima(20_000, 11)
    shares, prices = [], []
    for index, count in enumerate(READINGS):
        _, priced = priced_trials(count, READINGS[:index])
        prices.append(priced)
        shares.append((count - (READINGS[index - 1] if index else 0)) / count / (priced / count))
    passed = np.zeros(len(best), dtype=bool)
    for index, priced in enumerate(prices):
        passed |= np.array(
            [null_maximum(float(top), 1.0, 1.0, priced) >= 0.95 for top in best[:, index]]
        )
    stated = 1 - 0.95 ** sum(shares)
    bound = 1 - 0.95 ** (1 + log(prices[-1] / READINGS[-1]))
    assert float(np.mean(passed)) == pytest.approx(stated, abs=0.008)
    assert stated == pytest.approx(0.096, abs=0.001) and stated < bound < 0.11
