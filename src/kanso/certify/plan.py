"""The certification plan: one call that decides what would count as proof.

A hypothesis states an idea and research produces a candidate; the plan says what that
candidate must survive before it may hold capital. It is one model call, it is made once
per hypothesis, and its answer is pinned — so this module is small and almost all of it
is about what the call may see and what its answer must satisfy.

**The planner is blind to the research it is judging.** What it is shown is the closed
set the plan then records: the hypothesis, the construct it was classified as, the gate
toolbox with each gate's `meaningful_when`, parameters and ranges, what data the
workspace holds for the universe, how many trials the search has spent, how many looks
its lineage has taken at the certification window its subject is read on, and the
structural invariants. No card metric and no strategy source is assembled here or reachable
from anything that is, and of the certificates only that count is: `kanso.certify.looks`
reads which of the lineage's certificates read the window — from the window each one's pin
declares and whether it was struck on a snapshot that could support a claim — and returns no
verdict, no evidence and no strategy source, and the plan keeps the number. A plan written
against the results it will judge proves nothing, and the only way to guarantee that is to
never put them in the prompt.

**The answer is checked before it is believed.** A gate that is not in the toolbox, one
planned at a stage it does not run at, a value outside its declared range, a missing
required gate, a stage the plan never reaches — each is a complaint, and the complaints go
back to the same model through the router's own check hook. That is what puts a
semantically wrong plan on the same retry ladder as a malformed one instead of raising
past it. There is no default plan and no fallback: a workspace with no configured model
refuses the step rather than inventing what counts as proof.

**A gate this version cannot run is not offered and may not be planned.** The package
declares gates whose implementations arrive with the machinery they need. A cert-stage
gate in that state is left out of the toolbox the planner is shown and refused if it is
named anyway, because certification runs its cert gates now and a plan naming one that
cannot run would pin a proof that can never be produced. It is, for the same reason, not
required of a plan written by this version. Paper and live gates are run by the stages
rather than here, so they are offered whether or not their implementations exist yet.

**Timing is told from exposure, whatever the planner thinks.** A hypothesis scored on an
objective a cert gate is declared `required_for` — `entry_timing` on `wf_contribution_bps` and
`wf_sharpe_net` — has that gate in every plan, with every parameter set and never excluded: an
absolute objective credits a drift held as if it were timed, and the gate that refuses that is
part of what the objective means. The planner is told so in the invariants and refused when it
forgets; its `max_p` is still the planner's answer.

**A forecast's skill is tested on its hold-out, whatever the planner thinks.** Every skill
objective is guarded the same way by `holdout_skill`, which tests the skill on the window the
certificate is judged on at `max_p` over the size of the forecast family the hypothesis
declares, one where it declares none. The planner is told that level in the invariants, and
that the gate's p is never under a thousandth, so a `max_p` whose share of the family falls
under it — which would fail every forecaster — is refused like a missing gate
(`kanso.criteria.library.plan_complaints`); `max_p` is still the planner's answer.

**A search is corrected for, whatever the planner thinks.** Once a hypothesis's `n_trials`
— every card it has — and the `prior_trials` its family declares tried outside kanso
together reach two, a plan includes the gate the toolbox says `deflates` its objective, with
its threshold set: the subject a certificate judges is then the best of a search, and
nothing else in a plan prices that. The plan records both counts (`PlanInputs`) and the
planner is shown both; it is told the rule in the invariants and refused when it forgets,
through the same check as any other complaint; how high that gate's bar sits is still its
answer. It is also told how many looks the hypothesis's lineage
has already taken at the certification window its subject is read on (`looks`,
`kanso.certify.looks`) — the one the run that carded the best, or the card a certification
names, pinned, which a re-pin that moved the window leaves where it was until a run under
the new file cards the subject again, as the power statement reads it — and what a
threshold bounds across them. Each look was judged under the plan its own hypothesis had
pinned when it was made: its correction judged it by that plan's threshold where it judged,
and by none where that plan carried no correction or the correction skipped — a skip judges
nothing and passes, as the gate does while fewer than two cards are candidates. The
threshold being set holds wherever the correction judges at a look the new plan judges, and
holds nothing where it skips. A lineage's chance of a false pass at the window is therefore
up to the sum of every look's complement of the threshold its correction judged it by — one
for a look whose correction judged nothing — which is `L` times one threshold's complement
only where every look's correction judged by that threshold. The planner is not shown the
thresholds earlier looks were judged by, nor which of them skipped, and is told so. The
count judges nothing, and whether it moves the threshold, at a plan or a replan, is the
planner's answer like the threshold itself.

**The planner is told how many looks the lineage has taken at the forward window, too.** Each
composed version of a lineage member a paper or live stage ran over a day of the hypothesis's
forward window — from the `windows.forward.start` of its registered pin, the window the
monitor's `forward_holdout` judges — is one look there, and each replay that read one another
(`kanso.certify.looks.forward_looks`); the plan records the count (`PlanInputs.forward_looks`)
and the planner is shown it beside `n_trials` and `looks`, with the fact of what it is, in
every plan, since `forward_holdout` is in every plan. It judges nothing: what the count does to
`resolve` and `min_fraction` is the planner's answer at a plan or a replan, and a pinned plan
is not asked again as looks accrue.

**The planner is told how many readings the correction has made of the search, and what they
bound.** Each stall's precheck and each certificate of the family is a reading of its search,
one per count of draws (`kanso.certify.looks.readings`); the correction strikes each later one
at the threshold raised for those before it (`kanso.criteria.gates.priced`), and the plan
records how many there have been and the chance a search with no edge passed one of them, each
at the level it was struck at (`PlanInputs.readings`, `PlanInputs.readings_bound`), shown
beside `looks` with the rule that over `S` readings that chance stays under
`1 − threshold ** (1 + ln S)` where every reading was struck so — readings struck before kanso
priced them were held to the threshold, and `readings_bound`, struck from the level each was
held to, says what they cost. Where the threshold sits given it is the planner's answer. A
sleeve book, whose correction prices its own draws in its selection null instead, records
neither (`0` and `0.0`).

**The plan is pinned and changes only by replanning.** It lives at
`certificates/<hyp>/plan.yaml`; reading it again returns it rather than paying for a
second opinion, and a pinned plan this version can no longer run is refused with the
replan that would fix it — a plan pinned before the search's second draw, card or declared
setting, or by a kanso that did not hold it to its correction, among them: the search it is
checked against is the one the hypothesis has spent now. `replan` re-runs the planner over
the same closed set of inputs, as they read now, and mints the next `plan_version`; the plan
a certificate names is therefore always recoverable.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, timedelta
from math import ceil, isfinite, sqrt
from typing import TYPE_CHECKING, Any, Final, TypeGuard, cast

from kanso.certify.looks import forward_looks as forward_looks_at
from kanso.certify.looks import looks as looks_at
from kanso.certify.looks import readings as readings_of
from kanso.certify.looks import subject_pin, window_of
from kanso.certify.power import power, window_days, window_params
from kanso.criteria import plan_complaints, plannable, plannable_for, resolved_ranges
from kanso.criteria.band import SHARPE_FOLD, to_resolve
from kanso.criteria.calibration import MIN_ATTAINABLE_P
from kanso.criteria.gates import realised
from kanso.criteria.library import SEARCH_TRIALS, as_pinned, deflation_gate, required_cert_gates
from kanso.criteria.objectives import REGISTRY
from kanso.data.manifest import manifests
from kanso.errors import PreconditionError, ValidationError
from kanso.hyp import Registration, show
from kanso.models import CallInputs, route
from kanso.research import records
from kanso.research.lanes import DEFAULT_LANE
from kanso.schemas import (
    CertificationPlan,
    DataAvailability,
    ExcludedGate,
    Hypothesis,
    PlanInputs,
    PlannedGate,
    Power,
    Span,
    load_yaml,
    parse_duration,
    parse_yaml,
    render_duration,
    write_yaml,
)
from kanso.schemas.certification import PLAN_STAGES

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from pathlib import Path

    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "PLAN_FILE",
    "Forward",
    "SAMPLING_FLOOR",
    "availability",
    "certificates_dir",
    "complaints_about",
    "forward_note",
    "paper_window_note",
    "plan",
    "plan_file",
    "plannable",
    "power_of",
    "read_plan",
]

TASK: Final = "certify_plan"
"""The task class this step calls; the router owns its tier, effort and output cap."""

CERTIFICATES: Final = "certificates"
PLAN_FILE: Final = "plan.yaml"
"""Where a hypothesis's plan is pinned, beside the certificates it will judge."""

PLANNED: Final = "planned"
"""The event kind this module appends, under the hypothesis id as subject."""

DAY_S: Final = 86_400.0
"""Seconds in a day; the windows are dated, so a window is a whole number of these."""

FORWARD_GATE: Final = "forward_holdout"
"""The paper gate that judges the forward window, whose wait `forward_note` states."""

YEAR_DAYS: Final = 365.0
"""The forward window `forward_note` states the error after: a calendar year."""

SAMPLING_FLOOR: Final = 0.1
"""The share of the certification window a paper window is warned for falling under.

Both are estimates of the same objective and their scatter goes as the inverse square root
of the window. `paper_forward` judges the paper result against a band struck for the paper
window's own length (`kanso.criteria.band`), so a version behaving exactly as certified lands
inside it about nine times in ten at any length that strikes one — but at a tenth that band
is more than three times as wide as the certification value's own, and a version that has
lost its edge lands inside it too unless the edge was certified that many errors clear of
zero. The line is drawn on a continuum, so it is drawn generously: it warns about the plans
that are certainly mis-sized rather than about the borderline ones.
"""

_INSERT_PLAN: Final = """
INSERT INTO plans (hyp_id, plan_version, planned_at, planned_by, inputs, gates, excluded)
VALUES (?, ?, ?, ?, ?, ?, ?)
"""

Check = Callable[[Mapping[str, object]], Sequence[str]]
"""What the router runs on an answer that already satisfies the task class's schema."""

Answered = tuple[tuple[PlannedGate, ...], tuple[ExcludedGate, ...]]
"""One accepted answer: the gates the plan includes and the ones it leaves out."""


def certificates_dir(ws: Workspace, hyp_id: str) -> Path:
    """`certificates/<hyp>/`: the plan, the certificates and the certified sources."""
    return ws.path(CERTIFICATES, hyp_id)


def plan_file(ws: Workspace, hyp_id: str) -> Path:
    """Where this hypothesis's plan is pinned."""
    return certificates_dir(ws, hyp_id) / PLAN_FILE


def read_plan(ws: Workspace, hyp_id: str) -> CertificationPlan | None:
    """The pinned plan, or `None` when the hypothesis has none yet."""
    path = plan_file(ws, hyp_id)
    if not path.is_file():
        return None
    pinned = load_yaml(CertificationPlan, path)
    if pinned.hyp_id != hyp_id:
        raise ValidationError(
            f"{path}: is the plan of {pinned.hyp_id}, not of {hyp_id}",
            remedy=f"a plan lives under the hypothesis it plans; move it to {pinned.hyp_id}",
        )
    return pinned


def plan(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    *,
    replan: bool = False,
    lane: str = DEFAULT_LANE,
    sha: str | None = None,
) -> CertificationPlan:
    """Plan one hypothesis's certification, or return the plan it already has.

    `replan` re-runs the planner and mints the next `plan_version`. `lane` is the lane
    the call's spend is attributed to. `sha` is the card a certification about to be made
    judges, where planning is part of one; the hypothesis's best otherwise. The looks the
    planner is shown are counted at the certification window that card is read on — the one
    the run that carded it pinned (`kanso.certify.looks.subject_pin`) — so its next
    certificate is look `looks + 1` whichever window the hypothesis is registered under now.
    """
    registration = cast("Registration", show(ws, store, hyp_id))
    hyp = _pinned_hypothesis(store, registration)
    construct = hyp.construct
    if construct is None:
        raise PreconditionError(
            f"{hyp_id} is not classified, so there is no construct to plan a certification of",
            remedy=f"run `kanso classify {hyp_id}` first",
        )
    folds = ws.config.research.folds
    trials = records.n_trials(store, hyp_id)
    prior = records.prior_trials(store, hyp_id)
    pinned = read_plan(ws, hyp_id)
    if pinned is not None and not replan:
        _refuse_unusable(pinned, hyp, folds, trials + prior)
        return pinned

    own = hyp.windows.certification
    subject = sha if sha is not None else records.best_of(store, hyp_id)[0]
    read = subject_pin(store, hyp_id, subject, registration.hypothesis_sha)
    window = window_of(store, read, {}) or (own.start, own.end)
    inputs = PlanInputs(
        hypothesis_sha=cast("str", registration.hypothesis_sha),
        construct=construct,
        data_availability=availability(ws, hyp),
        n_trials=trials,
        prior_trials=prior,
        looks=len(looks_at(store, hyp_id, window).prior),
        forward_looks=len(forward_looks_at(store, hyp_id, hyp.windows.forward.start).taken),
        **_readings(store, hyp),
    )
    accepted: list[Answered] = []

    def check(data: Mapping[str, object]) -> Sequence[str]:
        answered, complaints = _read(data, hyp=hyp, folds=folds, n_trials=trials + prior)
        if answered is not None and not complaints:
            accepted.append(answered)
        return complaints

    answer = route(ws, store, TASK, _call_inputs(hyp, inputs, folds, check), lane=lane)
    included, excluded = accepted[-1]
    written = CertificationPlan(
        hyp_id=hyp_id,
        plan_version=_next_version(store, hyp_id, pinned),
        planned_at=datetime.now(tz=UTC),
        planned_by=answer.model,
        inputs=inputs,
        gates=list(included),
        excluded=list(excluded),
    )
    _pin(ws, store, written)
    return written


# -- what the planner is shown ------------------------------------------------


def availability(ws: Workspace, hyp: Hypothesis) -> DataAvailability:
    """What data the workspace holds for this hypothesis's universe, by type.

    Datasets of the same type are reported as one span, because what a plan needs from
    availability is how much history each kind of data reaches over — how long a paper
    window can be, how many folds a walk-forward has, whether a volume series exists at
    all. Spans are whole UTC days, each named by the instant the day opens.
    """
    universe = set(hyp.universe)
    spans: dict[str, tuple[date, date]] = {}
    for held in manifests(ws).values():
        if held.instrument not in universe:
            continue
        seen = spans.get(held.type)
        spans[held.type] = (
            held.span if seen is None else (min(seen[0], held.start), max(seen[1], held.end))
        )
    return DataAvailability(
        types=sorted(spans),
        spans={
            name: Span(start=_midnight(low), end=_midnight(high))
            for name, (low, high) in sorted(spans.items())
        },
    )


def _call_inputs(hyp: Hypothesis, inputs: PlanInputs, folds: int, check: Check) -> CallInputs:
    """The call's two halves: the idea and the toolbox, then what has moved since.

    The hypothesis, its construct, the toolbox and the invariants do not change while one
    hypothesis is planned, so they are the cached prefix; what the workspace holds, how many
    trials the search has spent and how many looks its lineage has taken at its certification
    window and at its forward window are what a replan sees differently.
    """
    return CallInputs(
        subject=hyp.id,
        stable={
            "hypothesis": _document(hyp),
            "construct": inputs.construct.model_dump(mode="json", by_alias=True, exclude_none=True),
            "toolbox": _toolbox(hyp, folds),
            "invariants": _invariants(hyp),
        },
        dynamic={
            "data_availability": inputs.data_availability.model_dump(mode="json"),
            "n_trials": inputs.n_trials,
            "prior_trials": inputs.prior_trials,
            "looks": inputs.looks,
            "forward_looks": inputs.forward_looks,
            "readings": inputs.readings,
            "readings_bound": inputs.readings_bound,
        },
        check=check,
    )


def _readings(store: StateStore, hyp: Hypothesis) -> dict[str, Any]:
    """The readings the hypothesis's search correction has already made of its search, and the
    chance a search with no edge passed one of them (`PlanInputs.readings`); none on a sleeve
    book, whose correction prices its own draws directly."""
    gate = (
        None
        if hyp.members is not None or hyp.objective is None
        else deflation_gate(hyp.objective.id)
    )
    if gate is None:
        return {}
    taken = readings_of(store, hyp.id, gate)
    return {"readings": len(taken), "readings_bound": realised(taken) if taken else 0.0}


def _document(hyp: Hypothesis) -> dict[str, Any]:
    """The hypothesis as the planner reads it: the idea and its windows, no results.

    The construct is excluded here because it is stated on its own beside it, and the
    file holds nothing a run measured — status, best card and pins live in the state
    store, never in these bytes.
    """
    return hyp.model_dump(
        mode="json", by_alias=True, exclude_none=True, exclude={"schema_", "construct_"}
    )


def _toolbox(hyp: Hypothesis, folds: int) -> list[dict[str, Any]]:
    """Every plannable gate: what it means, what it takes, whether it takes all of it or
    nothing (`together`, which `check_params` holds a plan to), what it reads before the
    certification window is read (`reads`, `null` for a gate that reads no research window
    first), and what it may be given."""
    return [
        {
            "id": item.id,
            "stage": item.stage,
            "required": bool(item.required),
            "together": bool(item.together),
            "reads": item.reads,
            "meaningful_when": item.meaningful_when,
            "params": dict(item.params),
            "ranges": resolved_ranges(item, hyp, folds),
        }
        for item in plannable_for(hyp).values()
    ]


def _invariants(hyp: Hypothesis) -> dict[str, Any]:
    """The structural invariants, as the facts they are, rather than as prose to infer.

    A cert gate the toolbox declares `required_for` the hypothesis's objective — `entry_timing`
    on a contribution or a Sharpe, `holdout_skill` on a skill — is folded into `required_gates`
    and stated as a rule beside it, since whether it is required follows from the objective
    alone; the rule for `holdout_skill` names the level the declared family divides `max_p` to.
    The search correction is stated as a rule over `n_trials` and `prior_trials` rather than
    folded into `required_gates`: the gate it names follows from the hypothesis, which is the
    cached prefix, and whether it is required follows from the trial count, which is not. The
    deflation gates' library files say "from the second card", and rewording them would move
    the criteria version every run records, so the rule says how to read those words over a
    declared grid. What its threshold bounds across the lineage's looks at the certification
    window is stated the same way, over `looks`: a fact for the planner to weigh, since no
    rule moves the threshold with the count. How many looks the lineage has taken at the
    forward window is stated beside it, unconditionally since `forward_holdout` is in every
    plan, as a fact that states no bound: what it does to `resolve` and `min_fraction` is the
    planner's answer. So is which gates are judged on research data before the certification
    window is read, and what each plateau's `keep_fraction` is a fraction of: the research
    score the search selected, or the certification score. A sleeve book is told what is
    different about judging one (`BOOK`), and is shown only the gates that judge a book.
    """
    offered = plannable_for(hyp)
    gate = None if hyp.objective is None else deflation_gate(hyp.objective.id)
    guarding = [
        found
        for found in (() if hyp.objective is None else required_cert_gates(hyp.objective.id))
        if found in offered
    ]
    guarded = [
        f"{found} is required for this hypothesis's objective, {hyp.objective.id}, from the "
        f"first plan on, and may not be excluded: {_guards(hyp)}; set every one of its "
        "parameters, whose values are yours to choose inside their ranges"
        for found in guarding
        if hyp.objective is not None
    ]
    raised = " — raised for its own readings of the search, below —" if hyp.members is None else ""
    correction = (
        []
        if gate is None or hyp.objective is None
        else [
            f"when n_trials + prior_trials is {SEARCH_TRIALS} or more, {gate} is required as "
            "well and may not be excluded: it is the search correction for this hypothesis's "
            f"objective, {hyp.objective.id}; set its threshold, whose value is yours to choose "
            "inside its range. prior_trials is how many settings the hypothesis and those it "
            "derives from declare were tried outside kanso, in the grids that chose their seeds; "
            "the correction counts them among its draws beside the cards, so where the toolbox "
            "says a deflation gate is required from the second card, the second card is the "
            "second of n_trials + prior_trials",
            *(
                []
                if hyp.members is not None
                else [
                    f"{gate} holds the subject's research t — its estimate over its own error — "
                    "against the maximum t the search's trials reach with no edge anywhere: where "
                    "the store kept the trials' per-period series on the subject's grid it "
                    "resamples them jointly, a studentized reality check, and prices every draw "
                    "no series stands for — a card that kept none, a card of another objective, "
                    "a declared setting — as one more draw of that null. Its false pass at one "
                    "look is measured at or under 1 − threshold on the searches of noise it was "
                    "tested on — trials independent, correlated, cloned, of unequal scale, "
                    "mostly in cash, skewed, few stored among many unstored, and returns that "
                    "persist as an AR(1) up to 0.8, alone and beside a factor every trial "
                    "shares — and on nothing else. Where no series was kept, where the stored "
                    "rows cannot price the draws they do not hold (fewer than twenty stored rows, "
                    "or fewer than ten pooled resampled t at the bar), or where the research "
                    "window or the trials' persistence leaves fewer than fifteen independent "
                    "periods to resample, it falls back to the expected maximum of the search "
                    "from the trials' spread, which holds no such size: measured at 0.95 on 200 "
                    "trials of noise it passed 0.003 of searches whose trials shared one scale "
                    "and 0.20 of those where a tenth of the trials were five times as volatile",
                ]
            ),
            "looks is how many certificates this hypothesis's lineage — every registered "
            "hypothesis joined to it by derived_from, either way — has already made that read a "
            "window sharing a day with the certification window its subject is read on — the one "
            "declared by the file the research run that carded the subject pinned, the subject "
            "being its best or the card a certification names, which is the window of the "
            "hypothesis you are shown unless a re-pin moved it and no run under the new file has "
            "carded the subject since — one whose own window cannot be read counting as one that "
            "did and one struck on a snapshot that could not support a claim reading none, so the "
            "subject's next certificate is look L = looks + 1. Each look already taken was "
            "judged under the plan its own hypothesis had pinned when it was made: its search "
            "correction judged it by that plan's threshold where it judged, and by none where "
            "that plan carried no correction or the correction skipped — a skip judges nothing "
            "and passes, as the correction does while fewer than two cards of the search ran and "
            "traded, among other cases. You are not shown those thresholds, nor which looks "
            f"skipped. {gate} judges by the threshold you set{raised} at every look this plan "
            "judges where it judges, and by none where it skips. So where every look's correction "
            "resampled the trials' series, the lineage's chance of a false pass over "
            "its looks at that window is at most the sum, over every look, of 1 − the threshold "
            "its correction judged it by, counting 1 for a look whose correction judged nothing: "
            "each look this plan judges adds 1 − threshold where the correction judges and up to "
            "1 where it skips, and the sum is L × (1 − threshold) only where every look's "
            "correction judged by the threshold you set",
            *(
                []
                if hyp.members is not None
                else [
                    f"readings is how many times {gate} has already judged this hypothesis's "
                    "search — at a stall's precheck or on a certificate, of the hypothesis or of "
                    "any it derives from, one per count of draws — and readings_bound is the "
                    "chance a search with no edge passed at least one of them, each at the level "
                    "it was struck at. A search read again on more draws has another chance to "
                    "pass, so the correction strikes each reading at threshold^(1/S), S the sum "
                    "over every reading so far, this one among them, of the share of the draws "
                    "it was the first to read: as if each reading were the last, every reading "
                    "so far passes a search with no edge with 1 − threshold together. Struck as "
                    "each was, at its own level, the chance runs above that: over S readings all "
                    "struck this way it stays under 1 − threshold^(1 + ln S), about 0.10 at 0.95 "
                    "over ten readings evenly spaced, where one reading is 0.05. Readings struck "
                    "before kanso priced them were held to the threshold itself, so they add "
                    "their whole share: readings_bound, struck from the level each reading was "
                    "held to, is the chance across them all and can exceed that bound. That is "
                    "the search's chance across its readings, beside the lineage's across its "
                    "looks above",
                ]
            ),
        ]
    )
    return {
        "required_gates": sorted(
            {*(item.id for item in offered.values() if item.required), *guarding}
        ),
        "stages": list(PLAN_STAGES),
        "rules": [
            "every gate included is one of the toolbox gates above, at the stage the "
            "toolbox gives it",
            "every parameter value lies inside that parameter's stated range",
            "a gate the toolbox marks together is named with every one of its parameters set, "
            "since half its rule judges nothing; it has no default to fall back on",
            "every required gate is included, and none of them is excluded",
            *guarded,
            *correction,
            RESEARCH_GATES,
            FORWARD_LOOKS,
            *([BOOK] if hyp.members is not None else []),
            "the plan includes at least one gate at each of the cert, paper and live stages",
            "no gate is named twice, and no gate is both included and excluded",
        ],
    }


def _guards(hyp: Hypothesis) -> str:
    """What the cert gate guarding the hypothesis's objective is there for, in the words the
    planner is shown: a forecast's hold-out test, the level the family it declares divides
    `max_p` by, and the smallest `max_p` that level leaves passable; or an absolute objective's
    timing."""
    if hyp.forecast is None:
        return (
            "an absolute objective credits a drift held as if it were timed, and this gate tells "
            "the two apart"
        )
    family = hyp.forecast.family
    shared = (
        "it declares no forecast family, so it judges at max_p itself"
        if family is None
        else f"it declares the forecast family {family.id} of {family.size}, so it judges at "
        f"max_p / {family.size}, the level the family's forecasts share on one hold-out"
    )
    smallest = (1 if family is None else family.size) * MIN_ATTAINABLE_P
    return (
        "a forecast's skill is certified only where the certification window reads it, by the "
        f"worst widened p of a ladder of tests of its loss differentials, at max_p over the size "
        f"of the family the hypothesis declares — {shared} — at every look the lineage takes. "
        f"That p is never under {MIN_ATTAINABLE_P!r}, the smallest its bootstrap reads, so a "
        f"max_p under {smallest!r} would fail every forecaster and is refused"
    )


RESEARCH_GATES: Final = (
    "a gate whose reads is research judges the research window's runs, the trials and nothing "
    "of the certification window, so it is judged at a stall before the certification window "
    "is read, and one that refuses the best there spares the stall: no certificate is written "
    "and no look is taken. research_plateau holds each move of a parameter to keep_fraction of "
    "the research score the search selected, which selection inflated; param_plateau, when the "
    "plan includes it, holds each move to keep_fraction of the certification score, and is "
    "judged after the certification window is read. Under a contribution objective a "
    "parameter that sizes the position, a notional say, moves the score in proportion to its "
    "move under either plateau, so a keep_fraction above 1 - perturb_pct / 100 refuses every "
    "strategy that declares one among its own parameters, whatever its edge; under an edge "
    "or a Sharpe it moves the score little or not at all"
)
"""The invariant stating which gates are judged before the certification window, stated in
every plan since `research_plateau` and `walk_forward_consistency` are in every plan, with
the one fact of the plateaus' arithmetic that sets a bound on what `keep_fraction` can mean:
measured on the research suite's saw-tooth on 2026-11-23, a notional moved from 5,000 to
4,500 took `wf_contribution_bps` from 11.3242 to 10.1917, a ratio of 0.9000, and left
`net_edge_bps` and `wf_sharpe_net` where they were."""

BOOK: Final = (
    "this hypothesis is a sleeve_book: a fixed-weight book of its members' research bests, "
    "each run from its own pinned bytes and combined at weights struck from research before "
    "any certification window was read. The toolbox above holds only the card and cert gates "
    "that judge a book, and every paper and live gate, which no stage runs on a book yet. Its "
    "n_trials and prior_trials hold every member's search, and its looks every certificate of "
    "a member at this window; readings and readings_bound are 0 on a book, and the threshold is "
    "not raised across readings. The search correction judges it not as one trial's research t "
    "against its search's maximum t, as the toolbox states for a sleeve, but against a joint "
    "selection null: the same book built, in each "
    "of 1999 block resamples of every trial of every member's search under no edge, from each "
    "search's best by the rule its objective keeps a best by, the draws that kept no "
    "measurement standing in as independent normal draws, and compared by its mean return per "
    "period; its p is multiplied by the declared compositions and cards of every book over the "
    "same lineages, and the gate passes when 1 - p reaches the threshold you set. "
    "research_plateau and param_plateau move each member's own parameters, re-running that "
    "member; parity_replay replays every member"
)
"""The invariant a sleeve book's plan is shown, stating what judging one does differently."""

FORWARD_LOOKS: Final = (
    "forward_looks is how many looks this hypothesis's lineage — every registered hypothesis "
    "joined to it by derived_from, either way — has already taken at its forward window, the "
    "days from its windows.forward.start on: each composed version of a lineage member that a "
    "paper or live stage has run over any of those days, once however many windows and passes "
    "it has had, and each kanso replay of a lineage member — a version, a card, or an attached "
    "construct's card run on a member's version — that read any of them, save a replay parity "
    "of a version over days a stage already showed it. forward_holdout judges a version on "
    "paper, at every monitoring pass, by the resolve and min_fraction of the plan its sleeve "
    "hypothesis has pinned at that pass; a replay judges nothing, but whoever ran it read what "
    "it showed, and it can have shaped the research that came after. You are shown no look's "
    "result and no earlier plan's values. Each look at the same forward days is another chance "
    "for something with no edge to pass forward_holdout on them or to be chosen from them; the "
    "count moves neither resolve nor min_fraction by itself, and what it should do to them is "
    "yours to answer inside their ranges, at a plan or a replan"
)
"""The invariant stating the forward looks, stated in every plan since `forward_holdout` is."""


# -- what the answer must satisfy ---------------------------------------------


def _read(
    data: Mapping[str, object], *, hyp: Hypothesis, folds: int, n_trials: int
) -> tuple[Answered | None, list[str]]:
    """One answer, read as a plan, and everything wrong with it.

    The gates are built first, so a value the data model cannot hold is one complaint
    rather than an exception; the toolbox, the stages and the ranges are checked on the
    objects that survived.
    """
    try:
        included = tuple(
            PlannedGate.model_validate(_object(entry)) for entry in _sequence(data.get("gates"))
        )
        excluded = tuple(
            ExcludedGate.model_validate(_object(entry)) for entry in _sequence(data.get("excluded"))
        )
    except ValidationError as exc:
        return None, [f"the answer is not a plan: {exc.message}"]
    complaints = complaints_about(included, excluded, hyp, folds, n_trials)
    if complaints:
        return None, complaints
    return (included, excluded), []


def complaints_about(
    included: Sequence[PlannedGate],
    excluded: Sequence[ExcludedGate],
    hyp: Hypothesis,
    folds: int,
    n_trials: int,
) -> list[str]:
    """Every way a plan departs from the toolbox, collected rather than raised.

    The rules live in the toolbox, which is the one place that knows what a gate is and
    whether this version can run it. This is the planner's view of them: the router's
    retry needs the whole list at once, so a plan is corrected in one call rather than
    one mistake per call.
    """
    return plan_complaints(included, excluded, hyp, folds, n_trials)


# -- what the windows can resolve ----------------------------------------------


def power_of(store: StateStore, pinned: CertificationPlan) -> Power | None:
    """What this plan's certification window could resolve for the hypothesis's best card.

    Stated from the metric and error the card recorded — the research estimate and the
    error the kanso that measured the card read off it — over the windows of the hypothesis
    file the card's run pinned, which are the windows its certification will run. Recorded,
    not measured again: a plan runs no backtest, so a card kept before kanso read its error
    off the per-period or per-trade series carries the spread of its fold means, and the
    power `cert run` states from the research window run again can differ from this one
    until research keeps a new best. Computed after the plan is pinned and never shown to the
    planner, which plans blind to every result. `None` while the hypothesis has no best card,
    or when the best card's error is zero (`kanso.certify.power`).
    """
    measured = _best_measured(store, pinned.hyp_id)
    if measured is None:
        return None
    metric, metric_se, windows = measured[0], measured[1], measured[2].windows
    return power(
        metric,
        metric_se,
        (windows.research.start, windows.research.end),
        (windows.certification.start, windows.certification.end),
        window_params(pinned),
    )


def _best_measured(store: StateStore, hyp_id: str) -> tuple[float, float, Hypothesis] | None:
    """The best card's metric and error, and the file its run pinned; `None` while the
    hypothesis has no best card."""
    best, _ = records.best_of(store, hyp_id)
    if best is None:
        return None
    card = next(c for c in reversed(records.cards_of(store, hyp_id)) if c.strategy_sha == best)
    run = next(run for run in records.runs_of(store, hyp_id) if run.run_id == card.run_id)
    pinned = parse_yaml(
        Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), f"{hyp_id} pin"
    )
    return card.metric, card.metric_se, pinned


# -- when the forward window first judges -------------------------------------


@dataclass(frozen=True)
class Forward:
    """When `forward_holdout` first judges at the plan's `resolve`, from research's numbers.

    `periods_to_judge` counts `[research] return_period` periods of the calendar, `None` each
    with `days_to_judge` for a research estimate at or too near zero to state a wait from
    (`kanso.criteria.band.to_resolve`), in days or in periods shorter than a day, which count
    more of them — the gate judges the certified value,
    so a version certified above zero from such a best is judged all the same;
    `se_after_one_year` is the forward error after a calendar year of it, in the objective's
    units.
    """

    resolve: float
    period: str
    days_to_judge: float | None
    periods_to_judge: int | None
    se_after_one_year: float

    def payload(self) -> dict[str, object]:
        """The note as one JSON object."""
        return asdict(self)


def forward_note(ws: Workspace, store: StateStore, pinned: CertificationPlan) -> Forward | None:
    """How long the forward window runs before `forward_holdout` first judges, and its error
    after a year, stated from the best card's metric and error as `power_of` states the
    certification window's.

    The forward error after `D` days is `se × √(R / D)` over a research window of `R` days —
    periods and trades arrive at research's rate — and the gate first judges once the value
    stands `resolve` of them clear of zero, at `D = R × (resolve × se / metric)²`. Stated from
    research, which selection inflated, so the wait it states is usually the shortest:
    composition's certified value, which the gate reads, is usually smaller, and the wait grows
    as the square of the ratio — though a certified value above research's, or a narrower
    certified error, makes the gate judge sooner. Never shorter than the fewest periods the gate
    judges on — one a fold, a Sharpe's four (`kanso.criteria.gates.forward_holdout`) — whatever
    research's numbers say. Never shown to the planner, which chose `resolve` blind to it.
    `None` while the hypothesis has no best card, when its error is zero, or when the plan sets
    no `resolve` for `forward_holdout`.
    """
    measured = _best_measured(store, pinned.hyp_id)
    resolve = next(
        (
            gate.params.get("resolve")
            for gate in pinned.stage_gates("paper")
            if gate.id == FORWARD_GATE
        ),
        None,
    )
    if measured is None or measured[1] <= 0 or not _number(resolve):
        return None
    metric, metric_se, hyp = measured
    windows = hyp.windows
    research = float(window_days((windows.research.start, windows.research.end)))
    period = ws.config.research.return_period
    period_days = parse_duration(period, "return_period").total_seconds() / DAY_S
    objective = None if hyp.objective is None else REGISTRY.get(hyp.objective.id)
    sharpe = objective is not None and objective.statistic == "sharpe"
    fewest = (SHARPE_FOLD if sharpe else 1) * ws.config.research.folds
    days = to_resolve(metric, metric_se, research, float(resolve))
    periods = None if days is None else days / period_days
    if periods is None or not isfinite(periods):
        days = periods = None
    return Forward(
        resolve=float(resolve),
        period=period,
        days_to_judge=None if days is None else max(days, fewest * period_days),
        periods_to_judge=None if periods is None else max(ceil(periods), fewest),
        se_after_one_year=metric_se * sqrt(research / YEAR_DAYS),
    )


def _number(value: object) -> TypeGuard[float]:
    """Whether a parameter is a number."""
    return isinstance(value, int | float) and not isinstance(value, bool)


# -- the paper window a plan implies ------------------------------------------


def paper_window_note(ws: Workspace, store: StateStore, pinned: CertificationPlan) -> str | None:
    """Say so when this plan's paper window is too short for its band to refuse anything.

    A paper gate compares the objective realised on the stage against a band struck from
    what composition measured over the *certification* window, widened for the paper
    window's own length: the certification value's error and the paper window's, together.
    The shorter the paper window, the wider the band — `√(1 + certification/paper)` times
    the certification value's own, more than three at a tenth, and a Sharpe's wider still at
    a few periods a fold — so a version behaving as certified still passes about nine times
    in ten, and one that has stopped working passes too unless its certified edge stands
    that many errors clear of zero.

    It is a note and not a refusal. The plan is the planner's, the windows are the
    operator's, and a short paper window is a defensible choice — it is only one made in
    the dark when nobody said what it costs. `None` when the plan asks for no paper window
    at all, which `paper_forward` reports for itself when it runs.
    """
    hyp = _pinned_hypothesis(store, cast("Registration", show(ws, store, pinned.hyp_id)))
    paper = pinned.paper_window_s(hyp.horizon)
    certification = _window_s(hyp)
    if paper is None or paper >= SAMPLING_FLOOR * certification:
        return None
    return (
        f"paper window {_rendered(paper)} against a {_rendered(certification)} certification "
        f"window · the paper band is about {sqrt(1 + certification / paper):.0f}x as wide as the "
        "certification value's own, so a version that has lost its edge can land inside it "
        "· raise min_duration or horizon_mult"
    )


def _window_s(hyp: Hypothesis) -> float:
    """The certification window in seconds, counting both of the days it closes on."""
    window = hyp.windows.certification
    return ((window.end - window.start).days + 1) * DAY_S


def _rendered(seconds: float) -> str:
    """A span of seconds in the duration grammar a workspace file writes them in."""
    return render_duration(timedelta(seconds=round(seconds)))


def _refuse_unusable(pinned: CertificationPlan, hyp: Hypothesis, folds: int, n_trials: int) -> None:
    """Refuse a pinned plan this version can no longer run, naming the way out.

    Checked against the search as it stands, `n_trials` now — the cards and the declared
    `prior_trials` together — and not the count the plan was made behind: a plan made before
    the second card, or before a grid was declared, is not a plan for the best of many. Its
    reader did not choose the plan's values, so it is not told they are theirs (`as_pinned`).
    """
    problems = complaints_about(pinned.gates, pinned.excluded, hyp, folds, n_trials)
    if problems:
        raise ValidationError(
            f"the plan pinned for {pinned.hyp_id} is not one this kanso can run: "
            + "; ".join(as_pinned(problem) for problem in problems),
            remedy=f"run `kanso cert plan {pinned.hyp_id} --replan` to plan again",
        )


# -- pinning ------------------------------------------------------------------


def _pinned_hypothesis(store: StateStore, registration: Registration) -> Hypothesis:
    """The hypothesis as its pin holds it, which is what `hypothesis_sha` names.

    The workspace file may have been edited since; the plan records the bytes the planner
    was shown, so those bytes are what it is shown.
    """
    sha = registration.hypothesis_sha
    if sha is None or not store.has_blob(sha):
        raise PreconditionError(
            f"{registration.hyp_id} has no pinned hypothesis to plan against",
            remedy=f"run `kanso hyp add {registration.path}` to pin it",
        )
    return parse_yaml(Hypothesis, store.get_blob(sha).decode("utf-8"), f"{registration.hyp_id} pin")


def _next_version(store: StateStore, hyp_id: str, pinned: CertificationPlan | None) -> int:
    """One past the highest version this workspace has recorded or pinned."""
    row = store.connection.execute(
        "SELECT COALESCE(MAX(plan_version), 0) FROM plans WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return max(int(row[0]), 0 if pinned is None else pinned.plan_version) + 1


def _pin(ws: Workspace, store: StateStore, written: CertificationPlan) -> None:
    """Write the plan, record the version and say so, in that order."""
    directory = certificates_dir(ws, written.hyp_id)
    directory.mkdir(parents=True, exist_ok=True)
    write_yaml(written, directory / PLAN_FILE)
    store.connection.execute(
        _INSERT_PLAN,
        (
            written.hyp_id,
            written.plan_version,
            written.planned_at.isoformat(),
            written.planned_by,
            json.dumps(written.inputs.model_dump(mode="json", by_alias=True)),
            json.dumps([gate.model_dump(mode="json") for gate in written.gates]),
            json.dumps([left.model_dump(mode="json") for left in written.excluded]),
        ),
    )
    store.event(
        PLANNED,
        written.hyp_id,
        {
            "plan_version": written.plan_version,
            "planned_by": written.planned_by,
            "gates": [gate.id for gate in written.gates],
        },
    )


def _midnight(day: date) -> datetime:
    """The instant a UTC day opens."""
    return datetime(day.year, day.month, day.day, tzinfo=UTC)


def _object(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, Mapping) else {}


def _sequence(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []
