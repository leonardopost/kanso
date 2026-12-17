"""The sealed catalog: what a forecaster that is not certified can be handed of its window.

Every test asks a catalog that holds its points in a list and records each query made of it, so
what is asserted is what was asked for and not only what came back. The window ends on a Monday,
2023-11-06, the day after New York's clocks went back: its first midnight is 04:00Z and the one
after its last day is 05:00Z.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from nautilus_trader.model.data import Bar
from nautilus_trader.model.identifiers import InstrumentId

from kanso.criteria.run import midnight_ns
from kanso.data.types import CorporateAction
from kanso.errors import PreconditionError
from kanso.forecast import seal
from kanso.forecast.seal import SealedCatalog
from tests.forecast.test_panel import spec
from tests.nautilus.backtest.conftest import instrument

NEW_YORK = ZoneInfo("America/New_York")
WINDOW = (date(2023, 10, 24), date(2023, 11, 6))
MINUTE = 60 * 10**9


def at(day: date, clock: str = "00:00", zone: Any = NEW_YORK) -> int:
    """`clock` on `day` in New York, or in `zone`, in nanoseconds."""
    return int(datetime.combine(day, time.fromisoformat(clock), tzinfo=zone).timestamp()) * 10**9


FIRST, LAST = at(WINDOW[0]) + 1, at(WINDOW[1] + timedelta(days=1))
"""The first and the last sealed instant."""


@dataclass(frozen=True)
class Point:
    """A point as a catalog reads it back: two stamps."""

    ts_init: int
    ts_event: int


@dataclass
class Asked:
    """A catalog of `points` that records the span of every query."""

    points: list[Any] = field(default_factory=list)
    spans: list[tuple[int, int]] = field(default_factory=list)
    definitions: list[Any] = field(default_factory=list)

    def query(self, data_cls: type, *, identifiers: Any, start: int, end: int) -> list[Any]:
        self.spans.append((start, end))
        return [point for point in self.points if start <= point.ts_init <= end]

    def instruments(self, instrument_ids: list[str] | None = None) -> list[Any]:
        wanted = instrument_ids
        return [item for item in self.definitions if wanted is None or str(item.id) in wanted]

    def get_file_list_from_data_cls(self, data_cls: type) -> list[str]:
        return [f"{data_cls.__name__}.parquet"]

    def filter_files(self, data_cls: type, files: list[str], *asked: Any) -> list[str]:
        return files


def read(held: Asked, start: int, end: int, window: Any = WINDOW) -> list[Any]:
    """What a catalog sealed over `window` answers of `held` from `start` to `end`."""
    sealed = SealedCatalog(held, NEW_YORK.key, window)
    return sealed.query(Bar, identifiers=None, start=start, end=end)


@pytest.mark.parametrize(
    ("start", "end", "asked"),
    [
        (FIRST - 500, FIRST - 100, [(FIRST - 500, FIRST - 100)]),
        (LAST + 100, LAST + 500, [(LAST + 100, LAST + 500)]),
        (FIRST + 100, LAST - 100, []),
        (FIRST, LAST, []),
        (FIRST, FIRST, []),
        (LAST, LAST, []),
        (FIRST - 1, FIRST - 1, [(FIRST - 1, FIRST - 1)]),
        (LAST + 1, LAST + 1, [(LAST + 1, LAST + 1)]),
        (FIRST - 500, FIRST, [(FIRST - 500, FIRST - 1)]),
        (FIRST - 500, LAST - 100, [(FIRST - 500, FIRST - 1)]),
        (FIRST + 100, LAST + 500, [(LAST + 1, LAST + 500)]),
        (LAST, LAST + 500, [(LAST + 1, LAST + 500)]),
        (FIRST - 500, LAST + 500, [(FIRST - 500, FIRST - 1), (LAST + 1, LAST + 500)]),
    ],
)
def test_no_query_reaches_a_sealed_instant(
    start: int, end: int, asked: list[tuple[int, int]]
) -> None:
    """Before the seal, after it, inside it, ending in it, starting in it, straddling it and on
    each of its edges: the catalog behind it is asked for what lies outside and nothing else."""
    held = Asked([Point(stamp, stamp) for stamp in (start, end, FIRST, FIRST - 1, LAST, LAST + 1)])

    found = read(held, start, end)

    assert held.spans == asked
    assert all(point.ts_init < FIRST or point.ts_init > LAST for point in found)


def test_with_no_window_every_query_is_passed_through_as_it_came() -> None:
    held = Asked([Point(stamp, stamp) for stamp in (FIRST - 1, FIRST, LAST, LAST + 1)])

    assert read(held, FIRST - 500, LAST + 500, window=None) == held.points
    assert held.spans == [(FIRST - 500, LAST + 500)]


def test_the_seal_opens_and_ends_at_the_market_s_midnights() -> None:
    """A daily bar is stamped at the midnight in New York that ends its session. The last one
    before the window is dated the window's first day and the window's last the day after it, on
    either side of a change of clocks, and a minute bar of each evening stays with its own day."""
    before = at(WINDOW[0])  # Monday 2023-10-23's daily bar: 04:00Z on the window's first date
    inside = at(WINDOW[1] + timedelta(days=1))  # the window's last Monday's: 05:00Z
    after = at(WINDOW[1] + timedelta(days=2))  # the first Tuesday's after it
    stamps = [
        at(WINDOW[0] - timedelta(days=1), "19:59"),
        before,
        before + MINUTE,
        inside - MINUTE,
        inside,
        inside + MINUTE,
        after,
    ]
    held = Asked([Point(stamp, stamp) for stamp in stamps])

    found = read(held, midnight_ns(date(2023, 10, 1)), midnight_ns(date(2023, 12, 1)))

    assert before == at(WINDOW[0], "04:00", UTC)
    assert inside == at(WINDOW[1] + timedelta(days=1), "05:00", UTC)
    assert [point.ts_init for point in found] == [stamps[0], before, inside + MINUTE, after]


def test_a_point_published_later_about_a_sealed_day_is_dropped() -> None:
    """A delayed series publishes a sealed day once the seal has ended; what is dated midnight
    UTC of the first day after, and what was public before the window opened, are kept."""
    later = LAST + 5 * 1440 * MINUTE
    after = WINDOW[1] + timedelta(days=1)
    leaks = [
        Point(later, midnight_ns(WINDOW[0])),  # the window's first day, dated by its day
        Point(later, at(WINDOW[0], "10:00")),
        Point(later, midnight_ns(WINDOW[1])),
        Point(later, at(WINDOW[1], "16:00")),
        Point(later, at(WINDOW[1], "19:30")),  # its evening, dated the next day in UTC
        Point(later, LAST),  # its daily bar, stamped at the midnight that ends it
        Point(LAST + 1, at(WINDOW[1], "16:00")),
    ]
    kept = [
        Point(FIRST - 1, FIRST - 1),  # the daily bar of the session before, dated the first day
        Point(later, midnight_ns(WINDOW[0]) - 1),
        Point(later, midnight_ns(after)),  # the first day after, dated by its day
        Point(later, LAST + 1),
        Point(later, later),
    ]
    held = Asked([*leaks, *kept])

    found = read(held, FIRST - 500, later + 1)

    assert found == kept


def test_a_sealed_catalog_answers_only_what_a_panel_asks() -> None:
    """The four methods of a panel's readers and no other, so a reader that asks for files, or
    for a backend session, fails here rather than reading behind the seal."""
    held = Asked(definitions=[instrument("AAA"), instrument("BBB")])
    sealed = SealedCatalog(held, NEW_YORK.key, WINDOW)

    assert [str(item.id) for item in sealed.instruments(["AAA.XNAS"])] == ["AAA.XNAS"]
    files = sealed.get_file_list_from_data_cls(Bar)
    assert files == ["Bar.parquet"] and sealed.filter_files(Bar, files, None, 0, 1) == files
    for name in ("backend_session", "bars", "custom_data", "path", "write_data"):
        with pytest.raises(AttributeError):
            getattr(sealed, name)
    with pytest.raises(TypeError, match="files"):
        sealed.query(Bar, identifiers=None, start=0, end=1, files=files)  # type: ignore[call-arg]
    assert held.spans == []


def action(
    announced: int, ex: date, *, kind: str = "split", event: int | None = None, of: str = "AAA"
) -> Any:
    """A four-for-one split of `of` on `ex`, public at `announced`."""
    return CorporateAction(
        ts_event=announced if event is None else event,
        ts_init=announced,
        instrument_id=InstrumentId.from_str(f"{of}.XNAS"),
        kind=kind,
        ratio=4.0,
        cash=0.0,
        currency="USD",
        ex_date_ns=at(ex),
    )


SPAN = (date(2022, 1, 3), date(2023, 12, 15))
"""A panel's research start and its origin."""


@pytest.mark.parametrize(
    ("announced", "ex", "of"),
    [
        (at(date(2023, 10, 25), "08:00"), date(2023, 11, 1), "AAA"),
        (at(date(2023, 10, 25), "08:00"), date(2023, 12, 4), "AAA"),
        (at(date(2023, 11, 20), "08:00"), date(2023, 11, 1), "AAA"),  # said after, of inside it
        (at(date(2023, 10, 25), "08:00"), date(2023, 9, 5), "AAA"),  # said inside it, of before it
        (at(date(2023, 10, 25), "08:00"), date(2023, 11, 1), "BBB"),  # a daily member alone
    ],
)
def test_a_split_on_file_since_the_seal_opened_must_be_scheduled(
    monkeypatch: pytest.MonkeyPatch, announced: int, ex: date, of: str
) -> None:
    """The panel checks the actions it reads and never sees the ones behind the seal, so a split
    among them that no schedule holds is refused here, of a member of the panel's instruments or
    of its daily series; scheduled, the catalog is handed over."""
    others = [instrument(name) for name in ("AAA", "BBB") if name != of]
    held = Asked([action(announced, ex, of=of)], definitions=[*others, instrument(of)])
    monkeypatch.setattr(seal, "open_catalog", lambda ws: held)
    ws: Any = None
    asked = spec(daily=("BBB.XNAS",))

    with pytest.raises(PreconditionError, match=f"{of}.XNAS: .* split effective {ex} .* none"):
        seal.sealed(ws, asked, WINDOW, SPAN, zone=NEW_YORK.key)
    assert held.spans == [(midnight_ns(WINDOW[0]), midnight_ns(date(2023, 12, 16)) - 1)]
    assert isinstance(seal.sealed(ws, asked, None, SPAN, zone=NEW_YORK.key), SealedCatalog)

    schedule = {"splits": [{"ex_date": ex.isoformat(), "ratio": 4.0}], "timezone": NEW_YORK.key}
    held.definitions = [*others, instrument(of, info=schedule)]
    sealed = seal.sealed(ws, asked, WINDOW, SPAN, zone=NEW_YORK.key)
    assert sealed.query(CorporateAction, identifiers=None, start=FIRST, end=LAST) == []


def test_an_action_that_moves_no_price_or_takes_effect_after_the_panel_is_nobody_s_to_schedule(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inside = at(date(2023, 10, 25), "08:00")
    held = Asked(
        [
            action(inside, date(2023, 11, 1), kind="dividend"),
            action(inside, date(2023, 12, 16)),
        ],
        definitions=[instrument("AAA")],
    )
    monkeypatch.setattr(seal, "open_catalog", lambda ws: held)
    ws: Any = None

    assert isinstance(seal.sealed(ws, spec(), WINDOW, SPAN, zone=NEW_YORK.key), SealedCatalog)
