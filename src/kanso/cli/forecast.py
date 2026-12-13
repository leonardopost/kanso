"""`kanso forecast`: what a forecast hypothesis is scored against.

`baseline` prints the bar a forecaster must beat on the research window: per horizon, every
naive member eligible there with its loss under the objective's weights, the strongest of
them, how many origins the window scores and the first and last of them; beside them the
sessions the catalog left missing, the window's early closes, and the shas of the panel, the
target and the reference (`kanso.forecast.baseline`). It reads the research window alone and
stores nothing.

It exits 2 for a hypothesis that is not registered or states no forecast, one that names no
objective, and one no snapshot covers (remedy `kanso data snapshot`), as for any refusal of
the panel or the reference that names a remedy; and 3 for a forecast block the workspace no
longer admits, as `kanso hyp validate` would refuse it.
"""

from __future__ import annotations

from typing import Any

import typer

from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent
from kanso.forecast.baseline import Baseline, research
from kanso.workspace import Workspace

app = typer.Typer(help="Forecasts: the bar a forecaster must beat.", no_args_is_help=True)


@app.command("baseline")
def baseline_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Strike the strongest naive on the research window and print it, per horizon."""
    emit(as_json or global_json(ctx), lambda: _baseline(open_workspace(ctx), hyp_id))


def _baseline(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        found = research(ws, opened, hyp_id)
    return Report(data=_data(found), lines=_lines(found))


def _horizons(found: Baseline) -> list[dict[str, Any]]:
    """Each horizon's eligible members, lowest loss first, the strongest and the origins."""
    reference = found.reference
    scored = [day for day, kept in zip(reference.days, reference.scored, strict=True) if kept]
    rows: list[dict[str, Any]] = []
    for column, h in enumerate(reference.horizons):
        eligible = {
            name: losses[column]
            for name, losses in reference.losses.items()
            if losses[column] is not None
        }
        rows.append(
            {
                "h": h,
                "strongest": reference.strongest[column],
                "loss": reference.normaliser[column],
                "n": len(scored),
                "first": scored[0].isoformat(),
                "last": scored[-1].isoformat(),
                "members": dict(sorted(eligible.items(), key=lambda item: (item[1], item[0]))),
            }
        )
    return rows


def _data(found: Baseline) -> dict[str, Any]:
    reference, panel = found.reference, found.panel
    return {
        "id": found.hyp.id,
        "objective": found.objective,
        "loss": reference.loss,
        "window": {
            "start": reference.window[0].isoformat(),
            "end": reference.window[1].isoformat(),
        },
        "folds": reference.folds,
        "warmup": panel.warmup,
        "snapshot": found.snapshot.snapshot_id,
        "sessions": len(panel.days),
        "missing": [day.isoformat() for day in panel.missing_days],
        "early_closes": [day.isoformat() for day in found.early_closes],
        "target": reference.target,
        "panel_sha": panel.sha,
        "reference": reference.sha,
        "horizons": _horizons(found),
    }


def _lines(found: Baseline) -> tuple[str, ...]:
    reference, panel = found.reference, found.panel
    start, end = reference.window
    lines = [
        field("baseline", f"{found.hyp.id} · {found.objective} · {start}..{end}"),
        field("snapshot", found.snapshot.snapshot_id),
        field(
            "panel",
            f"{len(panel.days)} sessions, {panel.warmup} of them warmup · {reference.folds} folds",
        ),
        field("missing", _days(panel.missing_days)),
        field("early", _days(found.early_closes)),
        field("target", reference.target),
        field("panel_sha", panel.sha),
        field("reference", reference.sha),
    ]
    for row in _horizons(found):
        lines.append(
            field(
                f"h {row['h']}",
                f"{row['strongest']} {reference.loss} {row['loss']:.6g} · {row['n']} origins "
                f"{row['first']}..{row['last']}",
            )
        )
        lines.append(
            indent(", ".join(f"{name} {loss:.6g}" for name, loss in row["members"].items()))
        )
    return tuple(lines)


def _days(days: tuple[Any, ...]) -> str:
    return ", ".join(day.isoformat() for day in days) if days else "none"
