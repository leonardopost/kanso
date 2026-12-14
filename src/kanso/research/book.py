"""A sleeve book's research: which sleeves it may hold, its card, and the searches behind it.

A sleeve book (`docs/constructs.md`, `sleeve_book`) is a hypothesis whose subject is a
fixed-weight book of other hypotheses' research bests. Three things about it are decided here,
and each reads only what the store already holds.

**What a book may hold** (`check`) is decided where the file is judged, by `kanso hyp
validate` and `kanso hyp add`, and every refusal is a `ValidationError` with the remedy: two or
more registered sleeves, one per lineage — two members joined by `derived_from`, either way and
through any hypothesis that is not a book, are one search seen twice — with `derived_from`
naming every member and every hypothesis of each member's lineage, so every count of trials is
read over every card and every declared grid of every search the book was chosen from
(`kanso.research.records.family`). The members' registered files and the book's agree on the
windows, the capital, the horizon and the resolution; the book's universe and data are the
union of theirs; its objective, once there is one, is theirs and a period-return objective;
and it states none of the keys that configure how a strategy runs, since a book runs nothing.

**A card of a book** (`card`) runs no backtest. Each member's best — the newest keep of the bytes
its hypothesis holds as best — kept the measurement it was scored from, and the book's research
run is those measurements' runs combined at weights the book's rule strikes from them
(`kanso.criteria.book`). The weights and the members' pinned bytes are the book's
composition (`kanso.schemas.BookComposition`), whose sha is the card's `strategy_sha`, so
certification reads them and never strikes them again. The card is judged by the book's
constraints as any card is — `strategy_integrity` scanning every member's bytes under this
kanso's rules — scored by the objective, written as the only card of a run closed as it is
written, and kept when every constraint passes, which moves the best as any keep does. Every
card of a book is a draw of it.

**The searches behind a book** (`searches`) are what its selection null resamples: for each
member, every card of its lineage that ran and acted, as a column where its measurement was
scored under the book's objective over the book's window and period ends, and as a stand-in
draw where it was not — beside the settings the lineage declares tried outside kanso, which
were never measured here.
"""

from __future__ import annotations

import json
import uuid
import zlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Final, cast

import numpy as np

from kanso.criteria import GateContext, criteria_version, gates
from kanso.criteria import catalogue as toolbox
from kanso.criteria.book import Search, combine, strike
from kanso.criteria.context import verdict
from kanso.criteria.integrity import scan
from kanso.criteria.run import CardRun
from kanso.errors import KansoError, PreconditionError, ValidationError
from kanso.research import records
from kanso.research.lanes import DEFAULT_LANE
from kanso.schemas import (
    BookComposition,
    BookMember,
    Card,
    GateResult,
    Hypothesis,
    RunRecord,
    VenueModel,
    dump_yaml,
    parse_yaml,
)

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "BOOK",
    "CARDED",
    "PERIOD_OBJECTIVES",
    "Carded",
    "Member",
    "card",
    "check",
    "composition_of",
    "is_book",
    "judges_books",
    "lineage",
    "members_of",
    "own_draws",
    "searches",
]

BOOK: Final = "sleeve_book"
"""The construct a hypothesis that names `members` is, and the only one that names them."""

WEIGHTING: Final = "weighting"

PERIOD_OBJECTIVES: Final = ("wf_contribution_bps", "wf_sharpe_net")
"""What a book may be scored on: the per-period objectives its selection null is struck in."""

RUNS_NOTHING: Final = (
    "costs",
    "sizing",
    "book",
    "period_target",
    "warmup",
    "benchmark",
    "depth",
    "session_scope",
    "bar_resolution",
)
"""The keys that configure how a strategy runs, none of which a book states: it runs nothing,
and each member runs under its own registered file."""

CARDED: Final = "book_carded"
"""The event a book card records, naming its composition and its members' weights."""

INTEGRITY: Final = "strategy_integrity"
CARD_BUDGET_S: Final = 60.0
"""What a book run records as its card budget: the floor every run's is struck at. A book
card runs no backtest, so there is nothing to measure one from."""


def is_book(hyp: Hypothesis) -> bool:
    """Whether `hyp` is a sleeve book: it names members, or is classified as one."""
    return hyp.members is not None or (hyp.construct is not None and hyp.construct.id == BOOK)


def judges_books(gate_id: str) -> bool:
    """Whether a gate's library file declares that it judges a sleeve book."""
    item = toolbox().get(gate_id)
    return item is not None and bool(item.books)


# --- what a book may hold -----------------------------------------------------


def check(ws: Workspace, hyp: Hypothesis) -> None:
    """Refuse a book that may not hold what it names, or a file that names members and is not
    a book; nothing for a hypothesis that is neither."""
    if not is_book(hyp):
        return
    construct = hyp.construct
    if hyp.members is None:
        raise ValidationError(
            f"members: {hyp.id} is classified {BOOK}, which holds the sleeves its members key "
            "names, and names none",
            remedy="name two or more registered sleeves under members, or classify it again",
        )
    if construct is not None and construct.id != BOOK:
        raise ValidationError(
            f"construct.id: {hyp.id} names members, which only a {BOOK} holds, and is "
            f"classified {construct.id!r}",
            remedy=f"classify it {BOOK}, or drop members",
        )
    stated = [key for key in RUNS_NOTHING if getattr(hyp, key) is not None]
    if stated:
        raise ValidationError(
            f"{stated[0]}: a {BOOK} runs no strategy of its own, so it states none of "
            f"{', '.join(RUNS_NOTHING)}; each member runs under its own registered file",
            remedy=f"drop {', '.join(stated)} from the file",
        )
    if hyp.prior_trials is None:
        raise ValidationError(
            f"prior_trials: a {BOOK} declares the choice it was made by — how many "
            "compositions, member sets with their weighting, this one was chosen among, this one "
            "included, and the evidence of how its members were chosen — since a choice made "
            "after their research was read is a search the null does not hold",
            remedy="state prior_trials: {count: N, source: evidence/<file>, sha256: <digest>}; "
            "count 1 with evidence that the members were fixed before any member's research "
            "was read",
        )
    if construct is not None and (construct.params or {}).get(WEIGHTING) is None:
        raise ValidationError(
            f"construct.params.{WEIGHTING}: a {BOOK} is weighted by a rule chosen before it "
            "is measured, and none is chosen",
            remedy=f"set construct.params.{WEIGHTING} to inverse_vol or equal",
        )
    if hyp.objective is not None and hyp.objective.id not in PERIOD_OBJECTIVES:
        raise ValidationError(
            f"objective.id: a {BOOK} is scored on {' or '.join(PERIOD_OBJECTIVES)}, the "
            f"per-period objectives its selection null is struck in, not {hyp.objective.id}",
            remedy="name one of them, the one its members are scored on",
        )
    refused = [
        ref.id
        for ref in (*(hyp.required_constraints or ()), *(hyp.constraints or ()))
        if not judges_books(ref.id)
    ]
    if refused:
        raise ValidationError(
            f"constraints.{refused[0]}: its library file does not declare that it judges a "
            f"{BOOK}, so no card of one is held to it",
            remedy="name only card gates whose library file declares books: true",
        )
    _check_members(ws, hyp, hyp.members)


def _check_members(ws: Workspace, hyp: Hypothesis, members: Sequence[str]) -> None:
    """Every member a registered sleeve, one per lineage, its lineage named, its facts the
    book's."""
    from kanso.hyp.validate import STATE_DB
    from kanso.state import StateStore

    path = ws.path(STATE_DB)
    if not path.is_file():
        raise ValidationError(
            f"members: {members[0]} is not a registered hypothesis of this workspace",
            remedy="register each member with `kanso hyp add` first",
        )
    with StateStore(path) as store:
        held = {member: _registered(store, member) for member in members}
        missing = [member for member, found in held.items() if found is None]
        if missing:
            raise ValidationError(
                f"members: {', '.join(missing)} is not a registered hypothesis of this workspace",
                remedy="register each member with `kanso hyp add` first",
            )
        files = cast("dict[str, Hypothesis]", held)
        for member, found in files.items():
            if found.construct is None or found.construct.id != "sleeve":
                kind = "unclassified" if found.construct is None else found.construct.id
                raise ValidationError(
                    f"members: {member} is {kind}, and a {BOOK} holds sleeves",
                    remedy=f"classify {member} as a sleeve, or leave it out",
                )
        graph = _graph(store, exclude=hyp.id)
        lines = {member: lineage(store, member, graph) for member in members}
    _one_per_lineage(members, lines)
    named = set(hyp.derived_from)
    unnamed = [one for line in lines.values() for one in line if one not in named]
    if unnamed:
        raise ValidationError(
            f"derived_from: a {BOOK} is priced over every search it was chosen from, and "
            f"names none of {', '.join(dict.fromkeys(unnamed))}, which its members' lineages hold",
            remedy=f"add {', '.join(dict.fromkeys(unnamed))} to derived_from",
        )
    _check_facts(ws, hyp, files)


def _check_facts(ws: Workspace, hyp: Hypothesis, files: Mapping[str, Hypothesis]) -> None:
    """The members' registered files and the book's agree on what both are read under."""
    default = ws.config.research.capital
    universe: set[str] = set()
    data: set[str] = set()
    for member, found in files.items():
        for name, mine, theirs in (
            ("windows", hyp.windows, found.windows),
            ("capital", hyp.capital or default, found.capital or default),
            ("horizon", hyp.horizon, found.horizon),
            ("resolution", hyp.resolution, found.resolution),
        ):
            if mine != theirs:
                raise ValidationError(
                    f"{name}: {member} is registered with another {name} than the book "
                    "states, and a book's members are read under its own",
                    remedy=f"state {member}'s {name} in the book, or leave {member} out",
                )
        if (
            hyp.objective is not None
            and found.objective is not None
            and found.objective.id != hyp.objective.id
        ):
            raise ValidationError(
                f"objective.id: {member} is scored on {found.objective.id}, and the book on "
                f"{hyp.objective.id}; a book is priced from its members' trials, which are "
                "numbers in their objective's units",
                remedy=f"score the book on {found.objective.id}, or leave {member} out",
            )
        universe.update(found.universe)
        data.update(found.data_requirements)
    _one_universe(files.items())
    unions: tuple[tuple[str, set[str], set[str]], ...] = (
        ("universe", set(hyp.universe), universe),
        ("data_requirements", set(hyp.data_requirements), data),
    )
    for name, stated_set, union in unions:
        if stated_set != union:
            raise ValidationError(
                f"{name}: a {BOOK}'s {name} is the union of its members', which is "
                f"{', '.join(sorted(union))}",
                remedy=f"set {name} to {', '.join(sorted(union))}",
            )


def _one_universe(
    members: Iterable[tuple[str, Hypothesis]], error: type[KansoError] = ValidationError
) -> None:
    """Refuse a book no one of whose members' universes holds every member's names: the
    certification window's prices a book's `entry_timing` moves its trades through are read in
    one pass of one member's window, and a book that could trade a name no member reads there
    would fail that gate for want of its prices rather than for its timing."""
    files = list(members)
    every = {name for _, found in files for name in found.universe}
    if not any(every <= set(found.universe) for _, found in files):
        raise error(
            f"universe: no member of the book holds every name its members trade "
            f"({', '.join(sorted(every))}), and a book's certification window is read for its "
            "trades' prices through one member",
            remedy="hold members whose universes nest, one of them holding every name",
        )


def _registered(store: StateStore, hyp_id: str) -> Hypothesis | None:
    """The file a hypothesis is registered under, or `None` for one that is not."""
    row = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    if row is None or row["hypothesis_sha"] is None or not store.has_blob(str(row[0])):
        return None
    return parse_yaml(
        Hypothesis, store.get_blob(str(row["hypothesis_sha"])).decode("utf-8"), f"{hyp_id} pin"
    )


def _graph(store: StateStore, *, exclude: str | None = None) -> dict[str, set[str]]:
    """The `derived_from` graph among registered hypotheses, with every book — and `exclude`,
    the book being judged — left out: a book joins its members to each other and is no search
    of its own. A hypothesis that derives from a book was chosen by its members' research, so
    it is joined to each of them instead: a sleeve drafted from a book is in every member's
    lineage, and joins them, as one that names two members in `derived_from` does."""
    linked = records.links(store)
    books = {
        hyp_id: members
        for hyp_id in linked
        if (members := _book_members(store, hyp_id)) is not None or hyp_id == exclude
    }
    graph = {
        hyp_id: {other for other in others if other not in books}
        for hyp_id, others in linked.items()
        if hyp_id not in books
    }
    for book_id, members in books.items():
        for child in linked.get(book_id, ()):
            if child in books or book_id not in records._derived_from(store, _pin_of(store, child)):
                continue
            for member in members or ():
                if member in graph:
                    graph[child].add(member)
                    graph[member].add(child)
    return graph


def _pin_of(store: StateStore, hyp_id: str) -> object:
    row = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return None if row is None else row[0]


def _book_members(store: StateStore, hyp_id: str) -> list[str] | None:
    """Every member a registered hypothesis has held as a book — its file's and every carded
    composition's (`records.held_members`) — or `None` for one that never was one."""
    held = records.held_members(store, hyp_id)
    return list(held) if held else None


def _one_per_lineage(members: Sequence[str], lines: Mapping[str, Sequence[str]]) -> None:
    """Refuse two members of one lineage, naming them."""
    for member, line in lines.items():
        shared = [other for other in members if other != member and other in line]
        if shared:
            raise ValidationError(
                f"members: {member} and {shared[0]} are one lineage, joined by derived_from, "
                "and a book holds one member per lineage: two of one search are one sleeve "
                "seen twice",
                remedy=f"keep one of {member} and {shared[0]}",
            )


def lineage(
    store: StateStore, member: str, graph: Mapping[str, set[str]] | None = None
) -> tuple[str, ...]:
    """The member and every registered hypothesis joined to it by `derived_from`, either way,
    through none that is a book: the search the member was chosen from."""
    return records.lineage(store, member, _graph(store) if graph is None else graph)


# --- a card of a book ---------------------------------------------------------


@dataclass(frozen=True)
class Member:
    """One member's best as a book card reads it: the card, its run and what it measured."""

    hyp_id: str
    card: Card
    run: RunRecord
    hypothesis: Hypothesis
    measured: records.Measurement
    source: bytes

    @property
    def sleeve(self) -> CardRun:
        """The run the member's best measured: a sleeve's, which trades, since a book holds
        sleeves alone (`_check_members`)."""
        assert isinstance(self.measured.run, CardRun)  # noqa: S101 - a sleeve's card trades
        return self.measured.run


@dataclass(frozen=True)
class Carded:
    """What one book card wrote: the card, its composition and the run it scored."""

    card: Card
    composition: BookComposition
    composition_sha: str
    run: CardRun
    trials: int
    prior_trials: int


def members_of(store: StateStore, book: Hypothesis) -> tuple[Member, ...]:
    """Each member's best, by id, refused where a book cannot read it."""
    found: list[Member] = []
    for hyp_id in sorted(book.members or ()):
        best, _ = records.best_of(store, hyp_id)
        if best is None:
            raise PreconditionError(
                f"members: {hyp_id} has no best card, so the book has nothing of it to hold",
                remedy=f"research it with `kanso research begin {hyp_id}` until a card keeps",
            )
        row = store.connection.execute(
            "SELECT * FROM cards WHERE hyp_id = ? AND strategy_sha = ? AND status = 'keep'"
            " ORDER BY card_id DESC LIMIT 1",
            (hyp_id, best),
        ).fetchone()
        if row is None or row["measured_sha"] is None:
            raise PreconditionError(
                f"members: {hyp_id}'s best {best[:7]} kept no measurement, so the book cannot "
                "be struck from it",
                remedy=f"research {hyp_id} again under this kanso, which keeps one with every card",
            )
        card = records._card(row)
        run = next(one for one in records.runs_of(store, hyp_id) if one.run_id == card.run_id)
        hypothesis = parse_yaml(
            Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), f"{hyp_id} pin"
        )
        measured = records.measurement_of(store, card)
        assert measured is not None  # noqa: S101 - its sha was read above
        found.append(
            Member(hyp_id, card, run, hypothesis, measured, store.get_blob(card.strategy_sha))
        )
    _refuse_unlike(book, found)
    return tuple(found)


def _refuse_unlike(book: Hypothesis, members: Sequence[Member]) -> None:
    """Refuse members whose measurements a book cannot combine period by period."""
    objective = cast("Any", book.objective).id
    first = members[0]
    _one_universe(((m.hyp_id, m.hypothesis) for m in members), PreconditionError)
    for member in members:
        run = member.sleeve
        if member.measured.objective.id != objective:
            raise PreconditionError(
                f"members: {member.hyp_id}'s best was scored on {member.measured.objective.id}, "
                f"and the book on {objective}",
                remedy=f"research {member.hyp_id} under {objective}, or leave it out",
            )
        if member.hypothesis.windows != book.windows:
            raise PreconditionError(
                f"members: {member.hyp_id}'s best was carded under a file whose windows are not "
                "the book's, and a book's members are run over the book's own windows",
                remedy=f"research {member.hyp_id} under its registered file, whose windows are "
                "the book's, until a card keeps",
            )
        if member.measured.host is not None or member.measured.benchmark is not None:
            raise PreconditionError(
                f"members: {member.hyp_id}'s best was measured against a host or a hold, and a "
                "book holds sleeves measured on their own",
                remedy=f"leave {member.hyp_id} out",
            )
        theirs = first.sleeve
        for name, mine, other in (
            ("window", run.window, theirs.window),
            ("capital", run.capital, theirs.capital),
            ("currency", run.currency, theirs.currency),
            ("folds", member.measured.folds, first.measured.folds),
            ("criteria version", member.measured.criteria_version, first.measured.criteria_version),
            ("period", run.period, theirs.period),
            ("period ends", run.period_ends_ns, theirs.period_ends_ns),
            ("venue model", member.card.venue_model, first.card.venue_model),
        ):
            if mine != other:
                raise PreconditionError(
                    f"members: {member.hyp_id}'s best was struck with another {name} than "
                    f"{first.hyp_id}'s, and a book combines its members period by period under "
                    "one venue model",
                    remedy=f"research {member.hyp_id} and {first.hyp_id} alike, or leave one out",
                )


def composition_of(store: StateStore, sha: str) -> BookComposition:
    """The composition a book card's `strategy_sha` names."""
    return parse_yaml(
        BookComposition, store.get_blob(sha).decode("utf-8"), f"composition {sha[:7]}"
    )


def card(ws: Workspace, store: StateStore, book_id: str) -> Carded:
    """Strike, judge, score and record one card of a book from its members' bests."""
    from kanso.hyp import hypothesis_dir, set_status, show
    from kanso.hyp.registry import RESEARCHING, Registration
    from kanso.research.results import write_results

    registration = cast("Registration", show(ws, store, book_id))
    if registration.status not in {"classified", "researching", "candidate", "certified"}:
        raise PreconditionError(
            f"{book_id} is {registration.status}, and a book is carded once it is classified "
            "and while it is not over",
            remedy=f"classify it with `kanso classify {book_id}`",
        )
    pin = cast("str", registration.hypothesis_sha)
    book = parse_yaml(Hypothesis, store.get_blob(pin).decode("utf-8"), f"{book_id} pin")
    if not is_book(book) or book.construct is None or book.objective is None:
        raise PreconditionError(
            f"{book_id} is not a classified {BOOK}, so there is no book to card",
            remedy=f"name its members and classify it with `kanso classify {book_id}`",
        )
    members = members_of(store, book)
    graph = _graph(store, exclude=book_id)
    try:
        _one_per_lineage(
            [m.hyp_id for m in members],
            {m.hyp_id: lineage(store, m.hyp_id, graph) for m in members},
        )
    except ValidationError as joined:
        raise PreconditionError(
            f"{joined.message}; a hypothesis registered since the book joined them",
            remedy=f"keep one of them in {book_id}'s members and `kanso hyp add` it again",
        ) from None
    stated = book.capital or ws.config.research.capital
    if members[0].sleeve.capital != stated:
        raise PreconditionError(
            f"members: their bests were struck at a capital of "
            f"{members[0].sleeve.capital:,.2f}, and {book_id} states {stated:,.2f}; a book "
            "holds its members at its own capital",
            remedy=f"state the members' capital in {book_id}, or research them at the book's",
        )
    weighting = str((book.construct.params or {})[WEIGHTING])
    try:
        weights = strike(weighting, {m.hyp_id: m.sleeve.returns for m in members})
    except ValidationError as exc:
        raise PreconditionError(exc.message, remedy="leave that member out") from None
    capital = members[0].sleeve.capital
    composition = BookComposition(
        book=book_id,
        weighting=cast("Any", weighting),
        capital=capital,
        criteria_version=members[0].measured.criteria_version,
        members=[
            BookMember(
                hyp_id=m.hyp_id,
                strategy_sha=m.card.strategy_sha,
                hypothesis_sha=m.run.hypothesis_sha,
                run_id=m.run.run_id,
                snapshot_id=m.run.snapshot_id,
                measured_sha=cast("str", m.card.measured_sha),
                weight=weights[m.hyp_id],
            )
            for m in members
        ],
    )
    source = dump_yaml(composition).encode("utf-8")
    _refuse_repeat(store, book_id, sha256(source).hexdigest(), pin)
    combined = combine([(weights[m.hyp_id], m.sleeve) for m in members])
    prior = records.prior_trials(store, book_id)
    trials = records.candidates(store, book_id) + 1 + prior
    venue_model = members[0].card.venue_model
    assert venue_model is not None  # a book's members are sleeves, and every sleeve card trades
    with store.transaction():
        sha = store.put_blob(source)
        run = RunRecord(
            run_id=uuid.uuid4().hex,
            hyp_id=book_id,
            tag=records.next_tag(store, book_id, date.today()),
            lane=DEFAULT_LANE,
            dir=str(hypothesis_dir(ws, book_id).relative_to(ws.root)),
            base_sha=sha,
            hypothesis_sha=pin,
            program_sha=store.put_blob(b""),  # records.NO_PROGRAM: how a book's run is told
            snapshot_id=composition.snapshot_id,
            criteria_version=criteria_version(),
            card_budget_s=CARD_BUDGET_S,
            baseline_wall_s=0.0,
            baseline_peak_mem_gb=0.0,
            started_at=records.now(),
        )
        records.insert(store, run)
        results = [
            _integrity(members),
            *_constraints(book, combined, sha, trials, prior, ws.config.research.folds),
        ]
        measured = records.Measurement(
            book.objective,
            ws.config.research.folds,
            combined,
            criteria_version=criteria_version(),
        )
        metric, se = measured.compute()
        passed = all(result.passed for result in results)
        made = Card(
            run_id=run.run_id,
            lane=run.lane,
            strategy_sha=sha,
            metric=metric,
            metric_se=se,
            n_trials=records.n_trials(store, book_id) + 1,
            n_trades=len(combined.trades),
            wall_s=0.0,
            peak_mem_gb=0.0,
            status="keep" if passed else "discard",
            desc=f"{weighting} book of {len(members)}",
            gate_results=results,
            venue_model=VenueModel.model_validate(venue_model.model_dump()),
            created_at=records.now(),
            measured_sha=records.record_measurement(store, measured),
        )
        records.record_card(store, run, made)
        if passed:
            records.set_best(store, run, sha, metric)
        records.close(store, run)
        if registration.status == "classified":
            set_status(store, book_id, RESEARCHING)
        store.event(
            CARDED,
            book_id,
            {
                "sha": sha[:7],
                "status": made.status,
                "metric": metric,
                "weighting": weighting,
                "weights": composition.weights(),
            },
        )
    write_results(ws, store, book_id)
    return Carded(made, composition, sha, combined, trials, prior)


def _refuse_repeat(store: StateStore, book_id: str, sha: str, pin: str) -> None:
    """Refuse a card of a composition this book already carded under the same pins — its own
    file and this kanso's criteria — which would be the same draw recorded twice."""
    row = store.connection.execute(
        "SELECT cards.card_id FROM cards JOIN runs USING (run_id) WHERE cards.hyp_id = ?"
        " AND cards.strategy_sha = ? AND runs.hypothesis_sha = ? AND runs.criteria_version = ?",
        (book_id, sha, pin, criteria_version()),
    ).fetchone()
    if row is not None:
        raise PreconditionError(
            f"{book_id} already carded composition {sha[:7]} under these pins, and a card of the "
            "same composition is the same draw recorded twice",
            remedy=f"certify it with `kanso cert run {book_id}`, or card it again once a "
            "member's best moves",
        )


def _integrity(members: Sequence[Member]) -> GateResult:
    """`strategy_integrity` on a book: every member's bytes scanned again, under this kanso."""
    problems: dict[str, list[str]] = {}
    for member in members:
        hyp = member.hypothesis
        found = scan(
            member.source.decode("utf-8"),
            sized=hyp.sizing is not None,
            construct="sleeve",
            depth=hyp.depth is not None,
        )
        if found:
            problems[member.hyp_id] = found[:20]
    return verdict(
        INTEGRITY,
        not problems,
        {"n_problems": sum(len(found) for found in problems.values()), "members": problems},
    )


def _constraints(
    book: Hypothesis, run: CardRun, sha: str, trials: int, prior: int, folds: int
) -> list[GateResult]:
    """The book's card gates but the integrity one, each on the book's combined run."""
    registry = gates()
    results: list[GateResult] = []
    for ref in book.card_gates:
        if ref.id == INTEGRITY:
            continue
        ctx = GateContext(
            hyp=book,
            construct=BOOK,
            stage="card",
            params=dict(ref.params),
            window=run.window,
            run=run,
            research_folds=folds,
            snapshot_id="",
            strategy_sha=sha,
            trials=trials,
            prior_trials=prior,
        )
        results.append(registry[ref.id].evaluate(ctx))
    return results


# --- the searches behind a book -------------------------------------------------


def own_draws(store: StateStore, book_id: str, members: Sequence[str]) -> int:
    """The draws of the book-level search a book's composition over `members` was chosen from,
    over every registered book that has held a member of a lineage those members hold — this
    one among them, and one named in `derived_from` or not, since a second book over the same
    members is a second draw of one choice whatever its file says. A book's members are every
    member it has held (`records.held_members`), its file's and every composition's it carded,
    so re-pinning a book onto other members takes none of its earlier draws away from a book
    over the ones it held before; and `members` is the composition being priced, so a card made
    before this book's own re-pin is priced over the members it holds, not the file's now.

    Each such book adds the compositions its `prior_trials` declares its choice was made among —
    member sets with their weighting, its own included — and every card of it that ran and
    acted beyond its first, which is the composition its file names. Two books are two choices
    even where they cite one evidence file, so each adds its own count. A book that declares
    none adds every card."""
    graph = _graph(store)
    held = _lines(store, members, graph)
    draws = 0
    for (hyp_id,) in store.connection.execute("SELECT hyp_id FROM hypotheses").fetchall():
        others = _book_members(store, str(hyp_id))
        if others is None or (hyp_id != book_id and not _lines(store, others, graph) & held):
            continue
        cards = records._traded(store, [str(hyp_id)])
        declared = records.declared_prior(store, str(hyp_id))
        draws += cards if declared is None else declared.count + max(cards - 1, 0)
    return draws


def _lines(store: StateStore, members: Sequence[str], graph: Mapping[str, set[str]]) -> set[str]:
    """Every hypothesis of every member's lineage."""
    return {one for member in members for one in lineage(store, member, graph)}


def searches(
    store: StateStore, composition: BookComposition, objective_id: str, grid: CardRun
) -> tuple[Search, ...]:
    """Each member's search on the book's grid: its lineage's trials as columns where they
    were measured there under the book's objective, and as stand-in draws where not."""
    graph = _graph(store)
    held = _Grid.of(grid)
    pins: dict[str, str | None] = {}
    found: list[Search] = []
    for member in composition.members:
        line = lineage(store, member.hyp_id, graph)
        rows = store.connection.execute(
            "SELECT cards.measured_sha, runs.hypothesis_sha FROM cards JOIN runs USING (run_id)"
            f" WHERE cards.hyp_id IN ({', '.join('?' for _ in line)})"
            f" AND cards.status != 'crash' AND {records.ACTED.format(table='cards.')}"
            " ORDER BY cards.card_id",
            line,
        ).fetchall()
        columns: dict[str, np.ndarray] = {}
        refused: set[str] = set()
        represented = 0
        for row in rows:
            measured = row["measured_sha"]
            pin = str(row["hypothesis_sha"])
            if pin not in pins:
                pins[pin] = records.objective_of(store, pin)
            if measured is None or pins[pin] != objective_id or measured in refused:
                continue
            if measured not in columns:
                series = _on_grid(store, str(measured), objective_id, held)
                if series is None:
                    refused.add(str(measured))
                    continue
                columns[str(measured)] = series
            represented += 1
        draws = len(rows) + records._grids(store, line)
        matrix = (
            np.column_stack(list(columns.values())) if columns else np.empty((len(held.ends), 0))
        )
        found.append(Search(member.hyp_id, matrix, max(draws - represented, 0)))
    return tuple(found)


def _on_grid(store: StateStore, sha: str, objective_id: str, grid: _Grid) -> np.ndarray | None:
    """A stored measurement's per-period returns where it was scored under the book's objective
    over the book's window and period ends, measured on its own, and struck under the book's
    reading — its capital, currency and venue model — since a return per period is a number in
    currency, and a trial struck at another capital or charged under another schedule is
    another number on the same grid; `None` otherwise, which makes it a stand-in. Read off the
    stored payload without building its run, since a search holds thousands."""
    try:
        payload: dict[str, Any] = json.loads(zlib.decompress(store.get_blob(sha)))
        run = payload["run"]
        if (
            payload["objective"]["id"] != objective_id
            or payload.get("host") is not None
            or payload.get("benchmark") is not None
            or list(run["window"]) != grid.window
            or list(run["period_ends_ns"]) != grid.ends
            or _reading(run["capital"], run["currency"], run["venue_model"]) != grid.reading
        ):
            return None
        return np.asarray(run["returns"], dtype=float)
    except Exception:
        return None


@dataclass(frozen=True)
class _Grid:
    """What a trial must have been struck on to be a column of a book's search."""

    window: list[str]
    ends: list[int]
    reading: str

    @classmethod
    def of(cls, run: CardRun) -> _Grid:
        return cls(
            window=[run.window[0].isoformat(), run.window[1].isoformat()],
            ends=list(run.period_ends_ns),
            reading=_reading(run.capital, run.currency, run.venue_model),
        )


def _reading(capital: object, currency: object, venue_model: object) -> str:
    """A run's reading as one comparable string: the stored form reads dates as text and rows
    as lists, and a run in hand holds dates and tuples, so both are put through JSON alike."""
    return json.dumps(
        [float(cast("float", capital)), str(currency), venue_model], sort_keys=True, default=str
    )
