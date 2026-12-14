"""`kanso replay`: running a target over historical data on either code path, and comparing.

`run` replays one target — a composed strategy version, or a hypothesis's card — from its
forward window through the last day the catalog serves, on the live code path (`node`) or
the research one (`engine`). `parity` runs both and compares the order intents they
produced, reporting the first divergence or that the two paths agreed. `show` prints one
session, or lists the sessions the workspace holds.

Replay always executes against the simulated client, whatever a stage is configured with: a
replay feeds history and a broker fills against current prices, so the pairing would fill
orders at prices unrelated to the data that triggered them.

Nothing here writes a card, moves a hypothesis's `best` or certifies anything. Replay is
evaluation over the one window nothing may backtest, and its numbers are for a person to
read rather than for the research loop to select on. A replay whose range reaches its
target's forward window records the read that counts it as a look of its lineage there
(`kanso.certify.looks`), and `run` and `parity` each say which look it was — `forward_look`
under `--json`, a `forward` line otherwise — or that it was none: a range that read no forward
day, or a parity of a version over days a stage already showed it.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Annotated, Any

import typer

from kanso.certify.looks import forward_looks, read_of
from kanso.cli.commands import declares
from kanso.cli.context import JsonOption, global_json, open_workspace, store
from kanso.cli.data import as_date
from kanso.cli.render import Report, emit, field, indent, stopped
from kanso.cli.strat import target
from kanso.replay import NODE
from kanso.replay import parity as run_parity
from kanso.replay import run as run_replay
from kanso.replay import sessions as list_sessions
from kanso.replay import show as read_session

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.replay import Session
    from kanso.schemas import PeriodStops
    from kanso.state import StateStore
    from kanso.workspace import Workspace

app = typer.Typer(
    help="Replaying a target, and comparing the two code paths.", no_args_is_help=True
)

StrategyOption = Annotated[
    str | None,
    typer.Option(
        "--strategy", metavar="STRATEGY[@V]", help="A composed version (default: latest)."
    ),
]
HypOption = Annotated[
    str | None, typer.Option("--hyp", metavar="ID", help="A hypothesis, replayed as one card.")
]
ShaOption = Annotated[
    str | None, typer.Option("--sha", metavar="S", help="A card's sha (default: `best`).")
]
FromOption = Annotated[
    str | None, typer.Option("--from", metavar="DATE", help="First day (default: forward start).")
]
ToOption = Annotated[
    str | None, typer.Option("--to", metavar="DATE", help="Last day (default: the catalog's).")
]
SpeedOption = Annotated[float, typer.Option("--speed", metavar="N", help="Wall-clock pacing.")]
ModeOption = Annotated[str, typer.Option("--mode", metavar="MODE", help="`node` or `engine`.")]

MODE, LABEL = 8, 24
"""Widths of the mode and target columns of the human session list."""

UNHASHED = "not recorded"
"""What a session written before kanso kept the stream's digest shows in its place."""


@app.command("run")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def run_command(
    ctx: typer.Context,
    strategy: StrategyOption = None,
    hyp: HypOption = None,
    sha: ShaOption = None,
    from_: FromOption = None,
    to: ToOption = None,
    speed: SpeedOption = 0.0,
    mode: ModeOption = NODE,
    as_json: JsonOption = False,
) -> None:
    """Replay one target over the catalog and write the session it produced."""
    emit(
        as_json or global_json(ctx),
        lambda: _run(
            open_workspace(ctx),
            strategy,
            hyp,
            sha,
            as_date(from_, "--from"),
            as_date(to, "--to"),
            speed,
            mode,
        ),
    )


@app.command("parity")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def parity_command(
    ctx: typer.Context,
    strategy: StrategyOption = None,
    hyp: HypOption = None,
    sha: ShaOption = None,
    from_: FromOption = None,
    to: ToOption = None,
    speed: SpeedOption = 0.0,
    ts_ns: Annotated[
        int, typer.Option("--ts-ns", metavar="N", help="Instant tolerance, in nanoseconds.")
    ] = 0,
    as_json: JsonOption = False,
) -> None:
    """Replay on both code paths over the same days and compare the order intents."""
    emit(
        as_json or global_json(ctx),
        lambda: _parity(
            open_workspace(ctx),
            strategy,
            hyp,
            sha,
            as_date(from_, "--from"),
            as_date(to, "--to"),
            speed,
            ts_ns,
        ),
    )


@app.command("show")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=False)
def show_command(
    ctx: typer.Context,
    session: Annotated[
        str | None,
        typer.Argument(metavar="SESSION", help="A session id, or nothing to list them."),
    ] = None,
    as_json: JsonOption = False,
) -> None:
    """Print one session, or list every session this workspace holds."""
    emit(as_json or global_json(ctx), lambda: _show(open_workspace(ctx), session))


# -- command bodies ---------------------------------------------------------------


def _run(
    ws: Workspace,
    strategy: str | None,
    hyp: str | None,
    sha: str | None,
    start: date | None,
    end: date | None,
    speed: float,
    mode: str,
) -> Report:
    name, version = _target(strategy)
    with store(ws) as opened:
        made = run_replay(
            ws,
            opened,
            strategy=name,
            version=version,
            hyp=hyp,
            sha=sha,
            start=start,
            end=end,
            speed=speed,
            mode=mode,
        )
        look, said = _forward(opened, made.session_id)
    data: dict[str, Any] = {
        **_dumped(made),
        "path": str(_session_dir(ws, made)),
        "forward_look": look,
    }
    lines = (*_session_lines(ws, made), field("forward", said), field("next", "kanso replay show"))
    return Report(data=data, lines=lines)


def _parity(
    ws: Workspace,
    strategy: str | None,
    hyp: str | None,
    sha: str | None,
    start: date | None,
    end: date | None,
    speed: float,
    ts_ns: int,
) -> Report:
    name, version = _target(strategy)
    with store(ws) as opened:
        found = run_parity(
            ws,
            opened,
            strategy=name,
            version=version,
            hyp=hyp,
            sha=sha,
            start=start,
            end=end,
            speed=speed,
            ts_ns=ts_ns,
        )
        look, said = _forward(opened, found.node)
    data: dict[str, Any] = {**found.payload(), "forward_look": look}
    lines = (
        field("parity", "identical" if found.divergence is None else found.divergence.render()),
        field("node", _path(found.node, found.node_released, len(found.node_orders))),
        field("engine", _path(found.engine, found.engine_released, len(found.engine_orders))),
        field("compared", f"{found.compared} · tolerance {found.ts_ns} ns"),
        field("widest", f"{found.max_ts_delta_ns} ns apart"),
        *_stops_lines(found.node_period_stops, found.engine_period_stops),
        field("forward", said),
    )
    return Report(data=data, lines=lines)


def _show(ws: Workspace, session: str | None) -> Report:
    if session is not None:
        found = read_session(ws, session)
        data: dict[str, Any] = {**_dumped(found), "path": str(_session_dir(ws, found))}
        return Report(data=data, lines=_session_lines(ws, found))
    held = list_sessions(ws)
    listing: dict[str, Any] = {"sessions": [_dumped(one) for one in held]}
    lines = [field("sessions", f"{len(held)} held")]
    lines += [
        f"{one.mode:<{MODE}}{one.target:<{LABEL}}{one.session_id}  "
        f"{one.from_}..{one.to} · {one.intents} intent(s)"
        for one in held
    ]
    return Report(data=listing, lines=tuple(lines))


# -- rendering --------------------------------------------------------------------


def _forward(opened: StateStore, session_id: str) -> tuple[dict[str, Any] | None, str]:
    """Which look at its lineage's forward window a replay's session was, as `--json` carries
    it under `forward_look` and as the `forward` line says it: `null` where its range read no
    forward day, and `look` `null` where the read was exempt."""
    read = read_of(opened, session_id)
    if read is None or read.forward_start is None:
        return None, "no look: the range reads no day of its hypothesis's forward window"
    found = forward_looks(opened, read.hyp_id, read.forward_start)
    place = None if read.exempt is not None else found.place(read.of)
    look: dict[str, Any] = {
        "hyp": read.hyp_id,
        "forward_start": read.forward_start.isoformat(),
        "from": None if read.first is None else read.first.isoformat(),
        "to": None if read.last is None else read.last.isoformat(),
        "exempt": read.exempt,
        "look": place,
        "looks": len(found.taken),
        "lineage": list(found.lineage),
    }
    if place is None:
        return look, f"no look: the paper or live stage already ran {read.target} over these days"
    return look, (
        f"look {place} of {len(found.taken)} at {read.hyp_id}'s forward window from "
        f"{read.forward_start} · by {', '.join(found.lineage)}"
    )


def _dumped(session: Session) -> dict[str, Any]:
    """A session as `--json` prints it: every field of its record, `commands` only where it
    recorded them — under a stated `costs.orders_per_minute` — and `period_stops` only where
    it recorded them — under a `period_target` — so any other session prints what it printed
    before kanso kept either, as `Parity.payload` writes parity's."""
    unrecorded = {
        name
        for name, value in (("commands", session.commands), ("period_stops", session.period_stops))
        if value is None
    }
    return session.model_dump(mode="json", by_alias=True, exclude=unrecorded or None)


def _stops_lines(node: PeriodStops | None, engine: PeriodStops | None) -> tuple[str, ...]:
    """Each path's period stops on a `stops` line, where either session recorded them."""
    if node is None and engine is None:
        return ()
    paths = (("node", node), ("engine", engine))
    return (
        field(
            "stops",
            " · ".join(f"{path} {'none' if one is None else stopped(one)}" for path, one in paths),
        ),
    )


def _target(strategy: str | None) -> tuple[str | None, int | None]:
    """The `--strategy` argument split into an id and a version, or neither."""
    if strategy is None:
        return None, None
    return target(strategy)


def _path(session_id: str, released: int, intents: int) -> str:
    """One code path's half of a parity result: its session, what it was fed, what it sent."""
    return f"{session_id} · {released} point(s) · {intents} intent(s)"


def _session_dir(ws: Workspace, session: Session) -> Any:
    """Where a session's record and its intents live."""
    from kanso.replay.record import session_dir

    return session_dir(ws, session.session_id)


def _session_lines(ws: Workspace, session: Session) -> tuple[str, ...]:
    """One session as a human reads it: what ran, over what, and what came back."""
    return (
        field("session", f"{session.session_id} · {session.mode} · {session.target}"),
        field(
            "range",
            f"{session.from_}..{session.to} · speed {session.speed:g} · exec {session.exec_}",
        ),
        field(
            "stream", f"{session.released} point(s) · sha256 {session.stream_sha256 or UNHASHED}"
        ),
        indent(", ".join(session.instruments)),
        field("intents", str(session.intents)),
        *(() if session.period_stops is None else (field("stops", stopped(session.period_stops)),)),
        field("written", _session_dir(ws, session)),
    )
