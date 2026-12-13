"""`kanso classify`: one call that says what a hypothesis is, written into its file.

The command is the operator's way of asking for the answer rather than stating it. Editing
`construct`, `objective` and `constraints` by hand and running `kanso hyp add` remains the
override path and needs no model at all; this is the same three keys, decided by the best
model the register has and checked against the catalogues before anything is written.

What it reports is what changed: the construct it chose and whether that construct can be
run by this version, the objective and its keep rule, the constraints every card will be
judged by, and whether a strategy stub was rendered. A stub is rendered only when the
hypothesis's `strategy.py` is still one kanso wrote, so the line is a fact about the file
rather than a promise about it. The `next` line names what to run next: `research begin` for
a construct this build runs, `forecast baseline` for a forecast, whose runner this build does
not ship, and `ext show` for any other construct it cannot run.

An objective the file already named is reported either way: kept, because the construct
chosen is measured in its mode, or replaced — the `replaced` line names it and says why, and
`--json` carries the same under `stated_objective`. An objective is the scalar every card is
kept by, so one that changed is not left for a reader to find in a diff.
"""

from __future__ import annotations

from typing import Any

import typer

from kanso.classify import catalogue
from kanso.classify.classify import StatedObjective, classify
from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent
from kanso.hyp import STRATEGY_FILE, hypothesis_dir
from kanso.research.lanes import DEFAULT_LANE
from kanso.schemas import Hypothesis
from kanso.workspace import Workspace


def classify_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    as_json: JsonOption = False,
) -> None:
    """Decide the construct, the objective and the constraints, and write them into the file."""
    emit(as_json or global_json(ctx), lambda: _classify(open_workspace(ctx), hyp_id))


# -- command bodies ---------------------------------------------------------------


def _classify(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        # Classification is always the operator's own act, so its spend is the
        # interactive lane's: no daemon lane ever classifies.
        classified = classify(ws, opened, hyp_id, lane=DEFAULT_LANE)
    hyp, stated = classified.hyp, classified.stated
    # Classification refuses an id the catalogue does not hold, so this always resolves.
    runnable = catalogue(ws).get(_construct(hyp)).runnable
    stub = hypothesis_dir(ws, hyp_id) / STRATEGY_FILE
    data: dict[str, Any] = {
        "id": hyp.id,
        "path": str(ws.path("hypotheses", hyp_id, "hypothesis.yaml")),
        "construct": None if hyp.construct is None else hyp.construct.model_dump(mode="json"),
        "runnable": runnable,
        "objective": None if hyp.objective is None else hyp.objective.model_dump(mode="json"),
        "stated_objective": None if stated is None else _stated(stated),
        "constraints": [item.model_dump(mode="json") for item in hyp.constraints or []],
        "strategy": str(stub),
    }
    lines = [
        field("classified", hyp.id),
        field("construct", _construct_line(hyp, runnable)),
        field("objective", _objective_line(hyp, stated)),
    ]
    if stated is not None and not stated.kept:
        lines.append(field("replaced", f"{stated.id or 'the stated objective'}: {stated.reason}"))
    lines.append(field("gates", ", ".join(item.id for item in hyp.constraints or []) or "none"))
    if hyp.construct is not None and hyp.construct.rationale:
        lines.append(indent(hyp.construct.rationale))
    lines.append(field("next", _next(hyp, runnable)))
    return Report(data=data, lines=tuple(lines))


def _next(hyp: Hypothesis, runnable: bool) -> str:
    """What to run next: research it, read a forecast's baseline, or see what this build runs.

    A forecast this build cannot run still has a bar it would be scored against, and that is
    what can be read of it; an extension cannot supply its construct (`docs/extensions.md`)."""
    if runnable:
        return f"kanso research begin {hyp.id}"
    if hyp.forecast is not None:
        return f"kanso forecast baseline {hyp.id}"
    return f"this build cannot run a {_construct(hyp)}; see `kanso ext show`"


def _construct(hyp: Hypothesis) -> str:
    """The construct the classification chose; a classified hypothesis always has one."""
    return "" if hyp.construct is None else hyp.construct.id


def _construct_line(hyp: Hypothesis, runnable: bool) -> str:
    host = (
        "" if hyp.construct is None or hyp.construct.host is None else f" on {hyp.construct.host}"
    )
    return f"{_construct(hyp)}{host}{'' if runnable else ' (not runnable in this build)'}"


def _objective_line(hyp: Hypothesis, stated: StatedObjective | None) -> str:
    if hyp.objective is None:  # pragma: no cover - a classified hypothesis carries one
        return "unclassified"
    params = hyp.objective.params
    kept = " · stated in the file, kept" if stated is not None and stated.kept else ""
    return f"{hyp.objective.id} · min_delta {params.min_delta} · k_se {params.k_se}{kept}"


def _stated(stated: StatedObjective) -> dict[str, Any]:
    """What became of the objective the file named, as `--json` carries it."""
    return {"id": stated.id, "kept": stated.kept, "reason": stated.reason}
