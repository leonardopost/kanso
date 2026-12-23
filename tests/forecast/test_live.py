"""The forecast of the sessions ahead: which forecaster answers, what it is handed of its
certification window, what its number is called, and what is recorded of it.

The workspace is `tests.forecast.lane`'s: one card of `AVERAGE`, whose answer is the mean of the
outcomes it knows, sixteen sessions held past its certification window, and the clock at the
evening of the last of them. Certificates are written and never struck, so a test states what
was certified. The readings of a panel alone — where a session stops short, how old an input is
— are asked of panels built by hand.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
import yaml
from nautilus_trader.model.data import Bar
from nautilus_trader.model.instruments import Instrument
from nautilus_trader.persistence.catalog import ParquetDataCatalog
from typer.testing import CliRunner

from kanso import hyp as hypotheses
from kanso.criteria.skill import score
from kanso.data import catalog
from kanso.data.closures import US_EQUITY
from kanso.data.loaders.points import bar_type, instrument_id, make_bar
from kanso.data.types import CorporateAction
from kanso.errors import Exit, PreconditionError
from kanso.forecast import baseline, live, runner, seal, targets
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast.panel import Daily, Panel
from kanso.forecast.targets import NO_STAMP, Bars, Signal
from kanso.hyp.registry import hypothesis_of
from kanso.research import align, forecasting, records
from kanso.state import StateStore
from kanso.workspace import find
from tests.cli.conftest import (
    HYP_ID,
    INSTRUMENT,
    SYMBOL,
    VENUE,
    at,
    fresh_cursors,
    no_ambient_credentials,
    write_hypothesis,
)
from tests.cli.test_forecast import FORECAST_ID, RESEARCH, write_forecast
from tests.forecast.lane import (
    AVERAGE,
    BLOCK,
    CARDED,
    CERTIFICATION,
    CERTIFIED,
    DAYS,
    LAST,
    NOW,
    WARMUP,
    WINDOWS,
    Edited,
    _held,
    begun,
    carded,
    cards,
    certify,
    clock,
    edited,
    ended,
    flipped,
    held,
    ns,
    registered,
)
from tests.forecast.panels import DAY, MINUTE, outside
from tests.forecast.panels import panel as slots
from tests.forecast.test_panel import ny
from tests.forecast.test_reference import made
from tests.screen.conftest import TAPE_ID, tape, tape_type

__all__ = ["_held", "clock", "fresh_cursors", "held", "no_ambient_credentials"]

ISSUED = "forecast_issued"
NONE = "no certificate of these bytes"


def given(root: Path, sha: str | None = None) -> live.Given:
    """One forecast of the sessions ahead."""
    with StateStore(root / "state.db") as store:
        return live.ahead(find(root), store, FORECAST_ID, sha)


def refused(root: Path, sha: str | None = None) -> PreconditionError:
    """The refusal of one, which records nothing."""
    before = recorded(root)
    with pytest.raises(PreconditionError) as caught:
        given(root, sha)
    assert recorded(root) == before
    assert caught.value.remedy
    return caught.value


def recorded(root: Path) -> list[dict[str, Any]]:
    """Every forecast the store holds, as it was written."""
    with StateStore(root / "state.db") as store:
        return [event.detail for event in store.events(kind=ISSUED)]


def met(root: Path) -> list[tuple[live.Met, ...]]:
    with StateStore(root / "state.db") as store:
        return [each for _, _, each in live.issued(find(root), store, FORECAST_ID)]


# --- the seal, over a whole panel ----------------------------------------------------------


def _published_later(root: Path, last: date) -> list[Any]:
    """One point of each series about the sealed window's `last` day, published after it: a slot
    bar, the day's daily bar fifteen minutes after the midnight it is stamped at, and the
    signal."""
    later = ny(date(2023, 10, 10), "10:10")
    name, ohlc = instrument_id(SYMBOL, VENUE), (50_000, 50_005, 49_995, 50_002)
    midnight = ny(last + timedelta(days=1), "00:00")
    [point] = tape(tape_type(root / "kanso_ext"), INSTRUMENT, [(later, 99.0, 1)], [ns(last, 13)])
    return [
        make_bar(bar_type(name, "30m"), ohlc, 100, 2, 0, ny(last, "15:30"), later),
        make_bar(bar_type(name, "1d"), ohlc, 100, 2, 0, midnight, midnight + 15 * MINUTE),
        point,
    ]


@pytest.mark.parametrize(
    "window", [CERTIFICATION, (date(2023, 9, 5), date(2023, 9, 25))], ids=["Friday", "Tuesday"]
)
def test_a_sealed_panel_is_the_panel_of_a_catalog_without_those_points(
    held: Path, monkeypatch: pytest.MonkeyPatch, window: tuple[date, date]
) -> None:
    """Sealed, the panel is array for array the one a catalog holding none of the window's points
    gives: its slot bars, its daily bars and its signal, and nothing published later about them.
    With nothing sealed it is the plain catalog's, sha and all."""
    ws = find(held)
    with StateStore(held / "state.db") as store:
        hyp = hypothesis_of(ws, store, FORECAST_ID)
    assert hyp.forecast is not None
    span = RESEARCH[0], LAST
    opens, closes = ny(window[0], "00:00"), ny(window[1] + timedelta(days=1), "00:00")

    def plain(gone: Any = None) -> Panel:
        source = Edited(catalog.open_catalog(ws), gone)
        assert hyp.forecast is not None
        return panels.build(source, hyp.forecast, span, resolution="30m", warmup=WARMUP)

    edited(monkeypatch, more=_published_later(held, window[1]))
    found = live._panel(ws, hyp, window, LAST, US_EQUITY)
    without = plain(lambda point: opens < point.ts_init <= closes)

    assert found.sha == without.sha
    assert found.missing_days == tuple(day for day in DAYS if window[0] <= day <= window[1])
    assert np.array_equal(found.daily[INSTRUMENT].stamps, without.daily[INSTRUMENT].stamps)
    assert found.sha != live._panel(ws, hyp, None, LAST, US_EQUITY).sha
    monkeypatch.undo()
    assert live._panel(ws, hyp, None, LAST, US_EQUITY).sha == plain().sha != found.sha


# --- when bytes are certified --------------------------------------------------------------


def standing(root: Path, sha: str | None = None) -> str | None:
    """Why the bytes `sha`, or the only ones carded, are not certified now."""
    with StateStore(root / "state.db") as store:
        pinned = hypothesis_of(find(root), store, FORECAST_ID)
        return live._standing(store, pinned, sha or cards(root)[-1].strategy_sha).reason


def test_when_bytes_are_certified(held: Path) -> None:
    """The newest certificate of the bytes stands while it is a pass on the objective, the block
    and the windows the file registered now states, whatever else of the file moved and whatever
    engine it was struck on."""
    assert standing(held) == NONE
    certify(held, "fail", plan=1)
    assert standing(held) == f"failed certification on {CERTIFIED.date()}"
    certify(held, plan=2, created_at=CERTIFIED + timedelta(hours=1), nautilus_version="1.230.0")
    assert standing(held) is None

    other = carded(held, AVERAGE.replace("-40:", "-30:"))
    assert standing(held, other) == NONE, "a certificate is of bytes, never of their hypothesis"
    sha = cards(held)[0].strategy_sha
    ended(held)
    registered(held, title="The same question, retitled")
    assert standing(held, sha) is None
    under = (
        "under another objective, another forecast block or other windows than fc_rv is "
        "registered with"
    )
    for change in (
        {"forecast": {**BLOCK, "horizons": [1]}},
        {"windows": {**WINDOWS, "certification": {"start": "2023-09-01", "end": "2023-09-27"}}},
        {"windows": {**WINDOWS, "research": {"start": "2023-01-03", "end": "2023-07-28"}}},
        {"objective": "skill_squared"},
    ):
        registered(held, **change)
        assert standing(held, sha) == f"passed on {CERTIFIED.date()}, {under}"
    registered(held)
    assert standing(held, sha) is None

    certify(held, "fail", sha=sha, plan=3, created_at=CERTIFIED + timedelta(hours=2))
    assert standing(held, sha) == f"failed certification on {CERTIFIED.date()}"


def test_a_certificate_that_names_no_file_certifies_nothing_now(held: Path) -> None:
    """One written before pins were recorded cannot say what question it answered."""
    certify(held, hypothesis_sha=None)

    assert "under another objective, another forecast block or other windows" in str(standing(held))


def test_a_sibling_s_certificate_of_the_same_bytes_certifies_nothing_here(held: Path) -> None:
    path = write_forecast(held, title="a sibling")
    sibling = {**yaml.safe_load(path.read_text("utf-8")), "id": "fc_rv_two"}
    directory = held / "hypotheses" / "fc_rv_two"
    directory.mkdir()
    (directory / "hypothesis.yaml").write_text(yaml.safe_dump(sibling), encoding="utf-8")
    with StateStore(held / "state.db") as store:
        hypotheses.add(find(held), store, directory / "hypothesis.yaml")
    certify(
        held,
        hyp_id="fc_rv_two",
        holdout={
            "window_start": str(CERTIFICATION[0]),
            "window_end": str(CERTIFICATION[1]),
            "look": 1,
            "lineage": ["fc_rv_two"],
        },
    )

    assert standing(held) == NONE


def test_bytes_carded_again_with_other_answers_are_not_the_certified_ones(held: Path) -> None:
    """Carded again and answering as they did, the bytes stay certified; answering otherwise, the
    certificate judged answers nobody would be handed, and a forecast of them is sealed again."""
    certify(held)
    sha = cards(held)[0].strategy_sha
    ended(held)
    begun(held, when=CARDED + timedelta(hours=1))
    assert [card.strategy_sha for card in cards(held)] == [sha, sha]
    assert standing(held) is None
    again = f"passed on {CERTIFIED.date()}, and was carded again since with other answers"
    with StateStore(held / "state.db") as store:
        kept = store.connection.execute("SELECT rowid, measured_sha FROM cards").fetchall()
        store.connection.execute("UPDATE cards SET measured_sha = NULL")
    assert standing(held) == again, "two cards that kept no answers answer nothing alike"
    with StateStore(held / "state.db") as store:
        store.connection.executemany(
            "UPDATE cards SET measured_sha = ? WHERE rowid = ?", [(sha, row) for row, sha in kept]
        )
    assert standing(held) is None

    flipped(held)

    assert standing(held) == again


# --- which forecaster ----------------------------------------------------------------------


def test_the_newest_certified_bytes_are_run_before_the_best(held: Path) -> None:
    """Research moves the best after a certificate, and the command stays on the bytes that were
    tested until others are; bytes whose newest certificate failed are not chosen for it, and say
    so where `--sha` names them; `--sha` names any."""
    first = cards(held)[0].strategy_sha
    second = carded(held, AVERAGE.replace("-40:", "-30:"))
    with StateStore(held / "state.db") as store:
        store.connection.execute("UPDATE hypotheses SET best_sha = ?", (second,))

    assert (given(held).chosen, given(held).record.strategy_sha) == ("best", second)
    assert given(held).best is None
    certify(held, "fail", sha=first)
    found = given(held)
    assert (found.chosen, found.record.strategy_sha, found.record.why) == ("best", second, [NONE])
    failed = given(held, first[:8]).record
    assert failed.why == [f"failed certification on {CERTIFIED.date()}"]
    certify(held, sha=first, plan=3, created_at=CERTIFIED + timedelta(minutes=30))
    found = given(held)
    assert (found.chosen, found.record.strategy_sha, found.best) == (
        "certified_bytes",
        first,
        second,
    )
    certify(held, sha=second, created_at=CERTIFIED + timedelta(hours=1))
    assert given(held).record.strategy_sha == second
    named = given(held, first[:8])
    assert (named.chosen, named.record.strategy_sha, named.best) == ("sha", first, second)
    assert named.record.certified is not None


# --- the origin ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("now", "last"),
    [
        ("2023-10-20T19:59:59+00:00", (date(2023, 10, 19), date(2023, 10, 18))),
        ("2023-10-20T20:00:00+00:00", (date(2023, 10, 20), date(2023, 10, 19))),
        ("2023-10-21T02:00:00+00:00", (date(2023, 10, 20), date(2023, 10, 19))),
        ("2023-10-23T13:00:00+00:00", (date(2023, 10, 20), date(2023, 10, 19))),
        ("2023-11-24T17:59:00+00:00", (date(2023, 11, 22), date(2023, 11, 21))),
        ("2023-11-24T18:00:00+00:00", (date(2023, 11, 24), date(2023, 11, 22))),
        ("2023-12-25T21:00:00+00:00", (date(2023, 12, 22), date(2023, 12, 21))),
    ],
    ids=["open", "close", "evening", "weekend", "early-open", "early-close", "holiday"],
)
def test_the_last_session_to_close(now: str, last: tuple[date, date]) -> None:
    """By the market's own hours: never a session in progress, and an early close from its own."""
    assert live._last_closed(US_EQUITY, datetime.fromisoformat(now)) == last


def test_a_horizon_is_the_session_a_card_counts_on_the_calendar_as_it_stands() -> None:
    """A day the exchanges closed by order is no session ahead, though the schedule published in
    advance names it; an early close is the session's close; a naive with no forecast at the
    origin has none beside the answer; and no session is named past the calendar's span."""
    assert live._sessions_after(US_EQUITY, date(2025, 1, 8), 2) == [
        date(2025, 1, 10),
        date(2025, 1, 13),
    ]
    reference: Any = SimpleNamespace(
        horizons=(1, 2), naives={"last_value": np.array([[1.0, 2.0], [np.nan, 0.5]])}
    )
    ahead_of = live._sessions_after(US_EQUITY, date(2024, 11, 27), 2)
    one, two = (
        live._horizon(US_EQUITY, ahead_of, reference, "last_value", n, 0.25) for n in (0, 1)
    )
    assert (one.session, one.naive_value, two.naive_value) == (date(2024, 11, 29), None, 0.5)
    assert (one.opens_at, one.closes_at) == (
        datetime(2024, 11, 29, 14, 30, tzinfo=UTC),
        datetime(2024, 11, 29, 18, tzinfo=UTC),
    )
    assert (two.session, two.closes_at) == (
        date(2024, 12, 2),
        datetime(2024, 12, 2, 21, tzinfo=UTC),
    )
    with pytest.raises(PreconditionError, match=f"holds its closes only to {US_EQUITY.last}"):
        live._sessions_after(US_EQUITY, US_EQUITY.last - timedelta(days=3), 3)


def hand_made(stamped: Any, lead: int = 10) -> Panel:
    """A panel of sessions of six five-minute slots, each bar of `stamped[s]` a slot it holds,
    the first session its warmup."""
    bar = (100.0, 101.0, 99.0, 100.0)
    rows = [[bar if k in row else None for k in range(6)] for row in stamped]
    bars = slots(rows, lead=lead * MINUTE, lengths=[6] * len(rows))
    empty = tuple(n for n, row in enumerate(stamped) if not row)
    return made(bars, 1, missing=empty)


WHOLE = range(6)


def test_a_session_cut_short() -> None:
    """Ten minutes before the close is a session's decision, and its last two slots come after.
    One that stops at the decision is short whatever research held; one that stops a slot past it
    is short where no scored origin did, and not where one did — which takes nothing from the
    first rule, where a scored origin itself stops at its decision."""
    stops = [WHOLE, WHOLE, WHOLE, range(4), range(5), [], WHOLE]
    panel = hand_made(stops)
    scored = np.array([False, True, True, False, False, False, False])

    assert live._short(panel, scored).tolist() == [False, False, False, True, True, False, False]
    lax = hand_made([WHOLE, range(5), WHOLE, range(4), range(5), [], WHOLE])
    assert live._short(lax, scored).tolist() == [False, False, False, True, False, False, False]
    halted = hand_made([WHOLE, range(4), WHOLE, range(4), range(5), [], WHOLE])
    assert live._short(halted, scored).tolist() == [False, True, False, True, False, False, False]
    nothing_scored = np.zeros(7, dtype=bool)
    assert live._short(panel, nothing_scored).tolist() == live._short(panel, scored).tolist()


@pytest.mark.parametrize(
    ("before", "origin", "day", "why"),
    [
        (WHOLE, [], 4, "no bar of its session (the newest session it reads a bar of is {3})"),
        (WHOLE, [4, 5], 4, "no bar by its decision at 14:50Z"),
        (WHOLE, range(3), 4, "no bar after its decision at 14:50Z"),
        (
            WHOLE,
            range(5),
            4,
            "its last bar is 5 minute(s) before the close, and no scored research session's was "
            "more than 0",
        ),
        ([], WHOLE, 3, "no bar of its session (the newest session it reads a bar of is {2})"),
        (range(4), WHOLE, 3, "no bar after its decision at 14:50Z"),
        ([4, 5], WHOLE, None, ""),
        (WHOLE, WHOLE, None, ""),
    ],
)
def test_what_an_origin_must_hold(before: Any, origin: Any, day: int | None, why: str) -> None:
    """The origin and the session before it, as a card's own scored set asks of an origin, and
    the refusal says which of them lacks what."""
    panel = hand_made([WHOLE, WHOLE, WHOLE, before, origin])
    scored = np.array([False, True, True, False, False])
    short = live._short(panel, scored)
    if day is None:
        live._held_whole(panel, scored, short)
        return

    with pytest.raises(PreconditionError) as caught:
        live._held_whole(panel, scored, short)

    assert caught.value.message == (
        f"{panel.target} is not held whole on {panel.days[day]}: {why.format(*panel.days)}, and a "
        "forecast from an older session would pass for today's"
    )
    assert str(caught.value.remedy).startswith(
        "run `kanso data sync` once the source has published the session"
    )


def test_an_origin_whose_trade_date_lacks_a_stretch_is_not_held_whole() -> None:
    """The panel says which sessions those are, for a target that reads whole trade dates; the
    refusal says so, and not that a session stopped short."""
    whole = hand_made([WHOLE] * 5)
    scored = np.array([False, True, True, False, False])
    cut = np.arange(5) == 3

    with pytest.raises(PreconditionError) as caught:
        live._held_whole(replace(whole, missing=cut, clipped=cut), scored, np.zeros(5, dtype=bool))

    assert caught.value.message == (
        f"{whole.target} is not held whole on {whole.days[3]}: no bar in a stretch of its trade "
        "date the market trades outside regular hours, and a forecast from an older session would "
        "pass for today's"
    )


def test_the_age_of_bars_outside_the_sessions() -> None:
    """Fresh where the evening before or this morning printed one, and as old as the sessions
    since the last one otherwise."""
    bars = slots([[(100.0, 101.0, 99.0, 100.0)] * 6] * 6)
    level = (100.0, 101.0, 99.0, 100.0)
    printed = [
        (int(bars.closes[0]) + 1, level),
        (int(bars.opens[2]), level),
        (int(bars.closes[5]) - 2 * DAY + 1, level),
    ]
    held = outside(bars, printed[:2])
    panel = replace(made(held, 1), bars={"AAA.XNAS": held, "BBB.XNAS": outside(bars, printed)})

    first, second = (
        each
        for each in live._inputs(panel, "5m", np.array([False, True, True, False, False, False]))
        if each.name.endswith("outside regular hours")
    )

    assert (first.name, first.sessions, first.scored_on) == (
        "AAA.XNAS 5m outside regular hours",
        3,
        0,
    )
    assert first.published_at == datetime.fromtimestamp(printed[1][0] // 10**9, UTC)
    assert (second.name, second.sessions) == ("BBB.XNAS 5m outside regular hours", 1)
    assert live._stale(first) == (
        "AAA.XNAS 5m outside regular hours is 3 session(s) old, and no scored research origin "
        "read one older than 0"
    )


def test_the_age_of_each_input() -> None:
    """In sessions, beside the oldest it was at a scored origin: a minute bar of today, a daily
    bar of yesterday's session stamped at midnight and last evening's signal are fresh; an
    instrument holding a bar of today by its decision is fresh though its newest bar handed over
    is yesterday's last, after yesterday's decision; one that printed nothing today is a session
    old however late it printed yesterday, and one that printed nothing today or the session
    before is two; a signal that stopped ten sessions ago is ten old; one never printed has no
    age."""
    count, scored = 30, np.arange(30) < 15
    bars = slots([[(100.0, 101.0, 99.0, 100.0)] * 6] * count)
    at = bars.decisions
    midnight = (bars.opens // DAY + 1) * DAY
    stopped = np.where(np.arange(count) < 20, at - MINUTE, at[19] - MINUTE)
    begins = np.where(np.arange(count) < 20, NO_STAMP, at - MINUTE)

    def holding(sessions: int) -> Bars:
        """The target's bars on its first `sessions` sessions, and none after."""
        kept = np.arange(count) < sessions
        return Bars(
            **{
                **{name: getattr(bars, name) for name in ("opens", "closes", "decisions", "slot")},
                "ohlcv": np.where(kept[:, None, None], bars.ohlcv, np.nan),
                "stamps": np.where(kept[:, None], bars.stamps, NO_STAMP),
                "through": bars.through,
            }
        )

    blank = np.zeros(count)
    panel = replace(
        made(bars, 1),
        bars={
            made(bars, 1).target: bars,
            "BBB.XNAS": holding(28),
            "CCC.XNAS": holding(count),
            "DDD.XNAS": holding(29),
        },
        daily={
            "AAA.XNAS": Daily(
                np.zeros((count, 5)), midnight, np.searchsorted(midnight, at, side="right")
            )
        },
        signals={
            ("evening", "level"): Signal(blank, np.concatenate([[NO_STAMP], bars.closes[:-1]])),
            ("evening", "flag"): Signal(blank, np.concatenate([[NO_STAMP], bars.closes[:-1]])),
            ("stopped", "level"): Signal(blank, stopped),
            ("begins", "level"): Signal(blank, begins),
            ("never", "level"): Signal(blank, np.full(count, NO_STAMP)),
        },
    )

    found = {each.name: each for each in live._inputs(panel, "5m", scored)}

    ages = {name: (each.sessions, each.scored_on) for name, each in found.items()}
    assert ages == {
        "BBB.XNAS 5m": (2, 0),
        "CCC.XNAS 5m": (0, 0),
        "DDD.XNAS 5m": (1, 0),
        "AAA.XNAS 1d": (0, 0),
        "evening": (0, 0),
        "stopped": (10, 0),
        "begins": (0, None),
        "never": (None, None),
    }
    assert found["stopped"].published_at == datetime.fromtimestamp(stopped[-1] // 10**9, UTC)
    last = int(bars.stamps[27].max())
    assert last > at[27], "the newest bar handed over is the close of the last session it holds"
    assert found["BBB.XNAS 5m"].published_at == datetime.fromtimestamp(last // 10**9, UTC)
    newest = int(bars.stamps[28].max())
    assert newest > at[28] and found["DDD.XNAS 5m"].published_at == datetime.fromtimestamp(
        newest // 10**9, UTC
    ), "printed after yesterday's decision, and read first by today's, and still a session old"
    assert found["never"].published_at is None
    said = [live._stale(each) for each in found.values()]
    older = "session(s) old, and no scored research origin read one older than 0"
    assert [each for each in said if each] == [
        f"BBB.XNAS 5m is 2 {older}",
        f"DDD.XNAS 5m is 1 {older}",
        f"stopped is 10 {older}",
    ]


def test_an_input_research_read_and_the_origin_has_none_of_is_stale() -> None:
    """Nothing published by the origin, where a scored origin had read some, is the oldest an
    input can be; where research read none of it either, nothing was judged on it."""
    bars = slots([[(100.0, 101.0, 99.0, 100.0)] * 6] * 4)
    stamps = np.array([NO_STAMP, int(bars.decisions[1]), NO_STAMP, NO_STAMP])
    panel = replace(made(bars, 1), signals={("feed", "level"): Signal(np.zeros(4), stamps)})

    [read] = live._inputs(panel, "5m", np.array([False, True, True, False]))

    assert (read.sessions, read.scored_on) == (None, 0)
    assert live._stale(read) == "feed has published nothing by this origin"


# --- one forecast, end to end --------------------------------------------------------------


@pytest.fixture
def ran(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[Any]]:
    """What every panel build, reference and stream from here on was asked and gave."""
    seen: dict[str, list[Any]] = {"panels": [], "references": [], "streams": []}
    build, strike, stream = panels.build, references.build, runner.stream

    def built(*args: Any, **options: Any) -> Any:
        seen["panels"].append((args, options, found := build(*args, **options)))
        return found

    def struck(*args: Any, **options: Any) -> Any:
        seen["references"].append((args, options, found := strike(*args, **options)))
        return found

    def streamed(*args: Any, **options: Any) -> Any:
        seen["streams"].append((args, options, found := stream(*args, **options)))
        return found

    monkeypatch.setattr(panels, "build", built)
    monkeypatch.setattr(references, "build", struck)
    monkeypatch.setattr(runner, "stream", streamed)
    return seen


def average(root: Path, shut: tuple[date, date] | None) -> float:
    """What `AVERAGE` answers at the last session held, struck here: the mean of the last forty
    sessions' variances known by its decision, of a panel with `shut`'s points left out."""
    ws = find(root)
    with StateStore(root / "state.db") as store:
        hyp = hypothesis_of(ws, store, FORECAST_ID)
    assert hyp.forecast is not None

    def inside(point: Any) -> bool:
        return shut is not None and ny(shut[0], "00:00") < point.ts_init <= ny(
            shut[1] + timedelta(days=1), "00:00"
        )

    source = Edited(catalog.open_catalog(ws), inside)
    span = RESEARCH[0], LAST
    panel = panels.build(source, hyp.forecast, span, resolution="30m", warmup=WARMUP)
    bars = panel.bars[INSTRUMENT]
    outcomes = targets.compute(targets.resolve(hyp.forecast), bars, panel.signals)
    known = outcomes.y[:, 0][outcomes.stamps[:, 0] <= bars.decisions[-1]]
    return float(np.float32(known[np.isfinite(known)][-40:].mean()))


def test_an_uncertified_forecast(held: Path, ran: dict[str, list[Any]]) -> None:
    """The best card's answer at the last session to close, over one panel that asks nothing of
    the certification window, labelled unproven and recorded as it was given."""
    found = given(held)

    record, [card] = found.record, cards(held)
    assert (found.chosen, found.best, found.repeated) == ("best", None, False)
    assert (record.strategy_sha, record.origin, record.issued_at) == (card.strategy_sha, LAST, NOW)
    assert record.decided_at == datetime(2023, 10, 20, 19, 30, tzinfo=UTC)
    assert record.certified is None and record.why == [NONE] and record.certificate is None
    assert record.sealed is not None
    seal = record.sealed
    assert (seal.start, seal.end, seal.sessions, seal.since) == (*CERTIFICATION, 19, 16)
    assert record.missing == record.cut_short == []
    assert [(each.name, each.sessions, each.scored_on) for each in record.inputs] == [
        (f"{INSTRUMENT} 1d", 0, 0),
        (TAPE_ID, 0, 0),
    ]
    assert record.unproven is not None
    first, second = record.unproven
    assert (first.h, first.session, second.h, second.session) == (
        1,
        date(2023, 10, 23),
        2,
        date(2023, 10, 24),
    )
    assert first.opens_at == datetime(2023, 10, 23, 13, 30, tzinfo=UTC)
    assert second.closes_at == datetime(2023, 10, 24, 20, tzinfo=UTC)

    [(asked, _, panel)] = ran["panels"]
    assert asked[2] == (RESEARCH[0], LAST) and panel.sha == record.panel_sha
    [(_, options, reference)] = ran["references"]
    assert options["window"] == RESEARCH, "the reference is struck on research alone"
    [(_, _, result)] = ran["streams"]
    with StateStore(held / "state.db") as store:
        reading = records.measurement_of(store, card)
    assert reading is not None and reading.reference is not None
    assert [each.naive for each in record.unproven] == list(reading.reference.strongest)
    for column, each in enumerate(record.unproven):
        assert each.value == float(result.run.forecasts[-1, column])
        assert each.naive_value == float(reference.naives[each.naive][-1, column])
    assert first.value == average(held, CERTIFICATION) != average(held, None)
    assert recorded(held) == [record.model_dump(mode="json")]


def queried(patch: pytest.MonkeyPatch) -> list[tuple[type, int, int]]:
    """Every query for points the engine's own store answers from here on, its class and span;
    the definitions alone are asked for with no span."""
    asked: list[tuple[type, int, int]] = []
    query = ParquetDataCatalog.query

    def spied(self: Any, data_cls: type, *args: Any, **options: Any) -> Any:
        if not issubclass(data_cls, Instrument):
            asked.append((data_cls, options["start"], options["end"]))
        return query(self, data_cls, *args, **options)

    patch.setattr(ParquetDataCatalog, "query", spied)
    return asked


def test_neither_command_asks_the_store_for_a_sealed_instant(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whatever opens the catalog and by whatever route: every query that reaches the engine's
    own store, of a forecast of bytes not certified and of what it has met, ends before the window
    opens or starts after it ends, but the one for corporate actions. Once the bytes are certified
    the window is asked for."""
    asked = queried(monkeypatch)
    opens, closes = (
        ny(CERTIFICATION[0], "00:00"),
        ny(CERTIFICATION[1] + timedelta(days=1), "00:00"),
    )

    def inside() -> set[type]:
        return {each for each, start, end in asked if start <= closes and end > opens}

    given(held)
    assert inside() == {CorporateAction}
    assert {each for each, _, end in asked if end <= opens} > {Bar}
    assert {each for each, start, _ in asked if start > closes} > {Bar}
    asked.clear()
    met(held)
    assert inside() == {CorporateAction} and asked
    certify(held)
    given(held)
    assert inside() > {CorporateAction, Bar}


def test_the_same_run_twice_is_one_record_and_a_changed_one_is_two(held: Path, clock: Any) -> None:
    """Asked again an hour later with nothing changed, the forecast is the one first given, at
    the instant it was first given. Asked after a pass it is another: certified, on the whole
    history, beside the first, which keeps the label it was given under."""
    first = given(held)
    clock(NOW + timedelta(hours=1))
    again = given(held)

    assert (again.repeated, again.record) == (True, first.record)
    [kept] = recorded(held)

    certify(held)
    proven = given(held)

    record = proven.record
    assert (proven.chosen, proven.repeated) == ("certified_bytes", False)
    assert record.unproven is None and record.why == [] and record.sealed is None
    assert record.certificate is not None
    assert (record.certificate.verdict, record.certificate.plan_version) == ("pass", 2)
    assert record.certified is not None
    assert record.certified[0].value == average(held, None)
    assert record.panel_sha != first.record.panel_sha
    assert recorded(held) == [kept, record.model_dump(mode="json")]


def test_a_certified_forecaster_on_a_stale_or_undeclared_input_is_unproven(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Research once read the signal three sessions old. An origin reading it so is certified;
    one reading it four old is not, and neither is one whose daily bars nobody declared the
    publication of, though nothing is withheld from either. A dataset of unknown publication the
    panel does not read takes nothing away."""
    certify(held)

    def silent(point: Any, stopped: date) -> bool:
        """The signal's points over four days of March, and from `stopped` on."""
        if isinstance(point, Bar):
            return False
        spell = ns(date(2023, 3, 7)) <= point.ts_init < ns(date(2023, 3, 10))
        return spell or point.ts_init >= ns(stopped)

    edited(monkeypatch, lambda point: silent(point, date(2023, 10, 18)))
    oldest = given(held).record
    edited(monkeypatch, lambda point: silent(point, date(2023, 10, 17)))
    stale = given(held).record

    assert oldest.certified is not None
    assert [(each.sessions, each.scored_on) for each in oldest.inputs] == [(0, 0), (3, 3)]
    assert stale.certified is None and stale.sealed is None and stale.unproven is not None
    assert stale.why == [
        f"{TAPE_ID} is 4 session(s) old, and no scored research origin read one older than 3"
    ]
    monkeypatch.undo()

    [manifest] = (held / "catalog" / "manifests").glob("*-bar-1d-*.yaml")
    document = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    unknown = {**document, "publication": "unknown"}
    unread = {**unknown, "resolution": "5m", "dataset_id": manifest.stem.replace("-1d-", "-5m-")}
    (manifest.parent / f"{unread['dataset_id']}.yaml").write_text(yaml.safe_dump(unread), "utf-8")
    manifest.write_text(yaml.safe_dump(unknown), encoding="utf-8")
    undeclared = given(held).record
    assert undeclared.certified is None and undeclared.sealed is None
    assert undeclared.why == [f"{manifest.stem}: nobody declared when its points became public"]


def test_one_flipped_bit_of_the_card_gives_no_forecast(held: Path) -> None:
    flipped(held)

    assert "does not reproduce its card" in refused(held).message


@pytest.mark.parametrize(
    ("answer", "said"),
    [
        ("[float('nan'), 0.0001]", "answered nan at 2023-10-20 for 1 session(s) ahead"),
        ("[0.0001, -1.0]", "answered -1.0 at 2023-10-20 for 2 session(s) ahead"),
    ],
)
def test_an_answer_outside_the_domain_at_the_origin_alone_gives_none(
    held: Path, answer: str, said: str
) -> None:
    """The runner asks the loss's domain of scored origins, and the last is never one of them."""
    last = f"    if history.day.isoformat() == '{LAST}':\n        return {answer}\n"
    other = AVERAGE.replace("-40:", "-5:")
    sha = carded(held, other.replace("    return answers", f"{last}    return answers"))

    error = refused(held, sha)

    assert said in error.message
    assert "inside the qlike loss's domain, f > 0; none of its horizons is given" in error.message


@pytest.mark.parametrize(
    ("gone", "said"),
    [
        (
            lambda ts: ts >= ns(date(2023, 10, 18)),
            f"on {LAST}: no bar of its session (the newest session it reads a bar of is "
            "2023-10-17)",
        ),
        (lambda ts: ts > ns(LAST, 19.5), f"on {LAST}: no bar after its decision at 19:30Z"),
        (
            lambda ts: ns(date(2023, 10, 19)) <= ts < ns(LAST),
            "on 2023-10-19: no bar of its session (the newest session it reads a bar of is "
            "2023-10-18)",
        ),
    ],
    ids=["not loaded for days", "loaded at the decision", "the session before it"],
)
def test_an_origin_that_is_not_held_is_refused(
    held: Path, monkeypatch: pytest.MonkeyPatch, gone: Any, said: str
) -> None:
    """Never an older session in its place, and a catalog left behind says how far."""
    edited(monkeypatch, lambda point: isinstance(point, Bar) and gone(point.ts_init))

    error = refused(held)

    assert f"{INSTRUMENT} is not held whole {said}" in error.message
    assert "kanso data sync" in str(error.remedy)


def test_sessions_lacking_since_research_are_named(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hole and a half day behind the origin refuse nothing and are said, the sealed window's
    own sessions left out of both. One behind the research window is the card's, and no news: asked
    of a forecaster that reads nothing, since one that read the hole would answer otherwise."""
    holes = (date(2021, 6, 8), date(2023, 9, 12), date(2023, 10, 11))
    halves = (date(2021, 6, 15), date(2023, 10, 16))

    def gone(point: Any) -> bool:
        day = live._moment(point.ts_init).date()
        late = day in halves and point.ts_init > ns(day, 19.5)
        return point.bar_type.spec.step == 30 and (day in holes or late)

    level = "def forecast(history, state, config):\n    return [0.0002] * len(history.horizons)\n"
    sha = carded(held, level)
    edited(monkeypatch, lambda point: isinstance(point, Bar) and gone(point))

    record = given(held, sha).record

    assert (record.missing, record.cut_short) == ([holes[2]], [halves[1]])


def test_an_origin_in_the_sealed_window_is_refused_before_a_point_is_read(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """The last session to close inside the window, or the one before it, from the window's first
    session to the one after its last: nothing is built, the store is asked for no point, and the
    refusal names the sessions that lie in it. The second session after it is answered, and so is
    a session inside it once the bytes are certified. What a forecast of the session before the
    window met in it is sealed."""
    monkeypatch.setattr(panels, "build", _never)
    asked = queried(monkeypatch)
    for day, said in (
        (1, "the last session to close, 2023-09-01, lies"),
        (15, "the last session to close, 2023-09-15, and the one before it, 2023-09-14, lie"),
        (28, "the last session to close, 2023-09-28, and the one before it, 2023-09-27, lie"),
        (29, "the session before the last to close, 2023-09-28, lies"),
    ):
        clock(datetime(2023, 9, day, 21, tzinfo=UTC))
        error = refused(held)
        assert error.message == (
            f"{said} in the certification window 2023-09-01..2023-09-28, which "
            f"{FORECAST_ID}@{cards(held)[0].strategy_sha[:7]} may not read before it is certified "
            "on it"
        )
        assert error.remedy == (
            "ask again once 2023-10-02 has closed; or certify the bytes with `kanso cert run "
            f"{FORECAST_ID}`, which reads the certification window and counts a look at it"
        )
    assert asked == []
    monkeypatch.undo()

    clock(datetime(2023, 10, 2, 21, tzinfo=UTC))
    after = given(held).record
    assert after.sealed is not None and after.sealed.since == 2
    clock(datetime(2023, 8, 31, 21, tzinfo=UTC))
    ahead = given(held).record
    assert (ahead.origin, ahead.sealed, ahead.why) == (date(2023, 8, 31), None, [NONE])
    clock(datetime(2023, 9, 1, 21, tzinfo=UTC))
    assert [[each.state for each in one] for one in met(held)] == [
        ["open", "open"],
        ["sealed", "open"],
    ]
    certify(held)
    clock(datetime(2023, 9, 15, 21, tzinfo=UTC))
    inside = given(held).record
    assert inside.certified is not None and inside.origin == date(2023, 9, 15)


def _never(*args: Any, **options: Any) -> Any:
    raise AssertionError("read before it was refused")


def test_a_session_past_the_calendar_is_never_answered_from_the_last_it_holds(
    held: Path, clock: Any
) -> None:
    """Past the span the calendar holds closes for, no session can be named the last to close."""
    clock(datetime(2027, 10, 1, 21, tzinfo=UTC))

    assert "the calendar holds its closes only to 2027-09-06" in refused(held).message


def test_what_has_no_forecaster_to_run_is_refused(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No definition to read a calendar off, re-pinned to other windows or another objective since
    it was carded, no card kept, ended, no forecast block, or a draft: each refused with the way
    out."""
    sha = cards(held)[0].strategy_sha
    monkeypatch.setattr(live, "current_definitions", lambda ws: {})
    assert "holds no definition for DEMO.SIM" in refused(held).message
    monkeypatch.undo()

    ended(held)
    moved = {**WINDOWS, "certification": {"start": "2023-09-01", "end": "2023-09-27"}}
    for change in ({"windows": moved}, {"objective": "skill_squared"}):
        registered(held, **change)
        error = refused(held, sha)
        assert error.message == (
            f"{FORECAST_ID}@{sha[:7]} was carded under another objective, another forecast block "
            f"or other windows than {FORECAST_ID} is registered with"
        )
        assert f"kanso research begin {FORECAST_ID}" in str(error.remedy)

    assert refused(held).message == (
        f"{FORECAST_ID} has kept no card, so there is no forecaster to run"
    )
    with StateStore(held / "state.db") as store:
        hypotheses.retire(find(held), store, FORECAST_ID)
    error = refused(held)
    assert error.message.startswith(f"{FORECAST_ID} is retired, and a forecast is given for")
    assert f"kanso hyp resume {FORECAST_ID}" in str(error.remedy)
    assert at(CliRunner(), held, "hyp", "add", write_hypothesis(held)).exit_code == Exit.OK
    with (
        StateStore(held / "state.db") as store,
        pytest.raises(PreconditionError, match="states no forecast block, so it has no") as caught,
    ):
        live.ahead(find(held), store, HYP_ID)
    assert "kanso hyp show" in str(caught.value.remedy)
    added = write_forecast(held, title="never classified")
    draft = {**yaml.safe_load(added.read_text("utf-8")), "id": "fc_draft"}
    (held / "hypotheses" / "fc_draft").mkdir()
    (held / "hypotheses" / "fc_draft" / "hypothesis.yaml").write_text(yaml.safe_dump(draft))
    with StateStore(held / "state.db") as store:
        hypotheses.add(find(held), store, held / "hypotheses" / "fc_draft" / "hypothesis.yaml")
        with pytest.raises(PreconditionError, match="fc_draft is draft, and a forecast") as caught:
            live.ahead(find(held), store, "fc_draft")
    assert "kanso classify fc_draft" in str(caught.value.remedy)


def test_a_forecast_that_cannot_be_recorded_is_not_given(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(self: StateStore, kind: str, subject: str, detail: Any = None) -> int:
        raise OSError("no space left on device")

    monkeypatch.setattr(StateStore, "event", full)

    with pytest.raises(OSError, match="no space left"):
        given(held)
    assert recorded(held) == []


# --- what a recorded forecast met ----------------------------------------------------------


def test_a_session_closed_by_order_is_none_of_the_sessions_ahead(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """The forecaster is handed the schedule as published in advance, which names a session the
    exchanges later closed by order, and which printed nothing; the forecast names the session its
    horizon is scored on, and `issued` scores and prints that one."""
    closed, calendar = date(2023, 10, 19), panels._calendar

    def ordered(definition: Any, target: str) -> Any:
        found = calendar(definition, target)
        return replace(found, closures=found.closures | {closed}, ordered=found.ordered | {closed})

    monkeypatch.setattr(panels, "_calendar", ordered)
    edited(
        monkeypatch, lambda point: isinstance(point, Bar) and ns(closed) <= point.ts_init < ns(LAST)
    )
    clock(datetime(2023, 10, 18, 21, tzinfo=UTC))
    record = given(held).record
    assert [each.session for each in record.horizons] == [LAST, date(2023, 10, 23)]
    assert record.horizons[0].closes_at == datetime(2023, 10, 20, 20, tzinfo=UTC)
    clock(NOW)
    [(one, two)] = met(held)
    assert (one.state, two.state) == ("known", "open")
    listed = at(CliRunner(), held, "forecast", "issued", FORECAST_ID)
    assert f"unproven h 1 {LAST} · " in listed.stdout


def test_what_was_met_is_read_through_the_seal_of_the_bytes_given(held: Path, clock: Any) -> None:
    """Two forecasts under one file from the session before the window, by bytes certified and by
    bytes that are not: what the first met in the window is known, and what the second met there
    is sealed."""
    first = cards(held)[0].strategy_sha
    other = carded(held, AVERAGE.replace("-40:", "-30:"))
    certify(held, sha=other)
    clock(datetime(2023, 8, 31, 21, tzinfo=UTC))
    assert given(held, other[:8]).record.certified is not None
    assert given(held, first[:8]).record.unproven is not None
    clock(NOW)

    assert [[each.state for each in one] for one in met(held)] == [
        ["known", "known"],
        ["sealed", "sealed"],
    ]


def test_what_a_recorded_forecast_met(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """A session not yet closed is open; one held whole has its outcome and its losses, the
    arithmetic a card is scored with; one reached through a hole or a half day is missing; and
    once the file seals the days a forecast reaches, they are sealed again."""
    clock(datetime(2023, 10, 10, 21, tzinfo=UTC))
    early = given(held).record
    clock(NOW)
    last = given(held).record
    ws = find(held)
    with StateStore(held / "state.db") as store:
        listed = live.issued(ws, store, FORECAST_ID)
    assert [record for _, record, _ in listed] == [early, last]
    (_, _, (one, two)), (_, _, pending) = listed
    assert [each.state for each in pending] == ["open", "open"]
    assert pending[0] == live.Met(1, "open")
    assert (one.h, one.state, two.h, two.state) == (1, "known", 2, "known")

    half = date(2023, 10, 12)
    for gone, states in (
        (lambda ts: ns(half) <= ts < ns(half + timedelta(days=1)), ["known", "missing"]),
        (lambda ts: ns(half, 19.5) < ts < ns(half + timedelta(days=1)), ["known", "missing"]),
        (lambda ts: ns(date(2023, 10, 11)) <= ts < ns(half), ["missing", "missing"]),
    ):
        edited(monkeypatch, lambda point, gone=gone: isinstance(point, Bar) and gone(point.ts_init))
        found, _ = met(held)
        assert [each.state for each in found] == states
        assert found[1] == live.Met(2, "missing")
    monkeypatch.undo()

    ended(held)
    later = {"start": "2023-10-12", "end": "2023-10-17"}
    registered(
        held, windows={**WINDOWS, "certification": later, "forward": {"start": "2023-10-18"}}
    )
    again, still = met(held)
    assert [each.state for each in again] == ["known", "sealed"]
    assert again[1] == live.Met(2, "sealed")
    assert [each.state for each in still] == ["open", "open"]


def test_a_forecast_of_whole_trade_dates_from_its_card_to_what_it_met(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """DEMO's range over whole trade dates, registered, carded, forecast and met through the
    commands' own path. A session's outcome stays open the evening its session closed, and is
    known once the next has: its high is one the evening printed. Without that evening's bars the
    session is missing."""
    name = instrument_id(SYMBOL, VENUE)
    kind = bar_type(name, "30m")
    evenings = [
        make_bar(kind, (cents, cents + 60, cents - 60, cents), 100, 2, 0, stamp, stamp)
        for n, day in enumerate(DAYS)
        for clocked_at in ("08:30", "20:00")
        for cents, stamp in [(10_000 + n, ny(day, clocked_at))]
    ]

    def reading(points: list[Any]) -> None:
        for reader in (seal, baseline, forecasting):
            monkeypatch.setattr(
                reader, "open_catalog", lambda ws: Edited(catalog.open_catalog(ws), more=points)
            )

    ended(held)
    target = {"instrument": INSTRUMENT, "quantity": "range", "params": {"hours": "all"}}
    registered(
        held,
        forecast={
            **BLOCK,
            "target": target,
            "panel": {**BLOCK["panel"], "extended": [INSTRUMENT]},
        },
    )
    begins = at(CliRunner(), held, "research", "begin", FORECAST_ID)
    assert begins.exit_code == Exit.PRECONDITION
    assert f"holds no bar of it outside regular hours from {DAYS[0]}" in begins.output
    reading(evenings)
    begun(held)
    clock(datetime(2023, 10, 17, 21, tzinfo=UTC))
    early = given(held).record
    assert early.origin == date(2023, 10, 17)
    assert f"{INSTRUMENT} 30m outside regular hours" in {each.name for each in early.inputs}
    clock(datetime(2023, 10, 18, 21, tzinfo=UTC))
    given(held)
    clock(NOW)
    found, later = met(held)

    assert [each.state for each in found] == ["known", "known"]
    # Friday the 20th closed an hour ago, and its evening is still to print.
    assert [each.state for each in later] == ["known", "open"]
    traded = Edited(catalog.open_catalog(find(held)), more=evenings).query(
        Bar,
        identifiers=[str(kind)],
        start=ny(date(2023, 10, 17), "20:00") + 1,
        end=ny(date(2023, 10, 18), "20:00"),
    )
    assert len(traded) == 15, "thirteen of the session, one before it and one after"
    high, low = (max(float(b.high) for b in traded), min(float(b.low) for b in traded))
    assert found[0].outcome == pytest.approx(np.log(high / low) ** 2 / targets.PARKINSON, rel=1e-12)
    assert max(float(b.high) for b in traded if ny(DAYS[-3], "09:30") < b.ts_init) == high
    gone = ny(date(2023, 10, 18), "20:00")
    reading([each for each in evenings if each.ts_init != gone])
    assert [[each.state for each in one] for one in met(held)] == [
        ["missing", "missing"],
        ["missing", "open"],
    ]


def test_a_recorded_forecast_is_scored_as_a_card_is(held: Path) -> None:
    """The outcomes are a research reference's own, and the losses those a card's score is made
    of: a forecast recorded of a research origin, with what the card answered there, loses and
    gains on the naive exactly what the card did."""
    template = given(held).record
    with StateStore(held / "state.db") as store:
        [card] = cards(held)
        kept = records.measurement_of(store, card)
        assert kept is not None and kept.forecast is not None
        run, reference = kept.forecast.run, kept.forecast.reference
        scored = np.flatnonzero(reference.scored)
        assert template.unproven is not None
        for t in scored[[0, 50, -1]]:
            horizons = [
                each.model_copy(
                    update={
                        "value": float(run.forecasts[t, column]),
                        "naive_value": float(reference.baseline[t, column]),
                    }
                )
                for column, each in enumerate(template.unproven)
            ]
            record = template.model_copy(update={"origin": reference.days[t], "unproven": horizons})
            store.event(ISSUED, FORECAST_ID, record.model_dump(mode="json"))
    skill = score(run, reference)

    _, *found = met(held)

    for place, each in zip((0, 50, -1), found, strict=True):
        t = int(scored[place])
        assert [one.outcome for one in each] == reference.y[t].tolist()
        gains = [
            (one.naive_loss - one.loss) / reference.normaliser[column]
            for column, one in enumerate(each)
            if one.naive_loss is not None and one.loss is not None
        ]
        assert float(np.mean(gains)) == pytest.approx(skill.z[place], rel=1e-12)


def test_a_loss_that_cannot_be_struck_is_none() -> None:
    """An outcome the loss cannot score, a naive undefined at its origin and one outside the
    loss's domain each leave a loss unsaid, and never a number in its place."""
    held = live._Realised(
        days=(), ended=0, lacking=np.zeros(0), sealed=np.zeros(0), horizons=(1,),
        y=np.zeros((0, 1)), loss="qlike", tau=None,
    )  # fmt: skip

    assert live._lost(held, 2.0, 1.0) == pytest.approx(2.0 - np.log(2.0) - 1.0)
    for y, f in ((0.0, 1.0), (2.0, None), (2.0, 0.0), (2.0, -1.0)):
        assert live._lost(held, y, f) is None


def test_issued_answers_where_next_refuses(held: Path, clock: Any) -> None:
    """A card that no longer reproduces and a hypothesis that has ended give no forecast, and
    what was given before is still set beside what it met."""
    clock(datetime(2023, 10, 17, 21, tzinfo=UTC))
    given(held)
    clock(NOW)
    flipped(held)
    refused(held)
    assert [[each.state for each in one] for one in met(held)] == [["known", "known"]]
    ended(held)
    with StateStore(held / "state.db") as store:
        hypotheses.retire(find(held), store, FORECAST_ID)
    refused(held)
    assert [[each.state for each in one] for one in met(held)] == [["known", "known"]]


def test_nothing_recorded_is_nothing_listed(held: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(panels, "build", _never)

    assert met(held) == []
    with (
        StateStore(held / "state.db") as store,
        pytest.raises(PreconditionError, match="'fc_nobody' is not a registered hypothesis"),
    ):
        live.issued(find(held), store, "fc_nobody")


# --- what research can see of it -----------------------------------------------------------


def test_alignment_s_checkpoint_is_unmoved_by_an_issued_forecast(held: Path) -> None:
    """Alignment reads every event of its hypothesis and keeps its own two kinds."""
    with StateStore(held / "state.db") as store:
        run = records.require_active(store, FORECAST_ID)
        before, owed = align.checkpoint(store, run), align.owed(store, run)

    given(held)

    with StateStore(held / "state.db") as store:
        assert len(store.events(kind=ISSUED, subject=FORECAST_ID)) == 1
        assert (align.checkpoint(store, run), align.owed(store, run)) == (before, owed)
