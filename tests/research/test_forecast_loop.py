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

from kanso import hyp, replay
from kanso.certify import certificate, child
from kanso.certify import run as run_module
from kanso.errors import Exit, PreconditionError, ValidationError
from kanso.forecast import panel as panels
from kanso.forecast import records as forecast_records
from kanso.research import forecasting, loop, records, scheduler
from kanso.research.loop import RedundantError
from kanso.research.passages import BEGUN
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

    with pytest.raises(RedundantError, match="held the same book as"):
        card(ws, store, RESPELT, "the baseline, spelt again")
    crashed = card(ws, store, OUT_OF_DOMAIN, "a negative variance")
    discarded = card(ws, store, REACHING, "reach for os")

    cards = records.cards_of(store, FORECAST_ID)
    assert [c.status for c in cards] == ["keep", "keep", "redundant", "crash", "discard"]
    assert [c.n_forecasts for c in cards] == [scored, scored, scored, 0, 0]
    assert crashed.crash_tail is not None and "origin" in crashed.crash_tail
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
    assert stall.ready is not searched
    assert stall.precheck is not None
    if searched:
        assert stall.precheck["gate"] == "deflated_skill" and stall.precheck["pass"] is False
        assert stall.precheck["evidence"]["trials"] == 2
    reference = records.reference_of(store, str(forecasting.reference_sha(store, run)))
    assert all(window == reference.window for window in windows)
    recorded = store.events(kind=scheduler.STALLED, subject=FORECAST_ID)[-1].detail
    assert recorded["ready"] is not searched and recorded["certifiable"] is False
    assert certificate.latest(store, FORECAST_ID) is None


def test_cert_run_refuses_a_forecast_card_and_reads_no_window(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forecast's best is a card `cert run` cannot certify in this version: it refuses
    before it plans or reads anything, naming the command that shows the card instead."""
    ws, store = lane
    (ws.root / "hypotheses" / FORECAST_ID / "strategy.py").write_bytes(BLEND)
    loop.begin(ws, store, FORECAST_ID)
    [best] = records.cards_of(store, FORECAST_ID)
    mocked.scripted(ws.root, certify_plan=[PLAN])
    built: list[object] = []
    monkeypatch.setattr(panels, "build", lambda *a, **k: built.append(a))

    refused = at(CliRunner(), ws.root, "cert", "run", FORECAST_ID, "--json")

    assert refused.exit_code == Exit.PRECONDITION, refused.stdout
    found = payload(refused)
    assert "is a forecast card, and this version certifies no forecast" in found["error"]
    assert f"`kanso forecast show {FORECAST_ID} --sha {best.strategy_sha[:7]}`" in found["remedy"]
    assert built == []
    assert certificate.latest(store, FORECAST_ID) is None


def test_forecast_show_prints_a_card_s_digest_and_refuses_what_answered_nothing(
    lane: tuple[Workspace, StateStore], monkeypatch: pytest.MonkeyPatch
) -> None:
    """`forecast show` reads the best without `--sha` and a card's bytes with it; it refuses a
    hypothesis with nothing kept, a sha that names no card or more than one, bytes no card
    answered, and a series no measurement holds."""
    ws, store = lane
    runner = CliRunner()

    nothing = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--json")
    assert nothing.exit_code == Exit.PRECONDITION
    assert (
        payload(nothing)["error"]
        == f"{FORECAST_ID} has no card kept, so there is no `best` to show"
    )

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
    assert unknown.exit_code == Exit.VALIDATION
    assert "names no card" in payload(unknown)["error"]
    both = at(runner, ws.root, "forecast", "show", FORECAST_ID, "--sha", "", "--json")
    assert both.exit_code == Exit.VALIDATION
    assert "is ambiguous" in payload(both)["error"]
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


@pytest.mark.parametrize("ready", [False, True], ids=["spared", "ready"])
def test_research_run_drives_a_forecast_to_its_stall_and_says_what_it_decided(
    lane: tuple[Workspace, StateStore],
    monkeypatch: pytest.MonkeyPatch,
    recorded: Recorder,
    ready: bool,
) -> None:
    """The driver proposes on a forecaster's own texts and facts — the bar's losses among them
    — a keep and then a worse forecaster; the non-keep is a stall, which `run` reports spared by
    the search correction, or ready where no research gate refuses the best."""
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
    if ready:
        monkeypatch.setattr(
            run_module,
            "precheck_at_stall",
            lambda *_a, **_k: run_module.Precheck(measured=False, reason="none read"),
        )

    ran = at(runner, ws.root, "research", "run", FORECAST_ID)

    assert ran.exit_code == Exit.OK, ran.stdout
    said = [line.split(None, 1) for line in ran.stdout.splitlines()]
    [certification] = [rest for key, *rest in said if key == "certification"]
    assert certification[0].startswith("ready ·" if ready else "spared · deflated_skill")
    stalled = store.events(kind=scheduler.STALLED, subject=FORECAST_ID)[-1].detail
    assert (stalled["ready"], stalled["certifiable"]) == (ready, False)
    statuses = [card.status for card in records.cards_of(store, FORECAST_ID)]
    assert statuses == ["keep", "keep", "discard"]
    calls = recorded.of("propose")
    assert calls and all("You improve one forecaster" in call.system for call in calls)
    assert all('"bar"' in call.system and "trailing_mean_250" in call.system for call in calls)
    assert all("n_forecasts" in call.user for call in calls[1:])


def test_a_forecast_card_is_measured_under_its_reference_panel_and_platform(
    lane: tuple[Workspace, StateStore],
) -> None:
    """A forecast's setup reads the run's panel and reference and charges nothing: its digest
    moves with the reference, the panel, the calendar and the folds, and has no venue model."""
    ws, store = lane
    run = loop.begin(ws, store, FORECAST_ID)
    setup = loop.setup_of(ws, store, run)

    assert setup.venue_model is None and setup.forecasting is not None
    held = setup.forecasting
    assert held.sha == forecasting.reference_sha(store, run)
    for moved in (
        replace(held, sha="0" * 64),
        replace(held, calendar="another"),
        replace(held, panel=replace(held.panel, sha="0" * 64)),
    ):
        assert replace(setup, forecasting=moved).measured_under != setup.measured_under
    assert replace(setup, folds=setup.folds + 1).measured_under != setup.measured_under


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


def test_series_aligns_a_forecast_s_answers_and_refuses_two_readings_of_its_outcomes(
    lane: tuple[Workspace, StateStore],
) -> None:
    """`series` lays every forecaster a card answered side by side at the scored origins, beside
    the outcomes and every naive's forecasts; it refuses a hypothesis no card answered, and one
    whose runs struck references that disagree on what was forecast."""
    ws, store = lane
    with pytest.raises(PreconditionError, match="nothing to align"):
        forecast_records.series(store, FORECAST_ID)
    run = loop.begin(ws, store, FORECAST_ID)
    name = strongest(store, run)
    kept = card(ws, store, follower(name), "answer the strongest naive")
    crashed = card(ws, store, OUT_OF_DOMAIN, "a variance below nought")
    assert crashed.status == "crash" and crashed.n_forecasts == 0
    [baseline, _, _] = records.cards_of(store, FORECAST_ID)

    found = forecast_records.series(store, FORECAST_ID)

    reference = records.reference_of(store, str(forecasting.reference_sha(store, run)))
    assert set(found.answers) == {baseline.strategy_sha, kept.strategy_sha}
    assert len(found.days) == kept.n_forecasts and found.horizons == reference.horizons
    assert found.strongest == reference.strongest == (name,)
    assert np.array_equal(found.answers[kept.strategy_sha], found.naives[name])
    assert found.y.shape == (len(found.days), 1)
    loop.end(ws, store, FORECAST_ID)
    runner = CliRunner()
    shorter = {"start": "2023-01-03", "end": "2023-06-30"}
    added(runner, ws.root, windows={**FORECAST_FILE["windows"], "research": shorter})
    mocked.scripted(ws.root, classify=[CLASSIFICATION])
    assert at(runner, ws.root, "classify", FORECAST_ID).exit_code == Exit.OK
    loop.begin(ws, store, FORECAST_ID)
    with pytest.raises(PreconditionError, match="disagree on the sessions scored") as refused:
        forecast_records.series(store, FORECAST_ID)
    assert refused.value.remedy is not None and "research end" in refused.value.remedy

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
    refuses its next card with the command that ends it; `research show --measured` reads a
    forecast's measurement against its reference; and `replay` refuses a forecast card."""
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
    with pytest.raises(PreconditionError, match="trades nothing"):
        replay.resolve(ws, store, hyp=FORECAST_ID)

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
