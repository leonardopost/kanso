"""Runs and cards as rows: what the store enforces, and what it hands back."""

from __future__ import annotations

import json
import zlib
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given

from kanso.criteria import objectives
from kanso.criteria.objectives import difference, wf_contribution_bps
from kanso.criteria.run import CardRun, Held, Trade, midnight_ns
from kanso.errors import PreconditionError
from kanso.research import loop, records
from kanso.schemas import (
    Card,
    Costs,
    CostsOverride,
    ObjectiveRef,
    PriorTrials,
    RunRecord,
    resolve_venue_model,
)
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.criteria.builders import build_run
from tests.schemas import strategies as gen

from .conftest import DOCUMENT, FLAT, RAISING, REVERTING, classify, measured_as_scored
from .test_scheduler import open_run

UNDER = "0123456789ab"
"""A stand-in for `loop.Setup.measured_under`: what a stored number was measured under.

Its value is a digest of the capital, the folds, the return period, the venue model and
the host version, and nothing here depends on how it is struck — only on two rows
carrying the same one or two different ones. `tests/research/test_loop.py` is where the
digest itself is measured against a card.
"""


def test_a_hypothesis_that_never_ran_has_no_run_and_no_best(store: StateStore) -> None:
    assert records.active(store, "nobody_here") is None
    assert records.runs_of(store, "nobody_here") == []
    assert records.best_of(store, "nobody_here") == (None, None)
    assert records.n_trials(store, "nobody_here") == 0


def test_a_second_active_run_of_one_hypothesis_cannot_be_written(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    duplicate = run.model_copy(update={"run_id": "another", "tag": "20240102-1"})
    with pytest.raises(PreconditionError, match="already has an active run"):
        records.insert(store, duplicate)


def test_runs_come_back_in_the_order_they_were_started(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    first = loop.begin(ws, store, registered)
    loop.end(ws, store, registered)
    second = loop.begin(ws, store, registered)

    held = records.runs_of(store, registered)
    assert [run.run_id for run in held] == [first.run_id, second.run_id]
    assert held[0].ended_at is not None
    assert held[1].ended_at is None


def test_the_run_s_best_always_moves_and_the_hypothesis_s_only_when_beaten_or_owned(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Two ancestries: a run re-seeded from a lesser keep climbs its own, and replaces
    the hypothesis's best only by beating it; the run that owns it may rewind it."""
    first = loop.begin(ws, store, registered)
    strong, weak, stronger = (store.put_blob(b) for b in (b"strong", b"weak", b"stronger"))
    records.set_best(store, first, strong, 2.0)
    loop.end(ws, store, registered)
    second = open_run(store, registered)  # a row, not a baseline: the blobs are not sleeves

    second = records.set_best(store, second, weak, 1.0)
    assert (second.best_sha, second.best_metric) == (weak, 1.0)
    assert records.best_of(store, registered) == (strong, 2.0), "not beaten"

    records.set_best(store, second, stronger, 3.0)
    assert records.best_of(store, registered) == (stronger, 3.0), "beaten"

    records.set_best(store, second, weak, 1.0)
    assert records.best_of(store, registered) == (weak, 1.0), "the owner rewinds its own"

    records.unset_best(store, registered, run_id=first.run_id)
    assert records.best_of(store, registered) == (weak, 1.0), "not this run's to clear"
    records.unset_best(store, registered, run_id=second.run_id)
    assert records.best_of(store, registered) == (None, None)
    records.unset_best(store, "nobody_here", run_id="x")


def test_a_card_comes_back_as_it_was_written(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    (ws.root / run.dir / "strategy.py").write_bytes(REVERTING)
    written = loop.card(ws, store, registered, "the trough rule")

    read = records.cards_of(store, registered)[-1]
    assert read.model_dump(exclude={"created_at"}) == written.model_dump(exclude={"created_at"})
    assert read.venue_model.venue == "XNAS"
    assert read.aligned is True
    assert read.crash_tail is None
    assert read.digest is not None and read.digest == written.digest
    assert read.digest.trades_per_session is not None
    assert read.digest.trades_per_session * read.digest.sessions == pytest.approx(read.n_trades)
    assert read.measured_sha is not None and read.measured_sha == written.measured_sha
    assert len(measured_as_scored(store, read).run.trades) == read.n_trades


@given(gen.measurements())
def test_a_measurement_survives_the_bytes_its_blob_holds(measured: records.Measurement) -> None:
    """Canonical JSON compressed, and back: the same measurement, and the same bytes again.

    The text is pinned as canonical — sorted keys, no whitespace — and not merely stable,
    so a kanso that builds the payload in another key order stores the same measurement as
    the same bytes, and identical measurements still share one blob."""
    data = records.encode_measurement(measured)
    text = zlib.decompress(data)
    read = records.read_measurement(json.loads(text))

    assert text == json.dumps(json.loads(text), sort_keys=True, separators=(",", ":")).encode()
    assert read == measured
    assert records.encode_measurement(read) == data


def test_a_measurement_is_stored_once_and_a_card_without_one_reads_as_none(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    loop.begin(ws, store, registered)
    baseline = records.cards_of(store, registered)[0]
    measured = measured_as_scored(store, baseline)
    blobs = store.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0]

    assert records.record_measurement(store, measured) == baseline.measured_sha
    assert store.connection.execute("SELECT COUNT(*) FROM blobs").fetchone()[0] == blobs
    assert records.measurement_of(store, baseline.model_copy(update={"measured_sha": None})) is None


def test_a_measurement_restricted_to_a_span_restricts_what_it_is_differenced_against(
    ws: Workspace, store: StateStore
) -> None:
    """A prefix of the window is a reading the loop never took: the objective's own
    arithmetic on the span, the host and the benchmark cut to it with the run, and the whole
    window is the card's own number."""
    hyp_id = classify(ws, store, DOCUMENT, REVERTING)
    run = loop.begin(ws, store, hyp_id)
    (ws.root / run.dir / "strategy.py").write_bytes(FLAT)
    loop.card(ws, store, hyp_id, "trade nothing")
    traded, flat = (measured_as_scored(store, card) for card in records.cards_of(store, hyp_id))
    opens, closes = traded.run.bounds
    middle = opens + (closes - opens) // 2
    half = traded.between(opens, middle)

    assert traded.between(opens, closes) == traded
    assert half.run.window[0] == traded.run.window[0]
    assert half.run.window[1] < traded.run.window[1]
    assert half.run.period_ends_ns == traded.run.period_ends_ns[: len(half.run.period_ends_ns)]
    assert half.run == traded.run.between(opens, middle)
    # The reading on the span is the objective's own arithmetic on the cut run, and it is a
    # reading of the span: the traded book's first half is not its whole window.
    spanned = objectives()[traded.objective.id].compute(half.run, traded.folds)
    assert half.compute() == spanned != traded.compute()

    # Differenced against a host and a benchmark, both are cut with the run, so fold `i` of
    # the span pairs with fold `i` of the same span: the flat book less what the traded one
    # earned over that span, fold by fold, which is the span's own reading negated.
    relative = replace(
        flat,
        objective=ObjectiveRef(id="marginal_wf_sharpe", params=flat.objective.params),
        host=traded.run,
        benchmark=traded.run,
    )
    beside = relative.between(opens, middle)
    assert beside.host == beside.benchmark == half.run
    expected = objectives()["marginal_wf_sharpe"].compute(
        flat.run.between(opens, middle), flat.folds, half.run, half.run
    )
    assert beside.compute() == expected
    assert expected[0] == -spanned[0] != 0.0


def test_only_a_card_that_ran_and_traded_is_a_trial(ws: Workspace, store: StateStore) -> None:
    """`n_trials` counts cards; `trial_metrics` counts the candidates selection could keep.

    The baseline trades, so the card that trades nothing holds a book of its own and is a
    discard rather than a repeat of the baseline's."""
    hyp_id = classify(ws, store, DOCUMENT, REVERTING)
    run = loop.begin(ws, store, hyp_id)
    strategy = ws.root / run.dir / "strategy.py"
    for source, desc in ((FLAT, "trades nothing"), (RAISING, "crashes")):
        strategy.write_bytes(source)
        loop.card(ws, store, hyp_id, desc)

    cards = records.cards_of(store, hyp_id)
    assert [(card.status, card.n_trades) for card in cards[-3:]] == [
        ("keep", cards[-3].n_trades),
        ("discard", 0),
        ("crash", 0),
    ]
    assert cards[-3].n_trades > 0
    # The digest is the same split: what ran digests its trades, what traded nothing has
    # sessions and no edge, and a crash digests nothing.
    kept, idle, crashed = (card.digest for card in cards[-3:])
    assert kept is not None and kept.net_bps_per_trade is not None
    assert idle is not None and idle.net_bps_per_trade is None and idle.trades_per_session == 0
    assert crashed is None
    # And so is the measurement: what ran keeps what it was scored from, a book that traded
    # nothing included, and a crash keeps nothing.
    for ran in cards[-3:-1]:
        measured_as_scored(store, ran)
    assert cards[-1].measured_sha is None
    assert records.n_trials(store, hyp_id) == len(cards)
    assert records.trial_metrics(store, hyp_id, "wf_sharpe_net") == [cards[-3].metric]
    assert records.candidates(store, hyp_id) == 1


def pinned_run(store: StateStore, hyp_id: str, n: int, pin: bytes) -> RunRecord:
    """A closed run of `hyp_id` whose pinned hypothesis file is `pin`."""
    blob = store.put_blob(pin)
    made = records.insert(
        store,
        RunRecord(
            run_id=f"run-{n}",
            hyp_id=hyp_id,
            tag=f"20240101-{n}",
            lane="op",
            dir=f"runs/op/{hyp_id}",
            base_sha=blob,
            hypothesis_sha=blob,
            program_sha=blob,
            snapshot_id="snap",
            criteria_version=f"0.{n}.0",
            card_budget_s=60.0,
            baseline_wall_s=1.0,
            baseline_peak_mem_gb=1.0,
            started_at=records.now(),
        ),
    )
    return records.close(store, made)


def scored(store: StateStore, run: RunRecord, metric: float, n_trades: int = 5) -> None:
    """One card of `run`, at `metric`, that traded `n_trades` times."""
    records.record_card(
        store,
        run,
        Card.model_validate(
            {
                "run_id": run.run_id,
                "lane": "op",
                "strategy_sha": store.put_blob(f"{run.run_id}-{metric}".encode()),
                "metric": metric,
                "metric_se": 0.1,
                "n_trials": 1,
                "n_trades": n_trades,
                "wall_s": 1.0,
                "peak_mem_gb": 0.1,
                "status": "discard",
                "desc": "a card",
                "venue_model": resolve_venue_model(
                    "XNAS",
                    hypothesis_costs=Costs.model_validate(DOCUMENT["costs"]),
                    max_leverage=1.0,
                    quotes_available=False,
                ),
                "created_at": records.now(),
            }
        ),
    )


def test_a_hypothesis_s_trials_count_the_cards_of_the_hypotheses_it_derives_from(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A draft chosen by a parent's research is priced by the parent's search as well as
    its own: `family` walks `derived_from` transitively, a parent the store does not know
    counts nothing, and a hypothesis that names none is a family of one."""
    child = classify(ws, store, {**DOCUMENT, "id": "demo_child", "derived_from": [registered]})
    grandchild = classify(
        ws, store, {**DOCUMENT, "id": "demo_grandchild", "derived_from": ["demo_child"]}
    )
    parent_run = pinned_run(store, registered, 1, b"objective: {id: net_edge_bps}\n")
    child_run = pinned_run(store, child, 2, b"objective: {id: net_edge_bps}\n")
    for metric in (40.0, 55.0, 30.0):
        scored(store, parent_run, metric)
    scored(store, child_run, 60.0)
    scored(store, child_run, 0.0, n_trades=0)

    assert records.family(store, registered) == (registered,)
    assert records.family(store, child) == (child, registered)
    assert records.family(store, grandchild) == (grandchild, child, registered)
    assert records.n_trials(store, registered) == 3
    assert records.n_trials(store, child) == 5, "the parent's three and its own two"
    assert records.n_trials(store, grandchild) == 5, "no cards of its own yet"
    assert sorted(records.trial_metrics(store, child, "net_edge_bps")) == [30.0, 40.0, 55.0, 60.0]
    assert records.candidates(store, grandchild) == 4
    assert records.family(store, "nobody_here") == ("nobody_here",)


def test_a_family_is_walked_once_whatever_the_files_name(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Two files that name each other — a parent re-registered to derive from its own child —
    are one family of two, each counted once; a parent the store does not know, a pinned file
    that names none and a file whose `derived_from` is not a list all count nothing."""
    child = classify(ws, store, {**DOCUMENT, "id": "demo_child", "derived_from": [registered]})
    classify(ws, store, {**DOCUMENT, "derived_from": [child]})

    assert records.family(store, child) == (child, registered)
    assert records.family(store, registered) == (registered, child)
    # a diamond: two parents naming one grandparent, which is reached twice and counted once
    left = classify(ws, store, {**DOCUMENT, "id": "demo_left", "derived_from": [child]})
    right = classify(ws, store, {**DOCUMENT, "id": "demo_right", "derived_from": [child]})
    both = classify(ws, store, {**DOCUMENT, "id": "demo_both", "derived_from": [left, right]})
    assert records.family(store, both) == (both, left, right, child, registered)
    # a registered file naming a parent the store does not know: written past validation
    store.connection.execute(
        "UPDATE hypotheses SET hypothesis_sha = ? WHERE hyp_id = ?",
        (store.put_blob(b"derived_from: [demo_unregistered]\n"), child),
    )
    assert records.family(store, child) == (child,)
    assert records._derived_from(store, None) == ()
    assert records._derived_from(store, "0" * 64) == ()
    assert records._derived_from(store, store.put_blob(b"id: x\n")) == ()
    assert records._derived_from(store, store.put_blob(b"derived_from: demo_x\n")) == ()
    assert records._derived_from(store, store.put_blob(b"- a list, not a file\n")) == ()


def a_grid(
    count: int, source: str = "evidence/grid.md", digest: str = "3f" * 32, *parents: str
) -> bytes:
    """A pinned file stating an offline grid of `count` settings, deriving from `parents`."""
    block = {"count": count, "source": source, "sha256": digest}
    return yaml.safe_dump({"derived_from": list(parents), "prior_trials": block}).encode()


def test_a_family_s_prior_trials_are_the_sum_of_its_grids_each_counted_once(
    store: StateStore,
) -> None:
    """Each member's newest registration states its own grid; the family adds them, a grid
    two members state — the same source and digest — once at the larger count, and a member
    the store does not know states nothing, as it counts no card."""
    a_hypothesis(store, "demo_root", a_grid(27))
    a_hypothesis(store, "demo_parent", a_grid(9, "evidence/parent.md", "4e" * 32, "demo_root"))
    a_hypothesis(store, "demo_child", a_grid(27, "evidence/grid.md", "3f" * 32, "demo_parent"))
    a_hypothesis(store, "demo_wider", a_grid(30, "evidence/grid.md", "3f" * 32, "demo_root"))
    a_hypothesis(store, "demo_draft", b"derived_from: [demo_root, demo_unregistered]\n")
    a_hypothesis(store, "demo_older", b"id: demo_older\n", b"prior_trials: null\n")

    assert records.prior_trials(store, "demo_root") == 27
    assert records.prior_trials(store, "demo_parent") == 36
    assert records.prior_trials(store, "demo_child") == 36, "the root's grid, repeated, once"
    assert records.prior_trials(store, "demo_wider") == 30, "one grid, at the larger count"
    assert records.prior_trials(store, "demo_draft") == 27, "inherited through derived_from"
    assert records.prior_trials(store, "demo_older") == 0
    assert records.prior_trials(store, "nobody_here") == 0
    assert records.declared_prior(store, "demo_parent") == PriorTrials(
        count=9, source="evidence/parent.md", sha256="4e" * 32
    )
    assert records.declared_prior(store, "demo_draft") is None
    assert records.declared_prior(store, "nobody_here") is None


def test_one_evidence_file_named_two_ways_is_counted_once(store: StateStore) -> None:
    """A grid is known by the digest of its evidence, so the name a member pins it under —
    `./`, a `..`, a symlink or a copy of the same bytes — never makes it two."""
    a_hypothesis(store, "demo_root", a_grid(27))
    a_hypothesis(store, "demo_dotted", a_grid(27, "./evidence/grid.md", "3f" * 32, "demo_root"))
    a_hypothesis(
        store, "demo_climbed", a_grid(27, "evidence/../evidence/grid.md", "3f" * 32, "demo_root")
    )
    a_hypothesis(store, "demo_aliased", a_grid(27, "notes/../grid.md", "3f" * 32, "demo_root"))

    assert records.prior_trials(store, "demo_dotted") == 27
    assert records.prior_trials(store, "demo_climbed") == 27
    assert records.prior_trials(store, "demo_aliased") == 27


def test_a_hypothesis_not_yet_registered_inherits_the_draws_its_parents_are_priced_by(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """What a draft naming `parents` will be priced from once registered, before a card of its
    own: each parent's family's cards that ran and traded, plus their grids, each member and
    each grid once — so the count is the one `candidates` plus `prior_trials` strike for the
    draft once it is registered and has carded nothing. A crash, a card that placed no order
    and a parent nothing registered count nothing."""
    a_hypothesis(store, "demo_grid", a_grid(400, "evidence/grid.md", "3f" * 32, registered))
    a_hypothesis(store, "demo_twin", a_grid(400, "evidence/grid.md", "3f" * 32, registered))
    parent_run = pinned_run(store, registered, 1, b"objective: {id: net_edge_bps}\n")
    grid_run = pinned_run(store, "demo_grid", 2, b"objective: {id: net_edge_bps}\n")
    for metric in (40.0, 55.0):
        scored(store, parent_run, metric)
    scored(store, parent_run, 0.0, n_trades=0)
    scored(store, grid_run, 30.0)
    store.connection.execute(
        "UPDATE cards SET status = 'crash' WHERE run_id = ? AND metric = 30.0", (grid_run.run_id,)
    )
    scored(store, grid_run, 20.0)

    parents = ["demo_grid", "demo_twin", registered, "demo_unregistered"]
    assert records.n_trials(store, registered) == 3
    assert records.inherited(store, [registered]) == 2, "the card that placed no order is none"
    assert records.inherited(store, parents) == 2 + 1 + 400, "one grid, each member once"
    assert records.inherited(store, ["demo_unregistered"]) == 0
    assert records.inherited(store, []) == 0
    a_hypothesis(store, "demo_draft", yaml.safe_dump({"derived_from": parents}).encode())
    assert records.inherited(store, parents) == (
        records.candidates(store, "demo_draft") + records.prior_trials(store, "demo_draft")
    )


def test_a_trial_is_a_card_scored_under_the_objective_being_deflated(
    store: StateStore, registered: str
) -> None:
    """Re-pinned from a per-trade edge to a contribution and on to a newer file under the
    same contribution: the edge's cards are a search in other units and are not trials of
    the contribution, while the re-pin under the same objective continues its search. A pin
    that names no objective scores nothing anyone deflates."""
    edge = pinned_run(store, registered, 1, b"objective: {id: net_edge_bps}\n")
    first = pinned_run(store, registered, 2, b"objective: {id: wf_contribution_bps}\n")
    again = pinned_run(store, registered, 3, b"id: x\nobjective: {id: wf_contribution_bps}\n")
    bare = pinned_run(store, registered, 4, b"id: x\n")
    for run, metric in ((edge, 40.0), (first, 1.5), (edge, 55.0), (again, 2.5), (bare, 9.0)):
        scored(store, run, metric)
    scored(store, again, 7.0, n_trades=0)

    assert records.trial_metrics(store, registered, "wf_contribution_bps") == [1.5, 2.5]
    assert records.trial_metrics(store, registered, "net_edge_bps") == [40.0, 55.0]
    assert records.trial_metrics(store, registered, "wf_sharpe_net") == []
    assert records.n_trials(store, registered) == 6, "every card is still counted"
    assert records.candidates(store, registered) == 5, "a count has no units to keep apart"


def test_the_trials_a_spread_and_a_ranking_read_are_one_set_of_cards(
    store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`trial_metrics` and `trial_folds` read their trials through one query, so the cards a
    deflation's spread is taken over and the cards a selection is ranked among cannot drift
    apart: every card of the family that ran and traded, crashes and cards that placed no
    order left out, in the order they were recorded, with what each was measured from."""
    edge = pinned_run(store, registered, 1, b"objective: {id: net_edge_bps}\n")
    first = pinned_run(store, registered, 2, b"objective: {id: wf_contribution_bps}\n")
    for run, metric in ((edge, 40.0), (first, 1.5), (edge, 55.0), (first, 2.5)):
        scored(store, run, metric)
    scored(store, first, 7.0, n_trades=0)
    store.connection.execute("UPDATE cards SET status = 'crash' WHERE metric = 55.0")

    rows = records._trial_rows(store, registered)

    assert [float(row["metric"]) for row in rows] == [40.0, 1.5, 2.5]
    assert [row["card_id"] for row in rows] == sorted(row["card_id"] for row in rows)
    assert {row["hypothesis_sha"] for row in rows} == {edge.hypothesis_sha, first.hypothesis_sha}
    assert all(row["measured_sha"] is None for row in rows)
    assert records.trial_metrics(store, registered, "wf_contribution_bps") == [1.5, 2.5]
    assert records.trial_metrics(store, registered, "net_edge_bps") == [40.0]

    read: list[str] = []
    shared = records._trial_rows

    def counted(opened: StateStore, hyp_id: str) -> Any:
        read.append(hyp_id)
        return shared(opened, hyp_id)

    monkeypatch.setattr(records, "_trial_rows", counted)
    records.trial_metrics(store, registered, "net_edge_bps")
    sha = store.put_blob(b"# the subject\n")
    records.record_card(store, first, a_card(first, sha, 1.0, grid_measurement(store)))
    records.trial_folds(store, registered, sha, 4)
    assert read == [registered, registered]


CONTRIBUTION = ObjectiveRef.model_validate(
    {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
)
GRID = build_run((10.0, -5.0, 8.0, 2.0, -3.0, 6.0, 1.0, 4.0))
"""Eight sessions a trial is measured on: the subject's grid, cut into four blocks of two."""


def on_grid(*returns: float, **changes: Any) -> records.Measurement:
    """A measurement of a run on the grid's sessions earning `returns`, with any field of the
    measurement replaced."""
    fields: dict[str, Any] = {
        "objective": CONTRIBUTION,
        "folds": 4,
        "run": replace(GRID, returns=returns or GRID.returns),
        "criteria_version": "v",
        **changes,
    }
    return records.Measurement(**fields)


def grid_measurement(store: StateStore, *returns: float, **changes: Any) -> str:
    """`on_grid`, stored, as the card's `measured_sha`."""
    return records.record_measurement(store, on_grid(*returns, **changes))


def a_card(run: RunRecord, sha: str, metric: float, measured: str | None, **changes: Any) -> Card:
    """One traded card of `run` for the bytes `sha`, which kept the measurement `measured`."""
    return Card.model_validate(
        {
            "run_id": run.run_id,
            "lane": "op",
            "strategy_sha": sha,
            "metric": metric,
            "metric_se": 0.1,
            "n_trials": 1,
            "n_trades": 5,
            "wall_s": 1.0,
            "peak_mem_gb": 0.1,
            "status": "discard",
            "desc": "a card",
            "venue_model": resolve_venue_model(
                "XNAS",
                hypothesis_costs=Costs.model_validate(DOCUMENT["costs"]),
                max_leverage=1.0,
                quotes_available=False,
            ),
            "created_at": records.now(),
            "measured_sha": measured,
            **changes,
        }
    )


def test_the_search_is_read_block_by_block_on_the_subject_s_grid(
    store: StateStore, registered: str
) -> None:
    """Each trial is a row of the installed objective's block values on the subject's grid, the
    newest card of its bytes that shares the grid; a strategy with none makes no row and is
    counted by why its newest card did not, and what is no trial at all is in neither."""
    contribution = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    edge = pinned_run(store, registered, 2, b"objective: {id: net_edge_bps}\n")
    later = pinned_run(store, registered, 3, b"id: x\nobjective: {id: wf_contribution_bps}\n")
    shas = {name: store.put_blob(f"# {name}\n".encode()) for name in "SABCDEFGHI"}
    shifted = replace(GRID, period_ends_ns=tuple(t + 1 for t in GRID.period_ends_ns))
    garbage = store.put_blob(b"not a measurement")
    cards = [
        (contribution, "A", grid_measurement(store, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)),
        (contribution, "B", None),
        (edge, "C", grid_measurement(store, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0)),
        (contribution, "D", grid_measurement(store, run=shifted)),
        (contribution, "S", grid_measurement(store)),
        (contribution, "E", garbage),
        (contribution, "F", grid_measurement(store, host=GRID)),
        (later, "A", grid_measurement(store, run=shifted)),
        (later, "H", grid_measurement(store, -1.0, -1.0, -1.0, -1.0, -1.0, -1.0, -1.0, -1.0)),
        (later, "H", grid_measurement(store, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0)),
        (later, "I", grid_measurement(store, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)),
    ]
    for run, name, measured in cards:
        records.record_card(store, run, a_card(run, shas[name], 1.0, measured))
    records.record_card(
        store, later, a_card(later, shas["G"], 0.0, grid_measurement(store), n_trades=0)
    )
    records.record_card(
        store, later, a_card(later, shas["G"], 0.0, None, status="crash", n_trades=0)
    )

    found = records.trial_folds(store, registered, shas["S"], 4)

    assert found is not None
    blocks = {
        name: on_grid(*returns).fold_values(4)
        for name, returns in (
            ("A", (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)),
            ("S", ()),
            ("H", (2.0,) * 8),
            ("I", (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)),
        )
    }
    assert found.values == (blocks["A"], blocks["S"], blocks["H"], blocks["I"]), (
        "in the order their cards were recorded: A's older card, the one on the grid; H's newer"
    )
    assert found.subject == 1
    assert blocks["A"] == blocks["I"], "two byte strings with one result are two rows that tie"
    assert found.values[1] == objectives()["wf_contribution_bps"].fold_values(GRID, 4)
    assert dict(found.excluded) == {
        "unmeasured": 1,
        "other_objective": 1,
        "off_grid": 2,
        "other_reading": 0,
        "unreadable": 1,
    }
    assert found.periods == 8
    finer = records.trial_folds(store, registered, shas["S"], 8)
    assert finer is not None and len(finer.values[0]) == 8, "the block count is the caller's"


def test_a_measurement_scored_under_another_objective_than_its_pin_is_another_objective(
    store: StateStore, registered: str
) -> None:
    """The pin is read first, since it costs no decode; a measurement whose own objective is
    not the grid's is counted the same way where its pin did not say so."""
    run = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    sharpe = ObjectiveRef.model_validate(
        {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    subject = store.put_blob(b"# subject\n")
    other = store.put_blob(b"# other\n")
    records.record_card(store, run, a_card(run, subject, 1.0, grid_measurement(store)))
    records.record_card(
        store, run, a_card(run, other, 1.0, grid_measurement(store, objective=sharpe))
    )

    found = records.trial_folds(store, registered, subject, 4)

    assert found is not None and len(found.values) == 1
    assert found.excluded["other_objective"] == 1


def test_a_family_s_trials_on_the_grid_are_rows_and_a_window_a_re_pin_moved_is_off_it(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A parent's cards are trials of the child's search, so those on the child's grid are
    rows; a card measured over the window before a re-pin moved it struck its returns at other
    instants, and is counted off the grid rather than set beside the subject — and so is one
    whose window a re-pin moved only across days that held no period, which struck every
    return at the grid's instants but is cut into blocks over other spans."""
    child = classify(ws, store, {**DOCUMENT, "id": "demo_child", "derived_from": [registered]})
    parent = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    moved = pinned_run(store, child, 2, b"id: x\nobjective: {id: wf_contribution_bps}\n")
    january = replace(
        GRID, period_ends_ns=tuple(t - 31 * 86_400 * 10**9 for t in GRID.period_ends_ns)
    )
    wider = replace(GRID, window=(GRID.window[0], GRID.window[1] + timedelta(days=2)))
    assert on_grid(run=wider).pairs(on_grid()), "the same instants, host and benchmark"
    assert on_grid(run=wider).fold_values(4) != on_grid().fold_values(4), "other blocks"
    shas = [store.put_blob(f"# {n}\n".encode()) for n in range(4)]
    records.record_card(
        store, parent, a_card(parent, shas[0], 1.0, grid_measurement(store, run=january))
    )
    records.record_card(
        store, parent, a_card(parent, shas[3], 1.0, grid_measurement(store, run=wider))
    )
    records.record_card(
        store,
        parent,
        a_card(
            parent, shas[1], 1.0, grid_measurement(store, 3.0, 1.0, 0.0, 2.0, 1.0, 1.0, 4.0, 0.0)
        ),
    )
    records.record_card(store, moved, a_card(moved, shas[2], 1.0, grid_measurement(store)))

    found = records.trial_folds(store, child, shas[2], 4)
    alone = records.trial_folds(store, registered, shas[1], 4)

    assert found is not None and alone is not None
    assert len(found.values) == 2 and found.subject == 1, (
        "the parent's card on the grid, then the subject"
    )
    assert found.excluded["off_grid"] == 2, (
        "the parent's cards measured before the window moved, and over the wider window"
    )
    assert alone.excluded["off_grid"] == 2 and len(alone.values) == 1, (
        "the parent's January and wider cards are off its grid too, and its child's card is no"
        " trial of it"
    )


def test_a_trial_struck_under_another_reading_than_the_grid_s_is_no_row(
    store: StateStore, registered: str
) -> None:
    """A stored run states the capital it opened at, its account currency and the venue model
    each of its fills was charged under, and a trial struck under another than the grid's is
    another number for the same book — a card from before `[research] capital`, `[research]
    broker` or `portfolio.yaml` was edited, or before a re-pin moved the costs — however exactly
    it shares the grid's instants, window, host and benchmark. It makes no row and is counted as
    `other_reading`; a strategy whose newest card is one, and whose older card shares the grid's
    reading, is read on the older card, as a strategy off the grid is."""
    run = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    subject, richer, dearer, euro, both = (
        store.put_blob(f"# {name}\n".encode())
        for name in ("subject", "richer", "dearer", "euro", "both")
    )
    at_double = replace(GRID, capital=2 * GRID.capital)
    charged = replace(GRID, venue_model={"commission_bps": 99.0})
    in_euro = replace(GRID, currency="EUR")
    for other in (at_double, charged, in_euro):
        assert on_grid(run=other).pairs(on_grid()), "the same instants, host and benchmark"
        assert other.window == GRID.window
    older = (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)
    cards = [
        (both, grid_measurement(store, *older)),
        (subject, grid_measurement(store)),
        (richer, grid_measurement(store, run=at_double)),
        (dearer, grid_measurement(store, run=charged)),
        (euro, grid_measurement(store, run=in_euro)),
        (both, grid_measurement(store, run=charged)),
    ]
    for sha, measured in cards:
        records.record_card(store, run, a_card(run, sha, 1.0, measured))

    found = records.trial_folds(store, registered, subject, 4)

    assert found is not None
    assert found.values == (on_grid(*older).fold_values(4), on_grid().fold_values(4)), (
        "the older card of the strategy whose newest was charged under another model, then the"
        " subject"
    )
    assert found.subject == 1
    assert dict(found.excluded) == {
        "unmeasured": 0,
        "other_objective": 0,
        "off_grid": 0,
        "other_reading": 3,
        "unreadable": 0,
    }


def test_a_subject_with_no_grid_to_read_has_no_trial_folds(
    store: StateStore, registered: str
) -> None:
    """The grid is the subject's newest card's measurement: a card that kept none, one this
    build cannot decode or score, and bytes the hypothesis never carded give nothing to hold the
    trials to."""
    run = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    kept, unkept, garbled, unscored = (
        store.put_blob(f"# {name}\n".encode()) for name in ("kept", "unkept", "garbled", "x")
    )
    hold = ObjectiveRef.model_validate(
        {"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    records.record_card(store, run, a_card(run, kept, 1.0, grid_measurement(store)))
    records.record_card(store, run, a_card(run, unkept, 1.0, None))
    records.record_card(store, run, a_card(run, garbled, 1.0, store.put_blob(b"garbled")))
    records.record_card(
        store, run, a_card(run, unscored, 1.0, grid_measurement(store, objective=hold))
    )
    records.record_card(store, run, a_card(run, kept, 1.0, None))

    assert records.trial_folds(store, registered, kept, 4) is None, "its newest card kept none"
    assert records.trial_folds(store, registered, unkept, 4) is None
    assert records.trial_folds(store, registered, garbled, 4) is None
    assert records.trial_folds(store, registered, unscored, 4) is None, "no benchmark to read"
    assert records.trial_folds(store, registered, "0" * 64, 4) is None


def test_the_search_is_read_period_by_period_on_the_subject_s_grid(
    store: StateStore, registered: str
) -> None:
    """`trial_series` makes a row of every trial `trial_folds` does, in the same order and
    excluding the same strategies for the same reasons, each row the trial's own per-period
    contribution in basis points of the capital; and it counts the candidate cards whose bytes a
    row holds, which the rows stand for, so every other card is priced as a draw the store never
    kept."""
    contribution = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    edge = pinned_run(store, registered, 2, b"objective: {id: net_edge_bps}\n")
    later = pinned_run(store, registered, 3, b"id: x\nobjective: {id: wf_contribution_bps}\n")
    shas = {name: store.put_blob(f"# {name}\n".encode()) for name in "SABCDH"}
    shifted = replace(GRID, period_ends_ns=tuple(t + 1 for t in GRID.period_ends_ns))
    cards = [
        (contribution, "A", grid_measurement(store, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)),
        (contribution, "B", None),
        (edge, "C", grid_measurement(store, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0, 9.0)),
        (contribution, "D", grid_measurement(store, run=shifted)),
        (contribution, "S", grid_measurement(store)),
        (later, "A", grid_measurement(store, run=shifted)),
        (later, "H", grid_measurement(store, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0)),
    ]
    for run, name, measured in cards:
        records.record_card(store, run, a_card(run, shas[name], 1.0, measured))

    found = records.trial_series(store, registered, shas["S"], 4)
    blocks = records.trial_folds(store, registered, shas["S"], 4)

    assert found is not None and blocks is not None
    assert found.keys == (shas["A"], shas["S"], shas["H"])
    assert found.subject == blocks.subject == 1
    assert dict(found.excluded) == dict(blocks.excluded)
    assert found.statistic == "contribution_bps" and found.against is None
    capital = GRID.capital
    assert found.own[:, 0, :].tolist() == [
        [v / capital * 10_000 for v in (1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0)],
        [v / capital * 10_000 for v in GRID.returns],
        [2.0 / capital * 10_000] * 8,
    ]
    assert found.layout.counts == (2, 2, 2, 2)
    assert found.covered == 4, "A's two cards, S's and H's; B, C and D are draws no row holds"


def test_a_grid_a_resample_cannot_stand_on_gives_no_series(
    store: StateStore, registered: str
) -> None:
    """The subject's own grid decides: no card, no measurement, a fold no period falls in, or
    a run against that closes its periods at other instants leave nothing to resample, and a
    trial whose own atoms cannot be read makes no row."""
    run = pinned_run(store, registered, 1, b"objective: {id: wf_contribution_bps}\n")
    marginal = ObjectiveRef.model_validate(
        {"id": "marginal_wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    edge_obj = ObjectiveRef.model_validate(
        {"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    shifted = replace(GRID, period_ends_ns=tuple(t + 1 for t in GRID.period_ends_ns))
    sparse = build_run((1.0, 2.0, 3.0), days=40)
    outside_run = replace(GRID, trades=(a_trade("DEMO", 1.0, GRID.bounds[0], GRID.bounds[1]),))
    names = ("kept", "unkept", "sparse", "unpaired", "paired", "outside", "garbled")
    kept, unkept, sparse_sha, unpaired, paired, outside, garbled = (
        store.put_blob(f"# {n}\n".encode()) for n in names
    )
    records.record_card(store, run, a_card(run, kept, 1.0, grid_measurement(store)))
    records.record_card(store, run, a_card(run, unkept, 1.0, None))
    records.record_card(store, run, a_card(run, garbled, 1.0, store.put_blob(b"garbled")))
    records.record_card(
        store,
        run,
        a_card(run, sparse_sha, 1.0, records.record_measurement(store, on_grid(run=sparse))),
    )
    records.record_card(
        store,
        run,
        a_card(run, unpaired, 1.0, grid_measurement(store, objective=marginal, host=shifted)),
    )
    records.record_card(
        store, run, a_card(run, paired, 1.0, grid_measurement(store, objective=marginal, host=GRID))
    )
    edge_run = pinned_run(store, registered, 2, b"objective: {id: net_edge_bps}\n")
    records.record_card(
        store,
        edge_run,
        a_card(
            edge_run,
            outside,
            1.0,
            grid_measurement(store, objective=edge_obj, run=outside_run),
        ),
    )

    assert records.trial_series(store, registered, unkept, 4) is None
    assert records.trial_series(store, registered, garbled, 4) is None
    assert records.trial_series(store, registered, "0" * 64, 4) is None
    assert records.trial_series(store, registered, sparse_sha, 4) is None, "a fold holds none"
    assert records.trial_series(store, registered, unpaired, 4) is None, "the host is off grid"
    assert records.trial_series(store, registered, outside, 4) is None, "a trade closed past bounds"
    found = records.trial_series(store, registered, paired, 4)
    assert found is not None and found.against is not None
    assert found.keys == (paired,)
    assert found.excluded["other_objective"] == 5, "their pins name other objectives"
    assert records.trial_series(store, registered, kept, 1) is not None


def a_run(held: tuple[Held, ...] = (), trades: tuple[Trade, ...] = (), days: int = 3) -> CardRun:
    """A run over `days` sessions whose holdings and trades are given, the rest empty."""
    ends = tuple(midnight_ns(date(2024, 1, 1 + i)) + 16 * 3_600 * 10**9 for i in range(days))
    return CardRun(
        window=(date(2024, 1, 1), date(2024, 1, days)),
        period="1d",
        period_ends_ns=ends,
        returns=(0.0,) * days,
        equity=(1.0,) * days,
        trades=trades,
        fills=(),
        capital=1.0,
        currency="USD",
        venue_model={},
        held=held,
    )


def a_trade(instrument: str, qty: float, opened: int, closed: int) -> Trade:
    """One closed position, with nothing the signature does not read left meaningful."""
    return Trade(
        opened_ns=opened,
        closed_ns=closed,
        instrument_id=instrument,
        qty=qty,
        avg_open=10.0,
        avg_close=10.0,
        pnl_net=0.0,
        cost=0.0,
        fills=(),
    )


def test_a_signature_marks_what_was_held_at_each_period_end_of_the_day() -> None:
    """Size and price are parameters; the instrument, the side and whether the position
    was still on at the end of the day are the bet."""
    end = midnight_ns(date(2024, 1, 2)) + 16 * 3_600 * 10**9
    run = a_run(
        (
            Held(end, "B.X", -2.0, 20.0),
            Held(end, "A.X", 50.0, 500.0),
            Held(end + 86_400 * 10**9, "A.X", 1.0, 10.0),
        )
    )

    assert records.signature(run) == {
        "2024-01-01": [],
        "2024-01-02": [["A.X", 1, True], ["B.X", -1, True]],
        "2024-01-03": [["A.X", 1, True]],
    }


def test_a_position_opened_and_closed_inside_one_day_is_in_that_day_s_signature() -> None:
    """The defect this reading exists for: a strategy flat at every period end held
    something on 834 days and signed as flat on all of them, so every candidate of an
    intraday hypothesis matched every other and none was ever an experiment."""
    opens = midnight_ns(date(2024, 1, 2)) + 10 * 3_600 * 10**9
    run = a_run(trades=(a_trade("A.X", 3.0, opens, opens + 3_600 * 10**9),))

    assert records.signature(run) == {
        "2024-01-01": [],
        "2024-01-02": [["A.X", 1, False]],
        "2024-01-03": [],
    }


def test_carrying_a_position_over_the_close_is_not_the_same_book_as_closing_before_it() -> None:
    """The reading is strictly finer than sampling the ends alone, never coarser: a day
    marked only from a trade span says the position was gone by the end, and a run that
    held it at the end does not match it. Merged into one mark, the demo's card scoring
    9.99 and its card scoring 3.15 read as the same book on every session."""
    opens = midnight_ns(date(2024, 1, 2)) + 10 * 3_600 * 10**9
    end = midnight_ns(date(2024, 1, 2)) + 16 * 3_600 * 10**9
    intraday = a_run(trades=(a_trade("A.X", 1.0, opens, opens + 3_600 * 10**9),))
    overnight = a_run(
        held=(Held(end, "A.X", 1.0, 10.0),),
        trades=(a_trade("A.X", 1.0, opens, opens + 86_400 * 10**9),),
    )

    assert records.signature(intraday)["2024-01-02"] == [["A.X", 1, False]]
    assert records.signature(overnight)["2024-01-02"] == [["A.X", 1, True]]


def test_a_position_signs_every_day_it_spanned_and_a_day_the_run_never_measured_signs_none() -> (
    None
):
    """A hold is on the days it was open, whichever end it straddled; a day outside the
    run's period ends — a weekend a position was carried over — is not a shared session
    and never becomes one."""
    opened = midnight_ns(date(2024, 1, 1)) + 15 * 3_600 * 10**9
    closed = midnight_ns(date(2024, 1, 6)) + 10 * 3_600 * 10**9
    run = a_run(trades=(a_trade("A.X", -1.0, opened, closed),), days=3)

    assert records.signature(run) == {
        "2024-01-01": [["A.X", -1, False]],
        "2024-01-02": [["A.X", -1, False]],
        "2024-01-03": [["A.X", -1, False]],
    }


def test_a_holding_on_a_day_the_run_measured_no_period_end_in_widens_the_signature() -> None:
    """The runner samples `held` at the period ends and nowhere else, so this cannot
    happen today — and the line that widens the days for it is defence, which has to
    defend. Reading the second half of the day from keys the first half had not been
    given made it raise `KeyError` on the one case it was written for."""
    stray = midnight_ns(date(2024, 1, 9)) + 1 * 3_600 * 10**9
    run = a_run(held=(Held(stray, "A.X", 1.0, 10.0),))

    assert records.signature(run)["2024-01-09"] == [["A.X", 1, True]]


def test_a_day_the_book_flipped_carries_both_sides_once() -> None:
    """Long then short is neither long nor short, and holding it twice is holding it once."""
    day = midnight_ns(date(2024, 1, 2))
    run = a_run(
        trades=(
            a_trade("A.X", 2.0, day + 10 * 3_600 * 10**9, day + 11 * 3_600 * 10**9),
            a_trade("A.X", 5.0, day + 12 * 3_600 * 10**9, day + 13 * 3_600 * 10**9),
            a_trade("A.X", -1.0, day + 14 * 3_600 * 10**9, day + 15 * 3_600 * 10**9),
        )
    )

    assert records.signature(run)["2024-01-02"] == [["A.X", -1, False], ["A.X", 1, False]]


def test_a_position_held_at_the_end_is_marked_once_however_often_it_was_traded() -> None:
    """A day that already says the instrument and side were on at its end learns nothing
    from a trade of the same instrument and side inside it."""
    day = midnight_ns(date(2024, 1, 2))
    end = day + 16 * 3_600 * 10**9
    run = a_run(
        held=(Held(end, "A.X", 4.0, 40.0),),
        trades=(a_trade("A.X", 1.0, day + 10 * 3_600 * 10**9, day + 11 * 3_600 * 10**9),),
    )

    assert records.signature(run)["2024-01-02"] == [["A.X", 1, True]]


def test_a_signature_matches_on_the_share_of_shared_days_and_names_the_closest(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    long = [["A.X", 1, True]]
    stored_a = {"2024-01-01": long, "2024-01-02": long, "2024-01-03": []}
    stored_b = {"2024-01-01": long, "2024-01-02": long, "2024-01-03": long}
    sha_a, sha_b = store.put_blob(b"a"), store.put_blob(b"b")
    records.record_signature(store, run, sha_a, stored_a, 1.0, UNDER)
    records.record_signature(store, run, sha_b, stored_b, 1.0, UNDER)
    candidate = {"2024-01-01": long, "2024-01-02": long, "2024-01-03": long}

    like = records.matched_book(store, run, candidate, 97, 1.0, 0.0, UNDER)
    assert like is not None and like.agreed
    assert (like.like, like.matched, like.shared, like.pct) == (sha_b, 3, 3, 100.0)
    assert like.earned == 1.0, "the number the book it repeats earned, which the card cannot say"
    loose = records.matched_book(
        store, run, {"2024-01-01": long, "2024-01-03": []}, 60, 1.0, 0.0, UNDER
    )
    assert loose is not None and loose.like == sha_a, "two of two shared days"
    assert records.matched_book(store, run, candidate, 100, 1.0, 0.0, UNDER) is not None
    unseen = {"2024-01-02": [["B.X", -1, True]]}
    assert records.matched_book(store, run, unseen, 97, 1.0, 0.0, UNDER) is None, (
        "shared, never matched"
    )
    assert records.matched_book(store, run, {"2025-01-01": []}, 1, 1.0, 0.0, UNDER) is None, (
        "no shared"
    )
    other = run.model_copy(update={"snapshot_id": "another"})
    assert records.matched_book(store, other, candidate, 1, 1.0, 0.0, UNDER) is None, (
        "pins bound it"
    )


def test_a_book_matched_on_every_day_is_no_anchor_when_the_number_it_earned_differs(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The second half of the matcher's premise, checked rather than asserted.

    The floor is the hypothesis's own: a difference at or under it is one result measured
    twice, and a difference over it is two results, whatever the books say. Measured on the
    live workspace of 2026-09-18, the half that had never been checked was false on 106 of
    3,092 refusals — 74 of them on one intraday hypothesis whose objective is a per-trade
    edge, where one anchor's 289 matches scored -18.780 .. 9.179 around its own -4.5452.
    """
    run = loop.begin(ws, store, registered)
    long = [["A.X", 1, True]]
    held = {"2024-01-01": long, "2024-01-02": long}
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, held, 1.0, UNDER)

    at_the_floor = records.matched_book(store, run, held, 100, 1.25, 0.25, UNDER)
    assert at_the_floor is not None and at_the_floor.agreed, "at the floor"
    below = records.matched_book(store, run, held, 100, 0.75, 0.25, UNDER)
    assert below is not None and below.agreed, "and below it"
    over = records.matched_book(store, run, held, 100, 1.26, 0.25, UNDER)
    assert over is not None and not over.agreed, (
        "over it: the book still matched, the number did not"
    )
    under = records.matched_book(store, run, held, 100, 0.74, 0.25, UNDER)
    assert under is not None and not under.agreed, "either way"
    assert (over.like, over.pct, over.earned) == (sha, 100.0, 1.0), (
        "and the match is on record in full, because the card has no column for it"
    )


def test_a_match_whose_number_agreed_is_preferred_to_a_closer_one_that_did_not(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """Reporting the second kind can never turn a repeat into a discard.

    A candidate matching one stored book on every day whose number moved, and another on
    three of four whose number did not, is the repeat it always was: the agreeing match
    is preferred over the closer one, and only when there is none at all does the closest
    book stand on its own.
    """
    run = loop.begin(ws, store, registered)
    long = [["A.X", 1, True]]
    every = {f"2024-01-0{day}": long for day in range(1, 5)}
    three_of_four = {**every, "2024-01-04": []}
    exact, near = store.put_blob(b"exact"), store.put_blob(b"near")
    records.record_signature(store, run, exact, every, 9.0, UNDER)
    records.record_signature(store, run, near, three_of_four, 1.0, UNDER)

    found = records.matched_book(store, run, every, 70, 1.0, 0.25, UNDER)
    assert found is not None and found.agreed
    assert (found.like, found.pct) == (near, 75.0), "the agreeing match, though it matched less"

    alone = records.matched_book(store, run, every, 90, 1.0, 0.25, UNDER)
    assert alone is not None and not alone.agreed
    assert (alone.like, alone.pct, alone.earned) == (exact, 100.0, 9.0), (
        "and with no agreeing match under the share, the book that did match is still named"
    )


def test_a_book_outside_the_floor_is_not_parsed_once_an_agreeing_one_has_matched(
    ws: Workspace, store: StateStore, registered: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The ranking prefers an agreeing match, so a disagreeing row cannot win it back.

    `json.loads` of a stored book is what the matcher costs — 0.5 s to 1.0 s a card over
    the live workspace's largest pin groups — so a row that cannot change the answer is
    not parsed. Counting the parses is the only way to state that, since the answer is the
    same either way, which is the point.
    """
    run = loop.begin(ws, store, registered)
    long = [["A.X", 1, True]]
    held = {"2024-01-01": long, "2024-01-02": long}
    agreeing, disagreeing = store.put_blob(b"agreeing"), store.put_blob(b"disagreeing")
    records.record_signature(store, run, agreeing, held, 1.0, UNDER)
    records.record_signature(store, run, disagreeing, held, 9.0, UNDER)

    parsed: list[str] = []
    loads = records.json.loads
    monkeypatch.setattr(records.json, "loads", lambda text: parsed.append(text) or loads(text))

    found = records.matched_book(store, run, held, 100, 1.0, 0.25, UNDER)
    assert found is not None and (found.like, found.agreed) == (agreeing, True)
    assert len(parsed) == 1, "the book whose number disagreed was never read"

    parsed.clear()
    moved = records.matched_book(store, run, held, 100, 9.0, 0.25, UNDER)
    assert moved is not None and (moved.like, moved.agreed) == (disagreeing, True)
    assert len(parsed) == 1, "and it is the other way round when the other number agrees"

    parsed.clear()
    assert records.matched_book(store, run, held, 100, 5.0, 0.25, UNDER) is not None
    assert len(parsed) == 2, "with no agreeing book at all, both are read and one is named"


def test_a_stored_book_with_no_number_on_record_is_no_anchor_at_all(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A premise that cannot be tested has not been met, so such a row refuses nothing.

    Only a row written before `signatures.metric` existed can be one, and 0004 empties the
    table in the version that adds the column, so no released workspace holds one. The
    reading is asserted because it is the answer to a NULL the schema admits.
    """
    run = loop.begin(ws, store, registered)
    held = {"2024-01-01": [["A.X", 1, True]]}
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, held, 1.0, UNDER)
    store.connection.execute("UPDATE signatures SET metric = NULL WHERE strategy_sha = ?", (sha,))

    assert records.matched_book(store, run, held, 100, 1.0, 1e9, UNDER) is None


def test_two_intraday_books_that_share_no_name_are_told_apart_by_the_matcher(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The defect was a pair, not a reading: two candidates of an intraday hypothesis,
    both flat at every period end, signed as two empty dicts and matched each other on
    every one of 834 shared days. `signature` and `matched_book` are each tested; this
    is the composition on the shape that produced the defect, with nothing held at an end.
    """
    opens = midnight_ns(date(2024, 1, 2)) + 10 * 3_600 * 10**9
    run = loop.begin(ws, store, registered)
    stored = records.signature(a_run(trades=(a_trade("A.X", 3.0, opens, opens + 3_600 * 10**9),)))
    records.record_signature(store, run, store.put_blob(b"a"), stored, 1.0, UNDER)
    other = records.signature(a_run(trades=(a_trade("B.X", -3.0, opens, opens + 3_600 * 10**9),)))

    assert stored["2024-01-02"] == [["A.X", 1, False]], "held, and gone by the end"
    assert records.matched_book(store, run, other, 97, 1.0, 0.0, UNDER) is None, (
        "another name, another bet"
    )
    assert records.matched_book(store, run, stored, 97, 1.0, 0.0, UNDER) is not None, (
        "the same one is not"
    )


HOUR_NS = 3_600 * 10**9


def clips(*hours: tuple[int, int], days: int = 5, qty: float = 1.0) -> CardRun:
    """One long clip of `A.X` a day for each `(open, close)` hour pair, on every one of
    `days` sessions, and the same flat returns whatever the clips are: equal daily results."""
    return a_run(
        trades=tuple(
            a_trade(
                "A.X", qty, midnight_ns(day) + start * HOUR_NS, midnight_ns(day) + end * HOUR_NS
            )
            for day in (date(2024, 1, 1 + i) for i in range(days))
            for start, end in hours
        ),
        days=days,
    )


def test_read_by_the_hour_one_name_held_at_other_hours_is_another_book(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """One name long every session is every intraday candidate's day, so read by the day a
    scalper holding 10:00 to 11:00, one holding 13:00 to 14:00 and one trading twenty clips
    through the day are one book — and with the same daily results, one result, refused as a
    repeat. Read by the hour they are three, and the same run twice is still one."""
    morning, afternoon = clips((10, 11)), clips((13, 14))
    twenty = clips(*[(9 + k // 4, 11 + k // 4) for k in range(20)])
    assert morning.returns == afternoon.returns == twenty.returns
    assert records.signature(morning) == records.signature(afternoon) == records.signature(twenty)

    by_hour = [records.signature(run, hourly=True) for run in (morning, afternoon, twenty)]
    assert by_hour[0]["2024-01-02"] == [["A.X", 1, False, 10], ["A.X", 1, False, 11]]
    assert by_hour[1]["2024-01-02"] == [["A.X", 1, False, 13], ["A.X", 1, False, 14]]
    assert [mark[3] for mark in by_hour[2]["2024-01-02"]] == list(range(9, 16))

    run = loop.begin(ws, store, registered)
    records.record_signature(store, run, store.put_blob(b"morning"), by_hour[0], 1.0, UNDER)
    for other in by_hour[1:]:
        assert records.matched_book(store, run, other, 97, 1.0, 0.5, UNDER) is None
    again = records.matched_book(
        store, run, records.signature(morning, hourly=True), 97, 1.0, 0.5, UNDER
    )
    assert again is not None and (again.pct, again.agreed) == (100.0, True)


def test_read_by_the_hour_a_span_marks_the_hours_it_was_open_in_beside_its_end_mark() -> None:
    """The first hour and the last are both marked, as the first day and the last are; a
    span over midnight marks each day with its own hours; and a position held at an end
    keeps its hours, since when it was opened is news there too."""
    day = midnight_ns(date(2024, 1, 2))
    end = day + 16 * HOUR_NS
    run = a_run(
        held=(Held(end, "A.X", 1.0, 10.0),),
        trades=(
            a_trade("A.X", 1.0, day + 14 * HOUR_NS + 5, day + 16 * HOUR_NS + 30),
            a_trade("B.X", -1.0, day + 23 * HOUR_NS, day + 25 * HOUR_NS),
        ),
    )

    signed = records.signature(run, hourly=True)
    assert signed["2024-01-02"] == [
        ["A.X", 1, False, 14],
        ["A.X", 1, False, 15],
        ["A.X", 1, False, 16],
        ["A.X", 1, True],
        ["B.X", -1, False, 23],
    ]
    assert signed["2024-01-03"] == [["B.X", -1, False, 0], ["B.X", -1, False, 1]]
    assert records.signature(run)["2024-01-02"] == [["A.X", 1, True], ["B.X", -1, False]]


def test_a_card_less_the_best_is_paired_period_by_period_and_only_what_pairs_is_paired() -> None:
    """Two cards of one run share their periods, their objective and what they are
    differenced against; anything else is not a pair, and `None` is the fallback's cue."""
    ref = ObjectiveRef.model_validate(
        {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    best_run = replace(a_run(days=6), returns=(10.0, -50.0, 80.0, -30.0, 40.0, -20.0))
    better = replace(best_run, returns=tuple(r + 2.0 for r in best_run.returns))
    best = records.Measurement(ref, 2, best_run, criteria_version="v")
    card = records.Measurement(ref, 2, better, criteria_version="v")

    paired = card.against(best)
    assert paired is not None
    assert paired == difference(wf_contribution_bps, better, best_run, 2)
    assert paired[0] == pytest.approx(card.compute()[0] - best.compute()[0])
    assert paired[1] == pytest.approx(0.0), "a constant two a session better is known exactly"
    assert card.compute()[1] > 0.0, "though neither number is"

    shifted = replace(best_run, period_ends_ns=tuple(t + 1 for t in best_run.period_ends_ns))
    assert card.against(replace(best, run=shifted)) is None, "other periods"
    assert card.against(replace(best, host=best_run)) is None, "another host"
    other = ObjectiveRef.model_validate(
        {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    assert card.against(replace(best, objective=other)) is None, "another objective"
    variants = (
        best,
        replace(best, folds=3),
        replace(best, run=shifted),
        replace(best, host=best_run),
        replace(best, benchmark=best_run),
        replace(best, objective=other),
        replace(best, criteria_version="w"),
    )
    assert [card.pairs(variant) for variant in variants] == [
        card.against(variant) is not None for variant in variants
    ]
    assert [card.pairs(variant) for variant in variants] == [
        True,
        True,
        False,
        False,
        False,
        False,
        True,
    ]
    assert card.fold_values(3) == wf_contribution_bps.fold_values(better, 3)


def test_a_card_pairs_with_a_stored_best_against_a_benchmark_under_a_dated_spread() -> None:
    """A run's venue model is held as the store reads it back, so the benchmark a card was
    measured against in memory and the same benchmark decoded with the best compare equal.
    The model dumps a dated spread table as a tuple and JSON reads it back as a list; compared
    as they were, no card under a dated spread paired with a stored best."""
    ref = ObjectiveRef.model_validate(
        {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    costs = CostsOverride.model_validate(
        {
            "spread": "dated",
            "dated": [
                {
                    "instrument": "SPY.XNAS",
                    "from": "2023-01-02",
                    **{"pre": 4.0, "open": 3.0, "rth": 1.0, "post": 4.0},
                    **{"n_sessions": 200, "n_open": 200},
                }
            ],
        }
    )
    model = resolve_venue_model("XNAS", hypothesis_costs=costs).model_dump()
    assert isinstance(model["costs"]["dated"], tuple), "the model's own shape"
    base = replace(a_run(days=6), returns=(10.0, -50.0, 80.0, -30.0, 40.0, -20.0))
    best_run = replace(base, venue_model=model)
    better = replace(best_run, returns=tuple(r + 2.0 for r in best_run.returns))
    best = records.Measurement(ref, 2, best_run, benchmark=best_run, criteria_version="v")
    card = records.Measurement(ref, 2, better, benchmark=best_run, criteria_version="v")

    stored = records.read_measurement(json.loads(zlib.decompress(records.encode_measurement(best))))

    assert card.against(stored) == card.against(best)
    assert card.against(stored) is not None


def test_a_number_measured_under_another_reading_is_no_anchor(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The four pins fix the question and the data, and fix nothing about the arithmetic.

    `capital`, `folds`, `return_period` and the venue model are workspace settings an
    operator may edit between two cards, and the host version an attached construct is
    differenced against is a per-run pin the four do not include. Each moves a number with
    every pin standing still, so a row measured under one reading answers nothing about a
    card measured under another -- it is not a closer or a poorer anchor, it is none.
    """
    run = loop.begin(ws, store, registered)
    held = {"2024-01-01": [["A.X", 1, True]]}
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, held, 1.0, UNDER)

    assert records.matched_book(store, run, held, 100, 1.0, 0.0, UNDER) is not None
    assert records.matched_book(store, run, held, 100, 1.0, 0.0, "another read") is None
    store.connection.execute("UPDATE signatures SET measured_under = NULL")
    assert records.matched_book(store, run, held, 100, 1.0, 0.0, UNDER) is None, (
        "and a row written before the column carries no reading at all, so it is no anchor"
    )


def test_the_same_bytes_are_signed_once_under_one_set_of_pins(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    run = loop.begin(ws, store, registered)
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, {"2024-01-01": []}, 0.25, UNDER)
    records.record_signature(store, run, sha, {"2024-01-01": [["A.X", 1, True]]}, 0.75, UNDER)

    rows = store.connection.execute(
        "SELECT signature, sessions, metric FROM signatures WHERE strategy_sha = ?", (sha,)
    ).fetchall()
    assert [(row["signature"], row["sessions"], row["metric"]) for row in rows] == [
        ('{"2024-01-01": [["A.X", 1, true]]}', 1, 0.75)
    ], "the book and the number it earned are replaced together, being one measurement"


def test_the_same_bytes_under_two_readings_are_two_anchors(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A second reading is a second row, because the first is the only anchor its runs have.

    The selection reads a row under the reading it was measured with, so a write that
    replaced the older reading would leave every run under it with nothing to be refused
    against — an operator who sets `[research] folds = 3`, runs cards and sets it back to
    4 would have bought that with one line of `kanso.toml` and undone nothing by undoing
    it. So the reading is part of the key and the two rows stand together
    (`state/migrations/0008_signature_reading_is_a_key.sql`).
    """
    run = loop.begin(ws, store, registered)
    held = {"2024-01-01": [["A.X", 1, True]]}
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, held, 1.0, UNDER)
    records.record_signature(store, run, sha, held, 9.0, "three folds")

    four = records.matched_book(store, run, held, 100, 1.0, 0.25, UNDER)
    assert four is not None and (four.earned, four.agreed) == (1.0, True), (
        "the first reading's number is where it was left"
    )
    three = records.matched_book(store, run, held, 100, 9.0, 0.25, "three folds")
    assert three is not None and (three.earned, three.agreed) == (9.0, True), "and so is the other"
    assert (
        store.connection.execute(
            "SELECT COUNT(*) FROM signatures WHERE strategy_sha = ?", (sha,)
        ).fetchone()[0]
        == 2
    )


def test_books_counts_the_pool_matched_book_chooses_from(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """A repeat check against an empty pool matched nothing because there was nothing, and
    is reported as such rather than read as a pass: the count is the rows the matcher reads,
    under the run's four pins and one reading, with a number on record."""
    run = loop.begin(ws, store, registered)
    held = {"2024-01-01": [["A.X", 1, True]]}
    assert records.books(store, run, UNDER) == 0, "the baseline was stored under its own reading"
    counted, unread = store.put_blob(b"counted"), store.put_blob(b"no number")
    records.record_signature(store, run, counted, held, 1.0, UNDER)
    records.record_signature(store, run, unread, held, 1.0, UNDER)
    store.connection.execute(
        "UPDATE signatures SET metric = NULL WHERE strategy_sha = ?", (unread,)
    )
    records.record_signature(store, run, store.put_blob(b"read otherwise"), held, 1.0, "other")
    other = run.model_copy(update={"snapshot_id": "another"})
    records.record_signature(store, other, store.put_blob(b"pinned otherwise"), held, 1.0, UNDER)

    assert records.books(store, run, UNDER) == 1
    assert records.books(store, run, "other") == 1
    assert records.books(store, other, UNDER) == 1
    assert records.matched_book(store, run, held, 100, 1.0, 0.0, UNDER) is not None


def test_stored_metric_reads_one_strategy_under_one_reading(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The number a strategy's book was stored with, and only under the pins and the
    reading asked: the same bytes under another reading are another number."""
    run = loop.begin(ws, store, registered)
    held = {"2024-01-01": [["A.X", 1, True]]}
    sha = store.put_blob(b"a")
    records.record_signature(store, run, sha, held, 1.5, UNDER)
    records.record_signature(store, run, sha, held, 9.0, "three folds")

    assert records.stored_metric(store, run, sha, UNDER) == 1.5
    assert records.stored_metric(store, run, sha, "three folds") == 9.0
    assert records.stored_metric(store, run, sha, "never read") is None
    other = run.model_copy(update={"hypothesis_sha": "f" * 64})
    assert records.stored_metric(store, other, sha, UNDER) is None, "another pin"
    assert records.stored_metric(store, run, store.put_blob(b"b"), UNDER) is None, "no row"
    store.connection.execute("UPDATE signatures SET metric = NULL WHERE strategy_sha = ?", (sha,))
    assert records.stored_metric(store, run, sha, UNDER) is None, "no number on record"


def test_a_card_keeps_the_tags_its_proposer_gave_it(
    ws: Workspace, store: StateStore, registered: str
) -> None:
    """The tags are the key of the coverage table, so they must come back as written."""
    run = loop.begin(ws, store, registered)
    (ws.root / run.dir / "strategy.py").write_bytes(REVERTING)
    written = loop.card(ws, store, registered, "the trough rule", tags=["signal_mean_reversion"])

    baseline, read = records.cards_of(store, registered)
    assert written.tags == ["signal_mean_reversion"]
    assert read.tags == ["signal_mean_reversion"]
    assert baseline.tags == [], "no proposer described the baseline"


def test_a_crashed_card_keeps_its_tail(ws: Workspace, store: StateStore, registered: str) -> None:
    run = loop.begin(ws, store, registered)
    (ws.root / run.dir / "strategy.py").write_bytes(RAISING)
    loop.card(ws, store, registered, "boom")

    read = records.cards_of(store, registered)[-1]
    assert read.status == "crash"
    assert read.crash_tail is not None


def test_the_tag_counts_the_runs_of_that_day(store: StateStore) -> None:
    from datetime import date

    assert records.next_tag(store, "demo_mr", date(2024, 5, 6)) == "20240506-1"


# -- which stored books a run can still select ------------------------------------

NOW = "9.9.9+000000000000"
"""The criteria version a run begun now is pinned to, in the tests below."""

BOOK = {"2024-01-02": [["A.X", 1, True]]}


def a_hypothesis(store: StateStore, hyp_id: str, *files: bytes, status: str = "researching") -> str:
    """Register `hyp_id` under the last of `files` and return the sha of each, in order."""
    shas = [store.put_blob(file) for file in files]
    store.connection.execute(
        "INSERT INTO hypotheses (hyp_id, status, hypothesis_sha, created_at, updated_at)"
        " VALUES (?, ?, ?, '2026-10-02', '2026-10-02')",
        (hyp_id, status, shas[-1]),
    )
    return shas[-1]


def a_judged_run(
    store: StateStore,
    hyp_id: str,
    minute: int,
    file: bytes,
    snapshot: str,
    criteria: str = NOW,
    *,
    open_: bool = False,
) -> RunRecord:
    """A run begun `minute` minutes into the day under these pins, with one book stored."""
    began = datetime(2026, 10, 2, tzinfo=UTC) + timedelta(minutes=minute)
    sha = store.put_blob(file)
    run = records.insert(
        store,
        RunRecord(
            run_id=f"{hyp_id}-{minute}",
            hyp_id=hyp_id,
            tag=f"20261002-{minute}",
            lane="op",
            dir=f"runs/op/{hyp_id}",
            base_sha=sha,
            hypothesis_sha=sha,
            program_sha=sha,
            snapshot_id=snapshot,
            criteria_version=criteria,
            card_budget_s=60.0,
            baseline_wall_s=1.0,
            baseline_peak_mem_gb=1.0,
            started_at=began,
            ended_at=None if open_ else began + timedelta(seconds=30),
        ),
    )
    records.record_signature(store, run, store.put_blob(run.run_id.encode()), BOOK, 1.0, UNDER)
    return run


def stored(store: StateStore) -> list[tuple[str, str]]:
    """Every stored book, as the run that wrote it and the reading it was measured under.

    `a_judged_run` stores each book under bytes that spell its run's id."""
    rows = store.connection.execute(
        "SELECT blobs.data, signatures.measured_under FROM signatures"
        " JOIN blobs ON blobs.sha = signatures.strategy_sha"
    ).fetchall()
    return sorted((bytes(row[0]).decode(), str(row[1])) for row in rows)


@pytest.fixture
def bare(tmp_path: Path) -> Iterator[StateStore]:
    """A migrated store and nothing else: these rules read rows, not a workspace."""
    with StateStore(tmp_path / "state.db") as opened:
        opened.migrate()
        yield opened


def test_a_book_is_kept_only_while_some_run_can_be_given_its_pins(bare: StateStore) -> None:
    """`matched_book` selects by a run's four pins and nothing else, so a book is reachable
    while an open run carries them or a run begun now would: the registered file, this
    kanso's criteria, and the snapshot the newest such run was given. Everything else goes,
    and the books still reachable are found exactly as they were before."""
    a_hypothesis(bare, "live", b"first file", b"second file")
    a_judged_run(bare, "live", 1, b"first file", "s1")  # a file since re-pinned
    a_judged_run(bare, "live", 2, b"second file", "s1")  # a snapshot a newer run moved past
    newest = a_judged_run(bare, "live", 3, b"second file", "s2")
    a_judged_run(bare, "live", 4, b"second file", "s3", "0.0.1+older")  # other criteria
    records.record_signature(bare, newest, bare.put_blob(b"live-3"), BOOK, 2.0, "three folds")
    a_hypothesis(bare, "open", b"open file")
    still = a_judged_run(bare, "open", 1, b"open file", "s1", "0.0.1+older", open_=True)
    a_hypothesis(bare, "gone", b"gone file", status="retired")
    a_judged_run(bare, "gone", 1, b"gone file", "s2")

    plan = records.superseded(bare, NOW)
    assert (plan.rows, plan.kept) == (4, 3)
    assert plan.size == 4 * len(json.dumps(BOOK, sort_keys=True))
    with bare.transaction():
        assert records.prune(bare, NOW) == plan.rows

    assert stored(bare) == sorted(
        [("live-3", UNDER), ("live-3", "three folds"), ("open-1", UNDER)]
    ), "the newest run's books under every reading, and the open run's under its own pins"
    for run, under in ((newest, UNDER), (newest, "three folds"), (still, UNDER)):
        assert records.matched_book(bare, run, BOOK, 100, 1.0, 9.0, under) is not None
    assert records.superseded(bare, NOW) == records.Superseded(rows=0, size=0, kept=3)


def test_a_file_pinned_back_keeps_the_books_its_own_newest_run_stored(bare: StateStore) -> None:
    """The newest run under the file registered *now*, not the newest run: re-pinning a
    file's earlier bytes hands their pins out again, and their books with them."""
    a_hypothesis(bare, "back", b"second file", b"first file")
    a_judged_run(bare, "back", 1, b"first file", "s1")
    a_judged_run(bare, "back", 2, b"second file", "s1")

    with bare.transaction():
        assert records.prune(bare, NOW) == 1
    assert stored(bare) == [("back-1", UNDER)]
