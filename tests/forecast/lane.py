"""A carded forecast with sessions held past its certification window: what the tests of the
sessions ahead (`tests/forecast/test_live.py`, `tests/cli/test_forecast_ahead.py`) run on.

The workspace holds one instrument on the US equity calendar from the warmup's first session to
Friday 2023-10-20: 30-minute bars of the synthetic loader, daily bars stamped at the New York
midnight after each session, and a signal printed at 13:00 UTC every calendar day. The research
window is the first seven months of 2023 and the certification window the sessions of September
to Thursday the 28th, so sixteen sessions follow it. One card answers it, `AVERAGE`, the mean of
the outcomes known, which reads September where it may. The card is struck once, at `CARDED`; a
test asks for its forecasts at `NOW`, after the last session held has closed.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import yaml
from typer.testing import CliRunner

from kanso.certify import certificate
from kanso.criteria.run import midnight_ns
from kanso.data import catalog
from kanso.data.loader import DatasetRef
from kanso.errors import Exit
from kanso.forecast import seal
from kanso.forecast.naive import NAIVE_HISTORY
from kanso.research import forecasting, records
from kanso.schemas import Card, Certificate
from kanso.state import StateStore
from kanso.workspace import find
from tests.cli import mocked
from tests.cli.conftest import INSTRUMENT, SPEC, at, payload, run, write_instruments
from tests.cli.test_forecast import (
    CLASSIFICATION,
    FORECAST_FILE,
    FORECAST_ID,
    RESEARCH,
    added,
    daily_bars,
    daily_dataset,
    sessions_of,
)
from tests.schemas.test_certification import FORECAST_CERT, REPORT
from tests.screen.conftest import TAPE, TAPE_ID, tape, tape_type

HORIZONS = [1, 2]
WARMUP = NAIVE_HISTORY + max(HORIZONS)
FIRST = sessions_of(date(2020, 12, 1), date(2022, 12, 31))[-WARMUP]
CERTIFICATION = (date(2023, 9, 1), date(2023, 9, 28))
LAST = date(2023, 10, 20)
DAYS = sessions_of(FIRST, LAST)
"""Every session held, the warmup's first at nought."""

CARDED = datetime(2023, 10, 20, 12, tzinfo=UTC)
CERTIFIED = CARDED + timedelta(minutes=1)
NOW = datetime(2023, 10, 20, 21, tzinfo=UTC)
"""An hour after the last session held closed."""

WINDOWS = {
    "research": {"start": str(RESEARCH[0]), "end": str(RESEARCH[1])},
    "certification": {"start": str(CERTIFICATION[0]), "end": str(CERTIFICATION[1])},
    "forward": {"start": "2023-10-02"},
}
BLOCK = {
    **FORECAST_FILE["forecast"],
    "horizons": HORIZONS,
    "panel": {**FORECAST_FILE["forecast"]["panel"], "daily": [INSTRUMENT], "signals": [TAPE_ID]},
}
CHANGES: dict[str, Any] = {
    "horizon": "5d",
    "data_requirements": ["bar", TAPE_ID],
    "windows": WINDOWS,
    "warmup": {"sessions": WARMUP},
    "forecast": BLOCK,
}

AVERAGE = '''"""Answer the mean of the last forty outcomes known at each horizon."""

from kanso.forecast.history import History


def forecast(history: History, state: dict, config: None) -> list[float]:
    answers = []
    for h in history.horizons:
        _, known = history.known(h)
        answers.append(float(known[-40:].mean()) if len(known) else 0.0001)
    return answers
'''
"""A forecaster that reads the certification window's outcomes as soon as they are handed to it."""


def ns(day: date, hour: float = 0) -> int:
    """`hour` UTC on `day`, in nanoseconds."""
    return midnight_ns(day) + int(hour * 3600) * 10**9


def signal_days(first: date, last: date) -> list[tuple[int, float, int]]:
    """A point of the signal at 13:00 UTC every calendar day from `first` to `last`."""
    days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
    return [(ns(day, 13), 0.5 + n % 7, 1) for n, day in enumerate(days)]


def signal_dataset(first: date, last: date) -> DatasetRef:
    return DatasetRef(
        dataset_id="",
        instrument=INSTRUMENT,
        type=TAPE_ID,
        resolution=None,
        span=(first, last),
        adjusted=False,
        publication="realtime",
    )


def begun(root: Path, source: str = AVERAGE, when: datetime = CARDED) -> Path:
    """A run begun on `source`, its baseline carded at `when` and kept."""
    (root / "hypotheses" / FORECAST_ID / "strategy.py").write_text(source, encoding="utf-8")
    with clocked(when):
        begins = at(CliRunner(), root, "research", "begin", FORECAST_ID)
    assert begins.exit_code == Exit.OK, begins.stdout
    return root


def registered(root: Path, *, objective: str = "skill_qlike", **changes: Any) -> None:
    """The forecast registered, with these fields of its file replaced, and classified onto
    `objective`."""
    cli = CliRunner()
    added(cli, root, **{**CHANGES, **changes})
    mocked.scripted(root, classify=[{**CLASSIFICATION, "objective": objective}])
    classified = at(cli, root, "classify", FORECAST_ID)
    assert classified.exit_code == Exit.OK, classified.stdout


@contextmanager
def clocked(now: datetime) -> Iterator[None]:
    """kanso's records stamped `now`."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(records, "now", lambda: now)
        yield


@pytest.fixture(scope="module")
def _held(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The workspace, its forecast carded once. Built once."""
    cli = CliRunner()
    root = tmp_path_factory.mktemp("ahead") / "ws"
    assert run(cli, "init", root).exit_code == Exit.OK
    write_instruments(root)
    resolved = at(cli, root, "data", "instruments", "resolve", "--as-of", str(FIRST))
    assert resolved.exit_code == Exit.OK, resolved.stdout
    spec = root / "sessions.yaml"
    document = {
        **SPEC,
        "calendar": "us_equity",
        "resolution": "30m",
        "start": str(FIRST),
        "end": str(LAST),
    }
    spec.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    loaded = at(cli, root, "data", "load", "--loader", "synthetic", "--spec", spec)
    assert loaded.exit_code == Exit.OK, loaded.stdout
    (root / "kanso_ext").mkdir(exist_ok=True)
    (root / "kanso_ext" / f"{TAPE_ID}.py").write_text(TAPE, encoding="utf-8")
    points = tape(tape_type(root / "kanso_ext"), INSTRUMENT, signal_days(FIRST, LAST))
    ws = find(root)
    catalog.write(ws, points, ref=signal_dataset(FIRST, LAST), source="synthetic")
    catalog.write(ws, daily_bars(DAYS), ref=daily_dataset(DAYS), source="synthetic")
    assert at(cli, root, "data", "snapshot").exit_code == Exit.OK
    registered(root)
    return begun(root)


@pytest.fixture
def held(_held: Path, tmp_path: Path) -> Path:
    """A fresh copy of that workspace, its clock at `NOW`."""
    root = tmp_path / "ws"
    shutil.copytree(_held, root, symlinks=True)
    return root


@pytest.fixture(autouse=True)
def clock() -> Iterator[Callable[[datetime], None]]:
    """The clock at `NOW`, and the setter that moves it, which no test's own patches undo; every
    command is a process of its own, which holds no run's panel."""
    forecasting._BUILT.clear()
    with pytest.MonkeyPatch.context() as patch:

        def set_to(now: datetime) -> None:
            patch.setattr(records, "now", lambda: now)

        set_to(NOW)
        yield set_to


def ended(root: Path) -> None:
    """The open run ended, so that the file can be registered again."""
    over = at(CliRunner(), root, "research", "end", FORECAST_ID)
    assert over.exit_code == Exit.OK, over.stdout


def carded(root: Path, source: str, desc: str = "another", when: datetime = CARDED) -> str:
    """`source` carded in the open run at `when`; its sha."""
    with StateStore(root / "state.db") as store:
        lane = records.require_active(store, FORECAST_ID).dir
    (root / lane / "strategy.py").write_text(source, encoding="utf-8")
    with clocked(when):
        made = at(CliRunner(), root, "research", "card", FORECAST_ID, "--desc", desc, "--json")
    assert made.exit_code == Exit.OK, made.stdout
    return str(payload(made)["strategy_sha"])


class Edited:
    """A catalog whose queries leave out the points `gone` names and add those of `more`."""

    def __init__(self, inner: Any, gone: Any = None, more: Any = ()) -> None:
        self.inner, self.gone, self.more = inner, gone or (lambda point: False), tuple(more)

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def query(self, data_cls: type, *, identifiers: Any, start: int, end: int) -> list[Any]:
        found = self.inner.query(data_cls, identifiers=identifiers, start=start, end=end)
        added = [
            point
            for point in self.more
            if isinstance(point, data_cls)
            and start <= point.ts_init <= end
            and (identifiers is None or str(point.bar_type) in identifiers)
        ]
        kept = [point for point in found if not self.gone(point)]
        return sorted([*kept, *added], key=lambda point: point.ts_init)


def edited(patch: pytest.MonkeyPatch, gone: Any = None, more: Any = ()) -> None:
    """The workspace's catalog as a forecast of the sessions ahead reads it, edited."""
    patch.setattr(seal, "open_catalog", lambda ws: Edited(catalog.open_catalog(ws), gone, more))


def flipped(root: Path) -> None:
    """The newest card's answers stored again with the lowest bit of its first scored one
    turned."""
    with StateStore(root / "state.db") as store:
        card = records.cards_of(store, FORECAST_ID)[-1]
        kept = records.measurement_of(store, card)
        assert kept is not None and kept.forecast is not None
        answers = kept.forecast.run.forecasts.copy()
        origin = int(np.flatnonzero(kept.forecast.run.scored)[0])
        answers.view(np.uint32)[origin, 0] ^= 1
        sha = records.record_measurement(
            store, replace(kept, run=replace(kept.forecast.run, forecasts=answers))
        )
        store.connection.execute(
            "UPDATE cards SET measured_sha = ? WHERE rowid = (SELECT max(rowid) FROM cards)", (sha,)
        )


def cards(root: Path) -> list[Card]:
    with StateStore(root / "state.db") as store:
        return records.cards_of(store, FORECAST_ID)


def certify(
    root: Path, verdict: str = "pass", *, sha: str | None = None, plan: int = 2, **changes: Any
) -> Certificate:
    """A certificate written for the newest card of `sha`, or of the only bytes carded, as a
    certification of it would write it, `changes` made to it: nothing is certified here."""
    judged = [card for card in cards(root) if sha is None or card.strategy_sha == sha][-1]
    span = {"window_start": str(CERTIFICATION[0]), "window_end": str(CERTIFICATION[1])}
    with StateStore(root / "state.db") as store:
        [ran] = [
            each for each in records.runs_of(store, FORECAST_ID) if each.run_id == judged.run_id
        ]
        made = Certificate.model_validate(
            {
                **FORECAST_CERT,
                "hyp_id": FORECAST_ID,
                "strategy_sha": judged.strategy_sha,
                "hypothesis_sha": ran.hypothesis_sha,
                "snapshot_id": ran.snapshot_id,
                "plan_version": plan,
                "created_at": CERTIFIED,
                "gates": [{**FORECAST_CERT["gates"][0], "pass": verdict == "pass"}],
                "verdict": verdict,
                "holdout": {**FORECAST_CERT["holdout"], **span, "lineage": [FORECAST_ID]},
                "forecast": {**REPORT, **span},
                **changes,
            }
        )
        certificate.write(find(root), store, made, store.get_blob(judged.strategy_sha))
    return made
