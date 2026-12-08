"""A sleeve book researched and certified as one subject, end to end on the synthetic saw-tooth.

Two sleeves are researched for real — a baseline card each, which keeps and kept its
measurement — and a book of them is registered, carded from their stored measurements without
a backtest, and certified: each member run again over both windows as its own certification
would run it, combined at the composition's weights, and judged by a plan that names only gates
that judge a book.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

import pytest
import yaml
from typer.testing import CliRunner

from kanso.certify import certificate
from kanso.certify.run import BOOK_CERTIFIED, certify
from kanso.cli.main import app
from kanso.errors import Exit, PreconditionError, ValidationError
from kanso.hyp import add as register
from kanso.hyp import set_status, validate
from kanso.research import book, loop, records, scheduler
from kanso.schemas import BookComposition
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.certify.test_run import REQUIRED_GATES, SEARCHED, TIMING_GATE, write_plan
from tests.research.conftest import (
    DOCUMENT,
    FLAT,
    READING,
    REVERTING,
    WEAK,
    classify,
    document,
    write_hypothesis,
)

FIRST, SECOND, BOOK = "demo_fast", "demo_slow", "demo_book"
EVIDENCE = (
    "# How this book's members were chosen\n\n"
    "The members were fixed before any member's research was read.\n"
)
EVIDENCE_SHA = "3e8db0fad0d4ca05749fb93de9af03678f0b52b8f139b6e9b08cc57d6db5403a"
"""What a book declares its choice by: one composition, fixed before any research was read."""
CLASSIFICATION = ("construct", "objective", "constraints")

BOOK_DOC: dict[str, Any] = {
    **{key: value for key, value in DOCUMENT.items() if key != "costs"},
    "id": BOOK,
    "title": "Demo: a book of the two saw-tooth sleeves",
    "thesis": "Two sleeves researched apart earn more together, at one capital.",
    "members": [FIRST, SECOND],
    "derived_from": [FIRST, SECOND],
    "construct": {"id": "sleeve_book", "params": {"weighting": "inverse_vol"}},
    "prior_trials": {"count": 1, "source": "evidence/book.md", "sha256": EVIDENCE_SHA},
}
"""A book of the two members, scored on their objective, with the integrity gate alone, its
members declared fixed before any member's research was read."""


def write_evidence(ws: Workspace) -> None:
    """The file a book's `prior_trials` cites as the basis of its choice."""
    ws.path("evidence").mkdir(exist_ok=True)
    ws.path("evidence", "book.md").write_text(EVIDENCE, encoding="utf-8")


def members(ws: Workspace, store: StateStore) -> None:
    """Two sleeves, each researched to a kept baseline that kept its measurement, and the
    evidence a book of them declares its choice by."""
    write_evidence(ws)
    for hyp_id, source in ((FIRST, REVERTING), (SECOND, WEAK)):
        classify(ws, store, document(id=hyp_id), source)
        run = loop.begin(ws, store, hyp_id)
        loop.end(ws, store, hyp_id)
        assert run.hyp_id == hyp_id


def registered_book(ws: Workspace, store: StateStore, **changes: Any) -> str:
    members(ws, store)
    return classify(ws, store, {**BOOK_DOC, **changes})


def test_a_book_card_is_struck_from_its_members_measurements_and_kept(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)

    made = book.card(ws, store, book_id)

    assert made.card.status == "keep", made.card.gate_results
    weights = made.composition.weights()
    assert set(weights) == {FIRST, SECOND}
    assert abs(sum(weights.values()) - 1.0) < 1e-12
    held = BookComposition.model_validate(made.composition.model_dump())
    assert book.composition_of(store, made.composition_sha) == held
    assert records.best_of(store, book_id)[0] == made.composition_sha
    assert made.trials >= 3, "the book's own card and every member card are draws of it"


def test_a_book_certifies_as_one_subject_and_composes_nothing(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    book.card(ws, store, book_id)
    write_plan(ws, book_id, gates=[*REQUIRED_GATES, TIMING_GATE, SEARCHED])

    made = certify(ws, store, book_id)

    ids = [gate.id for gate in made.gates]
    assert "deflated_sharpe" in ids
    deflated = next(gate for gate in made.gates if gate.id == "deflated_sharpe")
    assert deflated.skipped is None, deflated
    assert {"observed_mean", "null_mean", "null_p95", "p_adjusted"} <= set(deflated.evidence)
    searched = deflated.evidence["searches"]
    assert all(found["columns"] >= 1 for found in searched), "each best is a column of its own"
    events = (
        [event for event in store.events(kinds=[BOOK_CERTIFIED])] if made.verdict == "pass" else []
    )
    assert made.verdict == "fail" or events
    assert not ws.path("strategies", book_id).exists()


MOVED: list[dict[str, Any]] = [
    {
        "id": "param_plateau",
        "stage": "cert",
        "params": {"perturb_pct": 10.0, "keep_fraction": 0.0},
        "rationale": "each member's own parameters moved on the certification window",
    },
    {
        "id": "latency_stress",
        "stage": "cert",
        "params": {"mult_a": 2.0, "mult_b": 4.0, "keep_fraction": 0.0},
        "rationale": "every member re-run at a slower route",
    },
]
"""The two cert gates that run a book's members again over the certification window."""

ANTICIPATING = WEAK
QUIETER = WEAK.replace(b"5_000.0", b"4_000.0")
"""The one-step rule, and the same at a smaller notional. Behind a 10 ms route it fills a bar
after it decides, on the saw-tooth's trough and its peak, so a book of the two earns on both
windows under a latency `latency_stress` can move — where the reverting rule, filled a bar late,
buys and sells at one price."""


def test_a_passing_book_is_certified_and_composes_nothing(ws: Workspace, store: StateStore) -> None:
    write_evidence(ws)
    slowed = {**DOCUMENT["costs"], "latency_ms": 10}
    for hyp_id, source in ((FIRST, ANTICIPATING), (SECOND, QUIETER)):
        classify(ws, store, document(id=hyp_id, costs=slowed), source)
        loop.begin(ws, store, hyp_id)
        loop.end(ws, store, hyp_id)
    book_id = classify(ws, store, BOOK_DOC)
    made = book.card(ws, store, book_id)
    weights = made.composition.weights()
    assert weights[SECOND] > weights[FIRST], "the quieter member weighs more"
    write_plan(ws, book_id, gates=[*REQUIRED_GATES, TIMING_GATE, SEARCHED, *MOVED])

    certified = certify(ws, store, book_id)

    assert certified.verdict == "pass", [
        (gate.id, gate.passed, gate.skipped) for gate in certified.gates
    ]
    moved = {gate.id: gate for gate in certified.gates if gate.id in {g["id"] for g in MOVED}}
    assert all(gate.skipped is None for gate in moved.values()), moved
    assert moved["latency_stress"].evidence["n_backtests"] == 2, "every member re-run, twice"
    assert {found["field"] for found in moved["param_plateau"].evidence["perturbations"]} == {
        f"{FIRST}.notional",
        f"{SECOND}.notional",
    }
    assert certified.snapshot_id == made.composition.snapshot_id
    assert store.events(kind=BOOK_CERTIFIED)
    assert not ws.path("strategies", book_id).exists(), "a book composes no version"
    (status,) = store.connection.execute(
        "SELECT status FROM hypotheses WHERE hyp_id = ?", (book_id,)
    ).fetchone()
    assert status == "certified"
    beside = certificate.source_file(ws, book_id, certified.strategy_sha)
    assert BookComposition.model_validate(yaml.safe_load(beside.read_text())).weights() == weights
    composed = CliRunner().invoke(
        app, ["--workspace", str(ws.root), "strat", "compose", book_id, "--json"]
    )
    assert composed.exit_code == Exit.PRECONDITION, composed.stdout
    assert "composes no strategy version" in composed.stdout


def test_the_searches_count_unmeasured_draws_and_declared_grids_as_stand_ins(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    made = book.card(ws, store, book_id)
    unmeasured = records.cards_of(store, FIRST)[0]
    records.record_card(
        store,
        next(run for run in records.runs_of(store, FIRST)),
        unmeasured.model_copy(
            update={"strategy_sha": store.put_blob(b"# other\n"), "measured_sha": None}
        ),
    )

    found = {
        search.member: search
        for search in book.searches(store, made.composition, "wf_sharpe_net", made.run)
    }

    assert (found[FIRST].measured, found[FIRST].stand_ins) == (1, 1)
    assert (found[SECOND].measured, found[SECOND].stand_ins) == (1, 0)
    assert book.own_draws(store, book_id, [FIRST, SECOND]) == 1


@pytest.mark.parametrize(
    "moved",
    [
        {"capital": 2.0},
        {"currency": "EUR"},
        {"venue_model": {"currency": "USD", "costs": {"commission_bps": 9.0}}},
    ],
)
def test_a_trial_struck_under_another_reading_stands_in_rather_than_sits_on_the_grid(
    ws: Workspace, store: StateStore, moved: dict[str, Any]
) -> None:
    """A return per period is a number in currency: a trial at another capital, in another
    currency or charged under another schedule is another number on the same grid, so it is a
    stand-in, as `records.trial_folds` refuses it a row."""
    book_id = registered_book(ws, store)
    made = book.card(ws, store, book_id)
    kept = records.cards_of(store, SECOND)[0]
    found = records.measurement_of(store, kept)
    assert found is not None
    other = records.record_measurement(store, replace(found, run=replace(found.run, **moved)))
    records.record_card(
        store,
        next(run for run in records.runs_of(store, SECOND)),
        kept.model_copy(
            update={"strategy_sha": store.put_blob(b"# elsewhere\n"), "measured_sha": other}
        ),
    )

    searched = {
        search.member: search
        for search in book.searches(store, made.composition, "wf_sharpe_net", made.run)
    }

    assert (searched[SECOND].measured, searched[SECOND].stand_ins) == (1, 1)


def test_members_measured_unlike_are_refused_at_the_card(ws: Workspace, store: StateStore) -> None:
    book_id = registered_book(ws, store)
    (sha,) = store.connection.execute(
        "SELECT measured_sha FROM cards WHERE hyp_id = ? AND status = 'keep'", (SECOND,)
    ).fetchone()
    found = records._measurement(store, sha)
    moved = records.record_measurement(
        store, replace(found, run=replace(found.run, capital=found.run.capital * 2))
    )
    store.connection.execute("UPDATE cards SET measured_sha = ? WHERE hyp_id = ?", (moved, SECOND))

    with pytest.raises(PreconditionError, match="struck with another capital"):
        book.card(ws, store, book_id)


def test_a_book_is_no_lane_s_and_the_queue_refuses_it(ws: Workspace, store: StateStore) -> None:
    book_id = registered_book(ws, store)

    with pytest.raises(PreconditionError, match="runs no strategy.py of its own"):
        loop.begin(ws, store, book_id)
    with pytest.raises(PreconditionError, match="which no lane researches"):
        scheduler.enqueue(store, book_id)
    assert not any(ws.path("runs").rglob(book_id)) if ws.path("runs").exists() else True


def test_a_book_card_needs_a_classified_book(ws: Workspace, store: StateStore) -> None:
    members(ws, store)
    path = write_hypothesis(
        ws, {key: value for key, value in BOOK_DOC.items() if key not in CLASSIFICATION}
    )
    register(ws, store, path)

    with pytest.raises(PreconditionError, match="is draft"):
        book.card(ws, store, BOOK)
    set_status(store, FIRST, "classified")
    write_hypothesis(ws, {**BOOK_DOC, "members": [FIRST, "demo_nope"]})
    with pytest.raises(ValidationError, match="members: demo_nope is not a registered"):
        validate(ws, ws.path("hypotheses", BOOK, "hypothesis.yaml"))


def test_a_member_whose_best_was_carded_under_other_windows_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    """Validation reads the members' registered files; a best can sit under an older pin."""
    book_id = registered_book(ws, store)
    (run_id, pin) = store.connection.execute(
        "SELECT run_id, hypothesis_sha FROM runs WHERE hyp_id = ?", (SECOND,)
    ).fetchone()
    older = yaml.safe_load(store.get_blob(pin))
    older["windows"]["forward"]["start"] = "2024-03-04"
    moved = store.put_blob(yaml.safe_dump(older, sort_keys=False).encode("utf-8"))
    store.connection.execute("UPDATE runs SET hypothesis_sha = ? WHERE run_id = ?", (moved, run_id))

    with pytest.raises(PreconditionError, match="whose windows are not the book's"):
        book.card(ws, store, book_id)


def test_every_book_over_overlapping_members_is_a_draw_of_the_choice(
    ws: Workspace, store: StateStore
) -> None:
    """A second book over the same members is a second draw of one choice, whatever its file
    names: each adds the compositions it declares and every card of it beyond its first."""
    book_id = registered_book(ws, store)
    book.card(ws, store, book_id)
    assert book.own_draws(store, book_id, [FIRST, SECOND]) == 1
    other = classify(ws, store, {**BOOK_DOC, "id": "demo_book_two"})
    book.card(ws, store, other)

    assert book.own_draws(store, book_id, [FIRST, SECOND]) == 2
    assert book.own_draws(store, other, [FIRST, SECOND]) == 2


def test_a_composition_carded_twice_under_the_same_pins_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    book.card(ws, store, book_id)

    with pytest.raises(PreconditionError, match="already carded composition"):
        book.card(ws, store, book_id)


def test_members_joined_after_the_book_was_registered_are_refused_at_the_card(
    ws: Workspace, store: StateStore
) -> None:
    """One member per lineage is held at the card too: a sleeve registered since, derived from
    both members — or from the book, whose members' research chose it — joins them."""
    book_id = registered_book(ws, store)
    classify(ws, store, document(id="demo_drafted", derived_from=[book_id]), REVERTING)

    with pytest.raises(PreconditionError, match="are one lineage"):
        book.card(ws, store, book_id)


def test_members_struck_at_another_capital_than_the_book_s_are_refused(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    for hyp_id in (FIRST, SECOND):
        (sha,) = store.connection.execute(
            "SELECT measured_sha FROM cards WHERE hyp_id = ? AND status = 'keep'", (hyp_id,)
        ).fetchone()
        found = records._measurement(store, sha)
        moved = records.record_measurement(
            store, replace(found, run=replace(found.run, capital=found.run.capital * 2))
        )
        store.connection.execute(
            "UPDATE cards SET measured_sha = ? WHERE hyp_id = ?", (moved, hyp_id)
        )

    with pytest.raises(PreconditionError, match="and demo_book states"):
        book.card(ws, store, book_id)


def test_members_measured_under_two_criteria_versions_are_refused_and_one_is_recorded(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    made = book.card(ws, store, book_id)
    (version,) = {
        records._measurement(store, member.measured_sha).criteria_version
        for member in made.composition.members
    }
    assert made.composition.criteria_version == version
    (sha,) = store.connection.execute(
        "SELECT measured_sha FROM cards WHERE hyp_id = ? AND status = 'keep'", (SECOND,)
    ).fetchone()
    found = records._measurement(store, sha)
    older = records.record_measurement(store, replace(found, criteria_version="0.1.0+older"))
    store.connection.execute("UPDATE cards SET measured_sha = ? WHERE hyp_id = ?", (older, SECOND))

    with pytest.raises(PreconditionError, match="another criteria version"):
        book.card(ws, store, book_id)


def test_a_book_whose_members_universes_do_not_nest_is_refused() -> None:
    """Its certification window is read for its trades' prices through one member."""
    from tests.criteria.builders import make_hyp

    one = make_hyp(universe=["DEMO", "OTHER"])
    two = make_hyp(universe=["DEMO", "THIRD"])

    book._one_universe([("demo_one", one), ("demo_one_more", make_hyp(universe=["DEMO"]))])
    with pytest.raises(ValidationError, match="no member of the book holds every name"):
        book._one_universe([("demo_one", one), ("demo_two", two)])


def test_a_book_s_prices_are_read_through_the_member_holding_most_of_its_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Never a refusal after the window is read: a name no member holds fails `entry_timing`
    through its own unpriced verdict, with the certificate and the look recorded."""
    from types import SimpleNamespace

    from kanso.certify import run as cert_run

    read: list[str] = []
    monkeypatch.setattr(cert_run, "_session_prices", lambda member, keys: read.append(member.name))
    narrow = SimpleNamespace(name="narrow", hyp=SimpleNamespace(universe=["A"]))
    wide = SimpleNamespace(name="wide", hyp=SimpleNamespace(universe=["A", "B"]))
    subject = SimpleNamespace(members=((narrow, 0.5), (wide, 0.5)))

    cert_run._book_prices(subject, [("A", 0), ("B", 0), ("C", 0)])  # type: ignore[arg-type]

    assert read == ["wide"]


def test_a_book_re_pinned_onto_other_members_keeps_its_draws_over_the_ones_it_held(
    ws: Workspace, store: StateStore
) -> None:
    """A book's members are every member it has held: re-pinning the first book onto two other
    sleeves takes none of its draws away from a second book over the members it carded, nor
    its place in their lineage, where its certificates are looks; and a card the re-pinned book
    made before is priced over the members it holds, not the ones its file names now."""
    members(ws, store)
    for hyp_id, source in (("demo_third", REVERTING), ("demo_fourth", WEAK)):
        classify(ws, store, document(id=hyp_id), source)
        loop.begin(ws, store, hyp_id)
        loop.end(ws, store, hyp_id)
    first = classify(ws, store, BOOK_DOC)
    book.card(ws, store, first)
    second = classify(ws, store, {**BOOK_DOC, "id": "demo_book_two"})
    book.card(ws, store, second)
    before = book.own_draws(store, second, [FIRST, SECOND])

    classify(
        ws,
        store,
        {
            **BOOK_DOC,
            "members": ["demo_third", "demo_fourth"],
            "derived_from": ["demo_third", "demo_fourth"],
        },
    )

    assert before == 2
    assert book.own_draws(store, second, [FIRST, SECOND]) == before
    assert records.held_members(store, first) == ("demo_third", "demo_fourth", FIRST, SECOND)
    assert first in records.lineage(store, second), "its certificates at the window are looks"
    assert book.own_draws(store, first, [FIRST, SECOND]) == 2, "the card made before the re-pin"
    assert book.own_draws(store, first, ["demo_third", "demo_fourth"]) == 1


# --- what a book refuses, and where ---------------------------------------------


DRAFT_MEMBER = {key: value for key, value in DOCUMENT.items() if key not in CLASSIFICATION}


def book_file(ws: Workspace, **changes: Any) -> Any:
    """The book's file with these keys replaced, written where `hyp validate` reads it."""
    return write_hypothesis(ws, {**BOOK_DOC, **changes})


def test_a_book_naming_a_member_that_is_no_sleeve_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    members(ws, store)
    register(ws, store, write_hypothesis(ws, {**DRAFT_MEMBER, "id": "demo_draft"}))

    with pytest.raises(ValidationError, match="demo_draft is unclassified, and a sleeve_book"):
        validate(
            ws,
            book_file(ws, members=[FIRST, "demo_draft"], derived_from=[FIRST, "demo_draft"]),
        )


def test_a_book_scored_on_another_objective_than_its_members_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    members(ws, store)
    contribution = {
        "objective": {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
        "constraints": [
            {"id": "strategy_integrity"},
            {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.0}},
        ],
    }

    with pytest.raises(ValidationError, match="demo_fast is scored on wf_sharpe_net"):
        validate(ws, book_file(ws, **contribution))


def test_a_book_classified_with_no_members_is_refused(ws: Workspace, store: StateStore) -> None:
    members(ws, store)
    with pytest.raises(ValidationError, match="names none"):
        validate(ws, book_file(ws, members=None))


def test_a_book_in_a_workspace_with_no_store_names_no_registered_member(ws: Workspace) -> None:
    """A store that does not exist yet has registered nothing, and validation never makes one."""
    ws.path("state.db").unlink()
    write_evidence(ws)

    with pytest.raises(ValidationError, match="demo_fast is not a registered hypothesis"):
        validate(ws, book_file(ws, derived_from=[]))
    assert not ws.path("state.db").exists()


def test_a_member_whose_best_kept_no_measurement_is_refused_at_the_card(
    ws: Workspace, store: StateStore
) -> None:
    book_id = registered_book(ws, store)
    store.connection.execute("UPDATE cards SET measured_sha = NULL WHERE hyp_id = ?", (SECOND,))

    with pytest.raises(PreconditionError, match="kept no measurement"):
        book.card(ws, store, book_id)


@pytest.mark.parametrize(
    ("change", "said"),
    [
        ("objective", "was scored on wf_contribution_bps"),
        ("host", "measured against a host or a hold"),
    ],
)
def test_a_member_measured_otherwise_than_the_book_reads_it_is_refused_at_the_card(
    ws: Workspace, store: StateStore, change: str, said: str
) -> None:
    """A best whose stored measurement says it was scored on another objective, or beside a
    host, though its registered file passed validation."""
    book_id = registered_book(ws, store)
    (sha,) = store.connection.execute(
        "SELECT measured_sha FROM cards WHERE hyp_id = ? AND status = 'keep'", (SECOND,)
    ).fetchone()
    found = records._measurement(store, sha)
    moved = (
        replace(found, objective=found.objective.model_copy(update={"id": "wf_contribution_bps"}))
        if change == "objective"
        else replace(found, host=found.run)
    )
    store.connection.execute(
        "UPDATE cards SET measured_sha = ? WHERE hyp_id = ?",
        (records.record_measurement(store, moved), SECOND),
    )

    with pytest.raises(PreconditionError, match=said):
        book.card(ws, store, book_id)


def test_a_sleeve_is_no_book_to_card(ws: Workspace, store: StateStore) -> None:
    members(ws, store)
    with pytest.raises(PreconditionError, match="is not a classified sleeve_book"):
        book.card(ws, store, FIRST)


def test_a_member_whose_returns_do_not_vary_has_no_inverse_volatility_to_weight_by(
    ws: Workspace, store: StateStore
) -> None:
    write_evidence(ws)
    for hyp_id, source in ((FIRST, REVERTING), (SECOND, FLAT)):
        classify(ws, store, document(id=hyp_id), source)
        loop.begin(ws, store, hyp_id)
        loop.end(ws, store, hyp_id)
    book_id = classify(ws, store, BOOK_DOC)

    with pytest.raises(PreconditionError, match="demo_slow: its research returns do not vary"):
        book.card(ws, store, book_id)


def test_a_member_whose_bytes_this_kanso_refuses_fails_the_book_s_integrity(
    ws: Workspace, store: StateStore
) -> None:
    """A best kept under an older kanso whose rules let its bytes through is scanned again by
    this one: the book's card fails `strategy_integrity`, naming the member, and is no keep."""
    book_id = registered_book(ws, store)
    kept = records.cards_of(store, SECOND)[0]
    run = next(run for run in records.runs_of(store, SECOND))
    refused = store.put_blob(READING)
    records.record_card(store, run, kept.model_copy(update={"strategy_sha": refused}))
    store.connection.execute(
        "UPDATE hypotheses SET best_sha = ? WHERE hyp_id = ?", (refused, SECOND)
    )

    made = book.card(ws, store, book_id)

    assert made.card.status == "discard"
    (integrity,) = [gate for gate in made.card.gate_results if gate.id == "strategy_integrity"]
    assert not integrity.passed and SECOND in integrity.evidence["members"]


def test_a_measurement_that_cannot_be_read_stands_in(ws: Workspace, store: StateStore) -> None:
    book_id = registered_book(ws, store)
    made = book.card(ws, store, book_id)
    kept = records.cards_of(store, SECOND)[0]
    records.record_card(
        store,
        next(run for run in records.runs_of(store, SECOND)),
        kept.model_copy(
            update={
                "strategy_sha": store.put_blob(b"# unreadable\n"),
                "measured_sha": store.put_blob(b"not a measurement"),
            }
        ),
    )

    searched = {
        search.member: search
        for search in book.searches(store, made.composition, "wf_sharpe_net", made.run)
    }

    assert (searched[SECOND].measured, searched[SECOND].stand_ins) == (1, 1)


def test_a_book_has_no_host_to_run() -> None:
    from kanso.classify.constructs.sleeve_book import CONSTRUCT

    with pytest.raises(PreconditionError, match="attaches to nothing"):
        CONSTRUCT.host_run(cast(Any, None), "snapshot", lambda host: host)


def test_a_book_whose_members_snapshot_cannot_support_a_claim_names_the_member(
    ws: Workspace,
) -> None:
    """Certification reads a book's members' snapshots: the first that cannot support a claim
    is the book's, every reason naming the member."""
    from types import SimpleNamespace

    from kanso.certify import run as cert_run
    from kanso.data import snapshot as snapshots
    from tests.certify.test_run import a_manifest, snapshot_id

    good = snapshot_id(ws)
    a_manifest(ws, publication="unknown")
    snapshots.freeze(ws)
    bad = snapshot_id(ws)
    subject = SimpleNamespace(
        book=True,
        members=(
            (SimpleNamespace(snapshot_id=good, hyp=SimpleNamespace(id=FIRST)), 0.5),
            (SimpleNamespace(snapshot_id=bad, hyp=SimpleNamespace(id=SECOND)), 0.5),
        ),
    )

    held, reasons = cert_run._admissibility(ws, cast(Any, subject))

    assert held.snapshot_id == bad
    assert reasons and all(reason.startswith(f"{SECOND}: ") for reason in reasons)


def test_parity_on_a_book_none_of_whose_members_was_compared_judges_nothing() -> None:
    from kanso.certify import run as cert_run
    from kanso.criteria import gates as registry
    from tests.criteria.builders import build_run, context

    result = cert_run._book_parity(
        registry()["parity_replay"],
        context(build_run((1.0, 2.0)), params={"ts_ns": 0}),
        [(FIRST, None), (SECOND, None)],
    )

    assert result.passed and result.skipped is not None
    assert result.skipped.startswith("no member's two code paths were compared")


def test_a_composition_whose_member_card_is_gone_is_refused_before_anything_runs(
    ws: Workspace, store: StateStore
) -> None:
    """A composition names each member's card by its run and its bytes; one the store no longer
    holds — pruned, say — cannot be run again as that member's own certification would run it."""
    book_id = registered_book(ws, store)
    book.card(ws, store, book_id)
    write_plan(ws, book_id, gates=[*REQUIRED_GATES, TIMING_GATE, SEARCHED])
    store.connection.execute(
        "UPDATE cards SET strategy_sha = ? WHERE hyp_id = ?",
        (store.put_blob(b"# moved\n"), SECOND),
    )

    with pytest.raises(PreconditionError, match=f"{SECOND} has no card of"):
        certify(ws, store, book_id)
