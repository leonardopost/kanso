"""The forecaster's child: it reads one card's stream, calls the forecaster at every origin, and
writes each answer back before the parent sends the next row.

`main(argv)` takes the answer descriptor and the parent's pid. It ends itself once the parent
is gone (`kanso.supervise.end_with`), reads the header and the forecaster's file off its
standard input (`kanso.forecast.wire`), loads the file from its bytes as a card's child loads a
strategy (`kanso.supervise.module_of`), seeds `random` and numpy's global generator from the
header's seed, and then, for each row in turn: checks it against the span it was asked for and
the rows before it (`check`), hands it to `History`, calls `forecast(history, state, config)`
and writes the answer — `len(horizons)` float32 values — to the descriptor. `state` is a
dictionary that starts empty and persists across the card's origins; `config` is the file's
`Config` built with the header's overrides, or `None` where the file declares none.

**Every row is checked before anything reads it**, as a card's child checks every point against
the window it was asked for: its date lies inside the span and is a session the row before it
named ahead, opening at the named open and closing no later than the named close, or one after
every session it named (the sessions named are the calendar as published in advance, and the
exchanges can close one of them, or close it early, by an order of their own, which the child
cannot tell from a dropped row: `kanso.data.closures.Calendar.ordered`); its open, decision and
close are a session on the slot grid; every stamp in it lies inside the span's `[start, end)`
and was public by the row's decision instant and not by the one before it — the previous
session's slots after its decision, today's slots up to this one, the daily bars, the signals
and the outcomes; and each outcome is of an origin `s` before this one, `t`, at a declared
horizon `h` with `s + h ≤ t`, since no outcome reads less than session `s + h`'s first bar. A
row that breaks any of these is refused (`kanso.forecast.wire.FeedError`) and the child exits 2
with the refusal on its standard error; nothing after it is read. The check reads only what the
child holds and the forecaster never reaches: its own header, decoded apart from the one
`History` holds, the row before, and its own count of the origins answered.

**Exit codes**: 0 once the stream ends at a frame's boundary; 2 on a refused stream, and only
then, since a refusal is the child's own reading of what the parent sent; 1 when anything the
forecaster's file runs fails, however it fails — an exception, `SystemExit` with any code, or a
`FeedError` of its own making — and when its answer fails, with the traceback on standard error;
and `kanso.supervise.ORPHANED`, 3, once the parent is gone. So a forecaster's failure is never
read as the parent's, and a forecaster that ends its own child early never as a stream answered
to its end.

**No engine**: the child imports the standard library, numpy, `kanso.errors`,
`kanso.supervise` and the forecast modules a forecaster's history reads — never
`nautilus_trader`, so nothing of the engine is in a forecaster's reach. `BOOTSTRAP` is the
program a parent hands the interpreter to start it.
"""

from __future__ import annotations

import contextlib
import os
import random
import sys
import threading
import traceback
from collections.abc import Callable, Sequence
from datetime import date
from typing import Final

import numpy as np

from kanso.forecast.history import History
from kanso.forecast.targets import NO_STAMP
from kanso.forecast.wire import ANSWER, FeedError, Header, Ints, Row, answer, read_frame
from kanso.supervise import end_with, module_of

BOOTSTRAP: Final = (
    "import sys; from kanso.forecast.child import main; raise SystemExit(main(sys.argv[1:]))"
)
"""What the interpreter runs to start the child, with the descriptor and the pid after it."""

CRASHED: Final = 1
"""The exit code of a forecaster, its file or its answer failing."""

REFUSED: Final = 2
"""The exit code of a refused stream."""

SEED_MODULUS: Final = 2**32
"""numpy's global generator takes a seed below this."""


def main(argv: Sequence[str]) -> int:
    """Run one card's stream: `argv` is the answer descriptor and the parent's pid."""
    descriptor, parent = int(argv[0]), int(argv[1])
    threading.Thread(
        target=end_with, args=(parent,), name="kanso-forecast-parent", daemon=True
    ).start()
    stream = sys.stdin.buffer
    try:
        written = _required(read_frame(stream), "the header")
        header = Header.decode(written)
        source = _required(read_frame(stream), "the forecaster's file")
    except FeedError as refused:
        return _refuse(refused)
    random.seed(header.seed)
    np.random.seed(header.seed % SEED_MODULUS)
    try:
        forecast, config = _loaded(source, header)
        history = History(Header.decode(written))
    except BaseException:
        return _crash()
    state: dict[str, object] = {}
    previous: Row | None = None
    origin = 0
    while True:
        try:
            payload = read_frame(stream)
            if payload is None:
                return 0
            row = Row.decode(payload, header)
            check(header, row, previous, origin)
        except FeedError as refused:
            return _refuse(refused)
        try:
            history._take(row)
            data = answer(forecast(history, state, config), len(header.horizons))
            history._answered(np.frombuffer(data, dtype=ANSWER))
        except BaseException:
            return _crash()
        _write(descriptor, data)
        previous, origin = row, origin + 1


def _loaded(source: bytes, header: Header) -> tuple[Callable[..., object], object]:
    """The file's `forecast`, and its `Config` built with the header's overrides or `None`."""
    module = module_of(source, "forecast")
    forecast = module.forecast
    declared = getattr(module, "Config", None)
    if declared is None and header.config:
        raise ValueError(
            f"the hypothesis sets {sorted(header.config)} and the file declares no Config"
        )
    return forecast, None if declared is None else declared(**header.config)


def _refuse(refused: FeedError) -> int:
    sys.stderr.write(f"{refused.message}\n")
    return REFUSED


def _crash() -> int:
    """Report the failure being handled, whatever its own printing raises, and exit 1."""
    try:
        traceback.print_exc()
    except BaseException:
        with contextlib.suppress(BaseException):
            sys.stderr.write("the forecaster failed, and printing its failure failed too\n")
    return CRASHED


def _required(payload: bytes | None, what: str) -> bytes:
    if payload is None:
        raise FeedError(f"the stream ends before {what}")
    return payload


def _write(descriptor: int, data: bytes) -> None:
    """All of `data` to the descriptor, however the pipe takes it."""
    view = memoryview(data)
    while view:
        view = view[os.write(descriptor, view) :]


def check(header: Header, row: Row, previous: Row | None, origin: int) -> None:
    """Refuse a row that is not origin `origin`'s inside the span, or that holds a point not
    public by its decision instant or public by the previous row's."""
    day, decision = row.day, row.decision
    if not header.first <= day <= header.last:
        raise FeedError(
            f"a row of {day} lies outside the span {header.first}..{header.last} the child "
            "was asked for"
        )
    if previous is not None:
        named = {
            int(ordinal): (int(opens), int(closes)) for ordinal, opens, closes in previous.schedule
        }
        hours = named.get(day.toordinal())
        skipped = hours is None and day.toordinal() <= max(named)
        moved = hours is not None and (row.open != hours[0] or row.close > hours[1])
        if skipped or moved:
            raise FeedError(
                f"the row of {day} is no session the row of {previous.day} named ahead, nor one "
                "after them"
            )
    span = row.close - row.open
    if (
        not row.open < decision < row.close
        or (decision - row.open) % header.slot
        or span % header.slot
        or span // header.slot > header.width
    ):
        raise FeedError(f"the row of {day} is no session on the slot grid with its decision")
    sent = (decision - row.open) // header.slot
    after = header.start - 1 if previous is None else previous.decision
    for name in header.instruments:
        today, tail = row.today[name], row.tail[name]
        if today.first != 0 or len(today.stamps) != sent:
            raise FeedError(f"{name}'s slots of {day} are not those before its decision")
        _slotted(
            header, f"{name}'s slots of {day}", today.stamps, row.open, 0, header.start, decision
        )
        if previous is None:
            if len(tail.stamps):
                raise FeedError(f"the first row of {day} sends {name}'s slots of no session")
            continue
        held = (previous.decision - previous.open) // header.slot
        if tail.first != held or tail.first + len(tail.stamps) != header.width:
            raise FeedError(
                f"{name}'s slots of {previous.day} sent at {day} are not those after its decision"
            )
        _slotted(
            header,
            f"{name}'s slots of {previous.day}",
            tail.stamps,
            previous.open,
            tail.first,
            previous.decision + 1,
            previous.close,
        )
    for what, given in (("daily bars", row.daily), ("bars outside the sessions", row.extended)):
        for name, prints in given.items():
            if np.any(np.diff(prints.stamps) < 0):
                raise FeedError(f"{name}'s {what} sent at {day} are out of order")
            _within(header, f"{name}'s {what} at {day}", prints.stamps, after, decision)
    closed = header.start - 1 if previous is None else previous.close
    for name, prints in row.extended.items():
        if np.any((prints.stamps <= closed) | (prints.stamps > row.open)):
            raise FeedError(
                f"{name}'s bars outside the sessions sent at {day} hold one of a session"
            )
    _within(
        header,
        f"a signal at {day}",
        row.signal_stamps[row.signal_stamps != NO_STAMP],
        header.start - 1,
        decision,
    )
    known = row.known
    _within(header, f"an outcome sent at {day}", known.stamps, after, decision)
    if np.any((known.origins < 0) | (known.origins >= origin)):
        raise FeedError(f"an outcome sent at {day} is of an origin not before it")
    if np.any((known.columns < 0) | (known.columns >= len(header.horizons))):
        raise FeedError(f"an outcome sent at {day} is of no declared horizon")
    if np.any(known.origins + np.asarray(header.horizons)[known.columns] > origin):
        raise FeedError(
            f"an outcome sent at {day} is of a session that has not opened: origin s at "
            f"horizon h is known at origin s + h at the earliest, and this is origin {origin}"
        )
    ahead = [int(value) for value in row.schedule[:, 0]]
    opens, closes = row.schedule[:, 1], row.schedule[:, 2]
    if (
        ahead[0] <= day.toordinal()
        or ahead[-1] > date.max.toordinal()
        or np.any(np.diff(ahead) <= 0)
        or np.any(opens >= closes)
        or opens[0] <= row.close
        or np.any(opens[1:] <= closes[:-1])
    ):
        raise FeedError(f"the sessions the row of {day} names next are no calendar after it")


def _slotted(
    header: Header, what: str, stamps: Ints, opens: int, first: int, earliest: int, latest: int
) -> None:
    """Refuse a slot's stamp outside the slot it is sent in or outside `[earliest, latest]`."""
    present = stamps != NO_STAMP
    ends = opens + header.slot * (first + 1 + np.arange(len(stamps)))
    if np.any(present & ((stamps <= ends - header.slot) | (stamps > ends))):
        raise FeedError(f"{what}: a bar is sent in a slot its ts_init does not fall in")
    _within(header, what, stamps[present], earliest - 1, latest)


def _within(header: Header, what: str, stamps: Ints, after: int, latest: int) -> None:
    """Refuse a stamp outside the span, at or before `after`, or after `latest`."""
    outside = (stamps < header.start) | (stamps >= header.end)
    if np.any(outside):
        ts = int(stamps[outside][0])
        raise FeedError(
            f"{what}: a point published at {ts} lies outside the requested span "
            f"{header.start}..{header.end}"
        )
    early = (stamps <= after) | (stamps > latest)
    if np.any(early):
        ts = int(stamps[early][0])
        raise FeedError(
            f"{what}: a point published at {ts} lies outside ({after}, {latest}], what became "
            "public by the instant it was sent at and not by the row before"
        )
