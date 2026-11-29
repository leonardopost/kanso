"""The search correction's arithmetic: the null maximum a deflation holds its estimate's t to,
the quantile that is its bar, and the price of the readings a search was judged at before.

What is under test is that a threshold means what it says. A deflation passes a search with
no edge with at most the threshold's complement — exactly that where its trials are
independent, and less where they differ in error, move together or repeat one book — and the
readings it prices hold that complement across every reading of a search so far. Each
simulation is seeded, so it is deterministic: a search of noise drawn with each trial's own
error, its best chosen by estimate as the keep rule chooses, and judged as a deflation
judges it, on its own error and the count of draws. The bands allow for the draws made and
fail a gate laxer than its threshold, and the one for independent trials fails the
construction this replaced, the expected maximum plus a whole normal quantile of the error,
which at 0.95 passed such a search three times in ten thousand at a thousand trials.
"""

from __future__ import annotations

from collections.abc import Callable
from math import exp, log, log1p, sqrt
from statistics import NormalDist

import numpy as np
import pytest

from kanso.criteria.gates import expected_maximum, null_maximum, null_quantile, priced_trials

NORMAL = NormalDist()

Errors = Callable[[np.random.Generator, int], np.ndarray]


# --- the closed form ------------------------------------------------------------------


@pytest.mark.parametrize("trials", [1, 2, 7, 200, 1000, 3000, 10**9, 2.5 * 10**9])
def test_the_null_maximum_is_the_maximum_of_independent_standard_normals(trials: float) -> None:
    """`Φ(t) ** trials` at the estimate's own t, kept exact in the upper tail, and the bar is
    its quantile, in the estimate's units."""
    for error in (0.4, 1.0, 7.6):
        for t in (-1.0, 0.5, 3.0, 6.0):
            tail = NORMAL.cdf(-t)
            assert null_maximum(t * error, error, trials) == pytest.approx(
                exp(trials * log1p(-tail)), rel=1e-9, abs=1e-300
            )
        for level in (0.9, 0.95, 0.999):
            bar = null_quantile(level, error, trials)
            assert null_maximum(bar, error, trials) == pytest.approx(level, abs=1e-9)
    assert null_quantile(0.95, 2.0, 1) == pytest.approx(2.0 * NORMAL.inv_cdf(0.95))


def test_the_bar_is_the_maximum_s_quantile_and_about_one_error_under_the_old_one() -> None:
    """0.95's bar is 3.47, 3.88 and 4.14 errors at 200, 1,000 and 3,000 trials — the exact
    max-test — where the expected maximum plus a normal quantile of the error, at a spread of
    one error, put it at 4.41, 4.90 and 5.20."""
    z = NORMAL.inv_cdf(0.95)
    bars = [round(null_quantile(0.95, 1.0, n), 2) for n in (200, 1000, 3000)]
    replaced = [round(expected_maximum(1.0, n) + z, 2) for n in (200, 1000, 3000)]
    assert bars == [3.47, 3.88, 4.14]
    assert replaced == [4.41, 4.90, 5.20]


# --- the size at the threshold --------------------------------------------------------


def searched(
    trials: int,
    errors: Errors,
    *,
    rho: float = 0.0,
    block: float = 0.0,
    copies_of_best: bool = False,
    seed: int,
) -> float:
    """The share of 4,000 simulated searches of noise whose best a deflation passes at 0.95.

    Each search is `trials` draws, the i-th of error `σᵢ` drawn by `errors`, sharing `rho`
    of their variance; a `block` share of them, where given, repeats one book — a run of
    identical cards at one draw, or, with `copies_of_best`, at the best of the rest. The best
    is the largest estimate, as the keep rule keeps it, judged on its own error against
    `trials` draws."""
    rng = np.random.default_rng(seed)
    reps = 4_000
    clones = int(block * trials)
    fresh = trials - clones
    sigma = errors(rng, reps * trials).reshape(reps, trials)
    z = sqrt(rho) * rng.standard_normal((reps, 1)) + sqrt(1 - rho) * rng.standard_normal(
        (reps, trials)
    )
    if clones:
        held = np.argmax(z[:, :fresh] * sigma[:, :fresh], axis=1) if copies_of_best else None
        for row in range(reps):
            at = int(held[row]) if held is not None else fresh
            z[row, fresh:] = z[row, at]
            sigma[row, fresh:] = sigma[row, at]
    estimates = z * sigma
    best = np.argmax(estimates, axis=1)
    rows = np.arange(reps)
    passed = [
        null_maximum(float(estimate), float(error), trials) >= 0.95
        for estimate, error in zip(estimates[rows, best], sigma[rows, best], strict=True)
    ]
    return float(np.mean(passed))


def equal(rng: np.random.Generator, n: int) -> np.ndarray:
    return np.ones(n)


HETEROGENEOUS: dict[str, Errors] = {
    "lognormal(0, 0.5)": lambda rng, n: np.exp(rng.normal(0.0, 0.5, n)),
    "U(0.25, 2)": lambda rng, n: rng.uniform(0.25, 2.0, n),
    "U(0.5, 1.5)": lambda rng, n: rng.uniform(0.5, 1.5, n),
    "one in ten twice as wide": lambda rng, n: np.where(rng.random(n) < 0.1, 2.0, 1.0),
}
"""Trial errors that differ, as they do between cards that trade more or less often."""

CEILING = 0.05 + 3 * sqrt(0.05 * 0.95 / 4_000)
"""The share a search of noise may pass at 0.95 before 4,000 draws call the gate lax."""


@pytest.mark.parametrize("trials", [10, 200, 1000])
def test_independent_trials_of_one_error_pass_at_the_complement(trials: int) -> None:
    """The max-test is exact here: the share sits at 0.05, where the construction this
    replaced passed 0.0003 at a thousand trials."""
    assert 0.041 <= searched(trials, equal, seed=trials) <= CEILING


@pytest.mark.parametrize("name", sorted(HETEROGENEOUS))
@pytest.mark.parametrize("trials", [200, 1000])
def test_trials_that_differ_in_error_never_pass_noise_above_the_complement(
    name: str, trials: int
) -> None:
    """The keep rule chooses the largest estimate, which the noisiest trials supply; judged on
    its own t the best is one standard normal among them, so trials of any errors pass no
    more than the threshold allows. A null whose width was the trials' robust spread passed
    0.088 to 0.22 of these at a thousand trials."""
    passed = searched(trials, HETEROGENEOUS[name], seed=trials + len(name))
    assert passed <= CEILING, passed


@pytest.mark.parametrize("rho", [0.5, 0.9])
@pytest.mark.parametrize("name", ["equal", "lognormal(0, 0.5)", "U(0.25, 2)"])
def test_trials_that_move_together_pass_noise_under_the_complement(name: str, rho: float) -> None:
    """Correlated at zero or above, the trials' maximum is no larger than independent ones'
    (Slepian), so the share falls under the complement: the gate gives up the credit, and
    never the level."""
    errors = equal if name == "equal" else HETEROGENEOUS[name]
    passed = searched(1000, errors, rho=rho, seed=int(rho * 10) + len(name))
    assert passed <= CEILING, passed
    if rho == 0.9:
        assert passed < 0.03, "the credit given up"


@pytest.mark.parametrize("copies_of_best", [False, True], ids=["one_draw", "copies_of_best"])
@pytest.mark.parametrize("block", [0.1, 0.3, 0.45, 0.7])
def test_a_block_of_cards_repeating_one_book_never_passes_noise_above_the_complement(
    block: float, copies_of_best: bool
) -> None:
    """Identical cards — one book re-measured, at one draw or at the best's own — are trials
    correlated at one. They collapse a robust spread, and a null whose width was that spread
    passed 0.24 to 0.86 of such searches; counted as draws and judged on the best's own t,
    they can only make the bar stricter than the search needed."""
    passed = searched(
        1000, equal, block=block, copies_of_best=copies_of_best, seed=int(block * 100)
    )
    assert passed <= CEILING, passed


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
    """The best t of a search of independent standard normals at each of `READINGS`, drawn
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
    struck = np.array([null_quantile(level, 1.0, count) for count in READINGS])
    unpriced = np.array([null_quantile(0.95, 1.0, count) for count in READINGS])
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
            [null_maximum(float(top), 1.0, priced) >= 0.95 for top in best[:, index]]
        )
    stated = 1 - 0.95 ** sum(shares)
    bound = 1 - 0.95 ** (1 + log(prices[-1] / READINGS[-1]))
    assert float(np.mean(passed)) == pytest.approx(stated, abs=0.008)
    assert stated == pytest.approx(0.096, abs=0.001) and stated < bound < 0.11
