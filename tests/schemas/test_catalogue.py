"""The construct catalogue and the criteria toolbox."""

from __future__ import annotations

from typing import Any

import pytest

from kanso.errors import ValidationError
from kanso.schemas import ConstructItem, CriteriaItem, parse_bound

CONSTRUCT: dict[str, Any] = {
    "id": "filter",
    "description": "conditioning rule that gates a host's entries",
    "needs_host": "sleeve",
    "objective_mode": "relative",
    "params": {"scope": ["time", "instrument"]},
    "runnable": True,
    "impl": "kanso.classify.constructs.filter",
}

GATE: dict[str, Any] = {
    "id": "embargoed_window",
    "kind": "gate",
    "stage": "cert",
    "required": True,
    "meaningful_when": "informative once a certification window exists",
    "params": {"min_fraction": "float", "length": "duration"},
    "ranges": {"min_fraction": [0.0, 1.0], "length": ["1 * horizon", "100 * horizon"]},
    "impl": "kanso.criteria.gates.embargoed_window",
}

OBJECTIVE: dict[str, Any] = {
    "id": "wf_sharpe_net",
    "kind": "objective",
    "applies": {"objective_mode": "absolute", "horizon": {"min": "1d"}},
    "priority": 20,
    "params": {"min_delta": "float", "k_se": "float"},
    "ranges": {"min_delta": [0.0, 1000.0], "k_se": [0.5, 3.0]},
    "impl": "kanso.criteria.objectives.wf_sharpe_net",
}


def test_a_construct_validates() -> None:
    item = ConstructItem.model_validate(CONSTRUCT)
    assert item.needs_host == "sleeve"
    assert item.runnable


def test_a_hostless_construct_is_absolute() -> None:
    with pytest.raises(ValidationError, match="nothing to be relative to"):
        ConstructItem.model_validate({**CONSTRUCT, "needs_host": "none"})


def test_a_construct_impl_is_a_dotted_path() -> None:
    with pytest.raises(ValidationError, match="impl"):
        ConstructItem.model_validate({**CONSTRUCT, "impl": "filter"})


def test_a_gate_validates() -> None:
    item = CriteriaItem.model_validate(GATE)
    assert item.stage == "cert"
    assert item.required


def test_an_objective_validates() -> None:
    item = CriteriaItem.model_validate(OBJECTIVE)
    assert item.priority == 20
    assert item.applies is not None
    assert item.applies.horizon is not None
    assert item.applies.horizon.min == "1d"


def test_a_gate_declares_a_stage_and_says_when_it_is_informative() -> None:
    with pytest.raises(ValidationError, match="stage"):
        CriteriaItem.model_validate({**GATE, "stage": None})
    with pytest.raises(ValidationError, match="meaningful_when"):
        CriteriaItem.model_validate({**GATE, "meaningful_when": None})


def test_a_gate_carries_no_applicability() -> None:
    with pytest.raises(ValidationError, match="applies"):
        CriteriaItem.model_validate({**GATE, "applies": {"objective_mode": "absolute"}})
    with pytest.raises(ValidationError, match="priority"):
        CriteriaItem.model_validate({**GATE, "priority": 1})


def test_an_objective_is_not_staged_and_is_not_required() -> None:
    with pytest.raises(ValidationError, match="stage"):
        CriteriaItem.model_validate({**OBJECTIVE, "stage": "cert"})
    with pytest.raises(ValidationError, match="required"):
        CriteriaItem.model_validate({**OBJECTIVE, "required": True})
    with pytest.raises(ValidationError, match="only a gate corrects for a search"):
        CriteriaItem.model_validate({**OBJECTIVE, "deflates": ["net_edge_bps"]})
    assert CriteriaItem.model_validate({**GATE, "deflates": ["net_edge_bps"]}).deflates == [
        "net_edge_bps"
    ]


def test_only_a_card_or_cert_gate_guards_an_objective_and_only_a_gate_names_params_together() -> (
    None
):
    card = {**GATE, "id": "edge_per_trade", "stage": "card", "required": False}
    guarded = CriteriaItem.model_validate(
        {**card, "required_for": ["wf_contribution_bps"], "together": True}
    )
    assert guarded.required_for == ["wf_contribution_bps"]
    assert guarded.together
    cert = CriteriaItem.model_validate(
        {**GATE, "stage": "cert", "required_for": ["wf_sharpe_net"], "together": True}
    )
    assert (cert.stage, cert.required_for) == ("cert", ["wf_sharpe_net"])
    with pytest.raises(ValidationError, match="declares its parameters together"):
        CriteriaItem.model_validate({**GATE, "stage": "cert", "required_for": ["wf_sharpe_net"]})
    for stage in ("paper", "live"):
        with pytest.raises(ValidationError, match="only a card or a cert gate guards an objective"):
            CriteriaItem.model_validate(
                {**GATE, "stage": stage, "required_for": ["wf_contribution_bps"], "together": True}
            )
    with pytest.raises(ValidationError, match="declares its parameters together"):
        CriteriaItem.model_validate({**card, "required_for": ["wf_contribution_bps"]})
    with pytest.raises(ValidationError, match="only a gate guards an objective"):
        CriteriaItem.model_validate({**OBJECTIVE, "required_for": ["wf_contribution_bps"]})
    with pytest.raises(ValidationError, match="only a gate's parameters are named together"):
        CriteriaItem.model_validate({**OBJECTIVE, "together": True})


def test_parameters_for_forecasts_alone_are_a_gate_s_that_judges_both() -> None:
    """`forecast_params` names declared parameters of a gate offered to forecasts beside trading
    hypotheses: a gate for forecasts alone takes them all, one for trading none, and an objective
    has none to set apart."""
    both = {**GATE, "forecasts": "also", "stage": "cert"}
    named = sorted(CriteriaItem.model_validate(both).params)[:1]
    assert named, "the fixture declares a parameter to set apart"
    assert CriteriaItem.model_validate({**both, "forecast_params": named}).forecast_params == named
    assert CriteriaItem.model_validate(both).forecast_params is None
    with pytest.raises(ValidationError, match="forecast_params: nothing is not a declared param"):
        CriteriaItem.model_validate({**both, "forecast_params": ["nothing"]})
    for claim in ({"forecasts": "only"}, {}):
        with pytest.raises(ValidationError, match="only a gate offered to forecasts beside"):
            CriteriaItem.model_validate(
                {**GATE, "stage": "cert", **claim, "forecast_params": named}
            )
    with pytest.raises(ValidationError, match="only a gate has parameters for forecasts alone"):
        CriteriaItem.model_validate({**OBJECTIVE, "forecast_params": ["min_delta"]})


def test_only_a_cert_gate_reads_the_research_window_before_the_certification_window() -> None:
    """`reads: research` is a claim about what certification may judge before it reads the
    certification window, so only a cert gate makes it; a card gate reads the research window
    already, a paper or live gate a stage, and an objective is measured on any window."""
    assert CriteriaItem.model_validate({**GATE, "reads": "research"}).reads == "research"
    assert CriteriaItem.model_validate(GATE).reads is None
    for stage in ("card", "paper", "live"):
        with pytest.raises(ValidationError, match="only a cert gate is judged before"):
            CriteriaItem.model_validate({**GATE, "stage": stage, "reads": "research"})
    with pytest.raises(ValidationError, match="only a gate judges a window"):
        CriteriaItem.model_validate({**OBJECTIVE, "reads": "research"})
    with pytest.raises(ValidationError, match="reads"):
        CriteriaItem.model_validate({**GATE, "reads": "certification"})


def test_only_a_card_or_cert_gate_claims_to_judge_a_sleeve_book() -> None:
    """`books: true` is a claim about what a gate reads of the subject, so a card or cert gate
    makes it; a paper or live gate judges a stage, which runs no book, and an objective
    measures one rather than judging it."""
    assert CriteriaItem.model_validate({**GATE, "books": True}).books is True
    assert CriteriaItem.model_validate({**GATE, "stage": "card", "books": True}).books is True
    for stage in ("paper", "live"):
        with pytest.raises(ValidationError, match="only a card or a cert gate judges a sleeve"):
            CriteriaItem.model_validate({**GATE, "stage": stage, "books": True})
    with pytest.raises(ValidationError, match="only a gate judges a sleeve book"):
        CriteriaItem.model_validate({**OBJECTIVE, "books": True})


def test_an_objective_declares_applicability_and_priority() -> None:
    with pytest.raises(ValidationError, match="applies"):
        CriteriaItem.model_validate({**OBJECTIVE, "applies": None})
    with pytest.raises(ValidationError, match="priority"):
        CriteriaItem.model_validate({**OBJECTIVE, "priority": None})


def test_a_range_belongs_to_a_declared_param() -> None:
    with pytest.raises(ValidationError, match="not a declared param"):
        CriteriaItem.model_validate({**GATE, "ranges": {**GATE["ranges"], "other": [0, 1]}})


def test_a_numeric_param_needs_a_range() -> None:
    with pytest.raises(ValidationError, match="needs a range"):
        CriteriaItem.model_validate({**GATE, "ranges": {"min_fraction": [0.0, 1.0]}})


def test_a_boolean_param_needs_none() -> None:
    item = CriteriaItem.model_validate({**GATE, "params": {"strict": "bool"}, "ranges": {}})
    assert item.params == {"strict": "bool"}


@pytest.mark.parametrize("kind", ["instrument", "str", "bool"])
def test_a_range_on_a_param_that_is_not_a_number_is_refused(kind: str) -> None:
    """Refused here, where `check_params` would otherwise fail to read a value as a number."""
    with pytest.raises(ValidationError, match=f"leg is {kind}; only a numeric param has a range"):
        CriteriaItem.model_validate({**GATE, "params": {"leg": kind}, "ranges": {"leg": [0, 1]}})


def test_an_instrument_param_needs_none() -> None:
    item = CriteriaItem.model_validate({**GATE, "params": {"leg": "instrument"}, "ranges": {}})
    assert item.params == {"leg": "instrument"}


def test_a_gate_may_have_no_params_at_all() -> None:
    item = CriteriaItem.model_validate({**GATE, "params": {}, "ranges": {}})
    assert item.ranges == {}


def test_bounds_are_ordered() -> None:
    with pytest.raises(ValidationError, match="below lower bound"):
        CriteriaItem.model_validate({**GATE, "ranges": {**GATE["ranges"], "min_fraction": [1, 0]}})
    with pytest.raises(ValidationError, match="below lower bound"):
        CriteriaItem.model_validate(
            {**GATE, "ranges": {**GATE["ranges"], "length": ["10 * horizon", "1 * horizon"]}}
        )


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (0.5, (0.5, None)),
        (10, (10.0, None)),
        ("1d", (86400.0, "seconds")),
        ("2 * horizon", (2.0, "horizon")),
        ("0.5 * resolution", (0.5, "resolution")),
        ("100 * history_days", (100.0, "history_days")),
        ("1 * folds", (1.0, "folds")),
    ],
)
def test_the_bound_grammar(bound: float | str, expected: tuple[float, str | None]) -> None:
    assert parse_bound(bound) == expected


@pytest.mark.parametrize("bound", ["horizon", "2 * lookback", "2x horizon", "", "1.5.2", True])
def test_a_bound_outside_the_grammar_is_refused(bound: float | str) -> None:
    with pytest.raises(ValidationError, match="range bound"):
        parse_bound(bound, "ranges.length")


def test_applicability_bounds_are_ordered() -> None:
    with pytest.raises(ValidationError, match="not above min"):
        CriteriaItem.model_validate(
            {**OBJECTIVE, "applies": {"horizon": {"min": "1d", "max": "1h"}}}
        )
    with pytest.raises(ValidationError, match="not above min"):
        CriteriaItem.model_validate(
            {**OBJECTIVE, "applies": {"universe_size": {"min": 10, "max": 2}}}
        )


def test_every_applicability_clause_is_accepted() -> None:
    applies = {
        "mechanism": ["momentum", "carry"],
        "objective_mode": "absolute",
        "horizon": {"min": "1d", "max": "30d"},
        "resolution": {"max": "1h"},
        "universe_size": {"min": 1, "max": 500},
        "data_requirements": ["bar"],
        "history_days": {"min": 250},
    }
    item = CriteriaItem.model_validate({**OBJECTIVE, "applies": applies})
    assert item.applies is not None
    assert item.applies.universe_size is not None
    assert item.applies.universe_size.max == 500


def test_an_unknown_applicability_clause_is_refused() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        CriteriaItem.model_validate({**OBJECTIVE, "applies": {"sector": ["tech"]}})


def test_a_construct_evaluates_a_backtest_unless_it_states_a_forecast() -> None:
    """Every construct but the forecast is carded on a backtest, so that is what one states by
    saying nothing; a forecast attaches to no host, since the naive it is scored against is
    already inside its score."""
    assert ConstructItem.model_validate(CONSTRUCT).evaluates == "backtest"
    hostless = {**CONSTRUCT, "needs_host": "none", "objective_mode": "absolute"}
    assert ConstructItem.model_validate({**hostless, "evaluates": "forecast"}).evaluates == (
        "forecast"
    )
    with pytest.raises(ValidationError, match="a forecast attaches to no host"):
        ConstructItem.model_validate({**CONSTRUCT, "evaluates": "forecast"})
    with pytest.raises(ValidationError, match="evaluates"):
        ConstructItem.model_validate({**hostless, "evaluates": "replay"})


def test_only_a_card_or_cert_gate_claims_to_judge_a_forecast() -> None:
    """`forecasts` is a claim about what a gate reads of the subject: a card or cert gate makes
    it, beside trading hypotheses or alone; a paper or live gate judges a stage, which runs no
    forecast; an objective that scores one states the functional instead; and a gate offered
    to forecasts alone judges no sleeve book."""
    for claim in ("also", "only"):
        assert CriteriaItem.model_validate({**GATE, "forecasts": claim}).forecasts == claim
        card = CriteriaItem.model_validate({**GATE, "stage": "card", "forecasts": claim})
        assert card.forecasts == claim
    assert CriteriaItem.model_validate(GATE).forecasts is None
    for stage in ("paper", "live"):
        with pytest.raises(ValidationError, match="only a card or a cert gate judges a forecast"):
            CriteriaItem.model_validate({**GATE, "stage": stage, "forecasts": "also"})
    with pytest.raises(ValidationError, match="only a gate is offered to forecasts"):
        CriteriaItem.model_validate({**OBJECTIVE, "forecasts": "only"})
    with pytest.raises(ValidationError, match="judges no sleeve book"):
        CriteriaItem.model_validate({**GATE, "forecasts": "only", "books": True})
    both = CriteriaItem.model_validate({**GATE, "forecasts": "also", "books": True})
    assert both.forecasts == "also" and both.books is True
    with pytest.raises(ValidationError, match="forecasts"):
        CriteriaItem.model_validate({**GATE, "forecasts": "always"})


def test_a_skill_objective_states_its_functional_and_the_supports_that_narrow_it() -> None:
    """An objective that scores forecasts states the functionals it scores, and may narrow them
    to the supports its loss scores; a support stated with no functional narrows nothing, and
    an empty list states nothing."""
    applies = {"objective_mode": "absolute", "functional": ["mean"], "support": ["positive"]}
    item = CriteriaItem.model_validate({**OBJECTIVE, "applies": applies})
    assert item.applies is not None
    assert item.applies.functional == ["mean"] and item.applies.support == ["positive"]
    alone = CriteriaItem.model_validate({**OBJECTIVE, "applies": {"functional": ["quantile"]}})
    assert alone.applies is not None and alone.applies.support is None
    assert CriteriaItem.model_validate(OBJECTIVE).applies.functional is None  # type: ignore[union-attr]
    with pytest.raises(ValidationError, match="stated beside functional"):
        CriteriaItem.model_validate({**OBJECTIVE, "applies": {"support": ["real"]}})
    for empty in ({"functional": []}, {"functional": ["mean"], "support": []}):
        with pytest.raises(ValidationError, match="at least 1"):
            CriteriaItem.model_validate({**OBJECTIVE, "applies": empty})
    with pytest.raises(ValidationError, match="functional"):
        CriteriaItem.model_validate({**OBJECTIVE, "applies": {"functional": ["median"]}})
    with pytest.raises(ValidationError, match="support"):
        CriteriaItem.model_validate(
            {**OBJECTIVE, "applies": {"functional": ["mean"], "support": ["imaginary"]}}
        )
