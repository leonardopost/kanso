"""A forecast's lane, end to end: a run begun on a forecast, its cards answered and judged.

The workspace is the synthetic loader's US equity sessions that `kanso forecast baseline` is
tested on (`tests/cli/test_forecast.py`): 30-minute bars of one instrument on the days the
calendar opens, a mean forecast of tomorrow's realised variance registered and classified onto
the forecast construct by the mock model. Its seed is replaced before the run begins, so what
the baseline answered, and so which card keeps, is the test's to say.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from kanso import hyp, rerun
from kanso.certify import certificate, child
from kanso.certify import run as run_module
from kanso.criteria.gates.overfit_probability import gate as overfit_probability
from kanso.errors import Exit, PreconditionError, ValidationError
from kanso.forecast import panel as panels
from kanso.research import driver, forecasting, loop, records, scheduler
from kanso.research.loop import RedundantError
from kanso.research.passages import BEGUN
from kanso.schemas import GateResult
from kanso.state import StateStore
from kanso.workspace import Workspace, find
from tests.cli import mocked
from tests.cli.conftest import at, fresh_cursors, no_ambient_credentials, payload
from tests.cli.test_forecast import (
    CLASSIFICATION,
    FORECAST_FILE,
    FORECAST_ID,
    PLAN,
    _sessions,
    added,
    sessions,
)
from tests.criteria.builders import build_run, context
from tests.criteria.forecasts import make_forecast_hyp
from tests.params import pairs

from .mocked import Recorder

__all__ = ["_sessions", "fresh_cursors", "no_ambient_credentials", "sessions"]

CONSTANT = b'''"""Answer a tiny constant variance at every origin."""

from kanso.forecast.history import History


def forecast(history: History, state: dict, config: None) -> list[float]:
    return [0.0001 for _ in history.horizons]
'''
"""A forecaster far below every variance the bars realise: QLIKE punishes it hard."""

RESPELT = CONSTANT.replace(b"0.0001", b"1e-4")
"""The same answers written another way: a different program answering bit for bit alike."""

OUT_OF_DOMAIN = CONSTANT.replace(b"0.0001", b"-1.0")
"""A variance below nought, which QLIKE cannot score."""

REACHING = b"import os\n\n" + CONSTANT
"""A forecaster that imports what the forecast rule set refuses."""


def follower(name: str) -> bytes:
    """A forecaster answering the naive member `name`'s forecast, the bar where it is the
    strongest."""
    return f'''"""Answer what the naive member {name} answers."""

from kanso.forecast.history import History


def forecast(history: History, state: dict, config: None) -> list[float]:
    return [float(history.naive("{name}", h)[-1]) for h in history.horizons]
'''.encode()


@pytest.fixture
def lane(sessions: Path) -> Iterator[tuple[Workspace, StateStore]]:
    """The forecast registered, classified, seeded with `CONSTANT`, and its store open."""
    runner = CliRunner()
    added(runner, sessions)
    mocked.scripted(sessions, classify=[CLASSIFICATION])
    classified = at(runner, sessions, "classify", FORECAST_ID)
    assert classified.exit_code == Exit.OK, classified.stdout
    (sessions / "hypotheses" / FORECAST_ID / "strategy.py").write_bytes(CONSTANT)
    ws = find(sessions)
    with StateStore(ws.path("state.db")) as store:
        yield ws, store


def strongest(store: StateStore, run: Any) -> str:
    """The naive member the run's reference scores its one horizon against."""
    sha = forecasting.reference_sha(store, run)
    assert sha is not None
    return records.reference_of(store, sha).strongest[0]


def card(ws: Workspace, store: StateStore, source: bytes, desc: str) -> Any:
    """Write `source` into the lane and card it."""
    run = records.require_active(store, FORECAST_ID)
    (ws.root / run.dir / "strategy.py").write_bytes(source)
    return loop.card(ws, store, FORECAST_ID, desc)


def test_a_forecast_lane_begins_keeps_discards_refuses_a_repeat_and_crashes(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One run of a forecast: the baseline answered and kept; the strongest naive kept over
    it; the baseline's answers spelt again redundant; an answer out of the loss's domain a
    crash naming the origin; a forecaster reaching for `os` discarded unrun. The reference is
    struck and stored once, every card that ran answered every scored origin, and nothing but
    `strategy.py` ever moved in the lane."""
    ws, store = lane
    stored: list[str] = []
    keep = forecasting.store_reference
    monkeypatch.setattr(
        forecasting, "store_reference", lambda *a: stored.append(keep(*a)) or stored[-1]
    )

    run = loop.begin(ws, store, FORECAST_ID)

    begun = store.events(kind=BEGUN, subject=FORECAST_ID)[-1].detail
    assert stored == [begun[forecasting.REFERENCE]]
    reference = records.reference_of(store, stored[0])
    scored = int(np.count_nonzero(reference.scored))
    [baseline] = records.cards_of(store, FORECAST_ID)
    assert (baseline.status, baseline.n_forecasts, baseline.n_trades) == ("keep", scored, 0)
    assert baseline.venue_model is None and baseline.metric < 0

    kept = card(ws, store, follower(strongest(store, run)), "answer the strongest naive")
    assert (kept.status, kept.n_forecasts) == ("keep", scored)
    assert kept.metric == pytest.approx(0.0, abs=1e-12)

    with pytest.raises(RedundantError, match="answered as") as repeated:
        card(ws, store, RESPELT, "the baseline, spelt again")
    assert f"at {scored} of the {scored} scored origins they share (100%)" in str(repeated.value)
    assert repeated.value.remedy is not None
    assert "change what the forecaster reads" in repeated.value.remedy
    crashed = card(ws, store, OUT_OF_DOMAIN, "a negative variance")
    discarded = card(ws, store, REACHING, "reach for os")
    for each, scored_there in ((kept, scored), (crashed, 0), (discarded, 0)):
        row = store.connection.execute(
            "SELECT strategy_sha, status, metric, metric_se, description, n_trades,"
            " n_forecasts, venue_model, digest, gate_results FROM cards WHERE strategy_sha = ?",
            (each.strategy_sha,),
        ).fetchone()
        shown = driver._summary(row)
        assert shown["n_forecasts"] == scored_there and "n_trades" not in shown, shown

    cards = records.cards_of(store, FORECAST_ID)
    assert [c.status for c in cards] == ["keep", "keep", "redundant", "crash", "discard"]
    assert [c.n_forecasts for c in cards] == [scored, scored, scored, 0, 0]
    first = reference.days[int(np.flatnonzero(reference.scored)[0])]
    assert crashed.crash_tail is not None
    assert f"answered -1.0 at {first} for 1 session(s) ahead" in crashed.crash_tail
    assert "inside the qlike loss's domain" in crashed.crash_tail
    assert not discarded.gate_results[0].passed
    assert stored == [begun[forecasting.REFERENCE]], "no card stores a reference"
    for each in cards[:3]:
        measured = records.measurement_of(store, each)
        assert measured is not None and measured.forecast is not None
        assert measured.forecast.run.reference_sha == stored[0]
    held = records.require_active(store, FORECAST_ID)
    directory = ws.root / held.dir
    assert sorted(path.name for path in directory.iterdir()) == [
        "hypothesis.yaml",
        "program.md",
        "strategy.py",
    ]
    assert store.get_blob(held.hypothesis_sha) == (directory / "hypothesis.yaml").read_bytes()
    assert store.get_blob(held.program_sha) == (directory / "program.md").read_bytes()
    assert (directory / "strategy.py").read_bytes() == follower(strongest(store, run))
    champion = ws.root / "hypotheses" / FORECAST_ID / "strategy.py"
    assert champion.read_bytes() == follower(strongest(store, run))


def test_two_forecast_cards_are_a_search_of_two_priced_on_two_rows(
    lane: tuple[Workspace, StateStore],
) -> None:
    """A forecast card acts by answering, so the baseline and one card are two draws of the
    search: two candidates, and two rows of the reality check's series on the best's grid."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    kept = card(ws, store, follower(strongest(store, run)), "answer the strongest naive")

    assert records.candidates(store, FORECAST_ID) == 2
    found = records.trial_series(store, FORECAST_ID, kept.strategy_sha, ws.config.research.folds)
    assert found is not None
    assert found.statistic == "skill" and found.against is None
    assert found.own.shape[0] == 2 and found.covered == 2
    assert found.keys[found.subject] == kept.strategy_sha


def test_a_resumed_run_builds_its_panel_again_and_refuses_one_the_catalog_moved(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lane that did not begin the run builds the panel again from the catalog and cards on
    it where it is the one the run's reference was struck on, and refuses it where not."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    reference = records.reference_of(store, str(forecasting.reference_sha(store, run)))
    forecasting.forget(run.run_id)

    again = card(ws, store, follower(strongest(store, run)), "on a panel built again")

    assert again.n_forecasts == int(np.count_nonzero(reference.scored))
    [held] = [f for key, f in forecasting._BUILT.items() if key[0] == run.run_id]
    assert held.panel.sha == reference.panel_sha
    forecasting.forget(run.run_id)
    built = panels.build
    monkeypatch.setattr(panels, "build", lambda *a, **k: replace(built(*a, **k), sha="f" * 64))

    with pytest.raises(PreconditionError, match="no longer holds the panel") as refused:
        card(ws, store, CONSTANT, "on a moved catalog")
    assert refused.value.remedy is not None and "research end" in refused.value.remedy


def test_a_resumed_run_refuses_a_kanso_whose_forecast_arithmetic_moved(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lane building a begun run's panel again under a kanso whose naive library offers the
    target other members, or whose target arithmetic moved, refuses the card with the command
    that ends the run, rather than scoring it against a reference this kanso did not strike."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    offered = forecasting.naive.offered
    monkeypatch.setattr(forecasting.naive, "offered", lambda target: offered(target)[1:])
    forecasting.forget(run.run_id)
    with pytest.raises(PreconditionError, match="another kanso's forecast arithmetic") as moved:
        card(ws, store, RESPELT, "under another naive library")
    assert moved.value.remedy == (
        f"end it with `kanso research end {FORECAST_ID}` and begin another"
    )
    monkeypatch.setattr(forecasting.naive, "offered", offered)
    monkeypatch.setattr(forecasting, "target_digest", lambda target: "0" * 64)
    with pytest.raises(PreconditionError, match="another kanso's forecast arithmetic"):
        card(ws, store, RESPELT, "under another target arithmetic")
    assert not [key for key in forecasting._BUILT if key[0] == run.run_id]


def test_the_setup_of_an_ended_run_keeps_no_panel_in_the_process(
    lane: tuple[Workspace, StateStore],
) -> None:
    """An exploration reads the setup of its parent's ended run after a stall; the panel it
    builds for it is not kept, since nothing will forget a run that has already ended."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    loop.end(ws, store, FORECAST_ID)
    assert not [key for key in forecasting._BUILT if key[0] == run.run_id]
    [ended] = [each for each in records.runs_of(store, FORECAST_ID) if each.run_id == run.run_id]
    assert ended.ended_at is not None

    setup = loop.setup_of(ws, store, ended)

    assert setup.forecasting is not None
    assert not [key for key in forecasting._BUILT if key[0] == run.run_id]


def test_an_ended_run_s_refusals_name_research_begin(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An ended run has nothing left to end, so each refusal of its panel names the run to begin
    in its place, where an open run's names the end of it first."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    loop.end(ws, store, FORECAST_ID)
    [ended] = [each for each in records.runs_of(store, FORECAST_ID) if each.run_id == run.run_id]
    hyp = loop._pinned(ws, store, ended)
    folds = ws.config.research.folds
    begin = f"begin another with `kanso research begin {FORECAST_ID}`"
    over = f"end it with `kanso research end {FORECAST_ID}` and begin another"

    def refused(of: Any, count: int = folds) -> tuple[str, str | None]:
        with pytest.raises(PreconditionError) as caught:
            forecasting.of_run(ws, store, of, hyp, count)
        return caught.value.message, caught.value.remedy

    back = f"set `[research] folds` back to {folds} in kanso.toml, or "
    message, remedy = refused(ended, folds + 1)
    assert "was begun on" in message and remedy == back + begin
    assert refused(run, folds + 1)[1] == back + over.replace("end it", "end the run")
    with monkeypatch.context() as patched:
        patched.setattr(forecasting, "target_digest", lambda target: "0" * 64)
        message, remedy = refused(ended)
        assert "another kanso's forecast arithmetic" in message and remedy == begin
        assert refused(run)[1] == over
    with monkeypatch.context() as patched:
        built = panels.build
        patched.setattr(panels, "build", lambda *a, **k: replace(built(*a, **k), sha="f" * 64))
        message, remedy = refused(ended)
        assert "no longer holds the panel" in message
        assert remedy == f"{begin} on the catalog as it stands"
        assert refused(run)[1] == f"{over} on the catalog as it stands"
    monkeypatch.setattr(forecasting, "reference_sha", lambda *_: None)
    message, remedy = refused(ended)
    assert "recorded no reference" in message and remedy == begin
    assert refused(run)[1] == over


def noisy(name: str, comment: str = "") -> bytes:
    """A forecaster answering the naive member `name` times noise drawn from `history.seed`,
    which is struck from its bytes: `comment`, which compiles to nothing, draws other noise."""
    return f'''"""Answer the naive member {name}, times noise of the card's own seed."""

import numpy as np

from kanso.forecast.history import History

{comment}
def forecast(history: History, state: dict, config: None) -> list[float]:
    if "rng" not in state:
        state["rng"] = np.random.default_rng(history.seed)
    noise = float(np.exp(0.3 * state["rng"].standard_normal()))
    return [float(history.naive("{name}", h)[-1]) * noise for h in history.horizons]
'''.encode()


def test_a_forecaster_is_judged_on_a_stored_run_only_where_its_bytes_are_the_same(
    lane: tuple[Workspace, StateStore],
) -> None:
    """A forecast card's seed is struck from its bytes, so two forecasters that are one program
    but for a comment draw different numbers: the second is run and answers as itself, never
    judged on the first's answers. The same bytes are judged on their stored run."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    [baseline] = records.cards_of(store, FORECAST_ID)
    name = strongest(store, run)
    first, second = noisy(name), noisy(name, "# a comment, which compiles to nothing\n")
    assert rerun.fingerprint(first) == rerun.fingerprint(second) is not None

    drawn = card(ws, store, first, "noise")
    commented = card(ws, store, second, "the same noise, commented")

    assert store.events(kind=loop.SAME_PROGRAM, subject=FORECAST_ID) == []
    mine, theirs = (records.measurement_of(store, each) for each in (commented, drawn))
    assert mine is not None and mine.forecast is not None
    assert theirs is not None and theirs.forecast is not None
    assert not np.array_equal(mine.forecast.run.forecasts, theirs.forecast.run.forecasts)
    assert commented.metric != drawn.metric
    with pytest.raises(RedundantError):
        card(ws, store, CONSTANT, "the baseline's bytes again")
    [reused] = store.events(kind=loop.SAME_PROGRAM, subject=FORECAST_ID)
    assert reused.detail["like"] == baseline.sha7


def test_a_forecast_card_prints_its_origins_and_its_digest(
    lane: tuple[Workspace, StateStore],
) -> None:
    """`research card` names the scored origins a forecast card answered where a trading card
    names its trades, and prints its digest a horizon a line; `forecast show` prints the same
    digest, and with `--series` every scored origin."""
    ws, store = lane
    runner = CliRunner()
    run = loop.begin(ws, store, FORECAST_ID)
    directory = ws.root / run.dir
    (directory / "strategy.py").write_bytes(follower(strongest(store, run)))

    carded = at(runner, ws.root, "research", "card", FORECAST_ID, "--desc", "follow the bar")

    assert carded.exit_code == Exit.OK, carded.stdout
    lines = carded.stdout.splitlines()
    scored = records.cards_of(store, FORECAST_ID)[-1].n_forecasts
    assert any(line.endswith(f"· {scored} forecast origin(s)") for line in lines), lines
    assert any(line.startswith("h 1") and "skill +0.0000" in line for line in lines), lines
    shown = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--series", "--json")
    assert shown.exit_code == Exit.OK, shown.stdout
    found = payload(shown)
    assert found["digest"]["kind"] == "forecast"
    assert found["digest"]["scored"] == scored == len(found["series"])
    first = found["series"][0]
    assert first["f"] == pytest.approx(first["bar"])
    (directory / "strategy.py").write_bytes(OUT_OF_DOMAIN)
    crashed = at(runner, ws.root, "research", "card", FORECAST_ID, "--desc", "below nought")
    assert crashed.exit_code == Exit.OK, crashed.stdout
    said = crashed.stdout.splitlines()
    assert said[0].split()[3] == "crash"
    assert said[1].endswith("· 0 forecast origin(s)"), said


BLEND = b'''"""Answer the mean of the two longest trailing means of the variance."""

from kanso.forecast.history import History

MEMBERS = ("trailing_mean_250", "expanding_mean")


def forecast(history: History, state: dict, config: None) -> list[float]:
    return [
        sum(float(history.naive(name, h)[-1]) for name in MEMBERS) / len(MEMBERS)
        for h in history.horizons
    ]
'''
"""Two of the strongest naive members averaged: measured on these bars, a skill of +0.0001
over the strongest of them alone — above nought, so a stall judges it."""


def deflated(min_probability: float) -> dict[str, Any]:
    """The forecast's plan, its search corrected by `deflated_skill` at `min_probability`."""
    correction = {
        "id": "deflated_skill",
        "stage": "cert",
        "params": pairs({"min_probability": min_probability}),
        "rationale": "the search correction a skill objective is priced by from card two",
    }
    return {**PLAN, "gates": [correction, *PLAN["gates"]]}


def test_a_forecast_s_selection_is_priced_on_the_blocks_its_cards_answered(
    lane: tuple[Workspace, StateStore],
) -> None:
    """`overfit_probability` reaches a forecast's cards through the reader certification hands it:
    a row for each program, its skill on every block of the scored origins, and the shortfall its
    plan sets read or not beside the share by ranks alone."""
    ws, store = lane
    (ws.root / "hypotheses" / FORECAST_ID / "strategy.py").write_bytes(BLEND)
    run = loop.begin(ws, store, FORECAST_ID)
    for scale in (b"1.01", b"0.99"):
        scaled = BLEND.replace(b"/ len(MEMBERS)", b"/ len(MEMBERS) * " + scale)
        card(ws, store, scaled, "scale the blend")
    cards = records.cards_of(store, FORECAST_ID)
    assert len({made.strategy_sha for made in cards}) == 3

    for half in (2, 4):
        found = records.trial_folds(store, FORECAST_ID, cards[0].strategy_sha, 2 * half)
        assert found is not None
        rows = {
            tuple(measured.fold_values(2 * half))
            for measured in (records.measurement_of(store, made) for made in cards)
            if measured is not None
        }
        assert set(found.values) == rows and len(found.values) == 3
        result = overfit_probability.evaluate(
            context(
                build_run((1.0,) * 8),
                hyp=loop.setup_of(ws, store, run).hyp,
                stage="cert",
                params={"half_blocks": half, "max_pbo": 0.25, "max_shortfall": 0.1},
                trial_folds=lambda _blocks, found=found: found,
            )
        )
        assert result.skipped is None and result.evidence["rows"] == 3
        assert result.evidence["max_shortfall"] == 0.1
        assert isinstance(result.evidence["shortfall_read"], bool)
        assert result.evidence["pbo"] <= result.evidence["ranked_pbo"]


@pytest.mark.parametrize("searched", [False, True], ids=["seed alone", "after the baseline"])
def test_a_forecast_s_stall_judges_its_research_gates_and_reads_no_window(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch, searched: bool
) -> None:
    """A stall of a forecast whose best scored above nought plans its certification and judges
    the research gates on what the store kept; it starts no certification child and builds no
    panel past the research window. A best that is the run's only card passes them and is
    recorded `ready`; one found by a search of two is priced by `deflated_skill`, which spares
    the stall where the search explains it."""
    ws, store = lane
    seed = ws.root / "hypotheses" / FORECAST_ID / "strategy.py"
    seed.write_bytes(CONSTANT if searched else BLEND)
    run = loop.begin(ws, store, FORECAST_ID)
    best = card(ws, store, BLEND, "average the two longest means") if searched else None
    [*_, kept] = records.cards_of(store, FORECAST_ID)
    assert (kept.status, kept.metric > 0) == ("keep", True)
    assert best is None or best == kept
    mocked.scripted(ws.root, certify_plan=[deflated(0.9) if searched else PLAN])
    windows: list[object] = []
    built = panels.build
    monkeypatch.setattr(panels, "build", lambda *a, **k: windows.append(a[2]) or built(*a, **k))

    def started(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a forecast's stall started a certification child")

    monkeypatch.setattr(child, "certify_in_child", started)

    stall = scheduler.on_stall(ws, store, FORECAST_ID)

    assert stall.certifiable is False and stall.verdict is None
    assert (stall.ready, stall.unjudged) == (not searched, None)
    assert stall.precheck is not None
    gates = {reading["gate"]: reading for reading in stall.precheck["gates"]}
    if searched:
        assert stall.precheck["gate"] == "deflated_skill" and stall.precheck["pass"] is False
        assert stall.precheck["evidence"]["trials"] == 2
    else:
        assert gates["walk_forward_consistency"]["judged"] is True
        assert gates["research_plateau"]["reason"] == run_module.LEFT_AT_FORECAST_STALL
    reference = records.reference_of(store, str(forecasting.reference_sha(store, run)))
    assert all(window == reference.window for window in windows)
    recorded = store.events(kind=scheduler.STALLED, subject=FORECAST_ID)[-1].detail
    assert recorded["ready"] is not searched and recorded["certifiable"] is False
    assert recorded["unjudged"] is None
    assert stall.payload()["ready"] is not searched
    last = scheduler.last_stall(store, FORECAST_ID)
    assert last is not None and (last["ready"], last["unjudged"]) == (not searched, None)
    assert certificate.latest(store, FORECAST_ID) is None


def test_a_forecast_s_stall_that_judged_nothing_is_not_ready_and_says_why(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A best measured under another criteria version is no reading of the arithmetic its
    gates judge by: a trading stall's certification child would run it again, and a forecast's
    stall runs nothing, so it is recorded neither ready nor spared, its `unjudged` saying why —
    in the stall, its `stalled` event, the payload `research run --json` prints and
    `last_stall`."""
    ws, store = lane
    seed = ws.root / "hypotheses" / FORECAST_ID / "strategy.py"
    seed.write_bytes(CONSTANT)
    loop.begin(ws, store, FORECAST_ID)
    kept = card(ws, store, BLEND, "average the two longest means")
    assert kept.status == "keep" and kept.metric > 0
    mocked.scripted(ws.root, certify_plan=[deflated(0.999)])
    installed = run_module.criteria_version
    monkeypatch.setattr(run_module, "criteria_version", lambda: f"{installed()}-moved")

    def started(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a forecast's stall started a certification child")

    monkeypatch.setattr(child, "certify_in_child", started)

    stall = scheduler.on_stall(ws, store, FORECAST_ID)

    assert stall.certifiable is False and stall.ready is None
    assert stall.unjudged is not None
    assert f"was measured under criteria_version {installed()}" in stall.unjudged
    assert stall.precheck is not None and stall.precheck["judged"] is False
    recorded = store.events(kind=scheduler.STALLED, subject=FORECAST_ID)[-1].detail
    assert (recorded["ready"], recorded["unjudged"]) == (None, stall.unjudged)
    assert (stall.payload()["ready"], stall.payload()["unjudged"]) == (None, stall.unjudged)
    last = scheduler.last_stall(store, FORECAST_ID)
    assert last is not None and (last["ready"], last["unjudged"]) == (None, stall.unjudged)


@pytest.mark.parametrize(
    ("readings", "ready", "unjudged"),
    [
        ([{"id": "walk_forward_consistency", "pass": True, "evidence": {}}], True, None),
        ([{"id": "walk_forward_consistency", "pass": False, "evidence": {}}], False, None),
        (
            [{"id": "research_plateau", "pass": True, "evidence": {}, "skipped": "left"}],
            None,
            run_module.NOTHING_JUDGED,
        ),
        ([], None, run_module.NOTHING_JUDGED),
    ],
    ids=["judged and passed", "refused", "every reading skipped", "nothing read"],
)
def test_a_precheck_is_ready_only_where_a_gate_judged_what_the_lane_read(
    readings: list[dict[str, Any]], ready: bool | None, unjudged: str | None
) -> None:
    """`ready` is what a forecast's stall records: true only where some reading judged the card
    the lane read and none refused it."""
    made = run_module.Precheck(
        [GateResult.model_validate(reading) for reading in readings], measured=False
    )
    assert (made.ready, made.unjudged) == (ready, unjudged)
    unread = run_module.Precheck(
        [GateResult.model_validate(reading) for reading in readings],
        measured=False,
        unread="measured under other settings",
    )
    assert unread.ready is (False if ready is False else None)
    assert unread.unjudged == (None if ready is False else "measured under other settings")
    told = run_module.Precheck(measured=False, reason="planning raised")
    assert (told.ready, told.unjudged) == (None, "planning raised")


def test_forecast_show_prints_a_card_s_digest_and_refuses_what_answered_nothing(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """`forecast show` reads the best without `--sha` and a card's bytes with it; it refuses a
    hypothesis with nothing kept, a sha that is no prefix or names no card — as every command
    taking `--sha` resolves one, each refusal's remedy a command that lists the cards — bytes no
    card answered, and a series no measurement holds."""
    ws, store = lane
    runner = CliRunner()

    nothing = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--json")
    assert nothing.exit_code == Exit.PRECONDITION
    assert (
        payload(nothing)["error"]
        == f"{FORECAST_ID} has no card kept, so there is no `best` to show"
    )
    assert payload(nothing)["remedy"] == f"kanso research run {FORECAST_ID}"

    loop.begin(ws, store, FORECAST_ID)
    crashed = card(ws, store, OUT_OF_DOMAIN, "a negative variance")
    [baseline, _] = records.cards_of(store, FORECAST_ID)

    shown = at(runner, ws.root, "forecast", "show", FORECAST_ID)
    assert shown.exit_code == Exit.OK, shown.stdout
    lines = shown.stdout.splitlines()
    assert lines[0].split()[:2] == ["card", baseline.sha7]
    assert lines[1].endswith(f"· {baseline.n_forecasts} forecast origin(s)")
    assert any(line.startswith("h 1") for line in lines)
    assert any(line.startswith("folds") for line in lines)
    unknown = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--sha", "0" * 12, "--json")
    listed = f"cut -f1 hypotheses/{FORECAST_ID}/results.tsv"
    assert unknown.exit_code == Exit.VALIDATION
    assert f"no card of {FORECAST_ID} starts with" in payload(unknown)["error"]
    assert payload(unknown)["remedy"] == listed
    blank = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--sha", "", "--json")
    assert blank.exit_code == Exit.VALIDATION
    assert "is not a strategy sha" in payload(blank)["error"]
    assert payload(blank)["remedy"] == listed
    sha7s = (ws.root / "hypotheses" / FORECAST_ID / "results.tsv").read_text().splitlines()
    assert {row.split("\t")[0] for row in sha7s[1:]} == {baseline.sha7, crashed.sha7}
    unanswered = at(
        runner, ws.root, "forecast", "show", FORECAST_ID, "--sha", crashed.sha7, "--json"
    )
    assert unanswered.exit_code == Exit.PRECONDITION
    assert payload(unanswered)["error"].startswith(
        f"no forecast card of {FORECAST_ID} answered {crashed.sha7}"
    )
    series = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--series")
    assert series.exit_code == Exit.OK, series.stdout
    assert any(line.startswith("series") for line in series.stdout.splitlines())
    monkeypatch.setattr(records, "measurement_of", lambda *_: None)
    unkept = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--series", "--json")
    assert unkept.exit_code == Exit.PRECONDITION
    assert "kept no measurement" in payload(unkept)["error"]


def test_the_scaffolded_forecaster_is_a_seed_the_runner_cards(
    lane: tuple[Workspace, StateStore],
) -> None:
    """The stub `hyp new --forecast` writes passes the forecast rule set and answers every
    scored origin: the mean of the naive members, which on these bars the strongest of them
    beats."""
    ws, store = lane
    seed = ws.root / "hypotheses" / FORECAST_ID / "strategy.py"
    seed.write_text(hyp.stub(FORECAST_ID, "forecast"), encoding="utf-8")

    run = loop.begin(ws, store, FORECAST_ID)

    [baseline] = records.cards_of(store, FORECAST_ID)
    reference = records.reference_of(store, str(forecasting.reference_sha(store, run)))
    assert baseline.status == "keep" and baseline.crash_tail is None
    assert baseline.n_forecasts == int(np.count_nonzero(reference.scored))
    assert baseline.metric < 0


def to(answer: str, desc: str, was: str = "[0.0001 for _ in history.horizons]") -> dict[str, Any]:
    """A scripted `propose` answer that rewrites the answer line `was` — `CONSTANT`'s unless
    told otherwise — to `answer`."""
    return {
        "desc": desc,
        "diff": (
            "--- a/strategy.py\n+++ b/strategy.py\n@@ -7,1 +7,1 @@\n"
            f"-    return {was}\n"
            f"+    return {answer}\n"
        ),
        "tags": ["signal_volatility"],
    }


AVERAGED = (
    '[(float(history.naive("trailing_mean_250", h)[-1])'
    ' + float(history.naive("expanding_mean", h)[-1])) / 2 for h in history.horizons]'
)
"""`BLEND`'s answers, in one line."""


PASSED = GateResult.model_validate({"id": "deflated_skill", "pass": True, "evidence": {}})
"""A correction's reading that judged the best and passed it."""


@pytest.mark.parametrize(
    ("judged", "said"),
    [
        (None, "spared · deflated_skill"),
        (run_module.Precheck([PASSED], measured=False), "ready ·"),
        (run_module.Precheck(measured=False, reason="none read"), "unjudged · none read;"),
    ],
    ids=["spared", "ready", "unjudged"],
)
def test_research_run_drives_a_forecast_to_its_stall_and_says_what_it_decided(
    lane: tuple[Workspace, StateStore],
    monkeypatch: pytest.MonkeyPatch,
    recorded: Recorder,
    judged: run_module.Precheck | None,
    said: str,
) -> None:
    """The driver proposes on a forecaster's own texts and facts — the bar's losses among them
    — a keep and then a worse forecaster; the non-keep is a stall, which `run` reports spared by
    the search correction, ready where a research gate judged the best and none refused it, and
    unjudged, with why, where none judged it — never ready."""
    ws, store = lane
    runner = CliRunner()
    mocked.scripted(
        ws.root,
        propose=[
            to(AVERAGED, "average the two longest means"),
            to("[0.001 for _ in history.horizons]", "a constant ten times larger", AVERAGED),
        ],
        certify_plan=[deflated(0.9)],
    )
    mocked.tuned(ws.root, stall_k=1)
    if judged is not None:
        monkeypatch.setattr(run_module, "precheck_at_stall", lambda *_a, **_k: judged)

    ran = at(runner, ws.root, "research", "run", FORECAST_ID)

    assert ran.exit_code == Exit.OK, ran.stdout
    lines = [line.split(None, 1) for line in ran.stdout.splitlines()]
    [certification] = [rest for key, *rest in lines if key == "certification"]
    assert certification[0].startswith(said)
    ready = None if judged is None else judged.ready
    stalled = store.events(kind=scheduler.STALLED, subject=FORECAST_ID)[-1].detail
    assert (stalled["ready"], stalled["certifiable"]) == (
        False if judged is None else ready,
        False,
    )
    assert stalled["unjudged"] == (None if judged is None else judged.unjudged)
    statuses = [card.status for card in records.cards_of(store, FORECAST_ID)]
    assert statuses == ["keep", "keep", "discard"]
    calls = recorded.of("propose")
    assert calls and all("You improve one forecaster" in call.system for call in calls)
    assert all('"bar"' in call.system and "trailing_mean_250" in call.system for call in calls)
    assert all("n_forecasts" in call.user for call in calls[1:])


@pytest.mark.parametrize(
    "moved",
    [
        "reference",
        "calendar",
        "panel",
        "folds",
        "block",
        "builder",
        "numpy",
        "python",
        "system",
        "machine",
    ],
)
def test_a_forecast_card_is_measured_under_its_reference_panel_and_platform(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch, moved: str
) -> None:
    """A forecast's setup reads the run's panel and reference and charges nothing: its reading
    moves with each thing a forecast card's number depends on beyond the run's pins — the
    reference, the calendar, the panel and its builder, the folds, the forecast block, and the
    numpy, Python and platform it is answered and scored on — and has no venue model."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    setup = loop.setup_of(ws, store, run)

    assert setup.venue_model is None and setup.forecasting is not None
    held = setup.forecasting
    assert held.sha == forecasting.reference_sha(store, run)
    before = setup.measured_under
    changed = setup
    if moved == "reference":
        changed = replace(setup, forecasting=replace(held, sha="0" * 64))
    elif moved == "calendar":
        changed = replace(setup, forecasting=replace(held, calendar="another"))
    elif moved == "panel":
        changed = replace(setup, forecasting=replace(held, panel=replace(held.panel, sha="0" * 64)))
    elif moved == "folds":
        changed = replace(setup, folds=setup.folds + 1)
    elif moved == "block":
        block = setup.hyp.forecast
        assert block is not None
        deeper = block.model_copy(update={"horizons": [*block.horizons, 2]})
        changed = replace(setup, hyp=setup.hyp.model_copy(update={"forecast": deeper}))
    elif moved == "builder":
        monkeypatch.setattr(forecasting, "BUILDER", "another builder")
    elif moved == "numpy":
        monkeypatch.setattr(forecasting.np, "__version__", "0.0.0")
    else:
        named = "python_version" if moved == "python" else moved
        monkeypatch.setattr(forecasting.platform, named, lambda: "another")
    assert changed.measured_under != before


def test_a_forecast_s_measurement_reads_whole_pairs_with_forecasts_and_folds_its_atoms(
    lane: tuple[Workspace, StateStore],
) -> None:
    """A forecast card's measurement comes back with its reference attached and computes the
    card's own number; it pairs with a card of the same reference and with no other, differences
    origin by origin, folds its atoms on its own grid, and refuses a span of its window and a
    reading with no reference."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    kept = card(ws, store, follower(strongest(store, run)), "answer the strongest naive")
    [baseline, _] = records.cards_of(store, FORECAST_ID)
    mine, theirs = (records.measurement_of(store, each) for each in (kept, baseline))
    assert mine is not None and theirs is not None
    assert mine.compute() == pytest.approx((kept.metric, kept.metric_se))
    assert mine.pairs(theirs) and theirs.pairs(mine)
    value, _ = mine.against(theirs)
    assert value == pytest.approx(kept.metric - baseline.metric)
    folds = mine.fold_values(mine.folds)
    assert len(folds) == mine.folds
    assert sum(folds) / len(folds) == pytest.approx(kept.metric)
    with pytest.raises(ValidationError, match="never over a span of it"):
        mine.between((0,), (1,))
    with pytest.raises(ValidationError, match="none was attached to it"):
        _ = replace(mine, reference=None).forecast
    with pytest.raises(ValidationError, match="leave one of"):
        mine.fold_values(10_000)
    moved = replace(mine, run=replace(mine.run, reference_sha="0" * 64))
    assert not mine.pairs(moved)
    assert records.forecasts(store, run.hypothesis_sha)
    records._REFERENCES.clear()
    others = [f"{index:064x}" for index in range(records.REFERENCES_HELD)]
    for sha in others:
        records._REFERENCES[sha] = mine.reference  # type: ignore[assignment]
    found = records.reference_of(store, mine.run.reference_sha)
    assert found.sha == mine.run.reference_sha, "decoded from the store, not the full cache"
    assert list(records._REFERENCES) == [*others[1:], found.sha], "the oldest goes first"
    records._REFERENCES.clear()


def test_a_search_reads_only_the_cards_answered_against_its_subject_s_reference(
    lane: tuple[Workspace, StateStore],
) -> None:
    """A forecast's search series holds the cards answered against the reference its subject was
    scored against: a run begun on another window struck another, and a card of the first run
    is off its grid, as are folds its reference was not struck on."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    name = strongest(store, run)
    kept = card(ws, store, follower(name), "answer the strongest naive")
    crashed = card(ws, store, OUT_OF_DOMAIN, "a variance below nought")
    assert crashed.status == "crash" and crashed.n_forecasts == 0
    loop.end(ws, store, FORECAST_ID)
    runner = CliRunner()
    shorter = {"start": "2023-01-03", "end": "2023-06-30"}
    added(runner, ws.root, windows={**FORECAST_FILE["windows"], "research": shorter})
    mocked.scripted(ws.root, classify=[CLASSIFICATION])
    assert at(runner, ws.root, "classify", FORECAST_ID).exit_code == Exit.OK
    loop.begin(ws, store, FORECAST_ID)

    # The second run began from the best, so its baseline is the kept bytes under the new
    # reference; the constant's only card is the first run's, struck under the other.
    subject = kept.strategy_sha
    searched = records.trial_series(store, FORECAST_ID, subject, 4)
    assert searched is not None and searched.keys == (subject,)
    assert searched.excluded["off_grid"] == 1, "the constant was answered against the other"
    assert records.trial_series(store, FORECAST_ID, subject, 10_000) is None, (
        "a fold holding no scored origin"
    )
    assert records.trial_series(store, FORECAST_ID, subject, 2) is None, (
        "not the folds its reference was struck on"
    )


def test_a_forecast_run_refuses_cards_it_cannot_score_and_a_baseline_that_does_not_answer(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A baseline that answers out of the loss's domain refuses the begin; a run whose
    `[research] folds` moved since its reference was struck, or that recorded no reference,
    refuses its next card with the command that ends it; and `research show --measured` reads a
    forecast's measurement against its reference."""
    ws, store = lane
    stub = ws.root / "hypotheses" / FORECAST_ID / "strategy.py"
    stub.write_bytes(OUT_OF_DOMAIN)
    with pytest.raises(PreconditionError, match="baseline"):
        loop.begin(ws, store, FORECAST_ID)
    stub.write_bytes(CONSTANT)
    run = loop.begin(ws, store, FORECAST_ID)
    [baseline] = records.cards_of(store, FORECAST_ID)

    shown = at(CliRunner(), ws.root, "research", "show", FORECAST_ID, "--measured")
    assert shown.exit_code == Exit.OK, shown.stdout
    assert f"against the reference {forecasting.reference_sha(store, run)[:12]}" in shown.stdout
    assert f"{baseline.n_forecasts} forecast origin(s) of" in shown.stdout
    assert shown.stdout.splitlines()[-1] == (
        f"next       `kanso forecast show {FORECAST_ID} --sha {baseline.sha7} --series`"
    )

    config = ws.path("kanso.toml")
    config.write_text(config.read_text().replace("folds = 4", "folds = 3", 1))
    with pytest.raises(PreconditionError, match="was begun on 4 folds") as moved:
        card(find(ws.root), store, RESPELT, "the constant, respelt")
    assert moved.value.remedy is not None and "research end" in moved.value.remedy
    config.write_text(config.read_text().replace("folds = 3", "folds = 4", 1))

    forecasting.forget(run.run_id)
    monkeypatch.setattr(forecasting, "reference_sha", lambda store, run: None)
    with pytest.raises(PreconditionError, match="recorded no reference") as unrecorded:
        card(find(ws.root), store, RESPELT, "the constant, respelt")
    assert unrecorded.value.remedy is not None and "research end" in unrecorded.value.remedy


# --- what a run's inputs digest -------------------------------------------------------------


def test_a_run_s_inputs_digest_as_they_did_before_a_panel_could_name_extended() -> None:
    """The first digest is the one kanso at 69ff270b made of the same file: a lane reads its
    panel by it, and a card is measured under the same dump."""
    plain = make_forecast_hyp()
    assert plain.forecast is not None
    panel = plain.forecast.panel.model_copy(update={"extended": ["DEMO"]})
    named = plain.model_copy(
        update={"forecast": plain.forecast.model_copy(update={"panel": panel})}
    )

    assert forecasting.inputs(plain, 3) == (
        "7c59a50c3184f41769be0ed14a1aa0428c92107be682ea6a6bae6af85cb4d9b5"
    )
    assert forecasting.inputs(named, 3) != forecasting.inputs(plain, 3)
