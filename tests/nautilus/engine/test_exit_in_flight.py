"""A position is held until its exit has filled, and an order that would grow it while an exit at
market is still on its way to close it is dropped.

`held` read every market order of the sleeve's in flight as filled, an exit at market among
them, so a sleeve read itself flat while its exit was still on its way to the venue. When the
venue then refused that exit — no quote in force, or a print outside the quote that had ended
it — the entry the sleeve had sent behind it filled, and the position doubled. The tapes here
are that race: a long of 100 at 9.52, an exit at market sent at 100 ms, an entry sent behind it
while it is on its way, a venue that refuses the exit — the print rules on a print that ends the
quote, `touch` on a quote showing no bid — and a quote on which the entry would fill. Instants
are milliseconds after 15:00 UTC on 2024-03-04, a print's `ts_event` its `ts_init`, as in
`tests/nautilus/engine/test_print_through.py`.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from kanso.nautilus import backtest
from tests.nautilus.engine.conftest import CAPITAL, INSTRUMENT, hypothesis
from tests.nautilus.engine.test_print_through import OTHER, T0, _subject, fills_of, q, t

LATENCIES = (20, 30)
"""The lanes' 20 ms and the operator's 30 ms: an exit at market is on its way across a point."""

RECORDING = '''
import json
from pathlib import Path

from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Price, Quantity

from kanso.nautilus.strategy import KansoConfig, KansoStrategy

RECORD = Path(%(record)r)
STEPS = %(steps)r


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """On the n-th point it handles, notes what `held` reads, sends what STEPS lists for n and
    notes whether each entry went; on stopping, appends its notes, and what it holds in every
    name, to RECORD."""

    config_cls = Config

    def on_start(self):
        self.seen = 0
        self.notes = []

    def _point(self, tick):
        self.seen += 1
        name = InstrumentId.from_str("DEMO.XNAS")
        steps = STEPS.get(self.seen, ())
        if steps:
            self.notes.append([self.seen, "held", self.held(name)])
        for step in steps:
            if step == "exit":
                self.submit_exit(name)
                continue
            if step in ("BUY", "SELL"):
                asked = {} if self.sized else {"qty": 100}
                sent = self.submit_entry(name, step, **asked) is not None
            elif step == "OTHR":
                sent = self.submit_entry("OTHR.XNAS", "BUY", qty=10) is not None
            elif step == "FILL":
                sent = self.submit_entry(name, "BUY", notional=self.capital) is not None
            elif step == "ROTATE":
                sent = self.submit_entry("OTHR.XNAS", "BUY", notional=self.capital) is not None
            elif step == "bracket_buy":
                bracket = self.order_factory.bracket(
                    name,
                    OrderSide.BUY,
                    Quantity.from_int(100),
                    sl_trigger_price=Price(9.0, 2),
                    tp_price=Price(10.5, 2),
                )
                self.submit_order_list(bracket)
                sent = self.cache.order(bracket.first.client_order_id) is not None
            else:
                side = OrderSide.BUY if step.endswith("buy") else OrderSide.SELL
                quantity = Quantity.from_int(100)
                if step.startswith("limit"):
                    order = self.order_factory.limit(name, side, quantity, Price(9.6, 2))
                else:
                    order = self.order_factory.market(name, side, quantity)
                self.submit_order(order)
                sent = self.cache.order(order.client_order_id) is not None
            self.notes.append([self.seen, step, sent])

    def on_quote_tick(self, tick):
        self._point(tick)

    def on_trade_tick(self, tick):
        self._point(tick)

    def on_stop(self):
        name = InstrumentId.from_str("DEMO.XNAS")
        self.notes.append(["end", "held", self.held(name)])
        held = {str(each): self.held(each) for each in self.universe}
        with RECORD.open("a") as out:
            out.write(json.dumps([self.notes, held]) + "\\n")
'''


def recording(record: Path, steps: dict[int, tuple[str, ...]]) -> bytes:
    """The sleeve that notes `held` and sends `steps` — `exit`, an entry `BUY` or `SELL` through
    `submit_entry`, of 100 or under a sizing rule its budget, `FILL` for the demo name to the
    capital, `OTHR` for 10 of the other name, `ROTATE` for the other name to the capital, or one
    built by hand: `market_buy`, `limit_buy` at 9.60, `bracket_buy` a list of a market buy of 100
    with its stop at 9.00 and its target at 10.50."""
    return (RECORDING % {"record": str(record), "steps": steps}).encode()


def run(
    tmp_path: Path,
    points: list[object],
    steps: dict[int, tuple[str, ...]],
    rule: str,
    latency_ms: int,
    names: tuple[str, ...] = (INSTRUMENT,),
    **changes: Any,
) -> tuple[backtest.RunResult, list[Any], dict[str, float]]:
    """The recording sleeve as a card under `limit_fill: rule` at this latency, the run request
    with `changes` made; its result, its notes, and what it held in every name at the end."""
    record = tmp_path / "notes.jsonl"
    record.unlink(missing_ok=True)
    subject, instruments, groups = _subject(
        points, {}, rule, latency_ms, names, source=recording(record, steps)
    )
    result = backtest.execute(replace(subject, **changes), instruments, groups)
    assert not result.crashed, result.traceback_tail
    ((notes, held),) = (json.loads(line) for line in record.read_text().splitlines())
    return result, notes, held


def refused_by_a_print(latency_ms: int) -> list[object]:
    """The print rules' race: the long fills on the open, the exit goes at 100 ms, a print
    under the bid ends the quote a quarter of the latency later, the exit lands on a print with
    no quote in force and is refused, and the entry sent behind it lands on the next quote."""
    return [
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100),
        t(9.40, 100, 100 + latency_ms // 4),
        t(9.40, 100, 101 + latency_ms),
        q(9.38, 9.42, 100 + 2 * latency_ms),
        q(9.38, 9.42, 300),
    ]


def refused_for_no_bid(latency_ms: int) -> list[object]:
    """`touch`'s race: the same, the exit landing on a quote that shows no bid."""
    return [
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100),
        q(9.48, 9.52, 100 + latency_ms // 4, bid_size=0),
        q(9.48, 9.52, 101 + latency_ms, bid_size=0),
        q(9.38, 9.42, 100 + 2 * latency_ms),
        q(9.38, 9.42, 300),
    ]


RACES = {
    "print_through": refused_by_a_print,
    "print_through_whole": refused_by_a_print,
    "touch": refused_for_no_bid,
}


@pytest.mark.parametrize("latency_ms", LATENCIES)
@pytest.mark.parametrize("rule", sorted(RACES))
@pytest.mark.parametrize("entry", ["BUY", "market_buy", "limit_buy", "bracket_buy"])
def test_an_entry_behind_an_exit_the_venue_refuses_is_dropped_and_the_long_is_not_doubled(
    tmp_path: Path, rule: str, latency_ms: int, entry: str
) -> None:
    """While the exit is on its way the sleeve reads its long of 100 as held, and an entry that
    would grow it — `submit_entry`'s, a market or a limit order built by hand, a bracket built
    by hand — is dropped unsent, neither refused nor counted. The venue refuses the exit, and the
    long is still 100 at the end, where an entry sent behind the exit filled on the next quote
    and held 200."""
    points = RACES[rule](latency_ms)

    result, notes, _ = run(
        tmp_path, points, {1: ("BUY",), 3: ("exit",), 4: (entry,)}, rule, latency_ms
    )

    assert notes == [
        [1, "held", 0.0],
        [1, "BUY", True],
        [3, "held", 100.0],
        [4, "held", 100.0],
        [4, entry, False],
        ["end", "held", 100.0],
    ]
    assert fills_of(result) == [(50, 100.0, 9.52, False)]
    assert result.commands is not None and result.commands.refused_submits == 0


@pytest.mark.parametrize("latency_ms", LATENCIES)
@pytest.mark.parametrize("rule", sorted(RACES))
@pytest.mark.parametrize("room", [False, True])
def test_under_a_sizing_rule_an_entry_behind_an_exit_the_venue_refuses_is_dropped(
    tmp_path: Path, rule: str, latency_ms: int, room: bool
) -> None:
    """The same race under a sizing rule: the long is the budget, and the entry behind its exit
    is dropped before it is checked or sized, where read as flat it was sized to the budget
    again and filled, holding twice the budget. Under `cap: room` too, whose room reads the exit
    as gone: the dropped entry leaves no base recorded beside the first one's."""
    points = RACES[rule](latency_ms)

    result, notes, _ = run(
        tmp_path,
        points,
        {1: ("BUY",), 3: ("exit",), 4: ("BUY",)},
        rule,
        latency_ms,
        sleeve_budget=10_000.0,
        sleeve_room=room,
    )

    long = notes[2][2]
    assert long > 1_000
    assert notes == [
        [1, "held", 0.0],
        [1, "BUY", True],
        [3, "held", long],
        [4, "held", long],
        [4, "BUY", False],
        ["end", "held", long],
    ]
    assert [side for _, _, side, _, _, _ in result.intents] == ["BUY", "SELL"]
    assert result.commands is not None and result.commands.refused_submits == 0
    assert [item.side for item in result.run.sized] == (["BUY"] if room else [])


@pytest.mark.parametrize("latency_ms", [0, *LATENCIES])
@pytest.mark.parametrize("rule", sorted(RACES))
def test_the_second_leg_of_a_flip_still_goes_beside_its_exit(
    tmp_path: Path, rule: str, latency_ms: int
) -> None:
    """A sale behind the exit of a long sells where the exit does, so it is never behind it:
    `submit_exit` then `submit_entry` on the other side, in one handler, sends both, and the
    venue settles both at one price, the exit first. `held` reads the long until its exit fills."""
    points = [q(9.48, 9.52, 10), q(9.48, 9.52, 50), q(9.48, 9.52, 100), q(9.48, 9.52, 300)]

    result, notes, _ = run(tmp_path, points, {1: ("BUY",), 3: ("exit", "SELL")}, rule, latency_ms)

    assert notes == [
        [1, "held", 0.0],
        [1, "BUY", True],
        [3, "held", 100.0],
        [3, "SELL", True],
        ["end", "held", -100.0],
    ]
    sold = [fill for fill in fills_of(result) if fill[0] > 50]
    assert [qty for _, qty, _, _ in sold] == [100.0, 100.0]
    assert len({(ms, px) for ms, _, px, _ in sold}) == 1


@pytest.mark.parametrize("latency_ms", [0, *LATENCIES])
def test_an_entry_behind_an_exit_sent_in_the_same_handler_is_dropped(
    tmp_path: Path, latency_ms: int
) -> None:
    """The exit and the entry land together, the exit first, and a quote showing no bid
    refuses the sale while the ask fills the buy: sent, the entry doubled the long on the quote
    that refused its exit. Dropped, the long is 100 at the end."""
    points = [
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100, bid_size=0),
        q(9.48, 9.52, 101 + latency_ms, bid_size=0),
        q(9.48, 9.52, 300),
    ]

    result, notes, _ = run(tmp_path, points, {1: ("BUY",), 3: ("exit", "BUY")}, "touch", latency_ms)

    assert notes == [
        [1, "held", 0.0],
        [1, "BUY", True],
        [3, "held", 100.0],
        [3, "BUY", False],
        ["end", "held", 100.0],
    ]
    assert [qty for _, qty, _, _ in fills_of(result)] == [100.0]


@pytest.mark.parametrize("latency_ms", LATENCIES)
@pytest.mark.parametrize("rule", ["touch", "through"])
def test_an_exit_on_its_way_across_a_session_gap_is_answered_before_the_next_is_handled(
    tmp_path: Path, rule: str, latency_ms: int
) -> None:
    """An exit at market sent on a session's last point is on its way across the gap and lands
    on the next session's first point before that point is handled: a quote showing no bid
    refuses it there for want of a market, and the long reads 100 on that point. The exit asked
    for again there is on its way on the next point, where the long still reads 100 and an entry
    behind it is dropped, and it fills on the point after."""
    points = [
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100),
        q(9.48, 9.52, 10, day=1, bid_size=0),
        q(9.48, 9.52, 10 + latency_ms // 4, day=1),
        q(9.38, 9.42, 11 + latency_ms, day=1),
        q(9.38, 9.42, 300, day=1),
    ]
    steps: dict[int, tuple[str, ...]] = {1: ("BUY",), 3: ("exit",), 4: ("exit",), 5: ("BUY",)}

    result, notes, _ = run(tmp_path, points, steps, rule, latency_ms)

    assert notes == [
        [1, "held", 0.0],
        [1, "BUY", True],
        [3, "held", 100.0],
        [4, "held", 100.0],
        [5, "held", 100.0],
        [5, "BUY", False],
        ["end", "held", 0.0],
    ]
    day = 86_400_000
    assert fills_of(result) == [
        (50, 100.0, 9.52, False),
        (day + 11 + latency_ms, 100.0, 9.38, False),
    ]


LEGS = b"""
from kanso.nautilus.strategy import Decision, Hedge, KansoModifier, KansoModifierConfig


class Config(KansoModifierConfig):
    pass


class Modifier(KansoModifier):
    \"\"\"Asks for 100 of the demo name beside every entry in the other.\"\"\"

    construct = "overlay"
    config_cls = Config

    def evaluate(self, ctx):
        if ctx.instrument_id == "OTHR.XNAS":
            return Decision(hedges=(Hedge("DEMO.XNAS", 100.0),))
        return Decision.neutral(self.construct)
"""


@pytest.mark.parametrize("latency_ms", LATENCIES)
def test_an_overlay_s_leg_behind_an_exit_of_its_name_is_dropped(
    tmp_path: Path, latency_ms: int
) -> None:
    """An entry in the other name while the demo long's exit is on its way: the overlay asks
    for 100 of the demo name beside it, a leg that would grow the long the exit is closing, and
    it is dropped once built. The entry itself goes. A quote showing no bid refuses the exit,
    and the long is 100 at the end, where the leg sent filled on the quote after."""
    points = [
        q(19.98, 20.02, 5, on=OTHER),
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100),
        q(9.48, 9.52, 100 + latency_ms // 4, bid_size=0),
        q(9.48, 9.52, 101 + latency_ms, bid_size=0),
        q(9.38, 9.42, 100 + 2 * latency_ms),
        q(9.38, 9.42, 300),
    ]

    result, notes, _ = run(
        tmp_path,
        points,
        {2: ("BUY",), 4: ("exit",), 5: ("OTHR",)},
        "touch",
        latency_ms,
        (INSTRUMENT, "OTHR.XNAS"),
        modifiers=(("overlay", LEGS, {}),),
    )

    assert [(name, side, qty) for _, name, side, qty, _, _ in result.intents] == [
        ("DEMO.XNAS", "BUY", 100.0),
        ("DEMO.XNAS", "SELL", 100.0),
        ("OTHR.XNAS", "BUY", 10.0),
    ]
    assert notes[-1] == ["end", "held", 100.0]


CLIPPER = """
from kanso.nautilus.strategy import Clip, Decision, KansoModifier, KansoModifierConfig

T0 = %(t0)d
MS = 1_000_000


class Config(KansoModifierConfig):
    pass


class Modifier(KansoModifier):
    \"\"\"Clips the demo name long from 50 ms, and between 200 ms and the latency after asks to
    take the clip off and put it back on in one answer.\"\"\"

    construct = "overlay"
    config_cls = Config

    def on_data(self, ctx):
        at = (ctx.ts_event - T0) // MS
        held = ctx.clips.get("DEMO.XNAS", 0.0)
        if 50 <= at < 100 and not held:
            return Decision(clips=(Clip("DEMO.XNAS", "BUY"),))
        if 200 <= at < %(until)d and held > 0:
            return Decision(clips=(Clip("DEMO.XNAS", "FLAT"), Clip("DEMO.XNAS", %(again)r)))
        return Decision.neutral(self.construct)
"""


@pytest.mark.parametrize("latency_ms", LATENCIES)
@pytest.mark.parametrize("again", ["BUY", "SELL"])
def test_a_clip_put_back_on_behind_its_own_exit_is_dropped(
    tmp_path: Path, latency_ms: int, again: str
) -> None:
    """A sized overlay holding a long clip answers its exit and a long clip again in one answer:
    the second would grow the clip the first is on its way to close, and is dropped and forgotten
    as a clip; a short clip in its place sells where the exit does, a switch, and goes. A quote
    showing no bid refuses every sale, so the long clip is all that is held at the end, where a
    long clip sent beside its exit filled on the ask and held twice the budget."""
    points = [
        q(9.48, 9.52, 10),
        q(9.48, 9.52, 50),
        q(9.48, 9.52, 100),
        q(9.48, 9.52, 200),
        q(9.48, 9.52, 201 + latency_ms, bid_size=0),
        q(9.38, 9.42, 300),
        q(9.38, 9.42, 400),
    ]
    clipper = CLIPPER % {"t0": T0, "until": 201 + latency_ms, "again": again}

    result, _, _ = run(
        tmp_path,
        points,
        {},
        "touch",
        latency_ms,
        sleeve_budget=10_000.0,
        modifiers=(("overlay", clipper.encode(), {"sizing_budget": 5_000.0}),),
    )

    sides = [side for _, _, side, _, _, _ in result.intents]
    assert sides == (["BUY", "SELL"] if again == "BUY" else ["BUY", "SELL", "SELL"])
    (bought,) = fills_of(result)
    assert bought[0] == 100


ROTATION = hypothesis(
    resolution="tick",
    horizon="1d",
    data_requirements=["quote", "trade"],
    universe=[INSTRUMENT, "OTHR.XNAS"],
    risk_limits={"max_position_pct": 100, "max_drawdown_pct": 40, "max_leverage": 1},
)
"""Both names, either of which may take the whole book, and at most the book between them."""


@pytest.mark.parametrize("latency_ms", LATENCIES)
def test_a_rotation_whose_exit_the_venue_refuses_holds_both_names(
    tmp_path: Path, latency_ms: int
) -> None:
    """A rotation is `submit_exit(old)` then `submit_entry(new, side)` in one handler, and kanso
    sizes the entry on the room the exit frees, the exit read as gone. The entry is in another
    name, so it is behind no exit of its own, and goes. A quote showing no bid refuses the exit
    and the entry fills: the sleeve holds both names, each the whole book, twice what
    `max_leverage: 1` allows, until it exits one — known behaviour, stated in
    `docs/workspace.md`."""
    points = [
        q(19.98, 20.02, 5, on=OTHER),
        *refused_for_no_bid(latency_ms),
    ]

    result, notes, held = run(
        tmp_path,
        points,
        {2: ("FILL",), 4: ("exit", "ROTATE")},
        "touch",
        latency_ms,
        (INSTRUMENT, "OTHR.XNAS"),
        hyp=ROTATION,
    )

    assert notes[1:3] == [[2, "FILL", True], [4, "held", held["DEMO.XNAS"]]]
    assert notes[3] == [4, "ROTATE", True]
    assert [side for _, _, side, _, _, _ in result.intents] == ["BUY", "SELL", "BUY"]
    gross = held["DEMO.XNAS"] * 9.48 + held["OTHR.XNAS"] * 19.98
    assert gross > 1.9 * CAPITAL
