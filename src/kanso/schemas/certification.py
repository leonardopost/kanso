"""The certification plan and the certificate.

The plan is what an agent decided would count as proof for one hypothesis: which gates,
at which stage, with which values, and which gates it deliberately left out. The framework
holds only the structural invariants — a plan holds at least one cert gate and names no
gate twice — because which gates and which thresholds is the planner's decision. Whether each
id exists in the toolbox and each value sits inside its range is checked where the toolbox
lives.

The certificate is the immutable record of running that plan. Its verdict is not an
opinion: it passes exactly when every gate that was actually evaluated passed. Its file
name carries the strategy prefix, the trial count, the plan version and the engine
version, so re-certifying the same code under a new engine writes a new file beside the
old one instead of contradicting it.
"""

from __future__ import annotations

from datetime import date, datetime
from math import isfinite
from typing import Final, Literal

from pydantic import Field, model_validator

from kanso.schemas.base import (
    CatalogueId,
    FreeForm,
    HypId,
    KansoModel,
    NonEmpty,
    Params,
    Sha256,
    Versioned,
)
from kanso.schemas.forecast import ForecastReport
from kanso.schemas.hypothesis import ConstructRef
from kanso.schemas.run import PeriodStops
from kanso.schemas.venue import VenueModel

PlanStage = Literal["cert", "paper", "live"]
GateStage = Literal["card", "cert", "paper", "live"]
Verdict = Literal["pass", "fail"]
PLAN_STAGES: tuple[PlanStage, ...] = ("cert",)
"""The stages a plan written by this version holds gates at: certification alone. A
plan pinned before may also hold paper and live gates, which `PlanStage` still reads."""

HOLDOUT_SKILL: Final = "holdout_skill"
"""The gate that tests a forecast's skill on its hold-out, at `max_p` over the size of the
forecast family its hypothesis declares, and whose evidence a forecast's report states its test
from."""


class Span(KansoModel):
    """A closed span of instants, as data availability reports it."""

    start: datetime
    end: datetime

    @model_validator(mode="after")
    def _ordered(self) -> Span:
        if self.end < self.start:
            raise ValueError(f"end: {self.end} is before start {self.start}")
        return self


class DataAvailability(KansoModel):
    """What the pinned snapshot actually holds, as the planner was told it."""

    types: list[CatalogueId] = Field(default_factory=list)
    spans: dict[str, Span] = Field(default_factory=dict)


class PlanInputs(KansoModel):
    """The closed set of facts the planner saw; a replan re-runs on exactly these."""

    hypothesis_sha: Sha256
    construct_: ConstructRef = Field(alias="construct")
    data_availability: DataAvailability
    n_trials: int = Field(ge=0)
    prior_trials: int = Field(default=0, ge=0)
    """The settings the hypothesis's family declared tried outside kanso (`prior_trials` in
    `hypothesis.yaml`, `kanso.research.records.prior_trials`) when the plan was made, beside
    kanso's own cards in `n_trials`: the plan carries its search correction once the two
    together reach two. 0 where none is declared, and on a plan made before kanso read them."""
    looks: int = Field(default=0, ge=0)
    """How many looks the hypothesis's lineage had already taken (`kanso.certify.looks`), when
    the plan was made, at a window sharing a day with the certification window its subject is
    read on: the one declared by the file the run that carded its best — or the card the
    certification that made the plan names — pinned (`kanso.certify.looks.subject_pin`), so
    that subject's next certificate is look `looks + 1`; 0 on a plan made before kanso
    counted them."""
    forward_looks: int = Field(default=0, ge=0)
    """How many looks an earlier kanso counted the hypothesis's lineage as having taken at its
    forward window — its stages' and its replays' — when the plan was made. 0 on every plan
    made since plans held cert gates alone, and this kanso counts none: no research or
    certification run reads the forward window, `kanso forecast next` hands the sessions held
    there to a forecaster as history, and no look is counted. Kept so a plan pinned before reads
    as it was; it judges nothing, and no check of a pinned plan reads it."""
    readings: int = Field(default=0, ge=0)
    """How many readings the search correction had already made of the hypothesis's search
    when the plan was made — one per count of draws it judged at a stall's precheck or on a
    certificate, of the hypothesis or of any it derives from (`kanso.certify.looks.readings`);
    0 on a sleeve book, whose correction prices its own draws directly, and on a plan made
    before kanso counted them."""
    readings_bound: float = Field(default=0.0, ge=0.0, le=1.0)
    """The chance a search with no edge passed at least one of those readings, each at the
    level it was struck at, under independent draws (`kanso.criteria.gates.realised`): 0 with
    none, on a sleeve book, and on a plan made before kanso counted them. It judges nothing."""
    looks_bound: float = Field(default=0.0, ge=0.0, le=1.0)
    """The sum, over those looks, of the level a forecast's hold-out test was judged at at each
    (`kanso.certify.looks.Looks.bound`): the chance a lineage with no skill passed one of them
    is at most that. 0 with no look, where none of them made the test, and on a plan made before
    kanso struck it. It judges nothing."""

    @property
    def construct(self) -> ConstructRef:  # type: ignore[override]
        """The classification the plan was made for. Aliased: `construct` is taken."""
        return self.construct_


class PlannedGate(KansoModel):
    """One gate the plan includes, with the values the planner chose inside its ranges."""

    id: CatalogueId
    stage: PlanStage
    params: Params = Field(default_factory=dict)
    rationale: str = Field(max_length=200)


class ExcludedGate(KansoModel):
    """One gate the planner considered and left out, and why."""

    id: CatalogueId
    reason: str = Field(max_length=200)


class CertificationPlan(Versioned):
    """What counts as proof for one hypothesis, pinned until a replan supersedes it."""

    hyp_id: HypId
    plan_version: int = Field(ge=1)
    planned_at: datetime
    planned_by: NonEmpty
    inputs: PlanInputs
    gates: list[PlannedGate] = Field(min_length=1)
    excluded: list[ExcludedGate] = Field(default_factory=list)

    def stage_gates(self, stage: PlanStage) -> list[PlannedGate]:
        """The gates of one stage, in plan order."""
        return [g for g in self.gates if g.stage == stage]

    @model_validator(mode="after")
    def _invariants(self) -> CertificationPlan:
        ids = [g.id for g in self.gates]
        if len(set(ids)) != len(ids):
            raise ValueError("gates: names a gate twice")
        if not any(g.stage in PLAN_STAGES for g in self.gates):
            raise ValueError("gates: no cert gate, and a plan holds at least one")
        clash = sorted(set(ids) & {e.id for e in self.excluded})
        if clash:
            raise ValueError(f"excluded: {', '.join(clash)} is both included and excluded")
        return self


class EvaluatedGate(KansoModel):
    """One gate as it ran: the values used, the evidence and the verdict."""

    id: CatalogueId
    stage: GateStage
    params: Params = Field(default_factory=dict)
    evidence: FreeForm = Field(default_factory=dict)
    passed: bool = Field(alias="pass")
    skipped: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _skipped_passes(self) -> EvaluatedGate:
        if self.skipped is not None and not self.passed:
            raise ValueError("pass: a skipped gate passes, since it judged nothing")
        return self


class ObjectiveResult(KansoModel):
    """The objective as certification measured it: over the certification window cut into
    the workspace's `[research] folds` equal calendar folds, `value` the mean of the folds and
    `se` the error of that mean read off the window's per-period or per-trade series — a
    card's arithmetic on the embargoed window.

    A mean of folds and not of sessions: every fold weighs the same however many periods it
    holds, and one that holds none scores zero, so over a window of a few sessions `value`
    is not the mean per session of the same run.
    """

    id: CatalogueId
    value: float
    se: float = Field(ge=0)


class Power(KansoModel):
    """What a certification window can resolve, stated from research's own dispersion.

    `research` and `research_se` are the objective and its error over the research window;
    `standard_error` is the error the certification window is expected to carry,
    `research_se` scaled by the root of the ratio of the two windows' calendar lengths, since
    periods and trades arrive at research's rate. `resolves` is the true value a one-sided
    five-percent test on that window detects four times in five, `(z₀.₉₅ + z₀.₈₀) ×
    standard_error`. `bar` is what `embargoed_window` holds the certification estimate to —
    above zero and at least `min_fraction` of `research` — and `pass_at_research` and
    `pass_at_zero` the probability the estimate clears it if the truth is the research
    estimate, and if it is nothing. The three are `None` when the plan sets no
    `min_fraction`, which leaves the gate nothing to judge.
    """

    research: float
    research_se: float = Field(ge=0)
    standard_error: float = Field(ge=0)
    resolves: float = Field(ge=0)
    bar: float | None = None
    pass_at_research: float | None = Field(default=None, ge=0, le=1)
    pass_at_zero: float | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _a_bar_with_both_probabilities(self) -> Power:
        stated = {self.bar is None, self.pass_at_research is None, self.pass_at_zero is None}
        if len(stated) != 1:
            raise ValueError("bar: states both pass probabilities, or neither does")
        return self


NET_T_TOLERANCE = 1e-9
"""How far a recorded `net_t` may sit from its value over its error, relatively: floats
written and read back are the same floats, so this only absorbs the division's rounding."""


class NetPerTrade(KansoModel):
    """The certification window's mean net per trade, struck from the certification run.

    `net_per_trade_bp` is the mean net profit per closed trade in basis points of the
    position each opened — the run's per-trade edge over the window as one fold, with costs
    applied once by the runner, as `edge_per_trade` reads it. `net_se_session` is its error
    clustered by session: each session's trades move one session's influence on the mean,
    so a session's clips that move together count once. `net_t` is the value over that
    error. `sessions_with_trades` counts the sessions a closed trade fell on, by the day it
    closed, and `trades` the closed trades. The error and `net_t` are `None` when fewer than
    two sessions closed a trade, where the influences cannot vary, and `net_t` is `None` too
    when the error is zero. Every number is finite, and so is the value over the error.

    It is read off the certificate, never computed again by running the certification
    window.
    """

    net_per_trade_bp: float = Field(allow_inf_nan=False)
    net_se_session: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    net_t: float | None = Field(default=None, allow_inf_nan=False)
    sessions_with_trades: int = Field(ge=1)
    trades: int = Field(ge=1)

    @model_validator(mode="after")
    def _the_t_is_the_value_over_its_error(self) -> NetPerTrade:
        if self.sessions_with_trades > self.trades:
            raise ValueError(
                f"sessions_with_trades: {self.sessions_with_trades} sessions cannot hold "
                f"{self.trades} trades"
            )
        if self.sessions_with_trades < 2 and self.net_se_session is not None:
            raise ValueError("net_se_session: one session closed every trade, so it has no error")
        se = self.net_se_session
        if se is None or se == 0.0:
            if self.net_t is not None:
                raise ValueError("net_t: there is no error to divide by")
            return self
        expected = self.net_per_trade_bp / se
        if not isfinite(expected):
            raise ValueError(f"net_t: {self.net_per_trade_bp} over {se} is not a finite number")
        if self.net_t is None or abs(self.net_t - expected) > NET_T_TOLERANCE * max(
            1.0, abs(expected)
        ):
            raise ValueError(f"net_t: {self.net_t} is not the value over its error, {expected}")
        return self


class Holdout(KansoModel):
    """Which look at its certification window a certificate was, and by whom.

    `window_start` and `window_end` are the certification window the certificate read, and
    `lineage` the hypotheses joined to its own by `derived_from` when it was made
    (`kanso.research.records.lineage`), its own first. `look` is one more than the looks that
    lineage had already taken at a window intersecting this one (`kanso.certify.looks`),
    counted when this one was written. It is shown and
    judges nothing: the certificate's gates judged by the thresholds its plan pins, where they
    judged at all.
    """

    window_start: date
    window_end: date
    look: int = Field(ge=1)
    lineage: list[HypId] = Field(min_length=1)
    bound: float | None = Field(default=None, ge=0.0, le=1.0)
    """The most often a lineage with no skill passes one of its looks so far, this one included,
    by the level each judged at (`kanso.certify.looks.Looks.holdout`); `None` on a trading
    certificate and on one written before it was struck. It judges nothing."""

    @model_validator(mode="after")
    def _ordered_and_named_once(self) -> Holdout:
        if self.window_end < self.window_start:
            raise ValueError(f"window_end: {self.window_end} is before {self.window_start}")
        if len(set(self.lineage)) != len(self.lineage):
            raise ValueError("lineage: names a hypothesis twice")
        return self


class Certificate(Versioned):
    """The immutable record of one plan run against one strategy under one engine."""

    hyp_id: HypId
    strategy_sha: Sha256
    hypothesis_sha: Sha256 | None = None
    """The hypothesis file the card's run was pinned to; `None` on a certificate written
    before pins were recorded, which refuses a repeat under any pin."""
    nautilus_version: NonEmpty
    venue_model: VenueModel | None = None
    """What the certified strategy's fills were charged under; `None` for a forecast, which
    fills nothing."""
    snapshot_id: NonEmpty
    criteria_version: NonEmpty
    plan_version: int = Field(ge=1)
    construct_: ConstructRef = Field(alias="construct")
    objective: ObjectiveResult
    gates: list[EvaluatedGate] = Field(min_length=1)
    n_trials: int = Field(ge=1)
    verdict: Verdict
    created_at: datetime
    power: Power | None = None
    """What the certification window could resolve, from the research window's dispersion;
    `None` on a certificate written before it was stated, struck on a snapshot nothing could
    be measured on, or measured on a research window whose error is zero — one trade, or one
    period — which has no dispersion to state it from."""
    net_per_trade: NetPerTrade | None = None
    """The certification window's mean net per trade and its session-clustered error,
    struck from the run the gates judged; `None` on a certificate written before it was
    recorded, on a snapshot nothing could be measured on, and on a window that closed no
    trade."""
    period_stops: PeriodStops | None = None
    """What the hypothesis's `period_target` did over the certification run the gates judged
    (`kanso.criteria.run.CardRun.period_stops`): every week it traded in, each week it stopped
    and the week open at its last point; `None` for a hypothesis that declares no target, on a
    snapshot nothing could be measured on, and on a certificate written before it was
    recorded."""
    holdout: Holdout | None = None
    """Which look at its certification window this certificate was, over which window and
    by whose lineage; `None` on a certificate written before kanso counted looks, and on one
    that read no window and so is no look: one struck on a snapshot nothing could be measured
    on, or a forecast's that a research gate refused."""
    forecast: ForecastReport | None = None
    """What a forecast's certification window showed beside its gates
    (`kanso.schemas.forecast`); `None` on a trading certificate, on one written before kanso
    certified forecasts, and on one that read no window."""

    @property
    def construct(self) -> ConstructRef:  # type: ignore[override]
        """What was certified, in construction terms. Aliased: `construct` is taken."""
        return self.construct_

    @property
    def sha7(self) -> str:
        """The strategy prefix the certificate and its source file are named by."""
        return self.strategy_sha[:7]

    @property
    def hyp7(self) -> str:
        """The pinned hypothesis file's prefix the certificate is named by; empty with no pin."""
        return "" if self.hypothesis_sha is None else self.hypothesis_sha[:7]

    def filename(self) -> str:
        """`<sha7>-h<pin7>-<n_trials>-p<plan_version>-e<nautilus_version>.yaml`, the pin left
        out by a certificate written before pins were recorded."""
        pin = "" if self.hypothesis_sha is None else f"h{self.hyp7}-"
        return (
            f"{self.sha7}-{pin}{self.n_trials}-p{self.plan_version}-e{self.nautilus_version}.yaml"
        )

    def source_filename(self) -> str:
        """`<sha7>.py`: the certified bytes that travel beside the certificate."""
        return f"{self.sha7}.py"

    @model_validator(mode="after")
    def _verdict_follows_the_gates(self) -> Certificate:
        ids = [g.id for g in self.gates]
        if len(set(ids)) != len(ids):
            raise ValueError("gates: names a gate twice")
        if self.holdout is not None and self.hyp_id not in self.holdout.lineage:
            raise ValueError(f"holdout: its lineage does not name {self.hyp_id}")
        traded = self.net_per_trade is not None or self.period_stops is not None
        if self.venue_model is None and traded:
            raise ValueError("venue_model: a certificate that states trades charged them under one")
        if self.forecast is not None:
            self._states_its_forecast(self.forecast)
        evaluated = [g for g in self.gates if g.skipped is None]
        expected: Verdict = "pass" if all(g.passed for g in evaluated) else "fail"
        if self.verdict != expected:
            failed = ", ".join(g.id for g in evaluated if not g.passed) or "none"
            raise ValueError(
                f"verdict: {self.verdict!r} but the gates say {expected!r} (failing: {failed})"
            )
        return self

    def _states_its_forecast(self, report: ForecastReport) -> None:
        """Refuse a report that says otherwise than the certificate it is on."""
        if self.venue_model is not None:
            raise ValueError("forecast: a forecast fills nothing, so it holds no venue model")
        if (self.objective.value, self.objective.se) != (report.skill, report.skill_se):
            raise ValueError("forecast: its skill and error are not the certificate's objective")
        look = self.holdout
        if look is None or (look.window_start, look.window_end) != (
            report.window_start,
            report.window_end,
        ):
            raise ValueError("forecast: holdout does not state the window it was read on")
        judged = next((gate.evidence for gate in self.gates if gate.id == HOLDOUT_SKILL), {})
        if (judged.get("p"), judged.get("level")) != (report.test.p, report.test.level):
            raise ValueError(f"forecast: its test is not the one {HOLDOUT_SKILL} judged")
