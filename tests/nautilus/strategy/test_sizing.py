"""Under a sizing rule the harness sizes every order, and what it will not size it refuses."""

from __future__ import annotations

import pytest
from nautilus_trader.model.data import Bar
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.objects import Quantity

from kanso.criteria.gates import _base
from kanso.nautilus.hooks import OVERLAY
from kanso.nautilus.sizing import (
    BUDGET_BELOW_LOT,
    HAND_BUILT_ORDER,
    ONE_POSITION,
    SCALE_UNDER_SIZING,
    SIZE_ARGUMENT,
    SizingError,
    full_book_quantity,
)
from kanso.nautilus.strategy import (
    Decision,
    HookContext,
    KansoModifier,
    KansoModifierConfig,
    KansoStrategy,
)

from .conftest import DEEP, DEMO, HEDGE, LATENCY_NS, MINUTE_NS, bar, flat, intents
from .test_sleeve import config

BUDGET = 30_000.0
DEMO_SHARES = 2_997.0
"""floor(30,000 / 10.01): the budget over the price with one increment reserved, no costs."""
HEDGE_SHARES = 1_499.0
"""floor(30,000 / 20.01)."""


def sized(**overrides: object):
    fields: dict[str, object] = {
        "universe": ("DEMO.XNAS", "HEDGE.XNAS"),
        "sizing_budget": BUDGET,
        "max_position_pct": 100.0,
    }
    fields.update(overrides)
    return config(**fields)


def two_names() -> list[object]:
    return [*flat(DEMO), *flat(HEDGE, close=20.0)]


class Enters(KansoStrategy):
    """Enters DEMO on the third bar; subclasses add what happens after."""

    def on_start(self) -> None:
        self.bars = 0
        self.seen: list[object] = []

    def on_bar(self, bar_: object) -> None:
        if str(bar_.bar_type.instrument_id) != "DEMO.XNAS":  # type: ignore[attr-defined]
            return
        self.bars += 1
        if self.bars == 3:
            self.seen.append(self.submit_entry(DEMO, "BUY"))
        self.after(self.bars)

    def after(self, bars: int) -> None:
        return


def test_the_arithmetic_reserves_the_round_trip_and_one_increment() -> None:
    assert full_book_quantity(30_000.0, 10.0, 0.01, 0.0) == pytest.approx(30_000.0 / 10.01)
    assert full_book_quantity(30_000.0, 10.0, 0.0, 0.001) == pytest.approx(30_000.0 / 10.02)


def test_a_full_book_entry_is_the_budget_over_the_price_in_whole_lots(backtest) -> None:
    run = backtest(Enters(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert intents(run) == [("DEMO.XNAS", "BUY", DEMO_SHARES)]
    assert float(run.engine.cache.positions_open()[0].signed_qty) == DEMO_SHARES


def test_a_full_book_entry_while_holding_the_same_name_is_a_no_op(backtest) -> None:
    class Again(Enters):
        def after(self, bars: int) -> None:
            if bars == 5:
                self.seen.append(self.submit_entry(DEMO, "BUY"))

    run = backtest(Again(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert intents(run) == [("DEMO.XNAS", "BUY", DEMO_SHARES)]
    assert run.strategy.seen[1] is None


def test_a_second_instrument_while_one_is_held_is_refused_and_named(backtest) -> None:
    class Both(Enters):
        def after(self, bars: int) -> None:
            if bars == 5:
                self.submit_entry(HEDGE, "BUY")

    with pytest.raises(SizingError) as failure:
        backtest(Both(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    refused = failure.value.refusal
    assert refused.rule == ONE_POSITION
    assert (refused.instrument_id, refused.asked) == ("HEDGE.XNAS", "BUY")
    assert refused.held == {"DEMO.XNAS": DEMO_SHARES, "HEDGE.XNAS": 0.0}
    assert "submit_exit('DEMO.XNAS') first, in the same handler" in refused.why
    assert "sizing: one_position at HEDGE.XNAS" in failure.value.message


def test_a_flip_is_an_exit_then_an_entry_in_one_handler_at_leverage_one(backtest) -> None:
    """The exit in flight nets the old leg to nothing before the entry sizes, while `held`
    reads the old leg until its exit fills."""

    class Flips(Enters):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.submit_exit(DEMO)
                self.seen.append(self.held(DEMO))
                self.submit_entry(HEDGE, "BUY")

    run = backtest(Flips(sized(max_leverage=1.0)), data=two_names(), instruments=(DEMO, HEDGE))

    assert intents(run) == [
        ("DEMO.XNAS", "BUY", DEMO_SHARES),
        ("DEMO.XNAS", "SELL", DEMO_SHARES),
        ("HEDGE.XNAS", "BUY", HEDGE_SHARES),
    ]
    assert run.strategy.seen[1] == DEMO_SHARES, "held reads the old leg until its exit fills"
    held = {str(p.instrument_id): float(p.signed_qty) for p in run.engine.cache.positions_open()}
    assert held == {"HEDGE.XNAS": HEDGE_SHARES}
    assert len({i.ts_event for i in run.strategy.intents[1:]}) == 1


def test_the_other_side_of_a_held_name_is_refused_until_it_is_exited(backtest) -> None:
    class Reverses(Enters):
        def after(self, bars: int) -> None:
            if bars == 5:
                self.submit_entry(DEMO, "SELL")

    with pytest.raises(SizingError) as failure:
        backtest(Reverses(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == ONE_POSITION
    assert "on the other side" in failure.value.refusal.why


@pytest.mark.parametrize(
    ("kwargs", "named"),
    [
        ({"notional": 5_000.0}, "notional=5000.0"),
        ({"qty": 10.0}, "qty=10.0"),
        ({"price": 9.5}, "price=9.5"),
    ],
)
def test_a_size_keyword_under_full_book_is_refused_not_capped(backtest, kwargs, named) -> None:
    class Knob(KansoStrategy):
        def on_bar(self, bar_: object) -> None:
            self.submit_entry(DEMO, "BUY", **kwargs)

    with pytest.raises(SizingError) as failure:
        backtest(Knob(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == SIZE_ARGUMENT
    assert named in failure.value.refusal.why
    assert "call submit_entry(id, side)" in failure.value.refusal.why


def test_a_full_book_exit_is_the_whole_position_and_takes_no_qty(backtest) -> None:
    class Exits(Enters):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.seen.append(self.submit_exit(DEMO))
            if bars == 8:
                self.seen.append(self.submit_exit(DEMO))

    run = backtest(Exits(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert intents(run) == [("DEMO.XNAS", "BUY", DEMO_SHARES), ("DEMO.XNAS", "SELL", DEMO_SHARES)]
    assert run.strategy.seen[2] is None, "flat is None, not an order"

    class Partial(Enters):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.submit_exit(DEMO, qty=10.0)

    with pytest.raises(SizingError) as failure:
        backtest(Partial(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == SIZE_ARGUMENT
    assert "qty=10.0" in failure.value.refusal.why


def test_a_hand_built_order_under_full_book_is_refused(backtest) -> None:
    class Builder(KansoStrategy):
        def on_bar(self, bar_: object) -> None:
            self.submit_order(self.order_factory.market(DEMO, OrderSide.BUY, Quantity.from_int(5)))

    with pytest.raises(SizingError) as failure:
        backtest(Builder(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == HAND_BUILT_ORDER
    assert failure.value.refusal.asked == "BUY"
    assert len(failure.value.refusal.held) == 2


def test_the_engine_s_own_close_is_a_hand_built_order_too(backtest) -> None:
    class Closer(Enters):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.close_all_positions(DEMO)

    with pytest.raises(SizingError) as failure:
        backtest(Closer(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == HAND_BUILT_ORDER


def test_an_overlay_scale_under_full_book_is_refused(backtest) -> None:
    class Halving(KansoModifier):
        construct = OVERLAY
        config_cls = KansoModifierConfig

        def evaluate(self, ctx: HookContext) -> Decision:
            return Decision(scale=0.5)

    overlay = Halving(KansoModifierConfig(host_strategy_id="Enters", hyp_id="attached"))
    with pytest.raises(SizingError) as failure:
        backtest(Enters(sized()), [overlay], data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == SCALE_UNDER_SIZING
    assert "scaled the entry by 0.5" in failure.value.refusal.why


def test_a_neutral_overlay_leaves_a_sized_entry_alone(backtest) -> None:
    class Silent(KansoModifier):
        construct = OVERLAY
        config_cls = KansoModifierConfig

    overlay = Silent(KansoModifierConfig(host_strategy_id="Enters", hyp_id="attached"))
    run = backtest(Enters(sized()), [overlay], data=two_names(), instruments=(DEMO, HEDGE))

    assert intents(run) == [("DEMO.XNAS", "BUY", DEMO_SHARES)]


def test_a_budget_below_one_lot_is_refused(backtest) -> None:
    with pytest.raises(SizingError) as failure:
        backtest(Enters(sized(sizing_budget=5.0)), data=two_names(), instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == BUDGET_BELOW_LOT
    assert "5 at 10 floors to no whole lot" in failure.value.refusal.why


def test_an_entry_before_any_print_is_not_placed(backtest) -> None:
    class Early(KansoStrategy):
        def on_start(self) -> None:
            self.seen: list[object] = []

        def on_bar(self, bar_: object) -> None:
            self.seen.append(self.submit_entry(HEDGE, "BUY"))

    run = backtest(Early(sized()), data=list(flat(DEMO)), instruments=(DEMO, HEDGE))

    assert run.strategy.seen and all(placed is None for placed in run.strategy.seen)
    assert run.strategy.intents == ()


def test_held_reads_the_own_position_with_orders_in_flight(backtest) -> None:
    class Reads(Enters):
        def after(self, bars: int) -> None:
            if bars == 3:
                self.seen.append(self.held(DEMO))
            if bars == 4:
                self.seen.append(self.held("DEMO.XNAS"))

    run = backtest(Reads(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert run.strategy.seen[1:] == [DEMO_SHARES, DEMO_SHARES]


def test_without_a_rule_held_is_the_sleeve_s_own_position(backtest) -> None:
    class Reads(KansoStrategy):
        def on_start(self) -> None:
            self.bars = 0
            self.seen: list[float] = []

        def on_bar(self, bar_: object) -> None:
            self.bars += 1
            if self.bars == 3:
                self.submit_entry(DEMO, "BUY", qty=100)
            if self.bars == 5:
                self.seen.append(self.held(DEMO))

    run = backtest(Reads(config()))

    assert run.strategy.seen == [100.0]
    assert not run.strategy.sized


def moved(to: float) -> list[object]:
    """DEMO at 10.00 for five bars and at `to` after them, so the sixth bar's exit books a move."""
    return [bar(DEMO, index, 10.0 if index < 5 else to, DEEP) for index in range(20)]


class Again(Enters):
    """Enters on the third bar, exits on the sixth and enters again on the eighth."""

    def after(self, bars: int) -> None:
        if bars == 6:
            self.submit_exit(DEMO)
        if bars == 8:
            self.seen.append(self.balance)
            self.seen.append(self.submit_entry(DEMO, "BUY"))


@pytest.mark.parametrize(
    ("budget", "leverage", "to", "first", "left", "again"),
    [
        # 9,990 bought at 10.00 and sold at 5.00 leave 50,050; 19,960 at 5.00 is 99,800,
        # twice what the balance funds at a ceiling of one
        (100_000.0, 1.0, 5.0, 9_990.0, 50_050.0, 19_960.0),
        # 19,980 bought at 10.00 and sold at 4.00 leave -19,880; 49,875 at 4.00 is bought
        # on a balance below zero
        (200_000.0, 2.0, 4.0, 19_980.0, -19_880.0, 49_875.0),
    ],
    ids=["past_max_leverage", "below_zero"],
)
def test_a_full_book_entry_after_a_loss_is_the_whole_budget_however_little_is_left(
    backtest, budget, leverage, to, first, left, again
) -> None:
    """`hyp validate` holds the budget to the ceilings on the capital, once; at run time no
    sized entry reads them, nor the balance, so the second entry is the whole budget again."""
    limits = {"max_leverage": leverage, "max_position_pct": leverage * 100.0}
    run = backtest(
        Again(sized(universe=("DEMO.XNAS",), sizing_budget=budget, **limits)), data=moved(to)
    )

    assert intents(run) == [
        ("DEMO.XNAS", "BUY", first),
        ("DEMO.XNAS", "SELL", first),
        ("DEMO.XNAS", "BUY", again),
    ]
    assert run.strategy.seen[1] == pytest.approx(left)
    assert again * to > leverage * max(left, 0.0), "more than the room an unsized entry takes"


@pytest.mark.parametrize(
    ("budget", "leverage", "to", "first", "left", "again", "base"),
    [
        # the 50,050 the loss left funds 9,990 at 5.00, where the budget alone bought 19,960
        (100_000.0, 1.0, 5.0, 9_990.0, 50_050.0, 9_990.0, 50_050.0),
        # a balance below zero leaves no room, so nothing is bought
        (200_000.0, 2.0, 4.0, 19_980.0, -19_880.0, None, None),
        # a balance above the capital reads the capital, so the budget is bought whole
        (100_000.0, 1.0, 20.0, 9_990.0, 199_900.0, 4_997.0, 100_000.0),
    ],
    ids=["cut_to_the_balance", "nothing_below_zero", "the_budget_above_the_capital"],
)
def test_under_cap_room_an_entry_is_the_smaller_of_the_budget_and_the_room(
    backtest, budget, leverage, to, first, left, again, base
) -> None:
    """`cap: room` answers what a full book is once the book has shrunk: the whole of what
    the limits leave on the smaller of the capital and the balance, and the base each entry
    was sized to is recorded for `position_size`."""
    limits = {"max_leverage": leverage, "max_position_pct": leverage * 100.0}
    rule = sized(universe=("DEMO.XNAS",), sizing_budget=budget, sizing_room=True, **limits)
    run = backtest(Again(rule), data=moved(to))

    expected = [("DEMO.XNAS", "BUY", first), ("DEMO.XNAS", "SELL", first)]
    assert intents(run) == expected + ([] if again is None else [("DEMO.XNAS", "BUY", again)])
    assert run.strategy.seen[1] == pytest.approx(left)
    if again is None:
        assert run.strategy.seen[2] is None
    recorded = [(item.side, item.base, item.clip) for item in run.strategy._sized_record()]
    assert recorded == [("BUY", budget, False)] + ([] if base is None else [("BUY", base, False)])


def test_under_cap_room_a_base_is_stamped_on_the_clock_its_fills_are(backtest) -> None:
    """A base carries the instant the point it was sized on was delivered — the clock the
    fills are stamped on — never that point's own time. The second entry is sized on a HEDGE
    bar for the minute that closed at 0:01 and published at 0:08:30, after the first entry
    filled; stamped at 0:01 its 50,050 would read as the first entry's base, and the first
    entry's 99,900 as twice what it was sized to."""

    class Late(Enters):
        def on_bar(self, bar_: object) -> None:
            if str(bar_.bar_type.instrument_id) == "HEDGE.XNAS":  # type: ignore[attr-defined]
                self.seen.append(self.submit_entry(DEMO, "BUY"))
                return
            super().on_bar(bar_)

        def after(self, bars: int) -> None:
            if bars == 6:
                self.submit_exit(DEMO)

    closed = bar(HEDGE, 0, 20.0, DEEP)
    published = 8 * MINUTE_NS + MINUTE_NS // 2
    late = Bar(
        closed.bar_type,
        closed.open,
        closed.high,
        closed.low,
        closed.close,
        closed.volume,
        ts_event=closed.ts_event,
        ts_init=published,
    )
    rule = sized(sizing_budget=100_000.0, sizing_room=True)
    run = backtest(Late(rule), data=[*moved(5.0), late], instruments=(DEMO, HEDGE))

    bought = [("DEMO.XNAS", "BUY", 9_990.0)]
    assert intents(run) == [*bought, ("DEMO.XNAS", "SELL", 9_990.0), *bought]
    records = run.strategy._sized_record()
    first = 3 * MINUTE_NS + LATENCY_NS
    assert [(item.ts_ns, item.base) for item in records] == [
        (first, 100_000.0),
        (published, 50_050.0),
    ]
    fills = sorted(
        int(order.ts_last) for order in run.engine.cache.orders() if order.side == OrderSide.BUY
    )
    assert fills == [first, published]
    entries = [(ts, "DEMO.XNAS", "BUY", 0.0) for ts in fills]
    assert [_base(records, entry, 100_000.0) for entry in entries] == [100_000.0, 50_050.0]


def test_under_cap_room_a_capital_below_the_budget_over_the_limits_cuts_the_first_entry(
    backtest,
) -> None:
    """The room is read on the capital the run is handed. A 30,000 budget under a
    `max_position_pct` of 50 is within the limits on 60,000 of capital; run on 30,000, the
    first entry is sized to the 15,000 the limit leaves on it, not to the budget."""
    rule = sized(sizing_budget=30_000.0, sizing_room=True, capital=30_000.0, max_position_pct=50.0)
    run = backtest(Enters(rule), data=two_names(), instruments=(DEMO, HEDGE))

    assert [item.base for item in run.strategy._sized_record()] == [15_000.0]
    assert intents(run) == [("DEMO.XNAS", "BUY", 1_498.0)], "floor(15,000 / 10.01)"


def test_without_the_cap_no_base_is_recorded(backtest) -> None:
    run = backtest(Enters(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert run.strategy._sized_record() == ()


def test_under_cap_room_a_room_below_one_lot_places_nothing_and_refuses_nothing(
    backtest,
) -> None:
    """The budget buys one share of a 60,000 name; the 50,050 a loss left buys none, which is
    no room rather than a budget below one lot."""

    class Elsewhere(Again):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.submit_exit(DEMO)
            if bars == 8:
                self.seen.append(self.submit_entry(HEDGE, "BUY"))

    data = [*moved(5.0), *flat(HEDGE, close=60_000.0, volume=DEEP)]
    rule = sized(sizing_budget=100_000.0, sizing_room=True)
    run = backtest(Elsewhere(rule), data=data, instruments=(DEMO, HEDGE))

    assert intents(run) == [("DEMO.XNAS", "BUY", 9_990.0), ("DEMO.XNAS", "SELL", 9_990.0)]
    assert run.strategy.seen[1] is None


def test_under_cap_room_a_budget_below_one_lot_is_still_refused(backtest) -> None:
    """The budget buys no share of a 150,000 name, and neither do the 50,050 a loss left: the
    budget is below one lot whatever the room, and is refused as it is without the cap, rather
    than read as a room that leaves nothing."""

    class Elsewhere(Again):
        def after(self, bars: int) -> None:
            if bars == 6:
                self.submit_exit(DEMO)
            if bars == 8:
                self.submit_entry(HEDGE, "BUY")

    data = [*moved(5.0), *flat(HEDGE, close=150_000.0, volume=DEEP)]
    rule = sized(sizing_budget=100_000.0, sizing_room=True)
    with pytest.raises(SizingError) as failure:
        backtest(Elsewhere(rule), data=data, instruments=(DEMO, HEDGE))

    assert failure.value.refusal.rule == BUDGET_BELOW_LOT
    assert "a budget of 100000 at 150000 floors to no whole lot" in failure.value.refusal.why


def test_an_exit_while_the_entry_is_still_in_flight_places_nothing(backtest) -> None:
    class Hasty(Enters):
        def after(self, bars: int) -> None:
            if bars == 3:
                self.seen.append(self.submit_exit(DEMO))

    run = backtest(Hasty(sized()), data=two_names(), instruments=(DEMO, HEDGE))

    assert run.strategy.seen[1] is None
    assert intents(run) == [("DEMO.XNAS", "BUY", DEMO_SHARES)]
