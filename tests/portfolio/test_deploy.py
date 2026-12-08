"""Deployment: what it admits, what it funds, what it runs and what it refuses."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from kanso.errors import Exit, KansoError
from kanso.portfolio import deploy, files, records, show
from kanso.schemas import StrategyFile
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.portfolio.conftest import FORWARD_START, deployable, reconfigure, second_version


def test_deploy_admits_a_composed_version_and_runs_the_stage(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    made = deploy(ws, store, "paper")

    assert [one.label for one in made.admitted] == [f"{composed_strategy.id}@1"]
    assert made.blocked == ()
    assert made.session is not None
    assert made.session.mode == "paper"
    assert made.session.released > 0
    assert made.halted is None


def test_the_stage_file_records_the_version_and_its_capital(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    deploy(ws, store, "paper")

    stage = files.stage_of(files.read(ws), "paper")
    entry = files.held(stage, composed_strategy.id)
    assert entry is not None
    assert entry.version == 1
    assert entry.capital == pytest.approx(0.4 * stage.capital)


def test_the_version_becomes_paper_in_the_file_and_in_the_store(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    deploy(ws, store, "paper")

    from kanso import strategy as strategies

    assert strategies.require(ws, composed_strategy.id).latest().state == "paper"
    row = store.connection.execute(
        "SELECT state, stage, capital FROM strategy_versions WHERE strategy_id = ?",
        (composed_strategy.id,),
    ).fetchone()
    assert (row[0], row[1]) == ("paper", "paper")
    assert row[2] > 0


def test_the_node_realises_a_window_into_the_record(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    made = deploy(ws, store, "paper")

    assert len(made.results) == 1
    realised = made.results[0]
    assert realised.stage == "paper"
    assert realised.run.window[0] == FORWARD_START, "a stage lives in the forward window"
    assert realised.run.trades, "the saw-tooth sleeve trades the forward window"
    assert records.stage_results(store, strategy_id=composed_strategy.id, version=1)


def test_a_second_deploy_resumes_from_the_session_clock(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    first = deploy(ws, store, "paper")
    assert first.session is not None
    clock = first.session.clock_ns

    second = deploy(ws, store, "paper")

    assert deploy_module_clock(store) == clock, "nothing new was replayed, so the clock stands"
    assert second.session is not None
    assert second.session.released == 0


def deploy_module_clock(store: StateStore) -> int | None:
    """The paper stage's clock, as the next restart would read it."""
    from kanso.portfolio import clock_of

    return clock_of(store, "paper")


def test_a_stage_always_restarts_flat(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    made = deploy(ws, store, "paper")

    assert made.results
    # The book measured is the one the window closed with; the node flattened after it, so
    # nothing survives into the next restart.
    assert deploy(ws, store, "paper").results[0].positions == ()


def test_capital_is_inherited_by_the_next_version(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    deploy(ws, store, "paper")
    stage = files.stage_of(files.read(ws), "paper")
    inherited = files.held(stage, composed_strategy.id)
    assert inherited is not None
    files.write(
        ws,
        files.with_stage(
            files.read(ws),
            "paper",
            files.place(
                stage,
                composed_strategy.id,
                1,
                inherited.capital / 2,
                inherited.joined_at,
            ),
        ),
    )

    second = second_version(ws, store, composed_strategy.id)
    made = deploy(ws, store, "paper")

    assert [one.version for one in made.admitted] == [second]
    assert made.admitted[0].capital == pytest.approx(inherited.capital / 2)
    assert made.retired == (f"{composed_strategy.id}@1",)


def test_a_version_funded_with_another_share_is_judged_at_that_share(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """A paper stage of 50,000 funds the version with 20,000, not the 40,000 its expectation
    was struck at: the expectation is measured again at 20,000 before the stage is written,
    and the file, the row and the event all carry the new one."""
    from kanso import strategy as strategies

    reconfigure(ws, "paper", capital=50_000.0)
    before = composed_strategy.latest().expectation

    deploy(ws, store, "paper")

    held = strategies.require(ws, composed_strategy.id).latest().expectation
    assert before.capital == 40_000.0
    assert held.capital == 20_000.0
    assert held == strategies.restruck(
        ws, store, composed_strategy.id, composed_strategy.latest(), 20_000.0
    )
    row = store.connection.execute(
        "SELECT expectation FROM strategy_versions WHERE strategy_id = ?",
        (composed_strategy.id,),
    ).fetchone()
    assert json.loads(row[0])["capital"] == 20_000.0
    (event,) = store.events(kind="expected")
    assert event.subject == f"{composed_strategy.id}@1"
    assert event.detail["capital"] == 20_000.0 and event.detail["stage"] == "paper"


def test_a_version_struck_at_its_share_is_not_measured_again(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    from kanso import strategy as strategies

    deploy(ws, store, "paper")
    deploy(ws, store, "paper")

    assert strategies.require(ws, composed_strategy.id).latest().expectation == (
        composed_strategy.latest().expectation
    )
    assert store.events(kind="expected") == []


def test_an_expectation_composed_before_it_recorded_its_capital_is_struck_at_the_first_deploy(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """An upgraded workspace's versions carry no capital, error or period count; the stage's
    next deploy measures them, so its paper gate has a band to judge by."""
    from kanso import strategy as strategies
    from kanso.strategy import files as strategy_files

    latest = composed_strategy.latest()
    older = latest.expectation.model_copy(update={"se": None, "periods": None, "capital": None})
    strategy_files.write(
        ws,
        composed_strategy.model_copy(
            update={"versions": [latest.model_copy(update={"expectation": older})]}
        ),
    )

    deploy(ws, store, "paper")

    held = strategies.require(ws, composed_strategy.id).latest().expectation
    assert held.capital == 40_000.0
    assert held.se is not None and held.periods
    assert len(store.events(kind="expected")) == 1


def test_a_version_whose_book_breaches_its_floor_at_the_share_is_blocked_and_escalated(
    ws: Workspace,
    store: StateStore,
    composed_strategy: StrategyFile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured again at a smaller share, a fixed-notional book is the more levered one; a
    floor it falls through there blocks that version — escalated with the way out — and does
    not raise out of the stage, which every other version on it would be halted with."""
    from kanso import strategy as strategies
    from kanso.errors import PreconditionError

    def breached(*_: object) -> None:
        raise PreconditionError("the composed version's book falls to 40% of its gross")

    reconfigure(ws, "paper", capital=50_000.0)
    written = files.read(ws)
    monkeypatch.setattr(strategies, "restruck", breached)

    made = deploy(ws, store, "paper")

    subject = f"{composed_strategy.id}@1"
    assert made.blocked == (subject,) and made.admitted == ()
    assert files.read(ws) == written
    assert strategies.require(ws, composed_strategy.id).latest().state == "composed"
    row = store.connection.execute(
        "SELECT summary, actions FROM escalations WHERE kind = 'deploy_blocked' AND subject = ?",
        (subject,),
    ).fetchone()
    assert "with 20000, and measured again at that share it is refused" in row[0]
    assert "falls to 40% of its gross" in row[0]
    assert f"kanso strat retire {subject}" in row[1]
    assert store.events(kind="expected") == []


def test_a_replaced_version_retires(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    deploy(ws, store, "paper")
    from tests.strategy.conftest import VARYING

    second_version(ws, store, composed_strategy.id, sleeve=VARYING)

    deploy(ws, store, "paper")

    from kanso import strategy as strategies

    versions = strategies.require(ws, composed_strategy.id).versions
    assert [v.state for v in versions] == ["retired", "paper"]


def test_a_stage_with_no_capital_left_blocks_rather_than_deploying_at_nothing(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    from tests.portfolio.conftest import reconfigure

    reconfigure(ws, "paper", capital=0.0)

    made = deploy(ws, store, "paper")

    assert made.admitted == ()
    assert made.blocked == (f"{composed_strategy.id}@1",)
    unread = store.connection.execute(
        "SELECT kind, subject FROM escalations ORDER BY created_at"
    ).fetchall()
    assert [(row[0], row[1]) for row in unread] == [("deploy_blocked", f"{composed_strategy.id}@1")]


def test_a_share_below_the_version_s_budgets_is_blocked_and_escalated(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """A sized version deployed at less than its budgets would size over its money."""
    import yaml

    from kanso.strategy import impl

    path = impl.manifest_file(ws, composed_strategy.id, 1)
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    manifest["sleeve"]["config"]["sizing_budget"] = 1e9
    path.write_text(yaml.safe_dump(manifest, sort_keys=False), encoding="utf-8")

    made = deploy(ws, store, "paper")

    assert made.admitted == ()
    assert made.blocked == (f"{composed_strategy.id}@1",)
    (row,) = store.connection.execute("SELECT kind, summary FROM escalations").fetchall()
    assert row[0] == "deploy_blocked"
    assert "its budgets sum to 1e+09" in row[1]
    assert "raise limits.per_strategy_max_pct" in row[1]


def test_a_capped_version_is_placed_and_run_with_its_cap(ws: Workspace, store: StateStore) -> None:
    """A stage runs a version whose sleeve's rule states `cap: room` capped, as its cards and
    its certificate ran it: the cap is read from the manifest and reaches the node's run."""
    from kanso.portfolio.deploy import Admitted, _placement
    from kanso.replay.target import resolve
    from tests.replay.conftest import FORWARD, document

    rule = {"mode": "full_book", "budget": 10_000, "cap": "room"}
    deployable(ws, store, "demo_capped", doc=document(id="demo_capped", sizing=rule))
    admitted = Admitted("demo_capped", 1, 40_000.0, datetime(2024, 3, 1, tzinfo=UTC))

    placed = _placement(ws, resolve(ws, store, strategy="demo_capped"), admitted)

    assert (placed.capital, placed.sleeve_budget, placed.sleeve_room) == (40_000.0, 1e4, True)
    assert placed.request(FORWARD).sleeve_room is True


def test_two_versions_share_a_stage_and_are_measured_apart(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    from tests.replay.conftest import FLAT, document

    deployable(ws, store, "quiet", sleeve=FLAT, doc=document(id="quiet"))

    made = deploy(ws, store, "paper")

    assert sorted(one.label for one in made.admitted) == [
        f"{composed_strategy.id}@1",
        "quiet@1",
    ]
    by_id = {result.strategy_id: result for result in made.results}
    assert by_id[composed_strategy.id].run.trades
    assert by_id["quiet"].run.trades == (), "a sleeve that trades nothing records nothing"


def _slow() -> dict[str, Any]:
    """A hypothesis certified under a round trip of 50 ms."""
    from tests.replay.conftest import DOCUMENT, document

    return document(id="other", costs={**DOCUMENT["costs"], "latency_ms": 50})


def _deep() -> dict[str, Any]:
    """A hypothesis certified on a level-two book with queue position, read beside its bars, so
    its route is the stage's: one at tick resolution must state a latency the stage's
    version was not certified under, which is refused first."""
    from tests.replay.conftest import document

    return document(id="other", data_requirements=["bar", "book"])


def _written(ws: Workspace, store: StateStore) -> tuple[object, ...]:
    """What a deployment writes: the portfolio file, the strategy files and the state rows."""
    from kanso import strategy as strategies

    return (
        files.read(ws),
        tuple(strategies.strategies(ws)),
        tuple(
            store.connection.execute(
                "SELECT strategy_id, version, state, stage, capital FROM strategy_versions"
                " ORDER BY strategy_id, version"
            ).fetchall()
        ),
    )


@pytest.mark.parametrize(
    ("doc", "said"),
    [(_slow, "one venue is one round trip"), (_deep, "one venue keeps one book")],
    ids=["latency", "book"],
)
@pytest.mark.parametrize("idle", [True, False], ids=["idle", "fresh"])
def test_a_version_the_venue_cannot_hold_is_refused_before_anything_is_written(
    ws: Workspace,
    store: StateStore,
    composed_strategy: StrategyFile,
    doc: Callable[[], dict[str, Any]],
    said: str,
    idle: bool,
) -> None:
    """A version certified under another latency, or on another book, than the one a stage
    already holds on its venue is refused (exit 2) before the stage is written: the file,
    the strategy files and the rows stand as they were, whether the stage's node would have
    run — new data behind it — or not, its clock already at the catalog's end."""
    if idle:
        deploy(ws, store, "paper")
    deployable(ws, store, "other", doc=doc())
    before = _written(ws, store)

    with pytest.raises(KansoError) as raised:
        deploy(ws, store, "paper")

    assert raised.value.code == Exit.PRECONDITION
    assert f"{composed_strategy.id}@1" in raised.value.message
    assert "other@1" in raised.value.message
    assert said in raised.value.message
    assert "kanso strat retire other@1" in str(raised.value.remedy)
    assert _written(ws, store) == before


def test_show_reports_the_stage_its_liveness_and_the_realised_pnl(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    deploy(ws, store, "paper")

    report = show(ws, store)
    paper = report.stage("paper")

    assert paper.live is True
    assert paper.exec_id == "sandbox"
    assert [one.label for one in paper.strategies] == [f"{composed_strategy.id}@1"]
    assert paper.strategies[0].windows == 1
    assert paper.strategies[0].recorded is True
    assert paper.pnl == pytest.approx(paper.strategies[0].pnl)
    assert report.stage("live").live is False


def hand_add(ws: Workspace, stage: str, strategy_id: str, version: int = 1) -> None:
    """Add an entry to a stage of `portfolio.yaml` by hand, as an operator can.

    This is the one edit the file admits that no command would make: it funds nothing,
    approves nothing and starts nothing, and `deploy` reads the store rather than this.
    """
    portfolio = files.read(ws)
    held = files.stage_of(portfolio, stage)
    placed = files.place(
        held.model_copy(update={"capital": 100_000.0}),
        strategy_id,
        version,
        40_000.0,
        datetime.now(tz=UTC),
    )
    files.write(ws, files.with_stage(portfolio, stage, placed))


def test_show_marks_a_stage_entry_the_record_does_not_know(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """A hand-added entry is the file's claim, and `deploy` admits nothing for it."""
    hand_add(ws, "live", composed_strategy.id)

    live = show(ws, store).stage("live")

    assert [one.label for one in live.strategies] == [f"{composed_strategy.id}@1"]
    assert live.strategies[0].recorded is False
    assert live.held == (), "nothing the record knows is on the stage"
    assert deploy(ws, store, "live").admitted == ()


def test_an_entry_the_record_does_not_know_holds_no_capital_and_no_stage(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """It is counted in nothing: not the allocation, not the P&L, not the liveness."""
    deploy(ws, store, "paper")
    hand_add(ws, "live", composed_strategy.id)

    live = show(ws, store).stage("live")

    assert live.allocated == 0.0
    assert live.pnl == 0.0
    assert live.live is False
    assert live.served_to is None, "a stage entry no node ran needs no data served"


def test_a_version_the_record_forgot_is_not_deployed_and_agrees_with_show(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """A clone's `strategy.yaml` says paper while its `state.db` never travelled.

    `deploy` reads the record, as `portfolio show` does, so it admits nothing and runs no
    node for a version the record does not know — rather than admitting from the file, which
    left `show` calling the stage down while `deploy` and the monitor called it deployed.
    """
    from kanso.portfolio.deploy import restated
    from kanso.strategy import files as strategy_files

    # a clone: strategy.yaml marks the version paper and portfolio.yaml lists it, exactly as
    # the original committed them, but the record a deployment writes never travelled
    strategy_files.write(ws, restated(composed_strategy, {1: "paper"}))
    hand_add(ws, "paper", composed_strategy.id)
    store.connection.execute("DELETE FROM strategy_versions")

    assert show(ws, store).stage("paper").held == (), "show already reads the record"

    made = deploy(ws, store, "paper")

    assert made.admitted == (), "deploy admits nothing the record does not know"
    assert made.session is None, "and runs no node, so the monitor finds no book to judge"
    after = show(ws, store).stage("paper")
    assert after.held == () and after.live is False
    assert (
        records.stage_results(store, strategy_id=composed_strategy.id, version=1, stage="paper")
        == []
    ), "no phantom window was realised for a version the record does not hold"


def test_show_on_an_undeployed_workspace_reports_two_empty_stages(
    ws: Workspace, store: StateStore
) -> None:
    report = show(ws, store)

    assert [one.stage for one in report.stages] == ["paper", "live"]
    assert all(one.strategies == () and one.live is False for one in report.stages)
    assert report.stage("paper").clock is None


def test_a_workspace_with_no_portfolio_file_is_refused(ws: Workspace, store: StateStore) -> None:
    files.portfolio_file(ws).unlink()

    with pytest.raises(KansoError) as raised:
        deploy(ws, store, "paper")

    assert raised.value.code == Exit.PRECONDITION


def test_a_name_that_is_not_a_stage_is_refused(ws: Workspace, store: StateStore) -> None:
    with pytest.raises(KansoError) as raised:
        deploy(ws, store, "shadow")

    assert raised.value.code == Exit.VALIDATION


def test_a_stage_session_stream_omits_flush_markers(ws: Workspace, store: StateStore) -> None:
    """`released` is a market-point count; slicing the marked feed by it would drop later bars."""
    from datetime import date

    from kanso.nautilus.cross_section import with_cross_section, without_markers
    from kanso.nautilus.node import StageRun
    from kanso.portfolio.deploy import _session
    from kanso.replay import record
    from kanso.replay.record import Point
    from kanso.schemas import Stage
    from tests.nautilus.strategy.conftest import DEMO, HEDGE, bar

    first, second = bar(DEMO, 0, 10.0), bar(HEDGE, 0, 11.0)
    points = with_cross_section((first, second))
    market = without_markers(points)
    ran = StageRun(
        stage="paper",
        window=(date(2024, 1, 1), date(2024, 1, 2)),
        points=points,
        released=len(market),
        clock_ns=int(points[-1].ts_init),
        realised=(),
        intents=(),
    )

    written = _session(ws, store, "paper", Stage(exec="sandbox", capital=100_000.0), (), ran)

    assert len(points) > len(market) == written.released == 2
    assert written.stream_sha256 == record.digest(Point.of(point) for point in (first, second))
    assert written.stream_sha256 != record.digest(Point.of(point) for point in points)


# --- a read of the forward window ---------------------------------------------


def test_a_stage_window_reaching_the_forward_start_is_a_read_of_its_sleeve(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """The window is a read of the sleeve's forward window, of the version, over the days from
    its forward start, every one of them shown: a version judged on the forward weeks is
    counted."""
    from datetime import date

    from kanso.certify.looks import STAGE, reads

    made = deploy(ws, store, "paper")

    assert made.session is not None
    version = f"{composed_strategy.id}@1"
    (read,) = reads(store, composed_strategy.id)
    assert (read.via, read.of, read.target, read.where) == (STAGE, version, version, "paper")
    assert read.session == made.session.session_id
    assert read.forward_start == read.first == FORWARD_START
    assert read.last == made.results[0].run.window[1] == date(2024, 3, 31)
    assert read.shown == (FORWARD_START, date(2024, 3, 31))
    assert read.exempt is None


def test_a_version_is_one_look_however_many_windows_its_stages_close(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """Two paper deploys, a promotion that redeploys both stages, and a live window: one read
    per window the version closed, on every stage, and one look."""
    from datetime import date

    from kanso.certify.looks import STAGE, forward_looks, reads
    from kanso.portfolio import promote
    from tests.portfolio.test_promote import make_promotable

    deploy(ws, store, "paper")
    deploy(ws, store, "paper")
    reconfigure(ws, "live", capital=50_000.0)
    make_promotable(ws, store, composed_strategy.id)
    promote(ws, store, composed_strategy.id, operator="Ada Lovelace")

    windows = records.stage_results(store, strategy_id=composed_strategy.id, version=1)
    staged = [read for read in reads(store, composed_strategy.id) if read.via == STAGE]
    assert {result.stage for result in windows} == {"paper", "live"}
    assert len(staged) == len(windows) > 2
    assert [read.session for read in staged] == [result.session_id for result in windows]
    assert staged[0].shown == (FORWARD_START, date(2024, 3, 31))
    assert staged[1].shown is None, (
        "the second paper window resumed past its clock on the last day and released nothing"
    )
    found = forward_looks(store, composed_strategy.id, FORWARD_START)
    assert [look.of for look in found.taken] == [f"{composed_strategy.id}@1"]


def test_a_version_beside_an_earlier_forward_start_reads_from_its_own(
    ws: Workspace, store: StateStore, composed_strategy: StrategyFile
) -> None:
    """The stage opens at the earliest forward start it holds; a version whose own opens two
    weeks later read, and was shown, only the days from its own."""
    from datetime import date

    from kanso.certify.looks import reads
    from tests.replay.conftest import DOCUMENT, document

    later = date(2024, 3, 15)
    windows = {**DOCUMENT["windows"], "forward": {"start": later}}
    deployable(ws, store, "late", doc=document(id="late", windows=windows))

    made = deploy(ws, store, "paper")

    by_id = {result.strategy_id: result for result in made.results}
    assert by_id["late"].run.window[0] == FORWARD_START, "the stage opened at the earlier start"
    (late,) = reads(store, "late")
    assert (late.forward_start, late.first, late.last) == (later, later, date(2024, 3, 31))
    assert late.shown == (later, date(2024, 3, 31))
    (early,) = reads(store, composed_strategy.id)
    assert (early.first, early.shown) == (FORWARD_START, (FORWARD_START, date(2024, 3, 31)))


def test_a_window_s_realised_result_is_never_on_record_without_its_read(
    ws: Workspace,
    store: StateStore,
    composed_strategy: StrategyFile,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A store that fails as the window's result is written has the window's read already: a
    realised P&L `portfolio show` prints is never on record without it."""
    from kanso.certify.looks import reads

    def failing(*_: object, **__: object) -> object:
        raise RuntimeError("the store went away")

    monkeypatch.setattr(records, "record_stage_run", failing)
    with pytest.raises(RuntimeError, match="the store went away"):
        deploy(ws, store, "paper")

    assert records.stage_results(store, strategy_id=composed_strategy.id) == []
    assert [read.of for read in reads(store, composed_strategy.id)] == [f"{composed_strategy.id}@1"]
