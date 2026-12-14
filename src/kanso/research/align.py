"""Alignment, deterministic half: does this `strategy.py` still test the stated idea?

A research loop optimises a number, and the cheapest way to move a number is often to
stop testing the hypothesis — to trade an instrument that is not in the universe, to
subscribe to a finer bar than the one the idea is about, or to read a data type the
hypothesis never asked for. None of that is cheating in the `strategy_integrity` sense:
the code is well-behaved, it simply answers a different question. So it is checked
separately, and checked here first, because three of the ways to drift are visible in the
source's own syntax tree and need no model at all:

* **universe** — an instrument literal naming something outside `universe`;
* **resolution** — a bar specification whose step or aggregation differs from the size
  the hypothesis reads its bars at — `resolution`, or `bar_resolution` beside a tick one —
  whether it is spelled as a `BarSpecification` call or as a bar-type string;
* **data types** — a subscription or a handler for a type outside `data_requirements`.

Each is a syntactic fact, so a violation is stated rather than judged: this half never
returns "probably". Only a source that passes it is worth a model's opinion, which is the
other half of the check and costs a call. A literal the checks cannot read — a symbol
built at runtime, a step read from the config — is not evidence of drift and is passed
over: this is a detector of stated intent, not a proof of its absence.

`check` is the whole check: the syntax tree first, the model only if it passed and the lane
holds something to judge, and the recovery if either says no. Recovery is the point. A
drifted run is not stopped — research is indefinite and stopping it on a judgement call
would hand the model a veto — it is *rewound*: the lane copy and `best` go back to the last
keep this run made while it was still aligned, or to the bytes the run began with when it
made none, the cards since the last check are marked not aligned so no later reader trusts
them, and the operator is told. The run then carries on from ground that was checked.

A check judges what the loop proposed, so the model is never asked about the run's base: the
bytes a run was handed — the workspace `strategy.py`, or a keep an earlier run made — are
not this run's proposal, and no rewind can go behind them, so a verdict against them moves
nothing. Asked anyway, once every proposal since the last check had failed to keep and the
lane had been restored to its base, a model judged a deliberately simple reference seed
against a thesis that describes what the search is for, and the recovery "rewound" the run
to the bytes it was already on: it marked the cards since the last check, told the proposer
the run had been rewound, and escalated, and not one byte moved. The same is true of the
bytes the last check left the lane on, the file it passed or the file it rewound to. The
loop's lane is back on them only when nothing has kept since — a keep moves the lane to new
bytes, and every card after it that does not keep restores the lane to that keep — so their
answer is already on record, and a drift verdict could only rewind the lane to where it
stands.

A lane on either is not put to the model and raises nothing. The check is recorded as an
`aligned` event marked `judged: false`, so `checkpoint` advances, the next check
differences from here, and a reader can tell it from a verdict; and every card keeps the
mark it had, since nothing judged it. It advances up to, and never past, a keep whose
bytes no check has answered for. The loop never takes such a keep out of the lane, but an
operator who cards a file and then writes the base back by hand does, and a checkpoint past
that keep would leave it under no verdict at all, standing as the ground a later drift
rewinds to. So the checkpoint stops short of it, and the next check that asks the model
marks it.

Every keep the driver makes is judged as it is made (`kanso.research.driver`): before the
next proposal, and so before a stall can certify it or hand it to the next run as its base,
which no check judges. On a clock alone a keep followed by a spell of misses — which count
toward `stall_k` and not toward `align_every` — could stall unjudged and be certified. A keep
whose check did not happen — the driver was told to stop first, or the judge could not answer
— is `owed`, and so is one carded by hand, and the driver's next invocation on the run makes
that check before it proposes, on the run's best where a hand wrote the base or the
checkpoint's bytes back over the keep. A run ended by hand ends where the operator ends it,
and a keep owed then is carried as the next run's base unjudged: `kanso align check` judges a
run of lane `op` before its end, and refuses one a daemon lane owns, whose own next turn
judges it.

The syntax tree still reads the base and the checkpoint's bytes. What it finds is a fact
about the bytes rather than an opinion of them: it costs nothing, it says the same thing
every time it is asked, and a check that answered `aligned` for a file whose tree names an
instrument outside the universe would assert what the tree disproves, whoever wrote the
file. So a base that fails it is reported as drift whenever a check finds the lane on it, as
any other file that fails it is.

A drift never rewinds onto the bytes it found drifted. The verdict marks the cards since the
last check, and every other card of the run that carried those bytes, bar the baseline: a
lane rewritten by hand can hand a pass to a keep it never held, and the newest keep no check
had marked drifted could otherwise be the very file just judged.

The model is shown what the proposer is shown about the bounds of the search: the run's
pinned `program.md` beside the thesis, and the reasons this run was already rewound for.
Shown the thesis alone, a judge has only its own reading of what the idea excludes, and the
program is where the operator wrote down what the search may and may not change. Observed in
a live workspace on 2026-10-11, where the judge saw no program: one hypothesis whose program
said "one side only if the evidence says one side pays" was rewound for trading one side,
the run's best at the time, and for an entry filter the program listed; another run's
identical Friday skip was judged drift twice and then aligned, and the aligned verdict
stood, since a later check never asks again about the file a check passed. So the program's
permissions and prohibitions are stated to the model, and so are its own earlier verdicts
on this run: a direction already refused is refused again unless the program permits it and
the thesis does not say otherwise.

So are its verdicts in the hypothesis's earlier runs, or a direction refused in one run
meets the next run's judge fresh. Observed in a live workspace on 2026-11-15: one run was
rewound for a trend filter and then for a volatility filter, and the next run kept a file
carrying such a filter and its check passed it. A reason alone does not say which change it
refused, so each earlier one comes with that change, as a diff from the bytes the run was
rewound to, and with whether the `program.md` it was given under, and what a check reads of
its `hypothesis.yaml` — the thesis, mechanism, universe and horizon the model is shown, and
the resolution, `bar_resolution` and `data_requirements` the syntax tree compares against —
are this run's: an operator who permitted the direction since has changed one of them, and
the judge must not read the old verdict as though they had not. A re-pin that changes none of
them — a title, a limit, a field a release adds — changes nothing a check reads, and is not
said to. The `drifted` event
records the bytes it refused for this; one written before it did reads the newest keep, of
the cards that check judged, that it marked not aligned, and carries no diff where there is
none to show. This buys consistency across runs, not a stricter judge, and it never reaches a
run's base: a keep an earlier run made and its checks passed is not re-judged by becoming the
next run's base, whatever a later rewind refused, and the judge is told that only the change
since the last check can return in a refused direction.

The proposer is shown them too (`directions_before`), or it spends a card — a trial
`n_trials` counts — walking back into a direction an earlier run was refused before any
check can rewind it: in a live workspace on 2026-11-17, one hypothesis changed its exit in
eight keeps across runs, and once the judge alone was shown the earlier runs' rewinds, eight
more came within seven hours, three named as repeats. It is shown one line per direction, the
run's tag, whether that run pinned other files than this one, and the reason, with no diff:
the judge must match a change and the proposer has only to avoid a direction. The lines are
fixed for the life of a run, so they travel in its cached system turn, and they never drop a
reason this run was rewound for too, as the judge's list does, since that would move the
system turn the moment this run was rewound. So every earlier direction the judge is shown is
one the proposer was told, and the judge is never shown more of them: this run's own reasons
take part of its `REWOUND_LINES`, so once this run has been rewound the proposer may be told
earlier directions the judge is not.
"""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, partial
from pathlib import Path
from typing import TYPE_CHECKING, Final

import yaml

from kanso.hyp import HYPOTHESIS_FILE, PROGRAM_FILE, STRATEGY_FILE, hypothesis_dir
from kanso.inbox import escalate
from kanso.models import CallInputs, route
from kanso.research import diff as diffs
from kanso.research import forecasting, lanes, records
from kanso.research import loop as research_loop
from kanso.schemas import Hypothesis, RunRecord, is_duration, parse_yaml

if TYPE_CHECKING:  # pragma: no cover - annotations only
    import sqlite3

    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "ALIGNED",
    "BAR_TYPE_PATTERN",
    "DRIFTED",
    "HANDLERS",
    "MISALIGNED",
    "REASON_LIMIT",
    "REWOUND_DIFF_LINES",
    "REWOUND_LINES",
    "TASK",
    "Checkpoint",
    "align_static",
    "check",
    "checkpoint",
    "directions_before",
    "lane_strategy",
    "owed",
    "problems",
    "rewound_before",
    "rewound_for",
    "since",
]

REASON_LIMIT: Final = 200
"""What `align_check` allows a reason to be, so both halves report the same shape."""

AGGREGATION: Final[dict[str, str]] = {
    "s": "SECOND",
    "m": "MINUTE",
    "h": "HOUR",
    "d": "DAY",
    "w": "WEEK",
}
"""The engine's bar aggregation for each duration unit, as the strategy API spells it."""

BAR_TYPE_PATTERN: Final = (
    r"^(?P<instrument>[A-Za-z0-9._/:]+)-(?P<step>\d+)-(?P<aggregation>[A-Z_]+)"
    r"-(?P<price>[A-Z_]+)-(?P<source>INTERNAL|EXTERNAL)$"
)
"""A bar type written as a string, which is how the engine parses one."""

_BAR_TYPE: Final = re.compile(BAR_TYPE_PATTERN)

_INSTRUMENT: Final = re.compile(r"^[A-Z0-9][A-Z0-9._]*\.[A-Z][A-Z0-9_]*$")
"""An instrument literal: a qualified `SYMBOL.VENUE`, upper case as the engine writes it."""

_SPECIFICATION: Final = "BarSpecification"
_AGGREGATION_ENUM: Final = "BarAggregation"

HANDLERS: Final[dict[str, str]] = {
    "subscribe_bars": "bar",
    "request_bars": "bar",
    "on_bar": "bar",
    "handle_bar": "bar",
    "subscribe_quote_ticks": "quote",
    "request_quote_ticks": "quote",
    "on_quote_tick": "quote",
    "handle_quote_tick": "quote",
    "subscribe_trade_ticks": "trade",
    "request_trade_ticks": "trade",
    "on_trade_tick": "trade",
    "handle_trade_tick": "trade",
}
"""Every subscription and handler name that names one market data type outright."""


@dataclass(frozen=True)
class _Stated:
    """What the hypothesis states, in the shapes the syntax tree is compared against. A field
    read here is one `_judged` compares across runs: a re-pin of it can lift a refusal."""

    universe: tuple[str, ...]
    known: frozenset[str]
    size: str
    """The size the hypothesis reads its bars at: `bar_resolution` where it states one, else
    `resolution`."""
    named: str
    """What the file calls that size, as a reason names it."""
    bar: tuple[int, str] | None
    required: frozenset[str]

    @classmethod
    def of(cls, hyp: Hypothesis) -> _Stated:
        names = set(hyp.universe)
        names.update(name.split(".")[0] for name in hyp.universe)
        size = hyp.bar_size
        bar = (int(size[:-1]), AGGREGATION[size[-1]]) if is_duration(size) else None
        return cls(
            universe=tuple(sorted(hyp.universe)),
            known=frozenset(names),
            size=size,
            named="the resolution" if hyp.bar_resolution is None else "bar_resolution",
            bar=bar,
            required=frozenset(hyp.data_requirements),
        )

    def instrument(self, name: str, line: int) -> str | None:
        """A literal instrument the universe does not hold."""
        if name in self.known:
            return None
        return f"line {line}: {name!r} is not in the universe ({', '.join(self.universe)})"

    def specification(self, step: int, aggregation: str, line: int) -> str | None:
        """A bar whose step or aggregation is not the size the file reads its bars at, named
        as the file names it: `bar_resolution` where it states one, else the resolution."""
        if self.bar is None:
            return (
                f"line {line}: a {step}-{aggregation} bar, but {self.named} is "
                f"{self.size!r}, which is not a bar size"
            )
        if (step, aggregation) == self.bar:
            return None
        return (
            f"line {line}: a {step}-{aggregation} bar, but {self.named} is "
            f"{self.size!r} ({self.bar[0]}-{self.bar[1]})"
        )

    def data_type(self, name: str, line: int) -> str | None:
        """A subscription or handler for a type the hypothesis does not require."""
        wanted = HANDLERS.get(name)
        if wanted is None or wanted in self.required:
            return None
        return (
            f"line {line}: {name} reads {wanted} data, which is not required "
            f"({', '.join(sorted(self.required))})"
        )


def _constant(stated: _Stated, node: ast.Constant) -> list[str]:
    """What one string literal says about the universe and about the resolution."""
    if not isinstance(node.value, str):
        return []
    matched = _BAR_TYPE.match(node.value)
    if matched is not None:
        found = (
            stated.instrument(matched["instrument"], node.lineno),
            stated.specification(int(matched["step"]), matched["aggregation"], node.lineno),
        )
        return [problem for problem in found if problem is not None]
    if _INSTRUMENT.match(node.value):
        problem = stated.instrument(node.value, node.lineno)
        return [] if problem is None else [problem]
    return []


def _call(stated: _Stated, node: ast.Call) -> list[str]:
    """What a `BarSpecification(step, BarAggregation.UNIT, ...)` call says."""
    called = node.func
    name = (
        called.attr
        if isinstance(called, ast.Attribute)
        else called.id
        if isinstance(called, ast.Name)
        else None
    )
    if name != _SPECIFICATION or len(node.args) < 2:
        return []
    step, aggregation = node.args[0], node.args[1]
    if not isinstance(step, ast.Constant) or not isinstance(step.value, int):
        return []
    if not isinstance(aggregation, ast.Attribute):
        return []
    if not isinstance(aggregation.value, ast.Name) or aggregation.value.id != _AGGREGATION_ENUM:
        return []
    problem = stated.specification(step.value, aggregation.attr, node.lineno)
    return [] if problem is None else [problem]


def problems(hyp: Hypothesis, source: bytes) -> list[str]:
    """Every way this source departs from the hypothesis it claims to test, in file order."""
    try:
        tree = ast.parse(source.decode("utf-8", errors="replace"), filename="strategy.py")
    except SyntaxError as exc:
        return [f"strategy.py does not parse: {exc.msg} at line {exc.lineno}"]
    stated = _Stated.of(hyp)
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            found.extend(_constant(stated, node))
        elif isinstance(node, ast.Call):
            found.extend(_call(stated, node))
        elif isinstance(node, ast.Attribute | ast.FunctionDef | ast.AsyncFunctionDef):
            name = node.attr if isinstance(node, ast.Attribute) else node.name
            problem = stated.data_type(name, node.lineno)
            if problem is not None:
                found.append(problem)
    return sorted(set(found), key=found.index)


def align_static(hyp: Hypothesis, source: bytes) -> tuple[bool, str | None]:
    """Whether this source still tests `hyp`, and the reasons it does not.

    The reason is capped at the length the model half is allowed, so a caller records one
    shape whichever half produced it.
    """
    found = problems(hyp, source)
    if not found:
        return True, None
    return False, _cut("; ".join(found))


def _cut(reason: str) -> str:
    """A reason no longer than `REASON_LIMIT`, a longer one cut to it on an ellipsis."""
    if len(reason) > REASON_LIMIT:
        return reason[: REASON_LIMIT - 1].rstrip() + "…"
    return reason


# --- the model half, and what a drift costs ----------------------------------

TASK: Final = "align_check"
"""The task class the model half is routed under."""

BASELINE_SEQ: Final = 1
"""The run's baseline card, which no check judges: no model proposed those bytes."""

ALIGNED: Final = "aligned"
DRIFTED: Final = "drifted"
"""The two events one check can append, under the hypothesis id as subject."""

MISALIGNED: Final = "misaligned"
"""The escalation kind a drift raises."""

_NO_REASON: Final = "the model reported drift without giving a reason"

REWOUND_LINES: Final = 10
"""How many drift reasons a check is shown, newest first: this run's, and then, in what is
left, the hypothesis's earlier runs'.

The judge needs every direction it has refused, so that it answers the same change the same
way when it returns. A hypothesis that drifts more often than this repeats itself, and the
newest reasons are the ones a returning change is likeliest to meet. The proposer is shown
this run's newest few in its user turn (`driver.DRIFT_LINES`) and, in its system turn, up to
this many of the earlier runs' directions (`directions_before`, `driver.EARLIER_DRIFT_LINES`):
the same bound, because the judge's earlier list is the first `REWOUND_LINES − r` of the
earlier runs' directions once this run's own reasons are taken out, `r` the number of this
run's it is shown, and each of those lies within the first `REWOUND_LINES` of the earlier
runs' directions — so every one the judge is shown is among the proposer's."""

REWOUND_DIFF_LINES: Final = 40
"""How many lines of the change an earlier run was rewound for a check is shown at most. A
longer change is cut so that its last shown line counts the rest, so however much a rewrite
changed, it is shown in no more lines than this."""


@dataclass(frozen=True)
class Checkpoint:
    """Where the last check of this run left it: how many cards it covered, on what bytes,
    and whether it judged them or found nothing there to judge.

    The run's own beginning is a checkpoint that judged nothing, on the bytes it was handed.
    """

    cards: int
    sha: str
    judged: bool = False


def lane_strategy(store: StateStore, run: RunRecord, directory: Path) -> bytes:
    """The lane's `strategy.py`, restored from its blob when the directory lost it.

    A run whose lane copy vanished has not lost anything — every version it ever held is
    a blob — so the file is written back and the caller carries on rather than failing.
    """
    path = directory / STRATEGY_FILE
    if not path.is_file():
        lanes.restore(store, directory, {STRATEGY_FILE: run.best_sha or run.base_sha})
    return path.read_bytes()


def checkpoint(store: StateStore, run: RunRecord) -> Checkpoint:
    """The last check of this run, or the run's own beginning when it has had none."""
    found = Checkpoint(cards=0, sha=run.base_sha)
    for event in store.events(subject=run.hyp_id):
        if event.kind not in (ALIGNED, DRIFTED):
            continue
        if str(event.detail.get("run_id", "")) != run.run_id:
            continue
        found = Checkpoint(
            cards=int(str(event.detail["cards"])),
            sha=str(event.detail["sha"]),
            judged=bool(event.detail.get("judged", True)),
        )
    return found


def owed(store: StateStore, run: RunRecord) -> bool:
    """Whether this run holds a keep no check has answered for: one past its last checkpoint
    whose bytes are neither its base nor the bytes that check left the lane on.

    The driver judges every keep as it is made, so this is true only where that check did not
    happen — a stop came first, or the judge could not answer — or where the keep was carded by
    hand, and the driver's next invocation makes the check before it proposes. A check that
    judged nothing stops short of such a keep (`_unanswered_keep`), so it leaves it owed —
    which is why the driver puts the run's best back in a lane on those bytes before it makes
    an owed check.
    """
    return _unanswered_keep(store, run, checkpoint(store, run)) is not None


def since(store: StateStore, run: RunRecord) -> int:
    """How many cards this run has recorded since its last alignment check."""
    return _card_count(store, run) - checkpoint(store, run).cards


def check(
    ws: Workspace, store: StateStore, hyp_id: str, lane: str = lanes.DEFAULT_LANE
) -> tuple[bool, str | None]:
    """Check the active run's `strategy.py` against its thesis, and rewind it on drift.

    The deterministic checks run first, whatever the lane holds, so a drift the syntax
    tree can prove costs nothing. The model is asked only when they pass and the lane holds
    bytes nothing has answered for — neither the run's base nor the bytes the last check
    left it on. A lane on either is recorded as a check that judged nothing, whose
    checkpoint stops short of any keep no check has answered for. A verdict marks the cards
    since the last check and is an event, and a drift also marks every card that carried
    the drifted bytes, reverts the lane copy, re-points `best`, rewrites the workspace copy
    and escalates; its event records the bytes it refused (`drifted`) and the bytes the last
    check left the lane on (`from`), the run's base before its first, beside the bytes it
    rewound to (`sha`), so a later run's judge can be shown the change. The lane's bytes are
    stored either way, since the next check differences from them. A run the operator ended
    while the model answered is refused with `loop.TakenError` and the verdict dropped, so
    an end leaves the best where it was and the lane directory removed.
    """
    run = records.require_active(store, hyp_id, lanes.check_lane(lane))
    hyp = parse_yaml(
        Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), HYPOTHESIS_FILE
    )
    directory = ws.root / run.dir
    source = lane_strategy(store, run, directory)
    sha = store.put_blob(source)
    mark = checkpoint(store, run)
    counted = _card_count(store, run)
    ok, reason = align_static(hyp, source)
    if ok and sha in (run.base_sha, mark.sha):
        pending = _unanswered_keep(store, run, mark)
        store.event(
            ALIGNED,
            hyp_id,
            {
                "run_id": run.run_id,
                "cards": counted if pending is None else pending - 1,
                "sha": sha,
                "judged": False,
            },
        )
        return True, None
    if ok:
        ok, reason = _ask(ws, store, hyp, run, source, mark, lane)
        research_loop.ongoing(store, run)  # a run ended while the model answered is let go
    _mark(store, run, mark.cards, aligned=ok)
    if ok:
        store.event(
            ALIGNED, hyp_id, {"run_id": run.run_id, "cards": counted, "sha": sha, "judged": True}
        )
        return True, None
    _mark_bytes(store, run, sha)
    restored = _revert(ws, store, run, directory)
    store.event(
        DRIFTED,
        hyp_id,
        {
            "run_id": run.run_id,
            "cards": counted,
            "sha": restored,
            "drifted": sha,
            "from": mark.sha,
            "reason": reason,
        },
    )
    escalate(
        ws,
        store,
        MISALIGNED,
        hyp_id,
        f"{hyp_id} drifted from its thesis and was rewound to {restored[:7]}: {reason}",
        actions=f"kanso research show {hyp_id} --sha {restored[:7]} · kanso align check {hyp_id}",
    )
    return False, reason


def _ask(
    ws: Workspace,
    store: StateStore,
    hyp: Hypothesis,
    run: RunRecord,
    source: bytes,
    mark: Checkpoint,
    lane: str,
) -> tuple[bool, str | None]:
    """The model half: the thesis and the run's pinned program, the file, what has changed
    since the last check, and why this run and the hypothesis's earlier runs were rewound —
    and, for a forecast, the `forecast` block it must still forecast from, under the
    forecast's own instruction (`kanso.models.tasks.VARIANTS`).

    The program is the run's, not the workspace's: a `program.md` edited after the run began
    is not what its proposer was told, so it is not what its proposals are judged by. The
    two lists of reasons share `REWOUND_LINES` between them, this run's first.
    """
    dynamic: dict[str, object] = {
        STRATEGY_FILE: source.decode("utf-8", errors="replace"),
        "diff_since_last_check": diffs.unified(store.get_blob(mark.sha), source),
    }
    rewound = rewound_for(store, run, REWOUND_LINES)
    if rewound:
        dynamic["rewound_for"] = rewound
    earlier = rewound_before(store, run, REWOUND_LINES - len(rewound))
    if earlier:
        dynamic["rewound_in_earlier_runs"] = earlier
    stable: dict[str, object] = {
        "thesis": hyp.thesis,
        "mechanism": hyp.mechanism,
        "universe": sorted(hyp.universe),
        "horizon": hyp.horizon,
        PROGRAM_FILE: store.get_blob(run.program_sha).decode("utf-8", errors="replace"),
    }
    if hyp.forecast is not None:
        stable["forecast"] = hyp.forecast.model_dump(mode="json", exclude_none=True)
    inputs = CallInputs(
        subject=hyp.id,
        stable=stable,
        dynamic=dynamic,
        variant=forecasting.variant(ws, hyp),
    )
    answer = route(ws, store, TASK, inputs, lane=lane)
    if bool(answer.data["aligned"]):
        return True, None
    return False, str(answer.data["reason"]).strip() or _NO_REASON


def rewound_for(store: StateStore, run: RunRecord, limit: int) -> list[str]:
    """Why this run has been rewound, newest first: each reason a drift check gave, once.

    A reason is a sentence about `strategy.py` and the hypothesis it is meant to test, so
    unlike a failing certification gate's evidence it carries nothing measured on the
    embargoed window and nothing measured at all. What it carries is the one thing the
    rewound file cannot say: which direction a check refused, and why. The proposer reads it
    to stay off that direction and the judge to answer it the same way again. A reason given
    twice is one direction refused twice, so it is listed once and `limit` counts directions.
    """
    rows = store.connection.execute(
        "SELECT detail FROM events WHERE kind = ? AND subject = ?"
        " AND json_extract(detail, '$.run_id') = ? ORDER BY event_id DESC",
        (DRIFTED, run.hyp_id, run.run_id),
    ).fetchall()
    said: list[str] = []
    for row in rows:
        reason = str(json.loads(str(row["detail"])).get("reason") or "")
        if reason and reason not in said:
            said.append(reason)
        if len(said) == limit:
            break
    return said


def rewound_before(
    store: StateStore, run: RunRecord, limit: int, diff_lines: int = REWOUND_DIFF_LINES
) -> list[dict[str, object]]:
    """Why the hypothesis was rewound in its other runs, newest first, each with the change
    the check refused.

    A direction once each, as `rewound_for` lists them, and none this run was rewound for
    too: this run's own list says it already. Each entry is `{reason, run, same_program,
    same_thesis, diff}`: the run's tag; whether that run pinned the `program.md` this one did,
    and a `hypothesis.yaml` stating what a check reads of this one's (`_judged`), since the
    operator permits a direction by editing one of them; and the change as a unified diff from
    the bytes the run was rewound to, at most `diff_lines` lines (`_refused`), or `None` where
    there is none to show. Like `rewound_for` it carries nothing measured, on any window.
    """
    events = _earlier_drifts(store, run)
    same = _same_files(store, run)
    said = {
        str(detail.get("reason") or "") for row, detail in events if row["run_id"] == run.run_id
    }
    found: list[dict[str, object]] = []
    for row, detail in events:
        if len(found) >= limit:
            break
        reason = str(detail.get("reason") or "")
        if not reason or reason in said:
            continue
        said.add(reason)
        same_program, same_thesis = same(row)
        found.append(
            {
                "reason": reason,
                "run": str(row["tag"]),
                "same_program": same_program,
                "same_thesis": same_thesis,
                "diff": _refused(store, row, detail, diff_lines),
            }
        )
    return found


def directions_before(store: StateStore, run: RunRecord, limit: int) -> list[str]:
    """Why the hypothesis was rewound in its other runs, as its proposer is shown it: one line
    per direction, newest first, each once, at most `limit`.

    A line is `<tag>: <reason>`, the tag of the newest run refused in that direction, and
    `<tag> (under another program.md): <reason>`, `… (under another hypothesis.yaml)` or `…
    (under another program.md and hypothesis.yaml)` where that run pinned a `program.md`
    other than this run's, or a `hypothesis.yaml` stating other than what a check reads of
    this run's (`_judged`), as `rewound_before` decides `same_program` and `same_thesis`: the
    operator permits a direction by editing one of them. A reason longer than `REASON_LIMIT`,
    which only an older kanso wrote, is cut to it as `align_static` cuts one, so the bound is
    the code's and not the writers'.

    It walks what `rewound_before` walks, the drifts of runs on record, newest first, each
    reason once as recorded, but it keeps a reason this run was rewound for too: dropping it
    would move the proposer's system turn the moment this run was rewound. So the judge's
    earlier list, read with `limit = REWOUND_LINES` here, is always a subset of this one. No
    diff and nothing measured, on any window: a reason states a direction and carries no
    number. Fixed for the life of the run — a hypothesis has one active run, a drift is
    recorded only for it, and the pins the markers read never move — so the proposer reads
    it in the half a provider caches.
    """
    same = _same_files(store, run)
    said: set[str] = set()
    found: list[str] = []
    for row, detail in _earlier_drifts(store, run):
        if len(found) >= limit:
            break
        reason = str(detail.get("reason") or "")
        if row["run_id"] == run.run_id or not reason or reason in said:
            continue
        said.add(reason)
        same_program, same_thesis = same(row)
        other = [
            name
            for name, kept in ((PROGRAM_FILE, same_program), (HYPOTHESIS_FILE, same_thesis))
            if not kept
        ]
        marker = f" (under another {' and '.join(other)})" if other else ""
        found.append(f"{row['tag']}{marker}: {_cut(reason)}")
    return found


def _earlier_drifts(
    store: StateStore, run: RunRecord
) -> list[tuple[sqlite3.Row, dict[str, object]]]:
    """Every `drifted` event of this hypothesis whose run is on record, newest first, with that
    run's tag and pins: the one sequence `rewound_before` and `directions_before` both walk, so
    the judge's earlier list and the proposer's are read off the same rows in the same order.
    This run's own drifts are among them; each reader decides what it does with them."""
    rows = store.connection.execute(
        "SELECT e.event_id, e.subject, e.detail, r.run_id, r.tag, r.program_sha,"
        " r.hypothesis_sha FROM events e"
        " JOIN runs r ON r.run_id = json_extract(e.detail, '$.run_id') AND r.hyp_id = e.subject"
        " WHERE e.kind = ? AND e.subject = ? ORDER BY e.event_id DESC",
        (DRIFTED, run.hyp_id),
    ).fetchall()
    return [(row, json.loads(str(row["detail"]))) for row in rows]


def _same_files(store: StateStore, run: RunRecord) -> Callable[[sqlite3.Row], tuple[bool, bool]]:
    """Whether a drift's run pinned this run's `program.md`, and a `hypothesis.yaml` stating
    what a check reads of this run's (`_judged`).

    Each pin is parsed at most once a call, however many drifts share it: a reader runs on
    every proposal, the parser is pure Python, and a pin carrying a dated spread's table is a
    long file, so a parse per drift would make every proposal pay for the table again and
    again."""
    judged = cache(partial(_judged, store))

    def same(row: sqlite3.Row) -> tuple[bool, bool]:
        pin = str(row["hypothesis_sha"])
        return (
            row["program_sha"] == run.program_sha,
            pin == run.hypothesis_sha or judged(pin) == judged(run.hypothesis_sha),
        )

    return same


def _judged(store: StateStore, pin: str) -> dict[str, object]:
    """What a check reads of a pinned `hypothesis.yaml`, read as a plain mapping so a file
    pinned under an older schema is still read: the thesis, mechanism, universe and horizon
    the model is shown (`_ask`), and the resolution, bar size and data types the syntax tree
    compares the file against (`_Stated.of`), since re-pinning one of those is how an
    operator permits a direction the tree refused."""
    found = yaml.safe_load(store.get_blob(pin).decode("utf-8"))
    document = found if isinstance(found, dict) else {}
    return {
        "thesis": document.get("thesis"),
        "mechanism": document.get("mechanism"),
        "universe": sorted(str(name) for name in document.get("universe") or ()),
        "horizon": document.get("horizon"),
        "resolution": document.get("resolution"),
        "bar_resolution": document.get("bar_resolution"),
        "data_requirements": sorted(str(kind) for kind in document.get("data_requirements") or ()),
    }


def _refused(
    store: StateStore, row: sqlite3.Row, detail: dict[str, object], diff_lines: int
) -> str | None:
    """The change one drift refused, from the bytes it rewound to, at most `diff_lines` long:
    a longer one is cut to one line fewer and the rest counted on the last.

    The event names the refused bytes. One written before it did is read from the cards it
    judged, those since its run's check before it: a check that asks the model finds the lane
    on a keep among them and marks it not aligned, so the newest keep among them marked so is
    what it refused. With none — a drift the syntax tree found in bytes written into the lane
    by hand — the answer is `None`, since a keep marked before them is another drift's
    change. It is `None` too for a drift that refused the very bytes it rewound to, as one
    on a base that fails the syntax tree does: there is no change to show.
    """
    run_id = str(row["run_id"])
    drifted = detail.get("drifted")
    if drifted is None:
        keep = store.connection.execute(
            "SELECT strategy_sha FROM cards WHERE run_id = ? AND status = 'keep' AND aligned = 0"
            " AND seq <= ? AND seq > COALESCE((SELECT json_extract(detail, '$.cards')"
            " FROM events WHERE kind IN (?, ?) AND subject = ? AND event_id < ?"
            " AND json_extract(detail, '$.run_id') = ? ORDER BY event_id DESC LIMIT 1), 0)"
            " ORDER BY seq DESC LIMIT 1",
            (
                run_id,
                int(str(detail["cards"])),
                ALIGNED,
                DRIFTED,
                row["subject"],
                row["event_id"],
                run_id,
            ),
        ).fetchone()
        if keep is None:
            return None
        drifted = keep["strategy_sha"]
    lines = diffs.unified(
        store.get_blob(str(detail["sha"])), store.get_blob(str(drifted))
    ).splitlines(keepends=True)
    if not lines:
        return None
    if len(lines) <= diff_lines:
        return "".join(lines)
    shown = diff_lines - 1
    return "".join(lines[:shown]) + f"… {len(lines) - shown} more lines\n"


def _revert(ws: Workspace, store: StateStore, run: RunRecord, directory: Path) -> str:
    """Rewind to the last aligned keep of this run, or to the bytes it began with.

    The run's best is the run's to clear; the hypothesis's is cleared only when this run
    earned it, so a rewind in a run whose baseline discarded leaves a best another run
    earned standing. The workspace `strategy.py` follows the hypothesis's best, not the
    run's: it is rewritten when the best is now the bytes rewound to, or when there is no
    best left, and a best another run earned keeps its file.
    """
    keep = _last_aligned_keep(store, run)
    if keep is None:
        sha = run.base_sha
        store.connection.execute(
            "UPDATE runs SET best_sha = NULL, best_metric = NULL WHERE run_id = ?", (run.run_id,)
        )
        records.unset_best(store, run.hyp_id, run_id=run.run_id)
    else:
        sha, metric = keep
        records.set_best(store, run, sha, metric)
    source = store.get_blob(sha)
    lanes.write_atomic(directory / STRATEGY_FILE, source)
    if records.best_of(store, run.hyp_id)[0] in (sha, None):
        lanes.write_atomic(hypothesis_dir(ws, run.hyp_id) / STRATEGY_FILE, source)
    return sha


def _last_aligned_keep(store: StateStore, run: RunRecord) -> tuple[str, float] | None:
    """The newest keep of this run that a check has not marked drifted."""
    row = store.connection.execute(
        "SELECT strategy_sha, metric FROM cards WHERE run_id = ? AND status = 'keep'"
        " AND aligned = 1 ORDER BY seq DESC LIMIT 1",
        (run.run_id,),
    ).fetchone()
    return None if row is None else (str(row["strategy_sha"]), float(row["metric"]))


def _mark(store: StateStore, run: RunRecord, after: int, *, aligned: bool) -> None:
    """Mark every card *proposed* since the last check with this check's verdict.

    Never the run's baseline card. A check judges what the loop proposed, and no model
    proposed the bytes a run was handed: they are its base, and the run exists to climb
    from them. Marking that card drifted is what left a rewound run with nothing to fall
    back on — `_last_aligned_keep` looks for a keep with `aligned = 1`, the baseline is
    the only keep a young run has, and without it `_revert` clears the best and the next
    card that passes its constraints keeps at any metric at all. Reachable only when a
    run's *first* check drifts, which is why runs that had already been checked survived
    the same verdict untouched.
    """
    store.connection.execute(
        "UPDATE cards SET aligned = ? WHERE run_id = ? AND seq > ?",
        (int(aligned), run.run_id, max(after, BASELINE_SEQ)),
    )


def _mark_bytes(store: StateStore, run: RunRecord, sha: str) -> None:
    """Mark drifted every card of this run, bar the baseline, that carried these bytes.

    `_mark` reaches the cards since the last check. A keep before it was covered by a
    verdict on the file the lane held then, which in the loop is that keep or one built on
    it; a lane rewritten by hand can hand that pass to a keep it never held. Once the keep's
    own bytes are found drifted, `_last_aligned_keep` must not return it, or the rewind lands
    on the file it was judging. The baseline is left for the reason `_mark` gives.
    """
    store.connection.execute(
        "UPDATE cards SET aligned = 0 WHERE run_id = ? AND seq > ? AND strategy_sha = ?",
        (run.run_id, BASELINE_SEQ, sha),
    )


def _unanswered_keep(store: StateStore, run: RunRecord, mark: Checkpoint) -> int | None:
    """The first keep since the last check whose bytes no check has answered for, if any.

    A check that judges nothing must not count such a keep as checked. The base and the
    last check's bytes are answered for; any other keep past the checkpoint is a proposal
    no model has seen, which the loop never takes out of the lane but an operator who
    writes older bytes back by hand does.
    """
    row = store.connection.execute(
        "SELECT MIN(seq) FROM cards WHERE run_id = ? AND seq > ? AND status = 'keep'"
        " AND strategy_sha NOT IN (?, ?)",
        (run.run_id, max(mark.cards, BASELINE_SEQ), run.base_sha, mark.sha),
    ).fetchone()
    return None if row[0] is None else int(row[0])


def _card_count(store: StateStore, run: RunRecord) -> int:
    row = store.connection.execute(
        "SELECT COUNT(*) FROM cards WHERE run_id = ?", (run.run_id,)
    ).fetchone()
    return int(row[0])
