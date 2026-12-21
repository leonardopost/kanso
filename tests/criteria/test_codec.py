"""The one codec every stored run goes through: whatever a run holds comes back whole.

The property is over every run the strategy draws, which is what a card's measurement leans
on: the objective on the decoded run is the card's metric only if decoding loses nothing. The
named cases below it are a field added after records were already stored, read back with the
default stating what such a record measured.
"""

from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.criteria.codec import decode_forecast, decode_run, encode_forecast, encode_run
from kanso.criteria.run import CardRun, Fill, ForecastRun, FundingPayment, Held, Trade
from kanso.errors import ValidationError
from tests.schemas import strategies as gen


@given(gen.card_runs())
def test_any_run_survives_the_round_trip_through_json(run: CardRun) -> None:
    """Through the text a blob or an event holds, not just the dict: a float survives JSON
    only because `json` writes its shortest exact repr, and that is the property relied on."""
    text = json.dumps(encode_run(run), sort_keys=True, separators=(",", ":"))

    assert decode_run(json.loads(text)) == run


def test_a_run_with_no_period_target_is_stored_as_it_was_and_one_with_one_keeps_it() -> None:
    """A run of a hypothesis with no period target writes no `period_stops` key, so its stored
    run, and a measurement blob of it, are what they were before runs kept the record; one
    stored without the key reads back with none, and a record written reads back whole."""
    from dataclasses import replace

    from kanso.schemas import PeriodStops
    from tests.criteria.builders import build_run

    run = build_run((1.0, -1.0))
    stored = encode_run(run)
    record = PeriodStops.model_validate({"openings": [5], "stops": []})

    assert "period_stops" not in stored
    assert decode_run(stored).period_stops is None
    kept = encode_run(replace(run, period_stops=record))
    assert kept["period_stops"] == {"openings": [5], "stops": [], "last": None}
    assert decode_run(kept).period_stops == record


def test_a_run_that_held_nothing_through_a_split_is_stored_as_it_was() -> None:
    """A run with no split applied to what it held writes no `adjustments` key, so it is stored
    as runs were before they kept them; one stored that way — every run recorded before —
    decodes with none, and a run that has some reads them back whole, the ratio included, and
    one recorded without a ratio as none; where it fell among the fills of its instant is
    written only where some came before it, and one recorded without it reads as before them
    all."""
    from dataclasses import replace

    from kanso.criteria.run import Adjustment
    from tests.criteria.builders import build_run

    run = build_run((1.0, -1.0))
    stored = encode_run(run)
    split = Adjustment(ts_ns=7, instrument_id="SOXS.ARCX", qty=-2_434.0, paid=23.42, ratio=0.2)
    unknown = Adjustment(ts_ns=9, instrument_id="SOXS.ARCX", qty=-1.0, paid=0.0)

    assert "adjustments" not in stored
    assert decode_run(stored).adjustments == ()
    kept = encode_run(replace(run, adjustments=(split, unknown)))
    assert kept["adjustments"] == [
        {"ts_ns": 7, "instrument_id": "SOXS.ARCX", "qty": -2_434.0, "paid": 23.42, "ratio": 0.2},
        {"ts_ns": 9, "instrument_id": "SOXS.ARCX", "qty": -1.0, "paid": 0.0, "ratio": None},
    ]
    assert decode_run(kept).adjustments == (split, unknown)
    without_ratio = {**kept, "adjustments": [{**kept["adjustments"][1]}]}
    del without_ratio["adjustments"][0]["ratio"]
    assert decode_run(without_ratio).adjustments == (unknown,)
    after = replace(split, fills_before=2)
    ordered = encode_run(replace(run, adjustments=(after,)))
    assert ordered["adjustments"][0]["fills_before"] == 2
    assert decode_run(ordered).adjustments == (after,)


def test_a_run_sized_without_the_cap_is_stored_as_it_was_and_its_bases_are_kept() -> None:
    """A run no `cap: room` sized writes no `sized` key, so it is stored as runs were before
    they kept the bases; one that has them reads them back whole, a clip's said where it is."""
    from dataclasses import replace

    from kanso.criteria.run import Sized
    from tests.criteria.builders import build_run

    run = build_run((1.0, -1.0))
    entry = Sized(ts_ns=7, instrument_id="SOXL.ARCX", side="BUY", base=27_449.5)
    clip = Sized(ts_ns=9, instrument_id="SOXS.ARCX", side="SELL", base=1_000.0, clip=True)

    assert "sized" not in encode_run(run)
    assert decode_run(encode_run(run)).sized == ()
    kept = encode_run(replace(run, sized=(entry, clip)))
    assert kept["sized"] == [
        {"ts_ns": 7, "instrument_id": "SOXL.ARCX", "side": "BUY", "base": 27_449.5},
        {"ts_ns": 9, "instrument_id": "SOXS.ARCX", "side": "SELL", "base": 1_000.0, "clip": True},
    ]
    assert decode_run(kept).sized == (entry, clip)
    assert run.between(0, 8).sized == ()
    assert replace(run, sized=(entry, clip)).between(0, 8).sized == (entry,)


def test_a_holding_says_its_mark_was_under_zero_only_where_it_was() -> None:
    """A holding marked at or above zero writes no `below_zero` key, so it is stored as
    holdings were before they said so, and one stored that way decodes as at or above zero;
    one marked under zero reads back as under it."""
    from dataclasses import replace

    from kanso.criteria.run import Held
    from tests.criteria.builders import build_run

    above = Held(ts_ns=1, instrument_id="CL.XNYM", qty=10.0, notional=500.0)
    under = Held(ts_ns=2, instrument_id="CL.XNYM", qty=10.0, notional=376.3, below_zero=True)

    stored = encode_run(replace(build_run((1.0, -1.0)), held=(above, under)))

    assert stored["held"] == [
        {"ts_ns": 1, "instrument_id": "CL.XNYM", "qty": 10.0, "notional": 500.0},
        {
            "ts_ns": 2,
            "instrument_id": "CL.XNYM",
            "qty": 10.0,
            "notional": 376.3,
            "below_zero": True,
        },
    ]
    assert decode_run(stored).held == (above, under)


# --- a forecast's run ------------------------------------------------------------------------


@given(gen.forecast_runs())
def test_any_forecast_survives_the_round_trip_through_json_to_the_bit(run: ForecastRun) -> None:
    """Every answer, a NaN at an unscored origin among them, reads back to the bit: the
    answers are their float32 bytes in base64, never a float JSON writes and reads again."""
    text = json.dumps(encode_forecast(run), sort_keys=True, separators=(",", ":"))

    back = decode_forecast(json.loads(text))

    assert back == run
    assert back.forecasts.tobytes() == run.forecasts.tobytes()
    assert back.forecasts.dtype == np.float32


@given(gen.forecast_runs())
def test_a_forecast_is_stored_as_its_kind_and_its_answers_little_endian(run: ForecastRun) -> None:
    stored = encode_forecast(run)
    assert stored["kind"] == "forecast"
    raw = base64.b64decode(stored["forecasts"])
    assert raw == run.forecasts.astype("<f4").tobytes()
    assert set(stored["scored"]) <= {0, 1}


@given(gen.forecast_runs(), st.integers(min_value=1, max_value=12))
def test_a_forecast_whose_answers_are_cut_short_is_refused_naming_the_bytes(
    run: ForecastRun, cut: int
) -> None:
    """A stored run whose answers lost any bytes is refused as a validation failure that says
    how many it holds and how many its origins and horizons need — never numpy's own error."""
    stored = encode_forecast(run)
    raw = base64.b64decode(stored["forecasts"])
    damaged = {**stored, "forecasts": base64.b64encode(raw[:-cut]).decode("ascii")}
    with pytest.raises(ValidationError, match=r"^forecasts: hold \d+ bytes, and ") as caught:
        decode_forecast(damaged)
    assert f"are {len(raw)} bytes of float32 answers" in caught.value.message


def test_a_forecast_whose_answers_are_not_base64_is_refused() -> None:
    stored = {
        "kind": "forecast",
        "window": ["2024-01-01", "2024-01-31"],
        "origins_ns": [],
        "scored": [],
        "horizons": [1],
        "forecasts": "not base64!",
        "reference_sha": "a" * 64,
    }
    with pytest.raises(ValidationError, match="^forecasts: are not base64: "):
        decode_forecast(stored)


@given(gen.card_runs())
def test_a_card_s_run_is_not_read_as_a_forecast_s(card: CardRun) -> None:
    with pytest.raises(ValidationError, match="is a card's, not a forecast's") as caught:
        decode_forecast(encode_run(card))
    assert "decode_run" in caught.value.message
    assert "kind" not in encode_run(card), "a card's stored run is stored as it was"


# --- named cases: what each field keeps, and what a record written before it reads as ---


def a_fill(ts: int = 1) -> Fill:
    return Fill(ts_ns=ts, instrument_id="DEMO.XNAS", side="BUY", qty=10.0, px=10.5, cost=0.25)


def a_run(**changes: object) -> CardRun:
    base: dict[str, object] = {
        "window": (date(2024, 3, 1), date(2024, 3, 31)),
        "period": "1d",
        "period_ends_ns": (1, 2, 3),
        "returns": (0.1, -0.2, 0.3),
        "equity": (100.1, 99.9, 100.2),
        "trades": (
            Trade(
                opened_ns=1,
                closed_ns=2,
                instrument_id="DEMO.XNAS",
                qty=10.0,
                avg_open=10.0,
                avg_close=11.0,
                pnl_net=9.5,
                cost=0.5,
                fills=(a_fill(1), a_fill(2)),
            ),
        ),
        "fills": (a_fill(1), a_fill(2)),
        "capital": 100.0,
        "currency": "USD",
        "venue_model": {"venue": "XNAS"},
    }
    return CardRun(**{**base, **changes})  # type: ignore[arg-type]


def test_a_measured_window_survives_the_round_trip() -> None:
    run = a_run()

    assert decode_run(encode_run(run)) == run


def test_what_each_instrument_was_worth_survives_the_round_trip() -> None:
    """`encode_run` promises to lose nothing a gate reads, and `position_size` reads this."""
    run = a_run(
        held=(
            Held(ts_ns=1, instrument_id="DEMO.XNAS", qty=100.0, notional=10_000.0),
            Held(ts_ns=2, instrument_id="OTHER.XNAS", qty=-50.0, notional=2_500.0),
        )
    )

    assert decode_run(encode_run(run)) == run


def test_the_book_series_survive_the_round_trip() -> None:
    """`maintenance_margin` reads the worst ratio, and the cushion and carry are the book's."""
    run = a_run(cushion=(0.0, 250.0, 250.0), carry=(0.0, 1.5, 0.0), worst_ratio=(None, 0.42, 1.0))

    assert decode_run(encode_run(run)) == run


def test_a_record_written_before_the_book_series_still_decodes() -> None:
    payload = encode_run(a_run())
    for name in ("cushion", "carry", "worst_ratio"):
        del payload[name]

    decoded = decode_run(payload)

    assert (decoded.cushion, decoded.carry, decoded.worst_ratio) == ((), (), ())


def test_the_funding_a_run_paid_survives_the_round_trip() -> None:
    """A run's funding is in its equity, and the record says which settlements."""
    trade = replace(a_run().trades[0], pnl_net=9.3, funding=0.2)
    run = a_run(
        trades=(trade,),
        funding=(
            FundingPayment(ts_ns=1, instrument_id="DEMO.XNAS", qty=10.0, rate=0.0001, paid=0.25),
            FundingPayment(ts_ns=2, instrument_id="DEMO.XNAS", qty=10.0, rate=-0.00004, paid=-0.05),
        ),
    )

    decoded = decode_run(encode_run(run))

    assert decoded == run
    assert decoded.trades[0].funding == 0.2


def test_a_record_written_before_funding_was_booked_reads_as_a_run_that_paid_none() -> None:
    payload = encode_run(a_run())
    del payload["funding"]
    for recorded in payload["trades"]:
        del recorded["funding"]

    decoded = decode_run(payload)

    assert decoded.funding == ()
    assert [trade.funding for trade in decoded.trades] == [0.0]


def test_whether_a_fill_rested_survives_the_round_trip() -> None:
    """A run re-costed under a maker's rate has to know which fills rested."""
    rested = replace(a_fill(1), maker=True, cost=-0.05)
    run = a_run(fills=(rested, a_fill(2)))

    decoded = decode_run(encode_run(run))

    assert [fill.maker for fill in decoded.fills] == [True, False]
    assert decoded == run


def test_a_fill_says_an_overlay_s_clip_made_it_only_where_one_did() -> None:
    """Every other fill is stored as it was before fills said so, and one stored so reads as
    the host's own."""
    clipped = replace(a_fill(2), clip=True)
    run = a_run(fills=(a_fill(1), clipped))

    payload = encode_run(run)

    assert [recorded.get("clip") for recorded in payload["fills"]] == [None, True]
    assert "clip" not in encode_run(a_run())["fills"][0]
    assert decode_run(payload) == run
    assert run.between(0, 8).fills == (a_fill(1), clipped)


def test_a_fill_recorded_before_fills_said_whether_they_rested_reads_as_a_taker_s() -> None:
    payload = encode_run(a_run())
    for recorded in payload["fills"]:
        del recorded["maker"]

    assert [fill.maker for fill in decode_run(payload).fills] == [False, False]


def test_the_contract_multiplier_survives_the_round_trip() -> None:
    """A cost model re-applied to a stored run charges the notional the runner charged."""
    contract = replace(a_fill(1), multiplier=50.0)
    opened = replace(a_run().trades[0], multiplier=50.0, fills=(contract, a_fill(2)))
    run = a_run(fills=(contract, a_fill(2)), trades=(opened,))

    decoded = decode_run(encode_run(run))

    assert [fill.multiplier for fill in decoded.fills] == [50.0, 1.0]
    assert decoded.trades[0].multiplier == 50.0
    assert decoded.fills[0].notional == 10.0 * 10.5 * 50.0
    assert decoded == run


def test_a_record_written_before_the_multiplier_was_kept_reads_as_one() -> None:
    """A fill or trade recorded without the key reads as a share's, whose multiplier is one."""
    payload = encode_run(a_run())
    for recorded in payload["fills"]:
        del recorded["multiplier"]
    for recorded in payload["trades"]:
        del recorded["multiplier"]
        for made in recorded["fills"]:
            del made["multiplier"]

    decoded = decode_run(payload)

    assert [fill.multiplier for fill in decoded.fills] == [1.0, 1.0]
    assert [trade.multiplier for trade in decoded.trades] == [1.0]
    assert decoded == a_run()


def test_a_record_written_before_holdings_were_kept_still_decodes() -> None:
    """Every record already in a store that predates the key must still read back."""
    payload = encode_run(a_run())
    del payload["held"]

    assert decode_run(payload).held == ()


@given(
    returns=st.lists(st.floats(-1e6, 1e6, allow_nan=False), min_size=0, max_size=8),
    capital_=st.floats(1.0, 1e9, allow_nan=False),
)
def test_any_series_survives_the_round_trip(returns: list[float], capital_: float) -> None:
    run = a_run(
        period_ends_ns=tuple(range(1, len(returns) + 1)),
        returns=tuple(returns),
        equity=tuple(float(i) for i in range(len(returns))),
        capital=capital_,
    )

    assert decode_run(encode_run(run)) == run
