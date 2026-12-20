"""`portfolio.yaml`: the operator's per-venue overrides.

The file's one live block is `venues`. A venue's model is a property of the account that
trades it, not of any one hypothesis, so an override is written once here and read by research
(`kanso.venues`) into the venue model every card is measured under.

An earlier kanso also wrote its two deployment stages and their limits here. This one deploys
nothing, so a file that still carries `stages` or `limits` is read and those two blocks are
held to nothing and ignored, never refused: a workspace upgraded in place keeps its overrides
without an edit.
"""

from __future__ import annotations

from typing import Any

from kanso.schemas.base import Versioned
from kanso.schemas.venue import VenueCode, VenueOverride


class Portfolio(Versioned):
    """The workspace's venue overrides, and whatever an earlier kanso's stages left beside them."""

    venues: dict[VenueCode, VenueOverride] | None = None
    stages: dict[str, Any] | None = None
    """An earlier kanso's paper and live stages: read, held to nothing, and ignored."""

    limits: dict[str, Any] | None = None
    """An earlier kanso's stage limits: read, held to nothing, and ignored."""
