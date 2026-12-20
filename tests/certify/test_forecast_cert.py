"""`kanso cert run` on a forecast card, end to end: what is asked before its certification window
is read, the one place it is read, what is judged there and what each ending records.

The workspace holds 30-minute bars of one instrument on a walk written here, on the sessions the
US equity calendar opens from the warmup's first to the certification window's last: its
volatility alternates, two loud sessions and two quiet ones, four times as volatile loud, and
doubles throughout from `SHIFT`, between the two windows. So a forecaster told the alternation
(`KNOWING`) has skill against a naive library that averages it away, in both windows, and the
strongest naive of the certification window is another than research's. Every other forecaster
here is that one with a fault in it. The bars are filed in two datasets, each with a snapshot of
its own, so a run can be pinned to research's alone; a run begins on the whole.

The report's arithmetic is asked of the hand-built panels of `tests.forecast.test_runner`, which
hold two horizons and need no workspace.
"""

from __future__ import annotations

import json
import math
import re
import shutil
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
import yaml
from nautilus_trader.model.data import Bar
from typer.testing import CliRunner

from kanso.certify import certificate, looks
from kanso.certify import forecast as reporting
from kanso.certify import run as certify_run
from kanso.certify.plan import plan as make_plan
from kanso.classify.constructs.forecast import NEVER_COMPOSED
from kanso.cli.cert import _horizon as horizon_line
from kanso.criteria.context import ForecastReading
from kanso.criteria.library import RETIRED_SKIP, forecast_objectives
from kanso.criteria.run import ForecastRun, midnight_ns
from kanso.data import catalog
from kanso.data.closures import US_EQUITY
from kanso.data.loader import DatasetRef
from kanso.data.loaders.points import bar_type, instrument_id, make_bar
from kanso.errors import Exit, PreconditionError
from kanso.forecast import panel as panels
from kanso.forecast import reference
from kanso.forecast import runner as forecaster
from kanso.forecast.panel import Panel
from kanso.forecast.reference import Reference
from kanso.hyp import show
from kanso.hyp.registry import hypothesis_of
from kanso.research import forecasting, records, scheduler
from kanso.schemas import Certificate, EvaluatedGate, load_yaml
from kanso.state import StateStore
from kanso.workspace import find
from tests.cli import mocked
from tests.cli.conftest import (
    INSTRUMENT,
    SYMBOL,
    VENUE,
    at,
    fresh_cursors,
    no_ambient_credentials,
    payload,
    run,
    write_instruments,
)
from tests.cli.test_forecast import (
    CLASSIFICATION,
    FIRST,
    FORECAST_FILE,
    FORECAST_ID,
    PLAN,
    RESEARCH,
    WARMUP,
    added,
    daily_bars,
    daily_dataset,
    sessions_of,
)
from tests.forecast.test_reference import EVENT
from tests.forecast.test_runner import ORACLE, Card, card
from tests.params import pairs
from tests.research.conftest import recorded
from tests.research.mocked import Recorder
from tests.research.test_forecast_loop import CONSTANT, deflated
from tests.screen.conftest import TAPE, TAPE_ID, tape, tape_type

__all__ = ["fresh_cursors", "no_ambient_credentials", "recorded", "card"]

CERTIFICATION = (date(2023, 9, 1), date(2023, 10, 31))
"""Forty-two sessions, of which the last answers for a session outside the window."""

SCORED = 41

DAYS = sessions_of(FIRST, CERTIFICATION[1])
"""Every session of the panel, the warmup's first at nought."""

SHIFT = DAYS.index(date(2023, 8, 10))
"""The first session of the doubled volatility, after research and before certification."""

NEW_YORK = ZoneInfo("America/New_York")

KNOWING = f'''"""Answer the variance of the walk's alternating volatility."""

from dataclasses import dataclass

from kanso.forecast.history import History


@dataclass(frozen=True)
class Config:
    low: float = 0.0015
    high: float = 0.006


def forecast(history: History, state: dict, config: Config) -> list[float]:
    answers = []
    for h in history.horizons:
        t = history.origin + h
        loud = t % 4 < 2
        sigma = config.high if loud else config.low
        answers.append(13 * (2 * sigma if t >= {SHIFT} else sigma) ** 2)
    return answers
'''
"""A forecaster told the walk: which sessions are loud, how loud, and when that doubles."""

OPENS = DAYS.index(CERTIFICATION[0])
"""The certification window's first session."""


def faulty(line: str) -> str:
    """`KNOWING` with `line` run before each answer."""
    return KNOWING.replace("        loud = t", f"        {line}\n        loud = t")


FADING = KNOWING.replace("loud = t % 4 < 2", f"loud = (t % 4 < 2) == (t <= {OPENS})")
"""Skilled through research, and answering loud for quiet from the certification window on."""

DYING = faulty(f'if t > {DAYS.index(date(2023, 9, 15))}: raise RuntimeError("lost in the window")')
"""A forecaster that raises part way through the certification window."""

SEEDED = KNOWING.replace(
    "    return answers\n",
    "    return [answer * (1 + history.seed / 2**64) for answer in answers]\n",
)
"""One whose answers are scaled by the card's own seed."""

BRITTLE = faulty('if config.low != 0.0015: raise ValueError("low is not mine")')
"""A forecaster that runs only where its `Config` was left."""

BRITTLE_LATE = faulty(
    f'if config.low != 0.0015 and t > {OPENS}: raise ValueError("low is not mine")'
)
"""One whose moved `Config` raises only once the certification window has opened."""

PLATEAU: dict[str, Any] = {
    "id": "param_plateau",
    "stage": "cert",
    "params": pairs({"perturb_pct": 10.0, "keep_fraction": 0.0}),
    "rationale": "the hold-out skill survives a move of every parameter",
}

CORRECTION = deflated(0.9)["gates"][0]
"""The search correction a plan carries once the search has two draws."""


def planned(*more: dict[str, Any]) -> dict[str, Any]:
    """`PLAN` with these gates beside its own."""
    return {**PLAN, "gates": [*more, *PLAN["gates"]]}


def walk(days: list[date], seed: int = 11) -> list[Any]:
    """DEMO's 30-minute bars over `days`, each stamped at its close, whose log price moves by a
    normal step of the session's volatility a bar."""
    rng = np.random.default_rng(seed)
    kind = bar_type(instrument_id(SYMBOL, VENUE), "30m")
    assert US_EQUITY.hours is not None
    found, price = [], 100_000
    for n, day in enumerate(days):
        sigma = (0.006 if n % 4 < 2 else 0.0015) * (2 if n >= SHIFT else 1)
        opened = datetime.combine(day, US_EQUITY.hours[0], tzinfo=NEW_YORK)
        closes = US_EQUITY.close_at(day)
        assert closes is not None
        for slot in range(1, int((closes - opened) / timedelta(minutes=30)) + 1):
            start, price = price, round(price * math.exp(rng.normal(0.0, sigma)))
            stamp = int((opened + slot * timedelta(minutes=30)).timestamp()) * 10**9
            ohlc = (start, max(start, price), min(start, price), price)
            found.append(make_bar(kind, ohlc, 100, 2, 0, stamp, stamp))
    return found


@pytest.fixture(autouse=True)
def fresh_process() -> None:
    """Every command of an operator's is a process of its own, which holds no run's panel."""
    forecasting._BUILT.clear()


@pytest.fixture(scope="module")
def _walked(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The walk in a workspace, research's bars in one snapshot and both windows' in the next,
    with the forecast registered, classified and seeded with `KNOWING`. Built once."""
    cli = CliRunner()
    root = tmp_path_factory.mktemp("certified") / "ws"
    assert run(cli, "init", root).exit_code == Exit.OK
    write_instruments(root)
    resolved = at(cli, root, "data", "instruments", "resolve", "--as-of", str(FIRST))
    assert resolved.exit_code == Exit.OK, resolved.stdout
    ws, bars = find(root), walk(DAYS)
    held = sum(1 for bar in bars if bar.ts_init < midnight_ns(RESEARCH[1] + timedelta(days=1)))
    parts = ((bars[:held], (FIRST, RESEARCH[1])), (bars[held:], (date(2023, 8, 1), DAYS[-1])))
    for points, span in parts:
        ref = DatasetRef(
            dataset_id="",
            instrument=INSTRUMENT,
            type="bar",
            resolution="30m",
            span=span,
            adjusted=False,
            publication="realtime",
        )
        catalog.write(ws, points, ref=ref, source="synthetic")
        assert at(cli, root, "data", "snapshot").exit_code == Exit.OK
    added(cli, root)
    mocked.scripted(root, classify=[CLASSIFICATION], certify_plan=[PLAN])
    classified = at(cli, root, "classify", FORECAST_ID)
    assert classified.exit_code == Exit.OK, classified.stdout
    _seed(root, KNOWING)
    return root


@pytest.fixture(scope="module")
def _known(_walked: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """That workspace with a run begun, `KNOWING` its baseline and its best. Built once."""
    return _begun(_copied(_walked, tmp_path_factory.mktemp("known") / "ws"), KNOWING)


@pytest.fixture
def walked(_walked: Path, tmp_path: Path) -> Path:
    """A fresh copy of the workspace no run has begun in."""
    return _copied(_walked, tmp_path / "ws")


@pytest.fixture
def known(_known: Path, tmp_path: Path) -> Path:
    """A fresh copy of the workspace whose best is `KNOWING`."""
    return _copied(_known, tmp_path / "ws")


def _copied(held: Path, root: Path) -> Path:
    shutil.copytree(held, root, symlinks=True)
    return root


def _seed(root: Path, source: str) -> None:
    (root / "hypotheses" / FORECAST_ID / "strategy.py").write_text(source, encoding="utf-8")


def _begun(root: Path, source: str) -> Path:
    """`root` with a run begun on `source`, its baseline kept as the best."""
    _seed(root, source)
    begun = at(CliRunner(), root, "research", "begin", FORECAST_ID)
    assert begun.exit_code == Exit.OK, begun.stdout
    return root


def _command(root: Path, *args: object, exits: Exit = Exit.OK) -> dict[str, Any]:
    """One command's `--json` object, at the exit it must end with."""
    result = at(CliRunner(), root, *args, "--json")
    assert result.exit_code == exits, result.stdout
    return payload(result)


def _certified(root: Path) -> dict[str, Any]:
    """`kanso cert run` on the best, as its one object."""
    return _command(root, "cert", "run", FORECAST_ID)


def _refused(root: Path, *args: object) -> tuple[str, str]:
    """What `kanso cert run` is refused with at exit 2: the message and the remedy."""
    found = _command(root, "cert", "run", FORECAST_ID, *args, exits=Exit.PRECONDITION)
    return found["error"], found["remedy"]


def _planned(root: Path, *more: dict[str, Any]) -> None:
    """Pin `PLAN` with these gates beside its own."""
    mocked.scripted(root, certify_plan=[planned(*more)])
    _command(root, "cert", "plan", FORECAST_ID)


def _carded(root: Path, source: str, desc: str) -> dict[str, Any]:
    """Card `source` in the open run."""
    with StateStore(root / "state.db") as store:
        lane = records.require_active(store, FORECAST_ID).dir
    (root / lane / "strategy.py").write_text(source, encoding="utf-8")
    return _command(root, "research", "card", FORECAST_ID, "--desc", desc)


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> list[tuple[date, date]]:
    """The window of every panel built from here on, as it is built."""
    seen: list[tuple[date, date]] = []
    built = panels.build
    monkeypatch.setattr(panels, "build", lambda *a, **k: seen.append(a[2]) or built(*a, **k))
    return seen


def _read(windows: list[tuple[date, date]]) -> int:
    """How many of these panels reach past the research window."""
    return sum(1 for _, last in windows if last > RESEARCH[1])


def _looks(root: Path) -> looks.Looks:
    """The looks the lineage has taken at the certification window."""
    with StateStore(root / "state.db") as store:
        return looks.looks(store, FORECAST_ID, CERTIFICATION)


def _reads(root: Path) -> list[Any]:
    """The reads of the certification window recorded in the store."""
    with StateStore(root / "state.db") as store:
        return store.events(kind=looks.READ, subject=FORECAST_ID)


def _standing(root: Path) -> tuple[str, int]:
    """The hypothesis's status and how many of its certifications have failed in a row."""
    with StateStore(root / "state.db") as store:
        row = store.connection.execute(
            "SELECT status, consecutive_cert_failures FROM hypotheses WHERE hyp_id = ?",
            (FORECAST_ID,),
        ).fetchone()
    return str(row[0]), int(row[1])


def _inbox(root: Path) -> list[dict[str, Any]]:
    return _command(root, "inbox")["entries"]


def _gates(made: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {gate["id"]: gate for gate in made["gates"]}


def _other_way(that: str = "answers") -> str:
    """The way out a card that cannot be certified as it was answered is refused with."""
    return (
        f"run `kanso research begin {FORECAST_ID}`, then certify a card that {that}; a "
        "forecaster that fails this way again has to be changed"
    )


# -- the window is read once, after everything else ---------------------------------------


def test_a_forecast_is_certified_on_its_window_and_the_window_is_read_once(
    known: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stall and a plan build no panel past research. `cert run` builds one, from the research
    window's start to the certification window's end, after the research window's own and with
    its read already committed: another connection to the store holds the event by then."""
    built = panels.build
    seen: list[tuple[tuple[date, date], int]] = []

    def build(*args: Any, **options: Any) -> Any:
        seen.append((args[2], len(_reads(known))))
        return built(*args, **options)

    monkeypatch.setattr(panels, "build", build)
    _planned(known, PLATEAU)
    with StateStore(known / "state.db") as store:
        stall = scheduler.on_stall(find(known), store, FORECAST_ID)
    assert (stall.ready, stall.certifiable) == (True, False)
    assert all(window == RESEARCH for window, _ in seen)

    seen.clear()
    made = _certified(known)

    assert made["verdict"] == "pass"
    assert seen == [(RESEARCH, 0), ((RESEARCH[0], CERTIFICATION[1]), 1)]
    [read] = _reads(known)
    assert read.detail == {
        "strategy_sha": made["strategy_sha"],
        "hypothesis_sha": made["hypothesis_sha"],
        "plan_version": made["plan_version"],
        "nautilus_version": made["nautilus_version"],
    }


def test_a_passing_forecast_is_certified_and_composes_nothing(known: Path) -> None:
    made = _certified(known)

    assert (made["verdict"], made["status"], made["venue_model"]) == ("pass", "certified", None)
    assert made["net_per_trade"] is None and made["period_stops"] is None
    assert _standing(known) == ("certified", 0)
    assert not (known / "strategies").exists()
    assert _inbox(known) == []
    with StateStore(known / "state.db") as store:
        [event] = store.events(kind=certify_run.FORECAST_CERTIFIED, subject=FORECAST_ID)
        assert event.detail == {"sha": made["strategy_sha"][:7], "composed": None}
        assert store.events(kind="composed") == []
        assert store.connection.execute("SELECT count(*) FROM strategies").fetchone()[0] == 0

    refused = _command(known, "strat", "compose", FORECAST_ID, exits=Exit.PRECONDITION)

    assert refused["error"] == f"{FORECAST_ID}: {NEVER_COMPOSED}"
    assert refused["remedy"] == f"kanso cert show {FORECAST_ID}"
    assert not (known / "strategies").exists()


def test_a_failing_forecast_returns_to_research(walked: Path) -> None:
    """A forecaster the certification window refuses: the failure counts, the hypothesis goes
    back to research, and the inbox names the gates that refused it and none of their numbers.
    Asked to compose it, kanso says no forecast ever is, not that a pass would let it."""
    toml = walked / "kanso.toml"
    toml.write_text(toml.read_text("utf-8").replace("n_fail = 3", "n_fail = 1"), encoding="utf-8")
    _begun(walked, FADING)

    made = _certified(walked)

    assert (made["verdict"], made["status"]) == ("fail", "researching")
    assert made["forecast"]["skill"] < 0 < made["forecast"]["research_skill"]
    gates = _gates(made)
    failed = [name for name, gate in gates.items() if not gate["pass"]]
    assert sorted(failed) == ["embargoed_window", "holdout_skill"]
    assert _standing(walked) == ("researching", 1)
    [entry] = _inbox(walked)
    assert (entry["kind"], entry["subject"]) == ("cert_failed", FORECAST_ID)
    assert entry["summary"] == (
        f"1 consecutive certification failures over 1 trials; {made['strategy_sha'][:7]} failed "
        f"on {', '.join(gate['id'] for gate in made['gates'] if not gate['pass'])}"
    )
    with StateStore(walked / "state.db") as store:
        assert store.events(kind=certify_run.FORECAST_CERTIFIED) == []

    refused = _command(walked, "strat", "compose", FORECAST_ID, exits=Exit.PRECONDITION)

    assert refused["error"] == f"{FORECAST_ID}: {NEVER_COMPOSED}"
    assert refused["remedy"] == f"kanso cert show {FORECAST_ID}"


def test_a_forecaster_is_streamed_under_its_card_s_seed(walked: Path) -> None:
    """One that draws from `history.seed` answers the certification stream as it answered its
    card, so it is certified rather than refused once its window has been read."""
    _begun(walked, SEEDED)

    made = _certified(walked)

    assert made["verdict"] == "pass" and made["forecast"]["skill"] > 0


# -- what leaves the window unread --------------------------------------------------------


def test_a_refused_research_gate_leaves_the_window_unread(
    walked: Path, windows: list[tuple[date, date]]
) -> None:
    """`research_plateau`, which no stall of a forecast judges, refuses a forecaster that runs
    only where its `Config` was left. The certificate says so and fails; its window is not read,
    nothing is a look, and the correction's reading of the search is recorded with it. A gate
    the toolbox has since retired says only that."""
    _begun(walked, CONSTANT.decode())
    _carded(walked, BRITTLE, "know the walk")
    _planned(walked, CORRECTION, PLATEAU)
    path = walked / "certificates" / FORECAST_ID / "plan.yaml"
    plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    retired = {"id": "parity_replay", "stage": "cert", "params": {}, "rationale": "an older plan's"}
    path.write_text(yaml.safe_dump({**plan, "gates": [*plan["gates"], retired]}), encoding="utf-8")
    windows.clear()

    made = _certified(walked)

    assert _read(windows) == 0 and _reads(walked) == []
    assert (made["verdict"], made["status"]) == ("fail", "researching")
    assert made["holdout"] is None and made["forecast"] is None
    assert (made["objective"]["value"], made["objective"]["se"]) == (0.0, 0.0)
    assert made["power"]["research"] > 0
    gates = _gates(made)
    assert [gate["id"] for gate in made["gates"]] == [gate["id"] for gate in plan["gates"]] + [
        "parity_replay"
    ]
    for judged in ("deflated_skill", "walk_forward_consistency"):
        assert gates[judged]["pass"] and gates[judged]["skipped"] is None
    assert gates["research_plateau"]["pass"] is False
    assert (
        gates["parity_replay"]["skipped"] == RETIRED_SKIP and not gates["parity_replay"]["evidence"]
    )
    for unread in ("holdout_skill", "param_plateau", "embargoed_window", "publication_lag"):
        assert gates[unread]["skipped"] == certify_run.RESEARCH_REFUSED
        assert gates[unread]["evidence"] == {looks.UNREAD: ["research_plateau"]}
    assert _looks(walked).prior == ()
    with StateStore(walked / "state.db") as store:
        [reading] = looks.readings(store, FORECAST_ID, "deflated_skill")
    assert reading.trials == 2


def test_every_stored_research_gate_is_judged_after_the_first_refuses(
    walked: Path, windows: list[tuple[date, date]]
) -> None:
    """A forecaster far under the naive, named by its sha: its search correction refuses it and
    `walk_forward_consistency` is judged all the same, so the certificate names both as what
    refused it, and as why the window was left unread. `research_plateau`, which would answer
    the window again, is not judged."""
    _begun(walked, CONSTANT.decode())
    _carded(walked, KNOWING, "know the walk")
    weak, _ = _shas(walked)
    _planned(walked, CORRECTION, PLATEAU)
    windows.clear()

    made = _command(walked, "cert", "run", FORECAST_ID, "--sha", weak)

    assert _read(windows) == 0 and _reads(walked) == []
    gates = _gates(made)
    refused = ["deflated_skill", "walk_forward_consistency"]
    assert [name for name, gate in gates.items() if not gate["pass"]] == refused
    assert all(gates[name]["skipped"] is None for name in refused)
    assert gates["research_plateau"]["skipped"] == certify_run.RESEARCH_FAILED
    assert gates["holdout_skill"]["evidence"] == {looks.UNREAD: refused}


def _shas(root: Path) -> list[str]:
    """The forecasters carded, oldest first."""
    with StateStore(root / "state.db") as store:
        return [card.strategy_sha for card in records.cards_of(store, FORECAST_ID)]


def _flipped(root: Path) -> tuple[date, float]:
    """The best's measurement stored again with the lowest bit of its first scored answer
    turned: that origin's date, and what the card then says it answered."""
    with StateStore(root / "state.db") as store:
        [card] = records.cards_of(store, FORECAST_ID)
        held = records.measurement_of(store, card)
        assert held is not None and held.forecast is not None and held.reference is not None
        answers = held.forecast.run.forecasts.copy()
        origin = int(np.flatnonzero(held.forecast.run.scored)[0])
        answers.view(np.uint32)[origin, 0] ^= 1
        moved = replace(held, run=replace(held.forecast.run, forecasts=answers))
        sha = records.record_measurement(store, moved)
        store.connection.execute("UPDATE cards SET measured_sha = ?", (sha,))
        return held.reference.days[origin], float(answers[origin, 0])


def test_one_flipped_bit_of_the_card_is_refused_with_the_window_unread(
    known: Path, windows: list[tuple[date, date]]
) -> None:
    day, was = _flipped(known)
    _planned(known)
    windows.clear()

    error, remedy = _refused(known)

    assert f"does not reproduce its card: at {day} for 1 session(s) ahead it answered" in error
    assert f"and the card holds {was!r}; numpy, Python or the platform moved since" in error
    assert certify_run.READ_BY_THEN not in error
    assert remedy == _other_way("answers the same twice")
    assert windows == [RESEARCH] and _reads(known) == []
    assert _looks(known).prior == ()
    with StateStore(known / "state.db") as store:
        assert certificate.latest(store, FORECAST_ID) is None


def test_a_card_that_crashes_when_it_is_answered_again_is_refused_with_the_window_unread(
    known: Path, windows: list[tuple[date, date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last line of what the forecaster said is the refusal's, and a child that said nothing
    leaves its reason alone."""
    answered = forecaster.card
    for tail, said in (("Traceback\nValueError: gone\n", ": ValueError: gone"), (None, "")):
        crash = partial(_crash, answered, tail)
        monkeypatch.setattr(forecaster, "card", crash)
        error, remedy = _refused(known)
        assert error.endswith(f" of {FORECAST_ID} did not answer again: exception{said}")
        assert remedy == _other_way()
    assert _read(windows) == 0 and _reads(known) == []


def _crash(answered: Callable[[Any], Any], tail: str | None, request: Any) -> Any:
    return replace(answered(request), crashed=True, reason="exception", traceback_tail=tail)


def test_an_inadmissible_snapshot_fails_the_plan_and_takes_no_look(
    known: Path, windows: list[tuple[date, date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dataset nobody declared the publication of: every gate fails with the reason, and no
    panel is built, no forecaster answered and no look taken."""
    _planned(known)
    _undeclared(known)
    monkeypatch.setattr(forecaster, "stream", _never)
    windows.clear()

    made = _certified(known)

    assert (made["verdict"], made["status"]) == ("fail", "researching")
    assert made["forecast"] is None and made["holdout"] is None and made["power"] is None
    assert [gate["pass"] for gate in made["gates"]] == [False] * len(PLAN["gates"])
    for gate in made["gates"]:
        [reason] = gate["evidence"][looks.INADMISSIBLE]
        assert reason.endswith("nobody declared when its points became public")
    assert windows == [] and _reads(known) == [] and _looks(known).prior == ()


def _undeclared(root: Path) -> None:
    """The certification window's bars, with a publication nobody declared."""
    [path] = (root / "catalog" / "manifests").glob("*-20231031.yaml")
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**held, "publication": "unknown"}), encoding="utf-8")


def _never(*_args: object, **_options: object) -> None:
    raise AssertionError("a forecaster was answered")


def test_a_snapshot_of_research_alone_is_refused_before_anything_is_read(
    walked: Path, windows: list[tuple[date, date]]
) -> None:
    """A run begun before the certification window's data was in a snapshot: its card cannot be
    certified on data its run never pinned, and the refusal builds nothing."""
    snapshots = walked / "catalog" / "snapshots"
    [whole] = [path for path in snapshots.iterdir() if "-20231031" in path.read_text("utf-8")]
    held = whole.read_bytes()
    whole.unlink()
    _begun(walked, KNOWING)
    whole.write_bytes(held)
    windows.clear()

    error, remedy = _refused(walked)

    [pinned] = [path.stem for path in snapshots.iterdir() if path != whole]
    assert error.startswith(f"the snapshot {pinned[:12]} that ")
    assert error.endswith(
        f" was carded on does not cover {INSTRUMENT} bar 30m over {FIRST}..{CERTIFICATION[1]}, "
        "the warmup to the end of the certification window"
    )
    assert remedy == (
        "load the data and run `kanso data snapshot`, then "
        f"`kanso research begin {FORECAST_ID}` for a card on it"
    )
    assert windows == [] and _reads(walked) == []


def test_a_snapshot_short_of_one_series_names_that_series_alone(
    walked: Path, windows: list[tuple[date, date]]
) -> None:
    """The panel's slot bars are held to the window's end and its daily ones are not, so the
    daily ones are what there is to load."""
    _with_daily(walked, sessions_of(FIRST, RESEARCH[1]))
    _begun(walked, KNOWING)
    windows.clear()

    error, _ = _refused(walked)

    assert f" does not cover {INSTRUMENT} bar 1d over {FIRST}..{CERTIFICATION[1]}, " in error
    assert "30m" not in error and windows == [] and _reads(walked) == []


def test_a_file_of_other_bytes_at_the_certified_name_is_refused_before_the_read(
    known: Path, windows: list[tuple[date, date]]
) -> None:
    """The certified bytes are filed beside the certificate, so other bytes standing there refuse
    it: something that is known before anything is read."""
    _planned(known)
    [sha] = _shas(known)
    beside = certificate.source_file(find(known), FORECAST_ID, sha)
    beside.write_bytes(KNOWING.encode() + b"\n")
    windows.clear()

    error, _ = _refused(known)

    assert error == (
        f"{beside} holds different bytes than the strategy being certified; two subjects share "
        f"the prefix {sha[:7]}"
    )
    assert windows == [] and _reads(known) == [] and _looks(known).prior == ()


def _registered(root: Path, *more: dict[str, Any], **changes: Any) -> None:
    """The forecast registered again with these fields of its file, and classified."""
    added(CliRunner(), root, **changes)
    mocked.scripted(root, classify=[CLASSIFICATION], certify_plan=[planned(*more)])
    _command(root, "classify", FORECAST_ID)


def test_a_fold_the_calendar_leaves_empty_is_refused_before_the_read(
    walked: Path, windows: list[tuple[date, date]]
) -> None:
    """Four sessions in four folds: the last session answers for one outside the window, so its
    fold could score nothing however whole the data is, and the calendar says so."""
    short = {"start": "2023-09-05", "end": "2023-09-08"}
    _registered(walked, windows={**FORECAST_FILE["windows"], "certification": short})
    _begun(walked, KNOWING)
    windows.clear()

    error, remedy = _refused(walked)

    assert error.startswith("fold 4 of the 4 equal spans of 2023-09-05 to 2023-09-08 scores no")
    assert "set `[research] folds` in kanso.toml to fewer folds" in remedy
    assert remedy.endswith(f"; then `kanso research begin {FORECAST_ID}`")
    assert windows == [] and _reads(walked) == []


def test_a_window_the_calendar_ends_with_is_refused_before_the_read(
    known: Path, windows: list[tuple[date, date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The last session of a window names the sessions its forecasts are for, and a calendar that
    ends with the window holds none of them: the panel of it would be refused, so the read is
    never made."""
    _planned(known)
    ends = replace(US_EQUITY, last=CERTIFICATION[1])
    monkeypatch.setattr(certify_run, "calendar_of", lambda _: ends)
    windows.clear()

    error, _ = _refused(known)

    assert error.startswith(f"window: its last session, {CERTIFICATION[1]}, names the 1 session(s)")
    assert windows == [] and _reads(known) == []


# -- a read is a look ---------------------------------------------------------------------


def test_answers_that_change_on_the_longer_stream_are_refused_and_counted(
    known: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forecaster whose research answers move once later sessions follow them is refused inside
    the stream, where its window has been read, and says the read was a look."""
    streamed = forecaster.stream

    def stream(*args: Any, **options: Any) -> Any:
        made = streamed(*args, **options)
        if args[4][1] <= RESEARCH[1]:
            return made
        answers = made.run.forecasts.copy()
        answers.view(np.uint32)[WARMUP, 0] ^= 1
        return replace(made, run=replace(made.run, forecasts=answers))

    monkeypatch.setattr(forecaster, "stream", stream)

    error, remedy = _refused(known)

    assert f"does not reproduce its card: at {RESEARCH[0]} for 1 session(s) ahead" in error
    assert error.endswith(certify_run.READ_BY_THEN)
    assert remedy == _other_way("answers the same twice")
    assert len(_looks(known).prior) == 1
    with StateStore(known / "state.db") as store:
        assert certificate.latest(store, FORECAST_ID) is None
    assert _standing(known) == ("candidate", 0)


def test_a_run_that_dies_after_the_read_is_one_look_however_often_it_dies(
    walked: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forecaster that raises in the window, twice, then a kill in it: one certification, one
    look. Under the next plan it is another certification, and another look when it dies; the
    planner was shown the first, which adds nothing to the bound."""
    _begun(walked, DYING)
    for _ in range(2):
        error, _ = _refused(walked)
        assert "did not answer again: exception: RuntimeError: lost in the window" in error
        assert error.endswith(certify_run.READ_BY_THEN)
        assert len(_looks(walked).prior) == 1
    with monkeypatch.context() as killed:
        killed.setattr(certify_run, "_judge_holdout", _killed)
        with StateStore(walked / "state.db") as store, pytest.raises(KeyboardInterrupt):
            certify_run.certify(find(walked), store, FORECAST_ID)
    assert len(_reads(walked)) == 3
    [look] = _looks(walked).prior
    assert (look.plan_version, look.level) == (1, None)

    again = _command(walked, "cert", "plan", FORECAST_ID, "--replan")

    assert (again["inputs"]["looks"], again["inputs"]["looks_bound"]) == (1, 0.0)
    _refused(walked)
    assert [each.plan_version for each in _looks(walked).prior] == [1, 2]


def _killed(*_args: object) -> None:
    raise KeyboardInterrupt


def test_an_interrupt_says_the_look_was_taken_once_the_window_is_read(
    known: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Before the read it prints nothing, as everywhere; after it, the one line an operator
    needs, on standard error, with standard output still holding no object."""
    with monkeypatch.context() as early:
        early.setattr(forecaster, "card", _killed)
        stopped = at(CliRunner(), known, "cert", "run", FORECAST_ID, "--json")
    assert (stopped.exit_code, stopped.stdout, stopped.stderr) == (130, "", "")
    assert _looks(known).prior == ()

    monkeypatch.setattr(certify_run, "_judge_holdout", _killed)
    stopped = at(CliRunner(), known, "cert", "run", FORECAST_ID, "--json")

    assert (stopped.exit_code, stopped.stdout) == (130, "")
    assert stopped.stderr == f"interrupted{certify_run.READ_BY_THEN}\n"
    assert len(_looks(known).prior) == 1


def test_a_fault_recording_the_certificate_says_the_look_was_taken(
    known: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A disk that fills as the certificate is written, after everything was judged: the fault
    reads as it would anywhere, and says what it cost."""

    def full(*_args: object) -> None:
        raise OSError("no space left on device")

    monkeypatch.setattr(certificate, "write", full)

    failed = _command(known, "cert", "run", FORECAST_ID, exits=Exit.ERROR)

    assert failed["error"] == f"OSError: no space left on device{certify_run.READ_BY_THEN}"
    assert len(_looks(known).prior) == 1
    with StateStore(known / "state.db") as store:
        assert certificate.latest(store, FORECAST_ID) is None


def test_the_second_of_two_certifications_made_at_once_leaves_the_first_s_whole(
    known: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both find nothing to repeat when they start. The one that finishes second is refused, with
    the file and the row the first wrote as they were, and the two are one look."""
    judge = certify_run._judge_holdout
    first: list[dict[str, Any]] = []

    def overtaken(*args: Any) -> Any:
        monkeypatch.setattr(certify_run, "_judge_holdout", judge)
        first.append(_certified(known))
        return judge(*args)

    monkeypatch.setattr(certify_run, "_judge_holdout", overtaken)

    error, remedy = _refused(known)

    assert " already certified " in error and "a certificate is immutable" in error
    assert error.endswith(certify_run.READ_BY_THEN)
    assert remedy == "research a better strategy, replan, or upgrade the engine"
    [made] = first
    with StateStore(known / "state.db") as store:
        held = certificate.latest(store, FORECAST_ID)
    assert held == load_yaml(Certificate, Path(made["path"]))
    assert held is not None and held.holdout is not None and held.holdout.look == 1
    assert len(_reads(known)) == 2 and len(_looks(known).prior) == 1


def test_the_look_a_certificate_records_leaves_out_its_own_read(known: Path) -> None:
    """A certification's recorded read is its own look, so its certificate is the first at the
    window, and stands for the read once written: the next one to ask is told of one look."""
    made = _certified(known)

    assert len(_reads(known)) == 1
    assert made["holdout"] == {
        "window_start": str(CERTIFICATION[0]),
        "window_end": str(CERTIFICATION[1]),
        "look": 1,
        "lineage": [FORECAST_ID],
        "bound": 0.05,
    }
    [look] = _looks(known).prior
    assert (look.sha7, look.level) == (made["strategy_sha"][:7], 0.05)


def test_a_read_is_not_hidden_by_a_certificate_that_read_nothing(walked: Path) -> None:
    """The certification that died in the window ends, on data since found inadmissible, in a
    certificate of the same key that read nothing: the look is the read's, and stays."""
    _begun(walked, DYING)
    _refused(walked)
    _undeclared(walked)

    made = _certified(walked)

    assert made["holdout"] is None
    [read] = _reads(walked)
    assert read.detail["strategy_sha"] == made["strategy_sha"]
    assert len(_looks(walked).prior) == 1


# -- what is judged there -----------------------------------------------------------------


def test_no_planned_gate_skips_on_a_certificate_that_read_the_window(walked: Path) -> None:
    """Every cert gate a forecast's plan can carry is handed what it judges by: none is recorded
    as passing for want of it."""
    _begun(walked, CONSTANT.decode())
    _carded(walked, KNOWING, "know the walk")
    _planned(walked, CORRECTION, PLATEAU)

    made = _certified(walked)

    assert {gate["id"]: gate["skipped"] for gate in made["gates"]} == dict.fromkeys(
        [gate["id"] for gate in planned(CORRECTION, PLATEAU)["gates"]]
    )
    assert made["verdict"] == "pass"


def test_each_gate_reads_its_own_window(known: Path, _walked: Path, tmp_path: Path) -> None:
    """Two forecasters that answer alike through research and opposite after it: every research
    gate reads the same of both, and every gate that judges the hold-out parts them."""
    steady = _gates(_certified(known))
    fading = _gates(_certified(_begun(_copied(_walked, tmp_path / "fading"), FADING)))

    for name in ("walk_forward_consistency", "research_plateau"):
        assert steady[name]["evidence"] == fading[name]["evidence"], name
    assert (
        steady["embargoed_window"]["evidence"]["research"]
        == (fading["embargoed_window"]["evidence"]["research"])
    )
    for name in ("embargoed_window", "holdout_skill"):
        assert (steady[name]["pass"], fading[name]["pass"]) == (True, False), name


def test_the_strongest_naive_is_chosen_on_the_hold_out(known: Path) -> None:
    """The volatility doubles between the windows, so the long averages research could not beat
    lag it: the certification window's bar is the member least lossy there, at its loss there."""
    made = _certified(known)

    [row] = made["forecast"]["horizons"]
    losses = {name: loss for name, loss in row["losses"].items() if loss is not None}
    assert row["naive"] == min(losses, key=lambda name: losses[name])
    assert row["naive_loss"] == losses[row["naive"]]
    with StateStore(known / "state.db") as store:
        [run_record] = records.runs_of(store, FORECAST_ID)
        sha = forecasting.reference_sha(store, run_record)
        assert sha is not None
        research = records.reference_of(store, sha)
        ws = find(known)
        held = hypothesis_of(ws, store, FORECAST_ID)
    assert research.strongest[0] != row["naive"]
    assert research.normaliser[0] != row["naive_loss"]

    assert held.forecast is not None
    panel = panels.build(
        catalog.open_catalog(ws),
        held.forecast,
        (RESEARCH[0], CERTIFICATION[1]),
        resolution="30m",
        warmup=WARMUP,
    )
    bars = panel.bars[INSTRUMENT].ohlcv
    closes = [np.log(session[~np.isnan(session[:, 3]), 3]) for session in bars]
    variance = np.array(
        [np.sum(np.diff(closes[t], prepend=closes[t - 1][-1:]) ** 2) for t in range(1, len(closes))]
    )
    edges = np.linspace(midnight_ns(CERTIFICATION[0]), midnight_ns(date(2023, 11, 1)), 5)
    spans: list[list[float]] = [[], [], [], []]
    for t in range(OPENS, len(DAYS) - 1):
        ratio = variance[t] / variance[: t - 1].mean()
        fold = int(np.searchsorted(edges, int(panel.bars[INSTRUMENT].decisions[t]), "right")) - 1
        spans[fold].append(ratio - math.log(ratio) - 1)
    assert sum(map(len, spans)) == made["forecast"]["origins"] == SCORED
    expanding = float(np.mean([np.mean(span) for span in spans]))
    assert losses["expanding_mean"] == pytest.approx(expanding, rel=1e-5)


def _taped(root: Path, early: date) -> None:
    """The workspace holding the suite's custom type as well, a point at 13:00 UTC every calendar
    day of the panel, published fifteen minutes after it as the `delayed_trade` rule says, but for
    the point of `early`, published at once; and the forecast reading it as its signal."""
    (root / "kanso_ext").mkdir(exist_ok=True)
    (root / "kanso_ext" / f"{TAPE_ID}.py").write_text(TAPE, encoding="utf-8")
    days = [FIRST + timedelta(days=n) for n in range((CERTIFICATION[1] - FIRST).days + 1)]
    events = [midnight_ns(day) + 13 * 3600 * 10**9 for day in days]
    delays = [0 if day == early else 900 * 10**9 for day in days]
    rows = [(event + delay, 0.5, 1) for event, delay in zip(events, delays, strict=True)]
    ref = DatasetRef(
        dataset_id="",
        instrument=INSTRUMENT,
        type=TAPE_ID,
        resolution=None,
        span=(FIRST, CERTIFICATION[1]),
        adjusted=False,
        publication="realtime",
    )
    points = tape(tape_type(root / "kanso_ext"), INSTRUMENT, rows, events)
    catalog.write(find(root), points, ref=ref, source="synthetic")
    _frozen_under(root, f"*-{TAPE_ID}-*", "delayed_trade")
    panel = {**FORECAST_FILE["forecast"]["panel"], "signals": [TAPE_ID]}
    _registered(
        root,
        data_requirements=["bar", TAPE_ID],
        forecast={**FORECAST_FILE["forecast"], "panel": panel},
    )


def _frozen_under(root: Path, dataset: str, rule: str) -> None:
    """The one dataset of this name declared delayed under `rule`, and a snapshot taken."""
    [path] = (root / "catalog" / "manifests").glob(f"{dataset}.yaml")
    held = yaml.safe_load(path.read_text(encoding="utf-8"))
    ruled = {**held, "publication": "delayed", "publication_rule": rule}
    path.write_text(yaml.safe_dump(ruled), encoding="utf-8")
    assert at(CliRunner(), root, "data", "snapshot").exit_code == Exit.OK


def _with_daily(root: Path, days: list[date], early: date | None = None) -> None:
    """The workspace holding these sessions' daily bars as well, each published fifteen minutes
    after the close it is stamped at, as the `official_close` rule says, but for the one of
    `early`, published at once; and the forecast reading them beside its realtime slot bars."""
    bars = [
        bar
        if day == early
        else Bar.from_dict({**Bar.to_dict(bar), "ts_init": bar.ts_event + 900 * 10**9})
        for day, bar in zip(days, daily_bars(days), strict=True)
    ]
    catalog.write(find(root), bars, ref=daily_dataset(days), source="synthetic")
    _frozen_under(root, "*-bar-1d-*", "official_close")
    panel = {**FORECAST_FILE["forecast"]["panel"], "daily": [INSTRUMENT]}
    _registered(root, forecast={**FORECAST_FILE["forecast"], "panel": panel})


@pytest.mark.parametrize("early", [None, date(2023, 9, 20)], ids=["as ruled", "one early"])
def test_an_instrument_s_daily_bars_are_held_to_their_own_publication(
    walked: Path, early: date | None
) -> None:
    """A panel reads two sizes of one instrument's bars, each published its own way: slot bars on
    their close and daily ones fifteen minutes after theirs. The daily ones are late enough
    however early the slot bars are, and where one is not, theirs is the dataset named."""
    _with_daily(walked, DAYS, early)
    _begun(walked, KNOWING)

    made = _certified(walked)

    lag = _gates(made)["publication_lag"]
    [daily] = [path.stem for path in (walked / "catalog" / "manifests").glob("*-bar-1d-*")]
    assert lag["evidence"]["published_too_early"] == ([] if early is None else [daily])
    assert (lag["pass"], lag["evidence"]["n_datasets"]) == (early is None, 3)
    assert made["verdict"] == ("pass" if early is None else "fail")


@pytest.mark.parametrize(
    ("early", "holds"),
    [(date(2023, 9, 20), False), (date(2023, 8, 31), True)],
    ids=["inside the window", "the day before it"],
)
def test_a_signal_published_early_fails_publication_lag(
    walked: Path, early: date, holds: bool
) -> None:
    """The delay of every series is measured over the certification window, and over that alone:
    a point of it published before its rule allows fails the gate, and one before it opens is
    none of this window's."""
    _taped(walked, early)
    _begun(walked, KNOWING)

    lag = _gates(_certified(walked))["publication_lag"]

    [dataset] = [
        path.stem
        for path in (walked / "catalog" / "manifests").iterdir()
        if f"-{TAPE_ID}-" in path.name
    ]
    assert (lag["pass"], lag["skipped"]) == (holds, None)
    assert lag["evidence"]["published_too_early"] == ([] if holds else [dataset])
    assert lag["evidence"]["n_datasets"] == 3


def test_param_plateau_moves_the_certification_stream_and_a_move_that_raises_fails_it(
    known: Path,
    _walked: Path,
    tmp_path: Path,
    windows: list[tuple[date, date]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The window is answered once as it stands and once for each setting moved, over the one
    panel built of it. A setting that raises there, and never over research, is a move that did
    not hold: the gate fails, and the certification ends in its certificate."""
    streamed, spans = forecaster.stream, []

    def stream(*args: Any, **options: Any) -> Any:
        spans.append((dict(args[3]), args[4]))
        return streamed(*args, **options)

    monkeypatch.setattr(forecaster, "stream", stream)
    _planned(known, PLATEAU)
    windows.clear()

    held = _gates(_certified(known))["param_plateau"]

    whole = (DAYS[0], CERTIFICATION[1])
    moves = [moved for moved, span in spans if span == whole]
    assert moves == [
        {},
        {"high": 0.0066},
        {"high": 0.0054},
        {"low": 0.00165},
        {"low": 0.00135},
    ]
    assert _read(windows) == 1 and held["pass"]
    assert [move["metric"] for move in held["evidence"]["perturbations"]] != [
        held["evidence"]["unperturbed"]
    ] * 4

    late = _copied(_walked, tmp_path / "late")
    _planned(late, PLATEAU)
    made = _certified(_begun(late, BRITTLE_LATE))

    gates = _gates(made)
    assert gates["research_plateau"]["pass"] and not gates["param_plateau"]["pass"]
    assert (made["verdict"], made["status"]) == ("fail", "researching")
    assert made["holdout"]["look"] == 1 and made["forecast"] is not None


# -- what leaves the window ---------------------------------------------------------------


def _lists(value: object) -> list[list[Any]]:
    """Every list inside a JSON value."""
    if isinstance(value, dict):
        return [found for each in value.values() for found in _lists(each)]
    if isinstance(value, list):
        return [value, *(found for each in value for found in _lists(each))]
    return []


def _blobs(root: Path) -> set[str]:
    with StateStore(root / "state.db") as store:
        return {str(row[0]) for row in store.connection.execute("SELECT sha FROM blobs")}


def _files(root: Path) -> set[str]:
    """Every file of the workspace but the store's own."""
    found = (path.relative_to(root) for path in root.rglob("*") if path.is_file())
    return {str(path) for path in found if not path.name.startswith("state.db")}


def test_no_certificate_holds_a_number_per_origin(known: Path) -> None:
    """Certification leaves its certificate, the bytes it certified and its events behind, and
    nothing else: no blob, no file more, and no list in what it wrote as long as the origins it
    scored. The reference of the window is named by its sha and is in no store."""
    _planned(known, PLATEAU)
    blobs, files = _blobs(known), _files(known)

    made = _certified(known)

    assert made["forecast"]["origins"] == SCORED
    stem = Path(made["path"]).stem
    assert _files(known) - files == {
        f"certificates/{FORECAST_ID}/{stem}.yaml",
        f"certificates/{FORECAST_ID}/{made['strategy_sha'][:7]}.py",
    }
    assert _blobs(known) == blobs
    written = yaml.safe_load(Path(made["path"]).read_text(encoding="utf-8"))
    with StateStore(known / "state.db") as store:
        assert not store.has_blob(made["forecast"]["reference_sha"])
        [row] = store.connection.execute("SELECT * FROM certificates").fetchall()
        events = [event.detail for event in store.events()]
    stored = [json.loads(value) for value in tuple(row) if str(value)[:1] in ("{", "[")]
    assert made["forecast"] in stored
    longest = max(len(found) for found in _lists([written, stored, events, made]))
    assert 4 <= longest < SCORED


SENTINEL = 0.9876543210123


def _marked(value: Any) -> Any:
    """A JSON value with `SENTINEL` for every number in it that is not whole, but the plan's:
    the `max_p` it pins and the level that makes over the family."""
    if isinstance(value, dict):
        plans = ("level", "max_p")
        return {name: each if name in plans else _marked(each) for name, each in value.items()}
    if isinstance(value, list):
        return [_marked(each) for each in value]
    return SENTINEL if isinstance(value, float) else value


def test_nothing_a_model_is_shown_carries_the_hold_out(walked: Path, recorded: Recorder) -> None:
    """Every number certification measured, written over with one no card could hold, is in the
    certificate an operator reads and in nothing the proposer, the explorer or the next plan is
    shown: which gates failed, how many looks were taken, and no number else."""
    _begun(walked, FADING)
    made = _certified(walked)
    path = Path(made["path"])
    with StateStore(walked / "state.db") as store, store.transaction() as connection:
        row = connection.execute("SELECT gates, objective, forecast FROM certificates").fetchone()
        gates = [
            {**gate, "evidence": _marked(gate["evidence"])} for gate in json.loads(row["gates"])
        ]
        marked = {
            "gates": gates,
            "objective": _marked(json.loads(row["objective"])),
            "forecast": _marked(json.loads(row["forecast"])),
        }
        connection.execute(
            "UPDATE certificates SET gates = ?, objective = ?, forecast = ?",
            tuple(json.dumps(value) for value in marked.values()),
        )
    written = yaml.safe_load(path.read_text(encoding="utf-8"))
    path.write_text(yaml.safe_dump({**written, **marked}, sort_keys=False), encoding="utf-8")
    shown = _command(walked, "cert", "show", FORECAST_ID)
    assert shown["forecast"]["skill"] == shown["objective"]["value"] == SENTINEL
    assert _gates(shown)["holdout_skill"]["evidence"]["p"] == SENTINEL

    low = "    low: float = 0.0015"
    moved = {
        "desc": "a quieter quiet session",
        "diff": f"--- a/strategy.py\n+++ b/strategy.py\n@@ -10,1 +10,1 @@\n-{low}\n+{low}1\n",
        "tags": ["signal_volatility"],
    }
    mocked.scripted(walked, propose=[moved])
    drafted = {
        **FORECAST_FILE,
        "id": "fc_rv_flat",
        "title": "One variance for every session",
        "derived_from": [FORECAST_ID],
    }
    answer = {
        "id": "fc_rv_flat",
        "hypothesis_yaml": yaml.safe_dump(drafted, sort_keys=False),
        "program_md": "# program\n\nForecast one variance.\n",
        "strategy_py": CONSTANT.decode(),
        "rationale": "the parent alternated; this answers one level",
        "tags": ["signal_volatility"],
    }
    script = {"certify_plan": [planned(CORRECTION)], "explore": [answer]}
    mocked.write_script(walked, "frontier", script)
    _command(walked, "research", "run", FORECAST_ID, "--cards", "1")
    _command(walked, "hyp", "explore", FORECAST_ID)
    _command(walked, "cert", "plan", FORECAST_ID, "--replan")

    for task, said in (
        ("propose", "holdout_skill"),
        ("explore", "holdout_skill"),
        ("certify_plan", "looks_bound"),
    ):
        calls = recorded.of(task)
        assert calls and said in calls[-1].user, task
    texts = [f"{call.system}\n{call.user}" for call in recorded.calls]
    report = made["forecast"]
    numbers = [report["skill"], report["skill_se"], *report["folds"]]
    numbers += [row["naive_loss"] for row in report["horizons"]]
    for number in (SENTINEL, *numbers):
        assert not [text for text in texts if f"{abs(number):.12g}"[:8] in text], number


# -- who may ask, of what, under what -----------------------------------------------------


def test_a_stall_cannot_certify_a_forecast(
    known: Path, windows: list[tuple[date, date]], recorded: Recorder
) -> None:
    """The entry a lane's child certifies a stall's best by refuses a forecast before it plans,
    so no lane's process ever holds the certification window."""
    with (
        StateStore(known / "state.db") as store,
        pytest.raises(PreconditionError, match="certified by hand alone, never at a stall") as no,
    ):
        sha = store.connection.execute("SELECT best_sha FROM hypotheses").fetchone()[0]
        certify_run.certify_at_stall(find(known), store, FORECAST_ID, sha=sha)

    assert no.value.remedy == f"certify it with `kanso cert run {FORECAST_ID}`"
    assert windows == [] and recorded.calls == [] and _reads(known) == []


def test_a_card_of_another_family_is_refused(
    known: Path, windows: list[tuple[date, date]], recorded: Recorder
) -> None:
    """A family declared since a card was made divides the level its hold-out is judged at, and
    the file its run pinned declares none: the card is refused before anything is planned."""
    sha7 = _command(known, "hyp", "show", FORECAST_ID)["best_sha"][:7]
    _command(known, "research", "end", FORECAST_ID)
    family = {"id": "variances", "size": 2}
    _registered(known, forecast={**FORECAST_FILE["forecast"], "family": family})
    recorded.calls.clear()

    error, remedy = _refused(known, "--sha", sha7)

    assert error == (
        f"{FORECAST_ID}@{sha7} was carded under another forecast block than {FORECAST_ID} is "
        "registered with, and the plan is made for the registered one, whose family divides max_p"
    )
    assert f"`kanso research begin {FORECAST_ID}`" in remedy
    assert windows == [] and recorded.calls == [] and _reads(known) == []


def test_a_card_that_kept_no_answers_is_refused(
    known: Path, windows: list[tuple[date, date]]
) -> None:
    """A forecaster that crashed on its card answered nothing certification could reproduce."""
    crashed = _carded(known, faulty('raise RuntimeError("no")'), "raise at once")
    assert crashed["status"] == "crash"
    sha7 = crashed["strategy_sha"][:7]
    windows.clear()

    error, remedy = _refused(known, "--sha", sha7)

    assert error == (
        f"{FORECAST_ID}@{sha7} kept no answers to certify: it crashed, or was refused "
        "before it answered"
    )
    assert f"kanso research begin {FORECAST_ID}" in remedy
    assert windows == [] and _reads(known) == []


def test_a_plan_without_the_hold_out_test_is_refused_with_a_replan(
    known: Path, windows: list[tuple[date, date]]
) -> None:
    _planned(known)
    path = known / "certificates" / FORECAST_ID / "plan.yaml"
    plan = yaml.safe_load(path.read_text(encoding="utf-8"))
    kept = [gate for gate in plan["gates"] if gate["id"] != "holdout_skill"]
    assert len(kept) == len(plan["gates"]) - 1
    path.write_text(yaml.safe_dump({**plan, "gates": kept}), encoding="utf-8")
    windows.clear()

    refused = _command(known, "cert", "run", FORECAST_ID, exits=Exit.VALIDATION)

    assert "holdout_skill" in refused["error"]
    assert refused["remedy"] == f"run `kanso cert plan {FORECAST_ID} --replan` to plan again"
    assert windows == [] and _reads(known) == []


# -- what is printed ----------------------------------------------------------------------


def _shown(text: str) -> list[str]:
    """A certificate's printed lines as the page shows them: no gate's own line, whose evidence is
    printed to its last digit, and with the snapshot's sha, the workspace and the runtime, on which
    no two hosts agree, read as what they are."""
    for pattern, said in (
        (r"(?m)^ +(pass|fail|skip) .*\n", ""),
        (r"snapshot [0-9a-f]{64}", "snapshot <sha>"),
        (r"(?m)^(written|source)( +)/.*/certificates/", r"\1\2certificates/"),
        (r"(?m)^(runtime +).*$", r"\1numpy <version> · python <version> · <platform>"),
    ):
        text = re.sub(pattern, said, text)
    return text.splitlines()


def test_cert_run_and_show_print_the_report(known: Path) -> None:
    """The page shows this certificate line for line. `cert show` prints what `cert run` did but
    the bytes it filed and what to run next, and one object under `--json`."""
    ran = at(CliRunner(), known, "cert", "run", FORECAST_ID)
    assert ran.exit_code == Exit.OK, ran.stdout
    page = (Path(__file__).resolve().parents[2] / "docs" / "cli.md").read_text("utf-8")
    sample = "\n".join([f"$ kanso cert run {FORECAST_ID}", *_shown(ran.stdout)])
    assert f"```\n{sample}\n```" in page

    shown = at(CliRunner(), known, "cert", "show", FORECAST_ID)
    assert shown.exit_code == Exit.OK, shown.stdout
    ours = ("$", "source ", "next ")
    assert [line for line in _shown(shown.stdout) if not line.startswith(ours)] == [
        line for line in sample.splitlines() if not line.startswith(ours)
    ]
    held = _command(known, "cert", "show", FORECAST_ID)
    assert held["forecast"]["skill"] == held["objective"]["value"] > 0
    assert held["venue_model"] is None
    assert held["forecast"]["reference_sha"] != held["forecast"]["panel_sha"]


def test_cert_plan_prints_the_looks_a_forecast_s_plan_was_shown(known: Path) -> None:
    """None, then one a certificate passed at its plan's level, then that one again and a read that
    left no certificate, which judged at none and adds nothing to the chance. A plan read again
    once another look was taken says the count is the one it was made on."""
    taken = "taken at the certification window when this plan was made"
    chance = (
        "a forecaster with no skill passed one of them at most 5.00% of the time, if the test "
        "holds its level"
    )

    def planned_again(*replan: str) -> list[str]:
        made = at(CliRunner(), known, "cert", "plan", FORECAST_ID, *replan)
        assert made.exit_code == Exit.OK, made.stdout
        return [line for line in made.stdout.splitlines() if line.startswith("looks ")]

    assert planned_again() == [f"looks      0 {taken}"]
    _certified(known)
    assert planned_again("--replan") == [f"looks      1 {taken} · {chance}"]
    _certified(known)
    assert len(_looks(known).prior) == 2
    assert planned_again() == [f"looks      1 {taken} · {chance}"]
    with StateStore(known / "state.db") as store:
        [*_, read] = store.events(kind=looks.READ)
        store.event(looks.READ, FORECAST_ID, {**read.detail, "plan_version": 3})
    both = chance.replace("5.00%", "10.00%")
    assert planned_again("--replan") == [f"looks      3 {taken} · {both}"]


def test_an_unread_certificate_prints_that_it_was_not_measured(walked: Path) -> None:
    _begun(walked, BRITTLE)

    ran = at(CliRunner(), walked, "cert", "run", FORECAST_ID)

    assert ran.exit_code == Exit.OK, ran.stdout
    objective = "skill_qlike not measured: the certification window was not read"
    lines = _shown(ran.stdout)
    assert f"objective  {objective}" in lines
    assert "5 judged" not in ran.stdout and "gates      2 judged · 1 pass · 1 fail" in ran.stdout
    for name in ("forecast", "test", "size", "detects", "runtime", "hold-out"):
        assert not [line for line in lines if line.startswith(f"{name} ")], name
    page = (Path(__file__).resolve().parents[2] / "docs" / "cli.md").read_text("utf-8")
    assert f"`{objective}`" in page


# -- the report, by hand ------------------------------------------------------------------


def _tested(**evidence: Any) -> EvaluatedGate:
    """`holdout_skill` as a certificate records it, at numbers no window here would give."""
    held = {
        "p": 0.02,
        "max_p": 0.05,
        "family": "pairs",
        "family_size": 2,
        "level": 0.025,
        "min_attainable_p": 0.001,
        "origins": 99,
        "skill": 0.5,
        "standard_error": 0.06,
        "lags": [4],
        "blocks": [3],
        "seed": "0123456789abcdef",
        "worst": {"kind": "block", "length": 3},
        "entries": [
            {"kind": "lag", "length": 4, "factor": 1.2, "p": 0.01},
            {"kind": "block", "length": 3, "factor": 1.1, "p": 0.02},
        ],
    }
    return EvaluatedGate.model_validate(
        {
            "id": "holdout_skill",
            "stage": "cert",
            "params": {"max_p": 0.05},
            "evidence": {**held, **evidence},
            "pass": True,
        }
    )


def _answers(panel: Panel, reference: Reference, source: str) -> ForecastReading:
    """What `source` answers over the panel, beside the reference it is scored against."""
    span = (panel.days[0], reference.window[1])
    made = forecaster.stream(panel, reference, source.encode(), {}, span, seed=0)
    assert not made.crashed, made.traceback_tail
    return ForecastReading(made.run, reference)


def test_the_report_states_each_window_horizon_and_fold_by_hand(card: Card) -> None:
    """Two horizons of a forecaster that knows the hand-built walk, on both windows: each
    horizon's skill is one less its weighed loss over its naive's on the certification window, the
    whole is their mean, the research numbers are the card's alone, and the hold-out test is what
    its gate recorded, read for how often noise passed at its level and for what it could see."""
    research = _answers(card.panel, card.reference, ORACLE)
    made = _answers(card.longer, card.certified, ORACLE)
    objective = forecast_objectives()["skill_qlike"]

    found = reporting.report(card.hyp, made, research, objective, _tested())

    reference, scored = card.certified, card.certified.scored
    ratio = reference.y[scored] / made.run.forecasts[scored].astype(np.float64)
    loss = ratio - np.log(ratio) - 1
    weighed = (reference.weights[scored][:, None] * loss).sum(axis=0)
    skills = [1 - weighed[n] / reference.normaliser[n] for n in (0, 1)]
    assert [row.h for row in found.horizons] == [1, 2]
    assert [row.skill for row in found.horizons] == pytest.approx(skills)
    assert found.skill == pytest.approx(sum(skills) / 2)
    assert (found.skill, found.skill_se) == objective.compute(made.run, reference)
    assert (found.research_skill, found.research_se) == objective.compute(
        research.run, card.reference
    )
    assert found.skill != found.research_skill
    assert found.folds == list(objective.fold_values(made.run, reference)) and len(found.folds) == 3
    assert (found.window_start, found.window_end) == reference.window
    assert (found.origins, found.research_origins) == (
        int(scored.sum()),
        int(card.reference.scored.sum()),
    )
    for n, row in enumerate(found.horizons):
        assert (row.naive, row.naive_loss) == (reference.strongest[n], reference.normaliser[n])
        assert row.naive_loss == min(loss for loss in row.losses.values() if loss is not None)
        assert row.events is None and row.calibration_p is not None
    test = found.test
    assert (test.p, test.level, test.family_size, test.standard_error) == (0.02, 0.025, 2, 0.06)
    assert (found.size.level, found.size.passed, found.size.windows) == (0.03, 21, 1000)
    assert not found.size.inside, "twenty sessions are fewer than the suite's windows hold"
    assert found.power is not None
    uneven = float(np.sum(reference.weights**2) / np.sum(card.reference.weights**2))
    error = found.research_se * math.sqrt(uneven)
    assert found.power.standard_error == pytest.approx(error)
    assert found.power.holdout_resolves == pytest.approx((1.959964 + 0.841621) * error, rel=1e-6)
    assert (found.panel_sha, found.reference_sha) == ("6" * 64, made.run.reference_sha)
    assert found.family is None


def test_a_horizon_with_too_few_events_states_them_and_no_calibration(card: Card) -> None:
    """Twenty sessions of an event hold fewer than its calibration is read off: the report counts
    the rarer outcome and reads nothing, and the printed line says so. A p that was read is
    printed, one under a thousandth as that and never as nought."""
    hyp = card.hyp.model_copy(update={"forecast": EVENT})
    research = reference.build(card.panel, EVENT, loss="brier", folds=3)
    window = card.certified.window
    certified = reference.build(card.longer, EVENT, loss="brier", folds=3, window=window)
    source = "def forecast(history, state, config):\n    return [0.4, 0.4]\n"
    made = _answers(card.longer, certified, source)
    objective = forecast_objectives()["skill_brier"]

    found = reporting.report(
        hyp, made, _answers(card.panel, research, source), objective, _tested()
    )

    for n, row in enumerate(found.horizons):
        happened = int(certified.y[certified.scored][:, n].sum())
        assert row.events == min(happened, found.origins - happened)
        assert (row.calibration_p, row.calibration_gap) == (None, None)
        assert f"calibration not read off {row.events} of the rarer outcome" in horizon_line(row)
    for p, said in ((0.000335, "<0.001"), (0.0012, "0.001"), (0.6858, "0.686")):
        read = row.model_copy(update={"calibration_p": p, "calibration_gap": 0.138})
        line = f"calibration p {said} gap 0.138, reported and not judged"
        assert horizon_line(read).endswith(line)


def test_the_answers_two_runs_hold_alike_are_compared_by_their_bits() -> None:
    """The first answer that parts, by origin and then horizon, however little it parts by; a NaN
    is the NaN it is, and what a longer run answers past the card's last origin is its own."""
    held = np.array([[1.0, 2.0], [np.nan, 4.0], [5.0, 6.0]], dtype=np.float32)
    days = [date(2023, 1, 3), date(2023, 1, 4), date(2023, 1, 5), date(2023, 1, 6)]

    def answered(answers: np.ndarray[Any, Any]) -> ForecastRun:
        count = len(answers)
        return ForecastRun(
            window=(days[0], days[-1]),
            horizons=(1, 2),
            origins_ns=tuple(range(count)),
            scored=(False,) * count,
            forecasts=answers,
            reference_sha="0" * 64,
        )

    longer = np.concatenate([held, np.array([[7.0, 8.0]], dtype=np.float32)])
    assert reporting.differs(answered(longer), answered(held), days) is None
    moved = longer.copy()
    moved[2, 0] = 9.0
    moved.view(np.uint32)[1, 1] ^= 1
    found = reporting.differs(answered(moved), answered(held), days)
    assert found == (days[1], 2, float(moved[1, 1]), 4.0) and found[2] != 4.0


def test_a_family_s_table_is_struck_over_its_declared_size(walked: Path) -> None:
    """Three hypotheses declared and two registered. The table holds the newest certificate of
    each on these days, the one being written first, and Holm's p over three; the hold-out test
    is judged at a third of its `max_p`, whatever the others showed."""
    family = {"id": "variances", "size": 3}
    block = {**FORECAST_FILE["forecast"], "family": family}
    _registered(walked, forecast=block)
    other = walked / "hypotheses" / "fc_return"
    other.mkdir()
    target = {"instrument": INSTRUMENT, "quantity": "range", "params": {}}
    file = {**FORECAST_FILE, "id": "fc_return", "forecast": {**block, "target": target}}
    (other / "hypothesis.yaml").write_text(yaml.safe_dump(file, sort_keys=False), encoding="utf-8")
    (other / "program.md").write_text("# program\n\nForecast tomorrow's range.\n")
    _command(walked, "hyp", "add", other / "hypothesis.yaml")
    _begun(walked, KNOWING)

    alone = at(CliRunner(), walked, "cert", "run", FORECAST_ID)

    assert alone.exit_code == Exit.OK, alone.stdout
    said = "variances of 3, Holm-adjusted and judging nothing"
    assert f"family     {said} · fc_rv p 0.0010 holm 0.0030 · fc_return not certified" in (
        alone.stdout
    )
    assert "p 0.0010 against 0.0167 (max_p 0.05 over a family of 3)" in alone.stdout
    with StateStore(walked / "state.db") as store:
        made = certificate.latest(store, FORECAST_ID)
        assert made is not None and made.forecast is not None and made.holdout is not None
        judged = made.forecast
        later = (date(2023, 12, 1), date(2023, 12, 29))
        for number, p, window in (
            (1, 0.2, CERTIFICATION),
            (2, 0.03, CERTIFICATION),
            (3, 0.001, later),
        ):
            span = {"window_start": window[0], "window_end": window[1]}
            test = judged.test.model_copy(update={"p": p})
            [gate] = [each for each in made.gates if each.id == "holdout_skill"]
            copy = made.model_copy(
                update={
                    "hyp_id": "fc_return",
                    "plan_version": number,
                    "forecast": judged.model_copy(update={**span, "test": test}),
                    "holdout": made.holdout.model_copy(update={**span, "lineage": ["fc_return"]}),
                    "gates": [gate.model_copy(update={"evidence": {**gate.evidence, "p": p}})],
                }
            )
            certificate.write(find(walked), store, copy, b"")

    _command(walked, "cert", "plan", FORECAST_ID, "--replan")
    again = _certified(walked)

    assert again["forecast"]["family"] == {
        "id": "variances",
        "size": 3,
        "members": [
            {
                "hyp_id": FORECAST_ID,
                "sha7": again["strategy_sha"][:7],
                "looks": 2,
                "p": 0.001,
                "holm_p": 0.003,
            },
            {"hyp_id": "fc_return", "sha7": made.sha7, "looks": 2, "p": 0.03, "holm_p": 0.06},
        ],
    }


def test_a_skill_under_a_plan_without_its_hold_out_test_is_refused_by_name(known: Path) -> None:
    """The guard of a subject scored under another objective than the plan was made for says, of
    a forecast, what its certificate would lack, where a trading one's says what it would
    credit."""
    ws = find(known)
    with StateStore(known / "state.db") as store:
        registration = show(ws, store, FORECAST_ID)
        subject = certify_run._subject(ws, store, FORECAST_ID, None)
        plan = make_plan(ws, store, FORECAST_ID)
        certify_run._refuse_unguarded(plan, subject, registration)
        bare = plan.model_copy(
            update={"gates": [gate for gate in plan.gates if gate.id != "holdout_skill"]}
        )
        with pytest.raises(PreconditionError) as refused:
            certify_run._refuse_unguarded(bare, subject, registration)
    assert refused.value.message.endswith(
        "so its skill would be certified without its hold-out test"
    )
