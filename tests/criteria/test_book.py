"""A sleeve book's arithmetic: its weights, its combined run, and the null its search is priced by.

The null is checked against what it claims rather than against itself: a book built from
searches with no edge passes the correction at about the rate its threshold allows, a book with
an edge passes it, and draws that kept no measurement — the settings an offline grid tried, the
cards measured off the grid — raise the bar, never lower it. Every series is drawn from a seeded
generator, so each number reproduces.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from kanso.criteria.book import (
    EQUAL,
    INVERSE_VOL,
    Search,
    block_length,
    combine,
    selection_null,
    strike,
    t_of,
)
from kanso.criteria.run import Adjustment, FundingPayment
from kanso.errors import ValidationError
from tests.criteria.builders import build_run, fill, held, trade

DAY = date(2024, 1, 2)


def test_inverse_vol_weights_each_member_by_the_inverse_of_its_spread_and_sum_to_one() -> None:
    quiet = (1.0, -1.0) * 10
    loud = (3.0, -3.0) * 10

    weights = strike(INVERSE_VOL, {"quiet": quiet, "loud": loud})

    assert weights["quiet"] == pytest.approx(0.75)
    assert weights["loud"] == pytest.approx(0.25)
    assert strike(EQUAL, {"quiet": quiet, "loud": loud}) == {"quiet": 0.5, "loud": 0.5}


def test_a_member_whose_returns_do_not_vary_has_no_inverse_volatility() -> None:
    with pytest.raises(ValidationError, match="flat: its research returns do not vary"):
        strike(INVERSE_VOL, {"flat": (0.0,) * 10, "moving": (1.0, -1.0) * 5})
    with pytest.raises(ValidationError, match="weighting"):
        strike("risk_parity", {"a": (1.0, 2.0)})


def test_the_combination_scales_every_additive_part_and_sums_it() -> None:
    first = build_run(
        (10.0, -5.0, 20.0),
        trades=(trade(DAY, pnl=30.0, cost=2.0),),
        fills=(fill(DAY, cost=1.0, qty=100.0),),
        holdings=(held(DAY, 1_000.0),),
        carry=(1.0, 1.0, 1.0),
    )
    second = build_run(
        (0.0, 40.0, -10.0),
        trades=(trade(DAY, pnl=-12.0, cost=4.0),),
        fills=(fill(DAY, cost=3.0, qty=50.0),),
        holdings=(held(DAY, 500.0, qty=50.0),),
    )

    book = combine([(0.25, first), (0.75, second)])

    assert book.returns == pytest.approx((2.5, 28.75, -2.5))
    assert book.equity == pytest.approx(
        tuple(0.25 * a + 0.75 * b for a, b in zip(first.equity, second.equity, strict=True))
    )
    assert book.carry == pytest.approx((0.25, 0.25, 0.25)), "a member with no carry pays none"
    assert sorted(t.pnl_net for t in book.trades) == pytest.approx([-9.0, 7.5])
    assert sorted(f.qty for f in book.fills) == pytest.approx([25.0, 37.5])
    assert sum(f.cost for f in book.fills) == pytest.approx(0.25 * 1.0 + 0.75 * 3.0)
    (holding,) = book.held
    assert (holding.qty, holding.notional) == pytest.approx((62.5, 625.0))
    assert book.worst_ratio == () and book.period_stops is None


def test_holdings_that_net_to_nothing_are_no_holding_and_splits_keep_their_place() -> None:
    long = build_run((1.0,), holdings=(held(DAY, 1_000.0, qty=100.0),))
    short = build_run((1.0,), holdings=(held(DAY, 1_000.0, qty=-100.0),))
    split = Adjustment(ts_ns=5, instrument_id="DEMO", qty=10.0, paid=2.0, fills_before=1)
    paid = FundingPayment(ts_ns=3, instrument_id="DEMO", qty=10.0, rate=0.01, paid=4.0)
    one = replace(
        build_run((1.0,), fills=(fill(DAY), fill(DAY))), adjustments=(split,), funding=(paid,)
    )

    assert combine([(0.5, long), (0.5, short)]).held == ()
    merged = combine([(0.5, one), (0.5, build_run((1.0,), fills=(fill(DAY),)))])
    (moved,) = merged.adjustments
    assert (moved.qty, moved.paid) == (5.0, 1.0)
    assert merged.fills[moved.fills_before].ts_ns == one.fills[1].ts_ns
    assert merged.funding[0].paid == 2.0


def test_runs_struck_otherwise_are_not_combined() -> None:
    base = build_run((1.0, 2.0, 3.0))
    with pytest.raises(ValidationError, match="capital"):
        combine([(0.5, base), (0.5, build_run((1.0, 2.0, 3.0), capital=1.0))])
    with pytest.raises(ValidationError, match="period ends"):
        combine([(0.5, base), (0.5, replace(base, period_ends_ns=(1, 2, 3)))])
    with pytest.raises(ValidationError, match="two or more"):
        combine([(1.0, base)])


def test_the_block_is_one_longer_than_the_lag_the_errors_are_widened_over() -> None:
    assert block_length(100) == 5.0
    assert block_length(720) == 7.0
    assert block_length(2) == 2.0, "a lag of one, as long_run_factor takes at two periods"


def searches_of(
    rng: np.random.Generator, members: int, trials: int, periods: int, edge: float = 0.0
) -> tuple[list[Search], np.ndarray]:
    """Member searches of correlated trials, each search's best summed into a book."""
    found: list[Search] = []
    bests: list[np.ndarray] = []
    for index in range(members):
        common = rng.normal(0.0, 1.0, size=periods)
        columns = 0.7 * common[:, None] + 0.7 * rng.normal(0.0, 1.0, size=(periods, trials))
        columns += edge
        found.append(Search(f"m{index}", columns, 0))
        ts = [t_of(columns[:, j]) for j in range(trials)]
        bests.append(columns[:, int(np.argmax(ts))])
    return found, np.mean(bests, axis=0)


def test_a_book_of_searches_with_no_edge_passes_about_as_often_as_its_threshold_allows() -> None:
    rng = np.random.default_rng(7)
    passed = 0
    books = 60
    for seed in range(books):
        found, book = searches_of(rng, members=3, trials=20, periods=120)
        null = selection_null(book, found, EQUAL, own_draws=1, seed=seed, resamples=199)
        passed += null.probability >= 0.9
    assert passed <= 0.1 * books + 3 * np.sqrt(0.1 * 0.9 * books), passed


def test_a_book_with_an_edge_clears_the_null_its_selection_sets() -> None:
    rng = np.random.default_rng(11)
    found, book = searches_of(rng, members=3, trials=20, periods=240, edge=0.35)

    null = selection_null(book, found, INVERSE_VOL, own_draws=1, seed=3, resamples=399)

    assert null.probability >= 0.99
    assert null.observed > float(np.percentile(null.null, 99))
    assert null.observed_t > 2


def test_draws_that_kept_no_measurement_raise_the_bar_and_own_draws_multiply_p() -> None:
    rng = np.random.default_rng(5)
    found, book = searches_of(rng, members=2, trials=5, periods=200, edge=0.12)
    widened = [replace(search, stand_ins=500) for search in found]

    plain = selection_null(book, found, EQUAL, own_draws=1, seed=1, resamples=399)
    priced = selection_null(book, widened, EQUAL, own_draws=4, seed=1, resamples=399)

    assert np.mean(priced.null) > np.mean(plain.null)
    assert priced.p >= plain.p
    assert priced.p_adjusted == pytest.approx(min(1.0, 4 * priced.p))
    assert priced.evidence()["searches"] == [
        {"member": "m0", "columns": 5, "stand_ins": 500},
        {"member": "m1", "columns": 5, "stand_ins": 500},
    ]


def test_the_null_reproduces_from_its_seed() -> None:
    rng = np.random.default_rng(2)
    found, book = searches_of(rng, members=2, trials=4, periods=60)

    first = selection_null(book, found, EQUAL, own_draws=1, seed=9, resamples=99)
    again = selection_null(book, found, EQUAL, own_draws=1, seed=9, resamples=99)

    assert first.null == again.null and first.p == again.p


def test_a_search_with_nothing_on_the_grid_is_refused() -> None:
    with pytest.raises(ValidationError, match="no trial on the book's grid"):
        selection_null(
            np.zeros(10) + 1.0,
            [Search("m0", np.empty((10, 0)), 3)],
            EQUAL,
            own_draws=1,
            seed=0,
        )
    with pytest.raises(ValidationError, match="too few periods"):
        selection_null([1.0, 2.0], [Search("m0", np.ones((2, 1)), 0)], EQUAL, own_draws=1, seed=0)


def test_the_bootstrap_s_own_variance_of_a_mean_is_what_resampling_finds() -> None:
    """The closed form a column is widened by, against the resampling it describes."""
    from kanso.criteria.book import _bootstrap_variance, _stationary

    rng = np.random.default_rng(17)
    series = np.cumsum(rng.normal(size=200)) * 0.05 + rng.normal(size=200)
    deviations = (series - series.mean())[:, None]
    block = block_length(200)
    drawn = [deviations[_stationary(rng, 200, block), 0].mean() for _ in range(20_000)]

    stated = float(_bootstrap_variance(deviations, block)[0])

    assert np.var(drawn) == pytest.approx(stated, rel=0.05)


def test_a_book_correction_that_cannot_be_struck_fails_rather_than_skips() -> None:
    """A book whose search the store cannot read has a search nothing priced, so the gate fails
    with the reason; a skip would pass."""
    from kanso.criteria import gates as registry
    from tests.criteria.builders import context, make_hyp

    def unreadable() -> object:
        selection_null(
            np.ones(10), [Search("m0", np.empty((10, 0)), 3)], EQUAL, own_draws=1, seed=0
        )
        raise AssertionError("unreachable")  # pragma: no cover

    run = build_run((1.0, -0.5, 2.0, 0.5) * 5)
    hyp = make_hyp(
        members=["demo_one", "demo_two"],
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )
    ctx = context(
        run,
        hyp=hyp,
        params={"min_probability": 0.95},
        research_run=run,
        selection=unreadable,
    )

    found = registry()["deflated_contribution"].evaluate(ctx)

    assert found.skipped is None and not found.passed
    assert "no trial on the book's grid" in found.evidence["reason"]
