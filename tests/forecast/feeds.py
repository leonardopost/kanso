"""A card's stream cut from a real decision panel, and the child driven over it: what the child
and `History` read in a test, without the runner that writes it in a card.

The panel is `tests.forecast.test_panel`'s Thanksgiving week: AAA and BBB on 30-minute slots
decided half an hour before each close, AAA's bars outside the sessions, BBB's daily bars, and a
tape signal printed at 08:00 on every session. Its target is AAA's realised variance at horizons 1
and 2.
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from kanso.data.closures import US_EQUITY
from kanso.forecast import targets
from kanso.forecast.panel import Panel
from kanso.forecast.targets import Bars, Signal, Target
from kanso.forecast.wire import Header, Row, frame, rows
from tests.forecast.panels import DAY, panel
from tests.forecast.test_panel import SESSIONS, daily_bar, made, ny, outside_bars, spec, store, week
from tests.screen.conftest import TAPE_ID, tape

FORECAST = spec(
    instruments=["AAA.XNAS", "BBB.XNAS"],
    extended=["AAA.XNAS"],
    daily=["BBB.XNAS"],
    signals=[TAPE_ID],
)
TARGET = "AAA.XNAS"
NAIVES = ("level", "ramp")

CONSTANT = "def forecast(history, state, config):\n    return [1.5, 2.5]\n"
"""A forecaster that answers the same at every origin."""


@dataclass(frozen=True)
class Hand:
    """A panel built by hand, as `rows` reads one: one instrument, no daily bar, no signal."""

    days: tuple[date, ...]
    bars: Mapping[str, Bars]
    daily: Mapping[str, Any]
    signals: Mapping[tuple[str, str], Signal]


HAND_TARGET = Target(
    instrument="X",
    quantity="realised_variance",
    params={"grid": "5m", "gap": False, "span": "day"},
    support="positive",
    functional="mean",
    tau=None,
    horizons=(1, 2),
    before_close="10m",
    impl="kanso.forecast.targets.realised_variance",
)


def hand(sessions: int = 4, **options: Any) -> tuple[Header, list[Row]]:
    """A card over `sessions` daily sessions of six five-minute slots, decided two slots before
    each close, of one instrument `X` and its realised variance: no catalog, no calendar."""
    bars = panel(
        [
            [(10.0 + s + k / 10, 11.0 + s, 9.0 + s, 10.0 + s + k / 10) for k in range(6)]
            for s in range(sessions)
        ]
    )
    first = date(1970, 1, 1) + timedelta(days=int(bars.opens[0] // DAY))
    days = tuple(first + timedelta(days=s) for s in range(sessions))
    head = Header(
        first=days[0],
        last=days[-1],
        start=int(bars.opens[0]) - int(bars.opens[0]) % DAY,
        end=int(bars.closes[-1]) + DAY,
        horizons=(1, 2),
        slot=bars.slot,
        width=bars.ohlcv.shape[1],
        grid="5m",
        target="X",
        instruments=("X",),
        extended=(),
        evening=0,
        daily=(),
        signals=(),
        naives=("flat",),
        seed=options.pop("seed", 3),
        config=options.pop("config", {}),
    )
    assert not options, options
    schedule = np.array(
        [
            [
                (
                    (first + timedelta(days=s + k)).toordinal(),
                    bars.opens[0] + DAY * (s + k),
                    bars.closes[0] + DAY * (s + k),
                )
                for k in (1, 2)
            ]
            for s in range(sessions)
        ],
        dtype=np.int64,
    )
    outcomes = targets.compute(HAND_TARGET, bars)
    cut = rows(
        head,
        Hand(days, {"X": bars}, {}, {}),
        outcomes,
        np.full((sessions, 1, 2), 0.5),
        targets.scale(bars),
        {"X": np.ones(sessions)},
        schedule,
    )
    return head, list(cut)


def decision_panel(root: Path, tape_cls: type) -> Panel:
    """The week's panel, read from a catalog written under `root`."""
    levels = [(ny(day, "08:00"), float(n), n) for n, day in enumerate(SESSIONS)]
    dailies = [daily_bar("BBB", day, 5_000 + 10 * n) for n, day in enumerate(SESSIONS)]
    evenings = [each for day in SESSIONS for each in outside_bars("AAA", day)]
    points = [*week(), *week("BBB"), *evenings, *dailies, *tape(tape_cls, TARGET, levels)]
    return made(store(root, points), FORECAST)


def calendar(day: date) -> tuple[int, int, int]:
    """A session as a schedule names it: its ordinal, scheduled open and scheduled close."""
    closing = US_EQUITY.close_at(day)
    assert closing is not None
    return day.toordinal(), ny(day, "09:30"), int(closing.timestamp()) * 10**9


def header(panel: Panel, *, seed: int = 7, config: dict[str, Any] | None = None) -> Header:
    bars = panel.bars[TARGET]
    return Header(
        first=panel.days[0],
        last=panel.days[-1],
        start=panel.span[0],
        end=panel.span[1],
        horizons=(1, 2),
        slot=bars.slot,
        width=bars.ohlcv.shape[1],
        grid="30m",
        target=TARGET,
        instruments=tuple(panel.bars),
        extended=tuple(name for name, held in panel.bars.items() if held.extended is not None),
        evening=0 if bars.extended is None else ny(SESSIONS[0], "20:00") - ny(SESSIONS[0], "09:30"),
        daily=tuple(panel.daily),
        signals=tuple(sorted(panel.signals)),
        naives=NAIVES,
        seed=seed,
        config=config or {},
    )


def card(panel: Panel, **options: Any) -> tuple[Header, list[Row]]:
    """The header and every origin's row a card over the whole panel sends."""
    head = header(panel, **options)
    bars = panel.bars[TARGET]
    sessions = len(panel.days)
    outcomes = targets.compute(targets.resolve(FORECAST), bars, panel.signals)
    naives = np.stack(
        [np.full((sessions, 2), 0.25), np.arange(sessions * 2, dtype=np.float64).reshape(-1, 2)],
        axis=1,
    )
    basis = {name: np.linspace(1.0, 2.0, sessions) for name in (*panel.bars, *panel.daily)}
    cut = rows(head, panel, outcomes, naives, targets.scale(bars), basis, panel.schedule)
    return head, list(cut)


def stream(head: Header, source: str, sent: Sequence[Row]) -> bytes:
    """The bytes a parent writes to the child: the header, the file, then the rows."""
    body = b"".join(frame(row.encode(head)) for row in sent)
    return frame(head.encode()) + frame(source.encode()) + body


def child(*, parent: int | None = None) -> tuple[subprocess.Popen[bytes], int]:
    """A started child and the descriptor its answers are read from; its parent is this
    process unless `parent` names another."""
    from kanso.forecast.child import BOOTSTRAP

    read, write = os.pipe()
    started = subprocess.Popen(
        [sys.executable, "-c", BOOTSTRAP, str(write), str(parent or os.getpid())],
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
        pass_fds=(write,),
    )
    os.close(write)
    return started, read


def run(data: bytes) -> tuple[int, bytes, str]:
    """The child run over a whole stream: its exit code, every answer byte and its stderr."""
    started, read = child()
    _, errors = started.communicate(data, timeout=120)
    with os.fdopen(read, "rb") as answers:
        written = answers.read()
    return started.returncode, written, errors.decode()
