"""The forecast runner: a card answered in lock-step by a child that holds no catalog, what it
refuses before the child starts, what a crash leaves, and the plateau's re-run through it.

The panels are built by hand, one session a calendar day of six five-minute slots decided ten
minutes before each close, as `tests.forecast.test_reference` builds them, on a walk whose
volatility alternates — two percent a slot on the even sessions, half a percent on the odd —
so a forecaster that knows the alternation has skill against the naive library. The target's
daily bar is published a minute after each close and a signal prints a minute after each open,
so a row carries every kind of point. Each panel holds the `HISTORY` sessions before its window
the library needs. A card runs a real child: nothing here fakes the process boundary.
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import sys
import textwrap
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from kanso.criteria import skill
from kanso.criteria.context import ForecastReading, MovedRunError
from kanso.criteria.gates.param_plateau import gate as param_plateau
from kanso.criteria.gates.param_plateau import research as research_plateau
from kanso.errors import PreconditionError
from kanso.forecast import naive, reference, runner, targets, wire
from kanso.forecast.panel import Daily, Panel
from kanso.forecast.reference import Reference
from kanso.forecast.targets import NO_STAMP, Bars, Signal
from kanso.nautilus import backtest
from kanso.schemas import Hypothesis
from kanso.schemas.forecast import ForecastSpec
from tests.criteria.builders import context
from tests.criteria.forecasts import make_forecast_hyp
from tests.forecast.panels import MINUTE, panel
from tests.forecast.test_naive import around
from tests.forecast.test_reference import HISTORY, RV, made

TARGET = RV.target.instrument
SIGNAL = ("kanso_tape", "level")
SESSIONS = HISTORY + 20
"""A research panel: the library's history and a window of twenty sessions."""
GAP = 40
"""Sessions between the research window's end and the certification window's start, past the
embargo a horizon of a week sets."""
CERTIFIED = 20
OBJECTIVE = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}
SNAPSHOT = "snapshot-1"

CONSTANT = "def forecast(history, state, config):\n    return [1.5, 2.5]\n"
"""A forecaster that answers the same at every origin."""

ORACLE = textwrap.dedent(
    """
    from dataclasses import dataclass


    @dataclass(frozen=True)
    class Config:
        low: float = 0.005
        high: float = 0.02
        span: int = 20


    def forecast(history, state, config):
        if config.span > 21:
            raise ValueError(f"span {config.span} is past 21")
        t = history.origin
        return [
            6 * (config.high if (t + h) % 2 == 0 else config.low) ** 2 for h in history.horizons
        ]
    """
)
"""A forecaster that knows the walk's alternation, and refuses a `span` past 21."""


def walk(sessions: int, seed: int = 3) -> Bars:
    """Six five-minute slots a session on a random walk, two percent a slot on the even
    sessions and half a percent on the odd."""
    rng = np.random.default_rng(seed)
    price = 100.0
    rows: list[Any] = []
    for s in range(sessions):
        row = []
        for _ in range(6):
            start = price
            price *= math.exp(rng.normal(0.0, 0.02 if s % 2 == 0 else 0.005))
            row.append((start, max(start, price), min(start, price), price))
        rows.append(row)
    return panel(rows, lengths=[6] * sessions)


def panel_of(bars: Bars, sha: str = "5" * 64) -> Panel:
    """A panel of `bars` whose window runs from session `HISTORY` to the last, with the
    target's daily bars, each published a minute after its close, and a signal printed a
    minute after each open."""
    count = bars.sessions
    stamps = (bars.closes + MINUTE).astype(np.int64)
    daily = Daily(
        ohlcv=np.column_stack(
            [
                bars.ohlcv[:, 0, 0],
                np.nanmax(bars.ohlcv[:, :, 1], axis=1),
                np.nanmin(bars.ohlcv[:, :, 2], axis=1),
                bars.ohlcv[:, -1, 3],
                np.nansum(bars.ohlcv[:, :, 4], axis=1),
            ]
        ),
        stamps=stamps,
        seen=np.searchsorted(stamps, bars.decisions, side="right").astype(np.int64),
    )
    printed = Signal(np.arange(count, dtype=np.float64), (bars.opens + MINUTE).astype(np.int64))
    return replace(made(bars, HISTORY), daily={TARGET: daily}, signals={SIGNAL: printed}, sha=sha)


def range_of_all_hours() -> ForecastSpec:
    """The forecast of the target's range over whole trade dates."""
    stated = RV.model_dump(mode="json")
    stated["target"] |= {"quantity": "range", "params": {"hours": "all"}}
    stated["panel"]["extended"] = [TARGET]
    return ForecastSpec.model_validate(stated)


def hypothesis(research: tuple[date, date], certification: tuple[date, date]) -> Hypothesis:
    """The forecast hypothesis of `RV` over these windows, scored on its skill under QLIKE."""
    return make_forecast_hyp(
        universe=[TARGET],
        windows={
            "research": {"start": str(research[0]), "end": str(research[1])},
            "certification": {"start": str(certification[0]), "end": str(certification[1])},
            "forward": {"start": str(certification[1] + timedelta(days=7))},
        },
        warmup={"sessions": HISTORY},
        forecast=RV.model_dump(mode="json"),
        objective=OBJECTIVE,
    )


@dataclass(frozen=True)
class Card:
    """A research card's inputs, and the certification panel and reference beside them."""

    hyp: Hypothesis
    panel: Panel
    reference: Reference
    longer: Panel
    certified: Reference


@pytest.fixture(scope="module")
def card() -> Card:
    long = walk(SESSIONS + GAP + CERTIFIED)
    longer = panel_of(long, sha="6" * 64)
    days = longer.days
    research = (days[HISTORY], days[SESSIONS - 1])
    certification = (days[SESSIONS + GAP], days[-1])
    shorter = panel_of(walk(SESSIONS))
    assert shorter.days == days[:SESSIONS]
    return Card(
        hyp=hypothesis(research, certification),
        panel=shorter,
        reference=reference.build(shorter, RV, loss="qlike", folds=3),
        longer=longer,
        certified=reference.build(longer, RV, loss="qlike", folds=3, window=certification),
    )


def request(card: Card, source: str, **overrides: Any) -> runner.ForecastRequest:
    fields: dict[str, Any] = {
        "hyp": card.hyp,
        "window": runner.research(card.hyp),
        "source": source.encode(),
        "panel": card.panel,
        "reference": card.reference,
        "snapshot_id": SNAPSHOT,
    }
    return runner.ForecastRequest(**{**fields, **overrides})


def at(origin: int, then: str, otherwise: str = "[1.0, 1.0]") -> str:
    """A forecaster that does `then` at `origin` and answers `otherwise` everywhere else."""
    return textwrap.dedent(
        f"""
        import math
        import os
        import sys


        def forecast(history, state, config):
            if history.origin == {origin}:
                {then}
            return {otherwise}
        """
    )


def first_scored(card: Card) -> int:
    return int(np.flatnonzero(card.reference.scored)[0])


# --- a card -----------------------------------------------------------------------------


def test_a_card_answers_every_origin_of_the_research_panel_and_scores_against_its_reference(
    card: Card,
) -> None:
    result = runner.card(request(card, ORACLE))

    run = result.run
    assert not result.crashed and result.reason is None
    assert run.window == runner.research(card.hyp) == card.reference.window
    assert run.origins_ns == tuple(card.reference.decisions.tolist())
    assert run.scored == tuple(card.reference.scored.tolist())
    assert run.reference_sha == card.reference.sha
    t = np.arange(SESSIONS)[:, None] + np.array([1, 2])[None, :]
    assert (
        run.forecasts.tobytes()
        == (6 * np.where(t % 2 == 0, 0.02, 0.005) ** 2).astype(np.float32).tobytes()
    )
    assert skill.score(run, card.reference).skill > 0.5
    assert result.wall_s > 0 and result.peak_mem_gb > 0


def test_no_row_holds_a_point_past_the_decision_of_an_origin_the_child_has_not_answered(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A spy on the feed: every record the watch pulls, with how many answers had been read
    when it was pulled. Row `t` is pulled once answers `0 … t − 1` are read and before answer
    `t` is, and every point in it was public by `τ_t`: so no point past `τ_t` is written before
    the child answered at `t`."""
    pulled: list[tuple[bytes, int]] = []
    readers: list[Any] = []

    class Counted(runner._Answers):
        def __init__(self, *args: Any) -> None:
            super().__init__(*args)
            readers.append(self)

    class Spied(backtest._Feed):
        def __init__(self, pipe: Any, payload: Any) -> None:
            def watched() -> Any:
                for record in payload:
                    if record:
                        pulled.append((record, readers[0].count))
                    yield record

            super().__init__(pipe, watched())

    monkeypatch.setattr(runner, "_Answers", Counted)
    monkeypatch.setattr(backtest, "_Feed", Spied)
    result = runner.card(request(card, CONSTANT))

    assert not result.crashed
    header = wire.Header.decode(pulled[0][0][wire.LENGTH.size :])
    assert pulled[1][0][wire.LENGTH.size :] == CONSTANT.encode()
    rows = [(wire.Row.decode(each[wire.LENGTH.size :], header), read) for each, read in pulled[2:]]
    assert len(rows) == SESSIONS
    decisions = card.reference.decisions
    for t, (row, read) in enumerate(rows):
        assert read == t, "row t is written once answer t − 1 is read, and before answer t"
        assert row.decision == decisions[t]
        assert latest(row) <= decisions[read]
    # Not vacuously: the rows carried the daily bars, the signal and the outcomes.
    assert sum(len(row.daily[TARGET].stamps) for row, _ in rows) == SESSIONS - 1
    assert sum(len(row.known.stamps) for row, _ in rows) > 2 * (SESSIONS - 3)
    assert all(row.signal_stamps[0] != NO_STAMP for row, _ in rows)


def test_a_card_of_whole_trade_dates_hands_the_bars_outside_the_sessions_as_they_printed(
    card: Card,
) -> None:
    """The forecaster answers how many bars outside the sessions it holds and what its own
    arithmetic makes of the last trade date it knows whole: both as the parent's panel cut at
    its decision instant gives them. The window's last two origins and the one whose session
    after next has not ended its trade date are unscored."""
    bars = around(card.panel.bars[TARGET])
    asked = range_of_all_hours()
    panel_ = replace(card.panel, bars={TARGET: bars})
    built = reference.build(panel_, asked, loss="qlike", folds=3)
    source = textwrap.dedent(
        """
        def forecast(history, state, config):
            stamps, ohlcv = history.extended("AAA.XNAS")
            _, ranges, partial = history.quantity("range", {"hours": "all"}, 1)
            assert stamps.max(initial=0) <= history.decision_ns and len(stamps) == len(ohlcv)
            return [1.0 + len(stamps), 1.0 + (ranges[-1] if len(ranges) else 0.0)]
        """
    )
    result = runner.card(
        request(
            card,
            source,
            hyp=card.hyp.model_copy(update={"forecast": asked}),
            panel=panel_,
            reference=built,
        )
    )

    assert not result.crashed, result.reason
    outside = bars.extended
    assert outside is not None
    counts = np.searchsorted(outside.stamps, bars.decisions, side="right")
    assert result.run.forecasts[:, 0].tolist() == (1.0 + counts).tolist()
    values = targets.day_values(targets.resolve(asked), bars)
    # At origin t the last trade date known whole is session t − 1's, from the origin that has
    # one before it to be an outcome of.
    assert result.run.forecasts[2:, 1].tolist() == (1.0 + values[1:-1]).astype(np.float32).tolist()
    assert result.run.scored == tuple(HISTORY <= t < SESSIONS - 3 for t in range(SESSIONS))
    regular = reference.build(card.panel, RV, loss="qlike", folds=3)
    assert sum(regular.scored) == sum(built.scored) + 1 and regular.sha != built.sha


def latest(row: wire.Row) -> int:
    """The latest stamp of any point a row carries."""
    stamps = [
        *(slots.stamps for slots in row.today.values()),
        *(slots.stamps for slots in row.tail.values()),
        *(prints.stamps for prints in row.daily.values()),
        *(prints.stamps for prints in row.extended.values()),
        row.signal_stamps,
        row.known.stamps,
    ]
    held = np.concatenate(stamps)
    return int(held[held != NO_STAMP].max())


SPY = textwrap.dedent(
    """
    import os
    import sys


    def forecast(history, state, config):
        flags = 0
        stamps, _ = history.daily("AAA.XNAS")
        if len(stamps) and int(stamps.max()) > history.decision_ns:
            flags |= 1
        for h in history.horizons:
            origins, _ = history.known(h)
            if len(origins) and int(origins.max()) + h > history.origin:
                flags |= 2
        if any(name.partition(".")[0] == "nautilus_trader" for name in sys.modules):
            flags |= 4
        room = os.path.realpath(os.getcwd())
        if room.startswith(WORKSPACE) or os.listdir(room):
            flags |= 8
        if any(name.startswith("KANSO_") for name in os.environ):
            flags |= 16
        held = set()
        for name in os.listdir("/dev/fd"):
            try:
                os.fstat(int(name))
            except OSError:  # the listing's own descriptor, closed once it is read
                continue
            held.add(int(name))
        if held - {0, 1, 2, int(sys.argv[1])}:
            flags |= 32
        return [1.0 + flags, 1.0 + len(stamps)]
    """
)
"""A forecaster that reports, as its first answer, a flag for each thing it should never see:
a daily bar stamped after its origin, an outcome not known by it, the engine, a working
directory inside the workspace or holding a file, a kanso variable, and an open descriptor but
its standard streams and the answer pipe's write end, which the child is started with after
its own; and as its second, how many daily bars it saw."""


def test_a_spy_forecaster_sees_nothing_past_its_origin_no_engine_and_no_workspace(
    card: Card, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("KANSO_CATALOG", str(workspace / "catalog"))
    rooms: list[str] = []
    made = runner.tempfile.mkdtemp

    def recorded(**kwargs: Any) -> str:
        rooms.append(made(**kwargs))
        return rooms[-1]

    monkeypatch.setattr(runner.tempfile, "mkdtemp", recorded)
    source = SPY.replace("WORKSPACE", repr(os.path.realpath(workspace)))

    result = runner.card(request(card, source))

    assert not result.crashed, result.traceback_tail
    flags, seen = result.run.forecasts[:, 0], result.run.forecasts[:, 1]
    assert flags.tolist() == [1.0] * SESSIONS
    # Each session's daily bar is published after its decision, so origin t has seen t of them.
    assert seen.tolist() == [1.0 + t for t in range(SESSIONS)]
    assert len(rooms) == 1 and not os.path.exists(rooms[0]), "the room is removed"
    assert not os.path.realpath(rooms[0]).startswith(os.path.realpath(workspace))


def test_a_descriptor_this_process_hands_down_is_one_the_spy_sees(card: Card) -> None:
    """The spy's descriptor check is no blind one: a descriptor handed down, as a lane hands
    down its lock, is held open in the child, and flagged."""
    reader, extra = os.pipe()
    try:
        with backtest.handed_down(extra):
            result = runner.card(request(card, SPY.replace("WORKSPACE", repr("/nowhere/"))))
    finally:
        os.close(reader)
        os.close(extra)

    assert not result.crashed, result.traceback_tail
    assert result.run.forecasts[:, 0].tolist() == [1.0 + 32] * SESSIONS


def test_this_process_closes_its_copy_of_the_answer_pipe_once_the_child_has_started(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stream's first step closes the write end this process made, so the pipe ends the
    moment the child does, however it ends; the step is taken once the child runs."""
    seen: list[tuple[bool, bool, bool]] = []
    feed = runner._feed

    def stepped(*args: Any) -> Any:
        held = args[-1]
        writer = held[0]
        steps = feed(*args)
        first = next(steps)
        try:
            os.fstat(writer)
        except OSError:
            closed = True
        else:
            closed = False
        seen.append((held == [], closed, bool(started)))
        yield first
        yield from steps

    started: list[int] = []
    popen = runner.backtest.subprocess.Popen

    def recorded(*args: Any, **kwargs: Any) -> Any:
        child = popen(*args, **kwargs)
        started.append(child.pid)
        return child

    monkeypatch.setattr(runner, "_feed", stepped)
    monkeypatch.setattr(runner.backtest.subprocess, "Popen", recorded)

    result = runner.card(request(card, CONSTANT))

    assert not result.crashed, result.traceback_tail
    assert seen == [(True, True, True)]


def test_a_room_left_by_a_process_no_longer_running_goes_at_the_next_stream(
    card: Card, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A process killed before it removed its room leaves the room behind, named for it; the
    next stream removes it, and keeps a running process's room and whatever is not a room."""
    monkeypatch.setattr(runner.tempfile, "tempdir", str(tmp_path))
    finished = subprocess.run(
        [sys.executable, "-c", "import os; print(os.getpid())"],
        capture_output=True,
        text=True,
        check=True,
    )
    left = tmp_path / f"{runner.ROOM}{int(finished.stdout)}-killed"
    (left / "room").mkdir(parents=True)
    (left / "stderr.txt").write_text("cut short", encoding="utf-8")
    kept = [
        tmp_path / f"{runner.ROOM}{os.getpid()}-running",
        tmp_path / f"{runner.ROOM}card-1",
        tmp_path / f"kanso-other-{int(finished.stdout)}-1",
    ]
    for each in kept:
        each.mkdir()

    result = runner.card(request(card, CONSTANT))

    assert not result.crashed, result.traceback_tail
    assert sorted(tmp_path.iterdir()) == sorted(kept)


def test_a_process_this_user_may_not_signal_is_running(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(pid: int, sent: int) -> None:
        raise PermissionError(pid, sent)

    monkeypatch.setattr(runner.os, "kill", refused)

    assert runner._running(1)


NAIVES = textwrap.dedent(
    """
    import math


    def forecast(history, state, config):
        names = history.naives()
        answers = []
        for h in history.horizons:
            values = [float(history.naive(name, h)[-1]) for name in names]
            finite = [abs(value) for value in values if math.isfinite(value)]
            origins, _ = history.known(h)
            level = sum(finite) / len(finite) if finite else 1.0
            ahead = len(history.schedule()) + history.basis("AAA.XNAS")
            answers.append(level + 1e-6 * len(origins) + 1e-9 * ahead + 0 * history.scale()[-1])
        return answers
    """
)
"""A forecaster that reads the naive library through `History.naives`, and the outcomes, the
schedule, the basis and the scale beside it."""


def test_a_forecaster_answers_the_research_origins_of_a_certification_stream_as_on_its_card(
    card: Card,
) -> None:
    carded = runner.card(request(card, NAIVES))

    streamed = runner.stream(
        card.longer,
        card.certified,
        NAIVES.encode(),
        {},
        (card.longer.days[0], card.hyp.windows.certification.end),
        seed=runner.seed_of(SNAPSHOT, NAIVES.encode()),
    )

    assert not carded.crashed and not streamed.crashed
    assert carded.run.forecasts.tobytes() == streamed.run.forecasts[:SESSIONS].tobytes()
    assert streamed.run.origins_ns == tuple(card.certified.decisions.tolist())
    assert streamed.run.scored == tuple(card.certified.scored.tolist())
    assert not any(streamed.run.scored[:SESSIONS]), "no research origin is scored there"
    assert skill.score(streamed.run, card.certified).horizons


def test_a_forecaster_is_told_the_members_the_library_offers_its_target(card: Card) -> None:
    listed = (
        "def forecast(history, state, config):\n    return [float(len(history.naives()))] * 2\n"
    )

    result = runner.card(request(card, listed))

    offered = naive.offered(targets.resolve(RV))
    assert tuple(card.reference.naives) == offered
    assert result.run.forecasts[:, 0].tolist() == [float(len(offered))] * SESSIONS


RANDOM = textwrap.dedent(
    """
    import random

    import numpy as np


    def forecast(history, state, config):
        rng = state.setdefault("rng", np.random.default_rng(history.seed))
        return [1.0 + rng.random() + np.random.random(), 1.0 + random.random()]
    """
)


def test_the_same_bytes_on_the_same_snapshot_answer_the_same_and_another_snapshot_does_not(
    card: Card,
) -> None:
    first = runner.card(request(card, RANDOM))
    again = runner.card(request(card, RANDOM))
    other = runner.card(request(card, RANDOM, snapshot_id="snapshot-2"))

    assert first.run == again.run
    assert first.run.forecasts.tobytes() == again.run.forecasts.tobytes()
    assert other.run.forecasts.tobytes() != first.run.forecasts.tobytes()
    assert runner.seed_of(SNAPSHOT, RANDOM.encode()) != runner.seed_of(SNAPSHOT, b"other")


def test_a_config_override_reaches_the_forecaster_s_config(card: Card) -> None:
    moved = runner.card(request(card, ORACLE, config={"high": 0.03}))

    t = np.arange(SESSIONS)[:, None] + np.array([1, 2])[None, :]
    expected = (6 * np.where(t % 2 == 0, 0.03, 0.005) ** 2).astype(np.float32)
    assert moved.run.forecasts.tobytes() == expected.tobytes()


# --- what a card refuses before the child starts -----------------------------------------


def test_a_card_of_any_window_but_the_research_window_is_refused(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    certification = (card.hyp.windows.certification.start, card.hyp.windows.certification.end)

    with pytest.raises(PreconditionError, match="is the certification window") as refused:
        runner.card(request(card, CONSTANT, window=certification))
    assert refused.value.remedy == f"run the research window {runner.research(card.hyp)[0]}.." + (
        f"{runner.research(card.hyp)[1]}"
    )
    with pytest.raises(PreconditionError, match="is not a window rv_forecast declares"):
        runner.card(request(card, CONSTANT, window=(card.panel.days[0], card.panel.days[-1])))


def test_a_panel_that_reads_past_the_research_window_is_refused(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    end = runner.research(card.hyp)[1]

    with pytest.raises(PreconditionError, match=f"past {end}, the research window's end"):
        runner.card(request(card, CONSTANT, panel=card.longer, reference=card.certified))


def test_a_reference_not_of_the_hypothesis_s_research_window_or_target_is_refused(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    narrower = replace(card.reference, window=(card.reference.days[-3], card.reference.days[-1]))
    other = replace(card.reference, target="0" * 64)
    trading = card.hyp.model_copy(update={"forecast": None})

    with pytest.raises(ValueError, match="another target or window"):
        runner.card(request(card, CONSTANT, reference=narrower))
    with pytest.raises(ValueError, match="another target or window"):
        runner.card(request(card, CONSTANT, reference=other))
    with pytest.raises(ValueError, match="declares no forecast"):
        runner.card(request(card, CONSTANT, hyp=trading))
    monkeypatch.setattr(naive, "offered", lambda _target: ("last_value",))
    with pytest.raises(ValueError, match="not those the library offers"):
        runner.card(request(card, CONSTANT))


def test_a_stream_whose_span_leaves_the_panel_or_whose_reference_is_another_s_is_refused(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    days = card.panel.days

    def streamed(span: tuple[date, date], panel: Panel = card.panel) -> Any:
        return runner.stream(panel, card.reference, b"", {}, span, seed=1)

    for span in [
        (days[1], days[-1]),
        (days[0], days[-1] + timedelta(days=1)),
        (days[0], days[0] - timedelta(days=1)),
    ]:
        with pytest.raises(ValueError, match="does not start at the panel's first session"):
            streamed(span)
    with pytest.raises(ValueError, match="struck on another panel"):
        streamed((days[0], days[-1]), replace(card.panel, sha="7" * 64))


def test_a_stream_answers_the_sessions_up_to_its_span_s_last_and_no_further(card: Card) -> None:
    last = card.panel.days[HISTORY]

    result = runner.stream(
        card.panel, card.reference, CONSTANT.encode(), {}, (card.panel.days[0], last), seed=1
    )

    assert not result.crashed
    assert result.run.origins_ns == tuple(card.reference.decisions[: HISTORY + 1].tolist())
    assert result.run.scored == tuple(card.reference.scored[: HISTORY + 1].tolist())


# --- answers ----------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "shown"), [("float('nan')", "nan"), ("-1.0", "-1.0")])
def test_an_answer_outside_the_loss_s_domain_at_a_scored_origin_is_a_crash_naming_it(
    card: Card, value: str, shown: str
) -> None:
    origin = first_scored(card) + 2
    source = at(origin, f"return [1.0, {value}]")

    result = runner.card(request(card, source))

    day = card.reference.days[origin]
    assert result.crashed and result.reason == runner.ANSWER
    assert result.traceback_tail is not None
    assert f"answered {shown} at {day} for 2 session(s) ahead" in result.traceback_tail
    assert "qlike loss's domain" in result.traceback_tail
    assert result.run.origins_ns == () and result.run.forecasts.shape == (0, 2)
    assert result.run.window == card.reference.window


def test_an_answer_at_an_origin_the_reference_does_not_score_is_kept_whatever_it_is(
    card: Card,
) -> None:
    result = runner.card(request(card, at(0, "return [math.nan, -5.0]")))

    assert not result.crashed
    assert math.isnan(result.run.forecasts[0, 0]) and result.run.forecasts[0, 1] == -5.0


# --- crashes and kills ------------------------------------------------------------------


def test_a_forecaster_that_raises_is_a_crash_with_its_traceback(card: Card) -> None:
    result = runner.card(request(card, at(7, "raise RuntimeError('seven')")))

    assert result.crashed and result.reason == backtest.EXCEPTION
    assert result.traceback_tail is not None and "RuntimeError: seven" in result.traceback_tail
    assert result.run.forecasts.shape == (0, 2)


def test_a_config_the_file_cannot_take_is_a_crash(card: Card) -> None:
    result = runner.card(request(card, ORACLE, config={"width": 3}))

    assert result.crashed and result.reason == backtest.EXCEPTION
    assert "width" in (result.traceback_tail or "")


@pytest.mark.parametrize("code", [0, 5])
def test_a_child_that_ends_before_answering_every_row_died(card: Card, code: int) -> None:
    result = runner.card(request(card, at(3, f"os._exit({code})")))

    assert result.crashed and result.reason == backtest.DIED
    assert f"the child exited {code} having written 24 bytes of answers to {SESSIONS} rows" in (
        result.traceback_tail or ""
    )


def test_a_child_that_writes_more_than_its_answers_died(card: Card) -> None:
    source = at(2, "os.write(int(sys.argv[1]), bytes(8))")

    result = runner.card(request(card, source))

    assert result.crashed and result.reason == backtest.DIED
    assert f"{SESSIONS * 8 + 8} bytes of answers" in (result.traceback_tail or "")


def test_a_child_that_floods_the_answer_pipe_is_read_no_further_and_ends_at_its_bound(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Past the answers to every row nothing more is read and the stream ends: the child, still
    writing to a pipe nobody reads, is held there until the watch's wall time ends it."""
    readers: list[Any] = []

    class Counted(runner._Answers):
        def __init__(self, *args: Any) -> None:
            super().__init__(*args)
            readers.append(self)

    monkeypatch.setattr(runner, "_Answers", Counted)
    flood = "while True:\n                    os.write(int(sys.argv[1]), bytes(4096))"

    result = runner.card(request(card, at(1, flood), budget_s=2.0))

    assert result.crashed and result.reason == backtest.BUDGET
    assert readers[0].ended
    assert SESSIONS * 8 < len(readers[0].data) <= SESSIONS * 8 + runner.READ_BYTES


def test_a_child_that_overruns_its_wall_time_is_killed(card: Card) -> None:
    result = runner.card(
        request(card, at(1, "while True:\n                    pass"), budget_s=1.0)
    )

    assert result.crashed and result.reason == backtest.BUDGET
    assert result.run.forecasts.shape == (0, 2)


def test_a_child_that_outgrows_its_memory_is_killed(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest, "MEMORY_POLL_S", 0.0)
    grow = "held = b'x' * (512 * 2**20)\n                while True:\n                    pass"

    result = runner.card(request(card, at(1, grow), mem_cap_gb=0.25))

    assert result.crashed and result.reason == backtest.MEMORY
    assert result.peak_mem_gb > 0.25


def test_a_child_that_refuses_the_stream_is_kanso_s_defect_and_is_raised(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = runner._header

    def short(*args: Any) -> wire.Header:
        header = told(*args)
        return replace(header, last=header.first)

    monkeypatch.setattr(runner, "_header", short)
    with pytest.raises(PreconditionError, match="refused the stream") as refused:
        runner.card(request(card, CONSTANT))
    assert "lies outside the span" in str(refused.value)
    assert refused.value.remedy is None


def test_answers_a_process_the_child_left_still_holds_the_pipe_for_are_read_without_waiting(
    card: Card,
) -> None:
    """The child starts a process that inherits the answer pipe and outlives it: once the child
    has exited, what the pipe holds is read, and the pipe that has not ended is not waited on."""
    leave = (
        "import subprocess\n                subprocess.Popen([sys.executable, '-c', "
        "'import time; time.sleep(1)'], pass_fds=(int(sys.argv[1]),))"
    )

    result = runner.card(request(card, at(SESSIONS - 1, leave)))

    assert not result.crashed, result.traceback_tail
    assert result.run.forecasts.shape == (SESSIONS, 2)


def test_the_stream_ends_when_the_answer_pipe_ends_before_the_answer_it_waits_for() -> None:
    class Ended:
        count = 0
        ended = True

        def poll(self, timeout: float) -> None:
            pytest.fail("an ended pipe is not polled")

    header = wire.Header.decode(
        b'{"version": 2, "first": "2024-01-02", "last": "2024-01-03", "start": 0, "end": 1,'
        b' "horizons": [1], "slot": 1, "width": 1, "grid": "1m", "target": "X",'
        b' "instruments": ["X"], "extended": [], "evening": 0, "daily": [], "signals": [],'
        b' "naives": [], "seed": 0,'
        b' "config": {}}'
    )

    fed = list(runner._feed(header, b"file", iter([b"row0", b"row1"]), Ended(), []))

    assert fed == [wire.frame(header.encode()), wire.frame(b"file"), b"row0"]


# --- stops, drains and the work wanted ---------------------------------------------------


def test_a_card_in_a_process_told_to_stop_starts_no_child(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    backtest.interrupt()
    try:
        with pytest.raises(PreconditionError, match="the card was interrupted"):
            runner.card(request(card, CONSTANT))
    finally:
        backtest.resume()


def test_a_card_in_a_draining_process_starts_no_child(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(backtest.subprocess, "Popen", lambda *_a, **_k: pytest.fail("started"))
    backtest.drain()
    try:
        with pytest.raises(backtest.DrainedError):
            runner.card(request(card, CONSTANT))
    finally:
        backtest.resume()


def test_a_drain_asked_while_a_card_streams_lets_it_finish(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A drain lets a running card end on its own, as the engine runner lets a card's: the
    stream runs to its last answer and the card is no crash."""
    watch = backtest._watch
    asked: list[bool] = []

    def draining(*args: Any, **kwargs: Any) -> Any:
        if not asked:
            backtest.drain()
            asked.append(True)
        return watch(*args, **kwargs)

    monkeypatch.setattr(backtest, "_watch", draining)
    try:
        result = runner.card(request(card, CONSTANT))
    finally:
        backtest.resume()

    assert asked == [True]
    assert not result.crashed, result.traceback_tail
    assert result.run.forecasts.tolist() == [[1.5, 2.5]] * SESSIONS


def test_a_card_stopped_once_running_is_killed_and_not_a_crash(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    watch = backtest._watch
    watched: list[Any] = []

    def stopped_once_running(child: Any, *bounds: Any, **fed: Any) -> Any:
        watched.append(child)
        backtest.interrupt()
        return watch(child, *bounds, **fed)

    monkeypatch.setattr(backtest, "_watch", stopped_once_running)
    try:
        with pytest.raises(PreconditionError, match="the card was interrupted"):
            runner.card(request(card, at(0, "while True:\n                    pass")))
    finally:
        backtest.resume()
    assert [child.returncode for child in watched] == [-signal.SIGKILL]


def test_a_card_no_longer_wanted_is_killed_at_the_watch_s_next_ask(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    watch = backtest._watch
    watched: list[Any] = []

    def held() -> None:
        if watched:
            raise PreconditionError("the claim was taken back", remedy="queue it again")

    def taken_once_running(child: Any, *bounds: Any, **fed: Any) -> Any:
        watched.append(child)
        return watch(child, *bounds, **fed)

    monkeypatch.setattr(backtest, "_watch", taken_once_running)
    monkeypatch.setattr(backtest, "WANTED_POLL_S", 0.05)
    with backtest.wanted(held), pytest.raises(PreconditionError, match="taken back") as refused:
        runner.card(request(card, at(0, "while True:\n                    pass")))
    assert [child.returncode for child in watched] == [-signal.SIGKILL]
    assert refused.value.remedy == "queue it again"


def test_a_card_whose_work_ended_as_its_child_exited_is_refused(
    card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    watch = backtest._watch
    ended: list[bool] = []

    def ongoing() -> None:
        if ended:
            raise PreconditionError("the run was ended", remedy="queue it again")

    def ended_as_it_exits(child: Any, *bounds: Any, **fed: Any) -> Any:
        outcome = watch(child, *bounds, **fed)
        ended.append(True)
        return outcome

    monkeypatch.setattr(backtest, "_watch", ended_as_it_exits)
    with backtest.wanted(ongoing), pytest.raises(PreconditionError, match="ended"):
        runner.card(request(card, CONSTANT))
    assert ended == [True]


# --- the plateau's numbers and its re-run ------------------------------------------------


def test_tunable_reads_a_config_s_numbers_off_its_syntax_and_never_runs_the_file() -> None:
    source = textwrap.dedent(
        """
        raise SystemExit("never run")


        class Config:
            span: int = 20
            low: float = 0.005
            whole: float = 2
            shift: int = -3
            on: bool = True
            name: str = "a"
            width: int
            other: int = -OTHER
            plain = 4
            obj.attr: int = 5

            def method(self) -> int:
                return 1


        def forecast(history, state, config):
            class Config:
                hidden: int = 1
        """
    ).encode()

    found = runner.tunable(source)

    assert found == {"span": 20, "low": 0.005, "whole": 2.0, "shift": -3}
    assert isinstance(found["span"], int) and isinstance(found["whole"], float)
    assert runner.tunable(CONSTANT.encode()) == {}
    moved = runner.tunable(source, {"span": 30, "low": 1, "whole": True, "name": "b", "x": 2})
    assert moved == {"span": 30, "low": 1.0, "whole": 2.0, "shift": -3}
    assert isinstance(moved["low"], float)


PLATEAU = {"perturb_pct": 10.0, "keep_fraction": 0.5}


def plateau_context(card: Card, source: str, **overrides: Any) -> Any:
    carded = request(card, source, **overrides)
    result = runner.card(carded)
    assert not result.crashed, result.traceback_tail
    reading = ForecastReading(result.run, card.reference)
    return context(
        result.run.card(),
        hyp=card.hyp,
        construct="forecast",
        stage="cert",
        params=PLATEAU,
        research_forecast=reading,
        tunable=runner.tunable(carded.source, carded.config),
        rerun=runner.rerun(carded),
    )


def test_the_research_plateau_moves_a_forecaster_s_config_through_real_cards(card: Card) -> None:
    """Each move is a card of its own, the child answering with the moved `Config` and the
    answers scored against the reference the window's are; the move at which the forecaster
    raises kept nothing. `param_plateau` scores the certification window, which a card's
    re-run never answers, so the runner's re-run is `research_plateau`'s alone."""
    ctx = plateau_context(card, ORACLE)

    result = research_plateau.evaluate(ctx)

    evidence = result.evidence
    moves = {(one["field"], one["direction"]): one for one in evidence["perturbations"]}
    assert evidence["n_backtests"] == 6 and not result.passed
    assert moves[("span", "up")]["metric"] is None
    assert moves[("span", "up")]["raised"] == "exception: ValueError: span 22 is past 21"
    assert moves[("span", "down")]["value"] == 18
    unperturbed = evidence["unperturbed"]
    assert (
        unperturbed
        == skill.REGISTRY["skill_qlike"].compute(ctx.research_forecast.run, card.reference)[0]
    )
    for key in [("high", "up"), ("high", "down"), ("low", "up"), ("low", "down")]:
        assert moves[key]["metric"] >= evidence["floor"]
    assert moves[("span", "down")]["metric"] == unperturbed, "span moves no answer"


def test_a_moved_card_whose_answer_leaves_the_domain_kept_nothing(card: Card) -> None:
    shifted = ORACLE.replace("** 2 for h", "** 2 - 0.0001 * (config.span - 20) for h")
    moved = runner.rerun(request(card, shifted.replace("config.span > 21", "config.span > 99")))

    with pytest.raises(MovedRunError, match="failed when its Config moved span to 22") as fault:
        moved({"span": 22})
    assert fault.value.raised.startswith("answer: answered ")
    assert moved({"span": 18}).forecasts.shape == (SESSIONS, 2)


def test_a_moved_card_whose_child_died_is_no_verdict_on_the_move(card: Card) -> None:
    source = ORACLE.replace(
        "    t = history.origin\n",
        "    t = history.origin\n    if config.span < 19:\n        os._exit(0)\n",
    )
    moved = runner.rerun(request(card, "import os\n" + source))

    with pytest.raises(PreconditionError, match="re-run with span to 18 ended without") as refused:
        moved({"span": 18})
    assert not isinstance(refused.value, MovedRunError)
    assert refused.value.remedy == "research rv_forecast further, or certify a card that runs"


def test_a_move_through_any_stream_that_the_forecaster_refuses_kept_nothing(card: Card) -> None:
    """`param_plateau` over the certification window: each move answered by the stream its caller
    hands over, the one the forecaster raises at scored as nothing and its reason kept, where an
    error of the stream itself — a child that died — refuses with the caller's own remedy."""

    def over(source: str) -> Any:
        def answer(overrides: Any) -> runner.ForecastResult:
            return runner.stream(
                card.longer,
                card.certified,
                source.encode(),
                overrides,
                (card.longer.days[0], card.hyp.windows.certification.end),
                seed=runner.seed_of(SNAPSHOT, source.encode()),
            )

        return answer

    streamed = over(ORACLE)({})
    assert not streamed.crashed, streamed.traceback_tail
    result = param_plateau.evaluate(
        context(
            streamed.run.card(),
            hyp=card.hyp,
            construct="forecast",
            stage="cert",
            params=PLATEAU,
            forecast=ForecastReading(streamed.run, card.certified),
            tunable=runner.tunable(ORACLE.encode(), {}),
            rerun=runner.moved(over(ORACLE), "look again"),
        )
    )

    moves = {(one["field"], one["direction"]): one for one in result.evidence["perturbations"]}
    assert not result.passed and moves[("span", "up")]["metric"] is None
    assert moves[("span", "up")]["raised"] == "exception: ValueError: span 22 is past 21"
    assert moves[("span", "down")]["metric"] == result.evidence["unperturbed"]
    dying = "import os\n" + ORACLE.replace(
        "    t = history.origin\n", "    t = history.origin\n    os._exit(0)\n"
    )
    with pytest.raises(PreconditionError, match="re-run with span to 18 ended without") as refused:
        runner.moved(over(dying), "look again")({"span": 18})
    assert refused.value.remedy == "look again"
