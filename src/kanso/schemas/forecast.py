"""The `forecast:` block a forecast hypothesis declares, and the entries of the quantity catalogue.

A forecast hypothesis states *what* is forecast, never how:

* `target` — one quantity of the package's catalogue (`kanso/forecast/library/quantities/`) on
  one instrument, with the parameters the catalogue entry declares;
* `functional` — what the forecast reports of the target's law: its `mean`, its τ-quantile
  written `{quantile: τ}`, or the `probability` of a binary event;
* `horizons` — the sessions ahead it forecasts, `h` meaning session `t+h` from origin `t`;
* `decision` — how long `before_close` the scheduled close each origin's decision instant is,
  a lead off the calendar and never an instant read off the data;
* `panel` — what the forecaster may read: `instruments` on a slot of `grid`, those of them in
  `extended` with their bars outside the target's regular sessions too, `daily` instruments read
  as daily bars, and `signals`, declared custom types;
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
* an instrument in `extended` is one the panel reads on its slot grid, since its bars outside
  the sessions come of the same read;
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

`ForecastReport` is what a forecast's certificate says its certification window showed, beside
the verdict of the plan's gates: the skill and its error there and on research, each fold's and
each horizon's, the hold-out test as its gate recorded it, how often the suite measured that test
passing noise at that level, what skill it could detect, and the table of the forecast family
the hypothesis declares. Nothing in it judged: what judged is the certificate's gates. It holds
one number per fold, horizon, naive member, ladder entry and family member, and none per origin,
so nothing a forecaster could be fitted to leaves the certification window.

`IssuedForecast` is one forecast of the sessions ahead as it was given and recorded
(`kanso.forecast.live`): what answered, from which origin, its number at each horizon beside the
naive's, whether it was certified then and every reason it was not, what was withheld from it and
what it lacked, and what it was computed on. Its numbers sit under `certified` or under
`unproven` and the other is `None`, so a reader who asks for a certified number of a forecaster
that is not certified is handed none. It is never rewritten: a certificate since leaves the label
a forecast was given under.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Final, Literal

from pydantic import (
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    model_serializer,
    model_validator,
)

from kanso.schemas.base import (
    CatalogueId,
    HypId,
    ImplPath,
    KansoModel,
    NonEmpty,
    Params,
    ParamValue,
    RemedyError,
    Sha256,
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
    """What the forecaster may read: instruments on a slot grid, the bars some of them print
    outside the target's regular sessions, daily bars and signals."""

    grid: Duration
    instruments: list[NonEmpty] = Field(min_length=1)
    extended: list[NonEmpty] = Field(default_factory=list)
    daily: list[NonEmpty] = Field(default_factory=list)
    signals: list[CatalogueId] = Field(default_factory=list)

    @model_validator(mode="after")
    def _slots_and_names(self) -> PanelSpec:
        if parse_duration(self.grid, "grid").total_seconds() <= 0:
            raise ValueError(f"grid: {self.grid} is no slot; a slot spans more than zero")
        for name in ("instruments", "extended", "daily", "signals"):
            values: list[str] = getattr(self, name)
            repeated = sorted({value for value in values if values.count(value) > 1})
            if repeated:
                raise ValueError(f"{name}: repeats {', '.join(repeated)}")
        unread = ", ".join(name for name in self.extended if name not in self.instruments)
        if unread:
            raise RemedyError(
                f"extended: {unread} is not among panel.instruments, whose bars outside regular "
                "hours it names",
                remedy=f"add {unread} to forecast.panel.instruments",
            )
        return self

    @model_serializer(mode="wrap")
    def _unstated_extended_unwritten(
        self, handler: SerializerFunctionWrapHandler
    ) -> dict[str, Any]:
        """The model as it dumps, without `extended` where it names nothing: a pinned block, a
        run's inputs and what a card was measured under all digest this dump, so none of them
        moves for a file that does not state the key."""
        dumped: dict[str, Any] = handler(self)
        if not self.extended:
            dumped.pop("extended", None)
        return dumped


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
NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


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


class HoldoutHorizon(KansoModel):
    """One horizon of a forecast's certification window: its skill and the error read off its own
    influences; `naive`, the strongest member chosen on that window, and `naive_loss`, its loss
    there, which the skill is over; `losses`, every member the library offers the target and its
    loss there, `None` where it is not eligible; `events`, how many of the rarer outcome a
    quantile or a probability met, `None` for a mean; and the calibration reading's `p` and
    relative gap, which judge nothing here — both `None` where too few events left it skipped,
    and the gap `None` where it is not finite."""

    h: int = Field(ge=1, le=MAX_HORIZON, strict=True)
    skill: Finite
    skill_se: NonNegative
    naive: CatalogueId
    naive_loss: float = Field(gt=0, allow_inf_nan=False)
    losses: dict[CatalogueId, Finite | None]
    events: int | None = Field(default=None, ge=0)
    calibration_p: Probability | None = None
    calibration_gap: NonNegative | None = None


class HoldoutWorst(KansoModel):
    """Which entry of the hold-out test's ladder gave its p: a Newey–West lag or a bootstrap
    block, and how long. A lag is nought where the window scored fewer than four origins."""

    kind: Literal["lag", "block"]
    length: int = Field(ge=0)


class HoldoutEntry(HoldoutWorst):
    """One entry of the hold-out test's ladder: the variance ratio it was widened by and its
    own p."""

    factor: NonNegative
    p: Probability


class HoldoutTest(KansoModel):
    """The hold-out test as its gate recorded it (`kanso.criteria.gates.forecast`), copied and
    never computed again: the p that judged, the plan's `max_p`, the family's size and the level
    they come to; the smallest p the test can read; the error the test read, off another
    influence than `ForecastReport.skill_se`, so the two differ; the ladder's lags and blocks,
    the seed its blocks were drawn under, its worst entry and every entry."""

    p: Probability
    max_p: Probability
    family_size: int = Field(ge=1)
    level: Probability
    min_attainable_p: Probability
    standard_error: NonNegative
    lags: list[int]
    blocks: list[int]
    seed: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
    worst: HoldoutWorst
    entries: list[HoldoutEntry] = Field(min_length=1)


class HoldoutSize(KansoModel):
    """How often the suite measured the hold-out test passing a forecaster no better than its
    naive: `passed` of `windows` windows at `level`, the smallest level measured that is at or
    above the one judged, so the share is a ceiling on the one judged's. `inside` says whether
    this certification's loss, origins and horizons are among those the suite builds; where it is
    false the share was measured on other windows than this one."""

    level: Probability
    passed: int = Field(ge=0)
    windows: int = Field(ge=1)
    inside: bool


class HoldoutPower(KansoModel):
    """What a forecast's certification window could resolve, from research's error scaled by the
    weights of the two windows' scored origins: the error it is expected to carry, the true skill
    a one-sided five-percent test detects four times in five, and the true skill the hold-out
    test detects as often at most at the level it judged."""

    standard_error: NonNegative
    resolves: NonNegative
    holdout_resolves: NonNegative


class FamilyMember(KansoModel):
    """One registered forecast of a family: the newest of its certificates that judged the
    hold-out test on a window sharing a day with this one — its subject, the p it read and that p
    Holm-adjusted over the family's declared size — and how many such certificates it has. The
    three are `None` for a member with none."""

    hyp_id: HypId
    sha7: str | None = None
    looks: int = Field(ge=0)
    p: Probability | None = None
    holm_p: Probability | None = None


class ForecastFamily(KansoModel):
    """The forecast family a certified hypothesis declares, as it stood when the certificate was
    written: its declared size, which divided the level judged, and its registered members, the
    certified one first. Descriptive: the adjusted p's judged nothing."""

    id: HypId
    size: int = Field(ge=1)
    members: list[FamilyMember] = Field(min_length=1)

    @model_validator(mode="after")
    def _members_once(self) -> ForecastFamily:
        ids = [each.hyp_id for each in self.members]
        if len(set(ids)) != len(ids):
            raise ValueError("members: names a hypothesis twice")
        return self


class ForecastReport(KansoModel):
    """What a forecast's certification window showed (module docstring).

    `origins` and `research_origins` count the two windows' scored origins. `skill` and
    `skill_se` are the certificate's objective, `research_skill` and `research_se` the card's,
    and `folds` each fold's skill on the certification window. `power` is `None` where the
    research error is nought, which states no dispersion, and `family` where the hypothesis
    declares none. `panel_sha` and `reference_sha` address the certification panel and its
    reference, neither of which is stored, so a run made again can be checked against them;
    `builder` is the panel builder's version, and `numpy`, `python` and `platform` what the
    answers were computed and scored on.
    """

    window_start: date
    window_end: date
    loss: CatalogueId
    tau: Finite | None = None
    origins: int = Field(ge=1)
    research_origins: int = Field(ge=1)
    skill: Finite
    skill_se: NonNegative
    research_skill: Finite
    research_se: NonNegative
    folds: list[Finite] = Field(min_length=1)
    horizons: list[HoldoutHorizon] = Field(min_length=1)
    test: HoldoutTest
    size: HoldoutSize
    power: HoldoutPower | None = None
    family: ForecastFamily | None = None
    panel_sha: Sha256
    reference_sha: Sha256
    builder: int = Field(ge=1)
    numpy: NonEmpty
    python: NonEmpty
    platform: NonEmpty

    @model_validator(mode="after")
    def _consistent(self) -> ForecastReport:
        if self.window_end < self.window_start:
            raise ValueError(f"window_end: {self.window_end} is before {self.window_start}")
        steps = [each.h for each in self.horizons]
        if any(later <= earlier for earlier, later in zip(steps, steps[1:], strict=False)):
            raise ValueError(f"horizons: {steps} are not strictly increasing")
        rungs = [("lag", lag) for lag in self.test.lags]
        rungs += [("block", block) for block in self.test.blocks]
        if [(entry.kind, entry.length) for entry in self.test.entries] != rungs:
            raise ValueError("test.entries: are not one per lag and then one per block, in order")
        return self


class IssuedHorizon(KansoModel):
    """One horizon of a forecast given: the session it is of, the `h`-th after the origin on the
    calendar as it stood when it was given, which is the session a card's horizon `h` counts, with
    its scheduled open and close; the forecast; and the strongest naive of the card's reference
    there with its own, `None` where it has none at that origin."""

    h: int = Field(ge=1, le=MAX_HORIZON, strict=True)
    session: date
    opens_at: datetime
    closes_at: datetime
    value: Finite
    naive: CatalogueId
    naive_value: Finite | None = None


class IssuedInput(KansoModel):
    """How old one input was: `published_at`, when its newest point the forecaster could read
    became public, `None` where it had none; `sessions`, how many sessions before the origin that
    was; and `scored_on`, the most it was at any scored research origin, `None` where none had
    read a point of it."""

    name: NonEmpty
    published_at: datetime | None = None
    sessions: int | None = Field(default=None, ge=0)
    scored_on: int | None = Field(default=None, ge=0)


class IssuedSeal(KansoModel):
    """The certification window withheld from the forecaster: the `sessions` in it that stood as
    sessions without data, and the sessions `since` it, the origin included."""

    start: date
    end: date
    sessions: int = Field(ge=1)
    since: int = Field(ge=1)


class IssuedCertificate(KansoModel):
    """The newest certificate of the bytes when the forecast was given, and no number of it."""

    verdict: Literal["pass", "fail"]
    created_at: datetime
    plan_version: int = Field(ge=1)
    nautilus_version: NonEmpty


class IssuedForecast(KansoModel):
    """One forecast of the sessions ahead, as it was given (module docstring).

    `strategy_sha` is the bytes, `hypothesis_sha` the file their card was run under, which states
    the target, the functional, the horizons and the loss, and `snapshot_id` the card's, which
    its seed is struck from. `issued_at` is when it was first given, and `decided_at` the
    origin's decision instant. `why` holds every reason it is not certified and is empty exactly
    when it is. `missing` and `cut_short` are the sessions after the research window the target
    is not held on, or not to the close, the sealed ones left out. `panel_sha` addresses
    everything the forecaster could be handed.
    """

    strategy_sha: Sha256
    hypothesis_sha: Sha256
    snapshot_id: NonEmpty
    issued_at: datetime
    origin: date
    decided_at: datetime
    certified: list[IssuedHorizon] | None = None
    unproven: list[IssuedHorizon] | None = None
    why: list[NonEmpty] = Field(default_factory=list)
    certificate: IssuedCertificate | None = None
    sealed: IssuedSeal | None = None
    missing: list[date] = Field(default_factory=list)
    cut_short: list[date] = Field(default_factory=list)
    inputs: list[IssuedInput] = Field(default_factory=list)
    panel_sha: Sha256
    nautilus_version: NonEmpty
    numpy: NonEmpty
    python: NonEmpty
    platform: NonEmpty

    @property
    def horizons(self) -> list[IssuedHorizon]:
        """Its horizons, under whichever label they were given."""
        return self.certified or self.unproven or []

    @model_validator(mode="after")
    def _labelled(self) -> IssuedForecast:
        if (self.certified is None) == (self.unproven is None):
            raise ValueError("certified, unproven: the numbers sit under one of them, not both")
        steps = [each.h for each in self.horizons]
        if not steps or any(b <= a for a, b in zip(steps, steps[1:], strict=False)):
            raise ValueError(f"horizons: {steps} are not one or more, strictly increasing")
        if self.unproven is not None:
            if not self.why:
                raise ValueError("why: a forecast under unproven says what keeps it there")
            return self
        if self.why:
            raise ValueError(f"why: a certified forecast has no reason not to be: {self.why}")
        if self.sealed is not None:
            raise ValueError("sealed: nothing is withheld from a certified forecaster")
        if self.certificate is None or self.certificate.verdict != "pass":
            raise ValueError("certificate: a certified forecast names the pass it rests on")
        return self
