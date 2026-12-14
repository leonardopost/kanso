"""The driver: propose, apply, evaluate, repeat, for as long as the operator lets it.

This is autoresearch. It begins a run if the hypothesis has none, then asks a model for
the next single change to `strategy.py`, applies it, and evaluates the result as one card
— the same card an operator gets by editing the file by hand, through the same function.
There is no second evaluation path, so nothing the driver produces is judged more kindly
than something a person produced.

Five rules make the loop finite in effort while remaining infinite in time.

**A proposal is a diff, and a diff that does not fit is a wrong answer.** The model is
given the file's exact bytes and returns a unified diff over them. Applying it happens
here, in-package, on lines: a diff that does not apply, that names another file, or that
leaves the file unchanged is invalid output and takes the router's retry ladder, exactly
as a malformed JSON object would. So is one that produces bytes the hypothesis has already
carded under the run's pins — the same file, the same hypothesis, the same snapshot, the
same criteria — because a card is a deterministic function of those and a second one
would only repeat the first while counting as a second trial. The refusal names the card
it repeats. None of these becomes a card, so a wasted answer costs a call rather than a
trial. A ladder that runs out having judged a repeat anywhere in it is a *miss*: the model
was asked three times and reached for a change already tried at least once, which is what a
discard says too, so it counts toward the stall exactly as a discard does and is recorded
as an event rather than a card. A ladder that runs out without ever proposing a repeat —
answers that do not apply, or do not parse — is still a failure of the step. A candidate
that ran and held the same book as a strategy already judged under the pins is refused by
the loop after the backtest rather than before it, and is not the same kind of thing: it
cost the engine time and produced a real number, so it is a card with a status of its own,
it counts as a trial and it enters the coverage. It is a card in every count a card is in:
it advances the drift clock, and the diff that produced it is what the next turn is shown
as `last_diff`. What it costs is the turn — it counts toward the stall like a discard —
and the `redundant` event carries the one fact the card cannot, which is the card it
repeated. A candidate that held such a book and moved the number past the floor is not
refused at all; it appends a `same_book` event instead, and the next proposal is shown the
two kinds in one list with `repeat` saying which.

**A crash buys a repair, and only so many.** A card that raised spent a proposal and
returned nothing: the idea in it was never judged, because it never ran. Measured in a
live workspace, five consecutive crashes on one hypothesis were five state-handling slips
— `'dict' object has no attribute 'append'`, an `InstrumentId` given as a `str`, an
attribute read before it was set — on ideas straight out of that hypothesis's own declared
families, and not one of the five was ever judged. So the turn after a crash is a repair:
the proposer is given the traceback and the diff that produced it, over the file it now
holds, and asked to make the same change with the fault fixed. `REPAIRS` of them, then the
idea is dropped and the next turn asks for a new one — a proposer that cannot fix its own
`AttributeError` in two goes is not going to, and the run has other things to try. A card
the runner killed for its memory or its clock is a crash with no fault in its code to fix:
it carries a failed `resources` verdict, it is owed no repair and it ends a streak of
crashes as any other card does. Before this a kill was owed two repairs like any crash,
and the proposer was shown the word `memory` or `budget` as the end of its traceback.

**Context is bounded, not summarised.** The stable half of the prompt — the program, the
hypothesis, the objective's definition, what the hypothesis tried under earlier pins, and
the directions its earlier runs were rewound for — is byte-identical on every call of a run,
so a provider cache hits; the moving half is the
current file, the last `context_cards` times `cards_per_turn` cards of the hypothesis under
the run's pins — so a proposer asked for eight diffs a turn remembers as many turns as one
asked for one, where twenty cards were two and a half turns of eight — across runs, so a
run that begins after a stall is not shown a blank slate and made to re-walk the last run's
discards — the previous diff, the tail of a crash if the last card crashed with the repair
it owes, and the coverage table: every card under the pins, read back by the tags its
proposer gave it, as a count, the best score and its status, and the newest card per tag.
The recent cards say what was tried last; the coverage says what has been tried at all, in
a size that does not grow with the hypothesis.

Both stop at the pins, because the pins are what make two numbers one comparison — and the
criteria version is the package version and a digest of the criteria library, so every
release moves it, a performance patch as much as a new objective. Measured in a live
workspace on 2026-10-26: six lanes moved to 0.20.0 from runs begun under 0.18.0, with 23
cards behind the six hypotheses, three or four each and all discards, and each new run's
proposer was shown none of them and was free to propose every one again. So the stable half
also carries the *earlier* cards: those of the same hypothesis file under another snapshot
or another criteria version, the newest as many as the recent window holds, each by what it
tried — its sha7, its status, its tags, its description, and the criteria version and
snapshot that were the pins of the run it was made in — and a count of all of them by tag. A
pin names the kanso a run began under, which is not always the one that scored the card: a
run is carded by whichever kanso is installed when its next card runs, so a run upgraded
between cards has later cards scored by the newer kanso under the older pin. No number: a
number is one comparison only with numbers struck under the same pins, and each of these was
struck under others, so none is a number this run can beat. Their ideas count and their
numbers do not, and they reach nothing that judges. They are fixed for the life of the run —
a hypothesis has one active run, and every card it adds is under that run's own pins — which
is why they sit in the half a provider caches rather than beside the recent cards. So do the
directions the hypothesis's earlier runs were rewound for, one line each — the run's tag,
whether it pinned other files than this run, and the reason the check gave — for the same
reason (`align.directions_before`). Nothing else of the hypothesis's history reaches the
proposer, however much of it exists: no card asked under another hypothesis file, no number
an earlier card was scored with, and no number measured on the certification window.

**The search has a phase, and the phase is a rule, not a mood.** Misses since the last
keep drive it: for the first `[research] local_cards` the proposer is asked for local
changes — a parameter, a threshold, a window — and for the next `structural_cards` a
change that moves no structure is refused on the ladder like a repeat, where structure is
the syntax tree of `strategy.py` with every constant blanked. Then local again, round
until a keep or a stall. The rule is stated in the instruction and the phase is a fact of
every call, because a refusal the proposer was never told about is a wasted ladder.

**Drift is checked on every keep and on a clock, never on suspicion.** Every keep — a card
that kept, or a turn on its kept slot — is put to the alignment check as it is made, and
every `align_every` cards the run is asked again whether it still tests the idea; a drift
rewinds it and carries on — carrying the reasons with it. On the clock alone a drift keep
was built on for up to `align_every` cards, each a trial `n_trials` counts, before a check
rewound it — counted in a live workspace on 2026-11-17, 37 `misaligned` rewinds against 61
keeps past the baseline — and a keep followed by a spell of misses could stall unjudged, be
certified and become the next run's base, which no check judges. After a keep's check the lane
holds bytes a check answered for, and every card that does not keep restores it to them, so
the clock asks no model unless the lane was written by hand: one `align_check` call per keep
the judge answers, never more than one per card. A keep whose check did not happen — a stop
came first, which ends the invocation there, or the judge could not answer — is owed
(`align.owed`), and the next invocation makes that check before it proposes anything; one
carded by hand and then written over with the base is judged on the run's best, which the
loop would have put back in the lane at its next card that does not keep. Each
check first asks whether the run is still open (`loop.ongoing`), so a `research end` that
landed between a keep and its check lets the lane go rather than failing it.

A rewound run told nothing walks back into the drift it was rewound for:
measured in a live workspace, one hypothesis was rewound four times in six hours for the
same complaint, because the file it resumed from said nothing about why the last one went.
So the drifts this run was rewound for reach the next proposal, the newest `DRIFT_LINES`
first, and the newest `EARLIER_DRIFT_LINES` directions the hypothesis's earlier runs were
rewound for reach every proposal, in the stable half above.

**A run ends on a stall, and a stall is not an ending.** `stall_k` consecutive non-keeps
close the run and hand the hypothesis to the scheduler, which certifies what is worth
certifying and puts the hypothesis back in the queue either way. Between the two the lane
holds the hypothesis in its own name, so a certification that cannot run, or a stop that
lands during one, leaves the hypothesis owed to the queue rather than lost.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any, Final, cast

import yaml
from pydantic import TypeAdapter

from kanso.classify.features import FORECAST
from kanso.config import ResearchConfig
from kanso.criteria import catalogue
from kanso.errors import PreconditionError, ValidationError
from kanso.hyp import HYPOTHESIS_FILE, PROGRAM_FILE, STRATEGY_FILE
from kanso.models import CallInputs, route
from kanso.models.tasks import propose_schema
from kanso.research import align, lanes, records, scheduler
from kanso.research import diff as diffs
from kanso.research import forecasting as fc
from kanso.research import loop as research_loop
from kanso.schemas import Card, Hypothesis, RunRecord, Tag, parse_yaml

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from pathlib import Path

    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "CRASH_TAIL_LINES",
    "DRIFT_LINES",
    "EARLIER_DRIFT_LINES",
    "GATE_LINES",
    "LOCAL",
    "REDUNDANT_LINES",
    "REPAIRS",
    "REPEATED",
    "STRUCTURAL",
    "TASK",
    "WITHHELD",
    "NothingNewError",
    "Outcome",
    "coverage",
    "phase",
    "restored",
    "run",
    "shown",
]

TASK: Final = "propose"
"""The task class every card of a run is proposed by."""

CRASH_TAIL_LINES: Final = 50
"""How much of a crash a proposer is shown: the end, where the exception is."""

REPAIRS: Final = 2
"""How many repair turns one crashed idea buys before it is a miss like any other.

A bound rather than a setting, like `CRASH_TAIL_LINES` beside it and unlike `stall_k`: it
shapes one prompt rather than the search, and the number that matters is small. One repair
catches the slip a traceback names outright, a second catches the one the first uncovers,
and a third is a proposer that has stopped reading the traceback."""

GATE_LINES: Final = 10
"""How many failing certification gates are fed back into the next proposal."""

DRIFT_LINES: Final = 3
"""How many of a run's drift reasons are fed back into the next proposal, newest first, each
once (`align.rewound_for`)."""

EARLIER_DRIFT_LINES: Final = align.REWOUND_LINES
"""How many directions the hypothesis's earlier runs were rewound for are fed to every proposal
of a run, newest first, each once (`align.directions_before`).

The judge's bound and not one of its own: the judge is shown the earlier runs' directions
inside `align.REWOUND_LINES`, after this run's, so with the same bound here every one it is
shown is one the proposer was told. Each line is a tag and a reason of at most
`align.REASON_LIMIT` characters, so the ten cost about 2.5 kB of the cached half."""

REDUNDANT_LINES: Final = 10
"""How many books already measured are fed back into the next proposal, newest first.

Both kinds count against it: the repeats, and the cards that held a measured book and
moved the number past the floor. One window rather than one each, because they are one
fact to the proposer — this book has been held — and the entry's `repeat` says which of
the two it was. Ten books is ten books: a second window would make the prompt longer
rather than better, and the proposer is steered by which book has been trodden, which both
kinds name.

What one kind takes from the other was measured rather than assumed, on the live workspace
of 2026-09-18, by classifying each of its 3,092 refusals as 0.9.0 would and walking the
stream a window at a time. 106 of the 3,092 are the second kind — 3.4% — but they arrive
in runs, so 506 of the 3,092 turns would have been shown a repeat they were not: 1,049
lines in all, a third of a line per turn, and on the intraday hypothesis where the second
kind is 23% of the stream, 264 of 325 turns and 2.3 lines of the ten. That is the price of
the newest ten being the newest ten, and it is paid in older repeats for newer books.

Read across the pins rather than within the run, like `_recent` and unlike `align.rewound_for`:
a rewind is a fact about one run's file, but a book already held is a fact about the
hypothesis, and every reseed used to wipe the record of it. Measured on one live
hypothesis, 560 of 991 refusals repeated an idea from an *earlier* run against 18 within
their own — thirty-one to one — so a window of three that only ever looked inside the run
showed the proposer almost none of what it had already spent a backtest learning."""

CARDS: Final = "cards"
STALLED: Final = "stalled"
STOPPED: Final = "stopped"
"""Why a driver stopped: it reached the count it was given, the run stalled, or the process
driving it was told to stop."""

REPEATED: Final = "repeated"
"""The event a miss appends, under the hypothesis id: the ladder ran out having judged an
answer that reproduced bytes already carded, or — in the structural phase — one that
moved no structure."""

LOCAL: Final = "local"
STRUCTURAL: Final = "structural"
"""The two phases of a search, by misses since the last keep: `local_cards` of the first,
then `structural_cards` of the second, then round again."""


class NothingNewError(PreconditionError):
    """The proposer had nothing new: the ladder ran out on bytes already carded."""


_UNCHANGED: Final = (
    "diff: applies but leaves strategy.py exactly as it was, so it is not an experiment"
)
_ALREADY_CARDED: Final = (
    "diff: applies, but produces bytes this hypothesis already carded under the run's pins"
    " ({sha7}: {status} at {metric:.4g}), so its result is known and it is not an experiment"
)
_ONE_LINE: Final = "desc: one line describing the change, with no tab and no newline"
_NO_STRUCTURE: Final = (
    "diff: applies, but moves no structure — the syntax tree of strategy.py is unchanged once "
    "every constant is blanked — and the search is in its structural phase after {misses} "
    "misses since the last keep, so a parameter, a threshold or a respelling is not the "
    "experiment being asked for; change what the strategy reads, holds, filters on or exits on"
)


@dataclass(frozen=True)
class Outcome:
    """What one invocation of the driver did."""

    hyp_id: str
    run_id: str
    lane: str
    proposed: int
    keeps: int
    discards: int
    crashes: int
    runner_ups: int
    missed: int
    redundant: int
    checks: int
    drifts: int
    reason: str
    ended: bool
    best_sha: str | None
    best_metric: float | None
    stall: scheduler.Stall | None = None
    """What the stall this invocation ended on decided (`scheduler.on_stall`), as it returned
    it; `None` when the run did not stall. It is the caller's to report, since the store's
    newest `stalled` event is another stall's when this one wrote none."""

    def payload(self) -> dict[str, object]:
        """The outcome as one JSON object, the stall left to the caller."""
        return {
            "id": self.hyp_id,
            "run_id": self.run_id,
            "lane": self.lane,
            "proposed": self.proposed,
            "keeps": self.keeps,
            "discards": self.discards,
            "crashes": self.crashes,
            "runner_ups": self.runner_ups,
            "missed": self.missed,
            "redundant": self.redundant,
            "checks": self.checks,
            "drifts": self.drifts,
            "reason": self.reason,
            "ended": self.ended,
            "best_sha": self.best_sha,
            "best_metric": self.best_metric,
        }


def _never() -> bool:
    """A stop request nothing makes: what a driver run from the command line is given."""
    return False


def run(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    *,
    cards: int | None = None,
    lane: str = lanes.DEFAULT_LANE,
    stop: Callable[[], bool] = _never,
) -> Outcome:
    """Research a hypothesis: begin a run if it has none, then propose cards.

    `cards` counts the proposals this call asks for — cards and misses alike — so an
    exhausted proposer cannot keep a bounded call running; the baseline and everything a
    previous call left behind do not count. `None` researches until the run stalls, which
    is what a daemon lane asks for.

    Every keep is put to the alignment check as it is made, before anything else, and the
    clock's check falls due every `align_every` cards; a keep that falls on the clock is one
    check. A keep a stop or a judge that could not answer left unjudged, or one carded by
    hand, is owed (`align.owed`), and is judged before this invocation proposes anything —
    with `cards=0` too, which then proposes nothing — on the run's best when the lane holds
    bytes a check has answered for (`_onto_best`). A judge that cannot answer raises the
    router's refusal after the keep is recorded, and the keep stays owed.

    `stop` is asked before every proposal, again before the card a proposal produced, and
    before every alignment check — at the start, only when a check is owed. A daemon lane
    passes its own stop request, so a lane told to stop while a model was answering starts
    neither the card nor another call: the answer in hand is dropped, the lane directory is
    left as it was, and the run resumes at its next turn. A stop asked before a check ends
    the invocation there, `stopped`, with the check owed, so a `stop` that answers false
    again later cannot build on a keep no check has judged; only a stall the same card
    reached ends the run instead, as it would have. The baseline is a card too, and the
    runner itself refuses to start one in a process told to stop
    (`kanso.nautilus.backtest.run_subprocess`).

    A run the operator ends meanwhile (`research end`) is let go with `TakenError`: asked
    once a proposal is in hand, before it is written into the lane directory the end
    removed, while its card runs (`research_loop.card`), before every alignment check, and
    before the next proposal. The answer or the card in flight is dropped and nothing is
    recorded for it.
    """
    lane = lanes.check_lane(lane)
    if records.active(store, hyp_id) is None:
        research_loop.begin(ws, store, hyp_id, lane=lane)
    active = records.require_active(store, hyp_id, lane)
    settings = ws.config.research
    directory = ws.root / active.dir
    tally = {"keep": 0, "discard": 0, "crash": 0, research_loop.RUNNER_UP: 0}
    proposed = missed = redundant = checks = drifts = 0
    misses = _trailing_non_keeps(store, active)
    waiting = align.since(store, active)
    previous = _last_diff(store, active)
    reason = CARDS

    def judge(*, owed: bool = False) -> None:
        """One alignment check of a run `research end` has not closed, counted; an owed one
        on the run's best when the lane was written back by hand (`_onto_best`)."""
        nonlocal active, checks, drifts, waiting
        active = research_loop.ongoing(store, active)
        if owed:
            _onto_best(store, active, directory)
        aligned, _ = align.check(ws, store, hyp_id, lane)
        checks += 1
        drifts += 0 if aligned else 1
        waiting = 0

    if align.owed(store, active):
        if stop():
            reason = STOPPED
        else:
            judge(owed=True)

    while reason == CARDS and (cards is None or proposed < cards):
        if stop():
            reason = STOPPED
            break
        source = align.lane_strategy(store, active, directory)
        batched = settings.cards_per_turn > 1 and _repair(store, active, source) is None
        if batched:
            research_loop.mem_cap(ws, active, slots=settings.cards_per_turn)
        try:
            if batched:
                batch = _propose_batch(ws, store, active, source, previous, lane, misses)
            else:
                desc, patch, candidate, tags = _propose(
                    ws, store, active, source, previous, lane, misses
                )
        except NothingNewError as exc:
            store.event(
                REPEATED,
                hyp_id,
                {"run_id": active.run_id, "lane": lane, "because": exc.remedy},
            )
            proposed += 1
            missed += 1
            misses += 1
            if misses >= settings.stall_k:
                reason = STALLED
                break
            continue
        if stop():
            reason = STOPPED
            break
        research_loop.ongoing(store, active)  # nothing is written into a directory `end` removed
        if batched:
            made_batch = research_loop.run_batch(
                ws,
                store,
                hyp_id,
                [(desc, candidate, tags) for desc, _patch, candidate, tags in batch],
                lane=lane,
                slots=settings.cards_per_turn,
            )
            proposed += 1
            waiting += len(made_batch)
            kept = any(card.status == "keep" for card in made_batch)
            for card in made_batch:
                if card.status == "keep":
                    tally["keep"] += 1
                elif card.status in ("crash", research_loop.RUNNER_UP):
                    tally[card.status] += 1
                elif card.status == "redundant":
                    redundant += 1
                else:
                    tally["discard"] += 1
            winner = next((card for card in made_batch if card.status == "keep"), None)
            previous = batch[-1][1]
            if winner is not None:
                for _desc, patch, candidate, _tags in batch:
                    if store.put_blob(candidate) == winner.strategy_sha:
                        previous = patch
                        break
            store.event(
                "batched",
                hyp_id,
                {
                    "run_id": active.run_id,
                    "max_seq": _max_seq(store, active.run_id),
                    "n": len(made_batch),
                    "crash_sha": next(
                        (card.strategy_sha for card in made_batch if _repairable(card)),
                        None,
                    ),
                },
            )
            misses = 0 if kept else misses + 1
        else:
            lanes.write_atomic(directory / STRATEGY_FILE, candidate)
            made: Card | None
            try:
                made = research_loop.card(ws, store, hyp_id, desc, lane=lane, tags=tags)
            except research_loop.RedundantError:
                made = None
            proposed += 1
            waiting += 1
            previous = patch
            if made is None:
                redundant += 1
                misses += 1
            else:
                tally[made.status] += 1
                misses = 0 if made.status == "keep" else misses + 1
            kept = made is not None and made.status == "keep"
        due = kept or waiting >= settings.align_every
        if due and stop():
            reason = STOPPED
        elif due:
            judge()
        if misses >= settings.stall_k:
            reason = STALLED
        if reason != CARDS:
            break
        active = research_loop.ongoing(store, active)

    stalled: scheduler.Stall | None = None
    if reason == STALLED:
        research_loop.end(ws, store, hyp_id)
        scheduler.hold(store, hyp_id, lane)
        stalled = scheduler.on_stall(ws, store, hyp_id, lane)
    best_sha, best_metric = records.best_of(store, hyp_id)
    return Outcome(
        hyp_id=hyp_id,
        run_id=active.run_id,
        lane=lane,
        proposed=proposed,
        keeps=tally["keep"],
        discards=tally["discard"],
        crashes=tally["crash"],
        runner_ups=tally[research_loop.RUNNER_UP],
        missed=missed,
        redundant=redundant,
        checks=checks,
        drifts=drifts,
        reason=reason,
        ended=reason == STALLED,
        best_sha=best_sha,
        best_metric=best_metric,
        stall=stalled,
    )


# --- one proposal ------------------------------------------------------------


def _propose(
    ws: Workspace,
    store: StateStore,
    active: RunRecord,
    source: bytes,
    previous: str,
    lane: str,
    misses: int,
) -> tuple[str, str, bytes, list[Tag]]:
    """Ask for the next change: its description, its diff, the new bytes and its tags.

    Applying the diff is the caller's check, so a diff that will not fit is corrected on
    the router's ladder rather than turned into a card that could not have run. `misses`
    is how many non-keeps in a row the run has recorded, which sets the phase: in the
    structural one a candidate whose syntax tree equals the file's once constants are
    blanked is refused on the ladder, and a ladder that runs out on such answers is a
    miss like a repeat.
    """
    applied: dict[str, bytes] = {}
    repeat: dict[str, str] = {}
    applies = _applies(ws, store, active, source, misses, repeat)

    def judge(data: Mapping[str, object]) -> list[str]:
        complaints: list[str] = []
        if any(character in str(data["desc"]) for character in "\t\r\n"):
            complaints.append(_ONE_LINE)
        candidate = applies(str(data["diff"]))
        if isinstance(candidate, str):
            complaints.append(candidate)
        else:
            applied["source"] = candidate
        return complaints

    inputs = CallInputs(
        subject=active.hyp_id,
        stable=_stable(ws, store, active),
        dynamic=_dynamic(ws, store, active, source, previous, misses),
        check=judge,
        variant=fc.variant(ws, _pinned(store, active)),
    )
    try:
        answer = route(ws, store, TASK, inputs, lane=lane)
    except PreconditionError as exc:
        said = repeat.get("complaint")
        if said is not None:
            raise NothingNewError(exc.message, remedy=said) from exc
        raise
    tags = cast(list[Tag], [str(tag) for tag in cast(list[object], answer.data["tags"])])
    return str(answer.data["desc"]), str(answer.data["diff"]), applied["source"], tags


def _propose_batch(
    ws: Workspace,
    store: StateStore,
    active: RunRecord,
    source: bytes,
    previous: str,
    lane: str,
    misses: int,
) -> list[tuple[str, str, bytes, list[Tag]]]:
    """Ask for up to `cards_per_turn` changes, and return the ones that are new.

    A slot that does not apply, changes nothing, repeats carded bytes or repeats another
    slot of this answer is dropped. A list with nothing left is a wrong answer and takes
    the ladder; one that ran out on repeats is a miss, as one diff is.
    """
    collected: list[tuple[str, str, bytes, list[Tag]]] = []
    repeat: dict[str, str] = {}
    applies = _applies(ws, store, active, source, misses, repeat)
    width = ws.config.research.cards_per_turn

    def judge(data: Mapping[str, object]) -> list[str]:
        proposals = cast(list[Mapping[str, object]], data["proposals"])
        valid: list[tuple[str, str, bytes, list[Tag]]] = []
        complaints: list[str] = []
        seen: set[bytes] = set()
        for item in proposals:
            if any(character in str(item.get("desc", "")) for character in "\t\r\n"):
                complaints.append(_ONE_LINE)
                continue
            candidate = applies(str(item.get("diff", "")))
            if isinstance(candidate, str):
                complaints.append(candidate)
                continue
            if candidate in seen:
                continue
            seen.add(candidate)
            tags = cast(list[Tag], [str(tag) for tag in cast(list[object], item["tags"])])
            valid.append((str(item["desc"]), str(item["diff"]), candidate, tags))
        if not valid:
            return complaints or ["no proposal in the list was a new change"]
        collected[:] = valid
        return []

    inputs = CallInputs(
        subject=active.hyp_id,
        stable=_stable(ws, store, active),
        dynamic=_dynamic(ws, store, active, source, previous, misses),
        check=judge,
        answer_schema=propose_schema(width),
        answers=width,
        variant=fc.variant(ws, _pinned(store, active)),
    )
    try:
        route(ws, store, TASK, inputs, lane=lane)
    except PreconditionError as exc:
        said = repeat.get("complaint")
        if said is not None and not collected:
            raise NothingNewError(exc.message, remedy=said) from exc
        raise
    return collected


def _applies(
    ws: Workspace,
    store: StateStore,
    active: RunRecord,
    source: bytes,
    misses: int,
    repeat: dict[str, str],
) -> Callable[[str], bytes | str]:
    """What a proposed diff makes of `source`: the new bytes, or the complaint that refuses
    them — a diff that does not apply, changes nothing, moves no structure in the structural
    phase, or reproduces bytes already carded under the run's pins. The first complaint of the
    last two kinds is kept in `repeat`, since a ladder that runs out having made one is a miss.
    """
    skeleton = _skeleton(source) if phase(ws.config.research, misses) == STRUCTURAL else None

    def applies(diff: str) -> bytes | str:
        try:
            candidate = diffs.apply(source, diff)
        except ValidationError as exc:
            return exc.message
        if candidate == source:
            return _UNCHANGED
        if skeleton is not None and _skeleton(candidate) == skeleton:
            said = _NO_STRUCTURE.format(misses=misses)
            repeat.setdefault("complaint", said)
            return said
        seen = _carded(store, active, candidate)
        if seen is None:
            return candidate
        said = _ALREADY_CARDED.format(
            sha7=str(seen["strategy_sha"])[:7],
            status=str(seen["status"]),
            metric=float(seen["metric"]),
        )
        repeat.setdefault("complaint", said)
        return said

    return applies


def _max_seq(store: StateStore, run_id: str) -> int:
    row = store.connection.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM cards WHERE run_id = ?", (run_id,)
    ).fetchone()
    return int(row[0])


def _batched_repair(
    store: StateStore, active: RunRecord, source: bytes
) -> dict[str, object] | None:
    """The crash in the latest batch, when nothing has been carded since it.

    A batch records every slot, so the newest card need not be the one that crashed.
    The next turn repairs that slot alone, as one diff, and a turn after it is a batch
    again unless that repair crashed too — which the single-card repair then owns.
    """
    found = [
        event
        for event in store.events(kind="batched", subject=active.hyp_id)
        if event.detail.get("run_id") == active.run_id
    ]
    if not found:
        return None
    detail = found[-1].detail
    sha = detail.get("crash_sha")
    if not isinstance(sha, str):
        return None
    later = store.connection.execute(
        "SELECT COUNT(*) FROM cards WHERE run_id = ? AND seq > ?",
        (active.run_id, cast(int, detail["max_seq"])),
    ).fetchone()
    if int(later[0]) != 0:
        return None
    row = store.connection.execute(
        "SELECT description, status, gate_results FROM cards WHERE run_id = ?"
        " AND strategy_sha = ? ORDER BY seq DESC LIMIT 1",
        (active.run_id, sha),
    ).fetchone()
    if row is None or not _faulted(row):
        return None
    return {
        "attempt": 1,
        "of": REPAIRS,
        "desc": str(row["description"]),
        "diff": diffs.unified(source, store.get_blob(sha)),
    }


def _stable(ws: Workspace, store: StateStore, active: RunRecord) -> dict[str, object]:
    """The facts that do not move for the life of a run: the blobs it pinned, what the
    hypothesis tried under earlier pins, and the directions its earlier runs were rewound for.

    The earlier cards are as fixed as the blobs. They are cards of runs other than this
    one, a hypothesis has at most one active run, and every card it records is under that
    run's pins (`_PINNED`), which are written once when it begins — a run is carded by
    whichever kanso is installed when its next card runs, but its pins stay those it
    began under. So no card can join or leave `_EARLIER` while this run is open, and
    placing them here costs the cache nothing; in the user turn they would be the same
    bytes resent on every call. The window is the recent window's, read from the
    workspace like the recent cards' is, so an operator who edits `context_cards` or
    `cards_per_turn` mid-run moves this half once. A hypothesis with no earlier cards is
    sent neither key, and its stable facts are the bytes they were before earlier cards
    existed; the instruction above them describes the two keys whether or not they are sent.

    A forecast's run is also shown its `bar`: each naive member's loss on the research window
    at each horizon and the strongest there, read off the reference the run struck at its
    begin, which never moves while it is open (`kanso.research.forecasting.bar`).

    The earlier runs' directions are fixed for the same reason: a drift is recorded only for
    the active run, so none of another run's can join while this one is open, and the pins
    their markers compare never move. They keep a reason this run is rewound for too, which
    this run's own list already carries in the user turn, because dropping it would move this
    half at every rewind (`align.directions_before`). A hypothesis with none is sent no key.
    """
    hyp = _pinned(store, active)
    settings = ws.config.research
    facts: dict[str, object] = {
        PROGRAM_FILE: store.get_blob(active.program_sha).decode("utf-8", errors="replace"),
        HYPOTHESIS_FILE: shown(
            store.get_blob(active.hypothesis_sha).decode("utf-8", errors="replace")
        ),
        "objective": _objective(hyp),
    }
    earlier = _earlier(store, active, settings.context_cards * settings.cards_per_turn)
    if earlier:
        facts["earlier_cards"] = earlier
    tried = _earlier_coverage(store, active)
    if tried:
        facts["earlier_coverage"] = tried
    refused = align.directions_before(store, active, EARLIER_DRIFT_LINES)
    if refused:
        facts["rewound_in_earlier_runs"] = refused
    struck = fc.reference_sha(store, active) if hyp.forecast is not None else None
    if struck is not None:
        facts["bar"] = fc.bar(records.reference_of(store, struck))
    return facts


def _dynamic(
    ws: Workspace,
    store: StateStore,
    active: RunRecord,
    source: bytes,
    previous: str,
    misses: int,
) -> dict[str, object]:
    """What has changed since the last call: the file, the recent cards, the coverage of
    every card under the pins by tag, the phase, and the last diff.

    `crash_tail` is read from the newest of the recent cards and `repair` from the newest
    card of the run, and those are the same row: `_recent` reaches across runs but orders
    by `card_id`, a hypothesis has at most one active run, and a run opens with a baseline
    card that ran — a baseline that did not is refused before the run exists. So a run
    that begins after another stalled on a crash is shown that crash among its recent
    cards, as the record of what was tried, and never as a traceback over a file it does
    not hold.
    """
    settings = ws.config.research
    recent = _recent(store, active, settings.context_cards * settings.cards_per_turn)
    facts: dict[str, object] = {
        STRATEGY_FILE: source.decode("utf-8", errors="replace"),
        "recent_cards": [_summary(row) for row in recent],
        "coverage": coverage(store, active),
        "phase": {
            "name": phase(ws.config.research, misses),
            "misses_since_keep": misses,
            "local_cards": ws.config.research.local_cards,
            "structural_cards": ws.config.research.structural_cards,
        },
        "last_diff": previous,
        "cards_per_turn": ws.config.research.cards_per_turn,
    }
    if recent and recent[-1]["crash_tail"] and not _resource_kill(recent[-1]["gate_results"]):
        facts["crash_tail"] = _tail(str(recent[-1]["crash_tail"]), CRASH_TAIL_LINES)
    owed = _repair(store, active, source)
    if owed is not None:
        facts["repair"] = owed
    failing = _failing_gates(store, active.hyp_id)
    if failing:
        facts["failing_certification_gates"] = failing
    rewound = align.rewound_for(store, active, DRIFT_LINES)
    if rewound:
        facts["rewound_for"] = rewound
    redundant = _redundant_in(store, active)
    if redundant:
        facts["redundant"] = redundant
    return facts


def _repair(store: StateStore, active: RunRecord, source: bytes) -> dict[str, object] | None:
    """The crashed idea this turn is asked to repair, or `None` when none is owed.

    It lives in the driver's turn, and the two places it could have lived say why. The
    router's ladder judges an answer against the file in hand and retries inside one call,
    but a crash is not an answer — it is a card, and its fault is only known after a
    backtest the ladder returned from long before. A sixth task class would reach the
    routing table of every register an operator maintains by hand, and would buy nothing: a
    repair asks the same question `propose` asks, over the same file, with one more fact,
    which is also what keeps the stable half of the prompt byte-identical and the provider
    cache warm.

    The bound is read from the run's own tail rather than carried in memory, so a call
    that resumes a run continues the count instead of starting it over, and it is spent
    per idea rather than per spell of bad luck. The tail is counted in groups of
    `REPAIRS + 1`: the first crash of a streak is a fresh idea, the `REPAIRS` crashes after
    it are its repairs, and the crash after those is the fresh idea that the last one
    bought — which owes a first repair of its own. Counting the streak instead would give
    the run's first crashed idea two repairs and every idea after it none until something
    landed, which is the case the repair exists for: five consecutive crashes were five
    ideas, not one idea five times.

    The diff runs from the file in hand to the bytes that crashed, so applying it exactly
    reproduces the crash — which the `_carded` check then refuses, making a repair that
    changes nothing a wrong answer on the ladder rather than a second identical card.

    A card killed for its memory or its clock owes none and counts in no streak: it is a
    crash with no fault in the code (`_faulted`).
    """
    trailing = store.connection.execute(
        "SELECT strategy_sha, status, description, gate_results FROM cards WHERE run_id = ?"
        " ORDER BY seq DESC",
        (active.run_id,),
    )
    newest: sqlite3.Row | None = trailing.fetchone()
    if newest is None or not _faulted(newest):
        trailing.close()
        return _batched_repair(store, active, source)
    streak = 1
    for row in trailing:
        if not _faulted(row):
            break
        streak += 1
    trailing.close()
    attempt = streak % (REPAIRS + 1)
    if attempt == 0:
        return None
    return {
        "attempt": attempt,
        "of": REPAIRS,
        "desc": str(newest["description"]),
        "diff": diffs.unified(source, store.get_blob(str(newest["strategy_sha"]))),
    }


def phase(settings: ResearchConfig, misses: int) -> str:
    """Which phase `misses` non-keeps in a row put the search in.

    Local for the first `local_cards`, structural for the next `structural_cards`, and
    round again: a run that has missed twenty times under the template is local once
    more, because the structural phase is a spell of refusing the cheap change, not a
    permanent narrowing of what may be proposed.
    """
    span = settings.local_cards + settings.structural_cards
    return LOCAL if misses % span < settings.local_cards else STRUCTURAL


def _skeleton(source: bytes) -> str | None:
    """The syntax tree of `source` with every constant blanked, or `None` if it does not
    parse — and a file that does not parse is judged by the card it crashes, not here."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            node.value = None
    return ast.dump(tree)


def _summary(row: sqlite3.Row) -> dict[str, object]:
    """One card as the proposer sees it: what was tried, what it scored, how its trades did
    it, and what refused it.

    The gates that did not pass carry their evidence, because a card discarded before any
    backtest ran — the whole of `strategy_integrity` — otherwise reaches the proposer as a
    metric of zero with no reason, and a proposer told nothing repeats itself.

    A forecast's card — the one stored under no venue model, since it fills nothing — carries
    the scored origins it answered, `n_forecasts`, in place of its trade count, nought where it
    crashed or was refused before it ran, and its digest's numbers at every depth at four
    places.

    A card that ran carries its trade count and its digest, because a metric alone cannot
    say how it moved. Measured on a live scalping lane scored on a contribution, a search
    shown only the number went from -133 to -37 bp a day by cutting its trades by three
    quarters while the loss on each trade got slightly worse: it was rewarded for trading
    less and could not see that it was. The numbers are rounded to four places, which is
    finer than any of them is known to, so the prompt carries the reading and not the bits.
    """
    refused = _refused(row)
    edge = _edge_evidence(refused)
    forecast = str(row["venue_model"]) == records.NO_VENUE_MODEL
    made: dict[str, object] = {
        "sha7": str(row["strategy_sha"])[:7],
        "status": str(row["status"]),
        **(
            {"n_forecasts": int(row["n_forecasts"])}
            if forecast
            else {"n_trades": int(row["n_trades"])}
        ),
        "desc": str(row["description"]),
    }
    if edge is None:
        made["metric"] = float(row["metric"])
        made["metric_se"] = float(row["metric_se"] or 0.0)
    if row["digest"] is not None:
        stored = json.loads(str(row["digest"]))
        kind = stored.pop("kind", None)
        digest = {
            name: _rounded(value) if kind == FORECAST else _place(value)
            for name, value in stored.items()
        }
        if edge is not None:
            for name in (
                "gross_bps_per_session",
                "cost_bps_per_session",
                "net_bps_per_session",
            ):
                digest.pop(name, None)
        made["digest"] = digest
    if refused:
        made["failed_gates"] = refused
    return made


def _refused(row: sqlite3.Row) -> list[dict[str, object]]:
    """The gates this card failed, each with the evidence the gate recorded."""
    return [
        {"id": gate["id"], "evidence": gate.get("evidence", {})}
        for gate in _gates(row["gate_results"])
        if not gate.get("pass", True)
    ]


def _gates(raw: object) -> list[dict[str, Any]]:
    """The card's gate results, or nothing when the column does not hold a list."""
    try:
        parsed = json.loads(str(raw or "[]"))
    except json.JSONDecodeError:
        return []
    if not isinstance(parsed, list):
        return []
    return [gate for gate in parsed if isinstance(gate, dict)]


def _edge_evidence(refused: list[dict[str, object]]) -> dict[str, Any] | None:
    """The `edge_per_trade` evidence when that gate failed, else `None`."""
    for gate in refused:
        if gate.get("id") != "edge_per_trade":
            continue
        evidence = gate.get("evidence")
        return evidence if isinstance(evidence, dict) else {}
    return None


def _resource_kill(raw: object) -> bool:
    """Whether `raw` gate results hold the failed verdict of a card killed for its memory
    or its clock (`research_loop.RESOURCES`)."""
    return any(
        gate.get("id") == research_loop.RESOURCES and not gate.get("pass", True)
        for gate in _gates(raw)
    )


def _faulted(row: sqlite3.Row) -> bool:
    """Whether a card row is a crash whose code raised, the one kind a repair is owed for."""
    return str(row["status"]) == "crash" and not _resource_kill(row["gate_results"])


def _repairable(card: Card) -> bool:
    """`_faulted`, of a card in hand rather than a row."""
    return card.status == "crash" and not any(
        gate.id == research_loop.RESOURCES and not gate.passed for gate in card.gate_results
    )


def _objective(hyp: Hypothesis) -> dict[str, object]:
    """The objective a run optimises, with the keep rule and the definition behind it."""
    ref = hyp.objective
    if ref is None:  # pragma: no cover - a classified hypothesis always carries one
        return {}
    item = catalogue().get(ref.id)
    return {
        "id": ref.id,
        "params": ref.params.model_dump(),
        "meaningful_when": None if item is None else item.meaningful_when,
    }


WITHHELD: Final = (
    "{rows} rows, withheld: each is a year's median width, in force from that year's first "
    "day, so a strategy written from them would know a width before the market showed it; a "
    "hypothesis.yaml written from this one that keeps this line keeps the rows of the names "
    "its own universe lists, in force from on or before its own research window's last day"
)
"""What a model writing a `strategy.py` is shown in place of a dated spread's rows."""


def shown(text: str) -> str:
    """A pinned `hypothesis.yaml` as a model that writes a `strategy.py` is shown it — the
    research loop's proposer, and the explorer (`kanso.research.explore`): as pinned, but for a
    dated spread's rows, which are withheld and the file shown re-rendered without them. The
    rows reach no `strategy.py` at run time (`kanso.nautilus.cross_section.dated`), and a model
    shown them could write one that keys on a year's width. A file without them is shown byte
    for byte, so no other hypothesis's prompt moves."""
    document = yaml.safe_load(text)
    costs = document.get("costs") if isinstance(document, dict) else None
    if not isinstance(costs, dict) or not costs.get("dated"):
        return text
    costs["dated"] = WITHHELD.format(rows=len(costs["dated"]))
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)


def restored(written: str, pinned: str) -> str:
    """A `hypothesis.yaml` a model wrote from one it was `shown`, with the rows put back where
    it kept the line that stood for them: the rows of `pinned`, the file it was shown, that the
    written file itself admits, and the file re-rendered with them. A hypothesis refuses a row
    of a name its universe does not list and one in force from after its research window's
    last day (`Hypothesis`), and a file written to trade fewer names than its parent, or to
    research less, could not drop a row it was never shown, so both are dropped here — the last
    row on or before that day stays in force through certification, as in any file. What the
    written file admits is read as the schema reads it: its universe as the names it lists, and
    its last day and each row's first as dates, a timestamp at midnight included. A universe
    that is not a list keeps every name, and a last day or a row's first that does not read as
    a date keeps every row's date, for the judge to read. A file that states rows of its own, or
    none, or that is not a mapping of YAML, is returned byte for byte, for the judge to read as
    written."""
    try:
        document = yaml.safe_load(written)
        source = yaml.safe_load(pinned)
    except yaml.YAMLError:
        return written
    costs = document.get("costs") if isinstance(document, dict) else None
    kept = source.get("costs") if isinstance(source, dict) else None
    rows = kept.get("dated") if isinstance(kept, dict) else None
    if (
        not isinstance(costs, dict)
        or not rows
        or costs.get("dated") != WITHHELD.format(rows=len(rows))
    ):
        return written
    costs["dated"] = _admitted(rows, document)
    return yaml.safe_dump(document, sort_keys=False, allow_unicode=True)


_DAY: Final = TypeAdapter(date)
"""A date as a hypothesis's schema reads one, from a date, a string or a midnight timestamp."""


def _admitted(rows: list[Any], document: Mapping[str, Any]) -> list[Any]:
    """The rows `document` admits: those of the names its universe lists, where it is a list,
    in force from on or before its research window's last day, where that day and each row's
    first read as dates."""
    names = document.get("universe")
    if isinstance(names, list):
        rows = [row for row in rows if row["instrument"] in names]
    try:
        end = _DAY.validate_python(document["windows"]["research"]["end"])
        return [row for row in rows if _DAY.validate_python(row["from"]) <= end]
    except (KeyError, TypeError, ValueError):
        return rows


def _pinned(store: StateStore, active: RunRecord) -> Hypothesis:
    text = store.get_blob(active.hypothesis_sha).decode("utf-8")
    return parse_yaml(Hypothesis, text, HYPOTHESIS_FILE)


def _tail(text: str, lines: int) -> str:
    return "\n".join(text.splitlines()[-lines:])


def _failing_gates(store: StateStore, hyp_id: str) -> list[str]:
    """Which gates the newest failed certificate reported as failing — the ids alone.

    Never the evidence. A certification gate measures the certification window, and its
    evidence says so in numbers: `embargoed_window` records `certification`, and
    `cost_stress` and `bootstrap` record what they measured over it. This list is read by
    the proposer, which writes the next `strategy.py`, so handing it that
    dict is a route from the embargoed window into research — the one thing the embargo
    exists to refuse, arriving through the door marked feedback rather than through a
    backtest request. An id names what to work on and measures nothing.
    """
    row = store.connection.execute(
        "SELECT gates FROM certificates WHERE hyp_id = ? AND verdict = 'fail'"
        " ORDER BY created_at DESC LIMIT 1",
        (hyp_id,),
    ).fetchone()
    if row is None:
        return []
    gates: Any = json.loads(str(row["gates"]))
    failed = [gate for gate in gates if not gate.get("pass", True)]
    return [str(gate["id"]) for gate in failed[:GATE_LINES]]


_PINNED: Final = (
    " JOIN runs ON runs.run_id = cards.run_id"
    " WHERE cards.hyp_id = ? AND runs.hypothesis_sha = ? AND runs.snapshot_id = ?"
    " AND runs.criteria_version = ?"
)
"""The cards of a hypothesis that answer the same question this run asks: made under the
same hypothesis file, the same snapshot and the same criteria, in whichever run."""


def _pins(active: RunRecord) -> tuple[str, str, str, str]:
    return (active.hyp_id, active.hypothesis_sha, active.snapshot_id, active.criteria_version)


def _redundant_in(store: StateStore, active: RunRecord) -> list[dict[str, object]]:
    """The newest books already measured under this run's pins: what was tried, and what
    it matched.

    Both kinds, and each says which it is. The card says a candidate was redundant; only
    the event says which stored signature it matched and on how much of it, and that is
    the half the proposer can act on — and a card that matched a book and moved the number
    further than the floor has no status of its own at all, so without its event the
    proposer is shown nothing and re-treads the book it was never told about. Its `repeat`
    is `False`: the turn was not refused, and the rule the proposer is given — hold a book
    already measured and move the number, and it is an experiment — is the rule that
    admitted it.

    Joined to `runs` so the window is the pins rather than the run, for the reason
    `REDUNDANT_LINES` gives: the same bet spelled a third way is refused against the first
    run's spelling as much as against this run's, and a proposer shown neither writes it a
    fourth time.

    The pins and not the reading. An entry is not an anchor — `records.matched_book` picks
    those, under the reading the asking card was measured with — it is the record that an
    idea has been tried, and an idea tried under three folds was tried. The reading could
    not narrow this window in any case: `loop.Setup.measured_under` is a fact about a card
    rather than about a run, since the warmup prefix it digests is resolved from the
    catalog for every card and can move within one run, so there is no one reading a run
    could be joined by.
    """
    rows = store.connection.execute(
        "SELECT events.kind, events.detail FROM events JOIN runs"
        " ON runs.run_id = json_extract(events.detail, '$.run_id')"
        " WHERE events.kind IN (?, ?) AND events.subject = ? AND runs.hypothesis_sha = ?"
        " AND runs.snapshot_id = ? AND runs.criteria_version = ?"
        " ORDER BY events.event_id DESC LIMIT ?",
        (research_loop.REDUNDANT, research_loop.SAME_BOOK, *_pins(active), REDUNDANT_LINES),
    ).fetchall()
    found: list[dict[str, object]] = []
    for row in rows:
        detail = json.loads(str(row["detail"]))
        entry: dict[str, object] = {key: detail.get(key) for key in ("desc", "like", "pct")}
        entry["repeat"] = str(row["kind"]) == research_loop.REDUNDANT
        found.append(entry)
    return found


def _place(value: object) -> object:
    """A trading digest's number at four places; anything else as it is."""
    return round(value, 4) if isinstance(value, float) else value


def _rounded(value: object) -> object:
    """A forecast digest's numbers at four places, however deep: its horizons, folds and
    years are lists and maps of them."""
    if isinstance(value, float):
        return round(value, 4)
    if isinstance(value, list):
        return [_rounded(item) for item in value]
    if isinstance(value, dict):
        return {name: _rounded(item) for name, item in value.items()}
    return value


def _recent(store: StateStore, active: RunRecord, limit: int) -> list[sqlite3.Row]:
    """The last `limit` cards of the hypothesis under this run's pins, oldest first.

    Across runs: a run that begins after a stall starts from the same bytes the last one
    stalled on, and a proposer shown only its own run's cards re-walks the last run's
    discards. Read as rows rather than as `Card`s, and bounded in SQL rather than in
    Python, because a hypothesis is unbounded and a proposer is shown a fixed window of it
    either way.
    """
    rows = store.connection.execute(
        "SELECT cards.strategy_sha, cards.status, cards.metric, cards.metric_se,"
        " cards.n_trades, cards.n_forecasts, cards.venue_model, cards.digest,"
        " cards.description, cards.crash_tail, cards.gate_results FROM cards"
        f"{_PINNED} ORDER BY cards.card_id DESC LIMIT ?",
        (*_pins(active), limit),
    ).fetchall()
    return list(reversed(rows))


_EARLIER: Final = (
    " JOIN runs ON runs.run_id = cards.run_id"
    " WHERE cards.hyp_id = ? AND runs.hypothesis_sha = ?"
    " AND NOT (runs.snapshot_id = ? AND runs.criteria_version = ?)"
)
"""The cards of a hypothesis that asked this run's question under other pins: the same
hypothesis file, and another snapshot, another criteria version or both. Disjoint from
`_PINNED` by construction, so no card is shown twice. A card under another hypothesis file
asked another question and is in neither."""


def _earlier(store: StateStore, active: RunRecord, limit: int) -> list[dict[str, object]]:
    """The last `limit` cards of the hypothesis under earlier pins, oldest first, each by
    what it tried and never by what it scored.

    The sha7, the status, the proposer's tags, the description, and the criteria version and
    the snapshot that were the pins of the run it was made in — the snapshot by its first
    twelve characters, as a certification names one. Those are the pins that select the
    card, and not the kanso that scored it, which the card's measurement records: a run
    upgraded between cards has its later cards scored by the newer kanso under the older pin,
    and the instruction says so. Withheld are the metric, its error, the trade count, the
    digest and every gate's evidence: each was struck under that run's pins, a number is one
    comparison only with numbers struck under the same pins, and a proposer shown one would
    chase a number no card here is judged against. A status stays, because it is the verdict
    of that card's own run on that card and says whether the idea held up there; the
    instruction says it is no score to beat.

    Read from `cards` alone, so nothing measured on the certification window reaches the
    proposer through it, and bounded in SQL as `_recent` is, because a hypothesis is
    unbounded however many releases it has outlived.
    """
    rows = store.connection.execute(
        "SELECT cards.strategy_sha, cards.status, cards.tags, cards.description,"
        " runs.criteria_version, runs.snapshot_id FROM cards"
        f"{_EARLIER} ORDER BY cards.card_id DESC LIMIT ?",
        (*_pins(active), limit),
    ).fetchall()
    return [
        {
            "sha7": str(row["strategy_sha"])[:7],
            "status": str(row["status"]),
            "tags": json.loads(str(row["tags"])),
            "desc": str(row["description"]),
            "criteria_version": str(row["criteria_version"]),
            "snapshot": str(row["snapshot_id"])[:12],
        }
        for row in reversed(rows)
    ]


def _earlier_coverage(store: StateStore, active: RunRecord) -> dict[str, int]:
    """How many of every card under earlier pins carry each tag.

    `coverage`'s count without its best, its status or its newest: a corner that many earlier
    cards walked was walked, while a best struck under other pins is no best here.
    Counted in SQL over the tags, so it is bounded by the vocabulary rather than by the
    hypothesis, as the coverage is.
    """
    rows = store.connection.execute(
        "SELECT tag.value AS tag, COUNT(*) AS n FROM cards, json_each(cards.tags) AS tag"
        f"{_EARLIER} GROUP BY tag.value ORDER BY tag.value",
        _pins(active),
    ).fetchall()
    return {str(row["tag"]): int(row["n"]) for row in rows}


def coverage(store: StateStore, active: RunRecord) -> dict[str, dict[str, object]]:
    """Every card under this run's pins, read back by tag: how many, the best and the newest.

    One row per tag in `kanso.schemas.TAGS` that at least one card carries: the count, the
    highest metric and the status of the card that scored it, and the sha7 of the newest.
    Built from `cards` alone — research-window metrics — so nothing measured on the
    certification window reaches the proposer through it. Bounded by the vocabulary rather
    than by the hypothesis, which is what lets it stand in for the cards `context_cards`
    leaves out.
    """
    rows = store.connection.execute(
        "SELECT cards.strategy_sha, cards.status, cards.metric, cards.tags,"
        " cards.gate_results FROM cards"
        f"{_PINNED} ORDER BY cards.card_id",
        _pins(active),
    ).fetchall()
    counts: dict[str, int] = {}
    best: dict[str, tuple[float, str]] = {}
    newest: dict[str, str] = {}
    for row in rows:
        metric, status, sha7 = (
            float(row["metric"]),
            str(row["status"]),
            str(row["strategy_sha"])[:7],
        )
        admissible = not any(
            gate.get("id") == "edge_per_trade" and not gate.get("pass", True)
            for gate in _gates(row["gate_results"])
        )
        for tag in json.loads(str(row["tags"])):
            counts[tag] = counts.get(tag, 0) + 1
            if admissible and (tag not in best or metric > best[tag][0]):
                best[tag] = (metric, status)
            newest[tag] = sha7
    return {
        tag: {
            "count": counts[tag],
            "best_metric": None if tag not in best else best[tag][0],
            "best_status": None if tag not in best else best[tag][1],
            "newest": newest[tag],
        }
        for tag in sorted(counts)
    }


def _carded(store: StateStore, active: RunRecord, candidate: bytes) -> sqlite3.Row | None:
    """The card these bytes already have under this run's pins, or `None`."""
    row: sqlite3.Row | None = store.connection.execute(
        f"SELECT cards.strategy_sha, cards.status, cards.metric FROM cards{_PINNED}"
        " AND cards.strategy_sha = ? ORDER BY cards.card_id DESC LIMIT 1",
        (*_pins(active), hashlib.sha256(candidate).hexdigest()),
    ).fetchone()
    return row


def _onto_best(store: StateStore, run: RunRecord, directory: Path) -> None:
    """Put the run's best back in the lane when a keep is owed and the lane holds bytes a check
    has answered for: the run's base, or the bytes the last check left it on.

    A check that finds the lane on those judges nothing and leaves the keep owed
    (`align.check`), and only a hand puts the lane there with a keep past the checkpoint — an
    operator who cards a file and writes the base back over it. The loop itself leaves the
    lane on the run's best after every card that does not keep, so the first such card would
    put the keep back, and a stall at the next could certify it before any check had judged
    it. So the lane goes where that card would have put it, before the check, and the check
    judges the keep. A file written by hand that no check has seen stays: it is what the
    check judges, as `kanso align check` would.
    """
    source = align.lane_strategy(store, run, directory)
    if hashlib.sha256(source).hexdigest() in (run.base_sha, align.checkpoint(store, run).sha):
        lanes.restore(store, directory, {STRATEGY_FILE: run.best_sha or run.base_sha})


def _trailing_non_keeps(store: StateStore, active: RunRecord) -> int:
    """How many cards and misses this run has recorded since its last keep, so a resume
    continues the count rather than starting it over.

    A redundant result is counted once, by its card. Only a `repeated` miss is counted
    from the event log, because that one leaves no card at all; counting the `redundant`
    event as well would advance the stall twice for one turn.
    """
    last_keep = store.connection.execute(
        "SELECT COALESCE(MAX(seq), 0) FROM cards WHERE run_id = ? AND status = 'keep'",
        (active.run_id,),
    ).fetchone()
    floor = int(last_keep[0])
    rows = store.connection.execute(
        "SELECT seq FROM cards WHERE run_id = ? AND seq > ? ORDER BY seq",
        (active.run_id, floor),
    ).fetchall()
    covered: set[int] = set()
    turns = 0
    for event in store.events(kind="batched", subject=active.hyp_id):
        if event.detail.get("run_id") != active.run_id:
            continue
        end = cast(int, event.detail["max_seq"])
        width = cast(int, event.detail.get("n", 1))
        start = end - width + 1
        if end <= floor:
            continue
        kept = store.connection.execute(
            "SELECT 1 FROM cards WHERE run_id = ? AND seq BETWEEN ? AND ? AND status = 'keep'",
            (active.run_id, start, end),
        ).fetchone()
        batch_tail = [int(row[0]) for row in rows if start <= int(row[0]) <= end]
        if not kept:
            turns += 1
        covered.update(batch_tail)
    turns += sum(1 for row in rows if int(row[0]) not in covered)
    misses = store.connection.execute(
        "SELECT COUNT(*) FROM events WHERE kind = ? AND subject = ?"
        " AND json_extract(detail, '$.run_id') = ? AND ts > COALESCE("
        " (SELECT MAX(created_at) FROM cards WHERE run_id = ? AND status = 'keep'), '')",
        (REPEATED, active.hyp_id, active.run_id, active.run_id),
    ).fetchone()
    return turns + int(misses[0])


def _last_diff(store: StateStore, active: RunRecord) -> str:
    """The change the previous card of this run tried, or nothing when it has had one."""
    rows = store.connection.execute(
        "SELECT strategy_sha FROM cards WHERE run_id = ? ORDER BY seq DESC LIMIT 2",
        (active.run_id,),
    ).fetchall()
    if len(rows) < 2:
        return ""
    return diffs.unified(store.get_blob(str(rows[1][0])), store.get_blob(str(rows[0][0])))
