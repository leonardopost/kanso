"""A mock-scripted register, and a strategy the scripted diffs can steer.

The driver's fixture has to answer a question the loop's own fixtures did not: what does a
proposer return that applies to whatever the lane holds *now*? A run's file is the run's
best after a discard and the new bytes after a keep, so a diff written against one exact
file would apply once and never again.

The answer is a strategy whose behaviour is one class attribute and a diff that inserts an
assignment to it above a marker line at the end of the file. The marker survives every
application, so the same three-answer script drives a run of any length: the newest
assignment is the last one executed and therefore the one that wins, and a script of
`revert`, `boom` and `weak` produces a keep, a crash and a discard in that order and then
goes round again.

A stalled run certifies the keep it leaves behind when that keep scored above zero, so the
frontier model is scripted with a certification plan as well: a driver test that stalls on
a `revert` keep reaches the planner, and one that stalls on the flat seed does not.

Every model here is the `mock` protocol, so nothing in this directory opens a socket and
every test is green with every provider credential unset.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
import yaml

from kanso.models import Call, reset_mock
from kanso.workspace import Workspace, find
from tests.params import pairs

TIER_MODELS: dict[str, str] = {
    "cheap": "cheap_mock",
    "mid": "mid_mock",
    "frontier": "frontier_mock",
}
"""One mock model per tier, each with its own script: `propose` is routed to `mid` and
`align_check` to `cheap`, so the two never share a cursor."""

MARKER = "# end"
"""The last line of the seed strategy, and the anchor every scripted diff hangs on."""

SEED = b'''from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    notional: float = 5_000.0


class Strategy(KansoStrategy):
    """One saw-tooth trader whose behaviour is the `mode` the last assignment sets."""

    config_cls = Config
    mode = "flat"

    def on_start(self) -> None:
        self.closes = []
        self.long = False

    def on_bar(self, bar) -> None:
        self.closes.append(float(bar.close))
        if self.mode == "boom":
            raise RuntimeError("the card asked for the impossible")
        if self.mode == "flat" or len(self.closes) < 3:
            return
        first, second, third = self.closes[-3:]
        if self.mode == "revert":
            if first > second > third and not self.long:
                self.submit_entry(
                    bar.bar_type.instrument_id, "BUY", notional=self.kanso_config.notional
                )
                self.long = True
            elif first < second < third and self.long:
                self.submit_exit(bar.bar_type.instrument_id)
                self.long = False
        elif third < second and not self.long:
            self.submit_entry(
                bar.bar_type.instrument_id, "BUY", notional=self.kanso_config.notional
            )
            self.long = True
        elif third > second and self.long:
            self.submit_exit(bar.bar_type.instrument_id)
            self.long = False


# end
'''
"""`flat` trades nothing, `revert` buys the trough and sells the peak, `weak` reacts to
every step and earns nothing, `boom` raises on the first bar."""


def mode_diff(mode: str, *, tagged: bool = True) -> str:
    """A diff that makes the strategy run in `mode`, and that applies however often.

    Tagged with the mock's call ordinal, so the same answer produces new bytes on every
    turn of a wrapped script: the loop refuses a proposal whose bytes it already carded.
    An untagged diff reproduces the same bytes each time, for a test that wants exactly that.
    """
    tag = "  # call {{call}}" if tagged else ""
    return (
        "--- a/strategy.py\n"
        "+++ b/strategy.py\n"
        "@@ -40,1 +40,2 @@\n"
        f'+Strategy.mode = "{mode}"{tag}\n'
        f" {MARKER}\n"
    )


def proposal(
    mode: str, desc: str | None = None, *, tagged: bool = True, tags: list[str] | None = None
) -> dict[str, Any]:
    """One scripted `propose` answer, tagged `signal_mean_reversion` unless told otherwise."""
    return {
        "desc": desc or f"run in {mode} mode",
        "diff": mode_diff(mode, tagged=tagged),
        "tags": ["signal_mean_reversion"] if tags is None else tags,
    }


CYCLE: list[dict[str, Any]] = [proposal("revert"), proposal("boom"), proposal("weak")]
"""A keep, a crash and a discard, forever."""

ALIGNED: dict[str, Any] = {"aligned": True, "reason": "still the stated mean reversion"}
DRIFTED: dict[str, Any] = {"aligned": False, "reason": "it now trades momentum instead"}

PLAN: dict[str, Any] = {
    "gates": [
        {
            "id": "embargoed_window",
            "stage": "cert",
            "params": pairs({"min_fraction": 0.0}),
            "rationale": "required; past the embargo the objective stays above zero",
        },
        {
            "id": "publication_lag",
            "stage": "cert",
            "params": pairs({"tolerance_s": 0.0}),
            "rationale": "required; the saw-tooth is published a second after each close",
        },
        {
            "id": "parity_replay",
            "stage": "cert",
            "params": pairs({"ts_ns": 0}),
            "rationale": "required; the deployed code path must be the researched one",
        },
        {
            "id": "walk_forward_consistency",
            "stage": "cert",
            "params": pairs({"min_positive_folds": 1}),
            "rationale": "required; the edge recurs across the research folds",
        },
        {
            "id": "research_plateau",
            "stage": "cert",
            "params": pairs({"perturb_pct": 10.0, "keep_fraction": 0.0}),
            "rationale": "required; the research score survives a move of every parameter",
        },
        {
            "id": "deflated_sharpe",
            "stage": "cert",
            "params": pairs({"min_dsr": 0.9}),
            "rationale": "required behind two trials: the search correction for a Sharpe",
        },
        {
            "id": "entry_timing",
            "stage": "cert",
            "params": pairs({"max_p": 0.1}),
            "rationale": "required for a Sharpe: timing told from what holding the series earns",
        },
        {
            "id": "paper_forward",
            "stage": "paper",
            "params": pairs({"min_duration": "5d", "horizon_mult": 20.0}),
            "rationale": "a plan reaches the paper stage",
        },
        {
            "id": "forward_holdout",
            "stage": "paper",
            "params": pairs({"resolve": 1.0, "min_fraction": 0.0}),
            "rationale": "required; the forward window, once it resolves the certified value",
        },
        {
            "id": "live_drift",
            "stage": "live",
            "params": pairs(),
            "rationale": "a plan reaches the live stage",
        },
    ],
    "excluded": [{"id": "bootstrap", "reason": "the two required gates are proof enough here"}],
}
"""The smallest plan the validator accepts behind a search: the required gates, the
correction for the demo's Sharpe and the timing test every plan for a Sharpe carries. A run
that stalls on a keep certifies it, so a driver test that stalls needs a planner answer as
much as it needs a proposer."""


def model(model_id: str, tier: str) -> dict[str, Any]:
    """One register entry for a mock model serving one tier."""
    return {
        "id": model_id,
        "provider": "kanso",
        "protocol": "mock",
        "tier": tier,
        "local": True,
        "ctx": 100_000,
        "cost_in": 3.0,
        "cost_out": 15.0,
        "tools": True,
        "script": f"mock/{model_id}.yaml",
    }


def write_register(ws: Workspace) -> None:
    """Replace the workspace's register with one mock model per tier."""
    document = {
        "schema": 1,
        "models": [model(name, tier) for tier, name in TIER_MODELS.items()],
    }
    ws.path("models.yaml").write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def write_script(ws: Workspace, tier: str, answers: dict[str, list[Any]]) -> Path:
    """Write the script the model on `tier` answers from."""
    path = ws.path("mock", f"{TIER_MODELS[tier]}.yaml")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(answers, sort_keys=False), encoding="utf-8")
    return path


def scripted(
    ws: Workspace,
    propose: list[Any] | None = None,
    align_check: list[Any] | None = None,
    certify_plan: list[Any] | None = None,
) -> None:
    """Point the register at mock models and script the tiers the task classes route to.

    Every keep the driver makes is judged as it is made, so the judge answers `ALIGNED` unless
    told otherwise; `align_check=[]` scripts it with nothing, which the mock answers with an
    empty object that fails the ladder.
    """
    write_register(ws)
    write_script(ws, "mid", {"propose": propose if propose is not None else CYCLE})
    write_script(ws, "cheap", {"align_check": [ALIGNED] if align_check is None else align_check})
    write_script(ws, "frontier", {"certify_plan": [PLAN] if certify_plan is None else certify_plan})


def tuned(ws: Workspace, **values: object) -> Workspace:
    """The same workspace with these `[research]` settings replaced in `kanso.toml`."""
    path = ws.path("kanso.toml")
    text = path.read_text(encoding="utf-8")
    for key, value in values.items():
        text, found = re.subn(rf"(?m)^{key} = .*$", f"{key} = {value}", text)
        assert found == 1, f"{key} is not a [research] key of the template"
    path.write_text(text, encoding="utf-8")
    return find(ws.root)


@pytest.fixture(autouse=True)
def fresh_cursors() -> Iterator[None]:
    """The mock's cursors live for the process, so each test starts its script over."""
    reset_mock()
    yield
    reset_mock()


@dataclass
class Recorder:
    """Every call that reached a client, so a test can read the prompt that went out."""

    calls: list[Call]

    def of(self, task: str) -> list[Call]:
        return [call for call in self.calls if call.task_class == task]
