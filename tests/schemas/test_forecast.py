"""The `forecast:` block and the entries of the quantity catalogue and the naive library: their
rules and round trips."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from typing import Any

import pytest
from hypothesis import given

from kanso.errors import ValidationError
from kanso.schemas import dump_yaml, parse_yaml
from kanso.schemas.forecast import (
    MAX_HORIZON,
    Decision,
    Family,
    ForecastSpec,
    IssuedForecast,
    IssuedHorizon,
    NaiveItem,
    PanelSpec,
    Quantile,
    QuantityItem,
    TargetRef,
)
from tests.schemas import strategies as gen

SPEC: dict[str, Any] = {
    "target": {
        "instrument": "AAA.XNAS",
        "quantity": "realised_variance",
        "params": {"grid": "5m", "gap": True, "span": "day"},
    },
    "functional": "mean",
    "horizons": [1, 2, 3, 4, 5],
    "decision": {"before_close": "10m"},
    "panel": {"grid": "1m", "instruments": ["AAA.XNAS"], "daily": [], "signals": []},
    "family": {"id": "week_ahead", "size": 5},
}

QUANTITY: dict[str, Any] = {
    "id": "path_event",
    "description": "whether the price trades through a threshold",
    "params": {"direction": "str", "threshold": "float", "from": "str"},
    "choices": {"direction": ["down", "up"], "from": ["origin_close", "decision_price"]},
    "ranges": {"threshold": [0.001, 0.999]},
    "defaults": {"from": "origin_close"},
    "support": ["binary"],
    "partial": False,
    "additive": False,
    "impl": "kanso.forecast.targets.path_event",
}


NAIVE: dict[str, Any] = {
    "id": "ewma_94",
    "description": "an exponentially weighted mean of the history, updated with today's partial",
    "functionals": ["mean"],
    "supports": ["real", "positive", "nonnegative"],
    "reads": ["history", "partial"],
    "partial_optional": True,
    "params": {"decay": 0.94},
    "impl": "kanso.forecast.naive.ewma",
}


def spec(**changes: Any) -> ForecastSpec:
    document = deepcopy(SPEC)
    for key, value in changes.items():
        if value is None:
            document.pop(key, None)
        else:
            document[key] = value
    return ForecastSpec.model_validate(document)


def naive(**changes: Any) -> NaiveItem:
    document = deepcopy(NAIVE)
    document.update(changes)
    return NaiveItem.model_validate(document)


def quantity(**changes: Any) -> QuantityItem:
    document = deepcopy(QUANTITY)
    document.update(changes)
    return QuantityItem.model_validate(document)


@given(gen.forecast_specs())
def test_a_forecast_block_round_trips(value: ForecastSpec) -> None:
    assert parse_yaml(ForecastSpec, dump_yaml(value)) == value


@given(gen.target_refs())
def test_a_target_round_trips(value: TargetRef) -> None:
    assert parse_yaml(TargetRef, dump_yaml(value)) == value


@given(gen.quantiles())
def test_a_quantile_round_trips_and_names_its_level(value: Quantile) -> None:
    assert parse_yaml(Quantile, dump_yaml(value)) == value
    assert 0 < value.quantile < 1


@given(gen.decisions())
def test_a_decision_round_trips(value: Decision) -> None:
    assert parse_yaml(Decision, dump_yaml(value)) == value


@given(gen.panel_specs())
def test_a_panel_round_trips(value: PanelSpec) -> None:
    assert parse_yaml(PanelSpec, dump_yaml(value)) == value


@given(gen.families())
def test_a_family_round_trips(value: Family) -> None:
    assert parse_yaml(Family, dump_yaml(value)) == value


@given(gen.quantity_items())
def test_a_quantity_entry_round_trips(value: QuantityItem) -> None:
    assert parse_yaml(QuantityItem, dump_yaml(value)) == value


@given(gen.naive_items())
def test_a_naive_entry_round_trips(value: NaiveItem) -> None:
    assert parse_yaml(NaiveItem, dump_yaml(value)) == value


def test_the_example_reads_its_functional_by_name_and_level() -> None:
    mean = spec()
    assert (mean.kind, mean.tau) == ("mean", None)
    quantile = spec(functional={"quantile": 0.05})
    assert (quantile.kind, quantile.tau) == ("quantile", 0.05)
    assert "functional:\n  quantile: 0.05\n" in dump_yaml(quantile)
    probability = spec(functional="probability")
    assert (probability.kind, probability.tau) == ("probability", None)
    assert spec(family=None).family is None


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"horizons": []}, "horizons"),
        ({"horizons": [0, 1]}, "0 is outside 1..10 sessions"),
        ({"horizons": [1, MAX_HORIZON + 1]}, "11 is outside 1..10 sessions"),
        ({"horizons": [3, 2]}, "is not strictly increasing"),
        ({"horizons": [1, 1]}, "is not strictly increasing"),
        ({"horizons": [True, 2]}, "horizons.0"),
        ({"horizons": ["1", "2"]}, "horizons.0"),
        ({"horizons": [1.0, 2.0]}, "horizons.0"),
        ({"functional": {"quantile": 0.0}}, "quantile"),
        ({"functional": {"quantile": 1.0}}, "quantile"),
        ({"functional": "quantile"}, "functional"),
        ({"decision": {"before_close": "0m"}}, "decides at the close"),
        ({"decision": {"before_close": "10"}}, "before_close"),
        ({"family": {"id": "week_ahead", "size": 0}}, "family.size"),
        ({"family": {"id": "week_ahead", "size": True}}, "family.size"),
        ({"family": {"id": "week_ahead", "size": "5"}}, "family.size"),
    ],
)
def test_a_block_that_breaks_a_rule_is_refused_by_name(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        spec(**changes)


def test_a_decision_at_the_close_is_refused_with_a_lead_to_state() -> None:
    with pytest.raises(ValidationError) as refused:
        spec(decision={"before_close": "0s"})
    assert refused.value.remedy == "state a lead above zero, e.g. before_close: 10m"


@pytest.mark.parametrize(("lead", "grid"), [("90s", "1m"), ("7m", "5m"), ("1h", "7m")])
def test_a_decision_off_the_panel_s_slot_grid_is_refused_with_a_lead_to_state(
    lead: str, grid: str
) -> None:
    panel = {"grid": grid, "instruments": ["AAA.XNAS"]}
    with pytest.raises(ValidationError, match=f"before_close: {lead} is not a whole number") as no:
        spec(decision={"before_close": lead}, panel=panel)
    assert no.value.remedy == "state a before_close that is a whole multiple of forecast.panel.grid"
    assert spec(decision={"before_close": "15m"}, panel={**panel, "grid": "5m"}).decision


def test_the_target_is_read_from_an_instrument_the_panel_reads_on_its_slots() -> None:
    panel = {"grid": "1m", "instruments": ["BBB.XNAS"], "daily": ["AAA.XNAS"]}
    with pytest.raises(ValidationError, match="AAA.XNAS is not among panel.instruments") as caught:
        spec(panel=panel)
    assert caught.value.remedy == "add AAA.XNAS to forecast.panel.instruments"


def test_a_panel_that_names_nothing_outside_the_sessions_is_written_as_before_the_key() -> None:
    """Pins, a run's inputs and what a card was measured under digest the dump."""
    panel = {"grid": "1m", "instruments": ["AAA.XNAS"], "daily": [], "signals": []}
    for stated in (panel, {**panel, "extended": []}):
        assert spec(panel=stated).model_dump(mode="json")["panel"] == panel
    named = {**panel, "extended": ["AAA.XNAS"]}
    assert spec(panel=named).model_dump(mode="json")["panel"] == named


@pytest.mark.parametrize(
    ("panel", "message"),
    [
        ({"grid": "0s", "instruments": ["AAA.XNAS"]}, "is no slot"),
        ({"grid": "1m", "instruments": []}, "instruments"),
        ({"grid": "1m", "instruments": ["AAA.XNAS", "AAA.XNAS"]}, "instruments: repeats AAA"),
        ({"grid": "1m", "instruments": ["AAA.XNAS"], "daily": ["X.Y", "X.Y"]}, "daily: repeats"),
        (
            {"grid": "1m", "instruments": ["AAA.XNAS"], "extended": ["AAA.XNAS"] * 2},
            "extended: repeats AAA.XNAS",
        ),
        (
            {"grid": "1m", "instruments": ["AAA.XNAS"], "extended": ["AAA.XNAS", "BBB.XNAS"]},
            "extended: BBB.XNAS is not among panel.instruments",
        ),
        ({"grid": "1m", "instruments": ["AAA.XNAS"], "signals": ["ab", "ab"]}, "signals: repeats"),
        ({"grid": "1m", "instruments": ["AAA.XNAS"], "signals": ["Breadth"]}, "signals"),
    ],
)
def test_a_panel_that_breaks_a_rule_is_refused_by_name(panel: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        spec(panel=panel)


def test_a_panel_may_read_the_target_s_own_daily_bars_beside_its_slots() -> None:
    panel = spec(panel={"grid": "1m", "instruments": ["AAA.XNAS"], "daily": ["AAA.XNAS"]}).panel
    assert panel.daily == ["AAA.XNAS"] and panel.signals == [] and panel.extended == []


def test_the_example_quantity_entry_is_admissible() -> None:
    item = quantity()
    assert item.defaults == {"from": "origin_close"} and item.support == ["binary"]


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"choices": {"side": ["a"]}}, "choices: side is not a declared param"),
        ({"ranges": {"side": [0, 1]}}, "ranges: side is not a declared param"),
        ({"defaults": {"side": 1}}, "defaults: side is not a declared param"),
        ({"support": ["binary", "binary"]}, "support: repeats a support"),
        ({"support": []}, "support"),
        ({"impl": "kanso.criteria.gates.path_event"}, "is outside kanso.forecast.targets"),
        ({"additive": True}, "additive: only a quantity whose span may be through"),
        ({"ranges": {"direction": [0, 1]}}, "ranges.direction: direction is str"),
        (
            {"ranges": {"threshold": [0.1, 0.9]}, "choices": {"threshold": [0.1]}},
            "ranges.threshold: threshold has choices",
        ),
        ({"ranges": {"threshold": [0.9, 0.1]}}, "ranges.threshold: 0.1 is below its low end"),
        ({"ranges": {"threshold": ["1m", "2m"]}}, "ranges.threshold: '1m' is not a number"),
        ({"choices": {"direction": ["down", 1]}}, "choices.direction: 1 is not a str"),
        ({"defaults": {"from": "close"}}, "defaults.from: 'close' is not one of its choices"),
        ({"defaults": {"threshold": True}}, "defaults.threshold: True is not a number"),
        (
            {"defaults": {"threshold": 5.0}},
            r"defaults.threshold: 5.0 is outside its range \[0.001, 0.999\]",
        ),
    ],
)
def test_a_quantity_entry_that_breaks_a_rule_is_refused_by_name(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        quantity(**changes)


@pytest.mark.parametrize(
    ("params", "ranges", "defaults", "message"),
    [
        ({"grid": "duration"}, {"grid": [1, 60]}, {}, "ranges.grid: 1 is not a duration"),
        ({"power": "int"}, {"power": [0.5, 3]}, {}, "ranges.power: 0.5 is not a whole number"),
        ({"gap": "bool"}, {}, {"gap": "yes"}, "defaults.gap: 'yes' is not a bool"),
        ({"name": "signal"}, {}, {"name": 3}, "defaults.name: 3 is not a signal"),
    ],
)
def test_a_parameter_s_range_and_default_are_of_its_type(
    params: dict[str, str], ranges: dict[str, Any], defaults: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        quantity(params=params, choices={}, ranges=ranges, defaults=defaults)


def test_a_default_at_either_end_of_its_range_is_admissible() -> None:
    for end in (0.001, 0.999):
        assert quantity(defaults={"threshold": end}).defaults == {"threshold": end}
    grid = quantity(
        params={"grid": "duration"},
        choices={},
        ranges={"grid": ["1m", "1h"]},
        defaults={"grid": "60s"},
    )
    assert grid.defaults == {"grid": "60s"}
    with pytest.raises(ValidationError, match=r"defaults.grid: '2h' is outside its range"):
        quantity(
            params={"grid": "duration"},
            choices={},
            ranges={"grid": ["1m", "1h"]},
            defaults={"grid": "2h"},
        )


def test_a_quantity_whose_span_may_be_through_may_sum_its_day_values() -> None:
    item = quantity(
        params={"span": "str", "grid": "duration"},
        choices={"span": ["day", "through"]},
        ranges={"grid": ["1s", "1h"]},
        defaults={},
        additive=True,
    )
    assert item.additive and item.ranges["grid"] == ("1s", "1h")


def test_the_example_naive_entry_is_admissible_with_its_defaults() -> None:
    item = naive()
    assert item.quantities == [] and not item.day_only and item.window is None
    windowed = naive(id="trailing_mean_22", reads=["history"], partial_optional=False, window=22)
    assert windowed.window == 22 and windowed.params == {"decay": 0.94}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"functionals": []}, "functionals"),
        ({"functionals": ["mean", "mean"]}, "functionals: repeats mean"),
        ({"supports": ["real", "real"]}, "supports: repeats real"),
        ({"quantities": ["gap", "gap"]}, "quantities: repeats gap"),
        ({"reads": ["history", "history"], "partial_optional": False}, "reads: repeats history"),
        ({"reads": ["future"]}, "reads"),
        ({"functionals": ["probability"]}, "no loss scores a probability of a real or positive"),
        ({"supports": ["real", "binary"]}, "no loss scores a mean of a binary target"),
        ({"reads": ["history"]}, "partial_optional: only a member that reads the partial"),
        ({"reads": ["partial"], "day_only": True}, "day_only and window: only a member"),
        ({"reads": ["partial"], "window": 5}, "day_only and window: only a member"),
        ({"window": 0}, "window"),
        ({"window": True}, "window"),
        ({"impl": "kanso.forecast.targets.ewma"}, "is outside kanso.forecast.naive"),
    ],
)
def test_a_naive_entry_that_breaks_a_rule_is_refused_by_name(
    changes: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValidationError, match=message):
        naive(**changes)


# --- a forecast given --------------------------------------------------------------------


def _relabelled(stored: dict[str, Any]) -> dict[str, Any]:
    """The same numbers under the other label, and nothing else changed."""
    return {**stored, "certified": stored["unproven"], "unproven": stored["certified"]}


SEAL = {"start": "2023-09-01", "end": "2023-09-28", "sessions": 19, "since": 16}
ISSUED_BROKEN: list[tuple[str, Callable[[dict[str, Any]], dict[str, Any]], str]] = [
    ("both labels", lambda s: {**s, "certified": _numbers(s), "unproven": _numbers(s)}, "not both"),
    ("no label", lambda s: {**s, "certified": None, "unproven": None}, "not both"),
    ("no number", lambda s: {**s, _label(s): []}, "horizons"),
    ("a horizon twice", lambda s: {**s, _label(s): [*_numbers(s), _numbers(s)[-1]]}, "horizons"),
    ("the other label", _relabelled, "why"),
]
"""Each way to break a forecast whatever its label was, and the refusal's words."""
CERTIFIED_BROKEN: list[tuple[str, dict[str, Any], str]] = [
    ("a reason", {"why": ["no certificate of these bytes"]}, "why"),
    ("a seal", {"sealed": SEAL}, "sealed"),
    ("no certificate", {"certificate": None}, "certificate"),
]


def _label(stored: dict[str, Any]) -> str:
    return "unproven" if stored["certified"] is None else "certified"


def _numbers(stored: dict[str, Any]) -> list[dict[str, Any]]:
    return list(stored[_label(stored)])


@given(gen.issued_forecasts())
def test_a_forecast_s_numbers_sit_under_certified_only_on_an_unqualified_pass(
    value: IssuedForecast,
) -> None:
    """Whatever the forecast: never under both labels or neither, never without a number, never
    under `unproven` with no reason, and under `certified` with a reason, with a window withheld,
    without a certificate or on a fail, refused each time."""
    stored = value.model_dump(mode="json")
    for what, broken, said in ISSUED_BROKEN:
        with pytest.raises(ValidationError, match=said):
            IssuedForecast.model_validate(broken(stored))
            pytest.fail(f"{what} was admitted")
    if value.certified is None:
        with pytest.raises(ValidationError, match="why"):
            IssuedForecast.model_validate({**stored, "why": []})
        return
    failed = {**stored["certificate"], "verdict": "fail"}
    for what, change, said in [
        *CERTIFIED_BROKEN,
        ("a fail", {"certificate": failed}, "certificate"),
    ]:
        with pytest.raises(ValidationError, match=said):
            IssuedForecast.model_validate({**stored, **change})
            pytest.fail(f"{what} was admitted")


def test_a_forecast_given_holds_finite_numbers_alone() -> None:
    horizon = {
        "h": 1,
        "session": "2023-10-23",
        "opens_at": "2023-10-23T13:30:00Z",
        "closes_at": "2023-10-23T20:00:00Z",
        "value": 0.5,
        "naive": "ewma",
    }
    assert IssuedHorizon.model_validate(horizon).naive_value is None
    for change in ({"value": float("nan")}, {"value": None}, {"naive_value": float("inf")}):
        with pytest.raises(ValidationError, match="value"):
            IssuedHorizon.model_validate({**horizon, **change})
