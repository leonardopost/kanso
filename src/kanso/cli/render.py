"""Turning a command's result into output and an exit code.

The command line is the only layer of kanso that prints. Every command computes a
`Report` — the object `--json` emits and the lines a human reads — or raises a
`KansoError`; this module renders exactly one of the two and exits with the code the
result or the failure carries. Under `--json` that is exactly one object on standard
output, the result on success and the error envelope on failure, so a caller parses one
document and branches on the exit code without scanning for a prefix.

An unexpected exception is rendered the same way, as the generic error with exit 1,
because a caller reading `--json` must never get a traceback where an object was
promised. An interrupt prints nothing and exits 130, but one that says what had been done by
then, which is said on standard error.

`verdict` lives here rather than beside one command because a gate reads the same way
wherever it is printed and two renderers of one thing would eventually disagree about it;
so does `stopped`, for what a period target did, which a measured card and a certificate
both print.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite

import click
import typer

from kanso.errors import Exit, KansoError
from kanso.schemas import EvaluatedGate, GateResult, PeriodStops

LABEL = 11
"""Width of the label column of the human two-column layout."""


@dataclass(frozen=True)
class Report:
    """What a command produced: the `--json` object, the human lines, the exit code."""

    data: dict[str, object]
    lines: tuple[str, ...] = ()
    code: Exit = Exit.OK


def emit(as_json: bool, work: Callable[[], Report]) -> None:
    """Run `work`, print its report or the failure envelope, and exit with the code."""
    try:
        report = work()
    except KansoError as error:
        _render_error(error, as_json)
        raise typer.Exit(int(error.code)) from None
    except KeyboardInterrupt as interrupt:
        if interrupt.args:
            click.echo(str(interrupt), err=True)
        raise
    except Exception as error:
        _render_error(KansoError(f"{type(error).__name__}: {error}"), as_json)
        raise typer.Exit(int(Exit.ERROR)) from None
    _render(report, as_json)
    raise typer.Exit(int(report.code))


def field(label: str, value: object) -> str:
    """One line of the human layout: a short label, then the value.

    A label as long as the column keeps one space rather than running into the value:
    `kanso hyp show` labels each row with a hypothesis id, which may be forty characters,
    and `instruments` is already eleven.
    """
    return f"{label:<{LABEL}}{value}" if len(label) < LABEL else f"{label} {value}"


def indent(text: str, width: int = LABEL) -> str:
    """A continuation line, aligned under the value column."""
    return f"{'':<{width}}{text}"


def finite(value: object) -> object:
    """`value` with every number JSON cannot hold made `null`.

    JSON has no infinity, and `json.dumps` writes one as `Infinity`, which a strict parser
    refuses. A catalogue states an unbounded end of a range as `.inf`, so a listing states it
    as no bound at all, the way the planner's prompt does (`kanso.criteria.resolved_ranges`).
    """
    if isinstance(value, float) and not isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: finite(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [finite(item) for item in value]
    return value


def verdict(gate: GateResult | EvaluatedGate, mark: int, name: int) -> str:
    """One gate: pass, fail or skip, then the numbers it decided on or why it decided none.

    A skipped gate is printed as a skip and not as a pass, even though a skip passes: what
    the reader needs to know is that nothing was tested, and "pass" would say the opposite.
    """
    verdicts = "skip" if gate.skipped is not None else ("pass" if gate.passed else "fail")
    evidence = ", ".join(f"{key}={value}" for key, value in sorted(gate.evidence.items()))
    return f"{verdicts:<{mark}}{gate.id:<{name}}{gate.skipped or evidence or 'no evidence'}"


def stopped(record: PeriodStops) -> str:
    """What a period target did over a run, as the `stops` line prints it: how many of the
    target's weeks it stopped, of the weeks the run traded in — counted off the target's own
    New York weeks, never the return periods."""
    return f"{record.stopped} of {record.periods} target periods"


def _render(report: Report, as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(report.data, indent=2, ensure_ascii=False, default=str))
        return
    for line in report.lines:
        click.echo(line)


def _render_error(error: KansoError, as_json: bool) -> None:
    if as_json:
        click.echo(json.dumps(error.payload(), indent=2, ensure_ascii=False, default=str))
        return
    click.echo(f"error: {error.message}", err=True)
    if error.remedy:
        click.echo(f"remedy: {error.remedy}", err=True)
