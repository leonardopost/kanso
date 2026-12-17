"""The modules that deployed, monitored, replayed and traded are gone, and nothing names one.

kanso deploys nothing and places no order. What did — the portfolio and its promotions, the
monitor and the realised gates it fed, replay and its parity check, the stage node with its
session, sandbox and replay feed, the shared book, a broker's clients, and the generated
implementation a stage loaded a version from — was removed whole. This scan holds the kept
package, its tests, its documents and its instructions to that: none imports one, names one by
its dotted path or points at its file, so a removed module is never half-alive in a docstring
that sends a reader to it. `CHANGELOG.md` is history and says what went; it is not read.
"""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

import kanso

REMOVED_PACKAGES = ("kanso.monitor", "kanso.portfolio", "kanso.replay")
"""Packages removed with every module in them."""

REMOVED_MODULES = (
    "kanso.cli.monitor",
    "kanso.cli.portfolio",
    "kanso.cli.replay",
    "kanso.criteria.band",
    "kanso.criteria.gates.daily_loss_kill",
    "kanso.criteria.gates.fill_quality_drift",
    "kanso.criteria.gates.forward_holdout",
    "kanso.criteria.gates.live_drift",
    "kanso.criteria.gates.paper_forward",
    "kanso.criteria.gates.parity_replay",
    "kanso.nautilus.adapters.alpaca.config",
    "kanso.nautilus.adapters.alpaca.data",
    "kanso.nautilus.adapters.alpaca.execution",
    "kanso.nautilus.adapters.alpaca.factory",
    "kanso.nautilus.adapters.alpaca.parsing",
    "kanso.nautilus.adapters.alpaca.provider",
    "kanso.nautilus.adapters.alpaca.tradability",
    "kanso.nautilus.adapters.okx.account",
    "kanso.nautilus.book",
    "kanso.nautilus.node",
    "kanso.nautilus.replay_client",
    "kanso.nautilus.sandbox",
    "kanso.nautilus.session",
    "kanso.strategy.impl",
)
"""Modules removed from packages that stay."""

REMOVED = REMOVED_PACKAGES + REMOVED_MODULES

_PACKAGE = Path(kanso.__file__).parent
_ROOT = _PACKAGE.parent.parent
_HERE = Path(__file__).resolve()
_READ = (".py", ".md", ".yaml", ".yml", ".toml", ".txt", ".sql", ".json", ".cfg")


def _forms(module: str) -> tuple[str, ...]:
    """How a kept file could name `module`: its dotted path, and the path of its file."""
    relative = module.removeprefix("kanso.").replace(".", "/")
    if module in REMOVED_PACKAGES:
        return (module, f"kanso/{relative}/")
    return (module, f"{relative}.py")


_NAMED = re.compile(
    "|".join(
        rf"(?<![\w.]){re.escape(form)}" + ("" if form.endswith("/") else r"(?!\w)")
        for module in REMOVED
        for form in sorted(_forms(module), key=len, reverse=True)
    )
)


_IMPORTED = re.compile(r"\bfrom[ \t]+(kanso[\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n]+)")
"""An import of names from a package of kanso's, on one line or in parentheses. A module taken
from its package so is spelled in two halves, and `from kanso import replay` holds no dotted
path of it."""


def names_a_removed_module(text: str) -> list[str]:
    """Every name of a removed module `text` holds: as written, or joined from the two halves of
    an import that takes it from its package."""
    taken = [
        f"{package}.{name}"
        for package, names in _IMPORTED.findall(text)
        for name in re.findall(r"(?:^|[(,])\s*(\w+)", re.sub(r"#[^\n]*", "", names))
    ]
    return [match.group(0) for match in _NAMED.finditer(text)] + [
        name for name in taken if name in REMOVED
    ]


def kept_files() -> list[Path]:
    """The package, its tests, its documents, its skills and its instructions."""
    roots = [_PACKAGE, _ROOT / "tests", _ROOT / "docs", _ROOT / "skills"]
    found = [
        path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*")
        if path.is_file() and path.suffix in _READ and "__pycache__" not in path.parts
    ]
    found += [
        path
        for name in ("AGENTS.md", "README.md", "pyproject.toml")
        if (path := _ROOT / name).is_file()
    ]
    return sorted(path for path in found if path.resolve() != _HERE)


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("from kanso.nautilus import node", ["kanso.nautilus.node"]),
        ("from kanso import hyp, replay, rerun", ["kanso.replay"]),
        ("from kanso import replay as again", ["kanso.replay"]),
        ("from kanso import (\n    hyp,  # and replay\n    monitor,\n)", ["kanso.monitor"]),
        ("from kanso import hyp, rerun as replay", []),
        ("from kanso.nautilus import node_names", []),
        ("from kanso.nautilus.node import run_node", ["kanso.nautilus.node"]),
        ("import kanso.portfolio.deploy", ["kanso.portfolio"]),
        ("see `kanso.strategy.impl`", ["kanso.strategy.impl"]),
        ("in src/kanso/nautilus/sandbox.py", ["nautilus/sandbox.py"]),
        ("under src/kanso/replay/run.py", ["kanso/replay/"]),
        ("`criteria/gates/paper_forward.py`", ["criteria/gates/paper_forward.py"]),
        ("kanso.nautilus.nodes and kanso.portfolios", []),
        ("hypotheses/portfolio/hypothesis.yaml", []),
        ("nautilus_trader's portfolio/portfolio.pyx", []),
        ("the paper_forward gate an earlier plan named", []),
    ],
)
def test_the_scan_reads_a_removed_module_by_either_name_and_nothing_else(
    text: str, named: list[str]
) -> None:
    assert names_a_removed_module(text) == named


def test_the_scan_reads_the_package_its_tests_and_its_documents() -> None:
    read = {path.relative_to(_ROOT).as_posix() for path in kept_files()}

    assert {"AGENTS.md", "docs/concepts.md", "src/kanso/strategy/composition.py"} <= read
    assert "tests/strategy/test_compose.py" in read
    assert "CHANGELOG.md" not in read, "history says what went"


@pytest.mark.parametrize("module", REMOVED)
def test_a_removed_module_cannot_be_imported(module: str) -> None:
    try:
        spec = importlib.util.find_spec(module)
    except ModuleNotFoundError:
        spec = None
    assert spec is None, module


def test_no_kept_file_names_a_removed_module() -> None:
    named = {
        path.relative_to(_ROOT).as_posix(): found
        for path in kept_files()
        if (found := names_a_removed_module(path.read_text(encoding="utf-8", errors="replace")))
    }

    assert named == {}
