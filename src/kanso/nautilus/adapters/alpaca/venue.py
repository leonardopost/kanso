"""The venues this broker serves, and the trading model it declares for them.

A venue's model is inherited rather than invented: the broker named by `[research] broker`
declares the account type, the account currency and the cost model of every venue it
serves, an operator's `venues.<MIC>` entry overrides any field, and a hypothesis's own
`costs` overrides the cost model for that hypothesis alone. This module is this broker's
half of that.

**Which venues.** The broker trades US listed equities, and the venue of an instrument is
the venue it is listed on, never the broker: a broker is not a market, and a forked
instrument id would make the same share two different things. So the venues served are
exactly the listing venues the broker's own `exchange` field names, and the table below is
the mapping between its spelling of one and the market identifier code kanso uses. Only
`NASDAQ` was measured; the rest are the broker's documented exchange values.

**What is declared, and what is still a default.** The broker states two things about the
account that trades these venues — it is denominated in US dollars, and it is a margin
account, which is the account type kanso's own default assumes and the one that permits a
short sale at all — and one thing about the cost of a fill: its published US equity
commission is zero. Slippage and the spread are *not* declared, because the broker
publishes neither, and they continue to come from kanso's shipped defaults.

**How fast an account may send orders is declared too.** The broker publishes a rate for
its trading API per account — 200 requests a minute on the standard plan — and the client
an earlier kanso shipped held every request to 190, under it. That 190 is declared as
`orders_per_minute`, and with it the two requests that client sent for a cancel — the
`DELETE`, and the read of the order behind it, since no order stream reported the outcome —
as `requests_per_cancel`. Both are kept as they were measured cards against, so no card's
venue model moves: a sleeve trading these venues holds its orders to them
(`kanso.nautilus.rate`). A plan that grants more is the workspace's to state, as
`venues.<MIC>.costs.orders_per_minute` in `portfolio.yaml`.

That leaves one honest caveat, recorded here because it cannot be recorded on a card: the
origin of a resolved cost model is kept per block rather than per field, so a card whose
costs came through this declaration reports the whole block as the broker's, including
the slippage the broker never stated. What the broker's zero commission also does not
cover is the regulatory pass-through on a sale — the exchange and industry fees the broker
forwards rather than charges. An operator who wants those modelled states them as
`venues.<MIC>.costs` or as the hypothesis's own `costs`, which is the same path used to
stress an idea against costs worse than the broker's.
"""

from __future__ import annotations

from typing import Final

from kanso.schemas import CostsOverride, VenueDeclaration

__all__ = [
    "COMMISSION_BPS",
    "CURRENCY",
    "EXCHANGES",
    "ORDERS_PER_MINUTE",
    "REQUESTS_PER_CANCEL",
    "US_EQUITY",
    "VENUES",
    "declaration",
]

CURRENCY: Final = "USD"
"""The account currency. A US equity account is denominated in dollars, and a universe
spanning two currencies is refused long before it reaches a broker."""

COMMISSION_BPS: Final = 0.0
"""The broker's published US equity commission. Regulatory pass-through fees on a sale are
not part of it and are the operator's to state where they matter."""

ORDERS_PER_MINUTE: Final = 190
"""The requests a minute a sleeve on these venues may spend on its orders unless the
workspace states its plan's: the throttle an earlier kanso's client held itself to, under the
broker's published 200 a minute per account on its standard plan. Published, not measured
here; a higher plan's figure is the operator's to state."""

REQUESTS_PER_CANCEL: Final = 2
"""The requests the client an earlier kanso shipped sent to cancel one order: the `DELETE`,
then a `GET` of the order to report what the broker says it is. A submit was one `POST` and
a modify one `PATCH`."""

EXCHANGES: Final[dict[str, str]] = {
    "NASDAQ": "XNAS",
    "NYSE": "XNYS",
    "ARCA": "ARCX",
    "NYSEARCA": "ARCX",
    "AMEX": "XASE",
    "BATS": "BATS",
    "IEX": "IEXG",
    "OTC": "OTC",
}
"""The broker's spelling of a listing venue, as the market identifier code kanso uses.

`NASDAQ` was measured on a live asset row; the rest are the broker's documented exchange
values. Two of its spellings name the same market, which is why this is a table and not a
transformation."""

US_EQUITY: Final = VenueDeclaration(
    account="margin",
    currency=CURRENCY,
    costs=CostsOverride(
        commission_bps=COMMISSION_BPS,
        orders_per_minute=ORDERS_PER_MINUTE,
        requests_per_cancel=REQUESTS_PER_CANCEL,
    ),
)
"""What this broker declares about every venue it serves. One declaration for all of them,
because the account is one account: its type, its currency, its commission and its rate do
not change with the venue an order happens to route to."""

VENUES: Final[dict[str, VenueDeclaration]] = {
    venue: US_EQUITY for venue in sorted(set(EXCHANGES.values()))
}
"""The venues served, derived from the exchanges the broker names rather than listed
twice."""


def declaration(venue: str) -> VenueDeclaration | None:
    """What this broker declares about `venue`, or `None` for one it does not serve.

    `None` leaves the shipped defaults in force with their origin recorded as such, which
    is the truthful outcome: a venue this broker does not trade is a venue it has said
    nothing about.
    """
    return VENUES.get(venue)
