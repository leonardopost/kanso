"""Where a broker's specifics live, and the only place they may.

One package per broker, each holding everything that knows the broker: the venues it serves
and the trading model it declares for each — the account type, the account currency and the
cost model a card is measured under when the workspace's `[research] broker` names it. A
broker's package may also carry that party's public reference and history as a data adapter
(`kanso.data.registry` discovers it). kanso places no order and deploys nothing, so no
package here holds an execution client, a live feed or an account's credential. Nothing
outside such a package names a broker: the rest of kanso reaches every one of them through
the adapter this module discovers. That isolation is a tested property rather than a
convention — the suite, `kanso doctor` and the demo are all green with every credential
unset.

**Adapters are discovered, never named.** Each subpackage of this one that exposes a
module-level `BROKER` satisfying `BrokerAdapter` is registered under that adapter's own
id. The directory is the whole declaration, so adding a broker adds a directory and edits
no list, and no module in the core spells a broker's name.

**What a broker's package relies on in the engine is re-checked like the core's.** A
broker package that binds to the engine — its enums, its hosts — states those claims as
`engine_facts`. They cannot be claimed in `kanso.nautilus.facts`, which may not name a
broker, so `facts.verify()` collects them through this registry and re-establishes them
after its own: `kanso doctor` grades a broker's binding exactly as it grades the core's.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.schemas import VenueDeclaration

PACKAGE = "kanso.nautilus.adapters"
"""Where the packaged broker adapters live. A directory of subpackages is the whole
declaration: this module names the directory, and no module in kanso names what is in it."""

BROKER_ATTR = "BROKER"
"""The module attribute a packaged broker adapter exposes itself under."""

EngineClaim = tuple[str, Callable[[], tuple[bool, str]]]
"""One claim about the engine and the check that re-establishes it: `(holds, evidence)`."""

__all__ = [
    "BROKER_ATTR",
    "PACKAGE",
    "BrokerAdapter",
    "EngineClaim",
    "Venues",
    "engine_facts",
    "packaged",
    "venue_declaration",
]


@runtime_checkable
class BrokerAdapter(Protocol):
    """One broker, behind the only interface the core reaches a broker through."""

    id: str
    engine_facts: tuple[EngineClaim, ...]
    """What this package relies on in the engine, each with its check."""

    def venue_declaration(self, venue: str) -> VenueDeclaration | None:
        """What this broker declares about a venue it serves, or `None` for one it does not."""
        ...


@dataclass(frozen=True, slots=True)
class Venues:
    """A broker as this kanso knows one: its id, its venue declarations and its engine claims.

    Building one costs nothing, touches no credential and opens no socket.
    """

    id: str
    declaration: Callable[[str], VenueDeclaration | None]
    engine_facts: tuple[EngineClaim, ...] = ()

    def venue_declaration(self, venue: str) -> VenueDeclaration | None:
        """What this broker declares about a venue it serves, or `None` for one it does not."""
        return self.declaration(venue)


def packaged() -> dict[str, BrokerAdapter]:
    """Every packaged broker adapter, read from the directory rather than from a list.

    Each module or package directly under this one that exposes a `BROKER` satisfying the
    protocol is registered under that adapter's own id, and anything else is passed over
    in silence, because a shared helper living beside the adapters is not an error.
    Registering by the adapter's own id rather than by the directory's name means an id
    and its home cannot silently disagree.
    """
    package = importlib.import_module(PACKAGE)
    found: dict[str, BrokerAdapter] = {}
    for info in sorted(pkgutil.iter_modules(package.__path__), key=lambda item: item.name):
        module = importlib.import_module(f"{PACKAGE}.{info.name}")
        broker = getattr(module, BROKER_ATTR, None)
        if isinstance(broker, BrokerAdapter):
            found[broker.id] = broker
    return found


def engine_facts() -> tuple[EngineClaim, ...]:
    """Every engine claim the packaged brokers make, in broker id order.

    Read through the registry so `kanso.nautilus.facts` can re-check a broker's binding
    without naming the broker, which is the only way it may.
    """
    return tuple(claim for _, broker in sorted(packaged().items()) for claim in broker.engine_facts)


def venue_declaration(broker_id: str | None, venue: str) -> VenueDeclaration | None:
    """What `broker_id` declares about `venue`, or `None` when nothing declares anything.

    `None` for a broker no adapter provides rather than a refusal: a workspace naming a
    broker it has no adapter for still resolves its venues from the shipped defaults, and
    a venue model that fell back is recorded as having done so.
    """
    if broker_id is None:
        return None
    broker = packaged().get(broker_id)
    return None if broker is None else broker.venue_declaration(venue)
