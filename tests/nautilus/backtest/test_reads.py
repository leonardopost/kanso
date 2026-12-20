"""The reads a window is made in: as many steps as the files say hold few points, and the
stream they deliver the stream an hour or a day at a time delivered."""

from __future__ import annotations

import pickle
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from nautilus_trader.model.data import QuoteTick, TradeTick
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.identifiers import InstrumentId, Symbol, TradeId
from nautilus_trader.model.objects import Price, Quantity
from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

from kanso.criteria.run import midnight_ns
from kanso.data.types.funding import Funding
from kanso.errors import PreconditionError
from kanso.nautilus import backtest as runner
from kanso.nautilus.cross_section import coincident, is_marker
from kanso.schemas import Hypothesis

from .conftest import (
    QUIET,
    RESEARCH,
    SECOND_NS,
    SYMBOL,
    _venue,
    bars,
    catalog,
    hypothesis,
    instrument,
)

HOUR_NS = 3_600 * SECOND_NS
CAP = 5_000
"""The points a lengthened read may hold here: more than a week of the sparse names' quotes
and prints, less than an hour of the dense name's prints."""

Counted = list[tuple[int, int, int]]
Reads = Callable[[Sequence[tuple[int, int, int]], int, int, tuple[int, int], int], Iterator[Any]]


def _held(counted: Counted, start: int, end: int) -> int:
    """The rows of the groups that meet `[start, end]`, counted one by one."""
    return sum(rows for first, last, rows in counted if first <= end and last >= start)


@given(
    st.lists(st.tuples(st.integers(-30, 300), st.integers(0, 60), st.integers(0, 40)), max_size=25),
    st.integers(1, 9),
    st.integers(0, 8),
    st.integers(1, 300),
    st.integers(0, 120),
)
def test_a_read_past_its_step_holds_at_most_the_cap_and_stops_where_the_next_would_not(
    drawn: list[tuple[int, int, int]], step: int, offset: int, length: int, cap: int
) -> None:
    """The reads tile the span in whole steps from its edge; a read longer than one step
    meets row groups holding at most `cap` rows, whose points are all it can hold; and every
    read but the last would meet more than `cap` with one step more, so there are as few
    reads as the cap allows."""
    counted = [(first, first + width, rows) for first, width, rows in drawn]
    opens = offset % step
    closes = opens + length
    reads = list(runner._reads(counted, 0, step, (opens, closes), cap))

    assert reads[0][0] == opens and reads[-1][1] == closes - 1
    assert all(later[0] == earlier[1] + 1 for earlier, later in pairwise(reads))
    assert all(start % step == 0 for start, _ in reads[1:])
    assert all((end + 1) % step == 0 for _, end in reads[:-1])
    for start, end in reads:
        first, last = start // step, end // step
        if last > first:
            assert _held(counted, first * step, (last + 1) * step - 1) <= cap
    for start, end in reads[:-1]:
        assert _held(counted, start // step * step, end + step) > cap


def test_a_window_no_file_meets_is_one_read() -> None:
    assert list(runner._reads([], 0, 10, (3, 95), 0)) == [(3, 94)]


def test_row_groups_are_read_off_the_footers_and_a_group_past_its_step_off_its_column(
    tmp_path: Path,
) -> None:
    """The engine's file states each group's rows and `ts_init` range: a group within one
    step is counted so, and a group spanning more at the rows it holds in each step; a file
    stating no range, or holding no `ts_init`, is counted at every instant."""
    import pyarrow as pa  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    written = ParquetDataCatalog(str(tmp_path / "engine"))
    stamps = [SECOND_NS * (10 + index // 2) for index in range(12_001)]
    written.write_data([_print(SYMBOL, ts, index) for index, ts in enumerate(stamps)])
    (engine,) = written.get_file_list_from_data_cls(TradeTick)
    bare, other = tmp_path / "bare.parquet", tmp_path / "other.parquet"
    pq.write_table(pa.table({"ts_init": [5, 9, 7]}), bare, write_statistics=False)
    pq.write_table(pa.table({"stamp": [1, 2]}), other)
    files = [engine, str(bare), str(other)]
    step = 2_600 * SECOND_NS
    by_step = Counter(ts // step for ts in stamps[5_000:])

    assert runner._row_groups(files, 0, 10_000 * SECOND_NS) == [
        (stamps[0], stamps[4_999], 5_000),
        (stamps[5_000], stamps[9_999], 5_000),
        (stamps[10_000], stamps[12_000], 2_001),
        (0, 2**64 - 1, 3),
        (0, 2**64 - 1, 2),
    ]
    assert sorted(runner._row_groups(files, 0, step)) == sorted(
        [
            (stamps[0], stamps[4_999], 5_000),
            (0, 2**64 - 1, 3),
            (0, 2**64 - 1, 2),
            *((at * step, (at + 1) * step - 1, rows) for at, rows in by_step.items()),
        ]
    )
    assert len(by_step) == 3


@settings(max_examples=40, deadline=None)
@given(
    st.lists(st.integers(0, 400), min_size=1, max_size=120),
    st.integers(1, 30),
    st.integers(1, 50),
    st.integers(-60, 60),
)
def test_rows_are_counted_at_exactly_the_rows_each_step_holds(
    offsets: list[int], group: int, step: int, edge: int
) -> None:
    """However the rows lie and however long their groups are, each counted span lies within
    one step, and the rows counted in a step are the rows the step holds."""
    import pyarrow as pa  # type: ignore[import-untyped]
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    stamps = sorted(1_000 + offset for offset in offsets)
    with TemporaryDirectory() as directory:
        path = f"{directory}/rows.parquet"
        table = pa.table({"ts_init": pa.array(stamps, pa.uint64())})
        pq.write_table(table, path, row_group_size=group)
        counted = runner._row_groups([path], edge, step)

    assert all((first - edge) // step == (last - edge) // step for first, last, _ in counted)
    held: Counter[int] = Counter()
    for first, _, rows in counted:
        held[(first - edge) // step] += rows
    assert +held == Counter((ts - edge) // step for ts in stamps)


# --- the stream, read the old way and the new ----------------------------------------------

DAYS = (date(2024, 1, 2), date(2024, 1, 12))
"""The window the tick shapes are read over: nine sessions, 264 hours."""


def _quote(symbol: str, ts: int) -> QuoteTick:
    return QuoteTick(
        InstrumentId(Symbol(symbol), _venue()),
        Price(9.99, 2),
        Price(10.01, 2),
        Quantity.from_int(100),
        Quantity.from_int(100),
        ts,
        ts,
    )


def _print(symbol: str, ts: int, index: int) -> TradeTick:
    return TradeTick(
        InstrumentId(Symbol(symbol), _venue()),
        Price(10.0, 2),
        Quantity.from_int(1 + index % 3),
        AggressorSide.BUYER,
        TradeId(str(index)),
        ts,
        ts,
    )


def _sparse(root: Path) -> Path:
    """Two names' quotes at each whole minute of 14:30-20:59 UTC and four prints a session,
    two of them at one instant, the quotes filed a week a file and the prints one: the shape
    of a workspace of minute-sampled ticks, where most hours hold nothing."""
    store = ParquetDataCatalog(str(root))
    store.write_data([instrument(), instrument(QUIET)])
    sessions = [DAYS[0] + timedelta(days=n) for n in range((DAYS[1] - DAYS[0]).days + 1)]
    for symbol in (SYMBOL, QUIET):
        weeks: dict[int, list[QuoteTick]] = {}
        prints: list[TradeTick] = []
        for day in (day for day in sessions if day.weekday() < 5):
            opens = midnight_ns(day) + (14 * 3_600 + 30 * 60) * SECOND_NS
            weeks.setdefault(day.isocalendar().week, []).extend(
                _quote(symbol, opens + minute * 60 * SECOND_NS) for minute in range(390)
            )
            for minute in (7, 7, 200, 389):
                prints.append(_print(symbol, opens + minute * 60 * SECOND_NS + 5, len(prints)))
        for week in sorted(weeks):
            store.write_data(weeks[week])
        store.write_data(prints)
    return root


def _dense(root: Path) -> Path:
    """One name's prints, three a second from 13:00 to 15:00 UTC on one day, every other
    second two of them at one instant: 10,800 an hour, more than a read past its step may
    hold."""
    base = midnight_ns(date(2024, 1, 3)) + 13 * HOUR_NS
    made: list[object] = []
    for second in range(2 * 3_600):
        instants = (0, 0, 500) if second % 2 else (0, 300, 600)
        made += [
            _print(SYMBOL, base + second * SECOND_NS + ms * 1_000_000, len(made) + k)
            for k, ms in enumerate(instants)
        ]
    return catalog(root, made, [instrument()])


def _ticks(universe: Sequence[str], requirements: Sequence[str]) -> Hypothesis:
    document = hypothesis(universe=universe).model_dump(mode="json")
    document.update(resolution="tick", data_requirements=list(requirements))
    document["windows"]["research"] = {"start": DAYS[0].isoformat(), "end": DAYS[1].isoformat()}
    return Hypothesis.model_validate(document)


def _by_step(
    counted: Sequence[tuple[int, int, int]], edge: int, step: int, span: tuple[int, int], cap: int
) -> Iterator[tuple[int, int]]:
    """The reads every window was made in before: one step each, from the step's edge."""
    opens, closes = span
    for start in range(edge, closes, step):
        yield max(opens, start), min(closes, start + step) - 1


def _streamed(
    request: runner.RunRequest, store: Path, reads: Reads | None, cap: int = CAP
) -> tuple[list[str], list[tuple[int, int, int]]]:
    """The ordered stream a card is handed, every point and marker, each chunk ordered and
    marked by the hypothesis's rule as `checked_chunks` does it, and each read's span and
    points, read with `reads` or with the runner's own and lengthened up to `cap`."""
    made: list[tuple[int, int, int]] = []
    inner = runner._window_points

    def recording(*args: Any) -> Any:
        groups, loaded = inner(*args)
        made.append((args[-2], args[-1], sum(len(group) for group in groups)))
        return groups, loaded

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "_window_points", recording)
        patch.setattr(runner, "READ_POINTS", cap)
        if reads is not None:
            patch.setattr(runner, "_reads", reads)
        _, chunks = runner.window_chunks(request, store)
        marked = coincident(request.hyp)
        stream = [
            f"{type(point).__name__} {point!r}"
            for chunk in chunks
            for point in runner._ordered(chunk, coincident=marked)
        ]
    return stream, made


def test_a_sparse_tick_window_is_streamed_as_by_the_hour_in_a_handful_of_reads(
    tmp_path: Path, request_for
) -> None:
    """Read by the hour, the nine sessions take 264 reads, 63 of them holding anything; read
    as its rows allow, the same points in the same order take two, neither past the cap: the
    first holds six sessions and the first two hours of the seventh, where one hour more
    would pass it."""
    universe = (f"{SYMBOL}.XNAS", f"{QUIET}.XNAS")
    request = request_for(DAYS, hypothesis_=_ticks(universe, ["quote", "trade"]))
    store = _sparse(tmp_path / "sparse")

    hourly, before = _streamed(request, store, _by_step)
    planned, after = _streamed(request, store, None)

    assert planned == hourly
    assert sum(points for *_, points in before) == 2 * 9 * 394
    assert len(before) == 264 and sum(1 for *_, points in before if points) == 63
    assert [points for *_, points in after] == [2 * (6 * 394 + 32 + 60), 2 * (3 * 394 - 92)]
    assert after[0][2] <= CAP < after[0][2] + 2 * 60


def test_a_dense_tick_window_is_streamed_as_by_the_hour_and_its_full_hours_read_alone(
    tmp_path: Path, request_for
) -> None:
    """An hour holding more than the cap is read alone, as every hour was, so the largest
    read is the largest hour; the empty hours either side are a read each."""
    request = request_for(DAYS, hypothesis_=_ticks((f"{SYMBOL}.XNAS",), ["trade"]))
    store = _dense(tmp_path / "dense")

    hourly, before = _streamed(request, store, _by_step)
    planned, after = _streamed(request, store, None)

    assert planned == hourly
    assert sum(points for *_, points in before) == 21_600
    full = [(start, end) for start, end, points in after if points > CAP]
    assert full == [(start, end) for start, end, points in before if points > CAP]
    assert all((end + 1 - start) == HOUR_NS for start, end in full) and len(full) == 2
    assert max(points for *_, points in after) == max(points for *_, points in before)
    assert len(after) == 4


def test_two_names_daily_bars_are_streamed_as_by_the_day_in_one_read(
    tmp_path: Path, request_for
) -> None:
    """Two names' month of daily bars, a feed marked however its instants fall, read a day
    at a time before, is one read."""
    universe = (f"{SYMBOL}.XNAS", f"{QUIET}.XNAS")
    request = request_for(hypothesis_=hypothesis(universe=universe))
    points = [*bars(RESEARCH), *bars(RESEARCH, QUIET)]
    store = catalog(tmp_path / "bars", points, [instrument(), instrument(QUIET)])

    daily, before = _streamed(request, store, _by_step)
    planned, after = _streamed(request, store, None)

    assert planned == daily and daily
    assert len(before) == 31 and len(after) == 1


MANY = tuple(f"N{index:02d}" for index in range(12))
"""Names enough that one row group each, reaching past the window, holds more than a read
past its step may: the shape of a universe of stocks filed a file a name."""


def _ordered_bytes(request: runner.RunRequest, store: Path) -> list[bytes]:
    """Every catalog point a card's child is handed, pickled as the parent pickles it, in
    the order the engine delivers them."""
    _, chunks = runner.window_chunks(request, store)
    return [
        pickle.dumps(point, protocol=pickle.HIGHEST_PROTOCOL)
        for chunk in chunks
        for point in runner._ordered(chunk)
        if not is_marker(point)
    ]


def test_many_names_whose_groups_reach_past_the_window_are_read_as_their_rows_allow(
    tmp_path: Path, request_for, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Twelve names' daily bars over 2023-2024, a file a name of one group of 731 rows: the
    groups meeting any day of January hold 8,772 rows, more than the cap, so counted whole
    every day was read alone, 31 reads of twelve queries each. Counted by day the month
    holds 372 and is one read of a query a name; and under a cap of 100 it is four reads,
    none past the cap. Each hands on the stream a day at a time handed on, byte for byte."""
    universe = tuple(f"{name}.XNAS" for name in MANY)
    request = request_for(hypothesis_=hypothesis(universe=universe))
    years = (date(2023, 1, 1), date(2024, 12, 31))
    points = [bar for name in MANY for bar in bars(years, name)]
    store = catalog(tmp_path / "many", points, [instrument(name) for name in MANY])
    queries: list[int] = []
    inner = runner.market_points

    def counting(*args: Any) -> tuple[object, ...]:
        queries.append(1)
        return inner(*args)

    monkeypatch.setattr(runner, "market_points", counting)

    daily, before = _streamed(request, store, _by_step)
    asked_daily = len(queries)
    planned, after = _streamed(request, store, None)
    asked_planned = len(queries) - asked_daily
    capped, under = _streamed(request, store, None, cap=100)
    with monkeypatch.context() as patch:
        patch.setattr(runner, "_reads", _by_step)
        by_day = _ordered_bytes(request, store)

    assert planned == daily and capped == daily and daily
    assert _ordered_bytes(request, store) == by_day and len(by_day) == 31 * 12
    assert len(before) == 31 and asked_daily == 31 * 12
    assert len(after) == 1 and asked_planned == 12
    assert [points for *_, points in under] == [96, 96, 96, 84]


def test_a_window_lists_each_class_once_and_the_next_window_lists_again(
    tmp_path: Path, request_for, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A window read in a query a name a day globs the bars' directory once, not once a
    query; the listing is the window's own, so a name whose bars land after one window is
    read by the next, and the engine's instance of the catalog keeps its own listing."""
    universe = (f"{SYMBOL}.XNAS", f"{QUIET}.XNAS")
    request = request_for(hypothesis_=hypothesis(universe=universe))
    root = catalog(tmp_path / "late", bars(RESEARCH), [instrument(), instrument(QUIET)])
    listed: list[str] = []
    lister = ParquetDataCatalog.get_file_list_from_data_cls

    def counting(self: ParquetDataCatalog, data_cls: type) -> list[str]:
        listed.append(data_cls.__name__)
        files: list[str] = lister(self, data_cls)
        return files

    monkeypatch.setattr(ParquetDataCatalog, "get_file_list_from_data_cls", counting)
    monkeypatch.setattr(runner, "_reads", _by_step)

    def names() -> set[str]:
        _, chunks = runner.window_chunks(request, root)
        return {
            str(bar.bar_type.instrument_id) for chunk in chunks for group in chunk for bar in group
        }

    first = names()
    globbed = listed.count("Bar")
    ParquetDataCatalog(str(root)).write_data(bars(RESEARCH, QUIET))

    assert first == {universe[0]} and globbed == 1
    assert names() == set(universe) and listed.count("Bar") == 2
    assert "get_file_list_from_data_cls" not in vars(ParquetDataCatalog(str(root)))


WEEK_TWO = midnight_ns(date(2024, 1, 8))
"""The first instant of the week of quotes `_sparse` files last, a file a name."""


def _rewrite(root: Path, symbol: str, before: int) -> None:
    """What a `kanso data load --replace` of `symbol`'s last file of quotes does to the store:
    the file goes, and one holding its quotes stamped before `before` takes its place, named
    for the interval it holds."""
    store = ParquetDataCatalog(str(root))
    last = sorted((root / "data" / "quote_tick" / f"{symbol}.XNAS").glob("*.parquet"))[-1]
    held = store.query(QuoteTick, files=[str(last)])
    last.unlink()
    store.write_data([quote for quote in held if quote.ts_init < before])


def _stream_meanwhile(
    request: runner.RunRequest, store: Path, at: int, change: Callable[[], object]
) -> list[str]:
    """The ordered stream a card is handed, every point and marker, read a step at a time,
    with `change` made to the store just before the first read from `at` on: a load landing
    while the window streams."""
    inner = runner._window_points
    pending = [change]

    def reading(*args: Any) -> Any:
        if pending and args[-2] >= at:
            pending.pop()()
        return inner(*args)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "_window_points", reading)
        patch.setattr(runner, "_reads", _by_step)
        _, chunks = runner.window_chunks(request, store)
        marked = coincident(request.hyp)
        return [
            f"{type(point).__name__} {point!r}"
            for chunk in chunks
            for point in runner._ordered(chunk, coincident=marked)
        ]


def _listing_every_query(path: Path) -> Any:
    """The catalog a window read before it listed once: the engine's own, which lists a
    class's files at every query."""
    return ParquetDataCatalog(str(path))


def test_a_quote_file_replaced_while_a_window_streams_is_read_as_a_query_listing_itself_reads_it(
    tmp_path: Path, request_for
) -> None:
    """A replace of one name's last week of quotes, less its last session, lands once the
    first week is read: the file the window listed has gone, so the read of the second week
    lists the quotes again and reads the file that took its place. The stream is the one a
    reader listing the catalog at every query hands on, without the session the replace
    dropped and with nothing raised."""
    universe = (f"{SYMBOL}.XNAS", f"{QUIET}.XNAS")
    request = request_for(DAYS, hypothesis_=_ticks(universe, ["quote"]))
    last = midnight_ns(DAYS[1])
    opens = last + (14 * 3_600 + 30 * 60) * SECOND_NS

    unchanged = _stream_meanwhile(request, _sparse(tmp_path / "unchanged"), WEEK_TWO, list)
    once = _sparse(tmp_path / "once")
    read = _stream_meanwhile(request, once, WEEK_TWO, lambda: _rewrite(once, SYMBOL, last))
    every = _sparse(tmp_path / "every")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "_catalog", _listing_every_query)
        expected = _stream_meanwhile(
            request, every, WEEK_TWO, lambda: _rewrite(every, SYMBOL, last)
        )

    def quotes(stream: list[str]) -> Counter[str]:
        return Counter(line for line in stream if line.startswith("QuoteTick"))

    assert read == expected
    assert quotes(unchanged) - quotes(read) == Counter(
        f"QuoteTick {_quote(SYMBOL, opens + minute * 60 * SECOND_NS)!r}" for minute in range(390)
    )
    assert not quotes(read) - quotes(unchanged)


def test_a_quote_file_replaced_again_once_its_read_lists_afresh_is_refused_naming_the_series(
    tmp_path: Path, request_for, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second replace lands between the read's fresh listing and its query, so the query
    made again misses again: the read is refused naming the series, with a remedy, rather
    than raising the engine's FileNotFoundError."""
    universe = (f"{SYMBOL}.XNAS", f"{QUIET}.XNAS")
    request = request_for(DAYS, hypothesis_=_ticks(universe, ["quote"]))
    root = _sparse(tmp_path / "twice")
    lister = ParquetDataCatalog.get_file_list_from_data_cls
    listings: list[list[str]] = []

    def racing(self: ParquetDataCatalog, data_cls: type) -> list[str]:
        files: list[str] = lister(self, data_cls)
        if data_cls is QuoteTick:
            listings.append(files)
            if len(listings) == 2:
                _rewrite(root, SYMBOL, midnight_ns(DAYS[1] - timedelta(days=1)))
        return files

    monkeypatch.setattr(ParquetDataCatalog, "get_file_list_from_data_cls", racing)

    with pytest.raises(PreconditionError) as refused:
        _stream_meanwhile(
            request, root, WEEK_TWO, lambda: _rewrite(root, SYMBOL, midnight_ns(DAYS[1]))
        )

    assert len(listings) == 2 and listings[0] != listings[1]
    assert f"QuoteTick of {SYMBOL}.XNAS lost a file the window listed" in refused.value.message
    assert "lost one again once listed afresh" in refused.value.message
    assert refused.value.remedy is not None and "kanso data load" in refused.value.remedy
    assert isinstance(refused.value.__cause__, FileNotFoundError)


def test_a_query_error_that_misses_no_listed_file_is_raised_as_it_came(tmp_path: Path) -> None:
    """An engine error while every file the read was listed is still there is no miss: it is
    raised as it came and the query is not made again. And after a miss — a
    FileNotFoundError naming a listed file, there again by the time it is looked for, as
    when a replace rewrites a file under its own name — an error of the query made again
    that misses nothing is raised as it came too."""
    catalog = runner._catalog(_sparse(tmp_path / "held"))
    named = [f"{SYMBOL}.XNAS"]
    span = (midnight_ns(DAYS[0]), midnight_ns(DAYS[1]))
    listed = catalog.filter_files(
        QuoteTick, catalog.get_file_list_from_data_cls(QuoteTick), named, *span
    )
    answers: list[Exception] = [RuntimeError("an engine fault")]

    def answering() -> tuple[object, ...]:
        raise answers.pop(0)

    with pytest.raises(RuntimeError, match="an engine fault"):
        runner._read_listed(catalog, QuoteTick, named, span, answering)
    answers += [FileNotFoundError(listed[-1]), RuntimeError("an engine fault")]
    with pytest.raises(RuntimeError, match="an engine fault"):
        runner._read_listed(catalog, QuoteTick, named, span, answering)

    assert not answers and len(listed) == 2


def test_a_bar_file_gone_while_a_window_streams_is_read_on_as_a_query_listing_itself_reads(
    tmp_path: Path, request_for
) -> None:
    """A replace of one name's only file of bars has removed it and not yet written what
    takes its place when the read of the 10th is made. The engine reads the directory of the
    file the window listed, finds it empty and raises; so the read lists the bars again and
    reads what the series holds, nothing, as a reader listing the catalog at every query
    does, and the window reads on."""
    request = request_for()
    gone = midnight_ns(date(2024, 1, 10))

    def removed(root: Path) -> None:
        for path in (root / "data" / "bar").rglob("*.parquet"):
            path.unlink()

    once = catalog(tmp_path / "once", bars(RESEARCH), [instrument()])
    read = _stream_meanwhile(request, once, gone, lambda: removed(once))
    every = catalog(tmp_path / "every", bars(RESEARCH), [instrument()])
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(runner, "_catalog", _listing_every_query)
        expected = _stream_meanwhile(request, every, gone, lambda: removed(every))

    assert read == expected
    assert sum(line.startswith("Bar") for line in read) == 9


def test_one_name_is_read_a_day_at_a_time_where_it_holds_data_as_its_chunks_mark_it(
    tmp_path: Path, request_for
) -> None:
    """One name's daily bars and two settlements at one instant on 10 January: a feed marked
    chunk by chunk, so only the chunk holding the two is marked. Read as before, that chunk
    is the day; read in one, the days around it would be marked too, which under a latency
    moves where a command lands. So the window is read a day at a time wherever a row group
    meets the day, and only the ten days no file meets are one read."""
    ident = InstrumentId(Symbol(SYMBOL), _venue())
    instant = midnight_ns(date(2024, 1, 10)) + 8 * HOUR_NS
    settled = [
        Funding(instrument_id=ident, rate=rate, ts_event=instant, ts_init=instant)
        for rate in (1e-4, 2e-4)
    ]
    held = bars(RESEARCH)
    root = tmp_path / "gap"
    store = ParquetDataCatalog(str(root))
    store.write_data([instrument()])
    store.write_data(held[:10])
    store.write_data(held[20:])
    store.write_data(settled)
    request = request_for(hypothesis_=hypothesis(data_requirements=("bar", "funding")))

    planner = runner._reads

    def lengthened(*args: Any) -> Iterator[tuple[int, int]]:
        return planner(*args[:-1], CAP)

    daily, before = _streamed(request, root, _by_step)
    planned, after = _streamed(request, root, None)
    forced, _ = _streamed(request, root, lengthened)

    assert not coincident(request.hyp)
    assert planned == daily
    assert sum(line.startswith("CustomData") for line in daily) == 2 + 3, "the 10th's markers"
    assert forced != daily, "read in one, the days around the 10th are marked"
    assert len(before) == 31 and len(after) == 10 + 1 + 11
