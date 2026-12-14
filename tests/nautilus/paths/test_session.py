"""The node session: one window, two code paths, and the wiring that makes them agree.

These tests run a real trading node against a real simulated venue, because everything the
module claims is a claim about the engine: that a bar reaches the exchange, that a fill lands
before the next point is released, that an exception stops the node rather than the process.
None of that can be established against a double.
"""

from __future__ import annotations

import asyncio
import signal
from collections.abc import Iterator
from dataclasses import replace
from datetime import date, datetime, time
from typing import Any

import pytest
import uvloop
from nautilus_trader.model.data import Bar, CustomData, DataType, QuoteTick, TradeTick
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.identifiers import ClientId, InstrumentId, TradeId
from nautilus_trader.model.objects import Price, Quantity

from kanso.criteria.run import day_of, midnight_ns
from kanso.data.types import CorporateAction, Funding
from kanso.errors import PreconditionError
from kanso.nautilus import backtest, session
from kanso.nautilus.clock import NEW_YORK, session_of
from kanso.nautilus.cross_section import coincident, is_marker
from kanso.nautilus.session import Halt, measured, ordered
from tests.nautilus.paths.conftest import (
    BLOCKING_FILTER,
    FLAT,
    FORWARD,
    HOLDING,
    INSTRUMENT,
    POSTING,
    PRINT_EXIT,
    RAISING,
    RESTING,
    REVERTING,
    SECOND_NS,
    SPAN,
    SPLIT_EX,
    SPLIT_SCHEDULE,
    bar_type,
    bars,
    flickering,
    hypothesis,
    instrument,
    quotes,
    request_for,
    restated,
    trades,
)

OTHER = "OTHR"
OTHER_ID = f"{OTHER}.XNAS"

DAY_IN_A_BLINK = 1e9
"""A speed that replays a day of pacing in under a tenth of a millisecond."""


def both(request: backtest.RunRequest, instruments: list[object], groups: list[tuple[object, ...]]):
    """The same request on both code paths."""
    engine = backtest.execute(request, instruments, groups)
    node = session.run_node(request, instruments, groups)
    return node.result, engine


def _point(point: Any) -> tuple[int, int, str]:
    """A released point as the instants and the type it carries."""
    return int(point.ts_init), int(point.ts_event), type(getattr(point, "data", point)).__name__


# --- the claim ----------------------------------------------------------------


def test_the_live_path_submits_what_the_research_path_submits() -> None:
    """One strategy, one window, two engines, one sequence of order intents."""
    node, engine = both(request_for(), [instrument()], [tuple(bars(FORWARD))])

    assert node.intents == engine.intents
    assert node.intents


SESSIONED = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Strategy(KansoStrategy):
    """Buys a day's first regular-hours bar and sells its first after-hours one, each read off
    the New York session the harness hands it."""

    config_cls = KansoConfig

    def on_bar(self, bar) -> None:
        name = bar.bar_type.instrument_id
        now = self.session
        if (now.segment, now.minute) == ("rth", 570) and self.held(name) == 0:
            self.submit_entry(name, "BUY", qty=100)
        elif now.segment == "post" and self.held(name) > 0:
            self.submit_exit(name)
'''


def stamped(day: date, hour: int, minute: int) -> Bar:
    """A bar of the name at 10.00, stamped at a New York reading and published a second on."""
    ts = int(datetime.combine(day, time(hour, minute), tzinfo=NEW_YORK).timestamp()) * SECOND_NS
    price = Price(10.0, 2)
    return Bar(
        bar_type(),
        price,
        price,
        price,
        price,
        Quantity.from_int(10_000),
        ts_event=ts,
        ts_init=ts + SECOND_NS,
    )


def test_the_two_paths_hand_a_sleeve_the_same_new_york_session() -> None:
    """On the Friday before New York's clocks went forward and the Monday after, the sleeve
    buys the bar stamped 09:31 — not the one stamped 09:30, which covers a pre-market minute —
    and sells the one stamped 16:01 — not the one stamped 16:00, the last regular minute — on
    both paths, at the instants `session_of` reads those minutes at."""
    readings = ((9, 30), (9, 31), (16, 0), (16, 1))
    points = [stamped(day, *at) for day in (date(2024, 3, 8), date(2024, 3, 11)) for at in readings]

    node, engine = both(request_for(source=SESSIONED), [instrument()], [tuple(points)])

    assert node.intents == engine.intents
    assert [(intent[0], intent[2]) for intent in engine.intents] == [
        (points[1].ts_event, "BUY"),
        (points[3].ts_event, "SELL"),
        (points[5].ts_event, "BUY"),
        (points[7].ts_event, "SELL"),
    ]
    assert [session_of(intent[0])[::2] for intent in engine.intents] == [
        ("rth", 570),
        ("post", 960),
    ] * 2


def test_the_two_paths_price_their_fills_at_the_quotes_alike() -> None:
    """Under a quoted spread each path charges a fill on a name fed bars and quotes the half
    its last quote states, priced after the chunk that made it; both charge the same."""
    from kanso.schemas import resolve_venue_model
    from kanso.schemas.venue import CostsOverride

    costs = {"commission_bps": 0.0, "slippage_bps": 0.0, "spread": "quotes"}
    hyp = hypothesis(data_requirements=["bar", "quote"], costs=costs)
    model = resolve_venue_model(
        "XNAS",
        broker="synthetic",
        hypothesis_costs=CostsOverride.model_validate(costs),
        max_leverage=1.0,
        quotes_available=True,
    )
    request = replace(request_for(hyp=hyp), venue_model=model.model_dump())

    node, engine = both(request, [instrument()], [tuple(bars(FORWARD)), tuple(quotes(FORWARD))])

    def charged(result: backtest.RunResult) -> list[tuple[int, str, float, float, float]]:
        return [(f.ts_ns, f.side, f.qty, f.px, f.cost) for f in result.run.fills]

    assert charged(node) == charged(engine)
    assert charged(engine) and all(cost > 0.0 for *_, cost in charged(engine))


def test_the_two_paths_agree_through_a_flicker_of_more_than_a_hundred_orders_a_second() -> None:
    """Neither path throttles submissions, so neither denies an order the other accepts.

    The engine's risk engine denies the hundred-and-first order inside one second unless it
    is configured otherwise, and a denied order is closed, so it leaves the room for the
    next. A bid flickering every two milliseconds has a re-posting sleeve send a hundred and
    fifty orders in a third of a second.
    """
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        risk_limits={"max_position_pct": 100, "max_drawdown_pct": 40, "max_leverage": 1},
    )
    quotes_ = flickering(FORWARD[0], 150, 2_000_000)
    node, engine = both(request_for(source=POSTING, hyp=hyp), [instrument()], [tuple(quotes_)])

    assert node.intents == engine.intents
    assert len(node.intents) == 150


def test_the_two_paths_fill_an_order_that_joins_a_level_behind_the_same_size() -> None:
    """The book a hypothesis holds is kept by both venues, and a resting order that joins a
    level waits for the size shown ahead of it on both paths: 500 shown, then three prints."""
    from tests.nautilus.backtest.test_order_book import JOINING, deltas, prints

    hyp = hypothesis(resolution="tick", horizon="1d", data_requirements=["book", "trade"])
    day = FORWARD[0]
    node, engine = both(
        request_for(source=JOINING, hyp=hyp),
        [instrument()],
        [tuple(deltas(day)), tuple(prints(day))],
    )

    base = midnight_ns(day) + 14 * 3_600 * SECOND_NS
    seconds = [(fill.ts_ns - base) // SECOND_NS for fill in engine.run.fills]
    assert seconds == [7, 8, 9]
    assert [(fill.ts_ns - base) // SECOND_NS for fill in node.run.fills] == seconds
    assert node.intents == engine.intents


def test_the_two_paths_see_an_order_late_by_the_same_latency() -> None:
    """Both venues are built from the same configuration, so a stated latency delays the
    order alike: sent on the print at second one to a level of its own, in flight for a
    second and a half, it is placed after the print at second three and the next three
    prints fill it on both paths."""
    from tests.nautilus.backtest.test_order_book import JOINING, deltas, prints

    hyp = hypothesis(resolution="tick", horizon="1d", data_requirements=["book", "trade"])
    request = request_for(source=JOINING, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "latency_ms": 1_500}  # type: ignore[arg-type]
    day = FORWARD[0]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        [tuple(deltas(day, 0)), tuple(prints(day))],
    )

    base = midnight_ns(day) + 14 * 3_600 * SECOND_NS
    assert [(fill.ts_ns - base) // SECOND_NS for fill in engine.run.fills] == [4, 5, 6]
    assert [(fill.ts_ns - base) // SECOND_NS for fill in node.run.fills] == [4, 5, 6]
    assert node.intents == engine.intents


def test_the_two_paths_size_an_exit_that_chases_the_ask_alike_under_a_latency() -> None:
    """An exit that replaces one whose cancel is still in flight is sized to what the old one
    cannot also take on both paths, so the two agree order for order and fill for fill, and
    neither sells a share it did not buy."""
    from tests.nautilus.backtest.test_exit_flat import (
        CHASING,
        chasing_costs,
        never_short,
        points,
    )

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(20.0),
    )
    request = request_for(source=CHASING, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(20.0)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    bought, sold, lowest = never_short(engine.run.fills)
    assert (bought, sold, lowest) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_pay_an_exit_a_cancel_in_flight_held_back_alike(latency_ms: float) -> None:
    """An exit asked for once while the order it replaces is waiting on its cancel is owed
    and sent once the cancel has landed, at the same point on both paths, so the two agree
    order for order and fill for fill and both end the session flat."""
    from tests.nautilus.backtest.test_exit_flat import (
        MARKET_AFTER_CANCEL,
        chasing_costs,
        never_short,
        points,
    )

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=MARKET_AFTER_CANCEL, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert never_short(engine.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_pay_an_exit_owed_on_book_points_alike(latency_ms: float) -> None:
    """A sleeve that holds only the book is asked again for its owed exit after its own
    `on_order_book_deltas` on both paths, at the same change, so the two agree order for
    order and fill for fill and both end flat."""
    from tests.nautilus.backtest.test_exit_flat import BOOK_ONLY, book, chasing_costs

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=BOOK_ONLY, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model), [instrument()], [tuple(book(FORWARD[0]))]
    )

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [("BUY", 100.0), ("SELL", 100.0)]


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_show_a_depth_sleeve_the_same_book_alike(latency_ms: float) -> None:
    """Under `depth` the harness keeps its own copy of the book and hands the author a view
    on a grid and level one on every instant the top moved. Both paths run that code over
    the same feed, so a rule reading level one alone posts, re-posts and fills alike."""
    from tests.nautilus.backtest.test_depth import POSTER, book, prints

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
        depth={"every_ms": 100, "levels": 3},
    )
    request = request_for(source=POSTER, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "latency_ms": latency_ms}  # type: ignore[arg-type]
    day = FORWARD[0]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        [tuple(book(day)), tuple(prints(day))],
    )

    assert engine.run.fills
    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills


@pytest.mark.parametrize(("latency_ms", "filled_ms"), [(0.0, 130), (10.0, 150)])
def test_the_two_paths_hand_level_one_at_the_change_that_moved_it_alike(
    latency_ms: float, filled_ms: int
) -> None:
    """The change at 130 ms puts a better offer in; a taker of it reads level one alone, and
    on both paths is handed it with the change's batch rather than at the next point, so it
    fills at that change with no latency and at the next point, 150 ms, with 10 ms."""
    from tests.nautilus.backtest.test_depth import QUOTE_TAKER, _base, book

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book"],
        depth={"every_ms": 100, "levels": 3},
    )
    request = request_for(source=QUOTE_TAKER, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "latency_ms": latency_ms}  # type: ignore[arg-type]
    day = FORWARD[0]
    node, engine = both(replace(request, venue_model=model), [instrument()], [tuple(book(day))])
    base = _base(day)

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.ts_ns - base) // 1_000_000 for fill in engine.run.fills] == [filled_ms]


def test_the_two_paths_stamp_an_exit_owed_under_depth_with_its_change_alike() -> None:
    """The owed exit is paid on the change after its cancel landed and stamped with that
    change, on both paths, not with the grid instant of the view handed on it."""
    from tests.nautilus.backtest.test_depth import owed_exit
    from tests.nautilus.backtest.test_exit_flat import BOOK_ONLY, BOOK_OPEN_NS, chasing_costs

    day = FORWARD[0]
    changes, hyp = owed_exit(day, shown=True)
    request = request_for(source=BOOK_ONLY, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(20.0)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], [tuple(changes)])
    base = midnight_ns(day) + BOOK_OPEN_NS

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(intent[0] - base) // 1_000_000 for intent in engine.intents][-1] == 32_000


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_land_what_came_due_by_a_held_print_before_its_handler_alike(
    latency_ms: float,
) -> None:
    """A level-two feed has coincident instants, so every point is handed to the author by a
    flush marker. The research path settles the venue after every point, markers included,
    so an entry that came due by a print lands before the marker hands that print to the
    author; the node's venue saw no marker and landed it on the next point it saw, after
    the handler had run flat, so a sleeve that sells on the first print it handles while
    long sold a print later on the node. Both now sell on the print the entry came due at."""
    from tests.nautilus.backtest.test_exit_flat import chasing_costs
    from tests.nautilus.backtest.test_order_book import deltas, prints

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=PRINT_EXIT, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    day = FORWARD[0]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        [tuple(deltas(day)), tuple(prints(day))],
    )

    base = midnight_ns(day) + 14 * 3_600 * SECOND_NS
    assert [(intent[0] - base) // SECOND_NS for intent in engine.intents] == [0, 1]
    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [("BUY", 100.0), ("SELL", 100.0)]


def test_a_replay_refuses_a_day_of_prints_without_its_book_as_a_card_does() -> None:
    """The replay path asks the same of its window as a card: a book hypothesis whose window
    holds a day of prints and no change of that day's book is refused, naming the name and
    the day — once the feed has passed the day, as a card's child refuses it, and with the
    node stopped before the refusal is raised."""
    from datetime import timedelta

    from tests.nautilus.backtest.test_subprocess import _session

    first = FORWARD[0]
    second = first + timedelta(days=1)
    hyp = hypothesis(resolution="tick", horizon="1d", data_requirements=["book", "trade"])
    points = [*_session(first, booked=True), *_session(second, booked=False, shift=300)]
    book = tuple(point for point in points if not hasattr(point, "trade_id"))
    printed = tuple(point for point in points if hasattr(point, "trade_id"))

    with pytest.raises(PreconditionError, match=f"no book change for DEMO.XNAS on {second}"):
        session.run_node(request_for(hyp=hyp), [instrument()], [book, printed])


LANDING = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Rests a buy under the book from the first handler it runs, and a second buy from the
    first handler that finds the first one on the book, so the second's instant is the
    first point whose handler saw the first order land."""

    config_cls = Config

    def on_start(self):
        self.first = None
        self.landed = False

    def on_order_book_deltas(self, deltas):
        self._handle(deltas.instrument_id)

    def on_trade_tick(self, tick):
        self._handle(tick.instrument_id)

    def _handle(self, instrument_id):
        if self.first is None:
            self.first = self.submit_entry(instrument_id, "BUY", qty=100, price=9.00)
        elif not self.landed and self.first.is_open:
            self.landed = True
            self.submit_entry(instrument_id, "BUY", qty=1, price=8.99)
'''


@pytest.mark.parametrize(("requirements", "landed_ms"), [(["book"], 40), (["book", "trade"], 20)])
def test_a_command_due_at_a_book_change_lands_after_its_handler_on_both_paths(
    requirements: list[str], landed_ms: int
) -> None:
    """A book handler is never held: the engine hands a batch of changes to the venue and to
    the sleeve before it settles the commands due then. A buy sent at the opening book under
    20 ms comes due at the change 20 ms later, whose handler still sees it sent; the change
    after sees it on the book. A print at the same instant is held behind a marker, so its
    handler sees it landed. Both paths alike."""
    from nautilus_trader.model.data import TradeTick
    from nautilus_trader.model.enums import AggressorSide, BookAction, OrderSide
    from nautilus_trader.model.identifiers import TradeId
    from nautilus_trader.model.objects import Price, Quantity

    from kanso.data.loaders.points import make_delta
    from tests.nautilus.backtest.test_exit_flat import chasing_costs
    from tests.nautilus.backtest.test_order_book import _id

    millisecond = 1_000_000
    base = midnight_ns(FORWARD[0]) + 14 * 3_600 * SECOND_NS
    book = [
        make_delta(_id(), BookAction.ADD, OrderSide.BUY, 1_000, 500, 1, 2, 0, base, base),
        make_delta(_id(), BookAction.ADD, OrderSide.SELL, 1_002, 500, 2, 2, 0, base, base),
    ]
    for step in (1, 2, 3):
        ts = base + 20 * millisecond * step
        book.append(
            make_delta(_id(), BookAction.UPDATE, OrderSide.BUY, 1_000, 500 + step, 1, 2, 0, ts, ts)
        )
    prints = [
        TradeTick(
            _id(),
            Price(10.01, 2),
            Quantity.from_int(1),
            AggressorSide.BUYER,
            TradeId(f"P{step}"),
            ts_event=base + 20 * millisecond * step,
            ts_init=base + 20 * millisecond * step,
        )
        for step in range(4)
    ]
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=requirements,
        costs=chasing_costs(20.0),
    )
    request = request_for(source=LANDING, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(20.0)}  # type: ignore[dict-item]
    groups = [tuple(book), tuple(prints)] if "trade" in requirements else [tuple(book)]
    node, engine = both(replace(request, venue_model=model), [instrument()], groups)

    assert [(intent[0] - base) // millisecond for intent in engine.intents] == [0, landed_ms]
    assert node.intents == engine.intents


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_agree_over_a_book_of_many_changes_an_instant_and_prints_that_share_one(
    latency_ms: float,
) -> None:
    """A level-two book whose instants carry two or four changes, with prints a millisecond
    after them, two to a nanosecond on some and one on others, and a sleeve that re-posts at
    the touch on every call: both paths hand it the same batches and the same prints, and
    agree order for order and fill for fill."""
    from tests.nautilus.backtest.conftest import POSTER, ticking
    from tests.nautilus.backtest.test_exit_flat import chasing_costs

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=POSTER, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    sessions = [ticking(day) for day in (FORWARD[0], date(2024, 3, 4))]
    book = tuple(point for changes, _ in sessions for point in changes)
    printed = tuple(point for _, made in sessions for point in made)
    node, engine = both(replace(request, venue_model=model), [instrument()], [book, printed])

    assert not engine.crashed, engine.traceback_tail
    assert engine.run.fills
    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills


@pytest.mark.parametrize("two", [False, True], ids=["one name", "two names"])
@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_agree_over_a_book_window_handed_in_chunks(
    latency_ms: float, two: bool
) -> None:
    """The same book and prints cut into chunks of at most seven points between instants, as
    a card's child is streamed them: the live path handed them a chunk at a time submits and
    fills what the research path does, chunked or whole, and records as released exactly the
    window's points in the order the whole window would have released them. With two names,
    the second a quiet one whose book changes never begin a batch and some of whose chunks
    hold its prints and none of its changes (`conftest.quiet`), which the research path
    refused to run before, whole or chunked."""
    from tests.nautilus.backtest.conftest import POSTER, QUIET, tick_groups
    from tests.nautilus.backtest.test_exit_flat import chasing_costs

    universe = [INSTRUMENT, f"{QUIET}.XNAS"] if two else [INSTRUMENT]
    hyp = hypothesis(
        universe=universe,
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=POSTER, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    request = replace(request, venue_model=model)
    groups = tick_groups((FORWARD[0], date(2024, 3, 4)), two=two)
    names = [instrument()] + ([instrument(QUIET)] if two else [])
    chunks = list(backtest._cut(groups, 7))
    released: list[object] = []

    whole = backtest.execute(request, names, groups)
    engine = backtest.execute_chunked(request, names, chunks)
    node = session.run_node_chunked(request, names, iter(chunks), sink=released.extend)

    assert len(chunks) > 10 and max(sum(map(len, chunk)) for chunk in chunks) <= 7
    assert not node.result.crashed
    assert {fill.instrument_id for fill in whole.run.fills} == set(universe)
    assert (engine.run, engine.intents) == (whole.run, whole.intents)
    assert node.intents == engine.intents
    assert node.result.run == engine.run
    fed = measured(ordered(groups, coincident=True), request.bounds[0])
    assert [_point(point) for point in measured(released, request.bounds[0])] == [
        _point(point) for point in fed
    ]
    assert node.released == len(fed)


@pytest.mark.parametrize("path", ["whole", "chunked", "node"])
def test_a_name_with_no_book_beside_one_with_its_book_is_still_refused(path: str) -> None:
    """The engine's own check is off for a held book's market data, so it is kanso's alone
    that refuses a name with prints and no book: beside a name whose book is in the stream,
    the quiet name's prints with none of its changes are refused on each path, naming that
    name alone, its first day and the load that fixes it."""
    from tests.nautilus.backtest.conftest import POSTER, QUIET, quiet, ticking

    days = (FORWARD[0], date(2024, 3, 4))
    hyp = hypothesis(
        universe=[INSTRUMENT, f"{QUIET}.XNAS"],
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
    )
    request = request_for(source=POSTER, hyp=hyp)
    busy = [ticking(day) for day in days]
    groups = [
        tuple(point for changes, _ in busy for point in changes),
        tuple(point for _, made in busy for point in made),
        tuple(point for day in days for point in quiet(day)[1]),
    ]
    names = [instrument(), instrument(QUIET)]
    chunks = list(backtest._cut(groups, 7))
    run = {
        "whole": lambda: backtest.execute(request, names, groups),
        "chunked": lambda: backtest.execute_chunked(request, names, chunks),
        "node": lambda: session.run_node_chunked(request, names, iter(chunks)),
    }[path]

    with pytest.raises(
        PreconditionError, match=f"no book change for {QUIET}.XNAS on {days[0]}"
    ) as refused:
        run()
    assert INSTRUMENT not in str(refused.value)
    assert f"load the book for {QUIET}.XNAS over {days[0]}.." in str(refused.value.remedy)


def test_a_venue_is_bound_to_the_markers_a_later_chunk_first_carries() -> None:
    """A level-two window cut to one point a chunk: the first chunk carries no flush marker
    and a later one does, so the node's venue is bound to the markers only when that chunk
    comes. Bound then, it settles what came due by a print before the marker hands the
    print to the author, and the node sells where the research path does."""
    from tests.nautilus.backtest.test_exit_flat import chasing_costs
    from tests.nautilus.backtest.test_order_book import deltas, prints

    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["book", "trade"],
        costs=chasing_costs(20.0),
    )
    request = request_for(source=PRINT_EXIT, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(20.0)}  # type: ignore[dict-item]
    request = replace(request, venue_model=model)
    day = FORWARD[0]
    groups = [tuple(deltas(day)), tuple(prints(day))]
    chunks = list(backtest._cut(groups, 1))
    rule = coincident(hyp)
    marked = [any(map(is_marker, ordered(chunk, coincident=rule))) for chunk in chunks]

    engine = backtest.execute(request, [instrument()], groups)
    node = session.run_node_chunked(request, [instrument()], iter(chunks))

    assert not marked[0] and any(marked)
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [("BUY", 100.0), ("SELL", 100.0)]
    assert node.intents == engine.intents
    assert node.result.run.fills == engine.run.fills


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_pay_a_stop_a_take_profit_in_flight_cut_alike(latency_ms: float) -> None:
    """A stop sent behind the sleeve's own take-profit still in flight is cut to nothing and
    owed; once the venue holds the take-profit open the owed stop cancels it and takes the
    position, at the same point on both paths, so the two agree order for order and fill
    for fill and both end the session flat."""
    from tests.nautilus.backtest.test_exit_flat import (
        chasing_costs,
        never_short,
        points,
        tp_in_flight_then_stop,
    )

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=tp_in_flight_then_stop(0), hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert never_short(engine.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
@pytest.mark.parametrize(
    "cancel",
    [
        "self.cancel_order(order)",
        "self.cancel_orders([order])",
        "self.cancel_all_orders(instrument_id)",
    ],
)
def test_the_two_paths_cancel_an_exit_still_in_flight_alike(cancel: str, latency_ms: float) -> None:
    """A resting exit cancelled in the handler that sent it, while the venue does not yet
    hold it, beside an exit at market. The node's live engines would lose a cancel sent
    then, or skip the order, and the backtest would land it behind the order; kanso holds
    the cancel back on the node until it has handed the order to the venue, so the two
    agree order for order and fill for fill, and the market exit it cut is paid at the same
    point on both."""
    from tests.nautilus.backtest.test_exit_flat import (
        CANCELLED_IN_FLIGHT,
        chasing_costs,
        points,
    )

    source = CANCELLED_IN_FLIGHT.replace(b"CANCEL", cancel.encode()).replace(
        b"round(float(tick.bid_price) - 0.05, 2)", b"round(float(tick.ask_price) * 1.5, 2)"
    )
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [
        ("BUY", 100.0),
        ("SELL", 100.0),
        ("SELL", 100.0),
    ]


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
@pytest.mark.parametrize(
    "cancels",
    [
        "self.cancel_order(order); self.cancel_order(order)",
        "self.cancel_order(order); self.cancel_all_orders(instrument_id)",
        "self.cancel_orders([order]); self.cancel_order(order)",
        "from nautilus_trader.model.objects import Price; "
        "self.modify_order(order, price=Price(round(float(tick.bid_price) - 0.04, 2), 2)); "
        "self.cancel_order(order)",
    ],
)
def test_the_two_paths_cancel_an_exit_still_in_flight_twice_alike(
    cancels: str, latency_ms: float
) -> None:
    """A marketable exit cancelled twice in the handler that sent it, or modified and then
    cancelled, while the venue does not yet hold it, beside an exit at market. On the
    backtest the first command leaves the order pending cancel or pending update, which the
    engine reports as open; the cancel after it must not read that as an order the venue
    held open, or the backtest drops it as spent, sends the market exit at full size and
    goes short where the node, whose order is still unsent, does not. Both paths cut the
    market exit, agree order for order and fill for fill, and are flat before the sleeve
    sells short on its own."""
    from tests.nautilus.backtest.test_exit_flat import (
        CANCELLED_IN_FLIGHT,
        chasing_costs,
        never_short,
        points,
    )

    source = CANCELLED_IN_FLIGHT.replace(b"CANCEL", cancels.encode())
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert never_short(engine.run.fills[:2]) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
def test_the_two_paths_leave_an_exit_modified_in_flight_alike(latency_ms: float) -> None:
    """A marketable exit modified in the handler that sent it, while the venue does not
    yet hold it, beside an exit at market. On the backtest the modify leaves it pending
    update, which the engine reports as open; the exit at market must not cancel it as a
    resting order and count it spent, or the backtest sends the market exit whole and goes
    short where the node, whose order is still unsent, does not. Both paths leave it to
    fill, agree order for order and fill for fill, and match the three fills the sleeve
    asks for."""
    from tests.nautilus.backtest.test_exit_flat import (
        CANCELLED_IN_FLIGHT,
        MODIFIED,
        chasing_costs,
        points,
    )

    source = CANCELLED_IN_FLIGHT.replace(b"CANCEL", MODIFIED.encode())
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [
        ("BUY", 100.0),
        ("SELL", 100.0),
        ("SELL", 100.0),
    ]


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
@pytest.mark.parametrize("source", ["EMULATED_STOP", "BATCH_WITH_EMULATED"])
def test_the_two_paths_cancel_an_order_the_emulator_holds_alike(
    source: str, latency_ms: float
) -> None:
    """An order held by the engine's order emulator, cancelled by an exit at market or in a
    batch beside a resting exit, is taken out by the emulator at once on both paths — though
    on the node its cancelled event reaches the order only once the live execution engine's
    queue drains — so the two agree order for order and fill for fill, and neither holds the
    position to the end of the window or goes past flat."""
    from tests.nautilus.backtest import test_exit_flat

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=test_exit_flat.chasing_costs(latency_ms),
    )
    request = request_for(source=getattr(test_exit_flat, source), hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **test_exit_flat.chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model), [instrument()], test_exit_flat.points(sessions)
    )

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert test_exit_flat.never_short(engine.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize(
    ("source", "latency_ms"),
    [
        (source, latency_ms)
        for source in ("MODIFIED_OPEN", "bracket:plain", "bracket:emulated")
        for latency_ms in (0.0, 20.0)
    ]
    + [("MODIFIED_OPEN", 2500.0)],
)
def test_the_two_paths_size_an_exit_at_market_beside_orders_not_yet_live_alike(
    source: str, latency_ms: float
) -> None:
    """An exit at market beside an order the venue holds whose modify is still in flight, or
    beside the exits of a bracket whose entry has not filled. The first is not cancelled —
    on a node the cancel would overtake the modify, which the backtest lands first — and
    counts until the modify lands; the second do not count, since they can fill only after
    the entry. So the two paths agree order for order and fill for fill, and neither holds
    the position to the end of the window or goes past flat — at 2500 ms too, longer than
    the gap between points, where the cancel goes out as the venue takes the order, on the
    next point with the modify still unanswered, and lands behind it all the same. Measured
    on the round before this test: with the modified order cancelled and counted spent, at
    0 ms the backtest went short 100 and the node did not, and at 20 ms the node sent an
    owed exit the backtest never did; with the bracket's exits counted, both paths sold 80
    of 100 and held the rest to the end of the window."""
    from tests.nautilus.backtest import test_exit_flat

    if source.startswith("bracket:"):
        body = test_exit_flat.BRACKETS[source.split(":")[1]]
        code = test_exit_flat.BRACKET_UNFILLED.replace(b"EMULATION", body)
    else:
        code = getattr(test_exit_flat, source)
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=test_exit_flat.chasing_costs(latency_ms),
    )
    request = request_for(source=code, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **test_exit_flat.chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model), [instrument()], test_exit_flat.points(sessions)
    )

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert test_exit_flat.never_short(engine.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0, 2500.0])
def test_the_two_paths_pay_an_exit_behind_a_modify_sent_on_every_point_alike(
    latency_ms: float,
) -> None:
    """An exit at market beside a resting exit the sleeve modifies on every quote, with no
    print between quotes to pay the owed exit on. The cancel it holds back is sent at 0 ms
    as the venue answers the modify, and under a latency on the next quote, answered or not
    (at 20 ms and at 2500 ms alike it is not, the quotes being a second apart); the modify
    was stamped first, so the cancel lands behind it on both paths, where a cancel sent at
    once would overtake the modify on a node, and the owed exit is paid at the same quote on
    both. So the two agree order for order and fill for fill and both are flat.
    Measured on the round before this test: neither path cancelled the order, the market exit
    was owed at every quote and never paid, and both held the position to the end."""
    from tests.nautilus.backtest import test_exit_flat

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote"],
        costs=test_exit_flat.chasing_costs(latency_ms),
    )
    request = request_for(source=test_exit_flat.MODIFIED_EVERY_QUOTE, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **test_exit_flat.chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        test_exit_flat.quotes_only(test_exit_flat.points(sessions)),
    )

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [
        ("BUY", 100.0),
        ("SELL", 100.0),
    ]


@pytest.mark.parametrize("latency_ms", [20.0, 2500.0])
def test_a_cancel_held_behind_a_modify_every_point_goes_out_before_the_latest_is_answered(
    latency_ms: float,
) -> None:
    """Under a latency, the cancel an exit at market holds behind a modify goes out on the
    next quote, and for a sleeve that modifies on every quote the order then reads
    `ACCEPTED`, not `PENDING_UPDATE`. A latency shorter than the second between quotes has
    answered the latest modify by then — a quote feed is marked, so what came due by a quote
    lands before its handler runs — and a longer one has not, only an earlier one. Both
    paths stay flat and agree. Measured on the round before this test: a docstring said the
    order read `PENDING_UPDATE` there at 2500 ms, and on both paths it read `ACCEPTED`; and
    before a quote feed was always marked, the 20 ms modify was still unanswered there too,
    because the quote was handed to the author before what it had made due landed."""
    from tests.nautilus.backtest import test_exit_flat

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote"],
        costs=test_exit_flat.chasing_costs(latency_ms),
    )
    source = test_exit_flat.MODIFIED_EVERY_QUOTE + test_exit_flat.seen_at_send(latency_ms < 1_000)
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **test_exit_flat.chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        test_exit_flat.quotes_only(test_exit_flat.points(sessions)),
    )

    assert not engine.crashed, engine.traceback_tail
    assert not node.crashed, node.traceback_tail
    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert test_exit_flat.never_short(engine.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("last", ["session", "window"])
@pytest.mark.parametrize("unsettled", ["modified", "in_flight"])
def test_the_two_paths_pay_an_exit_asked_for_on_a_last_point_on_it_alike(
    unsettled: str, last: str
) -> None:
    """With no latency stated, an exit at market cut by an order the venue has not settled —
    one whose modify it has not answered, or one still on its way to it — is paid as the
    venue answers that order, which both paths do before the next point. Asked for on a
    session's last quote or the window's, both paths sell the 100 at that quote and agree
    order for order and fill for fill. Measured on the round before this test: both paid it
    on the next session's first quote, and at the window's last quote never."""
    from tests.nautilus.backtest import test_exit_flat

    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    quote, instant = test_exit_flat.last_quotes(sessions)[last]
    source = test_exit_flat.exiting_on(test_exit_flat.UNSETTLED[unsettled], quote)
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote"],
        costs=test_exit_flat.chasing_costs(0.0),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **test_exit_flat.chasing_costs(0.0)}  # type: ignore[dict-item]
    node, engine = both(
        replace(request, venue_model=model),
        [instrument()],
        test_exit_flat.quotes_only(test_exit_flat.points(sessions)),
    )

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty) for fill in engine.run.fills] == [
        ("BUY", 100.0),
        ("SELL", 100.0),
    ]
    assert engine.run.fills[1].ts_ns == instant


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
@pytest.mark.parametrize("price", ["round(float(tick.ask_price) + 0.03, 2)", "99.0"])
@pytest.mark.parametrize(
    "cancel",
    [
        "self.cancel_order(order)",
        "self.cancel_orders([order])",
        "self.cancel_all_orders(instrument_id)",
    ],
)
def test_the_two_paths_cancel_an_exit_the_venue_holds_open_alike(
    cancel: str, price: str, latency_ms: float
) -> None:
    """A resting exit the venue holds open, cancelled beside an exit at market, is cancelled
    on both paths by every one of the three calls, so the two agree order for order and fill
    for fill and neither goes past flat. Measured before the node's venue took a batch of
    cancels: `cancel_orders` was lost there, the exit went on resting, and at 0 ms it filled
    after the market exit and left the node short 100, while at 20 ms the node counted it as
    waiting on its cancel and never sold the position the backtest closed."""
    from tests.nautilus.backtest.test_exit_flat import (
        CANCELLED_OPEN,
        chasing_costs,
        never_short,
        points,
    )

    source = CANCELLED_OPEN.replace(b"CANCEL", cancel.encode()).replace(b"PRICE", price.encode())
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    assert never_short(node.run.fills) == (100.0, 100.0, 0.0)


@pytest.mark.parametrize("latency_ms", [0.0, 20.0])
@pytest.mark.parametrize(
    "cancel",
    [
        "self.cancel_order(order)",
        "self.cancel_orders([order])",
        "self.cancel_all_orders(instrument_id)",
    ],
)
def test_the_two_paths_cancel_an_order_in_the_handler_that_sent_it_alike(
    cancel: str, latency_ms: float
) -> None:
    """An order cancelled in the handler that sent it lands at the venue ahead of its cancel
    on both paths: the node holds the cancel until it has handed the order to the venue,
    then sends it, so the two agree fill for fill, and with no latency stated the order is
    cancelled before anything further is matched and never fills."""
    from tests.nautilus.backtest.test_exit_flat import (
        SENT_AND_CANCELLED,
        chasing_costs,
        points,
    )

    source = SENT_AND_CANCELLED.replace(b"CANCEL", cancel.encode())
    sessions = (date(2024, 3, 4), date(2024, 3, 5))
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        costs=chasing_costs(latency_ms),
    )
    request = request_for(source=source, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), **chasing_costs(latency_ms)}  # type: ignore[dict-item]
    node, engine = both(replace(request, venue_model=model), [instrument()], points(sessions))

    assert node.intents == engine.intents
    assert node.run.fills == engine.run.fills
    if latency_ms == 0.0:
        assert [(fill.side, fill.qty) for fill in node.run.fills] == [("BUY", 100.0)]


def test_the_two_paths_hold_cancels_in_flight_alike_through_a_flicker() -> None:
    """A re-posting sleeve under latency has cancels and inserts in flight at once; both
    paths land each at the first point after its delay, so neither path fills or denies an
    order the other does not."""
    hyp = hypothesis(
        resolution="tick",
        horizon="1d",
        data_requirements=["quote", "trade"],
        risk_limits={"max_position_pct": 100, "max_drawdown_pct": 40, "max_leverage": 1},
    )
    request = request_for(source=POSTING, hyp=hyp)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "latency_ms": 5}  # type: ignore[arg-type]
    quotes_ = flickering(FORWARD[0], 150, 2_000_000)
    node, engine = both(replace(request, venue_model=model), [instrument()], [tuple(quotes_)])

    assert node.intents == engine.intents
    assert len(node.intents) > 10, "the sleeve kept re-posting through the flicker"
    assert len(node.intents) < 150, "and the delay cost it re-posts the zero-latency sleeve made"
    assert node.run.fills == engine.run.fills


def test_the_two_paths_apply_a_corporate_action_identically() -> None:
    """A split is applied by the venue, and both paths run the same simulated venue."""
    node, engine = both(
        request_for(source=HOLDING),
        [instrument(info=SPLIT_SCHEDULE)],
        [tuple(restated(FORWARD))],
    )

    assert node.intents == engine.intents
    assert [(order[2], order[3]) for order in node.intents] == [("BUY", 1_005.0), ("SELL", 100.0)]
    assert node.run.equity == engine.run.equity


HOLDING_DEMO = b"""
from kanso.nautilus.strategy import KansoStrategy


class Strategy(KansoStrategy):
    def on_start(self) -> None:
        self.bought = False

    def on_bar(self, bar) -> None:
        if not self.bought and bar.bar_type.instrument_id.symbol.value == "DEMO":
            self.bought = True
            self.submit_entry(bar.bar_type.instrument_id, "BUY", notional=10_050.0)
"""
"""Buys DEMO on its first bar and holds it to the window's close."""


def test_the_two_paths_mark_a_held_name_unprinted_since_its_split_restated() -> None:
    """DEMO prints nothing on its ex-date and OTHR, on DEMO's venue, does, which applies the
    split: both paths hold 100 new shares at that end, mark DEMO's eve price restated into
    them and strike what the eve struck. Marked as printed, the 100 were worth a tenth of
    that, on either path."""
    demo = [bar for bar in restated(FORWARD) if day_of(bar.ts_event) != SPLIT_EX]
    node, engine = both(
        request_for(source=HOLDING_DEMO, hyp=hypothesis(universe=[INSTRUMENT, OTHER_ID])),
        [instrument(info=SPLIT_SCHEDULE), instrument(OTHER)],
        [tuple(demo), tuple(bars(FORWARD, OTHER))],
    )

    ends = engine.run.period_ends_ns
    ex = next(index for index, end in enumerate(ends) if day_of(end) == SPLIT_EX)
    assert [held.qty for held in engine.run.held if held.ts_ns == ends[ex]] == [100.0]
    assert engine.run.equity[ex] == pytest.approx(engine.run.equity[ex - 1])
    assert node.run.equity == engine.run.equity
    assert node.run.held == engine.run.held


def test_the_two_paths_order_a_split_among_the_fills_of_its_instant_alike() -> None:
    """DEMO's eve bar and OTHR's first bar of the ex-date are both published at 00:30, the
    eve's first: it fills a resting buy of DEMO at 9 in the old shares, and OTHR's bar then
    applies the split. Both paths record that one fill of the instant came before the split,
    and their fill paths read one fall."""
    from kanso.criteria.quantities import fill_path_drawdown_pct
    from tests.nautilus.backtest.test_split_basis import (
        RESTS,
        _latent,
        _listed,
        _straddling,
    )
    from tests.nautilus.backtest.test_splits import REVERSE

    node, engine = both(
        _latent((INSTRUMENT, OTHER_ID), RESTS.replace(b"HOLDS", b"True"), 0.0),
        [_listed(INSTRUMENT, info=REVERSE), _listed(OTHER_ID)],
        _straddling(),
    )

    assert [item.fills_before for item in engine.run.adjustments] == [1]
    assert node.run.adjustments == engine.run.adjustments
    assert node.run.fills == engine.run.fills
    assert fill_path_drawdown_pct(node.run) == fill_path_drawdown_pct(engine.run)


def test_the_two_paths_cancel_across_a_corporate_action_identically() -> None:
    """The order the venue has to reach before the exchange does, on both paths.

    A take-profit resting at fifty is unreachable at ten and marketable at a hundred, so a
    path that cancelled a bar late would fill 1,005 shares at fifty and end tens of
    thousands richer than the other. Both cancel before the ex-date's bar is matched, so
    neither fills and the equity curves are the same number at every period end.
    """
    node, engine = both(
        request_for(source=RESTING),
        [instrument(info=SPLIT_SCHEDULE)],
        [tuple(restated(FORWARD))],
    )

    assert node.intents == engine.intents
    assert [(order[2], order[3]) for order in node.intents] == [("BUY", 1_005.0), ("SELL", 1_005.0)]
    assert [(fill.side, fill.qty) for fill in node.run.fills] == [("BUY", 1_005.0)]
    assert node.run.equity == engine.run.equity


def test_the_sleeve_is_told_of_a_corporate_action_on_both_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The venue announces a split as it applies it, and the sleeve hears it on either path.

    The node's exchange sends on a relay rather than on the node's own bus, and the
    announcement used to stop there: the sleeve on a stage held no split and booked no
    payment in lieu, so a strategy that restates its own history at a split, or sizes its
    next order by its balance, traded differently in a stage than in its card — measured,
    a stock sleeve whose certification warmup held a ten-for-one split entered its first
    three names in another order. Both sleeves now hold the one split and the same cash.
    """
    made: list[Any] = []
    original = backtest._sleeve

    def recording(request: backtest.RunRequest) -> tuple[Any, Any]:
        cls, config = original(request)

        class Recorded(cls):  # type: ignore[misc, valid-type]
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                super().__init__(*args, **kwargs)
                made.append(self)

        return Recorded, config

    monkeypatch.setattr(backtest, "_sleeve", recording)
    both(request_for(source=HOLDING), [instrument(info=SPLIT_SCHEDULE)], [tuple(restated(FORWARD))])

    engine, node = made
    assert [split.ex_date for split in node._restated[INSTRUMENT]] == [SPLIT_EX]
    assert node._restated == engine._restated
    assert node._cash == engine._cash


DIVIDEND_TAKER = b"""
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Strategy(KansoStrategy):
    \"\"\"Buys a share for every cent of dividend declared, the moment it is declared.\"\"\"

    config_cls = KansoConfig

    def on_bar(self, bar) -> None:
        return

    def on_data(self, data) -> None:
        if data.kind == "dividend":
            self.submit_entry(data.instrument_id, "BUY", qty=round(data.cash * 100))
"""


def declared(cents: int, day: int) -> CustomData:
    """A dividend of `cents` declared at the close of the window's `day`-th day."""
    at = midnight_ns(FORWARD[0]) + day * 86_400 * 1_000_000_000 + 16 * 3_600 * 1_000_000_000
    return CustomData(
        DataType(CorporateAction),
        CorporateAction(
            ts_event=at,
            ts_init=at + 1_000_000_000,
            instrument_id=InstrumentId.from_str(INSTRUMENT),
            kind="dividend",
            ratio=1.0,
            cash=cents / 100,
            currency="USD",
            ex_date_ns=at + 14 * 86_400 * 1_000_000_000,
        ),
    )


def test_a_custom_requirement_reaches_the_sleeve_without_a_subscription_of_its_own() -> None:
    """The harness subscribes every data requirement, a registered custom type included.

    A researched `strategy.py` may not import `kanso.data`, so the class a subscription
    needs is out of its reach: a hypothesis that required `corporate_action` used to be
    loaded its points and never shown one. Both paths now hand each declaration to
    `on_data` as the type itself, at the instant it became public.
    """
    hyp = hypothesis(data_requirements=["bar", "corporate_action"])
    groups = [tuple(bars(FORWARD)), (declared(24, 3), declared(26, 10))]

    node, engine = both(request_for(source=DIVIDEND_TAKER, hyp=hyp), [instrument()], groups)

    assert node.intents == engine.intents
    assert [(order[2], order[3]) for order in engine.intents] == [("BUY", 24.0), ("BUY", 26.0)]


FUNDED_SIZER = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Strategy(KansoStrategy):
    """Holds the perpetual from its fifth bar, and at every settlement adds a size read off
    the last digits of the balance, which moves with every payment the harness books."""

    config_cls = KansoConfig

    def on_start(self) -> None:
        self.bars = 0

    def on_bar(self, bar) -> None:
        self.bars += 1
        if self.bars == 5:
            self.submit_entry(bar.bar_type.instrument_id, "BUY", qty=10)

    def on_data(self, data) -> None:
        if self.bars >= 5:
            self.submit_entry(data.instrument_id, "BUY", qty=1 + int(self.balance * 1000) % 7)
'''


def test_the_two_paths_fund_a_held_perpetual_alike() -> None:
    """Both paths book every settlement into the balance before the sleeve is handed it,
    and both extractions book it once: the intents sized off that balance, the payments
    and the equity curve are the same on the node as in the engine."""
    from tests.nautilus.backtest.conftest import perpetual
    from tests.nautilus.backtest.test_funding import generated, perp_hypothesis, perp_request

    points = generated("1h")
    groups = [
        tuple(point for point in points if not isinstance(point, Funding)),
        tuple(CustomData(DataType(Funding), p) for p in points if isinstance(p, Funding)),
    ]

    node, engine = both(perp_request(perp_hypothesis("1h"), FUNDED_SIZER), [perpetual()], groups)

    assert len(engine.run.funding) == 3 * 4  # every settlement of the four sessions
    assert node.intents == engine.intents
    assert node.run.funding == engine.run.funding
    assert node.run.equity == engine.run.equity


RESTING_BUY = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    limit: float = 9.75


class Strategy(KansoStrategy):
    """Rests one buy under the market on the first session and waits for the market."""

    config_cls = Config

    def on_start(self) -> None:
        self.placed = False

    def on_bar(self, bar) -> None:
        if not self.placed:
            self.placed = True
            self.submit_entry(
                bar.bar_type.instrument_id, "BUY", qty=100, price=self.kanso_config.limit
            )
'''
"""The saw-tooth's lowest print is 9.75, reached on the fourth session and never passed."""


def rested(
    limit: float, rule: str, **costs: object
) -> tuple[backtest.RunResult, backtest.RunResult]:
    """A buy resting at `limit` under a venue model whose `limit_fill` is `rule`, and whose
    costs are otherwise the replay suite's with `costs` stated over them, on both paths."""
    request = request_for(source=RESTING_BUY)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "limit_fill": rule, **costs}  # type: ignore[arg-type]
    subject = replace(request, venue_model=model, overrides={"limit": limit})
    return both(subject, [instrument()], [tuple(bars(FORWARD))])


def test_a_limit_the_market_only_touches_fills_on_a_touch_on_both_paths() -> None:
    node, engine = rested(9.75, "touch")

    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty, fill.px) for fill in engine.run.fills] == [("BUY", 100.0, 9.75)]


def test_a_limit_the_market_only_touches_never_fills_through_on_both_paths() -> None:
    node, engine = rested(9.75, "through")

    assert node.intents == engine.intents
    assert node.intents, "the order was placed, and it rested"
    assert node.run.fills == engine.run.fills == ()


@pytest.mark.parametrize("rule", ["touch", "through"])
def test_a_limit_the_market_trades_through_fills_at_its_price_either_way(rule: str) -> None:
    node, engine = rested(9.8, rule)

    assert node.run.fills == engine.run.fills
    assert [(fill.side, fill.qty, fill.px) for fill in engine.run.fills] == [("BUY", 100.0, 9.8)]


def test_the_two_paths_charge_a_resting_fill_the_maker_rate_alike() -> None:
    """The node's venue reports the fill as a maker's exactly as the research engine does,
    so one extraction charges it one rate: here a rebate of a fifth of a basis point."""
    node, engine = rested(9.8, "touch", maker_bps=-0.2)

    assert node.run.fills == engine.run.fills
    (fill,) = engine.run.fills
    assert fill.maker is True
    assert fill.cost == pytest.approx(-100 * 9.8 * 0.2 / 10_000)
    assert node.run.equity == engine.run.equity


# --- what a quote or a print fills on the top-of-book venue --------------------

T0 = midnight_ns(date(2024, 3, 4)) + 15 * 3_600 * SECOND_NS
"""15:00 UTC on a forward session; every instant below is in milliseconds after it."""
MS = 1_000_000

POSTED = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    qty: int = 100
    limit: float = 9.9


class Strategy(KansoStrategy):
    """Rests one buy on the first quote or print it is handed, and waits for the market."""

    config_cls = Config

    def on_start(self) -> None:
        self.placed = False

    def _rest(self, tick) -> None:
        if not self.placed:
            self.placed = True
            self.submit_entry(
                tick.instrument_id, "BUY", qty=self.kanso_config.qty, price=self.kanso_config.limit
            )

    def on_quote_tick(self, tick) -> None:
        self._rest(tick)

    def on_trade_tick(self, tick) -> None:
        self._rest(tick)
'''


def quote(
    bid: float,
    ask: float,
    event_ms: int,
    init_ms: int,
    bid_size: int = 1_000,
    ask_size: int = 1_000,
) -> QuoteTick:
    """A quote stamped `event_ms` by the participant and published at `init_ms`."""
    return QuoteTick(
        InstrumentId.from_str(INSTRUMENT),
        Price(bid, 2),
        Price(ask, 2),
        Quantity.from_int(bid_size),
        Quantity.from_int(ask_size),
        T0 + event_ms * MS,
        T0 + init_ms * MS,
    )


def trade(px: float, size: int, event_ms: int, init_ms: int, number: int) -> TradeTick:
    """A print with no aggressor, stamped and published the same way."""
    return TradeTick(
        InstrumentId.from_str(INSTRUMENT),
        Price(px, 2),
        Quantity.from_int(size),
        AggressorSide.NO_AGGRESSOR,
        TradeId(f"T{number}"),
        T0 + event_ms * MS,
        T0 + init_ms * MS,
    )


def posted(
    qty: int, limit: float, points: list[object], rule: str = "touch", latency_ms: float = 0.0
) -> tuple[backtest.RunResult, backtest.RunResult]:
    """A buy of `qty` resting at `limit` from the first point, over these quotes and prints,
    under a venue model whose `limit_fill` is `rule` and whose latency is `latency_ms`."""
    hyp = hypothesis(resolution="tick", horizon="1d", data_requirements=["quote", "trade"])
    request = request_for(hyp=hyp, source=POSTED)
    model = dict(request.venue_model)
    model["costs"] = {**dict(model["costs"]), "limit_fill": rule}  # type: ignore[arg-type]
    if latency_ms:
        model["costs"]["latency_ms"] = latency_ms  # type: ignore[index]
    subject = replace(request, venue_model=model, overrides={"qty": qty, "limit": limit})
    groups = [
        group
        for group in (
            tuple(point for point in points if isinstance(point, QuoteTick)),
            tuple(point for point in points if isinstance(point, TradeTick)),
        )
        if group
    ]
    return both(subject, [instrument()], groups)


def fills_of(result: backtest.RunResult) -> list[tuple[int, float, float, bool]]:
    """Each fill as its instant in milliseconds after `T0`, its quantity, price and maker flag."""
    return [(round((f.ts_ns - T0) / MS), f.qty, f.px, f.maker) for f in result.run.fills]


@pytest.mark.parametrize("rule", ["touch", "through"])
@pytest.mark.parametrize(
    "beyond",
    [trade(9.59, 89, 20, 20, 1), quote(9.55, 9.60, 20, 20, ask_size=89)],
    ids=["print", "quote"],
)
def test_a_point_beyond_a_resting_limit_fills_it_whole_on_both_paths(
    beyond: object, rule: str
) -> None:
    """A buy of 445 resting at 9.62 under 9.65/9.70, met by a print of 89 at 9.59 or a quote
    whose ask of 89 is at 9.60: the engine fills the 89 and then the other 356 at the limit,
    under either rule and on both paths, because a market that moved through a limit is
    assumed to have had the size (`kanso.nautilus.facts`)."""
    node, engine = posted(445, 9.62, [quote(9.65, 9.70, 10, 10), beyond], rule)

    assert node.intents == engine.intents
    assert fills_of(node) == fills_of(engine) == [(20, 89.0, 9.62, True), (20, 356.0, 9.62, True)]


STALE = {
    "quote": [quote(9.99, 10.01, 10, 10), quote(9.95, 10.0, 20, 20), quote(9.8, 9.85, 15, 50)],
    "print": [quote(9.99, 10.01, 10, 10), quote(9.95, 10.0, 20, 20), trade(9.85, 100, 15, 50, 1)],
}
"""A buy of 100 rests at 9.90 from the first quote; a quote or a print through it is stamped
at 15 ms, before the venue's last update at 20 ms, and published at 50 ms."""


@pytest.mark.parametrize(
    ("latency_ms", "filled"),
    [(0, [(50, 100.0, 9.9, True)]), (20, [(50, 100.0, 9.85, False)])],
    ids=["no-latency", "20ms"],
)
@pytest.mark.parametrize("kind", ["quote", "print"])
def test_the_two_paths_apply_a_point_published_after_a_later_one(
    kind: str, latency_ms: int, filled: list[tuple[int, float, float, bool]]
) -> None:
    """The top-of-book venue applies every quote and print the sleeve is handed, on both
    paths alike, where it used to skip one stamped before its book's last update and leave
    the order unfilled. With no latency the resting buy fills at its price as a maker; at
    20 ms it lands with the late point and takes it."""
    node, engine = posted(100, 9.9, STALE[kind], latency_ms=latency_ms)

    assert node.intents == engine.intents
    assert fills_of(node) == fills_of(engine) == filled


STALE_PRINTS = [
    quote(9.99, 10.01, 10, 10),
    quote(9.95, 10.0, 20, 20),
    *[trade(9.9, 100, 15 + 10 * k, 30 + 10 * k, k) for k in range(4)],
]
"""A buy rests at 9.90 from the first quote; four prints of 100 at its price follow, each
published 15 ms after it was stamped, so the first, at 30 ms, is stamped before the venue's
last update at 20 ms."""


def test_stale_prints_at_the_price_fill_by_their_size_on_both_paths() -> None:
    """A buy of 320 at 9.90 and the four prints: the first used to be skipped, and now each
    print fills by its own size. At no latency only — under 20 ms the buy lands on the first
    print's instant, which the venue used to skip on both paths and now applies, and there
    the two paths credit the print differently (pinned in `tests/nautilus/paths/test_parity.py`)."""
    node, engine = posted(320, 9.9, STALE_PRINTS)

    assert node.intents == engine.intents
    assert (
        fills_of(node)
        == fills_of(engine)
        == [
            (30, 100.0, 9.9, True),
            (40, 100.0, 9.9, True),
            (50, 100.0, 9.9, True),
            (60, 20.0, 9.9, True),
        ]
    )


def test_the_two_paths_charge_a_resting_fill_its_per_share_charge_alike() -> None:
    """The node's venue reports the fill as a maker's exactly as the research engine does,
    so one extraction charges it one schedule: here $0.0040 on each of its 100 shares."""
    node, engine = rested(9.8, "touch", maker_per_share=0.004, commission_per_share=0.014)

    assert node.run.fills == engine.run.fills
    (fill,) = engine.run.fills
    assert fill.maker is True
    assert fill.cost == pytest.approx(100 * 0.004)
    assert node.run.equity == engine.run.equity


def test_the_two_paths_charge_a_taker_its_ticks_within_its_limit_alike() -> None:
    """A buy limited at 10.50, over the market when it lands, is taken at once on both paths;
    one extraction charges it a cent a share over what it paid without the key, and records
    the increment and the limit it was charged under."""
    node, engine = rested(10.5, "touch", slippage_ticks=1.0)
    _, unticked = rested(10.5, "touch")

    assert node.run.fills == engine.run.fills
    (fill,) = engine.run.fills
    assert (fill.maker, fill.tick, fill.limit) == (False, 0.01, 10.5)
    assert fill.px < 10.5
    assert fill.cost - unticked.run.fills[0].cost == pytest.approx(100 * 0.01)
    assert node.run.equity == engine.run.equity


def test_the_two_paths_agree_on_quotes_and_trades_too() -> None:
    """Every data requirement a hypothesis can declare reaches both exchanges alike."""
    hyp = hypothesis(data_requirements=["bar", "quote", "trade"])
    groups = [tuple(bars(FORWARD)), tuple(quotes(FORWARD)), tuple(trades(FORWARD))]

    node, engine = both(request_for(hyp=hyp), [instrument()], groups)

    assert node.intents == engine.intents


def test_the_two_paths_agree_across_two_instruments() -> None:
    """Points sharing an instant are released in the order the engine would deliver them."""
    hyp = hypothesis(universe=[INSTRUMENT, OTHER_ID])
    groups = [tuple(bars(FORWARD)), tuple(bars(FORWARD, OTHER))]

    node, engine = both(request_for(hyp=hyp), [instrument(), instrument(OTHER)], groups)

    assert node.intents == engine.intents


def test_the_two_paths_agree_with_a_construct_attached() -> None:
    """An attached construct is an actor on both paths and decides the same thing on each."""
    request = request_for(source=FLAT, modifiers=(("filter", BLOCKING_FILTER, {"allow": True}),))

    node, engine = both(request, [instrument()], [tuple(bars(FORWARD))])

    assert node.intents == engine.intents


def test_the_measured_run_is_the_same_on_both_paths() -> None:
    """One extraction, one cost model: the equity curve matches, not only the orders."""
    node, engine = both(request_for(), [instrument()], [tuple(bars(FORWARD))])

    assert node.run.equity == engine.run.equity
    assert [trade.pnl_net for trade in node.run.trades] == [
        trade.pnl_net for trade in engine.run.trades
    ]


def test_the_paths_agree_at_a_speed_as_well_as_at_speed_zero() -> None:
    """The flow control holds at every speed; pacing is on top of it, not instead of it."""
    request = request_for()
    groups = [tuple(bars(FORWARD))]
    engine = backtest.execute(request, [instrument()], groups)

    paced = session.run_node(request, [instrument()], groups, speed=DAY_IN_A_BLINK)

    assert paced.intents == engine.intents


def test_a_free_running_feed_does_not_agree() -> None:
    """Without the wait the node fills bars late, which is the whole reason for the wait."""
    request = request_for()
    groups = [tuple(bars(FORWARD))]
    engine = backtest.execute(request, [instrument()], groups)

    loose = session.run_node(request, [instrument()], groups, settle_turns=0)

    assert loose.intents != engine.intents


# --- what makes it work -------------------------------------------------------


def test_a_bar_reaches_the_simulated_venue() -> None:
    """The sandbox's own subscription never matches a bar, so the session subscribes it."""
    node, _ = both(request_for(), [instrument()], [tuple(bars(FORWARD))])

    assert node.run.trades
    assert node.run.fills


def test_ordered_is_the_stable_sort_the_engine_uses() -> None:
    """Points sharing an instant keep the order their groups were added in."""
    from kanso.nautilus.cross_section import is_marker

    first, second = bars(FORWARD), bars(FORWARD, OTHER)

    stream = ordered([tuple(first), tuple(second)])

    assert stream[0] is first[0]
    assert stream[1] is second[0]
    assert is_marker(stream[2]) and is_marker(stream[3])
    assert len(stream) == 2 * len(first) + 2 * len(second)
    assert stream[4] is first[1]
    assert stream[5] is second[1]


# --- failure ------------------------------------------------------------------


def test_a_strategy_that_raises_stops_the_node_rather_than_the_process() -> None:
    """A live engine would kill the interpreter; the session asks for a graceful stop."""
    replayed = session.run_node(request_for(source=RAISING), [instrument()], [tuple(bars(FORWARD))])

    assert replayed.result.crashed
    assert replayed.result.reason == backtest.EXCEPTION
    assert replayed.intents == ()
    assert replayed.released < len(bars(FORWARD))
    assert replayed.clock_ns is not None


RAISING_LATER = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Runs three bars and asks the impossible of the fourth."""

    config_cls = Config

    def on_start(self):
        self.seen = 0

    def on_bar(self, bar) -> None:
        self.seen += 1
        if self.seen == 4:
            raise RuntimeError("the replay asked for the impossible")
'''


@pytest.mark.parametrize("cap", [1, 2, 10**9])
def test_a_node_stopped_in_a_later_chunk_reports_what_it_released(cap: int) -> None:
    """A strategy that raises on the fourth bar stops the node part-way through a chunk that
    is not the first when the window is handed a bar or two at a time. The session counts,
    hands its sink and resumes from exactly the four bars it released — the fourth was
    released before its handler raised — as it does over the window handed whole."""
    window = tuple(bars(FORWARD))
    released: list[object] = []

    replayed = session.run_node_chunked(
        request_for(source=RAISING_LATER),
        [instrument()],
        iter(backtest._cut([window], cap)),
        sink=released.extend,
    )

    assert replayed.result.crashed
    assert replayed.result.reason == backtest.EXCEPTION
    assert replayed.released == 4
    assert [point for point in released if not is_marker(point)] == list(window[:4])
    assert replayed.clock_ns == int(window[3].ts_init)


def _stopping(*_: object) -> None:
    """The stop handler a lane installs before anything it runs builds a node."""


@pytest.fixture
def own_signals() -> Iterator[None]:
    """The process's stop signals, handled the way a lane handles them, for one test."""
    saved = {number: signal.getsignal(number) for number in session.NODE_SIGNALS}
    for number in session.NODE_SIGNALS:
        signal.signal(number, _stopping)
    yield
    for number, handler in saved.items():
        signal.signal(number, handler)


@pytest.mark.usefixtures("own_signals")
@pytest.mark.parametrize("loop", ["asyncio", "uvloop"])
def test_a_node_leaves_the_process_that_built_it_its_stop_signals(
    loop: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lane that replayed a parity on a node still answers its own `SIGTERM`.

    The kernel takes the stop signals for the loop it is handed. uvloop — the loop it installs
    as the policy outside a test run — left its handler on the closed loop, swallowing every
    signal after it; asyncio's reset them to their defaults, so `SIGTERM` killed the process
    outright. Either way a lane no longer stopped at its next safe point.
    """
    if loop == "uvloop":
        monkeypatch.setattr(asyncio, "new_event_loop", uvloop.new_event_loop)

    replayed = session.run_node(request_for(), [instrument()], [tuple(bars(FORWARD))])

    assert replayed.intents, "the node ran its window"
    assert [signal.getsignal(number) for number in session.NODE_SIGNALS] == [_stopping] * 3
    assert signal.set_wakeup_fd(-1) == -1, "no closed loop is left to wake"


def test_a_window_with_no_points_is_refused() -> None:
    """A range the catalog serves nothing for is a precondition failure, not a silent run."""
    with pytest.raises(PreconditionError, match="holds nothing"):
        session.run_node(request_for(), [instrument()], [])


def test_a_point_outside_the_window_is_refused() -> None:
    """A session handed data from another range refuses it rather than trading on it."""
    request = request_for(window=(date(2024, 3, 1), date(2024, 3, 10)))

    with pytest.raises(PreconditionError, match="lies outside the requested window"):
        session.run_node(request, [instrument()], [tuple(bars(FORWARD))])


def test_a_halt_takes_the_reason_the_engine_gave() -> None:
    """The shutdown command carries why, and the session reports that rather than a guess."""
    halt = Halt()

    assert halt.running()
    halt.record(_Command("queue processing failed"))
    assert not halt.running()
    assert halt.reason == "queue processing failed"


def test_a_halt_without_a_reason_still_stops_the_feed() -> None:
    """A shutdown nobody explained is still a shutdown."""
    halt = Halt()
    halt.record(_Command(None))

    assert halt.reason == session.STOPPED


class _Command:
    """A shutdown command, as the message bus delivers one."""

    def __init__(self, reason: str | None) -> None:
        self.reason = reason


# --- the client's own surface -------------------------------------------------


LIFECYCLE = ("_connect", "_disconnect")

SUBSCRIPTIONS = (
    "_subscribe",
    "_subscribe_instrument",
    "_subscribe_instruments",
    "_subscribe_quote_ticks",
    "_subscribe_trade_ticks",
    "_subscribe_bars",
    "_unsubscribe",
    "_unsubscribe_instrument",
    "_unsubscribe_instruments",
    "_unsubscribe_quote_ticks",
    "_unsubscribe_trade_ticks",
    "_unsubscribe_bars",
)


@pytest.mark.parametrize("name", SUBSCRIPTIONS)
def test_every_subscription_hook_is_a_no_op(name: str, client: object) -> None:
    """The window is held whole and released whole; routing is the data engine's business."""
    loop = asyncio.new_event_loop()
    try:
        assert loop.run_until_complete(getattr(client, name)(None)) is None
    finally:
        loop.close()


@pytest.mark.parametrize("name", LIFECYCLE)
def test_connecting_takes_no_network(name: str, client: object) -> None:
    """The catalog is already open; connecting and disconnecting are bookkeeping."""
    loop = asyncio.new_event_loop()
    try:
        assert loop.run_until_complete(getattr(client, name)()) is None
    finally:
        loop.close()


def test_the_client_is_registered_under_one_id(client: object) -> None:
    """A replayed node's data arrives from one client, whatever venues it covers."""
    assert client.id == ClientId("REPLAY")  # type: ignore[attr-defined]
    assert client.venue is None  # type: ignore[attr-defined]


@pytest.fixture
def client() -> object:
    """A replay client built the way a session builds one, with nothing to feed."""
    from nautilus_trader.cache.cache import Cache
    from nautilus_trader.common.component import LiveClock, MessageBus
    from nautilus_trader.model.identifiers import TraderId

    from kanso.nautilus.replay_client import ReplayDataClient

    clock = LiveClock()
    loop = asyncio.new_event_loop()
    try:
        return ReplayDataClient(
            loop,
            MessageBus(trader_id=TraderId("KANSO-001"), clock=clock),
            Cache(),
            clock,
        )
    finally:
        loop.close()


# --- warming ------------------------------------------------------------------

PREFIX = (date(2024, 2, 27), date(2024, 2, 29))
"""The three sessions before the forward window, over a series that prints every day."""


def warmed_request() -> backtest.RunRequest:
    return replace(request_for(hyp=hypothesis(warmup={"sessions": 3})), prefix=PREFIX)


def test_a_warmed_session_warms_on_both_paths_and_claims_only_its_range() -> None:
    """The prefix is fed on the live path too, and neither path counts it."""
    fed = tuple(bars((PREFIX[0], FORWARD[1])))
    opens = midnight_ns(FORWARD[0])

    replayed = session.run_node(warmed_request(), [instrument()], [fed])
    engine = backtest.execute(warmed_request(), [instrument()], [fed])

    node = replayed.result
    assert node.intents == engine.intents
    assert node.intents, "the prefix filled the three closes the rule needs"
    assert node.intents[0][0] == fed[4].ts_event, "so it buys the first trough of the range"
    assert all(opens <= fill.ts_ns for fill in node.run.fills)
    assert node.run.equity == engine.run.equity
    assert replayed.released == len(bars(FORWARD))
    assert replayed.clock_ns == int(fed[-1].ts_init)


def test_a_session_that_stops_inside_the_prefix_reaches_no_clock() -> None:
    """A clock inside the prefix would resume a stage before its window; none is reported."""
    fed = tuple(bars((PREFIX[0], FORWARD[1])))

    replayed = session.run_node(
        replace(warmed_request(), strategy_source=RAISING), [instrument()], [fed]
    )

    assert replayed.result.crashed
    assert replayed.released == 0
    assert replayed.clock_ns is None


def test_measured_is_the_window_s_own_catalog_points() -> None:
    fed = tuple(bars((PREFIX[0], FORWARD[1])))
    stream = ordered([fed])

    kept = measured(stream, midnight_ns(FORWARD[0]))

    assert len(kept) == len(bars(FORWARD))
    assert kept[0] is fed[3]
    assert not any(is_marker(point) for point in kept)


# --- the book policy ------------------------------------------------------------

BALANCED = REVERTING.replace(
    b"notional=self.kanso_config.notional", b"notional=self.balance / 10"
).replace(b"Buys the trough", b"Buys a tenth of its balance at the trough")


def booked_request(book: dict[str, Any] | None) -> backtest.RunRequest:
    fields = {} if book is None else {"book": book}
    return request_for(source=BALANCED, window=SPAN, hyp=hypothesis(**fields))


def test_the_two_paths_settle_a_book_policy_identically() -> None:
    """A strategy sizing from its balance buys what the reset left on both paths, and both
    measure the same book: the live path's harness settles each period as the backtest's."""
    policy = {"reset": "monthly"}
    node, engine = both(booked_request(policy), [instrument()], [tuple(bars(SPAN))])
    unbooked = backtest.execute(booked_request(None), [instrument()], [tuple(bars(SPAN))])

    assert node.intents == engine.intents
    assert node.intents != unbooked.intents, "the reset moved what the balance sizes"
    assert any(engine.run.cushion), "a surplus was set aside"
    assert node.run.equity == engine.run.equity
    assert node.run.cushion == engine.run.cushion
