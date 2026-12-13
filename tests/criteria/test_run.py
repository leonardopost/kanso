"""The evaluation subject and its fold arithmetic."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pytest

from kanso.criteria import Adjustment, CardRun, FundingPayment
from kanso.criteria.reality import layout
from kanso.criteria.run import NS_PER_DAY, ForecastRun, day_of, midnight_ns
from kanso.errors import ValidationError
from kanso.schemas import PeriodStops
from tests.criteria.builders import at, build_run, fill, trade


def test_a_day_and_its_midnight_are_inverses() -> None:
    for day in (date(1970, 1, 1), date(2024, 2, 29), date(2025, 12, 31)):
        assert day_of(midnight_ns(day)) == day
        assert day_of(midnight_ns(day) + NS_PER_DAY - 1) == day


def test_a_run_reports_its_window_as_a_half_open_span() -> None:
    run = build_run((1.0, 2.0))
    assert run.bounds == (midnight_ns(date(2024, 1, 1)), midnight_ns(date(2024, 1, 3)))


def test_a_run_reports_the_length_of_its_periods_and_refuses_one_of_no_time() -> None:
    """The length the runner cut the window into, which a period of no time cannot be."""
    run = build_run((1.0, 2.0))
    assert run.period_ns == NS_PER_DAY
    assert replace(run, period="90s").period_ns == 90 * 1_000_000_000
    with pytest.raises(ValidationError, match="no time at all"):
        _ = replace(run, period="0s").period_ns


def test_a_fill_and_a_trade_report_their_notional() -> None:
    assert fill(date(2024, 1, 1), qty=-100.0, px=12.5).notional == 1250.0
    assert trade(date(2024, 1, 1), pnl=10.0, notional=5_000.0).notional == 5_000.0


def test_a_notional_is_quantity_times_price_times_the_contract_multiplier() -> None:
    """A future of 50 times the index: two contracts at 4,000 move 400,000, not 8,000."""
    made = replace(fill(date(2024, 1, 1), qty=-2.0, px=4_000.0), multiplier=50.0)
    assert made.notional == 2.0 * 4_000.0 * 50.0
    opened = replace(trade(date(2024, 1, 1), pnl=10.0, notional=5_000.0), multiplier=50.0)
    assert opened.notional == 5_000.0 * 50.0
    assert (fill(date(2024, 1, 1)).multiplier, trade(date(2024, 1, 1), 1.0).multiplier) == (
        1.0,
        1.0,
    )


def test_a_run_refuses_series_of_different_lengths() -> None:
    with pytest.raises(ValidationError, match="parallel series"):
        CardRun(
            window=(date(2024, 1, 1), date(2024, 1, 2)),
            period="1d",
            period_ends_ns=(1, 2),
            returns=(1.0,),
            equity=(1.0, 2.0),
            trades=(),
            fills=(),
            capital=1.0,
            currency="USD",
            venue_model={},
        )


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("window", (date(2024, 1, 2), date(2024, 1, 1)), "is before"),
        ("period", "hourly", "not a duration"),
        ("capital", 0.0, "not above zero"),
        ("period_ends_ns", (2, 1), "strictly increasing"),
    ],
)
def test_a_run_refuses_an_impossible_field(field: str, value: object, message: str) -> None:
    fields: dict[str, object] = {
        "window": (date(2024, 1, 1), date(2024, 1, 2)),
        "period": "1d",
        "period_ends_ns": (1, 2),
        "returns": (1.0, 2.0),
        "equity": (1.0, 2.0),
        "trades": (),
        "fills": (),
        "capital": 100.0,
        "currency": "USD",
        "venue_model": {},
    }
    with pytest.raises(ValidationError, match=message):
        CardRun(**{**fields, field: value})  # type: ignore[arg-type]


def test_folds_cut_the_window_into_equal_calendar_spans() -> None:
    run = build_run(tuple(float(i) for i in range(8)))
    folds = run.folds(4)
    assert [f.window for f in folds] == [
        (date(2024, 1, 1), date(2024, 1, 2)),
        (date(2024, 1, 3), date(2024, 1, 4)),
        (date(2024, 1, 5), date(2024, 1, 6)),
        (date(2024, 1, 7), date(2024, 1, 8)),
    ]
    assert [f.returns for f in folds] == [(0.0, 1.0), (2.0, 3.0), (4.0, 5.0), (6.0, 7.0)]
    assert [f.equity for f in folds] == [
        (100_000.0, 100_001.0),
        (100_003.0, 100_006.0),
        (100_010.0, 100_015.0),
        (100_021.0, 100_028.0),
    ]


def test_a_fold_keeps_the_run_it_came_from() -> None:
    run = build_run((1.0, 2.0))
    fold = run.folds(2)[0]
    assert (fold.capital, fold.currency, fold.period) == (run.capital, run.currency, run.period)


def test_folds_of_a_window_that_does_not_divide_stay_contiguous() -> None:
    run = build_run(tuple(float(i) for i in range(7)))
    folds = run.folds(3)
    assert folds[0].window[0] == date(2024, 1, 1)
    assert folds[-1].window[1] == date(2024, 1, 7)
    for earlier, later in zip(folds, folds[1:], strict=False):
        assert later.window[0] - earlier.window[1] <= timedelta(days=1)
    assert sum(len(f.returns) for f in folds) == 7


def test_a_trade_belongs_to_the_fold_it_closed_in() -> None:
    run = build_run(
        (0.0, 0.0, 0.0, 0.0),
        trades=(trade(date(2024, 1, 1), 10.0), trade(date(2024, 1, 4), 20.0)),
        fills=(fill(date(2024, 1, 2)), fill(date(2024, 1, 4))),
    )
    first, second = run.folds(2)
    assert [t.pnl_net for t in first.trades] == [10.0]
    assert [t.pnl_net for t in second.trades] == [20.0]
    assert [f.ts_ns for f in first.fills] == [at(date(2024, 1, 2))]
    assert [f.ts_ns for f in second.fills] == [at(date(2024, 1, 4))]


def test_a_span_opens_on_the_equity_struck_before_it() -> None:
    """A run that opens its own window opened at its capital; a span cut out of it opened on
    the equity the run struck at the end before the span, and a span of a span on its own."""
    run = build_run((1.0, 2.0, 3.0, 4.0))
    first, second = run.folds(2)
    assert (run.opened, first.opened, second.opened) == (None, None, 100_003.0)
    assert second.folds(2)[0].opened == 100_003.0
    assert second.folds(2)[1].opened == 100_006.0
    assert run.between(midnight_ns(date(2025, 1, 1)), midnight_ns(date(2025, 1, 2))).opened is None


def test_a_fold_count_below_one_is_refused() -> None:
    with pytest.raises(ValidationError, match="positive number of folds"):
        build_run((1.0,)).folds(0)


def test_one_fold_is_the_whole_run() -> None:
    run = build_run((1.0, 2.0, 3.0))
    (whole,) = run.folds(1)
    assert whole.window == run.window
    assert whole.returns == run.returns


@pytest.mark.parametrize("name", ["cushion", "carry", "worst_ratio"])
def test_a_book_series_must_be_parallel_to_the_period_ends_or_absent(name: str) -> None:
    run = build_run((1.0, 2.0))
    with pytest.raises(ValidationError, match=f"{name}: a book series is parallel"):
        CardRun(**{**run.__dict__, name: (0.0,)})
    assert getattr(CardRun(**{**run.__dict__, name: ()}), name) == ()


def test_a_fold_carries_only_the_book_series_inside_it() -> None:
    run = build_run(
        (0.0, 0.0, 0.0, 0.0),
        cushion=(0.0, 10.0, 10.0, 25.0),
        carry=(1.0, 2.0, 3.0, 4.0),
        worst_ratio=(None, 0.9, 0.8, None),
    )
    first, second = run.folds(2)
    assert (first.cushion, second.cushion) == ((0.0, 10.0), (10.0, 25.0))
    assert (first.carry, second.carry) == ((1.0, 2.0), (3.0, 4.0))
    assert (first.worst_ratio, second.worst_ratio) == ((None, 0.9), (0.8, None))
    assert build_run((0.0, 0.0)).folds(2)[0].cushion == ()


def test_a_fold_carries_only_the_funding_settled_inside_it() -> None:
    run = build_run((0.0, 0.0, 0.0, 0.0))
    paid = tuple(
        FundingPayment(ts_ns=at(day, 8), instrument_id="DEMO", qty=1.0, rate=0.0001, paid=0.01)
        for day in (run.window[0], run.window[0] + timedelta(days=2))
    )
    funded = replace(run, funding=paid)

    first, second = funded.folds(2)

    assert (first.funding, second.funding) == ((paid[0],), (paid[1],))
    assert run.funding == ()


def test_a_fold_carries_only_the_splits_applied_inside_it() -> None:
    run = build_run((0.0, 0.0, 0.0, 0.0))
    applied = tuple(
        Adjustment(ts_ns=at(day, 4), instrument_id="DEMO", qty=-90.0, paid=0.5, ratio=0.1)
        for day in (run.window[0], run.window[0] + timedelta(days=2))
    )

    first, second = replace(run, adjustments=applied).folds(2)

    assert (first.adjustments, second.adjustments) == ((applied[0],), (applied[1],))
    assert run.adjustments == ()


def test_a_fold_carries_the_target_s_weeks_that_opened_inside_it_and_the_last_runs_to_the_end() -> (
    None
):
    """A period target's week belongs to the fold its opening falls in, with its stop, and the
    week open at the run's last point to the fold that runs to the window's end; a run with no
    target has no record in any fold."""
    run = build_run((0.0, 0.0, 0.0, 0.0))
    first, third = at(run.window[0], 9), at(run.window[0] + timedelta(days=2), 9)
    stop = {
        "opening_ns": first,
        "anchor": 100.0,
        "threshold": 1.0,
        "hit_ns": first + 1,
        "segment": "rth",
        "equity": 101.0,
    }
    last = {"opening_ns": third, "anchor": 101.0, "threshold": 1.0, "pnl": 0.5, "stopped": False}
    record = PeriodStops.model_validate({"openings": [first, third], "stops": [stop], "last": last})
    stopped = replace(run, period_stops=record)

    early, late = stopped.folds(2)

    assert early.period_stops is not None and late.period_stops is not None
    assert (early.period_stops.openings, early.period_stops.stops) == ([first], record.stops)
    assert early.period_stops.last is None
    assert (late.period_stops.openings, late.period_stops.stops) == ([third], [])
    assert late.period_stops.last == record.last
    assert all(fold.period_stops is None for fold in run.folds(2))


def test_a_week_that_opened_before_the_window_belongs_to_the_first_fold() -> None:
    """A window that opens inside a week trades in a week whose opening is before the window's
    first midnight. That week and its stop belong to the first fold, and the whole window as
    one fold holds the whole record, the week open at the last point included."""
    run = build_run((0.0, 0.0, 0.0, 0.0))
    before, third = (
        at(run.window[0] - timedelta(days=2), 9),
        at(run.window[0] + timedelta(days=2), 9),
    )
    stop = {
        "opening_ns": before,
        "anchor": 100.0,
        "threshold": 1.0,
        "hit_ns": at(run.window[0], 10),
        "segment": "rth",
        "equity": 101.0,
    }
    last = {"opening_ns": third, "anchor": 101.0, "threshold": 1.0, "pnl": 0.5, "stopped": False}
    record = PeriodStops.model_validate(
        {"openings": [before, third], "stops": [stop], "last": last}
    )
    stopped = replace(run, period_stops=record)

    (whole,) = stopped.folds(1)
    early, late = stopped.folds(2)

    assert whole.period_stops == record
    assert early.period_stops is not None and late.period_stops is not None
    assert (early.period_stops.openings, early.period_stops.stops) == ([before], record.stops)
    assert (late.period_stops.openings, late.period_stops.last) == ([third], record.last)


def test_a_trade_that_paid_no_funding_says_so() -> None:
    assert trade(date(2024, 1, 1), 10.0).funding == 0.0


# --- a forecast's run ------------------------------------------------------------------------

DECIDED = 19 * 3_600 * 1_000_000_000 + 50 * 60 * 1_000_000_000
"""15:50 New York in winter, as nanoseconds after a UTC midnight."""


def a_forecast(**changes: object) -> ForecastRun:
    """Six sessions from 2024-01-01, the first two warmup, the window scoring three."""
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(6)]
    fields: dict[str, object] = {
        "window": (date(2024, 1, 3), date(2024, 1, 6)),
        "origins_ns": tuple(midnight_ns(day) + DECIDED for day in days),
        "scored": (False, False, True, True, True, False),
        "horizons": (1, 2),
        "forecasts": np.arange(12, dtype=np.float32).reshape(6, 2),
        "reference_sha": "ab" * 32,
    }
    return ForecastRun(**{**fields, **changes})  # type: ignore[arg-type]


def test_a_forecast_s_periods_are_its_scored_origins_inside_its_window() -> None:
    run = a_forecast()
    assert run.bounds == (midnight_ns(date(2024, 1, 3)), midnight_ns(date(2024, 1, 7)))
    assert run.period_ends_ns == run.origins_ns[2:5]
    grid = layout(run, 3)
    assert grid is not None and grid.counts == (1, 1, 1)


def test_a_forecast_s_answers_are_held_read_only_and_compared_byte_for_byte() -> None:
    answers = np.arange(12, dtype=np.float32).reshape(6, 2)
    run = a_forecast(forecasts=answers)
    answers[0, 0] = 99.0
    assert run.forecasts[0, 0] == 0.0, "the run holds its own copy"
    with pytest.raises(ValueError, match="read-only"):
        run.forecasts[0, 0] = 1.0
    nan = answers.copy()
    nan[0, 0] = np.nan
    assert a_forecast(forecasts=nan) == a_forecast(forecasts=nan.copy()), "a NaN is its bytes"
    assert hash(a_forecast()) == hash(a_forecast())
    assert a_forecast() != a_forecast(reference_sha="cd" * 32)
    assert a_forecast() != a_forecast(forecasts=np.ones((6, 2), dtype=np.float32))
    assert a_forecast().__eq__("a run") is NotImplemented


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"window": (date(2024, 1, 6), date(2024, 1, 3))}, "is before"),
        ({"horizons": ()}, "strictly increasing sessions"),
        ({"horizons": (2, 1)}, "strictly increasing sessions"),
        ({"forecasts": np.zeros((6, 2), dtype=np.float64)}, "float64"),
        ({"forecasts": np.zeros((5, 2), dtype=np.float32)}, "answers shaped"),
        ({"scored": (True,) * 5}, "5 scored flags"),
        ({"origins_ns": (5, 4, 6, 7, 8, 9)}, "not strictly increasing"),
        ({"scored": (True, False, True, True, True, False)}, "decided outside it"),
    ],
)
def test_a_forecast_refuses_an_impossible_field(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        a_forecast(**changes)


def test_a_forecast_stands_in_a_gate_s_context_as_an_empty_card_run() -> None:
    card = a_forecast().card()
    assert card.window == (date(2024, 1, 3), date(2024, 1, 6))
    assert (card.period_ends_ns, card.trades, card.fills) == ((), (), ())
    assert (card.currency, dict(card.venue_model), card.capital) == ("", {}, 1.0)
