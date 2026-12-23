"""The decision panel: everything a forecaster may read, placed where it became public.

The parent builds one panel for a window and its warmup prefix, and a forecaster's child is
handed it one decision instant at a time. `build` reads it from the catalog and nothing else
reads a point a forecaster is handed, so what follows is the whole of what a forecaster can ever
be told, and when.

**Sessions.** The panel's sessions are the days the target instrument's calendar
(`kanso.data.closures`) holds open: the `warmup` such days before the window's first day,
then every one inside the window. A day the calendar holds open but the catalog leaves with
no regular bar of the target is a *missing* session: it keeps its row, empty, is listed in
`Panel.missing`, and nothing is imputed into it. So is a full day whose stream ends where an
early close's does (below), which keeps the bars it has. No minimum bar count filters any other.
A window, or a warmup, reaching past the span the calendar holds its days and closes for is
refused: outside it no close is known, and a close is never guessed.

**Decision instants.** Session `t` opens at the calendar's hours on its date and closes at
`Calendar.close_at` — 16:00 New York on a full day, 13:00 on an early close — and its decision
instant is that close less the declared lead, `τ_t = close_at(t) − before_close`, never an
instant read off the data. The slot grid starts at each session's open, and `panel.grid` must
divide every session in the panel and the lead must be a whole number of slots shorter than
it, so each decision falls on its session's grid and no slot holds points from both sides of
it.

**The sessions ahead.** For every session the panel keeps the next `max(horizons)` sessions
after it — each one's date, scheduled open and scheduled close, early closes among them — on the
calendar as it was published in advance (`Calendar.closed_in_advance`,
`Calendar.close_in_advance`), read off it and never off the data (`Panel.schedule`), which a
forecaster reads at that origin (`kanso.forecast.history.History.schedule`). A day the exchanges
closed, or closed early, by a decision of their own outside their standing rule is a full session
there: 2018-12-05, closed by an order of 2018-12-01, is named as one by every origin before it,
because a schedule that skipped it would tell an origin of 2018-11-28 what no one knew until
three days later. So the sessions an origin is told lie ahead are the standing rule's, and the
session a horizon counts, the market's next actual one, can fall later than the one named. The
last sessions of the window name sessions after it, which the calendar states as it states every
other: no point of them is read. A window whose last session would name one past the span the
calendar holds its closes for is refused, naming the last session it may end on.

**Slots, by `ts_init` alone.** Every `panel.instruments` member is placed on the target's
grid: slot `k` of session `t` holds the bars whose `ts_init` lies in `(open + k·slot,
open + (k+1)·slot]` — its open is the first bar's, its high and low the extremes, its close the
last bar's, its volume their sum taken in `ts_init` order, its stamp the largest `ts_init` —
exactly as `kanso.forecast.targets.Bars` reads them. A bar belongs to the session whose
`(open, close]` holds its `ts_init`; one stamped after the close — the closing cross, the
trading after an early close, the evening — or on a day that is no session of the target's
calendar, is no bar of any slot. So a point whose `ts_event` lies before a decision and whose
`ts_init` lies after it is in a slot after the decision, and is handed to no forecaster at
that origin. Another instrument is read as of the target's slot instants: its bars fall in the
same slots by their own `ts_init`, whatever its own calendar.

**Bars outside the sessions.** The bars no session holds are left out, but for an instrument the
block names in `panel.extended`: it keeps them as they printed (`Bars.extended`), each at the bar
size the panel reads, in the panel's share basis, and a forecaster is handed each at the first
decision at or after its `ts_init`, as it is handed a daily bar. Every one between a close and the
next open is public by the next session's decision and after the last one's, so which origin first
reads it is no question of the grid. With each session is kept the instant its trade date ends,
20:00 New York on its date (`Calendar.extended`): what `hours: all` reads a session's high and low
up to (`kanso.forecast.targets`). The bars kept are those of the panel's own trade dates: the reads
begin at a UTC midnight, in winter an hour before the first one does, and what printed in that hour
is the evening of a session the panel does not hold. An instrument named there that holds no such
bar in the whole panel is refused, since a store of regular hours alone would pass for a market that
traded in none. Where the target reads `hours: all`, a session whose trade date holds no bar in a
stretch its market trades — the night session before it, from the calendar's first
(`Calendar.night_before`) to 04:00; the morning, to the open; and, where the panel reads to the end
of it, the evening after the close — is a missing session too, and keeps the bars it has: a high
over part of a trade date is not that date's. A thin name that did not trade in one is told from a
store that lacks it by nothing, so those sessions are left unscored. A panel that names nothing
there holds the bytes, and the sha, it held before the key existed.

**The share basis of the panel's first session.** kanso adjusts no price series: the catalog
keeps every price as printed, in the share count in force when it printed. The panel states
every price of an instrument in the shares of the panel's first session: a bar's open, high,
low and close are multiplied, and its volume divided, by `splits.restating(schedule,
first_open, ts_event)` — the product of the ratios of the instrument's scheduled splits that
take effect after the first session opens and at or before the instant the bar printed, as the
runner restates a price by the instant it printed. A bar that printed before the first session
opened — the daily bar of the session before it, which the reads hold — is divided instead by
`splits.restating(schedule, ts_event, first_open)`, so a split taking effect on the first
session's date states it in that session's shares too. So a split rescales only the points
that printed at or after it, a panel read to a later window end holds the earlier rows byte for
byte, and what a forecaster was handed at an origin never changes with the window's end. Beside
the prices the panel keeps each instrument's `basis` at every session — what a panel price is
divided by to be quoted in the shares held at the session's decision instant,
`splits.restating(schedule, first_open, τ_t)` — which a forecaster reads at that origin
(`kanso.forecast.history.History.basis`); it reads only the splits taking effect by `τ_t`, so it
too is the same whatever the window's end.

A split the store's corporate actions hold for an instrument the panel reads, taking effect
from the first session's date to the window's end, and the instrument's schedule does not, is
refused (`splits.unscheduled`) whether or not `corporate_action` is among the signals: every
read takes the actions too. The runner reads them only where a hypothesis requires them, but a
forecast can require the type only as a signal, which a panel of several instruments carrying
actions cannot declare (a signal is one series, below), and a split no schedule holds is a jump
in every price an outcome is computed from. A store that holds no corporate action has told
kanso of none, and nothing is refused.

**Daily bars and signals, as of each decision.** A `panel.daily` instrument's 1-DAY bars are
kept with their `ts_init` and, for each session, how many of them were public by its decision
instant (`Daily.seen`): a US equity's daily bar is stamped at the next New York midnight, and
from 2026-12-07 at 21:00 on its own date, both after its close, so at `τ_t` the last seen is
session `t−1`'s. A declared signal is a custom type, and each of its
numeric fields is read as of every decision instant — the field of the point with the largest
`ts_init` at or before it, of several at one instant the last the catalog hands over, and none
before the first such point — through `kanso.nautilus.backtest._custom_points`, the reader a
card's custom series comes through, for the panel's instruments and the market. A signal is one
series: a type whose points are filed under more than one of them is refused, because a field
read as of an instant must name the point it came from.

**The calendar is checked against the stream.** The panel times every session off the calendar
and never off the data, so a calendar the target's bars contradict is refused rather than read.
Each of three readings dates a bar by the minute it opened — its `ts_event` less the bar size,
the instant a vendor's aggregate states — and each rests on a reading of every 1m series the US
equity early-close record (`tests/data/catalog/fixtures/us_equity_early_closes.txt`) holds: IGW
from 2003-09-10 to 2010-10-14, INTC from 2010-11-01 to 2023-12-29, SPY from 2011-01-03 to
2023-12-29 and from 2024-12-13 to 2026-12-11, SOXL from 2022-11-01 to 2026-11-25.

* A bar that opened in the regular hours, 09:30 to 16:00, of a day the calendar holds closed is
  refused, naming the day. The hours and not the whole day, because the aggregates carry
  overnight trading: SPY printed 130 bars opening 21:00 to 23:59 New York on Sunday 2026-12-06,
  the one closed day any series printed on, and no bar of any opened inside a closed day's
  regular hours (`tests/forecast/fixtures/us_equity_closed_days.txt`).
* On an early close, the session is refused when the bars opening 13:15 to 15:59 carry a tenth
  or more of their volume and that of the bars opening 09:30 to 12:59 together — the record's
  own rule for calling a session early. Not any bar after the close: the aggregates carry the
  trading after an early close too. SPY printed 177 bars from 13:01 to 15:59 on 2026-11-27,
  those opening from 13:15 holding 0.046 of that volume; IGW printed to 13:09 on 2006-11-24 and
  SPY to 13:03 on 2014-07-03. 0.046 is the largest share on any early close measured; the
  smallest on a full day of a liquid series is 0.1976, SOXL's on 2024-08-14.
* On a full day, a session holding a regular bar but none opening from 13:15 to 15:59 ended
  where an early close's does, and is a missing session, not a refusal. Every full day of every
  series measured held such a bar, IGW's too, whose share after 13:15 fell to 0.0142 on
  2008-02-26 — which is why a full day is read by a bar's presence and not by the share — but a
  stream can lack one with the calendar right: a halt not lifted that day, an afternoon a thin
  name did not trade, a vendor's outage. Bars present where the calendar says the market was
  shut contradict it and are refused; bars absent are listed, as a session with none is. A
  calendar that holds no early close states no such hour, and its full days are not read so.

**Every price of the target is above zero.** `σ̂` and every price quantity take the log of
the target's prices, and the log of a price at or below zero is no number a forecast can be
scored against: a session whose target bar states one is refused, naming the day.

**Reads.** Every bar is read through `kanso.screen.sessions.span_series`, the reader screens and,
through `market_points`, cards share, and every custom point — a signal's, a corporate action's —
through `kanso.nautilus.backtest._custom_points`, the reader a card's custom series comes through; a
calendar month at a time unless the caller cuts the span otherwise, each read turned into arrays
before the next, and every read clamped to `[the first session's date 00:00Z, the window's end + 1
00:00Z)`: nothing before the warmup's first midnight and nothing past the window is ever read. A US
session lies inside its own UTC date, so the clamp holds every slot of every session, and the daily
bar a session closes, stamped after its date's last midnight, is never needed by it. It ends at
19:00 or 20:00 New York on the window's last date, so that session's trade date is never read to its
end. The panel is the same however the span is cut.

**`panel_sha`.** The sha256 of the panel's whole content — the builder's version `BUILDER`, the
target, the instruments, the grid, the bar size, the lead, the window, the warmup, the sessions
and every array, the bases and the sessions ahead among them, little-endian, and the bars outside
the sessions where the block names an instrument in `extended` — so two panels with one sha hold
the same bytes. `BUILDER` moves whenever this module would place one point
differently.

NautilusTrader facts relied on (nautilus_trader 1.231.0): a `Bar` read back from the catalog
carries `open`, `high`, `low` and `close` as `Price` and `volume` as `Quantity`, each of which
`float` reads, and `ts_event` and `ts_init` as integer nanoseconds the engine keeps
independently — it accepts a bar whose `ts_init` precedes its `ts_event`, so `ts_init >=
ts_event` is kanso's own invariant, refused at write by `kanso.data.publication`; a query of
bars or of a custom type filters on `ts_init` inclusively at both ends and orders by it; a
custom point read back arrives wrapped in `CustomData`, whose `data` is the point and which
carries the point's `ts_init` and `ts_event` (`kanso.nautilus.facts`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Final
from zoneinfo import ZoneInfo

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.run import NS_PER_SECOND, day_of, midnight_ns
from kanso.data.closures import Calendar, calendar_of
from kanso.data.loaders.csv_parquet import _custom_fields
from kanso.data.types import BUILTIN_TYPES, CorporateAction, resolve_type
from kanso.data.types.corporate_action import TYPE_ID
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast.targets import NO_STAMP, Bars, Extended, Signal, all_hours
from kanso.nautilus import backtest, splits
from kanso.schemas.duration import parse_duration
from kanso.screen.sessions import FIELDS, Series, span_series
from kanso.screen.signals import NUMBERS, Day, join

if TYPE_CHECKING:
    from kanso.schemas.forecast import ForecastSpec

Array = NDArray[np.float64]
Ints = NDArray[np.int64]
Span = tuple[int, int]
Reads = Callable[[Span], Sequence[Span]]
FiledUnder = tuple[str, str, str | None]
"""A series as a dataset of it is filed: its instrument, its type and its resolution."""
Seen = Callable[[FiledUnder, Ints, Ints], None]
"""Handed a series and the `ts_init`s and `ts_event`s of the points read of it."""

BUILDER: Final = 1
"""The version of the arithmetic that places a point in a panel; a panel's sha pins it."""

DAILY: Final = "1d"
"""The bar size a `panel.daily` instrument is read at."""

LATE_FROM: Final = timedelta(minutes=15)
"""How long after an early close the afternoon the stream is checked over begins: the record
measured from 13:15, leaving out the closing cross and the prints reported in the minutes after
it."""

LATE_SHARE: Final = 0.10
"""The share of a session's volume, opening from `LATE_FROM` after an early close to the full
day's close, at and above which a stream trades a full afternoon: the record's cut."""


@dataclass(frozen=True, eq=False)
class Daily:
    """One `panel.daily` instrument's 1-DAY bars: `ohlcv` is bars × (open, high, low, close,
    volume) in the panel's share basis, `stamps` each bar's `ts_init`, never decreasing, and
    `seen[t]` how many of them had become public by session `t`'s decision instant."""

    ohlcv: Array
    stamps: Ints
    seen: Ints


@dataclass(frozen=True, eq=False)
class Panel:
    """A decision panel: the sessions, every instrument's slots, daily bars and signals.

    `days` are the sessions' dates, the first `warmup` of them before the window; `bars` holds each
    `panel.instruments` member on the target's slot grid, in the order the block names them, with
    its bars outside the sessions where `panel.extended` names it; `daily` each `panel.daily`
    instrument; `signals` each declared signal's numeric fields, keyed by type and field, as of each
    decision instant; `missing` the sessions the target holds no regular bar in, the full days its
    stream ends in as an early close's does and, for a target of whole trade dates, those `clipped`:
    holding no bar in a stretch their market trades outside regular hours; `span` the `[start, end)`
    every read was clamped to; `grid` the slot as the block spells it; `basis` each
    `panel.instruments` and `panel.daily` member's divisor of a panel price into the shares held at
    each session's decision instant; `schedule` sessions × `max(horizons)` × (proleptic ordinal of
    the date, scheduled open, scheduled close), the next sessions after each on the calendar as
    published in advance; `sha` the panel's content address.
    """

    target: str
    window: tuple[date, date]
    warmup: int
    days: tuple[date, ...]
    span: Span
    bars: Mapping[str, Bars]
    daily: Mapping[str, Daily]
    signals: Mapping[tuple[str, str], Signal]
    missing: NDArray[np.bool_]
    clipped: NDArray[np.bool_]
    grid: str
    basis: Mapping[str, Array]
    schedule: Ints
    sha: str

    @property
    def missing_days(self) -> tuple[date, ...]:
        """The dates of the missing sessions."""
        return tuple(day for day, gone in zip(self.days, self.missing, strict=True) if gone)


def months(span: Span) -> list[Span]:
    """`[start, end)` cut at the first midnight UTC of every calendar month inside it."""
    found: list[Span] = []
    start, end = span
    while start < end:
        day = day_of(start)
        following = midnight_ns(date(day.year + day.month // 12, day.month % 12 + 1, 1))
        found.append((start, min(following, end)))
        start = following
    return found


def build(
    catalog: Any,
    spec: ForecastSpec,
    window: tuple[date, date],
    *,
    resolution: str,
    warmup: int,
    reads: Reads = months,
    seen: Seen | None = None,
) -> Panel:
    """The decision panel of `spec` over `window` and the `warmup` sessions before it.

    `resolution` is the bar size every `panel.instruments` member is read at, which
    `panel.grid` must be a whole multiple of. `reads` cuts the clamped span into the reads it is
    made in, in order and end to end; the panel is the same however it is cut. `seen` is handed
    every point read of a bar series or a signal, a read at a time, an instrument's slot bars and
    its daily ones as two series and an instrument of `""` being the whole market: how a caller
    learns how far behind its event each became public. The panel
    and its sha are the same with it and without it.
    """
    target = spec.target.instrument
    slot = _ns(spec.panel.grid, "forecast.panel.grid")
    bar = _ns(resolution, "resolution")
    lead = _ns(spec.decision.before_close, "forecast.decision.before_close")
    if slot % bar:
        raise ValidationError(
            f"forecast.panel.grid: {spec.panel.grid} is not a whole number of the {resolution} "
            "bars the panel reads",
            remedy="state a grid that is a whole multiple of the hypothesis's resolution",
        )
    names = list(dict.fromkeys([*spec.panel.instruments, *spec.panel.daily]))
    held = _definitions(catalog, names)
    calendar = _calendar(held[target], target)
    days = _sessions(calendar, window, warmup)
    opens, closes, decisions = _instants(calendar, days, slot, lead, spec)
    schedule = _schedule(calendar, days, max(spec.horizons))
    span = (midnight_ns(days[0]), midnight_ns(window[1] + timedelta(days=1)))
    first = int(opens[0])
    width = int(((closes - opens) // slot).max())
    ends = _ends(calendar, days, target) if spec.panel.extended else None
    since = _since(calendar, days[0]) if spec.panel.extended else 0
    slots = {
        name: _Slots(
            opens,
            closes,
            slot,
            width,
            _basis(held[name], first),
            ends if name in spec.panel.extended else None,
            since,
        )
        for name in spec.panel.instruments
    }
    daily = {name: _Dailies(_basis(held[name], first)) for name in spec.panel.daily}
    audit = _Audit(calendar, days[0], window[1], bar)
    signals = _Signals(spec.panel.signals, names)
    definitions = [held[name] for name in names]
    for start, end in _cut(reads, span):
        actions = backtest._custom_points(catalog, CorporateAction, names, start, end - 1)
        splits.unscheduled(definitions, actions, (days[0], window[1]))
        for name, placed in slots.items():
            series = span_series(catalog, held[name], "bar", resolution, (start, end), FIELDS)
            placed.take(series)
            _hand(seen, name, resolution, series)
            if name == target:
                audit.take(series)
        for name, kept in daily.items():
            series = span_series(catalog, held[name], "bar", DAILY, (start, end), FIELDS)
            kept.take(series)
            _hand(seen, name, DAILY, series)
        signals.take(catalog, start, end, seen)
    bars = {
        name: placed.bars(opens, closes, decisions, span[1] - 1) for name, placed in slots.items()
    }
    _priced(target, days, bars[target])
    _printed(bars, days)
    empty = ~np.any(bars[target].stamps != NO_STAMP, axis=1)
    clipped = np.zeros(len(days), dtype=bool)
    if all_hours(spec.target.params) and bars[target].extended is not None:
        clipped = _clipped(calendar, days, bars[target]) & ~empty
    missing = empty | audit.check(target, days, empty) | clipped
    found = {name: kept.daily(decisions) for name, kept in daily.items()}
    read = signals.read(decisions)
    basis = {name: _basis(held[name], first)(decisions) for name in names}
    return Panel(
        target=target,
        window=window,
        warmup=warmup,
        days=tuple(days),
        span=span,
        bars=bars,
        daily=found,
        signals=read,
        missing=missing,
        clipped=clipped,
        grid=spec.panel.grid,
        basis=basis,
        schedule=schedule,
        sha=_sha(
            spec,
            resolution,
            window,
            warmup,
            days,
            span,
            bars,
            found,
            read,
            missing,
            basis,
            schedule,
        ),
    )


def _ns(text: str, field: str) -> int:
    """A duration in nanoseconds; a resolution that is no duration is refused naming it."""
    span = parse_duration(text, field)
    return (span.days * 86_400 + span.seconds) * NS_PER_SECOND


def _instant(day: date, clock: time, zone: ZoneInfo) -> int:
    """The instant a clock time on `day` in `zone` names, in nanoseconds, exactly."""
    return int(datetime.combine(day, clock, tzinfo=zone).timestamp()) * NS_PER_SECOND


def _definitions(catalog: Any, names: Sequence[str]) -> dict[str, Any]:
    """The store's definition of every instrument the panel reads; one missing is refused."""
    held = {str(item.id): item for item in catalog.instruments(instrument_ids=list(names))}
    missing = [name for name in names if name not in held]
    if missing:
        raise PreconditionError(
            f"forecast.panel: the store holds no definition for {', '.join(missing)}",
            remedy="run `kanso data instruments resolve` for them, then `kanso data snapshot`",
        )
    return held


def _calendar(definition: Any, target: str) -> Calendar:
    """The target's calendar, which must hold its market's regular hours."""
    found = calendar_of(definition)
    if found is None or found.hours is None:
        raise ValidationError(
            f"forecast.target.instrument: kanso holds no calendar with session hours for "
            f"{target}'s market, so no session of it has a close to decide before",
            remedy="forecast an instrument of a market kanso holds hours for: a US equity",
        )
    return found


def _sessions(calendar: Calendar, window: tuple[date, date], warmup: int) -> list[date]:
    """The `warmup` days the calendar holds open before the window, then the window's own."""
    if window[1] < window[0]:
        raise ValidationError(f"window: {window[0]}..{window[1]} ends before it starts")
    if window[0] < calendar.first or window[1] > calendar.last:
        raise PreconditionError(
            f"window: {window[0]}..{window[1]} reaches past {calendar.first}..{calendar.last}, "
            "the span the calendar holds its closures and closes for",
            remedy=f"declare a window inside {calendar.first}..{calendar.last}",
        )
    before: list[date] = []
    day = window[0]
    while len(before) < warmup:
        day -= timedelta(days=1)
        if day < calendar.first:
            raise PreconditionError(
                f"warmup: {warmup} session(s) before {window[0]} reach past {calendar.first}, "
                f"the first day the calendar holds closures and closes for; it holds "
                f"{len(before)} before the window",
                remedy=f"lower warmup.sessions to {len(before)} or less, or start the window later",
            )
        if not calendar.closed(day):
            before.append(day)
    inside = [
        window[0] + timedelta(days=offset)
        for offset in range((window[1] - window[0]).days + 1)
        if not calendar.closed(window[0] + timedelta(days=offset))
    ]
    if not inside:
        raise PreconditionError(
            f"window: {window[0]}..{window[1]} holds no session of the target's market",
            remedy="declare a window that holds a day the market opens",
        )
    return [*reversed(before), *inside]


def _instants(
    calendar: Calendar, days: Sequence[date], slot: int, lead: int, spec: ForecastSpec
) -> tuple[Ints, Ints, Ints]:
    """Each session's open, close and decision instant, the decision on the session's grid."""
    assert calendar.hours is not None
    zone = ZoneInfo(calendar.zone)
    opens = np.array([_instant(day, calendar.hours[0], zone) for day in days], dtype=np.int64)
    closes = np.array(
        [int(_closing(calendar, day).timestamp()) * NS_PER_SECOND for day in days],
        dtype=np.int64,
    )
    lengths = closes - opens
    uneven = np.flatnonzero(lengths % slot)
    if uneven.size:
        day = days[int(uneven[0])]
        raise ValidationError(
            f"forecast.panel.grid: {spec.panel.grid} does not divide the session of {day}, "
            f"{_minutes(int(lengths[uneven[0]]))} long, so its close would fall inside a slot",
            remedy="state a grid that divides every session the window holds, e.g. 30m, which "
            "divides a full day's 6h30 and an early close's 3h30",
        )
    short = np.flatnonzero(lengths <= lead)
    if short.size:
        day = days[int(short[0])]
        raise ValidationError(
            f"forecast.decision.before_close: {spec.decision.before_close} decides at or before "
            f"the open of the session of {day}, {_minutes(int(lengths[short[0]]))} long",
            remedy="state a before_close shorter than the window's shortest session",
        )
    return opens, closes, closes - lead


def _ends(calendar: Calendar, days: Sequence[date], target: str) -> Ints:
    """The instant each session's trade date ends, which a calendar without such hours has not."""
    if calendar.extended is None:
        raise ValidationError(
            f"forecast.panel.extended: kanso holds no hours outside the regular session for "
            f"{target}'s market, so no trade date of it has an end",
            remedy="drop forecast.panel.extended, or forecast an instrument of a market kanso "
            "holds them for: a US equity",
        )
    zone, last = ZoneInfo(calendar.zone), calendar.extended[1]
    return np.array([_instant(day, last, zone) for day in days], dtype=np.int64)


def _since(calendar: Calendar, first: date) -> int:
    """The instant the trade date of the panel's first session, `first`, begins, or the zero
    before every read where the session before it is not the day before. In winter the reads begin
    at 19:00 New York on that evening, an hour of which is the session before's."""
    eve = first - timedelta(days=1)
    if calendar.closed(eve):
        return 0
    assert calendar.extended is not None  # `_ends` refused a calendar without such hours
    return _instant(eve, calendar.extended[1], ZoneInfo(calendar.zone))


def _printed(bars: Mapping[str, Bars], days: Sequence[date]) -> None:
    """Refuse an instrument of `panel.extended` that holds no bar outside the sessions."""
    for name, placed in bars.items():
        if placed.extended is not None and not len(placed.extended.stamps):
            raise PreconditionError(
                f"{name}: forecast.panel.extended names it, and the store holds no bar of it "
                f"outside regular hours from {days[0]} to {days[-1]}",
                remedy=f"load {name}'s bars of the whole day with `kanso data load --loader ID "
                "--spec FILE`, then `kanso data snapshot`, or drop it from forecast.panel.extended",
            )


def _clipped(calendar: Calendar, days: Sequence[date], bars: Bars) -> NDArray[np.bool_]:
    """The sessions whose trade date holds no bar in a stretch its market trades outside regular
    hours: the night before it where the calendar opens one, the morning to its open, and the
    evening after its close where the reads go to the end of it."""
    held = bars.extended
    assert held is not None and calendar.extended is not None
    zone, first = ZoneInfo(calendar.zone), calendar.extended[0]
    dawn = np.array([_instant(day, first, zone) for day in days], dtype=np.int64)
    nights = [calendar.night_before(day) for day in days]
    opened = np.array(
        [
            dawn[n] if night is None else int(night.timestamp()) * NS_PER_SECOND
            for n, night in enumerate(nights)
        ],
        dtype=np.int64,
    )

    def none(after: Ints, to: Ints) -> NDArray[np.bool_]:
        """Where no bar's stamp lies in `(after, to]`."""
        reach = (np.searchsorted(held.stamps, edge, side="right") for edge in (after, to))
        return np.equal(*reach)

    night = none(opened, dawn) & (opened < dawn)
    evening = none(bars.closes, held.ends) & (held.ends <= bars.through)
    return night | none(dawn, bars.opens) | evening


def _priced(target: str, days: Sequence[date], bars: Bars) -> None:
    """Refuse a session whose target bar states a price at or below zero, and a trade date one
    outside regular hours does."""
    unpriced = np.flatnonzero(np.any(bars.ohlcv[..., :4] <= 0, axis=(1, 2)))
    if bars.extended is not None:
        low = np.any(bars.extended.ohlcv[:, :4] <= 0, axis=1)
        of = np.searchsorted(bars.extended.ends, bars.extended.stamps[low], side="left")
        unpriced = np.union1d(unpriced, np.minimum(of, len(days) - 1))
    if unpriced.size:
        day = days[int(unpriced[0])]
        raise PreconditionError(
            f"{target}: a bar of {day} states a price at or below zero, and the target's prices "
            "are read by their log",
            remedy=_RELOAD.format(target=target, day=day)
            + "; if the source stands by it, forecast another instrument",
        )


def _schedule(calendar: Calendar, days: Sequence[date], reach: int) -> Ints:
    """Sessions × `reach` × (ordinal, open, close): the next `reach` sessions after each of
    `days` on the calendar as published in advance (`Calendar.closed_in_advance`,
    `Calendar.close_in_advance`), those after the last of them too."""
    ahead = [
        day
        for day in (days[0] + timedelta(days=n) for n in range((days[-1] - days[0]).days + 1))
        if not calendar.closed_in_advance(day)
    ]
    later = 0
    day = days[-1]
    while later < reach:
        day += timedelta(days=1)
        if day > calendar.last:
            raise PreconditionError(
                f"window: its last session, {days[-1]}, names the {reach} session(s) after it "
                f"its forecasts are for, and the calendar holds its closes only to "
                f"{calendar.last}, {later} session(s) after it",
                remedy=f"end the window on {_latest(calendar, reach)} or earlier",
            )
        if not calendar.closed_in_advance(day):
            ahead.append(day)
            later += 1
    assert calendar.hours is not None
    zone = ZoneInfo(calendar.zone)
    closes = []
    for day in ahead:
        closing = calendar.close_in_advance(day)
        assert closing is not None  # inside the span on file, and open in advance
        closes.append(int(closing.timestamp()) * NS_PER_SECOND)
    every = (
        np.array([day.toordinal() for day in ahead], dtype=np.int64),
        np.array([_instant(day, calendar.hours[0], zone) for day in ahead], dtype=np.int64),
        np.array(closes, dtype=np.int64),
    )
    where = {day: n for n, day in enumerate(ahead)}
    index = np.array([where[day] for day in days])[:, None] + np.arange(1, reach + 1)[None, :]
    return np.stack([column[index] for column in every], axis=-1)


def _latest(calendar: Calendar, reach: int) -> date:
    """The last session a window may end on and still name the `reach` sessions after it
    inside the span the calendar holds closes for."""
    found, day = 0, calendar.last
    while calendar.closed_in_advance(day) or found < reach:
        found += not calendar.closed_in_advance(day)
        day -= timedelta(days=1)
    return day


def _closing(calendar: Calendar, day: date) -> datetime:
    closing = calendar.close_at(day)
    assert closing is not None  # every session lies inside the span on file, and is open
    return closing


def _minutes(span: int) -> str:
    return f"{span // (60 * NS_PER_SECOND)} minutes"


def _cut(reads: Reads, span: Span) -> Sequence[Span]:
    """The reads, checked to run from the span's start to its end, each from where the last
    ended and each ending after it starts, so that none reaches outside the span: the panel is
    the same however a span is cut, never however much of it is read."""
    found = reads(span)
    edges = [span[0], *(end for _, end in found)]
    forward = all(start < end for start, end in found)
    if not forward or [start for start, _ in found] != edges[:-1] or edges[-1] != span[1]:
        raise ValueError(f"reads: {found} does not cut {span} end to end, in order")
    return found


def _basis(instrument: Any, first: int) -> Callable[[Ints], Array]:
    """What each price an instrument printed at a `ts_event` is multiplied by to be stated in
    the shares of the panel's first session, which opens at `first`: `splits.restating` from
    `first` to a print at or after it, and one over `splits.restating` from a print before it
    to `first`. Every print between two consecutive splits takes one factor, and a print at a
    split's own effective instant is the new count's first."""
    schedule = splits.schedule_of(instrument)
    effective = np.array([split.effective_ns for split in schedule], dtype=np.int64)
    instants = [int(effective[0]) - 1 if effective.size else first, *effective.tolist()]
    levels = np.array([_restating(schedule, first, at) for at in instants], dtype=np.float64)
    return lambda printed: levels[np.searchsorted(effective, printed, side="right")]


def _restating(schedule: Sequence[splits.Split], first: int, printed: int) -> float:
    """The factor a price printed at `printed` is stated in the shares held at `first` by."""
    if printed >= first:
        return splits.restating(schedule, first, printed)
    return 1.0 / splits.restating(schedule, printed, first)


def _hand(seen: Seen | None, name: str, resolution: str, series: Series) -> None:
    """Hand `seen` the stamps of one read of `name`'s bars of one size."""
    if seen is not None:
        assert series.ts_event is not None
        seen((name, "bar", resolution), series.ts, series.ts_event)


def _ordered(series: Series) -> tuple[Ints, Ints, Array, Array, Array, Array, Array]:
    """A read's `ts_init`, `ts_event`, open, high, low, close and volume, in `ts_init` order."""
    assert series.ts_event is not None and series.open is not None and series.high is not None
    assert series.low is not None and series.volume is not None
    order = np.argsort(series.ts, kind="stable")
    return (
        series.ts[order],
        series.ts_event[order],
        series.open[order],
        series.high[order],
        series.low[order],
        series.price[order],
        series.volume[order],
    )


class _Slots:
    """One instrument's slots, filled read by read in `ts_init` order, and, where `ends` gives the
    instant each session's trade date ends, its bars outside the sessions stamped after `since`."""

    def __init__(
        self,
        opens: Ints,
        closes: Ints,
        slot: int,
        width: int,
        basis: Callable[[Ints], Array],
        ends: Ints | None = None,
        since: int = 0,
    ) -> None:
        self.ends, self.since = ends, since
        self.outside: list[tuple[Ints, Array]] = []
        self.opens, self.closes, self.slot, self.width, self.basis = (
            opens,
            closes,
            slot,
            width,
            basis,
        )
        size = len(opens) * width
        self.open = np.full(size, np.nan)
        self.high = np.full(size, -np.inf)
        self.low = np.full(size, np.inf)
        self.close = np.full(size, np.nan)
        self.volume = np.zeros(size)
        self.stamps = np.full(size, NO_STAMP, dtype=np.int64)

    def take(self, series: Series) -> None:
        """Place one read's bars in the slots their `ts_init` falls in, in the basis."""
        ts, printed, opened, high, low, close, volume = _ordered(series)
        session = np.searchsorted(self.opens, ts, side="left") - 1
        inside = (session >= 0) & (ts <= self.closes[np.maximum(session, 0)])
        if self.ends is not None:
            factor = self.basis(printed)
            prices = np.column_stack([opened, high, low, close]) * factor[:, None]
            rows = np.column_stack([prices, volume / factor])
            kept = ~inside & (ts > self.since)
            self.outside.append((ts[kept], rows[kept]))
        if not inside.any():
            return
        ts, session = ts[inside], session[inside]
        factor = self.basis(printed[inside])
        flat = session * self.width + (ts - self.opens[session] - 1) // self.slot
        starts = np.flatnonzero(np.r_[True, flat[1:] != flat[:-1]])
        ends = np.r_[starts[1:], len(flat)] - 1
        keys = flat[starts]
        fresh = self.stamps[keys] == NO_STAMP
        self.open[keys[fresh]] = (opened[inside] * factor)[starts[fresh]]
        self.high[keys] = np.maximum(
            self.high[keys], np.maximum.reduceat(high[inside] * factor, starts)
        )
        self.low[keys] = np.minimum(
            self.low[keys], np.minimum.reduceat(low[inside] * factor, starts)
        )
        self.close[keys] = (close[inside] * factor)[ends]
        self.stamps[keys] = ts[ends]
        np.add.at(self.volume, flat, volume[inside] / factor)

    def bars(self, opens: Ints, closes: Ints, decisions: Ints, through: int) -> Bars:
        """The slots as the target arithmetic reads them."""
        present = self.stamps != NO_STAMP
        columns = [self.open, self.high, self.low, self.close, self.volume]
        ohlcv = np.stack([np.where(present, column, np.nan) for column in columns], axis=1)
        shape = (len(opens), self.width)
        extended = None
        if self.ends is not None:
            extended = Extended(
                ohlcv=np.concatenate([rows for _, rows in self.outside]),
                stamps=np.concatenate([ts for ts, _ in self.outside]),
                ends=self.ends,
            )
        return Bars(
            opens=opens,
            closes=closes,
            decisions=decisions,
            slot=self.slot,
            ohlcv=ohlcv.reshape(*shape, 5),
            stamps=self.stamps.reshape(shape),
            through=through,
            extended=extended,
        )


class _Dailies:
    """One `panel.daily` instrument's 1-DAY bars, kept read by read."""

    def __init__(self, basis: Callable[[Ints], Array]) -> None:
        self.basis = basis
        self.reads: list[tuple[Ints, Array]] = []

    def take(self, series: Series) -> None:
        ts, printed, opened, high, low, close, volume = _ordered(series)
        factor = self.basis(printed)
        prices = np.column_stack([opened, high, low, close]) * factor[:, None]
        self.reads.append((ts, np.column_stack([prices, volume / factor])))

    def daily(self, decisions: Ints) -> Daily:
        stamps = np.concatenate([ts for ts, _ in self.reads])
        ohlcv = np.concatenate([rows for _, rows in self.reads])
        return Daily(
            ohlcv=ohlcv,
            stamps=stamps,
            seen=np.searchsorted(stamps, decisions, side="right").astype(np.int64),
        )


class _Audit:
    """The target's stream read against the calendar: the volume each day's bars carry before
    an early close's hour and after it, and the bars opening inside a closed day's hours."""

    MORNING, AFTER, LATE = range(3)

    def __init__(self, calendar: Calendar, first: date, last: date, bar: int) -> None:
        assert calendar.hours is not None
        zone = ZoneInfo(calendar.zone)
        opening, closing = calendar.hours
        earliest = min(calendar.early_closes.values(), default=None)
        self.reads_full_days = earliest is not None
        self.bar = bar
        self.dates = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        self.closed = np.array([calendar.closed(day) for day in self.dates])
        self.early = np.array([day in calendar.early_closes for day in self.dates])
        bounds = []
        for day in self.dates:
            hour = calendar.early_closes.get(day, earliest or closing)
            noon = _instant(day, hour, zone)
            ends = _instant(day, closing, zone)
            late = (
                noon + int(LATE_FROM.total_seconds()) * NS_PER_SECOND
                if self.reads_full_days
                else ends
            )
            bounds.append((_instant(day, opening, zone), noon, min(late, ends), ends))
        self.bounds = np.array(bounds, dtype=np.int64).ravel()
        days = len(self.dates)
        self.morning = np.zeros(days)
        self.late = np.zeros(days)
        self.late_bars = np.zeros(days, dtype=np.int64)
        self.inside_closed = np.zeros(days, dtype=np.int64)

    def take(self, series: Series) -> None:
        _, printed, _, _, _, _, volume = _ordered(series)
        index = np.searchsorted(self.bounds, printed - self.bar, side="right") - 1
        known = index >= 0
        day, region = index[known] // 4, index[known] % 4
        volume = volume[known]
        hours = region <= self.LATE
        np.add.at(self.inside_closed, day[hours & self.closed[day]], 1)
        morning = (region == self.MORNING) & ~self.closed[day]
        late = (region == self.LATE) & ~self.closed[day]
        np.add.at(self.morning, day[morning], volume[morning])
        np.add.at(self.late, day[late], volume[late])
        np.add.at(self.late_bars, day[late], 1)

    def check(
        self, target: str, days: Sequence[date], empty: NDArray[np.bool_]
    ) -> NDArray[np.bool_]:
        """Refuse the earliest day the stream's bars contradict the calendar on, and mark each
        session whose stream ends where an early close's does on a full day: one holding a
        regular bar, of a calendar that holds early closes, with no bar opening in its late
        hours."""
        for index, day in enumerate(self.dates):
            if self.inside_closed[index]:
                raise PreconditionError(
                    f"{target}: {self.inside_closed[index]} bar(s) opened inside the regular "
                    f"hours of {day}, a day the calendar holds closed",
                    remedy=_REMEDY.format(target=target, day=day, which="closures"),
                )
            total = self.morning[index] + self.late[index]
            if self.early[index] and total > 0 and self.late[index] / total >= LATE_SHARE:
                raise PreconditionError(
                    f"{target}: on {day}, which the calendar closes early, the bars opening "
                    f"{LATE_FROM.seconds // 60} minutes after its close or later carry "
                    f"{self.late[index] / total:.4f} of the session's volume, a full afternoon "
                    f"(the cut is {LATE_SHARE})",
                    remedy=_REMEDY.format(target=target, day=day, which="early closes"),
                )
        at = np.array([(day - self.dates[0]).days for day in days], dtype=np.int64)
        quiet = ~self.early[at] & (self.late_bars[at] == 0)
        return quiet & ~empty if self.reads_full_days else np.zeros(len(days), dtype=bool)


_RELOAD: Final = (
    "reload {target}'s bars over {day} from their source with `kanso data load --loader ID "
    "--spec FILE --supersedes DATASET`, then `kanso data snapshot`"
)
_REMEDY: Final = (
    _RELOAD + "; if the source stands by them, the {which} kanso holds are wrong for that day, "
    "which a kanso release corrects"
)


_ACTIONS_REMEDY: Final = (
    f"drop {TYPE_ID} from forecast.panel.signals, or read a panel of one instrument: the panel "
    "checks every split the store's corporate actions hold against the instruments' schedules "
    "whether or not it is declared"
)


class _Signals:
    """Each declared signal's numeric fields, read read by read for the as-of join."""

    def __init__(self, types: Sequence[str], universe: Sequence[str]) -> None:
        self.universe = list(universe)
        self.types: dict[str, tuple[type, list[str]]] = {}
        for type_id in types:
            if type_id in BUILTIN_TYPES:
                raise ValidationError(
                    f"forecast.panel.signals: {type_id} is a market type, and a signal is a "
                    "custom series read as of each decision",
                    remedy="name a custom type the workspace registers",
                )
            data_cls = resolve_type(type_id)
            fields = [name for name, kind in _custom_fields(data_cls).items() if kind in NUMBERS]
            self.types[type_id] = (data_cls, fields)
        self.days: dict[tuple[str, str], list[Day]] = {
            (type_id, name): [] for type_id, (_, fields) in self.types.items() for name in fields
        }
        self.filed: dict[str, set[str | None]] = {type_id: set() for type_id in self.types}

    def take(self, catalog: Any, start: int, end: int, seen: Seen | None) -> None:
        for type_id, (data_cls, fields) in self.types.items():
            points = backtest._custom_points(catalog, data_cls, self.universe, start, end - 1)
            under = [backtest._instrument_of(point) for point in points]
            self.filed[type_id].update(under)
            stamps = np.fromiter((point.ts_init for point in points), np.int64, len(points))  # type: ignore[attr-defined]
            events = np.fromiter((point.ts_event for point in points), np.int64, len(points))  # type: ignore[attr-defined]
            for name in fields:
                values = np.fromiter(
                    (float(getattr(getattr(point, "data", point), name)) for point in points),
                    np.float64,
                    len(points),
                )
                self.days[(type_id, name)].append((start, end, stamps, values, events))
            if seen is not None:
                for instrument in dict.fromkeys(under):
                    at = np.array([name == instrument for name in under])
                    seen((instrument or "", type_id, None), stamps[at], events[at])

    def read(self, decisions: Ints) -> dict[tuple[str, str], Signal]:
        for type_id, filed in self.filed.items():
            if len(filed) > 1:
                under = ", ".join(sorted("the market" if key is None else key for key in filed))
                raise PreconditionError(
                    f"forecast.panel.signals: {type_id} is filed under {under}, and a signal is "
                    "one series",
                    remedy=_ACTIONS_REMEDY
                    if type_id == TYPE_ID
                    else f"load each of {type_id}'s series as a custom type of its own, and "
                    "declare the one the forecaster reads",
                )
        found: dict[tuple[str, str], Signal] = {}
        for key, days in self.days.items():
            read = join(days, decisions)
            found[key] = Signal(values=read.value, stamps=read.ts_init)
        return found


def _sha(
    spec: ForecastSpec,
    resolution: str,
    window: tuple[date, date],
    warmup: int,
    days: Sequence[date],
    span: Span,
    bars: Mapping[str, Bars],
    daily: Mapping[str, Daily],
    signals: Mapping[tuple[str, str], Signal],
    missing: NDArray[np.bool_],
    basis: Mapping[str, Array],
    schedule: Ints,
) -> str:
    """The sha256 of everything the panel holds, the arrays little-endian."""
    header = {
        "builder": BUILDER,
        "target": spec.target.instrument,
        "instruments": list(bars),
        "daily": list(daily),
        "signals": [list(key) for key in signals],
        "grid": spec.panel.grid,
        "resolution": resolution,
        "before_close": spec.decision.before_close,
        "window": [window[0].isoformat(), window[1].isoformat()],
        "warmup": warmup,
        "days": [day.isoformat() for day in days],
        "span": list(span),
        "based": list(basis),
    }
    outside = {name: held.extended for name, held in bars.items() if held.extended is not None}
    if outside:
        header["extended"] = list(outside)
    digest = sha256(json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    first = next(iter(bars.values()))
    arrays: list[NDArray[Any]] = [first.opens, first.closes, first.decisions, missing, schedule]
    arrays += list(basis.values())
    for placed in bars.values():
        arrays += [placed.ohlcv, placed.stamps]
    for kept in daily.values():
        arrays += [kept.ohlcv, kept.stamps, kept.seen]
    for read in signals.values():
        arrays += [read.values, read.stamps]
    for extended in outside.values():
        arrays += [extended.ends, extended.ohlcv, extended.stamps]
    for array in arrays:
        digest.update(np.ascontiguousarray(array, dtype=array.dtype.newbyteorder("<")).tobytes())
    return digest.hexdigest()


__all__ = ["BUILDER", "DAILY", "LATE_FROM", "LATE_SHARE", "Daily", "Panel", "build", "months"]
