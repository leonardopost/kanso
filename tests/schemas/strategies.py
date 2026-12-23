"""Hypothesis strategies building valid instances of every workspace model."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from math import floor, sqrt

import numpy as np
from hypothesis import strategies as st

from kanso.criteria.run import (
    Adjustment,
    CardRun,
    Fill,
    ForecastRun,
    FundingPayment,
    Held,
    Sized,
    Trade,
    midnight_ns,
)
from kanso.forecast.naive import NAIVE_HISTORY
from kanso.research.records import Measurement
from kanso.schemas import (
    TAGS,
    Applies,
    AttachedRef,
    Benchmark,
    Book,
    Card,
    CardDigest,
    Certificate,
    CertificationPlan,
    Commands,
    ConstraintRef,
    ConstructItem,
    ConstructRef,
    Costs,
    CostsOverride,
    CriteriaItem,
    DataAvailability,
    DateWindow,
    Depth,
    Detected,
    Envelope,
    EvaluatedGate,
    ExcludedGate,
    Expectation,
    FlattenFill,
    GateResult,
    Holdout,
    Hypothesis,
    InstrumentEntry,
    InstrumentsFile,
    IssuedCertificate,
    IssuedForecast,
    IssuedHorizon,
    IssuedInput,
    IssuedSeal,
    ModelsFile,
    ModelSpec,
    NetPerTrade,
    ObjectiveParams,
    ObjectiveRef,
    ObjectiveResult,
    OpenPeriod,
    Origins,
    PeriodStop,
    PeriodStops,
    PeriodTarget,
    Pins,
    PlanInputs,
    PlannedGate,
    Portfolio,
    Power,
    PriorTrials,
    Resolved,
    RiskLimits,
    Routing,
    RoutingEntry,
    RunRecord,
    Sizing,
    SleeveRef,
    Span,
    StrategyFile,
    StrategyVersion,
    VenueModel,
    VenueOverride,
    Warmup,
    Windows,
    embargo_days,
    parse_duration,
    render_duration,
)
from kanso.schemas.forecast import (
    MAX_HORIZON,
    NUMERIC,
    Decision,
    Family,
    FamilyMember,
    ForecastDigest,
    ForecastFamily,
    ForecastHorizon,
    ForecastReport,
    ForecastSpec,
    HoldoutEntry,
    HoldoutHorizon,
    HoldoutPower,
    HoldoutSize,
    HoldoutTest,
    HoldoutWorst,
    NaiveItem,
    PanelSpec,
    Quantile,
    QuantityItem,
    TargetRef,
)
from kanso.schemas.hypothesis import WEEKDAYS
from kanso.schemas.screen import (
    CatchUp,
    CatchUpStats,
    Cell,
    Clock,
    Comparison,
    Condition,
    ConditionStats,
    ConditionTest,
    Derived,
    FixedHold,
    HoldStats,
    Hours,
    LeadLag,
    Leg,
    Response,
    Screen,
    ScreenResult,
    ScreenVerdict,
    SeriesRead,
    Signal,
    Spread,
    Summary,
    Trigger,
    TurnOfMonth,
    disjoint,
    p_floor,
)

SAFE_TEXT = st.text(
    alphabet=st.characters(min_codepoint=32, max_codepoint=126), min_size=1, max_size=40
)
IDENTIFIERS = st.from_regex(r"\A[a-z][a-z0-9_]{1,12}\Z")
HYP_IDS = st.from_regex(r"\A[a-z0-9_]{3,40}\Z")
CATALOGUE_IDS = st.from_regex(r"\A[a-z][a-z0-9_]{1,20}\Z")
SHAS = st.text(alphabet="0123456789abcdef", min_size=64, max_size=64)
FINITE = st.floats(allow_nan=False, allow_infinity=False, min_value=-1e6, max_value=1e6)
POSITIVE = st.floats(
    allow_nan=False, allow_infinity=False, min_value=0.01, max_value=1e6, allow_subnormal=False
)
NON_NEGATIVE = st.floats(
    allow_nan=False, allow_infinity=False, min_value=0, max_value=1e6, allow_subnormal=False
)
PARAM_VALUES = st.one_of(st.booleans(), st.integers(-1000, 1000), FINITE, SAFE_TEXT)
PARAMS = st.dictionaries(IDENTIFIERS, PARAM_VALUES, max_size=4)
FREE_FORM = st.dictionaries(IDENTIFIERS, PARAM_VALUES, max_size=4)
TIMESTAMPS = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2030, 1, 1), timezones=st.just(UTC)
)
VENUE_CODES = st.from_regex(r"\A[A-Z]{3,4}\Z")
CURRENCIES = st.one_of(st.from_regex(r"\A[A-Z][A-Z0-9]{1,7}\Z"), st.just("USDT"))
"""Any code the schema admits — a fiat code, a crypto code such as USDT — not only the
ones the engine registers, because the schema does not ask the engine."""
VERSION_STRINGS = st.from_regex(r"\A[0-9]{1,2}\.[0-9]{1,3}\.[0-9]{1,3}\Z")


@st.composite
def durations(draw: st.DrawFn, max_units: int = 99) -> str:
    return f"{draw(st.integers(1, max_units))}{draw(st.sampled_from('smhdw'))}"


@st.composite
def costs(draw: st.DrawFn) -> Costs:
    spread = draw(st.sampled_from(["quotes", "fixed_bps"]))
    per_cancel = draw(st.none() | st.integers(1, 4))
    return Costs(
        commission_bps=draw(NON_NEGATIVE),
        slippage_bps=draw(NON_NEGATIVE),
        slippage_ticks=draw(st.floats(min_value=0, max_value=5)),
        spread=spread,
        fixed_bps=draw(NON_NEGATIVE) if spread == "fixed_bps" else None,
        maker_bps=draw(st.none() | st.floats(min_value=-5, max_value=5, allow_nan=False)),
        maker_per_share=draw(st.none() | st.floats(min_value=-0.01, max_value=0.02)),
        sell_fee_bps=draw(NON_NEGATIVE),
        sell_fee_per_share=draw(NON_NEGATIVE),
        limit_fill=draw(
            st.sampled_from(["touch", "through", "print_through", "print_through_whole"])
        ),
        # never below what a cancel spends, which the model refuses
        orders_per_minute=draw(st.none() | st.integers(per_cancel or 1, 100_000)),
        requests_per_cancel=per_cancel,
    )


@st.composite
def venue_models(draw: st.DrawFn, currency: str | None = None) -> VenueModel:
    account = draw(st.sampled_from(["margin", "cash"]))
    origin = st.sampled_from(["default", "config", "broker", "venue_override", "hypothesis"])
    return VenueModel(
        venue=draw(VENUE_CODES),
        broker=draw(st.none() | IDENTIFIERS),
        account=account,
        default_leverage=draw(POSITIVE) if account == "margin" else None,
        currency=currency or draw(CURRENCIES),
        costs=draw(costs()),
        origins=Origins(account=draw(origin), currency=draw(origin), costs=draw(origin)),
    )


@st.composite
def windows(draw: st.DrawFn, horizon: str) -> Windows:
    research_start = draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2015, 12, 31)))
    research = DateWindow(
        start=research_start, end=research_start + timedelta(days=draw(st.integers(1, 500)))
    )
    cert_start = research.end + timedelta(days=embargo_days(horizon) + draw(st.integers(0, 30)))
    certification = DateWindow(
        start=cert_start, end=cert_start + timedelta(days=draw(st.integers(1, 200)))
    )
    return Windows(
        research=research,
        certification=certification,
        forward={"start": certification.end + timedelta(days=draw(st.integers(1, 30)))},
    )


@st.composite
def books(draw: st.DrawFn, max_leverage: float) -> Book:
    """A book policy whose maintenance floor the leverage ceiling can stand on."""
    at_entry = min(100.0, 100.0 / max_leverage)
    floor = st.none() if at_entry < 0.1 else st.floats(min_value=0.1, max_value=at_entry)
    return Book(
        reset=draw(st.sampled_from(["monthly", "none"])),
        financing_rate_bps=draw(st.floats(min_value=0, max_value=5_000)),
        maintenance_pct=draw(st.none() | floor),
    )


@st.composite
def prior_trials(draw: st.DrawFn) -> PriorTrials:
    """An offline grid's count, with the evidence it is stated from: a relative path, as a
    workspace names it, and the digest of its bytes."""
    return PriorTrials(
        count=draw(st.integers(1, 100_000)),
        source=draw(st.from_regex(r"\Aevidence/[a-z0-9_./-]{1,40}\.md\Z")),
        sha256=draw(SHAS),
    )


@st.composite
def period_targets(draw: st.DrawFn, weekdays: tuple[str, ...] = WEEKDAYS) -> PeriodTarget:
    """A period target opening at any minute of the weekdays given, New York's."""
    day = draw(st.sampled_from(weekdays))
    minute = draw(st.integers(0, 24 * 60 - 1))
    return PeriodTarget(
        period="week",
        opens=f"{day} {minute // 60:02d}:{minute % 60:02d}",
        tz="America/New_York",
        target_bp=draw(POSITIVE),
        of=draw(st.sampled_from(["capital", "period_open"])),
    )


@st.composite
def hypotheses(draw: st.DrawFn, classified: bool | None = None) -> Hypothesis:
    resolution = draw(st.one_of(durations(), st.sampled_from(["tick", "quote", "trade"])))
    required = {
        "tick": ["trade"],
        "quote": ["quote"],
        "trade": ["trade"],
    }.get(resolution, ["bar"])
    override = draw(st.none() | costs())
    if override is not None and override.spread == "quotes" and "quote" not in required:
        required = [*required, "quote"]
    depth = (
        None
        if "quote" in required
        else draw(
            st.none()
            | st.builds(Depth, every_ms=st.integers(1, 60_000), levels=st.integers(1, 400))
        )
    )
    if depth is not None:
        required = [*required, "book"]
    bar_resolution = (
        None if resolution not in ("tick", "quote", "trade") else draw(st.none() | durations())
    )
    if bar_resolution is not None:
        required = [*required, "bar"]
    horizon = draw(durations())
    if classified is None:
        classified = draw(st.booleans())
    max_leverage = draw(POSITIVE)
    benchmark = draw(st.none() | st.just(Benchmark(hold="first_leg")))
    book = draw(st.none() | books(max_leverage))
    targetable = (
        benchmark is None and (book is None or book.reset != "monthly") and "book" not in required
    )
    # a Sunday opening can fall in a change of clocks, which the windows would meet
    period_target = draw(st.none() | period_targets(WEEKDAYS[:6])) if targetable else None
    return Hypothesis(
        id=draw(HYP_IDS),
        title=draw(SAFE_TEXT),
        thesis=draw(SAFE_TEXT),
        mechanism=draw(
            st.sampled_from(
                [
                    "mean_reversion",
                    "momentum",
                    "microstructure",
                    "stat_arb",
                    "event",
                    "carry",
                    "vol",
                    "other",
                ]
            )
        ),
        universe=draw(st.lists(VENUE_CODES, min_size=1, max_size=4, unique=True)),
        horizon=horizon,
        resolution=resolution,
        bar_resolution=bar_resolution,
        data_requirements=required,
        costs=None if override is None else CostsOverride(**override.model_dump()),
        capital=draw(st.none() | POSITIVE),
        sizing=draw(
            st.none()
            | st.builds(
                Sizing,
                mode=st.just("full_book"),
                budget=POSITIVE,
                cap=st.none() | st.just("room"),
            )
        ),
        risk_limits=RiskLimits(
            max_position_pct=draw(POSITIVE),
            max_drawdown_pct=draw(st.floats(min_value=0.1, max_value=100)),
            max_leverage=max_leverage,
        ),
        windows=draw(windows(horizon)),
        warmup=draw(st.none() | st.builds(Warmup, sessions=st.integers(1, 250))),
        benchmark=benchmark,
        book=book,
        period_target=period_target,
        depth=depth,
        prior_trials=draw(st.none() | prior_trials()),
        construct=draw(construct_refs()) if classified else None,
        objective=ObjectiveRef(
            id=draw(CATALOGUE_IDS),
            params=ObjectiveParams(min_delta=draw(NON_NEGATIVE), k_se=draw(POSITIVE)),
        )
        if classified
        else None,
        constraints=[
            ConstraintRef(id="strategy_integrity", params=draw(PARAMS)),
            *([ConstraintRef(id="min_trades", params=draw(PARAMS))] if draw(st.booleans()) else []),
        ]
        if classified
        else None,
    )


@st.composite
def construct_refs(draw: st.DrawFn) -> ConstructRef:
    return ConstructRef(
        id=draw(CATALOGUE_IDS),
        host=draw(st.none() | HYP_IDS),
        params=draw(st.none() | PARAMS),
        rationale=draw(st.none() | SAFE_TEXT),
    )


@st.composite
def run_records(draw: st.DrawFn) -> RunRecord:
    started = draw(TIMESTAMPS)
    best = draw(st.none() | SHAS)
    return RunRecord(
        run_id=draw(IDENTIFIERS),
        hyp_id=draw(HYP_IDS),
        tag=f"{draw(st.integers(20000101, 20991231))}-{draw(st.integers(1, 99))}",
        lane=draw(st.from_regex(r"\A[a-z0-9_]{1,16}\Z")),
        dir=draw(SAFE_TEXT),
        base_sha=draw(SHAS),
        hypothesis_sha=draw(SHAS),
        program_sha=draw(SHAS),
        snapshot_id=draw(IDENTIFIERS),
        criteria_version=draw(VERSION_STRINGS),
        host_version=draw(st.none() | st.integers(1, 20)),
        card_budget_s=draw(POSITIVE),
        baseline_wall_s=draw(NON_NEGATIVE),
        baseline_peak_mem_gb=draw(NON_NEGATIVE),
        budget_sha=draw(st.none() | SHAS),
        best_sha=best,
        best_metric=draw(FINITE) if best else None,
        started_at=started,
        ended_at=draw(st.none() | st.just(started + timedelta(seconds=1))),
    )


@st.composite
def gate_results(draw: st.DrawFn) -> GateResult:
    skipped = draw(st.none() | SAFE_TEXT)
    return GateResult(
        id=draw(CATALOGUE_IDS),
        **{"pass": True if skipped else draw(st.booleans())},
        evidence=draw(FREE_FORM),
        skipped=skipped,
    )


@st.composite
def commands(draw: st.DrawFn) -> Commands:
    """How fast a sleeve sent its orders: a peak no larger than what was sent, a 99th
    percentile no larger than the peak, and both zero exactly when nothing was sent; and what
    a rate refused, which bounds none of them, since it was never sent."""
    submits, modifies, cancels = (draw(st.integers(0, 10**6)) for _ in range(3))
    sent = submits + modifies + cancels
    peak = draw(st.integers(1, sent)) if sent else 0
    return Commands(
        submits=submits,
        modifies=modifies,
        cancels=cancels,
        peak_60s=peak,
        p99_60s=draw(st.integers(1, peak)) if sent else 0,
        refused_submits=draw(st.integers(0, 10**6)),
        refused_modifies=draw(st.integers(0, 10**6)),
    )


@st.composite
def digests(draw: st.DrawFn) -> CardDigest:
    """A card digest: per-trade numbers all present or all absent — the edge's error absent
    alone where the trades closed in one period — per-session numbers present exactly when a
    session was measured, and gross the net plus the cost; and when in its periods it filled,
    absent from one recorded before that was kept, else their length, a period for each fill
    at most and the offsets exactly when a period was filled in, the last never before the
    first nor short of the span from a first fill to a last."""
    sessions = draw(st.integers(0, 500))
    fills = draw(st.integers(0, 10000))
    traded = draw(st.booleans())
    net, cost = draw(FINITE), draw(NON_NEGATIVE)
    net_session, cost_session = draw(FINITE), draw(NON_NEGATIVE)
    filled = draw(st.none() | st.integers(min(fills, 1), fills))
    first = draw(NON_NEGATIVE)
    last = first + draw(NON_NEGATIVE)
    return CardDigest(
        sessions=sessions,
        fills=fills,
        trades_per_session=draw(NON_NEGATIVE) if sessions else None,
        hit_rate=draw(PROBABILITY) if traded else None,
        median_hold_s=draw(NON_NEGATIVE) if traded else None,
        maker_share=draw(st.none() | PROBABILITY) if fills else None,
        fill_ratio=draw(st.none() | NON_NEGATIVE),
        period=None if filled is None else draw(st.sampled_from(("1d", "1h", "90s"))),
        filled_periods=filled,
        first_fill_s=first if filled else None,
        last_fill_s=last if filled else None,
        active_s=draw(st.floats(0, last)) if filled else None,
        gross_bps_per_trade=net + cost if traded else None,
        cost_bps_per_trade=cost if traded else None,
        net_bps_per_trade=net if traded else None,
        net_bps_per_trade_se=draw(st.none() | NON_NEGATIVE) if traded else None,
        gross_bps_per_session=net_session + cost_session if sessions else None,
        cost_bps_per_session=cost_session if sessions else None,
        net_bps_per_session=net_session if sessions else None,
        commands=draw(st.none() | commands()),
    )


@st.composite
def forecast_digests(draw: st.DrawFn, scored: int | None = None) -> ForecastDigest:
    """A forecast card's digest: its horizons strictly increasing, each with a finite skill,
    a non-negative error, a positive bar loss and a calibration p, its gap absent or finite
    and non-negative; folds and years finite, the years in order; scored origins at most
    every origin."""
    horizons = sorted(draw(st.sets(st.integers(1, MAX_HORIZON), min_size=1, max_size=4)))
    held = draw(st.integers(0, 5000)) if scored is None else scored
    years = sorted(draw(st.sets(st.integers(1990, 2030), max_size=4)))
    return ForecastDigest(
        loss=draw(st.sampled_from(("qlike", "squared", "poisson", "pinball", "brier", "log"))),
        origins=held + draw(st.integers(0, 1000)),
        scored=held,
        horizons=[
            ForecastHorizon(
                h=h,
                skill=draw(FINITE),
                skill_se=draw(NON_NEGATIVE),
                naive=draw(CATALOGUE_IDS),
                naive_loss=draw(st.floats(1e-9, 1e6, allow_nan=False)),
                calibration_p=draw(PROBABILITY),
                calibration_gap=draw(st.none() | NON_NEGATIVE),
            )
            for h in horizons
        ],
        folds=draw(st.lists(FINITE, min_size=1, max_size=8)),
        years={str(year): draw(FINITE) for year in years},
    )


@st.composite
def forecast_cards(draw: st.DrawFn) -> Card:
    """A forecast's card: no venue model and no trade, its digest's scored origins its
    `n_forecasts`, and no digest on a crash or a card that answered nothing."""
    status = draw(st.sampled_from(["keep", "discard", "crash", "redundant"]))
    answered = 0 if status == "crash" else draw(st.integers(0, 5000))
    return Card(
        run_id=draw(IDENTIFIERS),
        lane=draw(st.from_regex(r"\A[a-z0-9_]{1,16}\Z")),
        strategy_sha=draw(SHAS),
        metric=0.0 if status == "crash" else draw(FINITE),
        metric_se=draw(NON_NEGATIVE),
        n_trials=draw(st.integers(1, 10000)),
        n_trades=0,
        n_forecasts=answered,
        wall_s=draw(NON_NEGATIVE),
        peak_mem_gb=draw(NON_NEGATIVE),
        status=status,
        desc=draw(
            st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=120)
        ),
        tags=draw(st.lists(st.sampled_from(TAGS), max_size=3, unique=True)),
        gate_results=draw(st.lists(gate_results(), max_size=3)),
        crash_tail=draw(SAFE_TEXT) if status == "crash" else None,
        venue_model=None,
        created_at=draw(TIMESTAMPS),
        digest=draw(forecast_digests(scored=answered)) if answered else None,
        measured_sha=None if status == "crash" else draw(st.none() | SHAS),
    )


@st.composite
def cards(draw: st.DrawFn) -> Card:
    status = draw(st.sampled_from(["keep", "discard", "crash", "redundant"]))
    return Card(
        run_id=draw(IDENTIFIERS),
        lane=draw(st.from_regex(r"\A[a-z0-9_]{1,16}\Z")),
        strategy_sha=draw(SHAS),
        metric=0.0 if status == "crash" else draw(FINITE),
        metric_se=draw(NON_NEGATIVE),
        n_trials=draw(st.integers(1, 10000)),
        n_trades=draw(st.integers(0, 10000)),
        wall_s=draw(NON_NEGATIVE),
        peak_mem_gb=draw(NON_NEGATIVE),
        status=status,
        desc=draw(
            st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=120)
        ),
        aligned=draw(st.booleans()),
        tags=draw(st.lists(st.sampled_from(TAGS), max_size=3, unique=True)),
        gate_results=draw(st.lists(gate_results(), max_size=3)),
        crash_tail=draw(SAFE_TEXT) if status == "crash" else None,
        venue_model=draw(venue_models()),
        created_at=draw(TIMESTAMPS),
        digest=None if status == "crash" else draw(st.none() | digests()),
        measured_sha=None if status == "crash" else draw(st.none() | SHAS),
    )


INSTANTS = st.integers(0, 2**62)
"""An instant in nanoseconds since the epoch, as a run stamps one."""

WHOLE = st.integers(-(10**9), 10**9).map(float)
"""A whole number of the account's currency: one a sum or a difference of two holds exactly,
so a stop's equity less its anchor is at least its threshold as the harness read it."""

SEGMENTS = st.sampled_from(["pre", "rth", "post", "overnight"])


@st.composite
def flatten_fills(draw: st.DrawFn, after: int) -> FlattenFill:
    """A fill of an order sent in a stopped week, landing at or after the hit at `after`."""
    return FlattenFill(
        ts_ns=after + draw(st.integers(0, 10**15)),
        instrument_id=draw(st.sampled_from(["DEMO.XNAS", "SOXL.ARCX"])),
        side=draw(st.sampled_from(["BUY", "SELL"])),
        qty=draw(POSITIVE),
        price=draw(FINITE),
        price_ts_ns=draw(INSTANTS),
        segment=draw(SEGMENTS),
        volume=draw(st.none() | NON_NEGATIVE),
    )


@st.composite
def period_stops(draw: st.DrawFn) -> PeriodStops:
    """What a period target did over a run: weeks in strictly increasing order, a stop on some
    of them — each hit at or after its week's opening with its equity at least the threshold
    above the anchor, its flatten fills in time order from the hit, the equity after them
    exactly when there are any, carried only then — and, where the run traded in a week, the
    last one open, stopped only where it holds a stop."""
    openings = sorted(draw(st.sets(st.integers(0, 2**61), max_size=5)))
    stops: list[PeriodStop] = []
    for opening in openings:
        if not draw(st.booleans()):
            continue
        hit = opening + draw(st.integers(0, 10**15))
        anchor, threshold = draw(WHOLE), draw(WHOLE)
        made = sorted(draw(st.lists(flatten_fills(hit), max_size=3)), key=lambda f: f.ts_ns)
        stops.append(
            PeriodStop(
                opening_ns=opening,
                anchor=anchor,
                threshold=threshold,
                hit_ns=hit,
                segment=draw(SEGMENTS),
                equity=anchor + threshold + draw(st.integers(0, 10**6)),
                dropped=draw(st.integers(0, 10**4)),
                fills=made,
                flat_equity=draw(FINITE) if made else None,
                carried=draw(st.booleans()) if made else False,
            )
        )
    last = None
    if openings and draw(st.booleans()):
        last = OpenPeriod(
            opening_ns=openings[-1],
            anchor=draw(FINITE),
            threshold=draw(FINITE),
            pnl=draw(FINITE),
            stopped=bool(stops) and stops[-1].opening_ns == openings[-1] and draw(st.booleans()),
        )
    return PeriodStops(openings=openings, stops=stops, last=last)


@st.composite
def fills(draw: st.DrawFn) -> Fill:
    return Fill(
        ts_ns=draw(INSTANTS),
        instrument_id=draw(st.sampled_from(["DEMO.XNAS", "BTC-USDT-SWAP.OKX", "ES.XCME"])),
        side=draw(st.sampled_from(["BUY", "SELL"])),
        qty=draw(FINITE),
        px=draw(FINITE),
        cost=draw(FINITE),
        maker=draw(st.booleans()),
        multiplier=draw(POSITIVE),
        tick=draw(NON_NEGATIVE),
        limit=draw(st.none() | FINITE),
        touched=draw(st.booleans()),
        clip=draw(st.booleans()),
    )


@st.composite
def card_runs(draw: st.DrawFn) -> CardRun:
    """A measured run as a card or a stage keeps one: three parallel series over strictly
    increasing period ends, trades carrying the fills that made them, what was held, the
    funding paid, the splits applied to what was held, and the book series present or absent
    together."""
    start = draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1)))
    ends = tuple(sorted(draw(st.sets(INSTANTS, max_size=6))))
    series = st.lists(FINITE, min_size=len(ends), max_size=len(ends)).map(tuple)
    booked = draw(st.booleans())
    trades = st.builds(
        Trade,
        opened_ns=INSTANTS,
        closed_ns=INSTANTS,
        instrument_id=st.just("DEMO.XNAS"),
        qty=FINITE,
        avg_open=FINITE,
        avg_close=FINITE,
        pnl_net=FINITE,
        cost=FINITE,
        fills=st.lists(fills(), max_size=3).map(tuple),
        multiplier=POSITIVE,
        funding=FINITE,
    )
    return CardRun(
        window=(start, start + timedelta(days=draw(st.integers(0, 400)))),
        period=draw(durations()),
        period_ends_ns=ends,
        returns=draw(series),
        equity=draw(series),
        trades=tuple(draw(st.lists(trades, max_size=3))),
        fills=tuple(draw(st.lists(fills(), max_size=4))),
        capital=draw(POSITIVE),
        currency=draw(CURRENCIES),
        venue_model=draw(venue_models()).model_dump(mode="json"),
        held=tuple(
            draw(
                st.lists(
                    st.builds(
                        Held,
                        ts_ns=INSTANTS,
                        instrument_id=st.just("DEMO.XNAS"),
                        qty=FINITE,
                        notional=FINITE,
                        below_zero=st.booleans(),
                    ),
                    max_size=3,
                )
            )
        ),
        cushion=draw(series) if booked else (),
        carry=draw(series) if booked else (),
        worst_ratio=tuple(
            draw(st.lists(st.none() | FINITE, min_size=len(ends), max_size=len(ends)))
        )
        if booked
        else (),
        funding=tuple(
            draw(
                st.lists(
                    st.builds(
                        FundingPayment,
                        ts_ns=INSTANTS,
                        instrument_id=st.just("BTC-USDT-SWAP.OKX"),
                        qty=FINITE,
                        rate=FINITE,
                        paid=FINITE,
                    ),
                    max_size=3,
                )
            )
        ),
        period_stops=draw(st.none() | period_stops()),
        adjustments=tuple(
            draw(
                st.lists(
                    st.builds(
                        Adjustment,
                        ts_ns=INSTANTS,
                        instrument_id=st.just("DEMO.XNAS"),
                        qty=FINITE,
                        paid=FINITE,
                        ratio=st.none() | POSITIVE,
                        fills_before=st.integers(min_value=0, max_value=3),
                    ),
                    max_size=3,
                )
            )
        ),
        sized=tuple(
            draw(
                st.lists(
                    st.builds(
                        Sized,
                        ts_ns=INSTANTS,
                        instrument_id=st.just("DEMO.XNAS"),
                        side=st.sampled_from(("BUY", "SELL")),
                        base=POSITIVE,
                        clip=st.booleans(),
                    ),
                    max_size=3,
                )
            )
        ),
    )


@st.composite
def forecast_runs(draw: st.DrawFn) -> ForecastRun:
    """A forecaster's answers at every origin of a panel that warms before its window: any
    float32 at all, NaN and the infinities included, since an unscored origin keeps whatever
    was answered there."""
    start = draw(st.dates(min_value=date(2000, 1, 3), max_value=date(2030, 1, 1)))
    sessions = draw(st.integers(1, 40))
    warm = draw(st.integers(0, min(10, sessions - 1)))
    window = (start + timedelta(days=warm), start + timedelta(days=sessions - 1))
    lead = draw(st.integers(9 * 3600, 20 * 3600)) * 1_000_000_000
    origins = tuple(midnight_ns(start + timedelta(days=i)) + lead for i in range(sessions))
    scored = tuple(i >= warm and draw(st.booleans()) for i in range(sessions))
    horizons = tuple(sorted(draw(st.sets(st.integers(1, MAX_HORIZON), min_size=1, max_size=4))))
    values = draw(
        st.lists(
            st.floats(width=32, allow_nan=True, allow_infinity=True),
            min_size=sessions * len(horizons),
            max_size=sessions * len(horizons),
        )
    )
    return ForecastRun(
        window=window,
        origins_ns=origins,
        scored=scored,
        horizons=horizons,
        forecasts=np.array(values, dtype=np.float32).reshape(sessions, len(horizons)),
        reference_sha=draw(st.from_regex(r"\A[0-9a-f]{64}\Z")),
    )


@st.composite
def measurements(draw: st.DrawFn) -> Measurement:
    """What a card was scored from: an objective, its folds, the run, a host and a benchmark
    run each present or not, and the criteria version that scored it."""
    return Measurement(
        objective=ObjectiveRef(
            id=draw(CATALOGUE_IDS),
            params=ObjectiveParams(min_delta=draw(NON_NEGATIVE), k_se=draw(POSITIVE)),
        ),
        folds=draw(st.integers(1, 12)),
        run=draw(card_runs()),
        host=draw(st.none() | card_runs()),
        benchmark=draw(st.none() | card_runs()),
        criteria_version=draw(VERSION_STRINGS),
    )


@st.composite
def plans(draw: st.DrawFn) -> CertificationPlan:
    ids = draw(st.lists(CATALOGUE_IDS, min_size=3, max_size=6, unique=True))
    stages = ["cert", "paper", "live"] + [
        draw(st.sampled_from(["cert", "paper", "live"])) for _ in ids[3:]
    ]
    span_start = draw(TIMESTAMPS)
    return CertificationPlan(
        hyp_id=draw(HYP_IDS),
        plan_version=draw(st.integers(1, 20)),
        planned_at=draw(TIMESTAMPS),
        planned_by=draw(SAFE_TEXT),
        inputs=PlanInputs(
            hypothesis_sha=draw(SHAS),
            construct=draw(construct_refs()),
            data_availability=DataAvailability(
                types=draw(st.lists(CATALOGUE_IDS, max_size=3, unique=True)),
                spans={
                    draw(IDENTIFIERS): Span(start=span_start, end=span_start + timedelta(days=1))
                },
            ),
            n_trials=draw(st.integers(0, 5000)),
            prior_trials=draw(st.integers(0, 500)),
            looks=draw(st.integers(0, 50)),
            forward_looks=draw(st.integers(0, 50)),
            readings=draw(st.integers(0, 50)),
            readings_bound=draw(st.floats(0.0, 1.0)),
            looks_bound=draw(st.floats(0.0, 1.0)),
        ),
        gates=[
            PlannedGate(id=gid, stage=stage, params=draw(PARAMS), rationale=draw(SAFE_TEXT))
            for gid, stage in zip(ids, stages, strict=True)
        ],
        excluded=[
            ExcludedGate(id=gid, reason=draw(SAFE_TEXT))
            for gid in draw(st.lists(CATALOGUE_IDS, max_size=2, unique=True))
            if gid not in ids
        ],
    )


PROBABILITY = st.floats(min_value=0.0, max_value=1.0, allow_nan=False)


@st.composite
def powers(draw: st.DrawFn) -> Power:
    """A power statement, with or without the window gate's pass probabilities."""
    se = draw(NON_NEGATIVE)
    judged = draw(st.booleans())
    return Power(
        research=draw(FINITE),
        research_se=draw(NON_NEGATIVE),
        standard_error=se,
        resolves=2.486 * se,
        bar=draw(NON_NEGATIVE) if judged else None,
        pass_at_research=draw(PROBABILITY) if judged else None,
        pass_at_zero=draw(PROBABILITY) if judged else None,
    )


@st.composite
def net_per_trades(draw: st.DrawFn) -> NetPerTrade:
    """A window's net per trade: one session with no error, or several with one, its t
    the value over the error when the error is above zero. The error is the root of a
    variance, as `session_edge` strikes it, so above zero it is never small enough to carry
    the t past the largest float."""
    trades = draw(st.integers(1, 5000))
    sessions = draw(st.integers(1, trades))
    value = draw(FINITE)
    se = None if sessions < 2 else sqrt(draw(NON_NEGATIVE))
    return NetPerTrade(
        net_per_trade_bp=value,
        net_se_session=se,
        net_t=value / se if se else None,
        sessions_with_trades=sessions,
        trades=trades,
    )


@st.composite
def holdouts(draw: st.DrawFn, hyp_id: str | None = None) -> Holdout:
    """A certificate's look at its window: the lineage names `hyp_id` first where one is
    given, as a certificate's own lineage does."""
    start = draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1)))
    others = draw(st.lists(HYP_IDS, max_size=4, unique=True))
    lineage = (
        others if hyp_id is None else [hyp_id, *(other for other in others if other != hyp_id)]
    )
    return Holdout(
        window_start=start,
        window_end=draw(st.dates(min_value=start, max_value=date(2030, 12, 31))),
        look=draw(st.integers(1, 200)),
        lineage=lineage or [draw(HYP_IDS)],
        bound=draw(st.none() | PROBABILITY),
    )


@st.composite
def holdout_horizons(draw: st.DrawFn, h: int | None = None) -> HoldoutHorizon:
    """One horizon of a forecast's hold-out: the strongest naive among the members whose losses
    it holds, one of them not eligible, and a calibration that may have been skipped."""
    naive = draw(CATALOGUE_IDS)
    loss = draw(st.floats(1e-9, 1e6, allow_nan=False))
    others = draw(st.dictionaries(CATALOGUE_IDS, st.none() | FINITE, max_size=3))
    return HoldoutHorizon(
        h=draw(st.integers(1, MAX_HORIZON)) if h is None else h,
        skill=draw(FINITE),
        skill_se=draw(NON_NEGATIVE),
        naive=naive,
        naive_loss=loss,
        losses={**others, naive: loss},
        events=draw(st.none() | st.integers(0, 5000)),
        calibration_p=draw(st.none() | PROBABILITY),
        calibration_gap=draw(st.none() | NON_NEGATIVE),
    )


@st.composite
def holdout_tests(draw: st.DrawFn) -> HoldoutTest:
    """A hold-out test: one entry per lag of its ladder and then one per block, a rung it may
    hold twice and a lag of nought among them, its p the worst entry's."""
    lags = draw(st.lists(st.integers(0, 60), min_size=1, max_size=3))
    blocks = draw(st.lists(st.integers(1, 60), max_size=3))
    entries = [
        HoldoutEntry(kind=kind, length=length, factor=draw(NON_NEGATIVE), p=draw(PROBABILITY))
        for kind, lengths in (("lag", lags), ("block", blocks))
        for length in lengths
    ]
    worst = max(entries, key=lambda entry: entry.p)
    max_p, size = draw(st.floats(0.001, 0.1)), draw(st.integers(1, 20))
    return HoldoutTest(
        p=worst.p,
        max_p=max_p,
        family_size=size,
        level=max_p / size,
        min_attainable_p=0.001,
        standard_error=draw(NON_NEGATIVE),
        lags=lags,
        blocks=blocks,
        seed=draw(st.text(alphabet="0123456789abcdef", min_size=16, max_size=16)),
        worst=HoldoutWorst(kind=worst.kind, length=worst.length),
        entries=entries,
    )


@st.composite
def forecast_families(draw: st.DrawFn, hyp_id: str | None = None) -> ForecastFamily:
    """A forecast family's table, a member that certified nothing in this window holding none of
    the three numbers its certificate would give it."""
    others = draw(st.lists(HYP_IDS, max_size=3, unique=True))
    first = draw(HYP_IDS) if hyp_id is None else hyp_id
    members = []
    for name in [first, *(other for other in others if other != first)]:
        looked = draw(st.integers(0, 5))
        members.append(
            FamilyMember(
                hyp_id=name,
                sha7=draw(SHAS)[:7] if looked else None,
                looks=looked,
                p=draw(PROBABILITY) if looked else None,
                holm_p=draw(PROBABILITY) if looked else None,
            )
        )
    return ForecastFamily(
        id=draw(HYP_IDS), size=len(members) + draw(st.integers(0, 4)), members=members
    )


@st.composite
def forecast_reports(
    draw: st.DrawFn, window: tuple[date, date] | None = None, hyp_id: str | None = None
) -> ForecastReport:
    """What a forecast's certification window showed, over `window` where one is given."""
    if window is None:
        start = draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1)))
        window = start, draw(st.dates(min_value=start, max_value=date(2030, 12, 31)))
    steps = sorted(draw(st.sets(st.integers(1, MAX_HORIZON), min_size=1, max_size=3)))
    dispersed = draw(st.booleans())
    return ForecastReport(
        window_start=window[0],
        window_end=window[1],
        loss=draw(st.sampled_from(("qlike", "squared", "poisson", "pinball", "brier", "log"))),
        tau=draw(st.none() | st.floats(0.01, 0.99)),
        origins=draw(st.integers(1, 5000)),
        research_origins=draw(st.integers(1, 5000)),
        skill=draw(FINITE),
        skill_se=draw(NON_NEGATIVE),
        research_skill=draw(FINITE),
        research_se=draw(NON_NEGATIVE),
        folds=draw(st.lists(FINITE, min_size=1, max_size=8)),
        horizons=[draw(holdout_horizons(h)) for h in steps],
        test=draw(holdout_tests()),
        size=HoldoutSize(
            level=draw(PROBABILITY),
            passed=draw(st.integers(0, 1000)),
            windows=1000,
            inside=draw(st.booleans()),
        ),
        power=HoldoutPower(
            standard_error=draw(NON_NEGATIVE),
            resolves=draw(NON_NEGATIVE),
            holdout_resolves=draw(NON_NEGATIVE),
        )
        if dispersed
        else None,
        family=draw(st.none() | forecast_families(hyp_id)),
        panel_sha=draw(SHAS),
        reference_sha=draw(SHAS),
        builder=draw(st.integers(1, 9)),
        numpy=draw(VERSION_STRINGS),
        python=draw(VERSION_STRINGS),
        platform=draw(SAFE_TEXT),
    )


@st.composite
def issued_horizons(draw: st.DrawFn, h: int) -> IssuedHorizon:
    """One horizon of a forecast given."""
    return IssuedHorizon(
        h=h,
        session=draw(st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1))),
        opens_at=draw(TIMESTAMPS),
        closes_at=draw(TIMESTAMPS),
        value=draw(FINITE),
        naive=draw(CATALOGUE_IDS),
        naive_value=draw(st.none() | FINITE),
    )


@st.composite
def issued_forecasts(draw: st.DrawFn) -> IssuedForecast:
    """One forecast given: certified on a pass with nothing withheld and no reason not to be, or
    unproven with its reasons, whatever certificate there is and whatever was withheld."""
    dates = st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1))
    ages = st.none() | st.integers(0, 500)
    steps = sorted(draw(st.sets(st.integers(1, MAX_HORIZON), min_size=1, max_size=4)))
    given = [draw(issued_horizons(h)) for h in steps]
    certified = draw(st.booleans())
    certificate = IssuedCertificate(
        verdict="pass" if certified else draw(st.sampled_from(("pass", "fail"))),
        created_at=draw(TIMESTAMPS),
        plan_version=draw(st.integers(1, 20)),
        nautilus_version=draw(VERSION_STRINGS),
    )
    return IssuedForecast(
        strategy_sha=draw(SHAS),
        hypothesis_sha=draw(SHAS),
        snapshot_id=draw(SAFE_TEXT),
        issued_at=draw(TIMESTAMPS),
        origin=draw(dates),
        decided_at=draw(TIMESTAMPS),
        certified=given if certified else None,
        unproven=None if certified else given,
        why=[] if certified else draw(st.lists(SAFE_TEXT, min_size=1, max_size=3)),
        certificate=certificate if certified or draw(st.booleans()) else None,
        sealed=None
        if certified or draw(st.booleans())
        else IssuedSeal(
            start=draw(dates),
            end=draw(dates),
            sessions=draw(st.integers(1, 500)),
            since=draw(st.integers(1, 500)),
        ),
        missing=draw(st.lists(dates, max_size=3)),
        cut_short=draw(st.lists(dates, max_size=3)),
        inputs=draw(
            st.lists(
                st.builds(
                    IssuedInput,
                    name=SAFE_TEXT,
                    published_at=st.none() | TIMESTAMPS,
                    sessions=ages,
                    scored_on=ages,
                ),
                max_size=3,
            )
        ),
        panel_sha=draw(SHAS),
        nautilus_version=draw(VERSION_STRINGS),
        numpy=draw(VERSION_STRINGS),
        python=draw(VERSION_STRINGS),
        platform=draw(SAFE_TEXT),
    )


@st.composite
def forecast_certificates(draw: st.DrawFn) -> Certificate:
    """A forecast's certificate: charged under no venue model and stating no trade, its report's
    skill its objective, its window the one its look names, and its test the one its hold-out gate
    judged; or one that read no window, which holds neither a report nor a look."""
    hyp_id = draw(HYP_IDS)
    read = draw(st.booleans())
    look = draw(holdouts(hyp_id)) if read else None
    report = (
        None
        if look is None
        else draw(forecast_reports((look.window_start, look.window_end), hyp_id))
    )
    judged = report is not None and report.test.p <= report.test.level
    evidence = {} if report is None else {"p": report.test.p, "level": report.test.level}
    return Certificate(
        hyp_id=hyp_id,
        strategy_sha=draw(SHAS),
        hypothesis_sha=draw(SHAS),
        nautilus_version=draw(VERSION_STRINGS),
        venue_model=None,
        snapshot_id=draw(IDENTIFIERS),
        criteria_version=draw(VERSION_STRINGS),
        plan_version=draw(st.integers(1, 20)),
        construct=draw(construct_refs()),
        objective=ObjectiveResult(
            id=draw(CATALOGUE_IDS),
            value=draw(FINITE) if report is None else report.skill,
            se=draw(NON_NEGATIVE) if report is None else report.skill_se,
        ),
        gates=[
            EvaluatedGate(
                id="holdout_skill",
                stage="cert",
                params={"max_p": 0.05},
                evidence=evidence,
                **{"pass": judged},
            )
        ],
        n_trials=draw(st.integers(1, 5000)),
        verdict="pass" if judged else "fail",
        created_at=draw(TIMESTAMPS),
        power=draw(st.none() | powers()),
        holdout=look,
        forecast=report,
    )


@st.composite
def certificates(draw: st.DrawFn) -> Certificate:
    ids = draw(st.lists(CATALOGUE_IDS, min_size=1, max_size=5, unique=True))
    gates = []
    for gid in ids:
        skipped = draw(st.none() | SAFE_TEXT)
        gates.append(
            EvaluatedGate(
                id=gid,
                stage=draw(st.sampled_from(["card", "cert", "paper", "live"])),
                params=draw(PARAMS),
                evidence=draw(FREE_FORM),
                **{"pass": True if skipped else draw(st.booleans())},
                skipped=skipped,
            )
        )
    evaluated = [g for g in gates if g.skipped is None]
    hyp_id = draw(HYP_IDS)
    return Certificate(
        hyp_id=hyp_id,
        strategy_sha=draw(SHAS),
        hypothesis_sha=draw(st.one_of(st.none(), SHAS)),
        nautilus_version=draw(VERSION_STRINGS),
        venue_model=draw(venue_models()),
        snapshot_id=draw(IDENTIFIERS),
        criteria_version=draw(VERSION_STRINGS),
        plan_version=draw(st.integers(1, 20)),
        construct=draw(construct_refs()),
        objective=ObjectiveResult(
            id=draw(CATALOGUE_IDS), value=draw(FINITE), se=draw(NON_NEGATIVE)
        ),
        gates=gates,
        n_trials=draw(st.integers(1, 5000)),
        verdict="pass" if all(g.passed for g in evaluated) else "fail",
        created_at=draw(TIMESTAMPS),
        power=draw(st.none() | powers()),
        net_per_trade=draw(st.none() | net_per_trades()),
        period_stops=draw(st.none() | period_stops()),
        holdout=draw(st.none() | holdouts(hyp_id)),
    )


@st.composite
def strategy_versions(draw: st.DrawFn, version: int, state: str) -> StrategyVersion:
    sleeve = SleeveRef(hyp_id=draw(HYP_IDS), strategy_sha=draw(SHAS))
    low = draw(FINITE)
    return StrategyVersion(
        version=version,
        sleeve=sleeve,
        attached=[
            AttachedRef(
                hyp_id=hyp,
                strategy_sha=draw(SHAS),
                construct=draw(CATALOGUE_IDS),
                params=draw(st.none() | PARAMS),
            )
            for hyp in draw(st.lists(HYP_IDS, max_size=2, unique=True))
            if hyp != sleeve.hyp_id
        ],
        config=draw(FREE_FORM),
        pins=Pins(
            kanso_version=draw(VERSION_STRINGS),
            nautilus_version=draw(VERSION_STRINGS),
            criteria_version=draw(VERSION_STRINGS),
            plan_version=draw(st.integers(1, 20)),
            snapshot_id=draw(IDENTIFIERS),
            venue_model=draw(venue_models()),
        ),
        expectation=None
        if draw(st.booleans())
        else Expectation(
            objective_id=draw(CATALOGUE_IDS),
            value=draw(FINITE),
            ci90=(low, low + draw(NON_NEGATIVE)),
            mdd_p95=draw(NON_NEGATIVE),
            window=DateWindow(start=date(2024, 1, 1), end=date(2024, 6, 30)),
            se=draw(st.none() | NON_NEGATIVE),
            periods=draw(st.none() | st.integers(0, 10_000)),
            capital=draw(st.none() | st.floats(1.0, 1e9, allow_nan=False)),
        ),
        state=state,
        created_at=draw(TIMESTAMPS),
    )


@st.composite
def strategy_files(draw: st.DrawFn) -> StrategyFile:
    count = draw(st.integers(1, 4))
    states = ["retired"] * count
    if draw(st.booleans()):
        states[draw(st.integers(0, count - 1))] = draw(st.sampled_from(["paper", "promotable"]))
    if draw(st.booleans()):
        free = [i for i, s in enumerate(states) if s == "retired"]
        if free:
            states[draw(st.sampled_from(free))] = "live"
    return StrategyFile(
        id=draw(HYP_IDS),
        versions=[
            draw(strategy_versions(version=i + 1, state=state)) for i, state in enumerate(states)
        ],
    )


@st.composite
def portfolios(draw: st.DrawFn) -> Portfolio:
    return Portfolio(
        venues=draw(
            st.none()
            | st.dictionaries(
                VENUE_CODES,
                st.builds(VenueOverride, currency=CURRENCIES),
                max_size=2,
            )
        ),
    )


@st.composite
def envelopes(draw: st.DrawFn) -> Envelope:
    return Envelope(
        detected=Detected(
            os=draw(IDENTIFIERS),
            os_version=draw(VERSION_STRINGS),
            arch=draw(IDENTIFIERS),
            chip=draw(SAFE_TEXT),
            cores_perf=draw(st.integers(0, 64)),
            cores_eff=draw(st.integers(0, 64)),
            cores_total=draw(st.integers(1, 128)),
            mem_gb=draw(POSITIVE),
            disk_free_gb=draw(NON_NEGATIVE),
            on_ac_power=draw(st.booleans()),
            python=draw(VERSION_STRINGS),
            nautilus_version=draw(VERSION_STRINGS),
            nautilus_wheel_ok=draw(st.booleans()),
        ),
        plan={
            "live_colocated": draw(st.booleans()),
            "reserved_cores": draw(st.integers(0, 8)),
            "reserved_mem_gb": draw(NON_NEGATIVE),
            "cores_per_lane": draw(st.one_of(st.integers(1, 8), POSITIVE)),
            "mem_per_lane_gb": draw(POSITIVE),
            "lanes": draw(st.integers(1, 32)),
        },
        detected_at=draw(TIMESTAMPS).isoformat(),
    )


@st.composite
def model_files(draw: st.DrawFn) -> ModelsFile:
    def entry(model_id: str) -> ModelSpec:
        return ModelSpec(
            id=model_id,
            provider=draw(IDENTIFIERS),
            protocol=draw(st.sampled_from(["anthropic", "openai_compat", "mock"])),
            base_url=draw(st.none() | SAFE_TEXT),
            api_key_env=draw(st.none() | st.from_regex(r"\A[A-Z][A-Z0-9_]{2,20}\Z")),
            tier=draw(
                st.sampled_from(["cheap", "mid", "frontier"])
                | st.lists(
                    st.sampled_from(["cheap", "mid", "frontier"]),
                    min_size=1,
                    max_size=3,
                    unique=True,
                )
            ),
            local=draw(st.booleans()),
            ctx=draw(st.integers(1, 10_000_000)),
            cost_in=draw(NON_NEGATIVE),
            cost_out=draw(NON_NEGATIVE),
            tools=draw(st.booleans()),
            script=draw(st.none() | SAFE_TEXT),
        )

    def route() -> RoutingEntry:
        return RoutingEntry(
            tier=draw(st.none() | st.sampled_from(["cheap", "mid", "frontier"])),
            effort=draw(st.none() | st.sampled_from(["none", "low", "medium", "high"])),
            max_output=draw(st.none() | st.integers(1, 100000)),
        )

    return ModelsFile(
        models=[
            entry(model_id) for model_id in draw(st.lists(IDENTIFIERS, max_size=4, unique=True))
        ],
        routing=Routing(
            classify=draw(st.none() | st.just(route())),
            propose=draw(st.none() | st.just(route())),
            align_check=draw(st.none() | st.just(route())),
            certify_plan=draw(st.none() | st.just(route())),
            explore=draw(st.none() | st.just(route())),
        ),
    )


@st.composite
def instrument_files(draw: st.DrawFn) -> InstrumentsFile:
    keys = draw(st.lists(st.from_regex(r"\A[A-Z]{1,8}\Z"), max_size=4, unique=True))
    entries = {}
    for key in keys:
        manual = draw(st.booleans())
        entries[key] = InstrumentEntry(
            nautilus_id=f"{key}.XSIM",
            asset_class=draw(
                st.sampled_from(["EQUITY", "FX", "COMMODITY", "INDEX", "CRYPTOCURRENCY"])
            ),
            resolved=None
            if manual
            else draw(
                st.none()
                | st.builds(
                    Resolved,
                    adapter=IDENTIFIERS,
                    as_of=st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 1, 1)),
                    at=TIMESTAMPS,
                    checksum=SHAS,
                )
            ),
            override={"price_precision": 2} if manual else draw(FREE_FORM),
            manual=manual,
            corporate_actions=draw(st.sampled_from(["adjust_all", "none"])),
            attributes=draw(FREE_FORM),
            sources=draw(st.dictionaries(IDENTIFIERS, SAFE_TEXT, max_size=2)),
        )
    return InstrumentsFile(entries)


@st.composite
def construct_items(draw: st.DrawFn) -> ConstructItem:
    needs_host = draw(st.sampled_from(["none", "sleeve", "portfolio"]))
    return ConstructItem(
        id=draw(CATALOGUE_IDS),
        description=draw(SAFE_TEXT),
        needs_host=needs_host,
        objective_mode="absolute"
        if needs_host == "none"
        else draw(st.sampled_from(["absolute", "relative"])),
        params=draw(st.none() | FREE_FORM),
        runnable=draw(st.booleans()),
        evaluates="backtest" if needs_host != "none" else draw(st.sampled_from(EVALUATES)),
        impl=draw(st.from_regex(r"\A[a-z_][a-z0-9_]{1,8}(\.[a-z_][a-z0-9_]{1,8}){1,3}\Z")),
    )


@st.composite
def criteria_items(draw: st.DrawFn) -> CriteriaItem:
    kind = draw(st.sampled_from(["gate", "objective"]))
    names = draw(st.lists(IDENTIFIERS, max_size=3, unique=True))
    params = {
        name: draw(st.sampled_from(["int", "float", "duration", "bool", "instrument"]))
        for name in names
    }
    ranges = {}
    for name, kind_name in params.items():
        if kind_name == "duration":
            bounds = sorted((draw(durations()), draw(durations())), key=lambda d: parse_duration(d))
            ranges[name] = (bounds[0], bounds[1])
        elif kind_name not in ("bool", "instrument"):
            low = draw(NON_NEGATIVE)
            ranges[name] = (low, low + draw(NON_NEGATIVE))
    impl = draw(st.from_regex(r"\A[a-z_][a-z0-9_]{1,8}(\.[a-z_][a-z0-9_]{1,8}){1,3}\Z"))
    if kind == "gate":
        stage = draw(st.sampled_from(["card", "cert", "paper", "live"]))
        return CriteriaItem(
            id=draw(CATALOGUE_IDS),
            kind="gate",
            stage=stage,
            required=draw(st.booleans()),
            # Only a cert gate is judged before the certification window is read.
            reads=draw(st.none() | st.just("research")) if stage == "cert" else None,
            # Only a card or a cert gate judges a forecast.
            forecasts=draw(st.none() | st.sampled_from(["also", "only"]))
            if stage in ("card", "cert")
            else None,
            meaningful_when=draw(SAFE_TEXT),
            params=params,
            ranges=ranges,
            impl=impl,
        )
    return CriteriaItem(
        id=draw(CATALOGUE_IDS),
        kind="objective",
        applies=Applies(
            objective_mode=draw(st.none() | st.sampled_from(["absolute", "relative"])),
            horizon=draw(st.none() | st.just({"min": "1d"})),
            benchmark=draw(st.none() | st.booleans()),
            **draw(forecast_applies()),
        ),
        priority=draw(st.integers(0, 100)),
        meaningful_when=draw(st.none() | SAFE_TEXT),
        params=params,
        ranges=ranges,
        impl=impl,
    )


@st.composite
def forecast_applies(draw: st.DrawFn) -> dict[str, list[str]]:
    """An objective's forecast clauses: none, a functional, or a functional and its supports."""
    if not draw(st.booleans()):
        return {}
    functional = draw(st.lists(st.sampled_from(FUNCTIONAL_NAMES), min_size=1, unique=True))
    support = draw(st.none() | st.lists(st.sampled_from(SUPPORT_NAMES), min_size=1, unique=True))
    return {"functional": functional} | ({} if support is None else {"support": support})


SCREEN_LEGS = st.from_regex(r"\Al[a-z0-9]{0,6}\Z")
SCREEN_INSTRUMENTS = st.sampled_from(["BTC-USDT-SWAP.OKX", "MARA.XNAS", "DEMO.SIM"])


@st.composite
def screens(draw: st.DrawFn) -> Screen:
    """A valid screen: free or bound, with or without derived legs, groups and a verdict."""
    names = draw(st.lists(SCREEN_LEGS, min_size=2, max_size=4, unique=True))
    legs: dict[str, Leg] = {}
    for name in names:
        kind = draw(st.sampled_from(["bar", "trade", "quote", "book"]))
        legs[name] = Leg(
            instrument=draw(SCREEN_INSTRUMENTS),
            type=kind,
            resolution="1s" if kind == "bar" else None,
        )
    derived: dict[str, Derived] = {}
    if draw(st.booleans()):
        derived["d_pair"] = Derived(
            spread=Spread(
                long=names[0],
                short=names[1],
                hedge="ols",
                fit=draw(st.sampled_from(["window", "first_fold"])),
            )
        )
    if draw(st.booleans()):
        derived["d_basket"] = Derived(basket={names[0]: 0.5, names[1]: -0.5})
    followers = [*names[1:], *derived]
    groups = {"g_lead": [names[0]], "g_follow": followers}
    lags = draw(
        st.lists(
            st.integers(-3600, 3600).filter(lambda n: n != 0), min_size=1, max_size=5, unique=True
        )
    )
    horizons = draw(st.lists(st.integers(1, 3600), min_size=1, max_size=4, unique=True))
    measures: list[LeadLag | Response | CatchUp | Condition] = [
        LeadLag.model_validate(
            {
                "id": "lead_lag",
                "from": "g_lead",
                "to": "g_follow",
                "estimator": draw(st.sampled_from(["grid", "hy"])),
                "lags": [f"{lag}s" for lag in lags],
            }
        ),
        Response(
            id="response",
            trigger=Trigger(leg=names[0], move_bp=[10.0, 20.0], within="2s")
            if draw(st.booleans())
            else Trigger(leg=names[0], z=[2.0], lookback="30m"),
            followers="g_follow",
            side=draw(st.sampled_from(["with", "against"])),
            horizons=[f"{horizon}s" for horizon in horizons],
            latency_ms=draw(st.floats(0, 1000, allow_nan=False)),
        ),
        CatchUp(
            id="catch_up",
            leader=names[0],
            followers="g_follow",
            within=f"{draw(st.integers(1, 600))}s",
            fit=draw(st.sampled_from(["window", "first_fold"])),
            beta_over=f"{draw(st.integers(1, 3600))}s",
            enter_bp=draw(st.lists(st.floats(0.1, 100), min_size=1, max_size=3, unique=True)),
            close=draw(st.lists(st.floats(0, 0.99), min_size=1, max_size=2, unique=True)),
            stop=draw(st.lists(st.floats(1.01, 10), min_size=1, max_size=2, unique=True)),
            max_hold=f"{draw(st.integers(1, 3600))}s",
            latency_ms=draw(st.floats(0, 1000, allow_nan=False)),
        ),
    ]
    signals: dict[str, Signal] = {}
    verdict = draw(
        st.none()
        | st.builds(
            ScreenVerdict,
            alpha=st.floats(0.001, 0.2),
            min_margin_bp=st.floats(-5, 50),
            min_events_per_day=st.floats(0, 500),
            min_sessions=st.integers(12, 250),
        )
    )
    if draw(st.booleans()):
        signals["s_level"] = Signal(
            type="kanso_state_tape", field="level", instrument=draw(SCREEN_INSTRUMENTS)
        )
        signals["s_flag"] = Signal(
            type="kanso_state_tape", field="flag", instrument=draw(SCREEN_INSTRUMENTS)
        )
        signals["s_switch"] = Signal(
            type="kanso_state_tape", field="switch", instrument=draw(SCREEN_INSTRUMENTS)
        )
        condition, verdict = draw(conditions(names[1], verdict))
        measures.append(condition)
    bound = draw(st.booleans())
    start = draw(st.dates(min_value=date(2020, 1, 1), max_value=date(2026, 1, 1)))
    return Screen(
        id=draw(HYP_IDS),
        title=draw(SAFE_TEXT),
        thesis=draw(SAFE_TEXT),
        hyp=draw(HYP_IDS) if bound else None,
        window=None if bound else DateWindow(start=start, end=start + timedelta(days=30)),
        legs=legs,
        derived=derived,
        groups=groups,
        signals=signals,
        clock=Clock(
            grid="1s",
            hours=draw(
                st.sampled_from(["overlap", Hours(tz="America/New_York", span="09:30-16:00")])
            ),
        ),
        measures=measures,
        costs=None
        if bound
        else draw(st.none() | st.just({"OKX": CostsOverride(commission_bps=5)})),
        verdict=verdict,
    )


COMPARISONS = st.sampled_from(["gt", "ge", "lt", "le", "eq", "ne"])
THRESHOLDS = st.sampled_from([-1.0, 0.0, 0.5, 1.0])

AGAINST: dict[str, tuple[tuple[str, float], ...]] = {
    "gt": (("lt", 0.0), ("le", -1.0), ("eq", -1.0)),
    "ge": (("lt", 0.0), ("le", -1.0), ("eq", -1.0)),
    "lt": (("gt", 0.0), ("ge", 1.0), ("eq", 1.0)),
    "le": (("gt", 0.0), ("ge", 1.0), ("eq", 1.0)),
    "eq": (("ne", 0.0), ("gt", 0.0), ("lt", 0.0)),
    "ne": (("eq", 0.0),),
}
"""Per operator of `when`, comparisons disjoint from it, each offset from `when`'s number."""


@st.composite
def comparisons(draw: st.DrawFn) -> tuple[Comparison, Comparison]:
    """A `when` of any of the six operators, and an `against` no number meets with it."""
    operator, at = draw(COMPARISONS), draw(THRESHOLDS)
    other, offset = draw(st.sampled_from(AGAINST[operator]))
    when = Comparison.model_validate({operator: at})
    against = Comparison.model_validate({other: at + offset})
    assert disjoint(when, against), (when, against)
    return when, against


@st.composite
def conditions(
    draw: st.DrawFn, follower: str, verdict: ScreenVerdict | None
) -> tuple[Condition, ScreenVerdict | None]:
    """A condition over the screen's signals, a bool among them: either payoff, either hold —
    no longer than the block under a sign flip — either null, every operator of a comparison,
    `rest` or a disjoint comparison against it; and the verdict, its `min_sessions` raised
    where the condition's null could not reach its `alpha` on fewer, as the schema refuses."""
    payoff = draw(st.sampled_from(["contrast", "long_flat"]))
    null_by = draw(st.sampled_from(["sign_flip", "circular"]))
    block = draw(st.integers(1, 20))
    tests: dict[str, ConditionTest] = {}
    for name in draw(st.lists(st.sampled_from(["up", "down", "flat"]), min_size=1, unique=True)):
        longest = min(5, block) if null_by == "sign_flip" else 5
        hold = draw(st.just("while") | st.builds(FixedHold, sessions=st.integers(1, longest)))
        when, disjoint_from = draw(comparisons())
        tests[name] = ConditionTest(
            signal=draw(st.sampled_from(["s_level", "s_switch"])),
            when=when,
            against=draw(st.sampled_from(["rest", disjoint_from]))
            if payoff == "contrast"
            else None,
            entry=draw(st.sampled_from(["open", "close"])),
            exit=draw(st.sampled_from(["open", "close"])),
            hold=hold,
            side=draw(st.sampled_from(["long", "short"])),
        )
    demean = draw(
        st.lists(
            st.sampled_from(
                [
                    "weekday",
                    "month",
                    "third_friday_week",
                    "pre_holiday",
                    TurnOfMonth(turn_of_month=(1, 3)),
                ]
            ),
            unique_by=lambda item: str(item),
            max_size=5,
        )
    )
    condition = Condition(
        id="condition",
        tests=tests,
        followers=follower,
        payoff=payoff,
        null_by=null_by,
        block=block if null_by == "sign_flip" else None,
        demean=demean,
        controls=draw(st.sampled_from([[], ["s_flag"]])),
        latency_ms=draw(st.floats(1, 86_400_000, allow_nan=False)),
        mde_power=draw(st.none() | st.floats(0.5, 0.99)),
        benchmark=draw(st.sampled_from([None, "hold"])) if null_by == "circular" else None,
    )
    if verdict is None:
        return condition, None
    sessions = verdict.min_sessions
    if null_by == "circular":
        sessions = max(sessions, floor(1 / verdict.alpha))
        while verdict.alpha < 1.0 / sessions:
            sessions += 1
    else:
        while verdict.alpha < p_floor(-(-sessions // block)):
            sessions += block
    return condition, verdict.model_copy(update={"min_sessions": sessions})


FINITE = st.floats(-1e6, 1e6, allow_nan=False)


@st.composite
def condition_stats(draw: st.DrawFn) -> ConditionStats:
    contrast = draw(st.booleans())
    circular = draw(st.booleans())
    return ConditionStats(
        payoff="contrast" if contrast else "long_flat",
        null_by="circular" if circular else "sign_flip",
        sessions_when=draw(st.integers(0, 5000)),
        sessions_against=draw(st.integers(0, 5000)) if contrast else None,
        exposure=draw(st.floats(0, 1)),
        episodes=draw(st.integers(0, 500)),
        episodes_against=draw(st.integers(0, 500)) if contrast else None,
        longest_run=draw(st.integers(0, 500)),
        skipped=draw(st.integers(0, 50)),
        blocks=None if circular else draw(st.integers(0, 500)),
        shifts=draw(st.integers(0, 9999)) if circular else None,
        exact=draw(st.booleans()),
        raw_bp=draw(FINITE),
        drift_bp_day=draw(FINITE),
        long_flat_bp=draw(st.none() | FINITE) if contrast else None,
        long_flat_ceiling_bp_day=draw(st.none() | FINITE) if contrast else None,
        control_r2=draw(st.none() | st.floats(0, 1)),
        dropped=draw(st.lists(st.sampled_from(["weekday:4", "control:s_flag"]), unique=True)),
        folds_adjusted=draw(st.lists(st.none() | FINITE, min_size=2, max_size=6)),
        folds_adjusted_same_sign=draw(st.integers(0, 6)),
        critical_t=draw(st.none() | st.floats(0, 10)),
        mde_bp=draw(st.none() | st.floats(0, 1e3)),
        signal_age_median_s=draw(st.floats(0, 1e6)),
        signal_age_max_s=draw(st.floats(0, 1e6)),
        hold=draw(st.none() | hold_stats()) if circular else None,
    )


@st.composite
def hold_stats(draw: st.DrawFn) -> HoldStats:
    folds = draw(st.lists(st.none() | FINITE, min_size=2, max_size=6))
    return HoldStats(
        sharpe=draw(FINITE),
        sharpe_hold=draw(FINITE),
        difference=draw(FINITE),
        difference_se=draw(st.floats(0, 1e3)),
        excess_bp=draw(FINITE),
        p=draw(st.floats(1e-5, 1.0)),
        p_above_hold=draw(st.floats(0, 1.0)),
        null_mean=draw(FINITE),
        null_sd=draw(st.floats(0, 1e3)),
        critical=draw(st.none() | FINITE),
        annualisation=draw(st.floats(0, 400)),
        folds=folds,
        folds_same_sign=draw(st.integers(0, len(folds))),
    )


@st.composite
def screen_cells(draw: st.DrawFn) -> Cell:
    judged = draw(st.sampled_from([None, "pass", "fail", "thin"]))
    kind = draw(st.sampled_from(["lead_lag", "response", "catch_up", "condition"]))
    return Cell(
        measure=draw(st.integers(0, 4)),
        id=kind,
        key=draw(SAFE_TEXT),
        params={"from": "a", "to": "b", "lag": "1s"},
        mean=draw(FINITE),
        se=draw(st.floats(0, 1e6)),
        t=draw(FINITE),
        p=draw(st.floats(1e-5, 1.0)),
        sessions=draw(st.integers(0, 500)),
        folds=draw(st.lists(st.none() | FINITE, min_size=2, max_size=6)),
        folds_same_sign=draw(st.integers(0, 6)),
        staleness={"a": draw(st.floats(0, 1))},
        in_sample_fit=draw(st.booleans()),
        clock_bound=draw(st.booleans()),
        catch_up=None
        if kind != "catch_up"
        else CatchUpStats(
            beta=draw(st.none() | FINITE),
            closed=draw(st.integers(0, 1000)),
            stopped=draw(st.integers(0, 1000)),
            capped=draw(st.integers(0, 1000)),
            hold_median_s=draw(st.floats(0, 86_400)),
            hold_p90_s=draw(st.floats(0, 86_400)),
        ),
        condition=draw(condition_stats()) if kind == "condition" else None,
        judged=judged,
        reason=None if judged in (None, "pass") else draw(SAFE_TEXT),
    )


@st.composite
def screen_results(draw: st.DrawFn) -> ScreenResult:
    start = draw(st.dates(min_value=date(2020, 1, 1), max_value=date(2026, 1, 1)))
    cells = draw(st.lists(screen_cells(), max_size=4))
    declared = draw(st.booleans())
    return ScreenResult(
        screen=draw(HYP_IDS),
        sha="a" * 64,
        snapshot="b" * 64,
        version="0.14.0+0123456789ab",
        window=DateWindow(start=start, end=start + timedelta(days=30)),
        hyp=draw(st.none() | HYP_IDS),
        draws=draw(st.integers(99, 99_999)),
        folds=draw(st.integers(2, 8)),
        assumption=draw(st.none() | st.just("sessions are roughly independent of each other")),
        assumptions=draw(
            st.lists(
                st.sampled_from(
                    [
                        "sessions are roughly independent of each other",
                        "blocks of 20 sessions are roughly independent of each other",
                    ]
                ),
                max_size=3,
            )
        ),
        created_at=datetime(2026, 10, 5, 1, 2, 3, tzinfo=UTC),
        wall_s=draw(st.floats(0, 1e5)),
        peak_mem_gb=draw(st.floats(0, 64)),
        series=[
            SeriesRead(
                instrument="DEMO.SIM",
                type="bar",
                resolution="1h",
                legs=["a"],
                timestamps="exchange",
            ),
            *draw(
                st.lists(
                    st.just(
                        SeriesRead(
                            instrument="DEMO.SIM",
                            type="kanso_state_tape",
                            legs=["regime"],
                            timestamps="unknown",
                        )
                    ),
                    max_size=1,
                )
            ),
        ],
        cells=cells,
        summary=Summary(
            declared=declared,
            worth_a_lane=draw(st.booleans()) if declared else None,
            passed=draw(st.integers(0, 9)),
            best=[cell.key for cell in cells[:1]],
        ),
    )


INSTRUMENT_IDS = st.from_regex(r"\A[A-Z]{1,5}\.[A-Z]{4}\Z")
SUPPORT_NAMES = ("real", "positive", "nonnegative", "binary")
FUNCTIONAL_NAMES = ("mean", "quantile", "probability")
EVALUATES = ("backtest", "forecast")


@st.composite
def target_refs(draw: st.DrawFn, instrument: str | None = None) -> TargetRef:
    return TargetRef(
        instrument=instrument or draw(INSTRUMENT_IDS),
        quantity=draw(CATALOGUE_IDS),
        params=draw(PARAMS),
    )


@st.composite
def quantiles(draw: st.DrawFn) -> Quantile:
    level = draw(st.floats(min_value=0, max_value=1, exclude_min=True, exclude_max=True))
    return Quantile(quantile=level)


@st.composite
def decisions(draw: st.DrawFn) -> Decision:
    return Decision(before_close=draw(durations()))


@st.composite
def panel_specs(draw: st.DrawFn, instrument: str | None = None) -> PanelSpec:
    others = draw(st.lists(INSTRUMENT_IDS, max_size=3))
    instruments = list(dict.fromkeys([instrument, *others] if instrument else others or ["A.XNAS"]))
    return PanelSpec(
        grid=draw(durations()),
        instruments=instruments,
        extended=draw(st.lists(st.sampled_from(instruments), max_size=3, unique=True)),
        daily=draw(st.lists(INSTRUMENT_IDS, max_size=3, unique=True)),
        signals=draw(st.lists(CATALOGUE_IDS, max_size=3, unique=True)),
    )


@st.composite
def families(draw: st.DrawFn) -> Family:
    return Family(id=draw(HYP_IDS), size=draw(st.integers(1, 1000)))


@st.composite
def forecast_specs(draw: st.DrawFn) -> ForecastSpec:
    """A block whose decision lead is a whole number of its panel's slots."""
    instrument = draw(INSTRUMENT_IDS)
    panel = draw(panel_specs(instrument))
    lead = parse_duration(panel.grid) * draw(st.integers(1, 30))
    return ForecastSpec(
        target=draw(target_refs(instrument)),
        functional=draw(st.sampled_from(["mean", "probability"]) | quantiles()),
        horizons=sorted(draw(st.sets(st.integers(1, MAX_HORIZON), min_size=1))),
        decision=Decision(before_close=render_duration(lead)),
        panel=panel,
        family=draw(st.none() | families()),
    )


@st.composite
def forecast_hypotheses(draw: st.DrawFn, classified: bool | None = None) -> Hypothesis:
    """A forecast hypothesis of any block the file alone admits — a mean, a quantile or a
    probability — warmed past the naive library's longest window, beside nothing that trades,
    reading bars and some of its signals."""
    spec = draw(forecast_specs())
    horizon = draw(durations())
    if classified is None:
        classified = draw(st.booleans())
    signals = (
        draw(st.lists(st.sampled_from(spec.panel.signals), unique=True))
        if spec.panel.signals
        else []
    )
    return Hypothesis(
        id=draw(HYP_IDS),
        title=draw(SAFE_TEXT),
        thesis=draw(SAFE_TEXT),
        mechanism="vol",
        universe=list(dict.fromkeys([spec.target.instrument, *spec.panel.instruments])),
        horizon=horizon,
        resolution="1m",
        data_requirements=["bar", *[name for name in signals if name != "bar"]],
        windows=draw(windows(horizon)),
        warmup=Warmup(sessions=NAIVE_HISTORY + max(spec.horizons) + draw(st.integers(0, 100))),
        forecast=spec,
        prior_trials=draw(st.none() | prior_trials()),
        construct=ConstructRef(id="forecast") if classified else None,
        objective=ObjectiveRef(
            id="skill_squared",
            params=ObjectiveParams(min_delta=draw(st.floats(0, 1)), k_se=draw(st.floats(0.5, 3))),
        )
        if classified
        else None,
        constraints=[ConstraintRef(id="strategy_integrity")] if classified else None,
    )


@st.composite
def quantity_items(draw: st.DrawFn) -> QuantityItem:
    """A catalogue entry of any shape the schema admits: typed choices, ranges and defaults."""
    names = draw(st.lists(IDENTIFIERS.filter(lambda name: name != "span"), max_size=4, unique=True))
    params = {
        name: draw(st.sampled_from(["int", "float", "bool", "duration", "str", "signal"]))
        for name in names
    }
    choices: dict[str, list[bool | int | float | str]] = {}
    ranges: dict[str, tuple[int | float | str, int | float | str]] = {}
    defaults: dict[str, bool | int | float | str] = {}
    for name, kind in params.items():
        values = _quantity_values(draw, kind)
        if kind in NUMERIC and draw(st.booleans()):
            low, high = sorted(values[:2], key=_magnitude)
            ranges[name] = (low, high)
            if draw(st.booleans()):
                defaults[name] = low
        elif kind != "bool" and draw(st.booleans()):
            choices[name] = list(dict.fromkeys(values))
            if draw(st.booleans()):
                defaults[name] = choices[name][0]
        elif draw(st.booleans()):
            defaults[name] = values[0]
    if draw(st.booleans()):
        params["span"] = "str"
        choices["span"] = ["day", "through"]
        additive = draw(st.booleans())
    else:
        additive = False
    return QuantityItem(
        id=draw(CATALOGUE_IDS),
        description=draw(SAFE_TEXT),
        params=params,
        choices=choices,
        ranges=ranges,
        defaults=defaults,
        support=draw(st.lists(st.sampled_from(SUPPORT_NAMES), min_size=1, unique=True)),
        partial=draw(st.booleans()),
        additive=additive,
        impl="kanso.forecast.targets." + draw(IDENTIFIERS),
    )


@st.composite
def naive_items(draw: st.DrawFn) -> NaiveItem:
    """A library member of any shape the schema admits: functionals and supports that pair, what
    it reads, and a window or a fallback only beside the input they qualify."""
    functionals = draw(
        st.lists(st.sampled_from(["mean", "quantile", "probability"]), min_size=1, unique=True)
    )
    supports = []
    if "probability" in functionals:
        supports.append("binary")
    if set(functionals) - {"probability"}:
        supports += draw(
            st.lists(st.sampled_from(["real", "positive", "nonnegative"]), min_size=1, unique=True)
        )
    reads = draw(st.lists(st.sampled_from(["history", "partial", "scale"]), unique=True))
    history = "history" in reads
    return NaiveItem(
        id=draw(CATALOGUE_IDS),
        description=draw(SAFE_TEXT),
        functionals=functionals,
        supports=supports,
        quantities=draw(st.lists(CATALOGUE_IDS, max_size=2, unique=True)),
        reads=reads,
        partial_optional="partial" in reads and draw(st.booleans()),
        day_only=history and draw(st.booleans()),
        window=draw(st.none() | st.integers(1, 1000)) if history else None,
        params=draw(PARAMS),
        impl="kanso.forecast.naive." + draw(IDENTIFIERS),
    )


def _quantity_values(draw: st.DrawFn, kind: str) -> list[bool | int | float | str]:
    """Two or more values a parameter of `kind` admits."""
    if kind == "int":
        return draw(st.lists(st.integers(-1000, 1000), min_size=2, max_size=4))
    if kind == "float":
        return draw(st.lists(FINITE, min_size=2, max_size=4))
    if kind == "bool":
        return [draw(st.booleans())]
    if kind == "duration":
        return draw(st.lists(durations(), min_size=2, max_size=4))
    return draw(st.lists(IDENTIFIERS, min_size=2, max_size=4))


def _magnitude(value: bool | int | float | str) -> float:
    return parse_duration(value).total_seconds() if isinstance(value, str) else float(value)
