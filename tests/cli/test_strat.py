"""`kanso strat`: composing a certificate into a version, reading one, and ending one.

The composition itself is proved in its own slice; what is asserted here is the command
around it — the arguments, the `STRATEGY[@V]` notation every later command shares, the exit
codes, and the one JSON object an agent branches on. The workspace these run against is one
whose sleeve is already certified, because that is the only state in which any of them has
anything to say.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from typer.testing import CliRunner

from kanso.errors import Exit

from .conftest import HYP_ID, at, payload


def test_compose_returns_the_version_certification_already_made(
    runner: CliRunner, composed: Path
) -> None:
    """Certification composes on its own, so the command is the hand-driven form of it."""
    result = at(runner, composed, "strat", "compose", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    version = payload(result)
    assert version["strategy"] == HYP_ID
    assert version["version"] == 1
    assert version["sleeve"]["hyp_id"] == HYP_ID
    assert version["expectation"] is None, "composition measures nothing"
    assert "impl" not in version, "and generates no implementation"
    assert Path(version["path"]).is_file()
    listed = payload(at(runner, composed, "strat", "show", "--json"))
    assert [one["id"] for one in listed["strategies"]] == [HYP_ID]
    assert len(listed["strategies"][0]["versions"]) == 1, "composing twice makes one version"


def test_compose_reads_as_the_version_and_where_it_was_written(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "compose", HYP_ID)

    assert result.exit_code == Exit.OK
    assert f"{HYP_ID}@1" in result.stdout
    assert "sleeve" in result.stdout
    assert not any(line.startswith(("impl", "expect")) for line in result.stdout.splitlines())


def test_compose_refuses_a_hypothesis_with_no_passing_certificate(
    runner: CliRunner, registered: Path
) -> None:
    result = at(runner, registered, "strat", "compose", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "no passing certificate" in payload(result)["error"]


def test_show_with_no_argument_lists_every_composed_strategy(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "show")

    assert result.exit_code == Exit.OK
    assert "1 composed" in result.stdout
    assert f"{HYP_ID}@1" in result.stdout
    assert "composed    " in result.stdout, "the state a version is in is on its line"


def test_show_of_a_strategy_is_every_version_it_has(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "strat", "show", HYP_ID, "--json")

    document = payload(result)
    assert document["id"] == HYP_ID
    assert [one["version"] for one in document["versions"]] == [1]
    assert document["versions"][0]["expectation"] is None


def test_show_of_one_version_carries_its_pins(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "strat", "show", f"{HYP_ID}@1", "--json")

    version = payload(result)
    assert version["version"] == 1
    assert version["pins"]["nautilus_version"]
    assert version["expectation"] is None


EARLIER: dict[str, Any] = {
    "objective_id": "net_edge_bps",
    "value": 1.5,
    "ci90": [0.5, 2.5],
    "mdd_p95": 3.0,
    "window": {"start": "2024-02-06", "end": "2024-02-29"},
    "se": 0.25,
    "periods": 17,
    "capital": 100_000.0,
}
"""What an earlier kanso's composition measured of a version and recorded beside it."""


def _measured_by_an_earlier_kanso(root: Path, **expectation: Any) -> None:
    path = root / "strategies" / HYP_ID / "strategy.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["versions"][0]["expectation"] = {**EARLIER, **expectation}
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def test_an_earlier_kansos_version_still_shows_the_expectation_it_measured(
    runner: CliRunner, composed: Path
) -> None:
    """The value's error, the periods it was read over and the book it was struck at."""
    _measured_by_an_earlier_kanso(composed)

    version = payload(at(runner, composed, "strat", "show", f"{HYP_ID}@1", "--json"))
    one = at(runner, composed, "strat", "show", f"{HYP_ID}@1")
    every = at(runner, composed, "strat", "show", HYP_ID)

    assert version["expectation"]["capital"] == 100_000.0
    assert one.exit_code == every.exit_code == Exit.OK
    line = next(line for line in one.stdout.splitlines() if line.startswith("expect"))
    assert "net_edge_bps 1.500000 ± 0.250000 [0.500000, 2.500000] · mdd_p95 3.00%" in line
    assert line.endswith(" · 17 periods at 100,000")
    assert "2024-02-06..2024-02-29 · 17 periods at 100,000" in every.stdout


def test_an_expectation_recorded_before_its_error_shows_without_it(
    runner: CliRunner, composed: Path
) -> None:
    _measured_by_an_earlier_kanso(composed, se=None, periods=None, capital=None)

    result = at(runner, composed, "strat", "show", f"{HYP_ID}@1")

    line = next(line for line in result.stdout.splitlines() if line.startswith("expect"))
    assert line.endswith(
        "net_edge_bps 1.500000 [0.500000, 2.500000] · mdd_p95 3.00% · 2024-02-06..2024-02-29"
    )


def test_a_version_the_strategy_does_not_have_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "strat", "show", f"{HYP_ID}@9", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "has no version 9" in payload(result)["error"]


def test_a_target_that_is_not_a_version_number_is_refused(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "show", f"{HYP_ID}@latest", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "not a version number" in payload(result)["error"]


def test_a_target_naming_no_strategy_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "strat", "show", "@1", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "names no strategy" in payload(result)["error"]


def test_a_strategy_this_workspace_never_composed_is_refused(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "show", "ghost", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "not a composed strategy" in payload(result)["error"]


def test_retire_marks_the_version_retired_and_moves_nothing_else(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "retire", f"{HYP_ID}@1", "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result) == {
        "strategy": HYP_ID,
        "version": 1,
        "was": "composed",
        "state": "retired",
    }
    shown = payload(at(runner, composed, "strat", "show", f"{HYP_ID}@1", "--json"))
    assert shown["state"] == "retired"


def test_retiring_the_same_version_twice_is_refused(runner: CliRunner, composed: Path) -> None:
    assert at(runner, composed, "strat", "retire", HYP_ID).exit_code == Exit.OK

    result = at(runner, composed, "strat", "retire", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "already retired" in payload(result)["error"]


def test_retire_reads_as_the_version_and_the_state_it_left(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "strat", "retire", HYP_ID)

    assert result.exit_code == Exit.OK
    assert f"{HYP_ID}@1 · was composed" in result.stdout
