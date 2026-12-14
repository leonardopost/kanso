"""Which regional host serves the exchange's API, and what `[adapters.okx]` holds.

**The region is declared, never defaulted.** The exchange serves accounts from separate
regional hosts, and a key is accepted only by the host of the entity its account belongs to.
Measured on 2026-09-30 with a signed `GET /api/v5/account/config` from the operator's
machine: an Australian retail account's key was accepted by `us.okx.com` alone, and
`www.okx.com`, `my.okx.com` and `eea.okx.com` each answered "API key doesn't exist". The
engine's region `us` is the one that maps to `us.okx.com`, so an Australian account states
`region = "us"`. The engine defaults an unstated region to `global` (`www.okx.com`), which
for that account is a refusal that reads like a revoked key — so kanso gives the region no
default, and the public reference refuses to resolve until the table states one. No
engine region maps to `app.okx.com` or `my.okx.com`; an account served only there has no
region to state.

**The quota is kanso's own requests'.** `rate_per_second` is the single flat rate kanso's
own public requests to the API share — the reference provider's and the public-history
loaders', however many a loader has in flight — because each is sent under one key,
`reference.QUOTA_KEY`; an archive fetched from the exchange's file host is not the API's and
is not metered. Five a second is a deliberately conservative default rather than a measured
ceiling: the instruments endpoint is asked one id per request, and the one history endpoint
measured to throttle below it, the archive listing, is metered on a quota of its own
(`reference.KEYED_QUOTAS`).

NautilusTrader facts (`nautilus_trader 1.231.0`)
------------------------------------------------
`nautilus_pyo3.OKXRegion` has exactly three members, whose runtime names are `global`,
`eea` and `us` (`OKXRegion.variants()`), and `OKXRegion.from_str` parses any case of them.
`nautilus_pyo3.get_okx_http_base_url(region)` maps them to `https://www.okx.com`,
`https://eea.okx.com` and `https://us.okx.com`, and maps `None` to the first. Only the `us`
REST host was measured against an account; the rest are the engine's.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

from pydantic import Field, field_validator

from kanso.errors import PreconditionError
from kanso.schemas.base import KansoModel

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.workspace import Workspace

__all__ = [
    "DEFAULT_RATE_PER_SECOND",
    "ID",
    "REGION_HOSTS",
    "OkxConfig",
    "Region",
    "table",
]

ID: Final = "okx"
"""The id this package is registered and configured under: `[adapters.okx]`. The broker and
the public reference answer to the same id, because they are one party with one table."""

DEFAULT_RATE_PER_SECOND: Final = 5
"""The default quota of kanso's own public requests: conservative, not measured;
`rate_per_second` overrides it."""


class Region(StrEnum):
    """The engine's `OKXRegion`, by its runtime names; which regional host serves a key."""

    GLOBAL = "global"
    EEA = "eea"
    US = "us"


REGION_HOSTS: Final[dict[Region, str]] = {
    Region.GLOBAL: "https://www.okx.com",
    Region.EEA: "https://eea.okx.com",
    Region.US: "https://us.okx.com",
}
"""The REST host the engine maps each region to — read from the engine, and re-checked
against it by `kanso doctor` — so a region an operator states is the host a key reaches."""


class OkxConfig(KansoModel):
    """The `[adapters.okx]` table: which regional host serves the account, and the quota.

    It holds no credential — those are resolved from the environment at the moment of use —
    so it is safe to print, record and commit, and an unknown key (an `api_key` pasted in,
    say) is refused rather than ignored.
    """

    region: Region | None = None
    rate_per_second: int = Field(default=DEFAULT_RATE_PER_SECOND, ge=1, le=1_000)

    @field_validator("region", mode="before")
    @classmethod
    def _engine_region(cls, value: object) -> object:
        """Any case of an engine region, as the engine parses one; anything else by name."""
        if value is None:
            return None
        text = str(value).strip().lower()
        if text not in {region.value for region in Region}:
            raise ValueError(
                f"{value!r} is not a region the engine serves; it serves "
                f"{', '.join(region.value for region in Region)}"
            )
        return text

    def require_region(self) -> Region:
        """The declared region, refusing to guess one.

        No default, because a key is accepted by one regional host only, and the engine's
        own default sends it to the global host — where an account served elsewhere is told
        its key does not exist.
        """
        if self.region is None:
            raise PreconditionError(
                "[adapters.okx] region: no region is declared, and there is no default; a key "
                "is accepted only by its own account's regional host "
                f"({', '.join(f'{r.value} = {host}' for r, host in REGION_HOSTS.items())})",
                remedy='add `region = "us"` (or "global", "eea") to the [adapters.okx] table '
                "in kanso.toml, naming the host that accepts the account's key",
            )
        return self.region


def table(ws: Workspace) -> OkxConfig:
    """The workspace's `[adapters.okx]` table, validated; its defaults when it is absent."""
    return OkxConfig.model_validate(ws.config.adapters.get(ID, {}))
