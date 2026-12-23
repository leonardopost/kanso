"""The two catalogue items: a construct and a criteria item.

Both are shipped YAML files, and both declare capabilities rather than defaults. A
construct says what a hypothesis *is* in portfolio-construction terms, what it attaches to
and whether this version can run it. A criteria item says what can be measured: an
objective, selected deterministically by its applicability predicate, or a gate, whose
values an agent chooses at planning time from the declared ranges.

That split is why a gate carries no default and no threshold and an objective carries no
range on its own applicability: the framework's opinions are the structural invariants,
and everything else is decided at runtime from what these files declare.

A range bound is a number, a duration, or the expression `<number> * <attr>` over the
run's own scale — its horizon, its resolution, the length of its research window in days,
or its fold count — so a toolbox item is written once and sized to each hypothesis.

A parameter's type says what a chosen value must be. The numeric ones carry a range; an
`instrument` is a string that names one id of the hypothesis's own universe, and a value
naming anything else is refused wherever parameters are checked — a gate on one leg of a
pair cannot be told about a leg the hypothesis does not trade. `hours` is a span of clock
times on one day, `HH:MM-HH:MM`, closing after it opens and at `24:00` at the latest, and
`zone` an IANA time-zone name the host's zone database holds; a value that is neither is
refused where an `instrument` is, so a session a gate cannot read never reaches a card.

A forecast is a hypothesis of its own kind (`kanso.schemas.forecast`), and the catalogues say
which of their items are its: a construct states what it `evaluates`, a backtest or a forecast;
an objective that states the `functional` it scores applies to forecasts and to nothing else,
and one that states none to no forecast; and a gate that judges forecasts says so
(`forecasts`), `also` beside trading hypotheses or `only` for forecasts.
"""

from __future__ import annotations

import re
from typing import Final, Literal

from pydantic import Field, model_validator

from kanso.errors import ValidationError
from kanso.schemas.base import CatalogueId, FreeForm, ImplPath, KansoModel, NonEmpty
from kanso.schemas.duration import Duration, is_duration, parse_duration
from kanso.schemas.forecast import FunctionalKind, Support
from kanso.schemas.hypothesis import Mechanism

NeedsHost = Literal["none", "sleeve", "portfolio"]
ObjectiveMode = Literal["absolute", "relative"]
Kind = Literal["objective", "gate"]
GateStage = Literal["card", "cert", "paper", "live"]
ParamType = Literal["int", "float", "bool", "str", "duration", "instrument", "hours", "zone"]
Evaluates = Literal["backtest", "forecast"]
Forecasts = Literal["also", "only"]

GUARDING_STAGES: Final = ("card", "cert")
"""The stages a gate `required_for` an objective may run at."""

RANGE_ATTRS: Final = ("horizon", "resolution", "history_days", "folds")
NUMERIC_PARAM_TYPES: Final = ("int", "float", "duration")

_EXPRESSION: Final = re.compile(
    r"^(?P<n>[0-9]+(\.[0-9]+)?)\s*\*\s*(?P<attr>" + "|".join(RANGE_ATTRS) + r")$"
)

RangeBound = float | str
"""A number, a duration, or `<number> * <attr>`."""


def parse_bound(bound: float | str, field: str = "ranges") -> tuple[float, str | None]:
    """A bound as a coefficient and the attribute it scales, `None` for an absolute one."""
    if isinstance(bound, bool):
        raise ValidationError(f"{field}: {bound!r} is not a range bound")
    if isinstance(bound, int | float):
        return float(bound), None
    match = _EXPRESSION.match(bound)
    if match is not None:
        return float(match.group("n")), match.group("attr")
    if is_duration(bound):
        return parse_duration(bound, field).total_seconds(), "seconds"
    raise ValidationError(
        f"{field}: {bound!r} is not a range bound; expected a number, a duration, or "
        f"'<number> * <attr>' with attr one of {', '.join(RANGE_ATTRS)}"
    )


class ConstructItem(KansoModel):
    """One entry of the construct catalogue.

    `evaluates` is what a card of the construct is measured by: a `backtest`, the engine run
    every trading construct is carded on, or a `forecast`, a forecaster's answers scored
    against the strongest naive (`kanso.criteria.skill`). A forecast attaches to no host and
    is scored absolutely, since what it is measured against is already inside its score.
    """

    id: CatalogueId
    description: NonEmpty
    needs_host: NeedsHost
    objective_mode: ObjectiveMode
    params: FreeForm | None = None
    runnable: bool
    evaluates: Evaluates = "backtest"
    impl: ImplPath

    @model_validator(mode="after")
    def _mode_matches_attachment(self) -> ConstructItem:
        if self.needs_host == "none" and self.objective_mode == "relative":
            raise ValueError(
                "objective_mode: a construct with no host has nothing to be relative to"
            )
        if self.evaluates == "forecast" and self.needs_host != "none":
            raise ValueError(
                "evaluates: a forecast attaches to no host; the naive it is scored against is "
                "already inside its score"
            )
        return self


class DurationBounds(KansoModel):
    """A duration predicate: `min` inclusive, `max` exclusive."""

    min: Duration | None = None
    max: Duration | None = None

    @model_validator(mode="after")
    def _ordered(self) -> DurationBounds:
        if (
            self.min is not None
            and self.max is not None
            and parse_duration(self.max, "max") <= parse_duration(self.min, "min")
        ):
            raise ValueError(f"max: {self.max} is not above min {self.min}")
        return self


class IntBounds(KansoModel):
    """An integer predicate: `min` inclusive, `max` exclusive."""

    min: int | None = None
    max: int | None = None

    @model_validator(mode="after")
    def _ordered(self) -> IntBounds:
        if self.min is not None and self.max is not None and self.max <= self.min:
            raise ValueError(f"max: {self.max} is not above min {self.min}")
        return self


class Applies(KansoModel):
    """Which hypotheses an objective can measure. Every stated clause must hold.

    It bounds the set a classifier may name an objective from, and selects nothing within
    it. `benchmark` is whether the hypothesis declares one: `true` applies only to a
    hypothesis that has to beat a benchmark, `false` only to one that does not, and an
    unstated clause to both. It is what keeps an objective measured against a hold and the
    absolute Sharpe it sits beside at the same horizon from both being admissible.

    `functional` is what a forecast an objective scores reports of its target — a skill
    objective's loss is consistent for it and for nothing else — and `support` the targets'
    outcomes the loss can score. Stating `functional` is the claim to score forecasts, so an
    objective that states it applies to a forecast hypothesis alone and one that does not to
    no forecast (`kanso.criteria.objectives.applies_to`); `support` narrows a functional, so
    it is never stated without one.
    """

    mechanism: list[Mechanism] | None = None
    objective_mode: ObjectiveMode | None = None
    horizon: DurationBounds | None = None
    resolution: DurationBounds | None = None
    universe_size: IntBounds | None = None
    data_requirements: list[CatalogueId] | None = None
    history_days: IntBounds | None = None
    benchmark: bool | None = None
    functional: list[FunctionalKind] | None = Field(default=None, min_length=1)
    support: list[Support] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _support_narrows_a_functional(self) -> Applies:
        if self.support is not None and self.functional is None:
            raise ValueError(
                "support: narrows the functional a skill objective scores, so it is stated "
                "beside functional"
            )
        return self


class CriteriaItem(KansoModel):
    """One entry of the criteria toolbox: an objective or a gate.

    `deflates` is a gate's claim to be the search correction for these objectives: the test
    that prices how many trials went into selecting a result scored on one of them. Every
    objective is claimed by exactly one gate, and a plan for a hypothesis whose `n_trials` and
    declared `prior_trials` together have reached two includes that gate with its threshold
    set (`kanso.criteria.library.deflation_gate`).

    `required_for` is a card or cert gate's claim to guard these objectives against a flaw of
    their own, with every parameter it declares set, so such a gate declares `together` too.
    A card gate is carried among the card gates of every hypothesis scored on one of them
    (`kanso.criteria.library.required_card_gates`): `edge_per_trade`, since a contribution
    rewards trading less once every trade loses. A cert gate is carried by every
    certification plan for such a hypothesis (`kanso.criteria.library.required_cert_gates`)
    and never among its card gates: `entry_timing`, since an absolute objective credits a
    drift held as if it were timed. A paper or live gate guards nothing, because what it
    judges is a deployment and not what the objective scores. Whether it is carried is not a
    decision; the values it is carried at are.

    `together` says the gate's parameters mean nothing apart: wherever it is named, every
    one it declares is set, since a gate given half its rule judges nothing and a gate that
    judges nothing passes (`kanso.criteria.library.check_params`).

    `forecast_params` names the parameters that mean something only where the gate judges a
    forecast, because they read a value against the zero of a skill, the strongest naive
    forecast, which no trading objective has. A forecast's plan sets them with the rest, a trading
    hypothesis's may not name them, and each planner is shown its own
    (`kanso.criteria.library.params_for`).

    `reads: research` is a cert gate's claim that what it judges is the research window's
    runs, the card measurements the store keeps and the trial counts, and never the
    certification window: so it can be judged before that window is read, and a stall whose
    best it refuses is spared with no certificate and no look
    (`kanso.criteria.library.research_gates`, `kanso.certify.run`). Only a cert gate makes
    it, since a card gate already reads the research window and a paper or live gate a stage.

    `books: true` is a card or cert gate's claim that it judges a sleeve book: that what it
    reads of the subject is the book's combined run, or a part of it this version supplies
    member by member (`docs/constructs.md`, `sleeve_book`). A book's constraints and plan may
    name a card or cert gate only where its file makes the claim, and the planner is shown no
    other; a paper or live gate makes none, since a stage runs it and no stage runs a book.

    `forecasts` is a card or cert gate's claim that it judges a forecast: `also` beside every
    trading hypothesis, from the objective's fold values, the strategy's file or the snapshot,
    which a forecast has too; `only` for forecasts, from what only a forecast has. A forecast's
    constraints and plan may name a card or cert gate only where its file makes the claim, a
    trading hypothesis's never one that claims `only`, and each planner is shown no other. A
    gate that reads trades, fills, holdings or costs makes none, and a paper or live gate none,
    since a stage runs it and no stage runs a forecast.
    """

    id: CatalogueId
    kind: Kind
    stage: GateStage | None = None
    required: bool | None = None
    deflates: list[CatalogueId] | None = None
    required_for: list[CatalogueId] | None = None
    together: bool | None = None
    forecast_params: list[str] | None = None
    reads: Literal["research"] | None = None
    books: bool | None = None
    forecasts: Forecasts | None = None
    applies: Applies | None = None
    priority: int | None = Field(default=None, ge=0)
    meaningful_when: str | None = Field(default=None, max_length=200)
    params: dict[str, ParamType] = Field(default_factory=dict)
    ranges: dict[str, tuple[RangeBound, RangeBound]] = Field(default_factory=dict)
    impl: ImplPath

    @model_validator(mode="after")
    def _shape_matches_kind(self) -> CriteriaItem:
        if self.kind == "gate":
            self._check_gate()
        else:
            self._check_objective()
        self._check_ranges()
        return self

    def _check_gate(self) -> None:
        if self.stage is None:
            raise ValueError("stage: a gate declares the stage it runs at")
        if self.applies is not None:
            raise ValueError("applies: a gate has no applicability; the planner decides")
        if self.priority is not None:
            raise ValueError("priority: only objectives are prioritised")
        if self.meaningful_when is None:
            raise ValueError("meaningful_when: a gate tells the planner when it is informative")
        if self.required_for is not None and self.stage not in GUARDING_STAGES:
            raise ValueError(
                "required_for: only a card or a cert gate guards an objective, since a card is "
                "what the objective scores and a certificate what it is judged by"
            )
        if self.required_for is not None and not self.together:
            raise ValueError(
                "together: a gate required for an objective is carried with every parameter "
                "set, so it declares its parameters together"
            )
        if self.forecast_params is not None and self.forecasts != "also":
            raise ValueError(
                "forecast_params: only a gate offered to forecasts beside trading hypotheses "
                "(forecasts: also) has parameters for forecasts alone"
            )
        unknown = sorted(set(self.forecast_params or ()) - set(self.params))
        if unknown:
            raise ValueError(f"forecast_params: {', '.join(unknown)} is not a declared param")
        if self.reads is not None and self.stage != "cert":
            raise ValueError(
                "reads: only a cert gate is judged before the certification window is read; a "
                "card gate reads the research window already, and a paper or live gate a stage"
            )
        if self.books is not None and self.stage not in GUARDING_STAGES:
            raise ValueError(
                "books: only a card or a cert gate judges a sleeve book; a paper or live gate "
                "judges a stage, and no stage runs one"
            )
        if self.forecasts is not None and self.stage not in GUARDING_STAGES:
            raise ValueError(
                "forecasts: only a card or a cert gate judges a forecast; a paper or live gate "
                "judges a stage, and no stage runs one"
            )
        if self.forecasts == "only" and self.books:
            raise ValueError(
                "forecasts: a gate offered to forecasts alone judges no sleeve book, which is "
                "carded on trades"
            )

    def _check_objective(self) -> None:
        if self.stage is not None:
            raise ValueError("stage: an objective is measured, not staged")
        if self.required is not None:
            raise ValueError("required: only gates are structural invariants")
        if self.deflates is not None:
            raise ValueError("deflates: only a gate corrects for a search")
        if self.required_for is not None:
            raise ValueError("required_for: only a gate guards an objective")
        if self.together is not None:
            raise ValueError("together: only a gate's parameters are named together")
        if self.forecast_params is not None:
            raise ValueError("forecast_params: only a gate has parameters for forecasts alone")
        if self.reads is not None:
            raise ValueError("reads: only a gate judges a window; an objective is measured on one")
        if self.books is not None:
            raise ValueError("books: only a gate judges a sleeve book; an objective measures one")
        if self.forecasts is not None:
            raise ValueError(
                "forecasts: only a gate is offered to forecasts; an objective that scores one "
                "states applies.functional"
            )
        if self.applies is None:
            raise ValueError("applies: an objective declares the hypotheses it applies to")
        if self.priority is None:
            raise ValueError("priority: an objective declares the order it is listed in")

    def _check_ranges(self) -> None:
        unknown = sorted(set(self.ranges) - set(self.params))
        if unknown:
            raise ValueError(f"ranges: {', '.join(unknown)} is not a declared param")
        unordered = sorted(
            name for name in self.ranges if self.params[name] not in NUMERIC_PARAM_TYPES
        )
        if unordered:
            kinds = ", ".join(f"{name} is {self.params[name]}" for name in unordered)
            raise ValueError(f"ranges: {kinds}; only a numeric param has a range")
        missing = sorted(
            name
            for name, kind in self.params.items()
            if kind in NUMERIC_PARAM_TYPES and name not in self.ranges
        )
        if missing:
            raise ValueError(f"ranges: {', '.join(missing)} is numeric and needs a range")
        for name, (low, high) in self.ranges.items():
            low_value, low_attr = parse_bound(low, f"ranges.{name}")
            high_value, high_attr = parse_bound(high, f"ranges.{name}")
            if low_attr == high_attr and high_value < low_value:
                raise ValueError(
                    f"ranges.{name}: upper bound {high!r} is below lower bound {low!r}"
                )
