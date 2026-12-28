"""The Cboe data adapter: the exchange's free daily history of its volatility indices.

This package is the whole of what kanso knows about Cboe. It reads one kind of file, the daily
history the exchange serves of each index (`history.py`), into one data type per index
(`indices.py`), so a screen or a forecast can read an index beside the instrument it trades.

**Public, so enabled by its table.** The files need no key, so there is no credential to be
enabled by; `[adapters.cboe]` in `kanso.toml`, which takes no key either, is what says this
workspace reads them. Without it nothing here makes a request: `kanso data adapters --check`
and `kanso doctor --check-adapters` pass the adapter by, and its loader is refused.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from kanso.data.adapters.cboe.history import (
    REQUESTS_PER_SECOND,
    IndexLoader,
    Transport,
    closes,
    pyo3_transport,
)
from kanso.data.adapters.cboe.indices import INDICES
from kanso.data.registry import Reach, Survey
from kanso.errors import PreconditionError
from kanso.schemas.base import KansoModel

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.data.loader import Loader
    from kanso.workspace import Workspace

__all__ = ["ADAPTER", "ID", "CboeAdapter", "CboeConfig", "Capabilities"]

ID: Final = "cboe"
"""The id this adapter is registered and configured under: `[adapters.cboe]`."""

ASSET_CLASS: Final = "indices"
DATASET: Final = "volatility_indices"

PROBED: Final = "VIX"
"""The one file `survey` asks for, which its own history page links; it speaks for no other."""


class CboeConfig(KansoModel):
    """The `[adapters.cboe]` table. It takes no key: its presence is the whole setting."""


@dataclass(frozen=True, slots=True)
class Capabilities:
    """What the source offers here: the daily closing values of the indices it calculates."""

    def names(self) -> tuple[str, ...]:
        return (DATASET,)

    def payload(self) -> dict[str, object]:
        return {
            "classes": [{"asset_class": ASSET_CLASS, "datasets": [DATASET], "grain": "ticker"}],
            "datasets": [DATASET],
            "indices": {name: str(index.first) for name, index in INDICES.items()},
            "credential": "none: the files are public",
        }


@dataclass(frozen=True, slots=True)
class CboeAdapter:
    """The registry's entry point: no credential, one empty table, one loader."""

    id: str = ID
    kind: str = "data"
    capabilities: Capabilities = Capabilities()
    credentials: tuple[str, ...] = ()

    def configured(self, ws: Workspace) -> bool:
        """Whether `[adapters.cboe]` is present."""
        return self.id in ws.config.adapters

    def client(self, ws: Workspace) -> Transport:
        """The source's files over HTTP, refused in a workspace that has not named it."""
        if not self.configured(ws):
            raise PreconditionError(
                "[adapters.cboe]: this workspace does not name the source, and kanso asks one "
                "it was not told to read for nothing",
                remedy="add an empty `[adapters.cboe]` table to kanso.toml",
            )
        CboeConfig.model_validate(ws.config.adapters[self.id])
        return pyo3_transport()

    def credential_origins(self, ws: Workspace) -> dict[str, str | None]:
        """None to report: nothing this adapter sends is a credential."""
        return {}

    def quota(self, ws: Workspace) -> str:
        """The rate the files are asked for at."""
        return f"{REQUESTS_PER_SECOND}/s"

    def loaders(self, ws: Workspace) -> dict[str, Callable[[], Loader]]:
        """The index loader, as a factory: listing it builds nothing and sends nothing."""
        return {IndexLoader.id: lambda: IndexLoader(self.client(ws))}

    def provider(self, ws: Workspace) -> None:
        """None: an index is filed under an instrument, and is not one."""

    def survey(self, ws: Workspace, *, transport: Transport | None = None) -> Survey:
        """One request, one index's file: does the source answer, and to which day.

        No credential is sent, so a source that does not answer raises, as a load does, and is
        never reported as a key that did not authenticate.
        """
        served = closes(INDICES[PROBED], transport or self.client(ws))
        reach = Reach(
            asset_class=ASSET_CLASS,
            dataset=DATASET,
            grain="ticker",
            outcome="ok",
            detail=f"the file runs to {max(served)}",
            ticker=PROBED,
            floor=INDICES[PROBED].first,
        )
        return Survey(
            adapter=self.id,
            reachable=True,
            detail="the public file answered; no credential was sent",
            requests=1,
            reach=(reach,),
        )


ADAPTER: Final = CboeAdapter()
"""The registered instance. Building one costs nothing and sends nothing."""
