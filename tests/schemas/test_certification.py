"""The certification plan and the certificate."""

from __future__ import annotations

from datetime import UTC, datetime
from math import inf, nan
from typing import Any

import pytest

from kanso.errors import ValidationError
from kanso.schemas import Certificate, CertificationPlan, resolve_venue_model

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
