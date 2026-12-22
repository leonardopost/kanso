"""The decision panel: what a forecaster may read, placed at the instant it became public.

Every point here is stated by hand at an instant a test names, on the US equity calendar over
Thanksgiving week 2024: Thursday 2024-11-28 is closed and Friday 2024-11-29 closes at 13:00.
Bars are stamped at their close, `ts_event` and `ts_init` alike unless a test publishes one late.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

from kanso.data import types
from kanso.data.closures import US_EQUITY
from kanso.data.loaders.points import bar_type, instrument_id, make_bar
from kanso.data.types import CorporateAction
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast import panel as panels
from kanso.forecast.panel import FiledUnder, Panel, build, months
from kanso.forecast.targets import NO_STAMP, compute, resolve
from kanso.nautilus import backtest
from kanso.schemas.forecast import ForecastSpec
from kanso.screen import sessions
from tests.forecast.panels import cut
from tests.nautilus.backtest.conftest import catalog as write_catalog
from tests.nautilus.backtest.conftest import instrument, perpetual
from tests.screen.conftest import TAPE_ID, tape, tape_type

NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60 * 10**9
DAY = 1440 * MINUTE
WINDOW = (date(2024, 11, 25), date(2024, 12, 3))
SESSIONS = [
    date(2024, 11, 21),
    date(2024, 11, 22),
    date(2024, 11, 25),
    date(2024, 11, 26),
    date(2024, 11, 27),
    date(2024, 11, 29),
    date(2024, 12, 2),
    date(2024, 12, 3),
]
"""The window's sessions and the two warmup sessions before it, Thanksgiving and the weekends
left out."""
EARLY = date(2024, 11, 29)
THANKSGIVING = date(2024, 11, 28)
FIXTURES = Path(__file__).parent / "fixtures"
CLOSED_DAYS = FIXTURES / "us_equity_closed_days.txt"
EARLY_CLOSES = (
    Path(__file__).parents[1] / "data" / "catalog" / "fixtures" / "us_equity_early_closes.txt"
)


def ny(day: date, clock: str) -> int:
    """`clock`, `HH:MM`, on `day` in New York, in nanoseconds."""
    moment = datetime.combine(day, time.fromisoformat(clock), tzinfo=NEW_YORK)
    return int(moment.timestamp()) * 10**9


def spec(
    *,
    instruments: Sequence[str] = ("AAA.XNAS",),
    extended: Sequence[str] = (),
    daily: Sequence[str] = (),
    signals: Sequence[str] = (),
    grid: str = "30m",
    lead: str = "30m",
    horizons: Sequence[int] = (1, 2),
) -> ForecastSpec:
    """A forecast of AAA's realised variance on the panel stated."""
    return ForecastSpec.model_validate(
        {
            "target": {
                "instrument": "AAA.XNAS",
                "quantity": "realised_variance",
                "params": {"grid": grid, "gap": True, "span": "day"},
            },
            "functional": "mean",
            "horizons": list(horizons),
            "decision": {"before_close": lead},
            "panel": {
                "grid": grid,
                "instruments": list(instruments),
                "extended": list(extended),
                "daily": list(daily),
                "signals": list(signals),
            },
        }
    )


def bar(
    symbol: str,
    opened: int,
    cents: int,
    *,
    resolution: str = "30m",
    volume: int = 100,
    size_precision: int = 0,
    late: int = 0,
) -> Any:
    """One bar of `symbol` opening at `opened`, its close stamped `resolution` later and
    published `late` nanoseconds after that."""
    step = int(resolution[:-1]) * {"m": MINUTE, "d": 1440 * MINUTE}[resolution[-1]]
    kind = bar_type(instrument_id(symbol, "XNAS"), resolution)
    ohlc = (cents, cents + 5, cents - 5, cents + 2)
    stamp = opened + step
    return make_bar(kind, ohlc, volume, 2, size_precision, stamp, stamp + late)


def day_bars(
    symbol: str,
    day: date,
    *,
    resolution: str = "30m",
    until: str | None = None,
    cents: int = 10_000,
    volume: int = 100,
    size_precision: int = 0,
) -> list[Any]:
    """`symbol`'s bars opening from 09:30 on `day` to its close, or to `until`."""
    step = int(resolution[:-1]) * MINUTE
    closing = US_EQUITY.close_at(day)
    assert closing is not None
    end = ny(day, until) if until else int(closing.timestamp()) * 10**9
    opened = ny(day, "09:30")
    found = []
    n = 0
    while opened < end:
        found.append(
            bar(
                symbol,
                opened,
                cents + 3 * n,
                resolution=resolution,
                volume=volume + n,
                size_precision=size_precision,
            )
        )
        opened += step
        n += 1
    return found


def week(symbol: str = "AAA", days: Iterable[date] = SESSIONS, **kwargs: Any) -> list[Any]:
    """`symbol`'s bars over every session of `days`, each session a dollar above the last."""
    found = []
    for n, day in enumerate(days):
        found += day_bars(symbol, day, cents=10_000 + 100 * n, **kwargs)
    return found


def outside_bars(symbol: str, day: date, cents: int = 9_000) -> list[Any]:
    """`symbol`'s 30m bars outside `day`'s session: the trade date's first, the one that ends at
    the open, the one that opens at the close and the one that ends with the trade date, 20:00."""
    closing = US_EQUITY.close_at(day)
    assert closing is not None
    clocks = ("04:00", "09:00", f"{closing:%H:%M}", "19:30")
    return [bar(symbol, ny(day, clock), cents + 7 * n) for n, clock in enumerate(clocks)]


def daily_bar(symbol: str, day: date, cents: int, late: int = 0) -> Any:
    """`symbol`'s 1-DAY bar of session `day`, stamped at the New York midnight after it."""
    return bar(
        symbol,
        ny(day + timedelta(days=1), "00:00") - 1440 * MINUTE,
        cents,
        resolution="1d",
        late=late,
    )


def store(root: Path, points: Sequence[Any], definitions: Sequence[Any] = ()) -> Any:
    """A catalog holding these points and these definitions, AAA's and BBB's by default."""
    held = list(definitions) or [instrument("AAA"), instrument("BBB")]
    return ParquetDataCatalog(str(write_catalog(root, points, held)))


def made(catalog: Any, forecast: ForecastSpec | None = None, **kwargs: Any) -> Panel:
    """The panel of `forecast` over the window and two warmup sessions, at 30m bars."""
    options: dict[str, Any] = {"resolution": "30m", "warmup": 2, **kwargs}
    window = options.pop("window", WINDOW)
    return build(catalog, forecast or spec(), window, **options)


def same(one: Panel, other: Panel) -> None:
    """Two panels hold the same bytes, array by array, and so the same sha."""
    assert one.days == other.days and one.missing.tobytes() == other.missing.tobytes()
    for name, placed in one.bars.items():
        assert placed.ohlcv.tobytes() == other.bars[name].ohlcv.tobytes()
        assert placed.stamps.tobytes() == other.bars[name].stamps.tobytes()
        outside, theirs = placed.extended, other.bars[name].extended
        assert (outside is None) == (theirs is None)
        if outside is not None and theirs is not None:
            assert outside.ohlcv.tobytes() == theirs.ohlcv.tobytes()
            assert outside.stamps.tobytes() == theirs.stamps.tobytes()
            assert outside.ends.tobytes() == theirs.ends.tobytes()
    for name, kept in one.daily.items():
        assert kept.ohlcv.tobytes() == other.daily[name].ohlcv.tobytes()
        assert (kept.stamps.tolist(), kept.seen.tolist()) == (
            other.daily[name].stamps.tolist(),
            other.daily[name].seen.tolist(),
        )
    for key, read in one.signals.items():
        assert read.values.tobytes() == other.signals[key].values.tobytes()
        assert read.stamps.tobytes() == other.signals[key].stamps.tobytes()
    assert one.sha == other.sha


def blocks(path: Path) -> dict[str, list[dict[str, str]]]:
    """A record's blocks by name, each its CSV rows; a block opens on a line that is its name in
    brackets, which no comment line is."""
    found: dict[str, list[dict[str, str]]] = {}
    for chunk in path.read_text(encoding="utf-8").split("\n[")[1:]:
        name, body = chunk.split("]\n", 1)
        found[name] = list(csv.DictReader(io.StringIO(body.strip() + "\n")))
    return found


@pytest.fixture(scope="module")
def tape_cls(tmp_path_factory: pytest.TempPathFactory) -> type:
    return tape_type(tmp_path_factory.mktemp("tape") / "kanso_ext")


# --- sessions and decision instants ------------------------------------------------------


def test_decisions_are_the_calendar_s_close_less_the_lead_an_early_close_s_among_them(
    tmp_path: Path,
) -> None:
    found = made(store(tmp_path, week()))
    bars = found.bars["AAA.XNAS"]

    # The warmup is the two days the calendar opens before the window, the weekend skipped;
    # Thanksgiving is no session.
    assert list(found.days) == SESSIONS and found.warmup == 2
    assert bars.opens.tolist() == [ny(day, "09:30") for day in SESSIONS]
    closes = [ny(day, "13:00" if day == EARLY else "16:00") for day in SESSIONS]
    assert bars.closes.tolist() == closes
    assert bars.decisions.tolist() == [close - 30 * MINUTE for close in closes]
    # A full day holds thirteen slots of 30m and the early close seven, the rest empty.
    assert bars.ohlcv.shape == (8, 13, 5)
    assert (bars.stamps != NO_STAMP).sum(axis=1).tolist() == [13, 13, 13, 13, 13, 7, 13, 13]
    assert not found.missing.any() and found.missing_days == ()
    assert found.span == (ny(SESSIONS[0], "00:00") - 5 * 60 * MINUTE, ny(WINDOW[1], "19:00"))


def test_a_decision_follows_the_new_york_clock_across_a_change_of_daylight_saving(
    tmp_path: Path,
) -> None:
    days = [date(2024, 11, 1), date(2024, 11, 4)]
    found = made(store(tmp_path, week(days=days)), window=(days[0], days[1]), warmup=0)

    # 15:30 in New York is 19:30 UTC under daylight saving and 20:30 after it ends.
    utc = ZoneInfo("UTC")
    assert found.bars["AAA.XNAS"].decisions.tolist() == [
        int(datetime(2024, 11, 1, 19, 30, tzinfo=utc).timestamp()) * 10**9,
        int(datetime(2024, 11, 4, 20, 30, tzinfo=utc).timestamp()) * 10**9,
    ]


def test_each_session_names_the_calendar_s_next_sessions_those_after_the_window_too(
    tmp_path: Path,
) -> None:
    found = made(store(tmp_path, week()))

    # Two horizons: each session names the next two the calendar opens, Thanksgiving and the
    # weekends skipped, the early close at 13:00, and the window's last two name the sessions
    # after it, which no read reached.
    later = [*SESSIONS, date(2024, 12, 4), date(2024, 12, 5)]
    wanted = [
        [
            (day.toordinal(), ny(day, "09:30"), ny(day, "13:00" if day == EARLY else "16:00"))
            for day in later[t + 1 : t + 3]
        ]
        for t in range(len(SESSIONS))
    ]
    assert found.schedule.dtype == np.int64
    assert found.schedule.tolist() == [[list(each) for each in row] for row in wanted]
    assert found.grid == "30m"


def test_a_window_whose_last_session_names_one_past_the_calendar_s_span_is_refused(
    tmp_path: Path,
) -> None:
    # 2027-09-06 is Labor Day, the last day the calendar holds closes for: the window's last
    # session, Friday 2027-09-03, names two sessions after it, and the calendar can time none.
    # The remedy names the last session that can name two, Wednesday 2027-09-01, and Thursday
    # cannot: it names Friday and then a session past the span.
    with pytest.raises(PreconditionError, match="only to 2027-09-06, 0 session") as refused:
        made(store(tmp_path, []), window=(date(2027, 8, 30), date(2027, 9, 3)), warmup=0)
    assert refused.value.remedy == "end the window on 2027-09-01 or earlier"
    named = panels._schedule(US_EQUITY, [date(2027, 8, 31), date(2027, 9, 1)], 2)
    assert [date.fromordinal(each) for each in named[-1, :, 0]] == [
        date(2027, 9, 2),
        date(2027, 9, 3),
    ]
    with pytest.raises(PreconditionError, match="only to 2027-09-06, 1 session") as later:
        panels._schedule(US_EQUITY, [date(2027, 9, 1), date(2027, 9, 2)], 2)
    assert later.value.remedy == refused.value.remedy


ORDERED = [
    *(date(2018, 11, day) for day in (26, 27, 28, 29, 30)),
    *(date(2018, 12, day) for day in (3, 4, 6, 7)),
]
"""The two weeks about 2018-12-05, which the exchanges closed by an order of 2018-12-01."""


def test_a_session_closed_by_order_is_named_ahead_as_the_calendar_published_it(
    tmp_path: Path,
) -> None:
    """Every session before 2018-12-05 names it a full session, as the calendar published in
    advance did: a schedule that skipped it would tell the origin of 2018-11-28 what no one knew
    until 2018-12-01. The panel's sessions are what happened, and leave it out."""
    points = week(days=ORDERED)
    found = made(
        store(tmp_path, points),
        spec(horizons=[1, 2, 3, 4, 5]),
        window=(ORDERED[0], ORDERED[-1]),
        warmup=0,
    )
    named = {
        day: [date.fromordinal(each) for each in row[:, 0]]
        for day, row in zip(found.days, found.schedule, strict=True)
    }
    funeral = date(2018, 12, 5)
    hours = found.schedule[ORDERED.index(date(2018, 12, 4)), 0, 1:].tolist()

    assert list(found.days) == ORDERED
    assert named[date(2018, 11, 28)] == [
        date(2018, 11, 29),
        date(2018, 11, 30),
        date(2018, 12, 3),
        date(2018, 12, 4),
        funeral,
    ]
    assert named[date(2018, 12, 4)] == [
        funeral,
        date(2018, 12, 6),
        date(2018, 12, 7),
        date(2018, 12, 10),
        date(2018, 12, 11),
    ]
    assert funeral not in named[date(2018, 12, 6)]
    assert hours == [ny(funeral, "09:30"), ny(funeral, "16:00")]
    # A session names what it names whatever the window holds after it.
    shorter = made(
        store(tmp_path / "shorter", points),
        spec(horizons=[1, 2, 3, 4, 5]),
        window=(ORDERED[0], date(2018, 11, 30)),
        warmup=0,
    )
    assert shorter.schedule.tolist() == found.schedule[:5].tolist()


def test_an_early_close_by_order_is_named_ahead_as_a_full_day(tmp_path: Path) -> None:
    """2003-12-26 closed at 13:00 by the exchanges' own decision, which no rule names: the
    session before it names it closing at 16:00, and its own row closes at 13:00."""
    days = [date(2003, 12, 23), date(2003, 12, 24), date(2003, 12, 26), date(2003, 12, 29)]
    found = made(store(tmp_path, week(days=days)), window=(days[0], days[-1]), warmup=0)
    friday = days[2]

    assert found.schedule[1, 0].tolist() == [
        friday.toordinal(),
        ny(friday, "09:30"),
        ny(friday, "16:00"),
    ]
    assert found.bars["AAA.XNAS"].closes[2] == ny(friday, "13:00")


def test_a_target_price_at_or_below_zero_is_refused_naming_the_day(tmp_path: Path) -> None:
    """The target's prices are read by their log, so a bar of the target at zero is refused;
    another instrument's is read as it is."""
    day = date(2024, 11, 26)
    others = [one for one in SESSIONS if one != day]
    # A bar of five cents states a low of nothing.
    zero = day_bars("BBB", day, cents=5)
    both = spec(instruments=["AAA.XNAS", "BBB.XNAS"])
    found = made(store(tmp_path / "other", [*week(), *week("BBB", others), *zero]), both)
    assert np.nanmin(found.bars["BBB.XNAS"].ohlcv[..., :4]) == 0

    points = [*week(days=others), *day_bars("AAA", day, cents=5)]
    with pytest.raises(
        PreconditionError, match="AAA.XNAS: a bar of 2024-11-26 states a price at or below zero"
    ) as refused:
        made(store(tmp_path / "target", points))
    assert refused.value.remedy == (
        "reload AAA.XNAS's bars over 2024-11-26 from their source with `kanso data load "
        "--loader ID --spec FILE --supersedes DATASET`, then `kanso data snapshot`; if the source "
        "stands by it, forecast another instrument"
    )


def test_a_bar_published_after_the_decision_is_in_no_slot_up_to_it(tmp_path: Path) -> None:
    day = date(2024, 11, 26)
    decision = ny(day, "15:30")
    # The bar of 15:00 to 15:30 closes at the decision and is published a minute after it.
    points = [
        bar("AAA", ny(day, "15:00"), 20_000, late=MINUTE) if point.ts_init == decision else point
        for point in week()
    ]
    found = made(store(tmp_path, points))
    bars = found.bars["AAA.XNAS"]
    s = SESSIONS.index(day)

    assert bars.decisions[s] == decision
    # Its slot is the one after the decision, which it opens; the slot ending at the decision
    # holds nothing, and a forecaster cut at the decision is handed nothing stamped after it.
    assert bars.stamps[s, 11] == NO_STAMP
    assert bars.stamps[s, 12] == ny(day, "16:00")
    assert bars.ohlcv[s, 12, 0] == 200.0
    held = cut(bars, decision)
    assert held.stamps[s].max() < decision and not np.any(held.ohlcv[s] == 200.0)
    assert not np.any(held.ohlcv[s, :, 1] == 200.05)
    target = resolve(spec())
    whole = compute(target, bars).partial
    assert whole is not None and np.isfinite(whole[s])
    partial = compute(target, held).partial
    assert partial is not None and partial[s] == whole[s]


def test_another_instrument_is_read_on_the_target_s_slots_by_its_own_ts_init(
    tmp_path: Path,
) -> None:
    day = date(2024, 11, 26)
    others = [
        bar("BBB", ny(day, "09:45"), 5_000),  # stamped 10:15, inside the slot ending 10:30
        bar("BBB", ny(THANKSGIVING, "10:00"), 5_100),  # the target's closed day: no slot
        bar("BBB", ny(day, "16:00"), 5_200),  # after the close
    ]
    found = made(store(tmp_path, [*week(), *others]), spec(instruments=["AAA.XNAS", "BBB.XNAS"]))
    other = found.bars["BBB.XNAS"]
    s = SESSIONS.index(day)

    assert list(found.bars) == ["AAA.XNAS", "BBB.XNAS"]
    assert (other.stamps != NO_STAMP).sum() == 1
    assert other.stamps[s, 1] == ny(day, "10:15")
    assert other.ohlcv[s, 1].tolist() == [50.0, 50.05, 49.95, 50.02, 100.0]
    assert other.decisions.tobytes() == found.bars["AAA.XNAS"].decisions.tobytes()


def test_a_slot_s_bars_fold_to_its_first_open_its_extremes_its_last_close_and_its_volume(
    tmp_path: Path,
) -> None:
    day = date(2024, 11, 26)
    points = week(resolution="5m")
    found = made(
        store(tmp_path, points),
        window=(date(2024, 11, 25), day),
        resolution="5m",
        reads=lambda span: [span],
    )
    s = SESSIONS.index(day)
    slot = found.bars["AAA.XNAS"].ohlcv[s, 0]
    opened = [p for p in points if ny(day, "09:30") < p.ts_init <= ny(day, "10:00")]

    assert len(opened) == 6
    assert slot.tolist() == [
        float(opened[0].open),
        max(float(p.high) for p in opened),
        min(float(p.low) for p in opened),
        float(opened[-1].close),
        float(sum(float(p.volume) for p in opened)),
    ]
    assert not found.missing.any()


# --- the calendar against the stream ---------------------------------------------------


@pytest.mark.parametrize(
    ("day", "clock"),
    [(THANKSGIVING, "10:00"), (THANKSGIVING, "15:30"), (date(2024, 11, 30), "12:00")],
)
def test_a_bar_opening_inside_a_closed_day_s_hours_is_refused_naming_the_day(
    tmp_path: Path, day: date, clock: str
) -> None:
    catalog = store(tmp_path, [*week(), bar("AAA", ny(day, clock), 10_000)])

    with pytest.raises(PreconditionError, match=f"inside the regular hours of {day}, a day the "):
        made(catalog)


def test_overnight_trading_on_a_closed_day_is_read_and_placed_nowhere(tmp_path: Path) -> None:
    # As SPY printed on Sunday 2026-12-06, from 21:00 to 23:59 New York (the closed-day record);
    # and before 09:30 on Thanksgiving, which opened inside no regular hours.
    sunday = date(2024, 12, 1)
    overnight = [bar("AAA", ny(sunday, f"{hour}:00"), 10_000) for hour in (21, 22, 23)]
    overnight.append(bar("AAA", ny(THANKSGIVING, "08:30"), 10_000))
    plain = made(store(tmp_path / "plain", week()))

    found = made(store(tmp_path / "overnight", [*week(), *overnight]))

    same(found, plain)


# --- bars outside the sessions ---------------------------------------------------------


def all_hours(**kwargs: Any) -> ForecastSpec:
    """A forecast of AAA's range over whole trade dates, its bars outside the sessions kept."""
    stated = spec(extended=["AAA.XNAS"], **kwargs).model_dump(mode="json")
    stated["target"] |= {"quantity": "range", "params": {"hours": "all"}}
    return ForecastSpec.model_validate(stated)


def test_the_bars_outside_the_sessions_are_kept_as_they_printed(tmp_path: Path) -> None:
    """Every bar no session holds, in `ts_init` order: the pre-market's, the one that ends at the
    open, the evening's from each close, an early close's from 13:00, and a closed day's. A
    regular bar published after the close is one, and a pre-market bar published in the session
    is the slot's its `ts_init` falls in. The panel's first trade date begins at 20:00 New York
    on the evening before, and its last ends as the reads do, its last bar public after them."""
    eve = date(2024, 11, 20)
    before = [bar("AAA", ny(eve, clock), 8_000) for clock in ("18:30", "19:00", "19:30")]
    night = [bar("AAA", ny(eve, "21:00"), 8_100)]
    holiday = [bar("AAA", ny(THANKSGIVING, "17:00"), 8_200)]
    late = bar("AAA", ny(date(2024, 11, 26), "15:30"), 8_300, late=5 * MINUTE)
    slotted = bar("AAA", ny(date(2024, 11, 27), "09:00"), 12_000, late=5 * MINUTE)
    kept = [each for day in SESSIONS for each in outside_bars("AAA", day)]
    regular = [each for each in week() if each.ts_event != late.ts_event]
    kept = [each for each in kept if each.ts_event != slotted.ts_event]
    points = [*regular, *before, *night, *holiday, late, slotted, *kept]

    found = made(store(tmp_path, points), spec(extended=["AAA.XNAS"]))
    plain = made(store(tmp_path / "plain", [*regular, late, slotted]))

    outside = found.bars["AAA.XNAS"].extended
    assert outside is not None and plain.bars["AAA.XNAS"].extended is None
    expected = sorted([*night, *holiday, late, *kept[:-1]], key=lambda each: each.ts_init)
    assert outside.stamps.tolist() == [each.ts_init for each in expected]
    assert outside.ohlcv.tolist() == [
        [float(each.open), float(each.high), float(each.low), float(each.close), 100.0]
        for each in expected
    ]
    assert outside.ends.tolist() == [ny(day, "20:00") for day in SESSIONS]
    assert kept[-1].ts_init == ny(SESSIONS[-1], "20:00") > found.span[1]
    early = SESSIONS.index(EARLY)
    assert (
        ny(EARLY, "13:30") in outside.stamps[outside.stamps > found.bars["AAA.XNAS"].closes[early]]
    )
    # The sessions are what they are without the key: the slotted bar in the first slot it fell in.
    assert found.bars["AAA.XNAS"].ohlcv.tobytes() == plain.bars["AAA.XNAS"].ohlcv.tobytes()
    assert found.bars["AAA.XNAS"].stamps.tobytes() == plain.bars["AAA.XNAS"].stamps.tobytes()
    assert found.bars["AAA.XNAS"].ohlcv[SESSIONS.index(date(2024, 11, 27)), 0, 1] == 120.05
    assert found.missing.tolist() == plain.missing.tolist() and not found.clipped.any()


def test_a_panel_whose_first_session_follows_a_closed_day_keeps_all_its_reads_hold(
    tmp_path: Path,
) -> None:
    # The session after Thanksgiving is the panel's first, and the evening before it, a closed
    # day's, is its own trade date's from the first instant read, 19:00 New York.
    evening = bar("AAA", ny(THANKSGIVING, "19:00"), 9_000)
    points = [*week(), evening]

    found = made(
        store(tmp_path, points), spec(extended=["AAA.XNAS"]), window=(EARLY, WINDOW[1]), warmup=0
    )

    outside = found.bars["AAA.XNAS"].extended
    assert outside is not None and outside.stamps.tolist() == [evening.ts_init]


def test_a_bar_outside_the_sessions_is_stated_in_the_panel_s_shares(tmp_path: Path) -> None:
    """By the instant it printed, as a session's bars are: the evening before a split's date is
    in the old count, and its first pre-market bar in the new."""
    before = bar("AAA", ny(date(2024, 11, 29), "17:00"), 10_000, volume=100)
    after = bar("AAA", ny(SPLIT, "04:00"), 2_500, volume=400)

    found = made(
        store(tmp_path, [*split_points(), before, after], split_definitions()),
        spec(extended=["AAA.XNAS"]),
    )

    outside = found.bars["AAA.XNAS"].extended
    assert outside is not None
    assert outside.ohlcv[:, [0, 4]].tolist() == [[100.0, 100.0], [100.0, 100.0]]


def gappy(gone: Sequence[tuple[date, str]], days: Sequence[date] = SESSIONS) -> list[Any]:
    """AAA's sessions and its bars outside them, without the ones opening where `gone` says."""
    lost = {ny(day, clock) + 30 * MINUTE for day, clock in gone}
    return [
        *week(days=days),
        *(b for day in days for b in outside_bars("AAA", day) if b.ts_event not in lost),
    ]


@pytest.mark.parametrize(
    ("gone", "clipped"),
    [
        ([], []),
        # One bar of a stretch is enough: the market traded in it.
        ([(date(2024, 11, 26), "04:00"), (date(2024, 11, 26), "16:00")], []),
        ([(date(2024, 11, 26), "04:00"), (date(2024, 11, 26), "09:00")], [date(2024, 11, 26)]),
        ([(date(2024, 11, 26), "16:00"), (date(2024, 11, 26), "19:30")], [date(2024, 11, 26)]),
        ([(EARLY, "13:00"), (EARLY, "19:30")], [EARLY]),
        # The reads end inside the last session's evening, so nothing is said of it.
        ([(date(2024, 12, 3), "16:00"), (date(2024, 12, 3), "19:30")], []),
        ([(date(2024, 12, 3), "04:00"), (date(2024, 12, 3), "09:00")], [date(2024, 12, 3)]),
    ],
)
def test_a_trade_date_with_a_stretch_the_store_holds_no_bar_of_is_missing_for_all_hours_alone(
    tmp_path: Path, gone: list[tuple[date, str]], clipped: list[date]
) -> None:
    catalog = store(tmp_path, gappy(gone))

    found = made(catalog, all_hours())
    regular = made(catalog, spec(extended=["AAA.XNAS"]))

    assert list(found.missing_days) == clipped
    assert [day for day, cut in zip(SESSIONS, found.clipped, strict=True) if cut] == clipped
    assert not regular.missing.any() and not regular.clipped.any()
    bars = found.bars["AAA.XNAS"]
    assert np.all(np.any(bars.stamps != NO_STAMP, axis=1)), "a clipped session keeps its bars"


def test_a_trade_date_from_the_first_night_on_holds_the_night_before_it(tmp_path: Path) -> None:
    """2026-12-07 is the first session a night opens for, on the Sunday evening before it: a
    store without that night's bars holds part of the trade date, and Friday's needs none."""
    days = [date(2026, 12, 3), date(2026, 12, 4), date(2026, 12, 7), date(2026, 12, 8)]
    window = (days[1], days[-1])
    nights = {day: bar("AAA", ny(day - timedelta(days=1), "21:00"), 9_100) for day in days[2:]}
    for held, clipped in (
        ([], days[2:]),
        ([days[2]], [days[3]]),
        ([days[2], days[3]], []),
    ):
        root = tmp_path / str(len(held))
        catalog = store(root, [*gappy([], days), *(nights[day] for day in held)])

        found = made(catalog, all_hours(), window=window, warmup=1)

        assert list(found.missing_days) == clipped
        outcomes = compute(resolve(all_hours()), found.bars["AAA.XNAS"])
        # The night's low is its session's, where the store holds it.
        assert outcomes.stamps[1, 0] == ny(days[2], "20:00")


def test_a_clipped_session_with_no_regular_bar_is_missing_and_not_clipped(tmp_path: Path) -> None:
    gone = date(2024, 11, 26)
    days = [day for day in SESSIONS if day != gone]

    found = made(store(tmp_path, gappy([], days)), all_hours())

    assert found.missing_days == (gone,) and not found.clipped.any()


def test_an_instrument_named_outside_the_sessions_that_holds_no_such_bar_is_refused(
    tmp_path: Path,
) -> None:
    both = spec(instruments=["AAA.XNAS", "BBB.XNAS"], extended=["AAA.XNAS", "BBB.XNAS"])
    points = [*week(), *week("BBB"), *outside_bars("AAA", SESSIONS[2])]

    with pytest.raises(
        PreconditionError,
        match="BBB.XNAS: forecast.panel.extended names it, and the store holds no bar of it "
        "outside regular hours from 2024-11-21 to 2024-12-03",
    ) as refused:
        made(store(tmp_path, points), both)
    assert "load BBB.XNAS's bars of the whole day" in str(refused.value.remedy)


@pytest.mark.parametrize(
    ("clock", "of"), [("19:30", "2024-11-26"), ("21:00", "2024-11-27"), ("04:00", "2024-11-26")]
)
def test_a_target_price_at_or_below_zero_outside_the_sessions_is_refused_by_its_trade_date(
    tmp_path: Path, clock: str, of: str
) -> None:
    zero = bar("AAA", ny(date(2024, 11, 26), clock), 5)

    with pytest.raises(PreconditionError, match=f"AAA.XNAS: a bar of {of} states a price at or"):
        made(store(tmp_path, [*week(), zero]), spec(extended=["AAA.XNAS"]))


def test_a_market_without_hours_outside_its_session_keeps_no_bar_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flat = replace(US_EQUITY, extended=None)
    monkeypatch.setattr(panels, "calendar_of", lambda definition: flat)
    catalog = store(tmp_path, gappy([]))

    assert made(catalog).days == tuple(SESSIONS)
    with pytest.raises(
        ValidationError, match="holds no hours outside the regular session for AAA.XNAS's market"
    ):
        made(catalog, spec(extended=["AAA.XNAS"]))


def test_a_panel_that_names_nothing_outside_the_sessions_keeps_its_address(tmp_path: Path) -> None:
    """The addresses are those kanso at 69ff270b struck of the same stores, before the key: a
    reference and a card are found by them. Naming an instrument there is another panel, and one
    price of a bar it keeps another again."""
    plain = store(tmp_path / "plain", gappy([]))
    assert made(plain).sha == "41e2a917299186e9dbd4b4d65296e097883ec3f6e3b56c75eeb1bab8a103cf1f"
    dailies = [daily_bar("BBB", day, 5_000) for day in SESSIONS]
    both = store(tmp_path / "both", [*week(), *week("BBB"), *dailies], split_definitions())
    assert (
        made(both, spec(instruments=["AAA.XNAS", "BBB.XNAS"], daily=["BBB.XNAS"])).sha
        == "a836f28f42ae24dd3dd0fc7b92d61386fb4f6cf9c03baaa71d3119a3826156b4"
    )
    stated = made(plain, spec(extended=["AAA.XNAS"]))
    points = gappy([(EARLY, "19:30")])
    moved = made(
        store(tmp_path / "moved", [*points, bar("AAA", ny(EARLY, "19:30"), 9_999)]),
        spec(extended=["AAA.XNAS"]),
    )
    assert len({made(plain).sha, stated.sha, moved.sha}) == 3
    held, other = stated.bars["AAA.XNAS"].extended, moved.bars["AAA.XNAS"].extended
    assert held is not None and other is not None
    assert held.stamps.tolist() == other.stamps.tolist()


def test_an_early_close_whose_afternoon_carries_a_tenth_of_the_volume_is_refused(
    tmp_path: Path,
) -> None:
    # The early close's seven bars carry 721 and one opening at 15:00 carries 100: 100 / 821.
    points = [*week(), bar("AAA", ny(EARLY, "15:00"), 10_000)]

    with pytest.raises(PreconditionError, match=f"on {EARLY}, which the calendar closes early"):
        made(store(tmp_path, points))


def test_an_early_close_s_afternoon_just_under_the_cut_is_read(tmp_path: Path) -> None:
    # 80 / 801 is just under a tenth.
    points = [*week(), bar("AAA", ny(EARLY, "15:00"), 10_000, volume=80)]

    found = made(store(tmp_path, points))

    assert (found.bars["AAA.XNAS"].stamps[SESSIONS.index(EARLY)] != NO_STAMP).sum() == 7


def test_the_trading_after_an_early_close_below_the_cut_is_read_and_left_out_of_its_session(
    tmp_path: Path,
) -> None:
    # As SPY's 2026-11-27: the trading from 13:15 holds under a tenth of the volume, 60 / 781.
    afternoon = [
        bar("AAA", ny(EARLY, clock), 10_000, volume=20)
        for clock in ("13:00", "13:30", "14:00", "15:30")
    ]
    plain = made(store(tmp_path / "plain", week()))

    found = made(store(tmp_path / "after", [*week(), *afternoon]))

    same(found, plain)


@pytest.mark.parametrize(
    "until",
    [
        "13:30",  # its bars end at 13:00, the bar opening 13:00 in the quarter hour left out
        "11:00",  # halted at 11:00 and not lifted that day, or an afternoon a thin name idled
    ],
)
def test_a_full_day_whose_stream_ends_as_an_early_close_does_is_missing_and_keeps_its_bars(
    tmp_path: Path, until: str
) -> None:
    day = date(2024, 11, 26)
    days = [other for other in SESSIONS if other != day]
    points = [*week(days=days), *day_bars("AAA", day, until=until)]

    found = made(store(tmp_path, points))
    bars = found.bars["AAA.XNAS"]
    s = SESSIONS.index(day)

    # Bars absent are no contradiction to refuse: the session is listed, as one with no bar is,
    # and holds the bars it has, which the forecaster may read; nothing is imputed after them.
    assert found.missing_days == (day,)
    held = bars.stamps[s] != NO_STAMP
    slots = (ny(day, until) - ny(day, "09:30")) // (30 * MINUTE)
    assert held.tolist() == [k < slots for k in range(13)]
    assert np.all(np.isnan(bars.ohlcv[s, slots:]))


def test_a_full_day_with_one_bar_in_its_afternoon_is_read(tmp_path: Path) -> None:
    day = date(2024, 11, 26)
    days = [other for other in SESSIONS if other != day]
    points = [
        *week(days=days),
        *day_bars("AAA", day, until="13:00"),
        bar("AAA", ny(day, "15:30"), 10_000),
    ]

    found = made(store(tmp_path, points))

    assert (found.bars["AAA.XNAS"].stamps[SESSIONS.index(day)] != NO_STAMP).sum() == 8


def test_a_calendar_that_holds_no_early_close_reads_no_full_day_s_afternoon(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flat = replace(US_EQUITY, early_closes={})
    monkeypatch.setattr(panels, "calendar_of", lambda definition: flat)

    found = made(store(tmp_path, week()))

    # The Friday is a full day on this calendar, and its bars ending at 13:00 are read as such.
    s = SESSIONS.index(EARLY)
    assert found.bars["AAA.XNAS"].closes[s] == ny(EARLY, "16:00")
    assert (found.bars["AAA.XNAS"].stamps[s] != NO_STAMP).sum() == 7
    assert not found.missing.any()


def test_the_closed_day_record_holds_no_bar_inside_a_closed_day_s_regular_hours() -> None:
    """The closed-day rule reads a closed day's regular hours and not its date, on a reading of
    every 1m series the early-close record holds: the closed days of each span are the ones the
    calendar holds, none carried a bar opening 09:30 to 15:59, and the bars outside those hours
    are the overnight rows, each on a closed day."""
    record = blocks(CLOSED_DAYS)
    overnight = record["overnight"]
    for row in record["series"]:
        first, last = date.fromisoformat(row["first"]), date.fromisoformat(row["last"])
        span = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        printed = [
            other
            for other in overnight
            if other["series"] == row["series"]
            and first <= date.fromisoformat(other["date"]) <= last
        ]
        assert int(row["closed_days"]) == sum(US_EQUITY.closed(day) for day in span)
        assert int(row["bars_0930_1600"]) == 0
        assert int(row["bars_other"]) == sum(int(other["bars"]) for other in printed)
    for other in overnight:
        assert US_EQUITY.closed(date.fromisoformat(other["date"]))
        assert "16:00" <= other["first_bar"] <= other["last_bar"] <= "23:59"
    assert len(record["series"]) == 5 and len(overnight) == 1


def test_the_panel_reads_an_early_close_by_the_early_close_record_s_own_cut() -> None:
    """The panel's afternoon starts where the record's does and its cut is the record's: every
    span's early closes fall under it, every liquid series' full days at or above it, and every
    full day of every span held a bar opening from 13:15, so none is read as missing."""
    record = blocks(EARLY_CLOSES)
    afternoon = (datetime.combine(EARLY, time(13)) + panels.LATE_FROM).strftime("%H:%M")

    assert afternoon == "13:15" and "volume_1315_1600" in record["measured"][0]
    for span in record["spans"]:
        assert float(span["early_late_share_max"]) < panels.LATE_SHARE
        assert span["full_last_bar_min"] > afternoon
        if span["rule"] == "late_share":
            assert float(span["full_late_share_min"]) >= panels.LATE_SHARE
        else:
            assert (
                span["series"] == "IGW" and float(span["full_late_share_min"]) < panels.LATE_SHARE
            )


# --- missing sessions ------------------------------------------------------------------


def test_a_session_the_catalog_leaves_without_a_regular_bar_is_listed_and_imputes_nothing(
    tmp_path: Path,
) -> None:
    gone = date(2024, 12, 2)
    days = [day for day in SESSIONS if day != gone]
    # Only a pre-market bar that day: no regular bar, so the session is missing, not refused.
    points = [*week(days=days), bar("AAA", ny(gone, "08:00"), 10_000)]

    found = made(store(tmp_path, points))
    bars = found.bars["AAA.XNAS"]
    s = SESSIONS.index(gone)

    assert found.missing_days == (gone,)
    assert found.missing.tolist() == [day == gone for day in SESSIONS]
    assert np.all(bars.stamps[s] == NO_STAMP) and np.all(np.isnan(bars.ohlcv[s]))
    outcomes = compute(resolve(spec()), bars)
    # Every outcome that reads the missing session is undefined: h = 1 from the session before
    # it, h = 2 from the one before that, and the session's own partial.
    assert np.isnan(outcomes.y[s - 1, 0]) and np.isnan(outcomes.y[s - 2, 1])
    assert outcomes.partial is not None and np.isnan(outcomes.partial[s])
    assert np.isfinite(outcomes.y[s - 3, 0])


# --- the share basis -------------------------------------------------------------------


SPLIT = date(2024, 12, 2)
"""A four-for-one split, effective from the first instant of 2024-12-02 in New York."""


def split_definitions(ex: date = SPLIT, *, both: bool = False) -> list[Any]:
    """AAA's definition scheduling a four-for-one split on `ex`, and BBB's, scheduling the same
    split where `both` says so and none otherwise."""
    schedule = {"splits": [{"ex_date": ex.isoformat(), "ratio": 4.0}], "timezone": NEW_YORK.key}
    return [instrument("AAA", info=schedule), instrument("BBB", info=schedule if both else None)]


def split_points(ex: date = SPLIT) -> list[Any]:
    """AAA at a hundred dollars before a split on `ex` and at a quarter of that after it, its
    daily bars beside, each stamped at the New York midnight after its session."""
    before = [day for day in SESSIONS if day < ex]
    after = [day for day in SESSIONS if day >= ex]
    found = week(days=before, size_precision=0)
    found += [p for day in after for p in day_bars("AAA", day, cents=2_500, volume=400)]
    found += [daily_bar("AAA", day, 10_000 if day < ex else 2_500) for day in SESSIONS]
    return found


def split_action(symbol: str, ex: date = SPLIT) -> CorporateAction:
    """A four-for-one split of `symbol` on `ex`, announced a week before it."""
    effective = ny(ex, "00:00")
    return CorporateAction(
        instrument_id=InstrumentId.from_str(f"{symbol}.XNAS"),
        kind="split",
        ratio=4.0,
        cash=0.0,
        currency="USD",
        ex_date_ns=effective,
        ts_event=effective - 7 * DAY,
        ts_init=effective - 7 * DAY,
    )


def test_a_split_inside_a_later_window_leaves_every_earlier_row_byte_for_byte(
    tmp_path: Path,
) -> None:
    catalog = store(tmp_path, split_points(), split_definitions())
    forecast = spec(daily=["AAA.XNAS"])
    research = (WINDOW[0], date(2024, 11, 27))

    card = made(catalog, forecast, window=research)
    certification = made(catalog, forecast)

    rows = len(card.days)
    assert list(certification.days[:rows]) == list(card.days)
    early, late = card.bars["AAA.XNAS"], certification.bars["AAA.XNAS"]
    assert late.ohlcv[:rows].tobytes() == early.ohlcv[:rows].tobytes()
    assert late.stamps[:rows].tobytes() == early.stamps[:rows].tobytes()
    seen = int(card.daily["AAA.XNAS"].seen[-1])
    assert (
        certification.daily["AAA.XNAS"].ohlcv[:seen].tobytes()
        == card.daily["AAA.XNAS"].ohlcv[:seen].tobytes()
    )
    assert (
        card.daily["AAA.XNAS"].seen.tolist() == certification.daily["AAA.XNAS"].seen[:rows].tolist()
    )


def test_every_price_is_stated_in_the_shares_of_the_panel_s_first_session(tmp_path: Path) -> None:
    found = made(store(tmp_path, split_points(), split_definitions()), spec(daily=["AAA.XNAS"]))
    bars = found.bars["AAA.XNAS"]
    after = SESSIONS.index(SPLIT)

    # Printed at 25.00 in four times the shares, read at 100.00 in the first session's; the
    # volume of 400 such shares is 100 of the first session's.
    assert bars.ohlcv[after, 0].tolist() == [100.0, 100.2, 99.8, 100.08, 100.0]
    assert bars.ohlcv[after - 1, 0, 0] == 105.0
    daily = found.daily["AAA.XNAS"]
    # The Friday's daily bar is stamped at the midnight that opens Saturday, before the split,
    # so it printed in the old count; Monday's printed in the new one.
    friday = daily.stamps.tolist().index(ny(date(2024, 11, 30), "00:00"))
    assert daily.ohlcv[friday, 3] == 100.02 and daily.ohlcv[friday + 1, 3] == 100.08


def test_the_basis_divides_a_panel_price_into_the_shares_held_at_each_decision(
    tmp_path: Path,
) -> None:
    found = made(
        store(tmp_path, split_points(), split_definitions()),
        spec(instruments=["AAA.XNAS", "BBB.XNAS"], daily=["AAA.XNAS"]),
    )
    after = SESSIONS.index(SPLIT)

    # A panel price of 100.00 is 25.00 in the shares held from the split on: divided by four.
    # BBB's schedule holds no split, so its prices are already in the shares of every decision.
    wanted = [1.0] * after + [4.0] * (len(SESSIONS) - after)
    assert list(found.basis) == ["AAA.XNAS", "BBB.XNAS"]
    assert found.basis["AAA.XNAS"].tolist() == wanted
    assert found.basis["BBB.XNAS"].tolist() == [1.0] * len(SESSIONS)
    bars = found.bars["AAA.XNAS"]
    assert bars.ohlcv[after, 0, 0] / found.basis["AAA.XNAS"][after] == 25.0


def test_a_split_on_the_first_session_s_date_restates_the_daily_bar_printed_before_it(
    tmp_path: Path,
) -> None:
    first = SESSIONS[0]
    # The daily bar of the session before the first is stamped at the midnight that opens the
    # first session's date, inside the reads and before the split: it printed in the old count.
    points = [*split_points(first), daily_bar("AAA", first - timedelta(days=1), 10_000)]

    found = made(store(tmp_path, points, split_definitions(first)), spec(daily=["AAA.XNAS"]))
    daily = found.daily["AAA.XNAS"]

    assert daily.stamps[0] == ny(first, "00:00") and int(daily.seen[0]) == 1
    # Printed at 100.00 in a quarter of the shares, read at 25.00 in the first session's.
    assert daily.ohlcv[0].tolist() == [25.0, 25.0125, 24.9875, 25.005, 400.0]
    assert daily.ohlcv[1, 3] == 25.02
    assert found.bars["AAA.XNAS"].ohlcv[0, 0].tolist() == [25.0, 25.05, 24.95, 25.02, 400.0]


def test_a_daily_bar_stamped_at_the_midnight_a_split_takes_effect_after_is_the_old_count_s(
    tmp_path: Path,
) -> None:
    tuesday = date(2024, 11, 26)

    found = made(
        store(tmp_path, split_points(tuesday), split_definitions(tuesday)),
        spec(daily=["AAA.XNAS"]),
    )
    daily = found.daily["AAA.XNAS"]
    monday = daily.stamps.tolist().index(ny(tuesday, "00:00"))

    # Monday's daily bar is stamped at the ex-date's midnight, the instant before the split
    # takes effect, so it printed in the first session's shares and is read as printed; Tuesday's
    # printed in four times as many, and is restated.
    assert daily.ohlcv[monday, 3] == 100.02
    assert daily.stamps[monday + 1] == ny(date(2024, 11, 27), "00:00")
    assert daily.ohlcv[monday + 1, 3] == 100.08
    assert found.bars["AAA.XNAS"].ohlcv[SESSIONS.index(tuesday), 0, 0] == 100.0


def test_a_split_before_the_panel_s_first_session_leaves_every_price_as_printed(
    tmp_path: Path,
) -> None:
    plain = made(store(tmp_path / "plain", week()))

    found = made(store(tmp_path / "split", week(), split_definitions(date(2024, 11, 1))))

    same(found, plain)


@pytest.mark.parametrize("signals", [(), (types.TYPE_ID,)])
def test_a_split_the_window_s_corporate_actions_hold_and_no_schedule_does_is_refused(
    tmp_path: Path, signals: tuple[str, ...]
) -> None:
    catalog = store(tmp_path, [*week(), split_action("AAA")])

    # Declared or not, the panel reads the actions and checks every split against the schedule.
    with pytest.raises(PreconditionError, match="split effective 2024-12-02 .* schedules none"):
        made(catalog, spec(signals=signals))

    scheduled = store(tmp_path / "scheduled", [*week(), split_action("AAA")], split_definitions())
    found = made(scheduled, spec(signals=signals))
    assert {name for name, _ in found.signals} == set(signals)
    if signals:
        ratio = found.signals[(types.TYPE_ID, "ratio")]
        assert np.nanmax(ratio.values) == 4.0 and ratio.stamps[-1] == split_action("AAA").ts_init


def test_a_split_of_any_panel_instrument_is_checked_however_many_carry_actions(
    tmp_path: Path,
) -> None:
    two = spec(instruments=["AAA.XNAS", "BBB.XNAS"])
    points = [*week(), *week("BBB"), split_action("AAA"), split_action("BBB")]

    # BBB's schedule holds no split: refused, though no signal is declared.
    with pytest.raises(PreconditionError, match="BBB.XNAS: the window holds a split effective"):
        made(store(tmp_path / "one", points, split_definitions()), two)

    both = store(tmp_path / "both", points, split_definitions(both=True))
    assert list(made(both, two).bars) == ["AAA.XNAS", "BBB.XNAS"]
    # Read as a signal, the actions of two instruments are two series, which one signal is not;
    # the refusal says the split check needs no declaration.
    with pytest.raises(PreconditionError, match="corporate_action is filed under AAA") as refused:
        made(both, spec(instruments=["AAA.XNAS", "BBB.XNAS"], signals=[types.TYPE_ID]))
    assert "whether or not it is declared" in (refused.value.remedy or "")


SPLIT_DAYS = (date(2024, 11, 26), EARLY, SPLIT, date(2024, 12, 10))
PREFIXED = spec(
    instruments=["AAA.XNAS", "BBB.XNAS"],
    extended=["BBB.XNAS", "AAA.XNAS"],
    daily=["AAA.XNAS"],
    signals=[TAPE_ID],
)


@pytest.fixture(scope="module")
def split_stores(tmp_path_factory: pytest.TempPathFactory, tape_cls: type) -> dict[date, Any]:
    """A store for each day AAA splits on: a Tuesday, the early close, the window's last Monday
    and a day after the window; BBB beside it, bars of both outside the sessions, AAA's daily bars
    and a signal."""
    around = [p for day in SESSIONS for name in ("AAA", "BBB") for p in outside_bars(name, day)]
    rows = [(ny(day, "11:07"), float(n) / 3, n) for n, day in enumerate(SESSIONS)]
    found = {}
    for ex in SPLIT_DAYS:
        points = [*split_points(ex), *week("BBB"), *around, *tape(tape_cls, "AAA.XNAS", rows)]
        found[ex] = store(tmp_path_factory.mktemp("split"), points, split_definitions(ex))
    return found


@settings(max_examples=16, deadline=None)
@given(st.sampled_from(SPLIT_DAYS), st.dates(min_value=WINDOW[0], max_value=WINDOW[1]))
def test_the_rows_a_panel_holds_are_the_same_however_late_its_window_ends(
    split_stores: dict[date, Any], ex: date, end: date
) -> None:
    catalog = split_stores[ex]
    whole = made(catalog, PREFIXED)

    part = made(catalog, PREFIXED, window=(WINDOW[0], end))

    rows = len(part.days)
    assert part.days == whole.days[:rows]
    assert part.missing.tobytes() == whole.missing[:rows].tobytes()
    for name, placed in part.bars.items():
        other = whole.bars[name]
        for field in ("opens", "closes", "decisions", "stamps", "ohlcv"):
            assert getattr(placed, field).tobytes() == getattr(other, field)[:rows].tobytes()
        outside, further = placed.extended, other.extended
        assert outside is not None and further is not None
        assert outside.ends.tobytes() == further.ends[:rows].tobytes()
        assert outside.stamps.tobytes() == further.stamps[: len(outside.stamps)].tobytes()
        assert outside.ohlcv.tobytes() == further.ohlcv[: len(outside.stamps)].tobytes()
    daily, later = part.daily["AAA.XNAS"], whole.daily["AAA.XNAS"]
    held = len(daily.stamps)
    assert daily.seen.tobytes() == later.seen[:rows].tobytes()
    assert daily.stamps.tobytes() == later.stamps[:held].tobytes()
    assert daily.ohlcv.tobytes() == later.ohlcv[:held].tobytes()
    for key, read in part.signals.items():
        assert read.values.tobytes() == whole.signals[key].values[:rows].tobytes()
        assert read.stamps.tobytes() == whole.signals[key].stamps[:rows].tobytes()
    for name, basis in part.basis.items():
        assert basis.tobytes() == whole.basis[name][:rows].tobytes()
    assert part.schedule.tobytes() == whole.schedule[:rows].tobytes()


# --- daily bars and signals ------------------------------------------------------------


def test_a_daily_bar_is_seen_from_its_ts_init_and_never_before(tmp_path: Path) -> None:
    # Each session's daily bar is stamped at the midnight after it; the 26th's is published at
    # 15:45 on the 27th, after that day's decision at 15:30.
    late = ny(date(2024, 11, 27), "15:45") - ny(date(2024, 11, 27), "00:00")
    dailies = [
        daily_bar("BBB", day, 5_000 + n, late=late if day == date(2024, 11, 26) else 0)
        for n, day in enumerate(SESSIONS)
    ]
    found = made(store(tmp_path, [*week(), *dailies]), spec(daily=["BBB.XNAS"]))
    daily = found.daily["BBB.XNAS"]
    decisions = found.bars["AAA.XNAS"].decisions

    assert daily.stamps.tolist() == sorted(daily.stamps.tolist())
    for t, decision in enumerate(decisions):
        seen = int(daily.seen[t])
        assert np.all(daily.stamps[:seen] <= decision)
        assert seen == len(daily.stamps) or daily.stamps[seen] > decision
    # The first session sees none, the store holding none before it; a session sees the one
    # before it; the 27th does not yet see the 26th's, the 29th does. The window's last daily
    # bar is stamped after the window's end, and is never read.
    assert daily.seen.tolist() == [0, 1, 2, 3, 3, 5, 6, 7] and len(daily.stamps) == 7
    assert daily.ohlcv[daily.seen[2] - 1, 0] == 50.01


def test_a_signal_is_read_as_of_each_decision_and_never_after_it(
    tmp_path: Path, tape_cls: type
) -> None:
    # A level at 08:00 on each session but the 27th, and on the 26th a level noted at 15:00
    # and published at 15:45, after the decision.
    points = [(ny(day, "08:00"), float(n), n) for n, day in enumerate(SESSIONS) if n != 4]
    delayed = (ny(date(2024, 11, 26), "15:45"), 99.0, 7)
    rows = sorted([*points, delayed])
    events = [ny(date(2024, 11, 26), "15:00") if row == delayed else row[0] for row in rows]
    catalog = store(tmp_path, [*week(), *tape(tape_cls, "AAA.XNAS", rows, events)])

    found = made(catalog, spec(signals=[TAPE_ID]))
    level = found.signals[(TAPE_ID, "level")]

    assert set(found.signals) == {(TAPE_ID, "level"), (TAPE_ID, "flag"), (TAPE_ID, "switch")}
    assert level.values.tolist() == [0.0, 1.0, 2.0, 3.0, 99.0, 5.0, 6.0, 7.0]
    assert level.stamps[3] == ny(date(2024, 11, 26), "08:00")
    assert level.stamps[4] == delayed[0]
    assert np.all(level.stamps <= found.bars["AAA.XNAS"].decisions)
    assert found.signals[(TAPE_ID, "switch")].values.tolist()[4] == 1.0


def test_a_signal_holds_nothing_before_its_first_point_inside_the_panel(
    tmp_path: Path, tape_cls: type
) -> None:
    # Published the evening before the panel's first day: before every read, so never carried.
    rows = [(ny(date(2024, 11, 20), "18:00"), 1.0, 1), (ny(date(2024, 11, 25), "08:00"), 2.0, 2)]
    catalog = store(tmp_path, [*week(), *tape(tape_cls, "AAA.XNAS", rows)])

    level = made(catalog, spec(signals=[TAPE_ID])).signals[(TAPE_ID, "level")]

    assert level.stamps[:2].tolist() == [NO_STAMP, NO_STAMP] and np.all(np.isnan(level.values[:2]))
    assert level.values[2:].tolist() == [2.0] * 6


def test_a_signal_filed_under_two_series_is_refused(tmp_path: Path, tape_cls: type) -> None:
    rows = [(ny(date(2024, 11, 25), "08:00"), 1.0, 1)]
    points = [*week(), *tape(tape_cls, "AAA.XNAS", rows), *tape(tape_cls, "BBB.XNAS", rows)]
    catalog = store(tmp_path, points)

    with pytest.raises(PreconditionError, match=f"{TAPE_ID} is filed under AAA.XNAS, BBB.XNAS"):
        made(catalog, spec(instruments=["AAA.XNAS", "BBB.XNAS"], signals=[TAPE_ID]))


@pytest.mark.parametrize(("name", "match"), [("bar", "is a market type"), ("nope", "not a known")])
def test_a_signal_that_is_no_registered_custom_type_is_refused(
    tmp_path: Path, name: str, match: str
) -> None:
    with pytest.raises(ValidationError, match=match):
        made(store(tmp_path, week()), spec(signals=[name]))


# --- reads -----------------------------------------------------------------------------


@pytest.fixture(scope="module")
def chunked(tmp_path_factory: pytest.TempPathFactory, tape_cls: type) -> Any:
    """Two instruments of 5m bars with fractional volumes, a split, bars outside the sessions,
    daily bars and a signal."""
    days = [day for day in SESSIONS if day < SPLIT]
    points = week(days=days, resolution="5m", volume=1_234_567, size_precision=6)
    points += [
        p
        for day in SESSIONS
        if day >= SPLIT
        for p in day_bars("AAA", day, resolution="5m", cents=2_500, size_precision=6)
    ]
    points += week("BBB", resolution="5m", volume=7_654_321, size_precision=6)
    points += [daily_bar("BBB", day, 5_000) for day in SESSIONS]
    points += [
        bar("AAA", ny(day, clock), 9_000 + n, resolution="5m", volume=7, size_precision=6)
        for n, day in enumerate(SESSIONS)
        for clock in ("04:00", "07:05", "09:25", "16:00", "17:30", "19:50")
    ]
    rows = [(ny(day, "11:07"), float(n) / 3, n) for n, day in enumerate(SESSIONS)]
    points += tape(tape_cls, "AAA.XNAS", rows)
    return store(tmp_path_factory.mktemp("chunked"), points, split_definitions())


CHUNKED = spec(
    instruments=["AAA.XNAS", "BBB.XNAS"],
    extended=["AAA.XNAS"],
    daily=["BBB.XNAS"],
    signals=[TAPE_ID],
)


@settings(max_examples=12)
@given(st.lists(st.integers(min_value=1, max_value=10**6 - 1), max_size=6, unique=True))
def test_the_panel_is_the_same_however_its_span_is_cut_into_reads(
    chunked: Any, cuts: list[int]
) -> None:
    def anywhere(span: tuple[int, int]) -> list[tuple[int, int]]:
        edges = sorted({span[0] + (span[1] - span[0]) * c // 10**6 for c in cuts})
        bounds = [span[0], *(edge for edge in edges if span[0] < edge < span[1]), span[1]]
        return list(zip(bounds, bounds[1:], strict=False))

    whole = made(chunked, CHUNKED, resolution="5m", reads=lambda span: [span])

    same(made(chunked, CHUNKED, resolution="5m", reads=anywhere), whole)


def test_a_cut_through_a_slot_folds_its_bars_as_one_read_does(chunked: Any) -> None:
    day = date(2024, 11, 26)
    inside = ny(day, "10:12") + 1  # between two 5m bars of the slot ending 10:30

    def through(span: tuple[int, int]) -> list[tuple[int, int]]:
        return [(span[0], inside), (inside, span[1])]

    whole = made(chunked, CHUNKED, resolution="5m", reads=lambda span: [span])
    by_month = made(chunked, CHUNKED, resolution="5m")

    same(made(chunked, CHUNKED, resolution="5m", reads=through), whole)
    same(by_month, whole)
    assert whole.bars["AAA.XNAS"].ohlcv[SESSIONS.index(day), 1, 4] == pytest.approx(
        sum(1.234567 + n * 1e-6 for n in range(6, 12))
    )


def test_a_panel_reads_each_series_a_calendar_month_at_a_time_inside_its_span(
    tmp_path: Path, tape_cls: type, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [(ny(day, "11:07"), float(n), n) for n, day in enumerate(SESSIONS)]
    dailies = [daily_bar("BBB", day, 5_000) for day in SESSIONS]
    catalog = store(tmp_path, [*week(), *week("BBB"), *dailies, *tape(tape_cls, "AAA.XNAS", rows)])
    reads: list[tuple[Any, ...]] = []
    market, custom = sessions.market_points, backtest._custom_points

    def bars(
        catalog: Any, kind: str, instrument: Any, resolution: str, start: int, end: int
    ) -> Any:
        reads.append((str(instrument.id), resolution, start, end))
        return market(catalog, kind, instrument, resolution, start, end)

    def points(catalog: Any, data_cls: type, universe: Sequence[str], start: int, end: int) -> Any:
        reads.append((data_cls.__name__, ",".join(universe), start, end))
        return custom(catalog, data_cls, universe, start, end)

    monkeypatch.setattr(sessions, "market_points", bars)
    monkeypatch.setattr(backtest, "_custom_points", points)

    found = made(
        catalog, spec(instruments=["AAA.XNAS", "BBB.XNAS"], daily=["BBB.XNAS"], signals=[TAPE_ID])
    )

    # Each series, read whole, in one read a calendar month (cut at UTC midnight), inclusive of
    # its last nanosecond, from the first session's midnight to the window's end and no further.
    december = int(datetime(2024, 12, 1, tzinfo=ZoneInfo("UTC")).timestamp()) * 10**9
    month_by_month = [(found.span[0], december - 1), (december, found.span[1] - 1)]
    universe = "AAA.XNAS,BBB.XNAS"
    series = {
        ("AAA.XNAS", "30m"),
        ("BBB.XNAS", "30m"),
        ("BBB.XNAS", "1d"),
        ("CorporateAction", universe),
        (tape_cls.__name__, universe),
    }
    assert {read[:2] for read in reads} == series
    for key in series:
        assert [read[2:] for read in reads if read[:2] == key] == month_by_month


def test_reads_go_a_calendar_month_at_a_time_from_the_first_session_to_the_window_s_end() -> None:
    start = ny(date(2024, 11, 21), "00:00") - 5 * 60 * MINUTE
    end = ny(date(2025, 1, 4), "00:00") - 5 * 60 * MINUTE

    assert months((start, end)) == [
        (start, ny(date(2024, 12, 1), "00:00") - 5 * 60 * MINUTE),
        (
            ny(date(2024, 12, 1), "00:00") - 5 * 60 * MINUTE,
            ny(date(2025, 1, 1), "00:00") - 5 * 60 * MINUTE,
        ),
        (ny(date(2025, 1, 1), "00:00") - 5 * 60 * MINUTE, end),
    ]
    assert months((start, start + 1)) == [(start, start + 1)]


@pytest.mark.parametrize(
    "reads",
    [
        lambda span: [(span[0], span[1] - 1)],
        lambda span: [(span[0] + 1, span[1])],
        lambda span: [(span[0], span[0] + 5), (span[0] + 6, span[1])],
        # End to end, but its first read runs past the window and its second back to it.
        lambda span: [(span[0], span[1] + 3 * DAY), (span[1] + 3 * DAY, span[1])],
        lambda span: [(span[0], span[0]), (span[0], span[1])],
    ],
)
def test_reads_that_do_not_cut_the_span_end_to_end_are_refused(tmp_path: Path, reads: Any) -> None:
    with pytest.raises(ValueError, match="does not cut"):
        made(store(tmp_path, week()), reads=reads)


def test_seen_is_handed_every_point_s_two_stamps_and_moves_nothing_of_the_panel(
    tmp_path: Path, tape_cls: type
) -> None:
    """Each point under the series a dataset of it is filed under — an instrument's slot bars and
    its daily ones being two, and a signal's instrument `""` for the whole market — with the
    instant it became public and the one it refers to, once each however the reads are cut — the
    points no slot holds among them; and the panel is the same, sha and all, as the one nobody
    watched."""
    late = [bar("AAA", ny(date(2024, 11, 26), "09:30"), 10_000, late=7 * MINUTE)]
    rows = [(ny(day, "08:00"), float(n), n) for n, day in enumerate(SESSIONS)]
    events = [ts - 3 * MINUTE for ts, _, _ in rows]
    points = [
        *week(days=[day for day in SESSIONS if day != date(2024, 11, 26)]),
        *late,
        *week("BBB"),
        *(daily_bar("BBB", day, 5_000, late=MINUTE) for day in SESSIONS),
        *tape(tape_cls, "AAA.XNAS", rows, events),
    ]
    catalog = store(tmp_path, points)
    read = spec(instruments=["AAA.XNAS", "BBB.XNAS"], daily=["BBB.XNAS"], signals=[TAPE_ID])
    handed: dict[FiledUnder, list[tuple[int, int]]] = {}

    def seen(series: FiledUnder, stamps: Any, stamped: Any) -> None:
        handed.setdefault(series, []).extend(zip(stamps.tolist(), stamped.tolist(), strict=True))

    watched = made(catalog, read, seen=seen)

    same(watched, made(catalog, read))
    start, end = watched.span

    def held(of: Iterable[Any]) -> list[tuple[int, int]]:
        return sorted((p.ts_init, p.ts_event) for p in of if start <= p.ts_init < end)

    of_bars = {
        (name, "bar", size): [
            p for p in points if str(getattr(p, "bar_type", "")).startswith(f"{name}-{spelled}-")
        ]
        for name, size, spelled in (
            ("AAA.XNAS", "30m", "30-MINUTE"),
            ("BBB.XNAS", "30m", "30-MINUTE"),
            ("BBB.XNAS", "1d", "1-DAY"),
        )
    }
    signal = ("AAA.XNAS", TAPE_ID, None)
    assert set(handed) == {*of_bars, signal}
    for series, expected in of_bars.items():
        assert sorted(handed[series]) == held(expected)
    assert sorted(handed[signal]) == [
        (ts, event) for (ts, _, _), event in zip(rows, events, strict=True)
    ]
    lags = {key: min(ts - event for ts, event in found) for key, found in handed.items()}
    assert lags == {
        ("AAA.XNAS", "bar", "30m"): 0,
        ("BBB.XNAS", "bar", "30m"): 0,
        ("BBB.XNAS", "bar", "1d"): MINUTE,
        signal: 3 * MINUTE,
    }


def test_seen_is_handed_a_market_wide_signal_under_no_instrument(
    tmp_path: Path, tape_cls: type, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A type filed under no instrument reaches a reader of its stamps as `""`, as a dataset of
    one is filed."""
    rows = [(ny(date(2024, 11, 25), "08:00"), 1.0, 1)]
    catalog = store(tmp_path, [*week(), *tape(tape_cls, "AAA.XNAS", rows)])
    monkeypatch.setattr(backtest, "_instrument_of", lambda point: None)
    handed: list[tuple[FiledUnder, int]] = []

    made(
        catalog,
        spec(signals=[TAPE_ID]),
        seen=lambda series, stamps, _: handed.append((series, len(stamps))),
    )

    assert [found for found in handed if found[0][1] == TAPE_ID] == [(("", TAPE_ID, None), 1)]


# --- the panel's sha -------------------------------------------------------------------


def test_the_sha_is_the_panel_s_content_and_its_builder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = store(tmp_path, week())
    first = made(catalog)

    assert made(catalog).sha == first.sha and len(first.sha) == 64
    assert made(catalog, spec(lead="1h")).sha != first.sha
    assert made(catalog, warmup=1).sha != first.sha
    deeper = spec().model_copy(update={"horizons": [1, 2, 3]})
    # One more horizon names one more session ahead of every session, and nothing else moves.
    assert made(catalog, deeper).schedule.shape == (len(SESSIONS), 3, 3)
    assert made(catalog, deeper).sha != first.sha
    monkeypatch.setattr(panels, "BUILDER", panels.BUILDER + 1)
    assert made(catalog).sha != first.sha


def _struck(
    points: list[Any], index: int, *, cents: int | None = None, volume: int | None = None
) -> list[Any]:
    """`points` with AAA's 30m bar at `index` struck again at the same instants, at `cents` or
    `volume` where given and as it was otherwise."""
    held = points[index]
    found = list(points)
    found[index] = bar(
        "AAA",
        held.ts_init - 30 * MINUTE,
        int(round(float(held.open) * 100)) if cents is None else cents,
        volume=int(float(held.volume)) if volume is None else volume,
    )
    return found


@pytest.mark.parametrize("change", ["close", "volume", "daily", "signal"])
def test_the_sha_moves_with_one_value_of_the_panel_s_content_and_nothing_else(
    tmp_path: Path, tape_cls: type, change: str
) -> None:
    rows = [(ny(day, "11:07"), float(n), n) for n, day in enumerate(SESSIONS)]
    dailies = [daily_bar("BBB", day, 5_000 + n) for n, day in enumerate(SESSIONS)]
    bars, moved, levels = week(), list(dailies), list(rows)
    if change == "close":
        bars = _struck(bars, 20, cents=12_345)
    elif change == "volume":
        bars = _struck(bars, 20, volume=999)
    elif change == "daily":
        moved[3] = daily_bar("BBB", SESSIONS[3], 6_000)
    else:
        levels[3] = (rows[3][0], 99.0, rows[3][2])
    forecast = spec(daily=["BBB.XNAS"], signals=[TAPE_ID])
    plain = made(
        store(tmp_path / "plain", [*week(), *dailies, *tape(tape_cls, "AAA.XNAS", rows)]), forecast
    )

    found = made(
        store(tmp_path / "moved", [*bars, *moved, *tape(tape_cls, "AAA.XNAS", levels)]), forecast
    )

    # The same sessions, stamps and shapes, one value apart: the sha reads the arrays.
    assert found.days == plain.days and found.span == plain.span
    assert found.bars["AAA.XNAS"].stamps.tobytes() == plain.bars["AAA.XNAS"].stamps.tobytes()
    assert found.sha != plain.sha


# --- what the panel refuses before it reads --------------------------------------------


def test_a_target_whose_market_has_no_calendar_hours_is_refused(tmp_path: Path) -> None:
    swap = perpetual()
    forecast = ForecastSpec.model_validate(
        {
            **spec().model_dump(),
            "target": {"instrument": str(swap.id), "quantity": "log_return", "params": {}},
            "panel": {"grid": "30m", "instruments": [str(swap.id)]},
        }
    )

    with pytest.raises(ValidationError, match="no calendar with session hours"):
        made(store(tmp_path, [], [swap]), forecast)


@pytest.mark.parametrize(
    ("window", "warmup", "error", "match"),
    [
        ((date(2027, 9, 1), date(2027, 9, 10)), 0, PreconditionError, "reaches past"),
        ((date(2003, 9, 1), date(2003, 9, 12)), 0, PreconditionError, "reaches past"),
        ((date(2003, 9, 15), date(2003, 9, 19)), 5, PreconditionError, "holds 3 before"),
        ((date(2024, 11, 30), date(2024, 12, 1)), 0, PreconditionError, "holds no session"),
        ((date(2024, 12, 3), date(2024, 12, 2)), 0, ValidationError, "ends before it starts"),
    ],
)
def test_a_window_or_warmup_the_calendar_cannot_time_is_refused(
    tmp_path: Path, window: tuple[date, date], warmup: int, error: type, match: str
) -> None:
    with pytest.raises(error, match=match) as refused:
        made(store(tmp_path, []), window=window, warmup=warmup)
    if warmup:
        assert "lower warmup.sessions to 3" in (refused.value.remedy or "")


def test_a_grid_that_does_not_divide_an_early_close_is_refused_naming_it(tmp_path: Path) -> None:
    # 65 minutes divide a full day's 390 and leave 15 of an early close's 210.
    with pytest.raises(ValidationError, match=f"does not divide the session of {EARLY}, 210"):
        made(store(tmp_path, []), spec(grid="65m", lead="65m"), resolution="5m")


def test_a_lead_as_long_as_an_early_close_is_refused_naming_it(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match=f"at or before the open of the session of {EARLY}"):
        made(store(tmp_path, []), spec(lead="210m"))


def test_a_grid_that_is_no_whole_number_of_bars_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="30m is not a whole number of the 7m bars"):
        made(store(tmp_path, []), resolution="7m")


def test_an_instrument_the_store_does_not_define_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PreconditionError, match="no definition for CCC.XNAS") as refused:
        made(store(tmp_path, []), spec(daily=["CCC.XNAS"]))
    assert "kanso data instruments resolve" in (refused.value.remedy or "")


# --- the synthetic loader's US equity calendar -----------------------------------------


def synthetic(tmp_path: Path, calendar: str) -> Any:
    """A catalog of the synthetic loader's 30m AAA bars over the window, on `calendar`."""
    from kanso.data.loaders.synthetic import SyntheticLoader

    loader = SyntheticLoader()
    spec_ = {
        "loader": "synthetic",
        "model": "ou",
        "seed": 7,
        "instruments": ["AAA"],
        "venue": "XNAS",
        "resolution": "30m",
        "types": ["bar"],
        "start": "2024-11-21",
        "end": "2024-12-03",
        "price_precision": 2,
        "calendar": calendar,
    }
    ref = loader.discover(spec_)[0]
    return store(tmp_path, list(loader.load(ref, ref.span)))


def test_the_synthetic_us_equity_calendar_is_read_whole_and_contradicts_nothing(
    tmp_path: Path,
) -> None:
    found = made(synthetic(tmp_path, "us_equity"))

    assert list(found.days) == SESSIONS and not found.missing.any()
    stamps = found.bars["AAA.XNAS"].stamps
    assert (stamps != NO_STAMP).sum(axis=1).tolist() == [13, 13, 13, 13, 13, 7, 13, 13]


def test_the_synthetic_weekday_calendar_trades_thanksgiving_and_is_refused(tmp_path: Path) -> None:
    with pytest.raises(PreconditionError, match=f"of {THANKSGIVING}, a day the calendar holds"):
        made(synthetic(tmp_path, "weekdays"))
