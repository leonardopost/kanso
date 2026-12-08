"""A construct attached to a certified host: the card runs both, the objective differences.

A `filter` is not a strategy. Its card runs the host sleeve with the modifier on it, and
its metric is what the modifier added to the host fold by fold — so the host has to run
too, once per run, and a modifier that changes nothing must score exactly zero.
"""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from typing import Any

import pytest

from kanso.env.envelope import engine_version
from kanso.errors import PreconditionError
from kanso.hyp.registry import hypothesis_of
from kanso.research import loop, records
from kanso.schemas import StrategyFile, resolve_venue_model, write_yaml
from kanso.state import StateStore
from kanso.strategy import impl
from kanso.workspace import Workspace
from tests.own_bar_size import REFUSED, version_remedy

from .conftest import (
    BOOK,
    NEUTRAL_OVERLAY,
    OVERLAY,
    RAISING,
    REVERTING,
    SIZED_HOST,
    classify,
    document,
    measured_as_scored,
    register,
    write_hypothesis,
)

HOST = "host_sleeve"
NOW = datetime(2024, 1, 1, tzinfo=UTC)

ALLOWING = b'''
from kanso.nautilus.strategy import Decision, KansoModifier, KansoModifierConfig


class Config(KansoModifierConfig):
    scope: str = "time"


class Modifier(KansoModifier):
    """Allows every entry, so the host runs exactly as it would alone."""

    construct = "filter"
    config_cls = Config

    def evaluate(self, ctx) -> Decision:
        return Decision(allow=True)
'''

BLOCKING = ALLOWING.replace(b"Decision(allow=True)", b"Decision(allow=False)").replace(
    b"Allows every entry, so the host runs exactly as it would alone.",
    b"Refuses every entry, so the host never trades.",
)

FILTER = document(
    id="demo_filter",
    construct={"id": "filter", "host": HOST, "params": {"scope": "time"}},
    objective={"id": "marginal_wf_sharpe", "params": {"min_delta": 0.0, "k_se": 0.5}},
)
"""A filter attached to the certified host, measured against what the host does alone."""


def compose_host(
    ws: Workspace, store: StateStore, source: bytes = REVERTING, *, sized: bool = False
) -> str:
    """Register the host's hypothesis, write a one-version host strategy and store its bytes.

    The hypothesis is registered because a composed host always has one: an attached
    construct's run reads the host's grain and its budget from it, and a host with none
    is refused.
    """
    rule = {"sizing": {"mode": "full_book", "budget": 10_000}, **BOOK} if sized else {}
    register(ws, store, write_hypothesis(ws, document(id=HOST, **rule), source))
    sha = store.put_blob(source)
    strategy = StrategyFile.model_validate(
        {
            "schema": 1,
            "id": HOST,
            "versions": [
                {
                    "version": 1,
                    "sleeve": {"hyp_id": HOST, "strategy_sha": sha},
                    "pins": {
                        "kanso_version": "0.1.0",
                        "nautilus_version": engine_version(),
                        "criteria_version": "0.1.0",
                        "plan_version": 1,
                        "snapshot_id": "s",
                        "venue_model": resolve_venue_model("XNAS", max_leverage=1.0),
                    },
                    "expectation": {
                        "objective_id": "wf_sharpe_net",
                        "value": 15.0,
                        "ci90": [10.0, 20.0],
                        "mdd_p95": 5.0,
                        "window": {"start": "2024-01-01", "end": "2024-01-31"},
                    },
                    "state": "composed",
                    "created_at": NOW,
                }
            ],
        }
    )
    path = ws.path("strategies", HOST, "strategy.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(strategy, path)
    return sha


def attached(ws: Workspace, store: StateStore, **changes: Any) -> str:
    """The filter hypothesis, classified onto the composed host."""
    return classify(ws, store, {**FILTER, **changes}, ALLOWING)


def test_a_host_that_states_cap_room_caps_the_sleeve_an_attached_card_runs(
    ws: Workspace, store: StateStore
) -> None:
    """The cap is read from the host's registered file as its budget is, and reaches the run
    beside it, so a filter's or an overlay's card runs the host as its own cards did."""
    compose_host(ws, store, SIZED_HOST, sized=True)
    hyp = hypothesis_of(ws, store, attached(ws, store))
    before = loop._setup(ws, store, hyp, version=1)
    rule = {"mode": "full_book", "budget": 10_000, "cap": "room"}
    register(ws, store, write_hypothesis(ws, document(id=HOST, sizing=rule, **BOOK), SIZED_HOST))
    after = loop._setup(ws, store, hyp, version=1)

    assert (before.sleeve_room, after.sleeve_room) == (False, True)
    assert before.measured_under != after.measured_under
    assert loop._request(after, b"", "s", budget_s=None, mem_cap_gb=None).sleeve_room is True


def test_an_overlay_s_own_cap_travels_in_its_parameters_and_caps_no_host(
    ws: Workspace, store: StateStore
) -> None:
    """An overlay's own `cap: room` reaches its parameters beside its budget, which is where
    its clips read it; the host's sleeve is capped by the host's file alone."""
    compose_host(ws, store, SIZED_HOST, sized=True)
    capped = {**OVERLAY, "sizing": {"mode": "full_book", "budget": 5_000, "cap": "room"}}
    for doc, own in (
        (OVERLAY, {"sizing_budget": 5_000.0}),
        (capped, {"sizing_budget": 5_000.0, "sizing_room": True}),
    ):
        hyp = hypothesis_of(ws, store, classify(ws, store, doc, NEUTRAL_OVERLAY))
        setup = loop._setup(ws, store, hyp, version=1)
        request = loop._request(setup, NEUTRAL_OVERLAY, "s", budget_s=None, mem_cap_gb=None)

        assert request.modifiers[-1][2] == own
        assert request.sleeve_room is False


def test_a_host_budget_re_registered_moves_the_reading_and_no_version(
    ws: Workspace, store: StateStore
) -> None:
    """An attached run sizes to its host's budget, read from the host as registered now.

    `_sleeve_budget` asks `hyp.registry.host_sizing`, which reads the host's registered
    `hypothesis.yaml`, and the number reaches every fill as `RunRequest.sleeve_budget`.
    Re-registering that file with another budget composes no host version, so
    `harness.host.version` says nothing about it: without the budget in the digest the
    same bytes would anchor a number they can no longer earn.
    """
    compose_host(ws, store, SIZED_HOST, sized=True)
    hyp_id = attached(ws, store)
    hyp = hypothesis_of(ws, store, hyp_id)

    before = loop._setup(ws, store, hyp, version=1)
    register(
        ws,
        store,
        write_hypothesis(
            ws,
            document(id=HOST, sizing={"mode": "full_book", "budget": 20_000}, **BOOK),
            SIZED_HOST,
        ),
    )
    after = loop._setup(ws, store, hyp, version=1)

    assert (before.sleeve_budget, after.sleeve_budget) == (10_000, 20_000)
    assert (before.sleeve_room, after.sleeve_room) == (False, False)
    assert before.harness.host is not None and after.harness.host is not None
    assert before.harness.host.version == after.harness.host.version == 1, (
        "the host was not composed again, so the version the card differences against stands"
    )
    assert before.measured_under != after.measured_under


def test_a_modifier_that_changes_nothing_scores_exactly_zero(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    hyp_id = attached(ws, store)

    run = loop.begin(ws, store, hyp_id)
    baseline = records.cards_of(store, hyp_id)[0]

    assert run.host_version == 1
    assert baseline.status == "keep"
    assert baseline.metric == 0.0, "the host with a neutral filter is the host"
    assert baseline.n_trades > 0, "the card is the host's run, not the modifier's"


def test_a_filter_that_refuses_every_entry_loses_what_the_host_earned(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    hyp_id = attached(ws, store)
    run = loop.begin(ws, store, hyp_id)

    (ws.root / run.dir / "strategy.py").write_bytes(BLOCKING)
    blocked = loop.card(ws, store, hyp_id, "refuse every entry")

    assert blocked.status == "discard"
    assert blocked.metric < 0.0
    assert blocked.n_trades == 0
    assert (ws.root / run.dir / "strategy.py").read_bytes() == ALLOWING
    # The card keeps the host-alone run it was differenced against beside its own: the
    # objective on the two is the card's number exactly, and the loss is the host's trades.
    measured = measured_as_scored(store, blocked)
    assert measured.objective.id == "marginal_wf_sharpe"
    assert measured.host is not None and measured.benchmark is None
    assert measured.run.trades == () and len(measured.host.trades) > 0
    neutral = measured_as_scored(store, records.cards_of(store, hyp_id)[0])
    assert neutral.host == measured.host, "every card of the run is differenced against one host"


def test_a_card_is_compared_with_the_best_paired_against_the_one_host_both_were_run_on(
    ws: Workspace, store: StateStore
) -> None:
    """The best's host-alone run comes back out of its stored measurement and equals the one
    the candidate was differenced against, so the host's part of both numbers cancels and the
    comparison is paired, as it is between any two cards of an absolute objective."""
    compose_host(ws, store)
    hyp_id = attached(ws, store)
    run = loop.begin(ws, store, hyp_id)
    (ws.root / run.dir / "strategy.py").write_bytes(BLOCKING)

    blocked = loop.card(ws, store, hyp_id, "refuse every entry")

    compared = [
        event.detail["keep"]
        for event in store.events(kind=loop.CARDED, subject=hyp_id)
        if "keep" in event.detail
    ]
    assert compared == [
        {
            "best": run.base_sha[:7],
            "difference": pytest.approx(blocked.metric),
            "se": pytest.approx(blocked.metric_se),
            "paired": True,
        }
    ], "the best is the neutral baseline, whose run is the host's own"


def test_the_host_run_is_computed_once_per_run_and_dropped_when_it_ends(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    hyp_id = attached(ws, store)
    run = loop.begin(ws, store, hyp_id)

    assert list(loop._HOST_RUNS[run.run_id]) == [f"{run.snapshot_id}:{HOST}@1"]
    with pytest.raises(loop.RedundantError):  # the same bytes: judged, then refused
        loop.card(ws, store, hyp_id, "the same neutral filter")
    assert len(loop._HOST_RUNS[run.run_id]) == 1

    loop.end(ws, store, hyp_id)
    assert run.run_id not in loop._HOST_RUNS


def test_a_host_that_cannot_run_leaves_nothing_to_measure_against(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store, RAISING)
    hyp_id = attached(ws, store)
    with pytest.raises(PreconditionError, match="did not run over the research window"):
        loop.begin(ws, store, hyp_id)


DECLARING_HOST = REVERTING.replace(
    b"class Config(KansoConfig):\n",
    b'class Config(KansoConfig):\n    bar_resolution: str | None = "5m"\n',
)
"""The host sleeve with a `Config` giving `bar_resolution` a default of its own: a version an
earlier kanso composed, before the refusal."""


def test_a_host_version_whose_config_gives_bar_resolution_a_default_is_refused_as_the_host_s(
    ws: Workspace, store: StateStore
) -> None:
    """The run under the construct is the host version's certified sleeve, so the refusal
    names the module the host's implementation holds those bytes in and gives the host's
    version remedy — its file holds the class — and the host-alone run carries both across the
    card's process boundary rather than reporting an exception. The construct's own file holds
    no such field."""
    assert DECLARING_HOST != REVERTING
    compose_host(ws, store, DECLARING_HOST)
    hyp_id = attached(ws, store)

    with pytest.raises(PreconditionError) as refused:
        loop.begin(ws, store, hyp_id)

    module = impl.module_name(impl.SLEEVE, HOST, DECLARING_HOST)
    assert f"host: {HOST} version 1 did not run over the research window" in (refused.value.message)
    assert f"{module}.py: {REFUSED}" in refused.value.message
    assert refused.value.remedy == version_remedy(HOST)


def test_a_host_whose_bytes_this_workspace_lost_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    hyp_id = attached(ws, store)
    store.connection.execute("DELETE FROM blobs WHERE sha = ?", (sha256(REVERTING).hexdigest(),))
    with pytest.raises(PreconditionError, match="holds no such bytes"):
        loop.begin(ws, store, hyp_id)


def test_a_host_this_workspace_never_composed_is_refused(ws: Workspace, store: StateStore) -> None:
    compose_host(ws, store)
    hyp_id = attached(ws, store)
    ws.path("strategies", HOST, "strategy.yaml").unlink()
    with pytest.raises(PreconditionError, match="is not a composed strategy"):
        loop.begin(ws, store, hyp_id)


def test_an_unclassified_hypothesis_has_no_construct_to_research_it_as(
    ws: Workspace, store: StateStore
) -> None:
    from kanso.schemas import Hypothesis

    from .conftest import DOCUMENT

    plain = Hypothesis.model_validate(
        {
            key: value
            for key, value in DOCUMENT.items()
            if key not in ("construct", "objective", "constraints")
        }
    )
    with pytest.raises(PreconditionError, match="is not classified"):
        loop._setup(ws, store, plain)


def test_a_sized_overlay_on_a_sized_host_runs_at_both_budgets(
    ws: Workspace, store: StateStore
) -> None:
    """The host sizes to its own rule and the overlay's budget travels in its parameters."""
    compose_host(ws, store, SIZED_HOST, sized=True)
    hyp_id = classify(ws, store, OVERLAY, NEUTRAL_OVERLAY)

    run = loop.begin(ws, store, hyp_id)
    baseline = records.cards_of(store, hyp_id)[0]

    assert run.host_version == 1
    assert baseline.metric == 0.0, "a neutral overlay is the host"
    assert baseline.n_trades > 0, "the host traded, sized by the harness"


def test_a_sized_host_the_rule_refuses_leaves_nothing_to_measure_against(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store, REVERTING, sized=True)
    hyp_id = classify(ws, store, OVERLAY, NEUTRAL_OVERLAY)

    with pytest.raises(PreconditionError, match="sizing refused size_argument"):
        loop.begin(ws, store, hyp_id)
