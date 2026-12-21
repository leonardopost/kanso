"""Every implemented gate, on hand-built runs whose answer is arithmetic."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, timedelta
from math import nextafter
from pathlib import Path
from statistics import NormalDist
from typing import Any

import pytest

import kanso
from kanso.criteria import Adjustment, CardRun, DatasetFacts, Held, Trade, catalogue, gates
from kanso.criteria.gates import (
    NEVER_HELD,
    NO_DEPLOYED_BOOK,
    NO_FLOOR,
    book_correlation,
    bootstrap,
    capacity_vs_adv,
    cost_stress,
    deflated_sharpe,
    embargoed_window,
    expected_maximum,
    intraday_drawdown,
    leg_edge,
    maintenance_margin,
    max_drawdown,
    max_hold,
    min_trades,
    position_size,
    positive_folds,
    publication_lag,
    strategy_integrity,
    stressed,
    walk_forward_consistency,
)
from kanso.criteria.objectives import marginal_net_edge_bps, wf_sharpe_net, wf_sharpe_vs_hold
from kanso.criteria.quantities import (
    fill_path_drawdown_pct,
    on_equity,
    periods_per_year,
    variance,
)
from kanso.criteria.run import NS_PER_SECOND, Fill, Sized, midnight_ns
from kanso.errors import PreconditionError
from tests.criteria.builders import (
    START,
    at,
    book,
    build_run,
    context,
    fill,
    held,
    make_hyp,
    trade,
)

DAYS = [date(2024, 1, 1 + i) for i in range(4)]
FLAT = (0.0, 0.0, 0.0, 0.0)
SHARPE_HYP = {"objective": {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}}
HOLD_HYP = {
    "benchmark": {"hold": "first_leg"},
    "objective": {"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 1.0}},
}
"""A hypothesis measured against a hold of its first leg."""
RISING = build_run((3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0))
HOLDING = build_run((1.0, 2.0, 1.0, 3.0, 2.0, 1.0, 2.0, 2.0))
"""A strategy's eight days and a hold's over the same eight, so each fold is two days."""


def trading_run(*pnl: float, cost: float = 0.0) -> Any:
    """A four-day run closing one trade a day on a 10,000 notional."""
    return build_run(
        FLAT,
        trades=tuple(
            trade(day, pnl=value, notional=10_000.0, cost=cost)
            for day, value in zip(DAYS, pnl, strict=True)
        ),
    )


# --- max_hold ---------------------------------------------------------------------


def closed(instrument: str, opened_ns: int, closed_ns: int) -> Trade:
    """A position of one hundred shares, opened and closed at these instants."""
    return Trade(
        opened_ns=opened_ns,
        closed_ns=closed_ns,
        instrument_id=instrument,
        qty=100.0,
        avg_open=100.0,
        avg_close=100.0,
        pnl_net=0.0,
        cost=0.0,
        fills=(),
    )


def open_at_the_close(run: Any, instrument: str = "DEMO", qty: float = 100.0) -> Any:
    """The run with `instrument` still held at its last period end."""
    mark = Held(ts_ns=run.period_ends_ns[-1], instrument_id=instrument, qty=qty, notional=10_000.0)
    return replace(run, held=(*run.held, mark))


def test_max_hold_times_a_closed_position_from_its_entry_fill_to_its_exit_fill() -> None:
    run = build_run(
        FLAT * 2, trades=(closed("DEMO", at(START, 9), at(START + timedelta(days=3), 9)),)
    )

    result = max_hold.evaluate(context(run, params={"days": 3}))

    assert result.passed
    assert result.evidence["longest_days"] == 3.0
    assert result.evidence["measured_on"] == "fills"
    assert result.evidence["trading_days"] is None
    assert not max_hold.evaluate(context(run, params={"days": 2})).passed


def test_max_hold_counts_a_weekend_inside_a_hold_and_refuses_one_hour_over() -> None:
    """Fills are instants, so the days between them are the days there were."""
    friday, monday = date(2024, 3, 8), date(2024, 3, 11)
    exact = build_run(
        FLAT * 2, start=friday, trades=(closed("DEMO", at(friday, 9), at(monday, 9)),)
    )
    late = build_run(
        FLAT * 2, start=friday, trades=(closed("DEMO", at(friday, 9), at(monday, 10)),)
    )

    assert max_hold.evaluate(context(exact, params={"days": 3})).evidence["longest_days"] == 3.0
    assert max_hold.evaluate(context(exact, params={"days": 3})).passed
    assert not max_hold.evaluate(context(late, params={"days": 3})).passed


def test_max_hold_times_a_position_still_open_at_the_window_close_from_its_first_fill() -> None:
    """No trade ever closed, so a trade count alone would see nothing to refuse."""
    run = open_at_the_close(build_run(FLAT * 2, fills=(fill(START + timedelta(days=1)),)))

    result = max_hold.evaluate(context(run, params={"days": 7}))

    assert result.passed
    assert result.evidence["longest_days"] == pytest.approx(6.5)
    assert result.evidence["n_positions"] == 1
    assert not max_hold.evaluate(context(run, params={"days": 6})).passed


def test_max_hold_reads_a_reopened_position_from_the_fill_after_the_last_close() -> None:
    day = [START + timedelta(days=i) for i in range(8)]
    run = open_at_the_close(
        build_run(
            FLAT * 2,
            trades=(closed("DEMO", at(day[0]), at(day[1])),),
            fills=(fill(day[0]), fill(day[1]), fill(day[3])),
        )
    )

    result = max_hold.evaluate(context(run, params={"days": 5}))

    assert result.evidence["n_positions"] == 2
    assert result.evidence["longest_days"] == pytest.approx(4.5), "day 3 noon to the close of day 7"
    assert result.passed


def weekdays(start: date, n: int) -> list[date]:
    """The first `n` trading days from `start`, weekends skipped."""
    days: list[date] = []
    day = start
    while len(days) < n:
        if day.weekday() < 5:
            days.append(day)
        day += timedelta(days=1)
    return days


MONDAY = date(2024, 3, 4)


def sessions(n: int = 8, **fields: Any) -> Any:
    """A daily run over `n` trading days from a Monday, with no period end on a weekend."""
    days = weekdays(MONDAY, n)
    run = build_run((0.0,) * n, start=MONDAY, days=(days[-1] - MONDAY).days + 1, **fields)
    return replace(run, period_ends_ns=tuple(at(day, 20) for day in days))


def test_max_hold_counts_trading_days_so_a_weekend_inside_a_hold_adds_nothing() -> None:
    """Friday morning to Tuesday morning: four calendar days, held across two session ends."""
    run = sessions(trades=(closed("DEMO", at(date(2024, 3, 8), 9), at(date(2024, 3, 12), 9)),))

    result = max_hold.evaluate(context(run, params={"trading_days": 2}))

    assert result.passed
    assert result.evidence["longest_trading_days"] == 2
    assert result.evidence["longest_days"] == 4.0
    assert not max_hold.evaluate(context(run, params={"trading_days": 1})).passed
    assert not max_hold.evaluate(context(run, params={"days": 3})).passed, "calendar days count it"


def test_max_hold_refuses_a_position_over_either_limit_when_both_are_set() -> None:
    run = sessions(trades=(closed("DEMO", at(date(2024, 3, 8), 9), at(date(2024, 3, 12), 9)),))

    result = max_hold.evaluate(context(run, params={"days": 4, "trading_days": 1}))

    assert not result.passed
    assert result.evidence["n_over"] == 1


def test_max_hold_counts_an_open_position_across_the_session_ends_to_the_close() -> None:
    run = open_at_the_close(sessions(fills=(fill(date(2024, 3, 11)),)))

    result = max_hold.evaluate(context(run, params={"trading_days": 3}))

    assert result.passed
    assert result.evidence["longest_trading_days"] == 3, "Monday, Tuesday and Wednesday's ends"
    assert not max_hold.evaluate(context(run, params={"trading_days": 2})).passed


def test_max_hold_counts_trading_days_only_on_a_daily_return_period() -> None:
    hourly = replace(
        build_run(FLAT * 2, trades=(closed("DEMO", at(START, 9), at(START, 15)),)), period="1h"
    )
    empty = build_run((), days=1, trades=(closed("DEMO", at(START, 9), at(START, 15)),))

    result = max_hold.evaluate(context(hourly, params={"trading_days": 5}))

    assert result.passed and "'1h'" in str(result.skipped)
    assert max_hold.evaluate(context(empty, params={"trading_days": 5})).skipped is not None
    assert max_hold.evaluate(context(hourly, params={"days": 1})).skipped is None


def test_max_hold_counts_an_attached_construct_s_trading_days_by_the_ends_it_spans() -> None:
    host = build_run(FLAT * 2)
    marks = tuple(
        Held(ts_ns=end, instrument_id="DEMO", qty=100.0, notional=10_000.0)
        for end in host.period_ends_ns[:5]
    )
    combined = replace(host, held=marks)

    result = max_hold.evaluate(context(combined, host_run=host, params={"trading_days": 5}))

    assert result.passed
    assert result.evidence["longest_trading_days"] == 5
    assert not max_hold.evaluate(
        context(combined, host_run=host, params={"trading_days": 4})
    ).passed


def test_max_hold_without_a_limit_or_a_position_judges_nothing() -> None:
    assert max_hold.evaluate(context(build_run(FLAT))).skipped is not None
    assert max_hold.evaluate(context(build_run(FLAT), params={"days": 5})).skipped is not None


def test_max_hold_times_an_attached_construct_on_period_ends_by_instrument_and_sign() -> None:
    """The candidate's fills are its host's too, so its positions are read at period ends."""
    host = build_run(FLAT * 2)
    marks = tuple(
        Held(ts_ns=end, instrument_id="DEMO", qty=100.0 if i < 4 else -100.0, notional=10_000.0)
        for i, end in enumerate(host.period_ends_ns)
    )
    combined = replace(host, held=marks)

    result = max_hold.evaluate(context(combined, host_run=host, params={"days": 4}))

    assert result.passed
    assert result.evidence["measured_on"] == "period_ends"
    assert result.evidence["n_positions"] == 2, "a reversal in one instrument is two positions"
    assert result.evidence["longest_days"] == 4.0
    assert not max_hold.evaluate(context(combined, host_run=host, params={"days": 3})).passed


def test_max_hold_on_period_ends_is_unmoved_by_a_clock_change_inside_the_stretch() -> None:
    host = build_run(FLAT * 2)
    shifted = list(host.period_ends_ns)
    shifted[4:] = [end + 3600 * NS_PER_SECOND for end in shifted[4:]]
    host = replace(host, period_ends_ns=tuple(shifted))
    marks = tuple(
        Held(ts_ns=end, instrument_id="DEMO", qty=100.0, notional=10_000.0) for end in shifted
    )

    result = max_hold.evaluate(
        context(replace(host, held=marks), host_run=host, params={"days": 8})
    )

    assert result.passed
    assert result.evidence["longest_days"] == 8.0


def test_max_hold_on_period_ends_starts_a_new_position_after_a_flat_end() -> None:
    host = build_run(FLAT * 2)
    ends = host.period_ends_ns
    marks = tuple(
        Held(ts_ns=ends[i], instrument_id="DEMO", qty=100.0, notional=10_000.0)
        for i in (0, 1, 2, 5, 6, 7)
    )

    result = max_hold.evaluate(
        context(replace(host, held=marks), host_run=host, params={"days": 3})
    )

    assert result.passed
    assert result.evidence["n_positions"] == 2
    assert result.evidence["longest_days"] == 3.0


def test_max_hold_times_closed_trades_even_when_the_window_holds_no_period() -> None:
    run = build_run((), days=1, trades=(closed("DEMO", at(START, 9), at(START, 15)),))

    result = max_hold.evaluate(context(run, params={"days": 1}))

    assert result.passed
    assert result.evidence["longest_days"] == 0.25


def test_max_hold_for_an_attached_construct_that_added_nothing_judges_nothing() -> None:
    host = build_run(FLAT, holdings=tuple(held(DAYS[i], 10_000.0) for i in range(4)))

    result = max_hold.evaluate(context(host, host_run=host, params={"days": 1}))

    assert result.passed and result.skipped is not None


def test_max_hold_tells_the_classifier_how_an_attached_construct_is_timed() -> None:
    """The classifier reads `meaningful_when` while it chooses a construct and this gate
    together; a text naming the fills reading alone told it an attached construct's cap was
    timed on the combined run's fills, where the gate times only what the construct added to
    its host, at period ends."""
    told = catalogue()["max_hold"].meaningful_when

    assert told is not None
    assert "fill to fill, an open one to the window's close" in told
    assert "an attached one only what it adds to its host at period ends" in told


# --- min_trades -------------------------------------------------------------------


def test_min_trades_counts_the_window_and_every_fold() -> None:
    result = min_trades.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0), params={"min": 4}))
    assert result.passed
    assert result.evidence["trades_per_fold"] == [1, 1, 1, 1]


def test_min_trades_fails_a_window_with_too_few() -> None:
    assert not min_trades.evaluate(
        context(trading_run(1.0, 1.0, 1.0, 1.0), params={"min": 5})
    ).passed


def test_min_trades_fails_when_a_fold_traded_nothing() -> None:
    run = build_run(FLAT, trades=tuple(trade(DAYS[0], pnl=1.0) for _ in range(9)))
    assert not min_trades.evaluate(context(run, params={"min": 4})).passed


def test_min_trades_without_a_minimum_judges_nothing() -> None:
    result = min_trades.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0)))
    assert result.passed and result.skipped is not None


def test_min_trades_says_nothing_of_where_the_metric_was_earned() -> None:
    """A metric one fold earned passes it, every other fold closing a losing trade, and only
    `positive_folds` refuses that card; the text the classifier reads once said a metric
    earned in one fold was refused here, beside `positive_folds`' text in almost its words."""
    lopsided = trading_run(40.0, -1.0, -1.0, -1.0)
    told = catalogue()["min_trades"].meaningful_when

    assert min_trades.evaluate(context(lopsided, params={"min": 4})).passed
    assert not positive_folds.evaluate(context(lopsided, params={"min_positive_folds": 4})).passed
    assert told is not None
    assert "a closed trade in every fold" in told
    assert "says nothing of where the metric was earned: positive_folds judges that" in told
    assert "earned in one fold is refused" not in told


# --- leg_edge ---------------------------------------------------------------------


def spell(day: date, pnl: float, leg: str = "LEG", notional: float = 10_000.0) -> Trade:
    """One of `leg`'s closed positions, opened and closed on `day`, netting `pnl`."""
    return replace(trade(day, pnl=pnl, notional=notional), instrument_id=leg)


def two_day_folds(*spells: Trade) -> Any:
    """An eight-day run cut into four two-day folds, closing these spells."""
    return context(build_run(FLAT * 2, trades=spells), params={"leg": "LEG", "min_sharpe": 0.0})


def test_leg_edge_is_the_annualised_sharpe_of_the_leg_s_spell_returns_per_fold() -> None:
    # Fold one closes returns of 1% and 3%: mean 2%, one-dof deviation sqrt(2)%, two
    # spells over a two-day fold, so the annualisation is sqrt(2 / (2 / 365.25)).
    days = [START + timedelta(days=i) for i in range(8)]
    ctx = two_day_folds(spell(days[0], 100.0), spell(days[1], 300.0), spell(days[4], 50.0))

    result = leg_edge.evaluate(ctx)

    assert result.passed
    expected = (0.02 / (2**0.5 / 100)) * (365.25) ** 0.5
    assert result.evidence["folds"][0] == pytest.approx(expected)
    assert result.evidence["folds"][1] is None, "a fold that closed no spell is not judged"
    assert result.evidence["folds"][2] == 0.0, "one spell cannot vary"
    assert result.evidence["spells_per_fold"] == [2, 0, 1, 0]
    assert result.evidence["n_spells"] == 3 == sum(result.evidence["spells_per_fold"])
    assert result.evidence["worst"] == 0.0


def test_leg_edge_refuses_a_fold_whose_spells_lost() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    ctx = two_day_folds(
        spell(days[0], 100.0), spell(days[1], 300.0), spell(days[6], -100.0), spell(days[7], -300.0)
    )

    result = leg_edge.evaluate(ctx)

    assert not result.passed
    assert result.evidence["n_below"] == 1
    assert result.evidence["worst"] < 0
    assert result.evidence["folds"][3] == pytest.approx(-result.evidence["folds"][0])


def test_leg_edge_holds_every_fold_to_the_floor_and_clears_it_inclusively() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    ctx = two_day_folds(spell(days[0], 100.0), spell(days[1], 300.0), spell(days[4], 50.0))

    assert leg_edge.evaluate(ctx).passed, "zero clears a floor of zero"
    assert not leg_edge.evaluate(replace(ctx, params={"leg": "LEG", "min_sharpe": 0.5})).passed, (
        "the single-spell fold scores zero, and zero is below a floor of one half"
    )


def test_leg_edge_reads_only_the_named_leg_and_its_net_returns() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    other = [spell(days[i], -500.0, leg="OTHER") for i in range(8)]
    ctx = two_day_folds(spell(days[0], 100.0), spell(days[1], 300.0), *other)

    result = leg_edge.evaluate(ctx)

    assert result.passed
    assert result.evidence["leg"] == "LEG"
    assert result.evidence["n_spells"] == 2
    # The return is pnl_net over the opening notional, so a costlier spell scores lower.
    dearer = replace(ctx.run, trades=(spell(days[0], 100.0), spell(days[1], 100.0)))
    assert leg_edge.evaluate(replace(ctx, run=dearer)).evidence["folds"][0] == 0.0


def test_leg_edge_counts_a_spell_by_the_fold_that_closed_it() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    straddling = replace(spell(days[3], 100.0), opened_ns=at(days[0], 9))
    ctx = two_day_folds(straddling, spell(days[2], 300.0))

    result = leg_edge.evaluate(ctx)

    assert result.evidence["spells_per_fold"] == [0, 2, 0, 0]


def test_leg_edge_counts_each_fold_s_own_spells_when_an_edge_falls_inside_a_day() -> None:
    """Ten days into four folds cut at 06:00, 12:00 and 18:00, never at midnight.

    `CardRun.between` cuts a fold's trades at the exact edge while its `bounds` are the
    fold's whole calendar days, so day two belongs to the bounds of folds one and two
    both: a gate reading `bounds` would count a spell closed on it twice.
    """
    days = [START + timedelta(days=i) for i in range(10)]
    before_dawn = replace(spell(days[2], 100.0), opened_ns=at(days[1], 9), closed_ns=at(days[2], 3))
    run = build_run((0.0,) * 10, trades=(spell(days[0], 50.0), before_dawn, spell(days[2], 300.0)))

    result = leg_edge.evaluate(context(run, params={"leg": "LEG", "min_sharpe": 0.0}))

    assert (
        result.evidence["spells_per_fold"] == [len(f.trades) for f in run.folds(4)] == [2, 1, 0, 0]
    )
    assert sum(result.evidence["spells_per_fold"]) == result.evidence["n_spells"] == 3
    assert result.evidence["folds"][1] == 0.0, "the 15:00 spell is the second fold's only one"


def test_leg_edge_counts_a_spell_still_open_at_the_window_close_nowhere() -> None:
    run = build_run(
        FLAT * 2,
        fills=(replace(fill(DAYS[0]), instrument_id="LEG"),),
        holdings=(held(START + timedelta(days=7), 10_000.0, instrument_id="LEG"),),
    )

    result = leg_edge.evaluate(context(run, params={"leg": "LEG", "min_sharpe": 0.0}))

    assert result.passed and result.skipped is not None
    assert "LEG closed no spell" in str(result.skipped)


def test_leg_edge_subtracts_the_spells_the_host_s_own_run_closed() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    hosts = (spell(days[0], 100.0), spell(days[1], 300.0))
    host = build_run(FLAT * 2, trades=hosts)
    combined = replace(host, trades=(*hosts, spell(days[4], -100.0), spell(days[5], -300.0)))
    params = {"leg": "LEG", "min_sharpe": 0.0}

    result = leg_edge.evaluate(context(combined, host_run=host, params=params))

    assert not result.passed
    assert result.evidence["spells_per_fold"] == [0, 0, 2, 0]
    assert leg_edge.evaluate(context(combined, params=params)).evidence["n_spells"] == 4
    unchanged = leg_edge.evaluate(context(host, host_run=host, params=params))
    assert unchanged.skipped is not None, "a construct that added nothing is not judged"


def test_leg_edge_judges_nothing_when_every_spell_closed_outside_the_window() -> None:
    """A run whose trades were not cut to its window has no fold to count them by."""
    late = spell(START + timedelta(days=20), 100.0)

    result = leg_edge.evaluate(two_day_folds(late))

    assert result.passed and result.skipped is not None
    assert "inside the window's folds" in str(result.skipped)


def test_leg_edge_ignores_a_spell_that_opened_nothing() -> None:
    days = [START + timedelta(days=i) for i in range(8)]
    empty = replace(spell(days[0], 0.0), avg_open=0.0)

    result = leg_edge.evaluate(two_day_folds(empty))

    assert result.skipped is not None


@pytest.mark.parametrize(
    "params", [{}, {"leg": "LEG"}, {"min_sharpe": 0.0}, {"leg": 7, "min_sharpe": 0.0}]
)
def test_leg_edge_without_a_leg_and_a_floor_judges_nothing(params: Any) -> None:
    run = build_run(FLAT * 2, trades=(spell(START, 100.0),))

    result = leg_edge.evaluate(context(run, params=params))

    assert result.passed and result.skipped is not None
    assert "no leg or no floor was chosen" in str(result.skipped)


# Two adjacent doubles, constructed rather than measured: they reproduce the spread of the
# measured case, around 5e-17 at a return of a few tenths. What was measured, in a live
# workspace, is the consequence — hypothesis sox_dir's baseline card recorded leg
# SOXS.ARCA's folds as [0.2735268775372813, -0.5352387464408962, -6113058453210397.0,
# 0.5114293200522522], the third a fold whose spells' returns agreed to fifteen digits. The
# returns themselves were not recorded, so a pair standing in for them is all this can be.
DENORMAL_RETURNS = (0.31, nextafter(0.31, 1.0))


def test_leg_edge_scores_zero_for_a_fold_whose_spells_vary_only_in_the_last_bits() -> None:
    """A spread of 1e-16 is not variation, and a Sharpe of 1e17 is not a measurement."""
    spread = DENORMAL_RETURNS[1] - DENORMAL_RETURNS[0]
    assert 0.0 < spread < 1e-15, "the two returns differ, but only in the last bits"
    days = [START + timedelta(days=i) for i in range(8)]
    pair = (
        spell(days[0], DENORMAL_RETURNS[0], notional=1.0),
        spell(days[1], DENORMAL_RETURNS[1], notional=1.0),
    )

    result = leg_edge.evaluate(two_day_folds(*pair))

    assert result.evidence["folds"][0] == 0.0
    assert result.passed, "a fold that cannot vary scores zero, which clears a floor of zero"


def test_leg_edge_still_measures_a_spread_a_leg_s_returns_really_carry() -> None:
    """The floor catches the arithmetic and never a difference a fill produced."""
    days = [START + timedelta(days=i) for i in range(8)]
    pair = (spell(days[0], 0.010000, notional=1.0), spell(days[1], 0.010001, notional=1.0))

    result = leg_edge.evaluate(two_day_folds(*pair))

    assert result.evidence["folds"][0] > 0.0


def test_a_leg_edge_skip_carries_its_reason_and_what_it_reached_in_its_evidence() -> None:
    """A card stores a gate's evidence, so a PASS with an empty one tells the operator
    that the leg was judged and cleared, which is the opposite of what happened."""
    days = [START + timedelta(days=i) for i in range(8)]
    none_chosen = leg_edge.evaluate(context(build_run(FLAT * 2), params={}))
    never_traded = leg_edge.evaluate(two_day_folds(spell(days[0], 100.0, leg="OTHER")))
    outside = leg_edge.evaluate(two_day_folds(spell(START + timedelta(days=20), 100.0)))

    for result in (none_chosen, never_traded, outside):
        assert result.passed and result.skipped is not None
        assert result.evidence["reason"] == result.skipped
    assert none_chosen.evidence == {"reason": none_chosen.skipped}
    assert never_traded.evidence["leg"] == "LEG"
    assert never_traded.evidence["n_spells"] == 0
    assert outside.evidence["spells_per_fold"] == [0, 0, 0, 0]
    assert outside.evidence["folds"] == [None, None, None, None]
    assert outside.evidence["n_spells"] == 1


# --- max_drawdown -----------------------------------------------------------------


def test_max_drawdown_reads_the_hypothesis_own_limit() -> None:
    run = build_run((100.0, -200.0, 50.0), capital=1_000.0)
    result = max_drawdown.evaluate(context(run))
    assert not result.passed
    assert result.evidence == {"max_drawdown_pct": pytest.approx(20.0), "limit_pct": 15.0}


def test_max_drawdown_passes_inside_the_limit() -> None:
    run = build_run((100.0, -50.0, 50.0), capital=1_000.0)
    assert max_drawdown.evaluate(context(run)).passed


# --- intraday_drawdown ------------------------------------------------------------


def _round_trip(
    day: date, qty: float, buy_px: float, sell_px: float, hours: tuple[int, int]
) -> tuple[Fill, Fill]:
    """A buy and a sell of `qty` inside one session, a share each, at the stated hours."""
    return (
        Fill(at(day, hours[0]), "DEMO", "BUY", qty, buy_px, 0.0),
        Fill(at(day, hours[1]), "DEMO", "SELL", qty, sell_px, 0.0),
    )


def test_intraday_drawdown_sees_a_fall_the_period_ends_never_show() -> None:
    """Buy 100 at 100, sell at 94 at noon — a 6% fall on a 10,000 book — then buy at 94 and
    sell at 100 before the close: the day ends where it began, so `max_drawdown` reads 0%
    and the fill path reads the 6% the book took."""
    fills = _round_trip(DAYS[0], 100.0, 100.0, 94.0, (10, 12)) + _round_trip(
        DAYS[0], 100.0, 94.0, 100.0, (13, 15)
    )
    run = build_run((0.0,), fills=fills, capital=10_000.0)
    tight = make_hyp(risk_limits={"max_position_pct": 20, "max_drawdown_pct": 5, "max_leverage": 1})

    period_end = max_drawdown.evaluate(context(run, hyp=tight))
    intraday = intraday_drawdown.evaluate(context(run, hyp=tight))

    assert period_end.passed and period_end.evidence["max_drawdown_pct"] == 0.0
    assert not intraday.passed
    assert intraday.evidence["max_drawdown_pct"] == pytest.approx(6.0)
    assert intraday.evidence["period_end_pct"] == 0.0
    assert intraday.evidence["trough_ns"] == at(DAYS[0], 12)
    assert intraday.evidence["limit_pct"] == 5.0
    assert intraday.evidence["fills"] == 4


def test_intraday_drawdown_marks_an_open_position_at_its_last_fill_and_meets_the_period_end() -> (
    None
):
    """Bought at 100 and still held: between fills the position is marked at 100, so no fall
    is read until the period end, where the runner struck the equity at the day's mark —
    9,500 — and the path re-anchors to it: a 5% fall read at the end, exactly as
    `max_drawdown` reads it, and the two agree."""
    fills = (Fill(at(DAYS[0], 10), "DEMO", "BUY", 100.0, 100.0, 0.0),)
    run = build_run((-500.0,), fills=fills, capital=10_000.0)

    intraday = intraday_drawdown.evaluate(context(run))

    assert intraday.passed
    assert intraday.evidence["max_drawdown_pct"] == pytest.approx(5.0)
    assert intraday.evidence["period_end_pct"] == pytest.approx(5.0)
    assert intraday.evidence["trough_ns"] == run.period_ends_ns[0]


def test_intraday_drawdown_is_never_shallower_than_the_period_end_reading() -> None:
    """A path through fills and ends holds every end the period-end path holds."""
    fills = _round_trip(DAYS[0], 100.0, 100.0, 98.0, (10, 12))
    run = build_run((-200.0, -300.0, 100.0), fills=fills, capital=10_000.0)

    intraday = intraday_drawdown.evaluate(context(run))

    assert intraday.evidence["max_drawdown_pct"] >= intraday.evidence["period_end_pct"]
    assert intraday.evidence["period_end_pct"] == pytest.approx(5.0)


def test_intraday_drawdown_re_anchors_at_each_period_end_a_fill_passes() -> None:
    """A fill on the third day: the two period ends before it are folded into the path first
    — the peak and the trough they hold, and the re-anchor to the equity struck at each — so a
    fall across the ends and a fall inside the day are read on one path."""
    fills = _round_trip(DAYS[2], 100.0, 100.0, 97.0, (10, 12))
    run = build_run((300.0, -600.0, -300.0), fills=fills, capital=10_000.0)

    result = intraday_drawdown.evaluate(context(run))

    # the peak is 10,300 after day one; the day-three round trip loses 300 on a book the
    # runner struck at 9,700 at that day's end: the trough is 9,700 − 300 = 9,400 at noon
    assert result.evidence["max_drawdown_pct"] == pytest.approx(9.0)
    assert result.evidence["trough_ns"] == at(DAYS[2], 12)
    assert result.evidence["period_end_pct"] == pytest.approx(9.0)


def test_intraday_drawdown_with_no_fills_is_the_period_end_path() -> None:
    run = build_run((100.0, -200.0, 50.0), capital=1_000.0)
    result = intraday_drawdown.evaluate(context(run))
    assert not result.passed
    assert result.evidence["max_drawdown_pct"] == pytest.approx(20.0)
    assert result.evidence["trough_ns"] == run.period_ends_ns[1]


def _end(day: int) -> int:
    """The instant `build_run` ends day `day` of its window at."""
    return midnight_ns(DAYS[day] + timedelta(days=1)) - 1


@pytest.mark.parametrize(("mark", "fall"), [(12.0, 0.0), (8.0, 200.0)], ids=["up", "down"])
def test_a_position_held_across_a_period_end_moves_the_path_once(mark: float, fall: float) -> None:
    """Bought 100 at 10, marked at an end at `mark` and sold there the next day: the book never
    moved after the end, so the path reads only what the end read — nothing when the mark
    rose to 12, the 200 it fell when it fell to 8. Re-marked from the last fill's 10 at the
    sale, the move to the mark was counted again on top of the re-anchor that already held
    it: 200 on a book that never fell, and 400 on one that fell 200."""
    capital = 30_000.0
    moved = 100.0 * (mark - 10.0)
    run = build_run(
        (moved, 0.0),
        capital=capital,
        fills=(
            Fill(at(DAYS[0], 10), "DEMO", "BUY", 100.0, 10.0, 0.0),
            Fill(at(DAYS[1], 10), "DEMO", "SELL", 100.0, mark, 0.0),
        ),
        holdings=(Held(ts_ns=_end(0), instrument_id="DEMO", qty=100.0, notional=100.0 * mark),),
    )

    result = intraday_drawdown.evaluate(context(run))

    assert result.evidence["max_drawdown_pct"] == pytest.approx(fall / capital * 100.0)
    assert result.evidence["max_drawdown_pct"] == pytest.approx(result.evidence["period_end_pct"])


SPLIT_NS = midnight_ns(DAYS[1]) + 1
"""A one-for-ten reverse split of DEMO, applied at the second day's first instant."""

SPLIT = Adjustment(SPLIT_NS, "DEMO", qty=-905.0, paid=50.0, ratio=0.1)
"""What it did to 1,005 shares: 100 kept, five old shares paid out at 10."""


def _through_a_split(*adjusted: Adjustment) -> CardRun:
    """1,005 DEMO bought at 10 on the first day and held through `SPLIT`, a share of OTHER
    bought at 1 the next morning and DEMO's 100 sold at 100 at noon: a book worth 100,000
    at every instant, and every end struck there."""
    run = build_run(
        (0.0, 0.0),
        fills=(
            Fill(at(DAYS[0], 10), "DEMO", "BUY", 1_005.0, 10.0, 0.0),
            Fill(at(DAYS[1], 11), "OTHER", "BUY", 1.0, 1.0, 0.0),
            Fill(at(DAYS[1], 12), "DEMO", "SELL", 100.0, 100.0, 0.0),
        ),
        holdings=(
            Held(ts_ns=_end(0), instrument_id="DEMO", qty=1_005.0, notional=10_050.0),
            Held(ts_ns=_end(1), instrument_id="OTHER", qty=1.0, notional=1.0),
        ),
    )
    return replace(run, adjustments=adjusted)


def test_a_split_is_replayed_where_the_runner_booked_it() -> None:
    """The quantity the split changed, the price restated into the new shares and the cash it
    paid in lieu: the book reads 100,000 at OTHER's fill and at DEMO's sale, and nothing
    fell. Replayed from the fills alone the sale left 905 of the shares the split took away,
    marked at 100: a path that rose 90,450 and fell back at the next end, read as 90.45%."""
    result = intraday_drawdown.evaluate(context(_through_a_split(SPLIT)))

    assert result.evidence["max_drawdown_pct"] == 0.0
    assert result.evidence["trough_ns"] is None


@pytest.mark.parametrize("before", [0, 1, 2], ids=["none before", "one before", "both before"])
def test_a_split_is_replayed_among_the_fills_of_its_instant_where_the_venue_applied_it(
    before: int,
) -> None:
    """1,000 DEMO held at 10, and two more fills of DEMO, of 100 and of 10, at the instant the
    venue applied the one-for-ten: the ones it matched before the split are struck at 10 in
    the old shares, the rest at 100 in the new, and the split takes nine shares in ten of what
    was held when it fell. The book is worth 100,000 at every instant, and the path, replaying
    the split after the fills the venue matched before it (`fills_before`), never falls.
    Replayed before them all, the path took 990 shares from the 1,000 and marked the 110 left
    at the add-on's old 10: 9.9% of the book."""
    added = (100.0, 10.0)
    held = 1_000.0 + sum(added[:before])
    split = Adjustment(SPLIT_NS, "DEMO", qty=-0.9 * held, paid=0.0, ratio=0.1, fills_before=before)
    run = build_run(
        (0.0, 0.0),
        fills=(
            Fill(at(DAYS[0], 10), "DEMO", "BUY", 1_000.0, 10.0, 0.0),
            *(
                Fill(SPLIT_NS, "DEMO", "BUY", qty, 10.0 if index < before else 100.0, 0.0)
                for index, qty in enumerate(added)
            ),
        ),
        holdings=(Held(ts_ns=_end(0), instrument_id="DEMO", qty=1_000.0, notional=10_000.0),),
    )

    replayed = replace(run, adjustments=(split,))

    assert fill_path_drawdown_pct(replayed)[0] == pytest.approx(0.0, abs=1e-9)
    if before:
        first = replace(run, adjustments=(replace(split, fills_before=0),))
        assert fill_path_drawdown_pct(first)[0] > 9.0


def test_a_run_recorded_without_its_adjustments_keeps_the_lost_shares_to_the_next_end() -> None:
    """A run stored before runs kept the splits applied to what they held carries none: its
    path still holds the 905 shares a split took away from the sale to the next period end,
    where the runner's holdings replace them, and reads the fall that makes."""
    result = intraday_drawdown.evaluate(context(_through_a_split()))

    assert result.evidence["max_drawdown_pct"] == pytest.approx(90_450.0 / 100_000.0 * 100.0)
    assert result.evidence["trough_ns"] == _end(1)


def test_a_split_whose_ratio_is_unknown_moves_the_shares_and_keeps_the_price() -> None:
    """An adjustment whose schedule names no split moves the shares and the cash and keeps
    the last price, which no ratio restates: 100 shares still at 10 at OTHER's fill, 9,000
    under the book, until the sale re-marks them."""
    unknown = Adjustment(SPLIT_NS, "DEMO", qty=-905.0, paid=50.0)

    assert fill_path_drawdown_pct(_through_a_split(unknown)) == (
        pytest.approx(9.0),
        at(DAYS[1], 11),
    )


def test_a_name_the_runner_did_not_hold_at_an_end_leaves_the_path_there() -> None:
    """A run stored without its adjustments holds the 905 shares a split took away until the
    next end, where the runner held no DEMO: they leave the path there, so a later purchase
    of DEMO at 50 marks only the ten it bought, and the fall is the one that end read. Kept
    past the end, the 905 were marked down from 100 to 50 at the purchase, a fall of 45,250
    the book never took."""
    run = build_run(
        (0.0, 0.0, 0.0),
        fills=(
            *_through_a_split().fills,
            Fill(at(DAYS[2], 12), "DEMO", "BUY", 10.0, 50.0, 0.0),
        ),
        holdings=(
            *_through_a_split().held,
            Held(ts_ns=_end(2), instrument_id="DEMO", qty=10.0, notional=500.0),
            Held(ts_ns=_end(2), instrument_id="OTHER", qty=1.0, notional=1.0),
        ),
    )

    assert fill_path_drawdown_pct(run) == (pytest.approx(90.45), _end(1))


@pytest.mark.parametrize(
    ("below_zero", "fall"), [(True, 1_200.0), (False, 1_600.0)], ids=["kept", "recorded before"]
)
def test_a_position_marked_under_zero_at_an_end_moves_the_path_once(
    below_zero: bool, fall: float
) -> None:
    """Bought 100 at 10, marked at an end at -2 — a future's price can go under zero — and sold
    there the next day: the book fell 1,200 to the end and not after it. Its notional is an
    absolute, and set to it alone the position was marked at +2 after the end, so the sale
    moved the path by 400 the book never moved — the reading of a holding recorded before
    holdings said their mark was under zero."""
    capital = 30_000.0
    run = build_run(
        (-1_200.0, 0.0),
        capital=capital,
        fills=(
            Fill(at(DAYS[0], 10), "DEMO", "BUY", 100.0, 10.0, 0.0),
            Fill(at(DAYS[1], 10), "DEMO", "SELL", 100.0, -2.0, 0.0),
        ),
        holdings=(
            Held(
                ts_ns=_end(0),
                instrument_id="DEMO",
                qty=100.0,
                notional=200.0,
                below_zero=below_zero,
            ),
        ),
    )

    assert fill_path_drawdown_pct(run)[0] == pytest.approx(fall / capital * 100.0)


def test_a_split_of_a_position_the_path_never_saw_opened_moves_nothing_in_it() -> None:
    """A fold of a run holds the splits applied inside it to a position opened before it: the
    path holds nothing of that position until the fold's first end hands it the runner's, so
    the split is not replayed and its payment is left to that end's re-anchor. Replayed, the
    shares it took away would have been a short of 904 OTHER at its fill."""
    unseen = Adjustment(SPLIT_NS, "OTHER", qty=-905.0, paid=50.0, ratio=0.1)

    assert fill_path_drawdown_pct(_through_a_split(unseen, SPLIT)) == (0.0, None)


def test_a_run_recorded_without_its_holdings_keeps_what_its_fills_leave() -> None:
    """Before 0.3.0 a run kept no holdings, so the path has no runner's book to set at an end
    and keeps the quantity its fills leave: 100 bought at 10, half sold at 8 the next day, a
    fall of 200 on the 100 still held. Set to a book that held nothing, the path would have
    dropped the 100 at the first end and read none."""
    run = build_run(
        (0.0, -200.0),
        capital=30_000.0,
        fills=(
            Fill(at(DAYS[0], 10), "DEMO", "BUY", 100.0, 10.0, 0.0),
            Fill(at(DAYS[1], 10), "DEMO", "SELL", 50.0, 8.0, 0.0),
        ),
    )

    assert fill_path_drawdown_pct(run) == (pytest.approx(200.0 / 30_000.0 * 100.0), at(DAYS[1], 10))


def test_a_fill_s_cost_is_in_the_path() -> None:
    """A round trip at one price loses its costs and nothing else: the path falls by them."""
    fills = (
        Fill(at(DAYS[0], 10), "DEMO", "BUY", 100.0, 100.0, 50.0),
        Fill(at(DAYS[0], 12), "DEMO", "SELL", 100.0, 100.0, 50.0),
    )
    run = build_run((-100.0,), fills=fills, capital=10_000.0)
    result = intraday_drawdown.evaluate(context(run))
    assert result.evidence["max_drawdown_pct"] == pytest.approx(1.0)


# --- maintenance_margin -----------------------------------------------------------

FLOORED = {"book": {"maintenance_pct": 30.0}}


def test_maintenance_margin_holds_the_floor_the_hypothesis_declares() -> None:
    run = build_run((0.0, 0.0, 0.0), worst_ratio=(None, 0.45, 0.29))

    result = maintenance_margin.evaluate(context(run, hyp=make_hyp(**FLOORED)))

    assert not result.passed
    assert result.evidence == {
        "worst_ratio_pct": pytest.approx(29.0),
        "floor_pct": 30.0,
        "at_ns": run.period_ends_ns[2],
    }


def test_maintenance_margin_passes_a_book_that_touches_the_floor_and_no_lower() -> None:
    run = build_run((0.0, 0.0), worst_ratio=(0.3, 1.2))

    result = maintenance_margin.evaluate(context(run, hyp=make_hyp(**FLOORED)))

    assert result.passed and result.skipped is None
    assert result.evidence["worst_ratio_pct"] == pytest.approx(30.0)


def test_maintenance_margin_without_a_floor_judges_nothing() -> None:
    run = build_run((0.0,), worst_ratio=(0.01,))

    result = maintenance_margin.evaluate(context(run))

    assert result.passed
    assert result.skipped == NO_FLOOR


@pytest.mark.parametrize("series", [(), (None, None)], ids=["unrecorded", "never held"])
def test_maintenance_margin_on_a_book_that_held_nothing_judges_nothing(
    series: tuple[None, ...],
) -> None:
    run = build_run((0.0, 0.0), worst_ratio=series)

    result = maintenance_margin.evaluate(context(run, hyp=make_hyp(**FLOORED)))

    assert result.passed
    assert result.skipped == NEVER_HELD


# --- strategy_integrity -----------------------------------------------------------


def test_strategy_integrity_passes_a_clean_lane(lane: Path) -> None:
    result = strategy_integrity.evaluate(context(build_run((1.0,)), lane_dir=lane))
    assert result.passed
    assert result.evidence == {"n_problems": 0, "problems": []}


def test_strategy_integrity_fails_a_lane_that_reaches_the_catalog(lane: Path) -> None:
    (lane / "strategy.py").write_text("import nautilus_trader.persistence\n", encoding="utf-8")
    result = strategy_integrity.evaluate(context(build_run((1.0,)), lane_dir=lane))
    assert not result.passed
    assert result.evidence["n_problems"] == 1


def test_strategy_integrity_refuses_a_book_subscription_only_under_depth(lane: Path) -> None:
    """Under `depth` a subscription of its own hands the strategy every change of the book it
    is shown a view of; without the key it is an ordinary attribute."""
    (lane / "strategy.py").write_text("x = self.subscribe_order_book_depth\n", encoding="utf-8")
    shown = make_hyp(
        resolution="tick",
        data_requirements=["book", "trade"],
        depth={"every_ms": 100, "levels": 3},
    )

    assert strategy_integrity.evaluate(context(build_run((1.0,)), lane_dir=lane)).passed
    refused = strategy_integrity.evaluate(context(build_run((1.0,)), lane_dir=lane, hyp=shown))
    assert not refused.passed
    assert "denied under depth" in refused.evidence["problems"][0]


def test_strategy_integrity_refuses_the_bus_with_depth_or_without(lane: Path) -> None:
    """The bus hands the execution engine a command or a fill past the strategy's own
    methods, whatever the hypothesis declares."""
    (lane / "strategy.py").write_text("x = self.msgbus\n", encoding="utf-8")

    refused = strategy_integrity.evaluate(context(build_run((1.0,)), lane_dir=lane))
    assert not refused.passed
    assert "the engine's message bus" in refused.evidence["problems"][0]


def test_strategy_integrity_without_a_lane_directory_judges_nothing() -> None:
    result = strategy_integrity.evaluate(context(build_run((1.0,))))
    assert result.passed and result.skipped is not None


# --- embargoed_window -------------------------------------------------------------


def test_embargoed_window_compares_the_two_windows() -> None:
    result = embargoed_window.evaluate(
        context(
            trading_run(150.0, 150.0, 150.0, 150.0),
            params={"min_fraction": 0.5},
            research_run=trading_run(200.0, 200.0, 200.0, 200.0),
        )
    )
    assert result.passed
    assert result.evidence["certification"] == pytest.approx(150.0)
    assert result.evidence["research"] == pytest.approx(200.0)


def test_embargoed_window_fails_a_collapse_past_the_embargo() -> None:
    assert not embargoed_window.evaluate(
        context(
            trading_run(150.0, 150.0, 150.0, 150.0),
            params={"min_fraction": 0.9},
            research_run=trading_run(200.0, 200.0, 200.0, 200.0),
        )
    ).passed


def test_embargoed_window_fails_a_negative_certification_metric() -> None:
    assert not embargoed_window.evaluate(
        context(
            trading_run(-10.0, -10.0, -10.0, -10.0),
            params={"min_fraction": 0.0},
            research_run=trading_run(-100.0, -100.0, -100.0, -100.0),
        )
    ).passed


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"params": {"min_fraction": 0.5}},
        {"params": {"min_fraction": 0.5}, "hyp": make_hyp(objective=None, constraints=None)},
    ],
)
def test_embargoed_window_without_its_context_judges_nothing(overrides: Any) -> None:
    result = embargoed_window.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0), **overrides))
    assert result.passed and result.skipped is not None


def test_embargoed_window_does_not_tell_the_planner_it_is_the_one_out_of_sample_test() -> None:
    """`bootstrap` and `cost_stress` judge the same certification run; the text the planner
    reads once called this gate the one out-of-sample test, and later named `forward_holdout`,
    which the toolbox has since retired."""
    told = catalogue()["embargoed_window"].meaningful_when

    assert told is not None
    assert "keep min_fraction of what research measured" in told
    assert "forward_holdout" not in told
    assert "out-of-sample test" not in told


def test_embargoed_window_reads_each_window_against_its_own_benchmark() -> None:
    """A book below its capital throughout, whose room is its equity, is read against itself
    on the certification window and against another hold on the research window."""
    under = build_run(tuple(-change for change in RISING.returns))
    result = embargoed_window.evaluate(
        context(
            under,
            hyp=make_hyp(**HOLD_HYP),
            params={"min_fraction": 0.0},
            research_run=RISING,
            benchmark_run=under,
            benchmark_research_run=HOLDING,
        )
    )
    assert result.evidence["certification"] == 0.0
    assert result.evidence["research"] == pytest.approx(
        wf_sharpe_vs_hold.compute(RISING, 4, benchmark=HOLDING)[0]
    )
    assert not result.passed, "a strategy that only rode its hold's market beat nothing"


def test_a_benchmark_objective_without_its_benchmark_run_is_a_refusal_not_a_verdict() -> None:
    with pytest.raises(PreconditionError, match="benchmark's run"):
        embargoed_window.evaluate(
            context(
                RISING,
                hyp=make_hyp(**HOLD_HYP),
                params={"min_fraction": 0.0},
                research_run=RISING,
                host_run=HOLDING,
                host_research_run=HOLDING,
            )
        )


# --- walk_forward_consistency -----------------------------------------------------


def test_walk_forward_consistency_reads_the_research_folds_against_the_benchmark() -> None:
    result = walk_forward_consistency.evaluate(
        context(
            RISING,
            hyp=make_hyp(**HOLD_HYP),
            params={"min_positive_folds": 1},
            research_run=RISING,
            benchmark_run=RISING,
            benchmark_research_run=HOLDING,
        )
    )
    assert result.evidence["folds"] == pytest.approx(
        list(wf_sharpe_vs_hold.fold_values(RISING, 4, benchmark=HOLDING))
    )


def test_walk_forward_consistency_counts_positive_folds() -> None:
    result = walk_forward_consistency.evaluate(
        context(
            trading_run(50.0, 50.0, 50.0, 50.0),
            params={"min_positive_folds": 3},
            research_run=trading_run(100.0, -50.0, 200.0, 300.0),
        )
    )
    assert result.passed
    assert result.evidence["positive_folds"] == 3
    assert result.evidence["folds"] == pytest.approx([100.0, -50.0, 200.0, 300.0])


def test_walk_forward_consistency_fails_too_few_positive_folds() -> None:
    assert not walk_forward_consistency.evaluate(
        context(
            trading_run(50.0, 50.0, 50.0, 50.0),
            params={"min_positive_folds": 4},
            research_run=trading_run(100.0, -50.0, 200.0, 300.0),
        )
    ).passed


def test_walk_forward_consistency_does_not_judge_the_certification_window() -> None:
    """A certification window worse than every research fold is `embargoed_window`'s to
    refuse. Ranked against four selected research folds it is the worst a fifth of the time
    or more whatever the edge, so a clause asking it not to be refused sound candidates at
    random and was deleted; the gate reads the research folds and nothing else."""
    result = walk_forward_consistency.evaluate(
        context(
            trading_run(-100.0, -100.0, -100.0, -100.0),
            params={"min_positive_folds": 1},
            research_run=trading_run(100.0, -50.0, 200.0, 300.0),
        )
    )
    assert result.passed
    assert "certification" not in result.evidence


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"params": {"min_positive_folds": 1}},
        {"params": {"min_positive_folds": 1}, "hyp": make_hyp(objective=None, constraints=None)},
    ],
)
def test_walk_forward_consistency_without_its_context_judges_nothing(overrides: Any) -> None:
    result = walk_forward_consistency.evaluate(
        context(trading_run(1.0, 1.0, 1.0, 1.0), **overrides)
    )
    assert result.passed and result.skipped is not None


# --- positive_folds -----------------------------------------------------------------

MARGINAL = {"objective": {"id": "marginal_net_edge_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}}
"""An attached construct scored on what its trades add to its host's, fold by fold."""


@pytest.mark.parametrize(("required", "passed"), [(2, True), (3, False)])
def test_positive_folds_counts_the_card_s_folds_against_its_host(
    required: int, passed: bool
) -> None:
    """The candidate earns 100 to 400 bp a fold and its host 50 to 500, so what it adds is
    positive in two folds of four: two passes, three fails."""
    candidate, host = (
        trading_run(100.0, 200.0, 300.0, 400.0),
        trading_run(50.0, 250.0, 100.0, 500.0),
    )

    result = positive_folds.evaluate(
        context(
            candidate,
            hyp=make_hyp(**MARGINAL),
            params={"min_positive_folds": required},
            host_run=host,
        )
    )

    assert (result.skipped, result.passed) == (None, passed)
    assert result.evidence["folds"] == pytest.approx(
        list(marginal_net_edge_bps.fold_values(candidate, 4, host))
    )
    assert result.evidence["positive_folds"] == 2
    assert result.evidence["min_positive_folds"] == required


@pytest.mark.parametrize("required", [1, 2, 3, 4])
def test_positive_folds_counts_the_card_s_folds_against_its_benchmark(required: int) -> None:
    """The card's folds are read against the hold the card was measured against, at the
    count at which it passes and the one past it."""
    folds = wf_sharpe_vs_hold.fold_values(RISING, 4, benchmark=HOLDING)
    positive = sum(1 for value in folds if value > 0)

    result = positive_folds.evaluate(
        context(
            RISING,
            hyp=make_hyp(**HOLD_HYP),
            params={"min_positive_folds": required},
            benchmark_run=HOLDING,
        )
    )

    assert result.evidence["positive_folds"] == positive
    assert result.passed is (positive >= required)


def test_positive_folds_is_walk_forward_consistency_on_the_card_itself() -> None:
    """One count, two places: the card gate reads the run a card is judged on, the cert gate
    the research slots of a certification, and on the same run they say the same thing."""
    run = trading_run(100.0, -50.0, 200.0, 300.0)
    params = {"min_positive_folds": 4}

    card = positive_folds.evaluate(
        context(run, params=params, research_run=trading_run(1.0, 1.0, 1.0, 1.0))
    )
    certified = walk_forward_consistency.evaluate(
        context(trading_run(-1.0, -1.0, -1.0, -1.0), params=params, research_run=run)
    )

    assert card.id == "positive_folds" and not card.passed
    assert card.evidence == certified.evidence
    assert card.evidence["positive_folds"] == 3, "the research slot is not read on a card"


@pytest.mark.parametrize(
    "overrides",
    [{}, {"params": {"min_positive_folds": 1}, "hyp": make_hyp(objective=None, constraints=None)}],
)
def test_positive_folds_without_its_context_judges_nothing(overrides: Any) -> None:
    result = positive_folds.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0), **overrides))
    assert result.passed and result.skipped is not None


# --- position_size ------------------------------------------------------------------


def sized(*notionals: float, capital: float = 10_000.0, **overrides: Any) -> Any:
    """A run holding one instrument at each of these marked values."""
    run = build_run(
        (0.0,) * max(len(notionals), 1),
        capital=capital,
        holdings=tuple(held(START + timedelta(days=i), n) for i, n in enumerate(notionals)),
    )
    return context(run, **overrides)


def test_position_size_passes_a_position_held_inside_the_band() -> None:
    result = position_size.evaluate(
        sized(9_900.0, 10_000.0, 10_050.0, params={"min_pct": 95.0, "max_pct": 105.0})
    )
    assert result.passed
    assert result.evidence["n_held"] == 3
    assert result.evidence["n_outside"] == 0


def test_position_size_refuses_a_strategy_holding_a_fraction_of_what_was_asked() -> None:
    """The defect it exists for: every risk limit is a ceiling, so a tenth satisfies them."""
    result = position_size.evaluate(
        sized(1_761.75, 2_099.98, params={"min_pct": 95.0, "max_pct": 105.0})
    )
    assert not result.passed
    assert result.evidence["n_outside"] == 2
    assert result.evidence["largest_pct"] < 95.0


def test_position_size_judges_every_period_and_not_the_middle_one() -> None:
    """A size instruction is broken by one period that breaks it."""
    result = position_size.evaluate(
        sized(10_000.0, 10_000.0, 3_000.0, params={"min_pct": 95.0, "max_pct": 105.0})
    )
    assert not result.passed
    assert result.evidence["n_outside"] == 1
    assert result.evidence["median_pct"] == 100.0, "the median would have passed it"


def test_a_benchmark_run_is_never_read_as_a_host() -> None:
    """A sleeve measured against a hold sizes and times its own book, not the book less the hold."""
    band = {"min_pct": 95.0, "max_pct": 105.0}
    alone = position_size.evaluate(sized(9_900.0, 10_000.0, params=band))
    beside = position_size.evaluate(
        sized(9_900.0, 10_000.0, params=band, benchmark_run=build_run((0.0, 0.0), capital=10_000.0))
    )
    assert beside == alone


def test_position_size_reads_a_floor_on_its_own() -> None:
    """`risk_limits` can already say 'no larger than'. Only this can say 'no smaller'."""
    result = position_size.evaluate(sized(3_000.0, params={"min_pct": 95.0}))
    assert not result.passed
    assert result.evidence["max_pct"] is None


def test_position_size_refuses_a_band_no_position_could_satisfy(caplog: Any) -> None:
    """An inverted band would otherwise discard every card forever and say nothing."""
    result = position_size.evaluate(sized(10_000.0, params={"min_pct": 100.0, "max_pct": 99.0}))
    assert not result.passed
    assert "above max_pct" in str(result.evidence["refused"])


def test_position_size_measures_only_what_a_modifier_added_to_its_host() -> None:
    """A modifier's run holds the host's positions too, so the host's are subtracted."""
    day = START
    host = build_run((0.0,), capital=10_000.0, holdings=(held(day, 10_000.0, qty=100.0),))
    both = build_run((0.0,), capital=10_000.0, holdings=(held(day, 12_000.0, qty=120.0),))

    result = position_size.evaluate(
        context(both, host_run=host, params={"min_pct": 15.0, "max_pct": 25.0})
    )

    assert result.passed, "20 shares of its own at 100, not the host's 120"
    assert result.evidence["n_held"] == 1
    assert result.evidence["largest_pct"] == 20.0
    assert not position_size.evaluate(
        context(both, params={"min_pct": 15.0, "max_pct": 25.0})
    ).passed, "without the host it would judge the host's 120% as the candidate's"


def test_position_size_ignores_a_period_where_a_modifier_changed_nothing() -> None:
    """Holding exactly what the host holds is holding nothing of your own."""
    first, second = START, START + timedelta(days=1)
    host = build_run(
        (0.0, 0.0),
        capital=10_000.0,
        holdings=(held(first, 10_000.0, qty=100.0), held(second, 10_000.0, qty=100.0)),
    )
    both = build_run(
        (0.0, 0.0),
        capital=10_000.0,
        holdings=(held(first, 10_000.0, qty=100.0), held(second, 12_000.0, qty=120.0)),
    )

    result = position_size.evaluate(
        context(both, host_run=host, params={"min_pct": 15.0, "max_pct": 25.0})
    )

    assert result.passed
    assert result.evidence["n_held"] == 1, "the first period was all the host's"


def test_a_fold_carries_only_the_holdings_inside_it() -> None:
    """`between` rebuilds every fold, and `replace` would hand each one the whole run."""
    run = build_run(
        (0.0, 0.0, 0.0, 0.0),
        capital=10_000.0,
        holdings=tuple(held(START + timedelta(days=i), 10_000.0) for i in range(4)),
    )

    folds = run.folds(2)

    assert [len(fold.held) for fold in folds] == [2, 2], "not four in each"
    first, second = ({item.ts_ns for item in fold.held} for fold in folds)
    assert first.isdisjoint(second), "each fold holds its own periods and no others"
    assert first | second == {item.ts_ns for item in run.held}, "and between them, all of it"


def test_position_size_without_a_band_or_a_holding_judges_nothing() -> None:
    assert position_size.evaluate(sized(10_000.0)).skipped is not None
    assert position_size.evaluate(sized(params={"min_pct": 95.0})).skipped is not None


# --- deflated_sharpe --------------------------------------------------------------


def sharpe_context(**overrides: Any) -> Any:
    research = build_run((3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0))
    fields: dict[str, Any] = {
        "hyp": make_hyp(**SHARPE_HYP),
        "params": {"min_dsr": 0.5},
        "research_run": research,
        "trial_metrics": (1.0, 1.2, 0.9, 1.1),
    }
    return context(research, **{**fields, **overrides})


def test_deflated_sharpe_deflates_the_research_window_estimate() -> None:
    result = deflated_sharpe.evaluate(sharpe_context())
    assert 0.0 <= result.evidence["dsr"] <= 1.0
    assert result.evidence["trials"] == 4


def test_a_wider_search_deflates_a_sharpe_further() -> None:
    """The same spread of results, arrived at over more trials, deflates further."""
    narrow = deflated_sharpe.evaluate(sharpe_context(trial_metrics=(1.0, 1.2))).evidence["dsr"]
    wide = deflated_sharpe.evaluate(sharpe_context(trial_metrics=(1.0, 1.2) * 2500)).evidence["dsr"]
    assert wide < narrow


def test_a_noisier_search_deflates_a_sharpe_further() -> None:
    tight = deflated_sharpe.evaluate(sharpe_context(trial_metrics=(1.0, 1.01))).evidence["dsr"]
    loose = deflated_sharpe.evaluate(sharpe_context(trial_metrics=(-40.0, 40.0))).evidence["dsr"]
    assert loose < tight


def test_deflated_sharpe_fails_below_the_floor() -> None:
    assert not deflated_sharpe.evaluate(
        sharpe_context(params={"min_dsr": 0.999}, trial_metrics=(-40.0, 40.0))
    ).passed


def test_deflated_sharpe_deflates_the_research_estimate_over_its_benchmark() -> None:
    research = RISING
    over = deflated_sharpe.evaluate(
        sharpe_context(hyp=make_hyp(**HOLD_HYP), benchmark_research_run=HOLDING)
    )
    alone = deflated_sharpe.evaluate(sharpe_context())
    scale = alone.evidence["sharpe"] / wf_sharpe_net.compute(research, 4)[0]
    assert over.evidence["sharpe"] == pytest.approx(
        wf_sharpe_vs_hold.compute(research, 4, benchmark=HOLDING)[0] * scale
    )
    assert over.evidence["sharpe"] < alone.evidence["sharpe"]


def test_deflated_sharpe_is_skipped_on_a_per_trade_objective() -> None:
    result = deflated_sharpe.evaluate(sharpe_context(hyp=make_hyp()))
    assert result.passed
    assert result.skipped is not None and "not a Sharpe" in result.skipped


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {}},
        {"hyp": make_hyp(objective=None, constraints=None)},
        {"trial_metrics": (1.0,)},
        {"research_run": None},
        {"research_run": build_run((1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0))},
    ],
)
def test_deflated_sharpe_without_its_context_judges_nothing(overrides: Any) -> None:
    result = deflated_sharpe.evaluate(sharpe_context(**overrides))
    assert result.passed and result.skipped is not None


def test_deflated_sharpe_deflates_by_the_error_the_card_carried() -> None:
    """The estimate, its error and the trials' spread, all out of annualised units: the
    error is the objective's own — Mertens' variance of a Sharpe, fold by fold — and not one
    the gate computes for itself, so the deflation reads the number the card reported."""
    research = build_run((3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0))
    result = deflated_sharpe.evaluate(sharpe_context())
    scale = periods_per_year(research) ** 0.5
    estimate, error = wf_sharpe_net.compute(research, 4)
    expected = expected_maximum(variance((1.0, 1.2, 0.9, 1.1)) / scale**2, 4)
    assert result.evidence["sharpe"] == pytest.approx(estimate / scale)
    assert result.evidence["standard_error"] == pytest.approx(error / scale)
    assert result.evidence["expected_maximum"] == pytest.approx(expected)
    assert result.evidence["dsr"] == pytest.approx(
        NormalDist().cdf((estimate / scale - expected) / (error / scale))
    )


def test_deflated_sharpe_judges_nothing_on_a_research_window_too_short_for_an_error() -> None:
    short = build_run((3.0, -1.0))
    result = deflated_sharpe.evaluate(sharpe_context(research_run=short, research_folds=1))
    assert result.passed
    assert result.skipped is not None and "too short" in result.skipped


def test_deflated_sharpe_judges_nothing_when_a_marginal_sharpe_has_no_host() -> None:
    marginal = make_hyp(
        objective={"id": "marginal_wf_sharpe", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    result = deflated_sharpe.evaluate(sharpe_context(hyp=marginal))
    assert result.passed
    assert result.skipped is not None and "host's run" in result.skipped


# --- cost_stress ------------------------------------------------------------------


def test_stressed_recomputes_the_series_from_the_recorded_fills() -> None:
    run = build_run(
        (100.0, 100.0),
        trades=(trade(DAYS[0], pnl=100.0, cost=20.0),),
        fills=(fill(DAYS[0], cost=20.0), fill(DAYS[1], cost=30.0)),
    )
    doubled = stressed(run, 2.0)
    assert doubled.returns == pytest.approx((80.0, 70.0))
    assert doubled.equity == pytest.approx((100_080.0, 100_150.0))
    assert doubled.trades[0].pnl_net == pytest.approx(80.0)
    assert [f.cost for f in doubled.fills] == pytest.approx([40.0, 60.0])


def test_stressed_leaves_a_book_policy_s_carry_as_recorded() -> None:
    """The carry is already in the returns and is not a fill cost: a stress moves the returns
    by the fills' extra cost alone and carries the carry series over unchanged."""
    run = build_run(
        (100.0, 100.0),
        fills=(fill(DAYS[0], cost=20.0), fill(DAYS[1], cost=30.0)),
        carry=(1.0, 2.0),
    )

    tripled = stressed(run, 3.0)

    assert tripled.carry == run.carry
    assert tripled.returns == pytest.approx((60.0, 40.0)), "only the fills' 40 and 60 more"


def test_a_fill_after_the_last_period_end_changes_no_return() -> None:
    run = build_run((10.0,), fills=(fill(date(2024, 1, 9), cost=100.0),))
    assert stressed(run, 5.0).returns == (10.0,)


def test_a_stress_divides_a_rebate_rather_than_multiplying_it() -> None:
    """A maker's rebate is a negative cost, and a stress that tripled it would pay the edge
    more for the worse venue: under a multiple of three the rebate is a third of itself, the
    charge beside it three times itself, and every series moves by the difference."""
    rested, taken = fill(DAYS[0], cost=-3.0), fill(DAYS[1], cost=20.0)
    round_trip = Trade(
        opened_ns=rested.ts_ns,
        closed_ns=taken.ts_ns,
        instrument_id="DEMO",
        qty=100.0,
        avg_open=100.0,
        avg_close=101.0,
        pnl_net=83.0,
        cost=17.0,
        fills=(rested, taken),
    )
    run = build_run((103.0, -20.0), trades=(round_trip,), fills=(rested, taken))

    tripled = stressed(run, 3.0)

    assert [one.cost for one in tripled.fills] == pytest.approx([-1.0, 60.0])
    assert tripled.returns == pytest.approx((101.0, -60.0)), (
        "the rebate earns 2 less, the charge costs 40 more"
    )
    assert tripled.equity == pytest.approx((100_101.0, 100_041.0))
    assert tripled.trades[0].cost == pytest.approx(59.0)
    assert tripled.trades[0].pnl_net == pytest.approx(41.0)


@pytest.mark.parametrize("multiplier", [1.0, 1.5, 2.0, 3.0, 10.0])
def test_no_stress_of_one_or_more_makes_a_fill_cheaper(multiplier: float) -> None:
    run = build_run(
        (10.0, 10.0),
        fills=(fill(DAYS[0], cost=-2.5), fill(DAYS[0], cost=0.0), fill(DAYS[1], cost=4.0)),
    )

    worse = stressed(run, multiplier)

    for before, after in zip(run.fills, worse.fills, strict=True):
        assert after.cost >= before.cost
    assert all(a <= b for a, b in zip(worse.returns, run.returns, strict=True))


def test_a_run_with_no_rebate_is_stressed_exactly_as_it_always_was() -> None:
    """The arithmetic a charge-only run was stressed with, written out: bit for bit."""
    fills = (fill(DAYS[0], cost=0.1), fill(DAYS[1], cost=0.7))
    round_trip = trade(DAYS[0], pnl=12.3, cost=0.1)
    run = build_run((1.1, 2.2), trades=(round_trip,), fills=fills)

    tripled = stressed(run, 3.0)

    assert [one.cost for one in tripled.fills] == [0.1 * 3.0, 0.7 * 3.0]
    assert tripled.returns == (1.1 - 0.1 * (3.0 - 1.0), 2.2 - 0.7 * (3.0 - 1.0))
    assert tripled.trades[0].cost == 0.1 * 3.0
    assert tripled.trades[0].pnl_net == 12.3 - 0.1 * (3.0 - 1.0)


def test_cost_stress_recomputes_the_metric_at_two_multiples() -> None:
    run = trading_run(100.0, 100.0, 100.0, 100.0, cost=50.0)
    result = cost_stress.evaluate(context(run, params={"mult_a": 2.0, "mult_b": 3.0}))
    assert result.passed
    assert result.evidence["metric_a"] == pytest.approx(50.0)
    assert result.evidence["metric_b"] == pytest.approx(0.0)


def test_cost_stress_fails_an_edge_that_is_only_the_cost_model() -> None:
    run = trading_run(100.0, 100.0, 100.0, 100.0, cost=50.0)
    assert not cost_stress.evaluate(context(run, params={"mult_a": 3.0, "mult_b": 4.0})).passed


def test_cost_stress_measures_the_stressed_run_against_the_unstressed_benchmark() -> None:
    run = build_run(
        (3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0),
        fills=(fill(date(2024, 1, 2), cost=1.0),),
    )
    result = cost_stress.evaluate(
        context(
            run,
            hyp=make_hyp(**HOLD_HYP),
            params={"mult_a": 2.0, "mult_b": 3.0},
            benchmark_run=HOLDING,
        )
    )
    assert result.evidence["metric_a"] == pytest.approx(
        wf_sharpe_vs_hold.compute(stressed(run, 2.0), 4, benchmark=HOLDING)[0]
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {"mult_a": 2.0}},
        {
            "params": {"mult_a": 2.0, "mult_b": 3.0},
            "hyp": make_hyp(objective=None, constraints=None),
        },
    ],
)
def test_cost_stress_without_its_context_judges_nothing(overrides: Any) -> None:
    result = cost_stress.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0), **overrides))
    assert result.passed and result.skipped is not None


# --- bootstrap --------------------------------------------------------------------


def test_bootstrap_resamples_the_trade_sequence_and_passes_an_edge_inside_the_limit() -> None:
    run = build_run(
        FLAT,
        trades=tuple(trade(day, pnl=10.0) for day in DAYS),
        capital=1_000.0,
    )
    result = bootstrap.evaluate(context(run, params={"n": 200}, strategy_sha="a" * 64))
    assert result.evidence["mdd_p95"] == pytest.approx(0.0)
    assert result.evidence["objective_ci90"] == pytest.approx([10.0, 10.0])
    assert result.evidence["statistic"] == "edge_bps"
    assert result.passed


def test_bootstrap_fails_a_band_that_never_reaches_above_zero_whatever_the_drawdown() -> None:
    """Four losing trades resample to a band of losses: no order of them carries an edge."""
    run = build_run(
        FLAT,
        trades=tuple(trade(day, pnl=-10.0) for day in DAYS),
        capital=1_000.0,
    )
    result = bootstrap.evaluate(context(run, params={"n": 200}, strategy_sha="a" * 64))
    assert result.evidence["mdd_p95"] == pytest.approx(4.0), "well inside the 15% limit"
    assert result.evidence["objective_ci90"] == pytest.approx([-10.0, -10.0])
    assert not result.passed and result.skipped is None


def test_bootstrap_fails_a_band_whose_top_is_exactly_zero() -> None:
    """Trades netting nothing resample to a band of [0, 0], and an edge of none is none."""
    run = build_run(FLAT, trades=tuple(trade(day, pnl=0.0) for day in DAYS), capital=1_000.0)
    result = bootstrap.evaluate(context(run, params={"n": 200}, strategy_sha="a" * 64))
    assert result.evidence["objective_ci90"] == pytest.approx([0.0, 0.0])
    assert not result.passed


def test_bootstrap_fails_a_drawdown_distribution_beyond_the_limit_on_the_drawdown_alone() -> None:
    """Three wins and one deep loss: an edge in most orders, and a 20% drawdown in two thirds."""
    run = build_run(
        FLAT,
        trades=tuple(
            trade(day, pnl=value)
            for day, value in zip(DAYS, (60.0, -200.0, 60.0, 60.0), strict=True)
        ),
        capital=1_000.0,
    )
    result = bootstrap.evaluate(context(run, params={"n": 200}, strategy_sha="a" * 64))
    assert result.evidence["objective_ci90"][1] > 0, "the band reaches above zero"
    assert result.evidence["mdd_p95"] >= 20.0 > result.evidence["limit_pct"]
    assert not result.passed


def test_bootstrap_is_deterministic_for_one_strategy() -> None:
    run = trading_run(100.0, -40.0, 30.0, -10.0)
    first = bootstrap.evaluate(context(run, params={"n": 300}, strategy_sha="b" * 64))
    second = bootstrap.evaluate(context(run, params={"n": 300}, strategy_sha="b" * 64))
    assert first.evidence == second.evidence


def test_bootstrap_of_a_sharpe_objective_reports_a_sharpe_interval() -> None:
    run = build_run(
        FLAT,
        trades=tuple(
            trade(day, pnl=value)
            for day, value in zip(DAYS, (100.0, -40.0, 30.0, 60.0), strict=True)
        ),
    )
    result = bootstrap.evaluate(
        context(run, hyp=make_hyp(**SHARPE_HYP), params={"n": 2_000}, strategy_sha="c" * 64)
    )
    low, high = result.evidence["objective_ci90"]
    assert low < high
    assert result.evidence["statistic"] == "trade_sharpe"


def test_bootstrap_of_a_benchmark_objective_is_a_band_of_differences_from_the_hold() -> None:
    """The same draws, moved by what the hold scored: a band in the objective's own units."""
    run = build_run(
        (3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0),
        trades=tuple(
            trade(day, pnl=value)
            for day, value in zip(DAYS, (100.0, -40.0, 30.0, 60.0), strict=True)
        ),
    )
    alone = bootstrap.evaluate(
        context(run, hyp=make_hyp(**SHARPE_HYP), params={"n": 500}, strategy_sha="c" * 64)
    )
    over = bootstrap.evaluate(
        context(
            run,
            hyp=make_hyp(**HOLD_HYP),
            params={"n": 500},
            strategy_sha="c" * 64,
            benchmark_run=HOLDING,
        )
    )
    level = wf_sharpe_net.compute(on_equity(HOLDING), 4)[0]
    assert over.evidence["objective_ci90"] == pytest.approx(
        [bound - level for bound in alone.evidence["objective_ci90"]]
    )
    assert over.evidence["mdd_p95"] == alone.evidence["mdd_p95"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {}},
        {"params": {"n": 100}, "hyp": make_hyp(objective=None, constraints=None)},
        {"params": {"n": 100}, "run": build_run((1.0, 2.0))},
    ],
)
def test_bootstrap_without_its_context_judges_nothing(overrides: Any) -> None:
    result = bootstrap.evaluate(context(trading_run(1.0, 1.0, 1.0, 1.0), **overrides))
    assert result.passed and result.skipped is not None


def _clips(day: date, values: tuple[float, ...]) -> tuple[Trade, ...]:
    """Several trades closed inside one session, a minute apart, each on 10,000 notional."""
    made = []
    for index, pnl in enumerate(values):
        opened = at(day, 10) + index * 60 * NS_PER_SECOND
        made.append(
            Trade(
                opened_ns=opened,
                closed_ns=opened + 30 * NS_PER_SECOND,
                instrument_id="DEMO",
                qty=100.0,
                avg_open=100.0,
                avg_close=100.0 + pnl / 100.0,
                pnl_net=pnl,
                cost=0.0,
                fills=(fill(day, px=100.0),),
            )
        )
    return tuple(made)


def test_bootstrap_draws_a_trade_statistic_by_session_so_clips_share_their_session_s_luck() -> None:
    """Twenty clips of +5 bp on one session and twenty of −5 bp on the next: drawn trade by
    trade the forty would band tightly around zero, as forty independent draws; drawn by
    session the band runs from the all-losing pair to the all-winning one, which is what two
    sessions' evidence is worth."""
    run = build_run(
        (0.0, 0.0),
        trades=_clips(DAYS[0], (5.0,) * 20) + _clips(DAYS[1], (-5.0,) * 20),
        capital=1_000_000.0,
    )
    result = bootstrap.evaluate(context(run, params={"n": 2_000}, strategy_sha="d" * 64))
    low, high = result.evidence["objective_ci90"]
    assert low == pytest.approx(-5.0)
    assert high == pytest.approx(5.0)
    assert result.evidence["resampled"] == "sessions"
    assert result.evidence["drawn_from"] == 2
    assert low < 0 < high, "two sessions of opposite sign are evidence of neither direction"


def test_bootstrap_s_drawdown_keeps_the_trough_inside_a_session() -> None:
    """A session that falls 300 before it recovers to +50 is drawn whole: the path through
    it still visits the trough, so the drawdown is the session's own 30% of the capital and
    not the 0% its total would say."""
    run = build_run(
        (0.0, 0.0),
        trades=_clips(DAYS[0], (100.0, -300.0, 250.0)) + _clips(DAYS[1], (10.0, 10.0)),
        capital=1_000.0,
    )
    result = bootstrap.evaluate(context(run, params={"n": 500}, strategy_sha="e" * 64))
    assert result.evidence["mdd_p95"] >= 30.0


def test_sessions_of_folds_each_session_s_trades_into_its_sums_and_its_path() -> None:
    from kanso.criteria.gates import _sessions_of

    folded = _sessions_of(_clips(DAYS[1], (10.0, 10.0)) + _clips(DAYS[0], (100.0, -300.0, 250.0)))
    assert folded.count.tolist() == [3.0, 2.0], "sessions in the order they closed"
    assert folded.total.tolist() == [50.0, 20.0]
    assert folded.crest.tolist() == [100.0, 20.0]
    assert folded.trough.tolist() == [-200.0, 0.0]
    assert folded.inner.tolist() == [300.0, 0.0]
    assert folded.pnl_sum.tolist() == [50.0, 20.0]
    assert folded.pnl_sumsq.tolist() == [100.0**2 + 300.0**2 + 250.0**2, 200.0]
    assert folded.edge_sum.tolist() == pytest.approx([50.0, 20.0])


# --- book_correlation -------------------------------------------------------------


def test_book_correlation_measures_against_every_deployed_book() -> None:
    run = build_run((1.0, 2.0, 3.0, 4.0))
    result = book_correlation.evaluate(
        context(
            run,
            params={"max_corr": 0.8},
            deployed=[book("twin", run, (2.0, 4.0, 6.0, 8.0))],
        )
    )
    assert not result.passed
    assert result.evidence["correlations"]["twin"] == pytest.approx(1.0)


def test_book_correlation_passes_a_diversifying_book() -> None:
    run = build_run((1.0, 2.0, 3.0, 4.0))
    assert book_correlation.evaluate(
        context(run, params={"max_corr": 0.5}, deployed=[book("mirror", run, (4.0, 3.0, 2.0, 1.0))])
    ).passed


def test_book_correlation_with_nothing_deployed_judges_nothing() -> None:
    """The reason names what is missing, a book handed to the gate, and never says nothing is
    deployed: it is recorded on certificates struck while versions run on a stage."""
    result = book_correlation.evaluate(context(build_run((1.0, 2.0)), params={"max_corr": 0.5}))
    assert result.passed and result.skipped == NO_DEPLOYED_BOOK
    assert NO_DEPLOYED_BOOK.startswith("no deployed book was supplied to correlate against")
    assert "whatever is deployed" in NO_DEPLOYED_BOOK
    assert "nothing is deployed" not in NO_DEPLOYED_BOOK


def test_book_correlation_tells_the_planner_it_never_judges_in_this_version() -> None:
    """No caller in the package hands a gate the deployed books, so the gate skips wherever a
    plan names it; the text the planner reads once said it was informative once something was
    deployed. The scan fails the day a caller starts supplying them, so that the text and the
    skip reason change with it."""
    told = catalogue()["book_correlation"].meaningful_when
    package = Path(kanso.__file__).parent
    supplying = [
        path.relative_to(package).as_posix()
        for path in sorted(package.rglob("*.py"))
        if re.search(r"DeployedBook\(|\bdeployed=", path.read_text(encoding="utf-8"))
    ]

    assert told is not None
    assert told.startswith("Never judges in this version: ")
    assert "skips even while versions run" in told
    assert "once something is deployed" not in told
    assert supplying == []


def test_book_correlation_with_no_overlap_judges_nothing() -> None:
    run = build_run((1.0, 2.0, 3.0, 4.0))
    elsewhere = build_run((1.0, 2.0, 3.0, 4.0), start=date(2025, 6, 1))
    result = book_correlation.evaluate(
        context(
            run, params={"max_corr": 0.5}, deployed=[book("later", elsewhere, (1.0, 2.0, 3.0, 4.0))]
        )
    )
    assert result.passed and result.skipped is not None


def test_book_correlation_without_a_ceiling_judges_nothing() -> None:
    assert book_correlation.evaluate(context(build_run((1.0, 2.0)))).skipped is not None


# --- publication_lag --------------------------------------------------------------


def dataset(publication: str, observed: float = 0.0, required: float = 0.0) -> DatasetFacts:
    return DatasetFacts(
        dataset_id=f"demo_{publication}",
        type="bar",
        publication=publication,
        min_lag_s=observed,
        required_lag_s=required,
    )


def test_publication_lag_passes_a_snapshot_published_late_enough() -> None:
    result = publication_lag.evaluate(
        context(
            build_run((1.0,)),
            params={"tolerance_s": 0.0},
            datasets=[dataset("realtime"), dataset("delayed", observed=900.0, required=900.0)],
        )
    )
    assert result.passed
    assert result.evidence["n_datasets"] == 2


def test_publication_lag_fails_a_dataset_published_too_early() -> None:
    result = publication_lag.evaluate(
        context(
            build_run((1.0,)),
            params={"tolerance_s": 10.0},
            datasets=[dataset("delayed", observed=100.0, required=900.0)],
        )
    )
    assert not result.passed
    assert result.evidence["published_too_early"] == ["demo_delayed"]


def test_publication_lag_fails_a_dataset_of_unknown_publication() -> None:
    result = publication_lag.evaluate(
        context(build_run((1.0,)), params={"tolerance_s": 0.0}, datasets=[dataset("unknown")])
    )
    assert not result.passed
    assert result.evidence["unknown"] == ["demo_unknown"]


@pytest.mark.parametrize("overrides", [{}, {"params": {"tolerance_s": 0.0}}])
def test_publication_lag_without_its_context_judges_nothing(overrides: Any) -> None:
    result = publication_lag.evaluate(context(build_run((1.0,)), **overrides))
    assert result.passed and result.skipped is not None


# --- capacity_vs_adv --------------------------------------------------------------


def test_capacity_vs_adv_compares_the_busiest_day_to_average_volume() -> None:
    run = build_run(
        FLAT,
        fills=(fill(DAYS[0], qty=10.0), fill(DAYS[0], qty=10.0), fill(DAYS[1], qty=5.0)),
    )
    result = capacity_vs_adv.evaluate(
        context(
            run, params={"participation": 0.1, "adv_days": 5}, daily_volume={"DEMO": [40_000.0]}
        )
    )
    assert result.passed
    assert result.evidence["instruments"]["DEMO"]["peak_notional"] == pytest.approx(2_000.0)


def test_capacity_vs_adv_fails_a_day_that_would_move_the_market() -> None:
    run = build_run(FLAT, fills=(fill(DAYS[0], qty=1_000.0),))
    assert not capacity_vs_adv.evaluate(
        context(
            run, params={"participation": 0.1, "adv_days": 5}, daily_volume={"DEMO": [40_000.0]}
        )
    ).passed


def test_capacity_vs_adv_averages_only_the_days_it_was_asked_for() -> None:
    run = build_run(FLAT, fills=(fill(DAYS[0], qty=10.0),))
    result = capacity_vs_adv.evaluate(
        context(
            run,
            params={"participation": 1.0, "adv_days": 2},
            daily_volume={"DEMO": [10.0, 1_000.0, 3_000.0]},
        )
    )
    assert result.evidence["instruments"]["DEMO"]["adv"] == pytest.approx(2_000.0)


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {"participation": 0.1}},
        {"params": {"participation": 0.1, "adv_days": 5}},
        {"params": {"participation": 0.1, "adv_days": 5}, "daily_volume": {"OTHER": [1.0]}},
    ],
)
def test_capacity_vs_adv_without_its_context_judges_nothing(overrides: Any) -> None:
    run = build_run(FLAT, fills=(fill(DAYS[0], qty=10.0),))
    result = capacity_vs_adv.evaluate(context(run, **overrides))
    assert result.passed and result.skipped is not None


# --- the toolbox as a whole -------------------------------------------------------


def test_every_implemented_gate_answers_a_bare_context() -> None:
    ctx = context(trading_run(1.0, 1.0, 1.0, 1.0))
    for name, gate in gates().items():
        result = gate.evaluate(ctx)
        assert result.id == name
        assert result.passed or result.skipped is None


# --- position_size under a sizing rule: entry fills over the budget ----------------


def _fill(day: date, side: str, qty: float, px: float, instrument_id: str = "DEMO") -> Fill:
    return Fill(ts_ns=at(day), instrument_id=instrument_id, side=side, qty=qty, px=px, cost=0.0)


def filled(
    *fills: Fill, budget: float = 10_000.0, host: tuple[Fill, ...] | None = None, **overrides: Any
) -> Any:
    hyp = make_hyp(sizing={"mode": "full_book", "budget": budget})
    run = build_run((0.0,) * 3, fills=fills)
    if host is not None:
        overrides["host_run"] = build_run((0.0,) * 3, fills=host)
    return context(run, hyp=hyp, **overrides)


def test_position_size_judges_entry_fills_against_the_budget_under_sizing() -> None:
    result = position_size.evaluate(
        filled(
            _fill(START, "BUY", 99.0, 100.5),
            _fill(START + timedelta(days=1), "SELL", 99.0, 101.0),
            _fill(START + timedelta(days=2), "BUY", 98.0, 101.5),
            params={"min_pct": 98.0, "max_pct": 100.0},
        )
    )

    assert result.passed, result.evidence
    assert result.evidence["basis"] == "entry_fills"
    assert result.evidence["n_entries"] == 2
    assert result.evidence["budget"] == 10_000.0


def test_position_size_measures_an_entry_at_its_contract_notional() -> None:
    """Two contracts of a 50-times future at 100 are 10,000 of a 10,000 budget: the whole
    book, not the two per cent that two shares at 100 would be."""
    contract = replace(_fill(START, "BUY", 2.0, 100.0, "ESZ4.XCME"), multiplier=50.0)

    result = position_size.evaluate(filled(contract, params={"min_pct": 98.0, "max_pct": 100.0}))

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1


def test_position_size_gathers_a_walked_order_before_judging_it() -> None:
    """The venue fills a large market order as two events; together they are one entry."""
    result = position_size.evaluate(
        filled(
            _fill(START, "BUY", 75.0, 100.0),
            _fill(START, "BUY", 24.0, 100.01),
            params={"min_pct": 98.0, "max_pct": 100.0},
        )
    )

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1


def test_position_size_refuses_a_half_sized_entry_under_sizing() -> None:
    result = position_size.evaluate(
        filled(_fill(START, "BUY", 50.0, 100.0), params={"min_pct": 98.0, "max_pct": 100.0})
    )

    assert not result.passed
    assert result.evidence["smallest_pct"] == 50.0


def test_position_size_reads_an_attached_construct_s_entries_off_its_clip_fills() -> None:
    host = (_fill(START, "BUY", 99.0, 100.0), _fill(START + timedelta(days=2), "SELL", 99.0, 100.0))
    own = (replace(_fill(START + timedelta(days=1), "BUY", 49.0, 100.0, "HEDGE"), clip=True),)
    result = position_size.evaluate(
        filled(*host, *own, budget=5_000.0, host=host, params={"min_pct": 98.0, "max_pct": 100.0})
    )

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1


def test_a_run_recorded_before_fills_said_so_is_read_as_its_orders_less_the_host_s() -> None:
    """Fills marked no clip before a host could be capped, and an uncapped host places the
    same orders beside the overlay as alone, so what is left of the run's is the overlay's."""
    host = (_fill(START, "BUY", 99.0, 100.0), _fill(START + timedelta(days=2), "SELL", 99.0, 100.0))
    own = (_fill(START + timedelta(days=1), "BUY", 49.0, 100.0, "HEDGE"),)
    result = position_size.evaluate(
        filled(*host, *own, budget=5_000.0, host=host, params={"min_pct": 98.0, "max_pct": 100.0})
    )

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1


def test_a_host_entry_sized_otherwise_beside_the_overlay_is_never_the_overlay_s() -> None:
    """Under the host's `cap: room` its re-entry is sized on a balance the clip's profit moved,
    so it is 3,263 shares beside the overlay and 3,229 alone: read as the run's orders less the
    host's it would be judged against the overlay's 10,000 budget, at 293%. Read off the clip
    fills it is not the overlay's, and the one clip is judged alone."""
    later = START + timedelta(days=2)
    alone = (
        _fill(START, "BUY", 2_997.0, 10.0),
        _fill(START + timedelta(days=1), "SELL", 2_997.0, 9.0),
        _fill(later, "BUY", 3_229.0, 9.0),
    )
    clip = replace(_fill(START, "BUY", 499.0, 20.0, "HEDGE"), clip=True)
    beside = (*alone[:2], clip, _fill(later, "BUY", 3_263.0, 9.0))
    band = {"min_pct": 95.0, "max_pct": 100.0}

    result = position_size.evaluate(filled(*beside, host=alone, params=band))

    assert result.passed, result.evidence
    assert (result.evidence["n_entries"], result.evidence["largest_pct"]) == (1, 99.8)


def test_a_clip_the_host_alone_placed_too_is_not_the_candidate_s() -> None:
    """A host version that already carries a sized overlay places its clips alone as well;
    those are subtracted by identity, and the candidate's own clip is what is judged."""
    held = replace(_fill(START, "BUY", 30.0, 100.0, "HEDGE"), clip=True)
    own = replace(_fill(START + timedelta(days=1), "BUY", 49.0, 100.0, "OTHER"), clip=True)

    result = position_size.evaluate(
        filled(held, own, budget=5_000.0, host=(held,), params={"min_pct": 98.0, "max_pct": 100.0})
    )

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1


def test_position_size_under_cap_room_judges_each_entry_against_the_base_it_was_sized_to() -> None:
    """The second entry was sized to the 5,000 the room left, not the 10,000 budget: judged
    against the budget it reads as a half-sized entry, against its base as a whole one."""
    later = START + timedelta(days=2)
    fills = (
        _fill(START, "BUY", 99.0, 100.5),
        _fill(START + timedelta(days=1), "SELL", 99.0, 50.0),
        _fill(later, "BUY", 99.0, 50.25),
    )
    bases = (
        Sized(ts_ns=at(START), instrument_id="DEMO", side="BUY", base=10_000.0),
        Sized(ts_ns=at(later), instrument_id="DEMO", side="BUY", base=5_000.0),
    )
    hyp = make_hyp(sizing={"mode": "full_book", "budget": 10_000.0, "cap": "room"})
    run = replace(build_run((0.0,) * 3, fills=fills), sized=bases)
    band = {"min_pct": 98.0, "max_pct": 100.0}

    result = position_size.evaluate(context(run, hyp=hyp, params=band))

    assert result.passed, result.evidence
    assert result.evidence["cap"] == "room"
    assert result.evidence["smallest_base"] == 5_000.0
    without = position_size.evaluate(context(replace(run, sized=()), hyp=hyp, params=band))
    assert not without.passed
    assert without.evidence["smallest_pct"] == pytest.approx(49.7475)


def test_position_size_reads_each_entry_s_base_by_its_instant_not_by_where_it_was_listed() -> None:
    """Each entry is judged against the latest base at or before its fill, latest by its
    instant: listed first, the 10,000 the first entry was sized to is still not the second's."""
    later = START + timedelta(days=2)
    fills = (
        _fill(START, "BUY", 99.0, 100.5),
        _fill(START + timedelta(days=1), "SELL", 99.0, 50.0),
        _fill(later, "BUY", 99.0, 50.25),
    )
    bases = (
        Sized(ts_ns=at(later), instrument_id="DEMO", side="BUY", base=5_000.0),
        Sized(ts_ns=at(START), instrument_id="DEMO", side="BUY", base=10_000.0),
    )
    hyp = make_hyp(sizing={"mode": "full_book", "budget": 10_000.0, "cap": "room"})
    run = replace(build_run((0.0,) * 3, fills=fills), sized=bases)

    result = position_size.evaluate(
        context(run, hyp=hyp, params={"min_pct": 98.0, "max_pct": 100.0})
    )

    assert result.passed, result.evidence
    assert result.evidence["smallest_pct"] == pytest.approx(99.495)


def test_position_size_with_no_entry_filled_judges_nothing_under_sizing() -> None:
    assert position_size.evaluate(filled(params={"min_pct": 98.0})).skipped is not None
