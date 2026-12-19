"""How many times a hypothesis's lineage has already looked at its certification window, and
how many readings of its search the correction has made.

A certification window is the one sample research never saw, and every certificate reads it:
pass or fail, the verdict is a look, and a lineage that looks again — a new best, a replan,
an engine upgrade's re-certification, a sibling written after the first failed — is drawing
again from the same sample. Nothing about a certificate's own gates counts the draws, so this
module does. The count is shown — to the planner when it plans (`PlanInputs.looks`), on the
certificate (`Certificate.holdout`), on `kanso status` — and judges nothing: every gate that
judges does so by the threshold the plan pins at any look, and a search correction that skips
judges a look by none and passes, so how high the bar sits at a later look stays the
planner's, at a replan. A certificate whose correction skipped is a look like any other. A
forecast's hold-out test, `holdout_skill`, is a gate that judges so: at every look it judges at
the plan's `max_p` over the size of the forecast family its hypothesis declares, one where it
declares none (`kanso.criteria.gates.forecast`). The sum over a lineage's looks of the level
each was judged at is struck here (`Looks.bound`) and shown beside the count — to the planner
(`PlanInputs.looks_bound`) and, with the certificate's own, on a forecast's certificate
(`Holdout.bound`): a lineage with no skill passes that test at one of its looks at most that
often, as far as the test holds its level, and the sum moves no level.

**A look is a certificate of the lineage that read a window intersecting this one, or a
forecast's recorded read of such a window that left no certificate.** The
lineage is the connected component of `derived_from` among registered hypotheses
(`kanso.research.records.lineage`): a sibling certified on the same window looked at the same
data, so it is counted, where `family` — ancestors only — would let each new sibling start
again at one. Every certificate of every member counts, under any plan version, engine,
pin or verdict, whose certification window — the `windows.certification` of the hypothesis
file its row names, its two bounds read by the schema's own `DateWindow` from the file as a
plain mapping, so a pin written under an older schema is still read and every spelling of a
day the schema admits reads as the day it admitted — intersects the window asked about.
Intersection rather than equality, so a re-pin that moves the window by a day does not reset
the count, and a re-pin onto a window wholly after it starts a new one once its subject is
read there (below). A row written before certificates recorded their pin names none and is
read under its hypothesis's pin as it stands; a row whose file the store does not hold, or
which declares no certification window that reads as one, cannot be shown to have looked
elsewhere and counts.

**The window asked about is the one the subject is read on.** Certification runs a card again
under the hypothesis file the research run that carded it pinned (`kanso.certify.run`), so
its certificate reads that file's certification window, which need not be the one its
hypothesis is registered under now: the window is no part of a hypothesis's scope, so a
re-pin that moves only the window keeps the best, and the best is certified on the window
of the run that carded it until a research run under the new pin cards those bytes again.
The planner and `kanso status` therefore count at the window of the file `subject_pin`
names — the newest card's run's, of the best or of the card a certification names — so the
next certificate of that subject is look `looks + 1`; a hypothesis with no best counts at
its own pinned window, which its first card's run will pin.

**A certificate that read no window is not a look.** On a snapshot that cannot support a
claim certification runs nothing and records every gate as failed with the snapshot's
reasons under `inadmissible` (`kanso.certify.run`); it read nothing of the window, so it is
left out. So is a forecast's whose research gates refused it, which is written with the window
unread and says so under `unread`. A stall spared by its search correction writes no
certificate and is no look either.

**A forecast's read is recorded before it is made.** A certificate cannot record every look: a
run that dies in the window — its forecaster raised there, its process was killed — writes none.
So certification appends one `holdout_read` event before it reads a forecast's window
(`record_read`), naming the certification the read belongs to by the facts a repeat is refused
by (`Key`) and no number of any kind. It is a look until a certificate of that key that read the
window stands for it, and one look however many runs of that certification died. It adds nothing
to the bound, since it certified nothing. A trading certification records no read, so one that
raises in its window is counted by nothing (`kanso.certify.run`).

The count itself is stored nowhere. It is struck from the certificates and the recorded reads
each time it is asked for, so certificates written before kanso counted looks count at once, and
the one a certificate records (`Certificate.holdout`) is what stood when it was written:
certification counts under the write lock its row is written under (`kanso.certify.run`).

**No judge reads the forward window.** The days from a hypothesis's `windows.forward.start` on
are read by no research or certification run, and this kanso runs no stage and no replay.
`kanso forecast next` hands the sessions held there to a forecaster as history, and no look is
counted for them. A `forward_read` event an earlier kanso's stage or replay recorded stays in the
store, read by nothing.

**A reading of the research window.** The search correction judges the search behind a subject
at every stall's precheck and on every certificate, each time on the research window and on
the draws the search had then; each judgement is a reading of the same search (`readings`),
struck from the `stalled` events and the certificates of the hypothesis and of every one it
derives from — the family whose cards the correction counts — as they stand. The correction
prices them itself (`kanso.criteria.gates.priced`): they are counted here, and nothing about
them is stored but what each reading already recorded.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, MutableMapping, Set
from dataclasses import dataclass
from datetime import date
from math import fsum
from typing import TYPE_CHECKING, Any, Final

import yaml

from kanso.criteria.context import Reading
from kanso.errors import ValidationError
from kanso.research import records
from kanso.schemas import DateWindow, Holdout
from kanso.schemas.certification import HOLDOUT_SKILL

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore

__all__ = [
    "INADMISSIBLE",
    "READ",
    "UNREAD",
    "Declared",
    "Key",
    "Look",
    "Looks",
    "Reading",
    "Window",
    "certification_window",
    "intersect",
    "looks",
    "read_no_window",
    "readings",
    "record_read",
    "subject_pin",
    "window_of",
]

INADMISSIBLE: Final = "inadmissible"
"""The evidence key a gate failed on a snapshot that cannot support a claim records its
reasons under: a certificate whose every gate carries it read no window."""

UNREAD: Final = "unread"
"""The evidence key a forecast's window gates record the research gates that refused it under: a
certificate with a gate that carries it read no window."""

READ: Final = "holdout_read"
"""The event a forecast's read of its certification window is recorded as, before it is made."""

Window = tuple[date, date]

Declared = MutableMapping[object, Mapping[str, object] | None]
"""The `windows` each pinned file declares, by pin, as the files were read: a caller reading
the windows of many files — `kanso status` — passes one, so each file is parsed once."""

STALLED: Final = "stalled"
"""The event a stall is recorded as, its precheck in its detail: the scheduler's `STALLED`,
named here because the scheduler imports this module."""

THRESHOLDS: Final = ("min_probability", "min_dsr")
"""The evidence keys a search correction records its plan's threshold under."""


@dataclass(frozen=True)
class Key:
    """The certification one read of a window belongs to: what
    `kanso.certify.certificate.refuse_repeat` tells two apart by."""

    hyp_id: str
    strategy_sha: str
    hypothesis_sha: str
    plan_version: int
    nautilus_version: str


@dataclass(frozen=True)
class Look:
    """One look at the window: whose, of which bytes, under which plan and when — never what it
    found. The count is shown to the planner (`kanso.certify.plan`), which is never shown a
    result, so nothing a look carries is one. `level` is a plan's number, not a result: what its
    hold-out test judged at, one where it skipped, which passes, and `None` where it made no
    such test — a trading certificate, or a recorded read that left no certificate."""

    hyp_id: str
    sha7: str
    plan_version: int
    created_at: str
    level: float | None = None


@dataclass(frozen=True)
class Looks:
    """The looks a lineage has already taken at one certification window."""

    window: Window
    lineage: tuple[str, ...]
    prior: tuple[Look, ...]

    @property
    def look(self) -> int:
        """Which look the next certificate at this window is: one more than those taken."""
        return len(self.prior) + 1

    @property
    def bound(self) -> float:
        """The most often a lineage with no skill passes a hold-out test at one of these looks:
        the sum of the level each was judged at, at most one."""
        return min(1.0, fsum(look.level or 0.0 for look in self.prior))

    def holdout(self, level: float | None = None) -> Holdout:
        """What the next certificate at this window records about the looks before it. `level` is
        what its own hold-out test judged at, which its bound adds; a certificate that made no
        such test states no bound."""
        start, end = self.window
        return Holdout(
            window_start=start,
            window_end=end,
            look=self.look,
            lineage=list(self.lineage),
            bound=None if level is None else min(1.0, self.bound + level),
        )


def record_read(store: StateStore, key: Key) -> None:
    """Record that the certification `key` is about to read its window (module docstring)."""
    store.event(
        READ,
        key.hyp_id,
        {
            "strategy_sha": key.strategy_sha,
            "hypothesis_sha": key.hypothesis_sha,
            "plan_version": key.plan_version,
            "nautilus_version": key.nautilus_version,
        },
    )


def looks(
    store: StateStore,
    hyp_id: str,
    window: Window,
    *,
    own: Key | None = None,
    linked: Mapping[str, Set[str]] | None = None,
    pinned: MutableMapping[object, Window | None] | None = None,
    declared: Declared | None = None,
) -> Looks:
    """The looks `hyp_id`'s lineage has taken at a certification window intersecting `window`:
    its certificates that read one, then each recorded read that left no such certificate, at
    the instant it was first recorded. `own` is the certification about to be recorded, whose
    own read is its look and not one before it.

    A caller asking about many hypotheses at once — `kanso status`, one row each — passes the
    graph `records.links` read once as `linked`, and one `pinned` for every call, which holds
    the windows already read by pin and gains those read here, so each registered file is
    parsed once rather than once per hypothesis asked about — and one `declared`, where it reads
    other windows of the same files, so a file is parsed once for all of them."""
    lineage = records.lineage(store, hyp_id, linked)
    marks = ", ".join("?" for _ in lineage)
    pins = {
        str(row["hyp_id"]): row["hypothesis_sha"]
        for row in store.connection.execute(
            f"SELECT hyp_id, hypothesis_sha FROM hypotheses WHERE hyp_id IN ({marks})", lineage
        ).fetchall()
    }
    rows = store.connection.execute(
        "SELECT hyp_id, hypothesis_sha, strategy_sha, plan_version, nautilus_version, created_at,"
        f" gates FROM certificates WHERE hyp_id IN ({marks}) ORDER BY created_at, rowid",
        lineage,
    ).fetchall()
    windows: MutableMapping[object, Window | None] = {} if pinned is None else pinned
    prior: list[Look] = []

    def took(pin: object, look: Look) -> None:
        """Count a look taken under the hypothesis file `pin`, where its window is this one."""
        seen = window_of(store, pin, windows, declared)
        if seen is None or intersect(seen, window):
            prior.append(look)

    counted = {own}
    for row in rows:
        gates = json.loads(str(row["gates"]))
        if read_no_window(gate.get("evidence") or {} for gate in gates):
            continue
        key = _key(str(row["hyp_id"]), row)
        counted.add(key)
        took(
            key.hypothesis_sha or pins.get(key.hyp_id),
            _look(key, str(row["created_at"]), _tested_at(gates)),
        )
    for row in store.connection.execute(
        f"SELECT ts, subject, detail FROM events WHERE kind = ? AND subject IN ({marks})"
        " ORDER BY event_id",
        (READ, *lineage),
    ).fetchall():
        key = _key(str(row["subject"]), json.loads(str(row["detail"])))
        if key not in counted:
            counted.add(key)
            took(key.hypothesis_sha, _look(key, str(row["ts"]), None))
    return Looks(window=window, lineage=lineage, prior=tuple(prior))


def _key(hyp_id: str, held: Any) -> Key:
    """The certification a certificate's row or a recorded read's detail names."""
    return Key(
        hyp_id=hyp_id,
        strategy_sha=str(held["strategy_sha"]),
        hypothesis_sha=str(held["hypothesis_sha"]),
        plan_version=int(held["plan_version"]),
        nautilus_version=str(held["nautilus_version"]),
    )


def _look(key: Key, at: str, level: float | None) -> Look:
    return Look(
        hyp_id=key.hyp_id,
        sha7=key.strategy_sha[:7],
        plan_version=key.plan_version,
        created_at=at,
        level=level,
    )


def _tested_at(gates: Iterable[Mapping[str, Any]]) -> float | None:
    """The level a certificate's hold-out test judged at, one where it skipped, or `None` where
    the certificate names no such test."""
    for gate in gates:
        if gate["id"] == HOLDOUT_SKILL:
            return 1.0 if gate.get("skipped") is not None else float(gate["evidence"]["level"])
    return None


def readings(store: StateStore, hyp_id: str, gate: str) -> tuple[Reading, ...]:
    """Every reading at which the search correction `gate` has already judged `hyp_id`'s
    search, one per count of draws, by count: at a count read more than once, the lowest level
    any reading there was struck at.

    The readings are those that judged — a stall's precheck, recorded on the `stalled` event
    of the hypothesis or of any it derives from, or a certificate of theirs; a reading that
    skipped judged nothing and is none. The family is `records.family`, the set whose cards
    the correction counts, so a reading of an ancestor's search is a reading of this one,
    exactly where the ancestor stopped searching before this one was drafted and a little
    short of its price where it went on. The store is read as it
    stands, outside the lock a look is counted under, so two certifications of one family
    judged at once do not price each other. A precheck recorded before stalls listed every
    reading is read off the one reading its own keys state; a detail kanso did not write — a
    key missing, a count that is not a whole number, a level outside nought and one — reads as
    no reading, never as an exception. The certificate a passing precheck leads to is struck
    at its precheck's count, so the two are one reading."""
    family = records.family(store, hyp_id)
    marks = ", ".join("?" for _ in family)
    entries: list[tuple[object, object, object]] = []
    for row in store.connection.execute(
        f"SELECT detail FROM events WHERE kind = ? AND subject IN ({marks})", (STALLED, *family)
    ).fetchall():
        checked = _object(row["detail"]).get("precheck")
        if not isinstance(checked, dict):
            continue
        listed = checked.get("gates", [checked])
        for entry in listed if isinstance(listed, list) else []:
            if isinstance(entry, dict):
                entries.append((entry.get("gate"), entry.get("judged"), entry.get("evidence")))
    for row in store.connection.execute(
        f"SELECT gates FROM certificates WHERE hyp_id IN ({marks})", family
    ).fetchall():
        listed = _parsed(row["gates"])
        for entry in listed if isinstance(listed, list) else []:
            if isinstance(entry, dict):
                entries.append(
                    (entry.get("id"), entry.get("skipped") is None, entry.get("evidence"))
                )
    lowest: dict[int, float] = {}
    for named, judged, evidence in entries:
        if named != gate or judged is not True or not isinstance(evidence, dict):
            continue
        count, level = evidence.get("trials"), _level(evidence)
        if isinstance(count, int) and not isinstance(count, bool) and count > 0 and level:
            lowest[count] = min(level, lowest.get(count, level))
    return tuple(Reading(count, level) for count, level in sorted(lowest.items()))


def _level(evidence: Mapping[str, object]) -> float | None:
    """The level a reading was struck at, or `None` where its evidence states none."""
    for key in ("level", *THRESHOLDS):
        found = evidence.get(key)
        if isinstance(found, int | float) and not isinstance(found, bool) and 0 < found < 1:
            return float(found)
    return None


def _parsed(text: object) -> object:
    """A JSON column as written, or `None` where it does not parse."""
    try:
        return json.loads(str(text))
    except ValueError:
        return None


def _object(text: object) -> Mapping[str, object]:
    """A JSON column that holds an object, or an empty one where it holds anything else."""
    found = _parsed(text)
    return found if isinstance(found, dict) else {}


def subject_pin(store: StateStore, hyp_id: str, sha: object, pin: object) -> object:
    """The hypothesis file a certificate of the bytes `sha` reads its certification window
    from: the one the run that made the newest card of them pinned, as certification pins its
    subject (`kanso.certify.run.subject_run`). `pin`, the hypothesis's own, where `sha` is
    `None` — a hypothesis with no best has no card to certify, and its next is carded under
    its own pin — or names no card of it."""
    if sha is None:
        return pin
    row = store.connection.execute(
        "SELECT r.hypothesis_sha FROM cards c JOIN runs r ON r.run_id = c.run_id"
        " WHERE c.hyp_id = ? AND c.strategy_sha = ? ORDER BY c.card_id DESC LIMIT 1",
        (hyp_id, str(sha)),
    ).fetchone()
    return pin if row is None else row["hypothesis_sha"]


def window_of(
    store: StateStore,
    pin: object,
    pinned: MutableMapping[object, Window | None],
    declared: Declared | None = None,
) -> Window | None:
    """`certification_window` of `pin`, read once into `pinned` and from it after."""
    if pin not in pinned:
        pinned[pin] = certification_window(store, pin, declared)
    return pinned[pin]


def certification_window(
    store: StateStore, pin: object, declared: Declared | None = None
) -> Window | None:
    """The certification window a pinned hypothesis file declares.

    The file is read as a plain mapping, so a pin written under an older schema is still read,
    and its two bounds by the schema's own `DateWindow`, so every spelling of a day the schema
    admitted the file with — a date, a midnight timestamp, quoted or not, with a zone or none —
    reads as the day it admitted. `None` for no pin, a file the store does not hold or that
    does not read, and one that declares no certification window or one `DateWindow` refuses:
    none of them shows where its certificate looked.
    """
    span = _window(store, pin, "certification", declared)
    if span is None:
        return None
    try:
        read = DateWindow.model_validate({"start": span.get("start"), "end": span.get("end")})
    except ValidationError:
        return None
    return read.start, read.end


def _window(
    store: StateStore, pin: object, name: str, declared: Declared | None
) -> Mapping[str, object] | None:
    """The window `name` a pinned hypothesis file declares, as a plain mapping, its file read
    once into `declared` where one is passed; `None` for no pin, a file the store does not hold
    or that does not read, and one declaring none."""
    if declared is None:
        windows = _windows(store, pin)
    else:
        if pin not in declared:
            declared[pin] = _windows(store, pin)
        windows = declared[pin]
    span = None if windows is None else windows.get(name)
    return span if isinstance(span, dict) else None


def _windows(store: StateStore, pin: object) -> Mapping[str, object] | None:
    """The `windows` a pinned hypothesis file declares, read as a plain mapping."""
    if not pin or not store.has_blob(str(pin)):
        return None
    try:
        found = yaml.safe_load(store.get_blob(str(pin)).decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError):
        return None
    windows = found.get("windows") if isinstance(found, dict) else None
    return windows if isinstance(windows, dict) else None


def intersect(one: Window, other: Window) -> bool:
    """Whether two closed spans of days share a day."""
    return one[0] <= other[1] and other[0] <= one[1]


def read_no_window(evidence: Iterable[Mapping[str, object]]) -> bool:
    """Whether a certificate whose gates recorded this evidence ran no window, and so is no
    look: every one failed on a snapshot that cannot support a claim, or one says a forecast's
    window was left unread. A certificate names at least one gate."""
    found = list(evidence)
    return all(INADMISSIBLE in each for each in found) or any(UNREAD in each for each in found)
