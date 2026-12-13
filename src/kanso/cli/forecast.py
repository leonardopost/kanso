"""`kanso forecast`: what a forecast hypothesis is scored against, and what a card answered.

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
"""

from __future__ import annotations

from typing import Annotated, Any

import numpy as np
import typer

from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent
from kanso.criteria.run import ForecastRun
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast.baseline import Baseline, research
from kanso.research import records
from kanso.schemas import Card, ForecastDigest
from kanso.state import StateStore
from kanso.workspace import Workspace

app = typer.Typer(
    help="Forecasts: the bar a forecaster must beat, and what a card answered.",
    no_args_is_help=True,
)


@app.command("baseline")
def baseline_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Strike the strongest naive on the research window and print it, per horizon."""
    emit(as_json or global_json(ctx), lambda: _baseline(open_workspace(ctx), hyp_id))


@app.command("show")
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
        subject = _subject(opened, hyp_id, sha, cards)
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


def _subject(opened: StateStore, hyp_id: str, prefix: str | None, cards: list[Card]) -> str:
    """The bytes `--sha` names among the hypothesis's cards, or its best without one."""
    if prefix is None:
        best, _ = records.best_of(opened, hyp_id)
        if best is None:
            raise PreconditionError(
                f"{hyp_id} has no card kept, so there is no `best` to show",
                remedy=f"`kanso research show {hyp_id} --json` lists its cards: pass one's sha "
                "with --sha",
            )
        return best
    known = sorted({card.strategy_sha for card in cards if card.strategy_sha.startswith(prefix)})
    if len(known) == 1:
        return known[0]
    if not known:
        raise ValidationError(
            f"--sha {prefix!r} names no card of {hyp_id}",
            remedy=f"`kanso research show {hyp_id} --json` lists what it has",
        )
    raise ValidationError(
        f"--sha {prefix!r} is ambiguous: it names {', '.join(sha[:12] for sha in known)}",
        remedy="pass more characters of the sha",
    )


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
