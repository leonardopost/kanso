"""The card runner cannot reach certification, which is the one path to the hold-out.

Checked in the import graph rather than by convention: a module the runner cannot reach is
a module a card cannot call, whatever anyone later writes in it. Certification reads the
certification window, so a card that could call it could feed a hold-out reading back into
a keep decision; `kanso.research.passages` holds what the scheduler and `loop.begin` share
so that the runner never imports the scheduler's side.
"""

from __future__ import annotations

import importlib
import importlib.util
import inspect


def test_the_card_runner_cannot_reach_certification() -> None:
    reachable = _reachable("kanso.research.loop")

    assert not any(name.startswith("kanso.certify") for name in reachable)
    assert "kanso.research.passages" in reachable
    assert "kanso.nautilus.backtest" in reachable, "the walk reaches what a card does run"


def test_the_scheduler_does_reach_it() -> None:
    """The walk finds the edge where it exists, so the absence above is the graph's."""
    assert any(name.startswith("kanso.certify") for name in _reachable("kanso.research.scheduler"))


def _reachable(root: str) -> set[str]:
    """Every kanso module reachable from `root` through the imports its sources name."""
    found: set[str] = set()
    pending = [root]
    while pending:
        name = pending.pop()
        if name in found:
            continue
        found.add(name)
        pending.extend(_imports(name))
    return found


def _imports(name: str) -> list[str]:
    """The kanso modules one module names in an import, wherever the import stands.

    `from kanso.research import lanes` names `kanso.research.lanes` and not the package's
    own `__init__`: what the importing module can call is the submodule, and reading it as
    the package would make every module of a package reachable from every other one, which
    is a graph that says nothing. A name that is not a module — a class, a constant — is
    read as the package, which is what was executed to reach it. Indented imports count: a
    deferred import is still a call this module can make.
    """
    source = inspect.getsource(importlib.import_module(name))
    named: list[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith("import kanso"):
            named.append(stripped.split()[1])
        elif stripped.startswith("from kanso"):
            named.extend(_named_by(stripped))
    return [one for one in named if one.startswith("kanso")]


def _named_by(line: str) -> list[str]:
    """What one `from kanso... import ...` line names, resolved to modules where it can be."""
    package, _, imported = line.partition(" import ")
    package = package.split()[1]
    if not imported or imported.startswith("("):
        return [package]
    found: list[str] = []
    for piece in imported.split(","):
        name = piece.strip().split()[0].strip()
        found.append(f"{package}.{name}" if _is_module(f"{package}.{name}") else package)
    return found


def _is_module(name: str) -> bool:
    """Whether this dotted name is an importable module rather than something inside one."""
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, AttributeError, ValueError):
        return False
