"""What a certificate composes into: the two shapes, the record it leaves, the refusals."""

from __future__ import annotations

import pytest

from kanso.env.envelope import engine_version
from kanso.errors import PreconditionError, ValidationError
from kanso.research import loop, scheduler
from kanso.schemas import Certificate, StrategyFile, load_yaml
from kanso.state import StateStore
from kanso.strategy import composition, files
from kanso.strategy.composition import compose
from kanso.workspace import Workspace
from tests.research.conftest import (
    BOOK,
    DOCUMENT,
    HYP_ID,
    NEUTRAL_OVERLAY,
    SIZED_HOST,
    classify,
    document,
    register,
    write_hypothesis,
)

from .conftest import (
    ALLOWING,
    FILTER_CONSTRUCT,
    FILTER_DOCUMENT,
    FILTER_ID,
    VARYING,
    a_certificate,
    certified_filter,
)


def test_a_sleeve_composes_a_new_strategy_at_version_one(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)

    assert version.version == 1
    assert version.state == "composed"
    assert version.sleeve.hyp_id == HYP_ID
    assert version.sleeve.strategy_sha == sleeve.strategy_sha
    assert version.attached == []
    held = files.require(ws, HYP_ID)
    assert held.id == HYP_ID
    assert [v.version for v in held.versions] == [1]


def test_the_version_pins_what_the_certificate_was_made_under(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)

    assert version.pins.nautilus_version == sleeve.nautilus_version
    assert version.pins.criteria_version == sleeve.criteria_version
    assert version.pins.plan_version == sleeve.plan_version
    assert version.pins.snapshot_id == sleeve.snapshot_id
    assert version.pins.venue_model == sleeve.venue_model


def test_composition_runs_nothing_and_writes_nothing_beside_the_strategy_file(
    ws: Workspace, store: StateStore, sleeve: Certificate, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The certificate is the measurement: no engine runs, no expectation is struck and no
    implementation directory is generated."""
    from kanso.nautilus import backtest

    def refusing(*_: object) -> None:
        raise AssertionError("composition ran the engine")

    monkeypatch.setattr(backtest, "run", refusing)

    version = compose(ws, store, HYP_ID)

    assert version.expectation is None
    assert sorted(p.name for p in files.strategy_dir(ws, HYP_ID).iterdir()) == [files.STRATEGY_FILE]


def test_an_attached_construct_composes_the_hosts_next_version(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    first = compose(ws, store, HYP_ID)
    attached = certified_filter(ws, store)

    second = compose(ws, store, FILTER_ID)

    assert second.version == 2
    assert second.sleeve == first.sleeve, "the sleeve is the host's, unchanged"
    assert [ref.hyp_id for ref in second.attached] == [FILTER_ID]
    assert second.attached[0].construct == "filter"
    assert second.attached[0].strategy_sha == attached.strategy_sha
    assert second.attached[0].params == {"scope": "time"}
    assert [v.version for v in files.require(ws, HYP_ID).versions] == [1, 2]
    assert files.read(ws, FILTER_ID) is None, "a filter is not a strategy of its own"


def test_a_sleeve_certified_again_wakes_the_hypotheses_attached_to_it(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    """An overlay registered against version 1 sits idle; the sleeve's version 2 is its cue."""
    assert compose(ws, store, HYP_ID).version == 1
    attached = classify(ws, store, FILTER_DOCUMENT, ALLOWING)
    assert scheduler.queued(store) == [], "registered, not queued: that is the operator's call"

    a_certificate(
        ws,
        store,
        HYP_ID,
        b"# a second, different sleeve\n" + VARYING,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
    )
    second = compose(ws, store, HYP_ID)

    assert second.version == 2
    assert [item.hyp_id for item in scheduler.queued(store)] == [attached]
    woke = store.events(kind=scheduler.HOST_COMPOSED, subject=attached)
    assert [event.detail for event in woke] == [{"host": HYP_ID, "version": 2}]
    # The host's next version, composed from an attached construct, keeps the sleeve the
    # others were measured against, and wakes none of them.
    scheduler.drop(store, attached)
    certified_filter(ws, store)
    assert compose(ws, store, FILTER_ID).version == 3
    assert scheduler.queued(store) == []
    assert len(store.events(kind=scheduler.HOST_COMPOSED)) == 1


def test_composing_the_same_sleeve_twice_returns_the_version_already_made(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    first = compose(ws, store, HYP_ID)

    again = compose(ws, store, HYP_ID)

    assert again == first
    assert len(files.require(ws, HYP_ID).versions) == 1

    certified_filter(ws, store)
    compose(ws, store, FILTER_ID)

    assert compose(ws, store, HYP_ID) == first, (
        "a version carrying a filter shares the sha; it is not the sleeve's"
    )
    assert [v.version for v in files.require(ws, HYP_ID).versions] == [1, 2]


def test_composing_the_same_attached_construct_twice_returns_the_version_already_made(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    certified_filter(ws, store)
    first = compose(ws, store, FILTER_ID)

    again = compose(ws, store, FILTER_ID)

    assert again == first
    assert [v.version for v in files.require(ws, HYP_ID).versions] == [1, 2]


def test_a_sleeve_certified_again_composes_version_two_of_its_strategy(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    first = compose(ws, store, HYP_ID)
    new = a_certificate(
        ws,
        store,
        HYP_ID,
        b"# a second, different sleeve\n" + VARYING,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
    )

    second = compose(ws, store, HYP_ID)

    assert (second.version, second.attached, second.config, second.state) == (2, [], {}, "composed")
    assert second.sleeve.strategy_sha == new.strategy_sha
    assert second.pins.snapshot_id == new.snapshot_id
    assert second.pins.criteria_version == new.criteria_version
    held = files.require(ws, HYP_ID)
    assert held.versions[0] == first
    assert [v.version for v in held.versions] == [1, 2]
    rows = store.connection.execute(
        "SELECT strategy_id, version, state, stage, capital FROM strategy_versions ORDER BY version"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (HYP_ID, 1, "composed", None, None),
        (HYP_ID, 2, "composed", None, None),
    ]
    assert len(store.events(kind=composition.COMPOSED, subject=HYP_ID)) == 2


def test_the_same_bytes_certified_again_return_their_version_whatever_its_position(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    first = compose(ws, store, HYP_ID)
    a_certificate(
        ws,
        store,
        HYP_ID,
        b"# other\n" + VARYING,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
    )
    assert compose(ws, store, HYP_ID).version == 2
    a_certificate(
        ws,
        store,
        HYP_ID,
        store.get_blob(first.sleeve.strategy_sha),
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        plan_version=2,
    )

    again = compose(ws, store, HYP_ID)

    assert (again.version, again.sleeve, again.pins) == (1, first.sleeve, first.pins)
    assert [v.version for v in files.require(ws, HYP_ID).versions] == [1, 2]
    assert len(store.events(kind=composition.COMPOSED, subject=HYP_ID)) == 2


def test_the_same_bytes_certified_under_another_engine_compose_a_new_version(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    first = compose(ws, store, HYP_ID)
    a_certificate(
        ws,
        store,
        HYP_ID,
        store.get_blob(first.sleeve.strategy_sha),
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        nautilus_version="9.9.9",
    )

    made = compose(ws, store, HYP_ID)

    assert (made.version, made.sleeve.strategy_sha) == (2, first.sleeve.strategy_sha)
    assert (made.pins.nautilus_version, first.pins.nautilus_version) == ("9.9.9", engine_version())

    certified_filter(ws, store)
    assert compose(ws, store, FILTER_ID).version == 3
    certified_filter(ws, store, nautilus_version="9.9.9")
    # The latest version already carries the filter, and a version attaches a hypothesis once.
    with pytest.raises(ValidationError, match="names a hypothesis twice"):
        compose(ws, store, FILTER_ID)


def test_a_sized_sleeve_composes_with_no_params_of_its_own(
    ws: Workspace, store: StateStore
) -> None:
    """The case 0.4.0 shipped without: composition refused every sized subject's budget. A
    sleeve's budget is its hypothesis's, so its version records none."""
    a_certificate(
        ws,
        store,
        "demo_sized",
        SIZED_HOST,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        doc=document(id="demo_sized", sizing={"mode": "full_book", "budget": 10_000}, **BOOK),
    )

    version = compose(ws, store, "demo_sized")

    assert (version.version, version.attached, version.config) == (1, [], {})


def test_a_sized_overlay_composes_with_its_budget_in_its_attached_ref(
    ws: Workspace, store: StateStore
) -> None:
    a_certificate(
        ws,
        store,
        "demo_sized",
        SIZED_HOST,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        doc=document(id="demo_sized", sizing={"mode": "full_book", "budget": 10_000}, **BOOK),
    )
    compose(ws, store, "demo_sized")
    overlay = {"id": "overlay", "host": "demo_sized"}
    a_certificate(
        ws,
        store,
        "demo_ins",
        NEUTRAL_OVERLAY,
        construct=overlay,
        objective_id="marginal_wf_sharpe",
        doc=document(
            id="demo_ins",
            construct=overlay,
            objective={"id": "marginal_wf_sharpe", "params": {"min_delta": 0.0, "k_se": 0.5}},
            sizing={"mode": "full_book", "budget": 5_000},
            **BOOK,
        ),
    )

    version = compose(ws, store, "demo_ins")

    assert version.version == 2
    assert version.attached[-1].params == {"sizing_budget": 5_000.0}


def test_a_construct_certified_against_an_earlier_sleeve_does_not_compose_onto_a_later_one(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    classify(ws, store, FILTER_DOCUMENT, ALLOWING)
    run = loop.begin(ws, store, FILTER_ID)
    assert run.host_version == 1
    a_certificate(
        ws,
        store,
        FILTER_ID,
        ALLOWING,
        construct=FILTER_CONSTRUCT,
        objective_id="marginal_wf_sharpe",
    )
    assert compose(ws, store, FILTER_ID).version == 2, "the host it measured is still the latest"

    a_certificate(
        ws,
        store,
        HYP_ID,
        b"# a second sleeve\n" + VARYING,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
    )
    assert compose(ws, store, HYP_ID).version == 3
    a_certificate(
        ws,
        store,
        FILTER_ID,
        ALLOWING,
        construct=FILTER_CONSTRUCT,
        objective_id="marginal_wf_sharpe",
        plan_version=2,
    )

    with pytest.raises(
        PreconditionError, match=f"{FILTER_ID} was certified against {HYP_ID}@1"
    ) as failure:
        compose(ws, store, FILTER_ID)

    assert "@3" in str(failure.value.remedy) and "--from-workspace" in str(failure.value.remedy)
    assert [v.version for v in files.require(ws, HYP_ID).versions] == [1, 2, 3]


def test_a_certificate_earned_under_another_scope_is_refused(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    same = store.get_blob(sleeve.strategy_sha)
    register(ws, store, write_hypothesis(ws, document(title="A better title"), same))
    assert compose(ws, store, HYP_ID).version == 1, "a title is not scope"

    register(
        ws,
        store,
        write_hypothesis(
            ws,
            document(
                sizing={"mode": "full_book", "budget": 5_000},
                capital=100_000,
                risk_limits=BOOK["risk_limits"],
            ),
            same,
        ),
    )
    a_certificate(
        ws,
        store,
        HYP_ID,
        same,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        nautilus_version="9.9.9",
    )

    with pytest.raises(PreconditionError, match="sizing changed from None") as failure:
        compose(ws, store, HYP_ID)

    assert f"hypotheses/{HYP_ID}/hypothesis.yaml" in str(failure.value.remedy)

    register(ws, store, write_hypothesis(ws, document(warmup={"sessions": 3}), same))

    with pytest.raises(PreconditionError, match="warmup changed from None"):
        compose(ws, store, HYP_ID)

    held = document(
        benchmark={"hold": "first_leg"},
        objective={"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 0.5}},
    )
    register(ws, store, write_hypothesis(ws, held, same))

    with pytest.raises(PreconditionError, match="objective changed from") as adopted:
        compose(ws, store, HYP_ID)

    assert "benchmark changed from None to {'hold': 'first_leg', 'leg': 'DEMO.XNAS'}" in (
        adopted.value.message
    )


def test_a_hypothesis_whose_certificates_all_failed_cannot_compose(
    ws: Workspace, store: StateStore
) -> None:
    a_certificate(
        ws,
        store,
        HYP_ID,
        VARYING,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        doc=DOCUMENT,
        verdict="fail",
    )

    with pytest.raises(PreconditionError, match="no passing certificate"):
        compose(ws, store, HYP_ID)


def test_an_attached_construct_naming_no_host_is_refused(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    a_certificate(
        ws,
        store,
        FILTER_ID,
        ALLOWING,
        construct={"id": "filter"},
        objective_id="marginal_wf_sharpe",
        doc=FILTER_DOCUMENT,
    )

    with pytest.raises(PreconditionError, match="names no host"):
        compose(ws, store, FILTER_ID)


def test_the_version_is_indexed_and_the_composition_is_an_event(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)

    rows = store.connection.execute(
        "SELECT strategy_id, version, state, stage, capital FROM strategy_versions"
    ).fetchall()
    assert [tuple(row) for row in rows] == [(HYP_ID, 1, "composed", None, None)]
    measured = store.connection.execute("SELECT expectation FROM strategy_versions").fetchone()
    assert measured[0] is None, "the column holds what an earlier kanso measured, and no more"
    assert store.connection.execute("SELECT strategy_id FROM strategies").fetchone()[0] == HYP_ID
    events = store.events(kind=composition.COMPOSED, subject=HYP_ID)
    assert len(events) == 1
    assert events[0].detail["version"] == 1
    assert events[0].detail["strategy_sha"] == version.sleeve.strategy_sha
    assert "objective" not in events[0].detail, "nothing was measured to name one"


def test_the_written_file_reads_back_as_the_version_it_was_written_from(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)

    reread = load_yaml(StrategyFile, files.strategy_file(ws, HYP_ID))

    assert reread.latest() == version


def test_a_strategy_this_workspace_never_composed_is_refused_and_listed_as_nothing(
    ws: Workspace, store: StateStore
) -> None:
    assert files.strategies(ws) == []
    assert files.read(ws, HYP_ID) is None
    with pytest.raises(PreconditionError, match="not a composed strategy"):
        files.require(ws, HYP_ID)


def test_every_composed_strategy_is_listed_in_id_order(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)

    assert [held.id for held in files.strategies(ws)] == [HYP_ID]


def test_an_attached_budget_travels_in_its_params(ws: Workspace, store: StateStore) -> None:
    from kanso.strategy.composition import _with_budget

    from .conftest import draft_hypothesis

    whole = {"max_position_pct": 100, "max_drawdown_pct": 40, "max_leverage": 1}
    sized = draft_hypothesis(
        ws,
        store,
        "demo_sized",
        capital=50_000,
        sizing={"mode": "full_book", "budget": 20_000},
        risk_limits=whole,
    )
    plain = draft_hypothesis(ws, store, "demo_plain", capital=80_000)

    assert _with_budget({"a": 1}, sized) == {"a": 1, "sizing_budget": 20_000.0}
    assert _with_budget(None, sized) == {"sizing_budget": 20_000.0}
    capped = sized.model_copy(
        update={"sizing": sized.sizing.model_copy(update={"cap": "room"})}  # type: ignore[union-attr]
    )
    assert _with_budget(None, capped) == {"sizing_budget": 20_000.0, "sizing_room": True}
    assert _with_budget(None, plain) is None
    assert _with_budget({"a": 1}, plain) == {"a": 1}


LEVERED = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Buys twice its capital on the first bar and holds it."""

    config_cls = Config

    def on_start(self) -> None:
        self.bought = False

    def on_bar(self, bar) -> None:
        if not self.bought:
            self.submit_entry(bar.bar_type.instrument_id, "BUY", notional=2 * self.capital)
            self.bought = True
'''

LEVERED_ID = "demo_levered"


def levered_certificate(ws: Workspace, store: StateStore) -> Certificate:
    """A passing certificate for a sleeve levered to its ceiling under a floor at that ceiling.

    Half the book is equity at the entry's price, so the period's low already falls through
    a 50% floor — one `hyp validate` admits at `max_leverage: 2` — at the first end. No plan
    held a card to the gate, so it certified.
    """
    return a_certificate(
        ws,
        store,
        LEVERED_ID,
        LEVERED,
        construct={"id": "sleeve"},
        objective_id="wf_sharpe_net",
        doc=document(
            id=LEVERED_ID,
            risk_limits={"max_position_pct": 200, "max_drawdown_pct": 100, "max_leverage": 2},
            book={"maintenance_pct": 50},
        ),
    )


def test_a_certificate_whose_book_would_breach_its_floor_still_composes(
    ws: Workspace, store: StateStore
) -> None:
    """Composition runs nothing, so a floor no plan held a card to is not judged again there."""
    made = levered_certificate(ws, store)

    version = compose(ws, store, LEVERED_ID)

    assert (version.version, version.sleeve.strategy_sha) == (1, made.strategy_sha)
    assert files.require(ws, LEVERED_ID).latest() == version


def test_a_refusal_with_no_remedy_offers_what_the_kind_does(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from kanso import strategy
    from kanso.certify.run import _compose
    from kanso.inbox import unread

    def refusing(*_: object) -> None:
        raise PreconditionError("nothing to compose")

    monkeypatch.setattr(strategy, "compose", refusing)
    _compose(ws, store, levered_certificate(ws, store))

    entry = unread(store)[-1]
    assert entry.actions == (f"kanso cert show {LEVERED_ID} · kanso strat compose {LEVERED_ID}")
