"""`kanso forecast`: what a forecast hypothesis is scored against, what a card answered, and the
sessions ahead.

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

`show` prints a forecast card's digest (`kanso.schemas.ForecastDigest`) — the hypothesis's
best by default, or the newest card of the bytes `--sha` names: per horizon its skill and
error, the strongest naive there and its loss, and the calibration reading; its skill on each
fold and in each year. `--series` adds, at every scored origin, its answers, the outcomes and
the strongest naive's answers, read from what the card and its run's reference stored, which
is the research window and nothing else. It exits 2 where there is no best and no `--sha`, and
for bytes no forecast card of the hypothesis answered; 3 for a `--sha` that names no card of it
or several.

`next` gives one forecaster's numbers for the sessions after the last one to have closed
(`kanso.forecast.live`), under `certified` or under `unproven` and the other `null`. It records the
forecast before it prints it. The status heads the output and every line that holds a number, so
one quoted line still carries it, and neither a skill nor a number a certification struck is
printed beside an answer. It exits 2, recording nothing and printing no number, for every refusal
of that module, and 3 as `show` does for a `--sha`. An unproven forecast was asked for and is
labelled, so it exits 0.

`issued` prints every forecast `next` recorded, oldest first, under the label it was given with,
and what each of its horizons met; with none it says so. It changes nothing.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date, datetime
from typing import Annotated, Any

import numpy as np
import typer

from kanso.cli.commands import declares
from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent
from kanso.criteria.run import ForecastRun
from kanso.errors import PreconditionError
from kanso.forecast import live
from kanso.forecast.baseline import Baseline, research
from kanso.research import records
from kanso.schemas import (
    Card,
    ForecastDigest,
    Hypothesis,
    IssuedForecast,
    IssuedHorizon,
    IssuedInput,
)
from kanso.state import StateStore
from kanso.workspace import Workspace

app = typer.Typer(
    help="Forecasts: the bar a forecaster must beat, what a card answered, and the sessions ahead.",
    no_args_is_help=True,
)


@app.command("baseline")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def baseline_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Strike the strongest naive on the research window and print it, per horizon."""
    emit(as_json or global_json(ctx), lambda: _baseline(open_workspace(ctx), hyp_id))


@app.command("show")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def show_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    sha: Annotated[
        str | None, typer.Option("--sha", metavar="S", help="A card's sha (default: `best`).")
    ] = None,
    series: Annotated[
        bool,
        typer.Option("--series", help="Add every scored origin's answers, outcomes and bar."),
    ] = False,
    as_json: JsonOption = False,
) -> None:
    """Print what a forecast card answered: its digest, and with --series every origin."""
    emit(
        as_json or global_json(ctx),
        lambda: _show(open_workspace(ctx), hyp_id, sha, series=series),
    )


@app.command("next")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=True, reads_store=True)
def next_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    sha: Annotated[
        str | None,
        typer.Option(
            "--sha", metavar="S", help="A card's sha (default: the newest certified, else `best`)."
        ),
    ] = None,
    as_json: JsonOption = False,
) -> None:
    """Give the forecast of the sessions ahead, certified or unproven, and record it."""
    emit(as_json or global_json(ctx), lambda: _next(open_workspace(ctx), hyp_id, sha))


@app.command("issued")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def issued_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Print every forecast given of the sessions ahead, and what each has met."""
    emit(as_json or global_json(ctx), lambda: _issued(open_workspace(ctx), hyp_id))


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


def _show(ws: Workspace, hyp_id: str, sha: str | None, *, series: bool) -> Report:
    with store(ws) as opened:
        cards = records.cards_of(opened, hyp_id)
        subject = _subject(opened, hyp_id, sha)
        answered = [
            card
            for card in cards
            if card.strategy_sha == subject and isinstance(card.digest, ForecastDigest)
        ]
        if not answered:
            raise PreconditionError(
                f"no forecast card of {hyp_id} answered {subject[:7]}: a forecast card keeps a "
                "digest when it answered every scored origin, and a crash, a card refused "
                "before it ran and a card of a strategy that trades have none",
                remedy=f"kanso research show {hyp_id} --sha {subject[:7]} --json",
            )
        card = answered[-1]
        measured = records.measurement_of(opened, card) if series else None
    digest = card.digest
    assert isinstance(digest, ForecastDigest)
    data: dict[str, Any] = {
        "id": hyp_id,
        "sha": subject,
        "card": card.model_dump(mode="json", by_alias=True),
        "digest": digest.model_dump(mode="json"),
    }
    lines = [
        field("card", f"{card.sha7} · {card.status} · {card.desc}"),
        field(
            "metric",
            f"{card.metric:.6f} ± {card.metric_se:.6f} · {card.n_forecasts} forecast origin(s)",
        ),
        *digest_lines(digest),
    ]
    if series:
        rows = _series(hyp_id, card, measured)
        data["series"] = rows
        lines.append(field("series", f"{len(rows)} scored origin(s) · day  F  Y  bar, per h"))
        lines += [
            indent(
                f"{row['day']}  "
                + "  ".join(
                    f"{f:.6g} {y:.6g} {b:.6g}"
                    for f, y, b in zip(row["f"], row["y"], row["bar"], strict=True)
                )
            )
            for row in rows
        ]
    return Report(data=data, lines=tuple(lines))


def _subject(opened: StateStore, hyp_id: str, prefix: str | None) -> str:
    """The bytes `--sha` names among the hypothesis's cards (`records.card_sha`), or its best
    without one."""
    if prefix is not None:
        return records.card_sha(opened, hyp_id, prefix)
    best, _ = records.best_of(opened, hyp_id)
    if best is None:
        raise PreconditionError(
            f"{hyp_id} has no card kept, so there is no `best` to show",
            remedy=f"kanso research run {hyp_id}",
        )
    return best


def _series(hyp_id: str, card: Card, measured: records.Measurement | None) -> list[dict[str, Any]]:
    """Every scored origin of the card's run: its date, the answers, the outcomes and the
    strongest naive's answers there, per horizon."""
    reading = None if measured is None else measured.forecast
    if reading is None:
        raise PreconditionError(
            f"the forecast card {card.sha7} kept no measurement to read its answers from",
            remedy=f"`kanso forecast show {hyp_id} --sha {card.sha7}` prints its digest "
            "without the series",
        )
    run: ForecastRun = reading.run
    reference = reading.reference
    bar = reference.baseline
    return [
        {
            "day": reference.days[origin].isoformat(),
            "f": [float(value) for value in run.forecasts[origin]],
            "y": [float(value) for value in reference.y[origin]],
            "bar": [float(value) for value in bar[origin]],
        }
        for origin in np.flatnonzero(np.asarray(run.scored)).tolist()
    ]


def digest_lines(digest: ForecastDigest) -> list[str]:
    """What a forecast card's answers did: a line per horizon — its skill and error, the
    strongest naive there and its loss, and the calibration reading — then its skill on each
    fold and in each year."""
    lines = [
        field(
            f"h {row.h}",
            f"skill {row.skill:+.4f} ± {row.skill_se:.4f} · bar {row.naive} "
            f"{digest.loss} {row.naive_loss:.6g} · calibration p {row.calibration_p:.3f}"
            + ("" if row.calibration_gap is None else f" gap {row.calibration_gap:.3g}"),
        )
        for row in digest.horizons
    ]
    lines.append(field("folds", " · ".join(f"{value:+.4f}" for value in digest.folds)))
    if digest.years:
        lines.append(
            field(
                "years", " · ".join(f"{year} {value:+.4f}" for year, value in digest.years.items())
            )
        )
    return lines


def _next(ws: Workspace, hyp_id: str, sha: str | None) -> Report:
    with store(ws) as opened:
        given = live.ahead(ws, opened, hyp_id, sha)
    early = live.early_closes(ws, given.hyp)
    data = {
        "id": hyp_id,
        "chosen": given.chosen,
        "best": given.best,
        "repeated": given.repeated,
        "target": _target(given.hyp),
        **given.record.model_dump(mode="json"),
    }
    return Report(data=data, lines=tuple(_next_lines(given, early)))


def _target(hyp: Hypothesis) -> dict[str, Any]:
    """What is forecast, as the file states it, and the loss its forecasts are scored by."""
    assert hyp.forecast is not None  # only a file that states the block is forecast from
    stated = hyp.forecast.model_dump(mode="json")
    return {**stated["target"], "functional": stated["functional"], "loss": live.loss_of(hyp)}


CHOSEN = {"certified_bytes": "certified bytes", "best": "best", "sha": "named by --sha"}
"""How the bytes were chosen, as the first line of `next` says it."""


def _next_lines(given: live.Given, early: frozenset[date]) -> list[str]:
    record, target = given.record, _target(given.hyp)
    status = _status(record)
    named = f"{given.hyp.id}@{record.strategy_sha[:7]} ({CHOSEN[given.chosen]})"
    if record.certificate is not None and record.certified is not None:
        made = record.certificate
        said = f"passed {made.created_at.date()} under plan {made.plan_version}"
    else:
        said = "not certified: do not present these numbers as tested"
    best = "" if given.best is None else f" · the best is {given.best[:7]}"
    functional = target["functional"]
    if isinstance(functional, dict):
        functional = f"quantile {functional['quantile']}"
    params = ", ".join(f"{name}={value}" for name, value in sorted(target["params"].items()))
    lines = [
        field(status.upper(), f"{named} · {said}{best}"),
        *_block("because", record.why),
        field(
            "origin",
            f"{record.origin}, decided {_instant(record.decided_at)} · issued "
            f"{_instant(record.issued_at)}" + (" · as first given" if given.repeated else ""),
        ),
        field(
            "target",
            f"{target['instrument']} {target['quantity']}"
            + (f" ({params})" if params else "")
            + f" · {functional}, scored by {target['loss']}",
        ),
        *(_ahead(status, record, each, early, given.asked_at) for each in record.horizons),
    ]
    if record.sealed is not None:
        shut = record.sealed
        lines.append(
            field(
                "sealed",
                f"{shut.start}..{shut.end} stands as {shut.sessions} sessions without data · "
                f"{shut.since} sessions since: a forecaster that needs a longer run of sessions "
                "answers by its own fallback until it has them",
            )
        )
    for label, days in (("missing", record.missing), ("cut short", record.cut_short)):
        if days:
            lines.append(field(label, _days(tuple(days))))
    if record.inputs:
        behind = [_input(each) for each in record.inputs if each.sessions != 0]
        lines += _block("inputs", behind or ["all current"])
    return lines


def _status(record: IssuedForecast) -> str:
    return "unproven" if record.certified is None else "certified"


def _block(label: str, said: list[str]) -> list[str]:
    """One label over as many lines as there are things to say, and none over nothing."""
    return [field(label, each) if n == 0 else indent(each) for n, each in enumerate(said)]


def _ahead(
    status: str,
    record: IssuedForecast,
    each: IssuedHorizon,
    early: frozenset[date],
    asked_at: datetime | None = None,
) -> str:
    """One horizon's line, under the status its number was given with: its session, marked where
    it had opened when the forecast was first given or has opened since, and with its close where
    it closes early."""
    if each.opens_at <= record.issued_at:
        opened = " (already open)"
    elif asked_at is not None and each.opens_at <= asked_at:
        opened = " (open now)"
    else:
        opened = ""
    closes = f" (closes {_clock(each.closes_at)})" if each.session in early else ""
    return (
        f"{status} h {each.h} {each.session}{opened}{closes} · {each.value:.6g} · naive "
        f"{each.naive} {_number(each.naive_value)}"
    )


def _input(read: IssuedInput) -> str:
    """One input that is not of this origin's own session."""
    if read.published_at is None:
        age = f"{read.name} has published nothing"
    else:
        age = f"{read.name} {read.sessions} session(s) old, published {_instant(read.published_at)}"
    if read.scored_on is None:
        return f"{age} · no scored origin read any"
    return f"{age} · scored on up to {read.scored_on}"


def _number(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.6g}"


def _instant(at: datetime) -> str:
    return f"{at:%Y-%m-%d} {_clock(at)}"


def _clock(at: datetime) -> str:
    return f"{at:%H:%M}Z"


def _issued(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        given = live.issued(ws, opened, hyp_id)
    rows = [
        {
            "target": _target(hyp),
            **record.model_dump(mode="json"),
            "outcomes": [asdict(each) for each in met],
        }
        for hyp, record, met in given
    ]
    files = {record.hypothesis_sha: hyp for hyp, record, _ in given}
    early = {sha: live.early_closes(ws, hyp) for sha, hyp in files.items()}
    lines = [
        line
        for hyp, record, met in given
        for line in _issued_lines(hyp, record, met, early[record.hypothesis_sha])
    ]
    return Report(
        data={"id": hyp_id, "issued": rows}, lines=tuple(lines or [field("issued", "none")])
    )


def _issued_lines(
    hyp: Hypothesis, record: IssuedForecast, met: tuple[live.Met, ...], early: frozenset[date]
) -> list[str]:
    status, loss = _status(record), live.loss_of(hyp)
    because = f" · because {'; '.join(record.why)}" if record.why else ""
    lines = [
        field(
            "origin",
            f"{record.origin} · {status.upper()} {record.strategy_sha[:7]} · issued "
            f"{_instant(record.issued_at)}{because}",
        )
    ]
    for each, found in zip(record.horizons, met, strict=True):
        said: str = found.state
        if found.state == "known":
            said = (
                f"outcome {_number(found.outcome)} · {loss} {_number(found.loss)}, the naive's "
                f"{_number(found.naive_loss)}"
            )
        lines.append(f"{_ahead(status, record, each, early)} · {said}")
    return lines
