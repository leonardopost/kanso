"""A replay session on the live code path: a trading node, the replay feed, a simulated venue.

This is the other half of the parity claim. `kanso.nautilus.backtest` runs a strategy in a
backtest engine — the research code path, the one every card and every certificate is
measured on. This module runs the same strategy bytes, over the same points, inside a
`TradingNode`: the object a deployed stage is, with its asynchronous engines, its live clock
and its message bus. If the two produce the same order intents then what was researched is
what is deployed, and if they do not, the deployment is not the experiment.

**Replay always executes against a simulated venue.** Not the stage's broker, whatever the
stage is configured with: a replay feeds historical data while a broker's paper account
matches against today's prices, so the pairing would fill orders at prices unrelated to the
data that triggered them. The venue is `kanso.nautilus.sandbox`'s — the same one a stage
node attaches, built from the same resolved venue model the backtest venue is built from,
so the exchange a replay is judged against and the exchange a deployment runs on are one
piece of code and cannot drift apart.

**Nothing is flattened at the end.** A stage node flattens before it stops, because a
simulated account keeps no position across a restart; a replay session must not, because the
backtest it is compared with does not, and an exit nobody's strategy asked for is a
divergence.

**Costs are applied by the runner's extraction, here as everywhere.** The measured run this
session produces is built by the same extraction the backtest path uses, reading the same
positions and fills out of the cache, so a replayed window and a backtested window are
costed by one piece of arithmetic rather than two.

Engine facts this module relies on (nautilus_trader 1.231.0):

* `TradingNode(config, loop)` builds a kernel whose `data_engine`, `risk_engine`,
  `exec_engine`, `msgbus`, `cache`, `portfolio` and `trader` are public; `build()` builds
  the clients its configuration names, and `register_client`, `register_default_client` and
  `register_venue_routing` on the engines are the same registration path, so a client
  constructed directly and registered before the node starts is indistinguishable from one
  a factory built. `run_async()` gathers the engines' queue tasks and returns only when they
  end, so it is driven as a task beside the feed rather than awaited.
* The simulated venue, its exchange, its own message bus and the bar subscription it needs
  are `kanso.nautilus.sandbox`'s, and the engine facts behind them are recorded there.
* A live engine kills the process outright on an unhandled exception in queue processing
  unless `graceful_shutdown_on_exception` is set, so every engine here sets it and a
  strategy that raises stops the node instead of the interpreter.
* `TradingNode(config, loop)` handed a loop installs that loop's handlers for `SIGTERM`,
  `SIGINT` and `SIGABRT` (setting `SIGINT` to its default first), so that a signal stops the
  node, and closing the loop does not give them back: asyncio's loop resets them to their
  defaults, so `SIGTERM` then kills the process outright, and uvloop's — the loop the kernel
  installs as the policy outside a test run — leaves its own handler on the closed loop,
  which swallows every signal after it. A process that builds a node therefore keeps its
  stop signals itself (`signals_kept`), around the node's construction and its disposal.
* `LiveRiskEngineConfig.max_order_submit_rate` throttles submissions against the engine's
  clock. In a backtest that clock advances with the data, so the default never binds; in a
  node it is wall time, and a replay compresses years of decisions into seconds. The rate is
  therefore lifted here, so the engine throttles the same strategy the same amount — none —
  on both paths, and the rate an account takes is held by the sleeve itself on the data
  clock, which both paths read alike (`costs.orders_per_minute`, `kanso.nautilus.rate`).
"""

from __future__ import annotations

import asyncio
import contextlib
import signal
import time
from collections.abc import Awaitable, Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Final, cast

from nautilus_trader.common import Environment
from nautilus_trader.config import (
    LiveDataEngineConfig,
    LiveExecEngineConfig,
    LiveRiskEngineConfig,
    LoggingConfig,
    TradingNodeConfig,
)
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import TraderId

from kanso.errors import PreconditionError
from kanso.nautilus import backtest, sandbox
from kanso.nautilus.backtest import SUBMIT_RATE, RunRequest, RunResult
from kanso.nautilus.cross_section import coincident, is_marker, ordered, warm, without_markers
from kanso.nautilus.replay_client import SETTLE_TURNS, ReplayDataClient
from kanso.nautilus.struck import Struck
from kanso.nautilus.venue import venue_configs
from kanso.schemas import VenueModel

__all__ = [
    "NODE_SIGNALS",
    "Replayed",
    "SHUTDOWN_TOPIC",
    "STOPPED",
    "TRADER_ID",
    "Halt",
    "measured",
    "ordered",
    "run_node",
    "run_node_chunked",
    "signals_kept",
]

TRADER_ID: Final = "KANSO-001"
"""Every replay session runs under one trader id; a session is identified by its own id."""

STOPPED: Final = "stopped"
"""The reason a replay carries when the node stopped before the feed was finished."""

SHUTDOWN_TOPIC: Final = "commands.system.shutdown"
"""Where a component asks the kernel to shut the system down.

A live engine that catches an exception in one of its queues publishes here instead of
raising, so a strategy that fails in a node fails quietly where the same strategy in a
backtest fails the run. Listening on this topic is how a replay learns of it, and the reason
it carries is the one the engine gave.
"""

START_TURNS: Final = 100_000
"""How many turns of the loop a node is given to come up before the session gives up."""

POST_STOP_S: Final = 0.1
CONNECT_S: Final = 10.0
DISCONNECT_S: Final = 5.0

NODE_SIGNALS: Final = (signal.SIGTERM, signal.SIGINT, signal.SIGABRT)
"""The signals a kernel handed a loop takes for that loop."""


@dataclass(frozen=True)
class Replayed:
    """What one node session produced, and how far through its window it got.

    `released` and `clock_ns` are how far the feed actually reached, which is the window's
    end for a session that finished and wherever it stopped for one that did not. `released`
    counts catalog points only: a flush marker is a feed signal and not a clock tick, and
    slicing the marked stream by this count would drop later bars. A stage resumes from
    `clock_ns`, so it has to be the last point the node handled rather than the last point
    the window held.
    """

    result: RunResult
    released: int
    clock_ns: int | None

    @property
    def intents(self) -> tuple[tuple[int, str, str, float, str, float | None], ...]:
        """The order intents this session's strategy submitted."""
        return self.result.intents


@dataclass
class Halt:
    """Whether the node asked to shut down, and what it said when it did."""

    reason: str | None = None

    def record(self, command: Any) -> None:
        """Take the shutdown command the kernel is about to act on."""
        self.reason = str(getattr(command, "reason", "") or "") or STOPPED

    def running(self) -> bool:
        """Whether the feed may keep releasing points."""
        return self.reason is None


def run_node(
    request: RunRequest,
    instruments: Sequence[Any],
    groups: Sequence[Sequence[Any]],
    *,
    speed: float = 0.0,
    settle_turns: int = SETTLE_TURNS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Replayed:
    """Run this request on the live code path over a window handed whole: one chunk.

    `run_node_chunked` is the form a replay runs, a chunk of the window at a time.
    """
    return run_node_chunked(
        request, instruments, [groups], speed=speed, settle_turns=settle_turns, sleep=sleep
    )


def run_node_chunked(
    request: RunRequest,
    instruments: Sequence[Any],
    chunks: Iterable[Sequence[Sequence[Any]]],
    *,
    speed: float = 0.0,
    settle_turns: int = SETTLE_TURNS,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    sink: Callable[[Sequence[Any]], None] | None = None,
) -> Replayed:
    """Run this request on the live code path a chunk at a time, and extract it exactly as a
    backtest is.

    The chunks are checked, ordered and marked by the discipline the research path runs
    them under (`backtest.checked_chunks`), so a session handed points from outside its
    range refuses them rather than trading on them, and the first chunk is checked before
    the node is built. Each chunk is handed to the feed only once the one before it has
    been released and the node has gone quiet, so a session holds one chunk of its window
    and never the whole of it; between two chunks the sleeve is held for markers, the
    venue is bound to what the chunk carries, and the fills so far are priced, exactly
    where the research path does each between two engine runs. A refusal a later chunk
    raises stops the node first and is raised after it.

    A request naming a warmup prefix is fed it first with the strategy warmed at the
    window's open, exactly as `execute` does; what the session reports released, and the
    clock a stage resumes from, are the window's own points, so a prefix is never claimed
    and never resumed into. `sink`, when given, is handed what each chunk released, in
    feed order and markers included, once the chunk has run: what a replay records.
    """
    model = VenueModel.model_validate(dict(request.venue_model))
    marks = backtest.Marks(request, model, instruments)
    stream = backtest.checked_chunks(request, instruments, chunks, marks)
    first = next(stream, ())
    opens, _ = request.bounds
    marked = coincident(request.hyp)
    backtest._seed_globals(request.snapshot_id)
    started = time.perf_counter()
    loop = asyncio.new_event_loop()
    with signals_kept():
        node = TradingNode(config=_config(TraderId(TRADER_ID)), loop=loop)
    try:
        halt, client = _wired(
            node, loop, instruments, first, speed=speed, settle_turns=settle_turns, sleep=sleep
        )
        kernel = node.kernel
        venues = _venues(request, kernel, first, marks.record)
        strategy = _strategy(request, node)
        strategy._hold_until_cross_section = marked or any(is_marker(p) for p in first)
        if request.prefix is not None:
            warm(strategy, opens)
        backtest.booked(strategy, request, marks.pricing)
        backtest.targeted(strategy, request, marks.record)
        feed = _Feed(kernel, client, strategy, venues, marks, opens, sink)
        chunked = feed.chunks(first, stream, marked=marked)
        del first
        loop.run_until_complete(_drive(node, client, strategy, halt, chunked))
        feed.close()
        card = backtest._extract(
            request, kernel, marks, strategy._target_record(), strategy._sized_record()
        )
        intents = backtest._intents(strategy)
        commands = strategy._command_tally.summary()
        stopped = halt.reason
        released = feed.released
        clock_ns = client.last_ts if client.last_ts >= opens else None
    finally:
        with signals_kept():
            node.dispose()
    wall_s = time.perf_counter() - started
    if stopped is not None:
        crashed = backtest._crashed(
            request, wall_s, backtest._own_peak_gb(), backtest.EXCEPTION, stopped
        )
        return Replayed(crashed, released, clock_ns)
    return Replayed(
        RunResult(
            run=card,
            wall_s=wall_s,
            peak_mem_gb=backtest._own_peak_gb(),
            intents=intents,
            commands=commands,
        ),
        released,
        clock_ns,
    )


class _Feed:
    """What a node session does between two chunks of its window, beside the feed itself.

    The same steps the research path takes between two engine runs, in the same order: the
    fills the last chunk made are priced at its quotes before they are let go, and the next
    chunk holds the sleeve for markers when it carries them — binding them, if the sleeve
    started on a chunk that had none — and binds the venue to its bars and markers before a
    point of it is released. What each chunk released is handed to the sink and counted, as
    a session counts it: the window's own points, never the prefix's and never a marker.
    """

    def __init__(
        self,
        kernel: Any,
        client: ReplayDataClient,
        strategy: Any,
        venues: Sequence[Any],
        marks: backtest.Marks,
        opens: int,
        sink: Callable[[Sequence[Any]], None] | None,
    ) -> None:
        self._kernel = kernel
        self._client = client
        self._strategy = strategy
        self._venues = venues
        self._marks = marks
        self._opens = opens
        self._sink = sink
        self._handed = 0
        self._snapshots_read: dict[object, tuple[list[bytes], int]] = {}
        self._current: Sequence[Any] = ()
        self.released = 0

    def chunks(
        self, first: Sequence[Any], rest: Iterator[tuple[Any, ...]], *, marked: bool
    ) -> Iterator[Sequence[Any]]:
        """The window's chunks, each made ready for the node before it is handed on. The
        first is never empty: a window that holds nothing is refused before a node exists."""
        self._current = first
        del first
        yield self._current
        self.close()
        for points in rest:
            hold = marked or any(is_marker(point) for point in points)
            self._strategy._hold_until_cross_section = hold
            if hold:
                self._strategy._bind_markers()
            sandbox.wire(self._kernel, self._venues, points)
            self._client.load(points)
            self._current = points
            del points
            yield self._current
            self.close()

    def close(self) -> None:
        """Account for the chunk the node was last handed: what of it was released, and the
        quotes its fills are priced at. Asked once a chunk has run, and once more after the
        feed stopped, for a chunk a halt cut short."""
        points, self._current = self._current, ()
        if not points:
            return
        done = self._client.released - self._handed
        self._handed = self._client.released
        reached = points[:done]
        self.released += len(measured(reached, self._opens))
        if self._sink is not None:
            self._sink(reached)
        self._marks.price(backtest._fills_since(self._kernel.cache, self._snapshots_read))
        self._marks.next_chunk()
        self._client.load(())


@contextlib.contextmanager
def signals_kept() -> Iterator[None]:
    """Leave this process's stop signals as they were, whatever a node does to them inside.

    A node built here is driven to its end by the feed and stopped by kanso, never by a
    signal, and the process that builds one answers its own: a lane stops at its next safe
    point, the monitor at the end of its pass. So the handlers the kernel installs are taken
    back as soon as it is built, and again once it is disposed of, together with the
    descriptor a signal wakes. Measured on 2026-10-01 on an operator's workspace: lanes
    that had replayed a certification's parity on a node did not exit within a minute of
    a `SIGTERM`, and only `SIGKILL` moved them; reproduced in a fresh process, a lane given
    `SIGTERM` after a stall's certification was still running ten seconds later.
    """
    saved = {number: signal.getsignal(number) for number in NODE_SIGNALS}
    wakeup = signal.set_wakeup_fd(-1)
    signal.set_wakeup_fd(wakeup)
    try:
        yield
    finally:
        for number, handler in saved.items():
            if handler is not None:  # one installed outside Python cannot be put back from it
                signal.signal(number, handler)
        signal.set_wakeup_fd(wakeup)


def measured(points: Sequence[Any], opens_ns: int) -> tuple[Any, ...]:
    """The catalog points from the window's open on, in feed order: what a session claims.

    A warmed feed begins with the prefix, which is replayed and never counted — `released`
    is the length of a prefix of this, and a stage's clock is the last of these it reached
    — so a session never records a point it was not asked for, and a restart resumes into
    the window rather than into the sessions before it. Flush markers are dropped as they
    always were: a marker is a feed signal, not a clock tick.
    """
    return tuple(
        point for point in without_markers(points) if int(cast("Any", point).ts_init) >= opens_ns
    )


def _config(trader: TraderId, **risk: Any) -> TradingNodeConfig:
    """The node a replay runs in, and a stage node with its cap per order (`risk`): sandboxed,
    silent, and with no background reconciliation."""
    return TradingNodeConfig(
        environment=Environment.SANDBOX,
        trader_id=trader,
        logging=LoggingConfig(bypass_logging=True),
        data_engine=LiveDataEngineConfig(graceful_shutdown_on_exception=True),
        risk_engine=LiveRiskEngineConfig(
            graceful_shutdown_on_exception=True,
            max_order_submit_rate=SUBMIT_RATE,
            max_order_modify_rate=SUBMIT_RATE,
            **risk,
        ),
        exec_engine=LiveExecEngineConfig(
            graceful_shutdown_on_exception=True,
            reconciliation=False,
            inflight_check_interval_ms=0,
        ),
        data_clients={},
        exec_clients={},
        timeout_connection=CONNECT_S,
        timeout_disconnection=DISCONNECT_S,
        timeout_post_stop=POST_STOP_S,
    )


def _wired(
    node: TradingNode,
    loop: asyncio.AbstractEventLoop,
    instruments: Iterable[Any],
    points: Sequence[Any],
    *,
    speed: float,
    settle_turns: int,
    sleep: Callable[[float], Awaitable[None]],
) -> tuple[Halt, ReplayDataClient]:
    """Build the node and hand it `instruments` and a replay feed of `points`, with a `Halt`
    hearing its shutdown: what a replay session and a stage node both do before they attach
    their venues."""
    node.build()
    kernel = node.kernel
    halt = Halt()
    kernel.msgbus.subscribe(topic=SHUTDOWN_TOPIC, handler=halt.record)
    for instrument in instruments:
        kernel.cache.add_instrument(instrument)
    client = ReplayDataClient(
        loop,
        kernel.msgbus,
        kernel.cache,
        kernel.clock,
        points=points,
        speed=speed,
        settle_turns=settle_turns,
        sleep=sleep,
        alive=halt.running,
    )
    kernel.data_engine.register_client(client)
    kernel.data_engine.register_default_client(client)
    client.attach(kernel.data_engine, kernel.risk_engine, kernel.exec_engine)
    return halt, client


def _venues(
    request: RunRequest, kernel: Any, points: Sequence[Any], struck: Struck | None = None
) -> tuple[Any, ...]:
    """One simulated venue per venue the universe trades, wired to this session's bars, and
    under a dated spread, a period target or a split keeping `struck`, the record of where
    each split fell among the fills and, under either of the others, of the instant each
    fill's price was struck at.

    The same call a stage node makes, so the exchange a replay is compared against and the
    exchange a deployed stage executes against are one piece of code rather than two that
    have to be kept in step.
    """
    return sandbox.attach(
        kernel, venue_configs(request.hyp, request.venue_model, request.capital), points, struck
    )


def _strategy(request: RunRequest, node: TradingNode) -> Any:
    """The sleeve and its attached constructs, loaded from the same bytes a card runs."""
    cls, config = backtest._sleeve(request)
    for construct, source, params in request.modifiers:
        node.trader.add_actor(
            backtest._modifier(construct, source, params, request.hyp, cls.__name__)
        )
    strategy = cls(config=config)
    node.trader.add_strategy(strategy)
    return strategy


async def _drive(
    node: TradingNode,
    client: ReplayDataClient,
    strategy: Any,
    halt: Halt,
    chunks: Iterable[Sequence[Any]],
) -> None:
    """Start the node, release the window into it a chunk at a time, and stop it again.

    Each chunk is released once the node is quiet after the one before. A node that asked
    to shut down is stopping already; the session lets that finish before it stops the node
    itself, so the two stops do not run at once and leave the kernel half-stopped when the
    loop closes. A refusal raised while the next chunk was being made ready is raised once
    the node has stopped, so a window refused part-way leaves no node running.
    """
    runner = asyncio.create_task(node.run_async())
    await _started(node, client, strategy)
    await client.settle()
    refused: Exception | None = None
    pending = iter(chunks)
    while halt.running():
        try:
            if next(pending, None) is None:
                break
        except Exception as raised:
            refused = raised
            break
        await client.settle()
        await client.replay()
    if halt.reason is not None:
        await _halted(node)
    await node.stop_async()
    runner.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await runner
    await _cleared()
    if refused is not None:
        raise refused


async def _cleared() -> None:
    """Cancel whatever the node left running, so the loop closes with nothing pending.

    A kernel gives every actor and strategy an executor whose worker is an asyncio task of
    its own; those workers outlive the stop, and a loop closed underneath them reports each
    one as a task destroyed while pending. Cancelling them here is the difference between a
    clean session and a page of warnings after every replay.
    """
    current = asyncio.current_task()
    pending = [task for task in asyncio.all_tasks() if task is not current]
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)


async def _halted(node: TradingNode) -> None:
    """Yield until the kernel's own shutdown has run its course."""
    for _ in range(START_TURNS):
        if not node.kernel.is_running():
            return
        await asyncio.sleep(0)


async def _started(node: TradingNode, client: ReplayDataClient, strategy: Any) -> None:
    """Yield until the node is running, the feed is connected and the sleeve is started."""
    for _ in range(START_TURNS):
        await asyncio.sleep(0)
        if node.kernel.is_running() and client.is_connected and strategy.is_running:
            return
    raise PreconditionError(  # pragma: no cover - a node that never starts on this host
        "replay: the trading node did not start",
        remedy="run `kanso doctor` to check the engine installation",
    )
