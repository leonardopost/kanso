"""The three catalogue listings: what each declares, as JSON a strict parser reads.

`kanso criteria list` and `kanso screen measures` read the package's libraries alone, so they
run anywhere; `kanso construct list` reads the workspace, because an extension can add a
construct. Each is held to the catalogue it lists rather than to a copy of it.

Every extension written here is named `catalogued_*`, a prefix no other test file uses: an
extension is imported by its bare name, and a name taken earlier in the session is refused.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from kanso.classify.construct import builtin
from kanso.criteria import catalogue, criteria_version
from kanso.errors import Exit
from kanso.screen.library import catalogue as measures
from kanso.screen.library import screen_version

from .conftest import at, payload
from .test_ext import CATALOGUE, CONSTRUCT, package


def strict(text: str) -> dict[str, Any]:
    """The object, refusing `Infinity` and `NaN`, which JSON does not have."""

    def refuse(name: str) -> None:
        raise ValueError(f"{name} is not JSON")

    document = json.loads(text, parse_constant=refuse)
    assert isinstance(document, dict)
    return document


def test_criteria_list_states_every_objective_and_gate_as_declared(
    runner: CliRunner, tmp_path: Path
) -> None:
    result = at(runner, tmp_path / "nowhere", "criteria", "list", "--json")

    assert result.exit_code == Exit.OK
    document = strict(result.stdout)
    assert document["criteria_version"] == criteria_version()
    toolbox = catalogue()
    assert [item["id"] for item in document["objectives"]] == [
        key for key, item in toolbox.items() if item.kind == "objective"
    ]
    assert [item["id"] for item in document["gates"]] == [
        key for key, item in toolbox.items() if item.kind == "gate"
    ]
    objectives = {item["id"]: item for item in document["objectives"]}
    gates = {item["id"]: item for item in document["gates"]}
    # An unbounded end is no bound at all, never `Infinity`.
    assert objectives["wf_sharpe_net"]["ranges"]["min_delta"] == [0.0, None]
    assert objectives["wf_sharpe_net"]["applies"]["horizon"]["min"] == "1d"
    assert gates["deflated_sharpe"]["deflates"] == toolbox["deflated_sharpe"].deflates
    assert gates["deflated_sharpe"]["reads"] == "research"
    assert gates["deflated_sharpe"]["stage"] == "cert"


def test_criteria_list_reads_as_one_line_an_item(runner: CliRunner, tmp_path: Path) -> None:
    result = at(runner, tmp_path / "nowhere", "criteria", "list")

    assert result.exit_code == Exit.OK
    assert result.stdout.splitlines()[0].endswith(criteria_version())
    assert "deflated_sharpe · cert · min_dsr" in result.stdout
    assert "wf_sharpe_net · objective · min_delta, k_se" in result.stdout


def test_screen_measures_states_every_measure_and_its_ranges(
    runner: CliRunner, tmp_path: Path
) -> None:
    early = at(runner, tmp_path / "nowhere", "--json", "screen", "measures")
    human = at(runner, tmp_path / "nowhere", "screen", "measures")

    assert early.exit_code == human.exit_code == Exit.OK
    document = strict(early.stdout)
    assert document["screen_version"] == screen_version()
    assert [item["id"] for item in document["measures"]] == list(measures())
    response = next(item for item in document["measures"] if item["id"] == "response")
    assert response["ranges"]["within"] == ["1ms", "1d"]
    assert response["meaningful_when"] == measures()["response"].meaningful_when
    assert "within [1ms, 1d]" in human.stdout


@pytest.mark.usefixtures("_leave_the_interpreter_as_found")
def test_construct_list_states_the_package_s_and_an_extension_s(
    runner: CliRunner, workspace: Path
) -> None:
    package(
        workspace,
        "catalogued_overlay",
        CATALOGUE.format(id="catalogued_overlay", module="catalogued_overlay"),
        inner=CONSTRUCT.format(id="catalogued_overlay"),
    )
    package(
        workspace,
        "catalogued_sleeve",
        CATALOGUE.format(id="sleeve", module="catalogued_sleeve"),
        inner=CONSTRUCT.format(id="sleeve"),
    )
    package(workspace, "catalogued_broken", "CONSTRUCTS = 3\n")

    result = at(runner, workspace, "construct", "list", "--json")
    human = at(runner, workspace, "construct", "list")

    assert result.exit_code == human.exit_code == Exit.OK
    document = payload(result)
    sources = {item["id"]: item["source"] for item in document["constructs"]}
    assert sources == {
        **dict.fromkeys(builtin(), "kanso"),
        "catalogued_overlay": "catalogued_overlay",
    }
    overlay = next(item for item in document["constructs"] if item["id"] == "catalogued_overlay")
    assert overlay["needs_host"] == "sleeve" and overlay["runnable"] is True
    sleeve = next(item for item in document["constructs"] if item["id"] == "sleeve")
    assert sleeve == {**builtin()["sleeve"].item.model_dump(mode="json"), "source": "kanso"}
    assert document["shadowed"] == [
        "extension 'catalogued_sleeve' declares the construct 'sleeve', which is built in; "
        "the built-in one is used"
    ]
    assert len(document["errors"]) == 1 and "catalogued_broken" in document["errors"][0]
    assert (
        "catalogued_overlay backtest · host sleeve · relative · runnable · catalogued_overlay"
        in (human.stdout)
    )
    assert "shadowed: extension 'catalogued_sleeve'" in human.stdout
    assert "error: catalogued_broken" in human.stdout


def test_construct_list_reads_the_workspace(runner: CliRunner, tmp_path: Path) -> None:
    result = at(runner, tmp_path / "nowhere", "construct", "list", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "kanso.toml" in payload(result)["error"]
