"""Planning a certification: one scripted call, checked, pinned, and replanned.

The model is the shipped `mock` protocol reading a script from the workspace, so every
attempt, retry and refusal here is the router's real ladder over a real prompt. The prompt
itself is asserted, because the rule that keeps a planner honest — that it never sees the
research it is judging — is enforced nowhere else.

Nothing here resolves a credential or opens a socket: the workspace is the shipped demo,
whose register lists the mock on every tier.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
import yaml

from kanso.certify import plan as plan_module
from kanso.certify.plan import (
    PLAN_FILE,
    availability,
    certificates_dir,
    plan,
    plan_file,
    plannable,
    read_plan,
)
from kanso.criteria import library as lib
from kanso.criteria.context import Reading
from kanso.data.manifest import Manifest, dataset_id, write_manifest
from kanso.errors import PreconditionError, ValidationError
from kanso.hyp import add, hypothesis_dir, show
from kanso.models import reset_mock
from kanso.models.call import Call
from kanso.models.mock import MockClient
from kanso.research import records
from kanso.schemas import (
    Card,
    CertificationPlan,
    CriteriaItem,
    Hypothesis,
    ModelSpec,
    PlanInputs,
    RunRecord,
    load_yaml,
    resolve_venue_model,
)
from kanso.state import StateStore
from kanso.workspace import TEMPLATES, Workspace, init
from tests.params import pairs

HYP_ID = "demo_mr"
INSTRUMENT = "DEMO.SIM"

SECRET = "SECRET_SIGNAL_ONLY_THE_STRATEGY_KNOWS"
"""A marker in the strategy source, so a prompt carrying source is caught by name."""

MEASURED = "7.7777"
"""A number only a measurement of this hypothesis holds; no prompt may contain it."""

DRAFT = f"""\
schema: 1
id: draft_one
title: "A draft nobody has classified"
thesis: "Prices of {INSTRUMENT} do something."
mechanism: mean_reversion
universe: [{INSTRUMENT}]
horizon: 30m
resolution: 1m
data_requirements: [bar]
costs: {{commission_bps: 0.5, slippage_bps: 1.0, spread: fixed_bps, fixed_bps: 2}}
risk_limits: {{max_position_pct: 20, max_drawdown_pct: 15, max_leverage: 1}}
windows:
  research:      {{start: 2024-01-02, end: 2024-12-31}}
  certification: {{start: 2025-01-06, end: 2025-05-30}}
  forward:       {{start: 2025-06-02}}
"""


@pytest.fixture(autouse=True)
def _fresh_cursors() -> Iterator[None]:
    """The mock's cursors live for the process, so each test starts its script over."""
    reset_mock()
    yield
    reset_mock()


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    """The demo workspace: a mock register, one classified hypothesis, no network."""
    return init(tmp_path / "ws", demo=True)


@pytest.fixture
def store(ws: Workspace) -> Iterator[StateStore]:
    """A migrated state store with the demo hypothesis registered."""
    with StateStore(ws.path("state.db")) as opened:
        opened.migrate()
        add(ws, opened, ws.path("hypotheses", HYP_ID, "hypothesis.yaml"))
        yield opened


def answer(**changes: Any) -> dict[str, Any]:
    """A usable plan, with these fields replaced."""
    return {
        "gates": [
            {
                "id": "embargoed_window",
                "stage": "cert",
                "params": pairs({"min_fraction": 0.5}),
                "rationale": "the certification window keeps half of research",
            },
            {
                "id": "publication_lag",
                "stage": "cert",
                "params": pairs({"tolerance_s": 0.0}),
                "rationale": "availability is the load-bearing invariant",
            },
            {
                "id": "walk_forward_consistency",
                "stage": "cert",
                "params": pairs({"min_positive_folds": 1}),
                "rationale": "required; the edge recurs across the research folds",
            },
            {
                "id": "research_plateau",
                "stage": "cert",
                "params": pairs({"perturb_pct": 10.0, "keep_fraction": 0.0}),
                "rationale": "required; the research score survives a move of every parameter",
            },
            {
                "id": "bootstrap",
                "stage": "cert",
                "params": pairs({"n": 1000}),
                "rationale": "path risk",
            },
        ],
        "excluded": [{"id": "deflated_sharpe", "reason": "a per-trade objective, not a Sharpe"}],
        **changes,
    }


def gates_of(*replacements: dict[str, Any], drop: str = "") -> list[dict[str, Any]]:
    """The usable plan's gates, with one dropped and others appended."""
    kept = [gate for gate in answer()["gates"] if gate["id"] != drop]
    return [*kept, *replacements]


def replacing(gate_id: str, **changes: Any) -> list[dict[str, Any]]:
    """The usable plan's gates with one of them altered."""
    return [dict(gate, **changes) if gate["id"] == gate_id else gate for gate in answer()["gates"]]


WITHHELD = "publication_lag"
"""The gate the refusal tests stand down, as if this version had no implementation for it.

Every gate the toolbox declares is implemented, so a test about an unimplemented one has
to withhold a real one: a required cert gate, so standing it down shows it is no longer held
to being present. It is withheld from both places that read the toolbox: the validator's own
view of what a plan may name, and the planner's view of what it may be offered.
"""


@pytest.fixture
def withheld(monkeypatch: pytest.MonkeyPatch) -> str:
    """The toolbox with one gate withheld, which is what a pending gate looks like."""
    offered = {id_: item for id_, item in plannable().items() if id_ != WITHHELD}
    monkeypatch.setattr(lib, "plannable", lambda: offered)
    monkeypatch.setattr(plan_module, "plannable", lambda: offered)
    return WITHHELD


def script(ws: Workspace, **answers: list[Any]) -> None:
    """Replace the mock model's script of answers, keyed by task class."""
    path = ws.path("mock", "responses.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(answers, sort_keys=False), encoding="utf-8")


def prompts(monkeypatch: pytest.MonkeyPatch) -> list[Call]:
    """Record every call that reaches the client, prompt and all."""
    seen: list[Call] = []
    complete = MockClient.complete

    def spy(self: MockClient, spec: ModelSpec, call: Call) -> Any:
        seen.append(call)
        return complete(self, spec, call)

    monkeypatch.setattr(MockClient, "complete", spy)
    return seen


def a_card(
    store: StateStore, *, metric: float, seq: int = 1, pinned: str = "a" * 64, se: float = 0.25
) -> None:
    """One recorded card, so the hypothesis has a trial count and a measurement; `pinned` is
    the hypothesis file its run pinned."""
    run = records.insert(
        store,
        RunRecord.model_validate(
            {
                "run_id": f"run{seq}",
                "hyp_id": HYP_ID,
                "tag": f"20240102-{seq}",
                "lane": "op",
                "dir": f"runs/op/{HYP_ID}",
                "base_sha": "a" * 64,
                "hypothesis_sha": pinned,
                "program_sha": "a" * 64,
                "snapshot_id": "snap1",
                "criteria_version": "0.1.0",
                "card_budget_s": 60.0,
                "baseline_wall_s": 1.0,
                "baseline_peak_mem_gb": 0.5,
                "started_at": datetime(2024, 1, 2, tzinfo=UTC),
            }
        ),
    )
    sha = store.put_blob(f"# {SECRET}\n{seq}\n".encode())
    records.record_card(
        store,
        run,
        Card.model_validate(
            {
                "run_id": run.run_id,
                "lane": "op",
                "strategy_sha": sha,
                "metric": metric,
                "metric_se": se,
                "n_trials": 1,
                "n_trades": 40,
                "wall_s": 1.0,
                "peak_mem_gb": 0.5,
                "status": "keep",
                "desc": SECRET,
                "venue_model": resolve_venue_model("SIM", max_leverage=1.0),
                "created_at": datetime(2024, 1, 2, tzinfo=UTC),
            }
        ),
    )
    records.set_best(store, run, sha, metric)
    records.close(store, run)


def the_hypothesis(ws: Workspace) -> Hypothesis:
    """The demo hypothesis, parsed straight from the workspace file."""
    return load_yaml(Hypothesis, ws.path("hypotheses", HYP_ID, "hypothesis.yaml"))


def a_dataset(ws: Workspace, **changes: Any) -> Manifest:
    """One dataset the workspace holds, written as its manifest."""
    values: dict[str, Any] = {
        "source": "synthetic",
        "instrument": INSTRUMENT,
        "type": "bar",
        "resolution": "1m",
        "span": (date(2024, 1, 1), date(2024, 12, 31)),
        "adjusted": False,
        "row_count": 1000,
        "checksum": "c" * 64,
    }
    values.update(changes)
    values["dataset_id"] = dataset_id(
        values["instrument"],
        values["type"],
        values["resolution"],
        values["adjusted"],
        values["span"][1],
    )
    manifest = Manifest(**values)
    write_manifest(ws, manifest)
    return manifest


# --- the answer becomes the pinned plan --------------------------------------


def test_a_plan_is_written_pinned_and_recorded(ws: Workspace, store: StateStore) -> None:
    script(ws, certify_plan=[answer()])

    written = plan(ws, store, HYP_ID)

    assert written.hyp_id == HYP_ID
    assert written.plan_version == 1
    assert written.planned_by == "mock"
    assert [gate.id for gate in written.gates] == [
        "embargoed_window",
        "publication_lag",
        "walk_forward_consistency",
        "research_plateau",
        "bootstrap",
    ]
    assert [left.id for left in written.excluded] == ["deflated_sharpe"]
    assert written.inputs.construct.id == "sleeve"
    assert written.inputs.n_trials == 0
    assert written.inputs.hypothesis_sha == show(ws, store, HYP_ID).hypothesis_sha

    path = plan_file(ws, HYP_ID)
    assert path == certificates_dir(ws, HYP_ID) / PLAN_FILE
    assert read_plan(ws, HYP_ID) == written

    row = store.connection.execute(
        "SELECT * FROM plans WHERE hyp_id = ? AND plan_version = 1", (HYP_ID,)
    ).fetchone()
    assert row["planned_by"] == "mock"
    assert "embargoed_window" in row["gates"]
    assert "deflated_sharpe" in row["excluded"]
    assert [event.kind for event in store.events(subject=HYP_ID)].count("planned") == 1


def test_read_plan_is_none_before_anything_is_planned(ws: Workspace) -> None:
    assert read_plan(ws, HYP_ID) is None


def test_a_pinned_plan_is_returned_without_a_second_call(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    script(ws, certify_plan=[answer()])
    first = plan(ws, store, HYP_ID)
    seen = prompts(monkeypatch)

    again = plan(ws, store, HYP_ID)

    assert again == first
    assert seen == []
    assert store.connection.execute("SELECT COUNT(*) c FROM plans").fetchone()["c"] == 1


def test_a_replan_re_runs_the_planner_and_mints_the_next_version(
    ws: Workspace, store: StateStore
) -> None:
    script(ws, certify_plan=[answer(), answer(excluded=[{"id": "cost_stress", "reason": "cheap"}])])
    first = plan(ws, store, HYP_ID)
    a_card(store, metric=1.5)

    second = plan(ws, store, HYP_ID, replan=True)

    assert first.plan_version == 1
    assert second.plan_version == 2
    assert [left.id for left in second.excluded] == ["cost_stress"]
    assert second.inputs.n_trials == 1
    assert read_plan(ws, HYP_ID) == second
    versions = store.connection.execute(
        "SELECT plan_version FROM plans WHERE hyp_id = ? ORDER BY plan_version", (HYP_ID,)
    ).fetchall()
    assert [row["plan_version"] for row in versions] == [1, 2]


def test_a_plan_pinned_without_a_recorded_version_still_moves_forward(
    ws: Workspace, store: StateStore
) -> None:
    """The file is the plan; a state store rebuilt beneath it never reuses a version."""
    script(ws, certify_plan=[answer(), answer()])
    plan(ws, store, HYP_ID)
    store.connection.execute("DELETE FROM plans WHERE hyp_id = ?", (HYP_ID,))

    again = plan(ws, store, HYP_ID, replan=True)

    assert again.plan_version == 2


# --- what the prompt may and may not carry -----------------------------------


def test_the_prompt_carries_the_idea_the_toolbox_and_the_invariants(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_dataset(ws)
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    assert len(seen) == 1
    call = seen[0]
    assert call.task_class == "certify_plan"
    assert call.tier == "frontier"
    assert call.effort == "high"
    assert call.max_output == 4096
    for stated in ("revert to a rolling mean", INSTRUMENT, "30m", "2025-01-06", "sleeve"):
        assert stated in call.system
    for catalogued in ("embargoed_window", "publication_lag", "bootstrap"):
        assert catalogued in call.system
    for retired in ("paper_forward", "forward_holdout", "live_drift"):
        assert f'"id": "{retired}"' not in call.system, "the toolbox no longer holds it"
    assert "meaningful_when" in call.system
    assert "required_gates" in call.system
    assert "every gate is a cert gate, and the plan includes at least one" in call.system
    assert "Every gate is a `cert` gate, judged on the certification window." in call.system
    assert '"bar"' in call.user
    assert "2024-12-31" in call.user
    assert "n_trials" in call.user


def test_the_planner_is_told_which_gates_take_every_parameter_or_none(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The instruction says a parameter left out is left at its default, which a `together`
    gate refuses: told neither, a planner that sets one of `research_plateau`'s or
    `walk_forward_consistency`'s parameters and not the rest spends its one retry on the
    complaint."""
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    toolbox = {gate["id"]: gate for gate in plan_module._toolbox(the_hypothesis(ws), 4)}
    assert toolbox["research_plateau"]["together"] is True
    assert toolbox["walk_forward_consistency"]["together"] is True
    assert toolbox["embargoed_window"]["together"] is False
    assert '"together": true' in seen[0].system
    assert "marks together is named with every one of its parameters set" in seen[0].system


def test_the_planner_is_told_which_gates_read_research_data_before_the_window(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every gate the planner is shown says what it reads before the certification window, and
    the invariants say what that does at a stall and what each plateau's `keep_fraction` is a
    fraction of — a fact, beside the values that stay the planner's."""
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    toolbox = {gate["id"]: gate for gate in plan_module._toolbox(the_hypothesis(ws), 4)}
    assert {name for name, gate in toolbox.items() if gate["reads"] == "research"} == {
        "deflated_contribution",
        "deflated_edge",
        "deflated_sharpe",
        "overfit_probability",
        "research_plateau",
        "walk_forward_consistency",
    }
    assert toolbox["param_plateau"]["reads"] is None
    assert toolbox["embargoed_window"]["reads"] is None
    assert '"reads": "research"' in seen[0].system
    stated = plan_module._invariants(the_hypothesis(ws))
    assert plan_module.RESEARCH_GATES in stated["rules"]
    assert {"research_plateau", "walk_forward_consistency"} <= set(stated["required_gates"])
    for fact in (
        "judged at a stall before the certification window is read",
        "spares the stall: no certificate is written and no look is taken",
        "the research score the search selected",
        "param_plateau, when the plan includes it",
        # The planner chooses keep_fraction, so it is told what a sizing field does to a
        # contribution: above this bound the gate refuses every strategy declaring one.
        "Under a contribution objective a parameter that sizes the position",
        "so a keep_fraction above 1 - perturb_pct / 100 refuses every strategy that declares one",
    ):
        assert fact in plan_module.RESEARCH_GATES and fact in seen[0].system, fact


def test_the_prompt_carries_no_card_metric_no_certificate_and_no_strategy_source(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_card(store, metric=float(MEASURED))
    (hypothesis_dir(ws, HYP_ID) / "strategy.py").write_text(
        f"# {SECRET}\nclass Strategy: ...\n", encoding="utf-8"
    )
    (hypothesis_dir(ws, HYP_ID) / "results.tsv").write_text(
        f"sha7\tmetric\n0123456\t{MEASURED}\n", encoding="utf-8"
    )
    certificates = certificates_dir(ws, HYP_ID)
    certificates.mkdir(parents=True)
    (certificates / "abc1234-9-p1-e1.231.0.yaml").write_text(
        f"verdict: pass\nobjective: {{id: net_edge_bps, value: {MEASURED}}}\n", encoding="utf-8"
    )
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    prompt = f"{seen[0].system}\n{seen[0].user}"
    assert SECRET not in prompt
    assert MEASURED not in prompt
    assert "verdict" not in prompt
    assert "snap1" not in prompt
    assert "class Strategy" not in prompt
    assert "best_metric" not in prompt


def test_the_planner_is_shown_the_pinned_bytes_not_a_since_edited_file(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`hypothesis_sha` names what the planner saw, so it is what the planner is given."""
    path = ws.path("hypotheses", HYP_ID, "hypothesis.yaml")
    pinned_sha = show(ws, store, HYP_ID).hypothesis_sha
    path.write_text(
        path.read_text(encoding="utf-8").replace(
            "revert to a rolling mean", f"revert to a rolling mean, {SECRET}"
        ),
        encoding="utf-8",
    )
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.inputs.hypothesis_sha == pinned_sha
    assert SECRET not in seen[0].system


CORRECTED = {
    "id": "deflated_edge",
    "stage": "cert",
    "params": pairs({"min_probability": 0.9}),
    "rationale": "the search correction for a per-trade edge",
}
"""The demo hypothesis's search correction, as a planner would add it to the usable plan."""


def test_the_trial_count_is_the_search_the_plan_will_be_read_against(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_card(store, metric=1.0, seq=1)
    a_card(store, metric=2.0, seq=2)
    script(ws, certify_plan=[answer(gates=gates_of(CORRECTED))])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.inputs.n_trials == 2
    assert '"n_trials": 2' in seen[0].user


def test_the_planner_is_told_the_looks_its_lineage_has_taken_and_what_its_threshold_bounds(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """How many certificates the lineage made at the certification window is a dynamic
    input, beside the trial count; what the threshold bounds across them is an invariant,
    stated as the fact it is — no rule moves the threshold with the count, which stays the
    planner's to weigh. The look taken here was judged under no correction at all, so the
    bound is the sum of each look's own complement, never `L` times the one being set: the
    planner is told the looks behind it were judged by their own plans' thresholds, which it
    is not shown, where their corrections judged, and by none where a plan carried no
    correction or its correction skipped, which passes — so a plan that carries the correction
    is not told a look it held to nothing was held to its threshold."""
    pin = show(ws, store, HYP_ID).hypothesis_sha
    store.connection.execute(
        "INSERT INTO certificates (hyp_id, hypothesis_sha, strategy_sha, plan_version,"
        " nautilus_version, snapshot_id, criteria_version, gates, n_trials, verdict, path,"
        " created_at) VALUES (?, ?, ?, 1, '1.231.0', 's1', '0.1.0', ?, 1, 'fail', 'p',"
        " '2026-01-01T00:00:00+00:00')",
        (HYP_ID, pin, "b" * 64, '[{"id": "embargoed_window", "stage": "cert", "pass": false}]'),
    )
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.inputs.looks == 1
    assert '"looks": 1' in seen[0].user
    assert (
        "looks is how many certificates this hypothesis's lineage — every registered "
        "hypothesis joined to it by derived_from, either way — has already made that read a "
        "window sharing a day with the certification window its subject is read on — the one "
        "declared by the file the research run that carded the subject pinned, the subject "
        "being its best or the card a certification names, which is the window of the "
        "hypothesis you are shown unless a re-pin moved it and no run under the new file has "
        "carded the subject since — one whose own window cannot be read counting as one that "
        "did and one struck on a snapshot that could not support a claim reading none, so the "
        "subject's next certificate is look L = looks + 1. Each look already taken was "
        "judged under the plan its own hypothesis had pinned when it was made: its search "
        "correction judged it by that plan's threshold where it judged, and by none where "
        "that plan carried no correction or the correction skipped — a skip judges nothing "
        "and passes, as the correction does while fewer than two cards of the search ran and "
        "traded, among other cases. You are not shown those thresholds, nor which looks "
        "skipped. deflated_edge judges by the threshold you set — raised for its own readings "
        "of the search, below — at every look this plan "
        "judges where it judges, and by none where it skips. So where every look's correction "
        "resampled the trials' series, the lineage's chance of a "
        "false pass over its looks at that window is at most the sum, over every look, of "
        "1 − the threshold its correction judged it by, counting 1 for a look whose "
        "correction judged nothing: each look this plan judges adds 1 − threshold where the "
        "correction judges and up to 1 where it skips, and the sum is L × (1 − threshold) "
        "only where every look's correction judged by the threshold you set"
    ) in seen[0].system
    assert (
        "it falls back to the expected maximum of the search from the trials' spread, which "
        "holds no such size"
    ) in seen[0].system, "the planner is told the fallback holds no size"
    assert (
        "Struck as each was, at its own level, the chance runs above that: over S readings "
        "all struck this way it stays under 1 − threshold^(1 + ln S)"
    ) in seen[0].system, "the planner is told what its threshold bounds across readings"
    assert (
        "Readings struck before kanso priced them were held to the threshold itself, so they "
        "add their whole share"
    ) in seen[0].system, "and that readings recorded before the rule can exceed that bound"
    assert '"readings": 0' in seen[0].user and '"readings_bound": 0.0' in seen[0].user
    assert "held to the threshold you set at every look," not in seen[0].system
    assert "is held to the threshold you set at every look this plan judges" not in (
        seen[0].system
    ), "a correction that skips holds a look to no threshold"
    assert "or to none where that plan carried no correction;" not in seen[0].system
    assert "over L looks at that window is at most L × (1 − threshold)" not in seen[0].system


def test_the_planner_is_shown_the_readings_its_correction_made_and_the_chance_they_bound(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two readings of the search at five and ten draws, struck at 0.95 and at the level the
    second was raised to: the plan records them and the chance a search of noise passed either,
    and the planner is shown both beside the looks."""
    from kanso.certify.looks import STALLED
    from kanso.criteria.gates import priced

    second = priced(10, [Reading(5, 0.95)], 0.95)
    for trials, level in ((5, 0.95), (10, second.level)):
        evidence = {"trials": trials, "level": level}
        store.event(
            STALLED,
            HYP_ID,
            {"precheck": {"gate": "deflated_edge", "judged": True, "evidence": evidence}},
        )
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.inputs.readings == 2
    assert written.inputs.readings_bound == pytest.approx(second.family_wise)
    assert f'"readings_bound": {written.inputs.readings_bound}' in seen[0].user


def test_a_sleeve_book_records_no_member_readings_and_is_told_only_its_own_selection_null(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A book's `derived_from` names every member's lineage, so `looks.readings` over it
    interleaves unrelated sleeves' stalls and certificates, while `_deflated_book` prices the
    book's draws directly in `selection_null` and holds `1 − p` to the unraised threshold: a
    book's plan records `readings = 0` and `readings_bound = 0.0`, and its invariants state the
    joint selection null rather than a sleeve's reality check, fallback or `threshold^(1/S)`."""
    from kanso.certify import run as cert_run
    from kanso.certify.looks import STALLED
    from kanso.certify.looks import readings as readings_of
    from kanso.schemas import PlannedGate
    from tests.criteria.builders import build_run

    base = yaml.safe_load(ws.path("hypotheses", HYP_ID, "hypothesis.yaml").read_text("utf-8"))
    contribution = {
        "objective": {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
        "constraints": [
            {"id": "strategy_integrity", "params": {}},
            {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.0}},
        ],
    }
    for seq, member_id in enumerate(("demo_one", "demo_two"), start=1):
        directory = ws.path("hypotheses", member_id)
        directory.mkdir(parents=True)
        path = directory / "hypothesis.yaml"
        path.write_text(
            yaml.safe_dump({**base, **contribution, "id": member_id}, sort_keys=False),
            encoding="utf-8",
        )
        add(ws, store, path)
        pin = str(show(ws, store, member_id).hypothesis_sha)
        run = records.insert(
            store,
            RunRecord.model_validate(
                {
                    "run_id": f"run-member-{seq}",
                    "hyp_id": member_id,
                    "tag": f"20240102-{seq}",
                    "lane": "op",
                    "dir": f"runs/op/{member_id}",
                    "base_sha": "a" * 64,
                    "hypothesis_sha": pin,
                    "program_sha": "a" * 64,
                    "snapshot_id": "snap1",
                    "criteria_version": "0.1.0",
                    "card_budget_s": 60.0,
                    "baseline_wall_s": 1.0,
                    "baseline_peak_mem_gb": 0.5,
                    "started_at": datetime(2024, 1, 2, tzinfo=UTC),
                }
            ),
        )
        sha = store.put_blob(f"# member {seq}\n".encode())
        records.record_card(
            store,
            run,
            Card.model_validate(
                {
                    "run_id": run.run_id,
                    "lane": "op",
                    "strategy_sha": sha,
                    "metric": 2.0,
                    "metric_se": 0.5,
                    "n_trials": 1,
                    "n_trades": 40,
                    "wall_s": 1.0,
                    "peak_mem_gb": 0.5,
                    "status": "keep",
                    "desc": "member",
                    "venue_model": resolve_venue_model("SIM", max_leverage=1.0),
                    "created_at": datetime(2024, 1, 2, tzinfo=UTC),
                }
            ),
        )
        records.set_best(store, run, sha, 2.0)
        records.close(store, run)
        store.event(
            STALLED,
            member_id,
            {
                "precheck": {
                    "gate": "deflated_contribution",
                    "judged": True,
                    "evidence": {"trials": 3 * seq, "level": 0.95},
                }
            },
        )
    member_pin = str(show(ws, store, "demo_one").hypothesis_sha)
    cert_gates = (
        '[{"id": "deflated_contribution", "stage": "cert", "pass": false, '
        '"params": {"min_probability": 0.95}, "evidence": {"trials": 4, "level": 0.96}}]'
    )
    store.connection.execute(
        "INSERT INTO certificates (hyp_id, hypothesis_sha, strategy_sha, plan_version,"
        " nautilus_version, snapshot_id, criteria_version, gates, n_trials, verdict, path,"
        " created_at) VALUES ('demo_one', ?, ?, 1, '1.231.0', 's1', '0.1.0', ?, 4, 'fail', 'p',"
        " '2026-01-01T00:00:00+00:00')",
        (member_pin, "b" * 64, cert_gates),
    )
    assert len(readings_of(store, "demo_one", "deflated_contribution")) == 2

    evidence = b"# fixed before reading member research\n"
    (ws.root / "evidence").mkdir(exist_ok=True)
    (ws.root / "evidence" / "book.md").write_bytes(evidence)
    book_doc = {
        **{key: value for key, value in base.items() if key != "costs"},
        **contribution,
        "id": "demo_book",
        "members": ["demo_one", "demo_two"],
        "derived_from": ["demo_one", "demo_two"],
        "construct": {"id": "sleeve_book", "params": {"weighting": "inverse_vol"}},
        "prior_trials": {
            "count": 1,
            "source": "evidence/book.md",
            "sha256": sha256(evidence).hexdigest(),
        },
    }
    book_dir = ws.path("hypotheses", "demo_book")
    book_dir.mkdir(parents=True)
    book_path = book_dir / "hypothesis.yaml"
    book_path.write_text(yaml.safe_dump(book_doc, sort_keys=False), encoding="utf-8")
    add(ws, store, book_path)
    book_gates = gates_of(
        {
            "id": "deflated_contribution",
            "stage": "cert",
            "params": pairs({"min_probability": 0.95}),
            "rationale": "book selection null",
        },
        {
            "id": "entry_timing",
            "stage": "cert",
            "params": pairs({"max_p": 0.05}),
            "rationale": "required on a contribution",
        },
    )
    script(ws, certify_plan=[answer(gates=book_gates)])
    seen = prompts(monkeypatch)

    written = plan(ws, store, "demo_book")

    assert (written.inputs.n_trials, written.inputs.prior_trials, written.inputs.looks) == (2, 1, 1)
    assert (written.inputs.readings, written.inputs.readings_bound) == (0, 0.0)
    assert '"readings": 0' in seen[0].user and '"readings_bound": 0.0' in seen[0].user
    book_hyp = load_yaml(Hypothesis, book_path)
    stated = plan_module._invariants(book_hyp)
    assert plan_module.BOOK in stated["rules"]
    for sleeve_only in (
        "studentized reality check",
        "expected maximum",
        "threshold^(1/S)",
        "1 − threshold^(1 + ln S)",
        "raised for its own readings",
    ):
        assert not any(sleeve_only in rule for rule in stated["rules"]), sleeve_only
    for absent in (
        "studentized reality check",
        "expected maximum",
        "1 − threshold^(1 + ln S)",
        "raised for its own readings",
    ):
        assert absent not in seen[0].system, absent
    assert (
        "readings and readings_bound are 0 on a book, and the threshold is not raised across "
        "readings"
    ) in seen[0].system
    assert "against a joint selection null" in seen[0].system

    planned = PlannedGate(
        id="deflated_contribution",
        stage="cert",
        params={"min_probability": 0.95},
        rationale="book selection null",
    )
    researched = cert_run._Researched(build_run((1.0, 2.0, 3.0, 4.0)), None, None)
    book_ctx = cert_run._research_context(
        store, book_hyp, planned, "snap1", "c" * 64, researched, 4
    )
    member_hyp = load_yaml(Hypothesis, ws.path("hypotheses", "demo_one", "hypothesis.yaml"))
    member_ctx = cert_run._research_context(
        store, member_hyp, planned, "snap1", "c" * 64, researched, 4
    )
    assert book_ctx.readings == ()
    assert len(member_ctx.readings) == 2


def a_forward_read(store: StateStore, of: str, last: date, *, via: str = "replay") -> None:
    """A read of the demo's forward window from its start to `last`, as an earlier kanso's
    replay or stage recorded one."""
    store.event(
        "forward_read",
        HYP_ID,
        {
            "via": via,
            "of": of,
            "target": of,
            "where": "node",
            "session": of,
            "forward_start": "2025-06-02",
            "first": "2025-06-02",
            "last": last.isoformat(),
        },
    )


def test_the_planner_is_shown_no_forward_look_and_the_plan_records_none(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan holds cert gates alone, and none judges the forward window: however many reads
    of it an earlier kanso recorded, the planner is not shown a count and the plan records
    none."""
    a_forward_read(store, "demo_mr@1", date(2025, 6, 20), via="stage")
    a_forward_read(store, "session-1", date(2025, 8, 1))
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.inputs.forward_looks == 0
    assert "forward_looks" not in seen[0].user
    assert "forward_looks" not in seen[0].system
    assert read_plan(ws, HYP_ID) == written


def test_the_planner_is_told_which_gate_corrects_its_search_and_from_when(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The gate follows from the objective, which is the cached prefix; whether it is
    required follows from the trial count, which is not."""
    script(ws, certify_plan=[answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    assert (
        "when n_trials + prior_trials is 2 or more, deflated_edge is required as well and may "
        "not be excluded: it is the search correction for this hypothesis's objective, "
        "net_edge_bps"
    ) in seen[0].system
    assert (
        "prior_trials is how many settings the hypothesis and those it derives from declare "
        "were tried outside kanso"
    ) in seen[0].system
    assert (
        "where the toolbox says a deflation gate is required from the second card, the second "
        "card is the second of n_trials + prior_trials"
    ) in seen[0].system, "the library's words count cards, and the rule counts a grid too"


def declare_grid(ws: Workspace, store: StateStore, count: int) -> None:
    """Re-pin the demo hypothesis stating an offline grid of `count` settings, with its
    evidence copied into the workspace."""
    body = f"# pre-registered: {count} settings\n".encode()
    (ws.root / "evidence").mkdir(exist_ok=True)
    (ws.root / "evidence" / "grid.md").write_bytes(body)
    path = ws.path("hypotheses", HYP_ID, "hypothesis.yaml")
    block = f"{{count: {count}, source: evidence/grid.md, sha256: {sha256(body).hexdigest()}}}"
    path.write_text(path.read_text(encoding="utf-8") + f"prior_trials: {block}\n", "utf-8")
    add(ws, store, path)


def test_a_declared_grid_is_part_of_the_search_the_plan_is_read_against(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One card behind a grid of 27 is the best of 28: the plan carries the correction, the
    planner is told both counts and the plan records them apart, kanso's cards in `n_trials`."""
    declare_grid(ws, store, 27)
    a_card(store, metric=1.0, seq=1)
    script(ws, certify_plan=[answer(), answer(gates=gates_of(CORRECTED))])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert len(seen) == 2, "the first answer left the correction out"
    assert '"n_trials": 1' in seen[0].user
    assert '"prior_trials": 27' in seen[0].user
    assert "reach 2 together (they are 28)" in seen[1].user
    assert (written.inputs.n_trials, written.inputs.prior_trials) == (1, 27)
    assert "deflated_edge" in [gate.id for gate in written.gates]
    bare = written.model_dump(mode="json", by_alias=True)
    bare["gates"] = [gate for gate in bare["gates"] if gate["id"] != "deflated_edge"]
    with pytest.raises(ValidationError, match=r"\(they are 28\)"):
        lib.validate_plan(bare, the_hypothesis(ws), ws.config.research.folds)
    bare["inputs"]["prior_trials"] = 0
    lib.validate_plan(bare, the_hypothesis(ws), ws.config.research.folds)


def test_a_plan_behind_a_search_that_leaves_out_its_correction_is_retried(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    a_card(store, metric=1.0, seq=1)
    a_card(store, metric=2.0, seq=2)
    script(ws, certify_plan=[answer(), answer(gates=gates_of(CORRECTED))])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert len(seen) == 2
    assert "deflated_edge is the search correction for net_edge_bps" in seen[1].user
    assert "deflated_edge" in [gate.id for gate in written.gates]
    assert written.gates[-1].params == {"min_probability": 0.9}, "the threshold is the model's"


def test_a_plan_pinned_before_the_search_is_refused_once_there_is_one(
    ws: Workspace, store: StateStore
) -> None:
    """A plan made behind one trial is not a plan for the best of two: it is refused where
    it is read, `cert run` included, with the replan that writes one."""
    a_card(store, metric=1.0, seq=1)
    script(ws, certify_plan=[answer(), answer(gates=gates_of(CORRECTED))])
    first = plan(ws, store, HYP_ID)
    assert "deflated_edge" not in [gate.id for gate in first.gates]
    a_card(store, metric=2.0, seq=2)

    with pytest.raises(ValidationError) as refused:
        plan(ws, store, HYP_ID)

    assert "deflated_edge is the search correction for net_edge_bps" in refused.value.message
    assert refused.value.remedy == f"run `kanso cert plan {HYP_ID} --replan` to plan again"
    replanned = plan(ws, store, HYP_ID, replan=True)
    assert "deflated_edge" in [gate.id for gate in replanned.gates]


def test_a_gate_with_no_implementation_is_not_offered_to_the_planner(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch, withheld: str
) -> None:
    script(ws, certify_plan=[answer(gates=gates_of(drop=withheld))])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    assert withheld not in plan_module.plannable()
    assert withheld not in seen[0].system
    assert "bootstrap" in plan_module.plannable()
    assert "max_drawdown" not in plan_module.plannable(), "a plan holds cert gates alone"


# --- data availability -------------------------------------------------------


def test_availability_reports_the_universe_one_span_per_type(ws: Workspace) -> None:
    a_dataset(ws, span=(date(2024, 1, 1), date(2024, 6, 30)))
    a_dataset(ws, span=(date(2024, 7, 1), date(2024, 12, 31)))
    a_dataset(ws, type="quote", resolution=None, span=(date(2024, 3, 1), date(2024, 9, 30)))
    a_dataset(ws, instrument="OTHER.SIM", type="trade", resolution=None)
    hyp = the_hypothesis(ws)

    reported = availability(ws, hyp)

    assert reported.types == ["bar", "quote"]
    assert reported.spans["bar"].start == datetime(2024, 1, 1, tzinfo=UTC)
    assert reported.spans["bar"].end == datetime(2024, 12, 31, tzinfo=UTC)
    assert reported.spans["quote"].start == datetime(2024, 3, 1, tzinfo=UTC)


def test_availability_is_empty_when_the_workspace_holds_nothing(ws: Workspace) -> None:
    reported = availability(ws, the_hypothesis(ws))
    assert reported.types == []
    assert reported.spans == {}


def test_an_unbounded_range_reaches_the_prompt_as_null(ws: Workspace) -> None:
    """A prompt is JSON, and JSON has no infinity."""
    item = CriteriaItem.model_validate(
        {
            "id": "example",
            "kind": "gate",
            "stage": "cert",
            "meaningful_when": "an example with one open-ended range",
            "params": {"budget": "float"},
            "ranges": {"budget": [0, float("inf")]},
            "impl": "kanso.criteria.gates.example",
        }
    )

    assert lib.resolved_ranges(item, the_hypothesis(ws), 4) == {"budget": {"min": 0.0, "max": None}}


def test_the_parameters_the_planner_chose_survive_the_wire_whole(
    ws: Workspace, store: StateStore
) -> None:
    """The one failure the pairs shape exists to prevent, pinned.

    An object closed to additional properties is accepted by a provider and answered
    `{}`, so every gate would be pinned on its defaults and the certificate would claim
    a test nobody chose. This asserts the chosen values arrive, of every type a cert gate
    takes.
    """
    script(ws, certify_plan=[answer()])

    written = plan(ws, store, HYP_ID)

    chosen = {gate.id: gate.params for gate in written.gates}
    assert chosen["bootstrap"] == {"n": 1000}
    assert chosen["embargoed_window"] == {"min_fraction": 0.5}
    assert chosen["research_plateau"] == {"perturb_pct": 10.0, "keep_fraction": 0.0}


# --- the answer is checked before it is believed ------------------------------


def test_a_rejected_plan_is_retried_with_the_reasons(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    script(ws, certify_plan=[answer(gates=gates_of(drop="publication_lag")), answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    assert written.plan_version == 1
    assert len(seen) == 2
    assert seen[0].system == seen[1].system
    assert "publication_lag is a structural invariant" in seen[1].user
    assert store.connection.execute("SELECT COUNT(*) c FROM spend").fetchone()["c"] == 2


def test_a_second_invalid_plan_fails_the_step(ws: Workspace, store: StateStore) -> None:
    script(ws, certify_plan=[answer(gates=gates_of(drop="publication_lag"))])

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert "in 2 attempts" in refused.value.message
    assert read_plan(ws, HYP_ID) is None
    assert store.connection.execute("SELECT COUNT(*) c FROM plans").fetchone()["c"] == 0


def test_without_a_scripted_answer_the_step_refuses(ws: Workspace, store: StateStore) -> None:
    """There is no default plan: an unusable model is a refusal, not a fallback."""
    script(ws)

    with pytest.raises(PreconditionError):
        plan(ws, store, HYP_ID)


@pytest.mark.parametrize(
    ("given", "complaint"),
    [
        ({"gates": gates_of(drop="publication_lag")}, "is a structural invariant"),
        (
            {
                "gates": gates_of(
                    {"id": "live_drift", "stage": "cert", "params": pairs(), "rationale": "drift"}
                )
            },
            "gates.live_drift: is not a gate in the toolbox",
        ),
        ({"gates": replacing("bootstrap", params=pairs({"n": 5}))}, "outside the range"),
        (
            {
                "gates": gates_of(
                    {"id": "vibes", "stage": "cert", "params": pairs(), "rationale": "hunch"}
                )
            },
            "gates.vibes: is not a gate in the toolbox",
        ),
        (
            {
                "gates": gates_of(
                    {
                        "id": "net_edge_bps",
                        "stage": "cert",
                        "params": pairs(),
                        "rationale": "objective",
                    }
                )
            },
            "is not a gate in the toolbox",
        ),
        ({"gates": replacing("bootstrap", stage="paper")}, "'paper' is not one of 'cert'"),
        (
            {
                "gates": gates_of(
                    {
                        "id": "bootstrap",
                        "stage": "cert",
                        "params": pairs({"n": 200}),
                        "rationale": "again",
                    }
                )
            },
            "gates.bootstrap: is named twice",
        ),
        (
            {"excluded": [{"id": "vibes", "reason": "not real"}]},
            "excluded.vibes: is not a gate in the toolbox",
        ),
        (
            {"excluded": [{"id": "embargoed_window", "reason": "slow"}]},
            "is required and cannot be left out",
        ),
        (
            {"excluded": [{"id": "bootstrap", "reason": "already in the plan"}]},
            "is both included and excluded",
        ),
        (
            {"gates": replacing("bootstrap", params=pairs({"n": [1000]}))},
            "expected number or string or boolean, got array",
        ),
        (
            {"gates": replacing("bootstrap", id="Bootstrap")},
            "the answer is not a plan",
        ),
    ],
)
def test_an_unusable_plan_is_refused_with_the_reason(
    ws: Workspace, store: StateStore, given: dict[str, Any], complaint: str
) -> None:
    script(ws, certify_plan=[answer(**given)])

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert complaint in str(refused.value.remedy)


def test_a_plan_naming_a_gate_with_no_implementation_is_refused(
    ws: Workspace, store: StateStore, withheld: str
) -> None:
    """A certificate must never claim a test that could not have run."""
    named = answer(
        gates=gates_of(
            {
                "id": withheld,
                "stage": "cert",
                "params": pairs({"tolerance_s": 0}),
                "rationale": "availability is load-bearing",
            },
            drop=withheld,
        )
    )
    script(ws, certify_plan=[named])

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert f"gates.{withheld}: this version of kanso has no implementation for it" in str(
        refused.value.remedy
    )


def test_excluding_a_gate_with_no_implementation_is_refused(
    ws: Workspace, store: StateStore, withheld: str
) -> None:
    """It was never the planner's to exclude: it was never offered."""
    script(
        ws,
        certify_plan=[
            answer(
                gates=gates_of(drop=withheld),
                excluded=[{"id": withheld, "reason": "slow"}],
            )
        ],
    )

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert f"excluded.{withheld}: this version of kanso has no implementation" in str(
        refused.value.remedy
    )


def test_every_problem_in_a_plan_is_reported_at_once(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = answer(
        gates=[
            {"id": "vibes", "stage": "cert", "params": pairs(), "rationale": "hunch"},
            {
                "id": "bootstrap",
                "stage": "cert",
                "params": pairs({"n": 1}),
                "rationale": "out of its range",
            },
            {
                "id": "paper_forward",
                "stage": "cert",
                "params": pairs(),
                "rationale": "a paper gate",
            },
        ],
        excluded=[{"id": "embargoed_window", "reason": "slow"}],
    )
    script(ws, certify_plan=[broken, answer()])
    seen = prompts(monkeypatch)

    plan(ws, store, HYP_ID)

    assert seen[1].user.count("\n- ") >= 6


# --- the pin ------------------------------------------------------------------


def test_a_pinned_plan_this_version_cannot_run_is_refused_with_the_way_out(
    ws: Workspace, store: StateStore, withheld: str
) -> None:
    script(ws, certify_plan=[answer(gates=gates_of(drop=withheld))])
    written = plan(ws, store, HYP_ID)
    document = yaml.safe_load(plan_file(ws, HYP_ID).read_text(encoding="utf-8"))
    document["gates"].append(
        {"id": withheld, "stage": "cert", "params": {}, "rationale": "hand-written"}
    )
    plan_file(ws, HYP_ID).write_text(yaml.safe_dump(document), encoding="utf-8")

    with pytest.raises(ValidationError) as refused:
        plan(ws, store, HYP_ID)

    assert "is not one this kanso can run" in refused.value.message
    assert "--replan" in str(refused.value.remedy)
    assert written.plan_version == 1


RETIRED_GATE: dict[str, Any] = {
    "id": "parity_replay",
    "stage": "cert",
    "params": {"ts_ns": 0},
    "rationale": "required; the deployed code path must be the researched one",
}
"""A gate an earlier kanso required of every plan and this one no longer ships."""


def test_a_pinned_plan_naming_a_retired_gate_is_read_and_kept(
    ws: Workspace, store: StateStore
) -> None:
    """Every plan pinned before `parity_replay` left names it; none is refused for it, and
    none is replanned, which would move `plan_version` and add looks at the window."""
    script(ws, certify_plan=[answer()])
    plan(ws, store, HYP_ID)
    document = yaml.safe_load(plan_file(ws, HYP_ID).read_text(encoding="utf-8"))
    document["gates"].insert(2, RETIRED_GATE)
    plan_file(ws, HYP_ID).write_text(yaml.safe_dump(document), encoding="utf-8")

    kept = plan(ws, store, HYP_ID)

    assert kept.plan_version == 1
    assert "parity_replay" in [gate.id for gate in kept.gates]


def test_a_planner_naming_a_retired_gate_is_refused(ws: Workspace, store: StateStore) -> None:
    """The toolbox no longer holds it, so a new plan cannot claim it."""
    script(
        ws, certify_plan=[answer(gates=gates_of(RETIRED_GATE | {"params": pairs({"ts_ns": 0})}))]
    )

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert "gates.parity_replay: is not a gate in the toolbox" in str(refused.value.remedy)


def test_a_replan_replaces_a_plan_this_version_cannot_run(
    ws: Workspace, store: StateStore, withheld: str
) -> None:
    usable = answer(gates=gates_of(drop=withheld))
    script(ws, certify_plan=[usable, usable])
    plan(ws, store, HYP_ID)
    document = yaml.safe_load(plan_file(ws, HYP_ID).read_text(encoding="utf-8"))
    document["gates"].append(
        {"id": withheld, "stage": "cert", "params": {}, "rationale": "hand-written"}
    )
    plan_file(ws, HYP_ID).write_text(yaml.safe_dump(document), encoding="utf-8")

    replanned = plan(ws, store, HYP_ID, replan=True)

    assert withheld not in [gate.id for gate in replanned.gates]
    assert replanned.plan_version == 2


def test_a_plan_filed_under_another_hypothesis_is_refused(ws: Workspace, store: StateStore) -> None:
    script(ws, certify_plan=[answer()])
    plan(ws, store, HYP_ID)
    elsewhere = certificates_dir(ws, "other_hyp")
    elsewhere.mkdir(parents=True)
    (elsewhere / PLAN_FILE).write_text(
        plan_file(ws, HYP_ID).read_text(encoding="utf-8"), encoding="utf-8"
    )

    with pytest.raises(ValidationError) as refused:
        read_plan(ws, "other_hyp")

    assert "is the plan of demo_mr" in refused.value.message


# --- preconditions ------------------------------------------------------------


def test_an_unclassified_hypothesis_is_refused(ws: Workspace, store: StateStore) -> None:
    directory = ws.path("hypotheses", "draft_one")
    directory.mkdir(parents=True)
    path = directory / "hypothesis.yaml"
    path.write_text(DRAFT, encoding="utf-8")
    add(ws, store, path)
    script(ws, certify_plan=[answer()])

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, "draft_one")

    assert "is not classified" in refused.value.message
    assert "kanso classify draft_one" in str(refused.value.remedy)


def test_a_hypothesis_whose_pin_is_gone_is_refused(ws: Workspace, store: StateStore) -> None:
    store.connection.execute(
        "UPDATE hypotheses SET hypothesis_sha = NULL WHERE hyp_id = ?", (HYP_ID,)
    )
    script(ws, certify_plan=[answer()])

    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, HYP_ID)

    assert "no pinned hypothesis" in refused.value.message


def test_an_unregistered_hypothesis_is_refused(ws: Workspace, store: StateStore) -> None:
    with pytest.raises(PreconditionError) as refused:
        plan(ws, store, "never_added")

    assert "is not a registered hypothesis" in refused.value.message


# --- the shipped demo ---------------------------------------------------------


def test_the_shipped_demo_script_plans_the_demo_hypothesis(
    ws: Workspace, store: StateStore
) -> None:
    """`kanso init --demo` must plan with no provider key, no network and no cost."""
    scripted = yaml.safe_load((TEMPLATES / "demo" / "responses.yaml").read_text(encoding="utf-8"))
    assert ws.path("mock", "responses.yaml").read_text(encoding="utf-8") == (
        (TEMPLATES / "demo" / "responses.yaml").read_text(encoding="utf-8")
    )

    written = plan(ws, store, HYP_ID)

    assert [gate.id for gate in written.gates] == [
        gate["id"] for gate in scripted["certify_plan"][0]["gates"]
    ]


def test_a_sharpe_s_invariants_require_entry_timing_from_the_first_plan() -> None:
    """Whether a contribution or a Sharpe carries the timing test follows from its objective
    alone, so it is folded into `required_gates` and stated as a rule; a per-trade edge is told
    nothing of it, and the gate stays in its toolbox to choose."""
    from tests.criteria.builders import make_hyp

    sharpe = make_hyp(
        horizon="1d", objective={"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    edge = make_hyp()

    stated = plan_module._invariants(sharpe)
    told = plan_module._invariants(edge)

    assert "entry_timing" in stated["required_gates"]
    (rule,) = [rule for rule in stated["rules"] if rule.startswith("entry_timing")]
    assert "wf_sharpe_net" in rule and "may not be excluded" in rule
    assert "entry_timing" not in told["required_gates"]
    assert not any("entry_timing" in rule for rule in told["rules"])
    assert "entry_timing" in {item["id"] for item in plan_module._toolbox(edge, 4)}


def test_a_plan_pinned_with_paper_and_live_gates_is_read_and_kept_whatever_they_hold(
    ws: Workspace, store: StateStore
) -> None:
    """A plan pinned before plans held cert gates alone carries paper and live gates — one of
    them half set, another missing, one excluded — which the toolbox has since retired, and
    none of that is held against it: it is read and kept, never refused or replanned for a
    gate it no longer holds."""
    script(ws, certify_plan=[answer()])
    plan(ws, store, HYP_ID)
    document = yaml.safe_load(plan_file(ws, HYP_ID).read_text(encoding="utf-8"))
    document["gates"] += [
        {
            "id": "paper_forward",
            "stage": "paper",
            "params": {"min_duration": "30d"},
            "rationale": "forward evidence",
        },
        {"id": "live_drift", "stage": "live", "params": {}, "rationale": "drift"},
    ]
    document["excluded"].append({"id": "daily_loss_kill", "reason": "no live capital yet"})
    plan_file(ws, HYP_ID).write_text(yaml.safe_dump(document), encoding="utf-8")

    kept = plan(ws, store, HYP_ID)

    assert [gate.id for gate in kept.stage_gates("paper")] == ["paper_forward"]
    assert [gate.id for gate in kept.stage_gates("live")] == ["live_drift"]
    assert kept.plan_version == 1
    lib.validate_plan(kept, the_hypothesis(ws), 4)


def test_a_forecast_s_invariants_require_its_hold_out_at_its_family_s_level() -> None:
    """Every skill is guarded by `holdout_skill`, so a forecast's plan carries it from the first
    plan on; the rule says what it judges and the level the family the file declares divides
    `max_p` to, and a file declaring none is told it judges at `max_p` itself."""
    from tests.criteria.forecasts import FORECAST_HYPOTHESIS, make_forecast_hyp

    objective = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}
    alone = make_forecast_hyp(objective=objective)
    family = {**FORECAST_HYPOTHESIS["forecast"], "family": {"id": "rv_family", "size": 4}}
    shared = make_forecast_hyp(objective=objective, forecast=family)

    stated = plan_module._invariants(alone)
    (rule,) = [rule for rule in stated["rules"] if rule.startswith("holdout_skill")]
    assert "holdout_skill" in stated["required_gates"]
    assert "skill_qlike" in rule and "may not be excluded" in rule
    assert "declares no forecast family, so it judges at max_p itself" in rule
    assert "That p is never under 0.001, the smallest its bootstrap reads" in rule
    assert "a max_p under 0.001 would fail every forecaster and is refused" in rule
    assert "drift" not in rule, "an absolute objective's reason is not a forecast's"
    (told,) = [rule for rule in plan_module._invariants(shared)["rules"] if "holdout_skill" in rule]
    assert "the forecast family rv_family of 4, so it judges at max_p / 4" in told
    assert "a max_p under 0.004 would fail every forecaster and is refused" in told
    assert (
        "looks_bound is the sum, over the looks already taken at that window, of the level each "
        "was judged at. The chance that a lineage with no skill passed one of them is at most "
        "that. A read that left no certificate is a look and adds nothing to the sum, since it "
        "certified nothing. This plan's look adds max_p over the family's size. Nothing applies "
        "the sum: a lower max_p at a later look is yours to set"
    ) in rule


def test_a_forecast_s_planner_is_shown_what_its_lineage_s_looks_bound() -> None:
    """Beside the count, in the half of the call that moves between plans: nought with no look,
    the sum of the levels they judged at after. A hypothesis that trades makes no hold-out test,
    so its planner is told of none."""
    from tests.criteria.builders import make_hyp
    from tests.criteria.forecasts import make_forecast_hyp

    objective = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}
    hyp = make_forecast_hyp(objective=objective)
    inputs = {
        "hypothesis_sha": "a" * 64,
        "construct": {"id": "forecast"},
        "data_availability": {"types": [], "spans": {}},
        "n_trials": 4,
    }

    def shown(of: Hypothesis, **taken: Any) -> dict[str, Any]:
        held = PlanInputs.model_validate({**inputs, **taken})
        return dict(plan_module._call_inputs(of, held, 4, lambda answer: []).dynamic)

    assert (shown(hyp)["looks"], shown(hyp)["looks_bound"]) == (0, 0.0)
    assert shown(hyp, looks=2, looks_bound=0.02)["looks_bound"] == 0.02
    trading = make_hyp()
    assert "looks_bound" not in shown(trading, looks=2)


def test_a_plan_records_what_the_looks_before_it_bound(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Off the same count the looks are: one look whose hold-out test judged at 0.01."""
    pin = show(ws, store, HYP_ID).hypothesis_sha
    store.connection.execute(
        "INSERT INTO certificates (hyp_id, hypothesis_sha, strategy_sha, plan_version,"
        " nautilus_version, snapshot_id, criteria_version, gates, n_trials, verdict, path,"
        " created_at) VALUES (?, ?, ?, 1, '1.231.0', 's1', '0.1.0', ?, 1, 'fail', 'p',"
        " '2026-01-01T00:00:00+00:00')",
        (
            HYP_ID,
            pin,
            "b" * 64,
            '[{"id": "holdout_skill", "stage": "cert", "pass": false,'
            ' "evidence": {"level": 0.01, "p": 0.4}}]',
        ),
    )
    script(ws, certify_plan=[answer()])

    written = plan(ws, store, HYP_ID)

    assert (written.inputs.looks, written.inputs.looks_bound) == (1, 0.01)


def test_only_a_forecast_s_planner_is_shown_the_shortfall() -> None:
    """`overfit_probability` takes `max_shortfall` for a forecast alone: its planner is shown the
    parameter, its range and what it spares and does not, and a trading planner none of it."""
    from tests.criteria.builders import make_hyp
    from tests.criteria.test_library import forecasting

    told = {gate["id"]: gate for gate in plan_module._toolbox(forecasting(), 4)}
    shown = told["overfit_probability"]
    assert shown["params"] == {"half_blocks": "int", "max_pbo": "float", "max_shortfall": "float"}
    assert shown["ranges"]["max_shortfall"] == {"min": 0.0, "max": 0.1}
    assert plan_module.SHORTFALL in plan_module._invariants(forecasting())["rules"]
    for fact in ("0 judges by ranks alone", "It says nothing of whether the skill"):
        assert fact in plan_module.SHORTFALL

    trading = make_hyp()
    (gate,) = [
        gate for gate in plan_module._toolbox(trading, 4) if gate["id"] == "overfit_probability"
    ]
    assert set(gate["params"]) == set(gate["ranges"]) == {"half_blocks", "max_pbo"}
    assert plan_module.SHORTFALL not in plan_module._invariants(trading)["rules"]


def test_a_forecast_plan_pinned_before_the_shortfall_existed_is_still_run() -> None:
    """A plan pinned with `half_blocks` and `max_pbo` alone is one this kanso can run, judged by
    ranks as it was; a planner answering now sets all three, or is sent back."""
    from tests.criteria.test_library import FORECAST_PLAN, forecasting

    ranked = {
        "id": "overfit_probability",
        "stage": "cert",
        "params": {"half_blocks": 4, "max_pbo": 0.2},
        "rationale": "a search of settings",
    }
    before = CertificationPlan.model_validate(
        {**FORECAST_PLAN, "gates": [*FORECAST_PLAN["gates"], ranked], "excluded": []}
    )
    plan_module._refuse_unusable(before, forecasting(), 4, 40)
    (problem,) = plan_module.complaints_about(before.gates, before.excluded, forecasting(), 4, 40)
    assert problem.startswith("gates.overfit_probability.max_shortfall: is not set")


def test_a_forecast_plan_pinned_without_its_hold_out_is_refused_with_the_way_out() -> None:
    """The check `cert plan` and `cert run` hold a pinned plan to: one without `holdout_skill`,
    or naming it without `max_p`, is not a plan this kanso can run, and the way out is to plan
    again; the reader did not choose its values, so it is not told they are theirs."""
    from tests.criteria.test_library import FORECAST_PLAN, forecasting

    def pinned(gates: list[dict[str, Any]]) -> CertificationPlan:
        return CertificationPlan.model_validate({**FORECAST_PLAN, "gates": gates})

    without = pinned([gate for gate in FORECAST_PLAN["gates"] if gate["id"] != "holdout_skill"])
    half = pinned(
        [
            {**gate, "params": {}} if gate["id"] == "holdout_skill" else gate
            for gate in FORECAST_PLAN["gates"]
        ]
    )
    for plan_pinned, problem in (
        (without, "holdout_skill is required for skill_qlike"),
        (half, "gates.holdout_skill.max_p"),
    ):
        with pytest.raises(ValidationError) as refused:
            plan_module._refuse_unusable(plan_pinned, forecasting(), 4, 40)
        assert "is not one this kanso can run" in refused.value.message
        assert problem in refused.value.message
        assert "yours" not in refused.value.message
        assert (
            refused.value.remedy
            == f"run `kanso cert plan {plan_pinned.hyp_id} --replan` to plan again"
        )
    plan_module._refuse_unusable(pinned(FORECAST_PLAN["gates"]), forecasting(), 4, 40)


def test_a_forecast_plan_pinned_at_a_hold_out_level_no_forecaster_can_pass_is_refused() -> None:
    """A `max_p` of 0.004 pinned for one of a family of five judges at 0.0008, under the smallest
    p the hold-out reads: `cert plan` and `cert run` refuse it as a plan this kanso cannot run,
    naming the smallest `max_p` the family admits, and the way out is to plan again."""
    from tests.criteria.test_library import family_of, holding_out

    pinned = CertificationPlan.model_validate(holding_out(0.004))
    with pytest.raises(ValidationError) as refused:
        plan_module._refuse_unusable(pinned, family_of(5), 4, 40)
    assert "is not one this kanso can run" in refused.value.message
    assert refused.value.message.endswith(
        "so the gate judges at 0.0008, under 0.001, the smallest p its test reads, and would "
        "fail every forecaster; a max_p of 0.005 or more can pass"
    )
    assert refused.value.remedy == f"run `kanso cert plan {pinned.hyp_id} --replan` to plan again"


def test_a_planner_naming_or_excluding_a_paper_gate_is_sent_back(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A plan holds what certification judges, and the toolbox has retired every paper and live
    gate: one is neither the planner's to name nor to exclude."""
    named = gates_of(
        {"id": "forward_holdout", "stage": "cert", "params": pairs(), "rationale": "r"}
    )
    left = [{"id": "paper_forward", "reason": "a paper gate"}]
    script(ws, certify_plan=[answer(gates=named, excluded=left), answer()])
    seen = prompts(monkeypatch)

    written = plan(ws, store, HYP_ID)

    told = seen[1].user
    assert "gates.forward_holdout: is not a gate in the toolbox" in told
    assert "excluded.paper_forward: is not a gate in the toolbox" in told
    assert written.stage_gates("paper") == []


def test_a_correction_pinned_without_its_threshold_is_refused_without_calling_it_the_reader_s(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Behind one card the correction is not required, so a plan may name it bare; once the
    search is two, the plan pinned so is refused with the replan, and its reader is not told
    the threshold is theirs. The planner, sent back on the replan for the same thing, is."""
    bare = {**CORRECTED, "params": pairs()}
    script(
        ws,
        certify_plan=[
            answer(gates=gates_of(bare)),
            answer(gates=gates_of(bare)),
            answer(gates=gates_of(CORRECTED)),
        ],
    )
    a_card(store, metric=1.0, seq=1)
    plan(ws, store, HYP_ID)
    a_card(store, metric=2.0, seq=2)

    with pytest.raises(ValidationError) as refused:
        plan(ws, store, HYP_ID)

    assert "gates.deflated_edge.min_probability: is not set" in refused.value.message
    assert "yours" not in refused.value.message, "the value is the planner's, not the reader's"
    assert refused.value.remedy == f"run `kanso cert plan {HYP_ID} --replan` to plan again"
    seen = prompts(monkeypatch)
    replanned = plan(ws, store, HYP_ID, replan=True)
    assert "the value is yours, inside its range" in seen[1].user, "the planner chose it"
    assert replanned.gates[-1].params == {"min_probability": 0.9}


DATED = (
    "costs: {commission_bps: 0.5, slippage_bps: 1.0, spread: dated, dated: [{instrument: "
    f"{INSTRUMENT}, from: 2023-01-02, pre: 9.0, open: 4.0, rth: 1.0, post: 9.0, n_sessions: 5, "
    "n_open: 25}]}"
)
"""The demo's costs as a dated spread, one row in force before its research window opens."""


def test_a_scenario_pinned_without_a_width_is_refused_on_a_dated_re_pin_without_calling_it_theirs(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nothing ties a plan to the pin it was made under, so a `cost_scenario` with no
    `fixed_bps`, admitted while the spread was fixed, is refused once the hypothesis is
    re-pinned to a dated one — with the replan, and without telling its reader the width is
    theirs. The planner, sent back on the replan for the same thing, is."""
    scenario = {
        "id": "cost_scenario",
        "stage": "cert",
        "params": pairs({"commission_bps": 2.0}),
        "rationale": "another account",
    }
    priced = {**scenario, "params": pairs({"commission_bps": 2.0, "fixed_bps": 10.0})}
    script(
        ws,
        certify_plan=[
            answer(gates=gates_of(scenario)),
            answer(gates=gates_of(scenario)),
            answer(gates=gates_of(priced)),
        ],
    )
    plan(ws, store, HYP_ID)
    path = ws.path("hypotheses", HYP_ID, "hypothesis.yaml")
    fixed = "costs: {commission_bps: 0.5, slippage_bps: 1.0, spread: fixed_bps, fixed_bps: 2}"
    path.write_text(path.read_text(encoding="utf-8").replace(fixed, DATED), encoding="utf-8")
    add(ws, store, path)

    with pytest.raises(ValidationError) as refused:
        plan(ws, store, HYP_ID)

    assert "gates.cost_scenario.fixed_bps: is not set" in refused.value.message
    assert "yours" not in refused.value.message, "the width is the planner's, not the reader's"
    assert refused.value.remedy == f"run `kanso cert plan {HYP_ID} --replan` to plan again"
    seen = prompts(monkeypatch)
    replanned = plan(ws, store, HYP_ID, replan=True)
    assert "the width is yours, above zero and inside its range" in seen[1].user, (
        "the planner chose it"
    )
    assert replanned.gates[-1].params == {"commission_bps": 2.0, "fixed_bps": 10.0}
