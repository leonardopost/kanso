"""Forecast targets: the quantity catalogue, and the arithmetic of every outcome a forecast is
scored against.

A target is one quantity of the catalogue (`library/quantities/*.yaml`) on one instrument, with
the parameters its entry declares. `resolve` checks a `forecast:` block against the catalogue —
the quantity exists, every parameter is typed, inside its choices or its range and stated or
defaulted, a grid lies on the panel's slots, a signal is one the panel declares — derives the
target's support from its parameters, and refuses a functional no loss of that support is
consistent for. `digest` is the sha256 of the canonical target: instrument, quantity, every
parameter as resolved, functional and horizons, and the decision lead where an outcome reads the
decision instant — a decision price, or a signal as of it — so two spellings of one question
share it and two questions never do. A lead that only moves what a forecaster may read leaves
the question, and so the digest, as it was.

**What the arithmetic reads.** `Bars`: one instrument's regular sessions, slot by slot. Row `s`
is session `s` of the calendar; slot `k` holds the bars whose `ts_init` lies in
`(open + k·slot, open + (k+1)·slot]` — a slot's open is its first bar's, its high and low the
extremes, its close its last bar's, its volume their sum and its stamp the largest `ts_init`
among them. Placing points is the panel's work; this module reads what the slots hold and never
a clock, so it cannot see a point the panel did not place. A bar belongs to the session whose
`(open, close]` holds its `ts_init`, so the closing cross a minute after the close — 16:01 on a
full day, 13:01 on an early close — is outside the session on every day. Every decision instant
lies on its session's slot grid, so each slot holds points from one side of it only. `through`
is the instant up to which points have been sent: the whole window for the parent, the decision
instant for a forecaster at its origin.

**The session.** `O`, `H`, `L` and `C` are the first open, highest high, lowest low and last
close of a session's bars. `O` is defined once a bar has printed; `H`, `L` and `C` only once the
session has closed by `through`, since until then a later bar could still move them. A calendar
session that holds no bar has none of them, and nothing that reads it is defined.

**Outcomes and their stamps.** `y_{t,h}` is a quantity of session `t+h` (`span: day`) or of
sessions `t+1..t+h` (`span: through`), and is defined exactly where every point it reads has been
sent. It is stamped at the instant it became known, which is when the arithmetic over a panel
cut there first defines it: the scheduled close of the last session it reads, since until then a
later bar could still move that session's high, low or close; for a gap, the first bar of the
session it opens; for a signal, the decision instant it is read as of. A stamp is therefore never
before the largest `ts_init` among the points an outcome reads, and an outcome stamped at or
before an instant is defined over the panel cut there. `C_t`, the origin's close, prints after
the decision instant `τ_t`: a target may refer to it, as a decision measured from the close does,
and the stamp says when it became known.

Each quantity, its outcome, its support and its partial proxy — the same information at `τ_t`:

* `realised_variance` — the sum of squared log returns over session `t+h` on stamps at the open
  plus each whole step of `grid`, each taking the last close at or before it and the first the
  session's `O`, plus `ln(O/C_prev)²` when `gap`; `through` sums sessions `t+1..t+h`. Positive.
  Partial: the same sum to the last grid stamp at or before `τ_t`, times the session's span over
  the span it covers, plus `g_t²` when `gap`.
* `log_return` — `ln(C_{t+h}/C_{t+h−1})`, or `ln(C_{t+h}/C_t)` for `through`; `from:
  decision_price` puts `P_t`, the last close at or before `τ_t`, in place of `C_t`. Real. None.
* `gap` — `ln(O_{t+h}/C_{t+h−1})` to `power`. Real, or nonnegative at power 2. Partial: today's
  `g_t^power`, known at the session's first bar.
* `range` — `ln(H/L)² / (4 ln 2)` of session `t+h`. Positive. Partial: today's high and low to
  `τ_t`, scaled like realised variance by the span the slots cover.
* `path_event` — down `1{min L ≤ (1 − threshold)·X_t}`, up `1{max H ≥ (1 + threshold)·X_t}`,
  over sessions `t+1..t+h`; `X_t` is `C_t`, or `P_t` with `from: decision_price`, which also
  reads session `t`'s slots after `τ_t`. Binary. None.
* `signal` — the declared field as of `τ_{t+h}`. As stated. Partial: today's, as of `τ_t`.

A grid that does not divide a session leaves the stretch after its last stamp out of that
session's sum. Every target is a log ratio or a ratio of prices stated in one share basis, so
none depends on which basis that is.

**The scale.** `scale` is `σ̂_t`, which the scaled naive forecasters read:
`σ̂²_t = (the last four completed realised variances before t + today's partial) / 5`, each taken
with the gap on a grid of five minutes, or the smallest whole number of slots above it where the
slot does not divide five minutes; `scale_variance` is that realised variance, each session's
and its partial.

**What else the naive forecasters read.** `daily` says whether a target's outcomes are each one
session's value of a daily series, or the sum of those values over the sessions ahead — the
catalogue's `additive` says which quantities' `through` values are — and `day_values` is that
series, each value defined exactly where the outcomes that read it are. `excursion` is a path
event's `ln(extreme / X_t)` over the path it reads, the quantity the event thresholds. `decided`
says which sessions hold a bar by their decision instant, the point a partial and `σ̂` read.

**Outcomes the loss cannot score.** `check_outcomes` refuses a window whose scored outcomes hold
a value the objective's loss cannot score — an observed zero of a positive target under QLIKE —
naming the session and the objectives, `skill_<loss>`, whose losses could.

**Numpy only at import.** The forecaster's child imports this module to compute a quantity over
the bars it has been sent, so it imports numpy, the standard library, `kanso.errors` and
`kanso.forecast.losses`, which is numpy-only too; the catalogue, and `resolve`, `digest`,
`daily`, `day_values` and `measure`, which read it, read the schemas when they are called, which
the child does only when a forecaster asks it for a quantity (`measure`,
`kanso.forecast.history.History.quantity`), and they import no engine.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np
from numpy.typing import NDArray

from kanso.errors import PreconditionError, ValidationError
from kanso.forecast.losses import LOSSES, admitted

if TYPE_CHECKING:
    from kanso.schemas.base import ParamValue
    from kanso.schemas.forecast import ForecastSpec, FunctionalKind, QuantityItem, Support

Array = NDArray[np.float64]
Ints = NDArray[np.int64]
Signals = Mapping[tuple[str, str], "Signal"]

LIBRARY: Final = Path(__file__).resolve().parent / "library" / "quantities"
"""One YAML file per quantity, named by its id."""

NO_STAMP: Final = -1
"""The stamp of a slot that holds no bar, and of an outcome that is not defined."""

OPEN, HIGH, LOW, CLOSE, VOLUME = range(5)
"""The fields of a slot, in the order `Bars.ohlcv` holds them."""

SCALE_GRID_NS: Final = 300_000_000_000
"""`σ̂`'s grid: five minutes, or the smallest whole number of slots above it."""

SCALE_SESSIONS: Final = 4
"""How many completed sessions `σ̂` reads beside today's partial."""

DAY_SERIES: Final = ("realised_variance", "log_return", "gap", "range")
"""The quantities whose outcomes read one daily series, the series `day_values` computes."""

PARKINSON: Final = 4.0 * math.log(2.0)
"""The divisor that makes `ln(H/L)²` a variance under a driftless random walk."""

_UNIT_NS: Final = {"s": 10**9, "m": 60 * 10**9, "h": 3600 * 10**9, "d": 86400 * 10**9}


@dataclass(frozen=True, eq=False)
class Bars:
    """One instrument's regular sessions on a slot grid: what every bar quantity reads.

    `opens`, `closes` and `decisions` are each session's scheduled open, scheduled close (early
    closes among them) and decision instant, in nanoseconds, the decision on the session's slot
    grid; `ohlcv` is sessions × slots × (open, high, low, close, volume), NaN where a slot holds
    no bar, and `stamps` the largest `ts_init` in each slot, `NO_STAMP` where it holds none.
    `through` is the instant up to which points have been sent. The constructor refuses arrays
    that break any of these statements.
    """

    opens: Ints
    closes: Ints
    decisions: Ints
    slot: int
    ohlcv: Array
    stamps: Ints
    through: int

    def __post_init__(self) -> None:
        sessions = len(self.opens)
        if np.shape(self.closes) != (sessions,) or np.shape(self.decisions) != (sessions,):
            raise ValueError("opens, closes and decisions: one instant per session each")
        if self.ohlcv.ndim != 3 or self.ohlcv.shape[0] != sessions or self.ohlcv.shape[2] != 5:
            raise ValueError("ohlcv: sessions × slots × (open, high, low, close, volume)")
        if self.stamps.shape != self.ohlcv.shape[:2] or self.ohlcv.shape[1] < 1:
            raise ValueError("stamps: one per slot, and a session holds at least one slot")
        if self.slot <= 0:
            raise ValueError(f"slot: {self.slot} ns spans nothing")
        if np.any(self.decisions <= self.opens) or np.any(self.decisions >= self.closes):
            raise ValueError("decisions: each lies after its session's open and before its close")
        if np.any((self.decisions - self.opens) % self.slot):
            raise ValueError(
                "decisions: each lies on its session's slot grid, so that no slot holds points "
                "from both sides of it"
            )
        span = self.closes - self.opens
        if np.any(span % self.slot) or np.any(span // self.slot > self.ohlcv.shape[1]):
            raise ValueError("closes: each session is a whole number of the slots ohlcv holds")
        present = self.stamps != NO_STAMP
        if np.any(present != np.isfinite(self.ohlcv[:, :, CLOSE])) or not np.all(
            np.isfinite(self.ohlcv[present][:, :VOLUME])
        ):
            raise ValueError("ohlcv: a slot holds four prices exactly where it holds a stamp")
        ends = self.opens[:, None] + self.slot * (np.arange(self.ohlcv.shape[1]) + 1)
        if np.any(present & ((self.stamps <= ends - self.slot) | (self.stamps > ends))):
            raise ValueError("stamps: each bar lies in the slot its ts_init falls in")
        if np.any(present & (ends > self.closes[:, None])):
            raise ValueError("stamps: a bar after its session's close is no bar of it")
        if np.any(present & (self.stamps > self.through)):
            raise ValueError(f"stamps: a bar is stamped after through, {self.through}")

    @property
    def sessions(self) -> int:
        """How many sessions the bars hold."""
        return len(self.opens)

    @property
    def complete(self) -> NDArray[np.bool_]:
        """Which sessions have closed by `through`, so that no later bar can move them."""
        return self.closes <= self.through

    @property
    def sent(self) -> NDArray[np.bool_]:
        """Which sessions' decision instants have passed by `through`."""
        return self.decisions <= self.through


@dataclass(frozen=True, eq=False)
class Signal:
    """One declared signal's field as of each session's decision instant: its value, and the
    `ts_init` of the point it was read from, `NO_STAMP` where none had printed."""

    values: Array
    stamps: Ints


@dataclass(frozen=True, eq=False)
class Outcomes:
    """A target over a panel: `y` is origins × horizons, NaN where an outcome is not defined;
    `stamps` the instant each became known, `NO_STAMP` where it is not defined; `partial` the
    same-information proxy at each decision instant, or `None` for a quantity with none."""

    y: Array
    stamps: Ints
    partial: Array | None


@dataclass(frozen=True)
class Target:
    """A target as resolved against the catalogue: what the arithmetic, the digest and a
    refusal read. `params` holds every parameter the quantity declares, typed, with a default
    filled in and a duration in its shortest spelling; `before_close` is the decision lead,
    spelt the same way."""

    instrument: str
    quantity: str
    params: Mapping[str, ParamValue]
    support: Support
    functional: FunctionalKind
    tau: float | None
    horizons: tuple[int, ...]
    before_close: str
    impl: str


@dataclass(frozen=True)
class _Days:
    """Each session's `O`, `H`, `L` and `C`; the stamp of its first bar, when `O` became known;
    and its scheduled close where it has closed, when `H`, `L` and `C` did."""

    open: Array
    high: Array
    low: Array
    close: Array
    first: Ints
    settled: Ints


def compute(target: Target, bars: Bars, signals: Signals | None = None) -> Outcomes:
    """The target's outcomes, their stamps and its partial proxy over `bars`."""
    return _arithmetic(target.impl)(bars, target.params, target.horizons, signals or {})


def measure(
    quantity: str,
    given: Mapping[str, ParamValue],
    horizons: Sequence[int],
    bars: Bars,
    signals: Signals,
    *,
    grid: str,
) -> Outcomes:
    """A catalogue quantity's outcomes over `bars`, its parameters checked against its entry as
    `resolve` checks a target's, a grid against `grid` and a signal against those in `signals`:
    what a forecaster computes of any quantity over the bars it has been sent."""
    items = catalogue()
    item = items.get(quantity)
    if item is None:
        raise ValidationError(
            f"quantity: {quantity!r} is not a quantity this version computes",
            remedy=f"name one of {', '.join(items)}",
        )
    declared = sorted({name for name, _ in signals})
    params = _params(item, given, grid, declared, where="quantity.params")
    return _arithmetic(item.impl)(bars, params, tuple(horizons), signals)


def _arithmetic(impl: str) -> Callable[..., Outcomes]:
    """The function of this module a quantity's `impl` names."""
    function: Callable[..., Outcomes] = getattr(sys.modules[__name__], impl.rsplit(".", 1)[1])
    return function


def realised_variance(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """Realised variance on `params["grid"]`, with the gap where `params["gap"]` says."""
    days = _days(bars)
    grid = _grid_ns(bars, str(params["grid"]))
    value, partial = _variance(bars, days, grid, bool(params["gap"]))
    if params["span"] == "through":
        y, stamps = _summed(value, days.settled, horizons)
    else:
        y, stamps = _ahead(value, days.settled, horizons)
    return Outcomes(y, stamps, partial)


def log_return(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """The log return into each target session, from the origin's close or its decision price."""
    days = _days(bars)
    base, base_stamp = _origin(bars, days, str(params["from"]))
    y = np.full((bars.sessions, len(horizons)), np.nan)
    stamps = np.full_like(y, NO_STAMP, dtype=np.int64)
    for column, h in enumerate(horizons):
        end, end_stamp = _shift(days.close, h), _shift_stamps(days.settled, h)
        if params["span"] == "through" or h == 1:
            start, start_stamp = base, base_stamp
        else:
            start, start_stamp = _shift(days.close, h - 1), _shift_stamps(days.settled, h - 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            y[:, column] = np.log(end / start)
        stamps[:, column] = np.maximum(end_stamp, start_stamp)
    return Outcomes(y, _defined(y, stamps), None)


def gap(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """The overnight gap into each target session, to the power stated."""
    days = _days(bars)
    value = _gaps(days) ** int(params["power"])
    y, stamps = _ahead(value, days.first, horizons)
    held = _before_decision(bars).any(axis=1) & bars.sent
    return Outcomes(y, stamps, np.where(held, value, np.nan))


def session_range(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """The Parkinson variance of each target session's high and low."""
    days = _days(bars)
    y, stamps = _ahead(_parkinson(days), days.settled, horizons)
    before = _before_decision(bars)
    high = np.max(np.where(before, bars.ohlcv[:, :, HIGH], -np.inf), axis=1)
    low = np.min(np.where(before, bars.ohlcv[:, :, LOW], np.inf), axis=1)
    covered = bars.decisions - bars.opens
    with np.errstate(divide="ignore", invalid="ignore"):
        scaled = np.log(high / low) ** 2 / PARKINSON * (bars.closes - bars.opens) / covered
    return Outcomes(y, stamps, np.where(before.any(axis=1) & bars.sent, scaled, np.nan))


def path_event(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """Whether the price trades through `threshold` from the origin by each target session."""
    down = params["direction"] == "down"
    threshold = float(params["threshold"])
    extreme, base, stamps = _path(bars, params, horizons)
    level = (base * (1.0 - threshold if down else 1.0 + threshold))[:, None]
    hit = extreme <= level if down else extreme >= level
    y = np.where(np.isfinite(extreme) & np.isfinite(level), hit, np.nan)
    return Outcomes(y, _defined(y, stamps), None)


def excursion(target: Target, bars: Bars) -> Outcomes:
    """A path event's excursion: `ln(min L / X_t)` for a fall, `ln(max H / X_t)` for a rise,
    over the path the event reads at each horizon, stamped as the event is. The event is the
    excursion at or below `ln(1 − threshold)`, or at or above `ln(1 + threshold)`; the empirical
    reflection forecaster reads the excursion itself."""
    if target.quantity != "path_event":
        raise ValueError(f"excursion: {target.quantity} reads no path")
    extreme, base, stamps = _path(bars, target.params, target.horizons)
    with np.errstate(divide="ignore", invalid="ignore"):
        value = np.log(extreme / base[:, None])
    return Outcomes(value, _defined(value, stamps), None)


def daily(target: Target) -> bool:
    """Whether every outcome of `target` is one session's value of a daily series (`span: day`,
    or a quantity with no span) or the sum of those values over the sessions ahead (`span:
    through`, where the catalogue declares the quantity `additive`). Only the quantities of
    `DAY_SERIES` have such a series. A target that reads its decision instant — a log return from
    the decision price, whose first session is read from `P_t` and not from the close before it —
    has none, whatever its quantity, and neither has a path event, which reads its origin."""
    if target.quantity not in DAY_SERIES or _reads_decision(target):
        return False
    return target.params.get("span") != "through" or catalogue()[target.quantity].additive


def decided(bars: Bars) -> NDArray[np.bool_]:
    """Which sessions hold a bar at or before their decision instant: where whatever reads a
    session up to its decision — a partial, `σ̂`, a decision price — has a point to read."""
    return _before_decision(bars).any(axis=1) & bars.sent


def day_values(target: Target, bars: Bars) -> Array:
    """Each session's own value of a daily target's series, NaN where it is not defined: the
    value `y_{t,h}` is of session `t+h` for `span: day`, and the sum over sessions `t+1..t+h`
    for `span: through`. Each is defined once every point it reads has been sent, exactly as
    the outcomes that read it are."""
    if not daily(target):
        raise ValueError(f"day_values: {target.quantity}'s outcomes are no daily series")
    days = _days(bars)
    params = target.params
    if target.quantity == "realised_variance":
        grid = _grid_ns(bars, str(params["grid"]))
        return _variance(bars, days, grid, bool(params["gap"]))[0]
    if target.quantity == "gap":
        return _gaps(days) ** int(params["power"])
    if target.quantity == "range":
        return _parkinson(days)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(days.close / _shift(days.close, -1))


def signal(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int], signals: Signals
) -> Outcomes:
    """A declared signal's field as of each target session's decision instant."""
    read = signals.get((str(params["name"]), str(params["field"])))
    if read is None:
        raise ValueError(f"signal {params['name']}.{params['field']}: not handed to the arithmetic")
    if np.shape(read.values) != (bars.sessions,) or np.shape(read.stamps) != (bars.sessions,):
        raise ValueError("signal: one value and one stamp per session")
    held = (read.stamps != NO_STAMP) & bars.sent & np.isfinite(read.values)
    if np.any(held & (read.stamps > bars.decisions)):
        raise ValueError("signal: a value is read as of its decision instant, never after it")
    value = np.where(held, read.values, np.nan)
    stamp = np.where(held, bars.decisions, NO_STAMP)
    y, stamps = _ahead(value, stamp, horizons)
    return Outcomes(y, stamps, value)


def scale_variance(bars: Bars) -> tuple[Array, Array]:
    """The realised variance `σ̂` reads: each session's, with the gap, on `σ̂`'s grid, and its
    partial at the session's decision instant."""
    grid = -(-SCALE_GRID_NS // bars.slot) * bars.slot
    return _variance(bars, _days(bars), grid, True)


def scale(bars: Bars) -> Array:
    """`σ̂_t` at every session: the root of the mean of the last four completed realised
    variances before it and its own partial, with the gap; NaN where any is missing."""
    value, partial = scale_variance(bars)
    defined = np.flatnonzero(np.isfinite(value))
    sigma = np.full(bars.sessions, np.nan)
    if len(defined) < SCALE_SESSIONS:
        return sigma
    count = np.searchsorted(defined, np.arange(bars.sessions))
    enough = count >= SCALE_SESSIONS
    picks = defined[np.clip(count[:, None] - SCALE_SESSIONS + np.arange(SCALE_SESSIONS), 0, None)]
    total = value[picks].sum(axis=1) + partial
    return np.where(enough, np.sqrt(total / (SCALE_SESSIONS + 1)), sigma)


def _days(bars: Bars) -> _Days:
    present = bars.stamps != NO_STAMP
    held = present.any(axis=1)
    complete = held & bars.complete
    rows = np.arange(bars.sessions)
    first = np.argmax(present, axis=1)
    last = present.shape[1] - 1 - np.argmax(present[:, ::-1], axis=1)
    high = np.max(np.where(present, bars.ohlcv[:, :, HIGH], -np.inf), axis=1)
    low = np.min(np.where(present, bars.ohlcv[:, :, LOW], np.inf), axis=1)
    return _Days(
        open=np.where(held, bars.ohlcv[rows, first, OPEN], np.nan),
        high=np.where(complete, high, np.nan),
        low=np.where(complete, low, np.nan),
        close=np.where(complete, bars.ohlcv[rows, last, CLOSE], np.nan),
        first=np.where(held, bars.stamps[rows, first], NO_STAMP),
        settled=np.where(complete, bars.closes, NO_STAMP),
    )


def _before_decision(bars: Bars) -> NDArray[np.bool_]:
    """The slots that end at or before their session's decision instant and hold a bar."""
    ends = bars.opens[:, None] + bars.slot * (np.arange(bars.ohlcv.shape[1]) + 1)
    return (ends <= bars.decisions[:, None]) & np.not_equal(bars.stamps, NO_STAMP)


def _origin(bars: Bars, days: _Days, start: str) -> tuple[Array, Ints]:
    """`X_t` and the instant it became known: the origin's close at its scheduled close, or the
    last close at or before its decision instant at that instant."""
    if start == "origin_close":
        return days.close, days.settled
    before = _before_decision(bars)
    held = before.any(axis=1) & bars.sent
    last = before.shape[1] - 1 - np.argmax(before[:, ::-1], axis=1)
    rows = np.arange(bars.sessions)
    price = np.where(held, bars.ohlcv[rows, last, CLOSE], np.nan)
    return price, np.where(held, bars.decisions, NO_STAMP)


def _gaps(days: _Days) -> Array:
    """`g_s = ln(O_s / C_{s−1})`, the calendar's previous session's close."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(days.open / _shift(days.close, -1))


def _parkinson(days: _Days) -> Array:
    """`ln(H_s / L_s)² / (4 ln 2)` of each session."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.log(days.high / days.low) ** 2 / PARKINSON


def _path(
    bars: Bars, params: Mapping[str, ParamValue], horizons: Sequence[int]
) -> tuple[Array, Array, Ints]:
    """A path event's extreme at each horizon — the lowest low for a fall, the highest high for
    a rise, over sessions `t+1..t+h` and, from the decision price, session `t`'s slots after
    `τ_t` — its base `X_t`, and the instant each extreme became known with its base."""
    days = _days(bars)
    down = params["direction"] == "down"
    base, base_stamp = _origin(bars, days, str(params["from"]))
    extremes, pick, field = (days.low, np.minimum, LOW) if down else (days.high, np.maximum, HIGH)
    running = np.full(bars.sessions, np.inf if down else -np.inf)
    if params["from"] == "decision_price":
        after = ~_before_decision(bars) & (bars.stamps != NO_STAMP)
        running = pick.reduce(np.where(after, bars.ohlcv[:, :, field], running[:, None]), axis=1)
    extreme = np.full((bars.sessions, len(horizons)), np.nan)
    stamps = np.full_like(extreme, NO_STAMP, dtype=np.int64)
    latest, previous = base_stamp, 0
    for column, h in enumerate(horizons):
        for ahead in range(previous + 1, h + 1):
            running = pick(running, _shift(extremes, ahead))
            latest = np.maximum(latest, _shift_stamps(days.settled, ahead))
        previous = h
        extreme[:, column], stamps[:, column] = running, latest
    return extreme, base, stamps


def _variance(bars: Bars, days: _Days, grid: int, with_gap: bool) -> tuple[Array, Array]:
    """Each session's realised variance on `grid`, and its partial to the decision instant."""
    present = bars.stamps != NO_STAMP
    slots = present.shape[1]
    span = bars.closes - bars.opens
    steps = span // grid
    ratio = grid // bars.slot
    rows = np.arange(bars.sessions)[:, None]
    filled = np.maximum.accumulate(np.where(present, np.arange(slots), -1), axis=1)
    closes = np.where(
        filled >= 0, bars.ohlcv[rows, np.maximum(filled, 0), CLOSE], days.open[:, None]
    )
    count = int(steps.max(initial=0))
    columns = np.arange(1, count + 1) * ratio - 1
    prices = np.concatenate([days.open[:, None], closes[:, columns]], axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        squared = np.diff(np.log(prices), axis=1) ** 2
    stamp = np.arange(1, count + 1)[None, :]
    whole = np.sum(np.where(stamp <= steps[:, None], squared, 0.0), axis=1)
    reached = (bars.decisions - bars.opens) // grid
    part = np.sum(np.where(stamp <= reached[:, None], squared, 0.0), axis=1)
    with np.errstate(divide="ignore", invalid="ignore"):
        part = part * span / (reached * grid)
    held = _before_decision(bars).any(axis=1) & bars.sent & (reached >= 1)
    value = np.where(np.isfinite(days.close), whole, np.nan)
    partial = np.where(held, part, np.nan)
    if with_gap:
        squared_gap = _gaps(days) ** 2
        value, partial = value + squared_gap, partial + squared_gap
    return value, partial


def _grid_ns(bars: Bars, grid: str) -> int:
    nanoseconds = int(grid[:-1]) * _UNIT_NS[grid[-1]]
    if nanoseconds % bars.slot:
        raise ValueError(f"grid: {grid} is not a whole number of {bars.slot} ns slots")
    return nanoseconds


def _shift(values: Array, ahead: int) -> Array:
    """`values[s + ahead]` at row `s`, NaN past either end."""
    out = np.full(len(values), np.nan)
    if ahead >= 0:
        out[: max(len(values) - ahead, 0)] = values[ahead:]
    else:
        out[-ahead:] = values[: len(values) + ahead]
    return out


def _shift_stamps(stamps: Ints, ahead: int) -> Ints:
    out = np.full(len(stamps), NO_STAMP, dtype=np.int64)
    out[: max(len(stamps) - ahead, 0)] = stamps[ahead:]
    return out


def _ahead(value: Array, stamp: Ints, horizons: Sequence[int]) -> tuple[Array, Ints]:
    """A day quantity at each horizon: row `t`, column `h`, is session `t+h`'s."""
    y = np.column_stack([_shift(value, h) for h in horizons])
    stamps = np.column_stack([_shift_stamps(stamp, h) for h in horizons])
    return y, _defined(y, stamps)


def _summed(value: Array, stamp: Ints, horizons: Sequence[int]) -> tuple[Array, Ints]:
    """A through quantity: row `t`, column `h`, sums sessions `t+1..t+h`."""
    y = np.full((len(value), len(horizons)), np.nan)
    stamps = np.full_like(y, NO_STAMP, dtype=np.int64)
    total, latest, previous = np.zeros(len(value)), np.full(len(value), NO_STAMP), 0
    for column, h in enumerate(horizons):
        for ahead in range(previous + 1, h + 1):
            total = total + _shift(value, ahead)
            latest = np.maximum(latest, _shift_stamps(stamp, ahead))
        previous = h
        y[:, column], stamps[:, column] = total, latest
    return y, _defined(y, stamps)


def _defined(y: Array, stamps: Ints) -> Ints:
    return np.where(np.isfinite(y), stamps, NO_STAMP)


@cache
def catalogue() -> dict[str, QuantityItem]:
    """Every shipped quantity, by id, in id order."""
    from kanso.schemas import parse_yaml
    from kanso.schemas.forecast import QuantityItem

    items: dict[str, QuantityItem] = {}
    for path in sorted(LIBRARY.glob("*.yaml")):
        item = parse_yaml(QuantityItem, path.read_text(encoding="utf-8"), path.name)
        if item.id != path.stem:
            raise ValidationError(f"{path.name}: declares id {item.id!r}, so it is misfiled")
        items[item.id] = item
    return items


def _unscored(support: str) -> str:
    """What to state instead of a functional no loss scores on `support`: a probability of a
    binary target, unless this version refuses every probability (`CALIBRATION_PENDING`), when
    a mean of a target that is not binary is the forecast it scores."""
    from kanso.schemas.hypothesis import CALIBRATION_PENDING

    if support != "binary":
        return (
            "forecast a binary target, a path_event or a signal stated binary, or state "
            "functional: mean"
        )
    if "probability" in CALIBRATION_PENDING:
        return (
            "forecast the mean of a target that is not binary: a binary target's one "
            "functional is a probability, which this version refuses until it ships "
            "forecast_calibration"
        )
    return "state functional: probability"


def resolve(spec: ForecastSpec) -> Target:
    """The `forecast:` block's target, checked against the catalogue, with its support."""
    from kanso.schemas.duration import parse_duration, render_duration

    items = catalogue()
    item = items.get(spec.target.quantity)
    if item is None:
        raise ValidationError(
            f"forecast.target.quantity: {spec.target.quantity!r} is not a quantity this "
            "version computes",
            remedy=f"name one of {', '.join(items)}",
        )
    params = _params(item, spec.target.params, spec.panel.grid, spec.panel.signals)
    support = _support(item, params)
    if not admitted(spec.kind, support):
        raise ValidationError(
            f"forecast.functional: no loss scores a {spec.kind} of a {support} target",
            remedy=_unscored(support),
        )
    return Target(
        instrument=spec.target.instrument,
        quantity=item.id,
        params=params,
        support=support,
        functional=spec.kind,
        tau=spec.tau,
        horizons=tuple(spec.horizons),
        before_close=render_duration(
            parse_duration(spec.decision.before_close, "forecast.decision.before_close")
        ),
        impl=item.impl,
    )


def digest(target: Target) -> str:
    """The sha256 of the canonical target: instrument, quantity, parameters, functional and
    horizons, and the decision lead where an outcome reads the decision instant, keys sorted
    and nothing else in it."""
    canonical: dict[str, object] = {
        "instrument": target.instrument,
        "quantity": target.quantity,
        "params": dict(sorted(target.params.items())),
        "functional": target.functional if target.tau is None else {"quantile": target.tau},
        "horizons": list(target.horizons),
    }
    if _reads_decision(target):
        canonical["decision"] = {"before_close": target.before_close}
    text = json.dumps(canonical, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(text.encode("utf-8")).hexdigest()


def check_outcomes(
    target: Target,
    loss: str,
    outcomes: Outcomes,
    days: Sequence[date],
    scored: NDArray[np.bool_],
) -> None:
    """Refuse a window whose scored outcomes hold a value `loss` cannot score.

    `days` are the sessions' dates and `scored` marks the origins the window scores. An
    outcome that is not defined is not judged here: whether an origin is scored is the
    window's own rule. The remedy names the objectives that score every observed outcome,
    each `skill_<loss>` after the loss that scores it.
    """
    rule = LOSSES[loss]
    y = outcomes.y
    observed = scored[:, None] & ~np.isnan(y)
    refused = observed & ~rule.scores(y)
    if not refused.any():
        return
    origin, column = (int(index) for index in np.argwhere(refused)[0])
    h = target.horizons[column]
    others = [
        other
        for other in admitted(target.functional, target.support)
        if other != loss and LOSSES[other].scores(y[observed]).all()
    ]
    raise PreconditionError(
        f"{target.quantity} is {y[origin, column]:g} at origin {days[origin]}, h = {h}, read "
        f"through the session of {days[origin + h]}; {loss} scores only {rule.outcomes}",
        remedy=f"set objective.id to {' or '.join(f'skill_{other}' for other in others)}"
        if others
        else None,
    )


def _params(
    item: QuantityItem,
    given: Mapping[str, ParamValue],
    grid: str,
    signals: Sequence[str],
    where: str = "forecast.target.params",
) -> dict[str, ParamValue]:
    """Every parameter `item` declares, from `given` or its default, typed and checked; a grid
    against the panel's `grid` and a signal against the panel's `signals`."""
    unknown = sorted(set(given) - set(item.params))
    if unknown:
        raise ValidationError(
            f"{where}: {', '.join(unknown)} is not a parameter of {item.id}",
            remedy=f"state only {', '.join(item.params)}" if item.params else "state none",
        )
    resolved: dict[str, ParamValue] = {}
    block = where
    for name, kind in item.params.items():
        where = f"{block}.{name}"
        if name in given:
            value = given[name]
        elif name in item.defaults:
            value = item.defaults[name]
        else:
            choices = item.choices.get(name)
            raise ValidationError(
                f"{where}: {item.id} reads it, and it has no default",
                remedy=f"state {name} under {block}"
                + (f", one of {', '.join(map(str, choices))}" if choices else ""),
            )
        resolved[name] = _param(item, where, kind, value, grid, signals)
    return resolved


def _param(
    item: QuantityItem,
    where: str,
    kind: str,
    value: ParamValue,
    grid: str,
    signals: Sequence[str],
) -> ParamValue:
    """One parameter, typed and checked; a duration in its shortest spelling."""
    from kanso.schemas.duration import is_duration, parse_duration, render_duration

    name = where.rsplit(".", 1)[1]
    typed: ParamValue
    whole = isinstance(value, int) and not isinstance(value, bool)
    if (kind == "bool" and isinstance(value, bool)) or (kind == "int" and whole):
        typed = value
    elif kind == "float" and isinstance(value, int | float) and not isinstance(value, bool):
        typed = float(value)
    elif kind == "duration" and isinstance(value, str) and is_duration(value):
        typed = render_duration(parse_duration(value, where), where)
    elif kind in ("str", "signal") and isinstance(value, str):
        typed = value
    else:
        raise ValidationError(f"{where}: {value!r} is not a {kind}")
    choices = item.choices.get(name)
    if choices is not None and typed not in choices:
        raise ValidationError(
            f"{where}: {typed!r} is not one of {', '.join(map(str, choices))}",
            remedy=f"state one of {', '.join(map(str, choices))}",
        )
    if name in item.ranges:
        low, high = (_magnitude(end) for end in item.ranges[name])
        if not low <= _magnitude(typed) <= high:
            raise ValidationError(
                f"{where}: {typed} is outside the {item.id} range "
                f"[{item.ranges[name][0]}, {item.ranges[name][1]}]",
                remedy=f"choose a value inside the range of "
                f"kanso/forecast/library/quantities/{item.id}.yaml",
            )
    if kind == "duration":
        slot = parse_duration(grid, "forecast.panel.grid").total_seconds()
        if _magnitude(typed) % slot:
            raise ValidationError(
                f"{where}: {typed} is not a whole number of the panel's {grid} slots",
                remedy="state a grid that is a whole multiple of forecast.panel.grid",
            )
    if kind == "signal" and typed not in signals:
        raise ValidationError(
            f"{where}: {typed} is not a signal the panel declares",
            remedy=f"declare {typed} under forecast.panel.signals",
        )
    return typed


def _magnitude(value: ParamValue | float) -> float:
    """A number as it is, and a duration in seconds."""
    if isinstance(value, str):
        from kanso.schemas.duration import parse_duration

        return parse_duration(value).total_seconds()
    return float(value)


def _support(item: QuantityItem, params: Mapping[str, ParamValue]) -> Support:
    """The support a target's parameters give it, which must be among those its entry declares."""
    if item.id == "signal":
        support: Support = params["support"]  # type: ignore[assignment]
    elif item.id == "gap":
        support = "real" if params["power"] == 1 else "nonnegative"
    else:
        support = item.support[0]
    if support not in item.support:
        raise ValidationError(
            f"kanso/forecast/library/quantities/{item.id}.yaml: these params give a {support} "
            f"target, and the entry declares only {', '.join(item.support)}"
        )
    return support


def _reads_decision(target: Target) -> bool:
    """Whether the target's outcomes read its decision instant — a price at it, or a signal as
    of it — so that two leads ask two questions of it."""
    return target.quantity == "signal" or target.params.get("from") == "decision_price"
