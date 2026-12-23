"""What passes between a card's parent and the forecaster's child, in one place both sides use.

**The stream** on the child's standard input is a sequence of frames, each an unsigned
little-endian 64-bit length and that many bytes: the header first, then the forecaster's file
as its bytes, then one row per origin in order. The stream ends at a frame's boundary, which is
how the parent says it has no more origins; a stream cut inside a frame is refused
(`FeedError`), so a parent that died mid-write is never read as one that finished.

**The header** is JSON (`Header`): the span the child was asked for — the first and last
session's dates and the `[start, end)` in nanoseconds every read of the panel was clamped to —
the horizons, the slot and how many slots a row holds, the panel's grid as the hypothesis
spells it, the target instrument, the panel's instruments in its order, those of them whose bars
outside the sessions are sent and how long after a session's open its trade date ends, its daily
instruments, its signals as `(type, field)`, the naive library's admitted members, the seed and the
`Config` overrides.

**A row** (`Row`) is what had become public by origin `t`'s decision instant `τ_t` and was not sent
at `t − 1`, and nothing else: the session's date, scheduled open and close and decision instant; the
next `max(horizons)` sessions on the calendar as published in advance, never read from data; each
instrument's slots of session `t − 1` after `τ_{t−1}` (`tail`) and of session `t` up to `τ_t`
(`today`); each daily instrument's bars stamped in `(τ_{t−1}, τ_t]`, and the bars outside the
sessions of each instrument the panel keeps them for, stamped there too; the factor that restates
each instrument's panel price into the shares of `τ_t`; each signal as of `τ_t`; the outcomes whose
stamps lie in `(τ_{t−1}, τ_t]`; each naive member's forecasts at `t`; the target's partial proxy at
`t` and `σ̂_t`. `rows` cuts every row from a whole panel by that rule, so the parent writes nothing
it has not cut there; the child re-checks every row against the span and the instants before it
reads it (`kanso.forecast.child`). A row is a JSON head of scalars and array shapes, then the arrays
as raw little-endian bytes in a fixed order.

**An answer** is exactly `len(horizons)` little-endian float32 values on the answer
descriptor, the forecaster's values quantised at the child's boundary (`answer`): the parent
reads it back as float64, and what it scores is what the child wrote, byte for byte.

**Numpy only at import.** Both the parent and the child import this module; it imports numpy,
the standard library, `kanso.errors` and `kanso.forecast.targets`, and nothing of the engine.
"""

from __future__ import annotations

import json
import math
import struct
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import BinaryIO, Final, Protocol

import numpy as np
from numpy.typing import NDArray

from kanso.errors import PreconditionError
from kanso.forecast.targets import NO_STAMP, Bars, Outcomes, Signal

Array = NDArray[np.float64]
Ints = NDArray[np.int64]
Answer = NDArray[np.float32]

VERSION: Final = 2
"""The stream's format: a header that names another is refused."""

LENGTH: Final = struct.Struct("<Q")
"""A frame's length, ahead of its bytes."""

HEAD: Final = struct.Struct("<I")
"""A row's JSON head's length, ahead of the head."""

FIELDS: Final = 5
"""Open, high, low, close and volume: what a slot and a daily bar hold."""

ANSWER: Final = np.dtype("<f4")
"""An answer's values: little-endian float32."""

_DTYPES: Final = {"f8": np.dtype("<f8"), "i8": np.dtype("<i8")}


class FeedError(PreconditionError):
    """A stream the child refuses: cut mid-frame, malformed, or holding a point outside the
    span it was asked for or past the decision instant it was sent at. It carries no remedy:
    the parent cuts the same stream from the same panel every time, so a refused one is a
    defect of kanso's own that no command of the operator's mends, and starting the card again
    only cuts it again."""

    def __init__(self, message: str) -> None:
        super().__init__(f"forecast feed: {message}")


@dataclass(frozen=True)
class Header:
    """What the child is told once, before the forecaster's file and the first row."""

    first: date
    last: date
    start: int
    end: int
    horizons: tuple[int, ...]
    slot: int
    width: int
    grid: str
    target: str
    instruments: tuple[str, ...]
    extended: tuple[str, ...]
    evening: int
    daily: tuple[str, ...]
    signals: tuple[tuple[str, str], ...]
    naives: tuple[str, ...]
    seed: int
    config: Mapping[str, bool | int | float | str]

    @property
    def ahead(self) -> int:
        """How many of the calendar's next sessions a row names: the longest horizon."""
        return max(self.horizons)

    def encode(self) -> bytes:
        """The header as the stream carries it."""
        body = {
            "version": VERSION,
            "first": self.first.isoformat(),
            "last": self.last.isoformat(),
            "start": self.start,
            "end": self.end,
            "horizons": list(self.horizons),
            "slot": self.slot,
            "width": self.width,
            "grid": self.grid,
            "target": self.target,
            "instruments": list(self.instruments),
            "extended": list(self.extended),
            "evening": self.evening,
            "daily": list(self.daily),
            "signals": [list(key) for key in self.signals],
            "naives": list(self.naives),
            "seed": self.seed,
            "config": dict(self.config),
        }
        return json.dumps(body, sort_keys=True, allow_nan=False).encode("utf-8")

    @classmethod
    def decode(cls, data: bytes) -> Header:
        """A header from its bytes, refused unless it is one this version wrote."""
        try:
            body = json.loads(data.decode("utf-8"))
            if body.pop("version") != VERSION:
                raise FeedError(f"the header is not format {VERSION}")
            header = cls(
                first=date.fromisoformat(body.pop("first")),
                last=date.fromisoformat(body.pop("last")),
                start=int(body.pop("start")),
                end=int(body.pop("end")),
                horizons=tuple(int(h) for h in body.pop("horizons")),
                slot=int(body.pop("slot")),
                width=int(body.pop("width")),
                grid=str(body.pop("grid")),
                target=str(body.pop("target")),
                instruments=tuple(str(name) for name in body.pop("instruments")),
                extended=tuple(str(name) for name in body.pop("extended")),
                evening=int(body.pop("evening")),
                daily=tuple(str(name) for name in body.pop("daily")),
                signals=tuple((str(kind), str(field)) for kind, field in body.pop("signals")),
                naives=tuple(str(name) for name in body.pop("naives")),
                seed=int(body.pop("seed")),
                config=dict(body.pop("config")),
            )
        except FeedError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError) as failure:
            raise FeedError(f"the header does not decode: {failure}") from None
        if body:
            raise FeedError(f"the header holds what this version does not read: {sorted(body)}")
        if (
            not header.horizons
            or header.slot <= 0
            or header.width <= 0
            or header.target not in header.instruments
            or not header.start < header.end
            or not header.first <= header.last
        ):
            raise FeedError("the header states no span, slot or horizon, or its target is unread")
        if not set(header.extended) <= set(header.instruments) or (
            header.extended and header.evening <= header.slot * header.width
        ):
            raise FeedError(
                "the header's bars outside the sessions are of no instrument it names, or its "
                "trade dates end inside a session"
            )
        if header.horizons[0] < 1 or any(
            later <= earlier
            for earlier, later in zip(header.horizons, header.horizons[1:], strict=False)
        ):
            raise FeedError(
                f"the header's horizons {list(header.horizons)} are not strictly increasing "
                "whole sessions from 1"
            )
        return header


@dataclass(frozen=True, eq=False)
class Slots:
    """Consecutive slots of one session, from slot `first`: sessions' slots as `Bars` holds
    them, `ohlcv` slots × fields and `stamps` one per slot, `NO_STAMP` where empty."""

    first: int
    ohlcv: Array
    stamps: Ints


@dataclass(frozen=True, eq=False)
class Prints:
    """Daily bars, or bars outside the sessions: `ohlcv` bars × fields and each bar's
    `ts_init`."""

    ohlcv: Array
    stamps: Ints


@dataclass(frozen=True, eq=False)
class Known:
    """Outcomes newly known: each one's origin, horizon column, value and stamp."""

    origins: Ints
    columns: Ints
    values: Array
    stamps: Ints


@dataclass(frozen=True, eq=False)
class Row:
    """What origin `t` sends: everything that became public in `(τ_{t−1}, τ_t]`.

    `schedule` is the next `Header.ahead` sessions on the calendar as published in advance, as
    rows of (proleptic ordinal of the date, scheduled open, scheduled close); `tail` and `today`
    hold every panel instrument, `extended` each of `Header.extended`, `daily` every daily
    instrument and `basis` the panel's and the daily ones;
    `signal_values` and `signal_stamps` follow `Header.signals`; `naives` is members × horizons
    in `Header.naives` order; `partial` and `scale` are NaN where not defined.
    """

    day: date
    open: int
    close: int
    decision: int
    schedule: Ints
    tail: Mapping[str, Slots]
    today: Mapping[str, Slots]
    extended: Mapping[str, Prints]
    daily: Mapping[str, Prints]
    basis: Mapping[str, float]
    signal_values: Array
    signal_stamps: Ints
    known: Known
    naives: Array
    partial: float
    scale: float

    def encode(self, header: Header) -> bytes:
        """The row as the stream carries it, its instruments in the header's order."""
        arrays: list[NDArray[np.float64] | NDArray[np.int64]] = [self.schedule]
        for name in header.instruments:
            for slots in (self.tail[name], self.today[name]):
                arrays += [slots.ohlcv, slots.stamps]
        for name in header.extended:
            arrays += [self.extended[name].ohlcv, self.extended[name].stamps]
        for name in header.daily:
            arrays += [self.daily[name].ohlcv, self.daily[name].stamps]
        known = self.known
        arrays += [self.signal_values, self.signal_stamps]
        arrays += [known.origins, known.columns, known.values, known.stamps, self.naives]
        head = {
            "day": self.day.toordinal(),
            "open": self.open,
            "close": self.close,
            "decision": self.decision,
            "tail": [self.tail[name].first for name in header.instruments],
            "today": [self.today[name].first for name in header.instruments],
            "basis": [_number(self.basis[name]) for name in _based(header)],
            "partial": _number(self.partial),
            "scale": _number(self.scale),
            "arrays": [
                ["f8" if array.dtype.kind == "f" else "i8", list(array.shape)] for array in arrays
            ],
        }
        text = json.dumps(head, allow_nan=False).encode("utf-8")
        body = b"".join(
            np.ascontiguousarray(
                array, dtype=_DTYPES["f8" if array.dtype.kind == "f" else "i8"]
            ).tobytes()
            for array in arrays
        )
        return HEAD.pack(len(text)) + text + body

    @classmethod
    def decode(cls, data: bytes, header: Header) -> Row:
        """A row from its bytes, its arrays laid out as the header says they must be."""
        try:
            (size,) = HEAD.unpack_from(data)
            head = json.loads(data[HEAD.size : HEAD.size + size].decode("utf-8"))
            arrays = _arrays(data, HEAD.size + size, head["arrays"])
            pending = iter(arrays)
            schedule = next(pending)
            tail, today = {}, {}
            for name, first_tail, first_today in zip(
                header.instruments, head["tail"], head["today"], strict=True
            ):
                tail[name] = Slots(int(first_tail), next(pending), next(pending))
                today[name] = Slots(int(first_today), next(pending), next(pending))
            extended = {name: Prints(next(pending), next(pending)) for name in header.extended}
            daily = {name: Prints(next(pending), next(pending)) for name in header.daily}
            signal_values, signal_stamps = next(pending), next(pending)
            known = Known(next(pending), next(pending), next(pending), next(pending))
            naives = next(pending)
            if next(pending, None) is not None:
                raise ValueError("more arrays than the header lays out")
            row = cls(
                day=date.fromordinal(int(head["day"])),
                open=int(head["open"]),
                close=int(head["close"]),
                decision=int(head["decision"]),
                schedule=schedule,
                tail=tail,
                today=today,
                extended=extended,
                daily=daily,
                basis=dict(zip(_based(header), map(_real, head["basis"]), strict=True)),
                signal_values=signal_values,
                signal_stamps=signal_stamps,
                known=known,
                naives=naives,
                partial=_real(head["partial"]),
                scale=_real(head["scale"]),
            )
        except (ValueError, TypeError, KeyError, StopIteration, struct.error) as failure:
            raise FeedError(f"a row does not decode: {failure}") from None
        _laid_out(row, header)
        return row


def _based(header: Header) -> list[str]:
    """The instruments a row states a basis for: the panel's, then the daily ones it lacks."""
    return [*header.instruments, *(name for name in header.daily if name not in header.instruments)]


def _number(value: float) -> float | None:
    return None if math.isnan(value) else float(value)


def _real(value: float | None) -> float:
    return math.nan if value is None else float(value)


def _arrays(data: bytes, offset: int, layout: Sequence[Sequence[object]]) -> list[NDArray]:  # type: ignore[type-arg]
    """The arrays a row's head lays out, read off its bytes, each its own read-only copy."""
    arrays = []
    for code, shape in layout:
        dtype = _DTYPES[str(code)]
        dims = tuple(int(n) for n in shape)  # type: ignore[attr-defined]
        if any(n < 0 for n in dims):
            raise ValueError(f"a negative shape {dims}")
        count = math.prod(dims)
        size = count * dtype.itemsize
        if offset + size > len(data):
            raise ValueError("the row is shorter than its head says")
        array = np.frombuffer(data, dtype=dtype, count=count, offset=offset).reshape(dims)
        arrays.append(array.astype(dtype.newbyteorder("="), copy=True))
        offset += size
    if offset != len(data):
        raise ValueError("the row is longer than its head says")
    return arrays


def _laid_out(row: Row, header: Header) -> None:
    """Refuse a row whose arrays are not shaped as the header says every row's are."""
    shapes: list[tuple[str, tuple[int, ...], tuple[int, ...]]] = [
        ("the schedule", row.schedule.shape, (header.ahead, 3)),
        ("the signals", row.signal_values.shape, (len(header.signals),)),
        ("the signal stamps", row.signal_stamps.shape, (len(header.signals),)),
        ("the naive forecasts", row.naives.shape, (len(header.naives), len(header.horizons))),
    ]
    for name in header.instruments:
        for what, slots in (("tail", row.tail[name]), ("today", row.today[name])):
            count = _length(f"{name}'s {what} stamps", slots.stamps)
            shapes.append((f"{name}'s {what}", slots.ohlcv.shape, (count, FIELDS)))
            if not 0 <= slots.first <= slots.first + count <= header.width:
                raise FeedError(f"{name}'s {what} lies outside the {header.width} slots of a row")
    for what, sent in (("daily", row.daily), ("extended", row.extended)):
        for name, prints in sent.items():
            count = _length(f"{name}'s {what} stamps", prints.stamps)
            shapes.append((f"{name}'s {what} bars", prints.ohlcv.shape, (count, FIELDS)))
    count = _length("the known outcomes' origins", row.known.origins)
    for what, array in (
        ("columns", row.known.columns),
        ("values", row.known.values),
        ("stamps", row.known.stamps),
    ):
        shapes.append((f"the known outcomes' {what}", array.shape, (count,)))
    for what, shape, wanted in shapes:
        if shape != wanted:
            raise FeedError(f"{what} are shaped {shape}, and the header lays out {wanted}")


def _length(what: str, array: NDArray) -> int:  # type: ignore[type-arg]
    """How many entries a one-axis array holds, and an array of any other shape refused."""
    if array.ndim != 1:
        raise FeedError(f"{what} are shaped {array.shape}, and the header lays out one axis")
    return len(array)


def frame(payload: bytes) -> bytes:
    """One frame of the stream: its length, then its bytes."""
    return LENGTH.pack(len(payload)) + payload


def read_frame(stream: BinaryIO) -> bytes | None:
    """The next frame's bytes, `None` at the stream's end on a frame's boundary, and a stream
    cut inside a frame refused."""
    prefix = _exactly(stream, LENGTH.size, allow_end=True)
    if prefix is None:
        return None
    (size,) = LENGTH.unpack(prefix)
    payload = _exactly(stream, size, allow_end=False)
    assert payload is not None
    return payload


def _exactly(stream: BinaryIO, size: int, *, allow_end: bool) -> bytes | None:
    chunks: list[bytes] = []
    wanted = size
    while wanted:
        chunk = stream.read(wanted)
        if not chunk:
            if allow_end and wanted == size:
                return None
            raise FeedError("the stream ends inside a frame, so the parent did not finish it")
        chunks.append(chunk)
        wanted -= len(chunk)
    return b"".join(chunks)


def answer(values: object, horizons: int) -> bytes:
    """A forecaster's values as the answer descriptor carries them: exactly `horizons` numbers,
    quantised to float32."""
    array = np.asarray(values, dtype=np.float64)
    if array.shape != (horizons,):
        raise ValueError(
            f"forecast returned {array.shape[0] if array.ndim == 1 else array.shape} values; "
            f"it returns one per declared horizon, {horizons}"
        )
    return array.astype(ANSWER).tobytes()


def read_answer(data: bytes, horizons: int) -> Answer:
    """An answer's float32 values from its bytes."""
    if len(data) != horizons * ANSWER.itemsize:
        raise ValueError(f"an answer is {horizons} float32 values; read {len(data)} bytes")
    return np.frombuffer(data, dtype=ANSWER).astype(np.float32)


class Daily(Protocol):
    """A daily instrument as the panel holds it (`kanso.forecast.panel.Daily`)."""

    @property
    def ohlcv(self) -> Array: ...

    @property
    def stamps(self) -> Ints: ...

    @property
    def seen(self) -> Ints: ...


class Panel(Protocol):
    """What `rows` reads of a decision panel (`kanso.forecast.panel.Panel`)."""

    @property
    def days(self) -> tuple[date, ...]: ...

    @property
    def bars(self) -> Mapping[str, Bars]: ...

    @property
    def daily(self) -> Mapping[str, Daily]: ...

    @property
    def signals(self) -> Mapping[tuple[str, str], Signal]: ...


def rows(
    header: Header,
    panel: Panel,
    outcomes: Outcomes,
    naives: Array,
    scale: Array,
    basis: Mapping[str, Array],
    schedule: Ints,
) -> Iterator[Row]:
    """Every origin's row, in order, cut from a whole panel by what became public in
    `(τ_{t−1}, τ_t]`.

    `outcomes` is the target over the whole panel, `naives` sessions × members × horizons,
    `scale` and every `basis` series one value per session, and `schedule` sessions ×
    `Header.ahead` × (ordinal, open, close), the calendar's sessions after each origin.
    """
    target = panel.bars[header.target]
    stamps = outcomes.stamps.ravel()
    order = np.argsort(stamps, kind="stable")
    ordered = stamps[order]
    partial = np.full(len(panel.days), np.nan) if outcomes.partial is None else outcomes.partial
    width = outcomes.y.shape[1]
    previous = -1
    for t, day in enumerate(panel.days):
        decision = int(target.decisions[t])
        lo = int(np.searchsorted(ordered, previous, side="right"))
        hi = int(np.searchsorted(ordered, decision, side="right"))
        picked = order[lo:hi]
        picked = picked[stamps[picked] != NO_STAMP]
        known = Known(
            origins=(picked // width).astype(np.int64),
            columns=(picked % width).astype(np.int64),
            values=outcomes.y.ravel()[picked].astype(np.float64),
            stamps=stamps[picked].astype(np.int64),
        )
        tail = {
            name: _cut(bars, t - 1, _sent(bars, t - 1), bars.ohlcv.shape[1])
            for name, bars in panel.bars.items()
        }
        today = {name: _cut(bars, t, 0, _sent(bars, t)) for name, bars in panel.bars.items()}
        extended = {}
        for name in header.extended:
            outside = panel.bars[name].extended
            assert outside is not None  # the header names the instruments the panel keeps them for
            edges = np.searchsorted(outside.stamps, (previous, decision), side="right")
            extended[name] = Prints(outside.ohlcv[slice(*edges)], outside.stamps[slice(*edges)])
        daily = {}
        for name, held in panel.daily.items():
            seen = slice(int(held.seen[t - 1]) if t else 0, int(held.seen[t]))
            daily[name] = Prints(held.ohlcv[seen], held.stamps[seen])
        values = [panel.signals[key] for key in header.signals]
        yield Row(
            day=day,
            open=int(target.opens[t]),
            close=int(target.closes[t]),
            decision=decision,
            schedule=schedule[t],
            tail=tail,
            today=today,
            extended=extended,
            daily=daily,
            basis={name: float(series[t]) for name, series in basis.items()},
            signal_values=np.array([signal.values[t] for signal in values], dtype=np.float64),
            signal_stamps=np.array([signal.stamps[t] for signal in values], dtype=np.int64),
            known=known,
            naives=naives[t],
            partial=float(partial[t]),
            scale=float(scale[t]),
        )
        previous = decision


def _sent(bars: Bars, t: int) -> int:
    """How many of session `t`'s slots end at or before its decision instant."""
    return int((bars.decisions[t] - bars.opens[t]) // bars.slot) if t >= 0 else 0


def _cut(bars: Bars, t: int, first: int, last: int) -> Slots:
    """Session `t`'s slots `first` up to `last`; none before the first session."""
    if t < 0:
        return Slots(0, np.empty((0, FIELDS)), np.empty(0, dtype=np.int64))
    return Slots(first, bars.ohlcv[t, first:last], bars.stamps[t, first:last])
