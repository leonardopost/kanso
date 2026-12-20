"""`kanso cert`: what would count as proof for a hypothesis, and whether it holds.

Three commands in one order. `plan` asks once what this hypothesis must survive and pins
the answer; `run` judges one card of the hypothesis against that plan, on the window
research never saw, and writes an immutable certificate; `show` prints the newest one.

**A failing verdict is not an error and does not exit like one.** The certificate is what
`cert run` produces, and a fail is evidence: it counts toward the failure run, its gates
are fed back into the next proposal, and the run that exhausts the allowance reaches the
operator through the inbox. So the command exits 0 and says `fail` on its first line. The
refusals that do carry exit 2 are refusals of the *act* rather than of the strategy —
certifying bytes already certified under this plan and this engine, and writing over a
certificate that exists — because a certificate is immutable.

`plan` is the one command here that spends a model call, and it spends exactly one per
hypothesis: reading a pinned plan is free, and `--replan` is the only way to pay again.

`run` and `show` say which look at its certification window a certificate was on a `hold-out`
line — the count over the hypothesis's lineage, which judges nothing — and `plan` records the
looks taken before it in its inputs (`kanso.certify.looks`). For a forecast, whose hold-out test
judges each look at a level, the line adds how often a forecaster with no skill passes one of
them, and `plan` prints both on a `looks` line.

A forecast's certificate that read its window prints its report (`kanso.schemas.ForecastReport`):
a `forecast` line and one a horizon, the hold-out `test` as its gate judged it, how often the
suite measured that test passing noise (`size`), the skill it could have seen (`detects`), its
`family` and the `runtime` it was answered on. One whose research gates refused it read no
window, and its objective line says so in place of a number.

`plan`, `run` and `show` each state the certification's power on a `power` line: the edge
the certification window resolves at eighty percent, and how likely `embargoed_window` is
to pass if the truth is the research estimate and if it is zero, from the research window's
own dispersion (`kanso.certify.power`). `plan` states it for the best card as it stands,
from the error that card recorded, and says so when there is nothing to state it from; a
certificate records the one its run measured, from the research window run again. The two
agree for a card this kanso measured, and can differ for one an earlier kanso did.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any, cast

import typer

from kanso.certify.certificate import certificate_file, source_file
from kanso.certify.plan import plan as make_plan
from kanso.certify.plan import plan_file, power_of
from kanso.certify.run import certify
from kanso.certify.run import show as newest
from kanso.classify.features import forecasting
from kanso.cli.commands import declares
from kanso.cli.context import IdArgument, JsonOption, global_json, open_workspace, store
from kanso.cli.render import Report, emit, field, indent, stopped, verdict
from kanso.hyp import Registration
from kanso.hyp import show as registration_of
from kanso.research.lanes import DEFAULT_LANE
from kanso.schemas import Certificate, HoldoutHorizon, PlannedGate, Power
from kanso.state import StateStore
from kanso.workspace import Workspace

app = typer.Typer(help="What would count as proof, and whether it holds.", no_args_is_help=True)

MARK, GATE = 6, 26
"""Widths of the stage-or-verdict column and the gate-id column of the gate lists: the longest
gate id the toolbox ships, `walk_forward_consistency`, which every plan carries, and two
spaces."""

H = 4
"""Width of a horizon's column on a forecast's lines: two digits and two spaces."""

NO_BEST = (
    "nothing to state what the windows resolve from: no best card yet, or the best card's "
    "error is zero"
)
"""What `plan` says on its power line before research has kept anything, or when what it
kept carries no dispersion to work from."""

NEXT: dict[str, str] = {
    "certified": "kanso cert show {id}",
    "researching": "kanso research run {id}",
    "failed": "kanso inbox",
}
"""Where the verdict leaves the operator, by the status it moved the hypothesis to."""


@app.command("plan")
@declares(exits=(0, 1, 2, 3), calls_model=True, writes_workspace=True, reads_store=True)
def plan_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    replan: Annotated[
        bool, typer.Option("--replan", help="Plan again, and mint the next plan version.")
    ] = False,
    as_json: JsonOption = False,
) -> None:
    """Decide what would count as proof for this hypothesis, and pin the answer."""
    emit(as_json or global_json(ctx), lambda: _plan(open_workspace(ctx), hyp_id, replan))


@app.command("run")
@declares(exits=(0, 1, 2, 3), calls_model=True, writes_workspace=True, reads_store=True)
def run_command(
    ctx: typer.Context,
    hyp_id: IdArgument,
    sha: Annotated[
        str | None, typer.Option("--sha", metavar="S", help="A card's sha (default: `best`).")
    ] = None,
    as_json: JsonOption = False,
) -> None:
    """Run the plan's certification gates on the embargoed window and write the certificate."""
    emit(as_json or global_json(ctx), lambda: _run(open_workspace(ctx), hyp_id, sha))


@app.command("show")
@declares(exits=(0, 1, 2, 3), calls_model=False, writes_workspace=False, reads_store=True)
def show_command(ctx: typer.Context, hyp_id: IdArgument, as_json: JsonOption = False) -> None:
    """Print this hypothesis's newest certificate: the verdict, then the gates."""
    emit(as_json or global_json(ctx), lambda: _show(open_workspace(ctx), hyp_id))


# -- command bodies ---------------------------------------------------------------


def _plan(ws: Workspace, hyp_id: str, replan: bool) -> Report:
    with store(ws) as opened:
        pinned = make_plan(ws, opened, hyp_id, replan=replan, lane=DEFAULT_LANE)
        stated = power_of(opened, pinned)
    path = plan_file(ws, hyp_id)
    data: dict[str, Any] = {
        **pinned.model_dump(mode="json", by_alias=True),
        "path": str(path),
        "power": None if stated is None else stated.model_dump(mode="json"),
    }
    lines = [
        field("plan", f"{hyp_id} · version {pinned.plan_version} · by {pinned.planned_by}"),
        field("gates", str(len(pinned.gates))),
    ]
    lines += [indent(_planned(gate)) for gate in pinned.gates]
    lines.append(field("excluded", str(len(pinned.excluded))))
    lines += [indent(f"{'':<{MARK}}{item.id:<{GATE}}{item.reason}") for item in pinned.excluded]
    if pinned.inputs.construct_.id in forecasting(ws):
        taken = f"{pinned.inputs.looks} taken at the certification window when this plan was made"
        bound = f" · {_passed_by_luck('passed', 'them', pinned.inputs.looks_bound)}"
        lines.append(field("looks", taken + (bound if pinned.inputs.looks else "")))
    lines.append(field("power", NO_BEST if stated is None else _power(stated)))
    lines += [field("pinned", path), field("next", f"kanso cert run {hyp_id}")]
    return Report(data=data, lines=tuple(lines))


def _run(ws: Workspace, hyp_id: str, sha: str | None) -> Report:
    with store(ws) as opened:
        made = certify(ws, opened, hyp_id, sha=sha, lane=DEFAULT_LANE)
        status = _status(ws, opened, hyp_id)
    path = certificate_file(ws, made)
    source = source_file(ws, hyp_id, made.strategy_sha)
    data: dict[str, Any] = {
        **made.model_dump(mode="json", by_alias=True),
        "path": str(path),
        "source": str(source),
        "status": status,
    }
    lines = (
        *_certificate_lines(hyp_id, made, path),
        field("source", source),
        field("next", NEXT.get(status, "kanso hyp show {id}").format(id=hyp_id)),
    )
    return Report(data=data, lines=lines)


def _show(ws: Workspace, hyp_id: str) -> Report:
    with store(ws) as opened:
        found = newest(ws, opened, hyp_id)
    if found is None:
        empty: dict[str, Any] = {"id": hyp_id, "certificate": None}
        return Report(
            data=empty,
            lines=(
                field("verdict", f"{hyp_id} · no certificate yet"),
                field("next", f"kanso cert run {hyp_id}"),
            ),
        )
    path = certificate_file(ws, found)
    data: dict[str, Any] = {**found.model_dump(mode="json", by_alias=True), "path": str(path)}
    return Report(data=data, lines=_certificate_lines(hyp_id, found, path))


# -- rendering --------------------------------------------------------------------


def _certificate_lines(hyp_id: str, made: Certificate, path: Path) -> tuple[str, ...]:
    """A certificate as `run` and `show` both print it: the verdict, the gates, what it
    measured and under which pins, and where it was written."""
    return (
        field("verdict", f"{hyp_id} · {made.sha7} · {made.verdict}"),
        *_gate_lines(made),
        field("objective", _objective(made)),
        *_power_line(made),
        *_forecast_lines(made),
        *_net_line(made),
        *_stops_line(made),
        *_holdout_line(made),
        field("pins", _pins(made)),
        field("written", path),
    )


def _planned(gate: PlannedGate) -> str:
    """One planned gate: where it runs, what it is, at what values, and why."""
    return f"{gate.stage:<{MARK}}{gate.id:<{GATE}}{_params(gate)} — {gate.rationale}"


def _params(gate: PlannedGate) -> str:
    return ", ".join(f"{key}={value}" for key, value in sorted(gate.params.items())) or "no params"


def _gate_lines(made: Certificate) -> list[str]:
    """The tally of what judged what, then one line per gate."""
    judged = [gate for gate in made.gates if gate.skipped is None]
    passed = sum(1 for gate in judged if gate.passed)
    tally = field(
        "gates",
        f"{len(judged)} judged · {passed} pass · {len(judged) - passed} fail · "
        f"{len(made.gates) - len(judged)} skipped",
    )
    return [tally, *(indent(verdict(gate, MARK, GATE)) for gate in made.gates)]


def _objective(made: Certificate) -> str:
    """The objective as certification measured it, on the certification window — or, for a
    forecast whose window was left unread, that it was not."""
    if made.venue_model is None and made.forecast is None:
        return f"{made.objective.id} not measured: the certification window was not read"
    return f"{made.objective.id} {made.objective.value:.6f} ± {made.objective.se:.6f}"


def _power_line(made: Certificate) -> list[str]:
    """The power a certificate states, when it states one."""
    return [] if made.power is None else [field("power", _power(made.power))]


def _forecast_lines(made: Certificate) -> list[str]:
    """A forecast's report: its skill on both windows, each horizon's, the test that judged it and
    what that test is worth, its family and the runtime it was answered on."""
    report = made.forecast
    if report is None:
        return []
    test, size = report.test, report.size
    lines = [
        field(
            "forecast",
            f"{report.loss} over {report.origins} origins · skill {report.skill:.5f} ± "
            f"{report.skill_se:.5f} · research {report.research_skill:.5f} ± "
            f"{report.research_se:.5f} over {report.research_origins}",
        ),
        *(indent(_horizon(row)) for row in report.horizons),
        field(
            "test",
            f"p {test.p:.4f} against {test.level:.4f} (max_p {test.max_p:g} over a family of "
            f"{test.family_size}) · the largest of {len(test.entries)} p's, each widened for "
            f"persistence, at {test.worst.kind} {test.worst.length}",
        ),
        field(
            "size",
            f"noise passed {size.passed / size.windows:.1%} of {size.windows:,} windows at "
            f"{size.level:g}, each against one naive"
            + ("" if size.inside else " · not measured for this loss, window length or horizon"),
        ),
    ]
    if report.power is not None:
        detected = report.power.holdout_resolves
        lines.append(field("detects", f"a skill of {detected:.4f} at most 80% of the time"))
    if report.family is not None:
        members = (
            f"{each.hyp_id} not certified"
            if each.p is None or each.holm_p is None
            else f"{each.hyp_id} p {each.p:.4f} holm {each.holm_p:.4f}"
            for each in report.family.members
        )
        named = f"{report.family.id} of {report.family.size}, Holm-adjusted and judging nothing"
        lines.append(field("family", " · ".join([named, *members])))
    ran = f"numpy {report.numpy} · python {report.python} · {report.platform}"
    return [*lines, field("runtime", ran)]


def _horizon(row: HoldoutHorizon) -> str:
    """One horizon: its skill, the naive it was scored against, and its calibration reading."""
    if row.calibration_p is None:
        calibrated = f"calibration not read off {row.events} of the rarer outcome"
    else:
        gap = "" if row.calibration_gap is None else f" gap {row.calibration_gap:.3f}"
        p = "<0.001" if row.calibration_p < 0.001 else f"{row.calibration_p:.3f}"
        calibrated = f"calibration p {p}{gap}, reported and not judged"
    return (
        f"h {row.h:<{H}}skill {row.skill:.5f} ± {row.skill_se:.5f} · naive {row.naive} at "
        f"{row.naive_loss:.6g} · {calibrated}"
    )


def _net_line(made: Certificate) -> list[str]:
    """The certification window's net per trade, when the certificate records one."""
    net = made.net_per_trade
    if net is None:
        return []
    if net.net_se_session is None:
        error = "no session error"
    else:
        error = f"± {net.net_se_session:.4g} by session"
        if net.net_t is not None:
            error += f" (t {net.net_t:.3g})"
    return [
        field(
            "per trade",
            f"net {net.net_per_trade_bp:.4g} bp {error} · {net.trades} trade(s) on "
            f"{net.sessions_with_trades} session(s)",
        )
    ]


def _stops_line(made: Certificate) -> list[str]:
    """How many of its period target's weeks the certification run stopped, when the
    certificate records them."""
    return [] if made.period_stops is None else [field("stops", stopped(made.period_stops))]


def _holdout_line(made: Certificate) -> list[str]:
    """`look 2 of 2025-01-06..2025-05-30 by demo_mr, demo_child`: which look of its lineage at
    its certification window the certificate was, when it records one, and for a forecast the
    bound across those looks."""
    held = made.holdout
    if held is None:
        return []
    line = (
        f"look {held.look} of {held.window_start}..{held.window_end} by {', '.join(held.lineage)}"
    )
    if held.bound is not None:
        line += f" · {_passed_by_luck('passes', 'these looks', held.bound)}"
    return [field("hold-out", line)]


def _passed_by_luck(passes: str, looks: str, bound: float) -> str:
    """The most often a lineage with no skill passes the hold-out test at one of its looks, which
    is as good as the test's own size."""
    return (
        f"a forecaster with no skill {passes} one of {looks} at most {bound:.2%} of the time, if "
        "the test holds its level"
    )


def _power(stated: Power) -> str:
    """What the certification window resolves, and the window gate's chances either side."""
    line = (
        f"resolves {stated.resolves:.4g} at 80% · se {stated.standard_error:.4g} on the "
        f"certification window from research's {stated.research:.4g} ± {stated.research_se:.4g}"
    )
    if stated.pass_at_research is None or stated.pass_at_zero is None:
        return f"{line} · embargoed_window sets no min_fraction, so no pass probability"
    return (
        f"{line} · embargoed_window passes {stated.pass_at_research:.2f} at the research "
        f"estimate, {stated.pass_at_zero:.2f} at zero"
    )


def _pins(made: Certificate) -> str:
    """What the certificate is a claim under: the engine, the plan, the data, the search."""
    return (
        f"engine {made.nautilus_version} · plan {made.plan_version} · "
        f"snapshot {made.snapshot_id} · trial {made.n_trials}"
    )


def _status(ws: Workspace, opened: StateStore, hyp_id: str) -> str:
    """Where the verdict left the hypothesis; `show` answers with one registration here."""
    return cast("Registration", registration_of(ws, opened, hyp_id)).status
