"""The forecaster's child, driven as a subprocess with a test feed: it answers in lock-step, one
float32 per horizon, imports no engine, refuses a row outside its span, and ends with its parent.
"""

from __future__ import annotations

import io
import os
import subprocess
import sys
import threading
from dataclasses import replace
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from kanso.forecast import child as children
from kanso.forecast.child import CRASHED, REFUSED, check
from kanso.forecast.history import History
from kanso.forecast.panel import Panel
from kanso.forecast.wire import FeedError, Header, Known, Prints, Row, Slots, frame, read_answer
from kanso.supervise import ORPHANED
from tests.forecast import feeds
from tests.forecast.test_panel import made, store, week
from tests.processes import ends
from tests.screen.conftest import tape_type


@pytest.fixture(scope="module")
def week_panel(tmp_path_factory: pytest.TempPathFactory) -> Panel:
    root = tmp_path_factory.mktemp("child")
    return feeds.decision_panel(root / "catalog", tape_type(root / "tape" / "kanso_ext"))


def answers(source: str, head: Header, sent: list[Row]) -> list[list[float]]:
    code, written, errors = feeds.run(feeds.stream(head, source, sent))
    assert (code, errors) == (0, "")
    values = read_answer(written, len(sent) * len(head.horizons))
    return values.reshape(len(sent), -1).tolist()  # type: ignore[no-any-return]


def test_the_child_answers_every_origin_with_one_float32_per_horizon(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    source = (
        "def forecast(history, state, config):\n"
        "    state['calls'] = state.get('calls', 0) + 1\n"
        "    return [1 / 3, history.origin + state['calls'] / 10]\n"
    )
    found = answers(source, head, sent)
    assert found == [[np.float32(1 / 3), np.float32(t + (t + 1) / 10)] for t in range(len(sent))]


def test_the_child_imports_no_engine(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    source = (
        "import sys\n"
        "def forecast(history, state, config):\n"
        "    held = [m for m in sys.modules if m.split('.')[0] in ('nautilus_trader', 'msgspec')]\n"
        "    return [float(len(held)), float('kanso.forecast.panel' in sys.modules)]\n"
    )
    assert answers(source, head, sent) == [[0.0, 0.0]] * len(sent)


def test_a_forecaster_reads_nothing_stamped_after_the_decision_it_answers_at(
    week_panel: Panel,
) -> None:
    head, sent = feeds.card(week_panel)
    source = (
        "import numpy as np\n"
        "def forecast(history, state, config):\n"
        "    stamps = [history.daily('BBB.XNAS')[0], history.known(1)[0] * 0]\n"
        "    later = sum(int(np.sum(s > history.decision_ns)) for s in stamps)\n"
        "    bars = history.bars('AAA.XNAS')[history.origin]\n"
        "    sent = len(history.today('AAA.XNAS'))\n"
        "    return [float(later), float(np.isnan(bars[sent:]).all())]\n"
    )
    assert answers(source, head, sent) == [[0.0, 1.0]] * len(sent)


def test_rows_are_sent_one_at_a_time_after_each_answer(week_panel: Panel) -> None:
    """The parent writes row `t + 1` only once it has read answer `t`: the child answers a row
    with nothing after it on its input."""
    head, sent = feeds.card(week_panel)
    started, read = feeds.child()
    assert started.stdin is not None
    started.stdin.write(frame(head.encode()) + frame(feeds.CONSTANT.encode()))
    with os.fdopen(read, "rb", buffering=0) as replies:
        for row in sent:
            started.stdin.write(frame(row.encode(head)))
            started.stdin.flush()
            assert read_answer(replies.read(8), 2).tolist() == [1.5, 2.5]
        started.stdin.close()
        assert started.wait(timeout=60) == 0
        assert replies.read() == b""
    assert started.stderr is not None and started.stderr.read() == b""


def test_the_same_bytes_and_seed_give_the_same_answers_and_another_seed_others() -> None:
    head, sent = feeds.hand(4)
    source = (
        "import random\n"
        "import numpy as np\n"
        "def forecast(history, state, config):\n"
        "    rng = state.setdefault('rng', np.random.default_rng(history.seed))\n"
        "    return [rng.random() + np.random.random(), random.random()]\n"
    )
    first = answers(source, head, sent)
    assert answers(source, head, sent) == first
    assert answers(source, replace(head, seed=4), sent) != first


def test_the_config_is_the_file_s_built_with_the_overrides_and_none_without_one() -> None:
    head, sent = feeds.hand(2)
    declared = (
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\n"
        "class Config:\n"
        "    window: int = 5\n"
        "def forecast(history, state, config):\n"
        "    return [config.window, 0.0]\n"
    )
    assert answers(declared, head, sent) == [[5.0, 0.0]] * 2
    assert answers(declared, replace(head, config={"window": 9}), sent) == [[9.0, 0.0]] * 2
    bare = "def forecast(history, state, config):\n    return [float(config is None), 0.0]\n"
    assert answers(bare, head, sent) == [[1.0, 0.0]] * 2
    code, written, errors = feeds.run(feeds.stream(replace(head, config={"w": 1}), bare, sent))
    assert (code, written) == (1, b"")
    assert "the hypothesis sets ['w'] and the file declares no Config" in errors


@pytest.mark.parametrize(
    ("source", "wanted"),
    [
        ("def forecast(history, state, config):\n    raise RuntimeError('mine')\n", "mine"),
        ("def forecast(history, state, config):\n    return [1.0]\n", "one per declared horizon"),
        ("x = 1\n", "has no attribute 'forecast'"),
        ("def forecast(history, state, config):\n    return history.known(5)\n", "h = 5"),
    ],
)
def test_a_forecaster_that_fails_is_a_crash_with_its_traceback(source: str, wanted: str) -> None:
    head, sent = feeds.hand(2)
    code, written, errors = feeds.run(feeds.stream(head, source, sent))
    assert (code, written) == (CRASHED, b"")
    assert "Traceback" in errors and wanted in errors


AT_SECOND = "def forecast(history, state, config):\n    if history.origin == 1:\n"
"""The start of a forecaster that answers origin 0 and does what follows at origin 1."""


@pytest.mark.parametrize(
    ("source", "wanted"),
    [
        (
            AT_SECOND + "        from kanso.forecast.wire import FeedError\n"
            "        raise FeedError('forged')\n"
            "    return [1.5, 2.5]\n",
            "FeedError: forecast feed: forged",
        ),
        (AT_SECOND + "        raise SystemExit(2)\n    return [1.5, 2.5]\n", "SystemExit: 2"),
        (AT_SECOND + "        raise SystemExit(0)\n    return [1.5, 2.5]\n", "SystemExit: 0"),
        (AT_SECOND + "        raise SystemExit\n    return [1.5, 2.5]\n", "SystemExit"),
        (AT_SECOND + "        exit(2)\n    return [1.5, 2.5]\n", "SystemExit: 2"),
        (AT_SECOND + "        raise KeyboardInterrupt\n    return [1.5, 2.5]\n", "Keyboard"),
        (
            AT_SECOND + "        history.origin = -5\n    return [1.5, 2.5]\n",
            "AttributeError: property 'origin' of 'History' object has no setter",
        ),
        (
            "class Loud(Exception):\n"
            "    @property\n"
            "    def __notes__(self):\n"
            "        raise SystemExit(2)\n"
            + AT_SECOND
            + "        raise Loud()\n    return [1.5, 2.5]\n",
            "the forecaster failed, and printing its failure failed too",
        ),
    ],
    ids=[
        "feed-error",
        "exit-2",
        "exit-0",
        "exit-none",
        "builtin-exit",
        "interrupt",
        "moves-history",
        "unprintable",
    ],
)
def test_a_forecaster_cannot_end_its_child_as_a_refusal_or_a_finished_stream(
    source: str, wanted: str
) -> None:
    """Whatever a forecaster raises — a refusal of its own making, `SystemExit` with the code of
    a refusal or of a clean end — and whatever it does to the history it is handed, its child
    exits 1 after the answers it wrote: a forecaster's failure is never read as the parent's,
    nor as a stream answered to its end."""
    head, sent = feeds.hand(4)
    code, written, errors = feeds.run(feeds.stream(head, source, sent))
    assert code == CRASHED
    assert read_answer(written, 2).tolist() == [1.5, 2.5]
    assert wanted in errors


@pytest.mark.parametrize(
    "source",
    [
        "raise SystemExit(2)\n",
        "from kanso.forecast.wire import FeedError\nraise FeedError('forged')\n",
        "from dataclasses import dataclass\n"
        "@dataclass(frozen=True)\n"
        "class Config:\n"
        "    window: int = 5\n"
        "    def __post_init__(self):\n"
        "        raise SystemExit(0)\n"
        "def forecast(history, state, config):\n"
        "    return [1.5, 2.5]\n",
    ],
    ids=["file-exits", "file-refuses", "config-exits"],
)
def test_a_forecaster_s_file_that_ends_its_child_while_loading_is_a_crash(source: str) -> None:
    head, sent = feeds.hand(2)
    code, written, errors = feeds.run(feeds.stream(head, source, sent))
    assert (code, written) == (CRASHED, b"")
    assert "Traceback" in errors


def test_a_refusal_follows_the_child_s_own_count_of_origins() -> None:
    """The child checks each row against the origins it has answered, never a number the
    forecaster can reach: a stream whose third row repeats the second is refused at it, after
    two answers, whatever the forecaster reads."""
    head, sent = feeds.hand(4)
    code, written, errors = feeds.run(feeds.stream(head, feeds.CONSTANT, [*sent[:2], sent[1]]))
    assert code == REFUSED
    assert read_answer(written, 4).tolist() == [1.5, 2.5] * 2
    assert "is no session the row of" in errors


def broken(rows: list[Row], t: int, **changes: object) -> list[Row]:
    return [*rows[:t], replace(rows[t], **changes), *rows[t + 1 :]]  # type: ignore[arg-type]


def test_a_row_stamped_outside_its_span_is_refused_and_nothing_after_it_is_read() -> None:
    head, sent = feeds.hand(4)
    today = sent[2].today["X"]
    late = today.stamps.copy()
    late[-1] = sent[2].decision + 1
    rows = broken(sent, 2, today={"X": Slots(0, today.ohlcv, late)})
    code, written, errors = feeds.run(feeds.stream(head, feeds.CONSTANT, rows))
    assert code == REFUSED == 2
    assert read_answer(written, 4).tolist() == [1.5, 2.5] * 2
    assert "forecast feed: X's slots of" in errors and "remedy" not in errors


def test_a_stream_cut_or_without_its_file_is_refused() -> None:
    head, sent = feeds.hand(2)
    whole = feeds.stream(head, feeds.CONSTANT, sent)
    for data, wanted in (
        (whole[:-3], "the stream ends inside a frame"),
        (frame(head.encode()), "the stream ends before the forecaster's file"),
        (b"", "the stream ends before the header"),
    ):
        code, _, errors = feeds.run(data)
        assert code == REFUSED and wanted in errors


def checked(head: Header, rows: list[Row]) -> None:
    """The child's checks over `rows` in order, as it runs them, each read by `History` after."""
    read = History(head)
    previous = None
    for origin, row in enumerate(rows):
        check(head, row, previous, origin)
        read._take(row)
        previous = row


def test_every_row_of_a_real_panel_passes_the_child_s_checks(week_panel: Panel) -> None:
    checked(*feeds.card(week_panel))


@pytest.mark.parametrize(
    "days",
    [
        # 2018-12-05, closed by an order of 2018-12-01, named ahead by 12-03 and 12-04.
        [date(2018, 11, 30), date(2018, 12, 3), date(2018, 12, 4), date(2018, 12, 6)],
        # 2003-12-26, closed at 13:00 by the exchanges' own decision, named ahead at 16:00.
        [date(2003, 12, 23), date(2003, 12, 24), date(2003, 12, 26), date(2003, 12, 29)],
    ],
)
def test_a_row_after_a_session_closed_or_shortened_by_order_is_taken(
    tmp_path: Path, days: list[date]
) -> None:
    """The row before names the session the order closed or shortened as published in advance,
    and the row that follows, the session after it or the shortened one, is read and answered."""
    panel = made(store(tmp_path, week(days=days)), window=(days[0], days[-1]), warmup=0)
    head, sent = feeds.card(panel)

    checked(head, sent)
    assert answers(feeds.CONSTANT, head, sent) == [[1.5, 2.5]] * len(days)


def refusals(head: Header, sent: list[Row]) -> list[tuple[Header, list[Row], str]]:
    """Rows each breaking one statement the child holds every row to, and what it says."""
    second, third = sent[1], sent[2]
    stamps = third.today["X"].stamps
    ohlcv = third.today["X"].ohlcv
    tail = third.tail["X"]
    known = third.known
    early = tail.stamps.copy()
    early[0] = second.decision
    shifted = stamps.copy()
    shifted[0] -= head.slot
    schedule = third.schedule.copy()
    schedule[1, 0] = schedule[0, 0]
    beyond = third.schedule.copy()
    beyond[-1, 0] = date.max.toordinal() + 1
    later = second.schedule.copy()
    later[:, 0] += 1
    unopened = Known(np.array([1]), np.array([1]), np.array([0.5]), np.array([third.decision - 1]))
    return [
        (replace(head, last=second.day), sent, "lies outside the span"),
        (head, broken(sent, 2, day=second.day), "is no session the row of"),
        (head, broken(sent, 1, schedule=later), "is no session the row of"),
        (head, broken(sent, 2, open=third.open - head.slot), "is no session the row of"),
        (head, broken(sent, 2, close=third.close + head.slot), "is no session the row of"),
        (head, broken(sent, 2, decision=third.decision + 1), "no session on the slot grid"),
        (head, broken(sent, 0, close=sent[0].decision), "no session on the slot grid"),
        (replace(head, width=2), sent, "no session on the slot grid"),
        (
            head,
            broken(sent, 2, today={"X": Slots(0, ohlcv[:-1], stamps[:-1])}),
            "are not those before its decision",
        ),
        (
            head,
            broken(sent, 2, today={"X": Slots(0, ohlcv, shifted)}),
            "a bar is sent in a slot its ts_init does not fall in",
        ),
        (
            head,
            broken(sent, 2, known=replace(known, stamps=known.stamps * 0 + head.end)),
            "lies outside the requested span",
        ),
        (
            head,
            broken(sent, 0, tail={"X": Slots(4, tail.ohlcv, tail.stamps)}),
            "sends X's slots of no session",
        ),
        (
            head,
            broken(sent, 2, tail={"X": Slots(3, tail.ohlcv[1:], tail.stamps[1:])}),
            "are not those after its decision",
        ),
        (
            head,
            broken(sent, 2, tail={"X": Slots(tail.first, tail.ohlcv, early)}),
            "a bar is sent in a slot its ts_init does not fall in",
        ),
        (
            head,
            broken(sent, 2, known=replace(known, stamps=known.stamps - 10**12)),
            "was not public by|lies outside",
        ),
        (
            head,
            broken(sent, 2, known=replace(known, origins=known.origins + 2)),
            "is of an origin not before it",
        ),
        (
            head,
            broken(sent, 2, known=replace(known, columns=known.columns + 5)),
            "is of no declared horizon",
        ),
        (head, broken(sent, 2, schedule=schedule), "are no calendar after it"),
        (head, broken(sent, 2, schedule=beyond), "are no calendar after it"),
        (
            head,
            broken(sent, 2, known=unopened),
            "is of a session that has not opened: origin s at horizon h is known at origin s",
        ),
    ]


def test_a_row_breaking_any_statement_the_child_holds_it_to_is_refused() -> None:
    head, sent = feeds.hand(4)
    checked(head, sent)
    for wrong_head, rows, wanted in refusals(head, sent):
        with pytest.raises(FeedError, match=wanted) as refused:
            checked(wrong_head, rows)
        assert refused.value.remedy is None


def test_daily_bars_and_signals_are_held_to_the_row_s_instants(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    third = sent[3]
    prints = third.daily["BBB.XNAS"]
    swapped = Prints(np.concatenate([prints.ohlcv] * 2), prints.stamps[[0, 0]] - [0, 1])
    stale = Prints(prints.ohlcv, sent[2].decision - np.zeros(1, dtype=np.int64))
    outside = third.extended["AAA.XNAS"]
    backward = Prints(outside.ohlcv, outside.stamps[::-1])
    future = Prints(outside.ohlcv[:1], np.array([third.decision + 1]))
    inside = Prints(outside.ohlcv[:1], np.array([third.open + 1]))
    before = Prints(outside.ohlcv[:1], np.array([sent[2].close]))
    signal = third.signal_stamps.copy()
    signal[0] = third.decision + 1
    for rows, wanted in (
        (broken(sent, 3, daily={"BBB.XNAS": swapped}), "daily bars sent at .* are out of order"),
        (broken(sent, 3, daily={"BBB.XNAS": stale}), "BBB.XNAS's daily bars"),
        (broken(sent, 3, extended={"AAA.XNAS": backward}), "sessions sent at .* are out of order"),
        (broken(sent, 3, extended={"AAA.XNAS": future}), "AAA.XNAS's bars outside the sessions at"),
        (broken(sent, 3, extended={"AAA.XNAS": inside}), "hold one of a session"),
        (broken(sent, 3, extended={"AAA.XNAS": before}), "hold one of a session"),
        (broken(sent, 3, signal_stamps=signal), "a signal at"),
    ):
        with pytest.raises(FeedError, match=wanted):
            checked(head, rows)
    blank = third.signal_stamps.copy()
    blank[:] = -1
    checked(head, broken(sent, 3, signal_stamps=blank))
    nothing = Known(*(np.empty(0, dtype=dtype) for dtype in ("i8", "i8", "f8", "i8")))
    checked(head, broken(sent, 3, known=nothing))


def test_the_child_ends_itself_once_its_parent_is_gone(tmp_path: Path) -> None:
    """A parent that starts the child and exits while the child's input stays open: the child,
    waiting on its header with nothing to end its stream, ends on its own once its parent is
    gone, as a card does (`kanso.supervise.ORPHANED`)."""
    pid_file = tmp_path / "pid"
    starter = (
        "import os, subprocess, sys\n"
        "from kanso.forecast.child import BOOTSTRAP\n"
        "read, write = os.pipe()\n"
        "started = subprocess.Popen([sys.executable, '-c', BOOTSTRAP, str(write), "
        "str(os.getpid())], pass_fds=(write,))\n"
        "open(sys.argv[1], 'w').write(str(started.pid))\n"
    )
    held = subprocess.Popen([sys.executable, "-c", starter, str(pid_file)], stdin=subprocess.PIPE)
    try:
        assert held.wait(timeout=60) == 0
        orphan = int(pid_file.read_text())
        assert ends(orphan, within_s=30)
    finally:
        assert held.stdin is not None
        held.stdin.close()
    assert ORPHANED == 3


def test_the_child_starts_a_daemon_watch_on_its_parent(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run in this process: the watch is started, as a daemon thread, on the pid it is handed,
    and a stream that ends before its header is refused."""
    watched: list[tuple[int, bool]] = []
    started = threading.Event()

    def watch(parent: int) -> None:
        watched.append((parent, threading.current_thread().daemon))
        started.set()

    monkeypatch.setattr(children, "end_with", watch)

    class Empty:
        buffer = io.BytesIO(b"")

    monkeypatch.setattr(sys, "stdin", Empty)
    assert children.main(["9", "4242"]) == REFUSED
    assert started.wait(timeout=30)
    assert watched == [(4242, True)]


def test_a_failure_whose_printing_fails_is_still_a_crash(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Run in this process: printing the traceback raising, and writing the fallback raising
    too, the child still answers 1."""

    def failing() -> None:
        raise SystemExit(2)

    monkeypatch.setattr(children.traceback, "print_exc", failing)
    assert children._crash() == CRASHED
    assert "printing its failure failed too" in capsys.readouterr().err

    class Closed:
        def write(self, text: str) -> int:
            raise SystemExit(0)

    monkeypatch.setattr(sys, "stderr", Closed())
    assert children._crash() == CRASHED
