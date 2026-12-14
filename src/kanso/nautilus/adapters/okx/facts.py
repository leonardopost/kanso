"""What this package relies on in the engine's own OKX adapter, each with its check.

`kanso.nautilus.facts` may not name a broker, so these claims live here and reach it through
the broker registry: `kanso doctor` re-checks them against the installed engine beside the
core's own, and a claim that stops holding is a broken binding like any other.

NautilusTrader facts (`nautilus_trader 1.231.0`)
------------------------------------------------
**The regions, their hosts and the venue** are recorded in `config.py` and `venue.py` and
checked below: the engine's `OKXRegion` members, the REST host
`get_okx_http_base_url` maps each to, and the venue code `OKX_VENUE`. kanso places no order
and opens no account, so nothing here claims how the engine's credentialed clients read a
key or which stream they open.
"""

from __future__ import annotations

from typing import Any, Final

from kanso.nautilus.adapters.okx.config import REGION_HOSTS, Region
from kanso.nautilus.adapters.okx.venue import VENUE

__all__ = ["CLAIMS"]


def _engine_regions() -> Any:
    """The engine's `OKXRegion`, typed loosely: its stub omits `variants` and `from_str`."""
    from nautilus_trader.core import nautilus_pyo3

    return nautilus_pyo3.OKXRegion


def _check_regions() -> tuple[bool, str]:
    regions = _engine_regions()
    engine = sorted(str(name) for name in regions.variants())
    parsed = [str(regions.from_str(region.value.upper())) for region in Region]
    ours = [region.value for region in Region]
    holds = engine == sorted(ours) and parsed == ours
    return holds, f"OKXRegion.variants() = {engine}; from_str of the upper case = {parsed}"


def _check_hosts() -> tuple[bool, str]:
    from nautilus_trader.core import nautilus_pyo3

    regions = _engine_regions()
    found = {
        region.value: nautilus_pyo3.get_okx_http_base_url(regions.from_str(region.value))
        for region in Region
    }
    default = nautilus_pyo3.get_okx_http_base_url(None)
    expected = {region.value: host for region, host in REGION_HOSTS.items()}
    holds = found == expected and default == REGION_HOSTS[Region.GLOBAL]
    return holds, f"get_okx_http_base_url: {found}; None -> {default}"


def _check_venue() -> tuple[bool, str]:
    from nautilus_trader.adapters.okx.constants import OKX_VENUE

    return OKX_VENUE.value == VENUE, f"OKX_VENUE = {OKX_VENUE.value!r}"


CLAIMS: Final = (
    ("the engine's OKX regions are exactly global, eea and us, in any case", _check_regions),
    (
        "the engine maps the OKX regions global, eea and us to www, eea and us.okx.com, "
        "and an unstated region to www.okx.com",
        _check_hosts,
    ),
    ("the engine's OKX venue code is OKX", _check_venue),
)
"""The claims, in the shape `kanso.nautilus.facts` re-checks them in."""
