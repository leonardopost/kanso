"""`kanso hyp`: scaffolding a hypothesis, validating it, registering it, retiring it.

A hypothesis is a file the operator writes and kanso pins. `new` renders the three files a
run is scoped to; `validate` says whether the file is admissible and changes nothing;
`add` registers it or re-pins it under the sha256 of its bytes; `show` reports what is
registered and `retire` ends its life.

`explore` asks the best model on the register for a new hypothesis, written as a draft under
`hypotheses/<id>/` from what the research of a registered one learned, and registers
nothing: the report's `next` is `validate`, and `add` is still the operator's.

`validate` and `add` are the operator's override path for a classification: edit the file,
check it, re-pin it. Both refuse a file that is not admissible with exit 3 — `validate` a
`strategy.py` beside it that binds a name its base class owns as well, which the baseline
card would refuse — and `add` and `retire` refuse a hypothesis with an active run with exit
2, because a run is pinned to the bytes it began with and moving the pin under it would
silently change what it is testing.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, cast

import typer

from kanso import hyp
from kanso.cli.commands import declares
from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent
from kanso.hyp import Registration
from kanso.hyp.registry import PAIRED
from kanso.research import records
from kanso.research.explore import explore
from kanso.research.keep import false_keep
from kanso.research.lanes import DEFAULT_LANE
from kanso.schemas import Hypothesis, PriorTrials
from kanso.state import StateStore
from kanso.workspace import Workspace

app = typer.Typer(
    help="Hypotheses: scaffold, validate, register, show, retire, explore.",
    no_args_is_help=True,
)

PathArgument = Annotated[Path, typer.Argument(metavar="PATH", help="A `hypothesis.yaml`.")]


@app.command("new")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=False)
def new_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    forecast: Annotated[
        bool,
        typer.Option(
            "--forecast",
            help="Scaffold a forecast: the forecast protocol and a forecaster as the stub.",
        ),
    ] = False,
    as_json: JsonOption = False,
) -> None:
    """Scaffold `hypotheses/<id>/` with the hypothesis, the program and a strategy stub."""
    emit(as_json or global_json(ctx), lambda: _new(open_workspace(ctx), hyp_id, forecast))


@app.command("validate")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=False)
def validate_command(ctx: typer.Context, path: PathArgument, as_json: JsonOption = False) -> None:
    """Say whether the file is admissible, and change nothing either way."""
    emit(as_json or global_json(ctx), lambda: _validate(open_workspace(ctx), path))


@app.command("add")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def add_command(ctx: typer.Context, path: PathArgument, as_json: JsonOption = False) -> None:
    """Register the hypothesis, or re-pin an already registered one."""
    emit(as_json or global_json(ctx), lambda: _add(open_workspace(ctx), path))


@app.command("show")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def show_command(
    ctx: typer.Context,
    hyp_id: Annotated[
        str | None, typer.Argument(metavar="ID", help="One hypothesis (default: list them).")
    ] = None,
    as_json: JsonOption = False,
) -> None:
    """Show one registration, or list every one of them."""
    emit(as_json or global_json(ctx), lambda: _show(open_workspace(ctx), hyp_id))


@app.command("retire")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def retire_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Retire a hypothesis. Its cards, blobs and certificates stay in state."""
    emit(as_json or global_json(ctx), lambda: _retire(open_workspace(ctx), hyp_id))


@app.command("resume")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def resume_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Put a retired hypothesis back to `researching`, and clear its failure count."""
    emit(as_json or global_json(ctx), lambda: _resume(open_workspace(ctx), hyp_id))


@app.command("explore")
@declares(exits=(0, 1, 2, 3), calls_model=True, writes_workspace=True, reads_store=True)
def explore_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Write a new draft hypothesis from what this one's research learned."""
    emit(as_json or global_json(ctx), lambda: _explore(open_workspace(ctx), hyp_id))


# -- command bodies ---------------------------------------------------------------


def _new(ws: Workspace, hyp_id: str, forecast: bool) -> Report:
    directory = hyp.scaffold(ws, hyp_id, forecast=forecast)
    files = sorted(path.name for path in directory.iterdir())
    data: dict[str, Any] = {"id": hyp_id, "dir": str(directory), "files": files}
    lines = (
        field("hypothesis", hyp_id),
        field("dir", directory),
        field("files", ", ".join(files)),
        field("next", f"edit the files, then `kanso hyp add {directory / hyp.HYPOTHESIS_FILE}`"),
    )
    return Report(data=data, lines=lines)


def _validate(ws: Workspace, path: Path) -> Report:
    admitted = hyp.admit(ws, path)
    hyp.check_strategy(ws, admitted.hyp.id)
    data = {**_summary(admitted.hyp, path), "warnings": list(admitted.warnings)}
    lines = _summary_lines(admitted.hyp, path, "valid") + _warnings(admitted.warnings)
    return Report(data=data, lines=lines)


def _add(ws: Workspace, path: Path) -> Report:
    with store(ws) as opened:
        admitted = hyp.register(ws, opened, path)
        registration = _registration(ws, opened, admitted.hyp.id)
    data = {
        **_summary(admitted.hyp, path),
        **registration.payload(),
        "warnings": list(admitted.warnings),
    }
    lines = (
        _summary_lines(admitted.hyp, path, "registered")
        + (
            field("status", registration.status),
            field("sha", registration.hypothesis_sha),
            field("keep", _keep(registration, admitted.hyp)),
        )
        + _warnings(admitted.warnings)
    )
    return Report(data=data, lines=lines)


def _keep(registration: Registration, pinned: Hypothesis | None = None) -> str:
    """The keep rule a registration's cards are judged under, and, given the file it pinned,
    how often its `k_se` keeps a change worth nothing under that rule."""
    if registration.keep_rule != PAIRED:
        return (
            f"{registration.keep_rule} · pinned before the bar was struck on the error of the "
            "difference, so cards are judged on the larger of it and their own error, the rule "
            "k_se was chosen for; `kanso hyp add` moves it to paired"
        )
    if pinned is None or pinned.objective is None:
        return PAIRED
    k_se = pinned.objective.params.k_se
    return (
        f"{PAIRED} · k_se {k_se:g} errors of the difference from the best: a change worth "
        f"nothing is kept about {false_keep(k_se):.2g} of the time"
    )


def _warnings(warnings: tuple[str, ...]) -> tuple[str, ...]:
    """One `warning` line for each thing a file was admitted with that an operator should read."""
    return tuple(field("warning", warning) for warning in warnings)


def _show(ws: Workspace, hyp_id: str | None) -> Report:
    with store(ws) as opened:
        found = hyp.show(ws, opened, hyp_id)
        listed = [found] if isinstance(found, Registration) else found
        declared = {item.hyp_id: records.declared_prior(opened, item.hyp_id) for item in listed}
    if isinstance(found, Registration):
        prior = declared[found.hyp_id]
        lines = [
            field("hypothesis", found.hyp_id),
            field("status", found.status),
            field("sha", found.hypothesis_sha),
            field("pinned", "yes" if found.pinned else "no (the workspace file has moved)"),
            field("construct", found.construct or "unclassified"),
            field("objective", found.objective or "unclassified"),
            field("keep", _keep(found)),
            *_prior_lines(prior),
            field("best", _best(found)),
            field("run", found.active_run or "none active"),
        ]
        return Report(data={**found.payload(), **_prior(prior)}, lines=tuple(lines))
    data: dict[str, Any] = {
        "hypotheses": [{**item.payload(), **_prior(declared[item.hyp_id])} for item in found]
    }
    rows = [
        field(item.hyp_id, f"{item.status} · {item.construct or 'unclassified'} · {_best(item)}")
        for item in found
    ]
    return Report(data=data, lines=tuple(rows) or (field("hypotheses", "none registered"),))


def _registration(ws: Workspace, opened: StateStore, hyp_id: str) -> Registration:
    """The registration of one id; `show` answers with a list only when given no id."""
    return cast(Registration, hyp.show(ws, opened, hyp_id))


def _retire(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        hyp.retire(ws, opened, hyp_id)
        registration = _registration(ws, opened, hyp_id)
    return Report(
        data=registration.payload(),
        lines=(field("hypothesis", hyp_id), field("status", registration.status)),
    )


def _resume(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        was = hyp.resume(ws, opened, hyp_id)
        registration = _registration(ws, opened, hyp_id)
    return Report(
        data={**registration.payload(), "was": was},
        lines=(
            field("hypothesis", hyp_id),
            field("status", f"{was} -> {registration.status}"),
            field("next", f"kanso research queue add {hyp_id}"),
        ),
    )


def _explore(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        # Exploring by hand is the operator's own act, so its spend is the interactive lane's.
        written = explore(ws, opened, hyp_id, lane=DEFAULT_LANE)
    path = written.directory / hyp.HYPOTHESIS_FILE
    seed = written.seed
    start, end = seed.window
    measured = (
        f"{seed.metric:.6g} ± {seed.se:.3g} · {seed.trades} trades · {seed.objective} as a card "
        f"of {written.parent} over {start}..{end} · {seed.books} book(s) compared"
    )
    lines = (
        field("explored", f"{written.hyp_id} · from {written.parent}"),
        field("dir", written.directory),
        field("tags", ", ".join(written.tags)),
        field("seed", measured),
        indent(written.rationale),
        field("inbox", written.escalation_id),
        field("next", f"kanso hyp validate {path}"),
    )
    return Report(data=written.payload(), lines=lines)


def _best(registration: Registration) -> str:
    if registration.best_sha is None:
        return "no keep yet"
    return f"{registration.best_sha[:7]} at {registration.best_metric:.6f}"


def _summary(hypothesis: Hypothesis, path: Path) -> dict[str, Any]:
    windows = hypothesis.windows
    return {
        "id": hypothesis.id,
        "path": str(path),
        "mechanism": hypothesis.mechanism,
        "universe": list(hypothesis.universe),
        "resolution": hypothesis.resolution,
        "bar_resolution": hypothesis.bar_resolution,
        "data_requirements": list(hypothesis.data_requirements),
        "windows": {
            "research": [str(windows.research.start), str(windows.research.end)],
            "certification": [str(windows.certification.start), str(windows.certification.end)],
            "forward": [str(windows.forward.start), None],
        },
        "construct": None if hypothesis.construct is None else hypothesis.construct.id,
        "objective": None if hypothesis.objective is None else hypothesis.objective.id,
        "constraints": [item.id for item in hypothesis.constraints or []],
        **_prior(hypothesis.prior_trials),
    }


def _prior(declared: PriorTrials | None) -> dict[str, Any]:
    """The `prior_trials` a file states, as its JSON carries it: the block, or `null`."""
    return {"prior_trials": None if declared is None else declared.model_dump(mode="json")}


def _prior_lines(declared: PriorTrials | None) -> tuple[str, ...]:
    """One `prior_trials` line where a file states the grid that chose its seed."""
    if declared is None:
        return ()
    stated = f"{declared.count} · {declared.source} · {declared.sha256[:7]}"
    return (field("prior_trials", stated),)


def _summary_lines(hypothesis: Hypothesis, path: Path, verdict: str) -> tuple[str, ...]:
    windows = hypothesis.windows
    return (
        field(verdict, f"{hypothesis.id} · {path}"),
        field("universe", ", ".join(hypothesis.universe)),
        field("grain", f"{hypothesis.grain} · {', '.join(hypothesis.data_requirements)}"),
        indent(f"research      {windows.research.start}..{windows.research.end}"),
        indent(f"certification {windows.certification.start}..{windows.certification.end}"),
        indent(f"forward       {windows.forward.start}.."),
        *_prior_lines(hypothesis.prior_trials),
    )
