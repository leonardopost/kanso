"""`portfolio.yaml`: the operator's per-venue overrides.

The file's one live block is `venues`. A venue's model is a property of the account that
trades it, not of any one hypothesis, so an override is written once here and read by research
(`kanso.venues`) into the venue model every card is measured under.

An earlier kanso also wrote its two deployment stages and their limits here. This one deploys
nothing, so a file that still carries `stages` or `limits` is read and those two blocks are
held to nothing and ignored, never refused: a workspace upgraded in place keeps its overrides
without an edit.

`Limits` remains for the stage node (`kanso.nautilus.node`), whose caller states the
percentages it is configured with; no file in this version sets them.
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from kanso.schemas.base import KansoModel, Versioned
from kanso.schemas.venue import VenueCode, VenueOverride


class Limits(KansoModel):
    """Percentages of a stage node's capital: `per_strategy_max_pct` caps each order."""

    max_gross_pct: float = Field(gt=0)
    max_net_pct: float = Field(gt=0)
    per_strategy_max_pct: float = Field(gt=0, le=100)
    daily_loss_pct: float = Field(gt=0, le=100)


class Portfolio(Versioned):
    """The workspace's venue overrides, and whatever an earlier kanso's stages left beside them."""

    venues: dict[VenueCode, VenueOverride] | None = None
    stages: dict[str, Any] | None = None
    """An earlier kanso's paper and live stages: read, held to nothing, and ignored."""

    limits: dict[str, Any] | None = None
    """An earlier kanso's stage limits: read, held to nothing, and ignored."""
