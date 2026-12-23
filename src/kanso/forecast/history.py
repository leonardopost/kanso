"""What a forecaster reads: `History`, the rows its child has been sent, and nothing else.

A forecaster's `forecast(history, state, config)` is called at every origin `t`, warmup
included, once the row of `t` has been taken (`kanso.forecast.wire.Row`). `History` is a
read-only set of zero-copy views over buffers that only grow: every array it hands out is a view
of what the rows sent, marked unwritable, and holds what had been sent when it is read. A view is
the forecaster's for the call it was handed out in: the next row fills the rest of today's
session into the buffer a view of `bars` reads, and a buffer that grows is copied to a larger
one that an earlier view does not see, so a forecaster that keeps an array across calls keeps a
copy of it (`numpy.array(view)`), in `state`. Both happen at the same rows on every run, so the
answers are the same on every run. Nothing in it was not in a row, so nothing in it is later
than `τ_t`.

* `horizons`, `origin`, `day`, `decision_ns`, `days` — the declared horizons; this origin's
  index, date and decision instant in nanoseconds; every session's date up to today.
* `decisions`, `closes` — every session's decision instant and scheduled close up to today.
* `schedule()` — the next `max(horizons)` sessions (`Session`) on the calendar as published in
  advance: the date, the scheduled open and close, early closes among them, and the calendar
  days since the session before it, from the calendar the parent read and never from data. A
  session the exchanges later close, or close early, by an order of their own is named here as
  the published calendar had it, so the session horizon `h` is scored on can fall later than
  the `h`-th one named, and close earlier.
* `bars(inst)` — sessions up to today × slots × (open, high, low, close, volume), in the panel's
  share basis; today's slots after `τ_t` are NaN, because they have not been sent.
* `today(inst)`, `session(inst, k)` — today's slots to the decision; the `k`-th complete session
  before today, `k ≥ 1`.
* `extended(inst)` — `(stamps, ohlcv)` of the bars an instrument of the panel's `extended`
  printed outside the regular sessions, stamped by `τ_t`: the evenings, the nights, and the
  mornings to today's open.
* `daily(inst)` — `(stamps, ohlcv)` of a daily instrument's bars stamped by `τ_t`.
* `basis(inst)` — the factor that restates a panel price of the instrument into its shares at
  `τ_t`.
* `signal(name, field)` — the field's value as of each session's decision instant.
* `known(h)` — `(origins, y)`: every outcome of horizon `h` known by `τ_t`, in origin order, as
  the package's target arithmetic computed it.
* `quantity(id, params, h)` — `(origins, values, partial)` of any catalogue quantity on the
  target instrument at horizon `h`, computed here by `kanso.forecast.targets.measure` over the
  bars sent so far: the outcomes known by `τ_t` and today's partial proxy, or `None`.
* `scale()` — `σ̂` at every session up to today.
* `own(h)` — this card's own answers at horizon `h` at the origins `known(h)` returns, as the
  float32 values the child wrote.
* `naive(id, h)`, `naives()` — a naive member's forecasts at every origin up to and including
  `t`; the members the hypothesis admits.
* `partial()` — today's partial proxy of the target, or `None`.
* `seed` — the card's seed, for `numpy.random.default_rng(history.seed)`.

It holds numpy arrays, dates, numbers and strings, and no stream, module or callable of the
child's: a forecaster reaches nothing through it but what the rows sent. Every name above is
read-only — a property, or a method — so a forecaster that assigns one fails there, and nothing
of the child's own reading of the stream sits where a forecaster can move it.

**Numpy only at import**: numpy, the standard library and `kanso.forecast.targets`, through
`kanso.forecast.wire`; a quantity asked for reads the catalogue when it is asked.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Final

import numpy as np
from numpy.typing import DTypeLike, NDArray

from kanso.forecast import targets
from kanso.forecast.targets import NO_STAMP, Bars, Extended, Signal
from kanso.forecast.wire import ANSWER, FIELDS, Header, Row

Array = NDArray[np.float64]
Ints = NDArray[np.int64]

INITIAL: Final = 64
"""How many sessions a buffer holds before it first grows; it doubles each time after."""


@dataclass(frozen=True)
class Session:
    """One of the next sessions on the calendar as published in advance: its date, scheduled open
    and close in nanoseconds, and the calendar days since the session before it."""

    day: date
    open: int
    close: int
    days: int


class _Buffer:
    """Rows of one shape that only grow, copied to a buffer twice as large when full."""

    def __init__(self, shape: tuple[int, ...], dtype: DTypeLike, fill: float) -> None:
        self.data: NDArray[Any] = np.full((INITIAL, *shape), fill, dtype=dtype)
        self.fill = fill
        self.size = 0

    def grow(self, size: int) -> None:
        """Hold `size` rows, the new ones filled, copying to a larger buffer if needed."""
        if size > len(self.data):
            shape = (max(size, 2 * len(self.data)), *self.data.shape[1:])
            larger = np.full(shape, self.fill, dtype=self.data.dtype)
            larger[: self.size] = self.data[: self.size]
            self.data = larger
        self.size = size

    def append(self, values: object) -> None:
        self.grow(self.size + 1)
        self.data[self.size - 1] = values

    def extend(self, values: NDArray[Any]) -> None:
        start = self.size
        self.grow(start + len(values))
        self.data[start : self.size] = values

    def view(self) -> NDArray[Any]:
        """The rows held, unwritable."""
        held = self.data[: self.size].view()
        held.flags.writeable = False
        return held


class History:
    """The rows a forecaster's child has been sent, as the forecaster reads them."""

    def __init__(self, header: Header) -> None:
        self._origin = -1
        self._day = header.first
        self._decision_ns = 0
        self._header = header
        self._days: list[date] = []
        self._times = _Buffer((3,), np.int64, 0)
        width = header.width
        self._ohlcv = {
            name: _Buffer((width, FIELDS), np.float64, np.nan) for name in header.instruments
        }
        self._stamps = {name: _Buffer((width,), np.int64, NO_STAMP) for name in header.instruments}
        self._sent = 0
        self._extended, self._daily = (
            {
                name: (_Buffer((), np.int64, NO_STAMP), _Buffer((FIELDS,), np.float64, np.nan))
                for name in names
            }
            for names in (header.extended, header.daily)
        )
        self._basis: dict[str, float] = {}
        signals = len(header.signals)
        self._signal_values = _Buffer((signals,), np.float64, np.nan)
        self._signal_stamps = _Buffer((signals,), np.int64, NO_STAMP)
        self._known = [
            (_Buffer((), np.int64, 0), _Buffer((), np.float64, np.nan)) for _ in header.horizons
        ]
        self._naives = _Buffer((len(header.naives), len(header.horizons)), np.float64, np.nan)
        self._scale = _Buffer((), np.float64, np.nan)
        self._own = _Buffer((len(header.horizons),), np.float32, np.nan)
        self._partial = math.nan
        self._schedule: tuple[Session, ...] = ()

    @property
    def horizons(self) -> tuple[int, ...]:
        """The declared horizons, in sessions, in order."""
        return self._header.horizons

    @property
    def seed(self) -> int:
        """The card's seed."""
        return self._header.seed

    @property
    def origin(self) -> int:
        """This origin's index, from 0."""
        return self._origin

    @property
    def day(self) -> date:
        """This origin's session date."""
        return self._day

    @property
    def decision_ns(self) -> int:
        """This origin's decision instant, in nanoseconds."""
        return self._decision_ns

    @property
    def days(self) -> tuple[date, ...]:
        """Every session's date up to today."""
        return tuple(self._days)

    @property
    def decisions(self) -> Ints:
        """Every session's decision instant up to today, in nanoseconds."""
        return self._times.view()[:, 2]

    @property
    def closes(self) -> Ints:
        """Every session's scheduled close up to today, in nanoseconds."""
        return self._times.view()[:, 1]

    def schedule(self) -> tuple[Session, ...]:
        """The next `max(horizons)` sessions after today on the calendar as published in
        advance."""
        return self._schedule

    def bars(self, inst: str) -> Array:
        """Sessions up to today × slots × fields; today's slots after `τ_t` NaN."""
        return self._ohlcv[self._instrument(inst)].view()

    def today(self, inst: str) -> Array:
        """Today's slots up to the decision instant × fields."""
        return self.bars(inst)[self.origin, : self._sent]

    def session(self, inst: str, k: int) -> Array:
        """The `k`-th complete session before today, `k ≥ 1`: slots × fields."""
        if not 1 <= k <= self.origin:
            raise ValueError(
                f"session {k}: {self.origin} complete sessions lie before today; k counts back "
                "from 1"
            )
        session: Array = self.bars(inst)[self.origin - k]
        return session

    def extended(self, inst: str) -> tuple[Ints, Array]:
        """`(stamps, ohlcv)` of the bars `inst` printed outside the sessions, stamped by `τ_t`."""
        if inst not in self._extended:
            raise KeyError(
                f"{inst} is no instrument of the panel's extended: {list(self._extended)}"
            )
        stamps, ohlcv = self._extended[inst]
        return stamps.view(), ohlcv.view()

    def daily(self, inst: str) -> tuple[Ints, Array]:
        """`(stamps, ohlcv)` of a daily instrument's bars stamped by `τ_t`."""
        if inst not in self._daily:
            raise KeyError(f"{inst} is no daily instrument of the panel: {list(self._daily)}")
        stamps, ohlcv = self._daily[inst]
        return stamps.view(), ohlcv.view()

    def basis(self, inst: str) -> float:
        """The factor that restates a panel price of `inst` into its shares at `τ_t`."""
        if inst not in self._basis:
            raise KeyError(f"{inst} is no instrument of the panel: {list(self._basis)}")
        return self._basis[inst]

    def signal(self, name: str, field: str) -> Array:
        """The field's value as of each session's decision instant up to today."""
        key = (name, field)
        if key not in self._header.signals:
            raise KeyError(f"{name}.{field} is no signal of the panel: {self._header.signals}")
        return self._signal_values.view()[:, self._header.signals.index(key)]

    def known(self, h: int) -> tuple[Ints, Array]:
        """`(origins, y)`: every outcome of horizon `h` known by `τ_t`, in origin order."""
        origins, values = self._known[self._column(h)]
        return origins.view(), values.view()

    def quantity(
        self, id: str, params: Mapping[str, bool | int | float | str], h: int = 1
    ) -> tuple[Ints, Array, float | None]:
        """`(origins, values, partial)` of a catalogue quantity on the target instrument at
        horizon `h`: the outcomes known by `τ_t` over the bars sent, and today's partial."""
        times = self._times.view()
        target = self._header.target
        extended = None
        if target in self._extended:
            printed, ohlcv = self.extended(target)
            extended = Extended(ohlcv, printed, times[:, 0] + self._header.evening)
        bars = Bars(
            opens=times[:, 0],
            closes=times[:, 1],
            decisions=times[:, 2],
            slot=self._header.slot,
            ohlcv=self._ohlcv[target].view(),
            stamps=self._stamps[target].view(),
            through=self.decision_ns,
            extended=extended,
        )
        values, stamps = self._signal_values.view(), self._signal_stamps.view()
        signals = {
            key: Signal(values[:, index], stamps[:, index])
            for index, key in enumerate(self._header.signals)
        }
        outcomes = targets.measure(id, params, (h,), bars, signals, grid=self._header.grid)
        known = np.flatnonzero(np.isfinite(outcomes.y[:, 0]))
        partial = None if outcomes.partial is None else outcomes.partial[self.origin]
        return known, outcomes.y[known, 0], _optional(partial)

    def scale(self) -> Array:
        """`σ̂` at every session up to today; NaN where it is not defined."""
        return self._scale.view()

    def own(self, h: int) -> NDArray[np.float32]:
        """This card's own answers at horizon `h` at the origins `known(h)` returns."""
        origins, _ = self.known(h)
        answers: NDArray[np.float32] = self._own.view()[origins, self._column(h)]
        return answers

    def naive(self, id: str, h: int) -> Array:
        """A naive member's forecasts at horizon `h` at every origin up to today's."""
        if id not in self._header.naives:
            raise KeyError(f"{id} is no naive member the hypothesis admits: {self._header.naives}")
        member = self._header.naives.index(id)
        return self._naives.view()[:, member, self._column(h)]

    def naives(self) -> tuple[str, ...]:
        """The naive members the hypothesis admits."""
        return self._header.naives

    def partial(self) -> float | None:
        """Today's partial proxy of the target, or `None`."""
        return _optional(self._partial)

    def _instrument(self, inst: str) -> str:
        if inst not in self._ohlcv:
            raise KeyError(f"{inst} is no instrument of the panel: {list(self._ohlcv)}")
        return inst

    def _column(self, h: int) -> int:
        if h not in self.horizons:
            raise KeyError(f"h = {h} is no declared horizon: {self.horizons}")
        return self.horizons.index(h)

    def _take(self, row: Row) -> None:
        """Take origin `t`'s row, which the child has checked, and move to it."""
        t = self._origin + 1
        self._origin, self._day, self._decision_ns = t, row.day, row.decision
        self._days.append(row.day)
        self._times.append((row.open, row.close, row.decision))
        for name in self._header.instruments:
            ohlcv, stamps = self._ohlcv[name], self._stamps[name]
            ohlcv.grow(t + 1)
            stamps.grow(t + 1)
            for session, slots in ((t - 1, row.tail[name]), (t, row.today[name])):
                end = slots.first + len(slots.stamps)
                if session >= 0:
                    ohlcv.data[session, slots.first : end] = slots.ohlcv
                    stamps.data[session, slots.first : end] = slots.stamps
        self._sent = len(row.today[self._header.target].stamps)
        for sent, kept in ((row.extended, self._extended), (row.daily, self._daily)):
            for name, prints in sent.items():
                stamps_held, ohlcv_held = kept[name]
                stamps_held.extend(prints.stamps)
                ohlcv_held.extend(prints.ohlcv)
        self._basis = dict(row.basis)
        self._signal_values.append(row.signal_values)
        self._signal_stamps.append(row.signal_stamps)
        known = row.known
        for column, (origins, values) in enumerate(self._known):
            picked = known.columns == column
            if not picked.any():
                continue
            last = origins.data[origins.size - 1] if origins.size else -1
            origins.extend(known.origins[picked])
            values.extend(known.values[picked])
            if known.origins[picked].min() <= last:
                order = np.argsort(origins.data[: origins.size], kind="stable")
                origins.data[: origins.size] = origins.data[order]
                values.data[: values.size] = values.data[order]
        self._naives.append(row.naives)
        self._scale.append(row.scale)
        self._own.append(np.nan)
        self._partial = row.partial
        previous = row.day
        sessions = []
        for ordinal, opens, closes in row.schedule.tolist():
            day = date.fromordinal(ordinal)
            sessions.append(Session(day, opens, closes, (day - previous).days))
            previous = day
        self._schedule = tuple(sessions)

    def _answered(self, values: NDArray[np.float32]) -> None:
        """Keep the answer the child wrote at this origin, as it wrote it."""
        self._own.data[self.origin] = values.astype(ANSWER)


def _optional(value: float | None) -> float | None:
    """A number, or `None` where it is NaN."""
    return None if value is None or math.isnan(value) else float(value)
