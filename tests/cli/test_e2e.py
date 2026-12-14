"""The whole life of a hypothesis, in the commands an operator types, on synthetic data.

One test, one workspace, one sequence, and nothing mocked but the model: a thesis is
classified as a sleeve, researched, certified, and composed by nothing but the certificate
passing. A filter is then attached to that same sleeve and certified, which gives the host a
second version, and the operator retires the first. kanso deploys nothing, so the life ends at
a recorded version: what is done with it beyond that is the operator's.

The filter carries a price ceiling as a parameter, and on this series the sleeve's weakest
entries are the ones it takes above the long-run level, so the filter's marginal edge over
its host is positive and its certification passes. That is a property of the fixture rather
than a discovery about markets: what the leg proves is the attachment and the composition
onto the host.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from typer.testing import CliRunner

from kanso.errors import Exit
from tests.params import pairs

from . import mocked
from .conftest import (
    DRAFT,
    E2E_WINDOWS,
    HYP_ID,
    at,
    payload,
    write_hypothesis,
)

FILTER_ID = "demo_filter"

CEILING = '''from kanso.nautilus.strategy import Decision, KansoModifier, KansoModifierConfig


class Config(KansoModifierConfig):
    scope: str = "time"
    ceiling: float = 100.0


class Modifier(KansoModifier):
    """Lets the host fade a deviation only while the price is under the long-run level."""

    construct = "filter"
    config_cls = Config

    def evaluate(self, ctx) -> Decision:
        bar = ctx.last_bar
        if bar is None:
            return Decision(allow=True)
        return Decision(allow=float(bar.close) < self.modifier_config.ceiling)
'''

FILTER_DRAFT: dict[str, Any] = {
    **DRAFT,
    "id": FILTER_ID,
    "title": "Demo: only fade from below the long-run level",
    "thesis": "Fading a deviation pays below the series' long-run level and not above it.",
    "windows": E2E_WINDOWS,
}

FILTER_CLASSIFICATION: dict[str, Any] = {
    "construct": {"id": "filter", "host": HYP_ID, "params": pairs({"scope": "time"})},
    "objective": "marginal_net_edge_bps",
    "objective_params": {"min_delta": 0.0, "k_se": 0.5},
    "constraints": [{"id": "strategy_integrity", "params": pairs()}],
    "rationale": "A conditioning rule on an existing sleeve's entries: a filter.",
}


def ok(runner: CliRunner, root: Path, *args: object) -> dict[str, Any]:
    """Run one command with `--json`, insisting it succeeded, and return its object."""
    result = at(runner, root, *args, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


def state_of(runner: CliRunner, root: Path, strategy: str, version: int) -> str:
    """One version's state, read back through `strat show`."""
    return str(ok(runner, root, "strat", "show", f"{strategy}@{version}")["state"])


def test_a_hypothesis_travels_from_a_draft_to_a_retired_version(
    runner: CliRunner, loaded: Path
) -> None:
    root = loaded

    # -- classified as a sleeve ----------------------------------------------------
    path = write_hypothesis(root, mocked.SEED, base=DRAFT, windows=E2E_WINDOWS)
    assert at(runner, root, "hyp", "add", path).exit_code == Exit.OK
    mocked.scripted(root, classify=[mocked.CLASSIFICATION], align_check=[mocked.ALIGNED])
    classified = ok(runner, root, "classify", HYP_ID)
    assert classified["construct"]["id"] == "sleeve"
    assert classified["runnable"] is True

    # -- researched ----------------------------------------------------------------
    researched = ok(runner, root, "research", "run", HYP_ID, "--cards", 30)
    assert researched["proposed"] == 30
    assert researched["keeps"] and researched["discards"] and researched["crashes"], (
        "thirty scripted cards exercise all three outcomes"
    )
    assert researched["best_sha"]
    assert at(runner, root, "research", "end", HYP_ID).exit_code == Exit.OK

    # -- certified -----------------------------------------------------------------
    certificate = ok(runner, root, "cert", "run", HYP_ID)
    assert certificate["verdict"] == "pass", certificate
    assert certificate["strategy_sha"] == researched["best_sha"]
    assert ok(runner, root, "hyp", "show", HYP_ID)["status"] == "certified"

    # -- composed without being asked -----------------------------------------------
    assert state_of(runner, root, HYP_ID, 1) == "composed"
    assert ok(runner, root, "inbox")["entries"] == [], "a composition escalates nothing"

    # -- a filter attached to that sleeve gives the host a second version ----------
    filter_path = write_hypothesis(root, CEILING, base=FILTER_DRAFT)
    assert at(runner, root, "hyp", "add", filter_path).exit_code == Exit.OK
    mocked.scripted(root, classify=[FILTER_CLASSIFICATION])
    attached = ok(runner, root, "classify", FILTER_ID)
    assert attached["construct"]["id"] == "filter"
    assert attached["construct"]["host"] == HYP_ID
    assert attached["objective"]["id"] == "marginal_net_edge_bps"

    begun = ok(runner, root, "research", "begin", FILTER_ID)
    assert begun["baseline"]["status"] == "keep"
    assert at(runner, root, "research", "end", FILTER_ID).exit_code == Exit.OK

    second = ok(runner, root, "cert", "run", FILTER_ID)
    assert second["verdict"] == "pass", second
    assert second["objective"]["value"] > 0, "a filter earns its place or it does not compose"

    versions = ok(runner, root, "strat", "show", HYP_ID)["versions"]
    assert [one["version"] for one in versions] == [1, 2]
    assert [ref["hyp_id"] for ref in versions[1]["attached"]] == [FILTER_ID]
    assert versions[1]["sleeve"]["hyp_id"] == HYP_ID
    assert state_of(runner, root, HYP_ID, 2) == "composed"
    assert state_of(runner, root, HYP_ID, 1) == "composed", "a new version retires nothing"

    # -- the operator retires the first --------------------------------------------
    retired = ok(runner, root, "strat", "retire", f"{HYP_ID}@1")
    assert (retired["version"], retired["was"], retired["state"]) == (1, "composed", "retired")
    assert state_of(runner, root, HYP_ID, 1) == "retired"
    assert state_of(runner, root, HYP_ID, 2) == "composed"
