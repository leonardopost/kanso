"""The `forecast` construct: what a file stating a forecast block is classified onto, and nothing
else is; runnable by the forecast runner, certified and never composed.

No module of `kanso.classify.constructs` is imported here by name: the first import of that
package rebinds `kanso.classify.constructs` from the catalogue's function to the package, so a
test module importing it at collection would change what another test module imports."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kanso.classify import catalogue, get
from kanso.classify.classify import _read
from kanso.classify.construct import HostRef, implementation
from kanso.classify.features import (
    FORECAST,
    applicable_ids,
    card_gates,
    construct_catalogue,
    features,
    forecasting,
    objectives,
)
from kanso.errors import PreconditionError, ValidationError
from kanso.schemas import ConstructItem, SleeveRef
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.classify.conftest import EXPECTATION, PINS, hypothesis, item, strategy
from tests.classify.test_classify_features import workspace
from tests.criteria.forecasts import make_forecast_hyp

FOLDS = 4


@pytest.fixture
def demo(tmp_path: Path) -> Workspace:
    return workspace(tmp_path)


@pytest.fixture
def store(demo: Workspace) -> Iterator[StateStore]:
    with StateStore(demo.path("state.db")) as opened:
        opened.migrate()
        yield opened


def test_the_forecast_construct_attaches_to_nothing_and_is_measured_absolutely() -> None:
    entry = catalogue().entries["forecast"]
    construct = get("forecast")

    assert (entry.item.needs_host, entry.item.objective_mode) == ("none", "absolute")
    assert (entry.item.evaluates, entry.item.runnable) == ("forecast", True)
    assert (construct.evaluates, construct.runnable) == ("forecast", True)
    assert {
        construct_id
        for construct_id, entry in catalogue().entries.items()
        if entry.item.evaluates == FORECAST
    } == {"forecast"}
    assert all(
        entry.item.evaluates == "backtest"
        for construct_id, entry in catalogue().entries.items()
        if construct_id != "forecast"
    )


def test_an_implementation_evaluating_otherwise_than_its_item_is_refused() -> None:
    stated = item("forecast", "kanso.classify.constructs.forecast", evaluates="backtest")
    with pytest.raises(ValidationError, match="disagrees with the catalogue item on evaluates"):
        implementation(ConstructItem.model_validate(stated))


def test_a_forecast_is_certified_never_composed() -> None:
    """Whatever the version, neither a strategy version nor a host run is made of one: the
    refusal to compose sends the reader to the certificate, where a forecast ends, and the
    refusal of a host run to the host the file should not name."""
    construct = get("forecast")
    with pytest.raises(PreconditionError, match="never composed: it places no order") as composed:
        construct.compose(None, "rv_forecast", "a" * 64, pins=PINS, expectation=EXPECTATION)
    assert composed.value.message.startswith("rv_forecast: a forecast is certified, never composed")
    assert composed.value.remedy == "kanso cert show rv_forecast"
    host = HostRef("demo_sleeve", 1, SleeveRef(hyp_id="demo_sleeve", strategy_sha="b" * 64))
    with pytest.raises(
        PreconditionError, match="demo_sleeve: a forecast is certified, never"
    ) as ran:
        construct.host_run(host, "snap1", lambda _host: 0)
    assert ran.value.remedy == (
        "drop construct.host from the hypothesis file: a forecast attaches to nothing"
    )


def classified_forecast() -> Any:
    """`make_forecast_hyp` classified onto the forecast construct under a skill objective."""
    return make_forecast_hyp(
        construct={"id": "forecast"},
        objective={"id": "skill_qlike", "params": SKILL},
    )


def test_a_forecast_s_harness_names_the_forecaster_and_its_seed() -> None:
    """A classified forecast runs a top-level `forecast(history, state, config)` started from
    the forecast seed, attached to nothing."""
    made = get("forecast").harness(classified_forecast())

    assert (made.construct, made.entrypoint, made.template) == (
        "forecast",
        "forecast",
        "strategy_forecast.py",
    )
    assert (made.host, made.objective_mode, made.base) == (None, "absolute", "")


def test_a_forecast_given_a_host_or_left_unclassified_has_no_harness() -> None:
    with pytest.raises(ValidationError, match="a forecast attaches to nothing, but"):
        get("forecast").harness(classified_forecast(), strategy())
    with pytest.raises(PreconditionError, match="rv_forecast is not classified"):
        get("forecast").harness(make_forecast_hyp())


def test_a_forecast_s_file_is_offered_the_forecast_construct_alone(
    demo: Workspace, store: StateStore
) -> None:
    """Its card gates are the ones that claim forecasts, and its objectives the skill ones its
    functional and its target's support admit."""
    computed = features(demo, store, make_forecast_hyp())

    assert computed["attachable"] == {"forecast": []}
    assert {gate["id"] for gate in computed["card_gates"]} == {
        "strategy_integrity",
        "positive_folds",
        "forecast_calibration",
        "horizon_floor",
    }
    assert applicable_ids(computed["objectives"], "absolute") == [
        "skill_qlike",
        "skill_squared",
        "skill_poisson",
    ]
    assert applicable_ids(computed["objectives"], "relative") == []
    assert {entry["id"]: entry["evaluates"] for entry in construct_catalogue(demo)}["forecast"] == (
        "forecast"
    )
    assert forecasting(demo) == frozenset({"forecast"})


def test_a_file_without_the_block_is_never_offered_the_construct_or_a_skill(
    demo: Workspace, store: StateStore
) -> None:
    computed = features(demo, store, hypothesis())

    assert "forecast" not in computed["attachable"]
    assert not any(
        objective.startswith("skill_") for objective in applicable_ids(computed["objectives"])
    )
    assert "positive_folds" in {gate["id"] for gate in card_gates(hypothesis(), FOLDS)}


def a_signed_target(**target: Any) -> Any:
    """A forecast of a signed target's mean, which the QLIKE and Poisson losses cannot read."""
    return make_forecast_hyp(
        target={"instrument": "DEMO", "quantity": "log_return", "params": {"span": "day"}},
        **target,
    )


def test_a_skill_objective_admits_a_target_only_where_its_loss_reads_it() -> None:
    signed = objectives(a_signed_target(), FOLDS)
    assert applicable_ids(signed, "absolute") == ["skill_squared"]


SKILL = {"min_delta": 0.0, "k_se": 1.0}


def read(hyp: Any, **answer: Any) -> list[str]:
    """What classification says of one answer for `hyp`."""
    data = {
        "construct": {"id": "forecast"},
        "objective": "skill_qlike",
        "objective_params": SKILL,
        "constraints": [
            {"id": "strategy_integrity", "params": {}},
            {"id": "positive_folds", "params": {"min_positive_folds": 3}},
        ],
        "rationale": "a forecast of tomorrow's variance",
        **answer,
    }
    held = catalogue()
    open_to = {"forecast": []} if hyp.forecast is not None else {"sleeve": []}
    _, complaints = _read(
        data,
        hyp=hyp,
        constructs=held,
        attachable=open_to,
        objectives=objectives(hyp, FOLDS),
        folds=FOLDS,
    )
    return complaints


def test_a_forecast_classified_onto_the_forecast_construct_is_read_whole() -> None:
    assert read(make_forecast_hyp()) == []


def test_a_forecast_classified_as_anything_else_is_sent_back() -> None:
    complaints = read(make_forecast_hyp(), construct={"id": "sleeve"})
    assert (
        "construct.id: this file states a forecast block, so it is a forecast, whatever else it "
        "resembles; a sleeve is evaluated on a backtest of its orders, and a forecast places none"
    ) in complaints


def test_a_forecast_held_to_a_gate_that_reads_trades_is_sent_back() -> None:
    complaints = read(
        make_forecast_hyp(),
        constraints=[
            {"id": "strategy_integrity", "params": {}},
            {"id": "min_trades", "params": {"min": 30}},
        ],
    )
    assert complaints == [
        "constraints.min_trades: its library file does not declare that it judges a forecast, so "
        "no card of this hypothesis is held to it"
    ]


def test_a_file_that_trades_classified_as_a_forecast_is_sent_back() -> None:
    complaints = read(hypothesis(), objective="net_edge_bps")
    assert (
        "construct.id: a forecast is scored on the answers a forecast block declares, and this "
        "file states none; classify onto a construct that trades"
    ) in complaints


def test_a_file_that_trades_scored_on_a_skill_is_sent_back() -> None:
    complaints = read(hypothesis(), construct={"id": "sleeve"})
    assert any("skill_qlike" in complaint for complaint in complaints), complaints


CALIBRATED = {"id": "forecast_calibration", "params": {"min_p": 0.05, "max_gap": 0.1}}

QUANTILE_TARGET = {"instrument": "DEMO", "quantity": "log_return", "params": {"span": "day"}}
EVENT_TARGET = {
    "instrument": "DEMO",
    "quantity": "path_event",
    "params": {"direction": "down", "threshold": 0.02},
}


def a_functional(functional: Any, target: dict[str, Any]) -> Any:
    """A forecast of `target`'s `functional`, unclassified."""
    block = make_forecast_hyp().forecast
    assert block is not None
    stated = block.model_dump(mode="json", by_alias=True, exclude_none=True)
    return make_forecast_hyp(forecast={**stated, "target": target, "functional": functional})


@pytest.mark.parametrize(
    ("functional", "target", "objective"),
    [
        ({"quantile": 0.05}, QUANTILE_TARGET, "skill_pinball"),
        ("probability", EVENT_TARGET, "skill_brier"),
        ("probability", EVENT_TARGET, "skill_log"),
    ],
)
def test_a_quantile_or_a_probability_is_classified_only_beside_its_calibration(
    functional: Any, target: dict[str, Any], objective: str
) -> None:
    """A quantile's or a probability's skill rewards a forecaster that reads its own law wrongly
    unless its calibration is checked: an answer leaving `forecast_calibration` out, or naming it
    with one of its thresholds, is sent back; one carrying it with both is read whole."""
    hyp = a_functional(functional, target)
    assert objective in applicable_ids(objectives(hyp, FOLDS), "absolute")
    integrity = {"id": "strategy_integrity", "params": {}}

    bare = read(hyp, objective=objective, constraints=[integrity])
    half = read(
        hyp,
        objective=objective,
        constraints=[integrity, {"id": "forecast_calibration", "params": {"min_p": 0.05}}],
    )

    assert bare == [
        f"constraints: forecast_calibration is required of a hypothesis scored on {objective}, "
        "with min_p, max_gap set; the values are yours, inside their ranges"
    ]
    assert any(complaint.startswith("constraints.forecast_calibration") for complaint in half)
    assert any("max_gap" in complaint for complaint in half), half
    assert read(hyp, objective=objective, constraints=[integrity, CALIBRATED]) == []


def test_a_mean_is_not_held_to_its_calibration() -> None:
    assert read(make_forecast_hyp()) == []
    assert "forecast_calibration" in {gate["id"] for gate in card_gates(make_forecast_hyp(), 4)}
