"""Every schema round-trips through YAML unchanged."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.errors import ValidationError
from kanso.schemas import (
    DIGEST_COLUMNS,
    Card,
    CardDigest,
    Certificate,
    CertificationPlan,
    Commands,
    ConstructItem,
    CriteriaItem,
    Envelope,
    ForecastDigest,
    ForecastReport,
    Holdout,
    Hypothesis,
    InstrumentsFile,
    IssuedForecast,
    ModelsFile,
    NetPerTrade,
    PeriodStops,
    Portfolio,
    Power,
    RunRecord,
    StrategyFile,
    VenueModel,
    Versioned,
    dump_yaml,
    parse_yaml,
)
from tests.schemas import strategies as gen


@given(gen.hypotheses())
def test_hypothesis_round_trips(value: Hypothesis) -> None:
    assert parse_yaml(Hypothesis, dump_yaml(value)) == value


@given(gen.forecast_hypotheses())
def test_a_forecast_hypothesis_round_trips(value: Hypothesis) -> None:
    assert parse_yaml(Hypothesis, dump_yaml(value)) == value


@given(gen.run_records())
def test_run_record_round_trips(value: RunRecord) -> None:
    assert parse_yaml(RunRecord, dump_yaml(value)) == value


@given(gen.cards())
def test_card_round_trips(value: Card) -> None:
    assert parse_yaml(Card, dump_yaml(value)) == value


@given(gen.forecast_cards())
def test_a_forecast_card_round_trips(value: Card) -> None:
    assert parse_yaml(Card, dump_yaml(value)) == value
    assert value.venue_model is None and value.n_trades == 0


@given(gen.forecast_digests())
def test_a_forecast_digest_round_trips_through_the_json_a_card_row_holds(
    value: ForecastDigest,
) -> None:
    """Stored as JSON in its card's row, carrying its `kind`, and read back whole by it."""
    stored = value.model_dump(mode="json")
    assert stored["kind"] == "forecast"
    assert ForecastDigest.model_validate(stored) == value
    skill, calibration = value.cells()
    assert len(skill.split(",")) == len(calibration.split(",")) == len(value.horizons)


@given(gen.digests())
def test_card_digest_round_trips_through_the_json_a_card_row_holds(value: CardDigest) -> None:
    """The digest is stored as JSON in its card's row and read back whole; gross less cost
    is net, per trade and per session, whatever the numbers."""
    assert CardDigest.model_validate(value.model_dump(mode="json")) == value
    assert len(value.cells()) == len(DIGEST_COLUMNS)
    if value.net_bps_per_trade is not None:
        assert value.gross_bps_per_trade is not None and value.cost_bps_per_trade is not None
        assert abs(
            value.gross_bps_per_trade - value.cost_bps_per_trade - value.net_bps_per_trade
        ) <= 1e-9 * max(1.0, abs(value.gross_bps_per_trade), abs(value.cost_bps_per_trade))


@given(gen.commands())
def test_command_counts_round_trip_and_read_off_what_was_sent(value: Commands) -> None:
    """A run's command counts cross a card's process boundary, a card row and a session file
    and read back whole; the 99th percentile never above the peak, the peak never above what
    was sent, and both zero exactly when nothing was."""
    assert Commands.model_validate(value.model_dump(mode="json")) == value
    assert parse_yaml(Commands, dump_yaml(value)) == value
    assert value.p99_60s <= value.peak_60s <= value.sent
    assert (value.peak_60s == 0) == (value.sent == 0)


@given(
    gen.period_stops(),
    st.integers(0, 2**62),
    st.integers(0, 2**62),
    st.booleans(),
    st.booleans(),
)
def test_what_a_period_target_did_round_trips_and_any_span_of_it_is_a_record(
    value: PeriodStops, opens: int, closes: int, starts: bool, ends: bool
) -> None:
    """A run's period stops cross a card's process boundary, a stored run, a session file and
    a certificate row and read back whole; the weeks stopped are never more than the weeks
    traded in, and a span of the record — what a fold or a prefix of the run holds — is a
    record too, holding only weeks and stops of the whole."""
    assert PeriodStops.model_validate(value.model_dump(mode="json")) == value
    assert parse_yaml(PeriodStops, dump_yaml(value)) == value
    assert value.stopped <= value.periods == len(value.openings)
    cut = value.between(min(opens, closes), max(opens, closes), starts=starts, ends=ends)
    assert set(cut.openings) <= set(value.openings)
    assert all(stop in value.stops for stop in cut.stops)
    assert cut.last is None or cut.last == value.last


@given(gen.plans())
def test_plan_round_trips(value: CertificationPlan) -> None:
    assert parse_yaml(CertificationPlan, dump_yaml(value)) == value


@given(gen.certificates())
def test_certificate_round_trips(value: Certificate) -> None:
    assert parse_yaml(Certificate, dump_yaml(value)) == value


@given(gen.forecast_certificates())
def test_a_forecast_s_certificate_round_trips(value: Certificate) -> None:
    """Through the YAML its file holds and the JSON its row does: no venue model and no trade, and
    the report with the members not eligible at a horizon still named beside no loss."""
    back = parse_yaml(Certificate, dump_yaml(value))
    assert back == value
    assert back.venue_model is back.net_per_trade is back.period_stops is None
    if value.forecast is not None:
        stored = value.forecast.model_dump(mode="json")
        assert ForecastReport.model_validate(stored) == back.forecast == value.forecast


@given(gen.issued_forecasts())
def test_an_issued_forecast_round_trips_through_the_json_its_event_holds(
    value: IssuedForecast,
) -> None:
    """Every number reads back exactly, under the one label it was given."""
    stored = value.model_dump(mode="json")
    back = IssuedForecast.model_validate(json.loads(json.dumps(stored)))
    assert back == value == parse_yaml(IssuedForecast, dump_yaml(value))
    assert (stored["certified"] is None) != (stored["unproven"] is None)
    assert back.horizons == (value.certified or value.unproven)


@given(gen.forecast_reports())
def test_a_forecast_report_round_trips(value: ForecastReport) -> None:
    """One entry per lag and then per block, its p the worst of them; horizons in order; and the
    certified hypothesis first in a family no larger than it declares."""
    assert parse_yaml(ForecastReport, dump_yaml(value)) == value
    assert value.test.p == max(entry.p for entry in value.test.entries)
    assert len(value.test.entries) == len(value.test.lags) + len(value.test.blocks)
    assert value.family is None or len(value.family.members) <= value.family.size


@given(gen.holdouts())
def test_holdout_round_trips(value: Holdout) -> None:
    """A certificate's look at its window reads back whole: a window in order, a look from
    one, a lineage that names each hypothesis once."""
    assert Holdout.model_validate(value.model_dump(mode="json")) == value
    assert value.window_start <= value.window_end
    assert value.look >= 1
    assert len(set(value.lineage)) == len(value.lineage) >= 1


@given(gen.net_per_trades())
def test_net_per_trade_round_trips(value: NetPerTrade) -> None:
    """A certificate's net per trade reads back whole, its t the value over its error and
    stated only where the error is above zero, which a single session never has."""
    assert NetPerTrade.model_validate(value.model_dump(mode="json")) == value
    assert (value.net_t is None) == (not value.net_se_session)
    assert value.sessions_with_trades >= 2 or value.net_se_session is None
    if value.net_t is not None and value.net_se_session is not None:
        assert value.net_t * value.net_se_session == pytest.approx(value.net_per_trade_bp)


@given(gen.powers())
def test_power_round_trips(value: Power) -> None:
    """A certificate's power statement reads back whole, either side of a judged bar."""
    assert Power.model_validate(value.model_dump(mode="json")) == value
    assert (value.bar is None) == (value.pass_at_research is None) == (value.pass_at_zero is None)


@given(gen.strategy_files())
def test_strategy_file_round_trips(value: StrategyFile) -> None:
    assert parse_yaml(StrategyFile, dump_yaml(value)) == value


@given(gen.portfolios())
def test_portfolio_round_trips(value: Portfolio) -> None:
    assert parse_yaml(Portfolio, dump_yaml(value)) == value


@given(gen.envelopes())
def test_envelope_round_trips(value: Envelope) -> None:
    assert parse_yaml(Envelope, dump_yaml(value)) == value


@given(gen.model_files())
def test_models_file_round_trips(value: ModelsFile) -> None:
    assert parse_yaml(ModelsFile, dump_yaml(value)) == value


@given(gen.instrument_files())
def test_instruments_file_round_trips(value: InstrumentsFile) -> None:
    assert parse_yaml(InstrumentsFile, dump_yaml(value)) == value


@given(gen.construct_items())
def test_construct_item_round_trips(value: ConstructItem) -> None:
    assert parse_yaml(ConstructItem, dump_yaml(value)) == value


@given(gen.criteria_items())
def test_criteria_item_round_trips(value: CriteriaItem) -> None:
    assert parse_yaml(CriteriaItem, dump_yaml(value)) == value


@given(gen.venue_models())
def test_venue_model_round_trips(value: VenueModel) -> None:
    assert parse_yaml(VenueModel, dump_yaml(value)) == value


@pytest.mark.parametrize(
    "model",
    [Hypothesis, CertificationPlan, Certificate, StrategyFile, Portfolio, Envelope, ModelsFile],
)
def test_every_file_model_declares_its_schema(model: type[Versioned]) -> None:
    assert model.model_fields["schema_"].alias == "schema"
    with pytest.raises(ValidationError, match="schema"):
        parse_yaml(model, "{}", "some.yaml")
