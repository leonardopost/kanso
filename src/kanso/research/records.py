"""Runs and cards in the state store: the only place research writes its own history.

A run and a card are records, not files. `results.tsv` is rendered from these rows, the
bytes of every `strategy.py` a card evaluated are blobs beside them, and the lane
directory holds nothing that is not recoverable from here — which is what lets a discard
restore a file without losing the experiment that produced it.

Three invariants live in SQL rather than in Python. A hypothesis has at most one active
run, enforced by a partial unique index on `ended_at IS NULL`, so two lanes cannot begin
the same hypothesis. A card's `strategy_sha` is a foreign key into the blob table, so a
card can only name bytes the store actually holds. `(run_id, seq)` is unique, so cards of
one run are ordered and countable without a scan.

`n_trials` counts every card of every run of the hypothesis — baselines and crashes
included — because it numbers the cards and stamps the certificate, and no card may be
dropped from a count that is part of a filename. `trial_metrics` is the narrower set the
deflation gates read their spread from: the cards that ran to a result and traded, scored
under the objective being deflated. A crash and a card that placed no order are edits that
failed, not candidates the selection could have chosen, so counting them widens the search
on paper without widening it in fact; a card scored under another objective is a number in
other units, so a spread taken across it measures a search that never happened. How many
draws the maximum was taken over has no units, so that count is `candidates`, the same
cards under every objective: a strategy carried across a re-pin was chosen by the cards
before it. A
redundant card is in both, because it is the other way round — it ran, it traded, and the
selection ranked its number and declined it. That another candidate held the same book
makes it a correlated trial, not a non-trial, and dropping it was measured costing
certificates an `n_trials` of 7 and 8 against roughly a thousand backtests run and
selected over — a hundredfold in the count they deflate by. What a correlated trial is
worth is not settled by counting it: the metric enters the spread as well as the count,
and a set dominated by repeats of one book narrows the spread faster than the count
widens the term beside it. Measured against the gate's own arithmetic
(`kanso.criteria.gates.expected_maximum`), repeats move the bar either way: twenty distinct
cards set it at 0.836 and twenty repeats of the best beside them raise it to 0.963, while
nine distinct cards set it at 0.519 and the 991 repeats one live hypothesis produced lower
it to 0.181. The count and the spread enter the bar biased in opposite directions, so the
sign of the net error is not known. Nothing else changes here, because an effective number
of trials fitted to one search is a threshold chosen after seeing its result; where the
store kept the trials' per-period series, the search correction resamples them together
instead (`kanso.criteria.reality`), so how they move together is drawn rather than
assumed, and the expected maximum judges only where they cannot be resampled.
`candidates` counts those cards under
every objective: a card gate that holds one card's edge to the width of the search behind it
needs how many draws there were and no spread, so it has no units to keep apart.
`prior_trials` is the draws no card made: the settings a hypothesis's family declares tried
outside kanso in the grids that chose its seeds, added to the cards wherever a search is
priced and to no spread and no filename. `trial_folds` reads the same cards block by block: of
each strategy, the newest card whose stored measurement shares the grid of the card being
certified — its window, its periods, its host and its benchmark (`Measurement.pairs` and the
window) — and its reading, the capital, currency and venue model its run was struck under (a
stored run holds neither its warmup nor a sizing budget, so neither is asked), scored at a
block count its caller chooses by the installed objective's own fold arithmetic, one row per
strategy, and the rest counted by why they made none. It is what a
gate that ranks the search's selection out of sample reads, off the store and never off a run
in hand, so the lane that stalled and the certification child read one matrix; it and
`trial_metrics` read their cards through one query (`_trial_rows`), so the two sets cannot
drift apart.

A run's best and the hypothesis's best are two records with two rules. `set_best` always
moves the run's, because a keep is a keep of its run; it moves the hypothesis's only when
the keep beats it, or when the hypothesis's best is already this run's own — a run that
owns it may rewind it, another run may only better it. So a run re-seeded from a lesser
keep climbs its own ancestry, and a drift rewind in one run leaves what another run earned
standing.

A **signature** is what a judged run held, day by day: for each UTC day the run measured
a period end in, the sorted (instrument, sign, at-an-end) marks of that day. Both of the
run's own records of a position are read — what it held at each period end, and the spans
of the positions it opened and closed — because a period end is a sample, and a sample
taken once a day says nothing about a strategy that is flat by the close. The two are
marked apart, so the reading is strictly finer than sampling the ends alone rather than a
coarser one that would call two daily strategies alike for holding on the same days.
Measured in a live workspace: of 201 signatures stored for an intraday hypothesis under a
daily return period, 192 recorded a position on none of their 834 sampled days, so every
candidate matched every other on all of them and every proposal after the first was
refused. Two strategies with the same signature on nearly every shared day made the same
bets, however differently they were written; whether they also earned the same result is
the second half of that sentence, and it used to be asserted rather than read. It is read
now — a signature is stored with the metric its card earned, and a candidate is redundant
only when its own number is within the hypothesis's noise floor of that one — because the
objective is computed before the refusal is decided and a premise that can be tested for
nothing should not be assumed. Signatures are stored per strategy under the run's pins —
the hypothesis file, the snapshot and the criteria — never per run, because two runs under
the same pins ask the same question of the same data. That is a premise about the book and
not about the number beside it: those pins fix no capital, no fold count, no return period,
no cost model and no host version, and each of those moves a metric while every one of them
stands still. So the number is stored with a digest of what it was measured under
(`loop.Setup.measured_under`), and a row measured under another reading is matched by
nothing — and kept beside it rather than replaced by it, because a reading the selection
cannot reach is still the only anchor a run under that reading has. Signatures are stored
for every judged run, a redundant one included, so the third spelling of one idea is
refused against the second as well as the first — and for nothing that is not a card: a
probe (`loop.probe`) is matched against them and stores none. `books` counts the pool a
match was chosen from, so a check against an empty one says so, and `stored_metric` reads
one strategy's number under one reading, which is what a number struck under that reading
is set beside. The comparison is
by day rather than by instant because it is a fact about sessions, and a day is what two
runs over the same window share. For a hypothesis held under a day, what a day held is read
by the hour, because a lane that holds one name on one side every session gives every
candidate the same days: two strategies holding it from 10:00 to 11:00 and from 13:00 to
14:00, or trading one clip a day and twenty, sign alike on every session read by the day. A
position held inside a day is marked differently under the two readings, so a book stored
under the day reading meets one read by the hour only on the days neither held a position
inside.

Nothing deletes a signature as research goes on, so the table keeps every book stored under
pins the workspace has since moved past — a re-pinned file, an upgraded kanso, a newer
snapshot, a retired hypothesis — and those can outgrow everything else the store holds:
measured on 2026-10-02 in a live workspace, 3,025 MB of books in a 3,399 MB `state.db`, in
17,105 rows of which 250 sat under pins a run could still be given. `superseded` names the
rest and `prune` deletes it, for `kanso state prune` to call with the daemon held off.

A card that ran keeps its **measurement**: what its metric was computed from — the objective
and folds, the run the card child measured, the host and benchmark runs the objective read
beside it, and the criteria version of the kanso that scored it — stored as one blob,
canonical JSON compressed with zlib, whose sha is the card's `measured_sha`. A metric is one
reading of a run; the run is what every other reading needs, and before cards kept it none
survived the card that measured it. `Measurement` scores itself with the installed
objective's own `compute`, which is the call the loop scored the card with, so under the
criteria version it records what it returns is the card's `metric` and `metric_se` to the
bit. Under another it is that kanso's arithmetic on the same run, which a release that
changes how an objective or its error is computed moves, and the version it records is how a
reader tells the two apart. `between` restricts it to a span of its window for a reading the
loop never took. The runs are encoded by the one codec every stored run goes through
(`kanso.criteria.codec`); the same measurement is the same bytes, so a strategy judged twice
under the same pins and the same reading, by the same kanso, is stored once. Nothing deletes a
measurement, and a card refused before or during its backtest, a crash and a card recorded
before cards kept one name none.

A card that was replayed also records **which runner built its run** (`record_runner`): one
row a card, naming the program its `strategy.py` was (`kanso.rerun.fingerprint`), the digest
of the code and the installation that ran it (`kanso.rerun.runner`), its pins, its reading and
how many cards its turn ran at once. The measurement's criteria version cannot say which code
built a run, since two development builds of one version share it. It is what `same_program`
reads: the newest replayed card under a run's pins whose program and runner and reading are a
candidate's, read from the row its own replay wrote, which is the run a replay of the
candidate would build again.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import zlib
from collections.abc import Callable, Mapping, Sequence, Set
from dataclasses import KW_ONLY, dataclass, field, replace
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any, Final

import numpy as np
import yaml
from numpy.typing import NDArray
from pydantic import TypeAdapter

from kanso.criteria import reality, skill
from kanso.criteria.codec import FORECAST, decode_forecast, decode_run, encode_forecast, encode_run
from kanso.criteria.context import ForecastReading, TrialFolds, TrialSeries
from kanso.criteria.library import objectives
from kanso.criteria.objectives import ABSOLUTE, BENCHMARK, difference
from kanso.criteria.run import NS_PER_DAY, CardRun, ForecastRun, day_of
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast.reference import Reference
from kanso.forecast.reference import decode as decode_reference
from kanso.schemas import (
    Card,
    GateResult,
    ObjectiveRef,
    PriorTrials,
    RunRecord,
    VenueModel,
)
from kanso.schemas.run import Digest

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore

__all__ = [
    "Match",
    "Measurement",
    "Signature",
    "Stored",
    "Superseded",
    "active",
    "best_measurement",
    "best_of",
    "books",
    "candidates",
    "family",
    "cards_of",
    "close",
    "declared_prior",
    "encode_measurement",
    "inherited",
    "insert",
    "lineage",
    "links",
    "matched_book",
    "measurement_of",
    "n_trials",
    "next_tag",
    "now",
    "objective_of",
    "prior_trials",
    "prune",
    "read_measurement",
    "record_card",
    "record_measurement",
    "record_runner",
    "record_signature",
    "require_active",
    "runs_of",
    "same_program",
    "set_best",
    "signature",
    "stored_metric",
    "strike_budget",
    "superseded",
    "trial_folds",
    "trial_metrics",
    "trial_series",
    "unset_best",
]

Signature = dict[str, list[list[object]]]
"""What a run held on each day it measured: the day, ISO-formatted, to the sorted
`[instrument_id, sign, at_an_end]` marks of that day. `at_an_end` is true for what the
run held at one of the day's period ends and false for what it held during the day and
at none of them, which is the difference between carrying a position over the close and
closing it before. Read by the hour, what was held during the day is marked once for each
UTC hour of the day it was open in, `[instrument_id, sign, false, hour]`, whatever it held
at an end. A day with nothing open maps to `[]`, because being flat is a position
too, and no size enters, because a size is a parameter and a parameter is exactly what a
signature exists to see through. What the size did to the number is not lost with it: the
row carries the metric the book earned, and `matched_book` reads it."""

NS_PER_HOUR: Final = NS_PER_DAY // 24

_HEX: Final = frozenset("0123456789abcdef")

_RUN_COLUMNS = (
    "run_id",
    "hyp_id",
    "tag",
    "lane",
    "dir",
    "base_sha",
    "hypothesis_sha",
    "program_sha",
    "snapshot_id",
    "criteria_version",
    "host_version",
    "card_budget_s",
    "baseline_wall_s",
    "baseline_peak_mem_gb",
    "budget_sha",
    "best_sha",
    "best_metric",
    "started_at",
    "ended_at",
)

_INSERT_RUN = (
    f"INSERT INTO runs ({', '.join(_RUN_COLUMNS)}) VALUES ({', '.join('?' * len(_RUN_COLUMNS))})"
)

ACTED: Final = "({table}n_trades > 0 OR {table}n_forecasts > 0)"
"""Whether a card acted: it traded, or it answered a scored origin. A forecast acts by
answering and never trades, so every count of the draws a search made — the trials its
correction prices, the cards a budget is struck from — reads a card that acted, which on a
trading card is one that traded, as it always was."""

_CARD_COLUMNS = (
    "run_id",
    "hyp_id",
    "seq",
    "lane",
    "strategy_sha",
    "status",
    "metric",
    "metric_se",
    "n_trials",
    "n_trades",
    "n_forecasts",
    "wall_s",
    "peak_mem_gb",
    "aligned",
    "tags",
    "gate_results",
    "crash_tail",
    "venue_model",
    "description",
    "created_at",
    "digest",
    "measured_sha",
)

_INSERT_CARD = (
    f"INSERT INTO cards ({', '.join(_CARD_COLUMNS)}) VALUES ({', '.join('?' * len(_CARD_COLUMNS))})"
)


def now() -> datetime:
    """The instant a record is stamped with."""
    return datetime.now(tz=UTC)


def insert(store: StateStore, record: RunRecord) -> RunRecord:
    """Write a run record, refusing a second active run for the same hypothesis."""
    values = (
        *(getattr(record, name) for name in _RUN_COLUMNS[:-2]),
        record.started_at.isoformat(),
        None if record.ended_at is None else record.ended_at.isoformat(),
    )
    try:
        store.connection.execute(_INSERT_RUN, values)
    except sqlite3.IntegrityError as exc:
        raise PreconditionError(
            f"{record.hyp_id} already has an active run: {exc}",
            remedy=f"end it with `kanso research end {record.hyp_id}`",
        ) from None
    return record


def active(store: StateStore, hyp_id: str) -> RunRecord | None:
    """This hypothesis's active run, or `None` when it has none."""
    row = store.connection.execute(
        "SELECT * FROM runs WHERE hyp_id = ? AND ended_at IS NULL", (hyp_id,)
    ).fetchone()
    return None if row is None else _run(row)


def require_active(store: StateStore, hyp_id: str, lane: str | None = None) -> RunRecord:
    """The active run, refusing when there is none or when another lane owns it."""
    run = active(store, hyp_id)
    if run is None:
        raise PreconditionError(
            f"{hyp_id} has no active run",
            remedy=f"start one with `kanso research begin {hyp_id}`",
        )
    if lane is not None and run.lane != lane:
        raise PreconditionError(
            f"{hyp_id} is being researched in lane {run.lane!r}, not {lane!r}; lanes never "
            "share a lane directory",
            remedy=f"work in {run.dir}, the lane directory of the active run",
        )
    return run


def runs_of(store: StateStore, hyp_id: str) -> list[RunRecord]:
    """Every run of a hypothesis, oldest first."""
    rows = store.connection.execute(
        "SELECT * FROM runs WHERE hyp_id = ? ORDER BY started_at, run_id", (hyp_id,)
    ).fetchall()
    return [_run(row) for row in rows]


def close(store: StateStore, run: RunRecord) -> RunRecord:
    """Stamp a run as ended and return the closed record."""
    ended = now()
    store.connection.execute(
        "UPDATE runs SET ended_at = ? WHERE run_id = ?", (ended.isoformat(), run.run_id)
    )
    return run.model_copy(update={"ended_at": ended})


def next_tag(store: StateStore, hyp_id: str, today: date) -> str:
    """`<yyyymmdd>-<n>`: the nth run of this hypothesis started on this date."""
    day = f"{today.year:04d}{today.month:02d}{today.day:02d}"
    row = store.connection.execute(
        "SELECT COUNT(*) FROM runs WHERE hyp_id = ? AND tag LIKE ?", (hyp_id, f"{day}-%")
    ).fetchone()
    return f"{day}-{int(row[0]) + 1}"


def strike_budget(store: StateStore, run: RunRecord, sha: str, budget_s: float) -> bool:
    """Strike the run's card budget from the card `sha` traded, unless a card has struck it
    already; whether this one did."""
    cursor = store.connection.execute(
        "UPDATE runs SET card_budget_s = ?, budget_sha = ? WHERE run_id = ? AND budget_sha IS NULL",
        (budget_s, sha, run.run_id),
    )
    return cursor.rowcount == 1


def set_best(store: StateStore, run: RunRecord, sha: str, metric: float) -> RunRecord:
    """Point the run's `best` at this card, and the hypothesis's when this card beats it
    or the hypothesis's best is this run's own; return the run."""
    store.connection.execute(
        "UPDATE runs SET best_sha = ?, best_metric = ? WHERE run_id = ?",
        (sha, metric, run.run_id),
    )
    held = store.connection.execute(
        "SELECT best_metric, best_run_id FROM hypotheses WHERE hyp_id = ?", (run.hyp_id,)
    ).fetchone()
    standing = None if held is None or held["best_metric"] is None else float(held["best_metric"])
    owned = held is not None and held["best_run_id"] == run.run_id
    if standing is None or metric > standing or owned:
        store.connection.execute(
            "UPDATE hypotheses SET best_sha = ?, best_metric = ?, best_run_id = ?, updated_at = ?"
            " WHERE hyp_id = ?",
            (sha, metric, run.run_id, now().isoformat(), run.hyp_id),
        )
    return run.model_copy(update={"best_sha": sha, "best_metric": metric})


def unset_best(store: StateStore, hyp_id: str, *, run_id: str | None = None) -> None:
    """Clear the hypothesis's `best`, as `--from-workspace` does — or, given `run_id`,
    only when that run is the one that earned it, as a drift rewind does."""
    if run_id is not None:
        held = store.connection.execute(
            "SELECT best_run_id FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
        ).fetchone()
        if held is None or held["best_run_id"] != run_id:
            return
    store.connection.execute(
        "UPDATE hypotheses SET best_sha = NULL, best_metric = NULL, best_run_id = NULL,"
        " updated_at = ? WHERE hyp_id = ?",
        (now().isoformat(), hyp_id),
    )


def best_of(store: StateStore, hyp_id: str) -> tuple[str | None, float | None]:
    """The hypothesis-level `best`: the sha of its best card and that card's metric."""
    row = store.connection.execute(
        "SELECT best_sha, best_metric FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    if row is None:
        return None, None
    sha = None if row["best_sha"] is None else str(row["best_sha"])
    metric = None if row["best_metric"] is None else float(row["best_metric"])
    return sha, metric


def card_sha(store: StateStore, hyp_id: str, sha: str) -> str:
    """The one card sha of this hypothesis that `sha`, a hex prefix, names.

    A prefix is resolved among this hypothesis's own cards, so a prefix that is unique here is
    accepted however many other blobs the store holds, and one naming a card of another
    hypothesis is refused. A refusal's remedy lists the hypothesis's cards by their short sha,
    the first column of the `results.tsv` kanso renders from the store.
    """
    prefix = sha.strip().lower()
    if not prefix or not set(prefix) <= _HEX:
        raise ValidationError(
            f"sha: {sha!r} is not a strategy sha or a prefix of one",
            remedy=f"cut -f1 hypotheses/{hyp_id}/results.tsv",
        )
    rows = store.connection.execute(
        "SELECT DISTINCT strategy_sha FROM cards WHERE hyp_id = ? AND strategy_sha >= ?"
        " AND strategy_sha < ? ORDER BY strategy_sha LIMIT 2",
        (hyp_id, prefix, prefix + "g"),
    ).fetchall()
    if not rows:
        raise ValidationError(
            f"sha: no card of {hyp_id} starts with {prefix!r}",
            remedy=f"cut -f1 hypotheses/{hyp_id}/results.tsv",
        )
    if len(rows) > 1:
        raise ValidationError(
            f"sha: {prefix!r} is ambiguous within {hyp_id}: "
            f"{', '.join(str(row[0])[:12] for row in rows)}",
            remedy="pass more characters of the sha",
        )
    return str(rows[0][0])


def family(store: StateStore, hyp_id: str) -> tuple[str, ...]:
    """The hypothesis and every hypothesis it derives from, transitively, nearest first.

    Read off each registered file's `derived_from`, as the store holds it under the
    hypothesis's newest registration. A parent the workspace has not registered counts
    nothing — it has no cards to count — and is left out; a cycle is walked once. A
    hypothesis that derives from none is a family of one, so every count below is what it
    always was for it. The trials a search is priced by are the family's, because the
    cards that chose a draft are cards the selection could have kept: an `explore` draft
    was chosen by scores measured on its parent's research, and a sibling an operator
    wrote after a searched hypothesis's lanes ran hundreds of cards was chosen the same
    way, so a new file does not start the search at one trial.
    """
    found: list[str] = []
    queue = [hyp_id]
    while queue:
        current = queue.pop(0)
        if current in found:
            continue
        row = store.connection.execute(
            "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (current,)
        ).fetchone()
        if row is None:
            continue
        found.append(current)
        parents = _derived_from(store, row["hypothesis_sha"])
        queue.extend(parent for parent in parents if parent not in found)
    return tuple(found) or (hyp_id,)


def lineage(
    store: StateStore, hyp_id: str, linked: Mapping[str, Set[str]] | None = None
) -> tuple[str, ...]:
    """The hypothesis and every registered hypothesis joined to it by `derived_from`, either
    way, transitively: the connected component of that graph among registered hypotheses —
    its ancestors, its descendants and their other descendants — the hypothesis first, then
    by how many links away, ties by id.

    `family` is the ancestors alone, which is what a search is priced over: the cards that
    chose a hypothesis are its own and its parents'. A lineage is what a hold-out is looked at
    by (`kanso.certify.looks`): a sibling certified on the same window looked at the same
    data, so a count over ancestors alone would restart at every new sibling. Walked over
    `links`, read now or passed as `linked` by a caller asking for many lineages at once. A
    hypothesis that is not registered is a lineage of one.
    """
    graph = links(store) if linked is None else linked
    if hyp_id not in graph:
        return (hyp_id,)
    found = [hyp_id]
    frontier = [hyp_id]
    while frontier:
        frontier = sorted({other for current in frontier for other in graph[current]} - set(found))
        found.extend(frontier)
    return tuple(found)


NO_PROGRAM: Final = hashlib.sha256(b"").hexdigest()
"""The program a sleeve book's run pins: none, the empty blob, since no lane researches one."""


def links(store: StateStore) -> dict[str, set[str]]:
    """Every registered hypothesis with the registered hypotheses one `derived_from` link
    joins it to, either way: the graph `lineage` walks, read off each registered file's
    `derived_from` under its newest registration, as `family` reads it, each file once. A
    name no hypothesis is registered under links nothing, and a hypothesis that names itself
    round through others is linked to each of them once.

    A sleeve book is linked besides to every member it has held (`held_members`): a book
    re-pinned onto other members has still carded, and perhaps certified, the ones it held
    before, and a look it took over them is one of their lineage's."""
    rows = store.connection.execute("SELECT hyp_id, hypothesis_sha FROM hypotheses").fetchall()
    linked: dict[str, set[str]] = {str(row["hyp_id"]): set() for row in rows}
    for row in rows:
        child = str(row["hyp_id"])
        newest = _document(store, row["hypothesis_sha"])
        parents = newest.get("derived_from")
        named = tuple(str(parent) for parent in parents) if isinstance(parents, list) else ()
        for parent in (*named, *_held(store, child, newest)):
            if parent in linked and parent != child:
                linked[child].add(parent)
                linked[parent].add(child)
    return linked


def held_members(store: StateStore, hyp_id: str) -> tuple[str, ...]:
    """Every member a hypothesis has held as a sleeve book, first seen first: those its newest
    registration's `members` names, and those named by every file a book run of it pinned — the
    file each book card was struck under, whose members are its composition's — so a book
    re-pinned onto other members still holds, here, the ones it carded before. A book's run pins
    no program (`NO_PROGRAM`), which is how its runs are told from a lane's without reading every
    file a lane pinned. Nothing for a hypothesis that never named members."""
    row = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return _held(store, hyp_id, {} if row is None else _document(store, row[0]))


def _held(store: StateStore, hyp_id: str, newest: Mapping[str, Any]) -> tuple[str, ...]:
    """`held_members`, the newest registration's file already read as `newest`."""
    documents = [newest] + [
        _document(store, row[0])
        for row in store.connection.execute(
            "SELECT DISTINCT hypothesis_sha FROM runs WHERE hyp_id = ? AND program_sha = ?",
            (hyp_id, NO_PROGRAM),
        ).fetchall()
    ]
    found: dict[str, None] = {}
    for document in documents:
        members = document.get("members")
        if isinstance(members, list):
            found.update(dict.fromkeys(str(member) for member in members))
    return tuple(found)


def _derived_from(store: StateStore, sha: object) -> tuple[str, ...]:
    """The `derived_from` a registered hypothesis file names, read as a plain mapping so a
    file pinned under an older schema is still read; nothing for a file that names none."""
    parents = _document(store, sha).get("derived_from")
    if not isinstance(parents, list):
        return ()
    return tuple(str(parent) for parent in parents)


def _document(store: StateStore, sha: object) -> dict[str, Any]:
    """A registered hypothesis file as a plain mapping; empty where the store holds none."""
    if sha is None or not store.has_blob(str(sha)):
        return {}
    found = yaml.safe_load(store.get_blob(str(sha)).decode("utf-8"))
    return found if isinstance(found, dict) else {}


def declared_prior(store: StateStore, hyp_id: str) -> PriorTrials | None:
    """The `prior_trials` block a hypothesis's newest registration states, or `None` for one
    that states none or is not registered.

    Read off the pinned file as a plain mapping, as `family` reads `derived_from`, so a file
    pinned before the key existed states none; the block itself was checked when it was
    pinned (`kanso.hyp.validate`)."""
    row = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    block = None if row is None else _document(store, row["hypothesis_sha"]).get("prior_trials")
    return PriorTrials.model_validate(block) if isinstance(block, dict) else None


def prior_trials(store: StateStore, hyp_id: str) -> int:
    """The settings the hypothesis's family declared tried outside kanso, in the grids that
    chose their seeds: the sum of each member's `prior_trials.count` over `family`.

    A grid is a search the cards never saw, and its settings are draws the maximum was taken
    over as surely as a card is, so every count by which a search is priced — `edge_per_trade`'s
    margin, the deflation gates' draws, the rule from which a plan carries its correction and
    `kanso.certify.run.unpriced` — adds this to the cards it counts. It is a count of draws and
    has no units, like `candidates`, so no spread is read from it. Two members' blocks from
    one evidence file — the same `sha256`, whatever name `source` gives it: one grid
    (`PriorTrials.grid`) — are counted once, at the larger count either states, and a member
    the workspace has not registered states nothing, as it counts no card. A card's and a
    certificate's `n_trials` stay kanso's own cards, so this is never part of a filename.
    """
    return _grids(store, family(store, hyp_id))


def _grids(store: StateStore, members: Sequence[str]) -> int:
    """The settings `members` declared tried outside kanso, each grid once at the larger count
    any member states for it."""
    grids: dict[str, int] = {}
    for member in members:
        block = declared_prior(store, member)
        if block is not None:
            grids[block.grid] = max(grids.get(block.grid, 0), block.count)
    return sum(grids.values())


def _placeholders(ids: Sequence[str]) -> str:
    return ", ".join("?" for _ in ids)


def n_trials(store: StateStore, hyp_id: str) -> int:
    """Every card of every run of this hypothesis and of every hypothesis it derives from,
    baselines and crashes included."""
    ids = family(store, hyp_id)
    row = store.connection.execute(
        f"SELECT COUNT(*) FROM cards WHERE hyp_id IN ({_placeholders(ids)})", ids
    ).fetchone()
    return int(row[0])


def trial_metrics(store: StateStore, hyp_id: str, objective_id: str) -> list[float]:
    """The metric of every card of this hypothesis, and of every hypothesis it derives from,
    that ran to a result, acted (`ACTED`), and was scored under `objective_id`.

    The multiple-comparisons set: one entry per candidate the selection could have kept,
    so its count and its spread describe the same search. A crash produced no metric to
    compare and a card that placed no order and answered no forecast did not act on the
    hypothesis, and neither is excluded from `n_trials`, which counts cards.

    A card scored under another objective is excluded. A hypothesis re-pinned from a
    per-trade edge to a contribution has a search in basis points per trade behind it and one
    in basis points per period, and a spread taken across both is the spread of neither:
    measured on an operator's workspace in October 2026, mixing the two moved one expected
    maximum from 0.055 to 1.82. Those cards still count toward how many draws the maximum is
    taken over (`candidates`), which is a count and carries no units, so the strategy carried
    across the re-pin is priced for the search that chose it; and a certification behind two
    such cards, or a declared grid's settings beside them (`prior_trials`), with fewer than two
    of these is refused (`kanso.certify.run.unpriced`), since its spread cannot be read. The
    objective is read from the hypothesis file each card's run pinned, as a plain mapping, so a
    pin written under an older schema is still read. Nothing else about the pins narrows the
    set: a re-pin under the same objective, a newer snapshot or a kanso upgrade is the same
    search continuing, and a set that reset at each of them would price a search by its latest
    stretch.

    A redundant card is one of these. The keep rule is asked before the signature, so a
    candidate that beat the best would have been kept whatever it resembled: it is a
    candidate the selection could have chosen, and it is here because the deflation prices
    the candidates the search ran, not the ones a reader would call distinct. Whether
    trials that repeat each other should count for less than a whole one is the same
    question the hill-climbing path raises and is open on the same terms -- an answer
    would be one stated rule with its own test, never a set quietly narrowed until a bar
    is passed.
    """
    rows = _trial_rows(store, hyp_id)
    scored = _objectives_of(store, rows)
    return [
        float(row["metric"]) for row in rows if scored[str(row["hypothesis_sha"])] == objective_id
    ]


def _trial_rows(store: StateStore, hyp_id: str) -> list[sqlite3.Row]:
    """Every card of the hypothesis's family that ran to a result and acted (`ACTED`), in the
    order they were recorded: its `card_id`, `strategy_sha`, `measured_sha` and `metric`, and the
    `hypothesis_sha` its run pinned. The one set `trial_metrics` and `trial_folds` read, so the
    trials a deflation's spread is taken over and the trials a selection is ranked among are
    the same cards."""
    ids = family(store, hyp_id)
    return store.connection.execute(
        "SELECT cards.card_id, cards.strategy_sha, cards.measured_sha, cards.metric,"
        " runs.hypothesis_sha FROM cards JOIN runs USING (run_id)"
        f" WHERE cards.hyp_id IN ({_placeholders(ids)})"
        f" AND cards.status != 'crash' AND {ACTED.format(table='cards.')}"
        " ORDER BY cards.card_id",
        ids,
    ).fetchall()


def _objectives_of(store: StateStore, rows: Sequence[sqlite3.Row]) -> dict[str, str | None]:
    """The objective each pin those rows' runs pinned names, each pin read once."""
    scored: dict[str, str | None] = {}
    for row in rows:
        pin = str(row["hypothesis_sha"])
        if pin not in scored:
            scored[pin] = objective_of(store, pin)
    return scored


def candidates(store: StateStore, hyp_id: str) -> int:
    """How many cards of this hypothesis, and of every hypothesis it derives from, ran to a
    result and traded, under any objective.

    The cards `trial_metrics` reads, before it narrows them to one objective: that set holds
    a spread, which must be in one objective's units, while this is a count of draws, which
    has none — of an edge measured in its own errors, which is what `edge_per_trade` holds a
    card to, and of the candidates a deflation's expected maximum is taken over. A re-pin to
    another objective continues the search, so the cards before it still count.
    """
    return _traded(store, family(store, hyp_id))


def _traded(store: StateStore, members: Sequence[str]) -> int:
    """How many cards of `members` ran to a result and acted (`ACTED`)."""
    row = store.connection.execute(
        f"SELECT COUNT(*) FROM cards WHERE hyp_id IN ({_placeholders(members)})"
        f" AND status != 'crash' AND {ACTED.format(table='')}",
        tuple(members),
    ).fetchone()
    return int(row[0])


def inherited(store: StateStore, parents: Sequence[str]) -> int:
    """The draws a hypothesis whose `derived_from` names `parents` is priced from before it has
    a card of its own: `candidates` plus `prior_trials` over the families those parents head.

    Every count by which a search is priced — `edge_per_trade`'s margin, the deflation gates'
    draws, the rule from which a plan carries its correction — is `candidates` plus
    `prior_trials` over the hypothesis's family, and that family is the hypothesis and the
    families its parents head. One with no card and no grid of its own — an explored draft,
    which may state no `prior_trials` — adds nothing to either, so this is the count it starts
    from, and every card of its own that runs and trades adds one: a crash or a card that
    placed no order is no draw, and a declared grid is, as each is for `candidates` and
    `prior_trials`. A parent the workspace has not registered counts nothing, as in `family`,
    and a grid two families state is counted once.
    """
    members = tuple(dict.fromkeys(member for name in parents for member in family(store, name)))
    return _traded(store, members) + _grids(store, members)


def objective_of(store: StateStore, pin: str) -> str | None:
    """The objective a pinned hypothesis file names, or `None` when it names none."""
    found = yaml.safe_load(store.get_blob(pin).decode("utf-8"))
    objective = found.get("objective") if isinstance(found, dict) else None
    return str(objective["id"]) if isinstance(objective, dict) and "id" in objective else None


def forecasts(store: StateStore, pin: str) -> bool:
    """Whether a pinned hypothesis file states a `forecast` block: a forecast hypothesis's."""
    return isinstance(_document(store, pin).get("forecast"), dict)


def record_card(store: StateStore, run: RunRecord, card: Card) -> int:
    """Append one card to a run, in the order the run produced them, and return its id."""
    row = store.connection.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM cards WHERE run_id = ?", (run.run_id,)
    ).fetchone()
    values = (
        run.run_id,
        run.hyp_id,
        int(row[0]) + 1,
        card.lane,
        card.strategy_sha,
        card.status,
        card.metric,
        card.metric_se,
        card.n_trials,
        card.n_trades,
        card.n_forecasts,
        card.wall_s,
        card.peak_mem_gb,
        int(card.aligned),
        json.dumps(list(card.tags)),
        json.dumps([gate.model_dump(by_alias=True) for gate in card.gate_results], sort_keys=True),
        card.crash_tail,
        NO_VENUE_MODEL
        if card.venue_model is None
        else json.dumps(card.venue_model.model_dump(mode="json"), sort_keys=True),
        card.desc,
        card.created_at.isoformat(),
        None
        if card.digest is None
        else json.dumps(card.digest.model_dump(mode="json"), sort_keys=True),
        card.measured_sha,
    )
    cursor = store.connection.execute(_INSERT_CARD, values)
    return int(cursor.lastrowid or 0)


@dataclass(frozen=True)
class Measurement:
    """What a card's metric was computed from, kept with the card.

    Exactly the arguments the loop scores a card with: the objective its run's pinned
    hypothesis names, with the keep rule's two parameters; the folds `[research] folds` cut
    the window into; the run the card child measured; and the host-alone run and the
    benchmark run the objective reads beside it, each `None` where the run had none — every
    objective is handed both and reads the one its mode names.

    Beside them, `criteria_version` is what `criteria.library.criteria_version` was when
    the card was scored: the kanso whose arithmetic the card's numbers are. It is not read
    off the run, whose pin is the kanso the run began under, because a run is carded by
    whichever kanso is installed when its next card runs. So under that criteria version
    `compute` is the card's `metric` and `metric_se` exactly, and a reading the loop never
    took is the same arithmetic on `between`. Under another, `compute` is the installed
    objective on the same run — which a release that changed how an objective or its error is
    computed makes another number — so a reading set beside the card's own is one arithmetic
    only where the two versions agree. The version is the package version and a digest of
    the criteria library's files, which a release moves and an edit to an objective's code
    between two development builds of one version does not.
    """

    objective: ObjectiveRef
    folds: int
    run: CardRun | ForecastRun
    host: CardRun | None = None
    benchmark: CardRun | None = None
    _: KW_ONLY
    criteria_version: str
    reference: Reference | None = field(default=None, compare=False, repr=False)
    """A forecast's reference, the one its run names (`ForecastRun.reference_sha`): attached
    when the measurement is read from the store, which keeps it as a blob of its own, and never
    part of the measurement's bytes. `None` on a trading card's."""

    @property
    def forecast(self) -> ForecastReading | None:
        """A forecast's run and reference as a gate reads them; `None` on a trading card's."""
        if not isinstance(self.run, ForecastRun):
            return None
        if self.reference is None:
            raise ValidationError(
                f"measurement: a forecast is scored against its reference "
                f"{self.run.reference_sha[:12]}, and none was attached to it",
                remedy="read it from the store, which keeps the reference beside it",
            )
        return ForecastReading(self.run, self.reference)

    def compute(self) -> tuple[float, float]:
        """The installed objective over the folds: the metric and the error of that mean."""
        reading = self.forecast
        if reading is not None:
            return skill.REGISTRY[self.objective.id].compute(reading.run, reading.reference)
        found = objectives()[self.objective.id]
        return found.compute(self.traded, self.folds, self.host, self.benchmark)

    def fold_values(self, folds: int) -> tuple[float, ...]:
        """The installed objective's value on each of `folds` equal calendar spans of this
        measurement's window, in window order — the arithmetic `compute` takes the mean of,
        at a count of its caller's choosing. A forecast's is the mean of its atoms `z` over
        the scored origins in each span (`kanso.criteria.skill`), which at the reference's own
        folds is its objective's own."""
        reading = self.forecast
        if reading is not None:
            return _forecast_folds(reading, folds)
        found = objectives()[self.objective.id]
        return found.fold_values(self.traded, folds, self.host, self.benchmark)

    @property
    def traded(self) -> CardRun:
        """The run of a trading card's measurement: every card's but a forecast's."""
        assert isinstance(self.run, CardRun)  # `forecast` took every forecast's run first
        return self.run

    def pairs(self, other: Measurement) -> bool:
        """Whether this and `other` were scored on one objective, struck their returns at the
        same instants and were differenced against the same host and benchmark runs, as every
        two cards of one run under one reading were: the condition under which two numbers of
        theirs are read period for period. It does not ask the window, and fold for fold needs
        that too, since each run is cut into folds over its own declared window
        (`CardRun.folds`) — two windows that differ only by days holding no period keep every
        period end and cut every fold over another span. Two cards of one run share their
        run's window, which is what `against` relies on; `trial_folds` asks it beside this.

        Two forecasts pair when they were answered against one reference, so every origin and
        every horizon of one is scored against the bar the other is; a forecast never pairs
        with a trading card."""
        if isinstance(self.run, ForecastRun) or isinstance(other.run, ForecastRun):
            return (
                isinstance(self.run, ForecastRun)
                and isinstance(other.run, ForecastRun)
                and self.objective.id == other.objective.id
                and self.run.reference_sha == other.run.reference_sha
                and self.run.origins_ns == other.run.origins_ns
                and self.run.scored == other.run.scored
            )
        return (
            self.objective.id == other.objective.id
            and self.run.period_ends_ns == other.run.period_ends_ns
            and self.host == other.host
            and self.benchmark == other.benchmark
        )

    def against(self, best: Measurement) -> tuple[float, float] | None:
        """This metric less `best`'s, and the error of that difference read off the two runs
        period by period, at this measurement's folds; `None` when the two do not pair.

        They pair when they were scored on one objective, struck their returns at the same
        instants and were differenced against the same host and benchmark runs (`pairs`), as
        every two cards of one run under one reading are; its one caller hands it the best of
        this card's own run (`best_measurement`), whose window is this one's, so the folds of
        the two are cut over one span. The host's or the hold's part of each number then
        cancels, and the difference is the installed objective's own arithmetic with the best
        in the host's place (`objectives.difference`): a contribution's per-period differences,
        two Sharpes by Memmel, two per-trade edges linearised and differenced period by period,
        each widened for serial correlation as every metric's error is. Two forecasts' are
        their skills' difference, paired origin by origin against their one reference, its
        error read off the difference of their influences (`kanso.criteria.skill`).
        """
        if not self.pairs(best):
            return None
        reading, theirs = self.forecast, best.forecast
        if reading is not None and theirs is not None:
            return skill.REGISTRY[self.objective.id].difference(
                reading.run, theirs.run, reading.reference
            )
        assert isinstance(best.run, CardRun)  # a forecast pairs with forecasts alone
        return difference(objectives()[self.objective.id], self.traded, best.run, self.folds)

    def between(self, opens: int, closes: int) -> Measurement:
        """This measurement restricted to the half-open instant span `[opens, closes)`.

        The host and the benchmark are restricted with the run, because a relative or
        benchmark objective cuts each into the same number of folds over its own window, and
        a whole-window host beside a prefix of the run would pair fold `i` of one span with
        fold `i` of another. A forecast's measurement is read whole: its skill is a share of
        the bar's loss over the window its reference was struck on, so a span of it is refused.
        """
        if isinstance(self.run, ForecastRun):
            raise ValidationError(
                "measurement: a forecast's skill is read over the window its reference was "
                "struck on, and never over a span of it"
            )
        return replace(
            self,
            run=self.run.between(opens, closes),
            host=None if self.host is None else self.host.between(opens, closes),
            benchmark=None if self.benchmark is None else self.benchmark.between(opens, closes),
        )

    def payload(self) -> dict[str, Any]:
        """The measurement as JSON-shaped data, each run in the codec's form."""
        return {
            "objective": self.objective.model_dump(mode="json"),
            "folds": self.folds,
            "criteria_version": self.criteria_version,
            "run": encode_forecast(self.run)
            if isinstance(self.run, ForecastRun)
            else encode_run(self.run),
            "host": None if self.host is None else encode_run(self.host),
            "benchmark": None if self.benchmark is None else encode_run(self.benchmark),
        }


def encode_measurement(measured: Measurement) -> bytes:
    """A measurement as the bytes its blob holds: canonical JSON — sorted keys, no
    whitespace — compressed with zlib.

    One measurement is one byte string, so a strategy judged twice under the same pins and
    the same reading by the same kanso, which measures the same run, is stored once: the
    second judging's blob is the row the first one wrote.
    """
    text = json.dumps(measured.payload(), sort_keys=True, separators=(",", ":"))
    return zlib.compress(text.encode("utf-8"))


def record_measurement(store: StateStore, measured: Measurement) -> str:
    """Store a measurement as one blob and return its sha, for the card's `measured_sha`."""
    return store.put_blob(encode_measurement(measured))


def measurement_of(store: StateStore, card: Card) -> Measurement | None:
    """What this card's metric was computed from, or `None` when it kept none: a crash, a
    card refused before or during its backtest, one recorded before cards kept it."""
    if card.measured_sha is None:
        return None
    return _measurement(store, card.measured_sha)


def best_measurement(store: StateStore, run: RunRecord) -> Measurement | None:
    """What the run's best card was measured from: the newest keep of the run's best bytes,
    or `None` before the first keep and when that card kept nothing."""
    row = store.connection.execute(
        "SELECT measured_sha FROM cards WHERE run_id = ? AND strategy_sha = ?"
        " AND status = 'keep' ORDER BY seq DESC LIMIT 1",
        (run.run_id, run.best_sha),
    ).fetchone()
    if row is None or row["measured_sha"] is None:
        return None
    return _measurement(store, str(row["measured_sha"]))


def _measurement(store: StateStore, sha: str) -> Measurement:
    found = read_measurement(json.loads(zlib.decompress(store.get_blob(sha))))
    if isinstance(found.run, ForecastRun):
        return replace(found, reference=reference_of(store, found.run.reference_sha))
    return found


_REFERENCES: dict[str, Reference] = {}
"""The references this process has decoded, by sha: a search reads one per run thousands of
times, and each is every session's outcomes and every naive member's answers."""

REFERENCES_HELD: Final = 8
"""How many decoded references a process keeps: a lane works one run, and a search's trials
span a few."""


def reference_of(store: StateStore, sha: str) -> Reference:
    """The reference a forecast run names, decoded from the blob its run's begin stored."""
    found = _REFERENCES.get(sha)
    if found is None:
        found = decode_reference(store.get_blob(sha))
        if len(_REFERENCES) >= REFERENCES_HELD:
            del _REFERENCES[next(iter(_REFERENCES))]
        _REFERENCES[sha] = found
    return found


def _forecast_folds(reading: ForecastReading, folds: int) -> tuple[float, ...]:
    """A forecast's skill on each of `folds` equal calendar spans of its window: the mean of
    its atoms `z` over the scored origins in each (`kanso.criteria.reality.layout`)."""
    scored = skill.score(reading.run, reading.reference)
    laid = reality.layout(reading.run, folds)
    if laid is None:
        raise ValidationError(
            f"measurement: its scored origins leave one of {folds} spans of its window empty"
        )
    counts = np.asarray(laid.counts, dtype=np.float64)
    sums = np.bincount(np.asarray(laid.folds), weights=scored.z, minlength=len(counts))
    return tuple(float(value) for value in sums / counts)


def read_measurement(payload: Mapping[str, Any]) -> Measurement:
    """A measurement back from its JSON form: the blob's, or `measurement` in what
    `kanso research show ID --measured --json` prints. A forecast's comes back without its
    reference, which the store keeps beside it (`_measurement`)."""
    run = payload["run"]
    return Measurement(
        objective=ObjectiveRef.model_validate(payload["objective"]),
        folds=int(payload["folds"]),
        run=decode_forecast(run) if run.get("kind") == FORECAST else decode_run(run),
        host=None if payload["host"] is None else decode_run(payload["host"]),
        benchmark=None if payload["benchmark"] is None else decode_run(payload["benchmark"]),
        criteria_version=str(payload["criteria_version"]),
    )


def record_runner(
    store: StateStore,
    run: RunRecord,
    card_id: int,
    *,
    program: str,
    measured: str,
    runner: str,
    slots: int,
) -> None:
    """Record that the card `card_id`, whose `strategy.py` is the program `program`
    (`kanso.rerun.fingerprint`), was replayed by `runner` under this run's pins, the reading
    `measured` and a turn `slots` cards wide.

    One row a card, written only for a card that ran its backtest to a result, so the card
    `same_program` reads back is one whose wall, memory and digest are a backtest's and
    whose run its own replay built."""
    store.connection.execute(
        "INSERT INTO measured_by (card_id, hyp_id, hypothesis_sha, snapshot_id, criteria_version,"
        " measured_under, runner, program, slots, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (card_id, *_under(run, measured), runner, program, slots, now().isoformat()),
    )


@dataclass(frozen=True)
class Stored:
    """A replayed card whose run a card of the same program may be judged on
    (`same_program`): the card, its strategy, the measurement it stored, its digest, the wall
    and the memory its backtest took, and how many cards its turn ran at once."""

    card_id: int
    strategy_sha: str
    measured_sha: str
    digest: Digest | None
    wall_s: float
    peak_mem_gb: float
    slots: int

    @property
    def sha7(self) -> str:
        return self.strategy_sha[:7]

    @property
    def single_wall_s(self) -> float:
        """The wall its backtest would have taken as a card alone: a turn's children share the
        lane's cores, so a child of a turn `slots` wide runs about that many times longer."""
        return self.wall_s / max(1, self.slots)

    def measured(self, store: StateStore) -> Measurement:
        """The measurement the card stored, with the run a card of its program is judged on."""
        return _measurement(store, self.measured_sha)


def same_program(
    store: StateStore, run: RunRecord, program: str, measured: str, runner: str
) -> Stored | None:
    """The newest card replayed under this run's pins by `runner` under the reading
    `measured` whose `strategy.py` was the program `program`, or `None`.

    Read from the row its own replay wrote (`record_runner`), never from another card of the
    same bytes or the same blob, so its wall, memory and digest are its backtest's. One
    indexed query: no file is parsed to answer it."""
    row = store.connection.execute(
        "SELECT cards.card_id, cards.strategy_sha, cards.measured_sha, cards.digest,"
        " cards.wall_s, cards.peak_mem_gb, measured_by.slots"
        " FROM measured_by JOIN cards ON cards.card_id = measured_by.card_id"
        " WHERE measured_by.hyp_id = ? AND measured_by.hypothesis_sha = ?"
        " AND measured_by.snapshot_id = ? AND measured_by.criteria_version = ?"
        " AND measured_by.measured_under = ? AND measured_by.runner = ?"
        " AND measured_by.program = ? AND cards.measured_sha IS NOT NULL"
        " ORDER BY measured_by.card_id DESC LIMIT 1",
        (*_under(run, measured), runner, program),
    ).fetchone()
    if row is None:
        return None
    return Stored(
        card_id=int(row["card_id"]),
        strategy_sha=str(row["strategy_sha"]),
        measured_sha=str(row["measured_sha"]),
        digest=_digest(row["digest"]),
        wall_s=float(row["wall_s"]),
        peak_mem_gb=float(row["peak_mem_gb"] or 0.0),
        slots=int(row["slots"]),
    )


UNMEASURED: Final = "unmeasured"
OTHER_OBJECTIVE: Final = "other_objective"
OFF_GRID: Final = "off_grid"
OTHER_READING: Final = "other_reading"
UNREADABLE: Final = "unreadable"
EXCLUSIONS: Final = (UNMEASURED, OTHER_OBJECTIVE, OFF_GRID, OTHER_READING, UNREADABLE)
"""Why a trial makes no row of `trial_folds`, in the order its `excluded` lists them."""


def trial_folds(store: StateStore, hyp_id: str, subject_sha: str, blocks: int) -> TrialFolds | None:
    """The search behind a card, read block by block on the card's own grid: every trial of
    the hypothesis's family scored on `blocks` equal calendar spans of the grid's window, by
    the installed objective's own fold arithmetic (`Measurement.fold_values`).

    The grid is the measurement of the newest card of `subject_sha` among the hypothesis's own
    cards — the card certification takes as its subject — and `None` comes back where that
    card kept none, or kept one this build cannot read or score. Its row is the subject's.
    Every other row is a strategy of the trials `trial_metrics` reads (`_trial_rows`): the
    newest card of its bytes whose measurement pairs with the grid (`Measurement.pairs`) over
    the grid's own window and under the grid's reading — its run's capital, account currency
    and venue model, the cost model each fill was charged under — so two byte strings are two
    rows however alike their results, and a strategy carded again under new pins is read where
    it shares the grid and its reading. Rows are in the order those cards were recorded.

    A strategy none of whose cards pairs makes no row, and is counted in `excluded` by why its
    newest card did not: `unmeasured`, it kept no measurement; `other_objective`, its run pinned
    a file naming another objective, a number in other units; `off_grid`, it struck its returns
    at other instants, over another window or against another host or benchmark — a window a
    re-pin moved, even only across days that held no period, a family member's own;
    `other_reading`, it shares the grid but was struck at another capital, in another currency
    or under another venue model — a card from before `[research] capital`, `[research] broker`
    or `portfolio.yaml` was edited, or before a re-pin moved the costs; `unreadable`, its
    measurement could not be decoded or scored. The settings a family declares tried outside
    kanso were never measured here and are never rows.

    The reading is asked because the rows are ranked against each other: one book struck at
    another capital or charged under another cost model is another number
    (`loop.Setup.measured_under`), and rows a shift of reading sets apart rank apart on both
    halves of every split, so the pick holds its rank out of sample for the shift's sake and the
    estimate falls toward a pass. What a stored run does not hold is not asked, and a card that
    differs from the grid only there is read as one on it: the warmup sessions it was fed before
    the window, and the budget a `sizing` rule sized it to — its pinned file's, or an attached
    construct's host's — with the bar sizes an overlay loads beside its host's.

    Each trial's measurement is decoded only once it is wanted and reduced to its block values
    at once, so what is held at a time is the grid's measurement and one trial's, however many
    cards the search has.
    """
    newest = _newest(store, hyp_id, subject_sha)
    if newest is None or newest["measured_sha"] is None:
        return None
    try:
        grid = _measurement(store, str(newest["measured_sha"]))
        own = grid.fold_values(blocks)
    except Exception:
        return None
    _, rows, excluded = _per_strategy(
        store,
        hyp_id,
        (int(newest["card_id"]), subject_sha, own),
        grid,
        lambda sha: _on_grid(store, sha, grid, blocks),
    )
    return TrialFolds(
        values=tuple(values for _, _, values in rows),
        subject=[key for _, key, _ in rows].index(subject_sha),
        excluded=excluded,
        periods=len(grid.run.period_ends_ns),
    )


def _newest(store: StateStore, hyp_id: str, subject_sha: str) -> sqlite3.Row | None:
    """The newest card of `subject_sha` among the hypothesis's own cards: its `card_id` and
    `measured_sha`, the grid `trial_folds` and `trial_series` read the search on."""
    found: sqlite3.Row | None = store.connection.execute(
        "SELECT card_id, measured_sha FROM cards WHERE hyp_id = ? AND strategy_sha = ?"
        " ORDER BY card_id DESC LIMIT 1",
        (hyp_id, subject_sha),
    ).fetchone()
    return found


def _per_strategy[V](
    store: StateStore,
    hyp_id: str,
    own: tuple[int, str, V],
    grid: Measurement,
    value: Callable[[str], V | str],
) -> tuple[list[sqlite3.Row], list[tuple[int, str, V]], dict[str, int]]:
    """The trials `trial_folds` and `trial_series` read (`_trial_rows`), the subject's row
    `own` with one row for each other strategy of them — its newest card whose stored
    measurement `value` reads on the grid, as `(card_id, strategy_sha, value)` — in the order
    those cards were recorded, and each strategy that made no row counted by why its newest
    card did not. `value` is asked once for each stored measurement, and only of a card whose
    run pinned the grid's objective."""
    trials = _trial_rows(store, hyp_id)
    scored = _objectives_of(store, trials)
    read: dict[str, V | str] = {}

    def reading(row: sqlite3.Row) -> V | str:
        """The value of one card on the grid, or why it has none."""
        if row["measured_sha"] is None:
            return UNMEASURED
        if scored[str(row["hypothesis_sha"])] != grid.objective.id:
            return OTHER_OBJECTIVE
        sha = str(row["measured_sha"])
        if sha not in read:
            read[sha] = value(sha)
        return read[sha]

    by_strategy: dict[str, list[sqlite3.Row]] = {}
    for row in trials:
        if row["strategy_sha"] != own[1]:
            by_strategy.setdefault(str(row["strategy_sha"]), []).append(row)
    rows = [own]
    excluded = dict.fromkeys(EXCLUSIONS, 0)
    for strategy, cards in by_strategy.items():
        reasons: list[str] = []
        for row in reversed(cards):
            found = reading(row)
            if isinstance(found, str):
                reasons.append(found)
                continue
            rows.append((int(row["card_id"]), strategy, found))
            break
        else:
            excluded[reasons[0]] += 1
    rows.sort(key=lambda row: row[0])
    return trials, rows, excluded


def _on_grid(
    store: StateStore, sha: str, grid: Measurement, blocks: int
) -> tuple[float, ...] | str:
    """A stored measurement's block values where it pairs with `grid` over the grid's own
    window and under its reading, or why it has none (`_paired_on_grid`): decoded and scored
    here, and nothing of it kept but the values."""
    found = _paired_on_grid(store, sha, grid)
    if isinstance(found, str):
        return found
    return found.fold_values(blocks)


def _paired_on_grid(store: StateStore, sha: str, grid: Measurement) -> Measurement | str:
    """A stored measurement where it pairs with `grid` over the grid's own window and under its
    reading, or why it does not.

    The window is asked beside `pairs` because the blocks and folds are cut from each run's own
    window (`CardRun.folds`) while its period ends hold only the periods that held a point: a
    window moved across days that held none — an end moved from a Friday to the Sunday after it,
    a start on a holiday — keeps every period end and cuts every block over another span. The
    reading is asked after both (`_reading`), because `pairs` asks only what makes two numbers
    comparable period for period and not whether they are one number: a card struck at another
    capital or charged under another venue model strikes its returns at the grid's instants all
    the same.
    """
    try:
        measured = _measurement(store, sha)
        if measured.objective.id != grid.objective.id:
            return OTHER_OBJECTIVE
        if not measured.pairs(grid) or measured.run.window != grid.run.window:
            return OFF_GRID
        if _reading(measured) != _reading(grid):
            return OTHER_READING
        return measured
    except Exception:
        return UNREADABLE


def trial_series(
    store: StateStore, hyp_id: str, subject_sha: str, folds: int
) -> TrialSeries | None:
    """The search behind a card as per-period atoms on the card's own grid: every trial
    `trial_folds` would make a row of, read period by period for the statistic the grid's
    objective is the fold mean of (`kanso.criteria.reality.atoms`) on each run as the objective
    reads it (`Objective.basis`), beside the run they are all differenced against, read as
    the objective reads that run (`Objective.against_basis`).

    The grid is the newest card of `subject_sha` among the hypothesis's own cards, as for
    `trial_folds`, and its folds `folds` equal calendar spans of its window. `None` comes back
    where a resample could not stand on that grid: the card kept no measurement, or one this
    build cannot read; a relative or benchmark objective whose run against does not close its
    periods at the grid's instants, since a resample draws the two period by period; a fold
    holding no period, or a trade closing in none. A trial whose own measurement cannot be read
    as atoms makes no row and counts as `unreadable`. Every other exclusion is `trial_folds`'
    own, and every carded trial that made no row is still a draw of the search: the caller
    prices it from `covered`, the family's candidate cards whose bytes a row holds, beside the
    count it prices the search by.

    Each trial's measurement is decoded only once it is wanted and reduced to its atoms at
    once, so what is held at a time is the rows' atoms and one trial's measurement.
    """
    newest = _newest(store, hyp_id, subject_sha)
    if newest is None or newest["measured_sha"] is None:
        return None
    try:
        grid = _measurement(store, str(newest["measured_sha"]))
        if isinstance(grid.run, ForecastRun):
            return _forecast_series(store, hyp_id, subject_sha, int(newest["card_id"]), grid, folds)
        objective = objectives()[grid.objective.id]
        against_run = (
            None
            if objective.mode == ABSOLUTE
            else grid.benchmark
            if objective.mode == BENCHMARK
            else grid.host
        )
        shape = reality.layout(grid.run, folds)
        if shape is None:
            return None
        if objective.mode != ABSOLUTE and (
            against_run is None or against_run.period_ends_ns != grid.run.period_ends_ns
        ):
            return None
        own = reality.atoms(objective.statistic, objective.basis(grid.traded), shape)
        against = (
            None
            if against_run is None
            else reality.atoms(objective.statistic, objective.against_basis(against_run), shape)
        )
        if own is None or (against_run is not None and against is None):
            return None
    except Exception:
        return None
    statistic = objective.statistic

    def atoms(sha: str) -> NDArray[np.float64] | str:
        """The atoms of one stored measurement on the grid, or why it has none."""
        found = _paired_on_grid(store, sha, grid)
        if isinstance(found, str):
            return found
        values = reality.atoms(statistic, objective.basis(found.traded), shape)
        return UNREADABLE if values is None else values

    trials, rows, excluded = _per_strategy(
        store, hyp_id, (int(newest["card_id"]), subject_sha, own), grid, atoms
    )
    keys = tuple(key for _, key, _ in rows)
    held = set(keys)
    return TrialSeries(
        statistic=statistic,
        own=np.stack([values for _, _, values in rows]),
        against=against,
        layout=shape,
        subject=keys.index(subject_sha),
        keys=keys,
        covered=sum(1 for row in trials if str(row["strategy_sha"]) in held),
        excluded=excluded,
    )


def _forecast_series(
    store: StateStore, hyp_id: str, subject_sha: str, card_id: int, grid: Measurement, folds: int
) -> TrialSeries | None:
    """`trial_series` on a forecast's grid: each trial's atoms `skill + u` at every scored
    origin (`kanso.criteria.skill.atoms`) on its grid of `folds` folds at its ladder of lags,
    absolute, so read beside no run against; `None` where a fold of the grid holds no scored
    origin, or where `folds` is not the count its reference was struck on."""
    reading = grid.forecast
    assert reading is not None
    laid = skill.grid(reading.run, folds)
    if laid is None:
        return None
    own = skill.atoms(reading.run, reading.reference, laid)
    if own is None:
        return None

    def atoms(sha: str) -> NDArray[np.float64] | str:
        """The atoms of one stored forecast on the grid, or why it has none."""
        found = _paired_on_grid(store, sha, grid)
        if isinstance(found, str):
            return found
        theirs = found.forecast
        assert theirs is not None  # a forecast pairs with forecasts alone
        values = skill.atoms(theirs.run, theirs.reference, laid)
        return UNREADABLE if values is None else values

    trials, rows, excluded = _per_strategy(store, hyp_id, (card_id, subject_sha, own), grid, atoms)
    keys = tuple(key for _, key, _ in rows)
    held = set(keys)
    return TrialSeries(
        statistic=skill.STATISTIC,
        own=np.stack([values for _, _, values in rows]),
        against=None,
        layout=laid,
        subject=keys.index(subject_sha),
        keys=keys,
        covered=sum(1 for row in trials if str(row["strategy_sha"]) in held),
        excluded=excluded,
    )


def _reading(measured: Measurement) -> tuple[object, ...]:
    """The reading a stored run states it was struck under and `Measurement.pairs` does not
    ask: the capital it opened at, its account currency and the venue model each of its fills
    was charged under; for a forecast, which fills nothing, the reference it was scored
    against, the panel that reference was struck on and the builder that built the panel."""
    run = measured.run
    if isinstance(run, ForecastRun):
        reference = measured.forecast
        assert reference is not None
        return (run.reference_sha, reference.reference.panel_sha, reference.reference.builder)
    return (run.capital, run.currency, run.venue_model)


def signature(run: CardRun, hourly: bool = False) -> Signature:
    """What `run` held on each UTC day it measured a period end in, and whether at its end;
    `hourly`, also in which hours of the day.

    The days are the run's period ends: the sessions two runs over the same window are
    both known to have measured. Each day is filled from both of the run's own records of
    a position. `CardRun.held` is what the runner extracted once per held instrument per
    period end, and marks its instrument and sign as held *at an end*. `CardRun.trades` is
    every position the run opened and closed, each carrying the instants it spanned, and
    marks each day it was open on — unless that instrument and sign were already held at
    an end of that day, which would say nothing new.

    The two marks are kept apart rather than merged, and that is the whole of the design.
    Merged, a day would read "something was held", and two daily strategies whose only
    difference is whether they carry the position over the close would read alike: measured
    on the demo, the card scoring 9.99 and the card scoring 3.15 matched on every session.
    Kept apart, the reading is strictly finer than sampling the ends alone — two runs that
    differed under that reading differ under this one, because their end marks differ —
    while a hypothesis that is flat at every end, and had no signature at all before, is
    now told apart by what it held during the day.

    Only the sign of a quantity enters, because a size is a parameter and a parameter is
    what a signature exists to see through; a day the book flipped carries both signs,
    since what was held over the day is the bet and the order is a detail.

    The days are taken from the period ends and then widened by the days the holdings
    themselves fall on, before the second reading is seeded from them — the runner samples
    `held` at the period ends and no other instant, so the widening is unreachable today,
    and seeding the two dicts from the same keys is what keeps it a widening rather than a
    `KeyError` if that ever stops being true.

    `hourly` is the reading for a hypothesis held under a day (`loop.Setup.hourly`). A
    position's spans then mark the day with each UTC hour it was open in, the first and the
    last included, so the same name on the same side between 10:00 and 11:00 and between
    13:00 and 14:00 are two books, and so are one clip a day and twenty spread through it —
    and a span marks its hours on a day it was also held at an end of, since when it was
    opened is news there too. The days stay the keys, so `[research] redundant_pct` is still a
    share of sessions: keyed by the hour, the flat hours of a scalper's day would outvote the
    one it traded in.
    """
    ends: dict[date, set[tuple[str, int]]] = {day_of(ts): set() for ts in run.period_ends_ns}
    for held in run.held:
        ends.setdefault(day_of(held.ts_ns), set()).add((held.instrument_id, _sign(held.qty)))
    grain = NS_PER_HOUR if hourly else NS_PER_DAY
    during: dict[date, set[tuple[str, int, int]]] = {day: set() for day in ends}
    for trade in run.trades:
        for step in range(trade.opened_ns // grain, trade.closed_ns // grain + 1):
            at = step * grain
            if day_of(at) in during:
                hour = at % NS_PER_DAY // NS_PER_HOUR
                during[day_of(at)].add((trade.instrument_id, _sign(trade.qty), hour))
    return {
        day.isoformat(): sorted(
            [[name, sign, True] for name, sign in held]
            + [
                [name, sign, False, hour] if hourly else [name, sign, False]
                for name, sign, hour in during[day]
                if hourly or (name, sign) not in held
            ]
        )
        for day, held in sorted(ends.items())
    }


def _sign(qty: float) -> int:
    return 1 if qty > 0 else -1


@dataclass(frozen=True)
class Match:
    """Which stored signature a candidate matched, on how much of it, and what it earned.

    `earned` is the anchor's own metric, which is half of why the candidate is redundant
    and the half no reading of the two books can show. The refusal names it beside the
    candidate's, because "your result is already known" is a claim about two numbers and
    an operator is owed both.

    `agreed` is that second half: whether the candidate's own metric came out within the
    hypothesis's noise floor of `earned`. A match that agreed is a repeat and the loop
    refuses the turn; a match that did not is an ordinary discard that nonetheless held a
    book already measured, which is the one thing about it worth telling the next
    proposal. Both are recorded, because a book matched is a fact either way and the
    card has no column for it.
    """

    like: str
    matched: int
    shared: int
    earned: float
    agreed: bool

    @property
    def pct(self) -> float:
        return 100.0 * self.matched / self.shared


def record_signature(
    store: StateStore,
    run: RunRecord,
    sha: str,
    held: Signature,
    metric: float,
    measured: str,
) -> None:
    """Store what these bytes held under this run's pins, what they earned, and under what.

    The same bytes under the same pins and the same reading are written once: the second
    judging replaces the row, book and number together, because the same bytes over the
    same data measured the same way twice are one fact and not two. Under a second reading
    they are a second row and not a replacement — the reading is the fifth column of the
    key (`state/migrations/0008_signature_reading_is_a_key.sql`) — because the selection
    reads a row only under the reading it was measured with, so replacing would leave a
    run under the first reading with no anchor at all: an operator who sets
    `[research] folds = 3`, runs cards and sets it back to 4 would lose the four-fold
    anchor of every strategy re-judged in between.

    `metric` is the objective the card was just recorded with, so a stored book is never on
    record for a number no card carries, and `measured` is what that number was measured
    under (`loop.Setup.measured_under`) — the pins say which question was asked and this
    says which arithmetic answered it.
    """
    store.connection.execute(
        "INSERT OR REPLACE INTO signatures (strategy_sha, hyp_id, hypothesis_sha, snapshot_id,"
        " criteria_version, signature, sessions, metric, measured_under, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            sha,
            run.hyp_id,
            run.hypothesis_sha,
            run.snapshot_id,
            run.criteria_version,
            json.dumps(held, sort_keys=True),
            len(held),
            metric,
            measured,
            now().isoformat(),
        ),
    )


def matched_book(
    store: StateStore,
    run: RunRecord,
    held: Signature,
    pct: int,
    metric: float,
    floor: float,
    measured: str,
) -> Match | None:
    """The stored signature under this run's pins that `held` matches on at least `pct`
    percent of their shared days, and whether its own metric is within `floor` of
    `metric` — the closest one that agreed, else the closest one at all, the earlier on a
    tie — or `None` when no stored book was matched.

    The agreeing match is preferred over a closer one that disagreed, so reporting the
    second kind can never turn a repeat into a discard: a candidate matching one book on
    every day whose number moved and another on 96% of them whose number did not is the
    repeat it always was. The caller refuses only `agreed`, and records both — the
    argument for recording a repeat is the corner it fills in and the record the next run
    reads, and neither of those is about the number that came back.

    That preference is why the rows are read in two passes rather than one. `json.loads`
    of a stored book is what this function costs, and a row whose number disagreed can
    never beat an agreeing one however much of it matched, so the books outside the floor
    are parsed only when nothing inside it qualified. What that is worth is small and
    measured rather than argued: over the four largest pin groups of the live workspace of
    2026-09-18, driving this function on the books held out of each, a card costs 0.5 s to
    1.0 s against groups of 23 MB to 46 MB, and the second pass falls away on 0.2% to 7.4%
    of it. It is small because a pin group's numbers sit on top of each other — 88% to
    99.6% of the pairs within one group fall inside that hypothesis's floor, against the
    20% the same measurement gives over a whole hypothesis's numbers — and because the
    second pass falls away exactly when an agreeing row matched, which is most of the
    time: over the period in which any book was on record at all, 63.7% of `sox_main_b`'s
    judged candidates found an agreeing anchor, and 84.9% to 94.1% of the other four
    hypotheses' did. An earlier reading of this put `sox_main_b` at 9%, by counting the
    3,043 of its 3,228 cards that were judged before the first signature row existed
    (`2026-09-18T01:16:57Z`); a candidate that matched nothing because the table was empty
    measures the table and not the matcher.
    What a card pays here is the size of the pool and the shape a book is parsed into, and
    neither is the ordering. Every judged card stores its book (`record_signature`), so the
    pool under one set of pins grows by a book for each strategy judged under them, and
    nothing bounds it: a bound on what a card compares against changes which repeats are
    refused, which makes it a decision about the rule and not an optimisation.

    Both clauses make the refusal, because the premise is both clauses. Two strategies
    that held the same book on nearly every shared day made the same bets, and the
    inference drawn from that is that they earned the same result; only the first half
    was ever checked, and the second was asserted. It does not need to be: the objective
    is computed before this is asked, so the claim can be tested at the cost of one
    number per stored book.

    Measured against the live workspace of 2026-09-18, over the 3,092 candidates its five
    refusing hypotheses turned away, with each hypothesis's median card standard error
    standing in for the candidate's own. Where the daily book determines the number the
    premise holds and the rule does not move: `sox_drag_budget`, whose thesis is a
    vol-target budget with a cash-withholding cap, refused 1,151 candidates of which 1,090
    matched one anchor scoring 0.4674, and their own scores sat a median 0.0039 and at most
    0.0931 from it against a floor of 0.2713 — so none of the 1,151 is admitted, and a size
    that moved no result is still not an experiment. `sox_drag` 0 of 742, `sox_main_b` 1 of
    325, `sox_dir` 31 of 549. Where it does not, the premise fails outright: `sox_touch` is
    intraday on a per-trade edge, and its 289 candidates matching anchor `ce5ef34` scored
    -18.780 .. 9.179 against that anchor's -4.5452 and a floor of 10.116, a median 9.096
    away and 74 of its 325 refusals further than the floor. 106 of 3,092 in all: the rule
    refuses a repeat as it did, and stops refusing a measurement that disagreed with what
    it was called a repeat of.

    `floor` is struck from the candidate's own standard error, not the anchor's, which is
    on record here and unread. A stored book carries its number and not what it was
    measured from, so the pairing the keep rule reads between a candidate and the run's
    best has nothing to read here.

    Every signature stored under the pins is a candidate, the best card's included: the
    caller applies the keep rule first, so what reaches here has already failed to beat
    the best, and matching it is the strongest reason of all to refuse the candidate. Two
    signatures with no day in common match nothing, and a stored book carrying no metric
    is nothing to compare against: a premise that cannot be tested has not been met, so it
    is no anchor (`state/migrations/0006_signature_metric.sql`).

    A stored number is refused the same way when it was not measured under what this run
    measures under. The four pins fix the question and the data; they do not fix the
    capital, the folds, the return period, the cost model or the host version an attached
    construct is differenced against, and every one of those moves a number while every
    pin stands still (`loop.Setup.measured_under`). So `measured` is a fifth term of the
    selection rather than a check on the rows it returns: an anchor is a row measured the
    way this card was, and `= ?` is false for the NULL a row written before the column
    carries, which is the reading that column's migration states.
    """
    rows = store.connection.execute(
        f"SELECT strategy_sha, signature, metric FROM signatures WHERE{_UNDER_PINS}"
        " ORDER BY created_at, rowid",
        _under(run, measured),
    ).fetchall()
    within: list[sqlite3.Row] = []
    beyond: list[sqlite3.Row] = []
    for row in rows:
        if row["metric"] is None:
            continue
        (within if abs(metric - float(row["metric"])) <= floor else beyond).append(row)
    agreeing = _closest(held, within, pct, agreed=True)
    return agreeing if agreeing is not None else _closest(held, beyond, pct, agreed=False)


_UNDER_PINS: Final = (
    " hyp_id = ? AND hypothesis_sha = ? AND snapshot_id = ? AND criteria_version = ?"
    " AND measured_under = ?"
)
"""The selection `matched_book` reads its pool by: a run's four pins and one reading."""


def _under(run: RunRecord, measured: str) -> tuple[str, ...]:
    return (run.hyp_id, run.hypothesis_sha, run.snapshot_id, run.criteria_version, measured)


def books(store: StateStore, run: RunRecord, measured: str) -> int:
    """How many stored books under this run's pins and the reading `measured` carry a
    number: the pool `matched_book` chooses an anchor from.

    A repeat check made against an empty pool matched nothing because there was nothing to
    match, and a caller reporting that check says so with this count rather than letting
    "matched nothing" read as a pass.
    """
    row = store.connection.execute(
        f"SELECT COUNT(*) FROM signatures WHERE{_UNDER_PINS} AND metric IS NOT NULL",
        _under(run, measured),
    ).fetchone()
    return int(row[0])


def stored_metric(store: StateStore, run: RunRecord, sha: str, measured: str) -> float | None:
    """The number `sha`'s book was stored with under this run's pins and the reading
    `measured`, or `None` when it was not judged under both.

    What a number struck under that reading is set beside: the same strategy measured under
    another reading — other folds, capital, cost model or host version — is another number
    and is not this one.
    """
    row = store.connection.execute(
        f"SELECT metric FROM signatures WHERE strategy_sha = ? AND{_UNDER_PINS}",
        (sha, *_under(run, measured)),
    ).fetchone()
    return None if row is None or row["metric"] is None else float(row["metric"])


def _closest(held: Signature, rows: list[sqlite3.Row], pct: int, *, agreed: bool) -> Match | None:
    """The row of `rows` whose book `held` matches on the largest share of their shared
    days, the earlier on a tie, or `None` when none of them reaches `pct`.

    Called twice by `matched_book`, over the rows whose numbers agreed with the
    candidate's and then over the rest, which is what keeps the second parse out of the
    common case: the ranking prefers an agreeing match to any disagreeing one, so once one
    agreeing row qualifies no row of the other set can win, and `json.loads` is the cost
    of this function. The rows arrive in the order the selection put them in, so the
    strict `>` leaves a tie with the row stored first.
    """
    closest: Match | None = None
    for row in rows:
        stored: Any = json.loads(str(row["signature"]))
        shared = held.keys() & stored.keys()
        if not shared:
            continue
        matched = sum(1 for day in shared if held[day] == stored[day])
        found = Match(str(row["strategy_sha"]), matched, len(shared), float(row["metric"]), agreed)
        if found.pct >= pct and (closest is None or found.pct > closest.pct):
            closest = found
    return closest


_LIVE_PINS: Final = (
    "SELECT hyp_id, hypothesis_sha, snapshot_id, criteria_version FROM runs"
    " WHERE ended_at IS NULL"
    " UNION"
    " SELECT runs.hyp_id, runs.hypothesis_sha, runs.snapshot_id, runs.criteria_version"
    " FROM runs JOIN hypotheses ON hypotheses.hyp_id = runs.hyp_id"
    " WHERE hypotheses.status != 'retired' AND runs.hypothesis_sha = hypotheses.hypothesis_sha"
    " AND runs.criteria_version = :criteria"
    " AND runs.started_at = (SELECT MAX(newer.started_at) FROM runs AS newer"
    " WHERE newer.hyp_id = runs.hyp_id AND newer.hypothesis_sha = runs.hypothesis_sha"
    " AND newer.criteria_version = runs.criteria_version)"
)
"""The pins a signature can still be selected under: see `superseded`."""

_SUPERSEDED: Final = (
    f"(hyp_id, hypothesis_sha, snapshot_id, criteria_version) NOT IN ({_LIVE_PINS})"
)


@dataclass(frozen=True)
class Superseded:
    """The stored books no run can select any more: how many, how large, and how many stay.

    `size` is the bytes of the books themselves; the pages deleting them frees hold a
    little more."""

    rows: int
    size: int
    kept: int


def superseded(store: StateStore, criteria: str) -> Superseded:
    """The signatures stored under pins no run can be given, with `criteria` the criteria
    version a run begun now would be pinned to (`criteria.library.criteria_version`).

    `matched_book` selects by a run's own pins and nothing else, so a row is reachable only
    while some run can carry its four. An open run carries its own until it ends, whatever
    it was begun under. A run begun now carries the file its hypothesis is registered under
    — `research begin` refuses any other — the criteria this kanso judges by, and the newest
    snapshot that covers its universe; so of a hypothesis's ended runs only the newest under
    that file and those criteria can share pins with the next one, and only when no newer
    covering snapshot has been taken since — a newer one leaves its rows kept and
    unreachable, which errs the safe way. A retired hypothesis begins nothing. Every row
    under any other pins is superseded: under a file since re-pinned, a criteria version
    since upgraded, a snapshot a newer run of the same file and criteria moved past, or a
    retired hypothesis.

    Superseded is not unrecoverable. Content addressing makes a pin a fact about bytes, so
    re-pinning a file's earlier bytes, reinstalling an earlier kanso or `hyp resume` on a
    retired hypothesis hands the old pins out again; a row pruned before that is a book the
    next run re-earns one card at a time, which is what `0004_signatures_reread.sql` cost
    every workspace once. Nothing already recorded depends on a row — no card, trial count,
    best or certificate; only the redundancy check of cards still to come reads the table.

    Every reading under a live pin is kept, since `record_signature` keeps them apart on
    purpose, and two runs of one file and criteria begun at the same instant are both the
    newest and both keep theirs.
    """
    row = store.connection.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(LENGTH(CAST(signature AS BLOB))), 0) AS size"
        f" FROM signatures WHERE {_SUPERSEDED}",
        {"criteria": criteria},
    ).fetchone()
    total = int(store.connection.execute("SELECT COUNT(*) FROM signatures").fetchone()[0])
    return Superseded(rows=int(row["n"]), size=int(row["size"]), kept=total - int(row["n"]))


def prune(store: StateStore, criteria: str) -> int:
    """Delete the signatures `superseded` counts, and return how many went."""
    cursor = store.connection.execute(
        f"DELETE FROM signatures WHERE {_SUPERSEDED}", {"criteria": criteria}
    )
    return int(cursor.rowcount)


def cards_of(store: StateStore, hyp_id: str) -> list[Card]:
    """Every card of every run of this hypothesis, in the order they were recorded."""
    rows = store.connection.execute(
        "SELECT * FROM cards WHERE hyp_id = ? ORDER BY card_id", (hyp_id,)
    ).fetchall()
    return [_card(row) for row in rows]


NO_VENUE_MODEL: Final = "{}"
"""What the `venue_model` column of a forecast's card or certificate holds: it fills nothing, so
it was charged under no venue model, and the column reads back as none."""

_DIGEST: Final[TypeAdapter[Digest]] = TypeAdapter(Digest)


def _digest(value: object) -> Digest | None:
    """A card's stored digest, read by its `kind`; `None` for a card that stored none."""
    return None if value is None else _DIGEST.validate_python(json.loads(str(value)))


def _run(row: sqlite3.Row) -> RunRecord:
    return RunRecord.model_validate({name: row[name] for name in _RUN_COLUMNS})


def _card(row: sqlite3.Row) -> Card:
    gates: Any = json.loads(str(row["gate_results"]))
    model: Any = json.loads(str(row["venue_model"]))
    tags: Any = json.loads(str(row["tags"]))
    return Card(
        run_id=str(row["run_id"]),
        lane=str(row["lane"]),
        strategy_sha=str(row["strategy_sha"]),
        metric=float(row["metric"]),
        metric_se=float(row["metric_se"] or 0.0),
        n_trials=int(row["n_trials"]),
        n_trades=int(row["n_trades"]),
        n_forecasts=int(row["n_forecasts"]),
        wall_s=float(row["wall_s"]),
        peak_mem_gb=float(row["peak_mem_gb"] or 0.0),
        status=str(row["status"]),  # type: ignore[arg-type]
        desc=str(row["description"]),
        aligned=bool(row["aligned"]),
        tags=list(tags),
        gate_results=[GateResult.model_validate(gate) for gate in gates],
        crash_tail=None if row["crash_tail"] is None else str(row["crash_tail"]),
        venue_model=VenueModel.model_validate(model) if model else None,
        created_at=datetime.fromisoformat(str(row["created_at"])),
        digest=_digest(row["digest"]),
        measured_sha=None if row["measured_sha"] is None else str(row["measured_sha"]),
    )
