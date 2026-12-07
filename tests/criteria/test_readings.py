"""A search read again: how the search correction prices its own earlier readings.

The correction judges a search at every stall's precheck and on every certificate, each time on
more draws. `priced` strikes the reading in hand at `threshold ** (1 / S)`, `S` the sum over
every reading so far of the share of the draws it was the first to read, so that every reading
so far, struck at that level as if this one were the last, passes a search of noise with the
threshold's complement together; struck as each was, at its own level, they pass it with
`1 − Π levelⱼ ** aⱼ` — the `family_wise` a reading records — under `1 − threshold ** (1 + ln S)`.

What is under test is that arithmetic on the one null where every level is exact: independent
standard normal trials, read at growing counts, each reading's probability the exact max-test
`Φ(t) ** n` of the best's t. A rate struck as if each reading were the last is the threshold's
complement within the draws' error; the rate struck as each was is the `family_wise` the last
reading records, and fails here the moment it exceeds `1 − threshold ** (1 + ln S)`.
"""

from __future__ import annotations

from math import erf, log, sqrt

import numpy as np
import pytest

from kanso.criteria.context import Reading
from kanso.criteria.gates import priced

SEARCHES = 20_000
"""Searches of noise each rate is measured over: three of its errors is under a hundredth."""


def test_a_search_read_once_is_struck_at_its_threshold() -> None:
    alone = priced(200, (), 0.95)
    assert (alone.readings, alone.share, alone.level) == (1, 1.0, 0.95)
    assert alone.family_wise == pytest.approx(0.05)


def test_a_reading_at_the_count_in_hand_or_above_it_is_this_one() -> None:
    """A certificate is struck at its precheck's count, so the two are one reading; a reading
    at a count above this one read no draw this one does not."""
    assert priced(200, (Reading(200, 0.95), Reading(300, 0.9)), 0.95) == priced(200, (), 0.95)


def test_each_reading_prices_the_share_of_the_search_it_first_read() -> None:
    read = priced(200, (Reading(50, 0.95), Reading(100, 0.97)), 0.95)
    share = 1.0 + (100 - 50) / 100 + (200 - 100) / 200
    assert (read.readings, read.share) == (3, pytest.approx(share))
    assert read.level == pytest.approx(0.95 ** (1 / share))
    assert read.family_wise == pytest.approx(
        1 - 0.95 ** (50 / 50) * 0.97 ** (50 / 100) * read.level ** (100 / 200)
    )


def normal_cdf(x: np.ndarray) -> np.ndarray:
    return 0.5 * (1.0 + np.vectorize(erf)(x / sqrt(2.0)))


@pytest.mark.parametrize("readings", [1, 5, 10, 30])
def test_readings_of_noise_pass_at_the_threshold_as_if_each_were_the_last(readings: int) -> None:
    """Readings evenly spaced over three hundred trials of noise: at the last reading's level
    every reading together passes the complement; each at its own, the `family_wise` the last
    one records, never above `1 − threshold ** (1 + ln S)`."""
    threshold, last = 0.95, 300
    counts = [last * (index + 1) // readings for index in range(readings)]
    levels: list[Reading] = []
    struck = []
    for count in counts:
        read = priced(count, tuple(levels), threshold)
        levels.append(Reading(count, read.level))
        struck.append(read)
    best = np.maximum.accumulate(
        np.random.default_rng(readings).standard_normal((SEARCHES, last)), axis=1
    )
    as_if_last = np.zeros(SEARCHES, dtype=bool)
    as_struck = np.zeros(SEARCHES, dtype=bool)
    for count, read in zip(counts, struck, strict=True):
        probability = normal_cdf(best[:, count - 1]) ** count
        as_if_last |= probability >= struck[-1].level
        as_struck |= probability >= read.level
    error = 3 * sqrt(0.05 * 0.95 / SEARCHES)
    final = struck[-1]
    bound = 1 - threshold ** (1 + log(final.share))

    assert abs(as_if_last.mean() - (1 - threshold)) <= error
    assert abs(as_struck.mean() - final.family_wise) <= error
    assert final.family_wise <= bound + 1e-12
    assert as_struck.mean() <= bound + error, "the realised rate is held under 1 − τ^(1 + ln S)"
