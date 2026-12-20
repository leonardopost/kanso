"""Whether one snapshot covers a list of series: what `newest` asks of every snapshot, and a
caller pinned to one asks of that one.

Thanksgiving week 2024 on the US equity calendar, 2024-11-28 closed: the hour bars of one
instrument, filed on the days they print, and the daily bars of another, each stamped on the
date after the session it closes, so a dataset of them spans a day later than its sessions.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

from kanso.data.catalog import resolved_instruments_checksum
from kanso.data.manifest import Manifest, dataset_id, manifest_file, write_manifest
from kanso.data.snapshot import Snapshot, snapshot_id, write
from kanso.screen.pin import covers, newest
from kanso.workspace import Workspace, init
from tests.nautilus.backtest.conftest import instrument

WINDOW = (date(2024, 11, 25), date(2024, 12, 3))
HOURS = ("AAA.XNAS", "bar", "1h")
DAILY = ("BBB.XNAS", "bar", "1d")
DEFINED = {"AAA.XNAS": instrument("AAA"), "BBB.XNAS": instrument("BBB")}


def dataset(
    ws: Workspace, key: tuple[str, str, str], first: date, last: date, **changes: Any
) -> Manifest:
    """One dataset of a series over `[first, last]`, its manifest written."""
    name, kind, resolution = key
    made = Manifest.model_validate(
        {
            "dataset_id": dataset_id(name, kind, resolution, False, last),
            "source": "synthetic",
            "instrument": name,
            "type": kind,
            "resolution": resolution,
            "span": (first, last),
            "adjusted": False,
            "row_count": 1,
            "checksum": f"{last.day:064d}",
            "publication": "realtime",
            **changes,
        }
    )
    write_manifest(ws, made)
    return made


def frozen(ws: Workspace, *held: Manifest, minute: int = 0) -> Snapshot:
    """A snapshot pinning `held` and the definitions the store holds."""
    picked = sorted(held, key=lambda each: each.dataset_id)
    checksums = [each.checksum for each in picked]
    defined = resolved_instruments_checksum(ws)
    made = Snapshot(
        snapshot_id=snapshot_id(checksums, defined),
        datasets=[each.dataset_id for each in picked],
        checksums=checksums,
        instruments_checksum=defined,
        created_at=datetime(2024, 12, 5, 12, minute, tzinfo=UTC).isoformat(),
    )
    write(ws, made)
    return made


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return init(tmp_path / "ws")


def test_a_snapshot_covers_the_days_its_datasets_hold_of_every_series_between_them(
    ws: Workspace,
) -> None:
    """Two datasets of the hour bars parted by the holiday cover the window together; the daily
    bars cover its last session only where they are read as stamped the date after it, and then
    not the session before their first stamp's."""
    early = dataset(ws, HOURS, date(2024, 11, 20), date(2024, 11, 27))
    late = dataset(ws, HOURS, date(2024, 11, 29), date(2024, 12, 3))
    daily = dataset(ws, DAILY, date(2024, 11, 26), date(2024, 12, 4))
    whole = frozen(ws, early, late, daily)

    assert covers(ws, whole, [HOURS], WINDOW, DEFINED)
    assert covers(ws, whole, [HOURS, DAILY], WINDOW, DEFINED, stamped=[DAILY])
    assert not covers(ws, whole, [HOURS, DAILY], WINDOW, DEFINED), "read on the dates stamped"
    assert not covers(ws, whole, [HOURS], (WINDOW[0], date(2024, 12, 4)), DEFINED)
    assert not covers(ws, whole, [("CCC.XNAS", "bar", "1h")], WINDOW, DEFINED)
    assert not covers(ws, whole, [HOURS], WINDOW, {}), "an instrument nobody defines never closes"


def test_a_snapshot_of_a_dataset_gone_or_of_unknown_publication_covers_nothing(
    ws: Workspace,
) -> None:
    held = dataset(ws, HOURS, date(2024, 11, 20), date(2024, 12, 3))
    other = dataset(ws, DAILY, date(2024, 11, 26), date(2024, 12, 4), publication="unknown")
    both = frozen(ws, held, other)

    assert covers(ws, both, [HOURS], WINDOW, DEFINED)
    assert not covers(ws, both, [DAILY], WINDOW, DEFINED, stamped=[DAILY])
    manifest_file(ws, other.dataset_id).unlink()
    assert not covers(ws, both, [HOURS], WINDOW, DEFINED), "a dataset it pins is no longer held"


def test_the_newest_snapshot_is_the_last_taken_of_those_that_cover(ws: Workspace) -> None:
    whole = dataset(ws, HOURS, date(2024, 11, 20), date(2024, 12, 3))
    short = dataset(ws, HOURS, date(2024, 11, 20), date(2024, 11, 26))
    daily = dataset(ws, DAILY, date(2024, 11, 26), date(2024, 12, 4))
    frozen(ws, whole, minute=0)
    covering = frozen(ws, whole, daily, minute=1)
    frozen(ws, short, minute=2)

    assert newest(ws, [HOURS], WINDOW, DEFINED) == covering
    assert newest(ws, [HOURS], (WINDOW[0], date(2024, 12, 4)), DEFINED) is None
