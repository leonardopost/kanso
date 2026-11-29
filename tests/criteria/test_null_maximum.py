"""The search correction's arithmetic: the null maximum a deflation holds its estimate's t to,
the quantile that is its bar, and the price of the readings a search was judged at before.

What is under test is that a threshold means what it says. A deflation passes a search with
no edge with at most the threshold's complement — exactly that where its trials are
independent and their errors known, less where they differ in error, move together or repeat
one book, and at or under it where each error is read off the research window it selects on,
as a card's is, on returns that skew — and the readings it prices hold that complement across
every reading of a search so far. Each simulation is seeded, so it is deterministic: a search
of noise, its best chosen by estimate as the keep rule chooses, and judged as a deflation
judges it, on its error and the count of draws. The bands allow for the draws made and
fail a gate laxer than its threshold, and the one for independent trials fails the
construction this replaced, the expected maximum plus a whole normal quantile of the error,
which at 0.95 passed such a search three times in ten thousand at a thousand trials.
"""

from __future__ import annotations

from collections.abc import Callable
from math import atan, exp, floor, log, log1p, pi, sqrt
from statistics import NormalDist, median

import numpy as np
import pytest

from kanso.criteria.gates import expected_maximum, null_maximum, null_quantile, priced_trials
from kanso.criteria.quantities import (
    long_run_factor,
    student_t_quantile,
    student_t_upper,
    variance,
)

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


# --- errors read off the window they select on -------------------------------------


def a_skewed_draw(rng: np.random.Generator, skew: float, shape: tuple[int, ...]) -> np.ndarray:
    """Returns of mean zero and spread one: normal, or a negated centred gamma of skewness
    `skew`, below zero, as a book that collects small gains and takes rare large losses."""
    if skew == 0.0:
        return rng.standard_normal(shape)
    k = 4.0 / skew**2
    return -(rng.gamma(k, 1.0, shape) - k) / sqrt(k)


def long_run_factors(series: np.ndarray) -> np.ndarray:
    """`quantities.long_run_factor` of every row at once: one plus twice the Bartlett-weighted
    autocovariances over the variance, at lag `floor(4 (n/100)^(2/9))`, floored at one."""
    n = series.shape[-1]
    deviations = series - series.mean(axis=-1, keepdims=True)
    base = np.sum(deviations * deviations, axis=-1)
    lags = min(n - 1, floor(4 * (n / 100) ** (2 / 9)))
    weighted = np.zeros_like(base)
    for lag in range(1, lags + 1):
        weighted += (1 - lag / (lags + 1)) * np.sum(
            deviations[..., lag:] * deviations[..., :-lag], axis=-1
        )
    return np.maximum(1.0, 1 + 2 * weighted / base)


def read_errors(series: np.ndarray) -> np.ndarray:
    """The error of each row's mean as a contribution reads it off its own periods: the
    variance widened by the long-run factor, over the count."""
    return np.sqrt(series.var(axis=-1, ddof=1) * long_run_factors(series) / series.shape[-1])


def test_the_errors_simulated_are_the_ones_a_contribution_reads() -> None:
    rng = np.random.default_rng(5)
    for n in (44, 250):
        rows = a_skewed_draw(rng, -0.6, (3, n)) + 0.2 * rng.standard_normal((3, 1))
        for row, read in zip(rows, read_errors(rows), strict=True):
            values = row.tolist()
            assert read == pytest.approx(sqrt(variance(values) * long_run_factor(values) / n))


def estimated(
    periods: int, skew: float, *, scales: float = 0.0, block: float = 0.0, seed: int
) -> tuple[float, float]:
    """The share of simulated searches of 200 trials of noise passed at 0.95 — by a
    deflation's own rule, the best's error floored at the median of every trial's and its t
    held to a Student's t of `periods − 1` degrees of freedom, and by the max-test on the
    best's own error alone. Each trial is `periods` returns of skewness `skew`, at a scale
    drawn lognormal with spread `scales`; a `block` share of them repeats one book. Every
    error is read off the trial's own periods, as a card's is: 4,000 searches over 44
    periods, 2,000 over more."""
    rng = np.random.default_rng(seed)
    trials, reps = 200, 4_000 if periods <= 44 else 2_000
    gate = alone = done = 0
    while done < reps:
        chunk = min(int(2e7 // (trials * periods)), reps - done)
        series = a_skewed_draw(rng, skew, (chunk, trials, periods))
        if scales:
            series = series * np.exp(rng.normal(0.0, scales, (chunk, trials, 1)))
        clones = int(block * trials)
        if clones:
            series[:, trials - clones :, :] = series[:, trials - clones : trials - clones + 1, :]
        estimates, errors = series.mean(axis=-1), read_errors(series)
        for row, best in enumerate(np.argmax(estimates, axis=1).tolist()):
            estimate, error = float(estimates[row, best]), float(errors[row, best])
            floored = max(error, median(errors[row].tolist()))
            gate += null_maximum(estimate, floored, trials, periods - 1) >= 0.95
            alone += null_maximum(estimate, error, trials) >= 0.95
        done += chunk
    return gate / reps, alone / reps


ESTIMATED_CEILING = 0.05 + 3 * sqrt(0.05 * 0.95 / 4_000)
"""The share a search of noise may pass at 0.95 before 4,000 draws call the gate lax."""


@pytest.mark.parametrize(
    ("periods", "skew", "scales", "block"),
    [
        (44, 0.0, 0.0, 0.0),
        (44, -0.6, 0.0, 0.0),
        (44, -1.0, 0.0, 0.0),
        (44, -0.6, 0.5, 0.0),
        (44, -1.0, 0.5, 0.0),
        (44, -1.0, 0.5, 0.45),
        (250, -1.0, 0.0, 0.0),
        (250, 0.0, 0.5, 0.0),
    ],
)
def test_errors_read_off_the_window_never_pass_skewed_noise_above_the_complement(
    periods: int, skew: float, scales: float, block: float
) -> None:
    """On returns that skew left, the best of a search by estimate is the sample that missed
    the left tail, so the error read off it is short, and on that error alone the max-test
    passes noise more often than its threshold says — 0.06 to 0.31 of these at 0.95. Floored
    at the median of the trials' errors and held to a Student's t of the error's degrees of
    freedom, it passed 0.002 to 0.049, scales and repeated books included; either half
    without the other let some of these through above 0.05."""
    gate, alone = estimated(
        periods, skew, scales=scales, block=block, seed=periods + int(-skew * 10) + int(scales * 10)
    )
    assert gate <= ESTIMATED_CEILING, gate
    if skew <= -0.6 and not scales:
        assert alone > ESTIMATED_CEILING, ("the best's own error alone is lax here", alone)


@pytest.mark.parametrize("df", [1, 2, 7, 43, 249])
def test_the_student_t_tail_is_the_quantile_s_inverse_and_the_cauchy_s_at_one(df: int) -> None:
    for value in (-3.0, 0.0, 0.7, 4.2, 30.0):
        tail = student_t_upper(value, df)
        if df == 1:
            assert tail == pytest.approx(0.5 - atan(value) / pi, abs=1e-12)
        if 1e-14 < tail < 1 - 1e-14:
            assert student_t_quantile(1.0 - tail, df) == pytest.approx(value, rel=1e-6, abs=1e-9)
    assert student_t_upper(5.0, 10**5) == pytest.approx(NORMAL.cdf(-5.0), rel=3e-3)


@pytest.mark.parametrize("df", [7, 43, 260, 719])
def test_far_in_the_tail_the_student_t_rounds_to_nothing_and_never_past_it(df: int) -> None:
    """Measured on the demo's own best, nine of its errors out on 260 degrees of freedom: the
    sum rounded past one, the tail below zero, and the probability read 1.0000000000000002."""
    for t in (9.38, 20.0, 1e3, 1e9):
        assert student_t_upper(t, df) >= 0.0
        assert student_t_upper(-t, df) <= 1.0
        assert 0.0 <= null_maximum(t, 1.0, 2.0, df) <= 1.0


def test_the_null_maximum_on_a_read_error_is_the_maximum_of_student_s_t() -> None:
    for freedom in (5, 43, 249):
        for trials in (2, 200, 10**6):
            bar = null_quantile(0.95, 2.0, trials, freedom)
            assert null_maximum(bar, 2.0, trials, freedom) == pytest.approx(0.95, abs=1e-9)
            assert bar > null_quantile(0.95, 2.0, trials), "a read error widens the bar"
            assert null_maximum(-1e3, 2.0, trials, freedom) < 1e-20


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
