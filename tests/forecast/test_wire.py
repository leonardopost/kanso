"""The stream between a card's parent and the forecaster's child: what each side writes is
what the other reads, and a row holds what became public by its decision and nothing later."""

from __future__ import annotations

import io
import json
import struct
import subprocess
import sys
from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.forecast import targets
from kanso.forecast.panel import Panel
from kanso.forecast.targets import NO_STAMP
from kanso.forecast.wire import (
    HEAD,
    LENGTH,
    VERSION,
    FeedError,
    Header,
    Known,
    Prints,
    Row,
    Slots,
    answer,
    frame,
    read_answer,
    read_frame,
)
from tests.forecast import feeds
from tests.screen.conftest import tape_type


@pytest.fixture(scope="module")
def week_panel(tmp_path_factory: pytest.TempPathFactory) -> Panel:
    root = tmp_path_factory.mktemp("wire")
    return feeds.decision_panel(root / "catalog", tape_type(root / "tape" / "kanso_ext"))


def same_row(one: Row, other: Row) -> None:
    assert (one.day, one.open, one.close, one.decision) == (
        other.day,
        other.open,
        other.close,
        other.decision,
    )
    assert one.schedule.tolist() == other.schedule.tolist()
    for name, slots in one.tail.items():
        for mine, theirs in ((slots, other.tail[name]), (one.today[name], other.today[name])):
            assert mine.first == theirs.first
            assert mine.ohlcv.tobytes() == theirs.ohlcv.tobytes()
            assert mine.stamps.tobytes() == theirs.stamps.tobytes()
    for mine_of, theirs_of in ((one.daily, other.daily), (one.extended, other.extended)):
        assert list(mine_of) == list(theirs_of)
        for name, prints in mine_of.items():
            assert prints.ohlcv.tobytes() == theirs_of[name].ohlcv.tobytes()
            assert prints.stamps.tobytes() == theirs_of[name].stamps.tobytes()
    assert dict(one.basis) == dict(other.basis)
    assert one.signal_values.tobytes() == other.signal_values.tobytes()
    assert one.signal_stamps.tobytes() == other.signal_stamps.tobytes()
    for field in ("origins", "columns", "values", "stamps"):
        assert getattr(one.known, field).tobytes() == getattr(other.known, field).tobytes()
    assert one.naives.tobytes() == other.naives.tobytes()
    assert np.array_equal([one.partial, one.scale], [other.partial, other.scale], equal_nan=True)


def test_every_row_of_a_real_panel_reads_back_as_it_was_written(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    assert Header.decode(head.encode()) == head
    for row in sent:
        same_row(Row.decode(row.encode(head), head), row)


def test_a_row_holds_what_became_public_by_its_decision_and_was_not_sent_before(
    week_panel: Panel,
) -> None:
    """Every slot, daily bar, signal and outcome a row carries is stamped by its decision
    instant, and what it carries anew is stamped after the row before's: put together, the
    rows are the panel, each piece sent exactly once and at the first origin it was public."""
    head, sent = feeds.card(week_panel)
    previous = head.start - 1
    for t, row in enumerate(sent):
        for name, bars in week_panel.bars.items():
            today = row.today[name]
            present = today.stamps[today.stamps != NO_STAMP]
            assert np.all(present <= row.decision)
            assert np.all(
                bars.stamps[t, len(today.stamps) :][bars.stamps[t, len(today.stamps) :] != NO_STAMP]
                > row.decision
            )
            assert today.ohlcv.tobytes() == bars.ohlcv[t, : len(today.stamps)].tobytes()
            tail = row.tail[name]
            if t:
                assert tail.ohlcv.tobytes() == bars.ohlcv[t - 1, tail.first :].tobytes()
                assert tail.first == len(sent[t - 1].today[name].stamps)
            assert np.all(tail.stamps[tail.stamps != NO_STAMP] > previous)
        for prints in (*row.daily.values(), *row.extended.values()):
            assert np.all((prints.stamps > previous) & (prints.stamps <= row.decision))
        assert np.all((row.known.stamps > previous) & (row.known.stamps <= row.decision))
        assert np.all(row.signal_stamps <= row.decision)
        previous = row.decision
    outcomes = targets.compute(
        targets.resolve(feeds.FORECAST), week_panel.bars[feeds.TARGET], week_panel.signals
    )
    known = np.concatenate([row.known.origins * 2 + row.known.columns for row in sent])
    wanted = np.flatnonzero(
        (outcomes.stamps.ravel() != NO_STAMP) & (outcomes.stamps.ravel() <= sent[-1].decision)
    )
    assert sorted(known.tolist()) == wanted.tolist() and len(set(known.tolist())) == len(known)
    daily = week_panel.daily["BBB.XNAS"]
    sent_daily = np.concatenate([row.daily["BBB.XNAS"].stamps for row in sent])
    assert sent_daily.tolist() == daily.stamps[: daily.seen[-1]].tolist()
    outside = week_panel.bars[feeds.TARGET].extended
    assert outside is not None and all(list(row.extended) == [feeds.TARGET] for row in sent)
    stamps = np.concatenate([row.extended[feeds.TARGET].stamps for row in sent])
    known_by = outside.stamps <= sent[-1].decision
    assert stamps.tolist() == outside.stamps[known_by].tolist()
    assert known_by.sum() == len(outside.stamps) - 1, "the last evening's first bar is public later"
    values = np.concatenate([row.extended[feeds.TARGET].ohlcv for row in sent])
    assert values.tobytes() == outside.ohlcv[known_by].tobytes()


def test_a_header_reads_back_and_refuses_what_this_version_did_not_write() -> None:
    head, _ = feeds.hand(2)
    body = json.loads(head.encode())
    assert Header.decode(head.encode()) == head
    for broken, wanted in (
        ({**body, "version": 99}, f"is not format {VERSION}"),
        ({**body, "spare": 1}, r"holds what this version does not read: \['spare'\]"),
        ({key: value for key, value in body.items() if key != "seed"}, "does not decode"),
        ({**body, "first": "not a date"}, "does not decode"),
        ({**body, "target": "Y"}, "its target is unread"),
        ({**body, "end": body["start"]}, "states no span"),
        ({**body, "extended": ["Y"]}, "outside the sessions are of no instrument it names"),
        ({**body, "extended": ["X"], "evening": 0}, "trade dates end inside a session"),
        ({**body, "horizons": []}, "states no span"),
        ({**body, "horizons": [0]}, r"horizons \[0\] are not strictly increasing whole sessions"),
        ({**body, "horizons": [1, 1]}, r"horizons \[1, 1\] are not strictly increasing"),
        ({**body, "horizons": [2, 1]}, r"horizons \[2, 1\] are not strictly increasing"),
        ({**body, "horizons": [-1, 2]}, "are not strictly increasing whole sessions from 1"),
    ):
        with pytest.raises(FeedError, match=wanted) as refused:
            Header.decode(json.dumps(broken).encode())
        assert refused.value.remedy is None and refused.value.code == 2
    with pytest.raises(FeedError, match="does not decode"):
        Header.decode(b"\xff")


@given(
    seed=st.integers(0, 2**63 - 1),
    horizons=st.lists(st.integers(1, 10), min_size=1, max_size=4, unique=True).map(sorted),
    names=st.lists(st.text(min_size=1, max_size=8), min_size=1, max_size=3, unique=True),
    config=st.dictionaries(
        st.text(min_size=1, max_size=6),
        st.one_of(
            st.booleans(),
            st.integers(-100, 100),
            st.floats(allow_nan=False, allow_infinity=False),
            st.text(max_size=5),
        ),
        max_size=3,
    ),
)
def test_any_header_reads_back_as_it_was_written(
    seed: int, horizons: list[int], names: list[str], config: dict[str, object]
) -> None:
    head = Header(
        first=date(2024, 1, 2),
        last=date(2024, 3, 1),
        start=1,
        end=2,
        horizons=tuple(horizons),
        slot=60,
        width=3,
        grid="1m",
        target=names[0],
        instruments=tuple(names),
        extended=tuple(names[:1]),
        evening=181,
        daily=tuple(names[1:]),
        signals=tuple((name, "field") for name in names),
        naives=tuple(names),
        seed=seed,
        config=config,  # type: ignore[arg-type]
    )
    assert Header.decode(head.encode()) == head


def row_of(head: Header, rng: np.random.Generator, known: int, daily: int) -> Row:
    """A row of random values laid out as `head` says, its scalars and shapes random too."""

    def slots(first: int, count: int) -> Slots:
        return Slots(first, rng.normal(size=(count, 5)), rng.integers(0, 10**18, size=count))

    return Row(
        day=date(2024, 1, 2),
        open=int(rng.integers(0, 10**9)),
        close=int(rng.integers(0, 10**9)),
        decision=int(rng.integers(0, 10**9)),
        schedule=rng.integers(0, 10**18, size=(head.ahead, 3)),
        tail={name: slots(1, head.width - 1) for name in head.instruments},
        today={name: slots(0, 1) for name in head.instruments},
        extended={
            name: Prints(rng.normal(size=(known, 5)), rng.integers(0, 10**18, size=known))
            for name in head.extended
        },
        daily={
            name: Prints(rng.normal(size=(daily, 5)), rng.integers(0, 10**18, size=daily))
            for name in head.daily
        },
        basis={name: float(rng.normal()) for name in (*head.instruments, *head.daily)},
        signal_values=rng.normal(size=len(head.signals)),
        signal_stamps=rng.integers(0, 10**18, size=len(head.signals)),
        known=Known(
            rng.integers(0, 100, size=known),
            rng.integers(0, len(head.horizons), size=known),
            rng.normal(size=known),
            rng.integers(0, 10**18, size=known),
        ),
        naives=rng.normal(size=(len(head.naives), len(head.horizons))),
        partial=float("nan") if rng.random() < 0.5 else float(rng.normal()),
        scale=float(rng.normal()),
    )


WIDE = Header(
    first=date(2024, 1, 2),
    last=date(2024, 3, 1),
    start=0,
    end=10**18,
    horizons=(1, 3),
    slot=60,
    width=4,
    grid="1m",
    target="A",
    instruments=("A", "B"),
    extended=("B",),
    evening=300,
    daily=("B", "C"),
    signals=(("s", "x"), ("s", "y")),
    naives=("n1", "n2", "n3"),
    seed=1,
    config={},
)


@given(seed=st.integers(0, 2**32 - 1), known=st.integers(0, 6), daily=st.integers(0, 3))
def test_any_row_reads_back_as_it_was_written(seed: int, known: int, daily: int) -> None:
    row = row_of(WIDE, np.random.default_rng(seed), known, daily)
    data = row.encode(WIDE)
    same_row(Row.decode(data, WIDE), row)
    assert set(Row.decode(data, WIDE).basis) == {"A", "B", "C"}


def test_a_row_that_is_not_laid_out_as_its_header_says_is_refused() -> None:
    row = row_of(WIDE, np.random.default_rng(0), 2, 1)
    data = row.encode(WIDE)
    (size,) = HEAD.unpack_from(data)
    head = json.loads(data[HEAD.size : HEAD.size + size])

    def rewritten(**changes: object) -> bytes:
        text = json.dumps({**head, **changes}).encode()
        return HEAD.pack(len(text)) + text + data[HEAD.size + size :]

    arrays = head["arrays"]
    for broken, wanted in (
        (data[:-8], "shorter than its head says"),
        (data + b"\0" * 8, "longer than its head says"),
        (data[:2], "does not decode"),
        (rewritten(arrays=[["c16", [1]], *arrays[1:]]), "does not decode"),
        (rewritten(arrays=[["i8", [-3, -1]], *arrays[1:]]), "a negative shape"),
        (rewritten(arrays=arrays[:-1]), "does not decode"),
        (rewritten(tail=[0]), "does not decode"),
    ):
        with pytest.raises(FeedError, match=wanted):
            Row.decode(broken, WIDE)
    extra = replace(WIDE, daily=("B",))
    with pytest.raises(FeedError, match="more arrays than the header lays out"):
        Row.decode(data, extra)
    for shaped, wanted in (
        (replace(row, schedule=row.schedule[:1]), "the schedule are shaped"),
        (replace(row, naives=row.naives[:1]), "the naive forecasts are shaped"),
        (replace(row, signal_values=row.signal_values[:1]), "the signals are shaped"),
        (replace(row, signal_stamps=row.signal_stamps[:1]), "the signal stamps are shaped"),
        (
            replace(
                row,
                today={**row.today, "A": Slots(0, np.zeros((2, 5)), np.zeros(1, dtype=np.int64))},
            ),
            "A's today are shaped",
        ),
        (
            replace(
                row, tail={**row.tail, "B": Slots(3, np.zeros((2, 5)), np.zeros(2, dtype=np.int64))}
            ),
            "B's tail lies outside the 4 slots",
        ),
        (
            replace(
                row, daily={**row.daily, "C": Prints(np.zeros((1, 4)), np.zeros(1, dtype=np.int64))}
            ),
            "C's daily bars are shaped",
        ),
        (
            replace(row, extended={"B": Prints(np.zeros((1, 4)), np.zeros(1, dtype=np.int64))}),
            "B's extended bars are shaped",
        ),
        (
            replace(row, known=replace(row.known, values=np.zeros(5))),
            "the known outcomes' values are shaped",
        ),
        (
            replace(
                row,
                today={**row.today, "A": Slots(0, np.zeros((2, 5)), np.zeros((2, 1), np.int64))},
            ),
            r"A's today stamps are shaped \(2, 1\), and the header lays out one axis",
        ),
        (
            replace(
                row, daily={**row.daily, "C": Prints(np.zeros((1, 5)), np.zeros((), np.int64))}
            ),
            r"C's daily stamps are shaped \(\), and the header lays out one axis",
        ),
        (
            replace(row, known=replace(row.known, origins=row.known.origins.reshape(1, -1))),
            r"the known outcomes' origins are shaped \(1, 2\)",
        ),
    ):
        with pytest.raises(FeedError, match=wanted):
            Row.decode(shaped.encode(WIDE), WIDE)


def test_a_stream_ends_on_a_frame_s_boundary_and_is_refused_cut_inside_one() -> None:
    data = frame(b"header") + frame(b"") + frame(b"row")
    stream = io.BytesIO(data)
    assert [read_frame(stream) for _ in range(4)] == [b"header", b"", b"row", None]
    for cut in (data[:-1], data[:3], data[: len(frame(b"header")) + 2]):
        stream = io.BytesIO(cut)
        with pytest.raises(FeedError, match="ends inside a frame"):
            while read_frame(stream) is not None:
                pass
    assert LENGTH.size == 8


class Trickle(io.RawIOBase):
    """A pipe that hands over one byte a read."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def readable(self) -> bool:
        return True

    def read(self, size: int = -1) -> bytes:
        taken, self.data = self.data[:1], self.data[1:]
        return taken


def test_a_frame_handed_over_a_byte_at_a_time_reads_whole() -> None:
    stream = Trickle(frame(b"slow") + frame(b"x"))
    assert read_frame(stream) == b"slow"  # type: ignore[arg-type]
    assert read_frame(stream) == b"x"  # type: ignore[arg-type]
    assert read_frame(stream) is None  # type: ignore[arg-type]


def test_an_answer_is_one_float32_per_horizon_quantised_at_the_child() -> None:
    data = answer([1.0 / 3.0, 2, float("nan")], 3)
    assert len(data) == 12
    values = read_answer(data, 3)
    assert values.dtype == np.float32
    assert values[0] == np.float32(1.0 / 3.0) and float(values[0]) != 1.0 / 3.0
    assert np.isnan(values[2])
    for wrong in ([1.0, 2.0], [[1.0, 2.0, 3.0]], 1.0):
        with pytest.raises(ValueError, match="one per declared horizon, 3"):
            answer(wrong, 3)
    with pytest.raises(ValueError, match="an answer is 3 float32 values; read 8 bytes"):
        read_answer(data[:8], 3)
    assert struct.unpack("<3f", data)[1] == 2.0


def test_the_wire_and_the_history_import_no_engine() -> None:
    """The child imports both; neither may import the engine, the schemas or the panel."""
    script = (
        "import sys, kanso.forecast.wire, kanso.forecast.history\n"
        "loaded = [m for m in ('nautilus_trader', 'pydantic', 'yaml', 'kanso.schemas', "
        "'kanso.forecast.panel', 'kanso.data') if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True)
