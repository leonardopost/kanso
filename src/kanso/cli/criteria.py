"""`kanso criteria list`: the criteria toolbox, as the library declares it.

Every objective and every gate is a file under `kanso/criteria/library/`, and this lists them
as written there: an objective with the hypotheses it applies to and its priority, a gate with
the stage it runs at and the claims it makes — `required`, `deflates`, `required_for`,
`together`, `forecast_params`, `reads`, `books`, `forecasts` — and each with when it is
meaningful, the parameters it takes and the range each may be chosen from. A range bound written
against a run's own scale — `1 * folds` — is listed as written, since no hypothesis is named to
resolve it against, and an unbounded end as `null`. `criteria_version` is the digest a run
records of the toolbox that judged it.

A workspace cannot provide an objective or a gate, so this opens none: the toolbox is the
package's alone. Nothing it reads can hold certification-window evidence: it reads the
library's declarations, never a certificate, a run or a catalog.
"""

from __future__ import annotations

import typer

from kanso.cli.commands import declares
from kanso.cli.context import JsonOption, global_json
from kanso.cli.render import Report, emit, field, finite, indent
from kanso.criteria import catalogue, criteria_version
from kanso.schemas import CriteriaItem

app = typer.Typer(help="The criteria toolbox: objectives and gates.", no_args_is_help=True)


@app.command("list")
@declares(exits=(0, 1, 2), calls_model=False, writes_workspace=False, reads_store=False)
def list_command(ctx: typer.Context, as_json: JsonOption = False) -> None:
    """List every objective and gate with its capabilities, parameters and ranges."""
    emit(as_json or global_json(ctx), _list)


def _list() -> Report:
    items = catalogue().values()
    objectives = [item for item in items if item.kind == "objective"]
    gates = [item for item in items if item.kind == "gate"]
    data: dict[str, object] = {
        "criteria_version": criteria_version(),
        "objectives": [_payload(item) for item in objectives],
        "gates": [_payload(item) for item in gates],
    }
    lines = [
        field("toolbox", criteria_version()),
        field("objectives", len(objectives)),
        *(_line(item, "objective") for item in objectives),
        field("gates", len(gates)),
        *(_line(item, str(item.stage)) for item in gates),
    ]
    return Report(data=data, lines=tuple(lines))


def _payload(item: CriteriaItem) -> object:
    return finite(item.model_dump(mode="json"))


def _line(item: CriteriaItem, where: str) -> str:
    params = ", ".join(item.params) or "no parameters"
    return indent(f"{item.id} · {where} · {params}")
