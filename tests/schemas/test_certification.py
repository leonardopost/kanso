"""The certification plan and the certificate."""

from __future__ import annotations

from datetime import UTC, datetime
from math import inf, nan
from typing import Any

import pytest

from kanso.errors import ValidationError
from kanso.schemas import (
    Certificate,
    CertificationPlan,
    ForecastReport,
    Holdout,
    resolve_venue_model,
)

SHA = "b" * 64
PIN = "c" * 64
NOW = datetime(2026, 1, 1, tzinfo=UTC)

PLAN: dict[str, Any] = {
    "schema": 1,
    "hyp_id": "demo_mr",
    "plan_version": 1,
    "planned_at": NOW,
    "planned_by": "some-frontier-model",
    "inputs": {
        "hypothesis_sha": SHA,
        "construct": {"id": "sleeve"},
        "data_availability": {"types": ["bar"], "spans": {}},
        "n_trials": 30,
    },
    "gates": [
        {
            "id": "embargoed_window",
            "stage": "cert",
            "params": {"min_fraction": 0.5},
            "rationale": "r",
        },
        {"id": "bootstrap", "stage": "cert", "params": {"n": 400}, "rationale": "r"},
    ],
    "excluded": [{"id": "capacity_vs_adv", "reason": "no volume"}],
}

CERT: dict[str, Any] = {
    "schema": 1,
    "hyp_id": "demo_mr",
    "strategy_sha": SHA,
    "hypothesis_sha": PIN,
    "nautilus_version": "1.231.0",
    "venue_model": resolve_venue_model("XNAS", max_leverage=1.0),
    "snapshot_id": "s1",
    "criteria_version": "0.1.0",
    "plan_version": 2,
    "construct": {"id": "sleeve"},
    "objective": {"id": "wf_sharpe_net", "value": 1.2, "se": 0.3},
    "gates": [
        {"id": "embargoed_window", "stage": "cert", "params": {}, "evidence": {}, "pass": True},
    ],
    "n_trials": 30,
    "verdict": "pass",
    "created_at": NOW,
}


def test_a_plan_holds_cert_gates() -> None:
    plan = CertificationPlan.model_validate(PLAN)
    assert [g.id for g in plan.stage_gates("cert")] == ["embargoed_window", "bootstrap"]
    assert plan.inputs.construct.id == "sleeve"


def test_a_plan_pinned_with_paper_and_live_gates_still_reads() -> None:
    """A plan pinned before plans held cert gates alone carries its paper and live gates, and
    reads as written; a plan with no cert gate does not."""
    staged = [
        {"id": "paper_forward", "stage": "paper", "params": {}, "rationale": "r"},
        {"id": "live_drift", "stage": "live", "params": {}, "rationale": "r"},
    ]
    plan = CertificationPlan.model_validate({**PLAN, "gates": [*PLAN["gates"], *staged]})
    assert [g.id for g in plan.stage_gates("paper")] == ["paper_forward"]
    assert [g.id for g in plan.stage_gates("live")] == ["live_drift"]
    with pytest.raises(ValidationError) as caught:
        CertificationPlan.model_validate({**PLAN, "gates": staged})
    assert "no cert gate" in caught.value.message


def test_a_plan_names_each_gate_once() -> None:
    with pytest.raises(ValidationError, match="twice"):
        CertificationPlan.model_validate({**PLAN, "gates": [*PLAN["gates"], PLAN["gates"][0]]})


def test_a_gate_is_included_or_excluded_but_not_both() -> None:
    with pytest.raises(ValidationError, match="both included and excluded"):
        CertificationPlan.model_validate({**PLAN, "excluded": [{"id": "bootstrap", "reason": "x"}]})


def test_a_rationale_is_bounded() -> None:
    gates = [{**PLAN["gates"][0], "rationale": "x" * 201}, *PLAN["gates"][1:]]
    with pytest.raises(ValidationError, match="rationale"):
        CertificationPlan.model_validate({**PLAN, "gates": gates})


def test_an_empty_plan_is_refused() -> None:
    with pytest.raises(ValidationError, match="gates"):
        CertificationPlan.model_validate({**PLAN, "gates": []})


def test_the_verdict_follows_the_gates() -> None:
    assert Certificate.model_validate(CERT).verdict == "pass"
    failing = [{**CERT["gates"][0], "pass": False}]
    with pytest.raises(ValidationError) as caught:
        Certificate.model_validate({**CERT, "gates": failing})
    assert "embargoed_window" in caught.value.message
    assert (
        Certificate.model_validate({**CERT, "gates": failing, "verdict": "fail"}).verdict == "fail"
    )


def test_a_skipped_gate_does_not_decide_the_verdict() -> None:
    gates = [
        *CERT["gates"],
        {
            "id": "book_correlation",
            "stage": "cert",
            "params": {},
            "evidence": {},
            "pass": True,
            "skipped": "no deployed book was supplied",
        },
    ]
    assert Certificate.model_validate({**CERT, "gates": gates}).verdict == "pass"


def test_the_file_name_carries_the_plan_and_the_engine() -> None:
    cert = Certificate.model_validate(CERT)
    assert cert.filename() == "bbbbbbb-hccccccc-30-p2-e1.231.0.yaml"
    assert cert.source_filename() == "bbbbbbb.py"


def test_a_span_is_ordered() -> None:
    inputs = {
        **PLAN["inputs"],
        "data_availability": {
            "types": ["bar"],
            "spans": {"bar": {"start": "2025-01-02T00:00:00Z", "end": "2024-01-02T00:00:00Z"}},
        },
    }
    with pytest.raises(ValidationError, match="before start"):
        CertificationPlan.model_validate({**PLAN, "inputs": inputs})


def test_a_certificate_names_each_gate_once() -> None:
    with pytest.raises(ValidationError, match="twice"):
        Certificate.model_validate({**CERT, "gates": [*CERT["gates"], CERT["gates"][0]]})


def test_a_skipped_gate_may_not_be_recorded_as_failing() -> None:
    gate = {**CERT["gates"][0], "pass": False, "skipped": "no data"}
    with pytest.raises(ValidationError, match="skipped gate passes"):
        Certificate.model_validate({**CERT, "gates": [gate], "verdict": "fail"})


def test_the_certified_construct_is_exposed_under_its_own_name() -> None:
    assert Certificate.model_validate(CERT).construct.id == "sleeve"


def test_a_certificate_names_the_hypothesis_pin_in_its_file_name() -> None:
    made = Certificate.model_validate(CERT)
    assert made.hypothesis_sha == PIN
    assert made.filename() == f"{SHA[:7]}-h{PIN[:7]}-30-p2-e1.231.0.yaml"


def test_a_certificate_without_a_pin_keeps_the_older_file_name() -> None:
    """A certificate written before the pin was recorded reads back with none, under its
    own name, so a workspace's older files stay legible and stay immutable."""
    made = Certificate.model_validate({k: v for k, v in CERT.items() if k != "hypothesis_sha"})
    assert made.hypothesis_sha is None
    assert made.filename() == f"{SHA[:7]}-30-p2-e1.231.0.yaml"


NET: dict[str, Any] = {
    "net_per_trade_bp": 3.0,
    "net_se_session": 1.5,
    "net_t": 2.0,
    "sessions_with_trades": 20,
    "trades": 400,
}


def test_a_certificate_carries_its_window_s_net_per_trade() -> None:
    made = Certificate.model_validate({**CERT, "net_per_trade": NET})

    assert made.net_per_trade is not None
    assert made.net_per_trade.net_t == 2.0
    assert Certificate.model_validate(CERT).net_per_trade is None, "older certificates hold none"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"net_t": 2.5}, "not the value over its error"),
        ({"net_t": None}, "not the value over its error"),
        ({"net_se_session": 0.0}, "no error to divide by"),
        ({"net_se_session": None}, "no error to divide by"),
        ({"sessions_with_trades": 1}, "one session closed every trade"),
        ({"sessions_with_trades": 401}, "cannot hold"),
        ({"net_t": nan}, "finite number"),
        ({"net_per_trade_bp": inf}, "finite number"),
        ({"net_se_session": inf}, "finite number"),
        (
            {"net_per_trade_bp": 482.0, "net_se_session": 2.680770188266485e-306, "net_t": 1e308},
            "over 2.680770188266485e-306 is not a finite number",
        ),
    ],
)
def test_a_net_per_trade_whose_numbers_disagree_is_refused(
    change: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValidationError, match=said):
        Certificate.model_validate({**CERT, "net_per_trade": {**NET, **change}})


HOLDOUT: dict[str, Any] = {
    "window_start": "2024-02-19",
    "window_end": "2026-11-13",
    "look": 4,
    "lineage": ["demo_mr", "demo_child"],
}


def test_a_certificate_records_which_look_at_its_window_it_was() -> None:
    made = Certificate.model_validate({**CERT, "holdout": HOLDOUT})

    assert made.holdout is not None
    assert (made.holdout.look, made.holdout.lineage[0]) == (4, "demo_mr")
    assert Certificate.model_validate(CERT).holdout is None, "older certificates hold none"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"window_end": "2024-02-18"}, "window_end: 2024-02-18 is before 2024-02-19"),
        ({"look": 0}, "look"),
        ({"lineage": []}, "lineage"),
        ({"lineage": ["demo_mr", "demo_mr"]}, "names a hypothesis twice"),
        ({"lineage": ["demo_child"]}, "its lineage does not name demo_mr"),
    ],
)
def test_a_hold_out_that_is_no_look_of_this_certificate_is_refused(
    change: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValidationError, match=said):
        Certificate.model_validate({**CERT, "holdout": {**HOLDOUT, **change}})


def test_a_plan_counts_its_forward_looks_and_one_made_before_counts_none() -> None:
    assert CertificationPlan.model_validate(PLAN).inputs.forward_looks == 0
    counted = {**PLAN, "inputs": {**PLAN["inputs"], "forward_looks": 3}}
    assert CertificationPlan.model_validate(counted).inputs.forward_looks == 3
    with pytest.raises(ValidationError, match="forward_looks"):
        CertificationPlan.model_validate(
            {**PLAN, "inputs": {**PLAN["inputs"], "forward_looks": -1}}
        )


def test_a_plan_counts_the_looks_taken_before_it_and_one_made_before_counts_none() -> None:
    assert CertificationPlan.model_validate(PLAN).inputs.looks == 0
    counted = {**PLAN, "inputs": {**PLAN["inputs"], "looks": 3}}
    assert CertificationPlan.model_validate(counted).inputs.looks == 3
    with pytest.raises(ValidationError, match="looks"):
        CertificationPlan.model_validate({**PLAN, "inputs": {**PLAN["inputs"], "looks": -1}})


def test_a_plan_records_what_the_looks_before_it_bound_and_one_made_before_records_nought() -> None:
    assert CertificationPlan.model_validate(PLAN).inputs.looks_bound == 0.0
    counted = {**PLAN, "inputs": {**PLAN["inputs"], "looks": 2, "looks_bound": 0.02}}
    assert CertificationPlan.model_validate(counted).inputs.looks_bound == 0.02
    for outside in (-0.01, 1.01, nan):
        with pytest.raises(ValidationError, match="looks_bound"):
            CertificationPlan.model_validate(
                {**PLAN, "inputs": {**PLAN["inputs"], "looks_bound": outside}}
            )


REPORT: dict[str, Any] = {
    "window_start": "2024-02-19",
    "window_end": "2024-06-28",
    "loss": "qlike",
    "origins": 88,
    "research_origins": 400,
    "skill": 0.12,
    "skill_se": 0.05,
    "research_skill": 0.15,
    "research_se": 0.03,
    "folds": [0.1, 0.14],
    "horizons": [
        {
            "h": 1,
            "skill": 0.12,
            "skill_se": 0.05,
            "naive": "ewma",
            "naive_loss": 0.4,
            "losses": {"ewma": 0.4, "har": None},
        }
    ],
    "test": {
        "p": 0.02,
        "max_p": 0.05,
        "family_size": 1,
        "level": 0.05,
        "min_attainable_p": 0.001,
        "standard_error": 0.06,
        "lags": [4],
        "blocks": [4],
        "seed": "0123456789abcdef",
        "worst": {"kind": "block", "length": 4},
        "entries": [
            {"kind": "lag", "length": 4, "factor": 1.2, "p": 0.01},
            {"kind": "block", "length": 4, "factor": 1.1, "p": 0.02},
        ],
    },
    "size": {"level": 0.05, "passed": 31, "windows": 1000, "inside": False},
    "panel_sha": SHA,
    "reference_sha": PIN,
    "builder": 1,
    "numpy": "2.3.0",
    "python": "3.12.1",
    "platform": "Darwin arm64",
}

FORECAST_CERT: dict[str, Any] = {
    **{name: value for name, value in CERT.items() if name != "venue_model"},
    "construct": {"id": "forecast"},
    "objective": {"id": "skill_qlike", "value": 0.12, "se": 0.05},
    "gates": [
        {
            "id": "holdout_skill",
            "stage": "cert",
            "params": {"max_p": 0.05},
            "evidence": {"p": 0.02, "level": 0.05},
            "pass": True,
        }
    ],
    "holdout": {
        "window_start": "2024-02-19",
        "window_end": "2024-06-28",
        "look": 1,
        "lineage": ["demo_mr"],
        "bound": 0.05,
    },
    "forecast": REPORT,
}


def test_a_forecast_s_certificate_holds_its_report_and_no_venue_model() -> None:
    made = Certificate.model_validate(FORECAST_CERT)

    assert made.venue_model is None and made.forecast is not None
    assert made.forecast.horizons[0].losses == {"ewma": 0.4, "har": None}
    assert made.holdout is not None and made.holdout.bound == 0.05
    assert Certificate.model_validate(CERT).forecast is None
    unread = {
        key: FORECAST_CERT[key] for key in FORECAST_CERT if key not in ("forecast", "holdout")
    }
    assert Certificate.model_validate(unread).forecast is None, "one that read no window"


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"venue_model": CERT["venue_model"]}, "a forecast fills nothing"),
        ({"objective": {"id": "skill_qlike", "value": 0.13, "se": 0.05}}, "not the certificate's"),
        ({"objective": {"id": "skill_qlike", "value": 0.12, "se": 0.06}}, "not the certificate's"),
        ({"holdout": None}, "holdout does not state the window"),
        (
            {"holdout": {**FORECAST_CERT["holdout"], "window_end": "2024-06-27"}},
            "holdout does not state the window",
        ),
        (
            {"gates": [{**FORECAST_CERT["gates"][0], "evidence": {"p": 0.03, "level": 0.05}}]},
            "not the one holdout_skill judged",
        ),
        (
            {"gates": [{**FORECAST_CERT["gates"][0], "evidence": {"p": 0.02, "level": 0.01}}]},
            "not the one holdout_skill judged",
        ),
        (
            {"gates": [{**FORECAST_CERT["gates"][0], "id": "n_forecasts_floor"}]},
            "not the one holdout_skill judged",
        ),
        ({"forecast": None, "net_per_trade": NET}, "charged them under one"),
        (
            {"forecast": None, "period_stops": {"openings": [], "stops": []}},
            "charged them under one",
        ),
    ],
)
def test_a_forecast_s_certificate_that_contradicts_itself_is_refused(
    change: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValidationError, match=said):
        Certificate.model_validate({**FORECAST_CERT, **change})


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ({"window_end": "2024-02-18"}, "window_end: 2024-02-18 is before 2024-02-19"),
        ({"horizons": [REPORT["horizons"][0]] * 2}, "are not strictly increasing"),
        ({"test": {**REPORT["test"], "lags": [4, 8]}}, "test.entries"),
        ({"test": {**REPORT["test"], "blocks": [5]}}, "test.entries"),
        ({"test": {**REPORT["test"], "entries": REPORT["test"]["entries"][::-1]}}, "test.entries"),
        ({"test": {**REPORT["test"], "seed": "0x12"}}, "seed"),
        ({"skill": inf}, "skill"),
        (
            {
                "family": {
                    "id": "rv_family",
                    "size": 3,
                    "members": [{"hyp_id": "demo_mr", "looks": 0}] * 2,
                }
            },
            "names a hypothesis twice",
        ),
    ],
)
def test_a_report_that_contradicts_itself_is_refused(change: dict[str, Any], said: str) -> None:
    with pytest.raises(ValidationError, match=said):
        ForecastReport.model_validate({**REPORT, **change})


def test_a_hold_out_s_bound_is_a_probability() -> None:
    assert Holdout.model_validate(HOLDOUT).bound is None, "a look written before kanso struck it"
    with pytest.raises(ValidationError, match="bound"):
        Holdout.model_validate({**HOLDOUT, "bound": 1.2})
