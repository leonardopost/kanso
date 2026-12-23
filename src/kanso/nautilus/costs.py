"""What a trade and a book cost: the arithmetic the runner charges and the harness reads.

Commission — in basis points and, where the model states it, per share — slippage and half
the spread are charged on every fill, once, by the runner's extraction
(`kanso.nautilus.backtest`); the simulated venue charges nothing. The half-spread and the
slippage in basis points are charged where the price does not already carry the spread, and
whether it does is read off each fill, never off its name (`at_touch`): a fill struck at the
touch — a buy at or above the ask of the last quote of its name at or before it, a sale at or
below that quote's bid, or any fill on a venue that matches against a level-two book — paid the
spread in its price and whatever its order walked past the touch, so the caller hands
`fill_cost` `touched` and neither is charged on it; a fill struck at a print or a bar's close
inside the quote, or in a name with no quote before it, is charged both, the half-spread
quoted or fixed. So one name fed bars beside its quotes pays the half-spread on a fill its
bars made at a close inside the quote and not on the ones its quotes made — a close at or
beyond the touch is a fill at the touch, and pays neither — and a taker that landed on a print
at the near side of the quote pays it. A fill that
rested on the book — one the venue reports as a maker's — pays the venue model's maker
schedule instead of all three, and instead of the per-share commission, when the model states
one: `maker_bps` of its notional and `maker_per_share` on each share, either of which alone
states the schedule and the other is then nothing. It filled at its own price, so it slipped
nothing, and the spread is what it earns rather than pays. A negative rate or per-share charge
is a rebate. A sale pays the regulatory fee the model states on top, whoever the venue reports
the fill as: `sell_fee_bps` of its notional and `sell_fee_per_share` on each share, the
transaction fee and the trading activity fee an account passes through on sells alone.
A taker's fill — one the venue reports as a taker's, never a maker's — pays the model's
`slippage_ticks` on top as well: that many of the instrument's price increments on each share,
capped on an order with a limit at what the limit leaves past the fill's price
(`tick_slip`), so an account that pays a tick over the touch to take states it in the unit it
pays it in, exact for any increment, and a limit is never charged past its own price.
A sleeve's harness needs the same number while it runs, to know what its account
holds, so the arithmetic lives here and both call it: the balance a strategy sizes against
is the equity the runner strikes.

A dated spread (`spread: dated`) is the half-width of one row of a table
(`dated_half_spread`): the latest row of the fill's instrument whose `from` is on or before the
New York date of the instant its price was struck at, and of that row the width of the part of
the session that instant is in. The instant is the price's, never the fill's own, and the venue
says which it was (`kanso.nautilus.struck`): the `ts_event` of the fill's name's last point the
venue had applied when it filled — a bar's close, or a print's own stamp. Under a latency an
order lands after the first point of an instant, whichever name's, and fills at its own name's
last price, which can be a bar of another part of the session or another day. The part is read
off the minute that point covers (`kanso.nautilus.clock.session_of`, the instant a nanosecond
before its stamp, so a print stamped on a part's first instant reads as the part before it):
`pre`, `rth` and `post` as the clock reads them, `open` for the bars stamped 09:31 to 09:35,
which cover 09:30 to 09:35 — a cost window inside regular hours, so the clock's segments, and a
strategy's `self.session`, keep their four values — and overnight, before 04:00 and from 20:00,
the row's `overnight` where it states one and the larger of `pre` and `post` where it does not.
A daily bar's close is one of those instants, stamped at New York midnight or, from 2026-12-07,
at 21:00, so a fill at it pays the overnight width too. A night session's row is read on the New
York date of its price like any other's: a Sunday evening's on the Sunday. The last row of an
instrument stays in force, so a window past the table is charged its last year. No calendar of
early closes is read: a fill between an early close and 16:00 is charged `rth`. A fill with no
row in force is charged no spread, which `Hypothesis` refuses for every name the hypothesis
trades on the New York date its research window's first instant falls on, and on the date a
warmup reaches at the latest, and `RunRequest` on the date of the first instant it delivers.
What a sleeve reserves for a dated spread when it sizes is `dated_reserve_bps`, which reads no
date.

A perpetual's funding is the third charge, and the only one that is neither a fill cost nor
a period-end policy: at each settlement the holder pays the realised rate on the notional it
holds then (`funding_payment`), so a long pays a positive rate and a short receives it. The
runner books it once, in the extraction, at the settlement instant; the harness books the
same amount when the settlement point is delivered, before the sleeve is handed it.

The book policy a hypothesis declares is the same shape of promise at the period end. A
monthly reset moves a surplus into a cushion and restores a deficit from it; a financing
carry charges a yearly rate on what the book holds above its equity; both are applied
once, by the runner, at each period end of the extraction. The harness settles the same
period from the same functions when the first point of the next period is delivered, so a
balance read at a period's last point is the equity struck there before that end's carry
and transfer, and any later read includes them. The maintenance ratio is read from the run
alone — a gate's arithmetic, with no harness half — and lives here beside the rest so the
three rules are one module.

Nothing here is delegated to the venue, because the venue does none of it. Under
nautilus_trader 1.231.0 `RiskEngine._check_orders_risk_for_account` returns before any
balance or margin check when the account is a margin account (`risk/engine.pyx`,
"Determine risk controls for margin"), kanso's resolved instruments carry zero margin
rates (`kanso.nautilus.splits`), and the engine's `FUNDING` position adjustment is
published to nothing and applied by no venue (`kanso.nautilus.facts`).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from math import fsum
from typing import Any, Final

from kanso.nautilus.clock import OVERNIGHT, RTH, session_of
from kanso.schemas import Book
from kanso.schemas.venue import DatedSpread

__all__ = [
    "BPS",
    "MONTHLY",
    "NS_PER_YEAR",
    "BookPolicy",
    "at_touch",
    "carry",
    "dated_half_spread",
    "dated_part",
    "dated_reserve_bps",
    "dated_rows",
    "fill_cost",
    "fill_rate",
    "fixed_half_spread",
    "funding_payment",
    "limit_at",
    "maintenance_ratio",
    "month_turned",
    "policy_of",
    "quote_half_spread",
    "reset",
    "side_rate",
    "tick_slip",
    "undated",
]

BPS: Final = 10_000.0
"""Basis points in one: the unit every cost in a venue model is stated in."""

NS_PER_YEAR: Final = 31_557_600_000_000_000
"""A Julian year of 365.25 days in nanoseconds: the year a financing rate is stated per."""

MONTHLY: Final = "monthly"
"""The one reset rhythm: the book returns to its capital at the first period end of a month."""

_EPOCH: Final = date(1970, 1, 1)
_NS_PER_DAY: Final = 86_400 * 1_000_000_000

OPEN: Final = "open"
"""The part of regular hours a dated spread charges apart: the bars covering 09:30 to 09:35."""

OPEN_MINUTES: Final = range(9 * 60 + 30, 9 * 60 + 35)
"""The New York minutes `open` covers: those of the bars stamped 09:31 to 09:35."""

PARTS: Final = ("pre", OPEN, RTH, "post")
"""The parts of the session a dated row states a width for."""


def fixed_half_spread(fixed_bps: float | None) -> float:
    """Half a stated spread width, as a fraction of notional: what one side of a trip pays."""
    return (fixed_bps or 0.0) / 2.0 / BPS


def dated_part(price_ts_ns: int) -> tuple[str, date]:
    """The part of the session a price struck at `price_ts_ns` pays a dated width for, and the
    New York date its row is read on: those of the minute a point stamped there covers — a
    bar's, stamped at its close — with `open` for the bars stamped 09:31 to 09:35 and
    `overnight` before 04:00 and from 20:00."""
    segment, day, minute = session_of(price_ts_ns)
    if segment == RTH and minute in OPEN_MINUTES:
        return OPEN, day
    return segment, day


def _width(row: DatedSpread, part: str) -> float:
    """A row's full width for a part of the session; overnight, the one it states for a night
    session, else the larger of its two ends."""
    if part == OVERNIGHT:
        return max(row.pre, row.post) if row.overnight is None else row.overnight
    return float(getattr(row, part))


def dated_half_spread(rows: Sequence[DatedSpread], instrument: str, price_ts_ns: int) -> float:
    """Half the dated width a fill of `instrument` priced at `price_ts_ns` pays, as a fraction
    of its notional: the latest of the instrument's rows in force on the New York date of the
    minute that price covers, at that minute's part of the session (`dated_part`). Nothing for
    a fill with no row in force. A pure function of its arguments, so a recorded fill's charge
    is struck again from the fill alone."""
    part, day = dated_part(price_ts_ns)
    found: DatedSpread | None = None
    for row in rows:
        if row.instrument == instrument and row.from_ <= day:
            found = row
    return 0.0 if found is None else _width(found, part) / 2.0 / BPS


def dated_reserve_bps(
    rows: Sequence[DatedSpread], instrument: str | None = None, at_ns: int | None = None
) -> float:
    """The width a sleeve reserves under a dated spread, in basis points, read off no date: of
    `instrument`'s rows, the largest width of the part of the session `at_ns` falls in, and with
    no instrument or no instant, the largest of every row's every part. It is the whole width
    where a fill pays half, as `fixed_bps` is reserved; and every row of every year stands in
    it, so what it says is the same on any day of the window and nothing of which row is in
    force reaches the strategy through it. It covers a fill priced in the part of the session
    it was sized in, and only that: under a latency an order sized on the bar stamped 16:00
    can be priced at its name's bar of 16:01, in `post`, and pay a half-width larger than the
    `rth` width reserved."""
    held = [row for row in rows if instrument is None or row.instrument == instrument]
    if instrument is None or at_ns is None:
        return max((_width(row, part) for row in held for part in (*PARTS, OVERNIGHT)), default=0.0)
    part, _ = dated_part(at_ns)
    return max((_width(row, part) for row in held), default=0.0)


def dated_rows(venue_model: Mapping[str, object]) -> tuple[DatedSpread, ...]:
    """The dated table a venue model, as a run carries it, states; none when it states none."""
    costs = venue_model.get("costs")
    stated = costs.get("dated") if isinstance(costs, Mapping) else None
    if not stated:
        return ()
    return tuple(DatedSpread.model_validate(row) for row in stated)


def undated(venue_model: Mapping[str, object]) -> dict[str, object]:
    """A venue model without its dated table: what a sleeve's configuration carries, so a
    strategy that reads the model it is handed reads no row of it. `spread: dated` stays, so
    the harness knows the table it is handed apart (`kanso.nautilus.cross_section.dated`)
    is the spread it charges."""
    costs = venue_model.get("costs")
    if not isinstance(costs, Mapping) or "dated" not in costs:
        return dict(venue_model)
    return {**venue_model, "costs": {k: v for k, v in costs.items() if k != "dated"}}


def quote_half_spread(bid: float, ask: float) -> float:
    """Half a quoted spread as a fraction of its mid; nothing when the quote has no mid."""
    mid = (bid + ask) / 2.0
    return 0.0 if mid <= 0 else (ask - bid) / mid / 2.0


def side_rate(commission_bps: float, slippage_bps: float, half_spread: float) -> float:
    """What one fill costs per unit of notional: commission, slippage and half the spread."""
    return (commission_bps + slippage_bps) / BPS + half_spread


def at_touch(px: float, *, sell: bool, quote: tuple[float, float] | None) -> bool:
    """Whether a fill at `px` was struck at the touch of `quote`, its name's last `(bid, ask)`
    at or before it: a buy at or above the ask, a sale at or below the bid. Such a price is
    what the market offered and carries the spread; a price inside the quote — a print, a
    bar's close — does not. No quote, no touch."""
    if quote is None:
        return False
    bid, ask = quote
    return px <= bid if sell else px >= ask


def _rests(maker: bool, maker_bps: float | None, maker_per_share: float | None) -> bool:
    """Whether a fill is charged the maker schedule: the venue reported it as a maker's and
    the model states a schedule for one — `maker_bps`, `maker_per_share` or both."""
    return maker and (maker_bps is not None or maker_per_share is not None)


def fill_rate(
    commission_bps: float,
    slippage_bps: float,
    half_spread: float,
    maker_bps: float | None,
    *,
    maker: bool,
    maker_per_share: float | None = None,
    touched: bool = False,
) -> float:
    """What one fill costs per unit of notional under a venue model.

    A maker's fill under a stated maker schedule pays `maker_bps` and nothing else per unit
    of notional — nothing at all when the schedule is stated per share alone — which may be
    negative; every other fill — and a maker's, under a model that states no maker schedule —
    pays commission, slippage and half the spread, exactly as `side_rate` strikes it, except
    that a fill struck at the touch (`touched`, `at_touch`) pays the commission alone: its
    price carries the spread and whatever its order walked past the touch.
    """
    if _rests(maker, maker_bps, maker_per_share):
        return 0.0 if maker_bps is None else maker_bps / BPS
    if touched:
        return side_rate(commission_bps, 0.0, 0.0)
    return side_rate(commission_bps, slippage_bps, half_spread)


def tick_slip(
    slippage_ticks: float, increment: float, px: float, limit: float | None, *, sell: bool
) -> float:
    """What a taker's fill is charged on each share for `slippage_ticks`, as a price: that many
    of the instrument's `increment`, and on an order with a `limit` no more than the limit
    leaves past the fill's price `px` — above it for a buy, below it for a sale — so a limit
    filled at its own price pays none of it and none pays past its limit. A market order
    carries no limit and pays it whole. Nothing for a model that states none.
    """
    slip = slippage_ticks * increment
    if limit is None or slip <= 0.0:
        return slip
    room = px - limit if sell else limit - px
    return min(slip, max(room, 0.0))


def limit_at(order: Any, trade_id: Any) -> float | None:
    """The limit price `order` carried when its fill of trade id `trade_id` was applied: the
    price it was created with, as each update the venue accepted restated it, up to that fill,
    so a fill before a modify is capped by the limit it filled under; a trade id the order never
    took reads as its last limit. `None` for an order that carries no limit — a market order,
    a stop to market — and for one no cache holds.

    Read from the order's own events, because the order object holds only its last price:
    under nautilus_trader 1.231.0 `OrderInitialized.options` carries a limit's `price` as a
    string and a market order's options none, `OrderUpdated.price` is the price a modify set
    or `None` when it set none, and an order the emulator released keeps the events of the
    order it was made from — so one released at market carries no limit here. The fill is
    found by its trade id rather than its event id: `ExecutionEngine._flip_position` splits a
    fill that flips a net position into a closing event under the fill's own event id and an
    opening one under a new event id, both keeping the trade id, and the runner reads its
    fills off the positions they made — so the opening half's event id is in no order's
    events, and looked up by it, the half read the order's last limit, after any later modify.
    """
    from nautilus_trader.model.events import OrderFilled, OrderInitialized, OrderUpdated

    if order is None or not order.has_price:
        return None
    price: float | None = None
    for event in order.events:
        if isinstance(event, OrderInitialized):
            stated = event.options.get("price")
            price = None if stated is None else float(stated)
        elif isinstance(event, OrderUpdated) and event.price is not None:
            price = float(event.price)
        elif isinstance(event, OrderFilled) and event.trade_id == trade_id:
            break
    return price


def fill_cost(
    notional: float,
    qty: float,
    commission_bps: float,
    slippage_bps: float,
    half_spread: float,
    maker_bps: float | None,
    commission_per_share: float,
    *,
    maker: bool,
    sell: bool = False,
    sell_fee_bps: float = 0.0,
    sell_fee_per_share: float = 0.0,
    maker_per_share: float | None = None,
    slip: float = 0.0,
    multiplier: float = 1.0,
    touched: bool = False,
) -> float:
    """What one fill costs in the account currency: `fill_rate` of its notional, plus the
    per-share charge its side pays on each share, plus the sell-side fees on a sale.

    `touched` says the fill was struck at the touch (`at_touch`): its price carries the spread
    and any walk past it, so it pays neither `half_spread` nor `slippage_bps`. `slippage_ticks`
    is what an account states it pays a tick over the touch to take, so a taker pays it either
    way.

    `slip` is the price a taker's share is charged over its fill for the model's
    `slippage_ticks` (`tick_slip`), worth `multiplier` in the account currency per unit of
    price on a contract; a fill the venue reports as a maker's pays none of it, whatever the
    model states, since it filled at its own price.

    A maker's fill under a stated maker schedule pays that schedule alone: `maker_bps` of its
    notional and `maker_per_share` on each share, the per-share commission not at all — the
    schedule is the whole charge on that fill by contract. A per-share-priced account states
    its maker charge per share there, commission less any rebate, exactly as it is charged;
    one priced per notional states `maker_bps`. Every other fill pays the per-share
    commission on top of the three rates, so a cheap share pays more of its price than a
    dear one, exactly as the account would charge it. A sale pays `sell_fee_bps` of its
    notional and `sell_fee_per_share` on each share on top of all of that, maker or taker:
    a regulatory fee is passed through on every sell, and no venue's maker schedule covers it.

    A model that states neither maker key nor a tick charges every fill as it always was, bit
    for bit: the sums are taken in the order they were before `maker_per_share` and
    `slippage_ticks` existed.
    """
    charged = notional * fill_rate(
        commission_bps,
        slippage_bps,
        half_spread,
        maker_bps,
        maker=maker,
        maker_per_share=maker_per_share,
        touched=touched,
    )
    if sell:
        charged += notional * sell_fee_bps / BPS + qty * sell_fee_per_share
    if _rests(maker, maker_bps, maker_per_share):
        return charged if maker_per_share is None else charged + qty * maker_per_share
    if slip and not maker:
        charged += qty * slip * multiplier
    return charged + qty * commission_per_share


def funding_payment(signed_qty: float, mark: float, multiplier: float, rate: float) -> float:
    """What one funding settlement takes from the holder, in the account currency.

    The rate is the realised rate of the period that settled, a fraction of notional, and
    the notional is signed: `qty x mark x multiplier`, a short's negative. So a long pays a
    positive rate and is paid a negative one, and a short the reverse — a negative amount is
    one the holder received. Nothing is held, nothing is paid.
    """
    return signed_qty * mark * multiplier * rate


@dataclass(frozen=True)
class BookPolicy:
    """A hypothesis's `book`, as the runner and the harness carry it: three plain numbers."""

    reset: str = "none"
    financing_rate_bps: float = 0.0
    maintenance_pct: float | None = None

    @property
    def resets(self) -> bool:
        """Whether the book returns to its capital at the turn of each month."""
        return self.reset == MONTHLY

    @property
    def charges(self) -> bool:
        """Whether a borrowed notional costs anything."""
        return self.financing_rate_bps > 0


def policy_of(book: Book | None) -> BookPolicy | None:
    """The policy a hypothesis declares, or `None` for a book left as the fills leave it."""
    if book is None:
        return None
    return BookPolicy(
        reset=book.reset,
        financing_rate_bps=book.financing_rate_bps,
        maintenance_pct=book.maintenance_pct,
    )


def reset(equity: float, capital: float, cushion: float) -> tuple[float, float]:
    """The cash a reset moves into the book, and the cushion after it.

    A surplus over the capital leaves the book for the cushion, so the transfer is
    negative; a deficit is restored from the cushion while it lasts, and no further —
    nothing is borrowed to restore a book the cushion cannot. Positions are untouched
    either way: the transfer is cash, and the strategy sizes against the book it leaves.
    """
    surplus = equity - capital
    if surplus >= 0.0:
        return -surplus, cushion + surplus
    restore = min(cushion, -surplus)
    return restore, cushion - restore


def carry(gross: float, equity: float, rate_bps: float, span_ns: int) -> float:
    """What a period of borrowing costs: the rate per year on the notional above the equity.

    `gross` is the absolute exposure, shorts included, so a short's proceeds-backed notional
    is charged like a borrowed long — the stock-loan analogue — and a long-only book at
    leverage one is charged exactly nothing. The span is the period's own length, so a
    weekend inside a daily period costs the days it holds.
    """
    borrowed = max(0.0, gross - equity)
    return borrowed * rate_bps / BPS * span_ns / NS_PER_YEAR


def month_turned(previous_ns: int | None, ts_ns: int) -> bool:
    """Whether the calendar month has moved between two instants; never from no instant."""
    if previous_ns is None:
        return False
    return _month_of(previous_ns) != _month_of(ts_ns)


def _month_of(ts_ns: int) -> tuple[int, int]:
    day = _EPOCH + timedelta(days=ts_ns // _NS_PER_DAY)
    return day.year, day.month


def maintenance_ratio(cash: float, valued: Iterable[float]) -> float | None:
    """The book's equity over its gross with every holding at its adverse price.

    `valued` is each holding's signed worth at the period's adverse extreme — a long at
    the lowest low, a short at the highest high. The ratio is what a margin desk reads
    before a call, as a fraction; `None` when nothing is held, since a flat book has no
    margin to maintain.
    """
    worths = list(valued)
    gross = fsum(abs(worth) for worth in worths)
    if gross <= 0.0:
        return None
    return (cash + fsum(worths)) / gross
