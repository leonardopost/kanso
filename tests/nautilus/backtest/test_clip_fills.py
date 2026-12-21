"""The runner marks an overlay's clip fills, and `position_size` reads its entries off them.

Driven through the real strategy, engine and extraction: a host whose file states `cap: room`
sizes its re-entry on a balance the overlay's clip moved, so its orders beside the overlay are
not the orders it placed alone, and a gate that found the overlay's entries as the run's orders
less the host's would judge the host's re-entry against the overlay's budget.
"""

from __future__ import annotations

from kanso.criteria.gates import position_size
from kanso.criteria.run import CardRun
from kanso.nautilus.backtest import execute
from tests.criteria.builders import context, make_hyp

from .conftest import INSTRUMENT, RESEARCH, bars, hypothesis, instrument

OTHER = "OTHR"
OTHER_ID = f"{OTHER}.XNAS"

CAPPED_HOST = b"""
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    config_cls = Config

    def on_start(self):
        self.n = 0

    def on_bar(self, bar):
        if str(bar.bar_type.instrument_id) != str(self.universe[0]):
            return
        self.n += 1
        if self.n in (7, 15):
            self.submit_entry(self.universe[0], "BUY")
        elif self.n in (12, 20):
            self.submit_exit(self.universe[0])
"""
"""Buys at the saw-tooth's 13.00 top and sells at 10.50, so its re-entry at 11.00 is sized on
a balance below the capital, where `cap: room` reads it."""

CLIPPER = b"""
from kanso.nautilus.strategy import Clip, Decision, KansoModifier, KansoModifierConfig


class Config(KansoModifierConfig):
    pass


class Modifier(KansoModifier):
    construct = "overlay"
    config_cls = Config

    def on_start(self):
        self.n = 0

    def on_data(self, ctx):
        if ctx.instrument_id != "OTHR.XNAS":
            return Decision.neutral(self.construct)
        self.n += 1
        if self.n == 1:
            return Decision(clips=(Clip("OTHR.XNAS", "BUY"),))
        if self.n == 6:
            return Decision(clips=(Clip("OTHR.XNAS", "FLAT"),))
        return Decision.neutral(self.construct)
"""
"""Clips the other name at its 10.00 bottom and takes it off at 12.50, before the host's first
entry: a profit the host's balance holds beside it and not alone."""

HOST_BUDGET = 20_000.0
CLIP_BUDGET = 5_000.0


def test_a_capped_host_s_entries_beside_a_sized_overlay_are_never_judged_as_the_overlay_s(
    request_for,
) -> None:
    hyp = hypothesis(universe=[INSTRUMENT, OTHER_ID])
    instruments = [instrument(), instrument(OTHER)]
    groups = [tuple(bars(RESEARCH)), tuple(bars(RESEARCH, OTHER))]
    host = {"source": CAPPED_HOST, "hypothesis_": hyp, "sleeve_budget": HOST_BUDGET}
    overlay = ("overlay", CLIPPER, {"sizing_budget": CLIP_BUDGET, "sizing_room": True})

    alone = execute(request_for(**host, sleeve_room=True), instruments, groups).run
    beside = execute(
        request_for(**host, sleeve_room=True, modifiers=(overlay,)), instruments, groups
    ).run

    def bought(run: CardRun) -> list[float]:
        return [f.qty for f in run.fills if f.instrument_id == INSTRUMENT and f.side == "BUY"]

    first, again = bought(beside)
    assert bought(alone)[0] == first and bought(alone)[1] != again, (
        "the clip's profit moved the balance the host's capped re-entry is sized on"
    )
    assert {f.instrument_id for f in beside.fills if f.clip} == {OTHER_ID}
    assert not [f for f in beside.fills if f.instrument_id == INSTRUMENT and f.clip]
    assert not [f for f in alone.fills if f.clip]

    candidate = make_hyp(sizing={"mode": "full_book", "budget": CLIP_BUDGET, "cap": "room"})
    result = position_size.evaluate(
        context(
            beside,
            hyp=candidate,
            host_run=alone,
            params={"min_pct": 95.0, "max_pct": 100.0},
        )
    )

    assert result.passed, result.evidence
    assert result.evidence["n_entries"] == 1, "the clip alone; the host's re-entry is not it"
    assert 95.0 <= result.evidence["largest_pct"] <= 100.0
