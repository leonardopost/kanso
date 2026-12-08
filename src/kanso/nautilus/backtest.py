"""The runner: one strategy, one window, one `CardRun`, and the costs applied exactly once.

A run is a request and its extraction. The request names the hypothesis, the bytes of the
sleeve, the window, the snapshot those bytes are judged on, the resolved venue model and
the capital; the extraction is the single measured object every objective, every gate and
every expectation is computed from. Between the two sits an engine built in process: the
venues of the universe, the resolved instruments, the window's data, the sleeve and any
attached modifiers.

**Costs are applied here and nowhere else.** The simulated venue is cost-neutral
(`kanso.nautilus.venue`), and commission, slippage and half the spread on each side are
deducted per fill in this extraction — or, for a fill the venue reports as a maker's under a
venue model that states a maker schedule, `maker_bps` of its notional and `maker_per_share` on
each share alone — a per-share commission on every share of a fill that pays commission, and
on a taker's fill `slippage_ticks` of the instrument's increment on each share, no further
than the order's limit (`kanso.nautilus.costs.fill_cost`, `tick_slip`). **The spread is
charged where the price does not already carry it, fill by fill.** A fill struck at the touch
— a buy at or above the ask of the last quote of its name at or before it, a sale at or below
that quote's bid, or any fill on a venue that matches a level-two book — paid the spread in its
price, so the extraction charges it neither the half-spread nor `slippage_bps`
(`Marks.struck`, `kanso.nautilus.costs.at_touch`, `Fill.touched`); a fill struck at a print or
a bar's close inside the quote, or in a name with no quote before it, pays both, the
half-spread quoted or fixed. Measured before the first rule on a quote of 9.99/10.01 with
every other charge zero: a market buy filled at 10.01 and a market sell at 9.99, each charged
10 bp on top, so a flat round trip whose cost was one spread was booked at two. The rule was
read per name until 0.20, which charged a name fed bars beside its quotes the half-spread on
the fills its quotes made, and a taker that landed on a print at the near side none. One
application means one number: a card, a certification gate, a composition expectation and a
realised paper objective all read the same arithmetic, and a cost model can be re-applied to
recorded fills without re-running anything, because each fill records whether it was a
maker's, whether it was struck at the touch, the instrument's increment and the order's
limit. A perpetual's funding is booked
here too, once, at each settlement, on what was held then (`_equity`) — never by the venue —
and the runner configures the sleeve to book the same amount into the balance it sizes from
(`books_funding`).

**The window is a refusal, not a parameter.** A request may name only a window the
hypothesis declares, and the card path — `run_subprocess` — accepts only the research
window. That is the embargo, enforced in code rather than in a convention: research
cannot read the data that is meant to judge it, because the runner will not load it. The
child re-checks the data it was handed against the window it was asked for, so the
refusal survives the trip across the process boundary.

**A card runs in a child of its own.** `run_subprocess` starts one in a new session with
an environment allow-list and no path to any catalog: the parent reads the window from
the catalog and streams the points to the child on its standard input, so a card has no
route to data outside its window even if its code looked for one. The window travels in
chunks cut between instants — reads of an hour for a feed of prints, quotes or a book and
of a day otherwise, or, for a feed marked however its instants fall, of as many as the
files' footers say hold at most `READ_POINTS` points, each cut to at most `CHUNK_POINTS`
points — and the parent reads the
next chunk only once the last is written, so the parent holds one read of the window, which
it keeps until every chunk cut from it is written, and the child holds the chunk it runs;
nothing of the window is ever on disk. The parent supervises wall time and
resident memory and kills the process group on breach; resident memory is bounded by
supervision rather than by `setrlimit`, which does not bound RSS on Linux and is rejected
for address space on macOS. The peak comes from the reaped child's own resource usage.
The child watches back: it ends itself when the process that started it is gone, so a lane
killed outright never leaves a card running with nobody supervising it, and a process told
to stop starts no card at all — nor one told to drain, which lets the cards it watches run to
their end (`drain`). A caller can also say what the work is for (`wanted`): a
check asked before every catalog query for points and every `WANTED_POLL_S` while a card
runs, whose refusal ends the read and kills the card, so work nobody wants any more is
dropped at the next query rather than after the window and the card have run to their end.
What comes back from a failed child is the tail of its traceback and, when the failure was
one kanso itself raised, that refusal's remedy — so a caller reporting a card that did not
run can name the fault that occurred rather than assume every one of them is the code's.

**A benchmark is a run too.** A hypothesis measured against a hold of its first leg is
measured against a request this module derives from the subject's own (`benchmark`) and
runs like any other, so the hold pays the costs, takes the splits and keeps the book the
subject does, and no objective ever prices a benchmark from bars.

**The same request twice gives the same numbers.** Every global random source is seeded
from the snapshot id, every aggregation is over a sorted sequence, and no set or dict
iteration order reaches a number.

**A split is applied, not traded through.** The sleeve adjusts its positions at each
ex-date its instruments schedule (`kanso.nautilus.splits`), and this extraction reads that
adjustment back off the positions' own ledger: the equity curve folds the quantity change
into what is held, and a trade's size, prices and profit come from its fills and that
ledger rather than from `peak_qty`, `avg_px_open` and `realized_pnl`, which the engine
leaves in the share count the position opened in. A window holding a split the definition
does not schedule is refused before an engine is built, because the alternative is a card
reporting a one-for-ten reverse split as a 905% return.

Engine facts this module relies on (nautilus_trader 1.231.0): `BacktestEngine` accepts
data objects directly through `add_data`, which assumes one type per call, requires the
instrument in the cache first, and needs a `client_id` for anything that is not a `Bar`,
`QuoteTick` or `TradeTick`; `sort_data` orders the accumulated stream by `ts_init` once
with a stable sort, so markers inserted last at an instant stay last when homogeneous
runs are concatenated; `run(start, end)` bounds the stream by `ts_init`; an exception
raised in a strategy handler is logged and re-raised, so a failing card fails the run
rather than passing quietly; the engine's simulated exchange processes an order on the
next data instant, so every fill is stamped at a data instant; `Position` carries
`ts_opened`, `ts_closed`, the `OrderFilled` events that made it and the `PositionAdjusted`
events applied to it, which together are the whole trade record; an `OrderFilled` carries
the `liquidity_side` the matching engine gave its order — `MAKER` for a limit that rested
on the book until the market reached it, `TAKER` for an order marketable when it arrived;
with `use_random_ids` left off the exchange generates deterministic trade ids; the risk
engine denies the hundred-and-first order submitted inside one second of its clock unless
`RiskEngineConfig.max_order_submit_rate` says otherwise, and modifies the same way, and a
denied order is closed — so the research path runs at the same rate as the node paths, one
no replay reaches, or the two would size the next entry from different rooms.

A level-two venue refuses to run a name it holds market data and no book data for, and it
learns which names those are from `add_data`: a validated call counts the name of its first
point alone, an unvalidated call none (re-checked by `kanso.nautilus.facts`).
"""

from __future__ import annotations

import bisect
import contextlib
import copy
import gc
import hashlib
import os
import pickle
import random
import resource
import select
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from array import array
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from itertools import accumulate, chain
from math import fsum
from operator import attrgetter
from pathlib import Path
from types import ModuleType
from typing import IO, Any, Final
from zoneinfo import ZoneInfo

import numpy as np
from nautilus_trader.model.data import (
    Bar,
    CustomData,
    InstrumentClose,
    InstrumentStatus,
    OrderBookDelta,
    OrderBookDeltas,
    OrderBookDepth10,
    QuoteTick,
    TradeTick,
)

from kanso.criteria import Adjustment, CardRun, Fill, FundingPayment, Trade
from kanso.criteria.run import NS_PER_DAY, NS_PER_SECOND, Held, Sized, day_of, midnight_ns
from kanso.errors import KansoError, PreconditionError, ValidationError
from kanso.nautilus import splits
from kanso.nautilus.costs import (
    at_touch,
    carry,
    dated_half_spread,
    dated_rows,
    fill_cost,
    fixed_half_spread,
    funding_payment,
    limit_at,
    maintenance_ratio,
    month_turned,
    policy_of,
    quote_half_spread,
    reset,
    tick_slip,
    undated,
)
from kanso.nautilus.cross_section import BOOK, KansoCrossSection, is_marker
from kanso.nautilus.sizing import Refusal, SizingError
from kanso.nautilus.struck import Struck
from kanso.nautilus.tape import Unlit
from kanso.nautilus.venue import venue_configs
from kanso.schemas import (
    Commands,
    Hypothesis,
    PeriodStops,
    VenueModel,
    is_duration,
    parse_duration,
)
from kanso.schemas.venue import first_new_york_day

__all__ = [
    "ALLOWED_ENV",
    "AUTHOR_FILES",
    "BUDGET",
    "DEFAULT_PERIOD",
    "DIED",
    "ConfigError",
    "DrainedError",
    "EXCEPTION",
    "INTERRUPTED",
    "MEMORY",
    "RunRequest",
    "RunResult",
    "authored",
    "booked",
    "checked",
    "checked_chunks",
    "child_env",
    "benchmark",
    "drain",
    "end_with",
    "execute",
    "handed_down",
    "main",
    "plain",
    "read_plain",
    "run",
    "run_subprocess",
    "run_subprocesses",
    "stage_of",
    "termed",
    "tunable",
    "wanted",
    "warmup_prefix",
    "watched",
    "window_chunks",
    "window_data",
]

SUBMIT_RATE: Final = "1000000/00:00:01"
"""An order rate no replay or backtest reaches, so no throttle binds on either path. The
engine's risk engine throttles on its own clock, a test clock on one path and the wall on the
other; the rate an account takes is held by the sleeve itself, on the data clock, where both
paths read the same instants (`costs.orders_per_minute`, `kanso.nautilus.rate`)."""

DEFAULT_PERIOD: Final = "1d"
"""The return period a request that names none is measured over."""

RESEARCH: Final = "research"
CERTIFICATION: Final = "certification"

OVERLAY: Final = "overlay"
"""The one attached construct with a clock of its own."""

SLEEVE_ENTRY: Final = "Strategy"
MODIFIER_ENTRY: Final = "Modifier"

HOLD: Final = Path(__file__).resolve().parents[1] / "templates" / "strategy_hold.py"
"""The sleeve kanso ships as the benchmark a `benchmark: {hold: first_leg}` hypothesis
is measured against."""

ALLOWED_ENV: Final = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR")
"""The only ambient variables a card subprocess inherits. No catalog path is among
them, and neither is any credential: the parent hands the child its data instead."""

COVERAGE_PREFIX: Final = "COVERAGE_"
"""Forwarded so a card's own lines are measured when the suite measures them."""

CLIENT_ID: Final = "KANSO"
"""The data client custom types are attributed to; the engine requires one for anything
that is not a bar, a quote or a trade."""

BUDGET: Final = "budget"
MEMORY: Final = "memory"
INTERRUPTED: Final = "interrupted"
EXCEPTION: Final = "exception"
DIED: Final = "died"

TAIL_LINES: Final = 50
"""A recorded crash carries the tail of its traceback, never the whole of it."""

POLL_S: Final = 0.02
"""How often the supervisor asks whether the child has exited or overrun its clock."""

MEMORY_POLL_S: Final = 0.25
"""How often the supervisor asks the operating system for the child's resident size."""

WANTED_POLL_S: Final = 1.0
"""How often the supervisor asks the `wanted` checks whether the card is still wanted."""

_INTERRUPT = threading.Event()
"""Set when the process supervising a card has been told to stop.

A card child leads its own session, so nothing outside this process can kill it with the
lane that started it; the watcher reads this flag between polls and kills the child itself,
so a stop costs the card in flight and never leaves it running unbudgeted — the window
being streamed to it included, since the watch reads it between polls. Once it is set no
card is started at all: `run_subprocess` refuses before it reads anything and again before
it spawns.
"""

CARD_ROOM: Final = ".card"
"""The directory inside a lane a card's report and output travel through. A dot directory,
so the scope check a card passes before it runs ignores it."""

RESULT_FILE: Final = "result.pkl"
OUTPUT_FILE: Final = "stderr.txt"

READ_TICK_NS: Final = 3_600 * NS_PER_SECOND
"""The step a window of prints, quotes or a book is read from the catalog in; any other
window's step is a day. A read is one step, or that step and as many after it as hold at
most `READ_POINTS` points (`_reads`; one name's bars and custom points excepted,
`_chunked`), so a dense feed is read a step at a time and a sparse one in as few reads as
its points need. Measured on one perpetual swap's
level-two book and prints: an hour's read costs at most 2.6 times per point what a
twelve-hour read does, about three seconds over a whole day of BTC."""

CHUNK_POINTS: Final = 250_000
"""The most catalog points one chunk of a card's stream holds, unless one instant alone
holds more. Measured on a day of BTC's book and prints: a fresh child holds about 0.2 GB
of its own plus 0.66-0.81 KB per point of the chunk it runs, so this is about 0.4 GB; and
caps of 10,000, 50,000, 200,000 and none gave the identical card, at about 10 ms of CPU
per extra chunk."""

READ_POINTS: Final = CHUNK_POINTS
"""The most points a read longer than its step may hold, counted off the files it reads
before it is made (`_row_groups`, `_reads`). One chunk's worth, so a read lengthened past its
step is a single chunk, and the parent holds no more of a sparse window at once than the
child holds of a chunk. Measured on 2026-10-10 on a workspace holding fifteen names' quotes
and prints at whole minutes of the regular session, filed a month a file: over January 2022,
696 hourly reads, 160 of them holding anything, took 207.5 s, and two reads took 0.8 s to
hand on the same 235,229 points and their markers byte for byte; over 2022-01-03..2024-12-31,
76 reads took 23.5 s, where 26,256 hourly reads had taken 70 to 110 minutes. Three hours of
one name's prints at 360,000 an hour were still read an hour at a time.

Measured on 2026-10-17 on 82 names' daily bars, a file a name in row groups reaching across
twenty years, over a card's window of 2006-08-22..2024-07-31: counted a whole group to every
day it met, each of the 6,554 days held 410,000 rows and was read alone, 537,428 queries
of which 61 days' took 546 s; counted by step it is two reads of 82 queries, handing on the
370,230 bars and markers the window read whole hands on, byte for byte, in 10.3 s with the
catalog listed once a window (`_catalog`)."""

FEED_BYTES: Final = 64 * 1024
"""The most the parent writes to a card's standard input in one step of its watch."""

END: Final = {"end": True}
"""The record a card's stream ends with; a stream that stops before it is not a window."""

PARENT_POLL_S: Final = 0.5
"""How often a card asks whether the process that started it is still its parent."""

COLLECTOR: Final = (20_000, 20, 20)
"""The cyclic collector's thresholds in a card child, from the default (700, 10, 10).

A card allocates a flush marker and the tuples of its dispatch for every point, nearly all of
them garbage within the handler, and the default collects the young every 700 of them and
the whole heap every hundred of those collections. Measured on 2026-10-12 in two pairs of
cards of three sessions of eight names' quotes and prints run side by side, the collector
took 5.8 % of the child's samples, and these thresholds took 6 % and 8 % off its CPU time
with the same result and no more memory. The thresholds change when garbage is found, never
what the card computes."""

ORPHANED: Final = 3
"""The status a card exits with when it ended itself because the lane that started it was
gone; nothing reads it, since whatever would have read it is what went."""


_DRAIN = threading.Event()
"""Set when the process supervising a card has been told to drain: every child it is
watching runs to its end, and no other is started — `run_subprocess`, `run_subprocesses` and
`watched` refuse with `DrainedError` instead."""


class DrainedError(PreconditionError):
    """A child not started because the process that would have watched it was told to drain."""


def interrupt() -> None:
    """Have every card this process is watching killed at its next poll, and start no
    other."""
    _INTERRUPT.set()


def drain() -> None:
    """Have every child this process is watching run to its end, and start no other."""
    _DRAIN.set()


def resume() -> None:
    """Forget an interrupt and a drain, so a later card in this process runs to its end."""
    _INTERRUPT.clear()
    _DRAIN.clear()


_WANTED: list[Callable[[], object]] = []
"""The checks the `wanted` blocks this process is inside have registered, innermost last."""


@contextlib.contextmanager
def wanted(check: Callable[[], object]) -> Iterator[None]:
    """Read windows and run cards, inside the block, only for as long as `check` passes.

    `check` raises once the work is not wanted any more — a lane's claim on the hypothesis
    whose baseline it is preparing, taken back by `research queue remove`
    (`kanso.research.loop.begin`), or the run whose card it is, ended by `research end`
    (`kanso.research.loop.ongoing`) — and is asked before every catalog query for points
    this process makes (the one lookup of the universe's definitions a read begins with is
    not one), before a card is spawned, every `WANTED_POLL_S` while one runs, which is
    killed before the refusal is raised, and once more when it has exited, before anything
    it wrote is read: the work that stopped being wanted may have taken the card's room
    with it. So a refusal costs at most the query in flight or a poll of the card. Measured
    before this, on 0.13.1.dev1: four lanes whose claims were taken back went on reading
    their windows for nineteen minutes, because the claim was asked about only once the
    window had been read and the baseline had run on it.
    """
    _WANTED.append(check)
    try:
        yield
    finally:
        _WANTED.remove(check)


_HANDED: list[int] = []
"""The descriptors every child `watched` starts inherits, from the `handed_down` blocks this
process is inside."""


@contextlib.contextmanager
def handed_down(descriptor: int) -> Iterator[None]:
    """Have every child `watched` starts inside the block inherit `descriptor`, which it holds
    open until it exits.

    A lane hands down the lock it holds while it lives (`kanso.research.daemon`), so the lock
    stays held until the lane and whatever card, certification or demotion it started have
    all exited, however each ended: the kernel releases a `flock` once the last descriptor
    of the open file is closed, and a process's descriptors are closed when it exits. That
    is what a `stop` waits on, rather than on a guess at how long a card takes to see its
    lane go. The child only holds it: nothing in it reads or closes it.
    """
    _HANDED.append(descriptor)
    try:
        yield
    finally:
        _HANDED.remove(descriptor)


GIB: Final = float(1024**3)
_MAXRSS_BYTES: Final = 1 if sys.platform == "darwin" else 1024
"""`ru_maxrss` is bytes on macOS and kibibytes everywhere else."""

_BOOTSTRAP: Final = (
    "import sys; from kanso.nautilus.backtest import main; raise SystemExit(main(sys.argv[1:]))"
)

_SEED_MODULUS: Final = 2**32


@dataclass(frozen=True)
class RunRequest:
    """One backtest: what to run, over which window, on whose data, with what money.

    `modifiers` are the attached constructs to run alongside the sleeve, each as its
    construct id, the bytes of its module and the parameters its config takes.
    `budget_s` and `mem_cap_gb` bound the card path only; unset means unbounded, which
    is what a baseline card runs under.

    `overrides` replaces sleeve configuration fields the author declared with values
    chosen by the caller. Nothing in research sets any: a card is judged at the settings
    its own file states. A perturbation gate is what moves them, and it moves only the
    author's own numeric fields, never one the hypothesis injects.

    `sleeve_budget` is what the sleeve sizes every order to under a `sizing` rule — its
    own hypothesis's for a sleeve card, its host's for an attached construct's — and zero
    is free sizing; `sleeve_room` is whether that rule states `cap: room`, so each entry is
    the smaller of the budget and the room the limits leave. An attached construct's own
    budget travels in its `params` as `sizing_budget`, and its cap as `sizing_room`.
    `grains` are the bar grains to load, the sleeve's first; empty means the hypothesis's
    own. An overlay researched at a finer grain than its host names both
    (`grains_of`),
    for the combined run and the host-alone run alike. Every grain loaded reaches the
    venue whether or not the sleeve subscribes it, and the exchange matches against the
    finest bar type it has seen for an instrument, so inside such a run the host's market
    orders fill at the last print of the finer grain — not at the close its own grain
    just delivered — and a coarser bar on a day the finer grain is silent does not move
    the book. The host's `on_bar` still runs only on the host grain.

    `prefix` is the warmup: the first and last of the sessions before the window that the
    strategy is fed before it may trade, resolved by the parent (`warmup_prefix`) and put
    here explicitly, so a card child re-checks the span it was handed rather than one it
    computes. `bounds` stays the measured window; `delivered` is what the engine is fed.
    The upper bound is the same in both. A prefix ends before the window opens, or on the
    day it opens: a stage restart's window opens on the day its clock stands in, and the
    sessions at or before the clock end on that day once it is one (`warmup_prefix`).

    `cushion` and `settled_ns` are where a book policy stood before this window opened:
    what a monthly reset had moved out of the book, and the last period end it settled.
    Zero and `None` for a card, a certificate and a first deploy; on a stage restart what
    the last window of the same version closed at, so a restore in the new window draws on
    what earlier windows set aside and a month that turned across the restart resets at
    the first end after it. `resumes_ns` is the instant a stage restart trades from — the
    one after its clock — and `None` wherever trading begins at the window's open. The
    first carry runs from the later of that instant and the settled end, never across the
    gap between them: every stage window ends flat, so nothing was held while the version
    was not running, however long ago it last settled. The book itself opens at `capital`
    either way.

    `target_seed` is where a `period_target` stood when the newest window of the same strategy
    on the same stage that had a week open closed, whichever of its versions ran it: that
    window's record narrowed to the week open at its last point and the week's stop when it had
    one, stated at this window's capital (`kanso.portfolio.records.target_seed`). A newer window
    that had no week open — an idle stage's, or a version's with no target — is passed over, so
    the seed is the week that window left. `None` for a card, a certificate, a replay and a
    strategy with no window on the stage that had a week open. The harness resumes it only
    when this window resumes trading inside that week (`resumed`).

    `version_source` is the file a composed version's implementation holds the sleeve's bytes
    in (`kanso.strategy.impl`), set by a replay of a version and by the measurement of a
    version's expectation (`kanso.strategy.composition`), so that a `Config` giving
    `bar_resolution` a default of its own is refused there naming that file, with the remedy of
    a version, whose certified bytes no edit of `strategy.py` changes; None elsewhere. A card,
    a certification and a replay of an attached construct set it too, to the file its host's
    version holds the sleeve in, since the sleeve they run is the host's certified bytes, and
    `version_hyp` to the host's hypothesis, whose file holds the class, so that the remedy
    names it rather than the construct's own; None names `hyp`.
    """

    hyp: Hypothesis
    strategy_source: bytes
    window: tuple[date, date]
    snapshot_id: str
    venue_model: Mapping[str, object]
    capital: float
    modifiers: Sequence[tuple[str, bytes, Mapping[str, object]]] = ()
    budget_s: float | None = None
    mem_cap_gb: float | None = None
    period: str = DEFAULT_PERIOD
    overrides: Mapping[str, float] = field(default_factory=dict)
    grains: tuple[str, ...] = ()
    sleeve_budget: float = 0.0
    sleeve_room: bool = False
    prefix: tuple[date, date] | None = None
    cushion: float = 0.0
    settled_ns: int | None = None
    resumes_ns: int | None = None
    target_seed: PeriodStops | None = None
    version_source: str | None = None
    version_hyp: str | None = None

    def __post_init__(self) -> None:
        if self.prefix is not None:
            first, last = self.prefix
            if first > last or last > self.window[0]:
                raise ValidationError(
                    f"prefix: {first}..{last} is not a span of sessions before the window "
                    f"opening {self.window[0]}"
                )
        self._check_dated()

    def _check_dated(self) -> None:
        """Under a dated spread, a row in force for every name the hypothesis trades — every
        name asked for `bar`, `quote` or `trade` — on the New York date of the first instant
        delivered, warmup sessions included: the evening before the first UTC day delivered
        (`kanso.schemas.venue.first_new_york_day`). An order is dropped in the warmup, but under
        a latency a name that has not printed in the window yet fills at its last price in it.
        The file holds its rows as far as it can say without the catalog
        (`kanso.schemas.Hypothesis`); this holds them to the sessions the catalog resolved."""
        rows = dated_rows(self.venue_model)
        if not rows:
            return
        day = first_new_york_day(self.span[0])
        uncovered = self.hyp.unpriced(rows, day)
        if uncovered:
            raise ValidationError(
                f"costs.dated: {', '.join(uncovered)} has no row in force on {day}, the New "
                f"York date of the first instant {self.hyp.id}'s run delivers, warmup included, "
                "so a fill priced there would be charged no spread",
                remedy=f"state a row from {day} or earlier for {', '.join(uncovered)} in "
                f"hypotheses/{self.hyp.id}/hypothesis.yaml",
            )

    @property
    def bounds(self) -> tuple[int, int]:
        """The window as a half-open instant span `[opens, closes)` in nanoseconds."""
        return midnight_ns(self.window[0]), midnight_ns(self.window[1]) + NS_PER_DAY

    @property
    def resumed(self) -> PeriodStops | None:
        """The week of `target_seed` this window resumes trading in: the seed when the instant a
        stage restart trades from (`resumes_ns`, the one after the stage's clock) falls in the
        week it leaves open, and `None` when the restart is past that week or there is no seed.

        The week is the one the seed's window struck, from its own opening to its own close
        (`kanso.nautilus.clock.week_closing`), and never re-read from the rule as it stands: a
        re-pin of the hypothesis between windows that moves `period_target.opens` leaves a week
        struck under the old reading to close where that reading closes it, as one that moves
        `target_bp` or `of` leaves it its threshold, so a stopped week stays stopped until it
        closes whatever the rule now names a week. The harness opens that week before the
        author's `on_start` (`kanso.nautilus.strategy.KansoStrategy._target_resume`), so the
        week is in force from the run's first instant and not from its first point: an order the
        sleeve sends before that point is held to it, and a stopped week stays stopped until the
        next opens, though the window's first point falls after the week has closed. One that
        had made part of its target is held to what is left of it.
        """
        seed, target = self.target_seed, self.hyp.period_target
        if seed is None or seed.last is None or target is None or self.resumes_ns is None:
            return None
        from kanso.nautilus.clock import week_closing

        opens = seed.last.opening_ns
        return seed if opens <= self.resumes_ns < week_closing(opens) else None

    @property
    def carried_from_ns(self) -> int:
        """The earliest instant a book policy's carry is charged from: the window's open,
        or the instant a stage restart trades from when it is later."""
        opens = self.bounds[0]
        return opens if self.resumes_ns is None else max(opens, self.resumes_ns)

    @property
    def period_ns(self) -> int:
        """The return period in nanoseconds; a period of no time at all is refused."""
        length = int(parse_duration(self.period, "period").total_seconds() * NS_PER_SECOND)
        if length <= 0:
            raise ValidationError(
                f"period: {self.period!r} is no time at all, so the window holds no return "
                "periods to measure"
            )
        return length

    @property
    def span(self) -> tuple[date, date]:
        """The days fed to the engine: the warmup prefix, when there is one, then the window."""
        return (self.window[0] if self.prefix is None else self.prefix[0]), self.window[1]

    @property
    def delivered(self) -> tuple[int, int]:
        """The instants fed to the engine, `[prefix opens, closes)`; `bounds` without a prefix."""
        return midnight_ns(self.span[0]), self.bounds[1]

    def plain(self) -> RunRequest:
        """The same request with every mapping a plain dict, so it can be serialised."""
        return replace(
            self,
            venue_model=dict(self.venue_model),
            modifiers=tuple(
                (construct, source, dict(params)) for construct, source, params in self.modifiers
            ),
            overrides=dict(self.overrides),
        )


@dataclass(frozen=True)
class RunResult:
    """What a run produced, and what it cost to produce it.

    A crashed run still carries a `CardRun` — an empty one over the requested window — so
    a caller that records a card never has to special-case the shape of a failure.

    `remedy` is the remedy of the failure that ended the run, when the failure named one:
    a card fails for reasons that are not the strategy's — rows the catalog no longer
    holds, a point stamped outside the window — and the operator's next action differs for
    each. It crosses the process boundary because a traceback tail carries the message and
    loses everything else the refusal knew.
    """

    run: CardRun
    wall_s: float
    peak_mem_gb: float
    intents: tuple[tuple[int, str, str, float, str, float | None], ...]
    crashed: bool = False
    reason: str | None = None
    traceback_tail: str | None = None
    remedy: str | None = None
    refused: Refusal | None = None
    """The order the sizing rule refused, when one was: the run stopped there, with no
    numbers, because the card can no longer validate and every bar after it is spend."""
    commands: Commands | None = None
    """How fast the strategy sent its orders (`kanso.nautilus.rate.Tally`), counted on the
    data clock as it sent them; `None` for a run that produced no numbers — a crash, a
    refusal."""
    firsts_ns: tuple[int, ...] = ()
    """The instant of the first point a card was handed in each return period that held one,
    in time order: noted by the parent as it streams the window (`_marked_chunks`), for the
    digest to read offsets from. A run made in this process notes none."""


def stage_of(hyp: Hypothesis, window: tuple[date, date]) -> str:
    """Which of the hypothesis's windows this is, or a refusal.

    Only two windows are ever backtested. The forward window is what the deployed book
    lives in and is never replayed as a card, and a window the hypothesis does not
    declare is not a window of this hypothesis at all.
    """
    windows = hyp.windows
    if window == (windows.research.start, windows.research.end):
        return RESEARCH
    if window == (windows.certification.start, windows.certification.end):
        return CERTIFICATION
    raise PreconditionError(
        f"window: {window[0]}..{window[1]} is not a window {hyp.id} declares; its research "
        f"window is {windows.research.start}..{windows.research.end} and its certification "
        f"window is {windows.certification.start}..{windows.certification.end}",
        remedy="run the window the hypothesis declares, or edit the hypothesis and re-add it",
    )


def _seed(snapshot_id: str) -> int:
    """A whole number derived from the data a run is pinned to, and from nothing else."""
    digest = hashlib.sha256(snapshot_id.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % _SEED_MODULUS


def _seed_globals(snapshot_id: str) -> None:
    """Seed every global random source a strategy could reach, from the snapshot id."""
    value = _seed(snapshot_id)
    random.seed(value)
    np.random.seed(value)


# --- loading the window ------------------------------------------------------


def grains_of(hyp: Hypothesis, host_resolution: str | None) -> tuple[str, ...]:
    """The bar grains a run of this hypothesis loads: its own, or its host's and its own.

    Only an overlay has a clock of its own; a filter or an exit rule is consulted on its
    host's grain, and `hyp validate` holds it to the host's resolution. So two grains are
    loaded exactly when an overlay's resolution differs from its host's, and both the
    combined run and the host-alone run load them, so the difference between the two is
    the overlay and not the book the host filled against. Empty means the hypothesis's
    own grain.
    """
    if (
        host_resolution
        and host_resolution != hyp.resolution
        and hyp.construct is not None
        and hyp.construct.id == OVERLAY
    ):
        return (host_resolution, hyp.resolution)
    return ()


def _bar_grains(request: RunRequest) -> tuple[str, ...]:
    """The grains this request is clocked on, the sleeve's first."""
    return request.grains or (request.hyp.resolution,)


def _bar_sizes(request: RunRequest) -> tuple[str, ...]:
    """The bar sizes this request reads `bar` at, the sleeve's first: each grain that is one,
    and in place of a grain that is not — a sleeve clocked on quotes, prints or a book — the
    `bar_resolution` its hypothesis states. A stage node and a replay are handed the grains a
    version's manifest records, the sleeve's resolution among them, and read through here
    with the hypothesis they deploy, so every path reads bars at the sizes a card read them
    at."""
    stated = request.hyp.bar_resolution
    return tuple(
        dict.fromkeys(
            stated if stated is not None and not is_duration(grain) else grain
            for grain in _bar_grains(request)
        )
    )


LOOKBACK_DOUBLINGS: Final = 5
"""How many spans `warmup_prefix` asks the catalog for before giving up: twice the sessions
asked for in calendar days, doubled each time, so thirty-two times them at most."""


@cache
def _hold_source() -> bytes:
    return HOLD.read_bytes()


def benchmark(request: RunRequest) -> RunRequest:
    """The run a benchmark objective differences `request` against: a hold of its first leg.

    Everything the subject's request pins is kept — the hypothesis, the window and its
    warmup prefix, the snapshot, the venue model, the capital, the return period, the
    grains and the sizing budget — and only the strategy is replaced, by the sleeve kanso
    ships, with no attached construct, no override and no budget of wall time or memory.
    So the hold is produced by this runner and nowhere else: its costs, its splits, its
    book and whatever the runner applies to a run in future are the subject's own
    arithmetic rather than a second one written for a benchmark.
    """
    return replace(
        request,
        strategy_source=_hold_source(),
        modifiers=(),
        overrides={},
        budget_s=None,
        mem_cap_gb=None,
        version_source=None,
    )


def warmup_prefix(
    hyp: Hypothesis,
    window: tuple[date, date],
    catalog_path: Path,
    grains: Sequence[str] = (),
    *,
    until_ns: int | None = None,
) -> tuple[date, date] | None:
    """The sessions this hypothesis warms on before `window`, resolved from the catalog.

    `None` when the hypothesis declares no warmup. A session is a day of a name's market on
    which it printed at the sleeve's own grain, the names taken together, which is how the
    venue sees the market (`_primary_days`): below a bar of a day a point is dated by the
    market's own clock — New York's for a US equity, UTC's for a market with no calendar on
    file — at the instant before its stamp, so the evening's end of a trading day, stamped
    past 00:00 UTC, is that day's, and a day the market's calendar marks closed is none; a
    bar of a day or longer counts on the UTC day it is stamped. Below a bar of a day, each
    session is counted on the UTC day its market's day opens on, its own date in New York and
    in UTC. The catalog
    is read over a bounded lookback before the window, doubling from twice the sessions
    asked for in calendar days, and the last N distinct sessions found are the prefix, a
    pair of UTC days; fewer than N inside the bound is a refusal naming what was found.
    Resolved in the parent by every builder and put on the request explicitly: a card child
    has no catalog, and re-checks the span it was handed — that every point it is fed lies
    from the prefix's first midnight to the window's close — rather than one it computes, so
    nothing it checks counts a session. The window's own bounds are not touched.

    `until_ns` is a stage restart's clock: the sessions are then the last N at or before
    that instant rather than before the window's open, because a restarted node resumes
    at the instant after its clock, inside a window that opens on the clock's day, and
    what it warms on is what it replayed before. They are counted the same way, so the
    clock's own session is one of them once a point of it is at or before the clock: a
    clock on the bar a US equity's evening ends on, stamped past 00:00 UTC on the next
    date, ends the prefix on that evening's day on every night of the week — the next date's
    own session has not begun — and one on a Friday's daily bar, stamped on Saturday, ends
    it on that Saturday.
    """
    if hyp.warmup is None:
        return None
    wanted = hyp.warmup.sessions
    catalog = _catalog(catalog_path)
    held = _held(catalog, hyp)
    grain = (tuple(grains) or (hyp.resolution,))[0]
    end = midnight_ns(window[0]) - 1 if until_ns is None else until_ns
    edge = f"before {window[0]}" if until_ns is None else f"at or before {day_of(end)} ({end})"
    days: list[date] = []
    lookback = wanted
    start = end
    for _ in range(LOOKBACK_DOUBLINGS):
        lookback *= 2
        start = max(0, end + 1 - lookback * NS_PER_DAY)
        days = sorted(_primary_days(catalog, hyp, held, grain, start, end))
        if len(days) >= wanted:
            return days[-wanted], days[-1]
    raise PreconditionError(
        f"warmup: {hyp.id} asks for {wanted} session(s) {edge} and the catalog holds "
        f"{len(days)} in the {lookback} calendar days before it",
        remedy=f"load {', '.join(hyp.universe)} at {grain} back to at least {day_of(start)} "
        "with `kanso data load`, then `kanso data snapshot`; or lower warmup.sessions",
    )


def _catalog(catalog_path: Path) -> Any:
    """A catalog of `catalog_path` of the caller's own, listing each class's files once for as
    long as it is held: what one window's reads, or a warmup's lookback, open it for.

    On nautilus_trader 1.231.0 a query not handed its files — every query of bars, and of a
    custom type — lists them through the catalog's own `get_file_list_from_data_cls`, a glob
    of the class's whole directory, before it keeps the series asked for; and
    `ParquetDataCatalog(path)` is one instance per path for the whole process
    (`kanso.nautilus.facts`). So a window of many names read in many reads globbed that
    directory once for every name in every read: measured on 2026-10-17 on a workspace
    holding 2,935 files of bars in 1,795 directories, the glob was about 90 ms of a 100 ms
    query of one name's day. The listing is held on a copy of the engine's instance, so it
    goes with the window and nothing else in the process reads it.

    What a read takes from the listing differs by type. A read of quotes, prints, book
    changes or custom points is handed the listed files that meet its span, so it reads the
    files its reads were planned on (`_files_read`). A read of bars is not: the engine
    registers the directory of each listed file that meets the span and reads whatever that
    directory holds when the query runs, so the listing decides only which series'
    directories a bar read takes. Each query is otherwise the engine's own.

    A listed file that has gone by the time a query reads it — a `kanso data load --replace`
    or `--supersedes` of the series landing while the window streams — is a miss: the class
    is listed again for the window and the query made again (`_read_listed`), so it reads
    the files that replaced it, as a query listing the class itself reads them. A file
    written where no listed file of the series meets a read misses nothing, and is read
    only once a later miss of its class lists it, or by the next window.
    """
    from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog

    catalog: Any = copy.copy(ParquetDataCatalog(str(catalog_path)))
    lister = catalog.get_file_list_from_data_cls
    listed: dict[type, list[str]] = {}

    def listing(data_cls: type) -> list[str]:
        if data_cls not in listed:
            listed[data_cls] = lister(data_cls)
        return list(listed[data_cls])

    catalog.get_file_list_from_data_cls = listing
    catalog.kanso_listed = listed
    return catalog


def _read_listed(
    catalog: Any,
    data_cls: type,
    identifiers: list[str] | None,
    span: tuple[int, int],
    read: Callable[[], tuple[object, ...]],
) -> tuple[object, ...]:
    """`read()`, one query of `data_cls` over `span`, made once more on a fresh listing of
    the class when it misses a file the listing named.

    A miss is a query raising `FileNotFoundError` naming a file the listing gives it — the
    listed files `filter_files` keeps for its identifiers and span, as the engine and
    `_in_file_order` keep them — or raising it or `RuntimeError` once one of those files is
    gone: on nautilus_trader 1.231.0 a query handed a file that has gone raises
    `FileNotFoundError` naming it, and a query of bars whose listed directory holds no file
    raises `RuntimeError` (`kanso.nautilus.facts`). The class is then listed again, which
    the window's later reads take too, and the query made again over what the series holds
    now. A miss again is refused, naming the series; any other error is raised as it came.
    A catalog `_catalog` did not open lists the class afresh at every query, so a query of
    one can miss only a file that went while it read, and nothing is made again.
    """
    try:
        return read()
    except (FileNotFoundError, RuntimeError) as exc:
        if not _missed(exc, catalog, data_cls, identifiers, span):
            raise
    getattr(catalog, "kanso_listed", {}).pop(data_cls, None)
    _refuse_if_unwanted()
    try:
        return read()
    except (FileNotFoundError, RuntimeError) as exc:
        if not _missed(exc, catalog, data_cls, identifiers, span):
            raise
        series = data_cls.__name__ + ("" if identifiers is None else f" of {identifiers[0]}")
        days = "..".join(str(day) for day in sorted({day_of(span[0]), day_of(span[1])}))
        raise PreconditionError(
            f"data: {series} lost a file the window listed while {days} was read, and lost "
            f"one again once listed afresh: {exc}",
            remedy="let the `kanso data load` rewriting the series finish, then run again; "
            "`kanso data show` lists what it holds",
        ) from exc


def _missed(
    exc: Exception,
    catalog: Any,
    data_cls: type,
    identifiers: list[str] | None,
    span: tuple[int, int],
) -> bool:
    """Whether `exc`, raised by a query of `data_cls` over `span`, is a miss (`_read_listed`)."""
    listed = catalog.get_file_list_from_data_cls(data_cls)
    said = str(exc) if isinstance(exc, FileNotFoundError) else ""
    return any(
        path in said or not os.path.isfile(path)
        for path in catalog.filter_files(data_cls, listed, identifiers, *span)
    )


def _held(catalog: Any, hyp: Hypothesis) -> dict[str, Any]:
    """The catalog's definition of every name in the universe, refused when one is missing."""
    instruments = catalog.instruments(instrument_ids=list(hyp.universe))
    held = {str(instrument.id): instrument for instrument in instruments}
    missing = [name for name in hyp.universe if name not in held]
    if missing:
        raise PreconditionError(
            f"instruments: the catalog holds no definition for {', '.join(sorted(missing))}",
            remedy="run `kanso data instruments` to resolve the universe into the catalog",
        )
    return held


def _primary_days(
    catalog: Any, hyp: Hypothesis, held: Mapping[str, Any], grain: str, start: int, end: int
) -> set[date]:
    """The sessions over `start <= ts_init <= end`, each as the UTC day it opens on: the days
    of each name's market that the series a session is counted on holds a point of in. The
    series is the sleeve's own grain of its first market type.

    Bars at the sleeve's grain when it is a bar size and the hypothesis requires bars, else
    its quotes, else its trades — one of the three is always required, because a resolution
    is a bar size or one of the unaggregated grains and the schema requires the type it
    names; a sleeve clocked on quotes or prints counts its sessions on them, whatever bars
    its signals carry beside them, and reads bars, at its `bar_resolution`, only where it
    holds neither. The names are taken together, so a day any of them is counted on is a
    session: a coin's weekend counts in a universe that holds an equity beside it.

    Below a day — quotes, prints and bars shorter than one — a point is the market's day's
    that the instant a nanosecond before its stamp falls in, the last instant its bar
    covers, as `kanso.nautilus.clock.session_of` reads it, on the clock of the zone the
    calendar `kanso.data.closures` holds for the name's definition is kept in; a day that
    calendar marks closed holds no session, whatever is dated to it (`_sessions_of`). A US
    equity's session runs 04:00 to 20:00 New York, inside its own UTC date but for that end,
    and a bar is stamped at its close, so the bar of 20:00 EDT and the bars of 19:00 to
    20:00 EST are stamped on the next UTC date. They are their own evening's, and add no
    session to the date they are stamped in: not to a Saturday or a holiday, and not to a
    weekday whose own session holds nothing at or before `end`, as when a stage restart's
    clock stands on such a bar. A market with no calendar on file is dated on the UTC clock
    the same way, so every UTC day it printed on is a session, weekends included, and a bar
    stamped at 00:00 UTC is the day's before. Outside the span a calendar is on file for (US
    equities: 2003-09-10 to 2027-09-06) its closures answer open, as they do for coverage,
    and its zone still dates every point.

    A bar of a day or longer is the only point of what it covers and is stamped at its
    window's close — a US equity's daily bar at the next New York midnight, 04:00 or 05:00
    UTC — so a Friday's daily bar lands on Saturday and the day before a weekday holiday's on
    the holiday. Every UTC day that holds one is a session, each bar on a date of its own,
    and neither zone nor calendar is read: the UTC day it is stamped on is the one the
    prefix opens on to deliver that bar and not the one before it.

    Bars are read as the window reads them (`market_points`), a bar an instant. Quotes and
    prints are not: only their sessions are wanted, and a name's quotes over twice the
    sessions asked for are tens of millions of objects — measured on 2026-10-22, the 20
    names of a tick hypothesis held 67.8 million quotes over ten days before the window,
    736 bytes each once read, and a parent asking five sessions of them passed 9 GB in
    103 s. Their sessions are read off the `ts_init` column of the very files
    `_in_file_order` would hand the query (`_days_filed`), which the query filters on
    `ts_init`, inclusively at both ends, and turns into one point a row, so they are the
    sessions of the points it would return, dated and taken out alike.
    """
    from kanso.data.closures import calendar_of, never
    from kanso.nautilus.strategy import BAR, QUOTE, TRADE

    order = (BAR, QUOTE, TRADE) if is_duration(grain) else (QUOTE, TRADE, BAR)
    requirement = next(kind for kind in order if kind in hyp.data_requirements)
    size = grain if is_duration(grain) else hyp.bar_size
    whole = requirement == BAR and parse_duration(size, "resolution") >= timedelta(days=1)
    days: set[date] = set()
    for name in sorted(hyp.universe):
        found = calendar_of(held[name])
        clock = ("UTC", never) if found is None else (found.zone, found.closed)
        if requirement != BAR:
            days |= _days_filed(catalog, requirement, held[name], hyp.resolution, start, end, clock)
            continue
        points = market_points(catalog, requirement, held[name], size, start, end)
        stamps = np.fromiter(
            (point.ts_init for point in points),  # type: ignore[attr-defined]
            dtype=np.int64,
            count=len(points),
        )
        del points
        if whole:
            days.update(day_of(int(day) * NS_PER_DAY) for day in np.unique(stamps // NS_PER_DAY))
        else:
            days |= _sessions_of(stamps, *clock)
    return days


def _sessions_of(stamps: Any, zone: str, shut: Callable[[date], bool]) -> set[date]:
    """The sessions the points stamped at `stamps`, an array of `int64`, lie in, each as the
    UTC day it opens on.

    A point lies in the day of `zone` that the instant a nanosecond before its stamp falls
    in, and a day `shut` answers true for holds no session. A day runs from its midnight
    to the next, each found by `kanso.criteria.gates.first_reading`, which places a midnight
    a change of clocks skips at the change, so every point is placed by its instant
    whatever the zone's offset is that day; and a session opens on the UTC day its midnight
    falls on, which is its own date in New York and in UTC, and whose 00:00 UTC comes before
    every point the session holds, whatever the zone. A point's day in any zone is within a
    day of the UTC date of the instant before its stamp, which is at most a day before its
    own, so the midnights read run from two days before the first stamp's UTC date to the
    day after the last's.
    """
    from kanso.criteria.gates import first_reading

    if not len(stamps):
        return set()
    first = day_of(int(stamps.min())) - timedelta(days=2)
    local = [first + timedelta(days=n) for n in range((day_of(int(stamps.max())) - first).days + 2)]
    clock = ZoneInfo(zone)
    opens = np.array([first_reading(day, 0, clock) for day in local], dtype=np.int64)
    found = np.unique(np.searchsorted(opens + 1, stamps, side="right") - 1)
    return {day_of(int(opens[at])) for at in found.tolist() if not shut(local[at])}


def _days_filed(
    catalog: Any,
    requirement: str,
    instrument: Any,
    resolution: str,
    start: int,
    end: int,
    clock: tuple[str, Callable[[date], bool]],
) -> set[date]:
    """The sessions of one instrument's quotes or prints with `start <= ts_init <= end`, each
    as the UTC day it opens on on `clock`, the zone its days are kept in and the days it is
    closed on (`_sessions_of`), read off the `ts_init` column of the files `_in_file_order`
    reads, one file at a time, through the same `wanted` check and the same miss handling
    (`_read_listed`) as `market_points`.

    The engine names no reader of one column, so this reads the files with `pyarrow`, as
    `_row_groups` does. On nautilus_trader 1.231.0 a query handed files reads them as one
    dataset, keeps the rows with `start <= ts_init <= end` and deserialises every row it
    keeps into one point carrying that row's `ts_init`
    (`ParquetDataCatalog._query_pyarrow` and `_handle_table_nautilus`); a file that is gone
    raises `FileNotFoundError` naming it, from `pyarrow` as from the query.
    """
    import pyarrow.parquet as pq  # type: ignore[import-untyped]

    _refuse_if_unwanted()
    data_cls, identifier = _filed_as(requirement, instrument, resolution)

    def read() -> tuple[object, ...]:
        files = catalog.filter_files(
            data_cls, catalog.get_file_list_from_data_cls(data_cls), [identifier], start, end
        )
        held: set[date] = set()
        for path in sorted(files):
            with pq.ParquetFile(path) as handle:
                column = handle.read(columns=["ts_init"], use_threads=False).column(0)
            instants = column.to_numpy().astype(np.int64)
            held |= _sessions_of(instants[(instants >= start) & (instants <= end)], *clock)
        return tuple(held)

    return set(_read_listed(catalog, data_cls, [identifier], (start, end), read))  # type: ignore[arg-type]


def window_data(
    request: RunRequest, catalog_path: Path
) -> tuple[tuple[object, ...], tuple[tuple[object, ...], ...]]:
    """The resolved instruments and the delivered span's points, grouped one type per group.

    Only the requested span is read — the window, and the warmup prefix before it when the
    request names one — and only the types the hypothesis requires, at the resolution it
    declares, or at every grain the request names when an overlay's differs from its
    host's. Each group is homogeneous because the engine assumes one type per `add_data`
    call. The upper bound is the window's, prefix or not. A card child is handed the same
    points a chunk at a time (`_payload`), through the same reader.
    """
    hyp = request.hyp
    catalog = _catalog(catalog_path)
    held = _held(catalog, hyp)
    opens, closes = request.delivered
    scope = _scope_days(catalog, hyp, opens, closes - 1)
    pinned = _with_terms(request, catalog_path)
    groups, loaded = _window_points(request, catalog, held, scope, pinned, opens, closes - 1)
    _refuse_missing_grain(request, loaded)
    ordered = tuple(held[name] for name in sorted(hyp.universe))
    return ordered, groups


def _window_points(
    request: RunRequest,
    catalog: Any,
    held: Mapping[str, Any],
    scope: Scope | None,
    with_terms: frozenset[str],
    start: int,
    end: int,
) -> tuple[tuple[tuple[object, ...], ...], dict[str, int]]:
    """The points of one span, one type per group, and how many bars each grain served."""
    from kanso.data.types import resolve_type

    groups: list[tuple[object, ...]] = []
    loaded: dict[str, int] = {grain: 0 for grain in _bar_sizes(request)}
    for requirement, name, resolution in _series(request):
        if name is None:
            custom = _custom_points(
                catalog, resolve_type(requirement), request.hyp.universe, start, end
            )
            if custom:
                groups.append(custom)
            continue
        found = market_points(catalog, requirement, held[name], resolution, start, end)
        if requirement == "trade" and name in with_terms:
            found = termed(catalog, held[name], start, end, found)
        found = _in_scope(found, name, scope)
        if found:
            if requirement == "bar":
                loaded[resolution] += len(found)
            groups.append(found)
    return tuple(groups), loaded


def _with_terms(request: RunRequest, catalog_path: Path) -> frozenset[str]:
    """The names whose prints are read with their terms: under a print rule, the one place a
    print's terms move a fill (`kanso.nautilus.tape`), each whose terms over the days fed the
    request's snapshot pins (`kanso.data.snapshot.with_terms`); under any other, none. So a
    load of terms after the snapshot moves no card pinned to it."""
    from kanso.data.snapshot import with_terms
    from kanso.nautilus.venue import PRINT_SIZE

    held = request.venue_model
    model = held if isinstance(held, VenueModel) else VenueModel.model_validate(dict(held))
    if model.costs.limit_fill not in PRINT_SIZE:
        return frozenset()
    return with_terms(catalog_path, request.snapshot_id, sorted(request.hyp.universe), request.span)


def termed(
    catalog: Any, instrument: Any, start: int, end: int, prints: tuple[object, ...]
) -> tuple[object, ...]:
    """One instrument's prints with `start <= ts_init <= end`, in file order, with each that its
    terms in the catalog mark not lit handed on as a `kanso.nautilus.tape.Unlit` and every other
    as it was: a lit one, and one whose terms the catalog does not hold. The runner asks it only
    of a name whose terms the run's snapshot pins (`_with_terms`).

    A print's terms are the `print_terms` point of its instrument at its `ts_init` under its
    trade id (`kanso.data.types.print_terms`); an id two terms of one instant claim with
    different readings is read as held for neither. The columns are read off the files with
    `pyarrow`, as `_days_filed` reads them, and the prints' own keys off the files the query was
    handed: on nautilus_trader 1.231.0 a query handed files returns their rows in the order
    given, sorting stably by `ts_init` when files overlap (`_in_file_order`), so the keys,
    sorted so too, are the prints' own whenever their instants are the prints' — and are read
    off the prints themselves otherwise.
    """
    if not prints:
        return prints
    import numpy

    from kanso.data.types import PrintTerms

    identifier = str(instrument.id)
    terms = _columns(catalog, PrintTerms, identifier, start, end, ("trade_id", "lit"))
    if terms is None:
        return prints
    instants = numpy.array([int(p.ts_init) for p in prints], dtype=numpy.int64)  # type: ignore[attr-defined]
    keys = _columns(catalog, TradeTick, identifier, start, end, ("trade_id",))
    if keys is None or len(keys[0]) != len(prints) or not (keys[0] == instants).all():
        names: Any = numpy.array([str(p.trade_id) for p in prints], dtype=object)  # type: ignore[attr-defined]
    else:
        names = keys[1]
    verdicts = _matched((instants, names), terms)
    unlit = numpy.flatnonzero(verdicts == 0)
    if not len(unlit):
        return prints
    out = list(prints)
    instrument_id = out[0].instrument_id  # type: ignore[attr-defined]
    for index in unlit.tolist():
        print_ = out[index]
        out[index] = Unlit(
            instrument_id,
            print_.price,  # type: ignore[attr-defined]
            print_.size,  # type: ignore[attr-defined]
            print_.aggressor_side,  # type: ignore[attr-defined]
            print_.trade_id,  # type: ignore[attr-defined]
            print_.ts_event,  # type: ignore[attr-defined]
            print_.ts_init,  # type: ignore[attr-defined]
        )
    return tuple(out)


def read_plain(requests: Sequence[RunRequest], catalog_path: Path) -> frozenset[str]:
    """The names whose prints a venue `requests` share is fed plain: each that one of them asks
    for `trade` and reads without terms (`_with_terms`, over its own span). A shared venue is
    fed one series of a name's prints, so it reads their terms only where every request that
    reads the name's prints reads them with terms; where one does not, each reads every print
    of the name as lit (`plain`)."""
    bare: set[str] = set()
    for request in requests:
        read = _with_terms(request, catalog_path)
        bare.update(
            name
            for name in request.hyp.universe
            if "trade" in request.hyp.required_of(name) and name not in read
        )
    return frozenset(bare)


def plain(
    groups: Sequence[Sequence[object]], names: frozenset[str]
) -> tuple[tuple[object, ...], ...]:
    """`groups` with each `Unlit` print of `names` handed on as the plain print it was."""

    def lit(point: Any) -> object:
        if type(point) is not Unlit:
            return point
        return TradeTick(
            point.instrument_id,
            point.price,
            point.size,
            point.aggressor_side,
            point.trade_id,
            point.ts_event,
            point.ts_init,
        )

    return tuple(
        tuple(map(lit, group))
        if group and isinstance(group[0], TradeTick) and str(group[0].instrument_id) in names
        else tuple(group)
        for group in groups
    )


def _columns(
    catalog: Any,
    data_cls: type,
    identifier: str,
    start: int,
    end: int,
    names: tuple[str, ...],
) -> tuple[Any, ...] | None:
    """`ts_init` and the columns `names` of one series' rows with `start <= ts_init <= end`,
    stably sorted by `ts_init`, read off the files a query of the span is handed — `None` when
    the catalog holds none — through the same `wanted` check and miss handling as a query."""
    import numpy
    import pyarrow.parquet as pq  # type: ignore[import-untyped,unused-ignore]

    _refuse_if_unwanted()

    def read() -> tuple[object, ...]:
        files = sorted(
            catalog.filter_files(
                data_cls, catalog.get_file_list_from_data_cls(data_cls), [identifier], start, end
            )
        )
        if not files:
            return ()
        tables = [
            pq.read_table(
                path,
                columns=["ts_init", *names],
                filters=[("ts_init", ">=", start), ("ts_init", "<=", end)],
                use_threads=False,
            )
            for path in files
        ]
        instants = numpy.concatenate(
            [table.column("ts_init").to_numpy().astype(numpy.int64) for table in tables]
        )
        order = numpy.argsort(instants, kind="stable")
        columns = [
            numpy.concatenate(
                [table.column(name).to_numpy(zero_copy_only=False) for table in tables]
            )[order]
            for name in names
        ]
        return (instants[order], *columns)

    found = _read_listed(catalog, data_cls, [identifier], (start, end), read)
    return found or None


def _matched(prints: tuple[Any, Any], terms: tuple[Any, ...]) -> Any:
    """Each print's reading of its terms, by `ts_init` and trade id: 1 lit, 0 not, -1 none held
    — or none agreed, where terms of one instant give its id two readings."""
    import numpy

    instants, names = prints
    held, ids, lit = terms
    low = numpy.searchsorted(held, instants, "left")
    high = numpy.searchsorted(held, instants, "right")
    verdicts = numpy.full(len(instants), -1, dtype=numpy.int8)
    one = numpy.flatnonzero(high - low == 1)
    at = low[one]
    same = ids[at] == names[one]
    verdicts[one[same]] = lit[at[same]].astype(numpy.int8)
    for index in numpy.flatnonzero(high - low > 1).tolist():
        readings = {
            bool(lit[row]) for row in range(low[index], high[index]) if ids[row] == names[index]
        }
        if len(readings) == 1:
            verdicts[index] = int(readings.pop())
    return verdicts


def _series(request: RunRequest) -> Iterator[tuple[str, str | None, str]]:
    """Every series a span of the window is read as, in the order its groups are handed on:
    each requirement in turn, a custom type once for the universe and the market together
    (its name `None`), and a market type once for each name it is required of, at every
    bar size the request reads for bars (`_bar_sizes`) and at the hypothesis's resolution
    otherwise. The groups are merged by `ts_init` with a stable sort, so a bar, stamped at
    its close, reaches the sleeve among the ticks at the instant its period ended, and ahead
    of a quote or a print of that same instant, since `bar` sorts first."""
    from kanso.data.types import BUILTIN_TYPES

    hyp = request.hyp
    for requirement in sorted(hyp.data_requirements):
        if requirement not in BUILTIN_TYPES:
            yield requirement, None, ""
            continue
        for resolution in _bar_sizes(request) if requirement == "bar" else (hyp.resolution,):
            for name in sorted(hyp.universe):
                if requirement in hyp.required_of(name):
                    yield requirement, name, resolution


def _refuse_missing_grain(request: RunRequest, loaded: Mapping[str, int]) -> None:
    """An overlay card needs its host's grain and its own; a window without both is refused."""
    if len(loaded) > 1:
        missing = [grain for grain, count in loaded.items() if count == 0]
        if missing:
            raise PreconditionError(
                f"data: the catalog holds no {' and no '.join(missing)} bars for "
                f"{request.hyp.id} over {request.span[0]}..{request.span[1]}",
                remedy="load both the host grain and the overlay grain for the window, "
                "then take a snapshot",
            )


def market_points(
    catalog: Any, requirement: str, instrument: Any, resolution: str, start: int, end: int
) -> tuple[object, ...]:
    """One instrument's bars, quotes, trades or book changes over the window.

    Bars are asked for by the bar type the sleeve subscribes to, spelled by the strategy
    module itself, so the runner loads exactly the grain the strategy will receive rather
    than every grain the catalog happens to hold for that instrument. The `wanted` checks
    are asked first, as before every catalog query for points.

    Quotes, trades and book changes are read in the order the catalog's files hold them
    (`_in_file_order`), because those are the series whose points share instants as a rule,
    and the order of the points of one instant is part of what a card is handed. A bar
    series holds one bar an instant, so its order is its `ts_init` alone.

    A screen reads its legs through this function too (`kanso.screen.sessions`), so what a
    screen measures is what a card of the same instrument and span is handed.
    """
    from kanso.nautilus.strategy import BAR

    _refuse_if_unwanted()
    data_cls, identifier = _filed_as(requirement, instrument, resolution)

    def read() -> tuple[object, ...]:
        if requirement == BAR:
            return tuple(catalog.query(data_cls, identifiers=[identifier], start=start, end=end))
        return _in_file_order(catalog, data_cls, identifier, start, end)

    return _read_listed(catalog, data_cls, [identifier], (start, end), read)


def _filed_as(requirement: str, instrument: Any, resolution: str) -> tuple[type, str]:
    """The class and the identifier the catalog files one instrument's series of a market
    type under: the bar type the sleeve subscribes to for bars, the instrument otherwise."""
    from nautilus_trader.model.data import Bar, OrderBookDelta, QuoteTick, TradeTick

    from kanso.nautilus.strategy import BAR, BOOK, QUOTE, _bar_type

    if requirement == BAR:
        return Bar, str(_bar_type(instrument.id, resolution))
    return {QUOTE: QuoteTick, BOOK: OrderBookDelta}.get(requirement, TradeTick), str(instrument.id)


def _in_file_order(
    catalog: Any, data_cls: type, identifier: str, start: int, end: int
) -> tuple[object, ...]:
    """One instrument's points of `data_cls` with `start <= ts_init <= end`, the points of
    one instant in the order its files hold them, whatever span is asked for.

    The catalog's query for a built-in type sorts on `ts_init` in SQL, and that sort is not
    stable: which order it leaves the points of one instant in depends on the span asked
    for. Measured on 2026-10-02 on a day of one crypto venue's BTC/USDT perpetual-swap
    prints (2026-06-22, 524,932 instants): read whole and read an hour at a time, 79
    instants came back in different orders — trade ids 848, 849, 850, 851 in the file and
    the day read, 848, 850, 849, 851 in the hour read — and a card of a sleeve that trades
    on prints made 9,060 intents over twenty minutes of them read whole and 9,064 read by
    the hour. Handed the file list instead, the catalog reads with its dataset path, which
    keeps each file's rows in order, takes the files in the order given and sorts stably
    when they overlap, so the stream is the vendor's order and the same at any read length:
    on the same day, both the prints and the 10,803,349 book changes came back exactly in
    file order an hour at a time, in the time the SQL path took. The files are one
    directory's, named by the interval they cover, so their names sort in time order.

    Engine facts this relies on (nautilus_trader 1.231.0): `query(..., files=...)` takes the
    dataset path for every type; `filter_files` keeps the files of an identifier that
    intersect the span; and the dataset path filters on `ts_init` inclusively at both ends,
    as the SQL path does (re-checked by `kanso.nautilus.facts`).
    """
    files = sorted(
        catalog.filter_files(
            data_cls, catalog.get_file_list_from_data_cls(data_cls), [identifier], start, end
        )
    )
    if not files:
        return ()
    return tuple(catalog.query(data_cls, start=start, end=end, files=files))


Scope = tuple[frozenset[str], dict[str, set[date]]]
"""A session scope resolved over a span: the names delivered every session, and for the
rest, the sessions their flag admits them on."""


def _scope_days(catalog: Any, hyp: Hypothesis, start: int, end: int) -> Scope | None:
    """The sessions each name is in scope on, read off the hypothesis's scope series.

    `None` when the hypothesis declares no scope. A name's session is admitted when its
    point of that session carries the flag above zero; a name in `always` needs no point.
    The series is read once here and again as a requirement, so a strategy is handed the
    same points the runner scoped on and can see why a name was delivered.
    """
    from kanso.data.types import resolve_type

    scope = hyp.session_scope
    if scope is None:
        return None
    days: dict[str, set[date]] = {}
    for point in _custom_points(catalog, resolve_type(scope.series), hyp.universe, start, end):
        name = _instrument_of(point)
        inner = getattr(
            point, "data", point
        )  # the catalog wraps a custom point; the flag is on the point
        flag = getattr(inner, scope.flag, None)
        if name is None or flag is None or float(flag) <= 0:
            continue
        days.setdefault(name, set()).add(day_of(int(point.ts_init)))  # type: ignore[attr-defined]
    return frozenset(scope.always), days


def _in_scope(points: tuple[object, ...], name: str, scope: Scope | None) -> tuple[object, ...]:
    """The points of `name` a scope admits: all of them under no scope or an `always` name."""
    if scope is None or name in scope[0]:
        return points
    admitted = scope[1].get(name)
    if not admitted:
        return ()
    return tuple(point for point in points if day_of(int(point.ts_init)) in admitted)  # type: ignore[attr-defined]


def _custom_points(
    catalog: Any, data_cls: type, universe: Sequence[str], start: int, end: int
) -> tuple[object, ...]:
    """A custom type's points over the window: this universe's, plus the market-wide ones.

    A custom series is filed under an instrument id when it has one and under nothing when
    it is market-wide, so both are asked for at once and the ones belonging to another
    universe are dropped.

    A screen reads its signals through this function too (`kanso.screen.signals`), a UTC day
    at a time, so a signal a screen conditions on is the series a card of the same span is
    handed.
    """
    _refuse_if_unwanted()
    admissible = {*universe, None}

    def read() -> tuple[object, ...]:
        return tuple(catalog.query(data_cls, identifiers=None, start=start, end=end))

    found = _read_listed(catalog, data_cls, None, (start, end), read)
    return tuple(point for point in found if _instrument_of(point) in admissible)


def _instrument_of(point: object) -> str | None:
    """The instrument a point belongs to, or `None` for a market-wide one."""
    inner = getattr(point, "data", point)
    bar_type = getattr(inner, "bar_type", None)
    if bar_type is not None:
        return str(bar_type.instrument_id)
    instrument_id = getattr(inner, "instrument_id", None)
    return None if instrument_id is None else str(instrument_id)


# --- loading the code --------------------------------------------------------


AUTHOR_FILES: Final = frozenset({"<sleeve>", "<modifier>"})
"""The file names `_module` compiles what an author wrote under — a sleeve, an attached
construct — and so the `co_filename` of every frame of that code a traceback holds."""


class ConfigError(ValidationError):
    """A sleeve's or an attached construct's configuration class refused the values it was
    built with: its own check of a field, or a parameter it does not take."""


def authored(fault: BaseException) -> bool:
    """Whether `fault` is the author's code refusing the setting it was run at, rather than a
    fault of the process it ran in.

    It is when the configuration class refused its values (`ConfigError`), when the harness
    refused an order the strategy placed (`SizingError`, raised inside the handler that placed
    it), or when an exception kanso did not raise unwound through a frame of the author's own
    file (`AUTHOR_FILES`) — the engine's frames between that and the run are of no account.
    Any other refusal kanso raised is not, and neither is an `OSError` or a `MemoryError`
    wherever it surfaced: reading the catalog and holding the run are the process's.

    Engine fact (nautilus_trader 1.231.0): a handler's exception is logged and re-raised as it
    was raised, so its traceback still holds the frame of the handler that raised it.
    """
    if isinstance(fault, ConfigError | SizingError):
        return True
    if isinstance(fault, KansoError | OSError | MemoryError):
        return False
    frame = fault.__traceback__
    while frame is not None:
        if frame.tb_frame.f_code.co_filename in AUTHOR_FILES:
            return True
        frame = frame.tb_next
    return False


def _module(source: bytes, kind: str) -> ModuleType:
    """The bytes of a strategy file as a module, named after the digest of those bytes, and
    compiled under `<kind>` (`AUTHOR_FILES`).

    Naming by digest means the same file loaded twice is one entry rather than one per
    run, and two different files never collide however they are spelled.
    """
    name = f"kanso_{kind}_{hashlib.sha256(source).hexdigest()[:12]}"
    module = ModuleType(name)
    module.__file__ = f"<{kind}>"
    sys.modules[name] = module
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


def _entry(module: ModuleType, entrypoint: str, base: Any, what: str) -> Any:
    """The one class a strategy file must define, checked before anything is built."""
    found = getattr(module, entrypoint, None)
    if not isinstance(found, type) or not issubclass(found, base):
        raise ValidationError(
            f"strategy.py: defines no class {entrypoint} subclassing {base.__name__}; a {what} "
            f"is run by loading {entrypoint} from the file"
        )
    return found


def _sleeve(request: RunRequest) -> tuple[Any, Any]:
    """The sleeve class and the configuration the hypothesis injects into it.

    `bar_resolution` is passed whatever the file states, `None` where it states none, and a
    configuration class that gives the field a default of its own is refused before anything
    is built (`kanso.nautilus.strategy.refuse_own_bar_resolution`): a stage builds the sleeve
    from a version's manifest, which carries the field only where the file states one, so
    that default would stand there and not here. The refusal names the request's
    `version_source`, with a version's remedy for `version_hyp` — a construct's host — or the
    request's hypothesis, where it carries one, and `strategy.py`, with a card's, where it does
    not.
    """
    from kanso.nautilus.strategy import KansoStrategy, refuse_own_bar_resolution

    module = _module(request.strategy_source, "sleeve")
    cls = _entry(module, SLEEVE_ENTRY, KansoStrategy, "sleeve")
    certified = request.version_source
    refuse_own_bar_resolution(
        cls.config_cls,
        certified or "strategy.py",
        request.version_hyp or request.hyp.id,
        certified=certified is not None,
    )
    hyp = request.hyp
    grains = _bar_grains(request)
    extra: tuple[str, ...] = ()
    if any(construct == OVERLAY for construct, _, _ in request.modifiers):
        extra = grains[1:]
    scope = hyp.session_scope
    try:
        config = cls.config_cls(
            hyp_id=hyp.id,
            universe=tuple(hyp.universe),
            resolution=grains[0],
            extra_resolutions=extra,
            bar_resolution=hyp.bar_resolution,
            data_requirements=tuple(hyp.data_requirements),
            data_by_instrument=tuple(
                (name, tuple(kinds)) for name, kinds in sorted(hyp.data_by_instrument.items())
            ),
            session_scope=None
            if scope is None
            else (scope.series, scope.flag, tuple(scope.always)),
            capital=request.capital,
            sizing_budget=request.sleeve_budget,
            sizing_room=request.sleeve_room,
            max_position_pct=hyp.risk_limits.max_position_pct,
            max_drawdown_pct=hyp.risk_limits.max_drawdown_pct,
            max_leverage=hyp.risk_limits.max_leverage,
            venue_model=undated(request.venue_model),
            # The venue a run fills against is simulated and settles no funding, so the
            # sleeve's balance books it as this extraction does.
            books_funding=True,
            depth=None if hyp.depth is None else (hyp.depth.every_ns, hyp.depth.levels),
            **dict(request.overrides),
        )
    except ValueError as exc:
        raise ConfigError(f"strategy.py: {cls.config_cls.__name__}: {exc}") from None
    return cls, config


def tunable(request: RunRequest) -> dict[str, float]:
    """The sleeve's own numeric parameters, at the values this request would run them at.

    The author's fields, not the injected ones: the capital, the risk limits and the venue
    model are the hypothesis's, and moving them would perturb the framework rather than
    the idea. The values are read off the configuration the request builds, so an override
    already applied is what comes back.
    """
    from kanso.nautilus.strategy import tunable_fields

    _, config = _sleeve(request)
    return {name: getattr(config, name) for name in tunable_fields(config)}


def _modifier(
    construct: str,
    source: bytes,
    params: Mapping[str, object],
    hyp: Hypothesis,
    host: str,
) -> Any:
    """One attached construct, configured against the sleeve it modifies.

    Under the hypothesis's `depth` it is handed no book of its own, as its host is handed
    only the view: a subscription it makes to the book is refused.
    """
    from kanso.nautilus.strategy import KansoModifier

    module = _module(source, "modifier")
    cls = _entry(module, MODIFIER_ENTRY, KansoModifier, "modifier")
    if cls.construct != construct:
        raise ValidationError(
            f"strategy.py: {MODIFIER_ENTRY}.construct is {cls.construct!r}, but it was attached "
            f"as a {construct!r}"
        )
    try:
        config = cls.config_cls(host_strategy_id=host, hyp_id=hyp.id, **dict(params))
    except TypeError as exc:
        raise ConfigError(
            f"construct.params: {cls.config_cls.__name__} does not take these parameters: {exc}"
        ) from None
    modifier = cls(config=config)
    modifier._book_withheld = hyp.depth is not None
    return modifier


# --- the engine --------------------------------------------------------------


def engine_for() -> Any:
    """The backtest engine every run is built in: no logging, no analysis, an order rate no
    replay or backtest reaches (`SUBMIT_RATE`), and a portfolio analyzer that records no
    closed position.

    The engine's portfolio hands every position it closes to its analyzer's `record_trade`,
    which copies the whole series of its currency to append one row, so a card's time grew
    with the square of the trades it closed; `run_analysis=False` turns off only the report
    the engine reads it back for at the end. kanso reads nothing the analyzer holds — the
    extraction reads the cache (`_extract`) — so this analyzer's own `record_trade` is one
    that records nothing (`kanso.nautilus.facts`, where `doctor` re-checks what this rests
    on).
    """
    from nautilus_trader.backtest.engine import BacktestEngine
    from nautilus_trader.config import BacktestEngineConfig, LoggingConfig, RiskEngineConfig

    engine = BacktestEngine(
        config=BacktestEngineConfig(
            logging=LoggingConfig(bypass_logging=True),
            risk_engine=RiskEngineConfig(
                max_order_submit_rate=SUBMIT_RATE,
                max_order_modify_rate=SUBMIT_RATE,
            ),
            run_analysis=False,
        )
    )
    engine.portfolio.analyzer.record_trade = _unrecorded
    return engine


def _unrecorded(*_: object, **__: object) -> None:
    """What `engine_for`'s portfolio analyzer does with a position the portfolio closed:
    nothing."""


def add_venue(engine: Any, venue: Any, struck: Struck | None = None) -> None:
    """Add one venue configuration (`kanso.nautilus.venue.venue_config`) to a backtest engine,
    with the simulation modules every kanso venue loads — and, given a record that keeps
    points, under a dated spread or a period target, the venue half of `struck`
    (`kanso.nautilus.struck`)."""
    from nautilus_trader.backtest.node import (
        get_account_type,
        get_base_currency,
        get_book_type,
        get_fill_model,
        get_latency_model,
        get_oms_type,
        get_starting_balances,
    )
    from nautilus_trader.model.identifiers import Venue

    from kanso.nautilus.actions import modules

    engine.add_venue(
        venue=Venue(venue.name),
        oms_type=get_oms_type(venue),
        account_type=get_account_type(venue),
        base_currency=get_base_currency(venue),
        starting_balances=get_starting_balances(venue),
        # Through a string, so a leverage is the decimal it was written as rather than the
        # binary float that happens to be nearest to it.
        default_leverage=Decimal(str(venue.default_leverage)),
        bar_execution=venue.bar_execution,
        # A level-two book with queue position when the hypothesis holds one; see
        # `kanso.nautilus.venue`.
        book_type=get_book_type(venue),
        trade_execution=venue.trade_execution,
        queue_position=venue.queue_position,
        # Whether a resting limit the market only touched fills: the venue model's
        # `limit_fill`, built from the configuration the node's venue is built from — kanso's
        # own fill model under the print rules (`kanso.nautilus.tape`).
        fill_model=get_fill_model(venue),
        # How long the venue takes to see an order: the venue model's `latency_ms`, none when
        # it states none.
        latency_model=get_latency_model(venue),
        # The venue applies a corporate action one call before it matches the point that
        # carried the market past it, applies every quote and print the sleeve is handed, and,
        # under `print_through`, lands what is due by a print before it; see
        # `kanso.nautilus.actions`, `availability` and `tape`. Under a dated spread or a period
        # target it also keeps each name's last point, for the fills priced at it and the
        # stopped week's fills read at it (`kanso.nautilus.struck`).
        modules=modules(venue.name, struck),
    )


def execute(
    request: RunRequest,
    instruments: Sequence[object],
    groups: Sequence[Sequence[object]],
) -> RunResult:
    """Build an engine over this data, run the strategy in it, and extract the run.

    The data is checked against the requested window before anything is added, so a
    child handed points from another window refuses them rather than trading on them.
    The whole window is one chunk; `execute_chunked` is the form a card child runs.
    """
    return execute_chunked(request, instruments, [groups])


def execute_chunked(
    request: RunRequest,
    instruments: Sequence[object],
    chunks: Iterable[Sequence[Sequence[object]]],
    *,
    sink: Callable[[Sequence[object]], None] | None = None,
) -> RunResult:
    """Run the strategy over the window one chunk at a time, and extract the run once.

    Each chunk is a slice of the delivered span in time order, grouped one type per
    group, and holds every point of its instants: the engine is fed it, run in streaming
    mode to its end, and cleared, so what a card holds at any moment is one chunk beside
    the marks the extraction folds as the points pass (`Marks`) — the groups are let go
    once the chunk is ordered, and the ordered stream once it has run, so the next chunk
    is unpickled beside nothing of this one. Every chunk is checked as the whole window
    was: a point outside the window is refused, and so is a split the window holds and no
    definition schedules, and under a hypothesis that holds the book, a UTC day holding a
    name's market data and no change of its book (`_refuse_unbooked`). The cross-section
    markers are the chunk's own and follow the hypothesis's rule
    (`kanso.nautilus.cross_section.coincident`), and the sleeve is held for them from the
    first chunk on — even a first chunk holding no marker, such as the book changes of an
    hour before the first print, because a sleeve subscribes to markers when it starts, on
    the first chunk — which is the same dispatch the whole window gets because a chunk
    boundary falls between instants, never inside one. A feed the rule leaves unmarked is
    marked chunk by chunk, where two points of one series share an instant, and a sleeve
    that started on a chunk with none subscribes the markers when a chunk that has them
    comes (`KansoStrategy._bind_markers`).

    The chunks are checked and ordered as `checked_chunks` does it for both code paths, and
    `sink`, when given, is handed each chunk's ordered stream before it runs — what a replay
    records as released, a chunk at a time, rather than the window held whole beside it.

    Engine facts this relies on (nautilus_trader 1.231.0): `run(streaming=True)` pauses
    after the data it holds is exhausted without finalising; `clear_data` drops the stream
    and keeps the instruments; `end` finalises once every chunk has run.
    """
    from kanso.nautilus.cross_section import coincident, warm

    model = VenueModel.model_validate(dict(request.venue_model))
    marks = Marks(request, model, instruments)
    _seed_globals(request.snapshot_id)
    started = time.perf_counter()
    engine = engine_for()
    try:
        for venue in venue_configs(request.hyp, request.venue_model, request.capital):
            add_venue(engine, venue, marks.record)
        if marks.record is not None:
            marks.record.listen(engine.kernel.msgbus)
        for instrument in instruments:
            engine.add_instrument(instrument)
        cls, config = _sleeve(request)
        strategy = cls(config=config)
        for construct, source, params in request.modifiers:
            engine.add_actor(
                _modifier(construct, source, params, request.hyp, cls.__name__),
            )
        if request.prefix is not None:
            warm(strategy, request.bounds[0])
        booked(strategy, request, marks.pricing)
        targeted(strategy, request, marks.record)
        engine.add_strategy(strategy)
        opens, closes = request.delivered
        marked = coincident(request.hyp)
        book = BOOK in request.hyp.data_requirements
        ran = False
        snapshots_read: dict[object, tuple[list[bytes], int]] = {}
        for points in checked_chunks(request, instruments, chunks, marks):
            strategy._hold_until_cross_section = marked or any(is_marker(p) for p in points)
            if ran and strategy._hold_until_cross_section:
                strategy._bind_markers()
            if sink is not None:
                sink(points)
            _load_stream(engine, points, book=book)
            del points
            engine.run(start=opens, end=closes - 1, streaming=True)
            ran = True
            marks.price(_fills_since(engine.cache, snapshots_read))
            marks.next_chunk()
            engine.clear_data()
        if ran:
            engine.end()
        card = _extract(request, engine, marks, strategy._target_record(), strategy._sized_record())
        intents = _intents(strategy)
        commands = strategy._command_tally.summary()
    finally:
        engine.dispose()
    return RunResult(
        run=card,
        wall_s=time.perf_counter() - started,
        peak_mem_gb=_own_peak_gb(),
        intents=intents,
        commands=commands,
    )


def _intents(strategy: Any) -> tuple[tuple[int, str, str, float, str, float | None], ...]:
    """The order intents a sleeve recorded, as a run carries them."""
    return tuple(
        (i.ts_event, i.instrument_id, i.side, i.qty, i.order_type, i.price)
        for i in strategy.intents
    )


def checked_chunks(
    request: RunRequest,
    instruments: Sequence[object],
    chunks: Iterable[Sequence[Sequence[object]]],
    marks: Marks,
) -> Iterator[tuple[object, ...]]:
    """Each chunk of a window as the engine delivers it, refused as the whole window would be.

    The one discipline both code paths run a window's chunks under — `execute_chunked` on
    the research path, `session.run_node_chunked` on the live one — so a chunk one path
    refuses, orders or marks is refused, ordered and marked the same on the other. Each
    chunk's groups are checked for a split no definition schedules, ordered and marked by
    the hypothesis's rule (`kanso.nautilus.cross_section.coincident`), and folded into
    `marks`, which refuses a point outside the window; under a hypothesis that holds the
    book, every UTC day before the chunk's first instant is held to a change of each name's
    book (`_refuse_unbooked`). A chunk that holds nothing is not handed on. Once the last
    chunk has been taken, a window that held nothing is refused (`Marks.check`) and so is a
    last day without its book. A consumer that stops early — a node that halted — is not
    asked about the days it never reached.
    """
    from kanso.nautilus.cross_section import coincident

    marked = coincident(request.hyp)
    book = BOOK in request.hyp.data_requirements
    fed: dict[int, set[Any]] = {}
    changed: dict[int, set[Any]] = {}
    for groups in chunks:
        splits.unscheduled(instruments, chain.from_iterable(groups), request.span)
        points = _ordered(groups, coincident=marked)
        del groups
        marks.take(points)
        if not points:
            continue
        if book:
            _refuse_unbooked(request, fed, changed, before=int(points[0].ts_init))  # type: ignore[attr-defined]
            _book_days(points, fed, changed)
        yield points
        del points
    marks.check()
    if book:
        _refuse_unbooked(request, fed, changed)


def _book_days(
    points: Sequence[object], fed: dict[int, set[Any]], changed: dict[int, set[Any]]
) -> None:
    """Add to `fed` the instruments each UTC day of this stream holds market data for — bars,
    quotes, prints or book changes — and to `changed` those whose book it changed that day;
    both keyed by the day's number since the epoch."""
    for point in points:
        kind = type(point)
        if kind is OrderBookDeltas or kind is OrderBookDelta:
            name = point.instrument_id  # type: ignore[attr-defined]
            changed.setdefault(int(point.ts_init) // NS_PER_DAY, set()).add(name)  # type: ignore[attr-defined]
        elif kind is Bar:
            name = point.bar_type.instrument_id  # type: ignore[attr-defined]
        elif kind is TradeTick or kind is QuoteTick or kind is Unlit:
            name = point.instrument_id  # type: ignore[attr-defined]
        else:
            continue
        fed.setdefault(int(point.ts_init) // NS_PER_DAY, set()).add(name)  # type: ignore[attr-defined]


def _refuse_unbooked(
    request: RunRequest,
    fed: dict[int, set[Any]],
    changed: dict[int, set[Any]],
    *,
    before: int | None = None,
) -> None:
    """A hypothesis that holds the book is refused a UTC day that holds a name's market data
    and none of its book's changes: its venue would match that day's prints against the book
    the day before left, or against none. Asked of every day before `before` — a chunk's
    first instant, once every chunk of those days has been seen — and of every day once the
    window has run; the days asked are let go.

    The engine refuses a stream holding an instrument's data and none of its book data, and
    a run fed a day at a time was refused that way a day at a time. A card read an hour at a
    time is fed streams of an hour, of which a quiet one can hold prints after the book's
    last change, and the engine reads which names a stream holds off the first point of each
    batch it is handed, so it also refuses a name whose changes never begin one. Its check is
    turned off (`_load_stream`) and made here, of every point, a day at a time, as it was.
    """
    days = sorted(day for day in fed if before is None or day < int(before) // NS_PER_DAY)
    missing: dict[str, list[date]] = {}
    for day in days:
        for name in fed.pop(day) - changed.pop(day, set()):
            missing.setdefault(str(name), []).append(day_of(day * NS_PER_DAY))
    if missing:
        named = "; ".join(
            f"{name} on {', '.join(str(day) for day in found)}"
            for name, found in sorted(missing.items())
        )
        first = min(day for found in missing.values() for day in found)
        last = max(day for found in missing.values() for day in found)
        raise PreconditionError(
            f"data: {request.hyp.id} holds the book, and the catalog holds market data and no "
            f"book change for {named}",
            remedy=f"load the book for {', '.join(sorted(missing))} over {first}..{last} with "
            "`kanso data load`, then take a snapshot",
        )


def targeted(strategy: object, request: RunRequest, struck: Struck | None = None) -> None:
    """Hand a sleeve the period target its hypothesis declares, when it declares one, with the
    venue's record of the instant each fill's price was struck at (`struck`,
    `kanso.nautilus.struck`), which the run's venue keeps wherever a target is declared, and
    the week a stage restart resumes in (`RunRequest.resumed`), where it resumes in one.

    Every path that runs a sleeve calls this beside `booked`, with the request its run is
    extracted from, so a card, a certificate, a replay and a stage hold one sleeve to one
    rule, applied by the harness (`kanso.nautilus.strategy.KansoStrategy.period_stopped`), and
    record each fill of a stopped week at the instant the venue struck its price at, which no
    stream a sleeve is handed can say: in nautilus_trader 1.231.0 the venue fills a resting
    order while it applies a point, before the strategy is handed that point.
    """
    from kanso.nautilus.cross_section import target

    if request.hyp.period_target is not None:
        target(strategy, request.hyp.period_target, struck, request.resumed)


def booked(strategy: object, request: RunRequest, struck: Struck | None = None) -> None:
    """Hand a sleeve the book policy its request runs under, when the hypothesis has one, and
    the dated spread table its venue model states, when it states one, with the venue's record
    of the instant each fill was priced at (`struck`, `kanso.nautilus.struck`).

    Every path that runs a sleeve calls this beside `arm` and `warm`, with the request its
    run is extracted from, so the harness cuts the periods the extraction cuts and settles
    them with the same policy from the same place, and charges each fill the row the
    extraction charges it, read off the same record.
    """
    from kanso.nautilus.cross_section import book, dated

    rows = dated_rows(request.venue_model)
    if rows:
        if struck is None:
            raise PreconditionError(
                f"costs.spread: dated and {request.hyp.id}'s run keeps no record of the "
                "instant its venue priced each fill at, which the table is read at",
                remedy="run the hypothesis through a kanso runner, which keeps one",
            )
        dated(strategy, rows, struck)
    policy = policy_of(request.hyp.book)
    if policy is None:
        return
    book(
        strategy,
        policy,
        request.bounds[0],
        request.period_ns,
        cushion=request.cushion,
        settled_ns=request.settled_ns,
        carried_from_ns=request.carried_from_ns,
    )


def _own_peak_gb() -> float:
    """The peak resident size of the process that ran this, in gibibytes."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * _MAXRSS_BYTES / GIB


_MARKET: Final = (QuoteTick, TradeTick, Unlit, Bar)
"""The market types a funding settlement never is, so `Marks.take` asks them nothing."""

_APPLIED: Final = (
    OrderBookDelta,
    OrderBookDeltas,
    OrderBookDepth10,
    InstrumentStatus,
    InstrumentClose,
)
"""The points beside a quote, a print and a bar that the engine hands a venue to apply, and
so that move its clock for a split (`Marks.feed`): in nautilus_trader 1.231.0
`BacktestEngine._run` hands each of these to its venue's `SimulatedExchange`, which hands it
to every loaded module's `pre_process` before applying it; an `Instrument` to the exchange's
`update_instrument`, which hands it to no module, so it applies no split, and which kanso
never streams; and every other point to the data engine alone."""

Point = tuple[int, str, float | None, float | None, float | None]
"""One stream point: `(ts_init, instrument, price, low, high)`. The price is the mark, and
the last two are the adverse range the point spans — a bar's low and high, a quote's bid and
ask, a trade's own price twice — or nothing, for a point that prices nothing."""


class _Fold:
    """What one return period folds the points inside it into.

    A name whose instrument declares a split is folded by era as well — how many of its
    splits had taken effect when a point was printed — into `marked`, `era_lows` and
    `era_highs`, rather than into `lows` and `highs`, because its prices are published in the
    shares of their own era (`Marks.periods` restates them). The venue's clock for a split is
    the run's, not a period's, and is kept on `Marks` (`Marks.applied`).
    """

    __slots__ = ("end", "era_highs", "era_lows", "highs", "lows", "marked", "marks")

    def __init__(self) -> None:
        self.end = 0
        self.marks: dict[str, tuple[int, float]] = {}
        self.lows: dict[str, float] = {}
        self.highs: dict[str, float] = {}
        self.marked: dict[str, tuple[int, float, int]] = {}
        self.era_lows: dict[tuple[str, int], float] = {}
        self.era_highs: dict[tuple[str, int], float] = {}

    def mark(self, key: str, ts: int, price: float) -> None:
        """The last price printed for a name; at one instant, the greatest — which is what
        the sorted stream this replaces left last, so a mark is the same whatever order the
        points of an instant arrive in."""
        held = self.marks.get(key)
        if held is None or ts > held[0] or (ts == held[0] and price > held[1]):
            self.marks[key] = (ts, price)


class Marks:
    """The extraction's reading of the points, folded as they pass.

    This is both the clock the return periods are cut on — a period exists when it holds
    at least one data event, and ends at the last one it holds — and the marks the equity
    curve is struck at: each period's last price per name and the adverse range printed
    inside it, and each name's quoted half-spread for the fills that follow. Everything is
    folded point by point, so a run may be fed its window in chunks and hold no chunk
    beyond the marks it leaves; a whole window fed at once folds to the same values,
    because nothing here depends on the order the points arrive in.

    A point is admitted over the delivered span — the warmup prefix the request names and
    the window — and refused outside it. Points before the window's open leave marks and
    nothing else: no period ends inside the prefix, and no range is taken from it, so a
    name that last printed in the prefix is marked at that print in the first period
    rather than at nothing. Whether the window held anything at all is asked by `check`.

    The quotes are kept per chunk, each name's as three flat arrays — instant, bid and ask, in
    the order they were folded — and `price` reads every fill not yet priced against the last
    quote of its name at or before it, from this chunk's quotes or the last quote the previous
    chunk left: the quote the fill's half-spread is read from under `spread: quotes`, and the
    one `struck` holds its price to. Of several quotes at one instant the last folded is that
    quote, as it is the last the venue applied there. `next_chunk` lets the chunk's quotes go.

    A funding point is a settlement (`settlements`): its instant, its instrument, its rate,
    and the mark its payment is struck at — the instrument's last print at or before the
    instant, the greatest of several at one instant, exactly as a period's mark is chosen.
    A print is credited to the first settlement of its name at or after it, and the mark of
    each settlement is the latest credited at or before it, so nothing beyond one print per
    settlement is held. That needs the settlements a print belongs to known before the
    print arrives, which is what `take` arranges: a chunk's settlements are folded before
    its prints, and a chunk is a slice of time, so a print a later chunk's settlement
    reaches back to is one print per name, carried. It also needs each name's settlements
    folded in time order — a later one folded first would take the carried print from an
    earlier one — which both callers give it: the catalog serves a name's funding as one
    time-sorted series, and chunks are cut in time. A settlement of a name that has not
    printed by then is marked at nothing, and nothing can be held at it, since a fill
    needs a price.

    Under a dated spread a fill pays the row in force at the instant its price was struck at,
    which is the venue's to say and is read off it (`pricing`, `kanso.nautilus.struck`): the
    venue keeps each name's last point as it applies it and each fill's when it is made, and
    `priced` reads that, so nothing here depends on the order a chunk's points or its groups
    arrive in. A run that builds its marks after its venue has run — a stage's, from each
    version's own view — hands them the record its venue kept.

    **A period is read in the shares held at its end.** The catalog's prices are as they were
    published, each in the share count of the instant it was printed at, and a split the
    venue applies changes the count a position holds (`kanso.nautilus.actions`), so a period
    holding a name's split holds prices in two counts. The instruments the run is handed name
    each split (`splits.schedule_of`), and a name that declares one is folded by era — how
    many of its splits had taken effect by the instant each point was printed at, its
    `ts_event` — and `periods` hands each period back with every price of such a name divided
    into the era in force at its end (`_restated`): its adverse range, and its mark, carried
    forward from an earlier period when it has not printed since. The era in force is the
    venue's: the venue applies a split when a point of its own venue printed at or after the
    split's instant reaches it, whichever name printed it, at that point's `ts_init`, and the
    runner books the split's adjustment at that same instant (`_adjusted`). So the venue's
    clock (`applied`) is, for each split, the earliest `ts_init` of a point of the name's
    venue printed at or after its instant, and a split is in force at an end when that is at
    or before the end — the instant the runner booked the count it holds there, which is the
    same instant by construction. The clock is the feed's, not a view's: a card and a replay
    fold the whole feed their venue was handed, and a stage version and a book member, whose
    marks fold their own points only, are handed the feed the shared venue was handed
    (`clocked`), where a stage-mate's print may be the one that applied the split, and which
    replaces whatever the view's own points read — a halted stage's view holds points the
    venue was never handed. A
    one-for-five held through its ex-date, with its week's low printed the day before at
    10.19 and the shares held at the week's end bought at 53.51, was valued at 10.19 a share;
    read in the new shares the low is 50.95. Without a split, nothing is restated and a
    period is what it folded. Engine facts this relies on (nautilus_trader 1.231.0): the
    backtest engine hands each bar, quote, print, book change, instrument status and
    instrument close to the exchange of its own instrument's venue in `ts_init` order, and
    the exchange hands it to each loaded module's `pre_process`, the point itself with the
    `ts_event` and `ts_init` its loader wrote, before matching it.
    """

    def __init__(self, request: RunRequest, model: VenueModel, instruments: Iterable[Any]) -> None:
        self.opens, self.closes = request.delivered
        self.measured, _ = request.bounds
        self.period_ns = request.period_ns
        self.span = request.span
        self.window = request.window
        self.hyp_id = request.hyp.id
        self.quotes = model.costs.spread == "quotes"
        self.fixed_half = fixed_half_spread(model.costs.fixed_bps)
        self.levelled = BOOK in request.hyp.data_requirements
        self.prefix = _Fold()
        self._folds: dict[int, _Fold] = {}
        self._fold_at: tuple[int, _Fold] | None = None
        """The period the last point inside the window was folded into, and its index."""
        self._series: dict[str, tuple[array[int], array[float], array[float]]] = {}
        self._last_quote: dict[str, tuple[int, float, float]] = {}
        self._quote_of: dict[str, tuple[float, float] | None] = {}
        self._settled: list[tuple[int, str, float]] = []
        self._instants: dict[str, list[int]] = {}
        self._credited: dict[tuple[str, int | None], tuple[int, float]] = {}
        self.dated = model.costs.dated or ()
        self._effective: dict[str, list[int]] = {}
        """Each name that declares a split: the instant each of its splits takes effect, in
        order, which a point's era is counted against."""
        self._ratios: dict[str, tuple[float, ...]] = {}
        """Each such name's split ratios, in the same order."""
        instants: dict[str, set[int]] = {}
        for instrument in instruments:
            schedule = splits.schedule_of(instrument)
            if schedule:
                key = str(instrument.id)
                self._effective[key] = [split.effective_ns for split in schedule]
                self._ratios[key] = tuple(split.ratio for split in schedule)
                instants.setdefault(_venue_of(key), set()).update(self._effective[key])
        self.applied: dict[str, tuple[list[int], list[int]]] = {
            venue: (sorted(held), [_NEVER] * len(held)) for venue, held in instants.items()
        }
        """The venue's clock for a split: each venue whose names declare one, with every
        instant one of them takes effect, in order, and beside each the earliest `ts_init` of
        a point of the venue printed at or after it — the instant the venue applied the
        splits that take effect then — or `_NEVER` while no such point has reached it. That
        never falls as the instants rise, since a point printed past a later instant is
        printed past every earlier one, so the instants applied by an end are a prefix."""
        self._clock_of: dict[str, tuple[list[int], list[int]] | None] = {}
        """Each name `reach` has been handed, with its venue's clock, or `None` for a name of
        a venue none of whose names declares a split: looked up once a name. The clock's
        lists are only ever written in place, so what is held here is the clock."""
        struck_at = bool(self.dated) or request.hyp.period_target is not None
        self.record: Struck | None = (
            Struck(points=struck_at) if struck_at or self._effective else None
        )
        """The venue's record of the instant each fill's price was struck at and of the order
        it made its fills and applied its splits in, which the run keeps wherever a dated
        spread is charged, a period target declared or a split declared: the harness reads a
        stopped week's fills off it (`targeted`), and the extraction orders a split among the
        fills of its instant by it (`_adjusted`). Where a split alone is declared it is heard
        on the bus and its venue keeps no point (`Struck.points`), since the order is all such
        a run reads of it."""
        self.pricing: Struck | None = self.record if self.dated else None
        """The same record under a dated spread, which the table is read at: the run's own,
        or one a stage hands over."""

    def take(self, points: Iterable[object]) -> None:
        """Fold a chunk of points, its funding settlements first (see the class).

        A quote, a print or a bar is never a settlement, so only the other points are asked,
        and a flush marker folds nothing, so it is not handed on; a card folds every point of
        its window here, once.
        """
        later: list[object] = []
        for point in points:
            kind = type(point)
            if kind in _MARKET:
                later.append(point)
            elif kind is CustomData and type(point.data) is KansoCrossSection:  # type: ignore[attr-defined]
                continue  # a flush marker as the stream holds them; `is_marker` asks the rest
            elif is_marker(point):
                continue
            elif _funding_of(point) is None:
                later.append(point)
            else:
                self.feed(point)
        for point in later:
            self.feed(point)

    def feed(self, point: object) -> None:
        """Fold one point: its instant, its mark, its range and, for a quote, its spread.

        A quote, a print and a bar are folded from the prices they carry, read once each,
        and anything else as `_price_of`, `_range_of` and `_instrument_of` read it: the same
        values either way, since those read a quote, a print and a bar exactly so. Where a
        name declares a split, each point the venue applies is folded with the instant it was
        printed at, its `ts_event` (`fold`), and any other with none.
        """
        kind = type(point)
        split = bool(self.applied)
        if kind is QuoteTick:
            ts = int(point.ts_init)  # type: ignore[attr-defined]
            if not self.opens <= ts < self.closes:
                self._admitted(point)  # the refusal
            bid = float(point.bid_price)  # type: ignore[attr-defined]
            ask = float(point.ask_price)  # type: ignore[attr-defined]
            key = point.instrument_id.value  # type: ignore[attr-defined]
            printed = int(point.ts_event) if split else None  # type: ignore[attr-defined]
            self.fold(ts, key, (bid + ask) / 2.0, bid, ask, printed)
            held = self._series.get(key)
            if held is None:
                held = self._series[key] = (array("q"), array("d"), array("d"))
            held[0].append(ts)
            held[1].append(bid)
            held[2].append(ask)
            return
        if kind is TradeTick or kind is Unlit:
            ts = int(point.ts_init)  # type: ignore[attr-defined]
            if not self.opens <= ts < self.closes:
                self._admitted(point)  # the refusal
            price = float(point.price)  # type: ignore[attr-defined]
            printed = int(point.ts_event) if split else None  # type: ignore[attr-defined]
            self.fold(ts, point.instrument_id.value, price, price, price, printed)  # type: ignore[attr-defined]
            return
        if kind is Bar:
            ts = self._admitted(point)
            self.fold(
                ts,
                point.bar_type.instrument_id.value,  # type: ignore[attr-defined]
                float(point.close),  # type: ignore[attr-defined]
                float(point.low),  # type: ignore[attr-defined]
                float(point.high),  # type: ignore[attr-defined]
                int(point.ts_event) if split else None,  # type: ignore[attr-defined]
            )
            return
        ts = self._admitted(point)
        low, high = _range_of(point)
        key = _instrument_of(point) or ""
        applied = split and isinstance(point, _APPLIED)
        self.fold(ts, key, _price_of(point), low, high, int(point.ts_event) if applied else None)  # type: ignore[attr-defined]
        funding = _funding_of(point)
        if funding is not None:
            self.settle(ts, key, float(funding.rate))

    def _admitted(self, point: object) -> int:
        """The point's availability instant, refused outside the delivered span."""
        ts = int(point.ts_init)  # type: ignore[attr-defined]
        if not self.opens <= ts < self.closes:
            raise PreconditionError(
                f"data: a {type(point).__name__} published at {ts} lies outside the "
                f"requested window {self.span[0]}..{self.span[1]}",
                remedy="load the window the run asked for and nothing else",
            )
        return ts

    def fold(
        self,
        ts: int,
        key: str,
        price: float | None,
        low: float | None,
        high: float | None,
        printed: int | None = None,
    ) -> None:
        """Fold one mark, as `(ts_init, instrument, price, low, high)`, and the instant it was
        printed at, `printed`, for a point the venue applies — `None` for one it does not; a
        caller may pass `None` wherever no name declares a split, since a point of a venue
        none of whose names declares one moves no clock.

        The period of the last point is kept, since a stream's points run through one period
        after another; and `min(held, low)` is `low` exactly when `low < held`, `max` the same
        way round, so a range moves only then, as it is written here — a period's last instant
        likewise, and the mark as `_Fold.mark` moves it. A name that declares a split is folded
        the same way within each of its eras — the splits effective by `printed`, or by `ts`
        for a point printed at no other instant — and of two marks at one instant and one
        price the later era's is kept, so that too is the same in any order. A point the venue
        applies moves its clock (`reach`), which takes the earliest instant and so is the same
        in any order too."""
        era: int | None = None
        if self._effective:
            effective = self._effective.get(key)
            if effective is not None:
                era = bisect.bisect_right(effective, ts if printed is None else printed)
        if ts < self.measured:
            target = self.prefix
        else:
            index = (ts - self.measured) // self.period_ns
            at = self._fold_at
            if at is not None and at[0] == index:
                target = at[1]
            else:
                target = self._folds.get(index)  # type: ignore[assignment]
                if target is None:
                    target = self._folds[index] = _Fold()
                self._fold_at = (index, target)
            if ts > target.end:
                target.end = ts
            if low is not None and high is not None:
                if era is None:
                    lows = target.lows
                    held = lows.get(key)
                    if held is None or low < held:
                        lows[key] = low
                    highs = target.highs
                    held = highs.get(key)
                    if held is None or high > held:
                        highs[key] = high
                else:
                    in_era = (key, era)
                    held = target.era_lows.get(in_era)
                    if held is None or low < held:
                        target.era_lows[in_era] = low
                    held = target.era_highs.get(in_era)
                    if held is None or high > held:
                        target.era_highs[in_era] = high
        if printed is not None:
            self.reach(key, ts, printed)
        if price is not None:
            if era is None:
                marks = target.marks
                held_mark = marks.get(key)
                if (
                    held_mark is None
                    or ts > held_mark[0]
                    or (ts == held_mark[0] and price > held_mark[1])
                ):
                    marks[key] = (ts, price)
            else:
                candidate = (ts, price, era)
                held_era = target.marked.get(key)
                if held_era is None or candidate > held_era:
                    target.marked[key] = candidate
                    target.marks[key] = (ts, price)
            if key in self._instants:
                self._credit(key, ts, price)
            else:  # no settlement of the name yet: the print is carried, as `_credit` carries it
                slot = (key, None)
                held_credit = self._credited.get(slot)
                if (
                    held_credit is None
                    or ts > held_credit[0]
                    or (ts == held_credit[0] and price > held_credit[1])
                ):
                    self._credited[slot] = (ts, price)

    def reach(self, key: str, ts: int, printed: int) -> None:
        """Move the venue's clock (`applied`) for a point of `key` its venue was handed at
        `ts`, printed at `printed`: every split of the venue's names effective at or before
        `printed` was applied by `ts` at the latest. The clock never falls as the instants
        rise, so the instants this point moves are the ones before the first already applied
        by `ts`, read down from the last it reaches — and a point that moves none returns at
        once: one printed before the venue's first instant, or published no earlier than the
        instant its last was applied at, which no earlier one is applied after.

        This is asked of every point of a run that declares a split, so a name's venue is
        looked up once (`_clock_of`). Measured on 2026-11-16 over 400,000 prints, the best of
        seven: with the clock looked up and searched at every point, a declared split cost
        `take` 0.39 µs a point of the split name and 0.19 µs a point of another name of its
        venue, and `clocked` took 0.48 µs a point; with these returns, 0.19, 0.06 and 0.34."""
        try:
            held = self._clock_of[key]
        except KeyError:
            held = self._clock_of[key] = self.applied.get(_venue_of(key))
        if held is None:
            return
        effective, applied = held
        if printed < effective[0] or applied[-1] <= ts:
            return
        index = bisect.bisect_right(effective, printed)
        while index and applied[index - 1] > ts:
            index -= 1
            applied[index] = ts

    def clocked(self, points: Iterable[object]) -> None:
        """Read the venue's clock off `points`, the feed the venue was handed, where these
        marks fold one view of it — a stage version's own points, or a book member's — and
        once that view is folded.

        The shared venue applies a split at whichever point of its own venue first carries
        the market past it, a stage-mate's or another member's among them, and books it into
        the position the view holds; a view's own points need not hold that point, and read
        alone they left the view's prices in the old count beside the new count it held —
        measured on a book, a member holding 100 restated shares at the pre-split 10 struck
        90,994.98 where the book and the member run alone struck 99,994.98. Each point the
        venue applies moves the clock as `fold` moves it, and nothing else is folded: the
        view's own periods, marks and ranges are its own.

        The clock is the feed's alone: what folding the view moved it to is set aside first.
        A view can hold points the venue was never handed — a stage version is marked over
        its whole view after a halt, and the node releases nothing past it — and such a point
        applied nothing; kept, a stage-mate's bar past a split, unreleased, put the split in
        force at every later end while the venue held the old count, and the old shares were
        marked at the restated price. A book's feed holds every member's points, so there the
        clock is the one the view and the feed read together. It is set aside in place, so the
        clock `reach` holds for each name is still the one read."""
        if not self.applied:
            return
        for _, applied in self.applied.values():
            applied[:] = [_NEVER] * len(applied)
        for point in points:
            kind = type(point)
            if kind is QuoteTick or kind is TradeTick or kind is Unlit:
                key = point.instrument_id.value  # type: ignore[attr-defined]
            elif kind is Bar:
                key = point.bar_type.instrument_id.value  # type: ignore[attr-defined]
            elif isinstance(point, _APPLIED):
                key = _instrument_of(point) or ""
            else:
                continue
            self.reach(key, int(point.ts_init), int(point.ts_event))  # type: ignore[attr-defined]

    def settle(self, ts: int, key: str, rate: float) -> None:
        """Record one funding settlement: `rate` on what `key` holds at `ts`."""
        self._settled.append((ts, key, rate))
        instants = self._instants.setdefault(key, [])
        if ts not in instants:
            bisect.insort(instants, ts)
        carried = self._credited.pop((key, None), None)
        if carried is not None:
            self._credit(key, *carried)

    def _credit(self, key: str, ts: int, price: float) -> None:
        """Credit a print to the first settlement of its name at or after it, or carry it."""
        instants = self._instants.get(key, ())
        index = bisect.bisect_left(instants, ts)
        slot = (key, instants[index] if index < len(instants) else None)
        held = self._credited.get(slot)
        if held is None or ts > held[0] or (ts == held[0] and price > held[1]):
            self._credited[slot] = (ts, price)

    def settlements(self) -> tuple[tuple[int, str, float, float], ...]:
        """Every funding settlement folded, as `(ts, instrument, rate, mark)` in time order;
        the mark is nothing for a name that has not printed by then."""
        marked: dict[tuple[str, int], float] = {}
        for key, instants in self._instants.items():
            last: tuple[int, float] | None = None
            for instant in instants:
                last = self._credited.get((key, instant), last)
                marked[(key, instant)] = 0.0 if last is None else last[1]
        return tuple(sorted((ts, key, rate, marked[(key, ts)]) for ts, key, rate in self._settled))

    def check(self) -> None:
        """The refusal for a window the catalog holds nothing for; a prefix alone is no run."""
        if not self._folds:
            raise PreconditionError(
                f"data: the catalog holds nothing for {self.hyp_id} over "
                f"{self.window[0]}..{self.window[1]}",
                remedy="run `kanso data load` for the window, then take a snapshot",
            )

    def periods(self) -> tuple[_Fold, ...]:
        """Every return period that held a point, in order, read in the shares held at its end
        (`_restated`) where a name declares a split, and as folded where none does."""
        folded = tuple(self._folds[index] for index in sorted(self._folds))
        return self._restated(folded) if self._effective else folded

    def _restated(self, folds: tuple[_Fold, ...]) -> tuple[_Fold, ...]:
        """Each period with every price of a name that declares a split put on the basis in
        force at its end (`era`), the one function every price of such a name is read
        through before anything values a position at it.

        A range printed in another era is divided by the ratios of the splits between, as
        `splits.restating` multiplies them (`_basis`), and the lowest of the restated lows is
        the low — of two equal, the earlier era's, so the result does not depend on the order
        the eras were folded in. So is the name's mark, from the period it was last printed
        in, which is carried into a period the name did not print in once the era in force
        moves past the one it was printed in. Every other name, and a price already in the
        era in force, is read as folded. The folds themselves keep what was printed; a new
        fold is handed back for each period, so this can be read again and reads the same."""
        carried: dict[str, tuple[int, float, int]] = dict(self.prefix.marked)
        made: list[_Fold] = []
        for fold in folds:
            carried.update(fold.marked)
            read = _Fold()
            read.end = fold.end
            read.marks = dict(fold.marks)
            read.lows = dict(fold.lows)
            read.highs = dict(fold.highs)
            ending = {key: self.era(key, fold.end) for key in self._effective}
            for key, era in ending.items():
                mark = carried.get(key)
                if mark is not None and mark[2] != era:
                    read.marks[key] = (mark[0], mark[1] / _basis(self._ratios[key], mark[2], era))
            for (key, era), low in sorted(fold.era_lows.items()):
                value = low / _basis(self._ratios[key], era, ending[key])
                held = read.lows.get(key)
                if held is None or value < held:
                    read.lows[key] = value
            for (key, era), high in sorted(fold.era_highs.items()):
                value = high / _basis(self._ratios[key], era, ending[key])
                held = read.highs.get(key)
                if held is None or value > held:
                    read.highs[key] = value
            made.append(read)
        return tuple(made)

    def era(self, key: str, end: int) -> int:
        """How many of a split name's splits are in force at `end`: those whose instant the
        venue's clock (`applied`) applied at or before it — the instants applied by an end
        are a prefix of the venue's, and the name's are counted up to the last of them."""
        effective, applied = self.applied[_venue_of(key)]
        reached = bisect.bisect_right(applied, end)
        return bisect.bisect_right(self._effective[key], effective[reached - 1]) if reached else 0

    def price(self, events: Sequence[Any]) -> None:
        """Read every fill not yet priced against the last quote of its name at or before it,
        in this chunk or carried from the last one; a fill before any quote of its name is
        read against none."""
        ordered: dict[str, tuple[Any, Any, Any]] = {}
        for event in events:
            key = str(event.id)
            if key in self._quote_of:
                continue
            name = str(event.instrument_id)
            series = ordered.get(name)
            if series is None:
                series = ordered[name] = self._ordered(name)
            times, bids, asks = series
            ts = int(event.ts_event)
            index = int(np.searchsorted(times, ts, side="right"))
            if index > 0:
                self._quote_of[key] = (float(bids[index - 1]), float(asks[index - 1]))
            else:
                carried = self._last_quote.get(name)
                self._quote_of[key] = (
                    (carried[1], carried[2]) if carried is not None and carried[0] <= ts else None
                )

    def priced(self, event: Any) -> int | None:
        """The instant a fill's dated width is read at, as its record keeps it: the instant
        the venue struck its price at (`pricing`), or the fill's own where the venue had applied
        nothing of its name. `None` when no dated spread is charged, which the record leaves
        unwritten."""
        if self.pricing is None:
            return None
        at = self.pricing.at(event)
        return int(event.ts_event) if at is None else at

    def _ordered(self, name: str) -> tuple[Any, Any, Any]:
        """This chunk's quotes of `name` in time order, an instant's in the order folded: the
        arrays as they are when they were folded in order, which every chunk is."""
        held = self._series.get(name)
        if held is None:
            empty = np.empty(0, dtype=np.int64)
            return empty, np.empty(0), np.empty(0)
        times = np.frombuffer(held[0], dtype=np.int64)
        bids = np.frombuffer(held[1], dtype=np.float64)
        asks = np.frombuffer(held[2], dtype=np.float64)
        if times.size > 1 and bool(np.any(times[1:] < times[:-1])):
            order = np.argsort(times, kind="stable")
            return times[order], bids[order], asks[order]
        return times, bids, asks

    def half(self, event: Any) -> float:
        """The fraction of notional one side of the spread costs this fill: the stated
        width's half, under `spread: quotes` the half of the quote `price` read it against
        — the stated width's half, when the model states one, for a fill with no quote before
        it, and nothing when it states none — and under `spread: dated` the half of its row's
        width at the instant its price was struck at (`priced`)."""
        at = self.priced(event)
        if at is not None:
            return dated_half_spread(self.dated, str(event.instrument_id), at)
        if not self.quotes:
            return self.fixed_half
        quote = self._quote_of.get(str(event.id))
        return self.fixed_half if quote is None else quote_half_spread(*quote)

    def struck(self, event: Any) -> bool:
        """Whether this fill was struck at the touch and carries the spread in its price: every
        fill on a venue that matches a level-two book, and otherwise a buy at or above the ask
        of the quote `price` read it against, or a sale at or below its bid (`at_touch`)."""
        if self.levelled:
            return True
        return at_touch(
            float(event.last_px),
            sell=_sold(event),
            quote=self._quote_of.get(str(event.id)),
        )

    def next_chunk(self) -> None:
        """Let this chunk's quotes go, keeping each name's last for the fills that follow."""
        for name in self._series:
            times, bids, asks = self._ordered(name)
            if times.size:
                ts = int(times[-1])
                held = self._last_quote.get(name)
                if held is None or ts >= held[0]:
                    self._last_quote[name] = (ts, float(bids[-1]), float(asks[-1]))
        self._series.clear()


_NEVER: Final = (1 << 63) - 1
"""An instant after any a point is published at: when the venue applies a split no point
has carried its market past."""


def _venue_of(key: str) -> str:
    """The venue an instrument id names, after its last dot."""
    return key.rpartition(".")[2]


def _basis(ratios: Sequence[float], since: int, until: int) -> float:
    """What a price printed in a name's era `since` is divided by to be quoted in the shares
    of era `until`: the product of the ratios of the splits between, multiplied in order from
    one, as `splits.restating` multiplies them — one when nothing is between, and its
    reciprocal for an era already past `until`, a price printed in shares the venue has not
    yet split into."""
    factor = 1.0
    for ratio in ratios[min(since, until) : max(since, until)]:
        factor *= ratio
    return factor if since <= until else 1.0 / factor


def _sold(event: Any) -> bool:
    """Whether a fill event is a sale."""
    from nautilus_trader.model.enums import OrderSide

    return bool(event.order_side == OrderSide.SELL)


def folded(request: RunRequest, stream: Sequence[Point], instruments: Iterable[Any] = ()) -> Marks:
    """The marks a plain stream of `(ts_init, instrument, price, low, high)` folds to, each a
    point the venue applies, printed at the instant it was published at, of `instruments`."""
    marks = Marks(request, VenueModel.model_validate(dict(request.venue_model)), instruments)
    for ts, key, price, low, high in stream:
        marks.fold(ts, key, price, low, high, ts)
    return marks


def checked(
    request: RunRequest,
    instruments: Sequence[object],
    groups: Sequence[Sequence[object]],
) -> Marks:
    """Everything a run refuses before it builds an engine, and then its clock.

    Two refusals, both about data the run was handed rather than about the strategy. A
    point published outside the requested window is the embargo, re-checked here because
    a card is handed its points across a process boundary. A split the window holds and
    the instrument's definition does not schedule is the other: the run would trade
    through the corporate action and report it as return, so it is refused with the entry
    the operator has to write.

    Every path that extracts a run makes these refusals — `execute` and
    `session.run_node_chunked` chunk by chunk (`checked_chunks`), `node._realised` here over
    its whole window — because a refusal one path makes and another does not is a
    divergence waiting to happen. `run_subprocess`
    makes the split half of it once more in the parent, before the child exists, so a card
    refuses with a message an operator can read instead of crashing with one only the run
    records. The split check runs over the whole delivered span: a split inside the warmup
    prefix adjusts no position, but the venue restates the book at it, and an undeclared
    one would leave the harness's prices wrong without a refusal.
    """
    splits.unscheduled(instruments, chain.from_iterable(groups), request.span)
    marks = Marks(request, VenueModel.model_validate(dict(request.venue_model)), instruments)
    marks.take(chain.from_iterable(groups))
    marks.check()
    return marks


def _price_of(point: object) -> float | None:
    """The price a point marks its instrument at: a bar close, a quote mid, a trade."""
    if isinstance(point, Bar):
        return float(point.close)
    if isinstance(point, QuoteTick):
        return (float(point.bid_price) + float(point.ask_price)) / 2.0
    if isinstance(point, TradeTick):
        return float(point.price)
    return None


def _funding_of(point: object) -> Any:
    """The funding settlement a point is, the catalog's wrapper taken off, or `None`."""
    inner = getattr(point, "data", point)
    return inner if isinstance(inner, _funding_type()) else None


@cache
def _funding_type() -> type:
    """The funding type, imported once: `kanso.data` is not imported with this module."""
    from kanso.data.types import Funding

    return Funding


def _range_of(point: object) -> tuple[float | None, float | None]:
    """The adverse range a point spans: a bar's low and high, a quote's bid and ask, a
    trade's own price on both sides, and nothing for a point that prices nothing."""
    if isinstance(point, Bar):
        return float(point.low), float(point.high)
    if isinstance(point, QuoteTick):
        return float(point.bid_price), float(point.ask_price)
    if isinstance(point, TradeTick):
        price = float(point.price)
        return price, price
    return None, None


def _ordered(groups: Sequence[Sequence[object]], *, coincident: bool = False) -> tuple[object, ...]:
    """The window as the engine delivers it: book batches, stable `ts_init` order, then
    flush markers."""
    from kanso.nautilus.cross_section import ordered

    return ordered(groups, coincident=coincident)


def _load_stream(engine: Any, points: Sequence[object], *, book: bool = False) -> None:
    """Add the ordered stream in order, validating the first run of each kind, then sort once.

    The engine's validation reads the first point of an `add_data` call alone and assumes
    the rest are of its type; what it does is idempotent for a kind of point — a type, and
    the instrument or bar type the point is of — so a call validated for the first run of a
    kind in a stream has done everything a call for each later run would. Markers are
    `CustomData` and need `CLIENT_ID`; bars, quotes and trades do not. So each run of one
    type that begins a kind not yet seen in this stream is added validated, and everything
    between those runs is added unvalidated, a stretch of several types to a call, in the
    order the ordered stream holds it — which `sort_data`'s stable sort then preserves, so a
    marker that follows its cohort still follows it after the sort.

    That is the stream the engine was handed a run to a call, in the same order, after the
    same validations: what differs is the cost. A stream of prints and quotes marked
    point by point changes type at almost every point, and a validated call sorts every
    instrument id the cache holds, comparing ids by their names: measured on 2026-10-12 on
    three sessions of eight names' quotes and prints, a call a run took 23 % of a card's
    time. An unvalidated call is told nothing about the types it is handed, and needs to
    be told nothing: it extends the stream and records each point under its own type
    (`kanso.nautilus.facts`).

    Under `book` — a hypothesis that holds a level-two book — market data is added without
    the engine's validation, whose one consequence here is that it refuses to run a stream
    holding an instrument's market data and none of its book changes. It reads that off the
    first point of each call alone (`kanso.nautilus.facts`), and a run of one type holds
    several names: a quiet name whose changes always follow another's, so never begin a run,
    and whose prints begin runs of their own between flush markers, is refused though its
    book is in the stream. Measured on 2026-10-03 on five crypto perpetuals' books and prints
    read an hour at a time: one was refused on the last six seconds of an hour, a chunk that
    held 49 of its changes and 18 of its prints, none of the changes first in a run.
    A chunk can also hold the prints after a name's last change of an hour. So the refusal is
    made of each UTC day instead, of every point, as it was when a run was fed a day at a
    time (`_refuse_unbooked`). Nothing else validation does is lost: the venue's market-data
    client was registered when the venue was added, and every instrument was added before
    any point.
    """
    from nautilus_trader.model.identifiers import ClientId

    plain = (Bar, QuoteTick, TradeTick, Unlit, OrderBookDelta, OrderBookDeltas)
    seen: set[tuple[type, object]] = set()
    unchecked: list[object] = []
    start = 0
    while start < len(points):
        first = points[start]
        kind = type(first)
        end = start + 1
        while end < len(points) and type(points[end]) is kind:
            end += 1
        held = kind in plain
        of = _kind_of(first)
        if (book and held) or of in seen:
            unchecked.extend(points[start:end])
        else:
            seen.add(of)
            if unchecked:
                engine.add_data(unchecked, validate=False, sort=False)
                unchecked = []
            engine.add_data(
                list(points[start:end]),
                client_id=None if held else ClientId(CLIENT_ID),
                validate=True,
                sort=False,
            )
        start = end
    if unchecked:
        engine.add_data(unchecked, validate=False, sort=False)
    if points:
        engine.sort_data()


def _kind_of(point: object) -> tuple[type, object]:
    """What the engine's validation of a call reads off its first point: the point's type and
    the bar type or instrument it is of, nothing for a point of neither."""
    if type(point) is Bar:
        return Bar, point.bar_type  # type: ignore[attr-defined]
    return type(point), getattr(point, "instrument_id", None)


# --- the extraction ----------------------------------------------------------


def multipliers_of(instruments: Iterable[Any]) -> dict[str, float]:
    """Each resolved definition's contract multiplier, by instrument id.

    The one table every notional kanso strikes is read from: a fill's `qty x px x
    multiplier` in the extraction below, and the day's traded volume a certification holds
    that fill to (`kanso.certify.run._daily_volume`), so a contract and a share are compared
    in the same unit whichever the bar counted.
    """
    return {str(instrument.id): float(instrument.multiplier) for instrument in instruments}


def schedules_of(instruments: Iterable[Any]) -> dict[str, tuple[splits.Split, ...]]:
    """Each resolved definition's split schedule, by instrument id: what a trade's ledger and a
    split's adjustment are matched against (`_trades`, `_adjusted`)."""
    return {str(instrument.id): splits.schedule_of(instrument) for instrument in instruments}


def increments_of(instruments: Iterable[Any]) -> dict[str, float]:
    """Each resolved definition's price increment, by instrument id: the tick a venue model's
    `slippage_ticks` is counted in."""
    return {str(instrument.id): float(instrument.price_increment) for instrument in instruments}


def _extract(
    request: RunRequest,
    engine: Any,
    marks: Marks,
    period_stops: PeriodStops | None = None,
    sized: tuple[Sized, ...] = (),
) -> CardRun:
    """The one measured object: returns, equity, trades and fills with costs applied, and
    the book policy applied once at each period end; with what the sleeve's period target did
    over the run and the bases a `cap: room` rule sized its entries to, as its harness
    recorded them (`period_stops`, `sized`), carried as they were handed."""
    model = VenueModel.model_validate(dict(request.venue_model))
    cache = engine.cache
    multipliers = multipliers_of(cache.instruments())
    increments = increments_of(cache.instruments())
    positions = _positions(cache)
    events, owners = _fill_events(positions, marks.record)
    marks.price(events)
    fills = tuple(
        _fill(
            event,
            multipliers,
            marks.half(event),
            model,
            increments.get(str(event.instrument_id), 0.0),
            limit_at(cache.order(event.client_order_id), event.trade_id),
            touched=marks.struck(event),
            priced_ns=marks.priced(event),
        )
        for event in events
    )
    by_position: dict[int, list[Fill]] = {}
    for owner, made in zip(owners, fills, strict=True):
        by_position.setdefault(owner, []).append(made)
    schedules = schedules_of(cache.instruments())
    adjustments = _adjusted(positions, schedules, marks.record, events)
    curve = _equity(request, marks, fills, multipliers, adjustments)
    trades = _trades(positions, by_position, multipliers, schedules, curve.funding)
    return CardRun(
        window=request.window,
        period=request.period,
        period_ends_ns=curve.ends,
        returns=curve.returns,
        equity=curve.equity,
        trades=trades,
        fills=fills,
        capital=request.capital,
        currency=model.currency,
        venue_model=dict(request.venue_model),
        held=curve.held,
        cushion=curve.cushion,
        carry=curve.carry,
        worst_ratio=curve.worst_ratio,
        funding=curve.funding,
        period_stops=period_stops,
        adjustments=adjustments,
        sized=sized,
    )


@dataclass(frozen=True)
class _Curve:
    """What `_equity` strikes at every period end, each series parallel to `ends`.

    The three book series are empty when the hypothesis declares no policy, so a run
    without one is the run it always was, byte for byte.
    """

    ends: tuple[int, ...]
    returns: tuple[float, ...]
    equity: tuple[float, ...]
    held: tuple[Held, ...]
    cushion: tuple[float, ...] = ()
    carry: tuple[float, ...] = ()
    worst_ratio: tuple[float | None, ...] = ()
    funding: tuple[FundingPayment, ...] = ()


def _positions(cache: Any) -> tuple[Any, ...]:
    """Every position the run held, superseded ones included, in a stable order.

    Under netting the engine keeps one position id per instrument and strategy and reuses
    it: closing a position and opening the next one produces one live object, with the
    previous one copied into the cache's snapshots. The trade record is therefore the
    snapshots plus whatever is live, and it is ordered by time rather than by id, because
    a snapshot's id carries a fresh UUID and would order differently on every run.
    """
    found = [*cache.position_snapshots(), *cache.positions()]
    found.sort(key=lambda p: (p.ts_opened, p.ts_closed or 0, str(p.instrument_id)))
    return tuple(found)


def _fill_events(
    positions: Sequence[Any], heard: Struck | None = None
) -> tuple[tuple[Any, ...], tuple[int, ...]]:
    """Every fill the run produced, once each, and which position each one belongs to.

    Fills are read off the positions they made rather than off the order book, because a
    position is what a trade is; a fill that flipped a net position is split by the engine
    into two events on two positions, so identity is checked rather than assumed.

    They are ordered by instant and name, and then by order and trade id — except that at an
    instant the venue applied a split of the name at, the fills it matched before the split
    come before those it matched after, as the venue's record (`heard`) orders them, which is
    where `Adjustment.fills_before` counts them from (`_adjusted`). A run with no record, or
    no split at a fill's instant, is ordered as it always was.
    """
    record = Struck() if heard is None else heard
    applied = {} if heard is None else _applied_at(positions, heard)
    seen: set[str] = set()
    owned: list[tuple[Any, int]] = []
    for index, position in enumerate(positions):
        for event in position.events:
            key = str(event.id)
            if key in seen:
                continue
            seen.add(key)
            owned.append((event, index))

    def ordered(pair: tuple[Any, int]) -> tuple[int, str, int, str, str]:
        event = pair[0]
        name = str(event.instrument_id)
        held = applied.get((name, int(event.ts_event)))
        return (
            int(event.ts_event),
            name,
            0 if held is None else bisect.bisect_left(held, record.heard(event)),
            str(event.client_order_id),
            str(event.trade_id),
        )

    owned.sort(key=ordered)
    return tuple(event for event, _ in owned), tuple(index for _, index in owned)


def _split_events(positions: Sequence[Any]) -> list[Any]:
    """Every split adjustment of these positions, once each: a netting position that closed
    and reopened lives in the cache twice, and an event with no quantity change is none."""
    seen: set[str] = set()
    found: list[Any] = []
    for position in positions:
        for event in position.adjustments:
            key = str(event.id)
            if key in seen or event.quantity_change is None:
                continue
            seen.add(key)
            found.append(event)
    return found


def _applied_at(positions: Sequence[Any], record: Struck) -> dict[tuple[str, int], list[int]]:
    """Each name and instant the venue applied a split of these positions at, with how many
    fills had been heard when it applied each, in order (`Struck.split`)."""
    found: dict[tuple[str, int], list[int]] = {}
    for event in _split_events(positions):
        found.setdefault((str(event.instrument_id), int(event.ts_init)), []).append(
            record.split(event)
        )
    for held in found.values():
        held.sort()
    return found


def _fills_since(cache: Any, read: dict[object, tuple[list[bytes], int]]) -> list[Any]:
    """The fills `Marks.price` is handed after a chunk: every fill of the positions the cache
    holds, and of each position snapshot taken since the last call; `read` is what the calls
    before this one read of each snapshot list, and is brought up to date.

    `Marks.price` charges a fill once, keyed by its event id, from the fill's own instant and
    name, so the fills it has priced are passed over and the order it is handed them in moves
    nothing. Handed every fill the run holds after every chunk (`_fill_events`), it prices
    exactly what it prices handed these: a snapshot is immutable, and every fill of one read
    here was handed over, and priced, when it was read. What differs is the cost. The cache
    keeps its snapshots pickled and `position_snapshots` unpickles every one on every call, so
    the scan grew with the fills times the chunks of a window; here each is unpickled once.

    Engine facts this relies on (nautilus_trader 1.231.0, `cache/cache.pyx` and
    `execution/engine.pyx`): a position closed and reopened under NETTING, or flipped, is
    snapshotted and a new position object takes its id, so a position the cache holds holds
    only the fills since its own opening; `position_snapshot_bytes` hands back the cache's
    own list of an id's pickled snapshots, which only `snapshot_position` adds to, at its
    end. A list that is not the one read before — a purge drops one, and kanso purges
    nothing — is read whole again. `kanso doctor` re-checks the last against the installed
    engine (`kanso.nautilus.facts`).
    """
    found = [event for position in cache.positions() for event in position.events]
    for position_id in cache.position_snapshot_ids():
        frames = cache.position_snapshot_bytes(position_id)
        held = read.get(position_id)
        start = held[1] if held is not None and held[0] is frames else 0
        for frame in frames[start:]:
            found.extend(pickle.loads(frame).events)
        read[position_id] = (frames, len(frames))
    return found


def _fill(
    event: Any,
    multipliers: Mapping[str, float],
    half: float,
    model: VenueModel,
    tick: float = 0.0,
    limit: float | None = None,
    *,
    touched: bool = False,
    priced_ns: int | None = None,
) -> Fill:
    """One execution, with the cost this venue model charges it, applied once.

    A fill the venue reports as a maker's pays the model's maker schedule when it states
    one — `maker_bps` of its notional and `maker_per_share` on each share, and nothing else;
    every other fill pays commission, slippage and half the spread, the per-share commission
    on each share when the model states one, and `slippage_ticks` of the instrument's
    increment `tick` on each share, no further than the order's `limit`; a sale pays the
    sell-side fees the model states on top, maker or taker (`costs.fill_cost`). A fill
    struck at the touch (`touched`, `Marks.struck`) pays neither the half-spread nor
    `slippage_bps`, since its price carries the spread. Under a dated spread `half` is its
    row's at the instant its price was struck at, `priced_ns` (`Marks.priced`). The increment,
    the limit, whether it was touched and that instant are recorded on the fill, so a model
    re-applied to it charges the same.
    """
    from nautilus_trader.model.enums import LiquiditySide, order_side_to_str

    instrument_id = str(event.instrument_id)
    qty = float(event.last_qty)
    px = float(event.last_px)
    multiplier = multipliers.get(instrument_id, 1.0)
    notional = qty * px * multiplier
    maker = event.liquidity_side == LiquiditySide.MAKER
    side = order_side_to_str(event.order_side)
    costs = model.costs
    cost = fill_cost(
        notional,
        qty,
        costs.commission_bps,
        costs.slippage_bps,
        half,
        costs.maker_bps,
        costs.commission_per_share,
        maker=maker,
        sell=side == "SELL",
        sell_fee_bps=costs.sell_fee_bps,
        sell_fee_per_share=costs.sell_fee_per_share,
        maker_per_share=costs.maker_per_share,
        slip=tick_slip(costs.slippage_ticks, tick, px, limit, sell=side == "SELL"),
        multiplier=multiplier,
        touched=touched,
    )
    return Fill(
        ts_ns=int(event.ts_event),
        instrument_id=instrument_id,
        side=side,
        qty=qty,
        px=px,
        cost=cost,
        maker=maker,
        multiplier=multiplier,
        tick=tick,
        limit=limit,
        touched=touched,
        price_ts_ns=priced_ns,
    )


def _trades(
    positions: Sequence[Any],
    by_position: Mapping[int, Sequence[Fill]],
    multipliers: Mapping[str, float],
    schedules: Mapping[str, Sequence[splits.Split]] | None = None,
    funding: Sequence[FundingPayment] = (),
) -> tuple[Trade, ...]:
    """Closed positions as trades, netted of the costs of the fills that made them and of
    the funding they paid.

    A position still open when the window closes is not a trade: its profit is in the
    equity curve as an unrealised mark, and it becomes a trade only when it closes.

    The size, the two average prices and the profit are computed from the position's own
    fills and its split adjustments (`kanso.nautilus.splits.ledger`) rather than read off
    the engine's `peak_qty`, `avg_px_open` and `realized_pnl`. Those three are what a
    position *would* have been had no corporate action touched it: the first two are
    `cdef readonly` and stay in the share count the position opened in, and the third is
    computed against the second, so a position that spanned a one-for-ten reverse split
    reported a 9,000 profit on a 50 loss. With no adjustment the ledger reproduces the
    engine's own numbers exactly, which is why there is one arithmetic here and not two.

    What a split paid out in lieu is in the profit, realised at the split. A position the
    payout left flat closed there, and the engine dated no close, so it is dated by the
    adjustment that closed it, at the instant the venue applied it (`_adjusted`), which is
    where the runner booked the payout: dated by the print of the point that applied it, a
    trade closed before a period end that still held it.

    The trade carries the instrument's multiplier, as its fills do, so its opening value is
    in the currency its profit is.

    A funding payment belongs to the trade of its instrument held at its settlement:
    opened before the instant and closed at or after it. Under netting one position of a
    name is open at a time, and a fill at the instant is not held there (`_equity`) — so a
    position opened at a settlement pays nothing there, and one closed at it still pays.
    `cost` stays the fills' cost alone, so a cost model re-applied to the fills leaves the
    funding where it was booked.
    """
    paid_at: dict[str, tuple[list[int], list[float]]] = {}
    for payment in funding:
        times, amounts = paid_at.setdefault(payment.instrument_id, ([], []))
        times.append(payment.ts_ns)
        amounts.append(payment.paid)
    trades: list[Trade] = []
    for index, position in enumerate(positions):
        if not position.is_closed:
            continue
        fills = tuple(by_position.get(index, ()))
        cost = fsum(fill.cost for fill in fills)
        name = str(position.instrument_id)
        schedule = () if schedules is None else schedules.get(name, ())
        multiplier = multipliers.get(name, 1.0)
        book = splits.ledger(splits.moves_of(position, schedule), multiplier)
        opened = min(fills, key=lambda fill: fill.ts_ns) if fills else None
        closed = int(position.ts_closed) or max(
            (int(event.ts_init) for event in position.adjustments), default=0
        )
        times, amounts = paid_at.get(name, ([], []))
        opened_ns = int(position.ts_opened)
        paid = fsum(
            amounts[bisect.bisect_right(times, opened_ns) : bisect.bisect_right(times, closed)]
        )
        trades.append(
            Trade(
                opened_ns=opened_ns,
                closed_ns=closed,
                instrument_id=name,
                qty=book.peak if opened is None or opened.side == "BUY" else -book.peak,
                avg_open=book.avg_open,
                avg_close=book.avg_close,
                pnl_net=book.realized - cost - paid,
                cost=cost,
                fills=fills,
                multiplier=multiplier,
                funding=paid,
            )
        )
    return tuple(trades)


def _adjusted(
    positions: Sequence[Any],
    schedules: Mapping[str, Sequence[splits.Split]],
    heard: Struck | None = None,
    events: Sequence[Any] = (),
) -> tuple[Adjustment, ...]:
    """Every split adjustment the run applied, once each, in time order (`Adjustment`): the
    instant the venue applied it, the quantity change, the cash the split paid in lieu of the
    fraction it left, the ratio of the split the event names (`splits.applied_by`), and how
    many of the run's fills of its name at that instant (`events`) the venue had matched
    before it, read off the venue's record (`heard`, `Struck.split`) — none without one.

    The instant is the event's `ts_init`, the `ts_init` of the point that applied the split,
    and not its `ts_event`, that point's print instant: a fill is stamped when the venue
    matched it and the venue clock is the one the marks read a split's era off
    (`Marks.applied`), so a split booked at its print instant would precede fills the venue
    matched before it and a period end the venue reached before it. The ratio is the one the
    event names, never the latest split in force at its instant: two splits of one name the
    venue applies at one point carry one instant, and matched by it each read the later
    one's ratio — measured, a one-for-ten then a two-for-one restated a price of 10 to 2.5
    where the book held it at 50, and the fill path read a 9.51% fall the book never took.

    The fills are counted because the instant cannot order them: the venue matches an order
    in flight behind an instant's first point, another venue's, and a point published at the
    instant can come before the one that applies the split, printed before it, so a fill at
    the split's instant can be struck in the old shares — measured, an add-on of 100 DEMO
    landing behind another venue's bar was matched at the eve's 10, and replayed after the
    split the fill path marked the 110 new shares at 10, a 9.91% fall on a book that fell by
    its costs.

    Read off the positions the same way the fills are, and deduplicated by event id for
    the same reason: a netting position that closed and reopened lives in the cache twice,
    once as the snapshot taken before the reset and once as the live object.
    """
    record = Struck() if heard is None else heard
    fills_at: dict[tuple[str, int], list[int]] = {}
    for fill in events if heard is not None else ():
        fills_at.setdefault((str(fill.instrument_id), int(fill.ts_event)), []).append(
            record.heard(fill)
        )
    for held in fills_at.values():
        held.sort()
    found: list[Adjustment] = []
    for event in _split_events(positions):
        name = str(event.instrument_id)
        split = splits.applied_by(event, schedules.get(name, ()))
        ts = int(event.ts_init)
        found.append(
            Adjustment(
                ts_ns=ts,
                instrument_id=name,
                qty=float(event.quantity_change),
                paid=0.0 if event.pnl_change is None else event.pnl_change.as_double(),
                ratio=None if split is None else split.ratio,
                fills_before=bisect.bisect_right(fills_at.get((name, ts), ()), record.split(event)),
            )
        )
    return tuple(
        sorted(
            found,
            key=lambda made: (
                made.ts_ns,
                made.instrument_id,
                made.fills_before,
                made.qty,
                made.paid,
            ),
        )
    )


def _equity(
    request: RunRequest,
    marks: Marks,
    fills: Sequence[Fill],
    multipliers: Mapping[str, float],
    adjustments: Sequence[Adjustment] = (),
) -> _Curve:
    """The period ends and the equity struck at each, from cash and marked positions.

    A period exists when it holds at least one data event, and ends at the last one it
    holds. Equity there is the capital, less what the fills paid for what they bought and
    less the costs they were charged, plus every open position marked at the last price
    published for it. That is cash plus market value: the number a drawdown, a return and
    a Sharpe are all read from.

    A split changes what is held without any fill saying so, so the adjustments the run
    applied are folded into the same running count: the quantity change is taken from the
    position's own ledger rather than recomputed from a ratio, so what the curve marks is
    exactly the share count the engine went on to trade. Without it the ex-day's price is
    marked against the pre-split count and the curve reports the whole action as return —
    measured on a one-for-ten reverse split, 190,450 against a true 99,950. What the split
    paid in lieu of the fraction it left goes into cash at the same instant, so across a
    split the curve moves only with the price. The prices are read in the same shares: every
    period comes back from `Marks.periods` with a split name's mark and adverse range divided
    into the era in force at its end, so a held name that has not printed since its split
    is marked at its last price restated, as the harness's `balance` marks it, and not at
    the price of shares it no longer holds.

    **A perpetual's funding is booked here, once, at its settlement instant**
    (`kanso.nautilus.costs.funding_payment`): the realised rate on the signed quantity held
    then, marked at the instrument's last print at or before the instant — of several at
    that instant, the greatest, as a period's mark is chosen — and times its multiplier,
    taken out of cash. What is held at the instant is every fill stamped before it, and no
    fill stamped at it — deliberately not the `<=` rule that books a period's fills up to
    and including its end. The realised rate is public at the settlement: the sleeve is
    handed it there, and the engine stamps the fill of an order sent in answer at that same
    instant, so under `<=` a position opened because the rate was known would collect it
    and one closed because of it would escape it. Which point of an instant an order
    answered is recorded nowhere either path can read — a stage node stamps an order by its
    live clock, not by the data — so no fill of the instant is held, a resting order placed
    earlier that fills there included: what a settlement sees was decided before its rate
    was public. A split adjustment at the instant is booked after the settlement for the
    same reason. The payment is inside the return and the equity of the period holding the
    instant, and each one is recorded (`CardRun.funding`) with what was held; a settlement
    at which nothing was held pays and records nothing. A settlement in the warmup prefix is
    not booked, since nothing is held before the open.

    A stream may begin before the window with the warmup prefix. No period ends inside it
    — the first period is the window's first — but its points are consumed for the marks,
    so a name that last printed in the prefix is marked at that print in the first period
    rather than at nothing. No fill may precede the open: the harness drops every order
    over the prefix, and one that reached the venue anyway is refused here rather than
    measured.

    **The book policy is applied here, once, at each end** (`kanso.nautilus.costs`), in
    this order. The carry first: the yearly rate on what the marked book holds above its
    equity, over the span since the previous end — or since the window's open for the
    first, or since the instant a stage restart resumed when that is later — taken out of
    cash, so it is in the period's return. Then the maintenance
    ratio, on the cash the carry left and the end's holdings valued at the period's
    adverse extreme — a long at the lowest low, a short at the highest high, printed at or
    after the open since the previous end, whether or not the position was held at that
    instant, so it is a floor, and read in the shares held at the end
    whatever split fell inside the period; a name that did not print is valued at its mark.
    Then the reset, at the first end of a new calendar month: the return is
    struck on the equity before the transfer, the transfer moves cash between the book
    and the cushion, and the equity recorded is the book after it. The harness settles
    the same period from the same functions when the first point of the next period is
    delivered, so a sleeve's `balance` read at a period's last point is the equity struck
    here before that end's carry and transfer, and any later read includes them.
    """
    opens, _ = request.bounds
    policy = policy_of(request.hyp.book)
    early = [fill for fill in fills if fill.ts_ns < opens]
    if early:
        raise ValidationError(
            f"fills: a fill at {early[0].ts_ns} precedes the window opening {opens}; the "
            "harness drops every order over the warmup prefix, so nothing may fill before it"
        )
    periods = marks.periods()
    settlements = tuple(item for item in marks.settlements() if item[0] >= opens)
    paid: list[FundingPayment] = []
    ends = tuple(fold.end for fold in periods)
    marked_at: dict[str, float] = {key: price for key, (_, price) in marks.prefix.marks.items()}
    held: dict[str, float] = {}
    cash = request.capital
    cushion = request.cushion
    equity: list[float] = []
    returns: list[float] = []
    cushions: list[float] = []
    carries: list[float] = []
    worsts: list[float | None] = []
    open_at: list[Held] = []
    previous_end = request.settled_ns
    previous_equity = request.capital
    carried_from = request.carried_from_ns
    fill = 0
    split = 0
    settled = 0
    for fold in periods:
        end = fold.end
        marked_at.update({key: price for key, (_, price) in fold.marks.items()})
        lows, highs = fold.lows, fold.highs
        while settled < len(settlements) and settlements[settled][0] <= end:
            ts, key, rate, mark = settlements[settled]
            cash, fill, split = _booked_to(ts - 1, fills, adjustments, held, cash, fill, split)
            qty = held.get(key, 0.0)
            if qty:
                payment = funding_payment(qty, mark, multipliers.get(key, 1.0), rate)
                cash -= payment
                paid.append(FundingPayment(ts, key, qty, rate, payment))
            settled += 1
        cash, fill, split = _booked_to(end, fills, adjustments, held, cash, fill, split)
        marked: list[float] = []
        adverse: list[float] = []
        for key in sorted(held):
            qty = held[key]
            mark = marked_at.get(key, 0.0)
            multiplier = multipliers.get(key, 1.0)
            worth = qty * mark * multiplier
            marked.append(worth)
            if qty:
                open_at.append(
                    Held(
                        ts_ns=end,
                        instrument_id=key,
                        qty=qty,
                        notional=abs(worth),
                        below_zero=mark < 0.0,
                    )
                )
                floor = lows.get(key, mark) if qty > 0 else highs.get(key, mark)
                adverse.append(qty * floor * multiplier)
        value = cash + fsum(marked)
        if policy is not None:
            charged = carry(
                fsum(abs(worth) for worth in marked),
                value,
                policy.financing_rate_bps,
                end - (carried_from if previous_end is None else max(previous_end, carried_from)),
            )
            cash -= charged
            value -= charged
            worsts.append(maintenance_ratio(cash, adverse))
            carries.append(charged)
            moved = 0.0
            if policy.resets and month_turned(previous_end, end):
                moved, cushion = reset(value, request.capital, cushion)
                cash += moved
            returns.append(value - previous_equity)
            value += moved
            if policy.resets:
                cushions.append(cushion)
        else:
            returns.append(value - previous_equity)
        equity.append(value)
        previous_equity = value
        previous_end = end
    return _Curve(
        ends=ends,
        returns=tuple(returns),
        equity=tuple(equity),
        held=tuple(open_at),
        cushion=tuple(cushions),
        carry=tuple(carries),
        worst_ratio=tuple(worsts),
        funding=tuple(paid),
    )


def _booked_to(
    until: int,
    fills: Sequence[Fill],
    adjustments: Sequence[Adjustment],
    held: dict[str, float],
    cash: float,
    fill: int,
    split: int,
) -> tuple[float, int, int]:
    """Book every fill and every split adjustment stamped at or before `until` into `held`
    and cash, from the two cursors given; the cash and the cursors after them."""
    while fill < len(fills) and fills[fill].ts_ns <= until:
        made = fills[fill]
        signed = made.qty if made.side == "BUY" else -made.qty
        cash -= signed * made.px * made.multiplier + made.cost
        held[made.instrument_id] = held.get(made.instrument_id, 0.0) + signed
        fill += 1
    while split < len(adjustments) and adjustments[split].ts_ns <= until:
        adjusted = adjustments[split]
        held[adjusted.instrument_id] = held.get(adjusted.instrument_id, 0.0) + adjusted.qty
        cash += adjusted.paid
        split += 1
    return cash, fill, split


# --- the two entry points ----------------------------------------------------


def run(request: RunRequest, catalog_path: Path) -> RunResult:
    """Run in this process, over the requested window and no other, a chunk at a time.

    The window must be one the hypothesis declares; the forward window is never
    backtested, and a window it does not declare is refused before anything is read.

    The window is read in the chunks a card's child is streamed (`window_chunks`), and each
    chunk runs before the next is read (`execute_chunked`), so this process holds one read
    and one chunk of the window and never the whole of it, and the card is the one a card's
    child makes of the same request. Read whole, a run cost its process about three and a
    half times what the window's points cost, and a certification, which held its window
    whole between runs as well, paid that beside it: measured on 2026-10-14 in traced Python
    heap on eight sessions of one name's quotes, a certification's runs peaked at 10.2 MB
    over its window of 11,200 points and 16.2 MB over its research window of 16,800, and at
    4.2 MB over either once each was read like this, in reads of 2,000 points
    (`tests/certify/test_memory.py`).
    """
    stage_of(request.hyp, request.window)
    instruments, chunks = window_chunks(request, catalog_path)
    return execute_chunked(request, instruments, chunks)


def run_subprocess(
    request: RunRequest,
    catalog_path: Path,
    workdir: Path,
    extensions: Sequence[tuple[str, str]] = (),
) -> RunResult:
    """Run a card in a child of its own, supervised, with no path to any catalog.

    The window must be the research window: this is the embargo, and it is a refusal in
    code rather than a rule anyone has to remember. The parent reads that window from the
    catalog and hands the points to the child, which starts in a new session with an
    environment allow-list, so nothing in the card can reach data the run was not given.

    `extensions` are the workspace extensions this process imported, as `kanso.ext.imported`
    answered — each one's directory and module name. The child imports them before it
    unpickles a point, so a custom type an extension defines is registered there and its
    class found under the name it was pickled by (`main`). They travel in the stream, not
    the environment: the child is handed where an extension lives, never the catalog, and
    still inherits no credential.

    The window travels on the child's standard input (`_payload`), read while the child
    runs: the child is started first, and the parent reads the next chunk of the window
    only once the last is written, so a card costs the read and the run together rather
    than one after the other, and nothing of the window is ever on disk. The lane's
    transfer directory, `<workdir>/.card/`, holds only what comes back — the child's report
    and its output — and is emptied before the card and removed after it, so a lane killed
    mid-card leaves at most those two small files behind, and its next card reclaims them.
    The result carries each return period's first instant as the window passed
    (`RunResult.firsts_ns`).
    """
    _research_only(request)
    _refuse_if_interrupted()
    room = _card_room(workdir)
    firsts: dict[int, int] = {}
    try:
        payload = _payload(request, catalog_path, extensions, firsts)
        gc.collect()
        result = _supervised(request, room, workdir, payload)
    finally:
        shutil.rmtree(room, ignore_errors=True)
    return replace(result, firsts_ns=_in_order(firsts))


def run_subprocesses(
    requests: Sequence[RunRequest],
    catalog_path: Path,
    workdir: Path,
    extensions: Sequence[tuple[str, str]] = (),
) -> list[RunResult]:
    """Run several cards of one window in children of their own, from one read of it.

    Each request is one slot: its own strategy bytes, its own budget and its own memory
    cap, and its own `<workdir>/.card/<slot>/`. The catalog is read once, and every result
    carries the first instants that read noted (`RunResult.firsts_ns`). The points are
    written to every child that is still running, and a child killed for its own memory
    or its own clock is a crash of that slot alone. The parent holds the read a chunk is
    cut from and the newest chunk, never the window (`_fan`). An empty list runs nothing.
    A window that is not the research window is refused before any child exists, as one
    card is.
    """
    if not requests:
        return []
    _research_only(requests[0])
    _refuse_if_interrupted()
    root = workdir / CARD_ROOM
    shutil.rmtree(root, ignore_errors=True)
    rooms = []
    for index in range(len(requests)):
        room = root / str(index)
        room.mkdir(parents=True)
        rooms.append(room)
    firsts: dict[int, int] = {}
    try:
        instruments, chunks = window_chunks(requests[0], catalog_path)
        gc.collect()
        marked = _marked_chunks(requests[0], chunks, firsts)
        results = _fan(requests, instruments, marked, extensions, rooms, workdir)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    noted = _in_order(firsts)
    return [replace(result, firsts_ns=noted) for result in results]


def _research_only(request: RunRequest) -> None:
    """Refuse a card over any window but the research window: the embargo."""
    stage = stage_of(request.hyp, request.window)
    if stage != RESEARCH:
        raise PreconditionError(
            f"window: {request.window[0]}..{request.window[1]} is the {stage} window of "
            f"{request.hyp.id}; a card runs on research data only, because the embargo keeps "
            "the window that judges a strategy out of the loop that writes it",
            remedy=f"run the research window {request.hyp.windows.research.start}.."
            f"{request.hyp.windows.research.end}",
        )


def _marked_chunks(
    request: RunRequest,
    chunks: Iterator[tuple[tuple[object, ...], ...]],
    firsts: dict[int, int],
) -> Iterator[tuple[tuple[object, ...], ...]]:
    """The chunks of `request` as they pass, each return period's first instant noted in
    `firsts` under the period's index, the period cut as `Marks.fold` cuts it; refused when
    none of them falls inside the measured window, which is when nothing was noted. A period
    the child refuses, as one of no time, is its to refuse: the window is noted as one.

    A chunk that lies inside one period notes its earliest instant alone, found in three passes
    the interpreter makes in C: measured on 2026-10-31 on a chunk of 1,000,000 quotes inside
    one period, under the lanes' load, 0.36 µs a point where reading each point in turn took
    1.34 µs, beside the 20.7 µs a point the pickle of that chunk took."""
    measured, closes = request.bounds
    try:
        length = request.period_ns
    except ValidationError:
        length = closes - measured
    for chunk in chunks:
        stamps = list(map(_INSTANT, chain.from_iterable(chunk)))
        if stamps:
            low = min(stamps)
            if low >= measured and (low - measured) // length == (max(stamps) - measured) // length:
                stamps = [low]
        for ts in stamps:
            if ts >= measured:
                index = (ts - measured) // length
                held = firsts.get(index)
                if held is None or ts < held:
                    firsts[index] = int(ts)
        yield chunk
    if not firsts:
        raise PreconditionError(
            f"data: the catalog holds nothing for {request.hyp.id} over "
            f"{request.window[0]}..{request.window[1]}",
            remedy="run `kanso data load` for the window, then take a snapshot",
        )


_INSTANT: Final = attrgetter("ts_init")
"""A point's `ts_init`, read without a call of the interpreter's own."""


def _in_order(firsts: Mapping[int, int]) -> tuple[int, ...]:
    """The first instants `_marked_chunks` noted, in the order of their periods."""
    return tuple(firsts[index] for index in sorted(firsts))


_NOTHING: Final = memoryview(b"")
"""What a slot has pending once it has written all it was handed: a view of nothing, so no
written chunk is kept alive by an empty slice of it."""


class _Slot:
    """One child of a fanned card, and how far it has read the stream the others share."""

    def __init__(self, child: Any, pipe: Any, room: Path, errors: Any, started: float) -> None:
        fd = pipe.fileno()
        os.set_blocking(fd, False)
        self.child = child
        self.pipe = pipe
        self.fd = fd
        self.room = room
        self.errors = errors
        self.started = started
        self.ready = select.poll()
        self.ready.register(fd, select.POLLOUT)
        self.queue: list[bytes] = []
        self.pending = _NOTHING
        self.chunk_index = 0
        self.sent_end = False
        self.alive = True
        self.breach: str | None = None
        self.peak = 0.0
        self.wall = 0.0
        self.checked = started
        self.asked = started

    def close(self) -> None:
        with contextlib.suppress(OSError):
            self.pipe.close()

    def end(self, peak: float) -> None:
        """Hold the peak the child reached and its wall time, once it has been reaped."""
        self.peak = peak
        self.wall = time.monotonic() - self.started
        self.alive = False
        self.close()


def _fan(
    requests: Sequence[RunRequest],
    instruments: tuple[Any, ...],
    chunks: Iterator[tuple[tuple[object, ...], ...]],
    extensions: Sequence[tuple[str, str]],
    rooms: Sequence[Path],
    workdir: Path,
) -> list[RunResult]:
    """Start one child per request and write one window to all of them.

    The feed is lockstep: the next chunk is read only once every child still running has
    been written every chunk before it, so the slowest child sets the pace. A chunk is
    dropped the moment every child still running has taken it, and a child's view of a
    chunk it has written is let go with it, so the parent holds the newest chunk and none
    before it however long the window is — the one-card path's bound (`_Feed`). Measured
    before this, on 0.18.0: every chunk's pickle was kept for the whole turn, about 88 bytes
    a quote and 78 a print, so the lane fanning a twenty-name, sixty-session tick window
    held about 44 GB of it and was killed before its first turn ended.
    """
    ext = _pickled({"extensions": [list(source) for source in extensions]})
    slots: list[_Slot] = []
    for request, room in zip(requests, rooms, strict=True):
        errors = (room / OUTPUT_FILE).open("wb")
        started = time.monotonic()
        child = subprocess.Popen(
            [sys.executable, "-c", _BOOTSTRAP, str(room / RESULT_FILE), str(os.getpid())],
            cwd=str(workdir),
            env=child_env(),
            stdin=subprocess.PIPE,
            stdout=errors,
            stderr=errors,
            start_new_session=True,
            pass_fds=tuple(_HANDED),
        )
        slot = _Slot(child, child.stdin, room, errors, started)
        slot.queue = [ext, _pickled({"request": request.plain(), "instruments": instruments})]
        slots.append(slot)
    held: deque[bytes] = deque()
    first = 0  # the stream index of `held[0]`: every chunk before it has been dropped
    catalog_done = False
    end = _pickled(END)
    try:
        while any(slot.alive for slot in slots):
            if _INTERRUPT.is_set():
                _stop_slots(slots, INTERRUPTED)
                raise _interrupted()
            for slot in slots:
                if slot.alive:
                    _poll_slot(slot, requests[slots.index(slot)])
            if all(_idle(slot, first + len(held)) for slot in slots if slot.alive):
                if not catalog_done:
                    try:
                        held.append(_pickled({"groups": next(chunks)}))
                    except StopIteration:
                        catalog_done = True
                else:
                    for slot in slots:
                        if slot.alive and not slot.sent_end and _idle(slot, first + len(held)):
                            slot.queue.append(end)
                            slot.sent_end = True
            progressed = False
            for slot in slots:
                if not slot.alive or slot.sent_end and not slot.queue and not slot.pending:
                    continue
                if slot.chunk_index < first + len(held) and not slot.queue and not slot.pending:
                    slot.queue.append(held[slot.chunk_index - first])
                    slot.chunk_index += 1
                if _write_slot(slot):
                    progressed = True
            while held and all(slot.chunk_index > first for slot in slots if slot.alive):
                held.popleft()
                first += 1
            if not progressed:
                time.sleep(POLL_S)
                _refuse_if_unwanted()
    except BaseException:
        _stop_slots(slots, None)
        raise
    return [_slot_result(slot, request) for slot, request in zip(slots, requests, strict=True)]


def _idle(slot: _Slot, n_read: int) -> bool:
    """Whether `slot` has written every chunk read so far and has nothing left to send."""
    return (
        slot.chunk_index == n_read
        and not slot.queue
        and not slot.pending
        and not slot.sent_end
        or (slot.sent_end and not slot.queue and not slot.pending)
    )


def _poll_slot(slot: _Slot, request: RunRequest) -> None:
    """Reap `slot` if it has exited, or kill it when its own clock or memory is past."""
    pid, status, usage = os.wait4(slot.child.pid, os.WNOHANG)
    if pid != 0:
        slot.child.returncode = os.waitstatus_to_exitcode(status)
        slot.end(usage.ru_maxrss * _MAXRSS_BYTES / GIB)
        return
    now = time.monotonic()
    breach: str | None = None
    if request.budget_s is not None and now - slot.started > request.budget_s:
        breach = BUDGET
    elif request.mem_cap_gb is not None and now - slot.checked >= MEMORY_POLL_S:
        slot.checked = now
        if _resident_gb(slot.child.pid) > request.mem_cap_gb:
            breach = MEMORY
    if breach is not None:
        slot.breach = breach
        slot.end(_killed(slot.child))
        return
    if now - slot.asked >= WANTED_POLL_S:
        slot.asked = now
        _refuse_if_unwanted()


def _write_slot(slot: _Slot) -> bool:
    """Write what `slot`'s pipe will take. A pipe the child has closed ends the write."""
    if not slot.pending:
        if not slot.queue:
            return False
        slot.pending = memoryview(slot.queue.pop(0))
    if not slot.ready.poll(0):
        return False
    try:
        written = os.write(slot.fd, slot.pending[:FEED_BYTES])
    except BrokenPipeError:
        slot.close()
        return False
    except BlockingIOError:  # pragma: no cover - poll said the pipe would take some
        return False
    slot.pending = slot.pending[written:] if written < len(slot.pending) else _NOTHING
    return written > 0


def _stop_slots(slots: Sequence[_Slot], breach: str | None) -> None:
    """Kill every child still running. `breach` is recorded when one was not already set."""
    for slot in slots:
        if not slot.alive:
            continue
        if breach is not None:
            slot.breach = breach
        slot.end(_killed(slot.child))


def _slot_result(slot: _Slot, request: RunRequest) -> RunResult:
    """What one slot's child left, read after every sibling has been reaped."""
    slot.errors.close()
    tail = _tail((slot.room / OUTPUT_FILE).read_text(encoding="utf-8", errors="replace"))
    wall = slot.wall or time.monotonic() - slot.started
    if slot.breach is not None:
        return _crashed(request, wall, slot.peak, slot.breach, tail)
    return _reported(request, slot.room / RESULT_FILE, wall, slot.peak, tail)


def window_chunks(
    request: RunRequest, catalog_path: Path
) -> tuple[tuple[object, ...], Iterator[tuple[tuple[object, ...], ...]]]:
    """The resolved instruments, and the delivered span's points as chunks read as they are
    asked for: the window a card's child is streamed, in the same chunks, from the same reads.

    Each chunk is a slice of the span in time order, grouped one type per group, holding
    every point of its instants and at most `CHUNK_POINTS` of them unless one instant alone
    holds more; the span is read in steps of an hour for a feed of prints, quotes or a book
    and of a day otherwise, a read holding one step or, for a feed marked however its
    instants fall, as many as hold at most `READ_POINTS` points (`_chunked`). A caller that
    runs one chunk before it asks
    for the next — `execute_chunked`, `session.run_node_chunked` — holds one read and one
    chunk of the window and never the whole of it.

    The refusals a whole window can be refused for without reading its points are made
    here, before anything is returned: a universe the catalog holds no definition for, and
    a split the window holds that no definition schedules, read off its corporate actions
    alone. An overlay grain the catalog does not hold is refused once the last chunk has
    been read. Every caller re-checks each chunk as it runs it.
    """
    catalog, held, instruments, scope = _opened(request, catalog_path)
    return instruments, _chunked(request, catalog, held, scope, _with_terms(request, catalog_path))


def _opened(
    request: RunRequest, catalog_path: Path
) -> tuple[Any, dict[str, Any], tuple[Any, ...], Scope | None]:
    """The catalog, the universe's definitions in universe order, and the session scope,
    with the refusals that come before a window's points are read made."""
    from kanso.data.types import CorporateAction
    from kanso.data.types.corporate_action import TYPE_ID

    hyp = request.hyp
    catalog = _catalog(catalog_path)
    held = _held(catalog, hyp)
    instruments = tuple(held[name] for name in sorted(hyp.universe))
    opens, closes = request.delivered
    if TYPE_ID in hyp.data_requirements:
        actions = _custom_points(catalog, CorporateAction, hyp.universe, opens, closes - 1)
        splits.unscheduled(instruments, actions, request.span)
    scope = _scope_days(catalog, hyp, opens, closes - 1)
    return catalog, held, instruments, scope


def _chunked(
    request: RunRequest,
    catalog: Any,
    held: Mapping[str, Any],
    scope: Scope | None,
    with_terms: frozenset[str],
) -> Iterator[tuple[tuple[object, ...], ...]]:
    """The delivered span as chunks, read from the catalog only as they are asked for.

    The span is read in steps — an hour of a window of prints, quotes or a book, a day of
    any other, aligned to UTC midnight — each read one step, or more where the files it
    reads hold few points (`_reads`), and each read is cut into chunks of at most
    `CHUNK_POINTS` points between instants (`_cut`), so whoever runs a chunk before asking
    for the next holds the read until every chunk cut from it is handed on, and the chunk.
    An overlay grain the catalog does not hold is refused once every read is done.

    A read holds more than one step of points only for a hypothesis whose feed is marked
    however its instants fall (`kanso.nautilus.cross_section.coincident`), which every
    window of prints, quotes or a book is. Any other feed — one name's bars and custom
    points — is marked chunk by chunk, where some instant of the chunk holds two points of a
    kind, so a read of several days would mark the instants of days a day's read left
    unmarked, and under a latency move where a command lands. Such a window is read a step
    at a time wherever the step holds a point, in exactly the chunks it always was, and only
    the stretches holding none are read together.
    """
    from kanso.nautilus.cross_section import TICK_KINDS, coincident

    opens, closes = request.delivered
    step = READ_TICK_NS if TICK_KINDS.intersection(request.hyp.data_requirements) else NS_PER_DAY
    cap = READ_POINTS if coincident(request.hyp) else 0
    loaded: dict[str, int] = {grain: 0 for grain in _bar_sizes(request)}
    first = midnight_ns(day_of(opens))
    edge = first + (opens - first) // step * step
    counted = _row_groups(_files_read(request, catalog, held, opens, closes - 1), edge, step)
    for start, end in _reads(counted, edge, step, (opens, closes), cap):
        groups, counts = _window_points(request, catalog, held, scope, with_terms, start, end)
        for grain, count in counts.items():
            loaded[grain] += count
        yield from _cut(groups, CHUNK_POINTS)
        del groups
    _refuse_missing_grain(request, loaded)


def _reads(
    counted: Sequence[tuple[int, int, int]],
    edge: int,
    step: int,
    span: tuple[int, int],
    cap: int,
) -> Iterator[tuple[int, int]]:
    """The reads `[start, end]` of `span`, `[opens, closes)`, in steps of `step` from `edge`.

    Each read begins at a step's edge and holds that step and every step after it for as
    long as the spans of rows that meet them — `counted` (`_row_groups`), each a first and a
    last `ts_init` and the rows between — hold at most `cap` rows together. A point is a row
    of a span that holds its instant, so a read longer than one step holds at most `cap`
    points however the points lie inside their spans; a step whose spans alone hold more is
    read alone, as every step was before; and a run of steps no span meets is never read a
    step at a time. Where the reads fall changes nothing a card is handed (`_cut`,
    `_in_file_order`).

    The rows of the groups that meet steps `a` to `b` are those of the groups begun by step
    `b` less those of the groups ended before step `a`, so both are summed once, in step
    order, and each read is found by bisection.
    """
    opens, closes = span
    starts = sorted(((first - edge) // step, rows) for first, _, rows in counted)
    ends = sorted(((last - edge) // step, rows) for _, last, rows in counted)
    begun_at = [at for at, _ in starts]
    begun = list(accumulate((rows for _, rows in starts), initial=0))
    ended_at = [at for at, _ in ends]
    ended = list(accumulate((rows for _, rows in ends), initial=0))
    final = (closes - 1 - edge) // step
    at = 0
    while at <= final:
        fits = bisect.bisect_right(begun, cap + ended[bisect.bisect_right(ended_at, at - 1)]) - 1
        to = final if fits == len(begun_at) else min(max(begun_at[fits] - 1, at), final)
        yield max(opens, edge + at * step), min(closes, edge + (to + 1) * step) - 1
        at = to + 1


def _files_read(
    request: RunRequest, catalog: Any, held: Mapping[str, Any], start: int, end: int
) -> list[str]:
    """Every file a read of the span `[start, end]` can take points from: each series' files
    whose interval, read off the name, meets it, listing each class's files once.

    These are the files the catalog's query is handed or finds itself: on nautilus_trader
    1.231.0 both `_in_file_order` and `query` without files take a series' files from
    `filter_files` with the same identifiers, and a file's name is its first and last
    `ts_init`, so no point of the span lies in a file left out (`kanso.nautilus.facts`).
    """
    from kanso.data.types import resolve_type

    listed: dict[type, list[str]] = {}
    files: dict[str, None] = {}
    for requirement, name, resolution in _series(request):
        if name is None:
            data_cls, identifiers = resolve_type(requirement), None
        else:
            data_cls, identifier = _filed_as(requirement, held[name], resolution)
            identifiers = [identifier]
        if data_cls not in listed:
            listed[data_cls] = catalog.get_file_list_from_data_cls(data_cls)
        found = catalog.filter_files(data_cls, listed[data_cls], identifiers, start, end)
        files.update(dict.fromkeys(found))
    return list(files)


def _row_groups(files: Iterable[str], edge: int, step: int) -> list[tuple[int, int, int]]:
    """The rows of `files` as a first and a last `ts_init` and the rows between, each within
    one step of `step` from `edge` wherever the files say where their rows lie.

    The engine names no count of a file's rows, so this reads the files with `pyarrow`, as
    `kanso.data.catalog` does. On nautilus_trader 1.231.0 `write_data` writes a file in row
    groups of 5,000 rows, each stating the least and greatest `ts_init` it holds
    (`kanso.nautilus.facts`). A group whose range lies within one step is that range and its
    rows, read off the footer. A group whose range spans more has its `ts_init` column read,
    that column alone, and is counted step by step, every step it holds rows in as that
    step's first and last instant and the rows it holds there; so a span of whole steps is
    counted at exactly the rows it holds, however far the groups that meet it reach. A
    group that states no range is counted at every instant. Measured on 2026-10-17, a card
    window of 82 names' daily bars, 164 groups each reaching across years, was counted by
    step in 0.2-0.4 s, and one of three funds' five-second bars over a year, 5.1 million
    rows, in 0.3 s, where the footers alone took 0.01 s; neither held 5 MB more.
    """
    import pyarrow.parquet as pq  # type: ignore[import-untyped,unused-ignore]

    counted: list[tuple[int, int, int]] = []
    stepped: dict[int, int] = {}
    for path in files:
        with pq.ParquetFile(path) as handle:
            footer = handle.metadata
            names = footer.schema.names
            column = names.index("ts_init") if "ts_init" in names else None
            for index in range(footer.num_row_groups):
                group = footer.row_group(index)
                stated = None if column is None else group.column(column).statistics
                if stated is None or not stated.has_min_max:
                    counted.append((0, 2**64 - 1, group.num_rows))
                    continue
                first, last = int(stated.min), int(stated.max)
                if (first - edge) // step == (last - edge) // step:
                    counted.append((first, last, group.num_rows))
                    continue
                read = handle.read_row_group(index, columns=["ts_init"], use_threads=False)
                instants = read.column(0).to_numpy().astype(np.int64)
                held, rows = np.unique((instants - edge) // step, return_counts=True)
                for number, count in zip(held.tolist(), rows.tolist(), strict=True):
                    stepped[number] = stepped.get(number, 0) + count
    counted.extend(
        (edge + number * step, edge + (number + 1) * step - 1, rows)
        for number, rows in stepped.items()
    )
    return counted


def _payload(
    request: RunRequest,
    catalog_path: Path,
    extensions: Sequence[tuple[str, str]],
    firsts: dict[int, int],
) -> Iterator[bytes]:
    """What a card's child is handed, as the pickles it reads in turn: the stream itself is
    `_stream`, and `window_chunks` makes the refusals that come before the child exists, so
    a card refuses with a message an operator can read before any child is spawned. The
    child re-checks every chunk it is handed. Each return period's first instant is noted
    in `firsts` as its chunk passes (`_marked_chunks`).
    """
    instruments, chunks = window_chunks(request, catalog_path)
    return _stream(request, instruments, _marked_chunks(request, chunks, firsts), extensions)


def _stream(
    request: RunRequest,
    instruments: tuple[Any, ...],
    chunks: Iterator[tuple[tuple[object, ...], ...]],
    extensions: Sequence[tuple[str, str]],
) -> Iterator[bytes]:
    """The window as a sequence of pickles, read from the catalog only as they are asked for.

    The first names the extensions, the second is the request and its instruments, every
    one after it is one chunk of the window's points grouped one type per group
    (`window_chunks`), and the last is `END`. The parent holds the read until every chunk
    cut from it is written, and the child the chunk it runs, so neither holds more than a
    read and a chunk of it. Estimated on 2026-10-02 before this, from bytes per object
    times rows rather than from a card run: a day of one perpetual swap's three-level book
    and prints, read and pickled a day at a time, would have been 4.5 GB in the child and
    4.8 GB in the parent, and a 45-day window of it 22.8 GB on disk before the card began.

    The refusals only the whole window can make are made once it has been read, before
    `END`, by the chunks as they run out: an overlay grain the catalog does not hold
    (`_chunked`), and a window it holds nothing for (`_marked_chunks`). A refusal raised
    here — those, a `wanted` check before a catalog query — reaches the watch on the child,
    which kills the child before it is raised (`_watch`).
    """
    yield _pickled({"extensions": [list(source) for source in extensions]})
    yield _pickled({"request": request.plain(), "instruments": instruments})
    for chunk in chunks:
        yield _pickled({"groups": chunk})
    yield _pickled(END)


def _pickled(record: object) -> bytes:
    """One record of a card's stream."""
    return pickle.dumps(record, protocol=pickle.HIGHEST_PROTOCOL)


def _cut(groups: Sequence[Sequence[object]], cap: int) -> Iterator[tuple[tuple[object, ...], ...]]:
    """One read's groups as chunks of at most `cap` points, cut only between instants.

    A read of `cap` points or fewer is one chunk. Otherwise the instants of every group
    together are walked in order and a chunk closes at the last instant that keeps it at
    or under `cap` — or after its first instant, when that instant alone holds more — so
    every point of an instant is in one chunk. Each group keeps its own order and its
    place among the groups, which is what the engine's stable sort orders an instant by;
    and a read returns an instant's points in the same order whatever span it covers
    (`_in_file_order`), so a window cut anywhere is delivered exactly as it is whole. A
    group a chunk holds nothing of is left out of it.
    """
    if sum(len(group) for group in groups) <= cap:
        if groups:
            yield tuple(tuple(group) for group in groups)
        return
    stamps = sorted(int(point.ts_init) for point in chain.from_iterable(groups))  # type: ignore[attr-defined]
    edges: list[int] = []
    begin = 0
    while begin + cap < len(stamps):
        end = bisect.bisect_left(stamps, stamps[begin + cap], begin)
        if end == begin:
            end = bisect.bisect_right(stamps, stamps[begin], begin)
            if end == len(stamps):
                break
        edges.append(stamps[end])
        begin = end
    del stamps
    chunks: list[list[list[object]]] = [[[] for _ in groups] for _ in range(len(edges) + 1)]
    for index, group in enumerate(groups):
        for point in group:
            chunks[bisect.bisect_right(edges, int(point.ts_init))][index].append(point)  # type: ignore[attr-defined]
    while chunks:
        yield tuple(tuple(group) for group in chunks.pop(0) if group)


def _card_room(workdir: Path) -> Path:
    """The lane's one transfer directory, emptied for the card about to use it: whatever a
    card killed with its lane left there is reclaimed here, and nothing accumulates."""
    room = workdir / CARD_ROOM
    shutil.rmtree(room, ignore_errors=True)
    room.mkdir()
    return room


def child_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The environment a card subprocess starts with: an allow-list and nothing else.

    No catalog path, no credential and no workspace variable survives, so a card cannot
    reach anything the parent did not hand it. The hash seed is pinned so two runs of the
    same code order their own sets identically, and the coverage variables are forwarded
    so a card's lines are measured when the suite measures them.
    """
    source = os.environ if environ is None else environ
    env = {name: source[name] for name in ALLOWED_ENV if name in source}
    env.update(
        {name: value for name, value in sorted(source.items()) if name.startswith(COVERAGE_PREFIX)}
    )
    env["PYTHONHASHSEED"] = "0"
    return env


def _supervised(
    request: RunRequest, room: Path, workdir: Path, payload: Iterator[bytes]
) -> RunResult:
    """Start the child, stream it its window, watch its clock and its memory, and read back
    what it produced.

    The child is told which process started it, and ends itself when that process is no
    longer its parent (`end_with`): it leads its own session, so a lane killed outright
    cannot take it down, and without that it would run on with nobody watching its budget.
    Its clock starts before the window is read, so a card's budget and wall time count the
    read the run did not overlap.
    """
    result_path = room / RESULT_FILE
    _refuse_if_interrupted()
    breach, peak_gb, wall_s = watched(
        [sys.executable, "-c", _BOOTSTRAP, str(result_path), str(os.getpid())],
        cwd=workdir,
        errors=room / OUTPUT_FILE,
        env=child_env(),
        budget_s=request.budget_s,
        mem_cap_gb=request.mem_cap_gb,
        feed=payload,
    )
    if breach == INTERRUPTED:
        raise _interrupted()
    _refuse_if_unwanted()  # the child may have exited after the watch last asked
    tail = _tail((room / OUTPUT_FILE).read_text(encoding="utf-8", errors="replace"))
    if breach is not None:
        return _crashed(request, wall_s, peak_gb, breach, tail)
    return _reported(request, result_path, wall_s, peak_gb, tail)


def watched(
    argv: Sequence[str],
    *,
    cwd: Path,
    errors: Path,
    env: Mapping[str, str] | None,
    budget_s: float | None,
    mem_cap_gb: float | None,
    stoppable: bool = True,
    feed: Iterator[bytes] | None = None,
) -> tuple[str | None, float, float]:
    """Start a child in a session of its own, watch it as a card is watched, and say how
    it ended: the breach that killed it (`None` when it exited by itself), the peak resident
    memory it reached in gibibytes, and its wall time.

    Whatever it writes to a stream goes to `errors`. `env` is the environment it starts
    with, the parent's own when `None`. The watch is `_watch`'s: the wall-time and
    resident-memory bounds, this process's stop unless the child is not `stoppable`, and
    the `wanted` checks it is inside; a process told to drain starts none (`DrainedError`).
    A card is one child watched this way, a stall's certification another
    (`kanso.certify.child`), and a monitor's demotion a third that a stop leaves to finish
    (`kanso.portfolio.child`). `feed`, when given, is written to the child's standard input
    between the watch's polls (`_Feed`), and anything it raises kills the child first; a
    child given none reads nothing. The child inherits the descriptors this process hands
    down (`handed_down`) and no other.
    """
    _refuse_if_drained()
    started = time.monotonic()
    with errors.open("wb") as stream:
        child = subprocess.Popen(
            list(argv),
            cwd=str(cwd),
            env=None if env is None else dict(env),
            stdin=subprocess.DEVNULL if feed is None else subprocess.PIPE,
            stdout=stream,
            stderr=stream,
            start_new_session=True,
            pass_fds=tuple(_HANDED),
        )
        pipe = child.stdin
        fed = None if pipe is None or feed is None else _Feed(pipe, feed)
        try:
            breach, peak_gb = _watch(child, budget_s, mem_cap_gb, stoppable, feed=fed)
        finally:
            if fed is not None:
                fed.close()
    return breach, peak_gb, time.monotonic() - started


class _Feed:
    """A card's stream, written to its standard input a step at a time between the watch's
    polls, by the one thread the watch runs on.

    One thread, because what the stream reads before each catalog query includes the
    `wanted` checks, which may ask the store through a connection that belongs to the
    thread that opened it. A step writes at most `FEED_BYTES` of the record in hand, once
    the pipe will take some of it, or waits up to the poll for it to; only once a record is
    wholly written is the next one asked for, so the parent holds one record beside the read
    it was cut from and the child one chunk beside the next it unpickles. The feed owns the
    pipe, and closes it the moment the stream ends, so the child reads the end of its input
    there whether or not the stream's last record was `END` — a stream that stopped short is
    refused by the child (`_chunks`) rather than waited on. A child that stops reading — it
    crashed, or ended itself — breaks the pipe, and the feed then closes it, goes quiet and
    leaves the watch to reap the child.
    """

    def __init__(self, pipe: IO[bytes], payload: Iterator[bytes]) -> None:
        fd = pipe.fileno()
        os.set_blocking(fd, False)
        self._pipe = pipe
        self._fd = fd
        self._ready = select.poll()  # not `select.select`, which refuses a descriptor past 1023
        self._ready.register(fd, select.POLLOUT)
        self._payload = payload
        self._pending = memoryview(b"")
        self._done = False

    def step(self, timeout: float) -> None:
        """Write what the pipe will take of the record in hand, reading the next record when
        none is; wait up to `timeout` when there is nothing to do."""
        if self._done:
            time.sleep(timeout)
            return
        if not self._pending:
            try:
                self._pending = memoryview(next(self._payload))
            except StopIteration:
                self.close()
                return
        if not self._ready.poll(timeout * 1_000):
            return
        try:
            written = os.write(self._fd, self._pending[:FEED_BYTES])
        except BlockingIOError:  # pragma: no cover - select said it would take some
            return
        except BrokenPipeError:
            self.close()
            return
        self._pending = self._pending[written:]

    def close(self) -> None:
        """Stop writing, close the pipe, and let go of the stream and whatever it still
        holds. Closing twice is closing once."""
        self._done = True
        self._pending = memoryview(b"")
        with contextlib.suppress(BrokenPipeError):  # nothing is buffered; a gone reader is gone
            self._pipe.close()
        close = getattr(self._payload, "close", None)
        if close is not None:
            close()


def _interrupted() -> PreconditionError:
    """Why a card did not run to its end: the process running it was told to stop."""
    return PreconditionError(
        "the card was interrupted: the lane running it was told to stop",
        remedy="start the daemon again; the run resumes from its last card",
    )


def _refuse_if_interrupted() -> None:
    """Start no card in a process that has been told to stop or to drain, or for work not
    wanted.

    Asked before the window is read and again before the child is spawned, because a stop
    that lands while a lane is reading a window, or waiting on a model, is still a stop: a
    lane that went on to start the card would only have it killed at the watcher's first
    poll, or — killed itself in the meantime — leave it running.
    """
    if _INTERRUPT.is_set():
        raise _interrupted()
    _refuse_if_drained()
    _refuse_if_unwanted()


def _refuse_if_drained() -> None:
    """Start no child in a process that has been told to drain."""
    if _DRAIN.is_set():
        raise DrainedError(
            "nothing more was started: the lane was told to drain, so it ran what it had in "
            "flight to its end and stopped",
            remedy="start the daemon again; the run resumes from its last card",
        )


def _refuse_if_unwanted() -> None:
    """Ask every `wanted` check this process is inside; the first that refuses raises."""
    for check in tuple(_WANTED):
        check()


def _watch(
    child: Any,
    budget_s: float | None,
    mem_cap_gb: float | None,
    stoppable: bool = True,
    *,
    feed: _Feed | None = None,
) -> tuple[str | None, float]:
    """Wait for the child, killing its process group when it overruns either bound, when
    this process has been told to stop and the child is `stoppable`, or when a `wanted`
    check refuses — which is raised once the child is reaped. With a `feed`, the time
    between polls is spent writing the child its stream, and a refusal the stream raises is
    raised the same way."""
    started = time.monotonic()
    checked = asked = started
    breach: str | None = None
    while True:
        pid, status, usage = os.wait4(child.pid, os.WNOHANG)
        if pid != 0:
            child.returncode = os.waitstatus_to_exitcode(status)
            return breach, usage.ru_maxrss * _MAXRSS_BYTES / GIB
        now = time.monotonic()
        if stoppable and _INTERRUPT.is_set():
            breach = INTERRUPTED
        elif budget_s is not None and now - started > budget_s:
            breach = BUDGET
        elif mem_cap_gb is not None and now - checked >= MEMORY_POLL_S:
            checked = now
            if _resident_gb(child.pid) > mem_cap_gb:
                breach = MEMORY
        if breach is not None:
            return breach, _killed(child)
        try:
            if now - asked >= WANTED_POLL_S:
                asked = now
                _refuse_if_unwanted()
            if feed is None:
                time.sleep(POLL_S)
            else:
                feed.step(POLL_S)
        except BaseException:  # a card never outlives the watch on it, however it ended
            _killed(child)
            raise


def _killed(child: Any) -> float:
    """Kill the child's process group, reap it, and return the peak it reached."""
    _kill(child.pid)
    _pid, status, usage = os.wait4(child.pid, 0)
    child.returncode = os.waitstatus_to_exitcode(status)
    return usage.ru_maxrss * _MAXRSS_BYTES / GIB


def _kill(pid: int) -> None:
    """Kill the child's whole process group; it leads one of its own."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def end_with(parent: int) -> None:
    """In a card, or a stall's certification: end the process the moment `parent` is no
    longer the one it answers to.

    A card leads its own session so that its watcher can kill it without killing the lane,
    which also means the lane cannot take it down by dying: a lane killed outright — by the
    daemon after its grace, by `research stop`'s last resort, by the kernel — leaves the
    card running, unbudgeted, with its result going nowhere. The kernel hands an orphan to
    another parent, so the card asks every `PARENT_POLL_S` whose child it is, and exits the
    moment the answer is not the lane that started it — including at once, when the lane
    was gone before the card began. It exits without cleaning up, because nothing is left
    to read what it would have written. A certification child is watched by its lane the
    same way and ends itself the same way (`kanso.certify.child`).
    """
    while os.getppid() == parent:
        time.sleep(PARENT_POLL_S)
    os._exit(ORPHANED)


def _resident_gb(pid: int) -> float:
    """The child's resident size now, in gibibytes, or zero when it cannot be read.

    Read from `ps`, because resident memory has no portable interface and `setrlimit`
    does not bound it: `RLIMIT_RSS` is unenforced on Linux and `RLIMIT_AS` is rejected on
    macOS, so supervision from outside is the only bound that actually holds.
    """
    try:
        proc = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)],
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - no `ps` on this host
        return 0.0
    reported = proc.stdout.strip()
    return float(reported) * 1024.0 / GIB if reported.isdigit() else 0.0


def _tail(text: str) -> str | None:
    """The last lines of what the child said, or nothing when it said nothing."""
    lines = text.strip().splitlines()
    return "\n".join(lines[-TAIL_LINES:]) if lines else None


def _reported(
    request: RunRequest, result_path: Path, wall_s: float, peak_gb: float, tail: str | None
) -> RunResult:
    """The child's own report, or a crash when it left none."""
    try:
        reported = pickle.loads(result_path.read_bytes())
    except (OSError, pickle.UnpicklingError, EOFError):
        return _crashed(request, wall_s, peak_gb, DIED, tail)
    if not reported["ok"]:
        return _crashed(
            request, wall_s, peak_gb, EXCEPTION, reported["traceback"], reported["remedy"]
        )
    refused = reported.get("refused")
    return RunResult(
        run=reported["run"],
        wall_s=wall_s,
        peak_mem_gb=peak_gb,
        intents=reported["intents"],
        refused=None if refused is None else Refusal(**refused),
        commands=reported.get("commands"),
    )


def _crashed(
    request: RunRequest,
    wall_s: float,
    peak_gb: float,
    reason: str,
    tail: str | None,
    remedy: str | None = None,
) -> RunResult:
    """A run that produced no numbers, shaped like one that did."""
    return RunResult(
        run=_empty(request),
        wall_s=wall_s,
        peak_mem_gb=peak_gb,
        intents=(),
        crashed=True,
        reason=reason,
        traceback_tail=tail,
        remedy=remedy,
    )


def _empty(request: RunRequest) -> CardRun:
    """The run a crash leaves behind: the window, the money, and nothing measured."""
    currency = str(dict(request.venue_model).get("currency", "USD"))
    return CardRun(
        window=request.window,
        period=request.period,
        period_ends_ns=(),
        returns=(),
        equity=(),
        trades=(),
        fills=(),
        capital=request.capital,
        currency=currency,
        venue_model=dict(request.venue_model),
    )


def _chunks(handle: Any) -> Iterator[tuple[tuple[object, ...], ...]]:
    """Each chunk's groups as the parent pickled them, one at a time, until the stream's end.

    A stream that stops before `END` — the lane writing it died, or its pipe was cut — is
    refused rather than run to a card: a window missing its end would report as a run of a
    shorter one. A chunk is handed on without being held here, so the run that lets it go
    lets it go.
    """
    while True:
        try:
            record = pickle.load(handle)
        except (EOFError, pickle.UnpicklingError) as cut:
            raise PreconditionError(
                "the card's window stopped before its end: the lane streaming it is gone",
                remedy="start the daemon again; the run resumes from its last card",
            ) from cut
        if record == END:
            return
        yield record.pop("groups")


def main(argv: Sequence[str]) -> int:
    """The child: read the request and its data, run it, and write the result back.

    Every failure is reported as a crash with the tail of its traceback rather than as a
    non-zero exit alone, because a card that raised is a card whose reason the loop has
    to be able to read. An order the sizing rule refused is not a crash: it comes back as
    a value, the refusal itself, and the card records it as a gate. A failure kanso itself
    raised also reports its remedy, as a value
    rather than as a line of a traceback: the parent decides what to tell the operator to
    do about a card that did not run, and it can only choose the right thing if the cause
    is what names it.

    The arguments are where the report goes and the pid of the process that started the
    card, which it outlives by at most `PARENT_POLL_S` (`end_with`). Once the request is in
    hand everything the child holds is moved out of the collector's way (`gc.freeze`) and
    the collector runs less often (`COLLECTOR`), which moves no number.

    The stream is a sequence of pickles on standard input (`_stream`). The first names the
    workspace extensions the parent imported, and they are imported here before anything
    else is unpickled, because a point of an extension's custom type is an instance of a
    class that exists only once its module has been imported, under the name it was
    pickled by. The second is the request and its instruments; every one after it is one
    chunk of the window, read only once the chunk before it has run (`_chunks`), so the
    child holds a chunk beside the marks and never the window; and the last is `END`.
    """
    from kanso.ext import reimport

    result_path = Path(argv[0])
    threading.Thread(
        target=end_with, args=(int(argv[1]),), name="kanso-card-parent", daemon=True
    ).start()
    handle = sys.stdin.buffer
    handed = pickle.load(handle)
    reimport((str(directory), str(name)) for directory, name in handed["extensions"])
    payload = pickle.load(handle)
    gc.freeze()
    gc.set_threshold(*COLLECTOR)
    try:
        result = execute_chunked(payload["request"], payload["instruments"], _chunks(handle))
    except SizingError as refused:
        result_path.write_bytes(
            pickle.dumps(
                {
                    "ok": True,
                    "run": _empty(payload["request"]),
                    "intents": (),
                    "refused": refused.refusal.payload(),
                }
            )
        )
        return 0
    except Exception as failure:
        result_path.write_bytes(
            pickle.dumps(
                {
                    "ok": False,
                    "traceback": _tail(traceback.format_exc()),
                    "remedy": failure.remedy if isinstance(failure, KansoError) else None,
                }
            )
        )
        return 1
    result_path.write_bytes(
        pickle.dumps(
            {
                "ok": True,
                "run": result.run,
                "intents": result.intents,
                "commands": result.commands,
            }
        )
    )
    return 0
