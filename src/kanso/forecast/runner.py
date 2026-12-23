"""The forecast runner: one forecaster answered over a decision panel, in lock-step, by a child
that holds no catalog, and the answers handed back as a `ForecastRun`.

**`card(request)`** answers the research window and nothing else. It refuses, before anything
starts, a window that is not the hypothesis's research window — through the embargo the engine
runner keeps (`kanso.nautilus.backtest._research_only`, which reads only a request's `hyp` and
`window`) — and a panel whose reads reach past the research window's end, `[…, research end + 1
00:00Z)` being the furthest a research panel reads. Where the span the child is asked for ends is
read off the hypothesis, never off the panel: it runs from the panel's first session to the
research window's end. A reference that is not of the hypothesis's target, of the request's
window or of the panel streamed is a caller's mistake and is refused as one.

**`stream(panel, reference, source, config, span)`** runs one lock-step stream: `card` calls it,
and besides `card` only certification may, over a panel it builds to the certification window's
end, and the live forecast, over a panel of the sealed catalog (`kanso.forecast.seal`); no other
module names it (`tests/forecast/test_isolation.py`).
The span must start at the panel's first session and end inside the panel's reads; the sessions
up to its last are streamed, and only those are answered.

**Lock-step.** The child (`kanso.forecast.child`) is handed the header, the forecaster's file
and then one row per origin on its standard input (`kanso.forecast.wire`), and writes each
answer to a pipe of its own. The stream is a generator the watch pulls a record at a time
between its polls (`kanso.nautilus.backtest._Feed`): it writes row `t` only once it has read
answer `t − 1` off the pipe, so no point public after `τ_t` is ever written before the child
answered at `t`, and while it waits it polls the pipe for up to `POLL_S` and yields nothing,
which keeps the watch's wall-time, memory, stop and `wanted` checks running between its waits.
On its first step — which the watch takes once the child has started — it closes this process's
copy of the pipe's write end, so the pipe reads its end the moment the child exits, however it
exits. After the last row the stream ends, the child answers it and exits, and what the pipe
still holds is read.

**The boundary.** The child runs model-written code, so what contains it is this module's: it
starts in a session of its own under the watch (`backtest.watched`), with the environment
allow-list a card's child starts with (`backtest.child_env`) — no catalog path, no credential,
no workspace variable — and its working directory an empty room made for it outside the
workspace, under the system's temporary directory, removed once it has exited. The room is named
for this process (`kanso-forecast-<pid>-…`), and every stream first removes the rooms of
processes no longer running, so a room a killed process left — one killed before it could remove
its own — goes at the next stream on the host. It inherits the
answer pipe's write end (`backtest.handed_down`), the descriptors the process already hands
down, and no other; it ends itself once this process is gone (`kanso.supervise.end_with`); and
the watch kills its process group at the request's wall-time or memory bound. A stop, a drain and
a `wanted` check that refuses are the engine runner's, handled as a card's: each refuses a card
before its child starts; a stop and a refusing check kill a running child at the watch's next
poll and are asked again once it has exited, and a drain lets it answer to its end.

**What comes back.** A `ForecastResult`: the `ForecastRun` — every streamed origin's decision
instant, the reference's scored flags at them, the answers as the float32 the child wrote, and
the reference's sha — its wall time and the child's peak resident memory. A child that crashed,
was killed or ended short is a crash result carrying an empty run and the reason: the watch's
`budget` or `memory`, `exception` for the forecaster's own failure (the child's exit 1) with the
tail of its standard error, `died` for a child that ended without answering every row or wrote
more than it was asked — once it has, the pipe is read no further and the stream ends, so what
it goes on writing costs this process nothing and the watch's bounds end it; and `answer` for an
answer at an origin the reference scores that is not finite and inside the loss's domain, naming
the origin's date, the horizon and the value.
A child that refused the stream (exit 2) read a row this module cut wrongly, which is kanso's
defect and never the forecaster's, so it is raised rather than recorded.

**The seed** is struck from the snapshot the run is pinned to and the forecaster's sha
(`seed_of`), so the same bytes on the same data answer the same, byte for byte.

**`tunable(source, config)`** reads the numeric fields a forecaster's `Config` declares, at the
values a card with those overrides runs them at, off the file's syntax tree and never by running
it, for the plateau gates to move; `moved(answer, remedy)` is the re-run they are moved through,
whatever answers: a crash of the forecaster's own (`exception`, `answer`) is raised as
`MovedRunError`, a move that kept nothing, and any other crash refused as no verdict on the move.
`rerun(request)` is that over `card` with the moved `Config`, what `research_plateau` moves a
card through. It answers the research window alone, so it is no re-run for `param_plateau`, which
scores the certification window: that one is struck over certification's own stream.

NautilusTrader facts relied on (nautilus_trader 1.231.0): none of the engine's API. This module
imports `kanso.nautilus.backtest` for its supervision alone — the watch, the descriptors it
hands down, the environment allow-list, the stop, the drain and the `wanted` checks — and the
child it starts never imports the engine.
"""

from __future__ import annotations

import ast
import contextlib
import hashlib
import itertools
import os
import select
import shutil
import sys
import tempfile
from bisect import bisect_right
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Final

import numpy as np

from kanso.criteria.context import MovedRunError
from kanso.criteria.run import ForecastRun, day_of, midnight_ns
from kanso.criteria.skill import sha_of
from kanso.errors import PreconditionError
from kanso.forecast import naive, targets, wire
from kanso.forecast.child import BOOTSTRAP, CRASHED, REFUSED
from kanso.forecast.losses import LOSSES
from kanso.forecast.panel import Panel
from kanso.forecast.reference import Reference
from kanso.nautilus import backtest
from kanso.schemas import Hypothesis

Setting = bool | int | float | str
"""A `Config` override as the header carries it."""

ANSWER: Final = "answer"
"""The crash reason of an answer at a scored origin that is not finite and inside the loss's
domain."""

READ_BYTES: Final = 64 * 1024
"""The most of the answer pipe one read takes."""

ROOM: Final = "kanso-forecast-"
"""The prefix of a stream's room under the system's temporary directory, the pid of the process
that made it after it."""


@dataclass(frozen=True)
class ForecastRequest:
    """One card of a forecaster: the hypothesis and the window asked for, which must be its
    research window; the forecaster's file; the research panel and the reference over it; the
    snapshot the run is pinned to, which the seed is struck from; the `Config` overrides; and
    the child's wall-time and memory bounds, `None` for none."""

    hyp: Hypothesis
    window: tuple[date, date]
    source: bytes
    panel: Panel
    reference: Reference
    snapshot_id: str
    config: Mapping[str, Setting] = field(default_factory=dict)
    budget_s: float | None = None
    mem_cap_gb: float | None = None


@dataclass(frozen=True)
class ForecastResult:
    """What one stream produced and what it cost: the run, its wall time and the child's peak
    resident memory, and for a crash the reason and the tail of what the child said. A crash
    carries an empty run of the reference's window, so a caller never special-cases its
    shape."""

    run: ForecastRun
    wall_s: float
    peak_mem_gb: float
    crashed: bool = False
    reason: str | None = None
    traceback_tail: str | None = None


def research(hyp: Hypothesis) -> tuple[date, date]:
    """The hypothesis's research window: the one window a card answers and a research panel
    is built over."""
    return hyp.windows.research.start, hyp.windows.research.end


def seed_of(snapshot_id: str, source: bytes) -> int:
    """The card's seed: the first eight bytes of the sha256 of the snapshot id and the
    forecaster's sha, and of nothing else."""
    sha = hashlib.sha256(source).hexdigest()
    return int.from_bytes(hashlib.sha256(f"{snapshot_id}\n{sha}".encode()).digest()[:8], "big")


def card(request: ForecastRequest) -> ForecastResult:
    """The forecaster answered over the research panel, every origin from the panel's first
    session to the research window's end."""
    backtest._research_only(request)
    hyp, panel, reference = request.hyp, request.panel, request.reference
    end = research(hyp)[1]
    if panel.span[1] > midnight_ns(end + timedelta(days=1)):
        raise PreconditionError(
            f"panel: it reads to {day_of(panel.span[1] - 1)}, past {end}, the research "
            f"window's end of {hyp.id}; a card is answered over research data only, because "
            "the embargo keeps the window that judges a forecaster out of the loop that writes it"
        )
    if hyp.forecast is None:
        raise ValueError(f"card: {hyp.id} declares no forecast")
    target = targets.resolve(hyp.forecast)
    if reference.window != request.window or reference.target != targets.digest(target):
        raise ValueError(
            f"card: the reference is of another target or window than {hyp.id}'s research one"
        )
    if tuple(reference.naives) != naive.offered(target):
        raise ValueError(
            "card: the reference's naive members are not those the library offers its target"
        )
    return stream(
        panel,
        reference,
        request.source,
        request.config,
        (panel.days[0], end),
        seed=seed_of(request.snapshot_id, request.source),
        budget_s=request.budget_s,
        mem_cap_gb=request.mem_cap_gb,
    )


def stream(
    panel: Panel,
    reference: Reference,
    source: bytes,
    config: Mapping[str, Setting],
    span: tuple[date, date],
    *,
    seed: int,
    budget_s: float | None = None,
    mem_cap_gb: float | None = None,
) -> ForecastResult:
    """One lock-step stream of `panel`'s sessions from its first to `span`'s last, answered by
    the forecaster `source` with `config` and scored against `reference`'s flags."""
    first, last = span
    if (
        first != panel.days[0]
        or last < first
        or midnight_ns(last + timedelta(days=1)) > panel.span[1]
    ):
        raise ValueError(
            f"stream: the span {first}..{last} does not start at the panel's first session, "
            f"{panel.days[0]}, and end inside its reads"
        )
    if reference.panel_sha != panel.sha:
        raise ValueError("stream: the reference was struck on another panel")
    count = bisect_right(panel.days, last)
    header = _header(panel, reference, span, seed, config)
    backtest._refuse_if_interrupted()
    _sweep()
    base = Path(tempfile.mkdtemp(prefix=f"{ROOM}{os.getpid()}-"))
    reader, writer = os.pipe()
    held = [writer]
    try:
        room = base / "room"
        room.mkdir()
        errors = base / "stderr.txt"
        answers = _Answers(reader, len(reference.horizons), count)
        feed = _feed(header, source, _rows(header, panel, reference, count), answers, held)
        ended: list[int] = []
        with backtest.handed_down(writer):
            breach, peak_gb, wall_s = backtest.watched(
                [sys.executable, "-c", BOOTSTRAP, str(writer), str(os.getpid())],
                cwd=room,
                errors=errors,
                env=backtest.child_env(),
                budget_s=budget_s,
                mem_cap_gb=mem_cap_gb,
                feed=feed,
                exited=ended.append,
            )
        if breach == backtest.INTERRUPTED:
            raise backtest._interrupted()
        backtest._refuse_if_unwanted()  # the child may have exited after the watch last asked
        _close(held)
        answers.drain()
        tail = backtest._tail(errors.read_text(encoding="utf-8", errors="replace"))
        return _result(reference, count, answers, ended, breach, peak_gb, wall_s, tail)
    finally:
        _close(held)
        os.close(reader)
        shutil.rmtree(base, ignore_errors=True)


def _sweep() -> None:
    """Remove the room of every stream whose process is no longer running."""
    for left in Path(tempfile.gettempdir()).glob(f"{ROOM}*-*"):
        pid = left.name.removeprefix(ROOM).split("-", 1)[0]
        if pid.isdigit() and not _running(int(pid)):
            shutil.rmtree(left, ignore_errors=True)


def _running(pid: int) -> bool:
    """Whether a process with this id runs: one this user may not signal runs too."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _header(
    panel: Panel,
    reference: Reference,
    span: tuple[date, date],
    seed: int,
    config: Mapping[str, Setting],
) -> wire.Header:
    """What the child is told before the first row: the span, the panel's layout, the members
    the reference holds — the library's offer for the target, which `History.naives` returns —
    the seed and the overrides."""
    bars = panel.bars[panel.target]
    outside = {n: held.extended for n, held in panel.bars.items() if held.extended is not None}
    evenings = [int(held.ends[0] - bars.opens[0]) for held in outside.values()]
    return wire.Header(
        first=span[0],
        last=span[1],
        start=midnight_ns(span[0]),
        end=midnight_ns(span[1] + timedelta(days=1)),
        horizons=reference.horizons,
        slot=bars.slot,
        width=bars.ohlcv.shape[1],
        grid=panel.grid,
        target=panel.target,
        instruments=tuple(panel.bars),
        extended=tuple(outside),
        evening=max(evenings, default=0),
        daily=tuple(panel.daily),
        signals=tuple(panel.signals),
        naives=tuple(reference.naives),
        seed=seed,
        config=dict(config),
    )


def _rows(header: wire.Header, panel: Panel, reference: Reference, count: int) -> Iterator[bytes]:
    """The first `count` rows of the panel, each as the frame the stream carries."""
    members = np.stack(
        [reference.naives[name].astype(np.float64) for name in header.naives], axis=1
    )
    cut = wire.rows(
        header,
        panel,
        targets.Outcomes(reference.y, reference.stamps, reference.partial),
        members,
        targets.scale(panel.bars[panel.target]),
        panel.basis,
        panel.schedule,
    )
    for row in itertools.islice(cut, count):
        yield wire.frame(row.encode(header))


def _feed(
    header: wire.Header,
    source: bytes,
    rows: Iterator[bytes],
    answers: _Answers,
    held: list[int],
) -> Iterator[bytes]:
    """The stream as the watch pulls it: the header, the file, and each row once the answer
    before it is read, nothing yielded while the stream waits for one."""
    _close(held)  # the first step: the child has started and holds its own copy
    yield wire.frame(header.encode())
    yield wire.frame(source)
    for t, row in enumerate(rows):
        while answers.count < t:
            if answers.ended:
                return
            answers.poll(backtest.POLL_S)
            if answers.count < t:
                yield b""
        yield row


def _close(held: list[int]) -> None:
    """Close this process's copy of the pipe's write end, once."""
    while held:
        os.close(held.pop())


class _Answers:
    """The child's answers off the pipe's read end, as they arrive: every byte read, how many
    whole answers that is, and whether the pipe has ended — at its end, or once it has given
    more than the answers to every row, after which nothing more is read, so a child that writes
    without end holds this process to no more than one read past them."""

    def __init__(self, descriptor: int, horizons: int, rows: int) -> None:
        self._descriptor = descriptor
        self._horizons = horizons
        self._size = horizons * wire.ANSWER.itemsize
        self._limit = rows * self._size
        self._ready = select.poll()  # not `select.select`, which refuses a descriptor past 1023
        self._ready.register(descriptor, select.POLLIN)
        self.data = bytearray()
        self.ended = False

    @property
    def count(self) -> int:
        """How many whole answers have been read."""
        return len(self.data) // self._size

    def poll(self, timeout: float) -> None:
        """Read what the pipe holds, waiting up to `timeout` for some."""
        if self._ready.poll(timeout * 1_000):
            self._take(os.read(self._descriptor, READ_BYTES))

    def drain(self) -> None:
        """Read what the pipe still holds once the child has exited, never waiting."""
        os.set_blocking(self._descriptor, False)
        with contextlib.suppress(BlockingIOError):  # a process the child left holds a copy
            while not self.ended:
                self._take(os.read(self._descriptor, READ_BYTES))

    def _take(self, chunk: bytes) -> None:
        self.data += chunk
        self.ended = not chunk or len(self.data) > self._limit

    def values(self) -> wire.Answer:
        """Every answer read, origins × horizons, as the float32 the child wrote."""
        return np.frombuffer(bytes(self.data), dtype=wire.ANSWER).reshape(-1, self._horizons)


def _result(
    reference: Reference,
    count: int,
    answers: _Answers,
    ended: list[int],
    breach: str | None,
    peak_gb: float,
    wall_s: float,
    tail: str | None,
) -> ForecastResult:
    """The run the child answered, or the crash that ended it."""
    width = len(reference.horizons)

    def crashed(reason: str, said: str | None) -> ForecastResult:
        empty = ForecastRun(
            window=reference.window,
            origins_ns=(),
            scored=(),
            horizons=reference.horizons,
            forecasts=np.empty((0, width), dtype=np.float32),
            reference_sha=sha_of(reference),
        )
        return ForecastResult(empty, wall_s, peak_gb, True, reason, said)

    if breach is not None:
        return crashed(breach, tail)
    code = ended[0]
    if code == REFUSED:
        raise PreconditionError(
            f"the forecaster's child refused the stream the runner wrote it, which is a defect "
            f"of kanso's and not of the forecaster: {tail}"
        )
    if code == CRASHED:
        return crashed(backtest.EXCEPTION, tail)
    expected = count * width * wire.ANSWER.itemsize
    if code != 0 or len(answers.data) != expected:
        said = (
            f"the child exited {code} having written {len(answers.data)} bytes of answers to "
            f"{count} rows, {expected} bytes"
        )
        return crashed(backtest.DIED, said if tail is None else f"{tail}\n{said}")
    values = answers.values()
    rule = LOSSES[reference.loss]
    scored = reference.scored[:count]
    outside = scored[:, None] & ~rule.inside(values.astype(np.float64))
    if outside.any():
        at, column = (int(index) for index in np.argwhere(outside)[0])
        return crashed(
            ANSWER,
            f"answered {float(values[at, column])!r} at {reference.days[at]} for "
            f"{reference.horizons[column]} session(s) ahead, an origin the reference scores, and "
            f"a forecast there is finite and inside the {reference.loss} loss's domain, "
            f"{rule.domain}",
        )
    run = ForecastRun(
        window=reference.window,
        origins_ns=tuple(reference.decisions[:count].tolist()),
        scored=tuple(scored.tolist()),
        horizons=reference.horizons,
        forecasts=values,
        reference_sha=sha_of(reference),
    )
    return ForecastResult(run, wall_s, peak_gb)


def tunable(source: bytes, config: Mapping[str, Setting] | None = None) -> dict[str, float]:
    """The numeric fields the forecaster's top-level `Config` declares, at the values a card
    with `config` runs them at: each annotated field whose default is a number written out — an
    `int` stays an `int` unless the field is annotated `float` — and never a `bool`. Read off the
    file's syntax tree, so nothing of the file runs in this process; a file with no `Config` has
    none."""
    found: dict[str, float] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef) and node.name == "Config":
            for item in node.body:
                value = _number(item)
                if value is not None:
                    name, number = value
                    found[name] = number
    for name, setting in (config or {}).items():
        if name in found and isinstance(setting, int | float) and not isinstance(setting, bool):
            found[name] = float(setting) if isinstance(found[name], float) else setting
    return found


def _number(item: ast.stmt) -> tuple[str, float] | None:
    """A field's name and numeric default, or `None` for anything else."""
    if not (isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)):
        return None
    default = item.value
    sign = 1
    if isinstance(default, ast.UnaryOp) and isinstance(default.op, ast.USub):
        default, sign = default.operand, -1
    if not isinstance(default, ast.Constant) or isinstance(default.value, bool):
        return None
    if not isinstance(default.value, int | float):
        return None
    number = sign * default.value
    floats = isinstance(item.annotation, ast.Name) and item.annotation.id == "float"
    return item.target.id, float(number) if floats else number


def moved(
    answer: Callable[[Mapping[str, float]], ForecastResult], remedy: str
) -> Callable[[Mapping[str, float]], ForecastRun]:
    """A plateau gate's re-run through `answer`, which answers the gate's window again with the
    fields it is handed moved. A move at which the forecaster raised or answered outside the
    loss's domain raises `MovedRunError`, a move that kept nothing; a child killed or ended
    short is no verdict on the move, and refuses. Either names `remedy`."""

    def again(overrides: Mapping[str, float]) -> ForecastRun:
        result = answer(overrides)
        if not result.crashed:
            return result.run
        named = ", ".join(f"{name} to {value}" for name, value in overrides.items())
        said = (result.traceback_tail or "").strip().splitlines()
        raised = f"{result.reason}: {said[-1] if said else 'nothing said'}"
        if result.reason in (backtest.EXCEPTION, ANSWER):
            raise MovedRunError(
                f"the forecaster failed when its Config moved {named}: {raised}",
                raised=raised,
                remedy=remedy,
            )
        raise PreconditionError(
            f"the forecaster's re-run with {named} ended without answering: {raised}",
            remedy=remedy,
        )

    return again


def rerun(request: ForecastRequest) -> Callable[[Mapping[str, float]], ForecastRun]:
    """`research_plateau`'s re-run of a card: the research panel answered again with the moved
    fields over `request.config`."""
    return moved(
        lambda overrides: card(replace(request, config={**request.config, **overrides})),
        f"research {request.hyp.id} further, or certify a card that runs",
    )
