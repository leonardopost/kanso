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
    MEAN,
    SHARPE,
    Search,
    block_length,
    combine,
    selection_null,
    strike,
    t_of,
)
from kanso.criteria.run import Adjustment, Fill, FundingPayment, Trade
from kanso.criteria.timing import struck_in
from kanso.errors import ValidationError
from tests.criteria.builders import at, build_run, fill, held, trade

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


def test_holdings_that_net_to_nothing_are_no_holding_and_funding_is_scaled() -> None:
    long = build_run((1.0,), holdings=(held(DAY, 1_000.0, qty=100.0),))
    short = build_run((1.0,), holdings=(held(DAY, 1_000.0, qty=-100.0),))
    paid = FundingPayment(ts_ns=3, instrument_id="DEMO", qty=10.0, rate=0.01, paid=4.0)
    funded = replace(build_run((1.0,)), funding=(paid,))

    assert combine([(0.5, long), (0.5, short)]).held == ()
    assert combine([(0.5, funded), (0.5, build_run((1.0,)))]).funding[0].paid == 2.0


SPLIT_AT = at(DAY, 14)


def struck(price: float, side: str = "BUY") -> Fill:
    """A fill of DEMO at the split's instant."""
    return Fill(ts_ns=SPLIT_AT, instrument_id="DEMO", side=side, qty=10.0, px=price, cost=0.0)


def test_one_split_both_members_held_through_is_one_adjustment_each_fill_in_its_own_shares() -> (
    None
):
    """`fills_before` counts a run's fills of the name at the split's instant; two members that
    held through one split book it twice, and the book holds it once, its fills ordered so each
    is struck in the shares its own run struck it in — and a member that held nothing through it
    has its closing fill there before it and its opening fill after."""
    opened = at(DAY, 9)
    first = replace(
        build_run((1.0,), fills=(struck(10.0, "SELL"), struck(5.0))),
        adjustments=(Adjustment(SPLIT_AT, "DEMO", qty=100.0, paid=1.0, ratio=2.0, fills_before=1),),
    )
    second = replace(
        build_run((1.0,), fills=(struck(10.0, "SELL"), struck(10.0, "SELL"), struck(5.0))),
        adjustments=(Adjustment(SPLIT_AT, "DEMO", qty=60.0, paid=3.0, ratio=2.0, fills_before=2),),
    )
    closing = struck(10.0, "SELL")
    third = build_run(
        (1.0,),
        fills=(struck(5.0), closing),
        trades=(
            Trade(
                opened_ns=opened,
                closed_ns=SPLIT_AT,
                instrument_id="DEMO",
                qty=10.0,
                avg_open=9.0,
                avg_close=10.0,
                pnl_net=10.0,
                cost=0.0,
                fills=(closing,),
            ),
        ),
    )
    parts = [(0.5, first), (0.25, second), (0.25, third)]

    book = combine(parts)

    (split,) = book.adjustments
    assert (split.qty, split.paid, split.ratio) == (65.0, 1.25, 2.0)
    assert split.fills_before == 4, "one of the first's, two of the second's, the third's close"
    shares = struck_in(book)
    assert [(fill.side, fill.px) for fill in book.fills] == [
        *[("SELL", 10.0)] * 4,
        *[("BUY", 5.0)] * 3,
    ], "every fill struck before the split first, the first member's, the second's, the third's"
    assert [shares[fill] for fill in book.fills] == [1.0, 1.0, 1.0, 1.0, 2.0, 2.0, 2.0]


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
    rng: np.random.Generator,
    members: int,
    trials: int,
    periods: int,
    edge: float = 0.0,
    pick: str = MEAN,
    spread: tuple[float, float] = (0.3, 3.0),
) -> tuple[list[Search], np.ndarray]:
    """Member searches of correlated trials of unequal volatility, each search's best kept as
    kanso keeps it under `pick` — by mean for a contribution, by mean over spread for a Sharpe —
    and the bests summed equally into a book."""
    found: list[Search] = []
    bests: list[np.ndarray] = []
    for index in range(members):
        common = rng.normal(0.0, 1.0, size=periods)
        columns = 0.7 * common[:, None] + 0.7 * rng.normal(0.0, 1.0, size=(periods, trials))
        columns *= np.exp(rng.uniform(np.log(spread[0]), np.log(spread[1]), size=trials))
        columns += edge
        found.append(Search(f"m{index}", columns, 0))
        means = columns.mean(axis=0)
        kept = means if pick == MEAN else means / columns.std(axis=0, ddof=1)
        bests.append(columns[:, int(np.argmax(kept))])
    return found, np.mean(bests, axis=0)


@pytest.mark.parametrize("pick", [MEAN, SHARPE])
def test_a_book_of_searches_with_no_edge_passes_about_as_often_as_its_threshold_allows(
    pick: str,
) -> None:
    """The bests are kept as kanso keeps them, among trials whose volatilities spread tenfold:
    a null that picked by another rule than the members' searches did passed 15–23% of such
    books at 0.95."""
    rng = np.random.default_rng(7)
    passed = 0
    books = 80
    for seed in range(books):
        found, book = searches_of(rng, members=3, trials=20, periods=150, pick=pick)
        null = selection_null(book, found, EQUAL, pick=pick, own_draws=1, seed=seed, resamples=199)
        passed += null.probability >= 0.95
    assert passed <= 0.05 * books + 3 * np.sqrt(0.05 * 0.95 * books), passed


def test_a_null_that_picks_by_another_rule_than_the_search_kept_by_is_too_low() -> None:
    """Why the rule is the objective's: bests kept by mean, priced by a null picking by
    mean over spread, pass far more often than the threshold allows."""
    rng = np.random.default_rng(7)
    books = 80
    wrong = 0
    for seed in range(books):
        found, book = searches_of(rng, members=3, trials=20, periods=150, pick=MEAN)
        null = selection_null(
            book, found, EQUAL, pick=SHARPE, own_draws=1, seed=seed, resamples=199
        )
        wrong += null.probability >= 0.95
    assert wrong > 0.05 * books + 3 * np.sqrt(0.05 * 0.95 * books), wrong


def test_a_draw_that_kept_no_measurement_stands_in_at_least_as_high_as_it_could_reach() -> None:
    """Half of each search measured, the best among it: the stand-ins for the other half keep
    the null at or under its threshold, whichever half held the best."""
    rng = np.random.default_rng(3)
    books = 60
    passed = 0
    for seed in range(books):
        full, book = searches_of(rng, members=3, trials=20, periods=150)
        found = []
        for search in full:
            best = int(np.argmax(search.columns.mean(axis=0)))
            seen = sorted({best, *range(10, 20)})
            found.append(Search(search.member, search.columns[:, seen], 20 - len(seen)))
        null = selection_null(book, found, EQUAL, pick=MEAN, own_draws=1, seed=seed, resamples=199)
        passed += null.probability >= 0.95
    assert passed <= 0.05 * books + 3 * np.sqrt(0.05 * 0.95 * books), passed


def test_a_book_with_an_edge_clears_the_null_its_selection_sets() -> None:
    rng = np.random.default_rng(11)
    found, book = searches_of(rng, members=3, trials=20, periods=240, edge=0.35)

    null = selection_null(book, found, INVERSE_VOL, pick=MEAN, own_draws=1, seed=3, resamples=399)

    assert null.probability >= 0.99
    assert null.observed > float(np.percentile(null.null, 99))
    assert null.observed_t > 2


def test_draws_that_kept_no_measurement_raise_the_bar_and_own_draws_multiply_p() -> None:
    rng = np.random.default_rng(5)
    found, book = searches_of(rng, members=2, trials=5, periods=200, edge=0.12)
    widened = [replace(search, stand_ins=500) for search in found]

    plain = selection_null(book, found, EQUAL, pick=MEAN, own_draws=1, seed=1, resamples=399)
    priced = selection_null(book, widened, EQUAL, pick=MEAN, own_draws=4, seed=1, resamples=399)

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

    first = selection_null(book, found, EQUAL, pick=MEAN, own_draws=1, seed=9, resamples=99)
    again = selection_null(book, found, EQUAL, pick=MEAN, own_draws=1, seed=9, resamples=99)

    assert first.null == again.null and first.p == again.p


def test_a_search_with_nothing_on_the_grid_is_refused() -> None:
    with pytest.raises(ValidationError, match="no trial on the book's grid"):
        selection_null(
            np.zeros(10) + 1.0,
            [Search("m0", np.empty((10, 0)), 3)],
            EQUAL,
            pick=MEAN,
            own_draws=1,
            seed=0,
        )
    with pytest.raises(ValidationError, match="pick"):
        selection_null(
            np.ones(10), [Search("m0", np.ones((10, 1)), 0)], EQUAL, pick="t", own_draws=1, seed=0
        )
    with pytest.raises(ValidationError, match="too few periods"):
        selection_null(
            [1.0, 2.0], [Search("m0", np.ones((2, 1)), 0)], EQUAL, pick=MEAN, own_draws=1, seed=0
        )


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
            np.ones(10), [Search("m0", np.empty((10, 0)), 3)], EQUAL, pick=MEAN, own_draws=1, seed=0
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


def test_a_series_too_short_or_flat_has_no_t() -> None:
    assert t_of([1.0]) == 0.0
    assert t_of([2.0, 2.0, 2.0]) == 0.0
    assert t_of([1.0, 2.0, 3.0, 4.0]) > 0


def test_a_null_with_no_search_is_refused() -> None:
    with pytest.raises(ValidationError, match="has none"):
        selection_null(np.ones(10), [], EQUAL, pick=MEAN, own_draws=1, seed=0)


def test_the_bootstrap_variance_leaves_out_only_lags_that_weigh_nothing() -> None:
    """Over a soxmr-length window the weights of most lags fall below `1e-12` and are left out;
    the variance is the same, to the float, as the sum over every lag."""
    from kanso.criteria.book import _bootstrap_variance

    rng = np.random.default_rng(23)
    periods = 720
    deviations = rng.normal(size=(periods, 3))
    deviations -= deviations.mean(axis=0)
    block = block_length(periods)
    q = 1.0 / block
    every = np.sum(deviations * deviations, axis=0) / periods
    for lag in range(1, periods):
        weight = (1 - lag / periods) * (1 - q) ** lag + (lag / periods) * (1 - q) ** (periods - lag)
        every = every + 2 * weight * np.sum(deviations[lag:] * deviations[:-lag], axis=0) / periods

    assert _bootstrap_variance(deviations, block) == pytest.approx(every / periods, rel=1e-9)


@pytest.mark.parametrize(
    ("objective", "said"),
    [(None, "objective"), ("wf_sharpe_net", "is not a contribution")],
)
def test_a_book_s_correction_judges_only_the_objective_it_deflates(
    objective: str | None, said: str
) -> None:
    from kanso.criteria import gates as registry
    from tests.criteria.builders import context, make_hyp

    run = build_run((1.0, -0.5, 2.0, 0.5) * 5)
    ref = (
        None if objective is None else {"id": objective, "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    hyp = make_hyp(members=["demo_one", "demo_two"]).model_copy(
        update={"objective": None if ref is None else make_hyp(objective=ref).objective}
    )

    found = registry()["deflated_contribution"].evaluate(
        context(
            run,
            hyp=hyp,
            params={"min_probability": 0.95},
            research_run=run,
            selection=lambda: pytest.fail("a correction that judges nothing strikes no null"),
        )
    )

    assert found.passed and found.skipped is not None and said in found.skipped
