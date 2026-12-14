"""kanso places no order: the engine runs only as a backtest, over a window the catalog holds.

No module of the package imports the engine's live layer (`nautilus_trader.live`) or the kernel
a trading node is built on (`nautilus_trader.system`), names a trading node, a live client or
the factory that builds one, or derives a class from a data or an execution client. A broker's
package declares venues and nothing that trades (`tests/nautilus/adapters/test_isolation.py`);
this scan holds the rest of the package to the same, and reads the source rather than a list of
modules, so a module added later is scanned without anyone remembering to add it.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import kanso

LIVE_MODULES = ("nautilus_trader.live", "nautilus_trader.system")
"""The engine's live layer and the kernel a trading node runs on."""

TRADING_NAMES = frozenset(
    {
        "TradingNode",
        "TradingNodeConfig",
        "NautilusKernel",
        "NautilusKernelConfig",
        "LiveDataClient",
        "LiveMarketDataClient",
        "LiveExecutionClient",
        "LiveDataClientFactory",
        "LiveExecClientFactory",
        "LiveDataEngine",
        "LiveExecutionEngine",
        "LiveRiskEngine",
    }
)
"""What a module that ran a node, streamed a live feed or sent an order would have to name."""

CLIENT_BASES = ("DataClient", "ExecutionClient", "ExecClient")
"""The suffixes of the engine's client classes, which a class that placed orders derives from."""


def _live(module: str) -> bool:
    return any(module == live or module.startswith(f"{live}.") for live in LIVE_MODULES)


def _named(node: ast.expr) -> str:
    """The last name a base class is spelt by: `ExecutionClient` of `a.b.ExecutionClient`."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Subscript):
        return _named(node.value)
    return ""


def trading(source: str) -> list[str]:
    """Every import, name and class of the source that would place an order, as `line: what`."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [f"{node.lineno}: {a.name}" for a in node.names if _live(a.name)]
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if _live(node.module):
                found.append(f"{node.lineno}: {node.module}")
            found += [f"{node.lineno}: {a.name}" for a in node.names if a.name in TRADING_NAMES]
        elif isinstance(node, ast.Name) and node.id in TRADING_NAMES:
            found.append(f"{node.lineno}: {node.id}")
        elif isinstance(node, ast.Attribute) and node.attr in TRADING_NAMES:
            found.append(f"{node.lineno}: {node.attr}")
        elif isinstance(node, ast.ClassDef):
            bases = [_named(base) for base in node.bases]
            found += [
                f"{node.lineno}: class {node.name}({base})"
                for base in bases
                if base.endswith(CLIENT_BASES)
            ]
    return found


@pytest.mark.parametrize(
    "line",
    [
        "import nautilus_trader.live.node",
        "from nautilus_trader.live.node import TradingNode",
        "from nautilus_trader.live import config",
        "from nautilus_trader.system.kernel import NautilusKernel",
        "node = TradingNode(config)",
        "built = live.TradingNodeConfig()",
        "class Feed(LiveMarketDataClient): pass",
        "class Broker(execution.client.ExecutionClient): pass",
        "class Sender(BacktestExecClient): pass",
        "class Typed(DataClient[int]): pass",
    ],
)
def test_the_scan_finds_whatever_would_place_an_order(line: str) -> None:
    """The scan is not vacuous: each way a module could run a node or reach a venue is found."""
    assert trading(line)


@pytest.mark.parametrize(
    "line",
    [
        "from nautilus_trader.backtest.engine import BacktestEngine",
        "from nautilus_trader.adapters.okx.constants import OKX_VENUE",
        "from nautilus_trader.livestock import herd",
        "class Strategy(KansoStrategy): pass",
        "class Client(Base): pass",
        "client = node.client",
    ],
)
def test_the_scan_passes_a_backtest(line: str) -> None:
    assert not trading(line)


def test_no_module_of_the_package_places_an_order() -> None:
    """Every module under `kanso`, its broker packages and its templates included, is read."""
    package = Path(kanso.__file__).parent
    modules = sorted(package.rglob("*.py"))
    assert {"backtest.py", "strategy.py", "facts.py"} <= {path.name for path in modules}
    assert any("adapters" in path.parts for path in modules)
    found = [
        f"{path.relative_to(package)}:{hit}"
        for path in modules
        for hit in trading(path.read_text(encoding="utf-8"))
    ]
    assert not found
