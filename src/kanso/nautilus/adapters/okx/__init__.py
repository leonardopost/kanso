"""OKX, a crypto exchange: the venue it declares, and the public reference and history it reads.

This package is the whole of what kanso knows about this exchange: the venue model of
perpetual swaps on `OKX` (`venue.py`), which research inherits when the workspace's
`[research] broker` names `okx`, the `[adapters.okx]` table, and — as `ADAPTER`, beside the
`BROKER` — the exchange's public reference, which resolves a listed swap into an instrument
with no credential at all (`reference.py`), and loads its public history — bars, trade
prints, book archives and realised funding — into the catalog the same way (`history.py`).
Nothing outside this package names the exchange, its venue code, its hosts or its
instrument grammar. kanso places no order, so the package holds no execution client, no live
feed and no account's credential: every command works with every `OKX` variable unset, and
the public reference is enabled by its table.

**What it binds to in the engine is re-checked.** The regions the engine serves, the REST
host it maps each to and its venue code are claims this package states (`facts.py`), and
`kanso doctor` re-checks them against the installed engine beside the core's own.
"""

from __future__ import annotations

from typing import Final

from kanso.nautilus.adapters import Venues
from kanso.nautilus.adapters.okx import facts
from kanso.nautilus.adapters.okx.config import ID, OkxConfig, Region
from kanso.nautilus.adapters.okx.reference import ADAPTER
from kanso.nautilus.adapters.okx.venue import declaration

__all__ = ["ADAPTER", "BROKER", "ID", "OkxConfig", "Region"]

BROKER: Final = Venues(ID, declaration, facts.CLAIMS)
"""The registered instance: the venue declaration and the engine claims it rests on.
Building one costs nothing and touches no credential."""
