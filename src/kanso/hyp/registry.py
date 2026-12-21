"""The hypothesis registry: what is registered, under which bytes, and in what state.

A hypothesis file is the operator's; the registry is kanso's record of it. Registering
stores the file's bytes as a blob and pins the hypothesis by their sha256, and records
the lifecycle status and the scope the pin was taken under. Nothing about status, pins or
the hypothesis's best card is ever written back into the file, which is what keeps the
file's bytes stable enough to be a content address.

Registering an id that is already registered re-pins it. The status survives when the
file still carries a classification, because re-pinning an edited but still classified
hypothesis is an edit, not a reclassification; a file whose classification has been
cleared returns to `draft`, since there is no longer a construct to research it as.
Either way it is refused outright while a run is active: the run is pinned to the bytes
that were registered when it began, and moving the pin under it would make the lane's
copy disagree with the run without anything having changed in the lane. A lane whose
baseline is running holds a claim and no run yet, so a re-pin then is not refused; that
lane's begin is, in the write that would record the run (`kanso.research.loop.begin`), so no
run begins on the bytes a re-pin replaced.

The scope a `best` is comparable under is what `SCOPE` names: the universe, the
resolution, the data the hypothesis is shown — the types it requires, which instrument is
asked for which of them, and on which sessions a name is delivered at all — the construct,
the objective a metric is a number of, what a forecast forecasts, and the rules that shape
what it measures. A card's metric means nothing across a change to any of them, so a re-pin
that changes one clears the hypothesis's `best` and says which in the event log. Clearing the
classification counts as a change of construct: a draft has none, and the best was earned as
something. It is the re-pin that clears, whichever command re-pins, so `classify` writing
another construct clears on the same terms as an operator stating one.

A best is also only as good as the card gates it was kept under, and a re-pin that adds one
— a gate the held pin did not name, or one it named at other parameters — clears it too,
with a `best_cleared` naming the gates. The best was never judged by them: measured on the
demo workspace, a best was kept across a re-pin adding `edge_per_trade`, and the next run
started from it and `research show` printed it, a strategy whose trades lose on average
included, until a keep that passed the gate beat its number. Cleared, the next run starts
from the workspace `strategy.py` — the best's bytes, which a keep writes there — and its
baseline is judged under every gate the file now names, so the strategy is re-judged by the
gate rather than inherited past it. A re-pin that only drops a gate keeps the best, which
passed every gate it still names. The gates are not scope: a certificate earned under fewer
of them still says what its window measured, so composition does not read them.

Either move is recorded on the re-pin's own `repinned` event too, as `rescoped`, whether or
not there was a best to clear: the stalls of the runs begun before it were measured under what
it replaced, and the scheduler's park, which counts stalls on one best — no best among them —
stops at one, as it stops at a `best_cleared`.

A pin also records the keep rule its cards are judged under (`KEEP_RULE`), because `k_se` was
chosen for a rule and the rule changed under it: every pin from this kanso on is `paired`, the
bar on the error of the difference from the best, and a row pinned before holds no key and
reads `own_floor`, the bar on the larger of that error and the card's own, which kept a change
worth nothing a tenth as often at the same `k_se`. So a hypothesis pinned before keeps the rule
its `k_se` was chosen for until a re-pin, by `hyp add` or `classify`, moves it — and the move
is recorded on the `repinned` event and printed by the command that made it. The rule is not
scope: a best kept under one is a best under the other, so a move clears nothing.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Final, Literal, cast

from kanso.errors import PreconditionError, ValidationError
from kanso.hyp.scaffold import HYPOTHESIS_FILE, hypothesis_file
from kanso.hyp.validate import Admitted, admit, read_source
from kanso.schemas import Hypothesis, load_yaml, parse_yaml

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from pathlib import Path

    from kanso.classify.construct import HostRef
    from kanso.state import StateStore
    from kanso.workspace import Workspace

Status = Literal[
    "draft", "classified", "researching", "candidate", "certified", "failed", "retired"
]
"""The lifecycle a hypothesis moves through; the state store checks the same set."""

DRAFT: Final[Status] = "draft"
CLASSIFIED: Final[Status] = "classified"
RETIRED: Final[Status] = "retired"
RESEARCHING: Final[Status] = "researching"

ENDED: Final[frozenset[str]] = frozenset({"retired", "failed"})
"""The statuses `resume` undoes: the operator's own, and the one kanso used to write."""

SCOPE: Final = (
    "universe",
    "resolution",
    "bar_resolution",
    "data_requirements",
    "data_by_instrument",
    "session_scope",
    "construct",
    "sizing",
    "objective",
    "warmup",
    "benchmark",
    "book",
    "costs",
    "depth",
    "period_target",
    "members",
    "forecast",
)
"""What a `best` is comparable under; a change to any of them clears it."""

CONSTRUCT: Final = "construct"
"""The scope field that joined after the first release; a row pinned before it has none."""

SIZING: Final = "sizing"
OBJECTIVE: Final = "objective"
WARMUP: Final = "warmup"
BENCHMARK: Final = "benchmark"
BOOK: Final = "book"
DEPTH: Final = "depth"
BAR_RESOLUTION: Final = "bar_resolution"
PERIOD_TARGET: Final = "period_target"
MEMBERS: Final = "members"
FORECAST: Final = "forecast"
"""`sizing` joined the scope in 0.4.0, `warmup`, `benchmark` and `book` in 0.8.0, and `depth`,
`bar_resolution`, `period_target`, a sleeve book's `members` and a `forecast` each with the key
itself; `objective` in 0.5.0, answering
from its own column. A row pinned before `sizing`, `warmup`, `benchmark`, `book`, `depth`,
`bar_resolution`, `period_target` or `forecast` holds no key for it, which reads as `None` — the
same answer a file without the key gives — so an older pin keeps its best until the file actually
declares a rule."""
COSTS: Final = "costs"
"""The scope field that joined in 0.13; a row pinned before it answers from its pinned file."""
DATA_BY_INSTRUMENT: Final = "data_by_instrument"
SESSION_SCOPE: Final = "session_scope"
"""The scope fields that joined last. A file could state `session_scope` from 0.12.0, and
`data_by_instrument` from the build that added it, before either was scope, so a row pinned
before they joined answers both from its pinned file, as it does `costs`."""
FROM_FILE: Final = (DATA_BY_INSTRUMENT, SESSION_SCOPE, COSTS)
"""The scope fields a file stated before they joined the scope. A row pinned without one
answers it from the file it pinned: read as `None`, it would clear the best of every
hypothesis stating one at its next re-pin, whatever changed, and read as unchanged, it would
keep the best through any change."""

KEEP_RULE: Final = "keep_rule"
PAIRED: Final = "paired"
OWN_FLOOR: Final = "own_floor"
"""The key of the pins that names the keep rule, and the two rules: `paired`, the bar on the
error of a card's difference from the best, which every pin from the release that made it
records; `own_floor`, the bar on the larger of that error and the card's own, which a pin from
before reads as, since that is the rule its `k_se` was chosen for (`kanso.research.keep`)."""

REGISTERED: Final = "registered"
REPINNED: Final = "repinned"
BEST_CLEARED: Final = "best_cleared"
"""The event kinds this module appends, all under the hypothesis id as subject."""

RESCOPED: Final = "rescoped"
"""The key of every `repinned` event: true when the re-pin moved a field of the scope or added
a card gate — one the held pin did not name, or named at other parameters — which is what
clears a held best, whether or not there was a best to clear. A stall of a run begun before it
was measured under what it replaced, so the scheduler's park counts no such stall
(`kanso.research.scheduler.parked`), best or no best; with no best there is no `best_cleared`
to say so, and this is the record that does."""

_COLUMNS: Final = (
    "hyp_id",
    "status",
    "hypothesis_sha",
    "pins",
    "construct_id",
    "objective_id",
    "best_sha",
    "best_metric",
    "best_run_id",
    "consecutive_cert_failures",
    "created_at",
    "updated_at",
)

_UPSERT: Final = f"""
INSERT INTO hypotheses ({", ".join(_COLUMNS)})
VALUES ({", ".join("?" * len(_COLUMNS))})
ON CONFLICT (hyp_id) DO UPDATE SET
    status = excluded.status,
    hypothesis_sha = excluded.hypothesis_sha,
    pins = excluded.pins,
    construct_id = excluded.construct_id,
    objective_id = excluded.objective_id,
    best_sha = excluded.best_sha,
    best_metric = excluded.best_metric,
    best_run_id = excluded.best_run_id,
    updated_at = excluded.updated_at
"""
"""One statement, so a registration is applied whole or not at all."""


@dataclass(frozen=True)
class Registration:
    """One row of the registry, together with what the workspace file says now."""

    hyp_id: str
    status: str
    hypothesis_sha: str | None
    pins: dict[str, Any]
    construct: str | None
    objective: str | None
    best_sha: str | None
    best_metric: float | None
    best_run_id: str | None
    cert_failures: int
    created_at: str
    updated_at: str
    path: str
    file_sha: str | None
    active_run: str | None

    @property
    def pinned(self) -> bool:
        """Whether the workspace file still is the bytes this registration pinned."""
        return self.file_sha is not None and self.file_sha == self.hypothesis_sha

    @property
    def keep_rule(self) -> str:
        """The keep rule this registration's cards are judged under (`KEEP_RULE`)."""
        return str(self.pins.get(KEEP_RULE, OWN_FLOOR))

    def payload(self) -> dict[str, Any]:
        """The record as one JSON object."""
        return {
            "id": self.hyp_id,
            "status": self.status,
            "hypothesis_sha": self.hypothesis_sha,
            "pins": self.pins,
            "construct": self.construct,
            "objective": self.objective,
            "best_sha": self.best_sha,
            "best_metric": self.best_metric,
            "best_run_id": self.best_run_id,
            "cert_failures": self.cert_failures,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "path": self.path,
            "file_sha": self.file_sha,
            "pinned": self.pinned,
            "keep_rule": self.keep_rule,
            "active_run": self.active_run,
        }


def add(ws: Workspace, store: StateStore, path: Path) -> Hypothesis:
    """Validate the file at `path` and register or re-pin it.

    Raises a validation failure when the file is not admissible and a precondition
    failure when a run of that hypothesis is active.
    """
    return register(ws, store, path).hyp


def register(ws: Workspace, store: StateStore, path: Path) -> Admitted:
    """`add`, with the warnings the file was admitted with (`kanso.hyp.validate.admit`)."""
    source = read_source(path)
    admitted = admit(ws, path, source)
    pin(store, admitted.hyp, source)
    return admitted


def pin(store: StateStore, hyp: Hypothesis, source: bytes) -> str:
    """Record `hyp` under the sha256 of `source` and return that sha.

    A first registration is `classified` when the file already carries a valid construct,
    objective and constraints, and `draft` otherwise: an operator who already knows what a
    thesis is needs no model to say so, which is the same override that is open to them
    after a classification. A re-pin keeps the status while the file is still classified
    and returns it to `draft` otherwise, and clears the hypothesis's `best` when any field
    of `scope_of` moved from the scope the held row was pinned under, or a card gate was
    added. Its `repinned` event records under `RESCOPED` whether either happened, a best to
    clear or none. Every pin records `PAIRED` as its keep rule, and a re-pin that moves a row
    off `OWN_FLOOR` says so on the event, under `KEEP_RULE`.
    """
    refuse_active_run(store, hyp.id, "re-pin")
    held = _row(store, hyp.id)
    sha = store.put_blob(source)
    scope = scope_of(hyp)
    before = {} if held is None else _scope_of(store, held, scope)
    added = [] if held is None else gates_added(_pinned_hypothesis(store, held), hyp)
    rescoped = held is not None and (before != scope or bool(added))
    cleared = held is not None and held["best_sha"] is not None and rescoped
    status: Status
    if hyp.construct is None:
        status = DRAFT
    elif held is None:
        status = CLASSIFIED
    else:
        status = cast("Status", held["status"])
    now = _now()
    values = (
        hyp.id,
        status,
        sha,
        json.dumps({"hypothesis_sha": sha, KEEP_RULE: PAIRED, **scope}, sort_keys=True),
        hyp.construct.id if hyp.construct else None,
        hyp.objective.id if hyp.objective else None,
        None if cleared or held is None else held["best_sha"],
        None if cleared or held is None else held["best_metric"],
        None if cleared or held is None else held["best_run_id"],
        0,
        now if held is None else str(held["created_at"]),
        now,
    )
    store.connection.execute(_UPSERT, values)
    if cleared:
        reasons = [moved(before, scope)] if before != scope else []
        if added:
            reasons.append(
                f"card gates added: {', '.join(added)}; the best was kept without them, and the "
                "next run's baseline judges it under them"
            )
        store.event(
            BEST_CLEARED,
            hyp.id,
            {"reason": "; ".join(reasons), "scope": scope, "gates_added": added},
        )
    detail: dict[str, object] = {"hypothesis_sha": sha, "status": status}
    if held is not None:
        detail[RESCOPED] = rescoped
        was = str(_pins(held).get(KEEP_RULE, OWN_FLOOR))
        if was != PAIRED:
            detail[KEEP_RULE] = {"from": was, "to": PAIRED}
    store.event(REGISTERED if held is None else REPINNED, hyp.id, detail)
    return sha


def show(
    ws: Workspace, store: StateStore, hyp_id: str | None = None
) -> Registration | list[Registration]:
    """One registration, or every one of them in id order when no id is given."""
    if hyp_id is None:
        rows = store.connection.execute("SELECT * FROM hypotheses ORDER BY hyp_id").fetchall()
        return [_registration(ws, store, held) for held in rows]
    held = _row(store, hyp_id)
    if held is None:
        raise PreconditionError(
            f"{hyp_id!r} is not a registered hypothesis",
            remedy="run `kanso hyp add hypotheses/<id>/hypothesis.yaml` to register it",
        )
    return _registration(ws, store, held)


def hypothesis_of(ws: Workspace, store: StateStore, hyp_id: str) -> Hypothesis:
    """The hypothesis as registered: the pinned bytes, or the committed file.

    The pinned bytes are preferred: a version was composed from what the hypothesis said
    when it was certified, and an edit since then belongs to the next version rather than to
    this one. When the registry holds no pin — a clone whose `state.db` never travelled has
    no registry at all — the committed `hypotheses/<id>/hypothesis.yaml` is read instead, so a
    host whose version was committed with the workspace is read without re-registering its
    hypothesis first.
    """
    held = _row(store, hyp_id)
    sha = None if held is None else _optional(held["hypothesis_sha"])
    if sha is not None:
        return parse_yaml(Hypothesis, store.get_blob(sha).decode("utf-8"), HYPOTHESIS_FILE)
    path = hypothesis_file(ws, hyp_id)
    if not path.is_file():
        raise PreconditionError(
            f"{hyp_id} is neither registered nor present at {path}, so there is no "
            "hypothesis to read",
            remedy=f"run `kanso hyp add hypotheses/{hyp_id}/hypothesis.yaml`",
        )
    return load_yaml(Hypothesis, path)


def host_resolution(ws: Workspace, store: StateStore, host: HostRef | None) -> str | None:
    """The host sleeve's bar grain, so a run of an attached construct loads both grains.

    Read from the host hypothesis as registered, never from the attached construct's own
    file: a finer overlay must not rewrite the clock its host was certified on.
    """
    if host is None:
        return None
    return hypothesis_of(ws, store, host.sleeve.hyp_id).resolution


def host_sizing(ws: Workspace, store: StateStore, host: HostRef) -> float:
    """The budget the host sleeve sizes to under its rule, or zero when it declares none."""
    sizing = hypothesis_of(ws, store, host.sleeve.hyp_id).sizing
    return 0.0 if sizing is None else sizing.budget


def host_room(ws: Workspace, store: StateStore, host: HostRef) -> bool:
    """Whether the host sleeve's rule states `cap: room`, so its entries are cut to the room."""
    sizing = hypothesis_of(ws, store, host.sleeve.hyp_id).sizing
    return sizing is not None and sizing.cap == "room"


def retire(ws: Workspace, store: StateStore, hyp_id: str) -> None:
    """Retire a hypothesis. `ws` names the workspace whose registry this is."""
    if _row(store, hyp_id) is None:
        raise PreconditionError(f"{hyp_id!r} is not a registered hypothesis")
    refuse_active_run(store, hyp_id, "retire")
    set_status(store, hyp_id, RETIRED)


def resume(ws: Workspace, store: StateStore, hyp_id: str) -> str:
    """Undo an ending: put a retired or failed hypothesis back to `researching`.

    The inverse of `retire`, and the reason it exists is that for a while there was none.
    kanso could end a line of research — `n_fail` consecutive failing certificates wrote
    `failed`, which the queue treated as over — and no command anywhere could bring one
    back; the remedy it printed was to register the idea again under a new id, which
    silently resets the trial count the deflated-Sharpe gate prices the search by. The
    framework no longer ends anything, and this is how a hypothesis ended by a version
    that did comes back. The consecutive-failure count is cleared with it, because the
    operator saying "keep going" is the same act as saying the run of failures is not the
    reason to stop. Returns the status it moved away from.
    """
    row = _row(store, hyp_id)
    if row is None:
        raise PreconditionError(
            f"{hyp_id!r} is not a registered hypothesis",
            remedy=f"run `kanso hyp add hypotheses/{hyp_id}/hypothesis.yaml` to register it",
        )
    was = str(row["status"])
    if was not in ENDED:
        raise PreconditionError(
            f"{hyp_id} is {was}, which research has not ended, so there is nothing to resume",
            remedy=f"run `kanso research queue add {hyp_id}` to give it a lane",
        )
    store.connection.execute(
        "UPDATE hypotheses SET consecutive_cert_failures = 0 WHERE hyp_id = ?", (hyp_id,)
    )
    _write_status(store, hyp_id, RESEARCHING)
    return was


def set_status(store: StateStore, hyp_id: str, status: Status) -> None:
    """Move a registered hypothesis to `status` and record the move.

    A retired one does not move. Retiring is the operator's decision and the only ending
    kanso has, and work already in flight must not quietly undo it: a certification that
    began before the retire ends by returning its subject to `researching`, which
    resurrected it. `resume` is the one way back and it is a command, not a side effect.
    """
    row = _row(store, hyp_id)
    if row is not None and str(row["status"]) == RETIRED and status != RETIRED:
        return
    _write_status(store, hyp_id, status)


def _write_status(store: StateStore, hyp_id: str, status: Status) -> None:
    """Write the status and append its event, with no rule about which moves are allowed."""
    store.connection.execute(
        "UPDATE hypotheses SET status = ?, updated_at = ? WHERE hyp_id = ?",
        (status, _now(), hyp_id),
    )
    store.event(status, hyp_id, {})


def _row(store: StateStore, hyp_id: str) -> sqlite3.Row | None:
    """The registry row for an id, or `None` when the id is not registered."""
    found: sqlite3.Row | None = store.connection.execute(
        "SELECT * FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return found


def active_run(store: StateStore, hyp_id: str) -> str | None:
    """The id of this hypothesis's active run, when one is; a hypothesis has at most one."""
    found = store.connection.execute(
        "SELECT run_id FROM runs WHERE hyp_id = ? AND ended_at IS NULL", (hyp_id,)
    ).fetchone()
    return None if found is None else str(found["run_id"])


def refuse_active_run(store: StateStore, hyp_id: str, action: str) -> None:
    """Refuse an action that would move what an active run is pinned to."""
    run_id = active_run(store, hyp_id)
    if run_id is not None:
        raise PreconditionError(
            f"{hyp_id} has an active run ({run_id}), so it cannot {action}",
            remedy=f"end the run with `kanso research end {hyp_id}` first",
        )


def _registration(ws: Workspace, store: StateStore, held: sqlite3.Row) -> Registration:
    hyp_id = str(held["hyp_id"])
    path = hypothesis_file(ws, hyp_id)
    return Registration(
        hyp_id=hyp_id,
        status=str(held["status"]),
        hypothesis_sha=_optional(held["hypothesis_sha"]),
        pins=_pins(held),
        construct=_optional(held["construct_id"]),
        objective=_optional(held["objective_id"]),
        best_sha=_optional(held["best_sha"]),
        best_metric=None if held["best_metric"] is None else float(held["best_metric"]),
        best_run_id=_optional(held["best_run_id"]),
        cert_failures=int(held["consecutive_cert_failures"]),
        created_at=str(held["created_at"]),
        updated_at=str(held["updated_at"]),
        path=str(path.relative_to(ws.root)),
        file_sha=sha256(path.read_bytes()).hexdigest() if path.is_file() else None,
        active_run=active_run(store, hyp_id),
    )


def keep_rule(store: StateStore, hyp_id: str) -> str:
    """The keep rule the cards of `hyp_id` are judged under: the one its pin records, and
    `OWN_FLOOR` for a pin from before pins recorded one. A hypothesis cannot be re-pinned
    while a run of it is active, so every card of one run reads the same answer."""
    held = _row(store, hyp_id)
    return PAIRED if held is None else str(_pins(held).get(KEEP_RULE, OWN_FLOOR))


def _pins(held: sqlite3.Row) -> dict[str, Any]:
    loaded: Any = json.loads(str(held["pins"]))
    return loaded if isinstance(loaded, dict) else {}


def scope_of(hyp: Hypothesis) -> dict[str, Any]:
    """The seventeen fields a metric is only comparable within, in a stable order.

    The data a strategy is shown is scope, however the file narrows it: the types it
    requires, the bar size a tick sleeve reads its bars at (`bar_resolution`), which of them
    each instrument is asked for (`data_by_instrument`), and the
    sessions a name is delivered on at all (`session_scope`). A rule that read one leg's
    quotes and one that read only its prints, or one handed every name of a pool every
    session and one handed the names a flag admitted, measured different runs over the same
    days. An instrument listed with every required type is asked for what an unlisted one
    is, so it is no entry of the scope, and the order of a list is none either.

    The objective is one of them because a metric is a number in that objective's units:
    a best of 69 bps per trade compared against a Sharpe of 2 would keep nothing forever.
    The warmup is one because a strategy fed its indicators before the open and one that
    warmed on the window's own first sessions measured different runs over the same days.
    The benchmark is one because a Sharpe over a hold is not a Sharpe, and it names the leg
    held: the universe is compared as a set, but which of its names is first is the
    benchmark, so reordering a universe under a benchmark moves the scope. The book policy
    is one as a whole, because a reset, a carry and a maintenance floor each change the
    equity path a metric is read from. The cost model is one because every metric is net
    of it: a best selected under one schedule is gross of what another charges, so the
    stall would report it, reseed from it and certify it under costs it was never scored
    on — measured on a posting hypothesis re-pinned with a maker fee, whose best stayed the
    fee-free number for the rest of its run. The depth a strategy is shown is one because a
    rule that read every change of the book and one that saw it a tenth of a second at a
    time are different strategies over the same days. A forecast is one as a whole, because its
    skill is a share of the loss of the strongest naive at its target, functional and horizons,
    read at its decision instant off its panel: a skill against one target's naive compared with
    a skill against another's is two answers to two questions.

    `hyp add` clears a best when they move, and composition refuses a certificate whose
    run pinned a hypothesis of another scope than the one registered now: one definition
    of what a number is comparable under, read in both places. A row pinned before a field
    joined is read by `_scope_of`; for the cost model, the instruments' own types and the
    session scope that means this function again, over the file the row pinned.

    It is returned as the pins store it, through JSON, because a re-pin compares it with a
    held row's pins read back from JSON: a model holds a dated spread table as a tuple of
    rows and JSON reads it back as a list, and a tuple never equals a list, so the same
    table compared unequal — measured clearing seven bests with "costs changed" from a
    table to the same table on a re-pin that only declared each hypothesis's grid.
    """
    scope: dict[str, Any] = json.loads(json.dumps(_scope_fields(hyp)))
    return scope


def _scope_fields(hyp: Hypothesis) -> dict[str, Any]:
    """`scope_of`'s fields as the models dump them, before they are put in the pins' shape."""
    return {
        "universe": sorted(hyp.universe),
        "resolution": hyp.resolution,
        BAR_RESOLUTION: hyp.bar_resolution,
        "data_requirements": sorted(hyp.data_requirements),
        DATA_BY_INSTRUMENT: _by_instrument(hyp),
        SESSION_SCOPE: (
            {**hyp.session_scope.model_dump(), "always": sorted(hyp.session_scope.always)}
            if hyp.session_scope
            else None
        ),
        CONSTRUCT: hyp.construct.id if hyp.construct else None,
        SIZING: hyp.sizing.model_dump(exclude_none=True) if hyp.sizing else None,
        OBJECTIVE: hyp.objective.id if hyp.objective else None,
        WARMUP: hyp.warmup.model_dump() if hyp.warmup else None,
        BENCHMARK: (
            {**hyp.benchmark.model_dump(), "leg": hyp.universe[0]} if hyp.benchmark else None
        ),
        BOOK: hyp.book.model_dump() if hyp.book else None,
        COSTS: hyp.costs.model_dump(exclude_none=True) if hyp.costs else None,
        DEPTH: hyp.depth.model_dump() if hyp.depth else None,
        PERIOD_TARGET: hyp.period_target.model_dump() if hyp.period_target else None,
        MEMBERS: sorted(hyp.members) if hyp.members is not None else None,
        FORECAST: hyp.forecast.model_dump(mode="json") if hyp.forecast else None,
    }


def _by_instrument(hyp: Hypothesis) -> dict[str, list[str]] | None:
    """Each instrument asked for less than every required type, and what it is asked for."""
    every = sorted(hyp.data_requirements)
    narrowed = {
        name: sorted(kinds)
        for name, kinds in sorted(hyp.data_by_instrument.items())
        if sorted(kinds) != every
    }
    return narrowed or None


def _scope_of(store: StateStore, held: sqlite3.Row, now: dict[str, Any]) -> dict[str, Any]:
    """The scope the row was pinned under, to be compared with `now`.

    The construct and the objective were pinned in their own columns before they joined the
    pins, and the columns are written with the pins, so a row from before then answers from its
    column rather than reporting a move that never happened. `sizing`, `warmup`, `benchmark`,
    `book`, `depth`, `bar_resolution`, `period_target`, `members` and `forecast` joined later
    still and have no column,
    and each joined with its key, so no file pinned before could state one: a pin without the
    key answers `None`. `costs`, `data_by_instrument` and `session_scope` joined after files
    could state them (`FROM_FILE`), so a pin without one answers from the file it pinned — the
    bytes stored under the row's `hypothesis_sha`, read by `scope_of` exactly as the file being
    pinned now is, latency included. Only when the store holds no such bytes, or this kanso no
    longer reads them as a hypothesis, does it answer `now`'s, since nothing then says what the
    old pin stated. Answering `now` whenever the key was missing was measured keeping the bests
    of four hypotheses scored at no latency through a re-pin that added 20 ms; answering `None`
    would clear the best of every hypothesis that states a session scope on the first re-pin
    after an upgrade, whatever it changed.
    """
    pins = _pins(held)
    scope = {name: pins.get(name) for name in SCOPE}
    if CONSTRUCT not in pins:
        scope[CONSTRUCT] = _optional(held["construct_id"])
    if OBJECTIVE not in pins:
        scope[OBJECTIVE] = _optional(held["objective_id"])
    missing = [name for name in FROM_FILE if name not in pins]
    if missing:
        stated = _pinned_scope(store, held)
        for name in missing:
            scope[name] = now[name] if stated is None else stated[name]
    return scope


def _pinned_scope(store: StateStore, held: sqlite3.Row) -> dict[str, Any] | None:
    """`scope_of` the file the row pinned, or `None` when the store cannot say what it was."""
    pinned = _pinned_hypothesis(store, held)
    return None if pinned is None else scope_of(pinned)


def _pinned_hypothesis(store: StateStore, held: sqlite3.Row) -> Hypothesis | None:
    """The file the row pinned, or `None` when the store cannot say what it was."""
    sha = _optional(held["hypothesis_sha"])
    if sha is None or not store.has_blob(sha):
        return None
    try:
        return parse_yaml(Hypothesis, store.get_blob(sha).decode("utf-8"), HYPOTHESIS_FILE)
    except ValidationError:
        return None


def gates_added(before: Hypothesis | None, after: Hypothesis) -> list[str]:
    """The card gates `after` judges a card by that `before` did not, each as `id {params}`.

    A gate counts as added when `before` did not name it, or named it at other parameters:
    a best kept under one threshold was not judged at another. Both lists count, the
    operator's entry standing for a gate both name, as on every card. With no `before` to
    read nothing is said to have been added, as a scope the store cannot read says nothing
    moved.
    """
    if before is None:
        return []
    held = {_gate_key(ref.id, ref.params) for ref in before.card_gates}
    return [
        f"{ref.id} {json.dumps(ref.params, sort_keys=True)}" if ref.params else ref.id
        for ref in after.card_gates
        if _gate_key(ref.id, ref.params) not in held
    ]


def _gate_key(gate: str, params: dict[str, Any]) -> str:
    """A gate at its parameters, a number keyed by its value: `2` and `2.0` are one threshold,
    because a gate reads a `float` parameter as a float (`criteria.context.number`) and a
    file can only state an `int` one as an integer (`criteria.library.check_params`)."""
    values = {
        name: float(value) if isinstance(value, int) and not isinstance(value, bool) else value
        for name, value in params.items()
    }
    return f"{gate} {json.dumps(values, sort_keys=True)}"


def moved(before: dict[str, Any], after: dict[str, Any]) -> str:
    """Which of the scope's fields changed, and from what to what."""
    return "; ".join(
        f"{name} changed from {before.get(name)!r} to {after[name]!r}"
        for name in SCOPE
        if before.get(name) != after[name]
    )


def _optional(value: Any) -> str | None:
    return None if value is None else str(value)


def _now() -> str:
    return datetime.now(tz=UTC).isoformat()
