"""Where the certification window can be reached from on the forecast path: a source scan of every
module of the package.

Two routes reach data past the research window. `kanso.forecast.runner.stream` answers whatever
span its panel holds, so only the runner's own `card`, which refuses any panel past the research
window, and certification may name it. `kanso.forecast.panel.build` reads whatever window it is
handed, so outside certification every call names its window as `kanso.forecast.runner.research`
of the hypothesis, the research window and nothing else, and no module holds the builder in any
other way — under another name, as a value, or through `getattr` — from which a call could be
made that the scan does not read.

The scan resolves every name a module binds by import — `import a.b`, `import a.b as c`, `from a
import b`, `from .b import c`, and a star import of the runner, which binds `stream` — and reads
every name, attribute chain and `getattr` with a literal name off what the module bound. Its
reading of each spelling is a test below.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

import kanso

PACKAGE = Path(kanso.__file__).parent
STREAM = "kanso.forecast.runner.stream"
BUILD = "kanso.forecast.panel.build"
RESEARCH = "kanso.forecast.runner.research"
STREAMERS = frozenset({"forecast/runner.py", "certify/run.py"})
"""The modules that may name the stream: the runner's card, and certification."""
CERTIFIER = "certify/run.py"
"""The one module that may build a panel over a window other than the research window."""


def modules() -> Iterator[tuple[str, str, ast.Module]]:
    """Every module of the package but the workspace templates, which are an operator's files
    and no module of it: its path inside the package, the package a relative import in it reads
    from, and its tree."""
    for path in sorted(PACKAGE.rglob("*.py")):
        parts = path.relative_to(PACKAGE).parts
        if parts[0] == "templates":
            continue
        package = ".".join(("kanso", *parts[:-1]))
        yield "/".join(parts), package, ast.parse(path.read_text("utf-8"))


def bindings(tree: ast.Module, package: str) -> dict[str, str]:
    """Every name a module of `package` binds by import, at any depth, to the dotted name it
    binds."""
    found: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname is None:
                    head = alias.name.split(".")[0]
                    found[head] = head
                else:
                    found[alias.asname] = alias.name
        elif isinstance(node, ast.ImportFrom):
            base = _absolute(node, package)
            for alias in node.names:
                if alias.name == "*" and base == STREAM.rsplit(".", 1)[0]:
                    found["stream"] = STREAM
                found[alias.asname or alias.name] = f"{base}.{alias.name}"
    return found


def _absolute(node: ast.ImportFrom, package: str) -> str:
    """The module a `from` import reads, a relative one resolved against `package`."""
    if not node.level:
        return node.module or ""
    parts = package.split(".")
    base = ".".join(parts[: len(parts) - node.level + 1])
    return f"{base}.{node.module}" if node.module else base


def named(node: ast.AST, bound: dict[str, str]) -> str | None:
    """The dotted name an expression reads off the module's imports, or `None`."""
    if isinstance(node, ast.Name):
        return bound.get(node.id)
    if isinstance(node, ast.Attribute):
        owner = named(node.value, bound)
        return None if owner is None else f"{owner}.{node.attr}"
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "getattr"
        and len(node.args) >= 2
        and isinstance(node.args[1], ast.Constant)
        and isinstance(node.args[1].value, str)
    ):
        owner = named(node.args[0], bound)
        return None if owner is None else f"{owner}.{node.args[1].value}"
    return None


def reads(tree: ast.Module, package: str) -> Iterator[tuple[str, ast.AST]]:
    """Every dotted name the module's code reads, with where; an import of a name is a read."""
    bound = bindings(tree, package)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = _absolute(node, package)
            for alias in node.names:
                yield (STREAM if alias.name == "*" else f"{base}.{alias.name}"), node
        elif isinstance(node, ast.Name | ast.Attribute | ast.Call):
            found = named(node, bound)
            if found is not None:
                yield found, node


def streams(tree: ast.Module, package: str) -> list[int]:
    """The lines on which the module names the runner's stream."""
    return [getattr(node, "lineno", 0) for found, node in reads(tree, package) if found == STREAM]


def unconfined_builds(tree: ast.Module, package: str) -> list[int]:
    """The lines on which the module reaches the panel builder other than by calling it with
    its window as the runner's research window of a hypothesis."""
    bound = bindings(tree, package)
    confined: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and named(node.func, bound) == BUILD:
            window = node.args[2] if len(node.args) > 2 else None
            window = next((k.value for k in node.keywords if k.arg == "window"), window)
            if (
                isinstance(window, ast.Call)
                and named(window.func, bound) == RESEARCH
                and not any(isinstance(arg, ast.Starred) for arg in node.args)
            ):
                confined.add(id(node.func))
    return [
        getattr(node, "lineno", 0)
        for found, node in reads(tree, package)
        if found == BUILD and not isinstance(node, ast.ImportFrom) and id(node) not in confined
    ]


def test_only_the_runner_and_certification_name_the_stream() -> None:
    scanned = list(modules())

    found = {
        inside: lines
        for inside, package, tree in scanned
        if inside not in STREAMERS and (lines := streams(tree, package))
    }

    assert len(scanned) > 200, "the scan read the package"
    assert found == {}


def test_only_certification_builds_a_panel_over_any_window_but_the_research_window() -> None:
    found = {
        inside: lines
        for inside, package, tree in modules()
        if inside != CERTIFIER and (lines := unconfined_builds(tree, package))
    }

    assert found == {}


PACKAGE_OF = "kanso.research"
"""The package of the module each spelling below is read as written in."""


@pytest.mark.parametrize(
    "source",
    [
        "from kanso.forecast.runner import stream\n",
        "from kanso.forecast.runner import stream as s\ns(1)\n",
        "from kanso.forecast import runner\nrunner.stream(1)\n",
        "from kanso.forecast import runner as r\nr.stream\n",
        "import kanso.forecast.runner\nkanso.forecast.runner.stream(1)\n",
        "import kanso.forecast.runner as r\nf = r.stream\n",
        "from kanso.forecast.runner import *\n",
        "from kanso.forecast import runner\ngetattr(runner, 'stream')(1)\n",
        "import kanso\nkanso.forecast.runner.stream\n",
        "def f():\n    from kanso.forecast import runner\n    return runner.stream\n",
    ],
)
def test_the_scan_reads_every_spelling_of_the_stream(source: str) -> None:
    assert streams(ast.parse(source), PACKAGE_OF)


def test_the_scan_reads_a_relative_import_of_the_stream_and_passes_the_card() -> None:
    relative = "from .runner import stream\n"
    upward = "from ..forecast.runner import stream\n"
    carded = "from kanso.forecast import runner\nrunner.card(request)\nrunner.research(hyp)\n"

    assert streams(ast.parse(relative), "kanso.forecast")
    assert streams(ast.parse(upward), PACKAGE_OF)
    assert streams(ast.parse("from . import runner\nrunner.stream\n"), "kanso.forecast")
    assert not streams(ast.parse(carded), PACKAGE_OF)
    assert not streams(ast.parse("stream = 1\nstream\nself.stream\n"), PACKAGE_OF)


@pytest.mark.parametrize(
    "source",
    [
        "from kanso.forecast import panel, runner\n"
        "panel.build(c, s, runner.research(hyp), resolution=r, warmup=w)\n",
        "from kanso.forecast import panel\nfrom kanso.forecast.runner import research\n"
        "panel.build(c, s, window=research(hyp), resolution=r, warmup=w)\n",
        "from kanso.forecast.panel import build\nimport kanso.forecast.runner as r\n"
        "build(c, s, r.research(hyp))\n",
    ],
)
def test_the_scan_passes_a_panel_built_over_the_research_window(source: str) -> None:
    assert unconfined_builds(ast.parse(source), PACKAGE_OF) == []


@pytest.mark.parametrize(
    "source",
    [
        "from kanso.forecast import panel\npanel.build(c, s, (start, end))\n",
        "from kanso.forecast import panel\npanel.build(c, s, window=hyp.windows.certification)\n",
        "from kanso.forecast.panel import build as b\nb(c, s, other(hyp))\n",
        "from kanso.forecast import panel\nf = panel.build\n",
        "from kanso.forecast import panel, runner\npanel.build(*a, runner.research(h))\n",
        "from kanso.forecast import panel\npanel.build(c, s)\n",
        "from kanso.forecast import panel\ngetattr(panel, 'build')(c, s, w)\n",
        "import kanso.forecast.panel\nkanso.forecast.panel.build(c, s, w)\n",
    ],
)
def test_the_scan_refuses_a_panel_built_over_any_other_window(source: str) -> None:
    assert unconfined_builds(ast.parse(source), PACKAGE_OF)
