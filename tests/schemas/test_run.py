"""The run record and the card."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from kanso.errors import ValidationError
from kanso.schemas import (
    DIGEST_COLUMNS,
    FORECAST_COLUMNS,
    RESULTS_HEADER,
    TAGS,
    Card,
    CardDigest,
    Commands,
    ForecastDigest,
    GateResult,
    PeriodStop,
    PeriodStops,
    RunRecord,
    resolve_venue_model,
)

SHA = "a" * 64
NOW = datetime(2026, 1, 1, tzinfo=UTC)
VENUE = resolve_venue_model("XNAS", max_leverage=1.0)

RUN: dict[str, Any] = {
    "run_id": "r1",
    "hyp_id": "demo_mr",
    "tag": "20260101-1",
    "lane": "op",
    "dir": "runs/op/demo_mr",
    "base_sha": SHA,
    "hypothesis_sha": SHA,
    "program_sha": SHA,
    "snapshot_id": "s1",
    "criteria_version": "0.1.0",
    "card_budget_s": 60.0,
    "baseline_wall_s": 12.0,
    "baseline_peak_mem_gb": 1.5,
    "started_at": NOW,
}

CARD: dict[str, Any] = {
    "run_id": "r1",
    "lane": "op",
    "strategy_sha": SHA,
    "metric": 1.25,
    "metric_se": 0.5,
    "n_trials": 3,
    "n_trades": 40,
    "wall_s": 2.5,
    "peak_mem_gb": 1.0,
    "status": "keep",
    "desc": "widen the band",
    "venue_model": VENUE,
    "created_at": NOW,
}


def test_a_run_record_validates() -> None:
    record = RunRecord.model_validate(RUN)
    assert record.best_sha is None
    assert record.ended_at is None


@pytest.mark.parametrize("tag", ["2026-1", "20260101", "20260101-", "x-1"])
def test_the_tag_is_dated_and_numbered(tag: str) -> None:
    with pytest.raises(ValidationError, match="tag"):
        RunRecord.model_validate({**RUN, "tag": tag})


def test_a_run_may_not_end_before_it_started() -> None:
    with pytest.raises(ValidationError, match="ended_at"):
        RunRecord.model_validate({**RUN, "ended_at": datetime(2025, 1, 1, tzinfo=UTC)})


def test_best_metric_travels_with_best_sha() -> None:
    with pytest.raises(ValidationError, match="best_metric"):
        RunRecord.model_validate({**RUN, "best_sha": SHA})
    with pytest.raises(ValidationError, match="best_metric"):
        RunRecord.model_validate({**RUN, "best_metric": 1.0})
    assert RunRecord.model_validate({**RUN, "best_sha": SHA, "best_metric": 1.0}).best_metric == 1.0


def test_a_sha_is_sixty_four_hex_digits() -> None:
    with pytest.raises(ValidationError, match="base_sha"):
        RunRecord.model_validate({**RUN, "base_sha": "abc"})
    with pytest.raises(ValidationError, match="base_sha"):
        RunRecord.model_validate({**RUN, "base_sha": "A" * 64})


def test_the_results_row() -> None:
    card = Card.model_validate(CARD)
    assert card.sha7 == "a" * 7
    assert card.row().split("\t") == [
        "aaaaaaa",
        "1.250000",
        "0.500000",
        "3",
        "40",
        "2.500",
        "1.000",
        "keep",
        "widen the band",
        *[""] * len(DIGEST_COLUMNS),
        *[""] * len(FORECAST_COLUMNS),
    ]
    assert len(card.row().split("\t")) == len(RESULTS_HEADER.split("\t"))


DIGEST: dict[str, Any] = {
    "sessions": 20,
    "fills": 80,
    "trades_per_session": 2.0,
    "hit_rate": 0.55,
    "median_hold_s": 1800.0,
    "maker_share": 0.25,
    "fill_ratio": 0.5,
    "gross_bps_per_trade": 3.5,
    "cost_bps_per_trade": 4.0,
    "net_bps_per_trade": -0.5,
    "net_bps_per_trade_se": 0.25,
    "gross_bps_per_session": 1.5,
    "cost_bps_per_session": 1.6,
    "net_bps_per_session": -0.1,
    "period": "1d",
    "filled_periods": 19,
    "first_fill_s": 0.25,
    "last_fill_s": 76.0,
    "active_s": 75.5,
}


def test_a_digest_fills_the_columns_after_the_description() -> None:
    """Appended, not inserted: the nine columns a reader took by position are where they
    were, and the description is still the ninth."""
    card = Card.model_validate({**CARD, "digest": DIGEST})
    cells = card.row().split("\t")
    assert cells[7:9] == ["keep", "widen the band"]
    assert cells[9 + len(DIGEST_COLUMNS) :] == [""] * len(FORECAST_COLUMNS)
    assert dict(zip(DIGEST_COLUMNS, cells[9 : 9 + len(DIGEST_COLUMNS)], strict=True)) == {
        "trades_per_session": "2.0000",
        "hit_rate": "0.5500",
        "median_hold_s": "1800.0000",
        "maker_share": "0.2500",
        "fill_ratio": "0.5000",
        "gross_bps_per_trade": "3.5000",
        "cost_bps_per_trade": "4.0000",
        "net_bps_per_trade": "-0.5000",
        "net_bps_per_trade_se": "0.2500",
        "gross_bps_per_session": "1.5000",
        "cost_bps_per_session": "1.6000",
        "net_bps_per_session": "-0.1000",
        "first_fill_s": "0.2500",
        "last_fill_s": "76.0000",
        "active_s": "75.5000",
    }


UNTIMED: dict[str, Any] = {
    "filled_periods": 0,
    "first_fill_s": None,
    "last_fill_s": None,
    "active_s": None,
}
"""When in its periods a run that never filled filled: in none of them, at no offset."""


def test_an_absent_digest_number_is_an_empty_cell_and_not_a_zero() -> None:
    quiet = CardDigest.model_validate(
        {**DIGEST, "fill_ratio": None, "maker_share": None, "fills": 0, **UNTIMED}
    )
    cells = dict(zip(DIGEST_COLUMNS, quiet.cells(), strict=True))
    assert (cells["fill_ratio"], cells["maker_share"]) == ("", "")
    assert (cells["first_fill_s"], cells["last_fill_s"], cells["active_s"]) == ("", "", "")


def test_a_crashed_card_digests_nothing() -> None:
    with pytest.raises(ValidationError, match="digest"):
        Card.model_validate(
            {**CARD, "status": "crash", "metric": 0.0, "crash_tail": "boom", "digest": DIGEST}
        )


def test_a_crashed_card_keeps_no_measurement_and_a_card_that_ran_names_one() -> None:
    crashed = {**CARD, "status": "crash", "metric": 0.0, "crash_tail": "boom"}
    with pytest.raises(ValidationError, match="measured_sha"):
        Card.model_validate({**crashed, "measured_sha": SHA})
    assert Card.model_validate(crashed).measured_sha is None
    assert Card.model_validate({**CARD, "measured_sha": SHA}).measured_sha == SHA
    assert (
        Card.model_validate(CARD).row() == Card.model_validate({**CARD, "measured_sha": SHA}).row()
    ), "results.tsv is read by position, and the measurement adds no column"


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"hit_rate": None}, "net_bps_per_trade"),
        ({"sessions": 0}, "net_bps_per_session"),
        ({"trades_per_session": None}, "net_bps_per_session"),
        ({"fills": 0}, "maker_share"),
        ({"gross_bps_per_trade": 4.5}, "gross"),
        ({"cost_bps_per_session": 2.0}, "gross"),
        ({"hit_rate": 1.5}, "hit_rate"),
        ({"net_bps_per_trade_se": -1.0}, "net_bps_per_trade_se"),
        ({"filled_periods": 0}, "filled_periods"),
        ({"filled_periods": 81}, "filled_periods"),
        ({"filled_periods": -1}, "filled_periods"),
        ({"fills": 0, "maker_share": None}, "filled_periods"),
        ({"filled_periods": None}, "period"),
        ({"period": None}, "period"),
        ({"period": "a day"}, "period"),
        ({"filled_periods": None, "period": None}, "filled_periods"),
        ({"first_fill_s": None}, "first_fill_s"),
        ({"active_s": None}, "first_fill_s"),
        ({"fills": 0, "maker_share": None, "filled_periods": 0}, "first_fill_s"),
        ({"last_fill_s": 0.1}, "last_fill_s"),
        ({"active_s": 76.5}, "active_s"),
        ({"first_fill_s": -1.0}, "first_fill_s"),
    ],
)
def test_a_digest_states_its_numbers_together_and_they_add_up(
    change: dict[str, Any], field: str
) -> None:
    with pytest.raises(ValidationError, match=field):
        CardDigest.model_validate({**DIGEST, **change})


def test_an_edge_whose_trades_closed_in_one_period_states_no_error() -> None:
    """An error read period by period is zero by construction when one period holds every
    trade, so the edge stands without one; an error with no edge stands for nothing."""
    alone = CardDigest.model_validate({**DIGEST, "net_bps_per_trade_se": None})
    assert alone.net_bps_per_trade == -0.5 and alone.net_bps_per_trade_se is None
    assert dict(zip(DIGEST_COLUMNS, alone.cells(), strict=True))["net_bps_per_trade_se"] == ""
    no_edge = dict.fromkeys(
        (
            "hit_rate",
            "median_hold_s",
            "gross_bps_per_trade",
            "cost_bps_per_trade",
            "net_bps_per_trade",
        )
    )
    with pytest.raises(ValidationError, match="net_bps_per_trade_se"):
        CardDigest.model_validate({**DIGEST, **no_edge})


def test_a_run_that_closed_nothing_digests_its_sessions_alone() -> None:
    idle = CardDigest(
        sessions=5,
        fills=0,
        trades_per_session=0.0,
        **dict.fromkeys(
            ("gross_bps_per_session", "cost_bps_per_session", "net_bps_per_session"), 0.0
        ),
    )
    assert idle.net_bps_per_trade is None and idle.hit_rate is None


def test_when_a_card_traded_is_appended_after_the_columns_a_reader_took_by_position() -> None:
    """The twelve digest columns `results.tsv` has carried since 0.17 sit where they sat,
    and the three that say when in its periods a card filled come after them."""
    assert DIGEST_COLUMNS == (
        "trades_per_session",
        "hit_rate",
        "median_hold_s",
        "maker_share",
        "fill_ratio",
        "gross_bps_per_trade",
        "cost_bps_per_trade",
        "net_bps_per_trade",
        "net_bps_per_trade_se",
        "gross_bps_per_session",
        "cost_bps_per_session",
        "net_bps_per_session",
        "first_fill_s",
        "last_fill_s",
        "active_s",
    )


def test_a_digest_recorded_before_it_timed_its_fills_reads_back_with_no_timing() -> None:
    """A card row written before the digest kept when its fills fell holds none of the five
    keys: it reads back with no timing and three empty cells, and every other cell as it
    was, rather than refused."""
    timing = {"period", *UNTIMED}
    before = CardDigest.model_validate({k: v for k, v in DIGEST.items() if k not in timing})

    assert (before.period, before.filled_periods) == (None, None)
    assert (before.first_fill_s, before.last_fill_s, before.active_s) == (None, None, None)
    assert before.cells() == (*CardDigest.model_validate(DIGEST).cells()[:-3], "", "", "")


def test_a_crashed_card_measures_nothing() -> None:
    with pytest.raises(ValidationError, match="metric"):
        Card.model_validate({**CARD, "status": "crash", "metric": 3.0})
    crashed = Card.model_validate({**CARD, "status": "crash", "metric": 0.0, "crash_tail": "boom"})
    assert crashed.crash_tail == "boom"


def test_a_redundant_card_reports_what_it_measured() -> None:
    """It ran: nothing about repeating another card's book zeroes its own number, and the
    status is the only thing that says the result was already known."""
    repeat = Card.model_validate({**CARD, "status": "redundant", "metric": 1.25})
    assert (repeat.status, repeat.metric) == ("redundant", 1.25)
    assert repeat.row().split("\t")[7] == "redundant"
    with pytest.raises(ValidationError, match="crash_tail"):
        Card.model_validate({**CARD, "status": "redundant", "crash_tail": "boom"})


def test_only_a_crash_carries_a_traceback() -> None:
    with pytest.raises(ValidationError, match="crash_tail"):
        Card.model_validate({**CARD, "crash_tail": "boom"})


def test_a_description_stays_on_one_row() -> None:
    with pytest.raises(ValidationError, match="desc"):
        Card.model_validate({**CARD, "desc": "two\tcolumns"})
    with pytest.raises(ValidationError, match="desc"):
        Card.model_validate({**CARD, "desc": "x" * 121})


def test_a_card_made_by_hand_carries_no_tags_and_a_tag_is_from_the_vocabulary() -> None:
    """The vocabulary is the package's: a coverage table keyed by free text has no cells."""
    assert Card.model_validate(CARD).tags == []
    tagged = Card.model_validate({**CARD, "tags": ["signal_trend", "exit_stop"]})
    assert tagged.tags == ["signal_trend", "exit_stop"]
    assert len(TAGS) == 30 and len(set(TAGS)) == len(TAGS)
    with pytest.raises(ValidationError, match="tags"):
        Card.model_validate({**CARD, "tags": ["clever"]})


@pytest.mark.parametrize(
    ("counts", "field"),
    [
        ({"submits": 3, "peak_60s": 2, "p99_60s": 3}, "p99_60s"),
        ({"submits": 3, "peak_60s": 4, "p99_60s": 4}, "peak_60s"),
        ({"submits": 3, "peak_60s": 3}, "p99_60s"),
        ({"submits": -1}, "submits"),
        ({"refused_submits": -1}, "refused_submits"),
        ({"refused_modifies": -1}, "refused_modifies"),
    ],
)
def test_a_command_count_reads_its_peak_and_percentile_off_what_was_sent(
    counts: dict[str, int], field: str
) -> None:
    """The 99th percentile of the per-command counts is never above their peak, the peak
    never above what was sent, and both are zero exactly when nothing was."""
    with pytest.raises(ValidationError, match=field):
        Commands.model_validate(counts)


def test_a_digest_carries_its_command_counts_beside_its_trades_and_no_column_for_them() -> None:
    sent = Commands(submits=3, modifies=1, cancels=2, peak_60s=6, p99_60s=5)
    digest = CardDigest.model_validate({**DIGEST, "commands": sent.model_dump()})

    assert digest.commands == sent and sent.sent == 6
    assert digest.cells() == CardDigest.model_validate(DIGEST).cells()
    assert CardDigest.model_validate(DIGEST).commands is None, "a card recorded before it"
    assert Commands() == Commands(
        submits=0,
        modifies=0,
        cancels=0,
        peak_60s=0,
        p99_60s=0,
        refused_submits=0,
        refused_modifies=0,
    )


def test_what_a_rate_refused_was_never_sent_and_bounds_no_minute() -> None:
    """A sleeve whose every command the rate dropped sent nothing: its peak and percentile are
    zero, and what it was refused is counted apart, by kind. A session or a card written
    before the refused counts were kept reads them as zero."""
    dropped = Commands(refused_submits=4, refused_modifies=2)

    assert dropped.sent == 0 and (dropped.peak_60s, dropped.p99_60s) == (0, 0)
    assert Commands.model_validate({"submits": 1, "peak_60s": 1, "p99_60s": 1}).refused_submits == 0


def test_a_skipped_gate_passes() -> None:
    with pytest.raises(ValidationError, match="skipped gate passes"):
        GateResult.model_validate({"id": "book_correlation", "pass": False, "skipped": "none"})
    result = GateResult.model_validate(
        {"id": "book_correlation", "pass": True, "skipped": "no deployed book was supplied"}
    )
    assert result.passed
    assert result.model_dump(by_alias=True)["pass"] is True


STOP: dict[str, Any] = {
    "opening_ns": 100,
    "anchor": 100_000.0,
    "threshold": 1_000.0,
    "hit_ns": 150,
    "segment": "rth",
    "equity": 101_000.0,
    "dropped": 2,
    "fills": [
        {
            "ts_ns": 160,
            "instrument_id": "SOXL.ARCX",
            "side": "SELL",
            "qty": 300.0,
            "price": 31.5,
            "price_ts_ns": 160,
            "segment": "rth",
            "volume": 12_000.0,
        }
    ],
    "flat_equity": 100_990.0,
    "carried": False,
}


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ({"hit_ns": 99}, "before the week's opening"),
        ({"equity": 100_999.0}, "short of the threshold"),
        ({"fills": [{**STOP["fills"][0], "ts_ns": 149}]}, "lands after the hit"),
        ({"flat_equity": None}, "after the last flatten fill"),
        ({"fills": [], "carried": True, "flat_equity": None}, "carried none"),
        ({"fills": [{**STOP["fills"][0], "qty": 0.0}]}, "qty"),
        ({"segment": "open"}, "segment"),
    ],
)
def test_a_stop_holds_to_what_stopped_its_week(change: dict[str, Any], refused: str) -> None:
    """A stop is reached at or after its week's opening at an equity the threshold above the
    anchor, its flatten fills land from the hit on, in order, the equity after them is kept
    exactly when there are any, one carries a fill into the next week only when it has one, and
    a segment is a part of the New York session the clock names."""
    assert PeriodStop.model_validate(STOP).equity - 100_000.0 == 1_000.0

    with pytest.raises(ValidationError, match=refused):
        PeriodStop.model_validate({**STOP, **change})


@pytest.mark.parametrize(
    ("record", "refused"),
    [
        ({"openings": [100, 100]}, "strictly increasing"),
        ({"openings": [7], "stops": [STOP]}, "a week the run traded in"),
        (
            {
                "openings": [100, 200],
                "stops": [
                    {**STOP, "opening_ns": 200, "hit_ns": 250, "fills": [], "flat_equity": None},
                    STOP,
                ],
            },
            "in order",
        ),
        (
            {
                "openings": [100, 200],
                "last": {
                    "opening_ns": 100,
                    "anchor": 1.0,
                    "threshold": 1.0,
                    "pnl": 0.0,
                    "stopped": False,
                },
            },
            "the last week traded in",
        ),
        (
            {
                "last": {
                    "opening_ns": 100,
                    "anchor": 1.0,
                    "threshold": 1.0,
                    "pnl": 0.0,
                    "stopped": False,
                }
            },
            "the last week traded in",
        ),
        (
            {
                "openings": [100],
                "last": {
                    "opening_ns": 100,
                    "anchor": 1.0,
                    "threshold": 1.0,
                    "pnl": 0.0,
                    "stopped": True,
                },
            },
            "holds a stop",
        ),
    ],
)
def test_a_period_target_s_record_holds_to_its_weeks(record: dict[str, Any], refused: str) -> None:
    """The weeks are in order, each stop is of a week the run traded in and in order, and the
    week open at the last point is the last week, read as stopped only where it holds a stop."""
    held = PeriodStops.model_validate({"openings": [100, 200], "stops": [STOP]})
    assert (held.periods, held.stopped) == (2, 1)

    with pytest.raises(ValidationError, match=refused):
        PeriodStops.model_validate(record)


def test_a_span_of_the_record_holds_the_weeks_that_opened_in_it() -> None:
    """A week belongs to the span its opening falls in, with its stop; the week open at the
    last point stays only in a span that runs to the run's end and holds its opening. A span
    that starts the run also holds the weeks that opened before it, so one span over the whole
    run holds the whole record."""
    last = {"opening_ns": 200, "anchor": 1.0, "threshold": 1.0, "pnl": 0.0, "stopped": False}
    held = PeriodStops.model_validate({"openings": [100, 200], "stops": [STOP], "last": last})

    assert held.between(100, 200, starts=False, ends=False).model_dump() == {
        "openings": [100],
        "stops": [STOP],
        "last": None,
    }
    assert held.between(150, 300, starts=False, ends=True).last == held.last
    assert held.between(150, 300, starts=False, ends=False).last is None
    assert held.between(250, 300, starts=False, ends=True).model_dump() == {
        "openings": [],
        "stops": [],
        "last": None,
    }
    assert held.between(150, 300, starts=False, ends=True).openings == [200]
    assert held.between(150, 300, starts=True, ends=True) == held
    assert held.between(150, 200, starts=True, ends=False).model_dump() == {
        "openings": [100],
        "stops": [STOP],
        "last": None,
    }


FORECAST_DIGEST: dict[str, Any] = {
    "kind": "forecast",
    "loss": "qlike",
    "origins": 120,
    "scored": 100,
    "horizons": [
        {
            "h": 1,
            "skill": 0.0123,
            "skill_se": 0.004,
            "naive": "partial_mean_5",
            "naive_loss": 0.2678,
            "calibration_p": 0.5,
            "calibration_gap": 0.01,
        },
        {
            "h": 2,
            "skill": -0.0051,
            "skill_se": 0.006,
            "naive": "ewma_94",
            "naive_loss": 0.3058,
            "calibration_p": 0.25,
        },
    ],
    "folds": [0.01, -0.02, 0.0, 0.03],
    "years": {"2023": 0.004},
}

FORECAST_CARD: dict[str, Any] = {
    **CARD,
    "n_trades": 0,
    "n_forecasts": 100,
    "venue_model": None,
    "digest": FORECAST_DIGEST,
}


def test_a_stored_digest_without_a_kind_reads_as_trades() -> None:
    """Every digest stored before forecasts were carded lacks `kind`, and is a trading card's;
    one stored since carries it, and a forecast's reads back as one."""
    old = Card.model_validate({**CARD, "digest": DIGEST})
    new = Card.model_validate({**CARD, "digest": {**DIGEST, "kind": "trades"}})
    forecast = Card.model_validate(FORECAST_CARD)

    assert isinstance(old.digest, CardDigest) and old.digest == new.digest
    assert isinstance(forecast.digest, ForecastDigest)
    assert old.model_dump(mode="json")["digest"]["kind"] == "trades"


def test_a_forecast_card_fills_the_forecast_columns_and_no_trading_one() -> None:
    cells = Card.model_validate(FORECAST_CARD).row().split("\t")

    assert cells[4] == "0", "n_trades: a forecast trades nothing"
    assert cells[9 : 9 + len(DIGEST_COLUMNS)] == [""] * len(DIGEST_COLUMNS)
    assert dict(zip(FORECAST_COLUMNS, cells[9 + len(DIGEST_COLUMNS) :], strict=True)) == {
        "skill_h": "0.0123,-0.0051",
        "calibration_p_h": "0.5000,0.2500",
    }
    assert RESULTS_HEADER.split("\t")[-2:] == list(FORECAST_COLUMNS)


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ({"venue_model": VENUE}, "a forecast card answers and never trades"),
        ({"n_trades": 3}, "a forecast card answers and never trades"),
        ({"n_forecasts": 99}, "is not the 100 scored origins"),
        ({"digest": DIGEST, "n_forecasts": 0}, "a card that traded was charged under one"),
        ({"digest": None, "n_forecasts": 0, "n_trades": 2}, "a card that traded was charged"),
        ({"n_forecasts": -1}, "n_forecasts"),
    ],
)
def test_a_forecast_card_holds_to_what_a_forecast_does(
    change: dict[str, Any], refused: str
) -> None:
    """A card that answered holds no trade and no venue model, a card with neither traded
    nothing, and a forecast digest's scored origins are the card's `n_forecasts`."""
    assert Card.model_validate(FORECAST_CARD).n_forecasts == 100
    assert Card.model_validate({**FORECAST_CARD, "digest": None, "n_forecasts": 0}).n_trades == 0

    with pytest.raises(ValidationError, match=refused):
        Card.model_validate({**FORECAST_CARD, **change})


@pytest.mark.parametrize(
    ("change", "refused"),
    [
        ({"horizons": []}, "horizons"),
        (
            {"horizons": [FORECAST_DIGEST["horizons"][1], FORECAST_DIGEST["horizons"][0]]},
            "increasing",
        ),
        ({"scored": 121}, "scored"),
        ({"folds": []}, "folds"),
        ({"years": {"2024": 0.1, "2023": 0.2}}, "years"),
        ({"years": {"23": 0.1}}, "years"),
        ({"folds": [float("nan")]}, "folds"),
    ],
)
def test_a_forecast_digest_holds_to_its_horizons_and_origins(
    change: dict[str, Any], refused: str
) -> None:
    with pytest.raises(ValidationError, match=refused):
        ForecastDigest.model_validate({**FORECAST_DIGEST, **change})
