"""`kanso forecast next` and `kanso forecast issued`: what each prints, under which label, and
what it prints of a refusal.

What a forecast is made of, and when its bytes are certified, is `tests/forecast/test_live.py`'s.
Here the numbers are read off the record the store holds and held to what the two commands print
of it, and nothing a certification measured is in either.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from kanso.errors import Exit
from kanso.forecast import live
from kanso.research import records
from kanso.schemas import IssuedForecast, IssuedInput
from kanso.schemas.forecast import Quantile
from kanso.state import StateStore
from kanso.workspace import find
from tests.certify.test_forecast_cert import SENTINEL, _marked
from tests.forecast.lane import (
    AVERAGE,
    CERTIFICATION,
    CERTIFIED,
    LAST,
    NOW,
    WINDOWS,
    _held,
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
from tests.screen.conftest import TAPE_ID

from .conftest import INSTRUMENT, at, payload
from .test_forecast import FORECAST_ID

__all__ = ["_held", "clock", "held"]

TARGET = {
    "instrument": INSTRUMENT,
    "quantity": "realised_variance",
    "params": {"grid": "30m", "gap": True, "span": "day"},
    "functional": "mean",
    "loss": "qlike",
}


DAY = 86_400 * 10**9


def asked(root: Path, command: str, *args: str) -> list[str]:
    """The lines a command prints for a reader."""
    result = at(CliRunner(), root, "forecast", command, FORECAST_ID, *args)
    assert result.exit_code == Exit.OK, result.stdout
    return list(result.stdout.splitlines())


def told(root: Path, command: str, *args: str) -> dict[str, Any]:
    """The one object it prints under `--json`."""
    result = at(CliRunner(), root, "forecast", command, FORECAST_ID, *args, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return dict(payload(result))


def last_recorded(root: Path) -> dict[str, Any]:
    with StateStore(root / "state.db") as store:
        return store.events(kind="forecast_issued")[-1].detail


def numbered(lines: list[str], record: dict[str, Any]) -> list[str]:
    """The lines that hold one of the record's numbers."""
    horizons = record["certified"] or record["unproven"]
    numbers = [f"{row[name]:.6g}" for row in horizons for name in ("value", "naive_value")]
    return [line for line in lines if any(number in line for number in numbers)]


def test_an_unproven_forecast_says_so_on_every_line_that_holds_a_number(
    held: Path, clock: Any
) -> None:
    """The record as it was kept and how the card was chosen under `--json`, and for a reader the
    status first, why, the origin, the target, the numbers, and what was withheld. Asked again once
    the next session has opened, the forecast is the one first given, and that session is marked
    open now."""
    given = told(held, "next")
    lines = asked(held, "next")

    record = last_recorded(held)
    assert given == {
        "id": FORECAST_ID,
        "chosen": "best",
        "best": None,
        "repeated": False,
        "target": TARGET,
        **record,
    }
    assert given["certified"] is None and given["certificate"] is None
    assert [row["h"] for row in given["unproven"]] == [1, 2]
    assert IssuedForecast.model_validate(record).model_dump(mode="json") == record
    one, two = given["unproven"]
    assert lines == [
        f"UNPROVEN   {FORECAST_ID}@{given['strategy_sha'][:7]} (best) · not certified: do not "
        "present these numbers as tested",
        "because    no certificate of these bytes",
        "origin     2023-10-20, decided 2023-10-20 19:30Z · issued 2023-10-20 21:00Z · as first "
        "given",
        f"target     {INSTRUMENT} realised_variance (gap=True, grid=30m, span=day) · mean, scored "
        "by qlike",
        f"unproven h 1 2023-10-23 · {one['value']:.6g} · naive {one['naive']} "
        f"{one['naive_value']:.6g}",
        f"unproven h 2 2023-10-24 · {two['value']:.6g} · naive {two['naive']} "
        f"{two['naive_value']:.6g}",
        "sealed     2023-09-01..2023-09-28 stands as 19 sessions without data · 16 sessions since: "
        "a forecaster that needs a longer run of sessions answers by its own fallback until it has "
        "them",
        "inputs     all current",
    ]
    assert len(numbered(lines, record)) == 2
    clock(datetime(2023, 10, 23, 14, tzinfo=UTC))
    again = asked(held, "next")
    assert again[2] == lines[2]
    assert again[4].startswith("unproven h 1 2023-10-23 (open now) · ")
    assert again[5] == lines[5]


def test_a_certified_forecast_says_under_what_and_prints_nothing_certification_measured(
    held: Path,
) -> None:
    """Certified, the numbers move to `certified` and nothing is withheld; a better card that is
    not certified is named and not run. Every number the certificate holds, written over with one
    nothing else could print, is in neither command's output."""
    sha = cards(held)[0].strategy_sha
    made = certify(held)
    other = carded(held, AVERAGE.replace("-40:", "-5:"))
    with StateStore(held / "state.db") as store, store.transaction() as connection:
        connection.execute("UPDATE hypotheses SET best_sha = ?", (other,))
        row = connection.execute("SELECT gates, objective, forecast FROM certificates").fetchone()
        gates = [{**gate, "evidence": _marked(gate["evidence"])} for gate in json.loads(row[0])]
        marked = [gates, *(_marked(json.loads(row[name])) for name in ("objective", "forecast"))]
        connection.execute(
            "UPDATE certificates SET gates = ?, objective = ?, forecast = ?",
            [json.dumps(value) for value in marked],
        )

    given = told(held, "next")
    lines = asked(held, "next")

    record = last_recorded(held)
    assert given == {
        "id": FORECAST_ID,
        "chosen": "certified_bytes",
        "best": other,
        "repeated": False,
        "target": TARGET,
        **record,
    }
    assert (given["strategy_sha"], given["unproven"], given["why"]) == (sha, None, [])
    assert given["sealed"] is None
    assert given["certificate"] == {
        "verdict": "pass",
        "created_at": CERTIFIED.isoformat().replace("+00:00", "Z"),
        "plan_version": made.plan_version,
        "nautilus_version": made.nautilus_version,
    }
    assert lines[0] == (
        f"CERTIFIED  {FORECAST_ID}@{sha[:7]} (certified bytes) · passed 2023-10-20 under plan 2 · "
        f"the best is {other[:7]}"
    )
    assert lines[1].startswith("origin     2023-10-20")
    held_numbers = numbered(lines, record)
    assert [line[:15] for line in held_numbers] == ["certified h 1 2", "certified h 2 2"]
    assert not [line for line in lines if line.startswith("sealed")]

    listed = told(held, "issued")
    said = [json.dumps(given), json.dumps(listed), *lines, *asked(held, "issued")]
    assert not [text for text in said if f"{SENTINEL}"[:8] in text]
    assert "skill" not in "\n".join(said)


def test_every_reason_and_every_input_behind_is_said(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any
) -> None:
    """A signal four days late under a pass, asked once the next session has opened: the bytes
    are the certified ones and the forecast is not, the reason under one label and the input under
    another, and the session already open is marked."""
    certify(held)
    edited(
        monkeypatch,
        lambda point: not hasattr(point, "bar_type") and point.ts_init >= ns(LAST, 0) - 2 * DAY,
    )
    clock(datetime(2023, 10, 23, 14, tzinfo=UTC))

    lines = asked(held, "next")

    assert lines[0].startswith(f"UNPROVEN   {FORECAST_ID}@")
    assert "(certified bytes) · not certified: do not present these numbers" in lines[0]
    late = f"{TAPE_ID} is 3 session(s) old, and no scored research origin read one older than 0"
    assert lines[1] == f"because    {late}"
    assert lines[2].endswith(" · issued 2023-10-23 14:00Z")
    assert lines[4].startswith("unproven h 1 2023-10-23 (already open) · ")
    assert lines[5].startswith("unproven h 2 2023-10-24 · ")
    assert lines[-1] == (
        f"inputs     {TAPE_ID} 3 session(s) old, published 2023-10-17 13:00Z · scored on up to 0"
    )


def test_what_the_human_lines_say_of_what_is_not_there(
    held: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each further reason under the first, sessions lacking since research by date, an input
    that published nothing or that research never read, a naive undefined at the origin, a
    session that closes early, a quantile's level, and a loss that could not be struck."""
    with StateStore(held / "state.db") as store:
        given = live.ahead(find(held), store, FORECAST_ID)
    stated = given.hyp.forecast
    assert stated is not None and given.record.unproven is not None
    one, _ = given.record.unproven
    stated = stated.model_copy(
        update={
            "functional": Quantile(quantile=0.05),
            "target": stated.target.model_copy(update={"params": {}}),
        }
    )
    hyp = given.hyp.model_copy(update={"forecast": stated})
    early = {
        "naive_value": None,
        "session": date(2023, 11, 24),
        "opens_at": datetime(2023, 11, 24, 14, 30, tzinfo=UTC),
        "closes_at": datetime(2023, 11, 24, 18, tzinfo=UTC),
    }
    record = given.record.model_copy(
        update={
            "unproven": [one.model_copy(update=early)],
            "why": ["the first reason", "the second"],
            "missing": [date(2023, 10, 11), date(2023, 10, 12)],
            "cut_short": [date(2023, 10, 16)],
            "inputs": [
                IssuedInput(name="silent", scored_on=2),
                IssuedInput(name="fresh", published_at=NOW, sessions=0, scored_on=0),
                IssuedInput(name="new", published_at=NOW, sessions=4),
            ],
        }
    )
    monkeypatch.setattr(
        live, "ahead", lambda *_: live.Given(hyp, "sha", None, False, record, record.issued_at)
    )
    lines = asked(held, "next", "--sha", "ab")
    monkeypatch.setattr(
        live, "issued", lambda *_: [(hyp, record, (live.Met(1, "known", 0.5, 0.25, None),))]
    )

    assert "(named by --sha) · not certified" in lines[0]
    assert lines[1:3] == ["because    the first reason", "           the second"]
    assert lines[4] == f"target     {INSTRUMENT} realised_variance · quantile 0.05, scored by qlike"
    assert lines[5].startswith("unproven h 1 2023-11-24 (closes 18:00Z) · ")
    assert lines[5].endswith(f" · naive {one.naive} undefined")
    assert lines[7:] == [
        "missing    2023-10-11, 2023-10-12",
        "cut short  2023-10-16",
        "inputs     silent has published nothing · scored on up to 2",
        "           new 4 session(s) old, published 2023-10-20 21:00Z · no scored origin read any",
    ]
    header, line = asked(held, "issued")
    assert header.endswith(" · because the first reason; the second")
    assert line.startswith("unproven h 1 2023-11-24 (closes 18:00Z) · ")
    assert line.endswith(
        f" · naive {one.naive} undefined · outcome 0.5 · qlike 0.25, the naive's undefined"
    )


@pytest.mark.parametrize("json_flag", [(), ("--json",)], ids=["human", "json"])
def test_a_refusal_prints_no_forecast_and_records_none(
    held: Path, monkeypatch: pytest.MonkeyPatch, clock: Any, json_flag: tuple[str, ...]
) -> None:
    """Whatever was refused: the message, the code and the remedy, and no number under a label."""

    def refused(code: Exit, said: str, *args: str) -> None:
        result = at(CliRunner(), held, "forecast", "next", FORECAST_ID, *args, *json_flag)
        assert result.exit_code == code, result.stdout
        shown = result.stdout if json_flag else result.output
        assert said in shown
        for label in ("unproven", "UNPROVEN", '"certified"', "CERTIFIED", "naive", "h 1"):
            assert label not in shown
        if json_flag:
            assert set(payload(result)) == {"error", "code", "remedy"}
        with StateStore(held / "state.db") as store:
            assert store.events(kind="forecast_issued") == []

    refused(Exit.VALIDATION, "ffff", "--sha", "ffff")
    clock(datetime(2023, 9, 28, 21, tzinfo=UTC))
    refused(Exit.PRECONDITION, "may not read before it is certified on it")
    clock(datetime(2023, 10, 23, 21, tzinfo=UTC))
    refused(Exit.PRECONDITION, "is not held whole on 2023-10-23: no bar of its session")
    clock(datetime(2023, 10, 20, 21, tzinfo=UTC))
    flipped(held)
    refused(Exit.PRECONDITION, "does not reproduce its card")
    sha = cards(held)[0].strategy_sha
    ended(held)
    shorter = {"start": str(CERTIFICATION[0]), "end": "2023-09-27"}
    registered(held, windows={**WINDOWS, "certification": shorter})
    refused(Exit.PRECONDITION, "was carded under another objective", "--sha", sha)
    refused(Exit.PRECONDITION, "has kept no card")


def test_what_was_given_is_listed_under_the_label_it_was_given_with(held: Path, clock: Any) -> None:
    """One given unproven before a pass and one given certified after it, oldest first, each
    horizon beside what it met: an outcome with two losses, or the state that withholds it."""
    assert asked(held, "issued") == ["issued     none"]
    assert told(held, "issued") == {"id": FORECAST_ID, "issued": []}
    clock(datetime(2023, 10, 19, 21, tzinfo=UTC))
    first = told(held, "next")
    clock(datetime(2023, 10, 20, 21, tzinfo=UTC))
    certify(held)
    second = told(held, "next")

    with StateStore(held / "state.db") as store:
        before = store.events()
    listed = told(held, "issued")
    lines = asked(held, "issued")
    with StateStore(held / "state.db") as store:
        assert store.events() == before

    mine = ("id", "chosen", "best", "repeated")
    rows = listed["issued"]
    for row, given in zip(rows, (first, second), strict=True):
        outcomes = row.pop("outcomes")
        assert row == {name: value for name, value in given.items() if name not in mine}
        row["outcomes"] = outcomes
    known, *rest = [met for row in rows for met in row["outcomes"]]
    assert known["state"] == "known" and known["outcome"] > 0
    assert known["loss"] > 0 and known["naive_loss"] > 0
    assert rest == [
        {"h": h, "state": "open", "outcome": None, "loss": None, "naive_loss": None}
        for h in (2, 1, 2)
    ]
    one, two = first["unproven"]
    sha7 = first["strategy_sha"][:7]
    assert lines == [
        f"origin     2023-10-19 · UNPROVEN {sha7} · issued 2023-10-19 21:00Z · because no "
        "certificate of these bytes",
        f"unproven h 1 2023-10-20 · {one['value']:.6g} · naive {one['naive']} "
        f"{one['naive_value']:.6g} · outcome {known['outcome']:.6g} · qlike {known['loss']:.6g}, "
        f"the naive's {known['naive_loss']:.6g}",
        f"unproven h 2 2023-10-23 · {two['value']:.6g} · naive {two['naive']} "
        f"{two['naive_value']:.6g} · open",
        f"origin     2023-10-20 · CERTIFIED {sha7} · issued 2023-10-20 21:00Z",
        *(
            f"certified h {each['h']} {each['session']} · {each['value']:.6g} · naive "
            f"{each['naive']} {each['naive_value']:.6g} · open"
            for each in second["certified"]
        ),
    ]


CLOCKED = """
import sys
from datetime import datetime

from kanso.cli import app
from kanso.research import records

clock = datetime.fromisoformat(sys.argv[1])
records.now = lambda: clock
sys.argv = ["kanso", *sys.argv[2:]]
app()
"""
"""kanso's command line in a process of its own, its records stamped at the first argument."""


def test_issued_in_a_process_of_its_own_imports_the_extensions_it_reads(held: Path) -> None:
    """A process that gave no forecast has registered no extension's type: `issued` imports the
    workspace's extensions itself before it reads the signal its panel holds."""
    told(held, "next")
    command = ["--workspace", str(held), "forecast", "issued", FORECAST_ID, "--json"]

    done = subprocess.run(
        [sys.executable, "-c", CLOCKED, NOW.isoformat(), *command],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )

    assert done.returncode == Exit.OK, done.stdout + done.stderr
    [row] = json.loads(done.stdout)["issued"]
    assert [each["state"] for each in row["outcomes"]] == ["open", "open"]


def test_an_unregistered_id_has_none_listed(held: Path) -> None:
    result = at(CliRunner(), held, "forecast", "issued", "fc_nobody", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "'fc_nobody' is not a registered hypothesis" in payload(result)["error"]


def test_an_open_run_is_carded_by_a_process_that_did_not_begin_it(held: Path) -> None:
    """The panel is built again there, before anything else has imported the extension that
    registers its signal's type: a lane started again does the same."""
    with StateStore(held / "state.db") as store:
        lane = records.require_active(store, FORECAST_ID).dir
    source = AVERAGE.replace("[-40:]", "[-30:]")
    (held / lane / "strategy.py").write_text(source, encoding="utf-8")

    command = ["--workspace", str(held), "research", "card", FORECAST_ID, "--desc", "shorter"]
    made = subprocess.run(
        [sys.executable, "-c", CLOCKED, NOW.isoformat(), *command, "--json"],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
    )

    assert made.returncode == Exit.OK, made.stdout + made.stderr
    assert json.loads(made.stdout)["status"] in {"keep", "discard"}
