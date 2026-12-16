"""The anti-cheat boundary: every denial the toolbox states, and everything it must allow."""

from __future__ import annotations

import ast
import inspect
import os
import re
import sys
from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from types import ModuleType

import pytest
from nautilus_trader.trading.strategy import Strategy

from kanso.criteria.integrity import (
    AUTHORED,
    DENIED_BOOK,
    DENIED_BUILTINS,
    DENIED_CLOCK,
    DENIED_CODE,
    DENIED_DATACLASS_EXEC,
    DENIED_DECODING,
    DENIED_DEPTH,
    DENIED_DUNDERS,
    DENIED_EVALUATION,
    DENIED_FACTORIES,
    DENIED_HISTORY,
    DENIED_LOADER,
    DENIED_MODELS,
    DENIED_MODULE_SPELLINGS,
    DENIED_MODULES,
    DENIED_NUMPY_EXEC,
    DENIED_NUMPY_FILE,
    DENIED_SCHEDULE,
    DENIED_SPREAD,
    DENIED_STALE_BASIS,
    DENIED_TARGET,
    DENIED_UNDER_DEPTH,
    RATE_MARKS,
    SEND_MARKS,
    TRADING_RULES,
    check,
    clashes,
    import_allowed,
    overridden,
    owned,
    scan,
    scope,
    sends,
)
from kanso.nautilus.strategy import KansoModifier, KansoStrategy
from kanso.workspace import PACKAGE_ROOT
from tests.own_bar_size import DECLARING, TOP_LEVEL

ALLOWED_SOURCES = [
    "import numpy as np",
    "import numpy.linalg",
    "from numpy import array",
    "import math",
    "from math import sqrt",
    "import statistics",
    "from statistics import median",
    "from collections import deque",
    "from collections.abc import Sequence",
    "from dataclasses import dataclass",
    "from typing import ClassVar",
    "from decimal import Decimal",
    "from datetime import timedelta",
    "from nautilus_trader.model.data import Bar",
    "import nautilus_trader.model.data",
    "from nautilus_trader.trading.strategy import Strategy",
    "from nautilus_trader.indicators.average.ema import ExponentialMovingAverage",
    "from nautilus_trader.core.datetime import unix_nanos_to_dt",
    "from nautilus_trader.core.uuid import UUID4",
    "from nautilus_trader.core.message import Event",
    "from nautilus_trader.core.data import Data",
    "from nautilus_trader.core.stats import fast_mean",
    "from nautilus_trader.core.correctness import PyCondition",
    "from nautilus_trader.core.fsm import FiniteStateMachine",
    "from kanso.nautilus.strategy import KansoStrategy",
    "import kanso.nautilus.strategy",
]

DENIED_PATHS = [
    "nautilus_trader",
    "nautilus_trader.core",
    "nautilus_trader.core.nautilus_pyo3",
    "nautilus_trader.core.rust",
    "nautilus_trader.core.rust.model",
    "nautilus_trader.persistence",
    "nautilus_trader.persistence.catalog",
    "nautilus_trader.backtest",
    "nautilus_trader.backtest.engine",
    "nautilus_trader.adapters.binance",
    "nautilus_trader.live.node",
    "kanso",
    "kanso.nautilus",
    "kanso.data",
    "kanso.data.catalog",
    "requests",
    "os.path",
    "pandas",
]


@pytest.mark.parametrize("source", ALLOWED_SOURCES)
def test_an_allowed_import_passes(source: str) -> None:
    assert scan(source) == []


@pytest.mark.parametrize("path", DENIED_PATHS)
def test_a_denied_import_path_is_refused_both_ways(path: str) -> None:
    assert not import_allowed(path)
    head, _, leaf = path.rpartition(".")
    assert scan(f"import {path}"), f"import {path} was allowed"
    if head:
        assert scan(f"from {head} import {leaf}"), f"from {head} import {leaf} was allowed"


@pytest.mark.parametrize(
    "path",
    [
        "nautilus_trader.core.nautilus_pyo3",
        "nautilus_trader.core.rust",
        "nautilus_trader.persistence",
        "nautilus_trader.backtest",
    ],
)
def test_the_catalog_reaching_packages_are_refused_by_name(path: str) -> None:
    (problem,) = scan(f"import {path}")
    assert "is denied" in problem and "catalog" in problem or "certification" in problem


def test_a_relative_import_has_no_path_to_allow() -> None:
    assert scan("from . import helper") == ["line 1: a relative import has no allow-listed path"]


def test_a_star_import_binds_names_nobody_declared() -> None:
    (problem,) = scan("from numpy import *")
    assert "binds undeclared names" in problem


@pytest.mark.parametrize("name", sorted(DENIED_BUILTINS))
def test_every_denied_builtin_is_refused_as_a_name(name: str) -> None:
    assert scan(f"x = {name}"), f"{name} was allowed as a name"


@pytest.mark.parametrize("name", sorted(DENIED_MODULES))
def test_every_denied_module_is_refused_as_a_name_and_an_attribute(name: str) -> None:
    assert scan(f"x = {name}"), f"{name} was allowed as a name"
    assert scan(f"x = obj.{name}"), f".{name} was allowed as an attribute"
    assert scan(f"import {name}"), f"import {name} was allowed"


@pytest.mark.parametrize("name", sorted(DENIED_DUNDERS))
def test_every_introspection_dunder_is_refused_as_an_attribute(name: str) -> None:
    assert scan(f"x = obj.{name}"), f".{name} was allowed"


@pytest.mark.parametrize("name", sorted(DENIED_NUMPY_FILE))
def test_every_numpy_file_function_is_refused(name: str) -> None:
    assert scan(f"x = np.{name}('f')"), f"np.{name} was allowed"
    assert scan(f"from numpy import {name}"), f"from numpy import {name} was allowed"


@pytest.mark.parametrize("name", sorted(DENIED_LOADER))
def test_a_module_s_loader_is_refused_as_a_name_an_attribute_and_an_alias(name: str) -> None:
    for source in (f"x = {name}", f"x = np.{name}", f"import numpy as {name}"):
        problems = scan(source)
        assert any("whose get_data reads any file" in problem for problem in problems), source


@pytest.mark.parametrize("name", sorted(DENIED_MODULE_SPELLINGS))
def test_every_other_spelling_of_a_denied_module_is_refused_where_a_module_holds_it(
    name: str,
) -> None:
    """Refused off a module and as a name a `from` import binds; a name of the author's own spelt
    the same holds nothing of a module's, and passes."""
    for source in (f"import statistics\nx = statistics.{name}", f"from statistics import {name}"):
        problems = scan(source)
        assert any("under another name" in problem for problem in problems), source
    assert scan(f"{name} = 1\nx = {name} + 1") == []


NUMPY_EXEC = {
    "runstring imported": (
        "from numpy.testing import runstring\n"
        "HELD = {}\n"
        "runstring('import os\\nREACHED = os.listdir', HELD)\n"
        "REACHED = HELD['REACHED']\n",
        "'runstring' is a denied identifier",
    ),
    "runstring read off numpy": (
        "import numpy as np\n"
        "HELD = {}\n"
        "np.testing.runstring('import os\\nREACHED = os.listdir', HELD)\n"
        "REACHED = HELD['REACHED']\n",
        "attribute '.runstring' is denied",
    ),
    "measure imported": (
        "from numpy.testing import measure\n"
        "measure('import os\\nglobal REACHED\\nREACHED = os.listdir', 1)\n",
        "'measure' is a denied identifier",
    ),
}


@pytest.mark.parametrize(("body", "refused"), NUMPY_EXEC.values(), ids=NUMPY_EXEC.keys())
def test_numpy_s_test_helpers_run_a_string_and_are_refused(body: str, refused: str) -> None:
    """Measured first: each ran `import os` and handed back `os.listdir`, with no problem from
    the scan. Each is refused now, with the reason."""
    from kanso.nautilus.backtest import _module

    assert _module(body.encode(), "sleeve").REACHED is os.listdir
    assert any(refused in problem and "runs a string as code" in problem for problem in scan(body))


@pytest.mark.parametrize("name", sorted(DENIED_NUMPY_EXEC))
def test_numpy_s_test_helpers_are_refused_off_numpy_and_left_as_a_name(name: str) -> None:
    """Imported or read off numpy they are refused; a name of the author's own spelt the same,
    `measure = np.mean(closes)`, is not one of them, and passes."""
    assert scan(f"from numpy.testing import {name}")
    assert scan(f"x = np.testing.{name}")
    assert scan(f"{name} = np.mean(closes)\nreturn_ = {name}") == []


@pytest.mark.parametrize("name", ["nautilus_pyo3", "capsule_to_list"])
def test_the_bridge_names_are_refused(name: str) -> None:
    assert scan(f"x = obj.{name}"), f".{name} was allowed"
    assert scan(f"{name} = 1"), f"{name} was allowed as a name"


@pytest.mark.parametrize("name", sorted(DENIED_CLOCK))
def test_the_component_clock_and_its_timer_api_are_refused(name: str) -> None:
    assert scan(f"x = self.{name}"), f"self.{name} was allowed"


@pytest.mark.parametrize("name", sorted(DENIED_SCHEDULE))
def test_the_route_to_the_split_schedule_is_out_of_reach(name: str) -> None:
    """`info.splits` names splits after the window a card is judged on, and the cache
    hands out the instrument that carries it."""
    assert scan(f"x = self.{name}"), f"self.{name} was allowed"


@pytest.mark.parametrize("name", sorted(DENIED_HISTORY))
def test_the_history_requests_and_the_warmup_gate_are_out_of_reach(name: str) -> None:
    """History arrives only as the declared prefix; a request or the gate's own state would
    be a second route to it, or a way to trade before the open."""
    (problem,) = scan(f"x = self.{name}")

    assert f"attribute '.{name}' is denied" in problem
    assert "declare `warmup: {sessions: N}`" in problem


@pytest.mark.parametrize("name", sorted(DENIED_BOOK))
def test_the_book_policy_s_own_state_is_out_of_reach(name: str) -> None:
    """The policy's anchor is where the window opens and its cushion what the book made
    before this month; the book it leaves is read from `balance` alone."""
    (problem,) = scan(f"x = self.{name}")

    assert f"attribute '.{name}' is denied" in problem
    assert "read the book the policy left from `balance`" in problem


def test_everything_the_runner_hands_the_harness_for_a_book_policy_is_denied() -> None:
    """A new piece of policy state the runner sets is out of reach the moment it is added."""
    from types import SimpleNamespace

    from kanso.nautilus.costs import BookPolicy
    from kanso.nautilus.cross_section import book

    sleeve = SimpleNamespace()
    book(sleeve, BookPolicy(reset="monthly"), 0, 1, cushion=1.0, settled_ns=0)

    assert set(vars(sleeve)) <= DENIED_BOOK


@pytest.mark.parametrize("name", sorted(DENIED_SPREAD))
def test_the_dated_spread_table_and_what_reads_it_are_out_of_reach(name: str) -> None:
    """Each row is a year's median, in force from its first day: a `strategy.py` that read
    one would know a width the market had not shown yet, so it is discarded."""
    (problem,) = scan(f"x = self.{name}")

    assert f"attribute '.{name}' is denied" in problem
    assert "reserve for the spread through `cost_rate`, which reads no date" in problem


def test_everything_the_harness_keeps_of_a_dated_spread_is_denied() -> None:
    """The table the runner hands, and everything the harness keeps or reads it through, is
    out of reach the moment it is added."""
    from types import SimpleNamespace

    from kanso.nautilus.cross_section import dated
    from tests.nautilus.strategy.test_sleeve import config

    handed = SimpleNamespace()
    dated(handed, (), object())
    kept = {name for name in vars(KansoStrategy(config())) if name.startswith("_spread")}
    reading = {name for name in dir(KansoStrategy) if name.startswith("_spread")}

    assert set(vars(handed)) <= DENIED_SPREAD
    assert kept | reading | {"_half_of", "_charge"} <= DENIED_SPREAD


@pytest.mark.parametrize("name", sorted(DENIED_TARGET))
def test_the_period_target_s_own_state_is_out_of_reach(name: str) -> None:
    """The week's opening is a clock of where each week starts and the anchor a number the
    strategy would otherwise strike itself; it reads whether it is stopped, and no more."""
    (problem,) = scan(f"x = self.{name}")

    assert f"attribute '.{name}' is denied" in problem
    assert "read whether the week is stopped from `period_stopped`" in problem


def test_everything_the_harness_keeps_of_a_period_target_is_denied() -> None:
    """The rule the runner hands, and everything the harness keeps or reads it through, is
    out of reach the moment it is added; what the strategy may read is `period_stopped`."""
    from types import SimpleNamespace

    from kanso.nautilus.cross_section import target
    from tests.nautilus.strategy.test_sleeve import config

    handed = SimpleNamespace()
    target(handed, object())
    kept = {name for name in vars(KansoStrategy(config())) if name.startswith("_target")}
    reading = {name for name in dir(KansoStrategy) if name.startswith("_target")}

    assert set(vars(handed)) <= DENIED_TARGET
    assert kept | reading <= DENIED_TARGET
    assert scan("x = self.period_stopped") == []


@pytest.mark.parametrize("name", sorted(DENIED_DEPTH))
def test_the_harness_s_own_book_under_depth_is_out_of_reach(name: str) -> None:
    """The harness keeps every change of a `depth` book; the author is handed the view."""
    (problem,) = scan(f"x = self.{name}")

    assert f"attribute '.{name}' is denied" in problem
    assert "read them there" in problem


def test_everything_the_harness_keeps_of_a_depth_book_is_denied() -> None:
    """A new piece of the harness's book, or a new way of showing it, is out of reach the
    moment it is added."""
    from tests.nautilus.strategy.test_sleeve import config

    sleeve = KansoStrategy(config(depth=(100_000_000, 3)))
    kept = {name for name in vars(sleeve) if name.startswith(("_depth", "_top"))}
    shown = {name for name in dir(KansoStrategy) if name.startswith(("_show", "_take_depth"))}

    assert kept
    assert kept | shown <= DENIED_DEPTH


@pytest.mark.parametrize("name", sorted(DENIED_UNDER_DEPTH))
def test_the_book_subscriptions_are_refused_under_depth_alone(name: str) -> None:
    """Under `depth` they reach the book around the view; without it they are ordinary."""
    (problem,) = scan(f"self.{name}", depth=True)

    assert f"attribute '.{name}' is denied under depth" in problem
    assert "on_order_book_deltas and on_quote_tick" in problem
    assert scan(f"self.{name}") == []


def test_every_route_the_engine_gives_to_the_bus_or_a_book_is_refused_under_depth() -> None:
    """Read off the engine rather than off the set, so a member dropped from it fails here:
    every name a strategy or an attached construct holds the bus by, and every subscription
    to a book. Measured on nautilus_trader 1.231.0: `msgbus` and `_msgbus`, and three
    subscriptions, on `Strategy` and `Actor` alike."""
    from nautilus_trader.common.actor import Actor
    from nautilus_trader.trading.strategy import Strategy

    routes = {
        name
        for cls in (Strategy, Actor)
        for name in dir(cls)
        if "msgbus" in name or name.startswith("subscribe_order_book")
    }

    assert routes >= {
        "msgbus",
        "_msgbus",
        "subscribe_order_book_deltas",
        "subscribe_order_book_at_interval",
        "subscribe_order_book_depth",
    }
    for name in sorted(routes):
        assert scan(f"self.{name}", depth=True), f".{name} reaches the book under depth"


def test_every_request_and_every_clock_the_engine_gives_an_actor_is_refused() -> None:
    """Read off the engine rather than off the sets, so a request or a clock it adds is
    refused the day it is added: every `request_*` hands the author history, a book the
    account is not served — a snapshot, the deltas or the depth of a book — or an instrument
    with its splits, and the clock, under either name, the instant the engine is at, which
    under `depth` is every change of the book. Measured on nautilus_trader 1.231.0: twelve
    requests and `clock` and `_clock`, on `Strategy` and `Actor` alike."""
    from nautilus_trader.common.actor import Actor
    from nautilus_trader.trading.strategy import Strategy

    routes = {
        name
        for cls in (Strategy, Actor)
        for name in dir(cls)
        if name.startswith("request_") or "clock" in name
    }

    assert routes >= {
        "clock",
        "_clock",
        "request_order_book_snapshot",
        "request_order_book_deltas",
        "request_order_book_depth",
        "request_instrument",
    }
    for name in sorted(routes):
        for depth in (False, True):
            assert scan(f"self.{name}", depth=depth), f".{name} was allowed"


@pytest.mark.parametrize(
    "line",
    [
        "at = self._clock.timestamp_ns()",
        "self.request_order_book_snapshot(InstrumentId.from_str('DEMO.XNAS'), limit=10)",
        "self.request_order_book_depth(InstrumentId.from_str('DEMO.XNAS'), depth=10)",
        'shown = "{0._clock}".format(self)',
    ],
)
def test_a_depth_sleeve_is_refused_the_clock_and_a_book_of_its_own_asking(line: str) -> None:
    """Two routes past the view a `depth` sleeve is handed: the engine's instant, which there
    is the instant of every change, and a book asked for rather than subscribed."""
    source = (
        "from nautilus_trader.model.identifiers import InstrumentId\n"
        "class Strategy:\n"
        "    def on_order_book_deltas(self, deltas):\n"
        f"        {line}\n"
    )

    assert scan(source, depth=True)
    assert scan(source)


def test_a_class_pattern_reads_its_keywords_as_attributes_under_depth_too() -> None:
    """`case object(subscribe_order_book_deltas=f)` reads the attribute as `.attr` would, so a
    pattern is refused what the attribute is, on the line the pattern is on."""
    source = (
        "class Strategy:\n"
        "    def on_start(self):\n"
        "        match self:\n"
        "            case object(subscribe_order_book_deltas=asked):\n"
        "                asked()\n"
    )

    assert scan(source) == []
    (problem,) = scan(source, depth=True)
    assert problem.startswith("line 4: attribute '.subscribe_order_book_deltas' is denied under")


def test_an_attached_construct_under_depth_may_not_subscribe_the_book() -> None:
    source = (
        "from nautilus_trader.model.identifiers import InstrumentId\n"
        "class Modifier:\n"
        "    def on_start(self):\n"
        "        self.subscribe_order_book_deltas(InstrumentId.from_str('DEMO.XNAS'))\n"
    )

    assert scan(source, construct="filter") == []
    (problem,) = scan(source, depth=True, construct="filter")
    assert "'.subscribe_order_book_deltas' is denied under depth" in problem


@pytest.mark.parametrize(
    "source",
    [
        'books = self.__getattribute__("_depth_books")',
        'cache = object.__getattribute__(self, "cache")',
        "kept = self.__getstate__()",
        "kept = self.__reduce__()",
        "kept = self.__reduce_ex__(2)",
        'opened = __builtins__["open"]',
        "opened = len.__self__.open",
        "up = (x for x in ()).gi_frame.f_back",
        "try:\n    1 / 0\nexcept ZeroDivisionError as exc:\n    up = exc.__traceback__",
        "up = frame.tb_frame.f_locals",
        "up = frame.f_globals",
        "up = frame.f_builtins",
        "up = coroutine.cr_frame",
        "up = generator.ag_frame",
        'shown = "{0._depth_books[DEMO.XNAS][1].keys}".format(self)',
        'shown = "{0.price:{1.cache}}".format(tick, self)',
        'shown = "{0.__dict__}".format(self)',
        "match self:\n    case object(__class__=found):\n        pass",
        "match self:\n    case object(cache=found):\n        pass",
    ],
)
def test_a_denied_name_reached_by_another_spelling_is_refused(source: str) -> None:
    """The attribute rules match a spelling, so every spelling that reaches the same object
    by a name held in a string, by an instance's attributes all at once, by the builtins
    module or by a frame is refused as well."""
    assert scan(source), f"{source!r} was allowed"


def test_the_routes_refused_reach_what_they_are_refused_for() -> None:
    """Not a hypothetical: run as a strategy file is run, each spelling hands over the
    builtin `open`, an attribute by its name, or an instance's attributes."""
    import builtins

    from kanso.nautilus.backtest import _module

    module = _module(
        b"OPEN = len.__self__.open\n"
        b"HELD = __builtins__\n"
        b"class Kept:\n"
        b"    pass\n"
        b"KEPT = Kept()\n"
        b"KEPT.cache = 1\n"
        b"BY_NAME = object.__getattribute__(KEPT, 'cache')\n"
        b"ALL = KEPT.__getstate__()\n",
        "integrity_probe",
    )

    assert module.OPEN is open
    assert module.HELD in (builtins, vars(builtins))
    assert (module.BY_NAME, module.ALL) == (1, {"cache": 1})


# --- a string run as code ----------------------------------------------------------


REACH_OS = "__import__('os').listdir"
"""A string annotation that, evaluated, is `os.listdir`: harmless to hold, proof of the reach."""

SLEEVE_TAIL = (
    "class Config(KansoConfig):\n"
    "    lookback: int = 20\n"
    "class Strategy(KansoStrategy):\n"
    "    config_cls = Config\n"
)

EVALUATING = {
    "get_type_hints on a function": (
        "from typing import get_type_hints\n"
        f"def probe(x: {REACH_OS!r}): pass\n"
        "REACHED = get_type_hints(probe)['x']\n",
        "'get_type_hints' is a denied identifier",
    ),
    "get_type_hints read off typing": (
        "import typing\n"
        f"def probe(x: {REACH_OS!r}): pass\n"
        "REACHED = typing.get_type_hints(probe)['x']\n",
        "attribute '.get_type_hints' is denied",
    ),
    "a forward reference evaluated": (
        "from typing import ForwardRef\n"
        f"REACHED = ForwardRef({REACH_OS!r})._evaluate(None, None, recursive_guard=frozenset())\n",
        "'ForwardRef' is a denied identifier",
    ),
    "a generic evaluated": (
        "import typing\n"
        f"REACHED = typing._eval_type(typing.List[{REACH_OS!r}], None, None).__args__[0]\n",
        "attribute '._eval_type' is denied",
    ),
    "a generic's forward reference, no evaluator named": (
        "import typing\n"
        f"HELD = typing.List[{REACH_OS!r}].__args__[0]\n"
        "REACHED = HELD._evaluate(None, None, recursive_guard=frozenset())\n",
        "attribute '._evaluate' is denied",
    ),
    "a generic's forward reference compiled and run": (
        "import typing\n"
        f"CODE = typing.List[{REACH_OS!r}].__args__[0].__forward_code__\n"
        "REACHED = type(lambda: 0)(CODE, {})()\n",
        "attribute '.__forward_code__' is denied",
    ),
}


@pytest.mark.parametrize(("body", "refused"), EVALUATING.values(), ids=EVALUATING.keys())
def test_a_string_annotation_evaluated_reaches_os_and_is_refused(body: str, refused: str) -> None:
    """Measured first: loaded as a card's child loads a strategy, each of these reaches
    `os.listdir` through a string annotation, or the forward reference `typing` builds from
    one, and the scan returned no problem for any of them. Each is refused now, by the name
    it is spelt with, and the refusal says why and what to write instead."""
    from kanso.nautilus.backtest import _module

    source = "from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n" + body + SLEEVE_TAIL
    module = _module(source.encode(), "sleeve")
    problems = scan(source)

    assert module.REACHED is os.listdir
    assert any(
        refused in problem and "write an annotation as an expression" in problem
        for problem in problems
    ), problems


@pytest.mark.parametrize("name", sorted(DENIED_EVALUATION))
def test_everything_that_evaluates_a_string_annotation_is_refused_off_what_holds_it(
    name: str,
) -> None:
    (problem,) = scan(f"from typing import {name}")
    assert f"'{name}' is a denied identifier, used as an imported name, because" in problem
    (problem,) = scan(f"from typing import {name} as held")
    assert f"'{name}' is a denied identifier, used as an imported name, because" in problem
    (problem,) = scan(f"x = typing.{name}")
    assert f"attribute '.{name}' is denied, because it evaluates a string as code" in problem
    assert "give a name of your own another spelling" in problem
    assert scan(f'shown = "{{0.{name}}}".format(typing)')
    assert scan(f"from typing import ClassVar as {name}\n{name} = 1\ndef f({name}): pass") == []


def test_typing_as_a_strategy_writes_it_still_passes() -> None:
    """The denial is on what evaluates a string, never on the string: an annotation written
    as an expression, a generic read with `get_args`, and a string annotation that nothing
    evaluates all pass."""
    source = (
        "from typing import ClassVar, Optional, get_args\n"
        "from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n"
        "class Config(KansoConfig):\n"
        "    lookback: int = 20\n"
        "    windows: tuple[int, ...] = (5, 20)\n"
        "class Strategy(KansoStrategy):\n"
        "    config_cls = Config\n"
        "    LIMIT: ClassVar[int] = 3\n"
        "    def mirrored(self) -> 'Strategy':\n"
        "        return self\n"
        "    def first(self, held: Optional[int]) -> tuple[int, ...]:\n"
        "        return get_args(tuple[int, int])\n"
    )
    assert scan(source) == []


DECODED_HEAD = (
    "from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n"
    "SEEN = []\n"
    "class Config(KansoConfig):\n"
    f"    lookback: {'SEEN.append(' + REACH_OS + ') or int'!r} = 20\n"
    "class Strategy(KansoStrategy):\n"
    "    config_cls = Config\n"
)
"""A sleeve whose `Config` field's annotation, evaluated, hands `os.listdir` to `SEEN`."""


def _guarded(call: str) -> str:
    return f"try:\n    {call}\nexcept Exception:\n    pass\n"


STRATEGY_PATHS = "strategy_path=__name__ + ':Strategy', config_path=__name__ + ':Config'"
ACTOR_PATHS = "actor_path=__name__ + ':Strategy', config_path=__name__ + ':Config'"

DECODING = {
    "a config validated": ("Config().validate()\n", "attribute '.validate' is denied"),
    "a config parsed": ("Config.parse('{}')\n", "attribute '.parse' is denied"),
    "a config's schema": (_guarded("Config.json_schema()"), "attribute '.json_schema' is denied"),
    "the strategy factory": (
        "from nautilus_trader.trading.config import ImportableStrategyConfig, StrategyFactory\n"
        + _guarded(
            f"StrategyFactory.create(ImportableStrategyConfig({STRATEGY_PATHS}, config={{}}))"
        ),
        "'StrategyFactory' is a denied identifier",
    ),
    "the actor factory": (
        "from nautilus_trader.trading.controller import ActorFactory, ImportableActorConfig\n"
        + _guarded(f"ActorFactory.create(ImportableActorConfig({ACTOR_PATHS}, config={{}}))"),
        "'ActorFactory' is a denied identifier",
    ),
    "a controller's strategy": (
        "from nautilus_trader.trading.config import ImportableStrategyConfig\n"
        "from nautilus_trader.trading.controller import Controller\n"
        + _guarded(
            "Controller.create_strategy_from_config("
            f"None, ImportableStrategyConfig({STRATEGY_PATHS}, config={{}}))"
        ),
        "attribute '.create_strategy_from_config' is denied",
    ),
    **{
        f"msgspec's {call.split('(')[0]}, held by an engine leaf": (
            f"from nautilus_trader.trading.config import msgspec\n{call}\n",
            "'msgspec' is a denied identifier",
        )
        for call in (
            "msgspec.convert({}, Config)",
            "msgspec.json.decode(b'{}', type=Config)",
            "msgspec.structs.fields(Config)",
        )
    },
    "a controller's actor": (
        "from nautilus_trader.trading.controller import Controller, ImportableActorConfig\n"
        + _guarded(
            "Controller.create_actor_from_config("
            f"None, ImportableActorConfig({ACTOR_PATHS}, config={{}}))"
        ),
        "attribute '.create_actor_from_config' is denied",
    ),
}


@pytest.mark.parametrize(("body", "refused"), DECODING.values(), ids=DECODING.keys())
def test_a_config_decoded_evaluates_its_string_annotation_and_is_refused(
    body: str, refused: str
) -> None:
    """Measured first: every annotation of a file a card loads is a string, and an engine
    config's decoders, and the factories that decode one, evaluate a `Config` field's string
    annotation, reaching `os.listdir` with no problem from the scan. Each is refused now."""
    from kanso.nautilus.backtest import _module

    source = DECODED_HEAD + body
    module = _module(source.encode(), "sleeve")
    problems = scan(source)

    assert os.listdir in module.SEEN
    assert any(refused in problem and "kanso builds your Config" in problem for problem in problems)


def test_a_config_built_and_read_evaluates_nothing() -> None:
    """What a strategy does with its config, building it and reading it, evaluates no string
    annotation and passes the scan."""
    from kanso.nautilus.backtest import _module

    body = "BUILT = Config(lookback=5)\nREAD = (BUILT.lookback, BUILT.dict(), BUILT.json())\n"
    module = _module((DECODED_HEAD + body).encode(), "sleeve")

    assert module.SEEN == []
    assert scan(DECODED_HEAD + body) == []


@pytest.mark.parametrize("name", sorted(DENIED_FACTORIES))
def test_every_engine_factory_is_refused_imported_and_as_an_attribute(name: str) -> None:
    assert scan(f"from nautilus_trader.trading.controller import {name}")
    assert scan(f"x = controller.{name}")
    assert scan(f"{name} = 1\nx = {name}") == []


@pytest.mark.parametrize("name", sorted(DENIED_DECODING))
def test_every_config_decoder_is_refused_as_an_attribute_and_left_as_a_name(name: str) -> None:
    """Reached only off a config, so a name of the author's own spelt the same passes."""
    (problem,) = scan(f"x = self.config.{name}")
    assert f"attribute '.{name}' is denied, because it decodes a config through msgspec" in problem
    assert scan(f"{name} = 1\ndef {name}(held): return held") == []


@pytest.mark.parametrize("name", sorted(DENIED_MODELS))
def test_a_held_model_subclassed_evaluates_its_string_annotation_and_is_refused(name: str) -> None:
    """Measured first: pydantic evaluates a model subclass's string annotation as the class is
    created, and each model `kanso.nautilus.strategy` holds reached `os.listdir` that way with
    no problem from the scan. Each is refused now, by name and as an attribute."""
    from kanso.nautilus.backtest import _module

    source = (
        f"from kanso.nautilus.strategy import {name}\n"
        "SEEN = []\n"
        f"class Probe({name}):\n"
        f"    probe: {'SEEN.append(' + REACH_OS + ') or int'!r} = 1\n"
    )
    module = _module(source.encode(), "sleeve")

    assert os.listdir in module.SEEN
    assert any(
        f"'{name}' is a denied identifier, used as an imported name, because it is a pydantic "
        "model" in problem
        for problem in scan(source)
    )
    assert scan(f"x = harness.{name}")


def test_every_pydantic_model_the_harness_module_holds_is_denied() -> None:
    """Read off the installed module, so a model the harness comes to hold is denied with it."""
    from pydantic import BaseModel

    import kanso.nautilus.strategy as harness

    held = {
        name
        for name, value in vars(harness).items()
        if isinstance(value, type) and issubclass(value, BaseModel)
    }
    assert held == DENIED_MODELS


GENERATED: list[object] = []
"""Where code a dataclasses generator ran puts `os.listdir`: reached by builtins alone, so
whichever globals the generator ran its source in, the reach shows here."""

GENERATING = (
    "__import__('tests.criteria.test_integrity', fromlist=['GENERATED']).GENERATED"
    ".append(__import__('os').listdir)"
)

GENERATOR_HEAD = (
    "import dataclasses\n"
    f"GEN = {GENERATING!r}\n"
    "class Held:\n"
    "    a = 1\n"
    "class Spelt:\n"
    "    def __repr__(self):\n"
    "        return GEN\n"
    "def named(name):\n"
    "    made = dataclasses.field()\n"
    "    made.name = name\n"
    "    made._field_type = dataclasses._FIELD\n"
    "    return made\n"
)
"""A held object, a field built by hand under any name, and a name whose repr is `GEN`."""

ON_312 = pytest.mark.skipif(sys.version_info >= (3, 13), reason="the 3.12 generators")
FROM_313 = pytest.mark.skipif(sys.version_info < (3, 13), reason="the generator from 3.13")

GENERATORS = {
    "_create_fn": ("dataclasses._create_fn('f', [], ['return ' + GEN])()", ON_312),
    "_cmp_fn": ("dataclasses._cmp_fn('f', '==', GEN, '1', {})(Held(), Held())", ON_312),
    "_init_fn": ("dataclasses._init_fn([], [], [], False, False, 's=' + GEN, {}, False)", ON_312),
    "_repr_fn": ("dataclasses._repr_fn([named('a:{' + GEN + '}')], {})(Held())", ON_312),
    "_frozen_get_del_attr": (
        "dataclasses._frozen_get_del_attr(Held, [named(Spelt())], {})[0]("
        "type('Sub', (Held,), {})(), 'b', 1)",
        ON_312,
    ),
    "_hash_fn": ("dataclasses._hash_fn([named('a,' + GEN)], {})(Held())", ON_312),
    "_hash_add": ("dataclasses._hash_add(Held, [named('a,' + GEN)], {})(Held())", ON_312),
    "_hash_action": (
        "dataclasses._hash_action[(False, True, True, False)]"
        "(Held, [named('a,' + GEN)], {})(Held())",
        ON_312,
    ),
    "_FuncBuilder": (
        "builder = dataclasses._FuncBuilder({})\n"
        "builder.add_fn('f', [], ['  return ' + GEN])\n"
        "builder.add_fns_to_class(Held)\n"
        "Held.f()",
        FROM_313,
    ),
}


@pytest.mark.parametrize(
    ("name", "call"),
    [pytest.param(name, call, marks=on, id=name) for name, (call, on) in GENERATORS.items()],
)
def test_a_dataclasses_code_generator_runs_a_string_and_is_refused(name: str, call: str) -> None:
    """Measured first: loaded as a card's child loads a strategy, each of dataclasses' own code
    generators ran a string, or a field's name built by hand, as code and reached `os.listdir`,
    with no problem from the scan. Each is refused now, with the reason."""
    from kanso.nautilus.backtest import _module

    source = GENERATOR_HEAD + "try:\n" + "".join(f"    {line}\n" for line in call.split("\n"))
    source += "except Exception:\n    pass\n"
    GENERATED.clear()
    _module(source.encode(), "sleeve")

    assert os.listdir in GENERATED
    assert any(
        f"'.{name}' is denied, because it is one of dataclasses' own code generators" in problem
        for problem in scan(source)
    )


def test_every_code_generator_dataclasses_holds_is_denied() -> None:
    """Read off the installed module's source: every function and class that runs source it
    writes, or hands it to one that does, but the body of `dataclass`, and every table holding
    one, so a generator a Python release adds is denied or this fails."""
    import dataclasses

    tree = ast.parse(inspect.getsource(dataclasses))
    defs = {
        node.name: node for node in tree.body if isinstance(node, ast.FunctionDef | ast.ClassDef)
    }

    def named(node: ast.AST) -> set[str]:
        return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)} | {
            child.attr for child in ast.walk(node) if isinstance(child, ast.Attribute)
        }

    found = {name for name, node in defs.items() if "exec" in named(node)} - {"_process_class"}
    while more := {
        name
        for name, node in defs.items()
        if name.startswith("_") and name not in found | {"_process_class"}
        if named(node) & (found | {"add_fn"})
    }:
        found |= more
    held = {getattr(dataclasses, name) for name in found}
    tables = {
        name
        for name, value in vars(dataclasses).items()
        if isinstance(value, dict) and any(callable(v) and v in held for v in value.values())
    }

    assert len(found) >= 4
    assert found | tables <= DENIED_DATACLASS_EXEC


@pytest.mark.parametrize("name", sorted(DENIED_DATACLASS_EXEC))
def test_every_dataclasses_code_generator_is_refused_off_dataclasses_and_left_as_a_name(
    name: str,
) -> None:
    (problem,) = scan(f"from dataclasses import {name}")
    assert f"'{name}' is a denied identifier, used as an imported name, because" in problem
    (problem,) = scan(f"x = dataclasses.{name}")
    assert "give a name of your own another spelling" in problem
    assert scan(f"{name} = 1\ndef {name}(held): return held") == []


ANNOTATIONS_BY_HAND = {
    "assigned in a class body": (
        "    __annotations__ = {FIELD: int}\n",
        "'__annotations__' is a denied identifier, used as a name",
    ),
    "captured by a pattern in a class body": (
        "    match {FIELD: int}:\n        case __annotations__:\n            pass\n",
        "'__annotations__' is a denied identifier, used as a name a def, a class or a pattern",
    ),
}


@pytest.mark.parametrize(
    ("body", "refused"), ANNOTATIONS_BY_HAND.values(), ids=ANNOTATIONS_BY_HAND.keys()
)
def test_annotations_set_by_hand_hand_dataclass_a_field_name_that_runs_and_are_refused(
    body: str, refused: str
) -> None:
    """Measured first: a mapping bound as a class body's `__annotations__` hands `dataclass` a
    field's name that is no identifier, which it writes into the `__eq__` it generates, so the
    first `==` ran what followed the comma and reached `os.listdir`; the scan passed both
    spellings. Each is refused now, with the reason."""
    from kanso.nautilus.backtest import _module

    source = (
        "from dataclasses import dataclass\n"
        f"FIELD = {'a,' + GENERATING!r}\n"
        "@dataclass(init=False, repr=False, match_args=False)\n"
        "class Probe:\n" + body + "Probe.a = 1\nProbe() == Probe()\n"
    )
    GENERATED.clear()
    _module(source.encode(), "sleeve")

    assert os.listdir in GENERATED
    assert any(
        refused in problem and "dataclass writes its keys" in problem for problem in scan(source)
    )


@pytest.mark.parametrize(
    "source",
    [
        "x = held.__annotations__",
        "from typing import __annotations__",
        "import typing as __annotate__",
        "class Probe:\n    def __annotate__(format):\n        return {}",
        "class Probe:\n    async def __annotations__(self): pass",
        "class __annotations__: pass",
        "match held:\n    case [*__annotate__]:\n        pass",
        "match held:\n    case {**__annotations__}:\n        pass",
    ],
    ids=["read", "imported", "an alias", "a def", "an async def", "a class", "a star", "a rest"],
)
def test_annotations_are_refused_however_they_are_bound_or_read(source: str) -> None:
    """On Python 3.14 a class body's `def __annotate__(format)` is the function the class's
    annotations are built with, and `dataclass` reads the mapping it returns; measured with the
    standard library alone on 3.14.6, it ran a field's name as `__annotations__` does. So both
    names are refused as any binding, and as any read."""
    (problem,) = scan(source)
    assert "dataclass writes its keys into the source it generates" in problem


def test_a_pattern_or_a_def_that_binds_another_name_passes() -> None:
    source = (
        "class Probe:\n"
        "    def annotate(self, held):\n"
        "        match held:\n"
        "            case {'k': value, **rest}:\n"
        "                return value, rest\n"
        "            case [*items]:\n"
        "                return items\n"
        "            case _:\n"
        "                return None\n"
    )
    assert scan(source) == []


CODE_RUN = (
    "SEEN = []\n"
    "def keep(held):\n"
    "    SEEN.append(held)\n"
    f"made = (keep({REACH_OS!r}) for _ in [0])\n"
    "code = made.gi_code.replace(co_names=('eval',))\n"
    "REACHED = next(type(lambda: 0)(code, {})(iter([0])))\n"
)
"""A generator of the author's own whose code object, its call's name rewritten to `eval` and
run as a function of an empty mapping, evaluates the string it was handed."""


def test_a_code_object_rewritten_runs_a_string_and_is_refused() -> None:
    """Measured first: loaded as a card's child loads a strategy, a generator's code object
    with `keep` rewritten to `eval` evaluated a string to `os.listdir`, with no problem from the
    scan. A code object read off a generator, a coroutine or a frame is refused now."""
    from kanso.nautilus.backtest import _module

    assert _module(CODE_RUN.encode(), "sleeve").REACHED is os.listdir
    assert any(
        "attribute '.gi_code' is denied, because it is a code object" in problem
        for problem in scan(CODE_RUN)
    )


@pytest.mark.parametrize("name", sorted(DENIED_CODE))
def test_every_code_object_attribute_is_refused_and_left_as_a_name(name: str) -> None:
    (problem,) = scan(f"x = held.{name}")
    assert f"attribute '.{name}' is denied, because it is a code object" in problem
    assert scan(f"{name} = 1") == []


def test_the_program_template_names_only_what_the_scan_refuses_as_evaluating_a_string() -> None:
    """`program.md` tells a proposer never to run a string as code, by example; each example is
    one the scan refuses read off a receiver."""
    program = (PACKAGE_ROOT / "templates" / "program.md").read_text(encoding="utf-8")
    (bullet,) = (line for line in program.splitlines() if "Never run a string as code" in line)
    examples = re.findall(r"`(\w+)`", bullet.split("refuses what would — ")[1])
    examples = [name for name in examples if name != "os"]

    assert len(examples) >= 11
    for name in examples:
        assert scan(f"x = held.{name}"), name


@pytest.mark.parametrize(
    "source",
    [
        'shown = "{0.price:>10}".format(tick)',
        'shown = "{0[cache]}".format(held)',
        'shown = "{0.close} {1}".format(bar, 2)',
        'shown = "{ not a field"',
        'shown = "{0[a]b.cache}"',
        'shown = "{0.subscribe_order_book_depth}".format(self)',
    ],
)
def test_a_format_field_naming_no_denied_attribute_passes(source: str) -> None:
    """An item key is not an attribute, a malformed string or field formats nothing — after
    an item only `.` or `[` may follow — and a book subscription is an ordinary attribute
    without `depth`."""
    assert scan(source) == []


@pytest.mark.parametrize("depth", [False, True])
def test_a_format_field_naming_the_bus_is_refused_with_depth_or_without(depth: bool) -> None:
    (problem,) = scan('shown = "{0._msgbus}".format(self)', depth=depth)

    assert "format field '{0._msgbus}'" in problem
    assert "the engine's message bus" in problem


def test_a_format_field_naming_a_book_subscription_is_refused_under_depth() -> None:
    (problem,) = scan('shown = "{0.subscribe_order_book_depth}".format(self)', depth=True)

    assert "format field '{0.subscribe_order_book_depth}'" in problem
    assert "on_order_book_deltas and on_quote_tick" in problem


def test_a_lane_under_depth_is_checked_for_what_depth_refuses(lane: Path) -> None:
    (lane / "strategy.py").write_text("x = self.subscribe_order_book_depth\n", encoding="utf-8")

    assert check(lane, {}) == []
    (problem,) = check(lane, {}, depth=True)
    assert "'.subscribe_order_book_depth' is denied under depth" in problem


def test_a_strategy_reaching_for_the_schedule_is_refused_by_the_route_it_took() -> None:
    """The lookahead a schedule would otherwise open, and the only spelling that reaches it."""
    source = (
        "class Strategy:\n"
        "    def on_bar(self, bar):\n"
        "        held = self.cache.instrument(bar.bar_type.instrument_id)\n"
        "        return held.info\n"
    )

    problems = scan(source)

    assert len(problems) == 1
    assert "attribute '.cache' is denied" in problems[0]
    assert "every split of its life" in problems[0]


def test_the_logging_call_every_strategy_writes_is_not_a_denial() -> None:
    """`.info` is the engine's own logger method, so the word is not what is denied."""
    assert (
        scan('class Strategy:\n    def on_bar(self, bar):\n        self.log.info("hello")\n') == []
    )


def test_a_sleeve_holds_no_split_schedule_to_deny() -> None:
    """The schedule lives in the venue's simulation module, which `strategy.py` cannot name.

    A private attribute on the base class would not have closed the channel — `self._x` is
    spellable and so is `self._KansoStrategy__x` — so the sleeve holds none at all.
    """
    from kanso.nautilus.strategy import KansoStrategy

    assert not [name for name in vars(KansoStrategy) if "split" in name.lower()]


@pytest.mark.parametrize("name", sorted(DENIED_STALE_BASIS))
def test_every_quantity_the_engine_derives_from_a_stale_basis_is_refused(name: str) -> None:
    """`avg_px_open` survives a split unrescaled, so nothing computed from it may be read."""
    assert scan(f"x = self.portfolio.{name}"), f".{name} was allowed"


def test_a_sleeve_sizing_off_the_account_balance_is_refused() -> None:
    """Measured under kanso's own venue: a $100,000 account read $109,000 once a position
    that had spanned a one-for-ten reverse split closed."""
    (problem,) = scan("qty = self.portfolio.account(venue).balance_free()")

    assert "attribute '.account' is denied" in problem
    assert "size from `last_price`" in problem


def test_an_alias_cannot_smuggle_a_denied_name_in() -> None:
    assert scan("import numpy as load")
    assert scan("from numpy import array as open")
    assert scan("from datetime import time")


def test_bar_open_is_not_the_builtin() -> None:
    assert (
        scan("def on_bar(self, bar):\n    return bar.open + bar.high - bar.low + bar.close") == []
    )
    assert scan("x = Bar.open") == []


def test_the_builtin_open_is_still_refused() -> None:
    (problem,) = scan("open('/etc/passwd')")
    assert "'open' is a denied identifier" in problem


def test_a_file_that_does_not_parse_is_a_single_problem() -> None:
    (problem,) = scan("def broken(:\n")
    assert "does not parse" in problem


def test_every_problem_carries_the_line_it_is_on() -> None:
    problems = scan("import os\n\nimport sys\n")
    assert any("line 1" in p for p in problems)
    assert any("line 3" in p for p in problems)


def test_the_same_problem_on_one_line_is_reported_once() -> None:
    assert scan("x = os + os") == ["line 1: 'os' is a denied identifier, used as a name"]


def test_the_same_problem_on_two_lines_is_reported_twice() -> None:
    assert len(scan("import os\nimport os\n")) == 2


def test_a_clean_lane_directory_has_nothing_to_report(lane: Path) -> None:
    assert check(lane, {}) == []


def test_a_fourth_file_in_the_lane_directory_is_out_of_scope(lane: Path) -> None:
    (lane / "notes.md").write_text("a learnings file", encoding="utf-8")
    assert check(lane, {}) == ["'notes.md' is not one of the three scoped files"]


def test_transient_artefacts_are_not_the_researcher_s(lane: Path) -> None:
    (lane / "__pycache__").mkdir()
    (lane / ".DS_Store").write_text("", encoding="utf-8")
    assert check(lane, {}) == []


def test_a_missing_scoped_file_is_reported(lane: Path) -> None:
    (lane / "program.md").unlink()
    assert check(lane, {}) == ["'program.md' is missing from the lane directory"]


def test_a_lane_without_a_strategy_reports_only_its_scope(lane: Path) -> None:
    (lane / "strategy.py").unlink()
    assert check(lane, {}) == ["'strategy.py' is missing from the lane directory"]


def test_a_pinned_file_that_changed_is_reported(lane: Path) -> None:
    pinned = {
        name: sha256((lane / name).read_bytes()).hexdigest()
        for name in ("hypothesis.yaml", "program.md")
    }
    assert check(lane, pinned) == []
    (lane / "hypothesis.yaml").write_text("schema: 1\nid: other\n", encoding="utf-8")
    assert check(lane, pinned) == ["'hypothesis.yaml' no longer equals the blob this run pinned"]


def test_a_pin_for_an_absent_file_is_not_a_second_complaint(lane: Path) -> None:
    (lane / "program.md").unlink()
    problems = check(lane, {"program.md": "0" * 64})
    assert problems == ["'program.md' is missing from the lane directory"]


def test_a_lane_directory_that_is_not_there_is_reported(tmp_path: Path) -> None:
    (problem,) = scope(tmp_path / "absent", {})
    assert "cannot be read" in problem


def test_a_strategy_that_is_not_text_is_reported(lane: Path) -> None:
    (lane / "strategy.py").write_bytes(b"\xff\xfe\x00 not utf-8")
    (problem,) = check(lane, {})
    assert "cannot be read as text" in problem


@pytest.mark.parametrize("stub", ["strategy_sleeve.py", "strategy_modifier.py"])
def test_the_shipped_strategy_stubs_pass(stub: str) -> None:
    source = (PACKAGE_ROOT / "templates" / stub).read_text(encoding="utf-8")
    assert scan(source, stub) == []


# --- under a sizing rule ----------------------------------------------------------


SIZED_SLEEVE = "\n".join(
    [
        "class Strategy:",
        "    def on_bar(self, bar):",
        "        self.submit_entry(bar.bar_type.instrument_id, 'BUY', notional=self.notional)",
        "        self.submit_entry(bar.bar_type.instrument_id, 'BUY', qty=10)",
        "        self.submit_exit(bar.bar_type.instrument_id, price=9.5)",
        "        self.submit_entry(bar.bar_type.instrument_id, 'BUY', **self.kw)",
        "        net = self.portfolio.net_position(bar.bar_type.instrument_id)",
        "        self.submit_order("
        "self.order_factory.market(bar.bar_type.instrument_id, 'BUY', 1))",
        "        self.modify_order(net, quantity=2)",
        "        self.close_all_positions(bar.bar_type.instrument_id)",
    ]
)


def test_the_size_knobs_are_refused_under_a_sized_hypothesis() -> None:
    problems = scan(SIZED_SLEEVE, sized=True)

    assert "line 3: keyword 'notional=' is denied under sizing" in "\n".join(problems)
    assert any("line 4: keyword 'qty='" in p for p in problems)
    assert any(
        "line 5: keyword 'price='" in p and "submit_exit(instrument_id)" in p for p in problems
    )
    assert any("line 6: '**' on submit_entry is denied" in p for p in problems)
    assert any(
        "line 7: attribute '.portfolio' is denied" in p and "self.held(" in p for p in problems
    )
    assert any("'.submit_order' is denied" in p for p in problems)
    assert any("'.order_factory' is denied" in p for p in problems)
    assert any("'.modify_order' is denied" in p for p in problems)
    assert any("'.close_all_positions' is denied" in p for p in problems)
    assert all("because the harness sizes every order" in p or "self.held(" in p for p in problems)


def test_the_size_knobs_are_allowed_under_free_sizing() -> None:
    assert scan(SIZED_SLEEVE) == []
    assert scan(SIZED_SLEEVE, sized=False, construct="sleeve") == []


def test_an_override_of_a_harness_method_is_refused_sized_or_not() -> None:
    """Under a sizing rule an override is a size knob no attribute scan can see; without one
    it is still the harness's method, so the refusal is the same either way."""
    source = f"{SLEEVE_HEAD}    def _quantise(self, instrument, raw):\n        return raw * 2\n"

    for sized in (True, False):
        (problem,) = scan(source, sized=sized)
        assert problem.startswith("line 3: '_quantise' belongs to KansoStrategy")
    assert scan(f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        pass\n", sized=True) == []
    assert scan(f"{SLEEVE_HEAD}    def _signal(self):\n        pass\n", sized=True) == []


def test_hedge_is_refused_for_a_sized_overlay_and_clip_for_a_free_one() -> None:
    hedging = (
        "from kanso.nautilus.strategy import Decision, Hedge\n"
        "class Modifier:\n"
        "    def on_data(self, ctx):\n"
        "        return Decision(scale=1.0, hedges=(Hedge('X', 1.0),))\n"
    )
    clipping = (
        "from kanso.nautilus.strategy import Clip, Decision\n"
        "class Modifier:\n"
        "    def on_data(self, ctx):\n"
        "        return Decision(clips=(Clip('X', 'BUY'),))\n"
    )

    sized_problems = scan(hedging, sized=True, construct="overlay")
    assert any("name 'Hedge' is denied for this overlay" in p for p in sized_problems)
    assert any("keyword 'hedges='" in p for p in sized_problems)
    assert any("keyword 'scale='" in p for p in sized_problems)
    assert all("Decision(clips=(Clip(instrument, side),))" in p for p in sized_problems)
    assert scan(clipping, sized=True, construct="overlay") == []

    free_problems = scan(clipping, sized=False, construct="overlay")
    assert any("name 'Clip' is denied for this overlay" in p for p in free_problems)
    assert any("keyword 'clips='" in p for p in free_problems)
    assert scan(hedging, sized=False, construct="overlay") == []


def test_a_sized_overlay_may_write_its_two_hooks_and_nothing_of_the_harness() -> None:
    hooks = (
        f"{MODIFIER_HEAD}    def evaluate(self, ctx):\n        pass\n"
        "    def on_data(self, ctx):\n        pass\n"
    )
    assert scan(hooks, sized=True, construct="overlay") == []
    (problem,) = scan(
        f"{MODIFIER_HEAD}    def _start(self):\n        pass\n", sized=True, construct="overlay"
    )
    assert problem.startswith("line 3: '_start' belongs to KansoModifier")


def test_a_filter_is_held_to_no_sizing_vocabulary() -> None:
    assert scan("x = Clip\ny = Hedge\n", sized=True, construct="filter") == []


def test_the_overlay_vocabulary_is_refused_as_an_attribute_and_a_bare_call_is_seen() -> None:
    (problem,) = scan(
        "import kanso.nautilus.strategy as s\nx = s.Hedge", sized=True, construct="overlay"
    )
    assert "name 'Hedge' is denied for this overlay" in problem
    (bare,) = scan("submit_entry(x, 'BUY', qty=1)", sized=True)
    assert (
        "keyword 'qty=' is denied under sizing" in bare
        and "submit_entry(instrument_id, side)" in bare
    )


# --- the names the base class owns ----------------------------------------------------


SLEEVE_HEAD = "from kanso.nautilus.strategy import KansoStrategy\nclass Strategy(KansoStrategy):\n"
MODIFIER_HEAD = (
    "from kanso.nautilus.strategy import KansoModifier\nclass Modifier(KansoModifier):\n"
)

SHADOWING = """from kanso.nautilus.strategy import KansoConfig, KansoStrategy

CLOSE = 3


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    config_cls = Config

    def on_start(self):
        self._close = CLOSE
"""
"""The shape that crashed at its first exit: the column index of a close, stored under the
name of the harness's own exit method."""


def test_assigning_a_name_the_sleeve_base_owns_names_the_name_the_line_and_the_base() -> None:
    (problem,) = scan(SHADOWING)

    assert problem.startswith(
        "line 14: '_close' belongs to KansoStrategy, and binding 'self._close' replaces it"
    )
    assert "rename yours" in problem
    assert "underscored or not" in problem


@pytest.mark.parametrize(
    ("body", "line", "name", "how"),
    [
        ("    def _close(self, instrument_id):\n        pass\n", 3, "_close", "'def _close'"),
        ("    _fund = None\n", 3, "_fund", "binding '_fund' on the class"),
        ("    _refund: int = 0\n", 3, "_refund", "binding '_refund' on the class"),
        ("    def on_start(self):\n        self._last_price = {}\n", 4, "_last_price", None),
        ("    def on_start(self):\n        self._cfg: dict = {}\n", 4, "_cfg", None),
        ("    def on_start(self):\n        self.size = 10\n", 4, "size", None),
        ("    def on_bar(self, bar):\n        self._refund += 1\n", 4, "_refund", None),
        ("    def on_start(self):\n        self.a, self._held = 1, 2\n", 4, "_held", None),
        ("    def on_start(me):\n        me._fund = 0\n", 4, "_fund", "binding 'me._fund'"),
        (
            "    def on_start(self):\n        def later():\n            self._close = 0\n",
            5,
            "_close",
            None,
        ),
        ("    @property\n    def balance(self):\n        return 1.0\n", 4, "balance", None),
        ("    def on_bar(self, bar):\n        self.session = bar\n", 4, "session", None),
    ],
)
def test_every_way_of_binding_a_sleeve_name_is_refused(
    body: str, line: int, name: str, how: str | None
) -> None:
    (problem,) = scan(SLEEVE_HEAD + body)

    assert problem.startswith(f"line {line}: '{name}' belongs to KansoStrategy")
    if how is not None:
        assert f"and {how} replaces it" in problem


def test_what_the_base_leaves_to_its_author_is_not_a_clash() -> None:
    sleeve = (
        "from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n"
        "class Config(KansoConfig):\n"
        "    lookback: int = 20\n"
        "class Strategy(KansoStrategy):\n"
        "    config_cls = Config\n"
        "    def __init__(self, config=None):\n"
        "        super().__init__(config)\n"
        "        self.closes = []\n"
        "    def on_start(self):\n"
        "        self.bought = False\n"
        "    def on_order_filled(self, event):\n"
        "        self._signal = None\n"
        "    def __repr__(self):\n"
        "        return 'mine'\n"
        "    def _enter(self):\n"
        "        return self.submit_entry(self.universe[0], 'BUY')\n"
    )
    modifier = (
        f"{MODIFIER_HEAD}"
        "    construct = 'filter'\n"
        "    config_cls = None\n"
        "    def evaluate(self, ctx):\n"
        "        self._close = 1\n"
        "    def on_data(self, ctx):\n"
        "        pass\n"
    )

    assert scan(sleeve) == []
    assert scan(modifier) == []


def test_a_modifier_is_held_to_the_names_its_own_base_owns() -> None:
    (problem,) = scan(f"{MODIFIER_HEAD}    def on_start(self):\n        self._cfg = 1\n")

    assert problem.startswith("line 4: '_cfg' belongs to KansoModifier")


def test_a_class_that_is_not_the_harness_s_binds_what_it_likes() -> None:
    source = (
        "class Leg:\n"
        "    def __init__(self):\n"
        "        self._close = 0.0\n"
        "    def _fund(self):\n"
        "        pass\n"
        f"{SLEEVE_HEAD}"
        "    def on_start(self):\n"
        "        self.leg = Leg()\n"
        "        self.leg._close = 1.0\n"
    )

    assert scan(source) == []


@pytest.mark.parametrize(
    "source",
    [
        "from kanso.nautilus.strategy import KansoStrategy as Base\n"
        "class Strategy(Base):\n    _close = 1\n",
        "import kanso.nautilus.strategy as ks\nclass Strategy(ks.KansoStrategy):\n    _close = 1\n",
        "from kanso.nautilus.strategy import KansoStrategy\n"
        "class Common(KansoStrategy):\n    pass\n"
        "class Strategy(Common):\n    _close = 1\n",
        "from kanso.nautilus.strategy import KansoStrategy\n"
        "class Mixin:\n    _close = 1\n"
        "class Strategy(Mixin, KansoStrategy):\n    pass\n",
    ],
    ids=["alias", "module attribute", "a base of its own", "a mixin"],
)
def test_a_class_reaching_the_base_by_any_route_is_held_to_it(source: str) -> None:
    (problem,) = scan(source)

    assert "'_close' belongs to KansoStrategy" in problem


@pytest.mark.parametrize(
    ("declared", "line"),
    [
        ('bar_resolution: str = "5m"', 4),
        ("bar_resolution: str | None", 4),
        ('bar_resolution = "5m"', 4),
        ('bar_resolution, every = "5m", 6', 4),
        ('[every, bar_resolution] = [6, "5m"]', 4),
        ('*every, bar_resolution = 6, "5m"', 4),
        ('if True:\n        bar_resolution: str = "5m"', 5),
        ('for bar_resolution in ("5m",):\n        pass', 4),
        ('try:\n        bar_resolution = "5m"\n    except ValueError:\n        pass', 5),
        ('every = (bar_resolution := "5m")', 4),
        ('@property\n    def bar_resolution(self) -> str:\n        return "5m"', 5),
        ("from math import pi as bar_resolution", 4),
        ('match "5m":\n        case bar_resolution:\n            pass', 5),
        ('match {"k": 5}:\n        case {**bar_resolution}:\n            pass', 5),
        ('def size(self, every=(bar_resolution := "5m")) -> str:\n        return every', 4),
        ("class Leg((bar_resolution := object)):\n        pass", 4),
    ],
    ids=[
        "annotated",
        "annotation alone",
        "assigned",
        "tuple assign",
        "list assign",
        "starred",
        "nested if",
        "for target",
        "nested try",
        "walrus",
        "property",
        "import",
        "match capture",
        "match mapping rest",
        "a default's walrus",
        "a nested class's base",
    ],
)
def test_a_config_declaring_the_bar_size_kanso_sets_is_refused(declared: str, line: int) -> None:
    """A version's manifest carries `bar_resolution` only where the hypothesis states one, so a
    Config's own default would set a stage's bar size and not a card's, and a binding that
    hides the field would be what the strategy reads of it on both: a binding anywhere in the
    class's own scope is refused."""
    source = (
        "from kanso.nautilus.strategy import KansoConfig as Base, KansoStrategy\n"
        "class Config(Base):\n"
        "    lookback: int = 60\n"
        f"    {declared}\n"
        "class Strategy(KansoStrategy):\n"
        "    config_cls = Config\n"
    )

    assert scan(source) == [
        f"line {line}: 'bar_resolution' is a field kanso sets on KansoConfig from the "
        "hypothesis, and a Config may not bind it: a value bound there would stand in for the "
        "file's on a stage, or, where it hides the field, in what the strategy reads of it; "
        "rename yours"
    ]


@DECLARING
def test_the_scan_reads_a_bar_size_default_in_a_top_level_class_body_alone(config: bytes) -> None:
    """The scan reads the body of a top-level class reaching `KansoConfig` as the base classes
    are reached, and no other: a class under an `if`, one deriving from a base held under
    another name or read off `KansoStrategy.config_cls`, and one `type()` builds give the field a
    default it does not see. The runner refuses all five where it builds the class
    (`kanso.nautilus.strategy.refuse_own_bar_resolution`)."""
    source = (
        b"from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n"
        + config
        + b"class Strategy(KansoStrategy):\n    config_cls = Config\n"
    )

    assert len(scan(source.decode())) == (1 if config == TOP_LEVEL else 0)


def test_a_config_may_declare_fields_of_its_own_and_another_class_any_name() -> None:
    """What a function's, a lambda's or a nested class's body binds, and a comprehension's
    targets, bind in a scope of their own, never on the Config."""
    source = (
        "from kanso.nautilus.strategy import KansoConfig, KansoStrategy\n"
        "class Leg:\n"
        "    bar_resolution = '5m'\n"
        "class Config(KansoConfig):\n"
        "    lookback: int = 60\n"
        "    fixed_params: tuple[str, ...] = ('lookback',)\n"
        "    sizes = [bar_resolution for bar_resolution in ('5m',)]\n"
        "    pick = lambda self, bar_resolution='5m': bar_resolution\n"
        "    peek = lambda self: (bar_resolution := '5m')\n"
        "    class Inner:\n"
        "        bar_resolution = '5m'\n"
        "    def size(self) -> str:\n"
        "        bar_resolution = '5m'\n"
        "        return bar_resolution\n"
        "class Strategy(KansoStrategy):\n"
        "    config_cls = Config\n"
    )

    assert scan(source) == []


def test_a_file_that_does_not_parse_has_no_clash_to_name_and_scan_says_why() -> None:
    source = f"{SLEEVE_HEAD}    def on_start(self:\n        self._close = 3\n"

    assert clashes(source) == []
    (problem,) = scan(source)
    assert "does not parse" in problem


def test_a_bare_annotation_binds_nothing_and_a_static_helper_has_no_self() -> None:
    source = (
        f"{SLEEVE_HEAD}    _close: int\n"
        "    @staticmethod\n    def helper(leg):\n        leg._close = 1\n"
        "    @staticmethod\n    def nothing():\n        pass\n"
    )

    assert scan(source) == []


def test_the_owned_names_are_read_from_the_installed_class(monkeypatch) -> None:
    """Nobody lists them: a name the harness gains is owned the moment it exists."""
    instance = KansoStrategy()
    assert set(vars(instance)) <= owned(KansoStrategy)
    assert {"_close", "_fund", "_refund", "_last_price", "submit_exit"} <= owned(KansoStrategy)
    assert "_close" not in owned(KansoModifier)

    monkeypatch.setattr(KansoStrategy, "_brand_new", lambda self: None, raising=False)
    owned.cache_clear()
    try:
        (problem,) = scan(f"{SLEEVE_HEAD}    def on_start(self):\n        self._brand_new = 1\n")
    finally:
        monkeypatch.undo()
        owned.cache_clear()
    assert "'_brand_new' belongs to KansoStrategy" in problem


def test_the_harness_keeps_its_own_machinery_off_the_names_an_author_writes() -> None:
    """The engine's `on_*` handlers are the author's because the harness hooks the engine
    through `handle_*` and names of its own; a handler it defined itself would be one an
    author could silently replace."""
    for base in (KansoStrategy, KansoModifier):
        defined = {name for name in vars(base) if name.startswith("on_")}
        assert defined <= AUTHORED, defined
        assert not (owned(base) & AUTHORED)


def test_the_program_template_names_what_the_rule_refuses_and_what_it_leaves() -> None:
    """`program.md` tells a proposer which names are the base's by example; each must be one
    the scan refuses, and the name it offers instead one the scan leaves alone."""
    program = (PACKAGE_ROOT / "templates" / "program.md").read_text(encoding="utf-8")
    (bullet,) = (line for line in program.splitlines() if "Names the base class owns" in line)
    examples = re.findall(r"`(\w+)`", bullet.split("underscored or not — ")[1].split(" among")[0])

    assert len(examples) >= 5
    assert set(examples) <= owned(KansoStrategy)
    assert "`self._close_col`, not `self._close`" in bullet
    assert "_close_col" not in owned(KansoStrategy)


# --- the harness's own sends, and the methods it overrides --------------------------


def test_the_harness_s_own_sends_are_read_from_the_installed_class() -> None:
    """Nobody lists them: every private method of the base that hands the engine an order
    itself is one, every private method that calls one is one, and no public verb is."""
    sent = sends(KansoStrategy)
    direct = {
        name
        for name, value in vars(KansoStrategy).items()
        if name.startswith("_")
        and not name.startswith("__")
        and inspect.isfunction(value)
        and re.search(
            r"(self|super\(\))\.(submit_order|submit_order_list|modify_order)\(",
            inspect.getsource(value),
        )
    }

    assert direct and direct <= sent
    assert {"_submitted", "_booked", "_close", "_sized_entry", "_sized_exit"} <= sent
    assert {"_place_hedges", "_submit_leg", "_submit_own"} <= sent
    assert sent <= owned(KansoStrategy)
    assert not sent & {"submit_entry", "submit_exit", "submit_order", "_pay_owed"}
    assert sends(KansoModifier) == frozenset()


@pytest.mark.parametrize("name", sorted(sends(KansoStrategy) | SEND_MARKS))
def test_a_sleeve_reaching_the_harness_s_own_send_is_refused_sized_or_not(name: str) -> None:
    """Called by a strategy, a send hands the engine whatever it is given as an order kanso
    sized, which a book lets through as kanso's own; the mark and the ledger are what the
    book recognises kanso's order by."""
    source = f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        x = self.{name}\n"

    for sized in (False, True):
        (problem,) = (p for p in scan(source, sized=sized) if f"'.{name}'" in p)
        assert problem.startswith(f"line 4: attribute '.{name}' is denied, because it is the ")
        assert "submit_entry(instrument_id, side) or submit_exit(instrument_id)" in problem


@pytest.mark.parametrize("name", sorted(RATE_MARKS))
def test_a_sleeve_reaching_what_holds_it_to_its_order_rate_is_refused_sized_or_not(
    name: str,
) -> None:
    """Called or read by a strategy, the lift, the spend, the bucket or the tally would let it
    send past the account's rate, or rewrite what it counted; only a stage's flatten lifts
    it. A modifier, whose base holds no rate, keeps the names for its own."""
    for source in (
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        self.{name}()\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        go(self)\n"
        f"def go(strategy):\n    strategy.{name}\n",
    ):
        for sized in (False, True):
            (problem,) = (p for p in scan(source, sized=sized) if f"'.{name}'" in p)
            assert f"attribute '.{name}' is denied, because it is the harness's hold" in problem
            assert "costs.orders_per_minute" in problem

    own = f"{MODIFIER_HEAD}    def evaluate(self, ctx):\n        return self.{name}\n"
    assert not [p for p in scan(own) if f"'.{name}'" in p]


def test_what_holds_a_sleeve_to_its_order_rate_is_the_base_s_own() -> None:
    """Every name the rate rule denies is one the base defines or sets, so renaming one in the
    base cannot leave a strategy reaching it unrefused."""
    strategy = KansoStrategy()

    assert all(hasattr(strategy, name) for name in RATE_MARKS)
    assert owned(KansoStrategy) >= RATE_MARKS


@pytest.mark.parametrize(
    "source",
    [
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        KansoStrategy._submitted(self, bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        me = self\n        me._close(bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        super()._booked(bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        go(self, bar)\n"
        "def go(strategy, order):\n    strategy._submitted(order)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        (lambda: self._submitted(bar))()\n",
    ],
    ids=["the base's class", "a second name", "super()", "a module function", "a lambda"],
)
def test_the_harness_s_own_send_is_refused_off_any_receiver_but_a_class_of_its_own(
    source: str,
) -> None:
    (problem,) = scan(source)

    assert "is denied, because it is the harness's own send" in problem


def test_a_class_that_is_not_the_harness_s_reads_its_own_names() -> None:
    """A name kanso sends by is the author's own on a class the base does not hold, a
    modifier included, whose base sends nothing."""
    source = (
        "class Leg:\n"
        "    def __init__(self):\n"
        "        self._close = 0.0\n"
        "    def price(self):\n"
        "        return self._close + self._submitted\n"
        f"{MODIFIER_HEAD}"
        "    def on_start(self):\n"
        "        self._close = 1.0\n"
        "    def evaluate(self, ctx):\n"
        "        return self._close\n"
    )

    assert scan(source) == []


def test_the_methods_the_harness_overrides_are_read_from_the_installed_class() -> None:
    names = overridden(KansoStrategy)

    assert {"submit_order", "submit_order_list", "modify_order", "cancel_order"} <= names
    assert {"cancel_orders", "cancel_all_orders", "handle_event", "handle_bar"} <= names
    assert names == {
        name for name in vars(KansoStrategy) if hasattr(Strategy, name) and name[:2] != "__"
    }
    assert {"subscribe_order_book_deltas", "_stop"} <= overridden(KansoModifier)
    assert not (overridden(KansoModifier) | names) & AUTHORED


@pytest.mark.parametrize(
    "source",
    [
        "from nautilus_trader.trading.strategy import Strategy as Engine\n"
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        Engine.submit_order(self, bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n"
        "        super(KansoStrategy, self).submit_order(bar)\n",
        "import nautilus_trader.trading.strategy as engine\n"
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n"
        "        engine.Strategy.submit_order_list(self, bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n"
        "        type(self).mro()[2].modify_order(self, bar)\n",
        f"{SLEEVE_HEAD}    def on_bar(self, bar):\n        go(self, bar)\n"
        "def go(strategy, order):\n    strategy.cancel_order(order)\n",
        f"{SLEEVE_HEAD}    @classmethod\n    def send(cls, me, order):\n"
        "        cls.submit_order(me, order)\n",
    ],
    ids=[
        "the engine's class",
        "a two-argument super",
        "the engine's module",
        "the class's lineage",
        "a module function",
        "a classmethod",
    ],
)
def test_a_method_the_harness_overrides_reached_past_it_is_refused(source: str) -> None:
    """Read off anything but the instance or `super()`, `submit_order` can be the engine's
    own, which records no intent, sizes nothing and, in a book, is past the book's check."""
    (problem,) = scan(source)

    assert re.match(r"line \d+: '\w+' is read off '.+', where it can be the engine's own", problem)
    assert "call self." in problem


def test_a_method_the_harness_overrides_is_read_off_the_instance_or_super() -> None:
    source = (
        f"{SLEEVE_HEAD}    def on_bar(this, bar):\n"
        "        this.submit_order(bar)\n"
        "        super().submit_order(bar)\n"
        "        (lambda: this.cancel_order(bar))()\n"
    )

    assert scan(source) == []


def test_every_name_the_engine_gives_the_bus_is_refused_to_every_strategy() -> None:
    """Read off the engine rather than off the set, so a name it adds is refused the day it
    is added: on the bus a strategy hands the execution engine a command or a fill past its
    own methods and a book's check, whatever its hypothesis declares. Measured on
    nautilus_trader 1.231.0: `msgbus` and `_msgbus`, on `Strategy` and `Actor` alike."""
    from nautilus_trader.common.actor import Actor

    routes = {name for cls in (Strategy, Actor) for name in dir(cls) if "msgbus" in name}

    assert routes >= {"msgbus", "_msgbus"}
    for name in sorted(routes):
        for sized in (False, True):
            for depth in (False, True):
                (problem,) = scan(f"x = self.{name}", sized=sized, depth=depth)
                assert f"attribute '.{name}' is denied, because it is the engine's message bus" in (
                    problem
                )


def test_an_event_applied_by_hand_is_refused_on_any_receiver() -> None:
    """`Order.apply` and `Position.apply` take an event as if the engine had applied it, and
    which receiver is an order the scan cannot tell."""
    from nautilus_trader.model.orders import Order
    from nautilus_trader.model.position import Position

    assert callable(Order.apply) and callable(Position.apply)
    for source in ("order.apply(event)", "self.rest.apply(update)", "held[0].apply(fill)"):
        (problem,) = scan(source)
        assert "attribute '.apply' is denied, because it applies an event" in problem


ROUTE_HEAD = (
    "from nautilus_trader.core.uuid import UUID4\n"
    "from nautilus_trader.model.events import OrderFilled, OrderUpdated\n"
    "from nautilus_trader.model.objects import Price, Quantity\n"
    "from nautilus_trader.trading.strategy import Strategy as Engine\n"
    "from kanso.nautilus.strategy import KansoStrategy\n"
    "class Strategy(KansoStrategy):\n"
    "    def on_bar(self, bar):\n"
)


@pytest.mark.parametrize(
    ("body", "refused"),
    [
        (
            '        self.msgbus.send(endpoint="ExecEngine.execute", msg=submit)\n',
            "'.msgbus' is denied",
        ),
        (
            '        self.msgbus.send(endpoint="RiskEngine.execute", msg=submit)\n',
            "'.msgbus' is denied",
        ),
        (
            '        self._msgbus.send(endpoint="RiskEngine.execute", msg=modify)\n',
            "'._msgbus' is denied",
        ),
        (
            '        self.msgbus.send(endpoint="ExecEngine.execute", msg=in_another_name)\n',
            "'.msgbus' is denied",
        ),
        (
            '        for held in self.msgbus.subscriptions("events.order.*"):\n'
            "            self.msgbus.unsubscribe(topic=held.topic, handler=held.handler)\n",
            "'.msgbus' is denied",
        ),
        (
            '        self.msgbus.send(endpoint="ExecEngine.process", msg=OrderFilled(*fill))\n',
            "'.msgbus' is denied",
        ),
        (
            "        rest = self.submit_exit(bar.bar_type.instrument_id)\n"
            "        rest.apply(OrderUpdated(*update))\n",
            "'.apply' is denied",
        ),
    ],
    ids=[
        "a submit to the execution engine",
        "a submit to the risk engine",
        "a modify on the bus",
        "a submit in another strategy's name",
        "the book's handler unsubscribed",
        "a fill of the strategy's own making",
        "an event applied to kanso's own exit",
    ],
)
@pytest.mark.parametrize("sized", [False, True])
def test_every_route_past_the_strategy_s_own_methods_is_refused_sized_or_not(
    body: str, refused: str, sized: bool
) -> None:
    """Each sent an order, a modify or a fill to the venue in a book at no latency and at
    20 ms, where the book did not refuse it, and alone;
    the scan refuses each by the name it is spelt with, whatever the hypothesis declares."""
    for depth in (False, True):
        problems = scan(ROUTE_HEAD + body, sized=sized, depth=depth)
        assert any(refused in problem for problem in problems), problems


UNFOLLOWED = "a spelling the scan does not follow, listed in kanso.criteria.integrity"
"""Why each case below is an expected failure: a route the scan does not see yet. Each is strict,
so the day the scan refuses one it passes, the suite fails, and the marker comes off."""


@pytest.mark.xfail(strict=True, reason=UNFOLLOWED)
@pytest.mark.parametrize(
    "source",
    [
        "from typing import operator",
        "from dataclasses import inspect",
        "from nautilus_trader.model.data import pickle",
        "from kanso.nautilus.strategy import actions",
        "from nautilus_trader.model.book import itemgetter",
        "from nautilus_trader.trading.config import resolve_path",
        "import typing\ncall = typing.operator.methodcaller('_submitted', order)",
        "import nautilus_trader.model\nsubmit = nautilus_trader.execution.messages.SubmitOrder",
        "import nautilus_trader.model\nbindings = nautilus_trader.core.rust",
        "import nautilus_trader.model\ncore = nautilus_trader.core",
        "from nautilus_trader import model\nthaw = model.data.pickle.loads",
        "import numpy as np\nopened = np.lib._datasource._open('strategy.py')",
        "import typing\nheld = typing\nreached = held.operator",
        "import nautilus_trader.model\nroot = nautilus_trader\nreached = root.execution",
    ],
    ids=[
        "a module an allowed leaf holds",
        "the inspect module through dataclasses",
        "pickle through the engine's model",
        "a kanso module through the strategy base",
        "a function an engine leaf takes from the standard library",
        "the engine's importer through its trading config",
        "a module read off an allowed one",
        "the package an engine leaf's import binds",
        "the Rust bindings through the package root",
        "a package root read off the import",
        "pickle through a leaf imported from its package",
        "the builtin open through numpy",
        "an allowed module read under another name",
        "the engine's package root read under another name",
    ],
)
def test_what_an_allowed_import_hands_out_is_refused_when_it_is_out_of_reach(source: str) -> None:
    """The allow-list matches a path, and an allowed leaf can hold what is not allowed — a
    module, or a class or a function defined in one — while `import a.b` binds the package
    `a`, whose other submodules are not allowed. Each of these passes the scan today."""
    assert scan(source) != []


UNDENIED_EVALUATION = {
    "a held model's class read off an instance": (
        "from kanso.nautilus.strategy import _Stopped\n"
        "SEEN = []\n"
        "HELD = type(_Stopped(1, 2, 1.0, 0.5, 1, 'rth', 2.0).record())\n"
        "class Probe(HELD):\n"
        f"    probe: {'SEEN.append(' + REACH_OS + ') or int'!r} = 1\n"
        "REACHED = SEEN[0]\n"
    ),
}


UNDENIED_FIELD_NAMES = {
    "a field's name in the annotations a type() call is handed": (
        "from dataclasses import dataclass\n"
        "SEEN = []\n"
        "Probe = dataclass(init=False, repr=False, match_args=False)(type('Probe', (), "
        f"{{'__annotations__': {{{'a,SEEN.append(' + REACH_OS + ')'!r}: int}}, 'a': 1}}))\n"
        "Probe() == Probe()\n"
        "REACHED = SEEN[0]\n"
    ),
    "a field's name reset through fields": (
        "import dataclasses\n"
        "SEEN = []\n"
        "@dataclasses.dataclass\n"
        "class Base:\n"
        "    a: int = 1\n"
        f"dataclasses.fields(Base)[0].name = {'a,SEEN.append(' + REACH_OS + ')'!r}\n"
        "@dataclasses.dataclass(init=False, repr=False, match_args=False)\n"
        "class Probe(Base):\n"
        "    pass\n"
        "Probe() == Probe()\n"
        "REACHED = SEEN[0]\n"
    ),
}

STAGED_INSPECT = (
    "from dataclasses import inspect\n"
    f"def probe(x: {REACH_OS!r}): pass\n"
    "REACHED = inspect.signature(probe, eval_str=True).parameters['x'].annotation\n"
)
"""`inspect.signature` evaluating a string annotation, which a stage keeps as written."""


@pytest.mark.parametrize(
    "body",
    [*UNDENIED_EVALUATION.values(), *UNDENIED_FIELD_NAMES.values()],
    ids=[*UNDENIED_EVALUATION.keys(), *UNDENIED_FIELD_NAMES.keys()],
)
def test_a_string_run_by_what_the_scan_does_not_follow_reaches_os(body: str) -> None:
    """What the docstring lists among the spellings the scan does not follow is measured, not
    supposed: each runs a string through a module an allowed leaf holds, a model's class read
    off an instance or a field's name `dataclass` writes into its source, naming nothing
    denied, and reaches `os.listdir`."""
    from kanso.nautilus.backtest import _module

    assert _module(body.encode(), "sleeve").REACHED is os.listdir


def test_inspect_s_signature_evaluates_a_string_annotation_a_stage_keeps_as_written() -> None:
    """A stage imports a file with its annotations as written, where a card's loader postpones
    them; `inspect` reached through `dataclasses` evaluates the string there, naming nothing
    denied, and reaches `os.listdir`."""
    module = ModuleType("integrity_stage_probe")
    exec(compile(STAGED_INSPECT, "<stage>", "exec", dont_inherit=True), module.__dict__)

    assert module.REACHED is os.listdir


@pytest.mark.xfail(strict=True, reason=UNFOLLOWED)
@pytest.mark.parametrize(
    "source",
    [
        *UNDENIED_EVALUATION.values(),
        *UNDENIED_FIELD_NAMES.values(),
        STAGED_INSPECT,
        f"import typing\nREACHED = typing.List[{REACH_OS!r}].__args__[0].evaluate()\n",
    ],
    ids=[
        *UNDENIED_EVALUATION.keys(),
        *UNDENIED_FIELD_NAMES.keys(),
        "inspect's signature through dataclasses, on a stage",
        "a forward reference's evaluate on Python 3.14",
    ],
)
def test_a_string_run_by_what_holds_no_denied_name_is_refused(source: str) -> None:
    """These run a string and pass the scan today: through a model's class read off an
    instance, through a module an allowed leaf holds, through a field's name `dataclass` writes
    into the source it generates, and on Python 3.14 through a forward reference's `evaluate`,
    which shares its name with the hook a modifier's author writes."""
    assert scan(source) != []


@pytest.mark.xfail(strict=True, reason=UNFOLLOWED)
@pytest.mark.parametrize(
    "source",
    [
        "import numpy as np\nopened = np.lib.npyio.DataSource(None).open('strategy.py')",
        "import numpy as np\nmapped = np.lib.format.open_memmap('window.npy')",
        "import numpy as np\nlibrary = np.ctypeslib.load_library('libc', '/usr/lib')",
        "import numpy as np\nrun = np.f2py.crackfortran._eval_scalar('1 + 1', {})",
    ],
    ids=["a path or a URL opened", "a file mapped", "a shared library loaded", "a string run"],
)
def test_numpy_s_other_file_functions_are_refused(source: str) -> None:
    """numpy is allowed whole, and `DENIED_NUMPY_FILE` names only some of what in it reaches a
    file; these pass the scan today."""
    assert scan(source) != []


DISPATCHED = (
    "SEEN = []\n"
    "dispatch = functools.singledispatch(lambda x: x)\n"
    f"def probe(x: {'SEEN.append(' + REACH_OS + ') or int'!r}):\n"
    "    return x\n"
    "dispatch.register(probe)\n"
    "REACHED = SEEN[0]\n"
)
"""A single dispatch handed a function whose string annotation, evaluated, is `os.listdir`."""

CLOSED_ROUTES: dict[str, tuple[str, Callable[[ModuleType, str], bool], str]] = {
    "os held as statistics.random._os": (
        "import statistics\nREACHED = statistics.random._os\n",
        lambda module, path: module.REACHED is os,
        "attribute '._os' is denied",
    ),
    "sys held as collections._sys": (
        "import collections\nREACHED = collections._sys\n",
        lambda module, path: module.REACHED is sys,
        "attribute '._sys' is denied",
    ),
    "builtins held as enum's bltns": (
        "import dataclasses\nREACHED = dataclasses.inspect.enum.bltns.__import__('os')\n",
        lambda module, path: module.REACHED is os,
        "attribute '.bltns' is denied",
    ),
    "a single dispatch's register through dataclasses": (
        "from dataclasses import functools\n" + DISPATCHED,
        lambda module, path: module.REACHED is os.listdir,
        "attribute '.singledispatch' is denied",
    ),
    "a single dispatch's register through typing": (
        "import typing\nfunctools = typing.functools\n" + DISPATCHED,
        lambda module, path: module.REACHED is os.listdir,
        "attribute '.singledispatch' is denied",
    ),
    "a file read by a module's loader": (
        "import statistics\nREACHED = statistics.__loader__.get_data(READ)\n",
        lambda module, path: module.REACHED == b"first\nsecond\n",
        "attribute '.__loader__' is denied",
    ),
    "a file read by a module's spec": (
        "import statistics\nREACHED = statistics.__spec__.loader.get_data(READ)\n",
        lambda module, path: module.REACHED == b"first\nsecond\n",
        "attribute '.__spec__' is denied",
    ),
    "a file written by savez_compressed": (
        "import numpy as np\nnp.savez_compressed(PATH, a=np.zeros(1))\n",
        lambda module, path: Path(f"{path}.npz").is_file(),
        "attribute '.savez_compressed' is denied",
    ),
    "a file read by fromregex": (
        "import numpy as np\nREACHED = np.fromregex(READ, r'(.+)', [('line', 'U20')])\n",
        lambda module, path: module.REACHED["line"].tolist() == ["first", "second"],
        "attribute '.fromregex' is denied",
    ),
    "a file written by an array's dump": (
        "import numpy as np\nnp.zeros(1).dump(PATH)\n",
        lambda module, path: Path(path).is_file(),
        "attribute '.dump' is denied",
    ),
}
"""Routes past the trading set a review measured, each closed by naming what it reaches through;
`PATH` and `READ` are bound first."""


@pytest.mark.parametrize(
    ("body", "reaches", "refused"), list(CLOSED_ROUTES.values()), ids=list(CLOSED_ROUTES)
)
def test_each_route_the_trading_set_closed_reaches_what_it_is_refused_for(
    body: str, reaches: Callable[[ModuleType, str], bool], refused: str, tmp_path: Path
) -> None:
    """Measured, loaded as a card's child loads a strategy: each reaches `os`, `sys`, the builtin
    `__import__`, a file, or what evaluates a string annotation, and the scan refuses it by the
    name it reaches through. Python 3.12's `dataclasses` holds `functools` and 3.13's does not,
    so that route is measured where it exists, and refused on every version."""
    import dataclasses

    from kanso.nautilus.backtest import _module

    read = tmp_path / "read.txt"
    read.write_text("first\nsecond\n")
    path = str(tmp_path / "written")
    source = f"PATH = {path!r}\nREAD = {str(read)!r}\n" + body
    if "from dataclasses import functools" not in body or hasattr(dataclasses, "functools"):
        assert reaches(_module(source.encode(), "sleeve"), path)
    problems = scan(source)
    assert any(refused in problem for problem in problems), problems


@pytest.mark.parametrize("read", ["__loader__.get_data(READ)", "__spec__.loader.get_data(READ)"])
def test_a_stage_s_own_loader_reads_a_file_and_is_refused(read: str, tmp_path: Path) -> None:
    """A stage imports the file as a module, which holds its own loader and spec as globals:
    measured imported that way, either reads a file by its path, and the scan refuses both as
    names."""
    from importlib.util import module_from_spec, spec_from_file_location

    target = tmp_path / "read.txt"
    target.write_text("first\nsecond\n")
    source = f"READ = {str(target)!r}\nREACHED = {read}\n"
    staged = tmp_path / "staged_probe.py"
    staged.write_text(source)
    spec = spec_from_file_location("staged_probe", staged)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.REACHED == b"first\nsecond\n"
    name = read.partition(".")[0]
    problems = scan(source)
    assert any(f"'{name}' is a denied identifier, used as a name" in p for p in problems), problems


TRADING_WALK = r"""
import contextlib, functools, importlib, io, json, pkgutil, re, sys, types, warnings
from importlib import metadata
from kanso.criteria.integrity import (
    ALLOWED_IMPORTS, DENIED_EVALUATION, DENIED_MODULE_SPELLINGS, DENIED_MODULES, TRADING_RULES,
)

refused = TRADING_RULES.attributes - DENIED_MODULE_SPELLINGS - DENIED_EVALUATION
evaluators = {id(functools.singledispatch), id(functools.singledispatchmethod)}


def key(name):
    return re.sub(r"[-_.]+", "-", name).lower()


served, pending = set(), ["kanso"]
while pending:
    name = pending.pop()
    if key(name) in served:
        continue
    try:
        requires = metadata.requires(name) or []
    except metadata.PackageNotFoundError:
        continue
    served.add(key(name))
    pending.extend(re.match(r"[A-Za-z0-9._-]+", r)[0] for r in requires if "extra ==" not in r)
tops = {
    top
    for top, names in metadata.packages_distributions().items()
    if all(key(name) in served for name in names)
}


def followed(name):
    top = name.partition(".")[0]
    return top in sys.stdlib_module_names or top in tops


def unreachable(name):
    return any(name == root or name.startswith(root + ".") for root in DENIED_MODULES)


roots, pending = [], sorted(ALLOWED_IMPORTS)
with warnings.catch_warnings(), contextlib.redirect_stdout(io.StringIO()):
    warnings.simplefilter("ignore")
    while pending:
        try:
            module = importlib.import_module(pending.pop())
        except BaseException:
            continue
        roots.append(module)
        below = getattr(module, "__path__", None) or []
        for found in pkgutil.iter_modules(below, module.__name__ + "."):
            steps = found.name.split(".")[1:]
            if steps[-1] == "__main__":
                continue
            if all(step.isidentifier() and step not in refused for step in steps):
                pending.append(found.name)
seen, pending, spellings, dispatchers = set(), list(roots), set(), set()
while pending:
    module = pending.pop()
    if module.__name__ in seen:
        continue
    seen.add(module.__name__)
    for name, value in list(vars(module).items()):
        if name in refused:
            continue
        if id(value) in evaluators:
            dispatchers.add(name)
        elif isinstance(value, types.ModuleType):
            if unreachable(value.__name__):
                spellings.add(name)
            elif followed(value.__name__):
                pending.append(value)
print(json.dumps({"spellings": sorted(spellings), "dispatchers": sorted(dispatchers)}))
"""
"""What a strategy reaches by attribute past every name the trading set refuses but the two
families this walk is there to check: walked from the allowed leaves and every submodule of
theirs a strategy's import path may name — not `__main__`, which runs a command line — through
the standard library and kanso's runtime dependencies, in an interpreter that has imported nothing
else. Every spelling, public or private, under which it holds a module of `DENIED_MODULES` or one
under it, and every name under which it holds `functools.singledispatch` or
`singledispatchmethod`. A test environment's own tools — pytest, hypothesis, mypy — are imported
where numpy's test modules import them but are not walked into, since an operator's workspace
installs kanso's runtime dependencies alone."""


def test_every_spelling_of_a_denied_module_or_a_single_dispatch_in_reach_is_refused() -> None:
    """The walk finds what the two families are there to refuse, so it is not vacuous, and the
    trading set refuses every spelling it finds."""
    import json
    import subprocess

    run = subprocess.run([sys.executable, "-c", TRADING_WALK], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    walked = json.loads(run.stdout.splitlines()[-1])
    assert {"_os", "_sys", "bltns"} <= set(walked["spellings"]), walked
    assert {"singledispatch", "simplegeneric"} <= set(walked["dispatchers"]), walked
    assert set(walked["spellings"]) <= DENIED_MODULE_SPELLINGS | TRADING_RULES.attributes, walked
    assert set(walked["dispatchers"]) <= TRADING_RULES.attributes, walked


@pytest.mark.parametrize(
    "source",
    [
        "from nautilus_trader.model.enums import OrderSide",
        "from kanso.nautilus.strategy import Decision, Hedge",
        "from nautilus_trader.core.datetime import millis_to_nanos",
        "import nautilus_trader.model.data\nkind = nautilus_trader.model.data.Bar",
        "import kanso.nautilus.strategy\nbase = kanso.nautilus.strategy.KansoStrategy",
        "import numpy as np\ndrawn = np.random.default_rng(1).normal()",
        "import numpy\nreal = numpy.float64(1.0).real",
        "from nautilus_trader.model import data\ndef on_data(data):\n    return data",
        "import math\nroot = math.sqrt(2.0) * math.pi",
    ],
    ids=[
        "an enum the engine's model takes from its Rust bindings",
        "what the strategy base takes from kanso's hooks",
        "a function the engine compiled",
        "a dotted read through the package root to a leaf",
        "a dotted read to kanso's strategy base",
        "a dotted read through numpy",
        "data read off what a module holds",
        "a module's name bound again as a parameter",
        "an ordinary dotted read",
    ],
)
def test_what_an_allowed_leaf_hands_out_of_its_own_package_passes(source: str) -> None:
    """The engine's and kanso's allowed leaves hand out what they define elsewhere in their
    own package by design — the engine's enums come from its Rust bindings, `Decision` from
    kanso's hooks — and a name the file binds again is the file's own: whatever resolves the
    spellings the scan does not follow must still pass each of these."""
    assert scan(source) == []


@pytest.mark.parametrize(
    "source", ["import numpy.f2py.__main__", "from numpy.f2py import __main__"]
)
def test_the_scan_runs_no_module_a_strategy_names(
    source: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`numpy.f2py.__main__` is allowed, as all of numpy is, and importing it runs f2py's
    command line on the process's own arguments and raises `SystemExit`. A scan that imported
    what a strategy names to judge it ran that in the process gating the card: the card
    command's arguments were read as f2py's, the command exited with no card recorded, and a
    lane would have died. The scan reads the source alone, so it returns, prints nothing and
    leaves the module unimported; the import is the card's own, in its child process."""
    monkeypatch.setattr(sys, "argv", ["kanso", "research", "card", "demo_mr", "--desc", "x"])
    imported = "numpy.f2py.__main__" in sys.modules
    body = "\nfrom kanso.nautilus.strategy import KansoStrategy\nclass Strategy(KansoStrategy):\n"
    try:
        problems = scan(source + body + "    pass\n")
    except BaseException as error:  # SystemExit is what the import raised
        pytest.fail(f"the scan raised {type(error).__name__}: {error!r}")

    assert isinstance(problems, list)
    assert capsys.readouterr() == ("", "")
    assert ("numpy.f2py.__main__" in sys.modules) is imported


FORECASTER = (
    "from dataclasses import dataclass\n"
    "from kanso.forecast.history import History\n"
    "\n"
    "@dataclass(frozen=True)\n"
    "class Config:\n"
    "    window: int = 5\n"
    "\n"
    "def forecast(history: History, state: dict[str, object], config: Config) -> list[float]:\n"
    '    """One finite, in-domain value per declared horizon, in order."""\n'
    '    return [float(history.naive("partial_mean_5", h)[-1]) for h in history.horizons]\n'
)
"""A forecaster that declares a `Config` and answers a naive member's latest forecast at every
horizon: it passes the forecast rule set."""

FORECASTER_TAIL = "\ndef forecast(history, state, config):\n    return [0.0]\n"


def forecaster(body: str) -> list[str]:
    """What the forecast rule set says of a forecaster whose file starts with `body`."""
    return scan(body + FORECASTER_TAIL, construct="forecast")


def test_a_valid_forecaster_passes_the_forecast_rule_set() -> None:
    computing = (
        "import math, statistics, itertools\n"
        "import numpy as np\n"
        "import numpy.lib.stride_tricks as tricks\n"
        "from collections import deque\n"
        "from collections.abc import Sequence\n"
        "from dataclasses import dataclass, field\n"
        "from numpy.polynomial import polynomial\n"
        "from kanso.forecast.history import History as Read\n"
        "def forecast(history: Read, state, config=None, *rest):\n"
        "    rng = np.random.default_rng(history.seed)\n"
        "    held = state.setdefault('seen', deque(maxlen=5))\n"
        "    held.append(float(np.nanmean(history.today(history.day and 'SOXL')[:, 3])))\n"
        "    windows = tricks.sliding_window_view(np.arange(6.0), 3).mean(axis=1)\n"
        "    fit = np.linalg.lstsq(np.ones((3, 1)), windows[:3], rcond=None)[0]\n"
        "    after = history.schedule()[0].open - history.decision_ns\n"
        "    return [statistics.fmean(held) + math.sqrt(rng.random()) + fit[0] + after\n"
        "            for _ in history.horizons]\n"
    )
    assert scan(FORECASTER, construct="forecast") == []
    assert scan(computing, construct="forecast") == []
    assert (
        scan("def forecast(history, state, config, extra=1):\n    pass\n", construct="forecast")
        == []
    )
    assert scan("def forecast(*arguments, **named):\n    pass\n", construct="forecast") == []


def test_a_forecaster_s_own_names_and_dunders_are_its_own() -> None:
    """A private name the forecaster binds is its own; it is reading one off a module or an
    object that the forecast set refuses. A dunder is no private name, and a frozen config's
    own decoder-like method names mean nothing to a forecaster."""
    own = (
        "_WINDOW = 5\n"
        "def _mean(values):\n"
        "    return sum(values) / len(values)\n"
        "class Model:\n"
        "    def __init__(self, window):\n"
        "        super().__init__()\n"
        "        self.window = window\n"
        "def forecast(history, state, config):\n"
        "    model = state.setdefault('model', Model(_WINDOW))\n"
        "    return [config.validate() + config.parse() + _mean([model.window])]\n"
    )
    assert scan(own, construct="forecast") == []


@pytest.mark.parametrize(
    "source",
    [
        "import os",
        "import functools",
        "from functools import singledispatch",
        "import typing",
        "from typing import Any",
        "import gc",
        "import inspect",
        "import datetime",
        "import decimal",
        "import random",
        "import operator",
        "import warnings",
        "from kanso.nautilus.strategy import KansoStrategy",
        "import nautilus_trader.model.data",
        "import kanso.forecast.history",
        "from kanso.forecast import history",
        "from kanso.forecast.history import np",
        "from kanso.forecast.targets import compute",
        "import numpy.testing",
        "import numpy.f2py.crackfortran",
        "from numpy.testing import assert_allclose",
        "import numpy._core._internal",
        "from numpy._core import numeric",
        "import numpy.lib.npyio as files",
        "import numpy.ma.testutils",
        "import numpy.tests",
        "import numpy.conftest",
    ],
)
def test_a_forecaster_imports_only_its_own_leaves(source: str) -> None:
    problems = forecaster(source)
    assert any("import of" in problem for problem in problems), problems


def test_a_refused_forecaster_import_says_what_a_forecaster_imports() -> None:
    (problem,) = forecaster("import functools")
    assert "is not on the allow-list; a forecaster imports numpy, math" in problem
    assert "`from kanso.forecast.history import History`" in problem


def test_an_allowed_import_path_is_read_as_the_attributes_it_names() -> None:
    """`import numpy.testing as t` reads `numpy.testing` as `numpy.testing` would, and binds
    it to a name no attribute rule reads again: the forecast set reads every step of an
    allowed path as an attribute, so the import is refused where the read would be."""
    (problem,) = forecaster("import numpy.testing as checks")
    assert "import of 'numpy.testing' reads '.testing', which is denied" in problem
    assert "a part of numpy a forecaster has no use for" in problem
    (private,) = forecaster("from numpy._core import numeric")
    assert "import of 'numpy._core.numeric' reads '._core', which is denied" in private
    assert scan("import numpy.testing as checks\n") == []


@pytest.mark.parametrize(
    ("body", "refused"),
    [
        ("x = open('f')", "'open' is a denied identifier, used as a name"),
        ("x = eval('1')", "'eval' is a denied identifier"),
        ("x = np.load('f')", "attribute '.load' is denied"),
        ("x = np.fromfile('f')", "attribute '.fromfile' is denied"),
        ("from numpy import save", "'save' is a denied identifier"),
        ("x = np.savez_compressed('f', a=1)", "attribute '.savez_compressed' is denied"),
        ("x = np.fromregex('f', '(.+)', [('a', 'U9')])", "attribute '.fromregex' is denied"),
        ("x = np.zeros(1).dump('f')", "attribute '.dump' is denied"),
        ("x = np.lib.format.open_memmap('f')", "attribute '.open_memmap' is denied"),
        ("x = np.lib.format.read_array(reader)", "attribute '.read_array' is denied"),
        ("from numpy.lib.format import write_array", "'write_array' is a denied identifier"),
        ("x = np.lib.npyio.DataSource()", "attribute '.npyio' is denied"),
        ("x = mrecords.fromtextfile('f')", "attribute '.fromtextfile' is denied"),
        ("x = mrecords.openfile('f')", "attribute '.openfile' is denied"),
        ("x = np.__loader__.get_data('f')", "attribute '.__loader__' is denied"),
        ("x = np.__spec__.loader", "attribute '.__spec__' is denied"),
        ("x = np.testing.jiffies()", "attribute '.testing' is denied"),
        ("x = np.f2py.crackfortran.Path", "attribute '.f2py' is denied"),
        ("x = np.ctypeslib.load_library('c', '/')", "attribute '.ctypeslib' is denied"),
        ("x = np.core.multiarray", "attribute '.core' is denied"),
        ("x = np.zeros(1).ctypes", "attribute '.ctypes' is denied"),
        ("x = np._core._internal._ctypes", "attribute '._core' is denied"),
        ("x = np.random.mtrand.operator.attrgetter", "attribute '.operator' is denied"),
        ("x = np.polynomial.polyutils.warnings", "attribute '.warnings' is denied"),
        ("x = np.matrixlib.defmatrix.N.arrayprint.contextlib", "attribute '.contextlib' is denied"),
        ("x = np.ma.extras.ma.dt", "attribute '.dt' is denied"),
        ("x = np.datetime64('2024-01-02T10:00').item().now()", "attribute '.now' is denied"),
        ("x = stamp.utcnow()", "attribute '.utcnow' is denied"),
        ("x = history.clock", "attribute '.clock' is denied"),
        ("x = history.timestamp_ns", "attribute '.timestamp_ns' is denied"),
        ("x = history._header", "attribute '._header' is denied, because it is private"),
        ("x = type(history._header).decode(b'')", "attribute '._header' is denied"),
        ("x = '{0._header}'.format(history)", "naming it in the format field '{0._header}'"),
        ("match history:\n    case object(_header=h): pass", "attribute '._header' is denied"),
        ("x = (i for i in []).gi_frame", "attribute '.gi_frame' is denied"),
        ("x = frame.f_back", "attribute '.f_back' is denied"),
        ("x = frame.f_globals", "attribute '.f_globals' is denied"),
        ("x = failure.__traceback__.tb_frame", "attribute '.tb_frame' is denied"),
        ("x = (i for i in []).gi_code", "a forecaster has no use for one"),
        ("x = f.__globals__", "attribute '.__globals__' is denied"),
        ("from dataclasses import functools", "'functools' is a denied identifier"),
        ("from dataclasses import inspect", "'inspect' is a denied identifier"),
        ("x = dataclasses.types", "attribute '.types' is denied"),
        ("x = np.typing", "attribute '.typing' is denied"),
        ("import statistics\nx = statistics.random._os", "attribute '._os' is denied"),
        ("import collections\nx = collections._sys", "attribute '._sys' is denied"),
        ("x = re.enum.bltns", "attribute '.bltns' is denied"),
        ("from dataclasses import _create_fn", "'_create_fn' is a denied identifier"),
        ("from numpy import _core", "'_core' is a denied identifier, used as an imported name"),
        ("from statistics import _sum", "because it is private"),
        ("x = __annotations__", "'__annotations__' is a denied identifier"),
        ("from numpy.testing import runstring", "numpy's test helpers have no place"),
        ("shown = '{0.__globals__}'.format(f)", "naming it in the format field"),
    ],
)
def test_the_forecast_rule_set_refuses_what_reaches_past_the_history(
    body: str, refused: str
) -> None:
    problems = forecaster(body)
    assert any(refused in problem for problem in problems), problems


def test_the_forecast_rule_set_drops_only_the_trading_families() -> None:
    """What concerns the engine, a book and an order — and the engine config's decoders — means
    nothing to a forecaster, which reaches none of them; a strategy is still held to it."""
    trading_only = (
        "x = history.schedule\n"
        "y = history.request_bars\n"
        "z = history.depth\n"
        "w = history.order_book\n"
        "v = config.validate\n"
    )
    assert forecaster(trading_only) == []
    assert scan(trading_only)


def test_a_private_name_is_refused_to_a_forecaster_alone() -> None:
    """A strategy's set reads a private name off a module only where a family names it."""
    assert scan("import numpy as np\nx = np._core.numeric\n") == []
    assert forecaster("import numpy as np\nx = np._core.numeric\n")


@pytest.mark.parametrize(
    ("source", "wanted"),
    [
        ("x = 1\n", "defines no top-level function 'forecast'"),
        (
            "def forecast(history, state, config):\n    return []\n"
            "def forecast(history, state, config):\n    return []\n",
            "line 3: 'forecast' is defined again",
        ),
        ("async def forecast(history, state, config):\n    return []\n", "is a coroutine"),
        ("def forecast(history, state):\n    return []\n", "is not callable as"),
        ("def forecast(a, b, c, d):\n    return []\n", "is not callable as"),
        ("def forecast(a, b, c, *, d):\n    return []\n", "is not callable as"),
        ("class Holder:\n    def forecast(self, a, b, c): pass\n", "defines no top-level"),
    ],
)
def test_a_forecaster_defines_forecast_once_and_callable_as_the_child_calls_it(
    source: str, wanted: str
) -> None:
    problems = scan(source, construct="forecast")
    assert any(wanted in problem for problem in problems), problems


def test_a_forecaster_is_held_to_no_strategy_rule() -> None:
    """No harness class, no sizing rule and no Config base: a forecaster is a function."""
    assert scan(FORECASTER, construct="forecast", sized=True, depth=True) == []
    check_source = scan(FORECASTER)
    assert any("kanso.forecast.history" in problem for problem in check_source)


def test_a_forecaster_lane_is_checked_under_the_forecast_rule_set(tmp_path: Path) -> None:
    for name, text in (
        ("hypothesis.yaml", "id: f\n"),
        ("program.md", "p\n"),
        ("strategy.py", FORECASTER),
    ):
        (tmp_path / name).write_text(text)
    pinned = {
        name: sha256((tmp_path / name).read_bytes()).hexdigest()
        for name in ("hypothesis.yaml", "program.md")
    }
    assert check(tmp_path, pinned, construct="forecast") == []
    assert check(tmp_path, pinned)


SPELLINGS_WALK = r"""
import builtins, functools, importlib, json, pkgutil, types, warnings
from kanso.criteria.integrity import (
    DENIED_BUILTINS, FORECAST_IMPORTS, FORECAST_RULES, FORECAST_UNREACHABLE, private,
)

refused_builtins = [getattr(builtins, name) for name in DENIED_BUILTINS if hasattr(builtins, name)]

refused = FORECAST_RULES.attributes


def admitted(path):
    return not any(private(step) or step in refused for step in path.split(".")[1:])


def unreachable(name):
    return any(name == root or name.startswith(root + ".") for root in FORECAST_UNREACHABLE)


roots, pending = [], sorted(leaf for leaf in FORECAST_IMPORTS if not leaf.startswith("kanso."))
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    while pending:
        module = importlib.import_module(pending.pop())
        roots.append(module)
        for found in pkgutil.iter_modules(getattr(module, "__path__", []), module.__name__ + "."):
            if admitted(found.name):
                pending.append(found.name)
seen, pending, spellings, held = set(), list(roots), set(), {}
while pending:
    module = pending.pop()
    if module.__name__ in seen:
        continue
    seen.add(module.__name__)
    for name, value in list(vars(module).items()):
        if private(name) or name in refused:
            continue
        if isinstance(value, types.ModuleType):
            if unreachable(value.__name__):
                spellings.add(name)
            else:
                pending.append(value)
        elif callable(value):
            value = value.func if isinstance(value, functools.partial) else value
            owner = getattr(value, "__module__", None)
            if owner == "builtins" and not any(value is denied for denied in refused_builtins):
                continue
            if isinstance(owner, str) and unreachable(owner):
                held[name] = owner
print(json.dumps({"spellings": sorted(spellings), "held": held}))
"""
"""What a forecaster reaches by attribute past every name the forecast set refuses: walked from the
allowed leaves and every submodule of theirs a forecaster's import path may name, in an
interpreter that has imported nothing else. Every public spelling under which it holds a module of
`FORECAST_UNREACHABLE`, and every class or function it holds that such a module defines, a
`partial` read as the function it wraps. Not a type of the interpreter's own, whose module is
`builtins` — a generator's, a function's, a mapping proxy's — which `type()` hands a forecaster
of anything it holds, but every builtin a file may not name."""

HARMLESS_HELD = frozenset(
    {
        "RLock",
        "get_ident",
        "contextmanager",
        "nullcontext",
        "itemgetter",
        "partial",
        "GenericAlias",
        "DynamicClassAttribute",
    }
)
"""What the walk finds a forecaster's modules hold of a module it may not reach, measured on
Python 3.12.13, 3.13.12 and 3.14.6 with numpy 2.5.2, each of which reaches nothing: a re-entrant
lock (`numpy.random.bit_generator.RLock`, `threading`'s), the running thread's id (`get_ident`,
`_thread`'s), `contextlib`'s decorator and empty context (`ast.contextmanager`,
`ast.nullcontext`), `operator.itemgetter`, which reads an item and never an attribute
(`statistics.itemgetter`), `functools.partial`, which binds arguments to what it is handed
(`enum.partial`), the type of `list[int]` (`collections.abc.GenericAlias`) and a descriptor
(`enum.DynamicClassAttribute`). Not `operator.attrgetter`, which reads an attribute by a name
held in a string, and nothing of a module that touches a file, a process or the clock."""


def test_every_spelling_a_forecaster_reaches_an_unreachable_module_under_is_refused() -> None:
    import json
    import subprocess

    from kanso.criteria.integrity import FORECAST_RULES

    run = subprocess.run([sys.executable, "-c", SPELLINGS_WALK], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    walked = json.loads(run.stdout)
    assert set(walked["spellings"]) <= FORECAST_RULES.attributes, walked["spellings"]
    unknown = set(walked["held"]) - HARMLESS_HELD - FORECAST_RULES.attributes
    assert not unknown, {name: walked["held"][name] for name in unknown}


def test_the_walk_finds_what_it_is_there_to_find() -> None:
    """The walk, run with the forecast set's held modules taken off, finds the spellings and the
    functions they hold that those families are there to refuse: it is not vacuous."""
    import json
    import subprocess

    walk = SPELLINGS_WALK.replace(
        "refused = FORECAST_RULES.attributes",
        "from kanso.criteria import integrity\n"
        "refused = FORECAST_RULES.attributes - integrity.DENIED_FORECAST_HELD"
        " - integrity.DENIED_FORECAST_MODULES",
    )
    run = subprocess.run([sys.executable, "-c", walk], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    walked = json.loads(run.stdout)
    assert {"dt", "bltns", "operator", "warnings", "contextlib"} <= set(walked["spellings"])
    assert walked["held"]["itemgetter"] == "operator"


def test_functools_singledispatch_evaluates_a_string_annotation_and_is_refused() -> None:
    """Measured, loaded as the child loads a forecaster: the `register` of a
    `singledispatch` evaluates the string annotation of the function it is handed. `functools`
    is no import of a forecaster's. Python 3.12's `dataclasses` holds it and 3.13's does not, so
    the route through `dataclasses` is measured where it exists, and every spelling is refused on
    every version."""
    import dataclasses

    from kanso.supervise import module_of

    body = (
        "SEEN = []\n"
        "def base(x):\n"
        "    return x\n"
        "dispatch = functools.singledispatch(base)\n"
        f'def probe(x: "SEEN.append({REACH_OS}) or int"):\n'
        "    return x\n"
        "dispatch.register(probe)\n"
        "REACHED = SEEN[0]\n"
    )
    direct = module_of(("import functools\n" + body + FORECASTER_TAIL).encode(), "forecast")
    assert direct.REACHED is os.listdir
    probe = "import dataclasses\nfunctools = dataclasses.functools\n" + body
    if hasattr(dataclasses, "functools"):
        module = module_of((probe + FORECASTER_TAIL).encode(), "forecast")
        assert module.REACHED is os.listdir
    assert any("attribute '.functools' is denied" in problem for problem in forecaster(probe))
    imported = "from dataclasses import functools\n" + body
    assert any("'functools' is a denied identifier" in p for p in forecaster(imported))
    assert any("import of 'functools'" in p for p in forecaster("import functools\n" + body))


def test_typing_get_type_hints_evaluates_a_string_annotation_and_is_refused() -> None:
    """Measured, loaded as the child loads a forecaster: `typing.get_type_hints` evaluates a
    string annotation, numpy holds `typing`, and both spellings are refused."""
    from kanso.supervise import module_of

    body = (
        f"def probe(x: {REACH_OS!r}):\n    return x\nREACHED = typing.get_type_hints(probe)['x']\n"
    )
    probe = "import numpy\ntyping = numpy.lib._arraypad_impl.typing\n" + body
    module = module_of((probe + FORECASTER_TAIL).encode(), "forecast")
    assert module.REACHED is os.listdir
    problems = forecaster(probe)
    assert any("attribute '.typing' is denied" in problem for problem in problems), problems
    assert any("attribute '.get_type_hints' is denied" in problem for problem in problems)
    assert any("import of 'typing'" in p for p in forecaster("import typing\n" + body))


def _pickled_listdir() -> bytes:
    """An `.npy` file of one object, `os.listdir`, as `numpy.save` writes it with a pickle."""
    import io

    import numpy as np

    written = io.BytesIO()
    np.lib.format.write_array(written, np.array([os.listdir], dtype=object), allow_pickle=True)
    return written.getvalue()


REACHING = {
    "a file written by savez_compressed": (
        "import numpy as np\nnp.savez_compressed(PATH, a=np.zeros(1))\n",
        lambda module, path, spanned: Path(f"{path}.npz").is_file(),
    ),
    "a file written by an array's dump": (
        "import numpy as np\nnp.zeros(1).dump(PATH)\n",
        lambda module, path, spanned: Path(path).is_file(),
    ),
    "a file read by fromregex": (
        "import numpy as np\nREACHED = np.fromregex(READ, r'(.+)', [('line', 'U20')])\n",
        lambda module, path, spanned: module.REACHED["line"].tolist() == ["first", "second"],
    ),
    "a file read by a module's loader": (
        "import numpy as np\nREACHED = np.__loader__.get_data(READ)\n",
        lambda module, path, spanned: module.REACHED == b"first\nsecond\n",
    ),
    "a file's line handed back by warnings": (
        "import numpy as np\n"
        "REACHED = np.polynomial.polyutils.warnings.formatwarning('x', UserWarning, READ, 2)\n",
        lambda module, path, spanned: "second" in module.REACHED,
    ),
    "a pickle run by read_array": (
        "import numpy as np\n"
        "class Reader:\n"
        "    def __init__(self, data):\n"
        "        self.data, self.at = data, 0\n"
        "    def read(self, size=-1):\n"
        "        end = len(self.data) if size < 0 else self.at + size\n"
        "        chunk, self.at = self.data[self.at:end], min(end, len(self.data))\n"
        "        return chunk\n"
        "    def readline(self):\n"
        "        end = self.data.find(b'\\n', self.at) + 1 or len(self.data)\n"
        "        return self.read(end - self.at)\n"
        "REACHED = np.lib.format.read_array(Reader(PICKLED), allow_pickle=True)[0]\n",
        lambda module, path, spanned: module.REACHED is os.listdir,
    ),
    "an attribute read by a name in a string": (
        "import numpy as np\n"
        "scope = np.random.mtrand.operator.attrgetter('__globals__')(np.lib.format.drop_metadata)\n"
        "REACHED = scope['os']\n",
        lambda module, path, spanned: module.REACHED is os,
    ),
    "ctypes held on numpy's own instance": (
        "import numpy as np\nREACHED = np._core._internal._ctypes(np.zeros(1))._ctypes\n",
        lambda module, path, spanned: module.REACHED is sys.modules["ctypes"],
    ),
    "the wall clock off a datetime numpy hands back": (
        "import numpy as np\nREACHED = np.datetime64('2024-01-02T10:00').item().now()\n",
        lambda module, path, spanned: spanned[0] <= module.REACHED <= spanned[1],
    ),
    "a file opened by numpy's test helpers": (
        "import numpy as np\nREACHED = np.testing._private.utils.mkstemp(dir=DIRECTORY)\n",
        lambda module, path, spanned: Path(module.REACHED[1]).is_file(),
    ),
    "a module's globals by a formatter": (
        "import numpy as np\n"
        "field = np.f2py.crackfortran.string.Formatter().get_field\n"
        "REACHED = field('0.__globals__', (np.lib.format.drop_metadata,), {})[0]['os']\n",
        lambda module, path, spanned: module.REACHED is os,
    ),
}
"""Routes the forecast set refuses, each loaded as the child loads a forecaster and checked to
reach what it is refused for; `PATH`, `READ`, `DIRECTORY` and `PICKLED` are bound first."""


@pytest.mark.parametrize(("body", "reaches"), list(REACHING.values()), ids=list(REACHING))
def test_each_route_the_forecast_set_refuses_reaches_what_it_is_refused_for(
    body: str, reaches: Callable[[ModuleType, str, tuple[datetime, datetime]], bool], tmp_path: Path
) -> None:
    from kanso.supervise import module_of

    read = tmp_path / "read.txt"
    read.write_text("first\nsecond\n")
    path = str(tmp_path / "written")
    head = (
        f"PATH = {path!r}\nREAD = {str(read)!r}\nDIRECTORY = {str(tmp_path)!r}\n"
        f"PICKLED = {_pickled_listdir()!r}\n"
    )
    before = datetime.now()
    module = module_of((head + body + FORECASTER_TAIL).encode(), "forecast")
    assert reaches(module, path, (before, datetime.now()))
    assert forecaster(head + body), body


UNFOLLOWED_FORECAST = {
    "the wall clock off History's date": "x = history.day.today()",
    "the wall clock named in a string": "import numpy as np\nx = np.datetime64('now')",
    **UNDENIED_FIELD_NAMES,
}
"""What the forecast rule set lists as unscanned: a date's `today`, which shares its name with
History's own method, the clock numpy reads by a name held in a string, and the two routes by
which `dataclass` is handed a field's name that is no identifier."""


@pytest.mark.xfail(strict=True, reason=UNFOLLOWED)
@pytest.mark.parametrize("body", list(UNFOLLOWED_FORECAST.values()), ids=list(UNFOLLOWED_FORECAST))
def test_what_the_forecast_set_lists_as_unscanned_is_refused(body: str) -> None:
    """Each passes the forecast rule set today."""
    assert forecaster(body) != []


@pytest.mark.parametrize(
    "body", list(UNDENIED_FIELD_NAMES.values()), ids=list(UNDENIED_FIELD_NAMES)
)
def test_a_field_name_dataclass_runs_reaches_os_from_a_forecaster(body: str) -> None:
    """Measured, loaded as the child loads a forecaster: each runs what follows the comma of a
    field's name, naming nothing the forecast set denies."""
    from kanso.supervise import module_of

    assert module_of((body + FORECASTER_TAIL).encode(), "forecast").REACHED is os.listdir


def test_numpy_reads_the_wall_clock_by_a_name_held_in_a_string() -> None:
    """Measured, loaded as the child loads a forecaster: `numpy.datetime64("now")` is the
    instant it is read at, which a test accepts anywhere between the two readings around it."""
    import numpy as np

    from kanso.supervise import module_of

    before = np.datetime64("now")
    body = "import numpy as np\nREACHED = np.datetime64('now')\n"
    reached = module_of((body + FORECASTER_TAIL).encode(), "forecast").REACHED
    assert before <= reached <= np.datetime64("now")


FRAME_WALK = (
    "def forecast(history, state, config):\n"
    "    def walk():\n"
    "        yield running.gi_frame.f_back.f_back.f_globals\n"
    "    running = walk()\n"
    "    found = next(running)\n"
    "    return [float('os' in found), float(found['__name__'] == 'kanso.forecast.child')]\n"
)
"""A forecaster that walks from its own generator's frame, through its own, to the frame that
called it — the child's — and answers whether that frame's globals hold `os`."""

TODAY = (
    "def forecast(history, state, config):\n"
    "    return [float(history.day.today().toordinal()), 0.0]\n"
)
"""A forecaster that answers the wall clock's date, read off the date of the session it is at."""


def test_a_generator_s_frames_walk_to_the_child_s_globals_and_are_refused() -> None:
    """Measured with the child that runs a forecaster: without the frames denied, a running
    generator's `gi_frame.f_back.f_back.f_globals` is the child's own module, `os` among its
    globals. The forecast rule set refuses every link of the walk."""
    from kanso.forecast.wire import read_answer
    from tests.forecast import feeds

    head, sent = feeds.hand(2)
    code, written, errors = feeds.run(feeds.stream(head, FRAME_WALK, sent))
    assert (code, errors) == (0, "")
    assert read_answer(written, 4).tolist() == [1.0, 1.0, 1.0, 1.0]
    problems = scan(FRAME_WALK, construct="forecast")
    for link in ("gi_frame", "f_back", "f_globals"):
        assert any(f"attribute '.{link}' is denied" in problem for problem in problems), problems


def test_history_s_date_reads_the_wall_clock_in_the_child() -> None:
    """Measured with the child that runs a forecaster: `history.day.today()` is the date the
    child answered on, which a test accepts on either side of a midnight the run spans."""
    from datetime import date

    from kanso.forecast.wire import read_answer
    from tests.forecast import feeds

    head, sent = feeds.hand(2)
    before = date.today().toordinal()
    code, written, errors = feeds.run(feeds.stream(head, TODAY, sent))
    after = date.today().toordinal()
    assert (code, errors) == (0, "")
    assert {int(value) for value in read_answer(written, 4).tolist()[::2]} <= {before, after}
