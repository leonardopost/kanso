"""A mock-only register and a strategy the scripted diffs can steer, for the CLI slice.

The commands this milestone adds all end in a model call, and none of them may reach a
network. So the register these tests write lists one `mock` model per tier, each reading
its own script: `propose` routes to `mid` and `align_check` to `cheap`, so the two never
share a cursor and a test can script one without disturbing the other. `classify` and
`certify_plan` share the frontier model and so share one script, each reading its own
list from it.

The strategy the scripts drive is one file whose behaviour is the `mode` its last
assignment sets, and every scripted diff appends such an assignment above a marker line at
the end of the file. The marker survives every application, so one three-answer script
drives a run of any length: the newest assignment is the one that wins, and the file the
diff must fit is whatever the lane holds — the new bytes after a keep, the run's best
after a discard or a crash — which a marker-anchored diff always does.

The three trading modes are the three parameter sets the slice's own fixtures are
calibrated on, so `revert` keeps against a baseline that trades nothing, `weak` discards
against `revert`, and `better` keeps against it.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from tests.params import pairs

TIER_MODELS: dict[str, str] = {
    "cheap": "cheap_mock",
    "mid": "mid_mock",
    "frontier": "frontier_mock",
}
"""One mock model per tier, each with a script of its own."""

MARKER = "# end"
"""The last line of the seed strategy, and the anchor every scripted diff hangs on."""

SEED = '''from kanso.nautilus.strategy import KansoConfig, KansoStrategy

MODES = {
    "revert": (12, -0.3, 0.1),
    "weak": (6, -0.4, 0.0),
    "better": (24, -0.35, 0.0),
}


class Config(KansoConfig):
    notional: float = 20_000.0


class Strategy(KansoStrategy):
    """Fades a deviation of the close from its rolling mean, at the `mode`'s parameters."""

    config_cls = Config
    mode = "flat"

    def on_start(self) -> None:
        self.closes: list[float] = []
        self.long = False

    def on_bar(self, bar) -> None:
        if self.mode == "boom":
            raise RuntimeError("the card asked for the impossible")
        if self.mode not in MODES:
            return
        window, low, high = MODES[self.mode]
        self.closes.append(float(bar.close))
        if len(self.closes) > window:
            self.closes.pop(0)
        if len(self.closes) < window:
            return
        mean = sum(self.closes) / window
        spread = max(self.closes) - min(self.closes)
        if spread <= 0.0:
            return
        deviation = (self.closes[-1] - mean) / spread
        if deviation < low and not self.long:
            self.submit_entry(
                bar.bar_type.instrument_id, "BUY", notional=self.kanso_config.notional
            )
            self.long = True
        elif deviation > high and self.long:
            self.submit_exit(bar.bar_type.instrument_id)
            self.long = False


# end
'''
"""`flat` trades nothing, `boom` raises on the first bar, and the three in `MODES` fade."""

EDITED = SEED.replace('mode = "flat"', 'mode = "revert"')
"""The seed as an agent edits it in the lane: bytes the run was not handed, so a check
puts them to the model, which never judges the run's base."""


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
        "@@ -46,1 +46,2 @@\n"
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


CYCLE: list[dict[str, Any]] = [proposal("revert"), proposal("weak"), proposal("boom")]
"""A keep, a discard and a crash, forever."""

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
            "rationale": "required; the synthetic series is realtime, so any lag is a surprise",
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
            "id": "book_correlation",
            "stage": "cert",
            "params": pairs({"max_corr": 0.8}),
            "rationale": "named to show a skip: it judges nothing in this version",
        },
        {
            "id": "deflated_edge",
            "stage": "cert",
            "params": pairs({"min_probability": 0.9}),
            "rationale": "required behind two trials: the search correction for a per-trade edge",
        },
    ],
    "excluded": [
        {"id": "bootstrap", "reason": "the two required gates are proof enough for a fixture"}
    ],
}
"""The required cert gates, one gate that can only skip, and the search correction. Fewer gates
is fewer engine runs, and what the CLI slice tests is the command around the plan rather than
the gates inside it; `book_correlation` is here because it skips
in this version whatever is deployed, which is how a skipped gate reaches the rendering."""

STAGE_GATES: list[dict[str, Any]] = [
    {
        "id": "paper_forward",
        "stage": "paper",
        "params": {"min_duration": "5d", "horizon_mult": 20.0},
        "rationale": "a plan pinned before plans held cert gates alone reached the paper stage",
    },
    {
        "id": "forward_holdout",
        "stage": "paper",
        "params": {"resolve": 1.0, "min_fraction": 0.0},
        "rationale": "required then; the forward window, once it resolves the certified value",
    },
    {
        "id": "live_drift",
        "stage": "live",
        "params": {},
        "rationale": "a plan pinned before plans held cert gates alone reached the live stage",
    },
]
"""The paper and live gates a plan pinned before plans held cert gates alone carried, as its
`plan.yaml` holds them. The monitor judges a deployed version by such a plan's own stage's
gates, and by nothing on a plan that names none."""


def pin_stage_gates(root: Path, hyp_id: str) -> None:
    """Give a hypothesis's pinned plan the paper and live gates of a plan pinned before plans
    held cert gates alone, so the monitor has gates to judge its deployed version by."""
    path = root / "certificates" / hyp_id / "plan.yaml"
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["gates"].extend(STAGE_GATES)
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


CLASSIFICATION: dict[str, Any] = {
    "construct": {"id": "sleeve"},
    "objective": "net_edge_bps",
    "objective_params": {"min_delta": 0.0, "k_se": 0.5},
    "constraints": [
        {"id": "strategy_integrity", "params": pairs()},
        {"id": "min_trades", "params": pairs({"min": 4})},
    ],
    "rationale": "A complete signal-to-trade thesis with nothing to attach to: a sleeve.",
}
"""The `classify` answer this slice's hypothesis expects, matching its own fixtures."""


def model(model_id: str, tier: str, script: str | None = None) -> dict[str, Any]:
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
        "script": f"mock/{model_id}.yaml" if script is None else script,
    }


def write_register(root: Path, **scripts: str) -> Path:
    """Replace the workspace's register with one mock model per tier."""
    document = {
        "schema": 1,
        "models": [model(name, tier, scripts.get(tier)) for tier, name in TIER_MODELS.items()],
    }
    path = root / "models.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")
    return path


def write_script(root: Path, tier: str, answers: dict[str, list[Any]]) -> Path:
    """Write the script the model on `tier` answers from."""
    path = root / "mock" / f"{TIER_MODELS[tier]}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(answers, sort_keys=False), encoding="utf-8")
    return path


def scripted(
    root: Path,
    *,
    propose: list[Any] | None = None,
    align_check: list[Any] | None = None,
    classify: list[Any] | None = None,
    certify_plan: list[Any] | None = None,
) -> None:
    """Point the register at mock models and script the tiers the classes route to.

    `classify` and `certify_plan` share the frontier model, so they share one script and
    are written together; each task class reads its own list from it. Every keep the driver
    makes is judged as it is made, so the judge answers `ALIGNED` unless told otherwise;
    `align_check=[]` scripts it with nothing, which the mock answers with an empty object.
    """
    write_register(root)
    write_script(root, "mid", {"propose": CYCLE if propose is None else propose})
    write_script(root, "cheap", {"align_check": [ALIGNED] if align_check is None else align_check})
    frontier: dict[str, list[Any]] = {
        "certify_plan": [PLAN] if certify_plan is None else certify_plan
    }
    if classify is not None:
        frontier["classify"] = classify
    write_script(root, "frontier", frontier)


def tuned(root: Path, **values: object) -> None:
    """Replace these `[research]` settings in the workspace's `kanso.toml`."""
    path = root / "kanso.toml"
    text = path.read_text(encoding="utf-8")
    for key, value in values.items():
        text, found = re.subn(rf"(?m)^{key} = .*$", f"{key} = {value}", text)
        assert found == 1, f"{key} is not a [research] key of the template"
    path.write_text(text, encoding="utf-8")
