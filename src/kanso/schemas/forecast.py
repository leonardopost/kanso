"""The `forecast:` block a forecast hypothesis declares, and the entries of the quantity catalogue.

A forecast hypothesis states *what* is forecast, never how:

* `target` — one quantity of the package's catalogue (`kanso/forecast/library/quantities/`) on
  one instrument, with the parameters the catalogue entry declares;
* `functional` — what the forecast reports of the target's law: its `mean`, its τ-quantile
  written `{quantile: τ}`, or the `probability` of a binary event;
* `horizons` — the sessions ahead it forecasts, `h` meaning session `t+h` from origin `t`;
* `decision` — how long `before_close` the scheduled close each origin's decision instant is,
  a lead off the calendar and never an instant read off the data;
* `panel` — what the forecaster may read: `instruments` on a slot of `grid`, `daily` instruments
  read as daily bars, and `signals`, declared custom types;
* `family` — optionally, the forecast family the hypothesis is one of, and its size.

The rules enforced here are the ones the block alone can answer:

* the horizons are strictly increasing whole sessions from 1 to `MAX_HORIZON`, written as
  integers;
* a quantile level lies strictly inside (0, 1);
* the decision lead and the slot are spans above zero, and the lead is a whole number of slots,
  so that the decision instant falls on the slot grid and no slot holds points from both sides
  of it;
* the target's instrument is one the panel reads on its slot grid, since every target is
  computed from that instrument's slots;
* no list of the panel repeats an id;
* a family has a size of at least one, written as an integer.

Whether the quantity exists, whether its parameters are typed and in range, whether a grid it
samples on lies on the panel's slots, and whether the functional and the target's support admit
a loss at all are checked where the catalogue lives (`kanso.forecast.targets.resolve`). A
hypothesis reads the block as its `forecast` (`kanso.schemas.hypothesis`), which holds what it
refuses beside it.

`QuantityItem` is one file of the quantity catalogue. Like a criteria item it declares
capabilities and ranges, never a decision: which supports its parameters can give it, whether it
has a same-information partial proxy at the decision instant, and whether a `through` value is
the sum of its day values. Its arithmetic lives in `kanso.forecast.targets` and nowhere else.

`NaiveItem` is one file of the naive library (`kanso/forecast/library/naive/`): the functionals
and supports a member forecasts, what it reads, and the window and parameters it is fixed at.
Every functional it lists must be scored on some support it lists, and every support under some
functional, since a member no target can admit is a misfiled one. Its arithmetic lives in
`kanso.forecast.naive` and nowhere else.

`ForecastDigest` is what a forecast card's answers did, beside the one skill it is scored on:
each horizon's skill and its error, the strongest naive there and its loss — the bar the card
was scored against — and the calibration reading of its answers there, which no card gate is
needed to read and which judges nothing here; each fold's skill and each year's, which are
reported and never scored, since a fold or a year whose baseline loss is tiny makes a ratio of
it unstable. It is computed in the lane from the card's run and the run's reference
(`kanso.research.forecasting.digest_of`) and recorded with the card as a trading card's digest
is, told from it by `kind`.
"""

from __future__ import annotations

from typing import Annotated, Final, Literal

from pydantic import Field, StringConstraints, model_validator

from kanso.schemas.base import (
    CatalogueId,
    HypId,
    ImplPath,
    KansoModel,
    NonEmpty,
    Params,
    ParamValue,
    RemedyError,
)
from kanso.schemas.duration import Duration, is_duration, parse_duration

MAX_HORIZON: Final = 10
"""The furthest session ahead a forecast is scored at. It is raised only once the size of every
test that judges a forecast has been measured at the new value."""

Support = Literal["real", "positive", "nonnegative", "binary"]
"""Where a target's outcomes live: any real number, above zero, at or above zero, or 0 and 1."""

FunctionalKind = Literal["mean", "quantile", "probability"]
"""What a forecast reports of the target's law."""

QuantityParamType = Literal["int", "float", "bool", "duration", "str", "signal"]
"""What a quantity's parameter must be. `signal` names one of the panel's declared signals."""

NUMERIC: Final = ("int", "float", "duration")
"""The parameter types that carry a range."""

TARGETS_MODULE: Final = "kanso.forecast.targets"
"""Where every quantity's arithmetic lives: a target is judging arithmetic, so it is the
package's, never an extension's."""

NAIVE_MODULE: Final = "kanso.forecast.naive"
"""Where every naive forecaster's arithmetic lives: the baseline is judging arithmetic too."""

NaiveInput = Literal["history", "partial", "scale"]
"""What a naive forecaster may read at an origin: the target's realised values known at its
decision instant, today's partial proxy of the target, and the scale `σ̂` with the realised
variance it is built from."""

ParamName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,31}$")]
RangeEnd = int | float | Duration


class Quantile(KansoModel):
    """`{quantile: τ}`: the τ-quantile of the target's law, τ strictly inside (0, 1)."""

    quantile: float = Field(gt=0, lt=1)


Functional = Literal["mean", "probability"] | Quantile
"""`mean`, `probability`, or `{quantile: τ}`."""


class TargetRef(KansoModel):
    """The target: one catalogue quantity on one instrument, with its parameters."""

    instrument: NonEmpty
    quantity: CatalogueId
    params: Params = Field(default_factory=dict)


class Decision(KansoModel):
    """When each origin decides: `before_close` the calendar's scheduled close of its session."""

    before_close: Duration

    @model_validator(mode="after")
    def _a_lead(self) -> Decision:
        if parse_duration(self.before_close, "before_close").total_seconds() <= 0:
            raise RemedyError(
                f"before_close: {self.before_close} decides at the close, when the session's "
                "last price is already printed",
                remedy="state a lead above zero, e.g. before_close: 10m",
            )
        return self


class PanelSpec(KansoModel):
    """What the forecaster may read: instruments on a slot grid, daily bars and signals."""

    grid: Duration
    instruments: list[NonEmpty] = Field(min_length=1)
    daily: list[NonEmpty] = Field(default_factory=list)
    signals: list[CatalogueId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _slots_and_names(self) -> PanelSpec:
        if parse_duration(self.grid, "grid").total_seconds() <= 0:
            raise ValueError(f"grid: {self.grid} is no slot; a slot spans more than zero")
        for name in ("instruments", "daily", "signals"):
            values: list[str] = getattr(self, name)
            repeated = sorted({value for value in values if values.count(value) > 1})
            if repeated:
                raise ValueError(f"{name}: repeats {', '.join(repeated)}")
        return self


class Family(KansoModel):
    """The forecast family a hypothesis is one of, and how many hypotheses it holds."""

    id: HypId
    size: int = Field(ge=1, strict=True)


class ForecastSpec(KansoModel):
    """The `forecast:` block: what is forecast, at which horizons, from what, and when."""

    target: TargetRef
    functional: Functional
    horizons: list[Annotated[int, Field(strict=True)]] = Field(min_length=1)
    decision: Decision
    panel: PanelSpec
    family: Family | None = None

    @property
    def kind(self) -> FunctionalKind:
        """The functional's name: `mean`, `quantile` or `probability`."""
        return "quantile" if isinstance(self.functional, Quantile) else self.functional

    @property
    def tau(self) -> float | None:
        """The quantile level, or `None` for a mean or a probability."""
        return self.functional.quantile if isinstance(self.functional, Quantile) else None

    @model_validator(mode="after")
    def _horizons_and_target(self) -> ForecastSpec:
        outside = [h for h in self.horizons if not 1 <= h <= MAX_HORIZON]
        if outside:
            raise ValueError(
                f"horizons: {', '.join(map(str, outside))} is outside 1..{MAX_HORIZON} sessions"
            )
        if any(
            later <= earlier
            for earlier, later in zip(self.horizons, self.horizons[1:], strict=False)
        ):
            raise ValueError(
                f"horizons: {self.horizons} is not strictly increasing; each horizon is "
                "forecast once, in order"
            )
        if self.target.instrument not in self.panel.instruments:
            raise RemedyError(
                f"target.instrument: {self.target.instrument} is not among panel.instruments; "
                "a target is computed from its instrument's slots",
                remedy=f"add {self.target.instrument} to forecast.panel.instruments",
            )
        lead = parse_duration(self.decision.before_close, "before_close")
        if lead % parse_duration(self.panel.grid, "grid"):
            raise RemedyError(
                f"decision.before_close: {self.decision.before_close} is not a whole number of "
                f"the panel's {self.panel.grid} slots, so a slot would hold points from both "
                "sides of the decision",
                remedy="state a before_close that is a whole multiple of forecast.panel.grid",
            )
        return self


class QuantityItem(KansoModel):
    """One entry of the quantity catalogue: what `y_{t,h}` is, and what its parameters admit.

    `params` types each parameter; `choices` lists the values one may take, `ranges` bounds a
    numeric one, both ends inclusive, and `defaults` gives the value an unstated one takes —
    so a target written before a parameter existed keeps its meaning. A parameter with no
    default is the operator's to state. `support` lists every support the parameters can give
    the target; which one a target has is derived from its parameters by
    `kanso.forecast.targets`. `partial` says the quantity has a same-information proxy at the
    decision instant, and `additive` that its `through` value at `h` is the sum of its `day`
    values at `1..h` under the same parameters. Where those are one daily series' values, read
    from no decision instant, it is the naive library's one statement of which `through` targets
    sum a daily series (`kanso.forecast.targets.daily`); from a decision price the first is read
    from `P_t`, so the sum still holds and no daily series is summed.
    """

    id: CatalogueId
    description: NonEmpty
    params: dict[ParamName, QuantityParamType] = Field(default_factory=dict)
    choices: dict[ParamName, list[ParamValue]] = Field(default_factory=dict)
    ranges: dict[ParamName, tuple[RangeEnd, RangeEnd]] = Field(default_factory=dict)
    defaults: dict[ParamName, ParamValue] = Field(default_factory=dict)
    support: list[Support] = Field(min_length=1)
    partial: bool
    additive: bool
    impl: ImplPath

    @model_validator(mode="after")
    def _declared(self) -> QuantityItem:
        for name in ("choices", "ranges", "defaults"):
            unknown = sorted(set(getattr(self, name)) - set(self.params))
            if unknown:
                raise ValueError(f"{name}: {', '.join(unknown)} is not a declared param")
        if len(set(self.support)) != len(self.support):
            raise ValueError("support: repeats a support")
        if not self.impl.startswith(f"{TARGETS_MODULE}."):
            raise ValueError(
                f"impl: {self.impl} is outside {TARGETS_MODULE}, where every target's "
                "arithmetic lives"
            )
        if self.additive and "through" not in self.choices.get("span", []):
            raise ValueError(
                "additive: only a quantity whose span may be through sums its day values"
            )
        for name, kind in self.params.items():
            self._check_param(name, kind)
        return self

    def _check_param(self, name: str, kind: str) -> None:
        bounds: tuple[float, float] | None = None
        if name in self.ranges:
            if kind not in NUMERIC:
                raise ValueError(f"ranges.{name}: {name} is {kind}; only a numeric param has one")
            if name in self.choices:
                raise ValueError(f"ranges.{name}: {name} has choices, so it needs no range")
            low, high = (_number(end, kind, f"ranges.{name}") for end in self.ranges[name])
            if high < low:
                raise ValueError(f"ranges.{name}: {self.ranges[name][1]} is below its low end")
            bounds = (low, high)
        for value in self.choices.get(name, []):
            _value(value, kind, f"choices.{name}")
        if name in self.defaults:
            value = self.defaults[name]
            _value(value, kind, f"defaults.{name}")
            if name in self.choices and value not in self.choices[name]:
                raise ValueError(f"defaults.{name}: {value!r} is not one of its choices")
            if bounds and not bounds[0] <= _number(value, kind, f"defaults.{name}") <= bounds[1]:
                raise ValueError(
                    f"defaults.{name}: {value!r} is outside its range "
                    f"[{self.ranges[name][0]}, {self.ranges[name][1]}]"
                )


class NaiveItem(KansoModel):
    """One member of the naive library: what it forecasts, of which targets, and from what.

    `functionals` and `supports` are what it forecasts and of which targets; `quantities`, where
    stated, the only quantities it reads (a reflection reads a path). `reads` says what it reads
    at an origin: `history`, the target's realised values known at the decision instant;
    `partial`, today's same-information partial proxy; `scale`, `σ̂` and the realised variance it
    is built from. A member that reads the partial serves a target with none only where
    `partial_optional` says it then reads its history alone, and a `day_only` member only a
    target whose every outcome is one session's value of a daily series. `window` is how many of
    the latest known values it reads, where it reads a fixed number, and `params` its fixed
    parameters. Like a quantity it declares capabilities and never a decision: which member is
    the bar is the strongest-naive rule's, and its arithmetic lives in `kanso.forecast.naive`
    and nowhere else.
    """

    id: CatalogueId
    description: NonEmpty
    functionals: list[FunctionalKind] = Field(min_length=1)
    supports: list[Support] = Field(min_length=1)
    quantities: list[CatalogueId] = Field(default_factory=list)
    reads: list[NaiveInput] = Field(default_factory=list)
    partial_optional: bool = False
    day_only: bool = False
    window: int | None = Field(default=None, ge=1, strict=True)
    params: Params = Field(default_factory=dict)
    impl: ImplPath

    @model_validator(mode="after")
    def _declared(self) -> NaiveItem:
        from kanso.forecast.losses import admitted

        for name in ("functionals", "supports", "quantities", "reads"):
            values: list[str] = getattr(self, name)
            repeated = sorted({value for value in values if values.count(value) > 1})
            if repeated:
                raise ValueError(f"{name}: repeats {', '.join(repeated)}")
        for functional in self.functionals:
            if not any(admitted(functional, support) for support in self.supports):
                raise ValueError(
                    f"functionals: no loss scores a {functional} of a "
                    f"{' or '.join(self.supports)} target, so {self.id} would serve none"
                )
        for support in self.supports:
            if not any(admitted(functional, support) for functional in self.functionals):
                raise ValueError(
                    f"supports: no loss scores a {' or '.join(self.functionals)} of a {support} "
                    f"target, so {self.id} would serve none"
                )
        if self.partial_optional and "partial" not in self.reads:
            raise ValueError("partial_optional: only a member that reads the partial falls back")
        if (self.day_only or self.window is not None) and "history" not in self.reads:
            raise ValueError("day_only and window: only a member that reads the history has them")
        if not self.impl.startswith(f"{NAIVE_MODULE}."):
            raise ValueError(
                f"impl: {self.impl} is outside {NAIVE_MODULE}, where every naive forecaster's "
                "arithmetic lives"
            )
        return self


def _value(value: ParamValue, kind: str, field: str) -> None:
    """Refuse a value its parameter type does not admit."""
    if kind in NUMERIC:
        _number(value, kind, field)
    elif not isinstance(value, bool if kind == "bool" else str):
        raise ValueError(f"{field}: {value!r} is not a {kind}")


def _number(value: ParamValue | RangeEnd, kind: str, field: str) -> float:
    """A numeric value as a number comparable with its range: seconds for a duration."""
    if kind == "duration":
        if not (isinstance(value, str) and is_duration(value)):
            raise ValueError(f"{field}: {value!r} is not a duration")
        return parse_duration(value, field).total_seconds()
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field}: {value!r} is not a number")
    if kind == "int" and not isinstance(value, int):
        raise ValueError(f"{field}: {value!r} is not a whole number")
    return float(value)


Year = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class ForecastHorizon(KansoModel):
    """One horizon of a forecast card's digest (module docstring): its skill `S_h` and the error
    read off its own influences at the reference's ladder of lags; `naive`, the strongest member
    there, and `naive_loss`, its weighted loss `c_h` on the research window, the bar; and the
    calibration reading's `p` and relative gap at it (`kanso.criteria.calibration`), the gap
    `None` where it is not finite — a mean other than nought over outcomes whose scale is
    nought."""

    h: int = Field(ge=1, le=MAX_HORIZON, strict=True)
    skill: Finite
    skill_se: float = Field(ge=0, allow_inf_nan=False)
    naive: CatalogueId
    naive_loss: float = Field(gt=0, allow_inf_nan=False)
    calibration_p: float = Field(ge=0, le=1)
    calibration_gap: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class ForecastDigest(KansoModel):
    """What a forecast card's answers did (module docstring). `origins` is every origin the card
    answered, its warmup's among them, and `scored` the scored ones, the card's `n_forecasts`;
    `folds` each fold's skill in window order, and `years` each calendar year's, both the mean of
    the atoms `z` over the scored origins in them, whose mean over the folds is the skill."""

    kind: Literal["forecast"] = "forecast"
    loss: CatalogueId
    origins: int = Field(ge=0)
    scored: int = Field(ge=0)
    horizons: list[ForecastHorizon] = Field(min_length=1)
    folds: list[Finite] = Field(min_length=1)
    years: dict[Year, Finite] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _consistent(self) -> ForecastDigest:
        steps = [each.h for each in self.horizons]
        if any(later <= earlier for earlier, later in zip(steps, steps[1:], strict=False)):
            raise ValueError(f"horizons: {steps} are not strictly increasing")
        if self.scored > self.origins:
            raise ValueError(
                f"scored: {self.scored} scored origins among {self.origins} answered; every "
                "scored origin is answered"
            )
        if list(self.years) != sorted(self.years):
            raise ValueError("years: in calendar order")
        return self

    def cells(self) -> tuple[str, str]:
        """The `results.tsv` cells of `FORECAST_COLUMNS`: each horizon's skill and each
        horizon's calibration `p`, comma separated in horizon order."""
        return (
            ",".join(f"{each.skill:.4f}" for each in self.horizons),
            ",".join(f"{each.calibration_p:.4f}" for each in self.horizons),
        )
