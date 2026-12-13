"""`kanso forecast baseline`, and a forecast hypothesis taken from its file to its baseline.

The workspace is the synthetic loader's US equity sessions: 30-minute bars of one instrument
on the days the calendar opens, an early close's last bar ending at 13:00, from the first of
the warmup's sessions to the research window's last day. The certification window is never
loaded, because nothing here reads it.
"""

from __future__ import annotations

import re
import shutil
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from kanso.errors import Exit
from kanso.forecast.naive import NAIVE_HISTORY
from tests.params import pairs

from . import mocked
from .conftest import INSTRUMENT, SPEC, at, payload, run, write_instruments

FORECAST_ID = "fc_rv"

WARMUP = NAIVE_HISTORY + 1
"""The least warmup a forecast at a horizon of one session admits."""

FIRST = date(2020, 12, 29)
"""The first of the 506 sessions the US equity calendar holds open before 2023-01-03."""

RESEARCH = (date(2023, 1, 3), date(2023, 7, 31))
"""Seven months, holding the early close of 2023-07-03."""

FORECAST_FILE: dict[str, Any] = {
    "schema": 1,
    "id": FORECAST_ID,
    "title": "Tomorrow's realised variance of DEMO",
    "thesis": "Today's partial variance carries tomorrow's.",
    "mechanism": "vol",
    "universe": [INSTRUMENT],
    "horizon": "4d",
    "resolution": "30m",
    "data_requirements": ["bar"],
    "windows": {
        "research": {"start": str(RESEARCH[0]), "end": str(RESEARCH[1])},
        "certification": {"start": "2023-09-01", "end": "2023-10-31"},
        "forward": {"start": "2023-11-01"},
    },
    "warmup": {"sessions": WARMUP},
    "forecast": {
        "target": {
            "instrument": INSTRUMENT,
            "quantity": "realised_variance",
            "params": {"grid": "30m", "gap": True, "span": "day"},
        },
        "functional": "mean",
        "horizons": [1],
        "decision": {"before_close": "30m"},
        "panel": {"grid": "30m", "instruments": [INSTRUMENT]},
    },
}
"""A mean forecast of tomorrow's realised variance, as an operator writes it: no construct,
objective or constraints, and nothing that trades. One session reaches at most four calendar
days ahead in these windows, so the horizon is `4d`."""

CLASSIFICATION: dict[str, Any] = {
    "construct": {"id": "forecast"},
    "objective": "skill_qlike",
    "objective_params": {"min_delta": 0.002, "k_se": 1.0},
    "constraints": [{"id": "strategy_integrity", "params": pairs()}],
    "rationale": "A forecast of a declared target, scored on its answers: a forecast.",
}
"""The `classify` answer a forecast of a positive target's mean expects."""


def write_forecast(root: Path, **changes: Any) -> Path:
    """The forecast's directory, with these fields of its file replaced."""
    directory = root / "hypotheses" / FORECAST_ID
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "hypothesis.yaml"
    document = {**FORECAST_FILE, **changes}
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    (directory / "program.md").write_text("# program\n\nForecast tomorrow's variance.\n")
    return path


@pytest.fixture(scope="module")
def _sessions(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A workspace holding the US equity sessions' bars, frozen in a snapshot. Built once."""
    runner = CliRunner()
    root = tmp_path_factory.mktemp("forecast") / "ws"
    assert run(runner, "init", root).exit_code == 0
    write_instruments(root)
    spec = root / "sessions.yaml"
    sessions = {
        **SPEC,
        "calendar": "us_equity",
        "resolution": "30m",
        "start": str(FIRST),
        "end": str(RESEARCH[1]),
    }
    spec.write_text(yaml.safe_dump(sessions, sort_keys=False), encoding="utf-8")
    resolved = at(runner, root, "data", "instruments", "resolve", "--as-of", str(FIRST))
    assert resolved.exit_code == 0, resolved.stdout
    loaded = at(runner, root, "data", "load", "--loader", "synthetic", "--spec", spec)
    assert loaded.exit_code == 0, loaded.stdout
    assert at(runner, root, "data", "snapshot").exit_code == 0
    return root


@pytest.fixture
def sessions(_sessions: Path, tmp_path: Path) -> Path:
    """A fresh copy of that workspace."""
    root = tmp_path / "ws"
    shutil.copytree(_sessions, root, symlinks=True)
    return root


def added(runner: CliRunner, root: Path, **changes: Any) -> None:
    """Write the forecast and register it, as an operator does."""
    result = at(runner, root, "hyp", "add", write_forecast(root, **changes))
    assert result.exit_code == Exit.OK, result.stdout


def test_a_forecast_is_added_classified_and_its_baseline_struck(
    runner: CliRunner, sessions: Path
) -> None:
    """The whole path a mean forecast takes in this version: registered as a draft, classified
    onto the forecast construct and a skill by the model, refused a run, since no forecast
    runs in this version, and its research baseline struck, with one object under `--json`."""
    added(runner, sessions)
    mocked.scripted(sessions, classify=[CLASSIFICATION])

    classified = at(runner, sessions, "classify", FORECAST_ID, "--json")

    assert classified.exit_code == Exit.OK, classified.stdout
    answer = payload(classified)
    assert (answer["construct"]["id"], answer["runnable"]) == ("forecast", False)
    assert answer["objective"]["id"] == "skill_qlike"
    begun = at(runner, sessions, "research", "begin", FORECAST_ID, "--json")
    assert begun.exit_code == Exit.PRECONDITION
    assert payload(begun)["error"].startswith("forecast is classifiable but not runnable")

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    struck = payload(result)
    assert (struck["id"], struck["objective"], struck["loss"]) == (
        FORECAST_ID,
        "skill_qlike",
        "qlike",
    )
    assert struck["window"] == {"start": "2023-01-03", "end": "2023-07-31"}
    assert (struck["folds"], struck["warmup"]) == (4, WARMUP)
    assert struck["sessions"] == WARMUP + 144
    assert struck["missing"] == []
    assert struck["early_closes"] == ["2023-07-03"]
    for key in ("target", "panel_sha", "reference"):
        assert re.fullmatch(r"[0-9a-f]{64}", struck[key]), key
    [horizon] = struck["horizons"]
    assert horizon["h"] == 1
    assert horizon["members"][horizon["strongest"]] == horizon["loss"]
    assert min(horizon["members"].values()) == horizon["loss"]
    assert list(horizon["members"].values()) == sorted(horizon["members"].values())
    assert (horizon["first"], horizon["last"]) == ("2023-01-03", "2023-07-28")
    assert horizon["n"] == 143


def test_the_baseline_reads_as_the_bar_per_horizon(runner: CliRunner, sessions: Path) -> None:
    """Without `--json`, a few lines: the window, the snapshot, the panel, its holes and early
    closes, the three shas, and per horizon the strongest naive and every eligible member."""
    added(
        runner,
        sessions,
        objective={"id": "skill_squared", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )
    struck = payload(at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json"))

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID)

    assert result.exit_code == Exit.OK, result.stdout
    lines = result.stdout.splitlines()
    assert lines[0] == f"baseline   {FORECAST_ID} · skill_squared · 2023-01-03..2023-07-31"
    assert lines[1] == f"snapshot   {struck['snapshot']}"
    assert lines[2] == f"panel      {WARMUP + 144} sessions, {WARMUP} of them warmup · 4 folds"
    assert lines[3:5] == ["missing    none", "early      2023-07-03"]
    assert lines[5:8] == [
        f"target     {struck['target']}",
        f"panel_sha  {struck['panel_sha']}",
        f"reference  {struck['reference']}",
    ]
    [horizon] = struck["horizons"]
    assert lines[8] == (
        f"h 1        {horizon['strongest']} squared {horizon['loss']:.6g} · 143 origins "
        "2023-01-03..2023-07-28"
    )
    assert lines[9].startswith(f"           {horizon['strongest']} {horizon['loss']:.6g}")


def test_the_baseline_reads_as_the_cli_page_shows_it(runner: CliRunner, sessions: Path) -> None:
    """The page shows this workspace's baseline under `skill_qlike`, line for line. A sha is
    read as a sha: the reference's bytes hold its losses, whose last bits may differ between
    the hosts CI runs on, while every printed figure is rounded well above them."""
    added(
        runner,
        sessions,
        objective={"id": "skill_qlike", "params": {"min_delta": 0.002, "k_se": 1.0}},
    )

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID)

    assert result.exit_code == Exit.OK, result.stdout
    shown = "\n".join([f"$ kanso forecast baseline {FORECAST_ID}", *result.stdout.splitlines()])
    page = (Path(__file__).resolve().parents[2] / "docs" / "cli.md").read_text("utf-8")
    sha = re.compile(r"[0-9a-f]{64}")
    assert f"{sha.sub('<sha>', shown)}\n" in sha.sub("<sha>", page)


def test_a_hypothesis_that_states_no_forecast_has_no_baseline(
    runner: CliRunner, loaded: Path
) -> None:
    from .conftest import HYP_ID, write_hypothesis

    assert at(runner, loaded, "hyp", "add", write_hypothesis(loaded)).exit_code == Exit.OK

    result = at(runner, loaded, "forecast", "baseline", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result) == {
        "error": f"{HYP_ID} states no forecast block, so no naive is a bar for it to beat",
        "code": 2,
    }


def test_an_unregistered_id_has_no_baseline(runner: CliRunner, sessions: Path) -> None:
    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result)["error"] == f"{FORECAST_ID!r} is not a registered hypothesis"


def test_a_forecast_that_names_no_objective_has_no_loss_to_strike_it_in(
    runner: CliRunner, sessions: Path
) -> None:
    added(runner, sessions)

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    refused = payload(result)
    assert refused["error"] == (
        f"{FORECAST_ID} names no objective, so there is no loss to strike its baseline in"
    )
    assert refused["remedy"] == (
        f"run `kanso classify {FORECAST_ID}`, or state objective.id in "
        f"hypotheses/{FORECAST_ID}/hypothesis.yaml and re-pin it with `kanso hyp add`"
    )


def test_a_forecast_no_snapshot_covers_is_refused_naming_what_it_reads(
    runner: CliRunner, sessions: Path
) -> None:
    """A warmup reaching a session before the bars loaded is a hole no snapshot covers."""
    added(
        runner,
        sessions,
        warmup={"sessions": WARMUP + 1},
        objective={"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result) == {
        "error": f"no snapshot covers {INSTRUMENT} bar 30m over 2020-12-28..2023-07-31, the "
        "warmup sessions and the research window",
        "code": 2,
        "remedy": "load the data and run `kanso data snapshot`",
    }


def test_a_store_that_moved_since_the_snapshot_is_refused_until_one_is_taken(
    runner: CliRunner, sessions: Path
) -> None:
    """The panel reads the definitions its snapshot pins, as a run does."""
    added(
        runner,
        sessions,
        objective={"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )
    path = sessions / "instruments.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document[INSTRUMENT]["override"]["isin"] = "US0378331005"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    resolve = ("data", "instruments", "resolve", "--as-of", str(FIRST), "--refresh")
    assert at(runner, sessions, *resolve).exit_code == Exit.OK

    refused = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert refused.exit_code == Exit.PRECONDITION
    error = payload(refused)
    assert "a forecast's panel reads the definitions its snapshot pins" in error["error"]
    assert error["remedy"] == "run `kanso data snapshot` to pin the definitions the store holds now"
    assert at(runner, sessions, "data", "snapshot").exit_code == Exit.OK
    struck = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")
    assert struck.exit_code == Exit.OK, struck.stdout


def test_a_pinned_forecast_the_workspace_no_longer_admits_is_refused(
    runner: CliRunner, sessions: Path
) -> None:
    """A registered id whose signal type no extension registers any more: the block is
    refused (exit 3) as `hyp validate` would refuse it."""
    from kanso.state import StateStore

    added(runner, sessions)
    gone = {
        **FORECAST_FILE,
        "data_requirements": ["bar", "breadth_daily"],
        "forecast": {
            **FORECAST_FILE["forecast"],
            "panel": {**FORECAST_FILE["forecast"]["panel"], "signals": ["breadth_daily"]},
        },
    }
    with StateStore(sessions / "state.db") as store:
        sha = store.put_blob(yaml.safe_dump(gone, sort_keys=False).encode("utf-8"))
        store.connection.execute(
            "UPDATE hypotheses SET hypothesis_sha = ? WHERE hyp_id = ?", (sha, FORECAST_ID)
        )

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert payload(result)["error"] == (
        "forecast.panel.signals: breadth_daily is not a data type this workspace registers"
    )
