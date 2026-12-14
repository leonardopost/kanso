"""The run record and the card: what research writes into the state store.

A run is one lane working one hypothesis against one pinned snapshot; a card is one
evaluated `strategy.py` inside it. Neither is a workspace file. `results.tsv` is rendered
from cards, and its row is defined here so that every renderer produces the same bytes.

A crashed card carries a zero metric by definition: nothing was measured, and letting a
crash report anything else would let a timeout beat a working strategy. A `redundant` card
is the opposite: it ran, it was measured, and what it measured was a book already judged
under the run's pins and, to within the hypothesis's noise floor, that book's own number,
so it carries its real number and may never be a keep.

A card's `tags` are the proposer's own account of what the change was, drawn from the
vocabulary `TAGS` fixes. The vocabulary is the package's rather than the model's because
the tags are read back as a coverage table keyed by them, and a table keyed by whatever
each answer happened to say would never have two rows in the same cell.

A card that ran carries a `digest`: what its trades did, beside the one number it is scored
on. The metric alone cannot say how it moved — a per-trade edge that rose because the worst
half of the clips were dropped and one that rose because every clip earned more read the
same, and a contribution that fell because the book traded less reads like one whose trades
got worse — and the proposer, the operator and `results.tsv` were each shown that number and
nothing else.

A card that ran also keeps what its metric was computed from: `measured_sha` names the blob
holding its objective and folds, the run it measured, the host and benchmark runs the
objective read beside it and the criteria version that scored it
(`kanso.research.records.Measurement`). The number is one reading of that run, and the run
is what any other reading needs — a prefix of the window, one week, one fold — so it is kept
rather than reconstructed by running the bytes again.

A forecast card acts by answering, not by trading: `n_forecasts` is the scored origins it
answered, its `digest` is a `ForecastDigest` (`kanso.schemas.forecast`), told from a trading
card's `CardDigest` by `kind` — a digest stored before kinds were kept states none and reads as
a trading card's, which is what every one of them is — and it carries no venue model, since a
forecast fills nothing. A card *acted* when it traded or answered a scored origin.
"""

from __future__ import annotations

from datetime import datetime
from math import isclose
from typing import Annotated, Any, Final, Literal, get_args

from pydantic import Discriminator, Field, StringConstraints, model_validator
from pydantic import Tag as Variant

from kanso.schemas.base import (
    CatalogueId,
    FreeForm,
    HypId,
    KansoModel,
    NonEmpty,
    Sha256,
)
from kanso.schemas.duration import Duration
from kanso.schemas.forecast import ForecastDigest
from kanso.schemas.venue import VenueModel

CardStatus = Literal["keep", "discard", "crash", "redundant", "runner_up"]

Tag = Literal[
    "signal_trend",
    "signal_mean_reversion",
    "signal_breakout",
    "signal_volatility",
    "signal_volume",
    "signal_relative",
    "horizon_shorter",
    "horizon_longer",
    "filter_regime",
    "filter_time",
    "filter_volatility",
    "filter_liquidity",
    "exit_stop",
    "exit_target",
    "exit_time",
    "exit_signal",
    "sizing_fixed",
    "sizing_volatility",
    "sizing_conviction",
    "parameter_only",
    "refactor",
    "input_own",
    "input_partial",
    "input_cross",
    "model_linear",
    "model_nonlinear",
    "model_combination",
    "fit_window",
    "calibration",
    "horizon_shape",
]
TAGS: Final[tuple[str, ...]] = get_args(Tag)
"""The vocabulary a proposal describes itself in: what the change reads (`signal_*`), how
long it holds (`horizon_*`), what it withholds on (`filter_*`), what closes it (`exit_*`),
how it sizes (`sizing_*`), and the two that say a change moved no structure. A forecaster's
change says what it reads (`input_*`: the target's own history, today's partial, another
instrument or signal), what model it fits (`model_*`), over how long (`fit_window`), whether
it calibrates on its own earlier answers (`calibration`) and how its answers vary across the
horizons (`horizon_shape`). A card may carry several; every card carries at least one."""

RunTag = Annotated[str, StringConstraints(pattern=r"^[0-9]{8}-[0-9]+$")]
"""`<yyyymmdd>-<n>`: the nth run started on that date."""

LaneName = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,16}$")]

DIGEST_COLUMNS: Final = (
    "trades_per_session",
    "hit_rate",
    "median_hold_s",
    "maker_share",
    "fill_ratio",
    "gross_bps_per_trade",
    "cost_bps_per_trade",
    "net_bps_per_trade",
    "net_bps_per_trade_se",
    "gross_bps_per_session",
    "cost_bps_per_session",
    "net_bps_per_session",
    "first_fill_s",
    "last_fill_s",
    "active_s",
)
"""The digest's numbers a `results.tsv` row carries after `desc`: appended rather than
inserted, so a reader that takes the first nine columns by position reads what it always
read — and when in its periods a card filled after the twelve that came before it, for the
same reason."""

FORECAST_COLUMNS: Final = ("skill_h", "calibration_p_h")
"""A forecast card's digest in a `results.tsv` row, after the trading digest's columns, which
it leaves empty: each horizon's skill and each horizon's calibration `p`, comma separated in
horizon order. Empty on a trading card's row, and appended for the reason those were."""

RESULTS_COLUMNS: Final = (
    "sha7",
    "metric",
    "metric_se",
    "n_trials",
    "n_trades",
    "wall_s",
    "peak_mem_gb",
    "status",
    "desc",
    *DIGEST_COLUMNS,
    *FORECAST_COLUMNS,
)
RESULTS_HEADER: Final = "\t".join(RESULTS_COLUMNS)

Bps = Annotated[float, Field(allow_inf_nan=False)]
Share = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Positive = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Commands(KansoModel):
    """How fast a sleeve sent its orders: what it sent of each kind, and how many it sent in
    the busiest 60 s of the data clock.

    Counted by `kanso.nautilus.rate.Tally` as the sleeve sends them, on both code paths: a
    submit per order, a modify per modify the engine sends, a cancel per order cancelled, each
    at the data-clock instant the sleeve sent it. A command is what the sleeve asks of the
    venue: an order the engine's emulator holds is counted when the strategy submits it, and
    its cancel when the strategy sends it, though the emulator sends the venue nothing while it
    holds the order and sends the order itself, uncounted, when it releases it. `peak_60s` is
    the most commands sent in the 60 s ending at any one of them, that one and every other sent
    at the same instant included, and `p99_60s` the 99th percentile of that count over every
    command, by nearest rank — so 99 in 100 of the sleeve's commands were sent in a minute
    holding no more than it. Both are zero for a sleeve that sent nothing.

    `refused_submits` and `refused_modifies` are what the sleeve dropped unsent under a stated
    `costs.orders_per_minute` because no token was available to them — the bucket holding
    fewer tokens than they cost, an entry's list one for each of its orders, all or none, or a
    cancel waiting for its tokens or an exit owed for want of a token waiting for one, which no
    entry or modify takes before it — the run
    going on past them: a submit per order of an entry — every order of an entry's list — and
    a modify, the order it would have moved staying as it was. They were never sent, so they
    are in none of the counts above and in no minute. Both are zero under no stated rate, and
    for a session or a card recorded before they were kept.
    """

    submits: int = Field(default=0, ge=0)
    modifies: int = Field(default=0, ge=0)
    cancels: int = Field(default=0, ge=0)
    peak_60s: int = Field(default=0, ge=0)
    p99_60s: int = Field(default=0, ge=0)
    refused_submits: int = Field(default=0, ge=0)
    refused_modifies: int = Field(default=0, ge=0)

    @property
    def sent(self) -> int:
        """Every command sent, of every kind; the refused ones were not."""
        return self.submits + self.modifies + self.cancels

    @model_validator(mode="after")
    def _consistent(self) -> Commands:
        if self.p99_60s > self.peak_60s:
            raise ValueError(
                f"p99_60s: {self.p99_60s} is above the peak {self.peak_60s}, and a percentile "
                "of the counts is never above the largest of them"
            )
        if self.peak_60s > self.sent:
            raise ValueError(
                f"peak_60s: {self.peak_60s} commands in 60 s, of {self.sent} sent in all"
            )
        if (self.p99_60s == 0) != (self.sent == 0):
            raise ValueError(
                "p99_60s: a sleeve that sent a command sent at least one in the 60 s ending "
                "at it, and one that sent none sent none in any"
            )
        return self


Segment = Literal["pre", "rth", "post", "overnight"]
"""A part of the New York session, as `kanso.nautilus.clock` names it."""

Instant = Annotated[int, Field(ge=0)]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class FlattenFill(KansoModel):
    """One fill of an order a sleeve sent while its week was stopped, whenever it landed.

    Only an order that closes goes in a stopped week (`KansoStrategy.period_stopped`), so
    these are the fills that took the sleeve flat after the hit: the harness's own flatten and
    any exit the strategy sent beside it, never the node's flatten at a stage window's end.
    `ts_ns` is the instant it filled and `price` the price it filled at. `price_ts_ns` is the
    instant that price was struck at, as the venue's record keeps it (`kanso.nautilus.struck`),
    which every run of a target loads, dated spread or none: the reference time of the name's
    last point the venue had applied when it filled — for a resting order, the bar it filled
    on, which the venue applies before the sleeve is handed it — or the fill's own instant for
    a name the venue had applied nothing of. `segment` is the part of the New York session the
    minute that price covers falls in (`kanso.nautilus.clock.session_of`), and `volume` the
    volume of the name's bar of the sleeve's own resolution stamped at that instant, read when
    the sleeve is handed it, `None` where it was handed no such bar: what the flatten's size is
    read against.
    """

    ts_ns: Instant
    instrument_id: NonEmpty
    side: Literal["BUY", "SELL"]
    qty: float = Field(gt=0, allow_inf_nan=False)
    price: Finite
    price_ts_ns: Instant
    segment: Segment
    volume: float | None = Field(default=None, ge=0, allow_inf_nan=False)


class PeriodStop(KansoModel):
    """One week a `period_target` stopped, as the harness stopped it.

    `opening_ns` is the week's opening, `anchor` the equity it was read against and
    `threshold` the P&L it stopped at (`KansoStrategy._target_turn`); `hit_ns` is the instant
    of the point it was reached at — its availability — `segment` the part of the New York
    session the minute that point covers falls in, read off its reference time as
    `KansoStrategy.session` reads it, so a bar published after its close names the minute it
    describes, and `equity` the `balance` there, so
    `equity - anchor` is at least `threshold`. `dropped` counts what the stopped week dropped
    unsent — each entry, each order of a list, each modify — until it was lifted, or until
    the run ended. `fills` are the fills of every order the sleeve sent while stopped
    (`FlattenFill`), `flat_equity` the `balance` after the last of them, and `carried` whether
    that fill landed at or after the next week's opening, so in a week whose anchor was struck
    before it. A stage window restarted inside a stopped week lists the week's stop again, as
    the window before struck it, with what it dropped under it itself; it restarts flat with
    nothing working, stopped from its first instant, so it fills nothing under it.
    """

    opening_ns: Instant
    anchor: Finite
    threshold: Finite
    hit_ns: Instant
    segment: Segment
    equity: Finite
    dropped: int = Field(default=0, ge=0)
    fills: list[FlattenFill] = Field(default_factory=list)
    flat_equity: float | None = Field(default=None, allow_inf_nan=False)
    carried: bool = False

    @model_validator(mode="after")
    def _as_stopped(self) -> PeriodStop:
        if self.hit_ns < self.opening_ns:
            raise ValueError(
                f"hit_ns: {self.hit_ns} is before the week's opening {self.opening_ns}"
            )
        if self.equity - self.anchor < self.threshold:
            raise ValueError(
                f"equity: {self.equity} less the anchor {self.anchor} is short of the "
                f"threshold {self.threshold}, so the week was not stopped there"
            )
        instants = [fill.ts_ns for fill in self.fills]
        if instants and (instants[0] < self.hit_ns or instants != sorted(instants)):
            raise ValueError("fills: a flatten fill lands after the hit, in time order")
        if (self.flat_equity is None) != (not self.fills):
            raise ValueError("flat_equity: the equity after the last flatten fill, and only then")
        if self.carried and not self.fills:
            raise ValueError("carried: a stop with no flatten fill carried none into a week")
        return self


class OpenPeriod(KansoModel):
    """The week of a `period_target` open at a run's last point: its opening, its anchor and
    threshold, the P&L it had made there — `balance` less the anchor, read after a stage
    node's own flatten, or on a window a halt ended, which nothing flattens, where the halt left
    the sleeve, what it holds never closed and marked at the last price it was handed — and
    whether the week itself was stopped. What a stage restart inside the week resumes from
    (`kanso.portfolio.records.target_seed`); on a window that resumed it, the anchor is the
    window's capital less what the week had made before it, so the P&L is the week's across
    both."""

    opening_ns: Instant
    anchor: Finite
    threshold: Finite
    pnl: Finite
    stopped: bool


class PeriodStops(KansoModel):
    """What a `period_target` did over one run: every week it traded in, every stop it made,
    and the week open at its last point.

    `openings` is the opening of each New York week the run was handed a point in after its
    warmup, and on a stage restart of the week it resumes trading in, which is open from its
    first instant whether or not a point of it follows, in order
    (`kanso.nautilus.clock.week_opening`), so `periods` counts the target's weeks and never the
    return periods; `stops` is every week it stopped, in order, and
    `stopped` how many weeks that is. `last` is `None` for a run handed no point after its
    warmup that resumed no week. A stage window that resumed a week and was handed no point of
    its own — its names quiet while a stage-mate's printed — records that week all the same: in
    `openings`, as `last`, and with the stop it resumed under. A run of a hypothesis that
    declares no `period_target` records none of this at all.
    """

    openings: list[Instant] = Field(default_factory=list)
    stops: list[PeriodStop] = Field(default_factory=list)
    last: OpenPeriod | None = None

    @property
    def periods(self) -> int:
        """How many of the target's weeks the run traded in."""
        return len(self.openings)

    @property
    def stopped(self) -> int:
        """How many of those weeks the target stopped."""
        return len({stop.opening_ns for stop in self.stops})

    def between(self, opens: int, closes: int, *, starts: bool, ends: bool) -> PeriodStops:
        """The weeks that opened in the half-open span `[opens, closes)` and their stops, and
        the week open at the run's last point when the span `ends` the run and holds it.

        A span that `starts` the run also holds every week that opened before it: a window
        that opens inside a week trades in a week opened before its first instant, and that
        week is the first span's, so the spans of a run hold every one of its weeks."""

        def held(opening_ns: int) -> bool:
            return (starts or opens <= opening_ns) and opening_ns < closes

        last = self.last
        return PeriodStops(
            openings=[at for at in self.openings if held(at)],
            stops=[stop for stop in self.stops if held(stop.opening_ns)],
            last=last if ends and last is not None and held(last.opening_ns) else None,
        )

    @model_validator(mode="after")
    def _of_its_weeks(self) -> PeriodStops:
        if any(b <= a for a, b in zip(self.openings, self.openings[1:], strict=False)):
            raise ValueError("openings: the weeks are not strictly increasing")
        weeks = set(self.openings)
        stopped = [stop.opening_ns for stop in self.stops]
        if any(at not in weeks for at in stopped) or stopped != sorted(stopped):
            raise ValueError("stops: each stop is of a week the run traded in, in order")
        last = self.last
        if last is not None and (not self.openings or last.opening_ns != self.openings[-1]):
            raise ValueError("last: the week open at the last point is the last week traded in")
        if last is not None and last.stopped and last.opening_ns not in stopped:
            raise ValueError("last: a week read as stopped holds a stop")
        return self


class CardDigest(KansoModel):
    """What a card's trades did: how often it traded, how it filled, when in its return
    periods it filled, and what each trade and each session earned before and after costs.

    Computed by `kanso.criteria.digest` from the run the card measured — its fills, its
    closed trades, its return series — the orders it submitted and the first point it was
    handed in each return period, once, in the lane, and recorded with the card. Per trade
    is in basis points of the position opened, over the closed trades with a notional, as
    the per-trade objective reads them; per session is in basis points of the capital, over
    the UTC days the run struck a period end in. Gross is
    before fill costs and net after, so gross less cost is net in both; funding, which is a
    payment on what was held and not a fill cost, stays in gross. A number that has nothing
    to be read off — a rate with no trade, a share with no fill, the error of an edge whose
    trades closed in fewer than two periods, which an error read period by period reads as
    zero whatever they did — is `None`, never zero.

    `commands` is how fast the card's strategy sent its orders (`Commands`), read off the run
    beside its fills, with what a stated order rate dropped unsent; `None` for a card recorded
    before cards kept it. It is not among the `results.tsv` columns.
    """

    kind: Literal["trades"] = "trades"
    sessions: int = Field(ge=0)
    fills: int = Field(ge=0)
    trades_per_session: Positive | None = None
    hit_rate: Share | None = None
    median_hold_s: Positive | None = None
    maker_share: Share | None = None
    fill_ratio: Positive | None = None
    period: Duration | None = None
    filled_periods: int | None = Field(default=None, ge=0)
    """How many of the run's return periods it filled in — each `period` long, cut from the
    window's first midnight (`kanso.criteria.digest`) — and over them the lower median of the
    seconds from a period's first point to its first fill (`first_fill_s`) and to its last
    (`last_fill_s`), and from its first fill to its last (`active_s`), which are `None` when
    no period was filled in. All five are `None` on a digest recorded before they were kept,
    and on one of a run whose first points nothing noted."""
    first_fill_s: Positive | None = None
    last_fill_s: Positive | None = None
    active_s: Positive | None = None
    gross_bps_per_trade: Bps | None = None
    cost_bps_per_trade: Bps | None = None
    net_bps_per_trade: Bps | None = None
    net_bps_per_trade_se: Positive | None = None
    gross_bps_per_session: Bps | None = None
    cost_bps_per_session: Bps | None = None
    net_bps_per_session: Bps | None = None
    commands: Commands | None = None

    @model_validator(mode="after")
    def _consistent(self) -> CardDigest:
        per_trade = (
            self.hit_rate,
            self.median_hold_s,
            self.gross_bps_per_trade,
            self.cost_bps_per_trade,
            self.net_bps_per_trade,
        )
        if len({value is None for value in per_trade}) != 1:
            raise ValueError(
                "net_bps_per_trade: the per-trade numbers are read off the same closed trades, "
                "so they are all stated or all absent"
            )
        if self.net_bps_per_trade is None and self.net_bps_per_trade_se is not None:
            raise ValueError("net_bps_per_trade_se: an error is an edge's, and none is stated")
        per_session = (
            self.trades_per_session,
            self.gross_bps_per_session,
            self.cost_bps_per_session,
            self.net_bps_per_session,
        )
        if any((value is None) != (self.sessions == 0) for value in per_session):
            raise ValueError(
                "net_bps_per_session: the per-session numbers are stated exactly when the run "
                "measured a session"
            )
        if self.fills == 0 and self.maker_share is not None:
            raise ValueError("maker_share: a run with no fill made no share of them as a maker")
        for gross, cost, net in (
            (self.gross_bps_per_trade, self.cost_bps_per_trade, self.net_bps_per_trade),
            (self.gross_bps_per_session, self.cost_bps_per_session, self.net_bps_per_session),
        ):
            if gross is not None and cost is not None and net is not None:
                scale = max(1.0, abs(gross), abs(cost), abs(net))
                if not isclose(gross - cost, net, rel_tol=0.0, abs_tol=1e-9 * scale):
                    raise ValueError(f"gross: {gross} less the cost {cost} is not the net {net}")
        return self._timed()

    def _timed(self) -> CardDigest:
        """When in its periods the run filled is read off the periods it filled in: stated
        with their count and their length or not at all, a period for each fill at most, the
        offsets exactly when one was filled in, and a period's last fill neither before its
        first nor nearer its first point than the span from its first fill — which their lower
        medians inherit, since each is the same middle of a list that is no smaller element by
        element."""
        if (self.period is None) != (self.filled_periods is None):
            raise ValueError(
                "period: the periods a run filled in are counted and their length is stated, "
                "both or neither"
            )
        timing = (self.first_fill_s, self.last_fill_s, self.active_s)
        if self.filled_periods is None:
            if any(value is not None for value in timing):
                raise ValueError(
                    "filled_periods: when a run filled is read off the periods it filled in, so "
                    "it is stated with their count or not at all"
                )
            return self
        if (self.filled_periods == 0) != (self.fills == 0) or self.filled_periods > self.fills:
            raise ValueError(
                f"filled_periods: {self.filled_periods} period(s) filled in by {self.fills} "
                "fill(s); every fill lies in one period, and a period is filled in by a fill"
            )
        if any((value is None) != (self.filled_periods == 0) for value in timing):
            raise ValueError(
                "first_fill_s: the offsets are stated together, exactly when a period was filled in"
            )
        first, last, active = timing
        if first is None or last is None or active is None:
            return self
        if last < first:
            raise ValueError(
                f"last_fill_s: {last} is before the first fill's offset {first}, and a period's "
                "last fill is at or after its first"
            )
        if active > last:
            raise ValueError(
                f"active_s: {active} is longer than the last fill's offset {last}, and a "
                "period's fills span no more than its first point to its last fill"
            )
        return self

    def cells(self) -> tuple[str, ...]:
        """The `results.tsv` cells of `DIGEST_COLUMNS`, an absent number an empty cell."""
        return tuple(_cell(getattr(self, name)) for name in DIGEST_COLUMNS)


def _cell(value: float | None) -> str:
    return "" if value is None else f"{value:.4f}"


def _kind(value: Any) -> str:
    """Which digest a stored or built one is: its `kind`, a missing one read as a trading
    card's, since every digest stored before kinds were kept is one."""
    found = value.get("kind") if isinstance(value, dict) else getattr(value, "kind", None)
    return "trades" if found is None else str(found)


Digest = Annotated[
    Annotated[CardDigest, Variant("trades")] | Annotated[ForecastDigest, Variant("forecast")],
    Discriminator(_kind),
]
"""A card's digest: what its trades did, or what its answers did."""


class GateResult(KansoModel):
    """One gate's verdict. A gate lacking its context passes and says why it was skipped."""

    id: CatalogueId
    passed: bool = Field(alias="pass")
    evidence: FreeForm = Field(default_factory=dict)
    skipped: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _skipped_passes(self) -> GateResult:
        if self.skipped is not None and not self.passed:
            raise ValueError("pass: a skipped gate passes, since it judged nothing")
        return self


class RunRecord(KansoModel):
    """One run of one hypothesis in one lane, against one pinned snapshot."""

    run_id: NonEmpty
    hyp_id: HypId
    tag: RunTag
    lane: LaneName
    dir: NonEmpty
    base_sha: Sha256
    hypothesis_sha: Sha256
    program_sha: Sha256
    snapshot_id: NonEmpty
    criteria_version: NonEmpty
    host_version: int | None = Field(default=None, ge=1)
    card_budget_s: float = Field(gt=0)
    baseline_wall_s: float = Field(ge=0)
    baseline_peak_mem_gb: float = Field(ge=0)
    budget_sha: Sha256 | None = None
    """The card `card_budget_s` was struck from: the run's first card that acted — traded, or
    answered a forecast's scored origins — the baseline, when it did. `None` while no card of
    the run has acted, and the budget is the baseline's."""
    best_sha: Sha256 | None = None
    best_metric: float | None = None
    started_at: datetime
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def _consistent(self) -> RunRecord:
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError(f"ended_at: {self.ended_at} is before started_at {self.started_at}")
        if (self.best_sha is None) != (self.best_metric is None):
            raise ValueError("best_metric: is set exactly when best_sha is")
        return self


class Card(KansoModel):
    """One evaluated `strategy.py`: the trial that `n_trials` counts."""

    run_id: NonEmpty
    lane: LaneName
    strategy_sha: Sha256
    metric: float
    metric_se: float = Field(ge=0)
    n_trials: int = Field(ge=1)
    n_trades: int = Field(ge=0)
    n_forecasts: int = Field(default=0, ge=0)
    """The scored origins a forecast card answered; 0 on a trading card, and on any card
    recorded before cards counted them."""
    wall_s: float = Field(ge=0)
    peak_mem_gb: float = Field(ge=0)
    status: CardStatus
    desc: str = Field(max_length=120)
    aligned: bool = True
    tags: list[Tag] = Field(default_factory=list)
    gate_results: list[GateResult] = Field(default_factory=list)
    crash_tail: str | None = None
    venue_model: VenueModel | None = None
    """The venue model the card's fills were charged under; `None` on a forecast card, which
    fills nothing, and on no card that traded."""
    created_at: datetime
    digest: Digest | None = None
    """What the card's trades or answers did; `None` for a card that never ran to a result — a
    crash, one refused before or during its run — and for one recorded before cards kept it."""
    measured_sha: Sha256 | None = None
    """The blob holding what the card's metric was computed from — its objective and folds,
    its run, the host and benchmark runs the objective read, and the criteria version that
    scored it, under which the objective on them returns `metric` and `metric_se` exactly;
    `None` for a card that never ran to a result — a crash, one refused before or during its
    backtest — and for one recorded before cards kept it."""

    @property
    def sha7(self) -> str:
        """The seven-character prefix a certificate file and a results row carry."""
        return self.strategy_sha[:7]

    def row(self) -> str:
        """The `results.tsv` line for this card."""
        traded = self.digest if isinstance(self.digest, CardDigest) else None
        answered = self.digest if isinstance(self.digest, ForecastDigest) else None
        digest = ("",) * len(DIGEST_COLUMNS) if traded is None else traded.cells()
        forecast = ("",) * len(FORECAST_COLUMNS) if answered is None else answered.cells()
        return "\t".join(
            (
                self.sha7,
                f"{self.metric:.6f}",
                f"{self.metric_se:.6f}",
                str(self.n_trials),
                str(self.n_trades),
                f"{self.wall_s:.3f}",
                f"{self.peak_mem_gb:.3f}",
                self.status,
                self.desc,
                *digest,
                *forecast,
            )
        )

    @model_validator(mode="after")
    def _consistent(self) -> Card:
        if any(c in self.desc for c in "\t\r\n"):
            raise ValueError("desc: a results row is tab separated, so no tabs or newlines")
        if self.status == "crash":
            if self.metric != 0:
                raise ValueError("metric: a crashed card measured nothing and reports 0")
            if self.digest is not None:
                raise ValueError("digest: a crashed card measured nothing and digests nothing")
            if self.measured_sha is not None:
                raise ValueError("measured_sha: a crashed card measured nothing and keeps nothing")
        elif self.crash_tail is not None:
            raise ValueError(f"crash_tail: only a crashed card carries one, not a {self.status}")
        forecast = self.n_forecasts > 0 or isinstance(self.digest, ForecastDigest)
        if forecast and (self.venue_model is not None or self.n_trades > 0):
            raise ValueError(
                "n_forecasts: a forecast card answers and never trades, so it holds no trade "
                "and no venue model"
            )
        if self.venue_model is None and (self.n_trades > 0 or isinstance(self.digest, CardDigest)):
            raise ValueError("venue_model: a card that traded was charged under one")
        if isinstance(self.digest, ForecastDigest) and self.digest.scored != self.n_forecasts:
            raise ValueError(
                f"n_forecasts: {self.n_forecasts} is not the {self.digest.scored} scored origins "
                "its digest answered"
            )
        return self
