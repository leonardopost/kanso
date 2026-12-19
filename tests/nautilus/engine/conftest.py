"""The research engine run end to end over one window: a strategy, its venue and its points.

A synthetic US equity on one venue and a daily saw-tooth beside it; every instrument is built
here, so the suite is green with every credential unset.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import Bar, BarSpecification, BarType
from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import Equity
from nautilus_trader.model.objects import Price, Quantity

from kanso.criteria.run import midnight_ns
from kanso.nautilus.backtest import RunRequest
from kanso.schemas import Hypothesis, resolve_venue_model
from kanso.schemas.venue import CostsOverride

SYMBOL = "DEMO"
VENUE = "XNAS"
INSTRUMENT = f"{SYMBOL}.{VENUE}"
HYP_ID = "demo_mr"
CAPITAL = 100_000.0

RESEARCH = (date(2024, 1, 1), date(2024, 1, 31))
CERTIFICATION = (date(2024, 2, 6), date(2024, 2, 29))
FORWARD_START = date(2024, 3, 1)
FORWARD = (FORWARD_START, date(2024, 3, 31))

SECOND_NS = 1_000_000_000
CLOSE_NS = 16 * 3_600 * SECOND_NS
CYCLE = 4

REVERTING = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    notional: float = 5_000.0


class Strategy(KansoStrategy):
    """Buys the trough and sells the peak of a four-day saw-tooth."""

    config_cls = Config

    def on_start(self) -> None:
        self.closes = []
        self.long = False

    def on_bar(self, bar) -> None:
        self.closes.append(float(bar.close))
        if len(self.closes) < 3:
            return
        first, second, third = self.closes[-3:]
        if first > second > third and not self.long:
            self.submit_entry(
                bar.bar_type.instrument_id, "BUY", notional=self.kanso_config.notional
            )
            self.long = True
        elif first < second < third and self.long:
            self.submit_exit(bar.bar_type.instrument_id)
            self.long = False
'''

DOCUMENT: dict[str, Any] = {
    "schema": 1,
    "id": HYP_ID,
    "title": "Demo: daily mean reversion on a synthetic saw-tooth",
    "thesis": "The series reverts within four sessions, so buying falls pays.",
    "mechanism": "mean_reversion",
    "universe": [INSTRUMENT],
    "horizon": "1d",
    "resolution": "1d",
    "data_requirements": ["bar"],
    "costs": {"commission_bps": 0.5, "slippage_bps": 1.0, "spread": "fixed_bps", "fixed_bps": 2},
    "risk_limits": {"max_position_pct": 20, "max_drawdown_pct": 40, "max_leverage": 1},
    "windows": {
        "research": {"start": RESEARCH[0], "end": RESEARCH[1]},
        "certification": {"start": CERTIFICATION[0], "end": CERTIFICATION[1]},
        "forward": {"start": FORWARD_START},
    },
    "construct": {"id": "sleeve", "rationale": "a strategy of its own"},
    "objective": {"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 0.5}},
    "constraints": [{"id": "strategy_integrity"}],
}


def document(**changes: Any) -> dict[str, Any]:
    """The classified hypothesis with these fields replaced."""
    return {**DOCUMENT, **changes}


def instrument(symbol: str = SYMBOL, **extra: Any) -> Equity:
    """One US equity, priced in cents and traded in whole shares.

    `extra` is whatever else the class accepts — `info`, and so a split schedule.
    """
    return Equity(
        instrument_id=InstrumentId(Symbol(symbol), Venue(VENUE)),
        raw_symbol=Symbol(symbol),
        currency=USD,
        price_precision=2,
        price_increment=Price.from_str("0.01"),
        lot_size=Quantity.from_int(1),
        ts_event=0,
        ts_init=0,
        **extra,
    )


def bar_type(symbol: str = SYMBOL) -> BarType:
    """The daily external bar type a `1d` hypothesis subscribes to."""
    return BarType(
        InstrumentId(Symbol(symbol), Venue(VENUE)),
        BarSpecification(1, BarAggregation.DAY, PriceType.LAST),
        AggregationSource.EXTERNAL,
    )


def price(index: int) -> float:
    """A four-day saw-tooth between 10.00 and 11.00."""
    return 10.0 + 0.5 * min(index % CYCLE, CYCLE - index % CYCLE)


def bars(window: tuple[date, date], symbol: str = SYMBOL) -> list[Bar]:
    """One bar per calendar day of the window, published a second after each close."""
    made: list[Bar] = []
    for index in range((window[1] - window[0]).days + 1):
        ts_event = midnight_ns(window[0]) + index * 86_400 * SECOND_NS + CLOSE_NS
        close = price(index)
        made.append(
            Bar(
                bar_type(symbol),
                Price(close, 2),
                Price(close + 0.25, 2),
                Price(close - 0.25, 2),
                Price(close, 2),
                Quantity.from_int(10_000),
                ts_event=ts_event,
                ts_init=ts_event + SECOND_NS,
            )
        )
    return made


def hypothesis(**changes: Any) -> Hypothesis:
    """The classified hypothesis as a model, with these fields replaced."""
    return Hypothesis.model_validate(document(**changes))


def request_for(
    *,
    source: bytes = REVERTING,
    window: tuple[date, date] = FORWARD,
    hyp: Hypothesis | None = None,
    modifiers: tuple[tuple[str, bytes, dict[str, Any]], ...] = (),
) -> RunRequest:
    """The run a test here hands the engine."""
    subject = hyp or hypothesis()
    return RunRequest(
        hyp=subject,
        strategy_source=source,
        window=window,
        snapshot_id="a" * 64,
        venue_model=venue_model().model_dump(),
        capital=CAPITAL,
        modifiers=modifiers,
    )


def venue_model(doc: dict[str, Any] | None = None) -> Any:
    """The resolved model a card here is costed with: the demo's, or `doc`'s own costs."""
    return resolve_venue_model(
        VENUE,
        broker="synthetic",
        hypothesis_costs=CostsOverride.model_validate((doc or DOCUMENT)["costs"]),
        max_leverage=1.0,
        quotes_available=False,
    )
