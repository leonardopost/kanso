"""Alpaca, a broker of US listed equities: the venues it serves and the model it declares.

This package is the whole of what kanso knows about this broker, and in this kanso that is
one thing: the trading model of every venue it serves (`venue.py`), which research inherits
when the workspace's `[research] broker` names `alpaca`. Nothing outside it names the
broker — the one exemption being the workspace template, which renders it as an operator's
default and which the core deliberately gives no default of its own. kanso places no order,
so the package holds no execution client, no live feed and no credential, and reads no
`[adapters.alpaca]` table.
"""

from __future__ import annotations

from typing import Final

from kanso.nautilus.adapters import Venues
from kanso.nautilus.adapters.alpaca.venue import declaration

__all__ = ["BROKER", "ID"]

ID: Final = "alpaca"
"""The id this broker is registered under, and the one `[research] broker` names."""

BROKER: Final = Venues(ID, declaration)
"""The registered instance: the venue declarations and no engine claim, since the package
binds to nothing in the engine."""
