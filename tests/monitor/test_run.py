"""One monitoring pass: what it judges, what it moves, and what it refuses to move twice."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from typing import Any

import pytest

from kanso import inbox, monitor
from kanso.errors import PreconditionError
from kanso.portfolio import files as portfolio_files
from kanso.schemas import load_yaml, write_yaml
from kanso.state import StateStore
from kanso.strategy import files as strategy_files
from kanso.workspace import Workspace

from .builders import (
    CAPITAL,
    PLAN,
    RISING,
    STRATEGY_ID,
    WIDE,
    deploy,
    flat_run,
    hypothesis,
    pin_hypothesis,
    plan,
    portfolio,
    position,
    rising_run,
    run_over,
    version,
    write_book,
    write_plan,
    write_strategy,
)

EMBARGO, PAPER_FORWARD, FORWARD, LIVE_DRIFT = PLAN["gates"]

LOSS_GATE: list[dict[str, Any]] = [
    EMBARGO,
    PAPER_FORWARD,
    {"id": "daily_loss_kill", "stage": "live", "params": {}, "rationale": "the day's limit"},
]
"""A plan pinned before `forward_holdout` was required: the live stage is not held to it."""
BOTH_LIVE_GATES: list[dict[str, Any]] = [*PLAN["gates"], LOSS_GATE[2]]


class Recorder:
    """A stand-in for the portfolio's demote, so a pass can be observed without one."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int]] = []

    def __call__(self, ws: Workspace, store: StateStore, strategy: str, number: int) -> None:
        self.calls.append((strategy, number))


def _version_outcome(outcomes: list[monitor.Outcome]) -> monitor.Outcome:
    return next(outcome for outcome in outcomes if outcome.strategy is not None)


def _stage_outcome(outcomes: list[monitor.Outcome], stage: str) -> monitor.Outcome:
    return next(
        outcome for outcome in outcomes if outcome.strategy is None and outcome.stage == stage
    )


# --- the paper stage ----------------------------------------------------------


def test_a_version_passing_every_paper_gate_becomes_promotable(
    ws: Workspace, store: StateStore
) -> None:
    """The one decision the framework escalates rather than takes: real capital. Both paper
    gates pass: the window sits inside `paper_forward`'s band and `forward_holdout` has
    judged it above zero."""
    deploy(ws, store, run=rising_run(), value=RISING)

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    judged = _version_outcome(outcomes)
    assert judged.actions == ("promotable",)
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "promotable"
    row = store.connection.execute(
        "SELECT state FROM strategy_versions WHERE strategy_id = ?", (STRATEGY_ID,)
    ).fetchone()
    assert row["state"] == "promotable"
    entries = inbox.unread(store)
    assert [entry.kind for entry in entries] == ["promotable"]
    assert entries[0].subject == "demo_mr@1"


def test_a_version_already_promotable_is_not_escalated_again(
    ws: Workspace, store: StateStore
) -> None:
    """The pass runs every few minutes; an inbox repeating itself is one nobody reads."""
    deploy(ws, store, run=rising_run(), value=RISING)

    monitor.run_once(ws, store, demote=Recorder())
    second = monitor.run_once(ws, store, demote=Recorder())

    assert _version_outcome(second).actions == ()
    assert len(inbox.unread(store)) == 1


def test_a_version_that_has_not_waited_long_enough_is_left_on_paper(
    ws: Workspace, store: StateStore
) -> None:
    deploy(ws, store, run=flat_run(days=3))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert _version_outcome(outcomes).actions == ()
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "paper"
    assert inbox.unread(store) == []


def test_a_version_whose_every_paper_gate_skipped_is_not_promoted(
    ws: Workspace, store: StateStore
) -> None:
    """A version tested by nothing is not a version ready for money: here its expectation
    records no error, so neither `paper_forward` nor `forward_holdout` can strike a band or a
    forward error from it, and both skip."""
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan())
    write_strategy(ws, store, version(se=None))
    write_book(store, "paper", run=flat_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    judged = _version_outcome(outcomes)
    assert judged.passed and judged.judged == ()
    assert judged.actions == ()


def test_a_version_whose_forward_window_has_not_resolved_is_left_on_paper(
    ws: Workspace, store: StateStore
) -> None:
    """`paper_forward` passes, but the certified value is one error wide, so twenty forward
    days resolve nothing: `forward_holdout` fails, rather than skipping, until they do."""
    deploy(ws, store, run=rising_run(), value=RISING, se=RISING)

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    verdicts = {result.id: result for result in judged.gates}
    assert verdicts["paper_forward"].passed and verdicts["paper_forward"].skipped is None
    forward = verdicts["forward_holdout"]
    assert not forward.passed and forward.skipped is None
    assert forward.evidence["judged"] is False
    assert forward.evidence["periods"] == 20 < forward.evidence["required_periods"] == 55
    assert judged.actions == ()
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "paper"
    assert inbox.unread(store) == []


def test_a_plan_pinned_before_forward_holdout_marks_nothing_and_names_the_replan(
    ws: Workspace, store: StateStore
) -> None:
    """Under this plan `paper_forward` alone would make the version `promotable`, and nothing
    re-checks a pinned plan between `cert run` and a pass, so the pass holds it to the
    required paper gate itself. Its cert-stage shortfalls — no `publication_lag`, no search
    correction behind twelve trials — are none of a deployed version's business."""
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=[EMBARGO, PAPER_FORWARD, LIVE_DRIFT]))
    write_strategy(ws, store, version(value=RISING))
    write_book(store, "paper", run=rising_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    assert judged.skipped == (
        "its plan lacks forward_holdout; run `kanso cert plan demo_mr --replan`"
    )
    assert judged.gates == () and judged.actions == ()
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "paper"
    assert inbox.unread(store) == []


def test_a_plan_naming_forward_holdout_without_a_parameter_marks_nothing(
    ws: Workspace, store: StateStore
) -> None:
    """Half the rule judges nothing, and a gate that judges nothing passes."""
    halfway = [EMBARGO, PAPER_FORWARD, {**FORWARD, "params": {"resolve": 1.0}}, LIVE_DRIFT]
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=halfway))
    write_strategy(ws, store, version(value=RISING))
    write_book(store, "paper", run=rising_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    assert str(judged.skipped).startswith("its plan names forward_holdout, but min_fraction: ")
    assert str(judged.skipped).endswith("; run `kanso cert plan demo_mr --replan`")
    assert judged.gates == () and judged.actions == ()


@pytest.mark.parametrize("params", [{}, {"min_duration": "5d"}, {"horizon_mult": 5.0}])
def test_a_plan_naming_paper_forward_without_a_parameter_marks_nothing(
    ws: Workspace, store: StateStore, params: dict[str, Any]
) -> None:
    """`paper_forward` given half its rule skips, and a skip passes: the forward check, which
    passes this window, would be the only paper gate that judged, and the version would be
    `promotable` on the forward window alone — no band, no duration, no drawdown read."""
    bare = [EMBARGO, {**PAPER_FORWARD, "params": params}, FORWARD, LIVE_DRIFT]
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=bare))
    write_strategy(ws, store, version(value=RISING))
    write_book(store, "paper", run=rising_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    assert str(judged.skipped).startswith("its plan names paper_forward, but ")
    assert str(judged.skipped).endswith("; run `kanso cert plan demo_mr --replan`")
    assert "yours" not in str(judged.skipped), "the values are the planner's, not the reader's"
    assert judged.gates == () and judged.actions == ()
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "paper"
    assert inbox.unread(store) == []


def test_a_plan_whose_only_paper_gate_is_the_forward_check_marks_nothing(
    ws: Workspace, store: StateStore
) -> None:
    """The forward check stands beside `paper_forward`, never in its place: judged on the
    forward window alone, this version would be `promotable` with no band, no duration and
    its paper drawdown unread."""
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=[EMBARGO, FORWARD, LIVE_DRIFT]))
    write_strategy(ws, store, version(value=RISING))
    write_book(store, "paper", run=rising_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    assert judged.skipped == "its plan lacks paper_forward; run `kanso cert plan demo_mr --replan`"
    assert judged.gates == () and judged.actions == ()
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "paper"
    assert inbox.unread(store) == []


def test_a_version_already_promotable_keeps_its_mark_under_a_plan_without_the_forward_check(
    ws: Workspace, store: StateStore
) -> None:
    """A pass marks and never unmarks: a version marked `promotable` before `forward_holdout`
    existed stays so under its old plan, and nothing is escalated about it again — which is
    why the pages say only versions marked from this release on wait for the forward check."""
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=[EMBARGO, PAPER_FORWARD, LIVE_DRIFT]))
    write_strategy(ws, store, version(state="promotable", value=RISING))
    write_book(store, "paper", run=rising_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    assert judged.skipped == (
        "its plan lacks forward_holdout; run `kanso cert plan demo_mr --replan`"
    )
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "promotable"
    assert inbox.unread(store) == []


def test_a_redeploy_adds_a_window_both_paper_gates_read_and_restarts_nothing(
    ws: Workspace, store: StateStore
) -> None:
    """A redeploy closes one window and opens another; the monitor joins every window the
    version has closed on the stage since it first joined, so `paper_forward`'s clock runs from
    the first window's start and both paper gates read both windows."""
    deploy(ws, store, run=rising_run(), value=RISING, se=RISING)
    write_book(store, "paper", run=rising_run(start=date(2024, 3, 21)), session_id="session-2")

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    forward = next(result for result in judged.gates if result.id == "forward_holdout")
    assert forward.evidence["window"] == ["2024-03-01", "2024-04-09"]
    assert forward.evidence["periods"] == 40
    paper = next(result for result in judged.gates if result.id == "paper_forward")
    assert paper.evidence["elapsed_s"] == pytest.approx(40 * 86_400), "forty days, not twenty"
    assert paper.evidence["n_periods"] == 40


# --- the live stage -----------------------------------------------------------


def test_a_failing_live_gate_demotes_and_escalates(ws: Workspace, store: StateStore) -> None:
    demote = Recorder()
    deploy(ws, store, stage="live", state="live", value=1.5, live=((STRATEGY_ID, 1),))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert demote.calls == [(STRATEGY_ID, 1)]
    judged = _version_outcome(outcomes)
    assert judged.actions == ("demoted",)
    entries = inbox.unread(store)
    assert [entry.kind for entry in entries] == ["demoted"]
    assert "live_drift" in entries[0].summary


def test_the_daily_loss_halts_the_stage_and_does_not_demote(
    ws: Workspace, store: StateStore
) -> None:
    """Halting is the stronger act; demoting into a halted stage would change nothing."""
    demote = Recorder()
    losing = run_over(tuple([100.0] * 19 + [-5_000.0]))
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=LOSS_GATE))
    write_strategy(ws, store, version(state="live", se=WIDE))
    write_book(store, "live", run=losing)
    write_yaml(portfolio(live=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert demote.calls == []
    judged = _version_outcome(outcomes)
    assert judged.actions == ("halted",)
    assert portfolio_files.read(ws).stages.live.kill_switch is True
    assert [entry.kind for entry in inbox.unread(store)] == ["deploy_blocked"]


def test_a_daily_loss_beside_another_failure_halts_and_demotes(
    ws: Workspace, store: StateStore
) -> None:
    """The kill switch is the daily loss's; the other failure still demotes the version."""
    demote = Recorder()
    losing = run_over(tuple([100.0] * 19 + [-5_000.0]))
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=BOTH_LIVE_GATES))
    write_strategy(ws, store, version(state="live", value=1.5))
    write_book(store, "live", run=losing)
    write_yaml(portfolio(live=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert demote.calls == [(STRATEGY_ID, 1)]
    assert _version_outcome(outcomes).actions == ("halted", "demoted")
    summaries = {entry.kind: entry.summary for entry in inbox.unread(store)}
    assert "kill_switch" in summaries["demoted"]


def test_a_halted_stage_still_demotes_rather_than_deadlocking(
    ws: Workspace, store: StateStore
) -> None:
    """The switch and the demotion it triggers must not wait on each other."""
    demote = Recorder()
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan())
    write_strategy(ws, store, version(state="live", value=1.5))
    write_book(store, "live", run=flat_run())
    write_yaml(portfolio(live=((STRATEGY_ID, 1),), kill_live=True), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert demote.calls == [(STRATEGY_ID, 1)]
    assert _version_outcome(outcomes).actions == ("demoted",)


def test_a_stage_already_halted_is_not_halted_again(ws: Workspace, store: StateStore) -> None:
    demote = Recorder()
    losing = run_over(tuple([100.0] * 19 + [-5_000.0]))
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=LOSS_GATE))
    write_strategy(ws, store, version(state="live", se=WIDE))
    write_book(store, "live", run=losing)
    write_yaml(portfolio(live=((STRATEGY_ID, 1),), kill_live=True), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert _version_outcome(outcomes).actions == ()
    assert inbox.unread(store) == []


def test_a_live_book_inside_its_band_is_left_alone(ws: Workspace, store: StateStore) -> None:
    demote = Recorder()
    deploy(ws, store, stage="live", state="live", live=((STRATEGY_ID, 1),))

    outcomes = monitor.run_once(ws, store, demote=demote)

    assert demote.calls == []
    assert _version_outcome(outcomes).actions == ()


# --- stage exposure -----------------------------------------------------------


def test_exposure_inside_the_limits_reports_and_does_nothing(
    ws: Workspace, store: StateStore
) -> None:
    deploy(
        ws,
        store,
        positions=(position(qty=100.0),),
    )

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    exposure = _stage_outcome(outcomes, "paper").exposure
    assert exposure is not None
    assert exposure.gross == 1_000.0
    assert exposure.net == 1_000.0
    assert not exposure.breached
    assert portfolio_files.read(ws).stages.paper.kill_switch is False


def test_a_gross_breach_halts_the_stage_and_escalates(ws: Workspace, store: StateStore) -> None:
    """No per-order risk configuration can express this, so the pass is where it lives."""
    deploy(
        ws,
        store,
        value=1.5,
        positions=(position(qty=20_000.0),),
    )

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    stage = _stage_outcome(outcomes, "paper")
    assert stage.actions == ("halted",)
    assert stage.exposure is not None and stage.exposure.gross == 200_000.0
    assert portfolio_files.read(ws).stages.paper.kill_switch is True
    assert [entry.kind for entry in inbox.unread(store)] == ["deploy_blocked"]


def test_a_net_breach_is_judged_on_its_magnitude(ws: Workspace, store: StateStore) -> None:
    """A book that is short a great deal is as exposed as one that is long a great deal."""
    deploy(
        ws,
        store,
        positions=(position(qty=-20_000.0),),
        max_gross_pct=1_000.0,
    )

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    stage = _stage_outcome(outcomes, "paper")
    assert stage.exposure is not None and stage.exposure.net == -200_000.0
    assert stage.actions == ("halted",)


def test_gross_and_net_are_summed_over_every_version_on_the_stage(
    ws: Workspace, store: StateStore
) -> None:
    """No version sees the others, which is the whole reason this lives in the pass."""
    deploy(
        ws,
        store,
        value=1.5,
        positions=(position(instrument="AAA.XNAS", qty=6_000.0),),
        paper=((STRATEGY_ID, 1), ("other", 1)),
    )
    write_book(
        store,
        "paper",
        run=flat_run(),
        strategy_id="other",
        positions=(position(instrument="BBB.XNAS", qty=-5_000.0),),
        session_id="session-2",
    )

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    exposure = _stage_outcome(outcomes, "paper").exposure
    assert exposure is not None
    assert exposure.gross == 110_000.0
    assert exposure.net == 10_000.0
    assert exposure.breached


def test_an_already_halted_stage_is_not_escalated_again(ws: Workspace, store: StateStore) -> None:
    deploy(
        ws,
        store,
        value=1.5,
        positions=(position(qty=20_000.0),),
        kill_paper=True,
    )

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    stage = _stage_outcome(outcomes, "paper")
    assert stage.exposure is not None and stage.exposure.breached
    assert stage.actions == ()
    assert inbox.unread(store) == []


# --- what a pass cannot judge -------------------------------------------------


def test_a_deployment_with_no_composed_version_is_skipped(ws: Workspace, store: StateStore) -> None:
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert _version_outcome(outcomes).skipped == monitor.run.NO_VERSION


def test_a_deployment_whose_version_number_is_absent_is_skipped(
    ws: Workspace, store: StateStore
) -> None:
    pin_hypothesis(store, hypothesis())
    write_strategy(ws, store, version())
    write_yaml(portfolio(paper=((STRATEGY_ID, 2),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert _version_outcome(outcomes).skipped == monitor.run.NO_VERSION


def test_a_version_whose_node_has_written_no_book_is_skipped(
    ws: Workspace, store: StateStore
) -> None:
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan())
    write_strategy(ws, store, version())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert _version_outcome(outcomes).skipped == monitor.run.NO_BOOK


def test_a_sleeve_with_no_pinned_copy_is_skipped(ws: Workspace, store: StateStore) -> None:
    """The bytes that were certified are what the gates are run against, or nothing is."""
    write_plan(ws, plan())
    write_strategy(ws, store, version())
    write_book(store, "paper", run=flat_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert "no pinned copy" in str(_version_outcome(outcomes).skipped)


def test_a_sleeve_row_without_a_blob_is_skipped(ws: Workspace, store: StateStore) -> None:
    store.connection.execute(
        "INSERT INTO hypotheses (hyp_id, status, hypothesis_sha, created_at, updated_at)"
        " VALUES ('demo_mr', 'certified', NULL, '', '')"
    )
    write_plan(ws, plan())
    write_strategy(ws, store, version())
    write_book(store, "paper", run=flat_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    assert "no pinned copy" in str(_version_outcome(monitor.run_once(ws, store)).skipped)


def test_a_sleeve_with_no_plan_for_the_stage_is_skipped(ws: Workspace, store: StateStore) -> None:
    pin_hypothesis(store, hypothesis())
    write_strategy(ws, store, version())
    write_book(store, "paper", run=flat_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert "no plan naming a paper gate" in str(_version_outcome(outcomes).skipped)


def test_a_plan_naming_a_gate_this_build_cannot_run_records_it_as_skipped(
    ws: Workspace, store: StateStore
) -> None:
    """A pinned plan outlives the build that wrote it; a certificate must not claim it ran."""
    unknown = [
        EMBARGO,
        {"id": "made_up_gate", "stage": "paper", "params": {}, "rationale": "from the future"},
        PAPER_FORWARD,
        FORWARD,
        LIVE_DRIFT,
    ]
    pin_hypothesis(store, hypothesis())
    write_plan(ws, plan(gates=unknown))
    write_strategy(ws, store, version())
    write_book(store, "paper", run=flat_run())
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    judged = _version_outcome(outcomes)
    assert judged.gates[0].id == "made_up_gate"
    assert judged.gates[0].skipped == monitor.run.UNIMPLEMENTED
    assert judged.actions == ()


def test_a_workspace_without_a_portfolio_is_refused(ws: Workspace, store: StateStore) -> None:
    ws.path("portfolio.yaml").unlink()

    with pytest.raises(PreconditionError, match="portfolio.yaml"):
        monitor.run_once(ws, store)


# --- the seams ----------------------------------------------------------------


def test_demotion_is_the_portfolios_act_made_in_a_child(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pass handed no demote makes the portfolio's — which moves *and* redeploys — in a
    child of the monitor, so the nodes it runs leave nothing in a process that runs all day."""
    import kanso.portfolio
    from kanso.portfolio import child

    assert monitor.run.demote_in_child is child.demote_in_child
    assert child.demote is kanso.portfolio.demote
    calls: list[tuple[str, int]] = []
    monkeypatch.setattr(
        monitor.run,
        "demote_in_child",
        lambda _ws, _store, strategy, number: calls.append((strategy, number)),
    )
    deploy(ws, store, stage="live", state="live", value=1.5, live=((STRATEGY_ID, 1),))

    monitor.run_once(ws, store)

    assert calls == [(STRATEGY_ID, 1)]


def test_a_demotion_that_cannot_be_carried_out_does_not_end_the_pass(
    ws: Workspace, store: StateStore
) -> None:
    """The real demotion redeploys, and a workspace with no generated impl cannot."""
    deploy(ws, store, stage="live", state="live", value=1.5, live=((STRATEGY_ID, 1),))

    outcomes = monitor.run_once(ws, store)

    assert "no implementation to run" in str(_version_outcome(outcomes).skipped)
    assert len(outcomes) == 3


def test_the_paper_window_is_the_floor_the_plan_set() -> None:
    """Five days absolute against five one-day horizons: the same, and the longer wins."""
    longer = [
        EMBARGO,
        {
            "id": "paper_forward",
            "stage": "paper",
            "params": {"min_duration": "5d", "horizon_mult": 12.0},
            "rationale": "twelve horizons",
        },
        FORWARD,
        LIVE_DRIFT,
    ]

    assert monitor.paper_window_s(plan(), hypothesis()) == 5 * 86_400
    assert monitor.paper_window_s(plan(gates=longer), hypothesis()) == 12 * 86_400


def test_a_plan_whose_paper_gates_state_no_duration_leaves_the_window_unknown() -> None:
    bare = [
        EMBARGO,
        {"id": "paper_forward", "stage": "paper", "params": {}, "rationale": "no floor"},
        FORWARD,
        LIVE_DRIFT,
    ]

    assert monitor.paper_window_s(plan(gates=bare), hypothesis()) is None


def test_halting_writes_the_flag_an_operator_clears_by_hand(ws: Workspace) -> None:
    write_yaml(portfolio(), ws.path("portfolio.yaml"))

    monitor.halt(ws, portfolio_files.read(ws), "live")

    from kanso.schemas import Portfolio

    written = load_yaml(Portfolio, ws.path("portfolio.yaml"))
    assert written.stages.live.kill_switch is True
    assert written.stages.paper.kill_switch is False


def test_an_outcome_renders_as_one_json_object(ws: Workspace, store: StateStore) -> None:
    deploy(ws, store, run=rising_run(), value=RISING)

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    stage = _stage_outcome(outcomes, "paper").payload()
    assert stage["exposure"] is not None
    assert stage["strategy"] is None
    judged = _version_outcome(outcomes).payload()
    assert judged["strategy"] == STRATEGY_ID
    assert judged["actions"] == ["promotable"]
    assert judged["gates"][0]["id"] == "paper_forward"


def test_a_version_s_period_stops_are_carried_and_printed_only_where_it_has_them(
    ws: Workspace, store: StateStore
) -> None:
    """The demo declares no period target, so its judgement carries no `period_stops` and
    prints no `stops` line, as before kanso kept them. A version under one carries the record
    of its whole life on the stage, and its judgement says how many of the target's weeks it
    stopped beneath its gates."""
    from kanso.cli.monitor import _outcome_lines
    from kanso.schemas import PeriodStops

    deploy(ws, store)
    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))
    weeks = PeriodStops.model_validate({"openings": [100, 200]})
    stopped = replace(judged, period_stops=weeks)

    assert judged.period_stops is None and "period_stops" not in judged.payload()
    assert not any("target periods" in line for line in _outcome_lines(judged))
    assert stopped.payload()["period_stops"] == weeks.model_dump(mode="json")
    assert _outcome_lines(stopped)[-1].endswith("stops 0 of 2 target periods")


def test_a_stage_outcomes_subject_is_the_stage(ws: Workspace, store: StateStore) -> None:
    deploy(ws, store)

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    assert _stage_outcome(outcomes, "live").subject == "live"
    assert _version_outcome(outcomes).subject == "demo_mr@1"


def test_the_pass_reports_both_stages_even_when_nothing_is_deployed(
    ws: Workspace, store: StateStore
) -> None:
    write_yaml(portfolio(), ws.path("portfolio.yaml"))

    outcomes = monitor.run_once(ws, store)

    assert [outcome.stage for outcome in outcomes] == ["paper", "live"]
    assert all(outcome.exposure is not None for outcome in outcomes)


def test_capital_of_zero_leaves_no_room_for_a_position(ws: Workspace, store: StateStore) -> None:
    """A stage funded with nothing is over its limit the moment it holds anything."""
    deploy(
        ws,
        store,
        stage="live",
        state="live",
        value=1.5,
        positions=(position(qty=1.0, price=1.0),),
        live=((STRATEGY_ID, 1),),
        live_capital=0.0,
    )

    outcomes = monitor.run_once(ws, store)

    stage = _stage_outcome(outcomes, "live")
    assert stage.exposure is not None and stage.exposure.max_gross == 0.0
    assert stage.actions == ("halted",)


def test_the_default_paper_stage_capital_is_what_the_limits_are_taken_of(
    ws: Workspace, store: StateStore
) -> None:
    deploy(ws, store)

    exposure = _stage_outcome(monitor.run_once(ws, store, demote=Recorder()), "paper").exposure

    assert exposure is not None
    assert exposure.capital == CAPITAL
    assert exposure.max_gross == CAPITAL


# --- a benchmark ----------------------------------------------------------------


HOLD_OBJECTIVE: dict[str, Any] = {
    "benchmark": {"hold": "first_leg"},
    "objective": {"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 0.5}},
}


def held_deployment(ws: Workspace, store: StateStore, hold: Any) -> Any:
    """A paper deployment of a sleeve measured against a hold, whose book recorded `hold`."""
    varied = run_over(tuple(float(100 + (day % 3) * 50) for day in range(20)))
    pin_hypothesis(store, hypothesis(**HOLD_OBJECTIVE))
    write_plan(ws, plan())
    write_strategy(ws, store, version(se=WIDE, objective_id="wf_sharpe_vs_hold"))
    write_book(store, "paper", run=varied, benchmark=hold)
    write_yaml(portfolio(paper=((STRATEGY_ID, 1),)), ws.path("portfolio.yaml"))
    return varied


def test_the_paper_objective_is_differenced_against_the_hold_the_stage_stored(
    ws: Workspace, store: StateStore
) -> None:
    from kanso.criteria.objectives import wf_sharpe_vs_hold

    hold = run_over(tuple(float(100 + (day % 4) * 40) for day in range(20)))
    varied = held_deployment(ws, store, hold)

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    (paper,) = [gate for gate in _version_outcome(outcomes).gates if gate.id == "paper_forward"]
    assert paper.evidence["realised"] == pytest.approx(
        wf_sharpe_vs_hold.compute(varied, ws.config.research.folds, benchmark=hold)[0]
    )


def test_a_book_recorded_without_its_hold_is_skipped_naming_what_is_missing(
    ws: Workspace, store: StateStore
) -> None:
    held_deployment(ws, store, None)

    outcomes = monitor.run_once(ws, store, demote=Recorder())

    judged = _version_outcome(outcomes)
    assert judged.skipped is not None and "benchmark's run" in judged.skipped
    assert judged.actions == ()


# --- which forward look a version is ------------------------------------------


SIBLING = "demo_sibling"


def forward_read(hyp_id: str, of: str, *, via: str) -> Any:
    """A read of `hyp_id`'s forward window over the default stage window, as a stage or a
    replay records one."""
    from datetime import timedelta

    from kanso.certify.looks import ForwardRead

    from .builders import DAYS, START

    return ForwardRead(
        hyp_id=hyp_id,
        via=via,
        of=of,
        target=of,
        where="paper" if via == "stage" else "node",
        session=f"session-{of}",
        forward_start=START,
        first=START,
        last=START + timedelta(days=DAYS - 1),
    )


def forward_holdout_of(outcome: monitor.Outcome) -> Any:
    """The evidence `forward_holdout` gave for a judged version."""
    return next(result for result in outcome.gates if result.id == "forward_holdout").evidence


def test_forward_holdout_says_which_forward_look_the_version_is_and_how_many_its_lineage_took(
    ws: Workspace, store: StateStore
) -> None:
    """The version's stage window was the lineage's first look at the sleeve's forward window
    and a sibling's replay of it the second: the evidence says so, and names the lineage."""
    from kanso.certify.looks import record_read

    deploy(ws, store, run=rising_run(), value=RISING)
    pin_hypothesis(store, hypothesis(id=SIBLING, derived_from=[STRATEGY_ID]))
    record_read(store, forward_read(STRATEGY_ID, "demo_mr@1", via="stage"))
    record_read(store, forward_read(SIBLING, "replay-1", via="replay"))

    evidence = forward_holdout_of(_version_outcome(monitor.run_once(ws, store, demote=Recorder())))

    assert (evidence["look"], evidence["looks"]) == (1, 2)
    assert evidence["lineage"] == [STRATEGY_ID, SIBLING]


def test_a_version_whose_windows_were_realised_before_this_release_has_no_look(
    ws: Workspace, store: StateStore
) -> None:
    """Its windows are on record and no read of them is, as in a workspace upgraded from an
    earlier kanso: it is no look, and the lineage's count is what the reads hold."""
    from kanso.certify.looks import record_read

    deploy(ws, store, run=rising_run(), value=RISING)
    record_read(store, forward_read(STRATEGY_ID, "replay-1", via="replay"))

    evidence = forward_holdout_of(_version_outcome(monitor.run_once(ws, store, demote=Recorder())))

    assert (evidence["look"], evidence["looks"], evidence["lineage"]) == (None, 1, [STRATEGY_ID])


@pytest.mark.parametrize("before", [0, 4], ids=["first", "fifth"])
def test_a_version_promotable_at_its_first_look_is_promotable_at_its_fifth(
    ws: Workspace, store: StateStore, before: int
) -> None:
    """The monitor acts on verdicts alone: four replays of the forward window before the
    version's window reached the gate, and the version is promotable as it is at its first."""
    from kanso.certify.looks import record_read

    deploy(ws, store, run=rising_run(), value=RISING)
    for seen in range(before):
        record_read(store, forward_read(STRATEGY_ID, f"replay-{seen}", via="replay"))
    record_read(store, forward_read(STRATEGY_ID, "demo_mr@1", via="stage"))

    judged = _version_outcome(monitor.run_once(ws, store, demote=Recorder()))

    evidence = forward_holdout_of(judged)
    assert (evidence["look"], evidence["looks"]) == (before + 1, before + 1)
    assert evidence["judged"] is True and judged.passed
    assert judged.actions == ("promotable",)
    assert strategy_files.require(ws, STRATEGY_ID).versions[0].state == "promotable"
