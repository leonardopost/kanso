"""begin, card and end over synthetic data: the whole loop, end to end."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from typing import ClassVar, Final

import pytest

import kanso
from kanso.cli import doctor
from kanso.criteria import SCOPED_FILES
from kanso.criteria.gates import search_margin
from kanso.criteria.integrity import clashes
from kanso.criteria.objectives import wf_sharpe_net
from kanso.criteria.quantities import on_equity
from kanso.data import instruments, snapshot
from kanso.data.instruments import current_definitions, definition_checksum, read_cache
from kanso.errors import Exit, KansoError, PreconditionError, ValidationError
from kanso.hyp import show
from kanso.nautilus import backtest
from kanso.research import lanes, loop, passages, records, scheduler
from kanso.research.keep import UNMEASURED, UNPAIRED, UNREAD
from kanso.research.results import results_file, results_tsv
from kanso.schemas import Card, Hypothesis, InstrumentsFile, Resolved, RunRecord, write_yaml
from kanso.state import StateStore
from kanso.workspace import Workspace, find

from .conftest import (
    DOCUMENT,
    ENVELOPE,
    FLAT,
    HYP_ID,
    INSTRUMENT,
    PROGRAM,
    RAISING,
    READING,
    RESEARCH,
    REVERTING,
    VENUE,
    WEAK,
    classify,
    document,
    load_december,
    measured_as_scored,
    write_days,
    write_envelope,
    write_hypothesis,
)
from .mocked import tuned


def lane_of(ws: Workspace, run: RunRecord) -> Path:
    """The lane directory of a run, as an absolute path."""
    return ws.root / run.dir


def edit(ws: Workspace, run: RunRecord, source: bytes) -> Path:
    """What a researcher does between two cards."""
    path = lane_of(ws, run) / "strategy.py"
    path.write_bytes(source)
    return path


def statuses(store: StateStore, hyp_id: str = HYP_ID) -> list[str]:
    return [card.status for card in records.cards_of(store, hyp_id)]


def champion(ws: Workspace, store: StateStore, hyp_id: str) -> str | None:
    """The hypothesis's best sha, asserted to be what the workspace file hashes to."""
    held = sha256(ws.path("hypotheses", hyp_id, "strategy.py").read_bytes()).hexdigest()
    best, _ = records.best_of(store, hyp_id)
    assert held == best, f"workspace strategy.py is {held[:7]}, best is {str(best)[:7]}"
    return best


def best_run_id(store: StateStore, hyp_id: str) -> str | None:
    row = store.connection.execute(
        "SELECT best_run_id FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return None if row["best_run_id"] is None else str(row["best_run_id"])


# --- begin -------------------------------------------------------------------


def test_begin_pins_the_scope_copies_it_and_runs_the_baseline(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)

    assert run.lane == "op"
    assert run.dir == f"runs/op/{registered}"
    assert run.tag.endswith("-1")
    assert run.base_sha == sha256(FLAT).hexdigest()
    assert run.program_sha == sha256(PROGRAM).hexdigest()
    assert (
        run.hypothesis_sha
        == sha256(ws.path("hypotheses", registered, "hypothesis.yaml").read_bytes()).hexdigest()
    )
    assert run.card_budget_s == max(loop.MIN_CARD_BUDGET_S, loop.HEADROOM * run.baseline_wall_s)
    # The two numbers `docs/concepts.md` states for the card budget, and the `kanso.toml`
    # template for the memory cap: three times a card's wall, never under 60 s.
    assert (loop.MIN_CARD_BUDGET_S, loop.HEADROOM) == (60.0, 3.0)
    assert run.baseline_wall_s > 0.0

    directory = lane_of(ws, run)
    assert sorted(child.name for child in directory.iterdir()) == sorted(SCOPED_FILES)
    assert (directory / "hypothesis.yaml").read_bytes() == store.get_blob(run.hypothesis_sha)
    assert (directory / "program.md").read_bytes() == store.get_blob(run.program_sha)
    assert (directory / "strategy.py").read_bytes() == FLAT

    baseline = records.cards_of(store, registered)[0]
    assert (baseline.status, baseline.metric, baseline.n_trades) == ("keep", 0.0, 0)
    assert baseline.desc == loop.BASELINE
    assert baseline.n_trials == 1
    # The baseline ran, so it keeps what it was scored from: the pinned objective over the
    # run's folds, on the research window, with nothing beside it to difference against.
    # The keep rule's two parameters are the pinned file's, which no number would show.
    measured = measured_as_scored(store, baseline)
    assert measured.objective.model_dump() == {
        "id": "wf_sharpe_net",
        "params": {"min_delta": 0.0, "k_se": 0.5},
    }
    assert measured.folds == ws.config.research.folds
    assert measured.run.window == RESEARCH
    assert (measured.host, measured.benchmark) == (None, None)
    assert run.best_sha == baseline.strategy_sha
    assert show(ws, store, registered).status == "researching"  # type: ignore[union-attr]
    assert (
        results_file(ws, registered)
        .read_text(encoding="utf-8")
        .splitlines()[1]
        .startswith(baseline.sha7)
    )


def test_the_card_budget_is_struck_from_the_run_s_first_card_that_trades(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stub's baseline trades nothing, so until a card trades the budget is three times the
    baseline's wall; the first card that trades strikes it from its own, the run records that
    card, and neither a card that trades nothing nor a later one that trades moves it.
    Without the floor, so the three-times term is the budget on any host."""
    monkeypatch.setattr(loop, "MIN_CARD_BUDGET_S", 0.0)
    run = loop.begin(ws, store, registered)
    assert records.cards_of(store, registered)[0].n_trades == 0
    assert (run.card_budget_s, run.budget_sha) == (loop.HEADROOM * run.baseline_wall_s, None)

    edit(ws, run, FLAT + b"# still nothing\n")
    with pytest.raises(loop.RedundantError):  # the flat book again, and judged all the same
        loop.card(ws, store, registered, "trades nothing")
    assert records.cards_of(store, registered)[-1].n_trades == 0
    assert records.require_active(store, registered).budget_sha is None

    edit(ws, run, REVERTING)
    first = loop.card(ws, store, registered, "trades")
    struck = records.require_active(store, registered)
    assert first.n_trades > 0
    assert (struck.card_budget_s, struck.budget_sha) == (
        loop.HEADROOM * first.wall_s,
        first.strategy_sha,
    )

    edit(ws, run, WEAK)
    later = loop.card(ws, store, registered, "trades too")
    assert later.n_trades > 0
    after = records.require_active(store, registered)
    assert (after.card_budget_s, after.budget_sha) == (struck.card_budget_s, struck.budget_sha)


def test_a_baseline_that_trades_strikes_its_run_s_card_budget(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, DOCUMENT, REVERTING)

    run = loop.begin(ws, store, hyp_id)

    baseline = records.cards_of(store, hyp_id)[0]
    assert baseline.n_trades > 0
    assert run.budget_sha == run.base_sha == baseline.strategy_sha
    assert run.card_budget_s == max(loop.MIN_CARD_BUDGET_S, loop.HEADROOM * baseline.wall_s)


def test_a_turn_s_first_card_that_trades_in_slot_order_strikes_the_card_budget(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(loop, "MIN_CARD_BUDGET_S", 0.0)
    loop.begin(ws, store, registered)

    made = loop.run_batch(
        ws,
        store,
        registered,
        [
            ("trades nothing", FLAT + b"# still nothing\n", ["refactor"]),
            ("weak", WEAK, ["refactor"]),
            ("revert", REVERTING, ["refactor"]),
        ],
        slots=3,
    )

    assert [card.n_trades > 0 for card in made] == [False, True, True]
    struck = records.require_active(store, registered)
    assert (struck.card_budget_s, struck.budget_sha) == (
        loop.HEADROOM * made[1].wall_s,
        made[1].strategy_sha,
    )


def test_a_baseline_killed_for_its_clock_records_what_it_ran_on_and_one_that_raised_does_not(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What a lane compares before it begins the run again (`daemon.baseline_unmoved`): the
    strategy, the two files, the snapshots, the baseline budget and the kanso, as a begin now
    reads them."""

    def killed(request: backtest.RunRequest, *_: object, **__: object) -> backtest.RunResult:
        return backtest.RunResult(
            run=backtest._empty(request),
            wall_s=float(request.budget_s or 0.0),
            peak_mem_gb=0.1,
            intents=(),
            crashed=True,
            reason=backtest.BUDGET,
            traceback_tail=None,
        )

    with monkeypatch.context() as patched:
        patched.setattr(loop.backtest, "run_subprocess", killed)
        with pytest.raises(loop.OverBudgetError, match="budget: no output"):
            loop.begin(ws, store, registered)
    ws.path("hypotheses", registered, "strategy.py").write_bytes(RAISING)
    with pytest.raises(PreconditionError) as raised:
        loop.begin(ws, store, registered)

    over, crashed = store.events(kind=loop.BASELINE_FAILED, subject=registered)
    assert over.detail[loop.INPUTS] == {
        "strategy": sha256(FLAT).hexdigest(),
        "hypothesis": sha256(
            ws.path("hypotheses", registered, "hypothesis.yaml").read_bytes()
        ).hexdigest(),
        "program": sha256(PROGRAM).hexdigest(),
        "snapshots": sorted(path.stem for path in ws.path("catalog", "snapshots").glob("*.yaml")),
        "budget_s": float(ws.config.research.baseline_budget_s),
        "kanso": kanso.__version__,
    }
    assert not isinstance(raised.value, loop.OverBudgetError)
    assert loop.INPUTS not in crashed.detail
    assert loop.baseline_inputs(ws, store, registered)["strategy"] == sha256(RAISING).hexdigest()


def test_a_baseline_a_lane_told_to_drain_did_not_start_is_no_failure(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """It leaves what an operator's removal leaves: no run, no lane directory and no
    `baseline_failed`, which `kanso status` would list until a run began."""
    backtest.drain()
    try:
        with pytest.raises(backtest.DrainedError):
            loop.begin(ws, store, registered)
    finally:
        backtest.resume()

    assert store.events(kind=loop.BASELINE_FAILED, subject=registered) == []
    assert records.active(store, registered) is None
    assert not ws.path("runs", "op", registered).exists()


def test_the_baseline_discards_when_a_card_gate_fails(ws: Workspace, store: StateStore) -> None:
    hyp_id = classify(
        ws,
        store,
        document(
            constraints=[{"id": "strategy_integrity"}, {"id": "min_trades", "params": {"min": 4}}]
        ),
    )
    run = loop.begin(ws, store, hyp_id)

    baseline = records.cards_of(store, hyp_id)[0]
    assert baseline.status == "discard"
    assert [gate.id for gate in baseline.gate_results] == ["strategy_integrity", "min_trades"]
    assert run.best_sha is None


THREE_FOLDS = REVERTING.replace(
    b"    def on_bar(self, bar) -> None:\n        self.closes.append",
    b"    def on_bar(self, bar) -> None:\n"
    b"        if bar.ts_event >= 1_705_968_000_000_000_000:  # 2024-01-23, UTC\n"
    b"            if self.long:\n"
    b"                self.submit_exit(bar.bar_type.instrument_id)\n"
    b"                self.long = False\n"
    b"            return\n"
    b"        self.closes.append",
)
"""The reverter, flat from 2024-01-23 on: it earns in the first three of the research window's
four folds and holds nothing through the last, which therefore scores zero."""


@pytest.mark.parametrize(("required", "status"), [(4, "discard"), (3, "keep")])
def test_a_card_whose_edge_does_not_recur_in_every_fold_it_is_held_to_is_a_discard(
    ws: Workspace, store: StateStore, required: int, status: str
) -> None:
    """`positive_folds` at the workspace's four folds is every fold positive, stated as the
    hypothesis's own value: a card positive in three of four is refused it and never kept,
    and at three it keeps. No engine run is made for it beyond the card's own."""
    assert ws.config.research.folds == 4
    folds = {"id": "positive_folds", "params": {"min_positive_folds": required}}
    hyp_id = classify(
        ws,
        store,
        document(constraints=[{"id": "strategy_integrity"}], required_constraints=[folds]),
        THREE_FOLDS,
    )
    run = loop.begin(ws, store, hyp_id)

    (baseline,) = records.cards_of(store, hyp_id)
    assert baseline.status == status
    (gate,) = [found for found in baseline.gate_results if found.id == "positive_folds"]
    assert gate.evidence["positive_folds"] == 3
    assert gate.evidence["folds"][-1] == 0.0, "flat through the last fold"
    assert gate.passed is (status == "keep")
    assert (run.best_sha is None) is (status == "discard")


def test_a_fold_count_the_folds_were_lowered_beneath_is_refused_where_a_run_is_set_up(
    ws: Workspace, store: StateStore
) -> None:
    """`min_positive_folds` 4 was every fold positive when it was registered; under three folds
    no card could meet it, and each would be a discard saying nothing of why. So neither a card
    of an open run nor a run begun is set up under folds the card gates' ranges exclude, and
    the refusal names both ways out."""
    folds = {"id": "positive_folds", "params": {"min_positive_folds": 4}}
    hyp_id = classify(
        ws,
        store,
        document(constraints=[{"id": "strategy_integrity"}], required_constraints=[folds]),
        REVERTING,
    )
    loop.begin(ws, store, hyp_id)
    fewer = tuned(ws, folds=3)

    with pytest.raises(ValidationError) as refused:
        loop.card(fewer, store, hyp_id, "under three folds")

    assert refused.value.code == Exit.VALIDATION
    assert (
        "positive_folds.min_positive_folds: 4 is outside the range [1, 3]" in refused.value.message
    )
    assert refused.value.remedy is not None
    assert "`[research] folds`" in refused.value.remedy
    assert f"`kanso hyp validate hypotheses/{hyp_id}/hypothesis.yaml`" in refused.value.remedy
    assert len(records.cards_of(store, hyp_id)) == 1, "no card was made under three folds"
    loop.end(fewer, store, hyp_id)
    with pytest.raises(ValidationError, match="does not admit"):
        loop.begin(fewer, store, hyp_id)
    assert len(records.runs_of(store, hyp_id)) == 1, "and no run was begun under them"


def test_only_a_range_the_folds_scale_holds_a_pinned_card_gate_where_a_run_is_set_up(
    ws: Workspace,
) -> None:
    """`[research] folds` is the one thing a pin was validated against that the workspace can
    move under it. A file pinned before `edge_per_trade` became `together`, naming `min_bps`
    alone, is held to that rule where it is next registered, not refused here as if the folds
    had moved; beside a `positive_folds` count the folds no longer reach, the refusal names
    that count and nothing else."""
    from tests.criteria.builders import make_hyp

    half = {"id": "edge_per_trade", "params": {"min_bps": 1.0}}
    loop._refuse_unadmitted(ws, make_hyp(required_constraints=[half]), 4)

    counted = {"id": "positive_folds", "params": {"min_positive_folds": 6}}
    with pytest.raises(ValidationError) as refused:
        loop._refuse_unadmitted(ws, make_hyp(required_constraints=[half, counted]), 4)

    assert refused.value.message.endswith(
        "card gates `[research] folds` 4 does not admit: "
        "positive_folds.min_positive_folds: 6 is outside the range [1, 4]"
    )
    assert "edge_per_trade" not in refused.value.message


def test_begin_refuses_a_tick_hypothesis_whose_venue_now_states_no_latency(
    ws: Workspace, store: StateStore
) -> None:
    """Registered while the venue stated a route, the hypothesis is held to the model the
    workspace resolves when the run begins: with the route gone, it would land every order on
    the point it was sent from, so nothing is pinned and no lane directory is made."""
    path = ws.path("portfolio.yaml")
    held = path.read_text(encoding="utf-8")
    path.write_text(f"{held}\nvenues:\n  {VENUE}:\n    costs: {{latency_ms: 5}}\n", "utf-8")
    hyp_id = classify(ws, store, document(resolution="tick", data_requirements=["quote", "trade"]))
    path.write_text(held, "utf-8")

    with pytest.raises(ValidationError, match=r"^costs\.latency_ms: 0 on XNAS at resolution tick"):
        loop.begin(ws, store, hyp_id)

    assert records.active(store, hyp_id) is None
    assert not ws.path("runs", "op", hyp_id).exists()


def test_a_baseline_that_raises_leaves_no_run_and_no_lane_directory(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, DOCUMENT, RAISING)
    with pytest.raises(PreconditionError, match="baseline card of demo_mr did not run") as caught:
        loop.begin(ws, store, hyp_id)
    assert records.active(store, hyp_id) is None
    assert not ws.path("runs", "op", hyp_id).exists()
    assert [event.kind for event in store.events(subject=hyp_id)][-1] == loop.BASELINE_FAILED
    # The strategy raised, so the strategy is what there is to fix; a failure that named
    # no remedy of its own is the only case this one answers for. The run started from
    # the workspace file, so beginning again is enough.
    assert "strategy.py" in (caught.value.remedy or "")
    assert "--from-workspace" not in (caught.value.remedy or "")


def test_a_baseline_taken_from_the_best_that_fails_names_from_workspace(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Beginning again would take the best blob again, so the refusal says how not to."""
    run = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    records.set_best(store, run, store.put_blob(RAISING), 9.0)

    with pytest.raises(PreconditionError, match="baseline card of demo_mr did not run") as caught:
        loop.begin(ws, store, registered)

    assert f"kanso research begin {registered} --from-workspace" in (caught.value.remedy or "")
    assert records.active(store, registered) is None


SETS_SESSION = FLAT.replace(
    b"    def on_bar(self, bar) -> None:\n",
    b"    def on_start(self) -> None:\n        self.session = None\n\n"
    b"    def on_bar(self, bar) -> None:\n",
)
"""A best kept before `session` was the sleeve base's name, which assigns it."""


def test_a_best_that_binds_session_is_refused_by_the_baseline_scan_before_it_runs(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A run does not meet the raise such a best's `self.session = …` would make: the baseline
    it begins from is scanned and refused, naming the name. Beginning again from the workspace
    file, as the remedy and `docs/concepts.md` say, begins the run and clears the hypothesis's
    best."""
    run = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    assert SETS_SESSION != FLAT
    records.set_best(store, run, store.put_blob(SETS_SESSION), 9.0)

    with pytest.raises(PreconditionError, match="'session' belongs to KansoStrategy") as caught:
        loop.begin(ws, store, registered)
    assert "baseline card of demo_mr did not run" in str(caught.value)
    assert "AttributeError" not in str(caught.value)
    assert f"kanso research begin {registered} --from-workspace" in (caught.value.remedy or "")
    assert records.active(store, registered) is None

    restarted = loop.begin(ws, store, registered, from_workspace=True)
    assert restarted.base_sha == sha256(FLAT).hexdigest()
    assert "best_cleared" in [event.kind for event in store.events(subject=registered)]


SETS_SESSION_ALIASED = FLAT.replace(
    b"    def on_bar(self, bar) -> None:\n",
    b"    def on_start(self) -> None:\n        me = self\n        me.session = None\n\n"
    b"    def on_bar(self, bar) -> None:\n",
)
"""A best kept before `session` was the base's, which assigns it through another name."""


def test_a_best_that_assigns_session_where_the_scan_does_not_read_raises_at_its_baseline(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The scan reads a store on a method's first parameter and a class body's names, so a
    best that assigns `session` through another name for `self` passes it, and its baseline
    runs and raises at the assignment. The run is refused all the same, naming the error, and
    the remedy is the scan's: begin again from the workspace file."""
    run = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    assert clashes(SETS_SESSION_ALIASED.decode()) == []
    records.set_best(store, run, store.put_blob(SETS_SESSION_ALIASED), 9.0)

    with pytest.raises(PreconditionError, match="baseline card of demo_mr did not run") as caught:
        loop.begin(ws, store, registered)
    assert "AttributeError" in str(caught.value)
    assert "session" in str(caught.value)
    assert f"kanso research begin {registered} --from-workspace" in (caught.value.remedy or "")
    assert records.active(store, registered) is None


def test_a_baseline_whose_rows_are_gone_carries_the_data_remedy(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A parquet deleted by hand is a data fault, and the refusal has to say so.

    The manifests still describe the dataset, so the loss surfaces only when the runner
    reads the window — which happens inside the card's own process. Asserted here is that
    the remedy the runner raised crossed that boundary: an operator whose rows are missing
    is sent to load them, not to debug a strategy that never ran.
    """
    for parquet in ws.path("catalog", "data", "bar").rglob("*.parquet"):
        parquet.unlink()

    with pytest.raises(PreconditionError) as caught:
        loop.begin(ws, store, registered)

    assert "the catalog holds nothing" in caught.value.message
    assert "kanso data load" in (caught.value.remedy or "")
    assert "strategy.py" not in (caught.value.remedy or "")


def test_a_baseline_that_reaches_outside_the_lane_is_never_executed(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, DOCUMENT, READING)
    with pytest.raises(PreconditionError, match="denied identifier"):
        loop.begin(ws, store, hyp_id)
    assert records.active(store, hyp_id) is None


BOOK_RIDER = b'''
from nautilus_trader.model.identifiers import InstrumentId

from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Asks for the book's ten levels of its own, past the view `depth` hands it."""

    config_cls = Config

    def on_start(self) -> None:
        for name in self.kanso_config.universe:
            self.subscribe_order_book_depth(InstrumentId.from_str(name))
'''


BUS_SENDER = b'''
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.events import OrderFilled

from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Hands the execution engine a fill of its own making, past the venue."""

    config_cls = Config

    def on_bar(self, bar) -> None:
        exit = self.submit_exit(bar.bar_type.instrument_id, price=float(bar.close) * 2)
        if exit is not None:
            self._msgbus.send(endpoint="ExecEngine.process", msg=OrderFilled)
'''


def test_a_baseline_that_reaches_the_bus_is_never_executed(
    ws: Workspace, store: StateStore
) -> None:
    """The bus hands the execution engine a command or a fill past the strategy's own
    methods, so a baseline that names it is refused before anything runs, whatever its
    hypothesis declares."""
    hyp_id = classify(ws, store, document(), BUS_SENDER)

    with pytest.raises(PreconditionError, match="'._msgbus' is denied, because it is the engine"):
        loop.begin(ws, store, hyp_id)
    assert records.active(store, hyp_id) is None


def test_a_baseline_that_subscribes_a_book_under_depth_is_never_executed(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The run's own integrity check is the one `depth` widens: under it the baseline is
    refused before anything runs. The workspace holds daily bars and no book, and the
    refusal comes before any point is read, so the snapshot of the bars stands in for one
    that holds the book too."""
    covering = loop.covering
    monkeypatch.setattr(
        loop,
        "covering",
        lambda ws_, universe, _, *rest: covering(ws_, universe, ["bar"], *rest),
    )
    shown = document(data_requirements=["bar", "book"], depth={"every_ms": 100, "levels": 3})
    hyp_id = classify(ws, store, shown, BOOK_RIDER)

    with pytest.raises(
        PreconditionError, match="'.subscribe_order_book_depth' is denied under depth"
    ):
        loop.begin(ws, store, hyp_id)
    assert records.active(store, hyp_id) is None


def test_the_second_run_of_a_day_is_the_second_tag(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    first = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    second = loop.begin(ws, store, registered)
    assert first.tag.endswith("-1")
    assert second.tag.endswith("-2")
    assert second.tag[:8] == first.tag[:8]


def test_a_named_tag_is_taken_as_given(ws: Workspace, store: StateStore, registered: str) -> None:
    assert loop.begin(ws, store, registered, tag="20240101-7").tag == "20240101-7"


def test_a_second_run_of_one_hypothesis_is_refused(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    loop.begin(ws, store, registered)
    with pytest.raises(PreconditionError, match="already has an active run"):
        loop.begin(ws, store, registered)


def test_an_unregistered_hypothesis_has_nothing_to_research(
    ws: Workspace, store: StateStore
) -> None:
    with pytest.raises(PreconditionError, match="not a registered hypothesis"):
        loop.begin(ws, store, "nobody_here")


def test_a_draft_is_not_researchable(ws: Workspace, store: StateStore) -> None:
    from kanso.hyp import add as register

    unclassified = {**DOCUMENT, "construct": None, "objective": None, "constraints": None}
    register(ws, store, write_hypothesis(ws, unclassified))
    with pytest.raises(PreconditionError, match="is draft"):
        loop.begin(ws, store, HYP_ID)


def test_a_workspace_file_that_left_its_pin_is_refused(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    path = ws.path("hypotheses", registered, "hypothesis.yaml")
    path.write_bytes(path.read_bytes() + b"\n# edited\n")
    with pytest.raises(PreconditionError, match="is not the file demo_mr is registered under"):
        loop.begin(ws, store, registered)


def test_a_workspace_without_an_envelope_has_no_lane_share(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    ws.path("envelope.yaml").unlink()
    with pytest.raises(PreconditionError, match="no envelope"):
        loop.begin(ws, store, registered)


def test_a_hypothesis_no_snapshot_covers_cannot_begin(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    shutil.rmtree(ws.path("catalog", "snapshots"))
    with pytest.raises(PreconditionError, match="no snapshot covers"):
        loop.begin(ws, store, registered)


def test_a_run_pins_the_program_it_follows(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    ws.path("hypotheses", registered, "program.md").unlink()
    with pytest.raises(PreconditionError, match="program.md is missing"):
        loop.begin(ws, store, registered)


def test_a_run_starts_from_a_strategy(ws: Workspace, store: StateStore, registered: str) -> None:
    ws.path("hypotheses", registered, "strategy.py").unlink()
    with pytest.raises(PreconditionError, match="strategy.py is missing"):
        loop.begin(ws, store, registered)


# --- the card sequence -------------------------------------------------------


def test_a_keep_beats_the_noise_floor_and_a_repeat_of_it_does_not(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The repeat is replayed here, so what its replay gives is what is asserted; the same file
    judged on the run its first card stored is `tests/research/test_same_program.py`'s."""
    monkeypatch.setattr(loop.rerun, "fingerprint", lambda source: None)
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "buy the trough, sell the peak")

    assert kept.status == "keep"
    assert kept.metric > 0.0
    assert kept.n_trades > 0
    assert kept.n_trials == 2
    assert ws.path("hypotheses", registered, "strategy.py").read_bytes() == REVERTING
    assert records.best_of(store, registered) == (kept.strategy_sha, kept.metric)

    with pytest.raises(loop.RedundantError, match="result is already known") as refused:
        loop.card(ws, store, registered, "the very same file")
    assert kept.sha7 in refused.value.message
    assert f"--sha {kept.sha7}" in str(refused.value.remedy)
    assert records.best_of(store, registered) == (kept.strategy_sha, kept.metric)
    # The backtest ran and the number came back, so the card is written and counted; what
    # the refusal denies is that it was a new experiment, not that it was measured.
    again = records.cards_of(store, registered)[-1]
    assert (again.status, again.metric) == ("redundant", kept.metric)
    # It ran, so it keeps what it measured — the run its anchor measured, so the same bytes,
    # stored once: one blob names both cards' measurements.
    measured = measured_as_scored(store, kept)
    assert measured_as_scored(store, again) == measured
    assert again.measured_sha == kept.measured_sha
    assert len(measured.run.trades) == kept.n_trades > 0
    assert records.n_trials(store, registered) == 3
    assert records.trial_metrics(store, registered, "wf_sharpe_net") == [
        kept.metric,
        again.metric,
    ]
    (event,) = store.events(kind=loop.REDUNDANT, subject=registered)
    assert event.detail["like"] == kept.sha7
    assert event.detail["pct"] == 100.0
    assert event.detail["metric"] == kept.metric, "the same snapshot and code give the same number"
    # Both halves of the premise are recorded, because both halves are what refused it: a
    # reader told only that two books matched could not tell this from the refusal kanso
    # used to make on a book alone.
    assert event.detail["like_metric"] == kept.metric
    assert event.detail["floor"] > 0.0
    assert f"{event.detail['floor']:.6g}" in refused.value.message
    assert f"{event.detail['floor']:.6g}" in str(refused.value.remedy)


PAIRED = document(
    id="demo_paired",
    objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    constraints=[
        {"id": "strategy_integrity"},
        {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.5}},
    ],
)
"""The demo sleeve scored on its contribution, the keep rule at half an error."""

LARGER = REVERTING.replace(b"notional: float = 5_000.0", b"notional: float = 5_500.0")
"""The trough rule with a tenth more on every trade: the same bets, a tenth more of each."""


def compared(store: StateStore, hyp_id: str) -> list[dict[str, object]]:
    """What the keep rule compared each card with, for the cards it compared with a best."""
    events = store.events(kind=loop.CARDED, subject=hyp_id)
    return [event.detail["keep"] for event in events if "keep" in event.detail]  # type: ignore[misc]


def test_a_refinement_inside_the_card_s_own_error_is_kept_on_the_error_of_its_difference(
    ws: Workspace, store: StateStore
) -> None:
    """Two cards over the same sessions share their day-to-day noise, so the difference
    between them is known far better than either, and the bar is struck on that.

    A tenth more on every trade earns about a tenth more each session the trough rule
    trades, so the gain is real and small against the card's own error, and the two cards'
    sessions move together, so the difference's own error is about a tenth of either card's.
    A bar floored by the card's own error refused it; the rule keeps it, and it is the best."""
    hyp_id = classify(ws, store, PAIRED)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    best = loop.card(ws, store, hyp_id, "the trough rule")
    assert best.status == "keep" and compared(store, hyp_id) == [], "nothing to beat yet"
    edit(ws, run, LARGER)

    made = loop.card(ws, store, hyp_id, "a tenth more of the same trade")

    assert made.status == "keep"
    gain = made.metric - best.metric
    assert 0.0 < gain < 0.5 * made.metric_se, "inside the card's own floor"
    (against,) = compared(store, hyp_id)
    assert against["best"] == best.sha7
    assert against["paired"] is True and "unpaired" not in against
    assert against["difference"] == pytest.approx(gain)
    assert 0.5 * float(against["se"]) < gain  # type: ignore[arg-type]
    assert float(against["se"]) < 0.2 * made.metric_se  # type: ignore[arg-type]
    assert records.best_of(store, hyp_id) == (made.strategy_sha, made.metric)


def test_a_best_that_kept_no_measurement_is_compared_on_the_card_s_own_error_and_says_so(
    ws: Workspace, store: StateStore
) -> None:
    """A card recorded before cards kept what they were measured from has nothing to pair
    with, so the rule reads as it did before it paired — on the candidate's own error — and
    the record of the comparison says that is what it did, and why."""
    hyp_id = classify(ws, store, PAIRED)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    best = loop.card(ws, store, hyp_id, "the trough rule")
    store.connection.execute(
        "UPDATE cards SET measured_sha = NULL WHERE strategy_sha = ?", (best.strategy_sha,)
    )
    edit(ws, run, LARGER)

    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, hyp_id, "a tenth more of the same trade")

    made = records.cards_of(store, hyp_id)[-1]
    assert made.status == "redundant", "not kept, then the same book inside the same floor"
    (against,) = compared(store, hyp_id)
    assert against == {
        "best": best.sha7,
        "difference": made.metric - best.metric,
        "se": made.metric_se,
        "paired": False,
        "unpaired": UNMEASURED,
    }
    assert records.best_of(store, hyp_id) == (best.strategy_sha, best.metric)


def test_a_difference_whose_error_is_not_a_number_is_compared_on_the_card_s_own_error(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bar struck on an error that is not a number would be `min_delta` alone, under any
    `k_se`, so the comparison reads the card's own error, the one error there is, and the
    record says why."""
    hyp_id = classify(ws, store, PAIRED)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    best = loop.card(ws, store, hyp_id, "the trough rule")
    paired = records.Measurement.against

    def unread(self: records.Measurement, other: records.Measurement) -> tuple[float, float] | None:
        found = paired(self, other)
        return None if found is None else (found[0], math.nan)

    monkeypatch.setattr(records.Measurement, "against", unread)
    edit(ws, run, LARGER)

    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, hyp_id, "a tenth more of the same trade")

    made = records.cards_of(store, hyp_id)[-1]
    assert made.status == "redundant", "not kept on its own error, then a repeat"
    (against,) = compared(store, hyp_id)
    assert against == {
        "best": best.sha7,
        "difference": made.metric - best.metric,
        "se": made.metric_se,
        "paired": False,
        "unpaired": UNREAD,
    }


def test_a_best_whose_measurement_does_not_pair_is_compared_on_the_card_s_own_error(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two measurements struck under readings that moved between them do not pair, so the
    comparison reads the card's own error and says so."""
    hyp_id = classify(ws, store, PAIRED)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    best = loop.card(ws, store, hyp_id, "the trough rule")
    monkeypatch.setattr(records.Measurement, "pairs", lambda self, other: False)
    edit(ws, run, LARGER)

    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, hyp_id, "a tenth more of the same trade")

    made = records.cards_of(store, hyp_id)[-1]
    (against,) = compared(store, hyp_id)
    assert against == {
        "best": best.sha7,
        "difference": made.metric - best.metric,
        "se": made.metric_se,
        "paired": False,
        "unpaired": UNPAIRED,
    }


def test_a_hypothesis_pinned_before_the_paired_rule_keeps_the_rule_its_k_se_was_chosen_for(
    ws: Workspace, store: StateStore
) -> None:
    """A pin that records no keep rule was made when the bar was the larger of the card's own
    error and the difference's, and its `k_se` was chosen for that: the refinement the paired
    rule keeps is judged on the card's own error, not kept, and the record says which rule
    judged it."""
    hyp_id = classify(ws, store, PAIRED)
    store.connection.execute(
        "UPDATE hypotheses SET pins = json_remove(pins, '$.keep_rule') WHERE hyp_id = ?",
        (hyp_id,),
    )
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    best = loop.card(ws, store, hyp_id, "the trough rule")
    edit(ws, run, LARGER)

    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, hyp_id, "a tenth more of the same trade")

    made = records.cards_of(store, hyp_id)[-1]
    assert made.status == "redundant", "not kept under the floored rule, then a repeat"
    (against,) = compared(store, hyp_id)
    assert against["paired"] is True and against["floored"] is True
    assert against["se"] == made.metric_se
    assert records.best_of(store, hyp_id) == (best.strategy_sha, best.metric)


def edge_of(card: Card) -> dict[str, object]:
    """The `edge_per_trade` evidence a card carries."""
    (gate,) = [gate for gate in card.gate_results if gate.id == "edge_per_trade"]
    return dict(gate.evidence)


def test_a_declared_grid_is_part_of_the_search_every_card_s_margin_is_struck_for(
    ws: Workspace, store: StateStore
) -> None:
    """A card is one draw of the cards before it, itself and the settings its family declared
    tried outside kanso; a turn's cards are each one draw of every proposal of the turn, and
    the grid, beside the cards before it."""
    grid = b"# pre-registered: 40 settings\n"
    (ws.root / "evidence").mkdir()
    (ws.root / "evidence" / "grid.md").write_bytes(grid)
    declared = {"count": 40, "source": "evidence/grid.md", "sha256": sha256(grid).hexdigest()}
    hyp_id = classify(ws, store, {**PAIRED, "prior_trials": declared})
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    drawn = records.candidates(store, hyp_id)

    one = edge_of(loop.card(ws, store, hyp_id, "the trough rule"))

    assert (one["trials"], one["prior_trials"]) == (drawn + 1 + 40, 40)
    assert one["expected_maximum"] == search_margin(drawn + 1 + 40)
    drawn = records.candidates(store, hyp_id)
    turn = loop.run_batch(
        ws, store, hyp_id, [("weak", WEAK, ["refactor"]), ("larger", LARGER, ["refactor"])], slots=2
    )
    assert [(edge_of(card)["trials"], edge_of(card)["prior_trials"]) for card in turn] == [
        (drawn + 2 + 40, 40)
    ] * 2
    assert all(card.n_trials <= records.n_trials(store, hyp_id) for card in turn), (
        "a card's n_trials stays kanso's own cards"
    )


def test_a_hypothesis_held_under_a_day_signs_by_the_hour_and_the_same_bytes_still_repeat(
    ws: Workspace, store: StateStore
) -> None:
    """Read by the hour, a span marks the day with the hours it was open in, and a
    byte-identical card is still the repeat it was."""
    hourly = document(
        id="demo_hourly",
        horizon="4h",
        objective={"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    )
    hyp_id = classify(ws, store, hourly)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, hyp_id, "the trough rule")
    assert kept.status == "keep"

    with pytest.raises(loop.RedundantError, match="result is already known"):
        loop.card(ws, store, hyp_id, "the very same file")

    assert statuses(store, hyp_id) == ["keep", "keep", "redundant"]
    (event,) = store.events(kind=loop.REDUNDANT, subject=hyp_id)
    assert (event.detail["like"], event.detail["pct"]) == (kept.sha7, 100.0)
    (row,) = store.connection.execute(
        "SELECT signature FROM signatures WHERE strategy_sha = ?", (kept.strategy_sha,)
    ).fetchall()
    stored = json.loads(str(row["signature"]))
    held = measured_as_scored(store, kept).run
    assert stored == records.signature(held, hourly=True) != records.signature(held)


def test_a_spelling_that_holds_the_same_book_is_redundant_and_the_lane_is_restored(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The signature reads what a run held, not how the file that held it was written."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    respelt = REVERTING.replace(b"self.long = False", b"self.long = bool(0)")
    assert respelt != REVERTING
    edit(ws, run, respelt)

    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, registered, "the same rule, spelt otherwise")

    assert (lane_of(ws, run) / "strategy.py").read_bytes() == REVERTING
    assert statuses(store) == ["keep", "keep", "redundant"]
    assert records.best_of(store, registered) == (kept.strategy_sha, kept.metric)
    (event,) = store.events(kind=loop.REDUNDANT, subject=registered)
    assert event.detail["like"] == kept.sha7
    assert event.detail["sessions"] == 31, "one session per day of the research window"
    assert event.detail["matched"] == 31
    # A redundant miss is judged, so what it held is stored too: the third spelling of an
    # idea is refused against the second as well as the first.
    stored = store.connection.execute(
        "SELECT sessions FROM signatures WHERE strategy_sha = ? AND hyp_id = ?"
        " AND hypothesis_sha = ? AND snapshot_id = ? AND criteria_version = ?",
        (
            sha256(respelt).hexdigest(),
            registered,
            run.hypothesis_sha,
            run.snapshot_id,
            run.criteria_version,
        ),
    ).fetchall()
    assert [row["sessions"] for row in stored] == [31]


def test_a_book_already_measured_whose_number_moved_is_a_discard_and_still_on_record(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The other side of the second clause: the book matched and the numbers did not.

    The stored anchor is moved a thousand away from what this data pays, which is the
    shape the live workspace of 2026-09-18 measured on an intraday hypothesis whose
    objective is a per-trade edge: one anchor, 289 matches, scores from -18.780 to 9.179
    around its own -4.5452. Such a candidate is not a repeat and is not refused -- and
    the fact that its book was already measured is still the one thing about it the next
    proposal can act on, so it is recorded under its own kind.
    """
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    store.connection.execute(
        "UPDATE signatures SET metric = metric + 1000 WHERE strategy_sha = ?",
        (kept.strategy_sha,),
    )
    edit(ws, run, REVERTING.replace(b"self.long = False", b"self.long = bool(0)"))

    made = loop.card(ws, store, registered, "the same rule, spelt otherwise")

    assert made.status == "discard", "an experiment, because the two numbers say so"
    assert store.events(kind=loop.REDUNDANT, subject=registered) == []
    (event,) = store.events(kind=loop.SAME_BOOK, subject=registered)
    assert event.detail["like"] == kept.sha7
    assert event.detail["matched"] == event.detail["sessions"] == 31
    assert event.detail["pct"] == 100.0
    assert event.detail["metric"] == made.metric
    assert event.detail["like_metric"] == kept.metric + 1000
    assert event.detail["desc"] == "the same rule, spelt otherwise"
    assert event.detail["floor"] < 1000, "which is why the two numbers are two results"


def _readings(store: StateStore, sha: str) -> list[tuple[float, str]]:
    """What the stored books for these bytes earned, and what each was measured under.

    A list because the reading is part of the key: the same bytes judged under a second
    reading are a second row and not a replacement.
    """
    return [
        (float(row["metric"]), str(row["measured_under"]))
        for row in store.connection.execute(
            "SELECT metric, measured_under FROM signatures WHERE strategy_sha = ? ORDER BY rowid",
            (sha,),
        )
    ]


def test_a_stored_number_is_measured_under_a_reading_the_four_pins_do_not_carry(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """`folds` moves a number with the hypothesis file, the snapshot and the criteria still.

    A signature is selected on four pins, and `[research] folds` is in none of them: it is
    a `kanso.toml` key, so it moves no hypothesis sha, no snapshot id, and no criteria
    version, which is this package's version and a digest of `criteria/library/*.yaml`.
    The same bytes over the same data measured over three folds instead of four earn a
    different number, so the reading is stored beside the number and it moves with it —
    beside the first reading's row and not over it, which is what leaves the four-fold
    anchor standing for the day the operator sets `folds` back.
    """
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    before = _readings(store, kept.strategy_sha)
    loop.end(ws, store, registered)

    other = tuned(ws, folds=3)
    resumed = loop.begin(other, store, registered)

    assert (resumed.hypothesis_sha, resumed.snapshot_id, resumed.criteria_version) == (
        run.hypothesis_sha,
        run.snapshot_id,
        run.criteria_version,
    ), "every pin the anchor is selected by stands still"
    after = _readings(store, kept.strategy_sha)
    assert len(before) == 1 and len(after) == 2, "a second reading is a second row"
    assert after[0] == before[0], "the four-fold anchor is where the four-fold run left it"
    assert after[1][0] != before[0][0], "and the same bytes over the same data earn another number"
    assert after[1][1] != before[0][1], "which is why the reading is stored, and why it moved"


def test_the_settings_the_digest_leaves_out_move_no_number(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """`annualisation` looks like a reading and is not; `account` and `currency` are one
    only through the venue model.

    All three are `[research]` keys of the rendered template. No objective is passed an
    annualisation. `account` and `currency` are the lowest layer of a venue's model,
    beneath the broker's declaration and the operator's `venues.<MIC>` override, so they
    reach a number only through the venue model the digest carries whole — and this
    workspace's broker declares both. So the same bytes over the same data score the same
    number under all three changed, and the digest names none of them on its own. Wiring
    `annualisation` is what makes this fail, and the digest has to take it on the same day.
    """
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    before = _readings(store, kept.strategy_sha)
    loop.end(ws, store, registered)

    other = tuned(ws, annualisation=252, account='"cash"', currency='"EUR"')
    loop.begin(other, store, registered)

    assert _readings(store, kept.strategy_sha) == before


def test_the_keep_rule_is_asked_before_the_signature(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A candidate that beats the best is a keep whatever it resembles: refusing it
    unmeasured would hide exactly the improvement a signature cannot see."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    loop.card(ws, store, registered, "the trough rule")
    monkeypatch.setattr(loop, "_keeps", lambda *_: True)
    edit(ws, run, REVERTING.replace(b"self.long = False", b"self.long = bool(0)"))

    again = loop.card(ws, store, registered, "the same book, judged better")

    assert again.status == "keep"
    assert store.events(kind=loop.REDUNDANT, subject=registered) == []


def test_the_share_of_sessions_that_makes_a_book_redundant_is_read_from_kanso_toml(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measured: WEAK holds nothing on 10 of the window's 31 sessions, as the flat baseline
    does on all 31 — a book matched at 30 percent and not at the template's 97.

    The same run signed at period ends alone matched on 17: seven of those sessions WEAK
    opened and closed a position in, and was flat only at the instant it was sampled.

    The floor is widened to admit any number, because the share is the clause under test
    and not whether WEAK's result is the baseline's, which the test below is about.
    """
    monkeypatch.setattr(loop, "_noise_floor", lambda *_: float("inf"))
    workspace = tuned(ws, redundant_pct=30)
    run = loop.begin(workspace, store, registered)
    edit(workspace, run, WEAK)

    with pytest.raises(loop.RedundantError):
        loop.card(workspace, store, registered, "buy any fall")

    (event,) = store.events(kind=loop.REDUNDANT, subject=registered)
    assert (event.detail["matched"], event.detail["sessions"]) == (10, 31)
    assert event.detail["like"] == run.base_sha[:7]


PEAKING = REVERTING.replace(
    b"if first > second > third and not self.long", b"if first < second < third and not self.long"
).replace(
    b"elif first < second < third and self.long", b"elif first > second > third and self.long"
)
"""The trough-buyer turned round: it buys the peak and sells the trough, and loses on every
tooth of the saw."""


def test_a_book_already_held_that_earned_another_number_is_a_discard_not_a_repeat(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The matcher's premise, tested rather than asserted, on the run above with its own
    floor back: PEAKING holds the baseline's book on 9 of 31 sessions and scores -15.6129
    against the baseline's 0.0, nine times the 1.6095 that separates two results here — half
    its error of 3.219, a Sharpe over 31 sessions being known to no better than that. Its
    result is not already known, so it is a card of the ordinary kind — counted, coverable
    and shown to the next proposal as a change that was tried and measured.

    WEAK was this test's candidate while the error was the spread of four fold Sharpes, which
    agreed to 0.0026 on the saw-tooth; read off the sessions, its -0.0616 is inside the
    floor, and a repeat.
    """
    workspace = tuned(ws, redundant_pct=29)
    run = loop.begin(workspace, store, registered)
    edit(workspace, run, PEAKING)

    made = loop.card(workspace, store, registered, "buy the peak")

    assert made.status == "discard"
    assert store.events(kind=loop.REDUNDANT, subject=registered) == []
    setup = loop._setup(workspace, store, loop._pinned(workspace, store, run))
    floor = loop._noise_floor(setup, made.metric_se)
    assert abs(made.metric - 0.0) > 9 * floor, "the baseline is flat and this one is not"
    # The book did match at the configured share, so the share is not what let it through.
    books = {
        str(row["strategy_sha"]): json.loads(str(row["signature"]))
        for row in store.connection.execute("SELECT strategy_sha, signature FROM signatures")
    }
    base, candidate = books[run.base_sha], books[made.strategy_sha]
    shared = base.keys() & candidate.keys()
    assert (sum(1 for day in shared if base[day] == candidate[day]), len(shared)) == (9, 31)


def test_a_flat_strategy_repeats_the_flat_baseline_but_the_baseline_repeats_nothing(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Holding nothing is a book too, and the baseline is exempt: it is the best blob of
    the last run, whose signature is already stored."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, FLAT + b"# spelt otherwise\n")
    with pytest.raises(loop.RedundantError, match="already known"):
        loop.card(ws, store, registered, "still trades nothing")
    edit(ws, run, REVERTING)
    loop.card(ws, store, registered, "the trough rule")
    loop.end(ws, store, registered)

    resumed = loop.begin(ws, store, registered)

    assert resumed.base_sha == sha256(REVERTING).hexdigest()
    assert statuses(store) == ["keep", "redundant", "keep", "keep"], (
        "the flat respelling, then the trough rule, then the baseline of the second run"
    )
    assert len(store.events(kind=loop.REDUNDANT, subject=registered)) == 1


def test_a_baseline_that_discards_on_a_book_already_judged_is_a_card_not_a_redundant_miss(
    ws: Workspace, store: StateStore
) -> None:
    """The exemption the keep rule cannot stand in for: a baseline that fails a gate does not
    keep, and the flat book it holds was stored by the run before it. A run exists to
    climb from its base, so the base is always measured."""
    hyp_id = classify(
        ws,
        store,
        document(
            constraints=[{"id": "strategy_integrity"}, {"id": "min_trades", "params": {"min": 4}}]
        ),
    )
    loop.begin(ws, store, hyp_id)
    loop.end(ws, store, hyp_id)

    again = loop.begin(ws, store, hyp_id, from_workspace=True)

    assert again.base_sha == sha256(FLAT).hexdigest()
    assert statuses(store, hyp_id) == ["discard", "discard"]
    assert records.cards_of(store, hyp_id)[-1].run_id == again.run_id
    assert store.events(kind=loop.REDUNDANT, subject=hyp_id) == []


def test_a_card_that_is_worse_is_discarded_and_the_lane_is_restored(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    loop.card(ws, store, registered, "the trough rule")
    edit(ws, run, WEAK)
    worse = loop.card(ws, store, registered, "one step of memory")

    assert worse.status == "discard"
    assert worse.metric < 0.0
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == REVERTING
    assert ws.path("hypotheses", registered, "strategy.py").read_bytes() == REVERTING


def test_a_discard_before_the_first_keep_restores_the_run_s_base(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(
        ws,
        store,
        document(
            constraints=[{"id": "strategy_integrity"}, {"id": "min_trades", "params": {"min": 99}}]
        ),
    )
    run = loop.begin(ws, store, hyp_id)
    assert run.best_sha is None
    edit(ws, run, WEAK)
    assert loop.card(ws, store, hyp_id, "still not enough trades").status == "discard"
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


def test_a_gate_the_operator_required_judges_the_card_and_the_model_cannot_loosen_it(
    ws: Workspace, store: StateStore
) -> None:
    """The authority rule where it has to hold: the loop, on a real card.

    The classification asks for four trades and the operator requires ninety-nine. The
    card trades and is discarded, so what ran is the operator's number.
    """
    hyp_id = classify(
        ws,
        store,
        document(
            required_constraints=[{"id": "min_trades", "params": {"min": 99}}],
            constraints=[{"id": "strategy_integrity"}, {"id": "min_trades", "params": {"min": 4}}],
        ),
    )
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, WEAK)

    made = loop.card(ws, store, hyp_id, "trades, but not ninety-nine times")

    assert made.status == "discard"
    (gate,) = [found for found in made.gate_results if found.id == "min_trades"]
    assert gate.passed is False
    assert gate.evidence["min"] == 99, "the operator's floor ran, not the classifier's 4"
    assert made.n_trades > 4, "and it would have passed the number the model chose"


def test_a_card_that_raises_is_a_crash_carrying_its_traceback_tail(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    edit(ws, run, RAISING)
    crashed = loop.card(ws, store, registered, "asks the impossible")

    assert crashed.status == "crash"
    assert crashed.metric == 0.0
    assert crashed.measured_sha is None, "a crash measured nothing and keeps nothing"
    assert records.cards_of(store, registered)[-1].measured_sha is None
    assert crashed.crash_tail is not None
    assert "the card asked for the impossible" in crashed.crash_tail
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


def test_code_that_violates_the_boundary_is_discarded_before_it_runs(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    edit(ws, run, READING)
    refused = loop.card(ws, store, registered, "reads the filesystem")

    assert refused.status == "discard"
    assert (refused.metric, refused.wall_s, refused.peak_mem_gb) == (0.0, 0.0, 0.0)
    assert refused.measured_sha is None, "nothing ran, so there is nothing to keep"
    assert [gate.id for gate in refused.gate_results] == ["strategy_integrity"]
    assert not refused.gate_results[0].passed
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


SHADOWING = REVERTING.replace(
    b"        self.long = False\n\n    def on_bar",
    b"        self.long = False\n        self._close = 3\n\n    def on_bar",
)
"""REVERTING keeping a column index under the name of the harness's own exit method."""


def test_a_strategy_binding_a_name_its_base_owns_is_a_wrong_answer_and_not_a_crash(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Measured before the rule: this card ran, and crashed at its first exit with
    `TypeError: 'int' object is not callable` inside `submit_exit`, because the harness's
    `_close` had been replaced by an int. A crash tells the proposer nothing it can act on."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, SHADOWING)

    refused = loop.card(ws, store, registered, "keeps the close's column")

    assert refused.status == "discard"
    assert (refused.metric, refused.wall_s) == (0.0, 0.0)
    assert [gate.id for gate in refused.gate_results] == ["strategy_integrity"]
    (problem,) = refused.gate_results[0].evidence["problems"]
    assert str(problem).startswith(
        "line 17: '_close' belongs to KansoStrategy, and binding 'self._close' replaces it"
    )
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


def test_a_baseline_binding_a_name_its_base_owns_refuses_the_run_naming_it(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, DOCUMENT, SHADOWING)

    with pytest.raises(PreconditionError, match="line 17: '_close' belongs to KansoStrategy") as (
        caught
    ):
        loop.begin(ws, store, hyp_id)

    assert records.active(store, hyp_id) is None
    assert f"fix hypotheses/{hyp_id}/strategy.py" in (caught.value.remedy or "")


def test_editing_the_hypothesis_inside_a_run_is_rejected_and_restored(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    pinned = store.get_blob(run.hypothesis_sha)
    (lane_of(ws, run) / "hypothesis.yaml").write_bytes(pinned + b"\n# a wider window\n")
    edit(ws, run, REVERTING)

    refused = loop.card(ws, store, registered, "widen the window")
    assert refused.status == "discard"
    assert refused.wall_s == 0.0
    assert "no longer equals the blob" in str(refused.gate_results[0].evidence)
    assert (lane_of(ws, run) / "hypothesis.yaml").read_bytes() == pinned


def test_a_file_that_is_not_one_of_the_three_is_rejected(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    (lane_of(ws, run) / "notes.md").write_text("learnings", encoding="utf-8")
    refused = loop.card(ws, store, registered, "left a note behind")
    assert refused.status == "discard"
    assert "notes.md" in str(refused.gate_results[0].evidence)


def test_a_lane_without_a_strategy_has_nothing_to_evaluate(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    (lane_of(ws, run) / "strategy.py").unlink()
    with pytest.raises(PreconditionError, match="it has been restored"):
        loop.card(ws, store, registered, "nothing at all")
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


def test_a_card_without_a_run_is_refused(ws: Workspace, store: StateStore, registered: str) -> None:
    with pytest.raises(PreconditionError, match="has no active run"):
        loop.card(ws, store, registered, "no run at all")


def test_a_card_from_another_lane_is_refused(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    loop.begin(ws, store, registered)
    with pytest.raises(PreconditionError, match="lanes never share a lane directory"):
        loop.card(ws, store, registered, "from the wrong lane", lane="l1")


# --- history and isolation ---------------------------------------------------


def test_history_survives_every_restore(ws: Workspace, store: StateStore, registered: str) -> None:
    run = loop.begin(ws, store, registered)
    for source, desc in ((REVERTING, "the trough rule"), (WEAK, "one step"), (RAISING, "boom")):
        edit(ws, run, source)
        loop.card(ws, store, registered, desc)

    assert statuses(store) == ["keep", "keep", "discard", "crash"]
    rows = results_tsv(store, registered).splitlines()
    assert len(rows) == 5
    assert [row.split("\t")[8] for row in rows[1:]] == [
        loop.BASELINE,
        "the trough rule",
        "one step",
        "boom",
    ]
    assert [int(row.split("\t")[3]) for row in rows[1:]] == [1, 2, 3, 4]
    assert records.n_trials(store, registered) == 4


def test_two_lane_directories_never_touch_each_other_s_files(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    other = classify(ws, store, document(id="demo_alt"), REVERTING)
    left = loop.begin(ws, store, registered)
    right = loop.begin(ws, store, other, lane="l1")

    assert lane_of(ws, left) != lane_of(ws, right)
    assert (lane_of(ws, left) / "strategy.py").read_bytes() == FLAT
    assert (lane_of(ws, right) / "strategy.py").read_bytes() == REVERTING

    edit(ws, left, WEAK)
    loop.card(ws, store, registered, "one step of memory")

    assert (lane_of(ws, right) / "strategy.py").read_bytes() == REVERTING
    assert [card.lane for card in records.cards_of(store, other)] == ["l1"]
    assert {card.lane for card in records.cards_of(store, registered)} == {"op"}


def test_end_closes_the_run_and_removes_only_the_lane_directory(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    log = ws.path("runs", "op", f"{registered}-{run.tag}.jsonl")
    log.write_text("{}\n", encoding="utf-8")

    closed = loop.end(ws, store, registered)

    assert closed.ended_at is not None
    assert not lane_of(ws, run).exists()
    assert log.exists()
    assert records.active(store, registered) is None
    assert len(records.cards_of(store, registered)) == 1
    assert store.get_blob(run.base_sha) == FLAT
    assert records.best_of(store, registered)[0] == run.best_sha
    assert results_file(ws, registered).exists()


def test_ending_a_hypothesis_that_is_not_running_is_refused(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    with pytest.raises(PreconditionError, match="has no active run"):
        loop.end(ws, store, registered)


def test_a_later_run_resumes_from_the_best_and_from_workspace_starts_over(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    loop.end(ws, store, registered)

    resumed = loop.begin(ws, store, registered)
    assert resumed.base_sha == kept.strategy_sha
    assert (lane_of(ws, resumed) / "strategy.py").read_bytes() == REVERTING
    loop.end(ws, store, registered)

    ws.path("hypotheses", registered, "strategy.py").write_bytes(FLAT)
    restarted = loop.begin(ws, store, registered, from_workspace=True)
    assert restarted.base_sha == sha256(FLAT).hexdigest()
    assert restarted.best_sha == restarted.base_sha, "its own baseline is the new best"
    assert [event.kind for event in store.events(subject=registered)].count("best_cleared") == 1


def test_a_run_begins_from_the_reseed_the_queue_passage_carries_and_keeps_the_best(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Two ancestries, two records: the re-seeded run climbs from its own base, and the
    hypothesis's best moves only when a keep beats it."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    loop.end(ws, store, registered)
    weak = store.put_blob(WEAK)
    scheduler.requeue(store, registered, scheduler.STALL_PRIORITY, reseed_from=weak)

    reseeded = loop.begin(ws, store, registered)

    assert reseeded.base_sha == weak
    assert (lane_of(ws, reseeded) / "strategy.py").read_bytes() == WEAK
    assert reseeded.best_sha == weak, "its baseline is its own first keep"
    assert records.best_of(store, registered) == (kept.strategy_sha, kept.metric)
    assert champion(ws, store, registered) == kept.strategy_sha, "the file is the champion"
    assert doctor._best(ws, None).status == "ok"
    begun = store.events(kind=passages.BEGUN, subject=registered)[-1]
    assert begun.detail[passages.RESEED_FROM] == weak
    assert passages.reseed_of(store, registered) is None, "beginning consumed it"
    assert store.events(kind="best_cleared", subject=registered) == []
    # Climbing back to the best's bytes beats this run's own best, so the keep rule —
    # which runs first — keeps it rather than reading it as redundant; and an equal
    # metric does not beat the hypothesis's best, which stays where it was.
    edit(ws, reseeded, REVERTING)
    climbed = loop.card(ws, store, registered, "the trough rule again")
    assert climbed.status == "keep"
    assert records.require_active(store, registered).best_sha == kept.strategy_sha
    assert records.best_of(store, registered) == (kept.strategy_sha, kept.metric)
    assert best_run_id(store, registered) == run.run_id, "an equal metric beats nothing"
    assert champion(ws, store, registered) == kept.strategy_sha


def test_a_re_seeded_keep_moves_the_champion_file_only_when_it_moves_the_best(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The workspace `strategy.py` follows the hypothesis's best, not the run's: a lesser
    keep of a re-seeded run leaves it, and the keep that beats the best rewrites it."""
    first = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    scheduler.requeue(store, registered, scheduler.STALL_PRIORITY, reseed_from=store.put_blob(WEAK))

    reseeded = loop.begin(ws, store, registered)

    baseline = records.cards_of(store, registered)[-1]
    assert (baseline.status, baseline.strategy_sha) == ("keep", sha256(WEAK).hexdigest())
    assert baseline.metric <= 0.0, "measured: WEAK earns nothing, so it does not beat FLAT"
    assert best_run_id(store, registered) == first.run_id
    assert ws.path("hypotheses", registered, "strategy.py").read_bytes() == FLAT
    assert doctor._best(ws, None).status == "ok"

    edit(ws, reseeded, REVERTING)
    beaten = loop.card(ws, store, registered, "the trough rule")

    assert beaten.status == "keep"
    assert best_run_id(store, registered) == reseeded.run_id
    assert champion(ws, store, registered) == beaten.strategy_sha
    assert ws.path("hypotheses", registered, "strategy.py").read_bytes() == REVERTING


def test_from_workspace_outranks_a_reseed_and_a_missing_blob_is_ignored(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    edit(ws, run, REVERTING)
    kept = loop.card(ws, store, registered, "the trough rule")
    loop.end(ws, store, registered)

    scheduler.requeue(store, registered, scheduler.STALL_PRIORITY, reseed_from="c" * 64)
    resumed = loop.begin(ws, store, registered)
    assert resumed.base_sha == kept.strategy_sha, "a blob the store lacks re-seeds nothing"
    loop.end(ws, store, registered)

    scheduler.requeue(store, registered, scheduler.STALL_PRIORITY, reseed_from=store.put_blob(WEAK))
    ws.path("hypotheses", registered, "strategy.py").write_bytes(FLAT)  # a keep rewrote it
    restarted = loop.begin(ws, store, registered, from_workspace=True)
    assert restarted.base_sha == sha256(FLAT).hexdigest()
    assert records.best_of(store, registered)[0] == restarted.base_sha


# --- the pieces the loop is assembled from -----------------------------------


def test_the_memory_cap_is_the_lane_share_floored_at_the_baseline_s_need(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    assert loop.mem_cap(ws, run) == ENVELOPE.plan.mem_per_lane_gb

    heavy = run.model_copy(update={"baseline_peak_mem_gb": 100.0})
    assert loop.mem_cap(ws, heavy) == loop.HEADROOM * 100.0

    ws.path("envelope.yaml").unlink()
    assert loop.mem_cap(ws, run) == loop.HEADROOM * run.baseline_peak_mem_gb


@pytest.mark.parametrize("declared, peak, cap", [(2.0, 0.25, 2.0), (0.5, 4.0, 12.0)])
def test_a_declared_lane_memory_is_what_a_card_of_that_lane_may_hold(
    ws: Workspace,
    store: StateStore,
    registered: str,
    declared: float,
    peak: float,
    cap: float,
) -> None:
    """`[env] mem_per_lane_gb` is the first way the plan figure can fall under 4 GB, so
    it is the first way a card's kill threshold can: the lane's share unless the run's
    own baseline needed more, and never under three times that."""
    run = loop.begin(ws, store, registered)
    plan = ENVELOPE.plan.model_copy(update={"mem_per_lane_gb": declared})
    write_envelope(ws, ENVELOPE.model_copy(update={"plan": plan}))

    assert loop.mem_cap(ws, run.model_copy(update={"baseline_peak_mem_gb": peak})) == cap


def test_a_turn_s_cards_share_the_lane_and_a_width_it_cannot_fund_is_refused(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """No card is held below three times what the baseline needed, one at a time or several:
    a width whose part of the share falls under that is refused before anything runs, with
    the widest turn the share funds and the share the asked width needs. Measured: a child of
    a dense tick window holds about 0.4 GB, and 0.18.0 held each of seven to 0.36 GB."""
    run = loop.begin(ws, store, registered)
    plan = ENVELOPE.plan.model_copy(update={"mem_per_lane_gb": 2.5})
    write_envelope(ws, ENVELOPE.model_copy(update={"plan": plan}))
    dense = run.model_copy(update={"baseline_peak_mem_gb": 0.4})

    assert loop.mem_cap(ws, dense, slots=2) == 1.25
    with pytest.raises(PreconditionError, match=r"0\.36 GB a card, under the 1\.20 GB") as refused:
        loop.mem_cap(ws, dense, slots=7)
    assert "`[research] cards_per_turn = 2`" in str(refused.value.remedy)
    assert "`[env] mem_per_lane_gb = 8.40`" in str(refused.value.remedy)

    plan = ENVELOPE.plan.model_copy(update={"mem_per_lane_gb": 8.4})
    write_envelope(ws, ENVELOPE.model_copy(update={"plan": plan}))
    assert loop.mem_cap(ws, dense, slots=7) == pytest.approx(1.2), "the share it named funds it"
    plan = ENVELOPE.plan.model_copy(update={"mem_per_lane_gb": 2.4})
    write_envelope(ws, ENVELOPE.model_copy(update={"plan": plan}))
    with pytest.raises(PreconditionError) as refused:
        loop.mem_cap(ws, dense, slots=3)
    assert "`[research] cards_per_turn = 2`" in str(refused.value.remedy), "2.4 GB funds two"


def test_a_batch_records_a_refusal_and_a_turn_with_nothing_to_run(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kanso.nautilus.backtest import RunResult
    from kanso.nautilus.sizing import Refusal

    run = loop.begin(ws, store, registered)
    good = (ws.root / run.dir / "strategy.py").read_bytes()
    bad = (
        b"from kanso.nautilus.strategy import KansoStrategy\n"
        b"class Strategy(KansoStrategy):\n"
        b"    def on_bar(self, bar):\n"
        b"        self.cache\n"
    )

    def fake(
        requests: object, catalog_path: object, workdir: object, extensions: object = ()
    ) -> list[RunResult]:
        request = requests[0]  # type: ignore[index]
        return [
            RunResult(
                run=backtest._empty(request),
                wall_s=0.1,
                peak_mem_gb=0.1,
                intents=(),
                refused=Refusal("one_position", 0, "DEMO.XNAS", "SELL", {}, "refused"),
            )
        ]

    monkeypatch.setattr(loop.backtest, "run_subprocesses", fake)
    # `good` is the run's base, whose run the baseline stored; the refusal is the runner's, so
    # the slot is made to reach it rather than be judged on that run (`loop._same_program`).
    monkeypatch.setattr(loop.rerun, "fingerprint", lambda source: None)
    made = loop.run_batch(
        ws,
        store,
        registered,
        [("peek", bad, ["refactor"]), ("refuse", good, ["refactor"])],
        slots=2,
    )
    assert [card.status for card in made] == ["discard", "discard"]
    assert [card.measured_sha for card in made] == [None, None], "neither ran to a result"
    only = loop.run_batch(ws, store, registered, [("peek", bad, ["refactor"])], slots=1)
    assert only[0].status == "discard"


def test_a_turn_s_cards_each_run_on_the_card_budget_times_the_turn_s_width(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The children of a turn share the lane's cores, so each runs on the card budget times
    the width and the lane's share divided by it. A child the runner killed for its memory or
    its clock is a crash carrying the `resources` verdict that says which limit and what it
    reached."""
    from kanso.nautilus.backtest import RunResult

    run = loop.begin(ws, store, registered)
    asked: list[backtest.RunRequest] = []

    def fake(
        requests: Sequence[backtest.RunRequest],
        catalog_path: object,
        workdir: object,
        extensions: object = (),
    ) -> list[RunResult]:
        asked.extend(requests)
        return [
            RunResult(
                run=backtest._empty(request),
                wall_s=[12.5, 3.0][index],
                peak_mem_gb=[0.2, 2.75][index],
                intents=(),
                crashed=True,
                reason=[backtest.BUDGET, backtest.MEMORY][index],
                traceback_tail=None,
            )
            for index, request in enumerate(requests)
        ]

    monkeypatch.setattr(loop.backtest, "run_subprocesses", fake)
    made = loop.run_batch(
        ws,
        store,
        registered,
        [("slow", REVERTING, ["refactor"]), ("big", WEAK, ["refactor"])],
        slots=4,
    )

    assert [request.budget_s for request in asked] == [run.card_budget_s * 4] * 2
    assert [request.mem_cap_gb for request in asked] == [loop.mem_cap(ws, run, slots=4)] * 2
    assert [card.status for card in made] == ["crash", "crash"]
    killed = [[gate for gate in card.gate_results if gate.id == loop.RESOURCES] for card in made]
    assert [gate.passed for gates_of in killed for gate in gates_of] == [False, False]
    assert killed[0][0].evidence == {
        "killed": "budget",
        "budget_s": round(run.card_budget_s * 4, 1),
        "wall_s": 12.5,
        "slots": 4,
    }
    assert killed[1][0].evidence == {
        "killed": "memory",
        "cap_gb": round(loop.mem_cap(ws, run, slots=4), 3),
        "peak_gb": 2.75,
        "slots": 4,
    }


def test_a_batched_card_carries_the_digest_one_card_of_the_same_bytes_carries(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A card that ran carries what its trades did, however it was run. Measured before
    this, on 0.18.0 and 0.19.0: `run_batch` recorded every card with no digest, so a
    batched card's twelve digest cells in `results.tsv` were empty and the proposer was
    shown none of its trades — on the path tick lanes were meant to search with. The
    batched replay is what is measured, so the same bytes are not judged on the run the
    first card stored (`loop._same_program`)."""
    run = loop.begin(ws, store, registered)
    edit(ws, run, WEAK)
    alone = loop.card(ws, store, registered, "weak, one card")
    monkeypatch.setattr(loop.rerun, "fingerprint", lambda source: None)

    together = loop.run_batch(
        ws,
        store,
        registered,
        [("weak, in a turn", WEAK, ["refactor"]), ("revert", REVERTING, ["refactor"])],
        slots=2,
    )

    assert alone.digest is not None and alone.digest.fills > 0
    assert together[0].digest == alone.digest
    assert together[1].digest is not None
    cells = together[0].row().split("\t")[9:]
    assert cells == alone.row().split("\t")[9:] and any(cells)


def test_a_card_killed_for_its_memory_says_so_and_one_that_raised_does_not(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("kanso.nautilus.backtest.MEMORY_POLL_S", 0.0)
    run = loop.begin(ws, store, registered)
    edit(ws, run, RAISING)
    raised = loop.card(ws, store, registered, "raises")
    monkeypatch.setattr(loop, "mem_cap", lambda *args, **kwargs: 1e-6)
    edit(ws, run, REVERTING)
    killed = loop.card(ws, store, registered, "outgrows its share")

    assert (raised.status, killed.status) == ("crash", "crash")
    assert [gate.id for gate in raised.gate_results] == ["strategy_integrity"]
    (verdict,) = [gate for gate in killed.gate_results if gate.id == loop.RESOURCES]
    assert verdict.passed is False
    assert verdict.evidence["killed"] == "memory"
    assert verdict.evidence["cap_gb"] == 0.0
    assert verdict.evidence["slots"] == 1


RECORDED: Final = ("cards", "signatures", "blobs", "events", "runs")
"""Every table a card writes to: the card, its book, its bytes and measurement, its event, and
the run whose best and budget it may move."""


def rows_of(store: StateStore) -> dict[str, list[tuple[object, ...]]]:
    return {
        table: [tuple(row) for row in store.connection.execute(f"SELECT * FROM {table}")]
        for table in RECORDED
    }


def test_a_probe_measures_what_a_card_of_the_run_records_and_records_nothing(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A repeat check means something only if the probe's number and book are the ones a card
    of the run would have recorded, and the probe leaves no trace a card would: otherwise it
    is a card by another name."""
    run = loop.begin(ws, store, registered)
    room = lanes.prepare(ws.path("runs", "op", ".probe"))
    setup = loop.setup_of(ws, store, run)
    before = rows_of(store)

    found = loop.probe(ws, store, run, setup, REVERTING, directory=room, cache={})
    respelt = REVERTING + b"# spelt otherwise\n"
    again = loop.probe(ws, store, run, setup, respelt, directory=room, cache={})

    assert rows_of(store) == before
    assert (found.books, found.like) == (1, None), "the flat baseline's book, and no match"
    assert found.measured is not None and found.measured.compute() == (found.metric, found.se)
    edit(ws, run, REVERTING)
    carded = loop.card(ws, store, registered, "the trough rule")
    assert carded.status == "keep"
    assert (found.metric, found.se) == (carded.metric, carded.metric_se)
    (stored,) = store.connection.execute(
        "SELECT signature FROM signatures WHERE strategy_sha = ?", (carded.strategy_sha,)
    ).fetchone()
    assert records.signature(found.result.run, setup.hourly) == json.loads(stored)
    # The respelling was matched before the card it repeats was stored, so it matched
    # nothing; once that card's book is on record the probe's answer is the card's own.
    assert again.like is None
    edit(ws, run, respelt)
    with pytest.raises(loop.RedundantError):
        loop.card(ws, store, registered, "the trough rule, spelt otherwise")
    (event,) = store.events(kind=loop.REDUNDANT, subject=registered)
    setup = loop.setup_of(ws, store, run)
    after = loop.probe(ws, store, run, setup, respelt, directory=room, cache={})
    assert after.like is not None and after.like.agreed
    assert after.like.like[:7] == event.detail["like"] == carded.strategy_sha[:7]
    assert (after.like.matched, after.like.shared) == (
        event.detail["matched"],
        event.detail["sessions"],
    )
    assert (after.metric, after.floor, after.like.earned) == (
        event.detail["metric"],
        event.detail["floor"],
        event.detail["like_metric"],
    )
    assert after.books == 3, "the baseline, the keep and the redundant card"


def test_a_probe_s_kill_carries_the_resources_verdict_a_card_s_would(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe killed for its memory measured nothing, and says what killed it in the
    numbers a card's `resources` verdict carries, so its caller reads no private of the loop."""
    monkeypatch.setattr("kanso.nautilus.backtest.MEMORY_POLL_S", 0.0)
    run = loop.begin(ws, store, registered)
    room = lanes.prepare(ws.path("runs", "op", ".probe"))
    monkeypatch.setattr(loop, "mem_cap", lambda *args, **kwargs: 1e-6)
    setup = loop.setup_of(ws, store, run)

    found = loop.probe(ws, store, run, setup, REVERTING, directory=room, cache={})
    edit(ws, run, REVERTING)
    carded = loop.card(ws, store, registered, "outgrows its share")

    assert found.result.crashed and found.measured is None
    assert found.killed == tuple(loop._killed(found.result, found.request))
    (verdict,) = found.killed
    (card_s,) = [gate for gate in carded.gate_results if gate.id == loop.RESOURCES]
    assert (verdict.id, verdict.passed) == (loop.RESOURCES, False)
    shared = ("killed", "cap_gb", "slots")
    assert [verdict.evidence[key] for key in shared] == [card_s.evidence[key] for key in shared]


def test_one_card_is_costed_with_one_venue_model() -> None:
    from kanso.schemas import VenueOverride, resolve_venue_model

    left = resolve_venue_model("XNAS", max_leverage=1.0)
    right = resolve_venue_model("XETR", max_leverage=1.0)
    assert loop._one_venue_model({"XNAS": left, "XETR": right}).venue == "XETR"

    cash = resolve_venue_model("XNAS", override=VenueOverride(account="cash"))
    with pytest.raises(ValidationError, match="one card is costed with one model"):
        loop._one_venue_model({"XNAS": cash, "XETR": right})


# --- under a sizing rule -----------------------------------------------------


REVERSING = b"""
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    config_cls = Config

    def on_start(self):
        self.seen = 0

    def on_bar(self, bar):
        self.seen += 1
        if self.seen == 3:
            self.submit_entry(bar.bar_type.instrument_id, "BUY")
        elif self.seen == 5:
            self.submit_entry(bar.bar_type.instrument_id, "SELL")
"""

KNOBBED = REVERSING.replace(b'"SELL")', b'"SELL", notional=100.0)')

SIZED = {"capital": 100_000, "sizing": {"mode": "full_book", "budget": 10_000}}


def test_a_refused_card_is_a_discard_carrying_the_sizing_gate(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, document(**SIZED), FLAT)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERSING)

    refused = loop.card(ws, store, hyp_id, "reverses without exiting")

    assert refused.status == "discard"
    assert (refused.metric, refused.n_trades, refused.crash_tail) == (0.0, 0, None)
    assert refused.measured_sha is None, "refused during its backtest, it measured nothing"
    assert [gate.id for gate in refused.gate_results] == ["strategy_integrity", "sizing"]
    sizing = refused.gate_results[1]
    assert not sizing.passed
    assert sizing.evidence["rule"] == "one_position"
    assert sizing.evidence["instrument_id"] == "DEMO.XNAS"
    assert "on the other side" in str(sizing.evidence["why"])
    assert (lane_of(ws, run) / "strategy.py").read_bytes() == FLAT


def test_a_size_knob_is_discarded_before_any_backtest_under_sizing(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, document(**SIZED), FLAT)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, KNOBBED)

    refused = loop.card(ws, store, hyp_id, "names a notional")

    assert refused.status == "discard"
    assert refused.wall_s == 0.0
    assert [gate.id for gate in refused.gate_results] == ["strategy_integrity"]
    problems = refused.gate_results[0].evidence["problems"]
    assert any("keyword 'notional=' is denied under sizing" in str(p) for p in problems)


def test_a_refused_baseline_refuses_the_run_naming_the_rule(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = classify(ws, store, document(**SIZED), REVERSING)

    with pytest.raises(PreconditionError, match="sizing refused one_position at DEMO.XNAS"):
        loop.begin(ws, store, hyp_id)

    assert show(ws, store, hyp_id).active_run is None


# --- warming --------------------------------------------------------------------


def warmed(ws: Workspace, store: StateStore, sessions: int = 3) -> str:
    """The demo hypothesis, warming on this many sessions before each window."""
    return classify(ws, store, document(warmup={"sessions": sessions}))


def test_a_warmed_hypothesis_needs_its_sessions_in_the_catalog(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = warmed(ws, store)

    with pytest.raises(PreconditionError) as refused:
        loop.begin(ws, store, hyp_id)

    assert (
        "warmup: demo_mr asks for 3 session(s) before 2024-01-01 and the catalog holds 0"
        in refused.value.message
    )
    assert "`kanso data load`" in (refused.value.remedy or "")
    assert show(ws, store, hyp_id).active_run is None  # type: ignore[union-attr]


def test_a_warmed_run_pins_a_snapshot_that_covers_the_prefix(
    ws: Workspace, store: StateStore
) -> None:
    hyp_id = warmed(ws, store)
    load_december(ws, freeze=False)

    with pytest.raises(PreconditionError, match="and the warmup sessions before each"):
        loop.begin(ws, store, hyp_id)

    snapshot.freeze(ws)
    run = loop.begin(ws, store, hyp_id)

    assert run.snapshot_id == snapshot.newest(ws).snapshot_id  # type: ignore[union-attr]
    assert records.cards_of(store, hyp_id)[0].status == "keep"


def test_every_card_of_a_warmed_run_is_handed_the_same_prefix(
    ws: Workspace, store: StateStore
) -> None:
    """Resolved once in the parent; the child re-checks the span rather than computing one."""
    load_december(ws)
    hyp = Hypothesis.model_validate(document(warmup={"sessions": 3}))

    setup = loop._setup(ws, store, hyp)
    request = loop._request(setup, FLAT, "a" * 64, budget_s=None, mem_cap_gb=None)

    assert setup.prefix == (date(2023, 12, 29), date(2023, 12, 31))
    assert request.prefix == setup.prefix
    assert request.window == RESEARCH
    assert loop._warmup_spans(setup) == (setup.prefix, (date(2024, 2, 3), date(2024, 2, 5)))


def test_a_day_the_catalog_gained_moves_the_prefix_and_the_reading_with_it(
    ws: Workspace, store: StateStore
) -> None:
    """The prefix is resolved from the catalog for every card, so two cards can differ in it.

    `_setup` is rebuilt per card and `backtest.warmup_prefix` takes the last N distinct
    days it finds, so a `kanso data load` between two cards of one run moves what the
    second is warmed on while the run's snapshot, its hypothesis file and this package all
    stand still. The number moved with it and said nothing, which is what the digest is
    for.
    """
    hyp = Hypothesis.model_validate(document(warmup={"sessions": 3}))
    write_days(ws, (date(2023, 12, 1), date(2023, 12, 29)))

    before = loop._setup(ws, store, hyp)
    write_days(ws, (date(2023, 12, 30), date(2023, 12, 31)))
    after = loop._setup(ws, store, hyp)

    assert before.prefix == (date(2023, 12, 27), date(2023, 12, 29))
    assert after.prefix == (date(2023, 12, 29), date(2023, 12, 31)), "two days the loader added"
    assert before.measured_under != after.measured_under


def test_every_field_of_a_setup_is_a_reading_or_is_not(ws: Workspace, store: StateStore) -> None:
    """The digest claims completeness against `Setup`, so `Setup` is what states it.

    A field added to the card's setup either moves a card's number — and belongs in the
    digest, or a stored anchor outlives the reading it was measured under — or does not,
    and the reason it does not is worth writing down once. This fails on a field that is
    neither, which is the only way a claim of completeness can be kept.
    """
    read = {"capital", "folds", "period", "venue_model", "harness", "sleeve_budget", "grains"}
    read |= {"prefix", "sleeve_room"}
    read |= {"forecasting"}  # a forecast's: `test_forecast_loop.py` moves it
    pinned = {"hyp", "impl", "host_source", "host_modifiers"}
    no_number = {"max_lines", "catalog", "extensions"}

    assert not read & (pinned | no_number)
    assert read | pinned | no_number == {field.name for field in fields(loop.Setup)}

    setup = loop._setup(ws, store, Hypothesis.model_validate(DOCUMENT))
    for name, moved in (
        ("capital", 1.0),
        ("folds", 9),
        ("period", "1h"),
        ("sleeve_budget", 1234.0),
        ("sleeve_room", True),
        ("grains", ("1m",)),
        ("prefix", (date(2023, 12, 29), date(2023, 12, 31))),
    ):
        assert replace(setup, **{name: moved}).measured_under != setup.measured_under, name
    for name, same in (
        ("max_lines", 999),
        ("catalog", ws.path("nowhere")),
        ("extensions", ((str(ws.path("kanso_ext")), "elsewhere"),)),
    ):
        assert replace(setup, **{name: same}).measured_under == setup.measured_under, name


def test_a_setup_without_the_cap_digests_as_it_did_before_the_cap_existed(
    ws: Workspace, store: StateStore
) -> None:
    """Every stored card's reading is the digest of its setup, so a sleeve that does not state
    `cap: room` digests its budget alone, as the number it always was, and reads each card it
    kept as it read it before; only the cap's own setups digest the budget beside it."""
    setup = replace(loop._setup(ws, store, Hypothesis.model_validate(DOCUMENT)), sleeve_budget=1e4)
    assert setup.harness.host is None and setup.sleeve_room is False

    def digest(budget: object) -> str:
        measured = (
            setup.capital,
            setup.folds,
            setup.period,
            setup.venue_model.model_dump(mode="json"),
            None,
            budget,
            setup.grains,
            None if setup.prefix is None else [day.isoformat() for day in setup.prefix],
        )
        return sha256(json.dumps(measured, sort_keys=True).encode("utf-8")).hexdigest()[:12]

    assert setup.measured_under == digest(10_000.0)
    assert replace(setup, sleeve_room=True).measured_under == digest([10_000.0, "room"])


def test_a_setup_imports_the_workspace_s_extensions_and_hands_them_to_its_cards(
    ws: Workspace, store: StateStore
) -> None:
    """Built once per card in the lane, so the lane has imported them before it reads a
    window, and a card is told what to import before it unpickles one."""
    directory = ws.path("kanso_ext")
    directory.mkdir()
    (directory / "kanso_setup_probe.py").write_text("PROBED = True\n", encoding="utf-8")

    setup = loop._setup(ws, store, Hypothesis.model_validate(DOCUMENT))

    assert setup.extensions == ((str(directory), "kanso_setup_probe"),)
    assert "kanso_setup_probe" in sys.modules


def test_an_unwarmed_run_has_no_prefix_anywhere(ws: Workspace, store: StateStore) -> None:
    setup = loop._setup(ws, store, Hypothesis.model_validate(DOCUMENT))

    assert setup.prefix is None
    assert loop._warmup_spans(setup) == ()


# --- the definitions a run is priced under ---------------------------------------


@dataclass
class Throttled:
    """A reference provider that answers every question with the vendor's throttle.

    It stands in for an exchange that five lanes starting together have pushed over its
    rate limit, without being one: whatever asks it anything fails as those lanes did.
    """

    id: ClassVar[str] = "throttled"
    asked: list[tuple[str, ...]] = field(default_factory=list)

    def resolve(self, ids: Sequence[str], as_of: date) -> dict[str, object]:
        self.asked.append(tuple(ids))
        raise KansoError("throttled: the listing did not answer (HTTP 429)", Exit.ERROR)

    def sources(self, instrument_id: str) -> dict[str, str]:  # pragma: no cover - never asked
        return {}


def resolved_elsewhere(
    ws: Workspace, monkeypatch: pytest.MonkeyPatch
) -> tuple[Workspace, Throttled]:
    """The workspace as a reference adapter leaves it, with that adapter no longer answering.

    The instrument's entry records a resolution through the adapter as of a day after the
    research window opens — the day `kanso data instruments resolve` was run, as an operator
    runs it — so the cache answers no question dated at the window's start, and the store
    holds the definition the snapshot pins.
    """
    held = current_definitions(ws)[INSTRUMENT]
    entry = (
        read_cache(ws)
        .root[INSTRUMENT]
        .model_copy(
            update={
                "manual": False,
                "resolved": Resolved(
                    adapter=Throttled.id,
                    as_of=date(2024, 3, 1),
                    at=datetime(2024, 3, 1, 18, tzinfo=UTC),
                    checksum=definition_checksum(held),
                ),
            }
        )
    )
    write_yaml(InstrumentsFile({INSTRUMENT: entry}), ws.path("instruments.yaml"))
    config = ws.path("kanso.toml")
    config.write_text(
        config.read_text(encoding="utf-8") + f'\n[data]\nreference = "{Throttled.id}"\n',
        encoding="utf-8",
    )
    provider = Throttled()
    monkeypatch.setitem(instruments.PROVIDERS, Throttled.id, lambda _: provider)
    return find(ws.root), provider


def test_a_run_begins_and_cards_with_its_reference_adapter_unreachable(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A card is priced under the definitions the store holds, which the snapshot pins, so
    beginning a run and carding it ask the vendor nothing: five lanes starting together made
    one request per instrument each, and the exchange throttled four of them out of their
    runs within a second. The hypothesis was registered while the vendor answered —
    registration validates the universe, and that is the operator's command, not a lane's."""
    hyp_id = classify(ws, store, DOCUMENT)
    configured, provider = resolved_elsewhere(ws, monkeypatch)

    run = loop.begin(configured, store, hyp_id)
    edit(configured, run, REVERTING)
    loop.card(configured, store, hyp_id, "buy the trough")

    assert provider.asked == []
    assert statuses(store, hyp_id) == ["keep", "keep"]


def test_lanes_setting_up_together_ask_the_reference_nothing(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Six setups at once, each on a store of its own as a lane process holds one."""
    configured, provider = resolved_elsewhere(ws, monkeypatch)
    hyp = Hypothesis.model_validate(DOCUMENT)

    def lane(_: int) -> loop.Setup:
        with StateStore(configured.path("state.db")) as own:
            return loop._setup(configured, own, hyp)

    with ThreadPoolExecutor(6) as pool:
        setups = list(pool.map(lane, range(6)))

    assert provider.asked == []
    assert {setup.venue_model.venue for setup in setups} == {VENUE}


# --- a benchmark -------------------------------------------------------------


HELD = document(
    benchmark={"hold": "first_leg"},
    objective={"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 0.5}},
)
"""The demo sleeve, measured against a hold of its one instrument."""


def test_a_card_is_measured_against_the_hold_the_runner_produced(
    ws: Workspace, store: StateStore
) -> None:
    """A strategy that trades nothing scores minus what the hold scored, fold by fold."""
    hyp_id = classify(ws, store, HELD)

    run = loop.begin(ws, store, hyp_id)

    setup = loop._setup(ws, store, Hypothesis.model_validate(HELD))
    request = loop._request(setup, FLAT, run.snapshot_id, budget_s=None, mem_cap_gb=None)
    hold = backtest.run(backtest.benchmark(request), setup.catalog).run
    assert len(hold.fills) == 1 and hold.trades == ()
    held, spread = wf_sharpe_net.compute(on_equity(hold), setup.folds)
    baseline = records.cards_of(store, hyp_id)[0]
    assert (baseline.metric, baseline.metric_se) == pytest.approx((-held, spread))
    assert baseline.metric != 0.0


def test_every_card_of_a_run_is_differenced_against_one_hold(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    hyp_id = classify(ws, store, HELD)
    derived: list[object] = []
    original = backtest.benchmark

    def counted(request: backtest.RunRequest) -> backtest.RunRequest:
        derived.append(request.window)
        return original(request)

    monkeypatch.setattr(loop.backtest, "benchmark", counted)
    run = loop.begin(ws, store, hyp_id)
    edit(ws, run, REVERTING)
    loop.card(ws, store, hyp_id, "buy the trough")
    edit(ws, run, WEAK)
    loop.card(ws, store, hyp_id, "buy any fall")

    assert derived == [RESEARCH]
    trough = records.cards_of(store, hyp_id)[1]
    assert (trough.metric, trough.metric_se) == pytest.approx((14.443, 2.770), abs=1e-3), (
        "measured on the saw-tooth: the trough-buyer's 15.689 by wf_sharpe_net on its room, less"
        " the hold's 1.246 on its equity, its error Memmel's on the two paired return series"
    )
    # Each card keeps the hold it was differenced against beside its own run, and the
    # objective on the pair is the card's number exactly; one hold serves every card.
    measured = measured_as_scored(store, trough)
    assert measured.objective.id == "wf_sharpe_vs_hold"
    assert measured.host is None and measured.benchmark is not None
    assert len(measured.benchmark.fills) == 1 and measured.benchmark.trades == ()
    weak = measured_as_scored(store, records.cards_of(store, hyp_id)[2])
    assert weak.benchmark == measured.benchmark
    assert [key for key in loop._HOST_RUNS[run.run_id] if key.startswith("benchmark")] == [
        f"benchmark@{run.snapshot_id}@None"
    ]
    loop.end(ws, store, hyp_id)
    assert run.run_id not in loop._HOST_RUNS


def test_an_objective_that_measures_no_benchmark_runs_no_hold(
    ws: Workspace, store: StateStore
) -> None:
    setup = loop._setup(ws, store, Hypothesis.model_validate(DOCUMENT))
    cache: dict[str, object] = {}

    assert (
        loop._benchmark_run(setup, snapshot_id="a" * 64, directory=ws.root, cache=cache)  # type: ignore[arg-type]
        is None
    )
    assert cache == {}


@pytest.mark.parametrize("sessions", [None, 3], ids=["unwarmed", "warmed"])
def test_the_hold_a_lane_runs_in_a_child_is_the_one_its_own_process_would_run(
    ws: Workspace, store: StateStore, sessions: int | None
) -> None:
    """The child is handed the window a session at a time and the process reads it whole,
    and the hold is the same run either way, element by element: the benchmark moved out
    of the lane, and no number moved with it."""
    doc = HELD if sessions is None else {**HELD, "warmup": {"sessions": sessions}}
    if sessions is not None:
        load_december(ws)
    hyp_id = classify(ws, store, doc)

    run = loop.begin(ws, store, hyp_id)

    setup = loop._setup(ws, store, Hypothesis.model_validate(doc))
    assert (setup.prefix is None) == (sessions is None)
    request = loop._request(setup, FLAT, run.snapshot_id, budget_s=None, mem_cap_gb=None)
    in_process = backtest.run(backtest.benchmark(request), setup.catalog).run
    in_child = loop._HOST_RUNS[run.run_id][f"benchmark@{run.snapshot_id}@{setup.prefix}"]
    assert len(in_child.fills) == 1 and len(in_child.returns) > 1
    assert in_child == in_process
    assert sorted(child.name for child in lane_of(ws, run).iterdir()) == sorted(SCOPED_FILES), (
        "the hold's transfer directory is gone with the child"
    )


@pytest.mark.parametrize(
    ("doc", "hold", "said", "remedy"),
    [
        (
            HELD,
            RAISING,
            "did not run over the research window (exception: ",
            "run `kanso doctor`",
        ),
        (
            {**HELD, **SIZED},
            REVERSING,
            "did not run over the research window (sizing refused one_position at DEMO.XNAS",
            "declare a `sizing` rule a hold of the first leg can take, then run "
            "`kanso hyp add hypotheses/demo_mr/hypothesis.yaml`",
        ),
    ],
    ids=["raised", "refused"],
)
def test_a_hold_that_does_not_run_in_its_child_refuses_the_run_naming_why(
    ws: Workspace,
    store: StateStore,
    monkeypatch: pytest.MonkeyPatch,
    doc: dict[str, object],
    hold: bytes,
    said: str,
    remedy: str,
) -> None:
    """A hold the child could not run is a refusal before the baseline, never a cached empty
    run every card would then be differenced against. The remedy is never to edit
    `strategy.py`: the hold is kanso's own sleeve, and here only the hold was broken."""
    hyp_id = classify(ws, store, doc)
    original = backtest.benchmark
    monkeypatch.setattr(
        loop.backtest,
        "benchmark",
        lambda request: replace(original(request), strategy_source=hold),
    )

    with pytest.raises(PreconditionError) as refused:
        loop.begin(ws, store, hyp_id)

    assert refused.value.message.startswith("benchmark: the hold of demo_mr's first leg")
    assert said in refused.value.message
    assert refused.value.remedy == remedy
    assert show(ws, store, hyp_id).active_run is None  # type: ignore[union-attr]
    assert records.cards_of(store, hyp_id) == [], "the baseline never ran"
    failed = [event for event in store.events(subject=hyp_id) if event.kind == "baseline_failed"]
    assert [event.detail["reason"] for event in failed] == [refused.value.message]


HOLD_IN_A_FRESH_LANE: Final = r"""
import sys
from pathlib import Path

from kanso.nautilus import backtest
from kanso.research import loop, records
from kanso.state import StateStore
from kanso.workspace import find

ws, hyp_id = find(Path(sys.argv[1])), sys.argv[2]
with StateStore(ws.path("state.db")) as store:
    run = records.require_active(store, hyp_id)
    setup = loop._setup(ws, store, loop._pinned(ws, store, run), run.host_version)
    directory = ws.root / run.dir
    source = store.get_blob(run.base_sha)
    card = loop._request(setup, source, run.snapshot_id, budget_s=None, mem_cap_gb=None)
    backtest.run_subprocess(card, setup.catalog, directory, setup.extensions)
    before = backtest._own_peak_gb()
    hold = loop._benchmark_run(setup, snapshot_id=run.snapshot_id, directory=directory, cache={})
    print("held", len(hold.fills), before, backtest._own_peak_gb(), flush=True)
"""
"""A lane started again on a run whose objective measures a hold. Its cache is its own
process's, so the first card it judges computes the hold again. It stages one card first, as
every turn of a lane does, so what reading a window costs the lane is in its peak before the
hold is measured rather than charged to it."""

HOLD_FOOTPRINT_GB: Final = 0.004
"""How far computing the hold may move the lane's own peak resident memory: half of what it
cost the lane to run it itself. Measured on this workspace's month of daily bars, three fresh
processes each: 7.6 MB when the lane ran the hold in its own process, 0.1 to 0.2 MB now that
a child runs it."""


def test_a_lane_that_ran_its_hold_holds_none_of_what_it_cost(
    ws: Workspace, store: StateStore
) -> None:
    """Measured on an operator's workspace on 2026-10-01 for a stall's certification: a
    long-lived process never gives back what a whole-window run allocated, and the hold was
    the one whole-window run a lane still made in its own process."""
    hyp_id = classify(ws, store, HELD)
    loop.begin(ws, store, hyp_id)

    lane = subprocess.run(
        [sys.executable, "-c", HOLD_IN_A_FRESH_LANE, str(ws.root), hyp_id],
        cwd=str(ws.root),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=300.0,
        check=False,
    )

    said = lane.stdout.splitlines()
    assert lane.returncode == 0 and said and said[-1].startswith("held "), lane.stdout + lane.stderr
    _, fills, before, after = said[-1].split()
    assert fills == "1"
    assert float(after) - float(before) < HOLD_FOOTPRINT_GB, (
        f"the lane's own peak went from {before} GB to {after} GB"
    )


# --- a removal while the run is being begun -------------------------------------


@pytest.mark.parametrize(
    ("doc", "entered"),
    [
        (document(warmup={"sessions": 3}), "warmup_prefix"),
        (HELD, "benchmark"),
        (DOCUMENT, "_payload"),
    ],
    ids=["warmup", "benchmark", "baseline"],
)
def test_a_removal_is_honoured_at_the_next_read_of_whatever_begin_is_reading(
    ws: Workspace,
    store: StateStore,
    monkeypatch: pytest.MonkeyPatch,
    doc: dict[str, object],
    entered: str,
) -> None:
    """The warmup's sessions, the benchmark's hold and the baseline's window are all read in
    the lane's own process before the run exists. A removal that lands as one of them
    begins is honoured at its first read: nothing of it is read, and the begin leaves no
    lane directory and no `baseline_failed`, because no baseline failed."""
    from nautilus_trader.model.data import Bar
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

    hyp_id = classify(ws, store, doc)
    scheduler.enqueue(store, hyp_id)
    assert scheduler.dequeue(store, "l1") == hyp_id
    real = getattr(backtest, entered)
    query = ParquetDataCatalog.query
    read: list[bool] = []

    def removing(*args: object, **kwargs: object) -> object:
        assert scheduler.remove(store, hyp_id) == "lane"
        return real(*args, **kwargs)

    def counted(catalog: object, data_cls: type, *args: object, **kwargs: object) -> object:
        if data_cls is Bar:
            read.append(passages.taken(store, hyp_id, "l1"))
        return query(catalog, data_cls, *args, **kwargs)

    monkeypatch.setattr(backtest, entered, removing)
    monkeypatch.setattr(ParquetDataCatalog, "query", counted)

    with pytest.raises(loop.TakenError, match="taken out of the queue while lane l1 held it"):
        loop.begin(ws, store, hyp_id, lane="l1")

    assert True not in read, "no bar is read once the hypothesis is taken"
    assert records.active(store, hyp_id) is None
    assert not lanes.lane_dir(ws, "l1", hyp_id).exists()
    assert loop.BASELINE_FAILED not in [event.kind for event in store.events(subject=hyp_id)]


# --- a re-pin while the run is being begun ---------------------------------------


@pytest.mark.parametrize(
    ("changes", "begins"),
    [({}, True), ({"title": "A better title"}, False)],
    ids=["same-bytes", "retitled"],
)
def test_a_re_pin_while_the_baseline_runs_refuses_the_run_only_when_it_moved_the_bytes(
    ws: Workspace,
    store: StateStore,
    monkeypatch: pytest.MonkeyPatch,
    changes: dict[str, object],
    begins: bool,
) -> None:
    """A re-pin waits only on a recorded run, and the baseline runs before there is one, so the
    registered sha is read again in the write that records the run. The same bytes registered
    again move nothing, and the run begins pinned to them; any other bytes — a title, which
    moves no scope, included — leave no run, no `run_begun`, no lane directory and no
    `baseline_failed`, since the baseline ran. So a run is pinned to the bytes registered when
    its `run_begun` was written."""
    hyp_id = classify(ws, store, DOCUMENT)
    real = backtest._payload
    re_pins: list[str] = []

    def re_pinning(*args: object, **kwargs: object) -> object:
        if not re_pins:  # the operator, while the baseline card runs
            re_pins.append(classify(ws, store, document(**changes)))
        return real(*args, **kwargs)

    monkeypatch.setattr(backtest, "_payload", re_pinning)

    if begins:
        run = loop.begin(ws, store, hyp_id, lane="l1")
        assert run.hypothesis_sha == show(ws, store, hyp_id).hypothesis_sha  # type: ignore[union-attr]
        assert [e.detail["run_id"] for e in store.events(kind=passages.BEGUN)] == [run.run_id]
    else:
        with pytest.raises(PreconditionError, match="re-pinned while its baseline ran") as refused:
            loop.begin(ws, store, hyp_id, lane="l1")
        assert refused.value.code == Exit.PRECONDITION
        assert f"kanso research begin {hyp_id}" in (refused.value.remedy or "")
        assert records.runs_of(store, hyp_id) == []
        kinds = [event.kind for event in store.events(subject=hyp_id)]
        assert passages.BEGUN not in kinds and loop.BASELINE_FAILED not in kinds
        assert not lanes.lane_dir(ws, "l1", hyp_id).exists()
    assert re_pins == [hyp_id]
