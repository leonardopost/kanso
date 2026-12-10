"""The hurdle a screened trade must clear: the runner's arithmetic, applied to no fill.

A screen books nothing. It sets beside each event's gross move the round trip a card on that
venue would be charged for it, struck by the function the runner charges every fill with
(`kanso.nautilus.costs.fill_cost`), on the venue model the workspace would trade under —
resolved in the order a hypothesis's is: the shipped defaults, `[research]`, the broker's
declaration, `venues.<MIC>` in `portfolio.yaml`, then the screen's own `costs` for the venue,
or, for a bound screen, its hypothesis's `costs`. So the hurdle is the number a card would
pay, and the result records where each part of it came from.

One round trip is two taker fills: commission on both — `slippage_ticks` too, as that many of
the leg's price increments, whole, since a taker priced at market carries no limit to cap them —
the sell-side fees on the sale (the exit of a long, the entry of a short), the per-share
commission at the fill's own price, and, on a fill priced at a last price rather than at a
touch, half the spread and `slippage_bps`. **No spread is charged twice**, and the rule is the
card's (`kanso.nautilus.costs.at_touch`): a follower read as quotes or a book enters at the ask
or the bid it shows, so its gross move has crossed the spread already and the hurdle charges it
neither the half-spread nor `slippage_bps`, as the runner charges a fill struck at the touch; a
follower read as bars or prints is priced at its last price and charged the venue model's
spread and `slippage_bps`. Under `spread: quotes` that spread is the stated `fixed_bps`, the
width a card's fill with no quote before it pays; a model whose spread comes from quotes and
states no width, over a leg that has no quotes, is refused (exit 3): nothing could price it.
A model charged a dated spread (`spread: dated`), from the screen's own `costs` or from a bound
hypothesis's, is refused (exit 3) before it is resolved: its rows are read at the instant a
fill's price was struck at, and a screen strikes no fill. A refusal the model's resolution raises
with a remedy of its own — a dated spread a `venues.<MIC>` entry states, say — keeps it, and one
that names the layer a sleeve's own costs are written in names the screen's `costs.<MIC>`, or
the bound hypothesis's costs.

A condition's position is charged one round trip, struck at its entry and its exit, however
many sessions apart the two are: a state held for days close to close pays once, as a card
holding it pays two fills.

**A fill is struck at the price as printed.** A split name's series is read in the shares in
force at the window's end (`kanso.screen.sessions`), so its moves are taken in one count; its
charges are not. A per-share commission or fee, and a tick of slippage, are a fraction of the
price a fill actually pays, so each is struck at the printed price — the read price times what
it was divided by (`grid.printed`) — as a card's fill before the split pays them on the shares
it holds then. A charge in basis points, and half a spread read off the leg's own quotes, are
the same in either count.

A derived follower is traded leg by leg: a basket's legs in its weights, a spread's long leg and
beta of its short one, both legs of a gap. Its hurdle is the sum of its legs' round trips, each
weighted by its share, each leg charged its own half spread — measured from its quotes where it
has them, the model's otherwise — because a derived level is a mid and crossed no spread. A leg
with quotes is then at its touch, which is where a card fills it, so it is charged no
`slippage_bps`; a leg without them pays it, as a card's fill at a last price does.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final

import numpy as np

from kanso.errors import ValidationError
from kanso.nautilus import adapters
from kanso.nautilus.costs import BPS, fill_cost, fixed_half_spread, quote_half_spread, tick_slip
from kanso.schemas.screen import CatchUp, LeadLag, Screen, followed
from kanso.schemas.venue import (
    DEFAULT_ACCOUNT,
    DEFAULT_CURRENCY,
    DEFAULT_LIMIT_FILL,
    VenueDeclaration,
    VenueModel,
    resolve_venue_model,
)
from kanso.screen import grid
from kanso.screen.sessions import Series

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.schemas import Hypothesis
    from kanso.workspace import Workspace

TOUCHED: Final = frozenset({"quote", "book"})
"""Leg types that carry a bid and an ask."""


@dataclass(frozen=True)
class Hurdles:
    """The venue model of every leg a response, a catch-up or a condition trades, and what one
    round trip costs."""

    screen: Screen
    models: dict[str, VenueModel]
    venue_of: dict[str, str]
    multiplier_of: dict[str, float]
    increment_of: dict[str, float]

    def round_trip(
        self,
        name: str,
        direction: int,
        series: Mapping[str, Series],
        entry_ns: int,
        exit_ns: int,
        betas: Mapping[str, float],
    ) -> float:
        """What one round trip in `name` costs, in basis points of its notional."""
        if name in self.screen.legs:
            touched = self.screen.legs[name].type in TOUCHED
            return self._leg(name, direction, series, entry_ns, exit_ns, crossed=touched)
        return sum(
            abs(share)
            * self._leg(leg, direction * (1 if share > 0 else -1), series, entry_ns, exit_ns)
            for leg, share in shares(self.screen, name, betas).items()
        )

    def _leg(
        self,
        leg: str,
        direction: int,
        series: Mapping[str, Series],
        entry_ns: int,
        exit_ns: int,
        crossed: bool = False,
    ) -> float:
        model = self.models[self.venue_of[leg]]
        at = np.asarray([entry_ns, exit_ns], dtype=np.int64)
        prices = grid.printed(series[leg], at)
        halves = (0.0, 0.0)
        quoted = crossed or (series[leg].bid is not None and series[leg].ask is not None)
        if not crossed:
            halves = self._halves(leg, model, series[leg], at)
        long = direction > 0
        total = 0.0
        for price, half, sell in ((prices[0], halves[0], not long), (prices[1], halves[1], long)):
            total += self._charge(leg, model, float(price), half, sell, quoted)
        return total * BPS

    def fills(
        self, name: str, price: np.ndarray, bid: np.ndarray | None, ask: np.ndarray | None
    ) -> tuple[np.ndarray, np.ndarray]:
        """What one taker buy and one taker sell of the catalog leg `name` cost at each of these
        marks, in basis points of the fill's notional, against its price there — as printed,
        which is what a fill pays its per-share charges and its ticks at.

        The venue model's charge is the one `round_trip` strikes — a round trip's is its entry's
        and its exit's, as there — and where the leg shows a touch the fill crosses it as well:
        a buy pays the ask over the price and a sale gets the bid under it, so a position's move
        from mark to mark less its two fills is what a taker made, as `taker_gross` reads it.
        A leg read as bars or prints is charged half the model's spread and `slippage_bps`
        instead, and crosses nothing.
        """
        model = self.models[self.venue_of[name]]
        touched = bid is not None and ask is not None
        half = 0.0 if touched else fixed_half_spread(model.costs.fixed_bps)
        buys = np.empty(len(price), dtype=np.float64)
        sells = np.empty(len(price), dtype=np.float64)
        for at, value in enumerate(price.tolist()):
            buys[at] = self._charge(name, model, value, half, False, touched) * BPS
            sells[at] = self._charge(name, model, value, half, True, touched) * BPS
        if touched:
            assert bid is not None and ask is not None
            buys += BPS * (np.log(ask) - np.log(price))
            sells += BPS * (np.log(price) - np.log(bid))
        return buys, sells

    def _charge(
        self, leg: str, model: VenueModel, price: float, half: float, sell: bool, quoted: bool
    ) -> float:
        """One taker fill of one unit of `leg` at `price`, as a fraction of its notional."""
        ticks, increment = model.costs.slippage_ticks, self.increment_of.get(leg, 0.0)
        notional = price * self.multiplier_of[leg]
        charged = fill_cost(
            notional,
            1.0,
            model.costs.commission_bps,
            0.0 if quoted else model.costs.slippage_bps,
            half,
            model.costs.maker_bps,
            model.costs.commission_per_share,
            maker=False,
            sell=sell,
            sell_fee_bps=model.costs.sell_fee_bps,
            sell_fee_per_share=model.costs.sell_fee_per_share,
            slip=tick_slip(ticks, increment, price, None, sell=sell),
            multiplier=self.multiplier_of[leg],
        )
        return charged / notional

    def _halves(
        self, leg: str, model: VenueModel, series: Series, at: np.ndarray
    ) -> tuple[float, float]:
        """Half the spread on each side: measured from the leg's quotes, or the model's."""
        if series.bid is not None and series.ask is not None:
            bids = grid.asof(series, at, series.bid)
            asks = grid.asof(series, at, series.ask)
            return (
                quote_half_spread(float(bids[0]), float(asks[0])),
                quote_half_spread(float(bids[1]), float(asks[1])),
            )
        half = fixed_half_spread(model.costs.fixed_bps)
        return half, half


def shares(screen: Screen, name: str, betas: Mapping[str, float]) -> dict[str, float]:
    """How much of each leg one unit of a derived leg trades, signed."""
    derived = screen.derived[name]
    if derived.basket is not None:
        return dict(derived.basket)
    if derived.spread is not None:
        spread = derived.spread
        beta = spread.beta if spread.beta is not None else betas[name]
        return {spread.long: 1.0, spread.short: -beta}
    assert derived.gap is not None
    return {derived.gap.a: 1.0, derived.gap.b: -1.0}


def traded(screen: Screen) -> tuple[str, ...]:
    """Every catalog leg a response, a catch-up or a condition trades, its followers' legs
    expanded."""
    found: list[str] = []
    for measure in screen.measures:
        if isinstance(measure, LeadLag):
            continue
        # A response's followers, or a condition's: every member of the name.
        names = followed(screen, measure) if isinstance(measure, CatchUp) else (measure.followers,)
        for name in names:
            for leg in screen.legs_of(name):
                if leg not in found:
                    found.append(leg)
    return tuple(found)


def hurdles(
    ws: Workspace,
    screen: Screen,
    hypothesis: Hypothesis | None,
    definitions: Mapping[str, Any],
) -> Hurdles:
    """The venue model of every leg the screen's responses trade, refused where unpriceable."""
    from kanso.hyp.validate import default_limit_fill
    from kanso.portfolio.files import venue_overrides  # `kanso.portfolio` imports kanso.hyp

    legs = traded(screen)
    venue_of = {leg: str(definitions[screen.legs[leg].instrument].id.venue) for leg in legs}
    quoted = {
        venue: any(screen.legs[leg].type in TOUCHED for leg in legs if venue_of[leg] == venue)
        for venue in set(venue_of.values())
    }
    research = ws.config.research
    config = VenueDeclaration(
        account=None if research.account == DEFAULT_ACCOUNT else research.account,
        currency=None if research.currency == DEFAULT_CURRENCY else research.currency,
    )
    overrides = venue_overrides(ws)
    models: dict[str, VenueModel] = {}
    for venue in sorted(quoted):
        stated = hypothesis.costs if hypothesis else (screen.costs or {}).get(venue)
        where = f"{hypothesis.id}'s costs" if hypothesis else f"costs.{venue} in the screen"
        if stated is not None and (stated.spread == "dated" or stated.dated is not None):
            raise ValidationError(
                f"{venue}: {where} state spread: dated, and a screen's hurdle charges no dated "
                "spread: it strikes no fill, so there is no instant to read a row at",
                remedy=f"screen under a flat width: state `spread: fixed_bps` and `fixed_bps` "
                f"under costs.{venue} in the screen and leave it unbound",
            )
        try:
            models[venue] = resolve_venue_model(
                venue,
                config=config,
                broker=research.broker,
                declaration=adapters.venue_declaration(research.broker, venue),
                override=overrides.get(venue),
                hypothesis_costs=stated,
                quotes_available=quoted[venue],
                default_limit_fill=default_limit_fill(hypothesis)
                if hypothesis
                else DEFAULT_LIMIT_FILL,
                costs_at=f"in {where}" if hypothesis else f"under {where}",
            )
        except ValidationError as error:
            raise ValidationError(
                f"{venue}: {error.message}",
                remedy=error.remedy
                or f"state `spread: fixed_bps` and `fixed_bps` under {where}, or under "
                f"venues.{venue} in portfolio.yaml",
            ) from None
    for leg in legs:
        model = models[venue_of[leg]]
        unquoted = screen.legs[leg].type not in TOUCHED
        if unquoted and model.costs.spread == "quotes" and model.costs.fixed_bps is None:
            raise ValidationError(
                f"legs.{leg}: {venue_of[leg]}'s model takes the spread from quotes and states no "
                f"width, and {screen.legs[leg].instrument} is read as {screen.legs[leg].type}, "
                "which has none",
                remedy=f"state `fixed_bps` under costs.{venue_of[leg]}, or read the leg as quote",
            )
    multipliers = {leg: float(definitions[screen.legs[leg].instrument].multiplier) for leg in legs}
    assert all(math.isfinite(value) and value > 0 for value in multipliers.values())
    increments = {
        leg: float(definitions[screen.legs[leg].instrument].price_increment) for leg in legs
    }
    return Hurdles(screen, models, venue_of, multipliers, increments)


def described(
    ws: Workspace, screen: Screen, hypothesis: Hypothesis | None
) -> dict[str, dict[str, object]]:
    """Per venue a response trades on, the model its hurdle is struck under, and from where.

    Asked of the definitions the store holds; when a traded leg's instrument is not defined
    yet, its model is resolved when the screen runs, after the fetch defines it, and nothing
    is described here.
    """
    from kanso.data.instruments import current_definitions

    defined = current_definitions(ws)
    legs = traded(screen)
    if not legs or any(screen.legs[leg].instrument not in defined for leg in legs):
        return {}
    found = hurdles(ws, screen, hypothesis, defined)
    return {
        venue: {
            "line": _line(model, _origin(screen, model)),
            "costs": model.costs.model_dump(mode="json", exclude_none=True),
            "origin": _origin(screen, model),
        }
        for venue, model in sorted(found.models.items())
    }


def _origin(screen: Screen, model: VenueModel) -> str:
    """Where the costs came from: a free screen's own `costs` stand where a hypothesis's would,
    and are named for the file that stated them."""
    origin = model.origins.costs
    return "screen" if origin == "hypothesis" and screen.hyp is None else origin


def _line(model: VenueModel, origin: str) -> str:
    costs = model.costs
    spread = "from quotes" if costs.spread == "quotes" else f"fixed {costs.fixed_bps:g} bp"
    ticks = f" + {costs.slippage_ticks:g} ticks" if costs.slippage_ticks else ""
    return (
        f"commission {costs.commission_bps:g} bp + {costs.commission_per_share:g}/share, "
        f"slippage {costs.slippage_bps:g} bp{ticks}, spread {spread}, sale fees "
        f"{costs.sell_fee_bps:g} bp · from {origin}"
    )
