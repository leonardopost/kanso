"""The indices this adapter reads: one data type each, and the day each became public.

**One index is one type.** A forecast reads a signal as one series and refuses a type filed
under two instruments, and a dataset is one instrument at one type, so two indices sharing a
type could not be read side by side for one instrument. Each index is therefore a type of its
own — `vxn_index`, `vix_index` — carrying one number, its closing value.

**`first` is the first session served: the file holds it, and its value was public that day.**
Some files begin before their index did: when an index is launched its earlier values are
calculated backwards and put in the file beside the live ones, with nothing to tell them apart.
Nobody could have read those on their day, so no row before `first` is served.

The days the indices were first published were read on 2026-12-28 from the exchange's releases,
its archived pages and what others wrote at the time: VIX as calculated today 2003-09-22, VIX9D
(then VXST) 2013-10-01, VIX6M (then VXMT) 2013-11-27, VVIX 2012-03-14, VXSMH 2025-11-03. VXN,
RVX and VIX3M (then VXV) were published from 2003, 2006 and 2007, before their files begin, so
each is served from its first row. The methodology the exchange publishes now dates three of them
later — VIX3M October 2013, RVX 2013, VVIX 2014-02-01 — and is not followed, because the exchange
was publishing each before then. Whether a row of those earlier years was recalculated since is
stated nowhere: a VIX3M close and two ratios of the VIX to it, quoted in 2010 and 2011, are the
file's, and no such figure was found for RVX or VVIX.

**SKEW is left out.** The exchange proposed in October 2026 to change its method and recalculate
its history, after which no row before the change would have been public on its day.

NautilusTrader facts (`nautilus_trader 1.231.0`)
------------------------------------------------
`@customdataclass` reads the class's own `__annotations__` and none it inherits, so a base
class cannot state the fields once for all of them; `_index_type` builds each class with its
own. A point is pickled by its class's module and name, so every class is bound here under the
name it carries.

**This module must not use `from __future__ import annotations`.** The decorator resolves
nothing, so a postponed annotation reaches it as a string and it raises `TypeError`.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any, Final

from nautilus_trader.core.data import Data
from nautilus_trader.model.custom import customdataclass
from nautilus_trader.model.identifiers import InstrumentId

from kanso.data.types import register_custom_type

__all__ = ["BY_TYPE", "INDICES", "Index"]


def _index_type(name: str) -> type[Any]:
    """A data type of one index's closing value, filed under the instrument it is read beside."""
    fields = {"instrument_id": InstrumentId, "close": float}
    bare = type(name, (Data,), {"__module__": __name__, "__annotations__": fields})
    built: type[Any] = customdataclass(bare)  # type: ignore[no-untyped-call]
    return built


VixIndex = _index_type("VixIndex")
Vix9dIndex = _index_type("Vix9dIndex")
Vix3mIndex = _index_type("Vix3mIndex")
Vix6mIndex = _index_type("Vix6mIndex")
VvixIndex = _index_type("VvixIndex")
VxnIndex = _index_type("VxnIndex")
RvxIndex = _index_type("RvxIndex")
VxsmhIndex = _index_type("VxsmhIndex")


@dataclass(frozen=True, slots=True)
class Index:
    """One index: the source's symbol for it, the type its points are, and the first day served."""

    symbol: str
    data_cls: type[Any]
    first: date

    @property
    def type_id(self) -> str:
        """The id its type is registered under, named by `data_requirements` and `signals`."""
        return f"{self.symbol.lower()}_index"


INDICES: Final[dict[str, Index]] = {
    index.symbol: index
    for index in (
        Index("VIX", VixIndex, date(2003, 9, 22)),
        Index("VIX9D", Vix9dIndex, date(2013, 10, 1)),
        Index("VIX3M", Vix3mIndex, date(2009, 9, 18)),
        Index("VIX6M", Vix6mIndex, date(2013, 11, 27)),
        Index("VVIX", VvixIndex, date(2012, 3, 14)),
        Index("VXN", VxnIndex, date(2009, 9, 14)),
        Index("RVX", RvxIndex, date(2009, 9, 16)),
        Index("VXSMH", VxsmhIndex, date(2025, 11, 3)),
    )
}
"""Every index the adapter reads, by the source's symbol."""

BY_TYPE: Final[dict[str, Index]] = {index.type_id: index for index in INDICES.values()}
"""The same, by type id: what a dataset records, and so what a later sync is given."""

for _index in INDICES.values():
    register_custom_type(_index.type_id, _index.data_cls)
