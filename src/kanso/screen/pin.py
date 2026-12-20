"""The snapshot a screen is pinned to: the newest that covers every series it reads.

A screen's legs are of many types and grains, so the question `research begin` asks of one
universe at one resolution is asked here of each series — a leg's, and a signal's custom type
filed under its instrument: does the union of the spans a snapshot pins for it contain every
day of the window its market opened, read on the closures the store's definition of its
instrument is filed under, every day open when the store defines no such instrument. A dataset
of unknown publication covers nothing, as it covers nothing for a run: availability nobody
declared is availability nobody can rely on. Among the covering snapshots the newest whose
instrument checksum is the store's own is the one a screen is pinned to; when one covers and
none matches, the definitions moved since it was taken, and that is refused by name. When none
covers because what the catalog holds has not been frozen yet, the screen freezes it.
`newest` asks the question of any list of series, so a forecast's panel is pinned by it too,
and of a series whose points are each stamped at the close of the day it covers, on the date
after it — a bar of a day, by this build's rule that a bar is stamped at its window's close —
in the days its points cover: such a dataset spans the dates its bars were stamped on, so
its spans are read a day earlier, and the bar a session closes counts on the session's own
day rather than on the weekend or holiday after it.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date, timedelta
from typing import TYPE_CHECKING

from kanso.data import closures
from kanso.data.commands import freeze
from kanso.data.manifest import Manifest, contains, manifests
from kanso.data.snapshot import UNKNOWN_PUBLICATION, Snapshot, instrument_drift, snapshots
from kanso.errors import PreconditionError
from kanso.schemas.screen import Screen

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

_DAY = timedelta(days=1)


def covering(
    ws: Workspace,
    store: StateStore,
    screen: Screen,
    window: tuple[date, date],
    defined: dict[str, object],
) -> Snapshot:
    """The snapshot a screen of `window` is pinned to, refused by name when none covers.

    When the data is held and no snapshot pins it yet, one is taken, as a fetch takes one:
    a screen does its own data step, and freezing what is held is the last of it.
    """
    found = newest(ws, _wanted(screen), window, defined)
    if found is None:
        freeze(ws, store)
        found = newest(ws, _wanted(screen), window, defined)
    if found is None:
        series = ", ".join(_spelled(key) for key in _wanted(screen))
        raise PreconditionError(
            f"no snapshot covers {series} over {window[0]}..{window[1]}, and freezing what "
            f"the catalog holds covers it no better",
            remedy="run `kanso screen validate` to see what is missing, or `kanso data show` "
            "for a dataset of unknown publication, which covers nothing",
        )
    return found


def _wanted(screen: Screen) -> list[tuple[str, str, str | None]]:
    legs = {(leg.instrument, str(leg.type), leg.resolution) for leg in screen.legs.values()}
    signals = {(signal.instrument, signal.type, None) for signal in screen.signals.values()}
    return sorted(legs | signals, key=lambda key: (key[0], key[1], key[2] or ""))


def newest(
    ws: Workspace,
    wanted: Sequence[tuple[str, str, str | None]],
    window: tuple[date, date],
    defined: Mapping[str, object],
    reader: str = "a screen",
    stamped: Collection[tuple[str, str, str | None]] = (),
) -> Snapshot | None:
    """The newest snapshot covering every series `wanted` — each an instrument, a type and a
    resolution, as a dataset is filed under them — over `window`, whose definitions are the
    store's, `None` when none covers, and refused by name when one covers and the definitions
    moved since, saying that `reader` reads the definitions its snapshot pins. A series in
    `stamped` is stamped on the date after each day it covers, so each of its spans is read a
    day earlier, as the days its points cover."""
    closed = closures.by_instrument(defined.values())
    held = manifests(ws)
    candidates = [
        snapshot
        for snapshot in sorted(snapshots(ws), key=lambda item: item.created_at, reverse=True)
        if _covers(snapshot, held, wanted, window, closed, stamped)
    ]
    if not candidates:
        return None
    drifts = [instrument_drift(ws, snapshot) for snapshot in candidates]
    for snapshot, drift in zip(candidates, drifts, strict=True):
        if drift is None:
            return snapshot
    moved = drifts[0]
    assert moved is not None
    raise PreconditionError(
        f"snapshot {moved.snapshot_id} pins instruments {moved.pinned}, and the store now "
        f"holds {moved.held}; {reader} reads the definitions its snapshot pins",
        remedy="run `kanso data snapshot` to pin the definitions the store holds now",
    )


def covers(
    ws: Workspace,
    snapshot: Snapshot,
    wanted: Sequence[tuple[str, str, str | None]],
    window: tuple[date, date],
    defined: Mapping[str, object],
    stamped: Collection[tuple[str, str, str | None]] = (),
) -> bool:
    """Whether `snapshot` covers every series `wanted` over `window`, each read as `newest`
    reads it: what a caller asks of the one snapshot its run is pinned to."""
    closed = closures.by_instrument(defined.values())
    return _covers(snapshot, manifests(ws), wanted, window, closed, stamped)


def _covers(
    snapshot: Snapshot,
    held: Mapping[str, Manifest],
    wanted: Sequence[tuple[str, str, str | None]],
    window: tuple[date, date],
    closed: Mapping[str, closures.Closed],
    stamped: Collection[tuple[str, str, str | None]],
) -> bool:
    picked = [held[name] for name in snapshot.datasets if name in held]
    if len(picked) < len(snapshot.datasets):
        return False
    for key in wanted:
        relied = [manifest for manifest in picked if manifest.filed_under == key]
        if any(manifest.publication == UNKNOWN_PUBLICATION for manifest in relied):
            return False
        spans = [manifest.span for manifest in relied]
        if key in stamped:
            spans = [(first - _DAY, last - _DAY) for first, last in spans]
        if not contains(spans, window, closed.get(key[0], closures.never)):
            return False
    return True


def _spelled(key: tuple[str, str, str | None]) -> str:
    instrument, kind, resolution = key
    return f"{instrument} {kind}" + (f" {resolution}" if resolution else "")
