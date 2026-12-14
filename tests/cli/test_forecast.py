"""`kanso forecast baseline`, and a forecast hypothesis taken from its file to its baseline.

The workspace is the synthetic loader's US equity sessions: 30-minute bars of one instrument
on the days the calendar opens, an early close's last bar ending at 13:00, from the first of
the warmup's sessions to the research window's last day. The certification window is loaded
only by the test that shows the baseline reads nothing of it; the daily bars and the signal a
panel can read beside the bars are written by the tests that read them.
"""

from __future__ import annotations

import re
import shutil
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from typer.testing import CliRunner

from kanso import hyp
from kanso.data import catalog
from kanso.data.closures import US_EQUITY
from kanso.data.loader import DatasetRef
from kanso.data.loaders.points import bar_type, instrument_id, make_bar
from kanso.data.manifest import manifests
from kanso.errors import Exit
from kanso.forecast.naive import NAIVE_HISTORY
from kanso.workspace import find
from tests.params import pairs
from tests.screen.conftest import TAPE, TAPE_ID, tape_type

from . import mocked
from .conftest import INSTRUMENT, SPEC, SYMBOL, VENUE, at, payload, run, write_instruments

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

HOLDOUT: dict[str, Any] = {
    "id": "holdout_skill",
    "stage": "cert",
    "params": pairs({"max_p": 0.05}),
    "rationale": "required of every skill objective: the hold-out's skill beats noise",
}

PLAN: dict[str, Any] = {
    "gates": [
        HOLDOUT,
        *(
            gate
            for gate in mocked.PLAN["gates"]
            if gate["id"] not in ("parity_replay", "book_correlation", "deflated_edge")
        ),
    ],
    "excluded": [],
}
"""A forecast's plan: the slice's own, less the gates whose library files claim no forecast —
which a forecast's plan neither names nor excludes — and with `holdout_skill`, which every plan
for a skill objective carries, so every cert gate it names claims one and the paper and live
gates stand beside them."""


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


@pytest.mark.parametrize("program_md", ["as rendered", "edited", "absent"])
def test_classify_puts_a_forecast_scaffolded_without_the_flag_right(
    runner: CliRunner, sessions: Path, program_md: str
) -> None:
    """`hyp new` without `--forecast` writes the trading protocol and the sleeve stub. Once its
    file states a forecast block, classification writes the forecaster stub and swaps the
    protocol for the forecast's, dated as `hyp new` dated it — while the file is still the one
    kanso rendered; one an operator has written in since, or removed, is left as it is."""
    assert at(runner, sessions, "hyp", "new", FORECAST_ID).exit_code == Exit.OK
    directory = sessions / "hypotheses" / FORECAST_ID
    program = directory / "program.md"
    rendered = program.read_text(encoding="utf-8")
    found = hyp.protocol_of(rendered, FORECAST_ID)
    assert found is not None and found[0] is False
    assert rendered == hyp.program(FORECAST_ID, found[1])
    if program_md == "edited":
        program.write_text(rendered + "\nRead the overnight gap first.\n", encoding="utf-8")
    if program_md == "absent":
        program.unlink()
    before = program.read_text(encoding="utf-8") if program.is_file() else None
    path = directory / "hypothesis.yaml"
    path.write_text(yaml.safe_dump(FORECAST_FILE, sort_keys=False), encoding="utf-8")
    assert at(runner, sessions, "hyp", "add", str(path)).exit_code == Exit.OK
    mocked.scripted(sessions, classify=[CLASSIFICATION])

    classified = at(runner, sessions, "classify", FORECAST_ID)

    assert classified.exit_code == Exit.OK, classified.stdout
    assert (directory / "strategy.py").read_text() == hyp.stub(FORECAST_ID, "forecast")
    if program_md == "absent":
        assert not program.exists()
        return
    after = program.read_text(encoding="utf-8")
    swapped = hyp.program(FORECAST_ID, found[1], forecast=True)
    assert after == (swapped if program_md == "as rendered" else before)
    assert hyp.protocol_of(after, FORECAST_ID) == (
        (True, found[1]) if program_md == "as rendered" else None
    )


def test_a_forecast_is_added_classified_and_its_baseline_struck(
    runner: CliRunner, sessions: Path
) -> None:
    """The path a mean forecast takes to its research: registered as a draft, classified onto
    the forecast construct and a skill by the model, which the forecast runner runs, and its
    research baseline struck, with one object under `--json`."""
    added(runner, sessions)
    mocked.scripted(sessions, classify=[CLASSIFICATION, CLASSIFICATION])

    classified = at(runner, sessions, "classify", FORECAST_ID, "--json")

    assert classified.exit_code == Exit.OK, classified.stdout
    answer = payload(classified)
    assert (answer["construct"]["id"], answer["runnable"]) == ("forecast", True)
    assert answer["objective"]["id"] == "skill_qlike"
    human = at(runner, sessions, "classify", FORECAST_ID)
    assert "construct  forecast" in human.stdout.splitlines()
    assert human.stdout.splitlines()[-1] == f"next       kanso research begin {FORECAST_ID}"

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


CALIBRATION: dict[str, Any] = {
    "id": "forecast_calibration",
    "params": {"min_p": 0.05, "max_gap": 0.1},
}
"""`forecast_calibration` with both its thresholds, as a file or an answer states it."""

CALIBRATED = [
    (
        {"quantile": 0.05},
        {"instrument": INSTRUMENT, "quantity": "log_return", "params": {"span": "day"}},
        "skill_pinball",
    ),
    (
        "probability",
        {
            "instrument": INSTRUMENT,
            "quantity": "path_event",
            "params": {"direction": "down", "threshold": 0.02},
        },
        "skill_brier",
    ),
]
"""A quantile of tomorrow's return and the probability of a fall through two per cent, each with
an objective whose skill rewards a forecaster that reads its own law wrongly unless its
calibration is checked."""


def calibrated_block(functional: Any, target: dict[str, Any]) -> dict[str, Any]:
    """The forecast block of `FORECAST_FILE` forecasting `target`'s `functional` instead."""
    return {**FORECAST_FILE["forecast"], "target": target, "functional": functional}


@pytest.mark.parametrize(("functional", "target", "objective"), CALIBRATED)
def test_a_quantile_or_a_probability_file_is_refused_without_its_calibration(
    runner: CliRunner, sessions: Path, functional: Any, target: dict[str, Any], objective: str
) -> None:
    """`hyp validate` and `hyp add` refuse a whole quantile or probability file classified onto
    its skill until it carries `forecast_calibration` with both thresholds, in its constraints
    or the operator's `required_constraints`, and admit it once it does: the refusal
    `required_for` makes, read end to end on a file of this workspace."""
    integrity = {"id": "strategy_integrity", "params": {}}
    classified = {
        "forecast": calibrated_block(functional, target),
        "construct": {"id": "forecast"},
        "objective": {"id": objective, "params": {"min_delta": 0.0, "k_se": 1.0}},
    }
    bare = write_forecast(sessions, **classified, constraints=[integrity])

    for command in ("validate", "add"):
        refused = at(runner, sessions, "hyp", command, bare, "--json")
        assert refused.exit_code == Exit.VALIDATION, refused.stdout
        assert payload(refused)["error"] == (
            f"constraints: forecast_calibration is required of a hypothesis scored on "
            f"{objective}, whose skill rewards a forecaster that reads its own law wrongly unless "
            "its calibration is checked"
        )
    half = {"id": "forecast_calibration", "params": {"min_p": 0.05}}
    halved = write_forecast(sessions, **classified, constraints=[integrity, half])
    refused = at(runner, sessions, "hyp", "validate", halved, "--json")
    assert refused.exit_code == Exit.VALIDATION
    assert "constraints.forecast_calibration.max_gap" in payload(refused)["error"]
    for carried in (
        write_forecast(sessions, **classified, constraints=[integrity, CALIBRATION]),
        write_forecast(
            sessions, **classified, constraints=[integrity], required_constraints=[CALIBRATION]
        ),
    ):
        assert at(runner, sessions, "hyp", "validate", carried).exit_code == Exit.OK
        assert at(runner, sessions, "hyp", "add", carried).exit_code == Exit.OK


@pytest.mark.parametrize(("functional", "target", "objective"), CALIBRATED)
def test_a_quantile_or_a_probability_is_classified_only_with_its_calibration(
    runner: CliRunner, sessions: Path, functional: Any, target: dict[str, Any], objective: str
) -> None:
    """`classify` sends back an answer that scores a quantile or a probability without
    `forecast_calibration`, so a model that never names it classifies nothing (exit 2) and the
    file is left as it was; an answer that carries it, both thresholds set, is written."""
    added(runner, sessions, forecast=calibrated_block(functional, target))
    bare = {
        **CLASSIFICATION,
        "objective": objective,
        "objective_params": {"min_delta": 0.0, "k_se": 1.0},
    }
    calibrated = {
        **bare,
        "constraints": [
            *bare["constraints"],
            {**CALIBRATION, "params": pairs(CALIBRATION["params"])},
        ],
    }
    mocked.scripted(sessions, classify=[bare])

    refused = at(runner, sessions, "classify", FORECAST_ID, "--json")

    assert refused.exit_code == Exit.PRECONDITION
    assert "no model answered in a usable shape" in payload(refused)["error"]
    path = sessions / "hypotheses" / FORECAST_ID / "hypothesis.yaml"
    assert "construct" not in yaml.safe_load(path.read_text(encoding="utf-8"))
    mocked.scripted(sessions, classify=[bare, calibrated])

    classified = at(runner, sessions, "classify", FORECAST_ID, "--json")

    assert classified.exit_code == Exit.OK, classified.stdout
    assert payload(classified)["objective"]["id"] == objective
    written = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert [gate["id"] for gate in written["constraints"]] == [
        "strategy_integrity",
        "forecast_calibration",
    ]
    assert written["constraints"][1]["params"] == CALIBRATION["params"]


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
    """The page shows this workspace's baseline under `skill_qlike`, line for line, the target's
    digest and the `panel_sha` exactly: the one is the digest of canonical text, the other of
    the values the synthetic loader generates alike on every host, which is what reproducing a
    panel at zero tolerance rests on. Two shas are read as shas: the snapshot's digests the
    parquet bytes the engine's writer produced, which nothing holds equal across hosts, and the
    reference's bytes hold its losses, whose last bits may differ between the hosts CI runs on,
    while every figure printed from them is rounded well above those bits."""
    added(
        runner,
        sessions,
        objective={"id": "skill_qlike", "params": {"min_delta": 0.002, "k_se": 1.0}},
    )

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID)

    assert result.exit_code == Exit.OK, result.stdout
    shown = "\n".join([f"$ kanso forecast baseline {FORECAST_ID}", *result.stdout.splitlines()])
    page = (Path(__file__).resolve().parents[2] / "docs" / "cli.md").read_text("utf-8")
    read = re.compile(r"(?m)^(snapshot   |reference  )[0-9a-f]{64}$")
    marked = read.sub(r"\1<sha>", shown)
    assert f"{marked}\n" in read.sub(r"\1<sha>", page)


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
        "remedy": "load the data and run `kanso data snapshot`; a dataset of unknown "
        "publication covers nothing, and `kanso data show` names each one's",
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


NEW_YORK = ZoneInfo("America/New_York")


def sessions_of(first: date, last: date) -> list[date]:
    """The days the US equity calendar opens from `first` to `last`."""
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return [day for day in days if not US_EQUITY.closed(day)]


def daily_bars(days: list[date]) -> list[Any]:
    """DEMO's 1-DAY bar of each session, stamped at the New York midnight after it, as every
    daily bar is stamped at its window's close."""
    kind = bar_type(instrument_id(SYMBOL, VENUE), "1d")
    found = []
    for n, day in enumerate(days):
        midnight = datetime.combine(day + timedelta(days=1), time(), tzinfo=NEW_YORK)
        stamp = int(midnight.timestamp()) * 10**9
        cents = 10_000 + n
        found.append(
            make_bar(kind, (cents, cents + 5, cents - 5, cents + 2), 100, 2, 0, stamp, stamp)
        )
    return found


def daily_dataset(days: list[date]) -> DatasetRef:
    """The dataset of those sessions' daily bars, asked for over the dates they are stamped on."""
    return DatasetRef(
        dataset_id="",
        instrument=INSTRUMENT,
        type="bar",
        resolution="1d",
        span=(days[0] + timedelta(days=1), days[-1] + timedelta(days=1)),
        adjusted=False,
        publication="realtime",
    )


def test_daily_bars_filed_in_two_datasets_across_a_new_year_cover_the_panel(
    runner: CliRunner, sessions: Path
) -> None:
    """Daily bars span the dates they are stamped on, each the day after its session: the
    first warmup session's on 2020-12-30, and across the New Year a dataset ending on
    Saturday 2022-12-31 beside one starting on Wednesday 2023-01-04, which leaves Tuesday
    2023-01-03 open with no stamp of its own. Counted on the sessions the bars close, from
    2020-12-29 to 2022-12-30 and from 2023-01-03, they cover every session of the panel."""
    ws = find(sessions)
    before, after = sessions_of(FIRST, date(2022, 12, 31)), sessions_of(RESEARCH[0], RESEARCH[1])
    for days in (before, after):
        catalog.write(ws, daily_bars(days), ref=daily_dataset(days), source="synthetic")
    assert at(runner, sessions, "data", "snapshot").exit_code == Exit.OK
    spans = sorted(held.span for held in manifests(ws).values() if held.resolution == "1d")
    assert spans == [
        (date(2020, 12, 30), date(2022, 12, 31)),
        (date(2023, 1, 4), date(2023, 8, 1)),
    ]
    panel = {**FORECAST_FILE["forecast"]["panel"], "daily": [INSTRUMENT]}
    added(
        runner,
        sessions,
        forecast={**FORECAST_FILE["forecast"], "panel": panel},
        objective={"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["sessions"] == WARMUP + 144


def with_tape(runner: CliRunner, root: Path, *, publication: str = "realtime") -> None:
    """The suite's custom type, registered by a workspace extension, loaded from a file filed
    under DEMO with a point at 13:00 UTC every calendar day of the panel, published as stated,
    and frozen in a snapshot."""
    (root / "kanso_ext").mkdir(exist_ok=True)
    (root / "kanso_ext" / f"{TAPE_ID}.py").write_text(TAPE, encoding="utf-8")
    days = [FIRST + timedelta(days=n) for n in range((RESEARCH[1] - FIRST).days + 1)]
    rows = ["t,level,flag,switch,label", *(f"{day} 13:00:00,0.5,1,true,x" for day in days)]
    (root / "tape.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    entry = {
        "path": str(root / "tape.csv"),
        "instrument": SYMBOL,
        "venue": VENUE,
        "type": TAPE_ID,
        "columns": {name: name for name in ("level", "flag", "switch", "label")}
        | {"ts_event": "t"},
    }
    spec = root / "tape.yaml"
    document = {"loader": "csv_parquet", "timezone": "UTC", "files": [entry]}
    spec.write_text(yaml.safe_dump(document), encoding="utf-8")
    loaded = at(runner, root, "data", "load", "--loader", "csv_parquet", "--spec", spec)
    assert loaded.exit_code == Exit.OK, loaded.stdout
    for path in (root / "catalog" / "manifests").glob(f"*-{TAPE_ID}-*.yaml"):
        held = yaml.safe_load(path.read_text(encoding="utf-8"))
        path.write_text(yaml.safe_dump({**held, "publication": publication}), encoding="utf-8")
    assert at(runner, root, "data", "snapshot").exit_code == Exit.OK


def with_signal(runner: CliRunner, root: Path) -> None:
    """The forecast, reading the tape as its signal."""
    panel = {**FORECAST_FILE["forecast"]["panel"], "signals": [TAPE_ID]}
    added(
        runner,
        root,
        data_requirements=["bar", TAPE_ID],
        forecast={**FORECAST_FILE["forecast"], "panel": panel},
        objective={"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )


def test_a_signal_s_series_is_read_where_a_snapshot_covers_it(
    runner: CliRunner, sessions: Path
) -> None:
    with_tape(runner, sessions)
    with_signal(runner, sessions)

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout


def test_a_signal_of_unknown_publication_is_refused_by_name(
    runner: CliRunner, sessions: Path
) -> None:
    """Availability nobody declared covers nothing, so the panel never reads it."""
    with_tape(runner, sessions, publication="unknown")
    with_signal(runner, sessions)

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result)["error"] == (
        f"no snapshot covers {INSTRUMENT} bar 30m, {INSTRUMENT} {TAPE_ID} over "
        "2020-12-29..2023-07-31, the warmup sessions and the research window"
    )


def test_a_signal_the_workspace_holds_none_of_is_asked_under_the_target(
    runner: CliRunner, sessions: Path
) -> None:
    """A registered type with no dataset filed under any instrument is asked for under the
    target, where no snapshot covers it, rather than read as a series of nothing."""
    tape_type(sessions / "kanso_ext")
    with_signal(runner, sessions)

    result = at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result)["error"] == (
        f"no snapshot covers {INSTRUMENT} bar 30m, {INSTRUMENT} {TAPE_ID} over "
        "2020-12-29..2023-07-31, the warmup sessions and the research window"
    )


def state_rows(root: Path) -> dict[str, list[tuple[Any, ...]]]:
    """Every row of every table of the workspace's state store."""
    from kanso.state import StateStore

    with StateStore(root / "state.db") as store:
        tables = [
            str(row[0])
            for row in store.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            )
        ]
        return {
            table: [tuple(row) for row in store.connection.execute(f"SELECT * FROM {table}")]
            for table in tables
        }


def held_files(root: Path) -> dict[str, bytes]:
    """Every file of the workspace but the state store's, with its bytes."""
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file() and not path.name.startswith("state.db")
    }


def test_the_baseline_reads_nothing_past_the_research_window_and_stores_nothing(
    runner: CliRunner, sessions: Path
) -> None:
    """With the certification window's bars loaded and frozen beside the research window's,
    the panel and the reference are byte for byte what they were without them, and neither
    the state store nor any file of the workspace moves for a baseline."""
    added(
        runner,
        sessions,
        objective={"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}},
    )
    alone = payload(at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json"))
    spec = sessions / "certification.yaml"
    later = {**SPEC, "calendar": "us_equity", "resolution": "30m"}
    later |= {"start": str(RESEARCH[1] + timedelta(days=1)), "end": "2023-10-31"}
    spec.write_text(yaml.safe_dump(later, sort_keys=False), encoding="utf-8")
    loaded = at(runner, sessions, "data", "load", "--loader", "synthetic", "--spec", spec)
    assert loaded.exit_code == Exit.OK, loaded.stdout
    assert at(runner, sessions, "data", "snapshot").exit_code == Exit.OK
    rows, files = state_rows(sessions), held_files(sessions)

    beside = payload(at(runner, sessions, "forecast", "baseline", FORECAST_ID, "--json"))

    assert beside["snapshot"] != alone["snapshot"]
    assert {key: value for key, value in beside.items() if key != "snapshot"} == {
        key: value for key, value in alone.items() if key != "snapshot"
    }
    assert state_rows(sessions) == rows
    assert held_files(sessions) == files


def test_a_forecast_s_plan_is_pinned_and_its_certification_finds_no_card(
    runner: CliRunner, sessions: Path
) -> None:
    """A classified forecast's plan names the gates that claim forecasts beside the paper and
    live gates, and is pinned; with no card of it struck yet, `cert run` has nothing to
    judge."""
    added(runner, sessions)
    mocked.scripted(sessions, classify=[CLASSIFICATION], certify_plan=[PLAN])
    assert at(runner, sessions, "classify", FORECAST_ID).exit_code == Exit.OK

    planned = at(runner, sessions, "cert", "plan", FORECAST_ID, "--json")

    assert planned.exit_code == Exit.OK, planned.stdout
    pinned = payload(planned)
    assert pinned["inputs"]["construct"]["id"] == "forecast"
    assert [(gate["id"], gate["stage"]) for gate in pinned["gates"]] == [
        (gate["id"], gate["stage"]) for gate in PLAN["gates"]
    ]
    assert (sessions / "certificates" / FORECAST_ID / "plan.yaml").is_file()
    certified = at(runner, sessions, "cert", "run", FORECAST_ID, "--json")
    assert certified.exit_code == Exit.PRECONDITION
    assert payload(certified)["error"] == (
        f"{FORECAST_ID} has no best card, so there is nothing to certify"
    )
