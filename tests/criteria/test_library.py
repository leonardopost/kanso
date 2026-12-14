"""The shipped catalogue, its range grammar and the plan invariants it enforces."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest

from kanso import criteria
from kanso.criteria import catalogue, check_params, criteria_version, gates, validate_plan
from kanso.criteria import library as lib
from kanso.criteria.calibration import MIN_ATTAINABLE_P
from kanso.criteria.context import DatasetFacts, TrialFolds
from kanso.criteria.gates import PENDING
from kanso.criteria.library import resolve_bound
from kanso.errors import ValidationError
from kanso.schemas import CertificationPlan, CriteriaItem
from tests.criteria.builders import build_run, context, make_hyp, trade

CACHED = (
    lib._catalogue,
    lib.criteria_version,
    lib._objectives,
    lib._forecast_objectives,
    lib._gates,
)


@pytest.fixture
def elsewhere(tmp_path: Any, monkeypatch: Any) -> Any:
    """A library directory of this test's own, with the shipped one's caches cleared."""
    monkeypatch.setattr(lib, "LIBRARY", tmp_path)
    for cached in CACHED:
        cached.cache_clear()
    yield tmp_path
    for cached in CACHED:
        cached.cache_clear()


def write_item(directory: Any, name: str, body: str) -> None:
    (directory / f"{name}.yaml").write_text(body, encoding="utf-8")


FOLDS = 4

REQUIRED_CERT_GATES = (
    "embargoed_window",
    "publication_lag",
    "research_plateau",
    "walk_forward_consistency",
)
"""The cert gates every plan is held to, all of which this version can run: among them the two
research gates beside the search correction, judged at a stall before the certification window
is read.

A gate the toolbox declares but this version cannot run is exempt from that, and is
neither offered to a planner nor required of a plan. No required gate is in that state
any more; `tests/criteria/test_pending_required.py` is what keeps it that way.
"""

REQUIRED_PAPER_GATES = ("forward_holdout", "paper_forward")
"""The paper gates every plan is held to: no version is marked `promotable` before the forward
window has judged it, and the forward check stands beside `paper_forward`'s band, duration and
risk limits rather than in their place."""

PLAN: dict[str, Any] = {
    "schema": 1,
    "hyp_id": "demo_mr",
    "plan_version": 1,
    "planned_at": "2025-01-02T00:00:00Z",
    "planned_by": "mock",
    "inputs": {
        "hypothesis_sha": "0" * 64,
        "construct": {"id": "sleeve"},
        "data_availability": {"types": ["bar"], "spans": {}},
        "n_trials": 40,
    },
    "gates": [
        {
            "id": "embargoed_window",
            "stage": "cert",
            "params": {"min_fraction": 0.5},
            "rationale": "out of sample",
        },
        {
            "id": "publication_lag",
            "stage": "cert",
            "params": {"tolerance_s": 60.0},
            "rationale": "availability",
        },
        {
            "id": "research_plateau",
            "stage": "cert",
            "params": {"perturb_pct": 10.0, "keep_fraction": 0.0},
            "rationale": "required; the research score survives a move of every parameter",
        },
        {"id": "bootstrap", "stage": "cert", "params": {"n": 1000}, "rationale": "path risk"},
        {
            "id": "deflated_edge",
            "stage": "cert",
            "params": {"min_probability": 0.95},
            "rationale": "forty trials behind a per-trade edge",
        },
        {
            "id": "walk_forward_consistency",
            "stage": "cert",
            "params": {"min_positive_folds": 3},
            "rationale": "recurrence",
        },
        {
            "id": "paper_forward",
            "stage": "paper",
            "params": {"min_duration": "30d", "horizon_mult": 10.0},
            "rationale": "forward evidence",
        },
        {
            "id": "forward_holdout",
            "stage": "paper",
            "params": {"resolve": 1.0, "min_fraction": 0.0},
            "rationale": "the forward window, once it resolves the certified value",
        },
        {"id": "live_drift", "stage": "live", "params": {}, "rationale": "expectation holds"},
    ],
    "excluded": [{"id": "book_correlation", "reason": "it judges nothing in this version"}],
}


def plan(**changes: Any) -> dict[str, Any]:
    """The demo plan with a shallow field replaced."""
    return {**PLAN, **changes}


def without(gate_id: str) -> dict[str, Any]:
    """The demo plan with one gate removed."""
    return plan(gates=[g for g in PLAN["gates"] if g["id"] != gate_id])


def replacing(gate_id: str, **fields: Any) -> dict[str, Any]:
    """The demo plan with one gate's fields changed."""
    return plan(gates=[{**g, **fields} if g["id"] == gate_id else g for g in PLAN["gates"]])


# --- the catalogue ----------------------------------------------------------------


def test_the_catalogue_is_the_shipped_yaml() -> None:
    items = catalogue()
    assert len(items) == 50
    assert all(isinstance(item, CriteriaItem) for item in items.values())
    assert sum(1 for item in items.values() if item.kind == "objective") == 13
    assert sorted(criteria.objectives()) == sorted(
        item.id
        for item in items.values()
        if item.kind == "objective" and item.applies and item.applies.functional is None
    )
    assert sorted(criteria.forecast_objectives()) == [
        "skill_brier",
        "skill_log",
        "skill_pinball",
        "skill_poisson",
        "skill_qlike",
        "skill_squared",
    ]


def test_every_item_tells_the_planner_when_it_is_informative() -> None:
    for item in catalogue().values():
        assert item.meaningful_when
        assert len(item.meaningful_when) <= 200


def test_every_gate_declares_its_stage_and_every_objective_its_priority() -> None:
    for item in catalogue().values():
        if item.kind == "gate":
            assert item.stage in ("card", "cert", "paper", "live")
            assert item.applies is None
        else:
            assert item.priority is not None
            assert item.applies is not None


def test_the_structural_invariants_are_the_only_required_gates() -> None:
    """Including the ones this version cannot yet run — the catalogue is the declaration,
    and what a plan is held to is a separate question `plannable` answers."""
    required = {item.id for item in catalogue().values() if item.required}
    assert required == {
        "strategy_integrity",
        *REQUIRED_CERT_GATES,
        *REQUIRED_PAPER_GATES,
        *criteria.pending_required(),
    }


@pytest.mark.parametrize(
    ("gate_id", "params"),
    [
        ("walk_forward_consistency", {}),
        ("research_plateau", {"perturb_pct": 10.0}),
        ("research_plateau", {"keep_fraction": 0.5}),
        ("research_plateau", {}),
    ],
)
def test_a_research_gate_every_plan_carries_is_carried_with_every_parameter_set(
    gate_id: str, params: dict[str, float]
) -> None:
    """Required and `together`: named bare or with half its rule it would skip, and a skip
    passes. How high its bar sits is still the planner's."""
    item = catalogue()[gate_id]

    assert (item.stage, item.required, item.together, item.reads) == (
        "cert",
        True,
        True,
        "research",
    )
    with pytest.raises(ValidationError, match=rf"gates\.{gate_id}\.\w+: is not set"):
        validate_plan(replacing(gate_id, params=params), make_hyp(), FOLDS)


def test_every_fold_positive_on_a_card_is_a_value_and_never_a_default() -> None:
    """`positive_folds` is the classifier's to name among the constraints, or the operator's in
    `required_constraints`, with its count set; no hypothesis carries it unasked."""
    item = catalogue()["positive_folds"]

    assert (item.stage, item.required, item.together, item.reads) == ("card", False, True, None)
    assert item.required_for is None
    assert lib.check_params(item, {"min_positive_folds": FOLDS}, make_hyp(), FOLDS) == []
    (wide,) = lib.check_params(item, {"min_positive_folds": FOLDS + 1}, make_hyp(), FOLDS)
    assert wide == f"min_positive_folds: {FOLDS + 1} is outside the range [1, {FOLDS}]"
    (bare,) = lib.check_params(item, {}, make_hyp(), FOLDS)
    assert bare.startswith("min_positive_folds: is not set, and positive_folds judges nothing")


def test_a_pinned_card_gate_is_held_to_the_ranges_the_folds_scale_and_nothing_else() -> None:
    """`check_folds` is `check_params` narrowed to what `[research] folds` moves: a value outside
    a range one of whose bounds scales with the folds, and never a type, an undeclared name, a
    range that does not scale or a `together` set left half-stated."""
    counted = catalogue()["positive_folds"]
    edge = catalogue()["edge_per_trade"]
    hyp = make_hyp()

    assert lib.check_folds(counted, {"min_positive_folds": FOLDS}, hyp, FOLDS) == []
    assert lib.check_folds(counted, {"min_positive_folds": FOLDS + 1}, hyp, FOLDS) == [
        f"min_positive_folds: {FOLDS + 1} is outside the range [1, {FOLDS}]"
    ]
    assert lib.check_folds(counted, {"min_positive_folds": "all"}, hyp, FOLDS) == []
    assert lib.check_folds(counted, {"nonesuch": 1}, hyp, FOLDS) == []
    assert lib.check_folds(edge, {"min_bps": 99.0}, hyp, FOLDS) == []
    assert lib.check_params(edge, {"min_bps": 99.0}, hyp, FOLDS)


def test_the_research_gates_are_the_ones_whose_files_say_they_read_research() -> None:
    """Read from the YAML, so no gate id is listed in code: a gate added with `reads: research`
    is judged before the certification window without anyone remembering to add it."""
    declared = {
        path.stem
        for path in lib.LIBRARY.glob("*.yaml")
        if "\nreads: research\n" in path.read_text(encoding="utf-8")
    }

    assert lib.research_gates() == declared
    assert declared == {
        "deflated_contribution",
        "deflated_edge",
        "deflated_sharpe",
        "deflated_skill",
        "overfit_probability",
        "research_plateau",
        "walk_forward_consistency",
    }


def test_every_search_correction_is_judged_on_research_data() -> None:
    """A deflation reads the research window and the trials alone, which is what lets a stall
    spare a best it refuses without reading the certification window."""
    corrections = [item for item in catalogue().values() if item.deflates]

    assert corrections
    assert all(item.reads == "research" for item in corrections)


RESEARCHED = build_run(
    (3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0),
    trades=tuple(trade(date(2024, 1, 1 + day), pnl=pnl) for day, pnl in enumerate((9, -2, 7, 4))),
)
"""A research run that earned, by period and by trade."""

ELSEWHERE = build_run(
    (-7.0, 2.0, -9.0, -1.0, -3.0),
    start=date(2025, 1, 6),
    trades=(trade(date(2025, 1, 6), pnl=-30.0), trade(date(2025, 1, 7), pnl=11.0)),
)
"""An unrelated run on another window: what a certification run would be, if one leaked in."""

RESEARCH_PARAMS: dict[str, dict[str, Any]] = {
    "deflated_sharpe": {"min_dsr": 0.95},
    "deflated_contribution": {"min_probability": 0.95},
    "deflated_edge": {"min_probability": 0.95},
    "deflated_skill": {"min_probability": 0.95},
    "walk_forward_consistency": {"min_positive_folds": 3},
    "overfit_probability": {"half_blocks": 2, "max_pbo": 0.25},
    "research_plateau": {"perturb_pct": 10.0, "keep_fraction": 0.5},
}


def trial_folds(blocks: int) -> TrialFolds:
    """The trials' stored measurements on the subject's grid, as the runner's reader returns
    them: whatever a gate is handed, these are the same rows."""
    return TrialFolds(
        values=((3.0, -1.0, 4.0, 1.0), (1.0, 2.0, 0.0, 1.0), (-2.0, 0.0, 1.0, 0.5)),
        subject=0,
        excluded={"unmeasured": 1},
        periods=8,
    )


@pytest.mark.parametrize(
    "objective",
    [
        {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 0.5}},
        {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}},
        {"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 1.0}},
    ],
)
def test_a_research_gate_reads_nothing_of_the_certification_window(
    objective: dict[str, Any],
) -> None:
    """The YAML's claim, as a test: every gate that says `reads: research` gives the same
    verdict on the same evidence whatever the window, the run, the host and the benchmark it
    is handed are, since what it judges is the research slots and the trials alone."""
    from kanso.criteria import CardRun

    hyp = make_hyp(objective=objective)
    reran: list[dict[str, float]] = []

    def rerun(overrides: dict[str, float]) -> CardRun:
        reran.append(dict(overrides))
        return RESEARCHED

    research = {
        "hyp": hyp,
        "stage": "cert",
        "research_run": RESEARCHED,
        "trial_metrics": (1.0, 2.0, 0.5, 1.5),
        "trials": 4,
        "trial_folds": trial_folds,
        "tunable": {"fast": 10.0},
        "rerun": rerun,
    }
    judged = []
    for gate_id in sorted(lib.research_gates()):
        params = RESEARCH_PARAMS[gate_id]
        own = gates()[gate_id].evaluate(context(RESEARCHED, params=params, **research))
        leaked = gates()[gate_id].evaluate(
            context(
                ELSEWHERE,
                params=params,
                host_run=ELSEWHERE,
                benchmark_run=ELSEWHERE,
                window=ELSEWHERE.window,
                **research,
            )
        )
        assert own == leaked, gate_id
        if own.skipped is None:
            judged.append(gate_id)
    assert {"walk_forward_consistency", "overfit_probability", "research_plateau"} <= set(judged)
    assert len(judged) == 4, "the objective's own correction judged too, and no other"
    assert reran, "the plateau moved the subject"


def test_the_toolbox_reaches_every_stage() -> None:
    stages = {item.stage for item in catalogue().values() if item.kind == "gate"}
    assert stages == {"card", "cert", "paper", "live"}


def test_every_item_resolves_or_is_declared_pending() -> None:
    implemented = set(gates())
    declared = {item.id for item in catalogue().values() if item.kind == "gate"}
    assert declared - implemented == PENDING


def test_the_criteria_version_names_the_package_and_the_toolbox() -> None:
    version = criteria_version()
    package, _, digest = version.partition("+")
    assert package and len(digest) == 12
    assert criteria_version() == version


# --- the range grammar ------------------------------------------------------------


@pytest.mark.parametrize(
    ("bound", "expected"),
    [
        (3.0, 3.0),
        ("1d", 86_400.0),
        ("2 * horizon", 3_600.0),
        ("1 * resolution", 60.0),
        ("1 * history_days", 366.0),
        ("1 * folds", 4.0),
        ("0.5 * folds", 2.0),
    ],
)
def test_a_bound_is_resolved_on_the_hypothesis_own_scale(bound: Any, expected: float) -> None:
    assert resolve_bound(bound, make_hyp(), FOLDS) == pytest.approx(expected)


def test_a_fold_bound_follows_the_workspace_fold_count() -> None:
    item = catalogue()["walk_forward_consistency"]
    assert check_params(item, {"min_positive_folds": 6}, make_hyp(), 8) == []
    assert check_params(item, {"min_positive_folds": 6}, make_hyp(), 4) != []


def test_a_duration_parameter_is_measured_in_seconds() -> None:
    item = catalogue()["paper_forward"]
    assert check_params(item, {"min_duration": "30d", "horizon_mult": 1}, make_hyp(), FOLDS) == []
    (problem,) = check_params(item, {"min_duration": "400d", "horizon_mult": 1}, make_hyp(), FOLDS)
    assert "outside the range" in problem


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"nonsense": 1}, "declares no such parameter"),
        ({"n": 1.5}, "is not a int"),
        ({"n": 1}, "outside the range"),
    ],
)
def test_a_parameter_that_does_not_fit_is_named(params: Any, message: str) -> None:
    (problem,) = check_params(catalogue()["bootstrap"], params, make_hyp(), FOLDS)
    assert message in problem


def test_an_instrument_parameter_names_one_of_the_universe_s_own_ids() -> None:
    item = CriteriaItem.model_validate(
        {
            "id": "example",
            "kind": "gate",
            "stage": "card",
            "meaningful_when": "an example with a parameter that names a leg",
            "params": {"leg": "instrument"},
            "ranges": {},
            "impl": "kanso.criteria.gates.example",
        }
    )
    hyp = make_hyp(universe=["DEMO", "OTHER"])
    assert check_params(item, {"leg": "OTHER"}, hyp, FOLDS) == []
    (problem,) = check_params(item, {"leg": "ELSEWHERE"}, hyp, FOLDS)
    assert problem == "leg: 'ELSEWHERE' is not in the universe (DEMO, OTHER)"
    (problem,) = check_params(item, {"leg": 7}, hyp, FOLDS)
    assert problem == "leg: 7 is not a instrument"


@pytest.mark.parametrize(
    ("params", "problems"),
    [
        ({"session": "09:30-16:00", "tz": "America/New_York"}, []),
        ({"session": "00:00-24:00", "tz": "UTC"}, []),
        (
            {"session": "9:30-16:00", "tz": "America/New_York"},
            ["session: '9:30-16:00' is not a span of clock times on one day, HH:MM-HH:MM"],
        ),
        (
            {"session": "16:00-09:30", "tz": "America/New_York"},
            ["session: '16:00-09:30' is not a span of clock times on one day, HH:MM-HH:MM"],
        ),
        (
            {"session": "09:30-16:00", "tz": "America/Gotham"},
            ["tz: 'America/Gotham' is not a time zone this host knows"],
        ),
        (
            {"session": 930, "tz": "../etc/passwd"},
            [
                "session: 930 is not a span of clock times on one day, HH:MM-HH:MM",
                "tz: '../etc/passwd' is not a time zone this host knows",
            ],
        ),
    ],
)
def test_a_session_and_its_zone_are_refused_unless_they_read_as_one(
    params: Any, problems: list[str]
) -> None:
    """A session a gate cannot read is refused where the parameters are checked — at
    `hyp validate` for a hypothesis's own constraints — and never reaches a card."""
    assert check_params(catalogue()["trading_hours"], params, make_hyp(), FOLDS) == problems


def test_a_parameter_without_a_range_is_only_type_checked() -> None:
    item = CriteriaItem.model_validate(
        {
            "id": "example",
            "kind": "gate",
            "stage": "cert",
            "meaningful_when": "an example with a free-form parameter",
            "params": {"label": "str", "on": "bool"},
            "ranges": {},
            "impl": "kanso.criteria.gates.example",
        }
    )
    assert check_params(item, {"label": "x", "on": True}, make_hyp(), FOLDS) == []
    assert check_params(item, {"label": 1, "on": "yes"}, make_hyp(), FOLDS) != []


# --- plan validation --------------------------------------------------------------


def test_a_valid_plan_is_accepted() -> None:
    validate_plan(PLAN, make_hyp(), FOLDS)
    validate_plan(CertificationPlan.model_validate(PLAN), make_hyp(), FOLDS)


@pytest.mark.parametrize("where", ["gates", "excluded"])
def test_a_pinned_plan_naming_a_retired_gate_is_read_as_not_naming_it(where: str) -> None:
    """Every plan pinned before `parity_replay` left the toolbox names it. It is read as not
    named, so the plan is held to the rest of the toolbox and never refused for it, while a
    planner's answer naming it is refused as naming no gate."""
    retired = {"id": "parity_replay", "stage": "cert", "params": {"ts_ns": 0}, "rationale": "x"}
    entry = retired if where == "gates" else {"id": "parity_replay", "reason": "x"}
    pinned = {**PLAN, where: [*PLAN[where], entry]}

    validate_plan(pinned, make_hyp(), FOLDS)
    model = CertificationPlan.model_validate(pinned)
    assert lib.pinned_complaints(model, make_hyp(), FOLDS, 1) == []
    assert lib.plan_complaints(model.gates, model.excluded, make_hyp(), FOLDS, 1) == [
        f"{where}.parity_replay: is not a gate in the toolbox"
    ]
    assert lib.RETIRED.isdisjoint(lib.catalogue())


@pytest.mark.parametrize("gate_id", [*REQUIRED_CERT_GATES, *REQUIRED_PAPER_GATES])
def test_a_plan_missing_a_required_gate_is_refused(gate_id: str) -> None:
    with pytest.raises(ValidationError, match=f"{gate_id} is a structural invariant"):
        validate_plan(without(gate_id), make_hyp(), FOLDS)


@pytest.mark.parametrize("missing", ["resolve", "min_fraction"])
def test_the_forward_check_is_planned_with_both_its_parameters(missing: str) -> None:
    """Judged-once and the bar mean nothing apart, and a gate given half its rule skips."""
    item = catalogue()["forward_holdout"]
    half = {name: 1.0 for name in ("resolve", "min_fraction") if name != missing}

    assert (item.stage, item.required, item.together) == ("paper", True, True)
    with pytest.raises(ValidationError, match=rf"gates.forward_holdout.{missing}: is not set"):
        validate_plan(replacing("forward_holdout", params=half), make_hyp(), FOLDS)


@pytest.mark.parametrize(
    ("params", "missing"),
    [
        ({}, ["horizon_mult", "min_duration"]),
        ({"min_duration": "30d"}, ["horizon_mult"]),
        ({"horizon_mult": 10.0}, ["min_duration"]),
    ],
)
def test_paper_forward_is_planned_with_both_its_parameters(
    params: dict[str, Any], missing: list[str]
) -> None:
    """`paper_forward` skips unless both are set, and a skip passes: named without them, it
    would leave the forward check the only paper gate that judges, and a version would be
    `promotable` on the forward window alone — no band, no duration, no drawdown read."""
    item = catalogue()["paper_forward"]
    bare = replacing("paper_forward", params=params)

    assert (item.stage, item.required, item.together) == ("paper", True, True)
    for name in missing:
        with pytest.raises(ValidationError, match=rf"gates.paper_forward.{name}: is not set"):
            validate_plan(bare, make_hyp(), FOLDS)
    shortfall = lib.stage_shortfall(
        "paper", CertificationPlan.model_validate(bare).gates, make_hyp(), FOLDS
    )
    assert sorted(problem.split(":")[0] for problem in shortfall) == [
        f"names paper_forward, but {name}" for name in missing
    ]
    assert all("yours" not in problem for problem in shortfall), "the monitor's, not the planner's"


def test_a_stage_s_shortfall_is_its_required_gates_alone() -> None:
    """What the monitor holds a pinned plan to: the paper stage's required gates, with every
    parameter inside its range — and not another stage's, however short of it the plan is."""
    hyp = make_hyp()
    gates = PLAN["gates"]
    absent = [gate for gate in gates if gate["id"] not in ("forward_holdout", "publication_lag")]
    loose = [
        {**gate, "params": {"resolve": 9.0}} if gate["id"] == "forward_holdout" else gate
        for gate in gates
    ]

    def short(listed: list[dict[str, Any]], stage: str = "paper") -> list[str]:
        return lib.stage_shortfall(
            stage, CertificationPlan.model_validate(plan(gates=listed)).gates, hyp, FOLDS
        )

    assert short(gates) == [] and short(gates, "live") == []
    assert short(absent) == ["lacks forward_holdout"]
    assert short(absent, "cert") == ["lacks publication_lag"]
    problems = short(loose)
    assert [problem.split(":")[0] for problem in problems] == [
        "names forward_holdout, but min_fraction",
        "names forward_holdout, but resolve",
    ]
    assert "outside the range [1, 3]" in problems[1]


def test_a_cost_scenario_on_a_dated_hypothesis_states_its_width() -> None:
    """A scenario's parameters are numbers and carry no table; one that leaves `fixed_bps`
    out, or states it at zero, re-prices every fill at no spread, so on a hypothesis charged a
    dated spread it is refused, by `cert plan` and `cert run` alike, and one that states a
    width above zero is admitted."""
    row = {"pre": 9.0, "open": 4.0, "rth": 1.0, "post": 9.0, "n_sessions": 5, "n_open": 25}
    hyp = make_hyp(
        costs={
            "spread": "dated",
            "dated": [{"instrument": "DEMO", "from": "2023-01-01", **row}],
        }
    )
    scenario = {
        "id": "cost_scenario",
        "stage": "cert",
        "params": {"commission_bps": 2.0},
        "rationale": "another account",
    }
    unpriced = plan(gates=[*PLAN["gates"], scenario])
    free = plan(gates=[*PLAN["gates"], {**scenario, "params": {"fixed_bps": 0.0}}])
    priced = plan(gates=[*PLAN["gates"], {**scenario, "params": {"fixed_bps": 10.0}}])

    with pytest.raises(
        ValidationError, match=r"gates.cost_scenario.fixed_bps: is not set"
    ) as refused:
        validate_plan(unpriced, hyp, FOLDS)
    assert "yours" not in refused.value.message, "the width is the planner's, not the reader's"
    with pytest.raises(ValidationError, match=r"gates.cost_scenario.fixed_bps: is 0.0"):
        validate_plan(free, hyp, FOLDS)
    validate_plan(priced, hyp, FOLDS)
    validate_plan(unpriced, make_hyp(), FOLDS)
    for scenario_plan in (unpriced, free):
        model = CertificationPlan.model_validate(scenario_plan)
        (said,) = lib.plan_complaints(model.gates, model.excluded, hyp, FOLDS, 40)
        assert said.endswith("; the width is yours, above zero and inside its range"), (
            "the planner chose it"
        )
        assert "yours" not in lib.as_pinned(said), "a pinned plan's reader did not"
        assert "fixed_bps above zero re-prices every fill" in lib.as_pinned(said)


def test_a_card_stage_gate_is_not_required_of_a_plan() -> None:
    assert "strategy_integrity" not in {g["id"] for g in PLAN["gates"]}
    validate_plan(PLAN, make_hyp(), FOLDS)


def test_a_plan_that_does_not_reach_every_stage_is_refused() -> None:
    with pytest.raises(ValidationError, match="no live gate"):
        validate_plan(without("live_drift"), make_hyp(), FOLDS)


def test_a_gate_planned_at_the_wrong_stage_is_refused() -> None:
    with pytest.raises(ValidationError, match="runs at the cert stage, not paper"):
        validate_plan(replacing("bootstrap", stage="paper"), make_hyp(), FOLDS)


def test_a_parameter_outside_its_range_is_refused() -> None:
    with pytest.raises(ValidationError, match=r"gates.bootstrap.n: .* outside the range"):
        validate_plan(replacing("bootstrap", params={"n": 5}), make_hyp(), FOLDS)


@pytest.mark.parametrize(
    ("gate", "name"),
    [("deflated_edge", "min_probability"), ("deflated_contribution", "min_probability")],
)
def test_a_deflation_threshold_under_nine_tenths_is_outside_the_toolbox(
    gate: str, name: str
) -> None:
    """At 0.5 the three deflation gates pass a zero-edge best about half the time, so the
    floor of their ranges is 0.9: a pinned plan that chose less is refused where it is read,
    with `--replan` as the way out, and a planner that chooses less is sent back."""
    item = catalogue()[gate]
    assert item.ranges[name][0] == 0.9
    (problem,) = check_params(item, {name: 0.5}, make_hyp(), FOLDS)
    assert "outside the range [0.9, 0.999]" in problem
    assert check_params(item, {name: 0.9}, make_hyp(), FOLDS) == []
    assert catalogue()["deflated_sharpe"].ranges["min_dsr"][0] == 0.9


def test_an_unknown_gate_is_refused() -> None:
    with pytest.raises(ValidationError, match="is not a gate in the toolbox"):
        validate_plan(
            plan(gates=[*PLAN["gates"], {"id": "vibes", "stage": "cert", "rationale": "hunch"}]),
            make_hyp(),
            FOLDS,
        )


def test_an_objective_planned_as_a_gate_is_refused() -> None:
    with pytest.raises(ValidationError, match="is not a gate in the toolbox"):
        validate_plan(
            plan(
                gates=[
                    *PLAN["gates"],
                    {"id": "wf_sharpe_net", "stage": "cert", "rationale": "the objective"},
                ]
            ),
            make_hyp(),
            FOLDS,
        )


def test_excluding_a_required_gate_is_refused() -> None:
    with pytest.raises(ValidationError, match="is required and cannot be left out"):
        validate_plan(
            plan(
                gates=[g for g in PLAN["gates"] if g["id"] != "embargoed_window"],
                excluded=[{"id": "embargoed_window", "reason": "slow"}],
            ),
            make_hyp(),
            FOLDS,
        )


def test_the_forward_check_never_stands_in_for_paper_forward() -> None:
    """Until `forward_holdout`, `paper_forward` was the toolbox's only paper gate, so a plan
    reaching the paper stage carried it. A plan whose only paper gate is the forward check —
    `paper_forward` left out, or excluded by name — would judge a paper version on the
    forward window alone, with no band, no duration and no drawdown limit."""
    alone = [g for g in PLAN["gates"] if g["id"] != "paper_forward"]
    excluded = [*PLAN["excluded"], {"id": "paper_forward", "reason": "the forward check reads it"}]

    for shape in (plan(gates=alone), plan(gates=alone, excluded=excluded)):
        with pytest.raises(ValidationError, match="paper_forward is a structural invariant"):
            validate_plan(shape, make_hyp(), FOLDS)
    with pytest.raises(ValidationError, match="excluded.paper_forward: is required"):
        validate_plan(plan(gates=alone, excluded=excluded), make_hyp(), FOLDS)


def test_excluding_something_that_is_not_a_gate_is_refused() -> None:
    with pytest.raises(ValidationError, match="excluded.vibes"):
        validate_plan(plan(excluded=[{"id": "vibes", "reason": "not real"}]), make_hyp(), FOLDS)


def test_every_problem_in_a_plan_is_reported_at_once() -> None:
    broken = plan(
        gates=[
            {"id": "vibes", "stage": "cert", "rationale": "hunch"},
            {"id": "bootstrap", "stage": "paper", "params": {"n": 1}, "rationale": "wrong twice"},
            {"id": "live_drift", "stage": "live", "params": {}, "rationale": "kept"},
        ]
    )
    with pytest.raises(ValidationError) as raised:
        validate_plan(broken, make_hyp(), FOLDS)
    message = raised.value.message
    assert message.count(";") >= 4


# --- a library that is not the shipped one ----------------------------------------


GATE_YAML = """id: {id}
kind: gate
stage: cert
required: false
meaningful_when: "an item written for this test"
params: {{}}
ranges: {{}}
impl: {impl}
"""


def test_an_item_filed_under_the_wrong_name_is_refused(elsewhere: Any) -> None:
    write_item(elsewhere, "wrong_name", GATE_YAML.format(id="bootstrap", impl="a.b"))
    with pytest.raises(ValidationError, match="misfiled"):
        lib.catalogue()


def test_an_item_whose_implementation_is_missing_is_refused(elsewhere: Any) -> None:
    write_item(
        elsewhere, "absent", GATE_YAML.format(id="absent", impl="kanso.criteria.gates.absent")
    )
    with pytest.raises(ValidationError, match="is missing"):
        lib.gates()


def test_an_item_pointing_at_another_implementation_is_refused(elsewhere: Any) -> None:
    write_item(
        elsewhere,
        "borrowed",
        GATE_YAML.format(id="borrowed", impl="kanso.criteria.gates.bootstrap"),
    )
    with pytest.raises(ValidationError, match="implements a different item"):
        lib.gates()


# --- the search correction -----------------------------------------------------------


def test_every_objective_is_deflated_by_exactly_one_gate() -> None:
    """A search scored on any objective has a gate that prices it, and only one, so which
    gate a plan must carry is a fact read off the toolbox and never a choice."""
    items = catalogue()
    claims = [objective for item in items.values() if item.deflates for objective in item.deflates]
    shipped = sorted(item.id for item in items.values() if item.kind == "objective")
    assert sorted(claims) == shipped
    assert {objective: lib.deflation_gate(objective) for objective in shipped} == {
        "wf_sharpe_net": "deflated_sharpe",
        "marginal_wf_sharpe": "deflated_sharpe",
        "wf_sharpe_vs_hold": "deflated_sharpe",
        "net_edge_bps": "deflated_edge",
        "marginal_net_edge_bps": "deflated_edge",
        "wf_contribution_bps": "deflated_contribution",
        "marginal_wf_contribution_bps": "deflated_contribution",
        "skill_qlike": "deflated_skill",
        "skill_squared": "deflated_skill",
        "skill_poisson": "deflated_skill",
        "skill_pinball": "deflated_skill",
        "skill_brier": "deflated_skill",
        "skill_log": "deflated_skill",
    }
    assert lib.deflation_gate("no_such_objective") is None


def test_a_contribution_is_guarded_against_trading_less() -> None:
    """Every objective that counts a period in cash as zero moves toward zero as losing
    trades are dropped, so the gate that refuses a card whose trades lose is part of what
    scoring on one means, and the toolbox says so rather than a classifier choosing it."""
    from kanso.criteria.gates import CONTRIBUTION_FAMILY

    items = catalogue()
    guarded = {
        objective
        for item in items.values()
        if item.required_for and item.stage == "card" and item.forecasts is None
        for objective in item.required_for
    }
    assert guarded == CONTRIBUTION_FAMILY
    assert all(items[objective].kind == "objective" for objective in guarded)
    for objective in CONTRIBUTION_FAMILY:
        assert lib.required_card_gates(objective) == ("edge_per_trade",)
    assert lib.required_card_gates("net_edge_bps") == ()
    assert items["edge_per_trade"].stage == "card"
    assert items["edge_per_trade"].together


ABSOLUTE = frozenset({"wf_contribution_bps", "wf_sharpe_net"})
"""The objectives that credit a drift held as if it were timed, which `entry_timing` guards."""


def test_an_absolute_objective_s_timing_is_told_from_its_exposure() -> None:
    """A contribution or a Sharpe of a book long a rising index some of the time is above zero
    without any timing, so every plan for a hypothesis scored on one carries the gate that puts
    its trades beside the same trades shifted in time; a sub-daily per-trade edge and a Sharpe
    already measured against a hold are the planner's to choose it for."""
    items = catalogue()
    guarded = {
        objective
        for item in items.values()
        if item.required_for and item.stage == "cert" and item.forecasts is None
        for objective in item.required_for
    }
    assert guarded == ABSOLUTE
    for objective in ABSOLUTE:
        assert lib.required_cert_gates(objective) == ("entry_timing",)
        assert "entry_timing" not in lib.required_card_gates(objective), (
            "a cert gate is a plan's to carry, never a card gate a hypothesis is classified with"
        )
    for objective in ("net_edge_bps", "wf_sharpe_vs_hold", "marginal_wf_contribution_bps"):
        assert lib.required_cert_gates(objective) == ()
    assert items["entry_timing"].together
    assert items["entry_timing"].ranges["max_p"] == (0.01, 0.25)


def timed(**params: Any) -> dict[str, Any]:
    """The demo plan with `entry_timing` included at these parameters."""
    gate = {"id": "entry_timing", "stage": "cert", "params": params, "rationale": "timing"}
    return plan(gates=[*PLAN["gates"], gate])


SHARPE = {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}


def sharpe_hyp() -> Any:
    """The demo hypothesis scored on a Sharpe, a day at a time, which `entry_timing` guards."""
    return make_hyp(horizon="1d", objective=SHARPE)


def corrected(gates: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A plan's gates with its per-trade correction swapped for the Sharpe's."""
    return [
        {**g, "id": "deflated_sharpe", "params": {"min_dsr": 0.95}}
        if g["id"] == "deflated_edge"
        else g
        for g in gates
    ]


def test_a_plan_for_an_absolute_objective_without_entry_timing_is_refused() -> None:
    hyp = sharpe_hyp()
    bare = plan(gates=corrected(PLAN["gates"]))
    with pytest.raises(
        ValidationError,
        match="gates: entry_timing is required for wf_sharpe_net, its objective, and every plan "
        "for it includes the gate with every parameter set",
    ) as refused:
        validate_plan(bare, hyp, FOLDS)
    assert "yours" not in refused.value.message, "the values are the planner's, not the reader's"
    first = {**bare, "inputs": {**PLAN["inputs"], "n_trials": 1}}
    with pytest.raises(ValidationError, match="entry_timing is required for wf_sharpe_net"):
        validate_plan(first, hyp, FOLDS)
    timed_plan = timed(max_p=0.1)
    validate_plan({**timed_plan, "gates": corrected(timed_plan["gates"])}, hyp, FOLDS)
    contribution = make_hyp(
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    problems = lib.plan_complaints(
        CertificationPlan.model_validate(first).gates, [], contribution, FOLDS, 1
    )
    assert problems == [
        "gates: entry_timing is required for wf_contribution_bps, its objective, and every plan "
        "for it includes the gate with every parameter set; the values are yours, inside their "
        "ranges"
    ]


def test_entry_timing_is_carried_with_its_threshold_and_never_excluded() -> None:
    hyp = sharpe_hyp()
    bare = timed()
    with pytest.raises(
        ValidationError, match="gates.entry_timing.max_p: is not set, and entry_timing judges"
    ):
        validate_plan({**bare, "gates": corrected(bare["gates"])}, hyp, FOLDS)
    left = plan(
        gates=corrected(PLAN["gates"]),
        excluded=[{"id": "entry_timing", "reason": "too few trades"}],
    )
    with pytest.raises(
        ValidationError,
        match="excluded.entry_timing: is required for wf_sharpe_net, its objective, so it "
        "cannot be left out",
    ):
        validate_plan(left, hyp, FOLDS)
    outside = timed(max_p=0.5)
    with pytest.raises(ValidationError, match=r"max_p: 0.5 is outside the range \[0.01, 0.25\]"):
        validate_plan({**outside, "gates": corrected(outside["gates"])}, hyp, FOLDS)


WEEKLY: dict[str, Any] = {
    "period": "week",
    "opens": "Mon 04:00",
    "tz": "America/New_York",
    "target_bp": 1000,
    "of": "capital",
}
DATED: dict[str, Any] = {
    "spread": "dated",
    "dated": [
        {
            "instrument": "DEMO",
            "from": "2023-01-01",
            **{"pre": 9.0, "open": 4.0, "rth": 1.0, "post": 9.0, "n_sessions": 5, "n_open": 25},
        }
    ],
}


@pytest.mark.parametrize(
    "more", [{"period_target": WEEKLY}, {"costs": DATED}, {"period_target": WEEKLY, "costs": DATED}]
)
def test_entry_timing_is_refused_nowhere_a_contribution_is_scored(more: dict[str, Any]) -> None:
    """The gate is required of a contribution, so a plan carrying it is admitted beside a weekly
    target, whose cuts its null keeps, and under a dated spread, which it reads at each moved
    instant: one refused where it is required would leave the hypothesis unplannable."""
    hyp = make_hyp(
        horizon="1d",
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}},
        **more,
    )
    carried = timed(max_p=0.1)
    gates = [
        {**g, "id": "deflated_contribution", "params": {"min_probability": 0.95}}
        if g["id"] == "deflated_edge"
        else g
        for g in carried["gates"]
    ]

    validate_plan({**carried, "gates": gates}, hyp, FOLDS)


def test_a_per_trade_edge_may_leave_entry_timing_out_or_carry_it() -> None:
    """A sub-daily certification window is often tens of sessions, whose few whole-session
    shifts cannot resolve a small p: whether to carry it there is the planner's."""
    validate_plan(PLAN, make_hyp(), FOLDS)
    validate_plan(timed(max_p=0.25), make_hyp(), FOLDS)
    validate_plan(
        plan(excluded=[{"id": "entry_timing", "reason": "a few sessions resolve nothing"}]),
        make_hyp(),
        FOLDS,
    )


@pytest.mark.parametrize(
    ("params", "missing"),
    [({}, ["min_bps", "k_se"]), ({"min_bps": 0.0}, ["k_se"]), ({"k_se": 1.0}, ["min_bps"])],
)
def test_a_gate_whose_parameters_mean_nothing_apart_is_given_all_of_them(
    params: dict[str, float], missing: list[str]
) -> None:
    """`edge_per_trade` given one threshold skipped every card it judged."""
    problems = lib.check_params(catalogue()["edge_per_trade"], params, make_hyp(), 4)

    assert [problem.split(":")[0] for problem in problems] == missing
    assert all("judges nothing without every one of min_bps, k_se" in p for p in problems)
    assert (
        lib.check_params(
            catalogue()["edge_per_trade"], {"min_bps": 0.0, "k_se": 1.0}, make_hyp(), 4
        )
        == []
    )
    assert lib.check_params(catalogue()["max_hold"], {"days": 5}, make_hyp(), 4) == [], (
        "a gate whose parameters each mean something alone is not held to both"
    )


def test_each_deflation_gate_deflates_the_family_its_implementation_judges() -> None:
    """The yaml's claim and the code's family are one list written twice; they agree."""
    from kanso.criteria import gates as implemented
    from kanso.criteria import skill
    from kanso.criteria.gates import CONTRIBUTION_FAMILY, EDGE_FAMILY
    from kanso.criteria.objectives import SHARPE_FAMILY

    families = {
        "deflated_sharpe": SHARPE_FAMILY,
        "deflated_contribution": CONTRIBUTION_FAMILY,
        "deflated_edge": EDGE_FAMILY,
        "deflated_skill": frozenset(skill.REGISTRY),
    }
    for gate, family in families.items():
        assert set(catalogue()[gate].deflates or ()) == family
        assert gate in implemented()


def test_a_plan_behind_two_cards_without_its_search_correction_is_refused() -> None:
    with pytest.raises(
        ValidationError,
        match=r"deflated_edge is the search correction for net_edge_bps, and a plan includes "
        r"it once n_trials, every card of the hypothesis, and the prior_trials its family "
        r"declares reach 2 together \(they are 40\)",
    ):
        validate_plan(without("deflated_edge"), make_hyp(), FOLDS)


def test_a_plan_behind_one_card_and_a_declared_grid_without_its_correction_is_refused() -> None:
    """A grid tried outside kanso is part of the search, so one card behind it is already a
    choice of one over another: the plan's own record of both counts is what it is checked
    against."""
    bare = without("deflated_edge")
    alone = {**bare, "inputs": {**PLAN["inputs"], "n_trials": 1}}
    validate_plan(alone, make_hyp(), FOLDS)
    gridded = {**bare, "inputs": {**PLAN["inputs"], "n_trials": 1, "prior_trials": 1}}
    with pytest.raises(ValidationError, match=r"reach 2 together \(they are 2\)"):
        validate_plan(gridded, make_hyp(), FOLDS)


def test_a_search_correction_without_its_threshold_is_refused() -> None:
    """A deflation gate with no threshold skips, and a skip passes: naming it bare would
    satisfy the rule and price nothing. The value is still the planner's to choose, and
    `validate_plan`'s reader is not told it is theirs."""
    bare = replacing("deflated_edge", params={})
    with pytest.raises(
        ValidationError,
        match="gates.deflated_edge.min_probability: is not set, and the search correction "
        "judges nothing without its threshold",
    ) as refused:
        validate_plan(bare, make_hyp(), FOLDS)
    assert "yours" not in refused.value.message, "the value is the planner's, not the reader's"
    first = {**bare, "inputs": {**PLAN["inputs"], "n_trials": 1}}
    validate_plan(first, make_hyp(), FOLDS)
    model = CertificationPlan.model_validate(bare)
    (said,) = lib.plan_complaints(model.gates, model.excluded, make_hyp(), FOLDS, 2)
    assert said.endswith("; the value is yours, inside its range"), "the planner chose it"
    assert "yours" not in lib.as_pinned(said), "a pinned plan's reader did not"
    assert lib.as_pinned(said).endswith("judges nothing without its threshold")


def test_a_plan_behind_two_cards_may_not_exclude_its_search_correction() -> None:
    excluded = {**without("deflated_edge"), "excluded": [{"id": "deflated_edge", "reason": "no"}]}
    with pytest.raises(ValidationError, match="excluded.deflated_edge: is the search correction"):
        validate_plan(excluded, make_hyp(), FOLDS)


def test_a_plan_before_the_second_card_need_not_correct_for_a_search() -> None:
    """One card is not a search: nothing was selected over anything."""
    first = {**without("deflated_edge"), "inputs": {**PLAN["inputs"], "n_trials": 1}}
    validate_plan(first, make_hyp(), FOLDS)


def test_the_correction_required_is_the_one_for_the_hypothesis_s_objective() -> None:
    """A contribution's search is priced by its own gate, and a per-trade edge's gate does
    not stand in for it."""
    contribution = make_hyp(
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    with pytest.raises(ValidationError, match="deflated_contribution is the search correction"):
        validate_plan(PLAN, contribution, FOLDS)
    assert lib.required_deflation(make_hyp(objective=None, constraints=None), 40) is None
    assert lib.required_deflation(contribution, 1) is None
    assert lib.required_deflation(contribution, 2) == "deflated_contribution"


def test_a_sleeve_book_is_offered_and_held_to_the_gates_that_judge_one() -> None:
    """A book's plan names a card or cert gate only where its library file says it judges a
    book; every paper and live gate is offered as for any hypothesis, since stages run them."""
    book = make_hyp(
        members=["demo_one", "demo_two"],
        objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )
    offered = lib.plannable_for(book)
    assert "overfit_probability" in lib.plannable() and "overfit_probability" not in offered
    assert "book_correlation" not in offered
    assert all(item.books or item.stage in ("paper", "live") for item in offered.values())
    assert {item.id for item in lib.plannable().values() if item.stage in ("paper", "live")} <= set(
        offered
    )
    assert lib.plannable_for(make_hyp()) == {
        gate_id: item for gate_id, item in lib.plannable().items() if item.forecasts != "only"
    }
    named = CertificationPlan.model_validate(
        plan(
            gates=[
                *PLAN["gates"],
                {"id": "overfit_probability", "stage": "cert", "params": {}, "rationale": "x"},
            ],
            excluded=[{"id": "book_correlation", "reason": "it judges nothing in this version"}],
        )
    )
    problems = lib.plan_complaints(named.gates, named.excluded, book, FOLDS, 40)
    assert (
        "gates.overfit_probability: its library file does not declare that it judges a sleeve "
        "book, so a plan cannot name it"
    ) in problems
    assert (
        "excluded.book_correlation: its library file does not declare that it judges a sleeve "
        "book, so a plan neither names nor excludes it"
    ) in problems
    assert all("yours" not in lib.as_pinned(problem) for problem in problems), (
        "a pinned plan's reader made no exclusion"
    )


# --- a forecast ------------------------------------------------------------------------------

SKILL = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}

FORECAST_PLAN: dict[str, Any] = plan(
    gates=[
        *(gate for gate in PLAN["gates"] if gate["id"] not in ("deflated_edge", "bootstrap")),
        {
            "id": "deflated_skill",
            "stage": "cert",
            "params": {"min_probability": 0.95},
            "rationale": "forty forecasters behind a skill",
        },
        {
            "id": "holdout_skill",
            "stage": "cert",
            "params": {"max_p": 0.05},
            "rationale": "the skill tested on the window it is judged on",
        },
    ],
    excluded=[{"id": "overfit_probability", "reason": "too few trials kept a measurement"}],
)
"""The demo plan for a forecast: no order to replay, no trade to resample, no edge to deflate;
its skill's correction and its hold-out test in their place."""


def forecasting(**overrides: Any) -> Any:
    from tests.criteria.forecasts import make_forecast_hyp

    return make_forecast_hyp(objective=SKILL, **overrides)


def test_a_forecast_is_offered_the_card_and_cert_gates_that_claim_one() -> None:
    """Read off each file's `forecasts`, as a book's offer is read off `books`: every card and
    cert gate a forecast is offered claims forecasts, every one that claims them is offered
    where it can run, and every paper and live gate is offered as for any hypothesis."""
    offered = lib.plannable_for(forecasting())
    runnable = lib.plannable()

    assert {gate_id for gate_id, item in runnable.items() if item.forecasts} == {
        gate_id for gate_id, item in offered.items() if item.stage in ("card", "cert")
    }
    assert {
        gate_id for gate_id, item in runnable.items() if item.stage in ("paper", "live")
    } <= set(offered)
    assert "deflated_skill" in offered and "bootstrap" not in offered
    assert "deflated_skill" not in lib.plannable_for(make_hyp())


def test_a_forecast_plan_carries_its_skill_s_correction_and_nothing_that_reads_trades() -> None:
    validate_plan(FORECAST_PLAN, forecasting(), FOLDS)


def test_a_forecast_plan_behind_two_draws_without_deflated_skill_is_refused() -> None:
    """A skill's search is priced as any other: from the second draw, card or declared setting,
    a plan carries the one gate that deflates the objective, with its threshold."""
    bare = plan(
        gates=[gate for gate in FORECAST_PLAN["gates"] if gate["id"] != "deflated_skill"],
        excluded=FORECAST_PLAN["excluded"],
    )
    with pytest.raises(
        ValidationError,
        match=r"gates: deflated_skill is the search correction for skill_qlike, and a plan "
        r"includes it once n_trials.* reach 2 together \(they are 40\)",
    ):
        validate_plan(bare, forecasting(), FOLDS)
    validate_plan({**bare, "inputs": {**PLAN["inputs"], "n_trials": 1}}, forecasting(), FOLDS)
    gridded = {**bare, "inputs": {**PLAN["inputs"], "n_trials": 1, "prior_trials": 1}}
    with pytest.raises(ValidationError, match=r"deflated_skill is the search correction"):
        validate_plan(gridded, forecasting(), FOLDS)
    excluded = {**bare, "excluded": [{"id": "deflated_skill", "reason": "no"}]}
    with pytest.raises(ValidationError, match="excluded.deflated_skill: is the search correction"):
        validate_plan(excluded, forecasting(), FOLDS)
    assert lib.required_deflation(forecasting(), 2) == "deflated_skill"


def test_a_gate_that_reads_trades_is_never_a_forecast_s() -> None:
    """Named or excluded, a gate whose file does not claim forecasts is refused a forecast's
    plan with the reason, and a required one is not required of it."""
    named = CertificationPlan.model_validate(
        plan(
            gates=[
                *FORECAST_PLAN["gates"],
                {"id": "bootstrap", "stage": "cert", "params": {"n": 1000}, "rationale": "x"},
            ],
            excluded=[{"id": "cost_stress", "reason": "no fill to stress"}],
        )
    )
    problems = lib.plan_complaints(named.gates, named.excluded, forecasting(), FOLDS, 40)

    assert problems == [
        "gates.bootstrap: its library file does not declare that it judges a forecast, so a "
        "plan cannot name it",
        "excluded.cost_stress: its library file does not declare that it judges a forecast, "
        "so a plan neither names nor excludes it",
    ]


def test_a_gate_that_judges_a_forecast_alone_is_never_a_trading_plan_s() -> None:
    named = CertificationPlan.model_validate(
        plan(
            gates=[
                *PLAN["gates"],
                {"id": "deflated_skill", "stage": "cert", "params": {}, "rationale": "x"},
            ]
        )
    )
    excluded = CertificationPlan.model_validate(
        plan(excluded=[*PLAN["excluded"], {"id": "deflated_skill", "reason": "x"}])
    )

    assert lib.plan_complaints(named.gates, named.excluded, make_hyp(), FOLDS, 40) == [
        "gates.deflated_skill: its library file declares that it judges a forecast alone, so a "
        "plan cannot name it"
    ]
    assert lib.plan_complaints(excluded.gates, excluded.excluded, make_hyp(), FOLDS, 40) == [
        "excluded.deflated_skill: its library file declares that it judges a forecast alone, so "
        "a plan neither names nor excludes it"
    ]


def test_why_a_gate_does_not_judge_a_hypothesis_is_read_off_its_file() -> None:
    items = catalogue()
    forecast, trading = forecasting(), make_hyp()

    assert lib.forecast_refusal(items["bootstrap"], forecast) == lib.NOT_A_FORECAST
    assert lib.forecast_refusal(items["deflated_skill"], trading) == lib.ONLY_FORECASTS
    assert lib.forecast_refusal(items["paper_forward"], forecast) is None
    assert lib.forecast_refusal(items["skill_qlike"], trading) is None
    assert lib.forecast_refusal(items["positive_folds"], forecast) is None
    assert lib.forecast_refusal(items["positive_folds"], trading) is None


QUANTILES_AND_ODDS = frozenset({"skill_pinball", "skill_brier", "skill_log"})
"""The objectives that score a quantile or a probability, which `forecast_calibration` guards."""


def test_a_quantile_s_or_a_probability_s_skill_is_scored_beside_its_calibration() -> None:
    """Scored without the check of its calibration, a quantile's or a probability's skill
    rewards a forecaster that reads its own law wrongly, so the card gate that checks it is part
    of what scoring on one means: declared `required_for` every objective of those functionals
    the toolbox holds and no other, with both its thresholds, and never by a mean's."""
    items = catalogue()
    held: dict[str, set[str]] = {}
    for item in items.values():
        for functional in (item.applies and item.applies.functional) or ():
            held.setdefault(functional, set()).add(item.id)
    assert held["quantile"] | held["probability"] == QUANTILES_AND_ODDS
    assert held["mean"] == {"skill_qlike", "skill_squared", "skill_poisson"}
    for objective in QUANTILES_AND_ODDS:
        assert lib.required_card_gates(objective) == ("forecast_calibration",)
    for objective in held["mean"]:
        assert lib.required_card_gates(objective) == ()
    calibrating = items["forecast_calibration"]
    assert (calibrating.stage, calibrating.forecasts, calibrating.together) == (
        "card",
        "only",
        True,
    )
    assert calibrating.ranges == {"min_p": (0.001, 0.2), "max_gap": (0.0, 0.5)}


def test_every_skill_is_certified_on_its_hold_out() -> None:
    """Every objective that scores a forecast is guarded by the cert gate that tests the skill
    on the window it is judged on, with `max_p` set."""
    items = catalogue()
    for objective in lib.forecast_objectives():
        assert lib.required_cert_gates(objective) == ("holdout_skill",)
    held = items["holdout_skill"]
    assert (held.stage, held.forecasts, held.together, held.reads) == ("cert", "only", True, None)
    assert held.ranges == {"max_p": (0.001, 0.1)}


def test_the_floor_under_each_horizon_is_asked_for_and_never_required() -> None:
    """A card gate, so the classifier's or the operator's to name, and required of nothing."""
    floor = catalogue()["horizon_floor"]
    assert (floor.stage, floor.forecasts, floor.together, floor.required_for) == (
        "card",
        "only",
        True,
        None,
    )
    assert floor.ranges == {"min_skill": (-0.5, 0.5), "k_se": (0.0, 3.0)}


def forecast_plan_gates() -> list[str]:
    """Every gate a forecast's plan must carry, read from the toolbox: each structural invariant
    a forecast is offered and each cert gate its objective is guarded by."""
    hyp = forecasting()
    assert hyp.objective is not None
    offered = lib.plannable_for(hyp)
    return sorted(
        {
            *(gate_id for gate_id, item in offered.items() if item.required),
            *(gate for gate in lib.required_cert_gates(hyp.objective.id) if gate in offered),
        }
    )


def test_a_forecast_s_plan_is_held_to_publication_lag_and_its_hold_out_among_others() -> None:
    assert {"holdout_skill", "publication_lag", "forward_holdout"} <= set(forecast_plan_gates())


@pytest.mark.parametrize("gate_id", forecast_plan_gates())
def test_a_forecast_plan_missing_a_gate_it_must_carry_is_refused(gate_id: str) -> None:
    """Read from the toolbox, so a gate a later version requires of a forecast is held here
    without anyone listing it: the planner's own check refuses the plan, a plan pinned without
    it is refused as one this kanso cannot run, and excluding it is refused too."""
    bare = plan(
        gates=[gate for gate in FORECAST_PLAN["gates"] if gate["id"] != gate_id],
        excluded=FORECAST_PLAN["excluded"],
    )
    with pytest.raises(ValidationError, match=rf"gates: {gate_id} (is a structural|is required)"):
        validate_plan(bare, forecasting(), FOLDS)
    pinned = CertificationPlan.model_validate(bare)
    problems = lib.plan_complaints(pinned.gates, pinned.excluded, forecasting(), FOLDS, 40)
    assert any(problem.startswith(f"gates: {gate_id} ") for problem in problems)
    left = plan(
        gates=bare["gates"],
        excluded=[*FORECAST_PLAN["excluded"], {"id": gate_id, "reason": "not wanted"}],
    )
    with pytest.raises(ValidationError, match=rf"excluded\.{gate_id}: is required"):
        validate_plan(left, forecasting(), FOLDS)


def test_a_forecast_plan_naming_its_hold_out_without_max_p_is_refused() -> None:
    """A guard named with half its rule — here none of it — judges nothing and a skip passes."""
    half = plan(
        gates=[
            {**gate, "params": {}} if gate["id"] == "holdout_skill" else gate
            for gate in FORECAST_PLAN["gates"]
        ],
        excluded=FORECAST_PLAN["excluded"],
    )
    with pytest.raises(ValidationError, match=r"gates\.holdout_skill\.max_p"):
        validate_plan(half, forecasting(), FOLDS)


def family_of(size: int) -> Any:
    """The forecast hypothesis as one of a declared family of `size`."""
    from tests.criteria.forecasts import FORECAST_HYPOTHESIS

    family = {"id": "rv_family", "size": size}
    return forecasting(forecast={**FORECAST_HYPOTHESIS["forecast"], "family": family})


def holding_out(max_p: float) -> dict[str, Any]:
    """The forecast's demo plan with `holdout_skill` at `max_p`."""
    return plan(
        gates=[
            {**gate, "params": {"max_p": max_p}} if gate["id"] == "holdout_skill" else gate
            for gate in FORECAST_PLAN["gates"]
        ],
        excluded=FORECAST_PLAN["excluded"],
    )


def complaints_of(planned: dict[str, Any], hyp: Any) -> list[str]:
    """What the toolbox says of a plan for `hyp`, to the planner who chose its values."""
    pinned = CertificationPlan.model_validate(planned)
    return lib.plan_complaints(pinned.gates, pinned.excluded, hyp, FOLDS, 40)


def test_a_hold_out_level_under_the_smallest_p_its_test_reads_is_refused() -> None:
    """The hold-out's p is never under a thousandth, so a `max_p` of 0.004 shared by a family
    of five, judged at 0.0008, would fail every forecaster, as if none had skill, and spend a
    look at the hold-out doing it. The planner is sent back with the smallest `max_p` the
    family admits, and a plan pinned so is refused without being told the value is its
    reader's; 0.005 passes, as does 0.004 for a hypothesis that declares no family."""
    five = family_of(5)
    (complaint,) = complaints_of(holding_out(0.004), five)
    assert complaint == (
        "gates.holdout_skill.max_p: is 0.004, and rv_forecast declares the forecast family "
        "rv_family of 5, so the gate judges at 0.0008, under 0.001, the smallest p its test "
        "reads, and would fail every forecaster; a max_p of 0.005 or more can pass; the value "
        "is yours, inside its range"
    )
    with pytest.raises(ValidationError) as refused:
        validate_plan(holding_out(0.004), five, FOLDS)
    assert refused.value.message.endswith("a max_p of 0.005 or more can pass")
    validate_plan(holding_out(0.005), five, FOLDS)
    validate_plan(holding_out(0.004), forecasting(), FOLDS)


def test_the_smallest_max_p_a_family_is_told_of_is_one_the_gate_can_pass() -> None:
    """Named as it round-trips: 0.071 over a family of 71 strikes a level a hair under the
    thousandth, so the complaint names the bits above it, which pass the same arithmetic."""
    seventy_one = family_of(71)
    (complaint,) = complaints_of(holding_out(0.071), seventy_one)
    smallest = 71 * MIN_ATTAINABLE_P
    assert f"a max_p of {smallest!r} or more can pass" in complaint
    assert smallest / 71 >= MIN_ATTAINABLE_P > 0.071 / 71
    validate_plan(holding_out(smallest), seventy_one, FOLDS)


def test_a_family_too_large_for_any_max_p_is_told_none_can_pass() -> None:
    (complaint,) = complaints_of(holding_out(0.1), family_of(101))
    assert complaint.endswith(
        "and no max_p in [0.001, 0.1] can pass: a family of 101 asks more of one hold-out than "
        "its test resolves"
    )


def test_a_max_p_outside_its_range_is_refused_for_its_range_alone() -> None:
    """One fault, one complaint: the range says what is wrong with a value outside it."""
    (complaint,) = complaints_of(holding_out(0.0005), family_of(5))
    assert complaint == "gates.holdout_skill.max_p: 0.0005 is outside the range [0.001, 0.1]"


def test_the_hold_out_s_file_states_the_floor_its_range_starts_at() -> None:
    """The floor the toolbox refuses a plan under is the one the gate's file tells the planner,
    and its range starts no lower, so a hypothesis declaring no family can pass at any value."""
    held = catalogue()["holdout_skill"]
    assert held.meaningful_when is not None
    assert f"p >= {MIN_ATTAINABLE_P:g}, so max_p >= m/1000" in held.meaningful_when
    assert MIN_ATTAINABLE_P == 1 / 1000 and held.ranges["max_p"][0] >= MIN_ATTAINABLE_P


def a_forecast_context(params: dict[str, Any], lane: Path) -> Any:
    """A forecast's certification context over one search of forecasters, every slot a gate
    claiming forecasts reads filled: its answers over both windows, the trials' skills and
    stored atoms, a re-run that answers again, the pinned snapshot's one dataset, and the
    lane directory the static rules read."""
    from tests.criteria.test_gates_forecast import a_search, deflating, reading, series_of

    search = a_search(edge=0.05)

    def rerun(_overrides: dict[str, float]) -> Any:
        return search.runs[0]

    def folds(blocks: int) -> TrialFolds:
        return TrialFolds(
            values=tuple(tuple(row[:blocks]) for row in search.atoms[:, :blocks].tolist()),
            subject=0,
            excluded={},
            periods=search.atoms.shape[-1],
        )

    return deflating(
        search,
        0,
        params=params,
        forecast=reading(search, 0),
        tunable={"span": 20.0},
        rerun=rerun,
        trial_folds=folds,
        trial_series=lambda _folds: series_of(search, 0),
        datasets=(DatasetFacts("bars", "bar", "realtime", 0.0, 0.0),),
        lane_dir=lane,
    )


def test_no_gate_that_claims_forecasts_skips_one(tmp_path: Path) -> None:
    """Read from the files: every card and cert gate that says `forecasts: also` or `only`,
    given a forecast scored on a skill objective with every slot it reads filled and each
    parameter at the low end of its range, judges it — none skips, for want of an objective or
    of anything else, since a skip passes and a gate that claims a forecast and skips every one
    would hold none to anything."""
    hyp = forecasting()
    claimed = [
        item for item in catalogue().values() if item.kind == "gate" and item.forecasts is not None
    ]
    assert {item.id for item in claimed} == {
        "deflated_skill",
        "embargoed_window",
        "forecast_calibration",
        "holdout_skill",
        "horizon_floor",
        "overfit_probability",
        "param_plateau",
        "positive_folds",
        "publication_lag",
        "research_plateau",
        "strategy_integrity",
        "walk_forward_consistency",
    }
    for item in claimed:
        params = {
            name: (int if kind == "int" else float)(resolve_bound(item.ranges[name][0], hyp, FOLDS))
            for name, kind in item.params.items()
        }
        result = gates()[item.id].evaluate(a_forecast_context(params, tmp_path))
        assert result.skipped is None, (item.id, result.skipped)


def test_the_criteria_version_digests_the_forecast_vocabulary(
    tmp_path: Any, monkeypatch: Any
) -> None:
    """A quantity or a naive member is part of what judges a forecast, so moving one moves the
    version a run records, wherever under the vocabulary it is filed."""
    shipped = criteria_version()
    monkeypatch.setattr(lib, "FORECAST_LIBRARY", tmp_path)
    lib.criteria_version.cache_clear()
    try:
        empty = criteria_version()
        (tmp_path / "naive").mkdir()
        (tmp_path / "naive" / "member.yaml").write_text("id: member\n", encoding="utf-8")
        lib.criteria_version.cache_clear()
        filed = criteria_version()
    finally:
        lib.criteria_version.cache_clear()
    assert len({shipped, empty, filed}) == 3
