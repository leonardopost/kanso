"""What a forecaster reads: the rows its child was sent, over a real decision panel, origin by
origin, and nothing those rows did not carry."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import numpy as np
import pytest

from kanso.errors import ValidationError
from kanso.forecast import history as histories
from kanso.forecast import targets
from kanso.forecast.history import History, Session
from kanso.forecast.panel import Panel
from kanso.forecast.targets import NO_STAMP
from kanso.forecast.wire import Known
from tests.forecast import feeds
from tests.screen.conftest import TAPE_ID, tape_type

RV = {"grid": "30m", "gap": True, "span": "day"}
ALL = {"hours": "all"}


@pytest.fixture(scope="module")
def week_panel(tmp_path_factory: pytest.TempPathFactory) -> Panel:
    root = tmp_path_factory.mktemp("history")
    return feeds.decision_panel(root / "catalog", tape_type(root / "tape" / "kanso_ext"))


def test_at_every_origin_the_history_is_the_panel_cut_at_its_decision(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    read = History(head)
    target = week_panel.bars[feeds.TARGET]
    outcomes = targets.compute(targets.resolve(feeds.FORECAST), target, week_panel.signals)
    scale = targets.scale(target)
    for t, row in enumerate(sent):
        read._take(row)
        decision = int(target.decisions[t])
        assert (read.origin, read.day, read.decision_ns) == (t, week_panel.days[t], decision)
        assert read.days == week_panel.days[: t + 1]
        assert read.decisions.tolist() == target.decisions[: t + 1].tolist()
        assert read.closes.tolist() == target.closes[: t + 1].tolist()
        for name, bars in week_panel.bars.items():
            held = read.bars(name)
            assert held.shape == (t + 1, head.width, 5)
            assert held[:t].tobytes() == bars.ohlcv[:t].tobytes()
            sent_today = int((decision - target.opens[t]) // target.slot)
            assert read.today(name).tobytes() == bars.ohlcv[t, :sent_today].tobytes()
            assert np.all(np.isnan(held[t, sent_today:]))
            if t:
                assert read.session(name, 1).tobytes() == bars.ohlcv[t - 1].tobytes()
            assert read.basis(name) == row.basis[name]
        daily = week_panel.daily["BBB.XNAS"]
        stamps, ohlcv = read.daily("BBB.XNAS")
        assert stamps.tolist() == daily.stamps[: daily.seen[t]].tolist()
        assert ohlcv.tobytes() == daily.ohlcv[: daily.seen[t]].tobytes()
        assert np.all(stamps <= decision)
        outside = target.extended
        assert outside is not None
        stamps, ohlcv = read.extended(feeds.TARGET)
        seen = int(np.sum(outside.stamps <= decision))
        assert stamps.tolist() == outside.stamps[:seen].tolist()
        assert ohlcv.tobytes() == outside.ohlcv[:seen].tobytes()
        whole = targets.measure("range", ALL, head.horizons, target, {}, grid="30m")
        for column, h in enumerate(head.horizons):
            origins, values, partial = read.quantity("range", ALL, h)
            known = (whole.stamps[:, column] != NO_STAMP) & (whole.stamps[:, column] <= decision)
            assert origins.tolist() == np.flatnonzero(known).tolist()
            assert values.tobytes() == whole.y[known, column].tobytes()
            assert whole.partial is not None and partial == whole.partial[t]
        level = week_panel.signals[(TAPE_ID, "level")]
        assert read.signal(TAPE_ID, "level").tolist() == level.values[: t + 1].tolist()
        for column, h in enumerate(head.horizons):
            origins, y = read.known(h)
            known = (outcomes.stamps[:, column] != NO_STAMP) & (
                outcomes.stamps[:, column] <= decision
            )
            assert origins.tolist() == np.flatnonzero(known).tolist()
            assert y.tobytes() == outcomes.y[known, column].tobytes()
            computed, values, partial = read.quantity("realised_variance", RV, h)
            assert computed.tolist() == origins.tolist()
            assert values.tobytes() == y.tobytes()
            assert partial == read.partial()
        assert np.array_equal(read.scale(), scale[: t + 1], equal_nan=True)
        partial = None if np.isnan(outcomes.partial[t]) else float(outcomes.partial[t])  # type: ignore[index]
        assert read.partial() == partial
        assert read.naive("ramp", 2).tolist() == [2.0 * s + 1 for s in range(t + 1)]
        assert read.naive("level", 1).tolist() == [0.25] * (t + 1)
        read._answered(np.array([t, -t], dtype=np.float32))
        origins, _ = read.known(1)
        assert read.own(1).tolist() == origins.astype(np.float32).tolist()
        assert read.own(2).dtype == np.float32
    assert read.naives() == feeds.NAIVES and read.seed == 7 and read.horizons == (1, 2)


def test_the_schedule_names_the_calendar_s_next_sessions_and_the_days_between(
    week_panel: Panel,
) -> None:
    head, sent = feeds.card(week_panel)
    read = History(head)
    for row in sent[:5]:
        read._take(row)
    # The 27th is followed by the early close of the 29th, Thanksgiving left out, then Monday.
    early, monday = read.schedule()
    assert early == Session(date(2024, 11, 29), *feeds.calendar(date(2024, 11, 29))[1:], 2)
    assert monday.day == date(2024, 12, 2) and monday.days == 3
    assert early.close - early.open == 210 * 60 * 10**9


def test_what_a_forecaster_reads_is_read_only(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    read = History(head)
    read._take(sent[0])
    for view in (
        read.bars(feeds.TARGET),
        read.today(feeds.TARGET),
        read.daily("BBB.XNAS")[1],
        read.extended(feeds.TARGET)[1],
        read.signal(TAPE_ID, "level"),
        read.known(1)[1],
        read.scale(),
        read.naive("level", 1),
        read.decisions,
    ):
        with pytest.raises(ValueError, match="read-only"):
            view[...] = 0


def test_a_name_the_panel_does_not_hold_is_refused_naming_what_it_holds(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    read = History(head)
    read._take(sent[0])
    for call, wanted in (
        (lambda: read.bars("ZZZ"), "ZZZ is no instrument of the panel"),
        (lambda: read.daily("AAA.XNAS"), "AAA.XNAS is no daily instrument"),
        (lambda: read.extended("BBB.XNAS"), "BBB.XNAS is no instrument of the panel's extended"),
        (lambda: read.basis("ZZZ"), "ZZZ is no instrument of the panel"),
        (lambda: read.signal(TAPE_ID, "nothing"), "is no signal of the panel"),
        (lambda: read.known(3), "h = 3 is no declared horizon"),
        (lambda: read.naive("missing", 1), "missing is no naive member"),
    ):
        with pytest.raises(KeyError, match=wanted):
            call()
    with pytest.raises(ValueError, match="0 complete sessions lie before today"):
        read.session(feeds.TARGET, 1)
    with pytest.raises(ValidationError, match="'nothing' is not a quantity"):
        read.quantity("nothing", {})
    with pytest.raises(ValidationError, match="quantity.params.grid: 7m is not a whole number"):
        read.quantity("realised_variance", {**RV, "grid": "7m"})
    assert read.partial() is None


def test_a_signal_quantity_reads_the_signals_sent(week_panel: Panel) -> None:
    head, sent = feeds.card(week_panel)
    read = History(head)
    for row in sent:
        read._take(row)
    params = {"name": TAPE_ID, "field": "level", "support": "real"}
    origins, values, partial = read.quantity("signal", params, 1)
    assert origins.tolist() == list(range(len(sent) - 1))
    assert values.tolist() == [float(n) for n in range(1, len(sent))]
    assert partial == float(len(sent) - 1)


def test_buffers_grow_past_their_first_size_and_outcomes_arriving_late_are_kept_in_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(histories, "INITIAL", 2)
    head, sent = feeds.hand(6)
    read = History(head)
    early = read.bars("X")
    late = replace(
        sent[3],
        known=Known(
            np.array([2, 0], dtype=np.int64),
            np.zeros(2, dtype=np.int64),
            np.array([7.0, 5.0]),
            np.full(2, sent[3].decision, dtype=np.int64),
        ),
    )
    for row in (*sent[:3], late, *sent[4:]):
        read._take(row)
    assert read.bars("X").shape == (6, 6, 5) and early.shape == (0, 6, 5)
    origins, y = read.known(1)
    assert origins.tolist() == sorted(origins.tolist())
    assert 7.0 in y.tolist() and 5.0 in y.tolist()
    assert len(read.days) == 6
