"""`kanso construct list`: the construct catalogue this workspace classifies onto.

A construct says what a hypothesis *is*: what it attaches to (`needs_host`), whether its
objective is measured alone or against its host (`objective_mode`), what a card of it is
measured by (`evaluates`), its parameters, and whether this version can run it (`runnable`).
The catalogue is the package's constructs and those the workspace's extensions provide, so
this reads the workspace — it imports its extensions, as `kanso classify` does — and lists
each construct with its `source`: `kanso` for one this package ships, the extension's name
otherwise. An extension that claims a built-in id is listed under `shadowed`, since the
built-in wins, and one whose items could not be read under `errors`.

Nothing it reads can hold certification-window evidence: it reads catalogue declarations,
never a certificate, a run, the state store or a catalog.
"""

from __future__ import annotations

import typer

from kanso.classify.construct import catalogue
from kanso.cli.commands import declares
from kanso.cli.context import JsonOption, global_json, open_workspace
from kanso.cli.render import Report, emit, field, indent
from kanso.workspace import Workspace

app = typer.Typer(help="The construct catalogue.", no_args_is_help=True)


@app.command("list")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=False)
def list_command(ctx: typer.Context, as_json: JsonOption = False) -> None:
    """List every construct a hypothesis here may be classified onto, and where it comes from."""
    emit(as_json or global_json(ctx), lambda: _list(open_workspace(ctx)))


def _list(ws: Workspace) -> Report:
    held = catalogue(ws)
    entries = [held.entries[key] for key in sorted(held.entries)]
    data: dict[str, object] = {
        "constructs": [
            {**entry.item.model_dump(mode="json"), "source": entry.source} for entry in entries
        ],
        "shadowed": [str(shadow) for shadow in held.shadowed],
        "errors": list(held.errors),
    }
    lines = [field("constructs", len(entries))]
    for entry in entries:
        item = entry.item
        runs = "runnable" if item.runnable else "not runnable"
        lines.append(
            field(
                item.id,
                f"{item.evaluates} · host {item.needs_host} · {item.objective_mode} · {runs} · "
                f"{entry.source}",
            )
        )
    lines += [indent(f"shadowed: {shadow}") for shadow in held.shadowed]
    lines += [indent(f"error: {error}") for error in held.errors]
    return Report(data=data, lines=tuple(lines))
