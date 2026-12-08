"""A certification under a print rule, on a snapshot that pins the prints' terms.

Under `print_through` the certification window is read with the terms the run's snapshot pins
(`kanso.nautilus.backtest.termed`), so the subject's run over it is handed a
`kanso.nautilus.tape.Unlit` for every print its terms mark not lit. The fold the evidence gates
read passes every point of that window (`kanso.certify.run._Evidence`), and asked each one's
registered type, which an `Unlit` is not: every certificate struck on terms was refused. Here
the snapshot pins terms over both windows and one print in three is unlit, and the certificate
is struck, with the trade series' delay read off its prints, unlit ones among them.
"""

from __future__ import annotations

import math
import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from nautilus_trader.model.data import QuoteTick, TradeTick
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.identifiers import InstrumentId, TradeId
from nautilus_trader.model.objects import Price, Quantity

from kanso.certify import run
from kanso.certify.run import certify
from kanso.criteria.run import midnight_ns
from kanso.data import catalog, snapshot
from kanso.data.instruments import resolve_universe
from kanso.data.loader import DatasetRef
from kanso.data.types import PrintTerms
from kanso.env import write as write_envelope
from kanso.schemas import Costs, resolve_venue_model
from kanso.state import StateStore
from kanso.workspace import Workspace, find, init
from tests.research.conftest import DOCUMENT, ENVELOPE, classify

from .test_run import REQUIRED_GATES, a_card, write_plan

HYP_ID = "termed_post"
NAME = "TERMED.XNAS"
RESEARCH = (date(2024, 1, 8), date(2024, 1, 12))
CERTIFICATION = (date(2024, 1, 22), date(2024, 1, 26))
SECOND_NS = 1_000_000_000
OPEN_NS = (14 * 3_600 + 30 * 60) * SECOND_NS
STEP_NS = 5 * 60 * SECOND_NS
STEPS = 60
"""A quote every five minutes of the five hours from the open, a print of 100 at the bid
half a step after each."""

SOURCE = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Strategy(KansoStrategy):
    """Rests a buy of 100 at the bid while flat, and sells at market on the quote after it
    fills."""

    config_cls = KansoConfig

    def on_start(self) -> None:
        self.resting = False
        self.filled = False

    def on_quote_tick(self, tick) -> None:
        if self.filled:
            self.filled = False
            self.submit_exit(tick.instrument_id)
        elif not self.resting:
            self.resting = True
            self.submit_entry(tick.instrument_id, "BUY", qty=100, price=float(tick.bid_price))

    def on_order_filled(self, event) -> None:
        if self.resting:
            self.resting = False
            self.filled = True
'''

COSTS: dict[str, Any] = {
    **DOCUMENT["costs"],
    "spread": "quotes",
    "latency_ms": 1,
    "limit_fill": "print_through",
}
COSTS.pop("fixed_bps")

DOC: dict[str, Any] = {
    **DOCUMENT,
    "id": HYP_ID,
    "universe": [NAME],
    "resolution": "tick",
    "horizon": "1h",
    "objective": {"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    "data_requirements": ["quote", "trade"],
    "costs": COSTS,
    "windows": {
        "research": {"start": RESEARCH[0], "end": RESEARCH[1]},
        "certification": {"start": CERTIFICATION[0], "end": CERTIFICATION[1]},
        "forward": {"start": date(2024, 2, 1)},
    },
}


def days() -> list[date]:
    """Every day of both windows."""
    return [
        date.fromordinal(ordinal)
        for window in (RESEARCH, CERTIFICATION)
        for ordinal in range(window[0].toordinal(), window[1].toordinal() + 1)
    ]


def tape() -> tuple[list[QuoteTick], list[TradeTick], list[PrintTerms]]:
    """The name's quotes, its prints, and the prints' terms over both windows: the mid a sine
    of an hour's period, and every third print marked not lit."""
    name = InstrumentId.from_str(NAME)
    quotes: list[QuoteTick] = []
    prints: list[TradeTick] = []
    terms: list[PrintTerms] = []
    for day in days():
        opens = midnight_ns(day) + OPEN_NS
        for step in range(STEPS):
            at = opens + step * STEP_NS
            mid = 10.0 + 0.2 * math.sin(2 * math.pi * step * STEP_NS / (3_600 * SECOND_NS))
            bid, ask = Price(round(mid - 0.01, 2), 2), Price(round(mid + 0.01, 2), 2)
            size = Quantity.from_int(100)
            quotes.append(QuoteTick(name, bid, ask, size, size, ts_event=at, ts_init=at))
            printed = at + STEP_NS // 2
            trade_id = f"{day:%Y%m%d}-{step}"
            prints.append(
                TradeTick(
                    name, bid, size, AggressorSide.SELLER, TradeId(trade_id), printed, printed
                )
            )
            lit = step % 3 != 1
            terms.append(
                PrintTerms(
                    instrument_id=name,
                    trade_id=trade_id,
                    exchange="11" if lit else "4",
                    conditions="" if lit else "37",
                    lit=lit,
                    ts_event=printed,
                    ts_init=printed,
                )
            )
    return quotes, prints, terms


@pytest.fixture(scope="module")
def termed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The name's quotes, prints and terms over both windows, frozen into one snapshot."""
    root = tmp_path_factory.mktemp("termed") / "ws"
    ws = init(root)
    with StateStore(ws.path("state.db")) as opened:
        opened.migrate()
    entry = {
        "nautilus_id": NAME,
        "asset_class": "EQUITY",
        "manual": True,
        "corporate_actions": "none",
        "override": {"currency": "USD", "price_increment": "0.01", "lot_size": "1"},
    }
    ws.path("instruments.yaml").write_text(yaml.safe_dump({NAME: entry}), encoding="utf-8")
    resolve_universe(ws, [NAME], RESEARCH[0])
    for type_, points in zip(("quote", "trade", "print_terms"), tape(), strict=True):
        ref = DatasetRef(
            dataset_id="",
            instrument=NAME,
            type=type_,
            resolution=None,
            span=(RESEARCH[0], CERTIFICATION[1]),
            adjusted=False,
            publication="realtime",
        )
        catalog.write(ws, points, ref=ref, source="synthetic")
    snapshot.freeze(ws)
    write_envelope(ws, ENVELOPE)
    return root


@pytest.fixture
def ws(termed: Path, tmp_path: Path) -> Workspace:
    root = tmp_path / "ws"
    shutil.copytree(termed, root)
    return find(root)


@pytest.fixture
def store(ws: Workspace) -> Iterator[StateStore]:
    with StateStore(ws.path("state.db")) as opened:
        opened.migrate()
        yield opened


def test_a_certificate_is_struck_on_a_window_read_with_its_prints_terms(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    model = resolve_venue_model(
        "XNAS", hypothesis_costs=Costs.model_validate(COSTS), max_leverage=1.0
    )
    classify(ws, store, DOC, SOURCE)
    a_card(ws, store, SOURCE, hyp_id=HYP_ID, document=DOC, model=model)
    write_plan(ws, HYP_ID, gates=REQUIRED_GATES)
    handed: list[str] = []
    take = run._Evidence.take

    def watched(evidence: Any, groups: Any) -> Any:
        handed.extend(type(point).__name__ for group in groups for point in group)
        return take(evidence, groups)

    monkeypatch.setattr(run._Evidence, "take", watched)
    facts: list[Any] = []
    real = run._dataset_facts

    def kept(*args: Any) -> Any:
        found = real(*args)
        facts.extend(found)
        return found

    monkeypatch.setattr(run, "_dataset_facts", kept)

    made = certify(ws, store, HYP_ID)

    assert made.verdict in {"pass", "fail"}
    assert "Unlit" in handed, "the certification window was read with the prints' terms"
    lags = {fact.type: fact.min_lag_s for fact in facts}
    assert lags["trade"] == 0.0
    assert lags["quote"] == 0.0
