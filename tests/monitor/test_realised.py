"""Joining the windows a stage closed: one run, one equity curve, one book."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from kanso.criteria.run import NS_PER_DAY, Adjustment, FundingPayment, Sized, midnight_ns
from kanso.monitor import combined, tenure
from kanso.monitor.realised import combined_benchmark
from kanso.portfolio.records import StageResult
from kanso.schemas import PeriodStops

from .builders import CAPITAL, START, fill_at, run_over

SECOND_DAY = date(2024, 3, 2)


def result(
    run_returns: tuple[float, ...],
    *,
    start: date = START,
    positions: tuple[tuple[str, float, float, float], ...] = (),
    **run_kwargs: object,
) -> StageResult:
    """One closed window, as the event that recorded it hands it back."""
    return StageResult(
        stage="paper",
        session_id="s",
        strategy_id="demo_mr",
        version=1,
        capital=CAPITAL,
        run=run_over(run_returns, start=start, **run_kwargs),  # type: ignore[arg-type]
        positions=positions,
    )


def test_no_window_is_no_run() -> None:
    assert combined([]) is None
    assert tenure("paper", [], None) is None


def test_two_windows_become_one_continuous_run() -> None:
    """The second window's returns follow the first's, from the first's capital."""
    first = result((100.0, 200.0))
    second = result((300.0,), start=date(2024, 3, 3))

    joined = combined([first, second])

    assert joined is not None
    assert joined.window == (START, date(2024, 3, 3))
    assert joined.returns == (100.0, 200.0, 300.0)
    assert joined.equity == (CAPITAL + 100.0, CAPITAL + 300.0, CAPITAL + 600.0)


def test_the_equity_curve_does_not_step_back_at_the_seam() -> None:
    """Concatenating two curves would restart the second at its own capital."""
    first = result((1_000.0,))
    second = result((1_000.0,), start=SECOND_DAY)

    joined = combined([first, second])

    assert joined is not None
    assert joined.equity[-1] == CAPITAL + 2_000.0
    assert second.run.equity[-1] == CAPITAL + 1_000.0


def test_two_windows_ending_on_the_same_day_are_added() -> None:
    """A stage stopped and restarted the same session leaves two partial periods."""
    first = result((40.0,))
    second = result((60.0,))

    joined = combined([first, second])

    assert joined is not None
    assert joined.period_ends_ns == (midnight_ns(START) + NS_PER_DAY - 1,)
    assert joined.returns == (100.0,)


def test_trades_and_fills_are_joined_in_time_order() -> None:
    late = result((10.0,), start=SECOND_DAY, fills=(fill_at(SECOND_DAY),))
    early = result((10.0,), fills=(fill_at(START),))

    joined = combined([early, late])

    assert joined is not None
    assert [fill.ts_ns for fill in joined.fills] == sorted(fill.ts_ns for fill in joined.fills)
    assert len(joined.fills) == 2


def test_the_funding_of_every_window_is_joined_in_time_order() -> None:
    def paid(day: date) -> FundingPayment:
        return FundingPayment(
            ts_ns=midnight_ns(day) + 8 * 3_600 * 1_000_000_000,
            instrument_id="DEMO.XNAS",
            qty=10.0,
            rate=0.0001,
            paid=0.1,
        )

    early = replace(result((10.0,)), run=replace(result((10.0,)).run, funding=(paid(START),)))
    late = result((10.0,), start=SECOND_DAY)
    late = replace(late, run=replace(late.run, funding=(paid(SECOND_DAY),)))

    joined = combined([early, late])

    assert joined is not None
    assert joined.funding == (paid(START), paid(SECOND_DAY))


def test_the_splits_applied_in_every_window_are_joined_in_time_order() -> None:
    """A stage window's run carries the splits its venue applied to what the version held, and
    the joined run carries them all, for its fill path to replay where they fell."""

    def applied(day: date) -> Adjustment:
        return Adjustment(
            ts_ns=midnight_ns(day) + 5 * 3_600 * 1_000_000_000,
            instrument_id="DEMO.XNAS",
            qty=-90.0,
            paid=0.5,
            ratio=0.1,
        )

    early = result((10.0,))
    early = replace(early, run=replace(early.run, adjustments=(applied(START),)))
    late = result((10.0,), start=SECOND_DAY)
    late = replace(late, run=replace(late.run, adjustments=(applied(SECOND_DAY),)))

    joined = combined([early, late])

    assert joined is not None
    assert joined.adjustments == (applied(START), applied(SECOND_DAY))


def test_the_bases_of_every_window_are_joined_in_time_order() -> None:
    """A stage window's run carries the base each `cap: room` entry was sized to, and the
    joined run carries them all, for `position_size` to judge each paper entry against its own
    rather than against the budget."""

    def sized(day: date, base: float) -> Sized:
        return Sized(
            ts_ns=midnight_ns(day) + 15 * 3_600 * 1_000_000_000,
            instrument_id="DEMO.XNAS",
            side="BUY",
            base=base,
        )

    early = result((10.0,))
    early = replace(early, run=replace(early.run, sized=(sized(START, 30_000.0),)))
    late = result((10.0,), start=SECOND_DAY)
    late = replace(late, run=replace(late.run, sized=(sized(SECOND_DAY, 24_000.0),)))

    joined = combined([early, late])

    assert joined is not None
    assert joined.sized == (sized(START, 30_000.0), sized(SECOND_DAY, 24_000.0))


WEEK = midnight_ns(START) + 9 * 3_600 * 1_000_000_000
STOP: dict[str, object] = {
    "opening_ns": WEEK,
    "anchor": CAPITAL,
    "threshold": 10.0,
    "hit_ns": WEEK + 1,
    "segment": "rth",
    "equity": CAPITAL + 10.0,
}
"""A week stopped at its first instant past its opening, 10 up on the capital."""


def window(day: date, record: dict[str, object] | None) -> StageResult:
    """One closed window that kept `record` of its period target, or none."""
    made = result((10.0,), start=day)
    held = None if record is None else PeriodStops.model_validate(record)
    return replace(made, run=replace(made.run, period_stops=held))


def test_the_period_stops_of_every_window_join_by_their_weeks() -> None:
    """Two windows restarted inside one New York week both traded in it: the joined record
    holds that week once, each window's stops in turn, and the open week of the newest window
    that had one open — handed a point, or a restart's that resumed the week with no point of
    its own — while an empty window after it records none and moves nothing. A version none of
    whose windows kept a record has none."""
    week, stop = WEEK, STOP
    last = {"opening_ns": week, "anchor": CAPITAL, "threshold": 10.0, "pnl": 3.0}

    windows = [
        window(START, {"openings": [week], "stops": [stop], "last": {**last, "stopped": True}}),
        window(SECOND_DAY, {"openings": [week], "last": {**last, "stopped": False}}),
        window(date(2024, 3, 3), {}),
        window(date(2024, 3, 4), None),
    ]

    joined = combined(windows)

    assert joined is not None and joined.period_stops is not None
    assert joined.period_stops.openings == [week]
    assert [one.hit_ns for one in joined.period_stops.stops] == [week + 1]
    assert joined.period_stops.last is not None and not joined.period_stops.last.stopped
    plain = combined([result((10.0,))])
    assert plain is not None and plain.period_stops is None


def test_a_stop_a_restart_resumed_under_joins_the_one_it_resumed() -> None:
    """A window restarted inside a stopped week lists the week's stop again, as the window
    before struck it, with what it dropped under it itself: joined, the two are one stop, with
    the first window's flatten and both windows' drops, and the week reads stopped. A stop of
    the same week struck at another instant is another stop."""
    sold = {
        "ts_ns": WEEK + 2,
        "instrument_id": "DEMO.XNAS",
        "side": "SELL",
        "qty": 10.0,
        "price": 11.0,
        "price_ts_ns": WEEK + 2,
        "segment": "rth",
    }
    struck = {**STOP, "dropped": 1, "fills": [sold], "flat_equity": CAPITAL + 9.0}
    last = {"opening_ns": WEEK, "anchor": CAPITAL, "threshold": 10.0, "pnl": 9.0, "stopped": True}
    windows = [
        window(START, {"openings": [WEEK], "stops": [struck], "last": last}),
        window(SECOND_DAY, {"openings": [WEEK], "stops": [{**STOP, "dropped": 3}], "last": last}),
    ]

    joined = combined(windows)

    assert joined is not None and joined.period_stops is not None
    (one,) = joined.period_stops.stops
    assert (one.hit_ns, one.dropped, one.flat_equity) == (WEEK + 1, 4, CAPITAL + 9.0)
    assert [fill.ts_ns for fill in one.fills] == [WEEK + 2]
    assert joined.period_stops.last is not None and joined.period_stops.last.stopped
    again = {**STOP, "hit_ns": WEEK + 5, "equity": CAPITAL + 12.0}
    later = window(date(2024, 3, 3), {"openings": [WEEK], "stops": [again], "last": last})
    both = combined([*windows, later])
    assert both is not None and both.period_stops is not None
    assert [stop.hit_ns for stop in both.period_stops.stops] == [WEEK + 1, WEEK + 5]


def test_a_tenure_reads_its_clock_from_the_stage_when_there_is_one() -> None:
    reached = midnight_ns(date(2024, 4, 1))

    held = tenure("paper", [result((10.0, 20.0))], reached)

    assert held is not None
    assert held.clock_ns == reached
    assert held.joined_ns == midnight_ns(START)
    assert held.windows == 1


def test_a_tenure_without_a_session_clock_ends_at_its_last_window() -> None:
    held = tenure("paper", [result((10.0, 20.0))], None)

    assert held is not None
    assert held.clock_ns == midnight_ns(SECOND_DAY) + NS_PER_DAY - 1


def test_a_tenure_of_two_windows_is_measured_from_the_first() -> None:
    """A redeploy adds a window and moves no join: the join is the first window's start, so
    the clock a paper gate reads runs over both."""
    third = date(2024, 3, 3)

    held = tenure("paper", [result((10.0, 20.0)), result((10.0,), start=third)], None)

    assert held is not None
    assert held.joined_ns == midnight_ns(START)
    assert held.clock_ns == midnight_ns(third) + NS_PER_DAY - 1
    assert held.windows == 2


def test_the_book_is_the_last_windows_and_not_every_windows() -> None:
    """Each window's positions were recorded before its flatten; only the last still stands."""
    first = result((10.0,), positions=(("AAA.XNAS", 100.0, 10.0, 1.0),))
    second = result((10.0,), start=SECOND_DAY, positions=(("BBB.XNAS", -50.0, 10.0, 1.0),))

    held = tenure("paper", [first, second], None)

    assert held is not None
    assert held.positions == (("BBB.XNAS", -50.0, 10.0, 1.0),)
    assert held.gross == 500.0
    assert held.net == -500.0


def test_the_book_is_valued_at_the_contract_multiplier() -> None:
    """Three contracts of a 50-times future at 100 are 15,000 of exposure, not 300."""
    held = tenure("paper", [result((10.0,), positions=(("ESZ4.XCME", 3.0, 100.0, 50.0),))], None)

    assert held is not None
    assert held.gross == 15_000.0
    assert held.net == 15_000.0


def test_a_days_profit_is_the_periods_that_ended_on_it() -> None:
    held = tenure("paper", [result((10.0, 20.0))], None)

    assert held is not None
    assert held.day_pnl(START) == 10.0
    assert held.day_pnl(SECOND_DAY) == 20.0
    assert held.day_pnl(date(2024, 4, 1)) == 0.0


def test_the_holds_of_the_windows_join_as_the_windows_do() -> None:
    first = result((100.0, 200.0))
    second = result((300.0,), start=date(2024, 3, 3))
    held = [
        replace(first, benchmark=run_over((10.0, 20.0))),
        replace(second, benchmark=run_over((30.0,), start=date(2024, 3, 3))),
    ]

    joined = combined_benchmark(held)
    whole = tenure("paper", held, None)

    assert joined is not None
    assert joined.returns == (10.0, 20.0, 30.0)
    assert joined.period_ends_ns == combined(held).period_ends_ns  # type: ignore[union-attr]
    assert whole is not None and whole.benchmark == joined


def test_a_window_that_recorded_no_hold_leaves_the_version_without_a_benchmark() -> None:
    first = replace(result((100.0,)), benchmark=run_over((10.0,)))
    second = result((300.0,), start=SECOND_DAY)

    assert combined_benchmark([first, second]) is None
    assert combined_benchmark([]) is None
    assert tenure("paper", [second], None).benchmark is None  # type: ignore[union-attr]


def test_the_book_series_ride_across_the_seam_and_the_equity_is_net_of_transfers() -> None:
    """The second window opens with the cushion the first closed at, as the stage seeds it;
    the joined curve steps down by each transfer and never by a seam."""
    first = result(
        (1_000.0, 2_000.0),
        cushion=(0.0, 3_000.0),
        carry=(0.0, 4.0),
        worst_ratio=(None, 0.8),
    )
    second = result(
        (500.0,),
        start=date(2024, 3, 3),
        cushion=(3_000.0,),
        carry=(5.0,),
        worst_ratio=(0.6,),
    )

    joined = combined([first, second])

    assert joined is not None
    assert joined.returns == (1_000.0, 2_000.0, 500.0)
    assert joined.equity == (CAPITAL + 1_000.0, CAPITAL, CAPITAL + 500.0)
    assert joined.cushion == (0.0, 3_000.0, 3_000.0)
    assert joined.carry == (0.0, 4.0, 5.0)
    assert joined.worst_ratio == (None, 0.8, 0.6)


def test_a_shared_day_sums_the_carry_and_keeps_the_worse_ratio() -> None:
    first = result((100.0,), carry=(1.0,), worst_ratio=(0.7,))
    second = result((200.0,), carry=(2.0,), worst_ratio=(None,))
    third = result((300.0,), carry=(3.0,), worst_ratio=(0.4,))

    joined = combined([first, second, third])

    assert joined is not None
    assert joined.returns == (600.0,)
    assert joined.carry == (6.0,)
    assert joined.worst_ratio == (0.4,)


def test_windows_recorded_without_a_book_series_join_as_before() -> None:
    joined = combined([result((100.0,)), result((200.0,), start=SECOND_DAY)])

    assert joined is not None
    assert (joined.cushion, joined.carry, joined.worst_ratio) == ((), (), ())
    assert joined.equity == (CAPITAL + 100.0, CAPITAL + 300.0)
