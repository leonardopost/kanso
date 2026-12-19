"""A screen's sessions, and each leg's points in one, read through the runner's own reader.

**What a session is.** A calendar day in the clock's time zone — the zone `hours` names, or
UTC under `overlap` — on which a cell's legs printed. A day is never decided by a calendar:
a leg that did not print on it leaves it out of every cell that leg is in, so a US holiday
drops out of a BTC-against-MARA cell and stays in a BTC-against-ETH cell. Returns are never
taken across two sessions, except by a `condition` measure, whose periods may run from one
session's first or last point to the next session's (`kanso.screen.condition`).

**What a session's points are.** Each leg is read with `kanso.nautilus.backtest.market_points`,
the function a card's window is read with, so a screen is handed the same points at the same
grain, the points of one instant in the order a card gets them. Prints, quotes and book
changes are read an hour at a time and bars a session at a time, and each read is turned
into arrays and let go, so a screen holds one session of its legs and never its window.

**The reader knows no screen.** `span_series` reads one instrument's bars, prints or quotes
over any span as arrays — a bar's open, high, low and volume beside its close, and any point's
`ts_event`, where the caller asks for them — reading prints and quotes an hour at a time and
bars in one read of the span it is asked for, so a caller that wants bars in steps asks for
each step. A screen asks it for a leg's session; the decision panel of a forecast
(`kanso.forecast.panel`) asks it for a calendar month at a time.

**Every read is clamped to the window**, `[start 00:00Z, end + 1 00:00Z)`, the span a card of
the same window may read. A session in a zone west of Greenwich ends after the UTC day
that holds its last date; the part past the window's last midnight is never read.

**A book leg is a book.** Its changes are applied, one instant's batch at a time, to the
engine's own `OrderBook` at level two, and the top is recorded after each instant: the
mid is its price and the touch its bid and ask. A book is only right when it is built from
the changes that made it, so a book leg is read from the start of its session's day, not
from the opening of its hours, and recorded only inside them.

**A split name is read in the shares in force at the window's end.** The catalog keeps each
price as it was published, in the share count of the instant it was printed at, so a name
whose definition schedules a split (`kanso.nautilus.splits`) holds prices in two counts either
side of its ex-date, and a return taken between them reads the split as a move: a four-for-one
is a 75% loss. So every price, bid and ask of such a name is divided into the count in force at
the window's end — by the product of the ratios of the splits that take effect after the
instant it was printed at, its `ts_event`, and at or before the window's end
(`splits.restating`) — which is the series a vendor calls split-adjusted. Every measure takes
its returns, levels and fits off one count, inside a session and across sessions alike, and
nothing else is changed: a name none of whose splits takes effect by the window's end is read
as printed. `read` restates what `span_series` hands it, and `span_series` itself returns
every price as printed. What each price was divided by is
kept beside it (`Series.restated`), because a fill pays its per-share charges and its ticks at
the price as printed (`kanso.screen.hurdle`). A split is dated by `ts_event` and not by when
the point was published, as the runner folds a period by era: an eve's daily bar stamped at the
midnight that opens the ex-date is the old count's however late it was published.

**Availability.** Every instant here is a `ts_init`: a point is where it became public.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Final
from zoneinfo import ZoneInfo

import numpy as np

from kanso.errors import PreconditionError
from kanso.nautilus import splits
from kanso.nautilus.backtest import READ_TICK_NS, market_points
from kanso.schemas.screen import Hours, Screen, hours_minutes

TICK_TYPES: Final = frozenset({"trade", "quote", "book"})
"""The unaggregated types, read an hour at a time."""

BAR_FIELDS: Final = ("open", "high", "low", "volume")
"""What a bar carries beside its close, which is its `price`."""

FIELDS: Final = (*BAR_FIELDS, "ts_event")
"""What `span_series` reads beside each point's `ts_init` and price where it is asked to."""

UTC_ZONE: Final = ZoneInfo("UTC")
NS_PER_MINUTE: Final = 60_000_000_000


@dataclass(frozen=True)
class Series:
    """One leg over one session: instants and prices, the touch where it has one.

    `price` is a bar's close or a print's price, and the mid of a quote or a book; `bid` and
    `ask` are present for a quote or a book leg. `ts` never decreases, and the points of one
    instant keep the order the catalog hands a card. `open`, `high`, `low` and `volume` are a
    bar's, and `ts_event` each point's, present only where the reader was asked for them.

    A screen's leg (`read`) has every price in the shares in force at the window's end;
    `restated`, where a split changed any of them, is what each point's prices were divided by
    to be quoted so, and `None` where every price is as printed, as `span_series` returns them.
    """

    ts: np.ndarray
    price: np.ndarray
    bid: np.ndarray | None = None
    ask: np.ndarray | None = None
    open: np.ndarray | None = None
    high: np.ndarray | None = None
    low: np.ndarray | None = None
    volume: np.ndarray | None = None
    ts_event: np.ndarray | None = None
    restated: np.ndarray | None = None

    @property
    def empty(self) -> bool:
        """Whether the leg printed nothing in the span read."""
        return len(self.ts) == 0


def zone_of(screen: Screen) -> ZoneInfo:
    """The zone a screen's sessions are days in."""
    hours = screen.clock.hours
    return ZoneInfo(hours.tz) if isinstance(hours, Hours) else UTC_ZONE


def days(screen: Screen, window: tuple[date, date]) -> list[date]:
    """Every day the window could hold a session on, in the clock's zone.

    A zone west of Greenwich can put a local day partly before the window's first midnight
    and partly after its last; the days are those whose span meets the window at all, and
    each read is clamped to the window.
    """
    first, last = window
    start = first - timedelta(days=1) if zone_of(screen) != UTC_ZONE else first
    found: list[date] = []
    day = start
    while day <= last + timedelta(days=1):
        opens, closes = hours_of(screen, day)
        span = window_ns(window)
        if max(opens, span[0]) < min(closes, span[1]):
            found.append(day)
        day += timedelta(days=1)
    return found


def window_ns(window: tuple[date, date]) -> tuple[int, int]:
    """The window's span, `[start 00:00Z, end + 1 00:00Z)`, in nanoseconds."""
    return _utc_ns(window[0]), _utc_ns(window[1] + timedelta(days=1))


def hours_of(screen: Screen, day: date) -> tuple[int, int]:
    """The span a session of `day` is read over: its hours, or the whole day."""
    tz = zone_of(screen)
    hours = screen.clock.hours
    if isinstance(hours, Hours):
        opens, closes = hours_minutes(hours.span)
    else:
        opens, closes = 0, 24 * 60
    base = datetime.combine(day, time(0), tzinfo=tz)
    return (
        _ns(base + timedelta(minutes=opens)),
        _ns(base + timedelta(minutes=closes)),
    )


def day_of(screen: Screen, day: date) -> tuple[int, int]:
    """The whole local day, `[00:00, next 00:00)` in the clock's zone, in nanoseconds."""
    tz = zone_of(screen)
    start = datetime.combine(day, time(0), tzinfo=tz)
    return _ns(start), _ns(datetime.combine(day + timedelta(days=1), time(0), tzinfo=tz))


def definitions(catalog: Any, screen: Screen) -> dict[str, Any]:
    """The store's definition of every leg's instrument, refused when one is missing."""
    wanted = sorted({leg.instrument for leg in screen.legs.values()})
    held = {str(item.id): item for item in catalog.instruments(instrument_ids=wanted)}
    missing = [name for name in wanted if name not in held]
    if missing:
        raise PreconditionError(
            f"instruments: the store holds no definition for {', '.join(missing)}",
            remedy="run `kanso data instruments resolve` for them, then take a snapshot",
        )
    return held


def read(
    catalog: Any,
    held: Mapping[str, Any],
    screen: Screen,
    names: Sequence[str],
    day: date,
    window: tuple[date, date],
) -> dict[str, Series]:
    """The named legs over one session, each read once however many legs share it."""
    bounds = window_ns(window)
    opens, closes = hours_of(screen, day)
    span = (max(opens, bounds[0]), min(closes, bounds[1]))
    found: dict[str, Series] = {}
    cache: dict[tuple[str, str, str | None], Series] = {}
    for name in names:
        leg = screen.legs[name]
        key = (leg.instrument, leg.type, leg.resolution)
        if key not in cache:
            instrument = held[leg.instrument]
            eras = _eras(instrument, bounds[1])
            if span[0] >= span[1]:
                cache[key] = _empty(leg.type)
            elif leg.type == "book":
                start = max(day_of(screen, day)[0], bounds[0])
                cache[key] = _book(catalog, instrument, start, span, eras)
            else:
                fields = () if eras is None else ("ts_event",)
                series = span_series(
                    catalog, instrument, leg.type, leg.resolution or "", span, fields
                )
                cache[key] = _restated(series, eras)
        found[name] = cache[key]
    return found


Eras = tuple[np.ndarray, np.ndarray]
"""A split name's eras: the instant each of its splits takes effect, in order, and what a price
printed in each era — before the first, after each — is divided by to be read in the shares in
force at the window's end."""


def _eras(instrument: Any, through: int) -> Eras | None:
    """The eras of a name whose schedule has a split take effect by `through`, the window's end,
    each era's divisor struck by `splits.restating` at an instant inside it; `None` for a name
    none of whose splits does, which is read as printed."""
    schedule = splits.schedule_of(instrument)
    effective = sorted(split.effective_ns for split in schedule if split.effective_ns <= through)
    if not effective:
        return None
    inside = [effective[0] - 1, *effective]
    divisors = [splits.restating(schedule, instant, through) for instant in inside]
    return np.asarray(effective, dtype=np.int64), np.asarray(divisors, dtype=np.float64)


def _divisors(eras: Eras | None, printed: np.ndarray) -> np.ndarray | None:
    """What each point printed at these `ts_event`s is divided by, `None` where nothing is: a
    point printed at a split's own instant is already in its new count."""
    if eras is None:
        return None
    effective, divisors = eras
    found = divisors[np.searchsorted(effective, printed, side="right")]
    return None if bool(np.all(found == 1.0)) else found


def _restated(series: Series, eras: Eras | None) -> Series:
    """A leg `span_series` read, in the shares in force at the window's end: restated from each
    point's `ts_event`, which it was read with where `eras` is set and is not handed on."""
    if eras is None or series.ts_event is None:
        return series
    restated = _divisors(eras, series.ts_event)
    return replace(
        series,
        price=_restate(series.price, restated),
        bid=None if series.bid is None else _restate(series.bid, restated),
        ask=None if series.ask is None else _restate(series.ask, restated),
        ts_event=None,
        restated=restated,
    )


def _restate(prices: np.ndarray, restated: np.ndarray | None) -> np.ndarray:
    """Prices as printed, divided into the shares in force at the window's end."""
    return prices if restated is None else np.asarray(prices / restated)


def span_series(
    catalog: Any,
    instrument: Any,
    kind: str,
    resolution: str,
    span: tuple[int, int],
    fields: Sequence[str] = (),
) -> Series:
    """One instrument's bars, prints or quotes over `[span)`, read in steps and turned into
    arrays: each point's `ts_init` and price, a quote's touch, and whichever of `FIELDS` the
    caller names — a bar's open, high, low and volume, any point's `ts_event`."""
    if kind not in ("bar", "trade", "quote"):
        raise ValueError(f"kind: {kind!r} is read point by point only as a bar, a print or a quote")
    allowed = FIELDS if kind == "bar" else tuple(n for n in FIELDS if n not in BAR_FIELDS)
    unread = sorted(set(fields) - set(allowed))
    if unread:
        raise ValueError(f"fields: a {kind} carries none of {unread}; it is read with {allowed}")
    stamps: list[np.ndarray] = []
    prices: list[np.ndarray] = []
    bids: list[np.ndarray] = []
    asks: list[np.ndarray] = []
    extras: dict[str, list[np.ndarray]] = {name: [] for name in fields}
    for start, end in _steps(kind, span):
        points: tuple[Any, ...] = market_points(
            catalog, kind, instrument, resolution, start, end - 1
        )
        if not points:
            continue
        stamps.append(np.fromiter((point.ts_init for point in points), np.int64, len(points)))
        if kind == "quote":
            bid = np.fromiter((float(point.bid_price) for point in points), np.float64)
            ask = np.fromiter((float(point.ask_price) for point in points), np.float64)
            bids.append(bid)
            asks.append(ask)
            prices.append((bid + ask) / 2.0)
        elif kind == "bar":
            prices.append(np.fromiter((float(point.close) for point in points), np.float64))
        else:
            prices.append(np.fromiter((float(point.price) for point in points), np.float64))
        for name, read in extras.items():
            read.append(_column(points, name))
        del points
    if not stamps:
        return _empty(kind, fields)
    return Series(
        ts=np.concatenate(stamps),
        price=np.concatenate(prices),
        bid=np.concatenate(bids) if kind == "quote" else None,
        ask=np.concatenate(asks) if kind == "quote" else None,
        **{name: np.concatenate(read) for name, read in extras.items()},
    )


def _column(points: Sequence[Any], name: str) -> np.ndarray:
    """One of `FIELDS` of every point: a nanosecond instant, or a price or volume as a float."""
    if name == "ts_event":
        return np.fromiter((point.ts_event for point in points), np.int64, len(points))
    return np.fromiter((float(getattr(point, name)) for point in points), np.float64, len(points))


def _book(
    catalog: Any, instrument: Any, start: int, span: tuple[int, int], eras: Eras | None = None
) -> Series:
    """A book leg: its changes applied one instant at a time, its touch kept inside `span`,
    in the shares in force at the window's end — the instant's era is its last change's."""
    from nautilus_trader.model.book import OrderBook
    from nautilus_trader.model.enums import BookType

    book = OrderBook(instrument.id, BookType.L2_MBP)
    stamps: list[int] = []
    printed: list[int] = []
    bids: list[float] = []
    asks: list[float] = []
    for read_start in range(start, span[1], READ_TICK_NS):
        end = min(read_start + READ_TICK_NS, span[1])
        points: tuple[Any, ...] = market_points(
            catalog, "book", instrument, "", read_start, end - 1
        )
        for instant, changes in _instants(points):
            for change in changes:
                book.apply_delta(change)
            if instant < span[0]:
                continue
            bid, ask = book.best_bid_price(), book.best_ask_price()
            if bid is None or ask is None:
                continue
            stamps.append(instant)
            printed.append(int(changes[-1].ts_event))
            bids.append(float(bid))
            asks.append(float(ask))
        del points
    if not stamps:
        return _empty_touch()
    restated = _divisors(eras, np.asarray(printed, dtype=np.int64))
    bid_array = _restate(np.asarray(bids, dtype=np.float64), restated)
    ask_array = _restate(np.asarray(asks, dtype=np.float64), restated)
    return Series(
        ts=np.asarray(stamps, dtype=np.int64),
        price=(bid_array + ask_array) / 2.0,
        bid=bid_array,
        ask=ask_array,
        restated=restated,
    )


def _instants(points: Sequence[Any]) -> Iterator[tuple[int, list[Any]]]:
    """The points grouped by instant, in the order they came."""
    group: list[Any] = []
    instant: int | None = None
    for point in points:
        if point.ts_init != instant and group:
            assert instant is not None
            yield instant, group
            group = []
        instant = point.ts_init
        group.append(point)
    if group:
        assert instant is not None
        yield instant, group


def _steps(kind: str, span: tuple[int, int]) -> Iterator[tuple[int, int]]:
    """The reads one span is made in: an hour for an unaggregated type, the span for bars."""
    if kind not in TICK_TYPES:
        yield span
        return
    for start in range(span[0], span[1], READ_TICK_NS):
        yield start, min(start + READ_TICK_NS, span[1])


def _empty(kind: str, fields: Sequence[str] = ()) -> Series:
    """No point of `kind`: empty arrays, a touch for a quote or a book, and each field asked."""
    found = _empty_touch() if kind in {"quote", "book"} else Series(_no_ts(), _no_price())
    return replace(
        found, **{name: _no_ts() if name == "ts_event" else _no_price() for name in fields}
    )


def _empty_touch() -> Series:
    return Series(_no_ts(), _no_price(), _no_price(), _no_price())


def _no_ts() -> np.ndarray:
    return np.zeros(0, dtype=np.int64)


def _no_price() -> np.ndarray:
    return np.zeros(0, dtype=np.float64)


def _utc_ns(day: date) -> int:
    return _ns(datetime.combine(day, time(0), tzinfo=UTC))


def _ns(moment: datetime) -> int:
    """A zone-aware instant as UTC nanoseconds, exactly: no float ever touches it."""
    delta = moment.astimezone(UTC) - datetime(1970, 1, 1, tzinfo=UTC)
    return (delta.days * 86_400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1_000
