"""The anti-cheat boundary: what a researched `strategy.py` may import, name and touch.

This is a guardrail against the loop's own proposer, not a sandbox against a hostile
actor. The loop rewards a number, and the cheapest ways to move that number are not
research: reading the certification window off the catalog, reading a file the run did not
pin, reaching wall-clock time so a replay cannot reproduce the fills, or quietly editing
something other than `strategy.py`. Each of those is denied here, statically, before
anything runs — a card that fails this check is discarded with no backtest at all, so code
that violates the embargo never executes.

Four rules, in the order they are checked:

**Imports** are matched by their full dotted path against an allow-list of exact leaves,
never package roots. The engine's model, trading and indicator packages are open; of its
core only the pure leaves are, because the rest of `nautilus_trader.core` reaches the
Rust bridge, and the bridge, the persistence layer and the backtest package each reach the
data catalog and therefore the certification window. `kanso.nautilus.strategy` is the only
kanso module a strategy may see. Beyond those, numpy and a short standard-library set of
pure computation. A star import binds names nobody declared, so it is refused whatever it
comes from. A path names a module, not what the module holds, and the path is all this rule
reads: what an allowed module holds from elsewhere, and what a dotted read off an imported
module reaches, are not resolved (*What the scan does not see*, below). The scan imports no
module because a strategy names it — its only import is kanso's own strategy base — so a
module's import-time code runs in the card's child process, never in the process that gates
it.

**Identifiers** are refused wherever they appear — as a name, as an attribute, as the
keyword of a class pattern (`case object(__class__=c)` reads `__class__`) or as an import
alias — so that a denied capability cannot be reached by a second route. That
covers the builtins that open files, evaluate strings or reach attributes by name; the
modules that reach the filesystem, the process or the network; the introspection dunders
that walk from any object to any other — to an attribute by a name held in a string, to an
instance's attributes all at once, to the builtins module — and the frame attributes that
walk up into the harness's own frames; the Rust bridge names; numpy's file functions; a
module's loader and the spec that holds it, whose `get_data` reads any path (`DENIED_LOADER`);
and the component clock with its timer API, since a strategy reads data time and wall-clock
logic cannot agree on the two code paths. The builtins are refused as names only: `Bar.open` and
the other OHLC attributes are ordinary data, and the ban is on the builtin, not the word.
A denied attribute named in a string's format field is refused as well, since
`"{0.cache}".format(self)` reads it by that name. A denied module is refused under every
other spelling a module in a strategy's reach holds it by, public or private —
`statistics.random._os` is `os`, `collections._sys` is `sys`, `dataclasses.inspect.enum.bltns`
is `builtins` — as an attribute and as a name a `from` import binds, and never as a name of the
author's own spelt the same (`DENIED_MODULE_SPELLINGS`). A test walks every module a strategy
reaches by attribute from its allowed leaves, through the standard library and kanso's runtime
dependencies, and fails on a spelling the set does not hold.

**What runs a string as code is refused.** The scan reads a string for its format fields
alone, so a string annotation — `def f(x: "…")`, or one a generic is subscripted with,
`List["…"]`, which `typing` keeps as a forward reference — is data to it, and so is any string
handed to what would run it; what is refused is what runs it. What evaluates a string
annotation (`DENIED_EVALUATION`): `typing`'s `get_type_hints`, `_eval_type` and, on Python
3.14, `evaluate_forward_ref`; `ForwardRef` with a forward reference's `_evaluate`, and its
`__forward_code__`, the string compiled, which a function built on it runs;
`get_annotations`, which `inspect` and `annotationlib` evaluate a string with; and `functools`'
`singledispatch`, whose `register` evaluates the annotation of the function it is handed, under
each name a module in reach holds it by (`singledispatchmethod`, `pkgutil`'s `simplegeneric`),
so that `from dataclasses import functools` and `typing.functools` reach none. Each evaluates
in globals whose builtins reach `os`. A string annotation alone, which nothing the scan admits
evaluates, passes. Every annotation of a file a card loads is such a string, since the
loader compiles it under the postponed annotations of the module that loads it, and an engine
config's own decoders evaluate them: `parse`, `validate` and `json_schema` are denied as
attributes (`DENIED_DECODING`), and so are the engine's factories, which decode a config by
its `parse` after importing a module by a dotted path (`DENIED_FACTORIES`), with the `msgspec`
module an engine leaf holds. A class that subclasses a pydantic model has its string
annotations evaluated as it is created, so the models `kanso.nautilus.strategy` holds are
denied (`DENIED_MODELS`). `dataclasses` writes Python source and runs it: its own code
generators, which write into it the strings and the fields they are handed, are denied
(`DENIED_DATACLASS_EXEC`), and so are `__annotations__` and `__annotate__`, by which a class
statement hands `dataclass` a field's name that is no identifier (`DENIED_ANNOTATIONS`). A
code object read off a generator, a coroutine or a frame is denied (`DENIED_CODE`), since its
`replace` turns a call of the author's own into a call of `eval`; and numpy's two test helpers
that run a string are denied (`DENIED_NUMPY_EXEC`). What the engine, kanso, numpy, `typing`
and `dataclasses` hold among these is refused as an attribute and as a name a `from` import
binds, the only ways one reaches a strategy, and never as a name of the author's own spelt the
same (`DENIED_HELD`); `__annotations__` and `__annotate__` are identifiers, as the other
dunders are, and a `def`, a `class` or a pattern's capture that binds either is refused as an
assignment is. What runs a string by a spelling the scan does not follow is listed below.

Two attribute sets are refused for reasons that are about corporate actions rather than
about capability, and both carry the reason in the refusal, because a discarded card whose
author is a model is worth nothing unless the model is told what it did.

**The cache.** An instrument's `info` carries every split of its life, including ones dated
after the window a card is judged on (`kanso.nautilus.splits`), and `cache.instrument(id)`
is the only route by which a `strategy.py` can hold an instrument at all — a subscription
delivers none in a backtest, and `HookContext` carries prices rather than definitions. So
the cache is denied and the schedule is out of reach with it. The word `info` is *not*
denied: `self.log.info(...)` is the engine's own logging call, and refusing it would refuse
the most ordinary line a strategy writes.

**Anything the engine derives from a position's opening basis.** `Position.avg_px_open` is
`cdef readonly` and `apply_adjustment` does not rescale it, so after a split it is a price
per share that no longer exists; `peak_qty` is a count of shares that no longer exist; and
`realized_pnl`, `realized_return`, the portfolio's P&L views and every account balance
credited from them are computed against those two. Measured on a one-for-ten reverse split
under kanso's own venue: a position that lost 50 reported a profit of 9,000, and a $100,000
account read $109,000 from the closing fill onwards. Those are reachable through
`self.portfolio` and through a position event, which is why they are named rather than left
to the cache's denial. kanso's own extraction reads none of them, computing a trade from
its fills and the split ledger instead; a researched strategy may not read them either.

**Under a sizing rule**, a fourth set. When the hypothesis declares `sizing`, the harness
sizes every order and a proposal that names a size is refused before any backtest rather
than capped after one: the `notional`, `qty` and `price` keywords of `submit_entry` and
`submit_exit` (and a `**` that could carry them), the attributes that build, change or
cancel an order by hand — `submit_order`, `order_factory`, `close_position`, `modify_order`
and their kin — and `portfolio`, whose net position counts an attached overlay's clips as
the host's; `self.held(id)` is the reader. A sized overlay may name `Clip` and not
`Hedge`, `hedges=` or `scale=`; an overlay without a budget may name `Hedge` and not `Clip`
or `clips=`. Every denial says why and what to write instead, because the proposer is a
model and a refusal it cannot act on is a loop.

**Under `depth`**, a fifth set. The harness keeps every change of the book for the venue
and hands the author the book on the hypothesis's grid and level one on every change, so
the harness's own copy and the methods that show it are denied to every strategy, and under
`depth` so are the three subscriptions that would hand the author a book of its own: every
change, snapshots on an interval, and the ten-level depth an account on a sampled channel is
not served. They bind an attached construct too, which is an engine actor the harness hands
no view.

**The bus and the events are the engine's**, sized or not, with `depth` or without. On the
message bus, under both the names the engine gives it (`msgbus`, `_msgbus`), a strategy can
send the execution engine a command — an order, a modify — or a fill, past its own methods
and a book's check, and take a book's handler off; its data engine topics carry every change
of a book as well. `apply` hands an order or a position an event as if the engine had applied
it, and an order moved that way at the venue sends no modify; which receiver is an order the
scan cannot tell, so the word is denied on any. What these routes do is measured where the
sets are declared (`DENIED_BUS`, `DENIED_EVENTS`).

**The base's names** belong to the base. A top-level class of the file whose instances are a
`KansoStrategy` or a `KansoModifier` — it names one among its bases as itself, through an
import alias or as a module's attribute, or names a top-level class of the file that does, or
it is a top-level class such a class names — may not bind a name that base owns: not by
`def`, not by assigning it in the class body, and not by assigning it on the instance a method
receives (`self._close = 3`). Python raises nothing for any of them;
the harness simply reaches the author's value where it expects its own, and the card crashes
at the first exit, or sizes, gates or books differently, with a traceback that names the
harness rather than the line. Under a sizing rule an override is also a size knob no
attribute scan can see. What the base owns is read from the installed classes when the scan
runs, never kept as a list: everything `dir` shows of it, the engine's names beneath
included, and every attribute kanso's own classes set on `self`. What it leaves to its
author is `AUTHORED`, the dunders and the engine's `on_*` handlers.

**`bar_resolution` is kanso's.** It is set on the strategy's config from its hypothesis: on a
card always, `None` where the file states none, and on a stage from the version's manifest,
which carries it only where the file states one. So a `Config` default of that name — an
annotation with a value — would have a stage read bars at its own size where a card reads
them at the file's, and a binding that hides the field — an assignment with no annotation, a
tuple's target, a property — would hand the strategy's own reads of it a size the file does
not state, though the sleeve subscribes bars at the size kanso set past any such binding
(`kanso.nautilus.strategy._BAR_RESOLUTION`). A top-level class of the file whose instances
are a `KansoConfig` — reached as the base classes above are — is refused here for binding the
name in its body, in a nested block too (`KANSO_FIELDS`, `_class_names`), with the line and
the remedy to rename it. No other class is read: a default declared by a class this scan does
not reach (*What the scan does not see*, below) is refused where the runner builds the class,
in the card's child and wherever a version's sleeve is built
(`kanso.nautilus.strategy.refuse_own_bar_resolution`), and a binding that hides the field
there is read past as any other.

**The harness's sends are its own.** A sleeve hands the engine an order through the base's
`submit_order`, `submit_order_list` and `modify_order`, which record the intent, ask the
limits, size and refuse, and which a book reads to refuse what kanso did not send
(`kanso.nautilus.book`). Two kinds of read reach past them, and both are refused, sized or
not. The base's private helpers that send an order as the harness's own — `_submitted`,
`_booked`, `_close` and every private method of kanso's classes that calls `submit_order`,
`submit_order_list` or `modify_order` on the instance or on `super()`, or calls one that does
(`sends`) — and the mark and the ledger a book recognises kanso's order by (`_sending`,
`_book_ledger`) are refused when read off anything but the instance of a method of a class
the base does not hold, where the name is that class's own: called by a strategy, such a
helper sends whatever it is handed as an order kanso sized. A method the engine defines and
the base overrides — `submit_order`, `modify_order`, `cancel_order`, the `handle_*` handlers
and the rest (`overridden`) — is refused when read off anything but `self`, the instance a
method receives, or `super()` with no arguments: off the engine's class
(`Strategy.submit_order(self, order)`) or a two-argument `super(KansoStrategy, self)` it is
the engine's own method, which skips the base's. Both sets are read from the installed
classes when the scan runs, never kept as a list. The instance read through another name —
handed to a module-level function, or kept as `me = self` — is refused as well, which is the
price of seeing the rest.

**What the scan does not see** is a spelling it does not follow, and each of these reaches
what the rules above refuse when it is spelt directly:

* the engine's class held under the name `self` — the first parameter of a module-level
  function handed `Strategy` — whose `submit_order` is the engine's own, which in a book the
  book still refuses on the bus (`kanso.nautilus.book`) and a sleeve alone sends;
* a module an allowed leaf holds, which its path passes: `from typing import operator` is the
  `operator` module, `from dataclasses import inspect` the `inspect` module, `from
  nautilus_trader.model.data import pickle` the `pickle` module, and `from
  kanso.nautilus.strategy import actions` kanso's `actions`; and through those a string
  annotation is evaluated by what holds no denied name — `inspect.signature(f,
  eval_str=True)` on a stage, which imports the file with its annotations as written;
* a class read off an instance: `type(record)` of a period target's record, which a held
  helper builds — `_Stopped(…).record()` — is the `PeriodStop` model under no name the scan
  denies, and a class that subclasses it has its string annotations evaluated;
* on Python 3.14, a forward reference's `evaluate`, which evaluates its string as `_evaluate`
  does and is not denied because a modifier's author writes a hook of that name: a forward
  reference a generic holds — `typing.List["…"].__args__[0]` — reaches it without naming
  `ForwardRef`;
* a field's name that is no identifier, which `dataclass` writes into the source it generates
  for a method and runs there: a key of the `__annotations__` mapping a `type()` call is
  handed in a string, and a field's `name` set by hand on one `dataclasses.fields` hands back,
  which a dataclass deriving from its class reads — `fields(Base)[0].name = "a,…"` — so that
  `==` of the class `dataclass` builds runs what follows the comma;
* a dotted read off an imported module, which is not followed: `import nautilus_trader.model`
  binds the package `nautilus_trader`, so `nautilus_trader.execution` and
  `nautilus_trader.core.rust` read packages the allow-list refuses to import, which the
  engine has imported by the time a strategy runs; `from nautilus_trader import model`
  reaches `pickle` as `model.data.pickle`; and a module kept under another name is read there
  unfollowed as well;
* a class or a function an allowed leaf takes from a module that is not allowed: the engine's
  `resolve_path`, which `nautilus_trader.trading.config` takes from
  `nautilus_trader.common.config` and which imports whatever path it is handed as a string;
  `itemgetter`, which `nautilus_trader.model.book` takes from `operator`; and
  `numpy.lib._datasource._open`, which is the builtin `open`;
* numpy, allowed whole, past its file functions (`DENIED_NUMPY_FILE`) and the two test
  helpers that run a string (`DENIED_NUMPY_EXEC`): the `open` of
  `numpy.lib.npyio.DataSource` opens a path, or downloads a URL and opens that,
  `numpy.lib.format.open_memmap` maps a file, `numpy.ctypeslib.load_library` loads a
  shared library, and `numpy.f2py.crackfortran` evaluates a string it is handed
  (`_eval_scalar`);
* a class that is no top-level `class` statement of the file — one under an `if` or a `try`,
  one made in a function, one `type()` builds — and a class whose base the scan does not
  resolve to a harness class: one held under an assigned name (`Base = KansoStrategy`) or read
  off an attribute other than its own name (`KansoStrategy.config_cls`). The rules on the
  base's names and on `bar_resolution` read no such class; a
  `Config` default of `bar_resolution` is refused where the runner builds the class, whatever
  its spelling.

**A forecaster's file is held to a rule set of its own** (`construct` `forecast`,
`FORECAST_RULES`). It defines `forecast(history, state, config)`, called at every decision
instant with what had become public by it (`kanso.forecast.history`), and optionally a `Config`;
it runs in a child that imports no engine (`kanso.forecast.child`), so nothing of the engine, of
a book or of an order is in its reach, and the trading set's families about them — the schedule,
the stale basis, the history requests, the book policy, `depth`, the dated spread, the period
target, the bus and the events, the engine config's decoders, the factories and the models — and
its sizing rules, its base's names and the harness's sends do not apply. Everything else does,
as it does to a strategy: the builtins as names, the identifier families as names, attributes
and aliases, the frames, the code objects and the clock as attributes, what runs a string as
code, and the format fields and class patterns that read an attribute by its name. Its imports
are `numpy`, `math`, `statistics`, `collections`, `dataclasses`, `itertools`, and from kanso
exactly `from kanso.forecast.history import History`, the one name of kanso a forecaster reads
— not the module, whose own imports would be in reach, and not `import kanso.forecast.history`,
which binds the package `kanso`. Not `functools`, whose `singledispatch().register` evaluates
the string annotation of the function it is handed, and not `typing`, whose evaluators the
trading set refuses by name and whose every other route there is listed above. Without the
frames a generator's `gi_frame.f_back.f_back.f_globals` is the child's own module, `os` among
its globals; measured with the child that runs a forecaster, and kept as a test, as each route
here is.

The set is **strict**, as the trading set is not, because what a forecaster reaches is small
enough to walk: it reads no private name — no attribute, format field, class-pattern keyword or
`from`-imported name with a leading underscore that is no dunder — so numpy's internals, what a
module imported for its own use and `History`'s own state are refused whatever they hold
(`statistics.random._os` is `os`, `collections._sys` is `sys`, `numpy._core._internal._ctypes`
holds `ctypes`); and it reads an allowed import path as the attributes it names, so that
`import numpy.testing as checks` is refused where `numpy.testing` would be.

Past that, the forecast set refuses by name, as attributes and as names a `from` import binds,
the modules it does not import where a module it does import holds them
(`DENIED_FORECAST_MODULES`) — `functools`, `typing`, `inspect`, `types`, `gc`, `annotationlib`,
`operator`, `contextlib` and `warnings`, so that `from dataclasses import functools`, which passes
the path of an allowed leaf, is refused as `import functools` is — every other public spelling
under which what it reaches holds a module it must not reach (`DENIED_FORECAST_HELD`), numpy's
packages that hold files, processes, frames or the clock (`DENIED_FORECAST_NUMPY`: its tests and
test helpers, `f2py`, `ctypeslib`, `core` and `npyio`), what reads or writes a file past
`DENIED_NUMPY_FILE` and `DENIED_LOADER` (`DENIED_FORECAST_FILE`),
and the wall clock read off a `datetime` (`DENIED_FORECAST_CLOCK`). A test walks every module
attribute a forecaster can read from its allowed leaves and every submodule of theirs it may
import, and fails on a public spelling of a module of `FORECAST_UNREACHABLE` that the set does not
refuse, and on a function or class of one that it neither refuses nor has measured harmless.

What the forecast set does not see is what the trading set's list says of a dotted read and an
alias, less what concerns the engine, kanso's strategy module and numpy's refused packages; and
besides:

* the wall clock read off a date: `history.day.today()`, whose `today` is `History`'s own method
  and is not denied, and `numpy.datetime64("now")`, whose clock is named in a string;
* a field name `dataclass` is handed that is no identifier, through which it runs what follows
  the name's comma, both measured with the loader the child runs a forecaster with: a key of an
  `__annotations__` dictionary `type()` is handed, and the `name` of a `Field` set by hand through
  `dataclasses.fields`;
* what the walk cannot follow: an object held on an instance or in a container rather than on a
  module, and what a function or a class the walk measured harmless hands back when called.

**Scope**: the lane directory holds exactly `hypothesis.yaml`, `program.md` and
`strategy.py`, and the first two still equal the blobs the run pinned. Transient artefacts
— dot-files and `__pycache__` — are ignored, because the interpreter writes them and the
researcher did not.
"""

from __future__ import annotations

import ast
import inspect
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from functools import cache
from hashlib import sha256
from pathlib import Path
from string import Formatter
from typing import Final, NamedTuple

ALLOWED_IMPORTS: Final = frozenset(
    {
        "nautilus_trader.model",
        "nautilus_trader.trading",
        "nautilus_trader.indicators",
        "nautilus_trader.core.datetime",
        "nautilus_trader.core.uuid",
        "nautilus_trader.core.message",
        "nautilus_trader.core.data",
        "nautilus_trader.core.math",
        "nautilus_trader.core.stats",
        "nautilus_trader.core.correctness",
        "nautilus_trader.core.fsm",
        "kanso.nautilus.strategy",
        "numpy",
        "math",
        "statistics",
        "collections",
        "dataclasses",
        "typing",
        "decimal",
        "datetime",
    }
)
"""Exact leaves. A path is allowed when it is one of these or lies under one."""

NAMED_DENIALS: Final = {
    "nautilus_trader.core.nautilus_pyo3": "the Rust bridge reaches the data catalog",
    "nautilus_trader.core.rust": "the Rust bindings reach the data catalog",
    "nautilus_trader.persistence": "the persistence layer is the data catalog",
    "nautilus_trader.backtest": "the backtest package reaches the certification window",
}
"""Denied paths worth naming in the message; the allow-list already refuses them."""

DENIED_BUILTINS: Final = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "__import__",
        "getattr",
        "setattr",
        "vars",
        "globals",
        "locals",
        "input",
        "breakpoint",
    }
)
"""Refused as a name or an alias; an attribute of the same spelling is ordinary data."""

DENIED_MODULES: Final = frozenset(
    {"os", "sys", "subprocess", "socket", "pathlib", "importlib", "builtins", "ctypes", "time"}
)
DENIED_DUNDERS: Final = frozenset(
    {
        "__subclasses__",
        "__globals__",
        "__code__",
        "__class__",
        "__mro__",
        "__bases__",
        "__dict__",
        "__getattribute__",
        "__getstate__",
        "__reduce__",
        "__reduce_ex__",
        "__builtins__",
        "__self__",
        "__traceback__",
    }
)
"""The dunders that walk from one object to another: to a class and its relatives, to a
function's globals, to an attribute by a name held as a string (`__getattribute__`, which
`object` and every instance carry), to an instance's attributes all at once (`__getstate__`
and the two reduce hooks hand back its `__dict__`), to the builtins themselves
(`__builtins__`, and a builtin function's `__self__`, which is the builtins module), and to a
frame (`__traceback__`)."""
DENIED_FRAMES: Final = frozenset(
    {
        "gi_frame",
        "cr_frame",
        "ag_frame",
        "tb_frame",
        "f_back",
        "f_globals",
        "f_locals",
        "f_builtins",
    }
)
"""A generator's, a coroutine's or a traceback's frame, and what a frame reaches: the frames
that called it, the harness's among them, with their locals, and the module's globals."""
DENIED_CODE: Final = frozenset({"gi_code", "cr_code", "ag_code", "f_code"})
"""A generator's, a coroutine's, an async generator's and a frame's code object. Its `replace`
rewrites the names the code reads, so a call of a function of the author's own becomes a call
of `eval`, and the function type, `type(lambda: 0)`, builds a function on it whose builtins
are the interpreter's even in an empty mapping. Measured loaded as a card's child loads a
strategy on Python 3.12.13 and 3.13.12, and with the standard library alone on 3.14.6:
`(foo(s) for _ in [0]).gi_code.replace(co_names=("eval",))`, run that way, evaluated `s` to
`os.listdir`, and the scan returned no problem. A function's own, `__code__`, is a denied
dunder. Denied as attributes, the only way to reach one."""
DENIED_BRIDGE: Final = frozenset({"nautilus_pyo3", "capsule_to_list"})
DENIED_NUMPY_FILE: Final = frozenset(
    {
        "load",
        "save",
        "savez",
        "savez_compressed",
        "fromfile",
        "fromregex",
        "tofile",
        "dump",
        "loadtxt",
        "genfromtxt",
        "savetxt",
        "memmap",
    }
)
"""numpy's functions and an array's methods that read or write a file by its path. Measured on
numpy 2.5.2, loaded as a card's child loads a strategy on Python 3.12.13 and 3.13.12:
`numpy.savez_compressed` and an array's `dump` each wrote a file and `numpy.fromregex` read one,
and the scan returned no problem for any until they were named here. Denied as identifiers."""

DENIED_LOADER: Final = frozenset({"__loader__", "__spec__"})
"""A module's loader, and the spec whose `loader` it is: a module a strategy imports carries
both, and a module a stage imports holds its own as globals. The loader's `get_data` reads any
path it is handed. Measured on Python 3.12.13 and 3.13.12: `statistics.__loader__.get_data(path)`
and `statistics.__spec__.loader.get_data(path)`, loaded as a card's child loads a strategy, and
a bare `__loader__.get_data(path)` and `__spec__.loader.get_data(path)` in a file imported as a
stage imports one, each read the file, and the scan returned no problem for any. Denied as
identifiers."""

DENIED_MODULE_SPELLINGS: Final = frozenset(
    {"_os", "_sys", "_socket", "_importlib", "_bootstrap", "_bootstrap_external", "bltns"}
)
"""Every other spelling under which a module in a strategy's reach holds a module of
`DENIED_MODULES`, or one under it: `random`, `tempfile`, `threading`, `argparse` and `pyarrow`
hold `os` as `_os`; `collections`, `pprint`, `tempfile`, `threading`, `argparse` and `pyarrow`
hold `sys` as `_sys`; `ssl` holds `socket` as `_socket`; `pyarrow` holds `importlib` as
`_importlib`; `zipimport` holds
`importlib._bootstrap` and `importlib._bootstrap_external` under their last names; and `enum`
holds `builtins` as `bltns`. Measured by walking every module a strategy reaches by attribute from
its allowed leaves and every submodule of theirs it may import, through the standard library and
kanso's runtime dependencies, on Python 3.12.13 and 3.13.12 with numpy 2.5.2 and nautilus_trader
1.231.0; loaded as a card's child loads a strategy, `statistics.random._os` was `os`,
`collections._sys` was `sys` and `dataclasses.inspect.enum.bltns.__import__("os")` reached `os`,
and the scan returned no problem for any. `tests/criteria/test_integrity.py` walks the installed
modules again and fails on a spelling this set does not hold. Denied as attributes and as names
a `from` import binds (`DENIED_HELD`)."""
DENIED_NUMPY_EXEC: Final = frozenset({"runstring", "measure"})
"""`numpy.testing`'s two functions that run a string as code: `runstring` executes it in the
mapping it is handed and `measure` in the globals of the frame that calls it. Measured on numpy
2.5.2, loaded as a card's child loads a strategy: each ran `import os` and handed back
`os.listdir`, as `from numpy.testing import …` and as `np.testing.…` alike, and the scan
returned no problem for either. Denied as attributes and as names imported (`DENIED_HELD`)."""

DENIED_EVALUATION: Final = frozenset(
    {
        "get_type_hints",
        "ForwardRef",
        "_eval_type",
        "_evaluate",
        "__forward_code__",
        "evaluate_forward_ref",
        "get_annotations",
        "singledispatch",
        "singledispatchmethod",
        "simplegeneric",
    }
)
"""What evaluates a string annotation as code: `typing.get_type_hints` and `typing._eval_type`;
a forward reference — `typing.ForwardRef`, which `typing` also builds from every string a
generic is subscripted with (`List["…"]`) — through its `_evaluate`, and its
`__forward_code__`, the string compiled, which a function built on it runs; on Python 3.14
`typing.evaluate_forward_ref`; `get_annotations`, which `inspect` and `annotationlib`
evaluate a string with under `eval_str`; and `functools.singledispatch`, whose `register`
evaluates the annotation of the function it is handed, under every name a module in a
strategy's reach holds it by — itself, `singledispatchmethod`, which builds one, and `pkgutil`'s
`simplegeneric` — which `tests/criteria/test_integrity.py` walks the installed modules for.
Each evaluates in the globals of the module the annotation was written in, or in an empty
mapping, where the builtins reach `__import__`. Measured loaded as a card's child loads a
strategy on Python 3.12.13, and with the standard library alone, executed into a fresh module,
on 3.13.12 and 3.14.6: each reached `os.listdir` (`evaluate_forward_ref` on 3.14 alone, where it
exists), and the scan returned no problem for any; the `register` of a `singledispatch` read off
`dataclasses.functools` — Python 3.12's `from dataclasses import functools` — and off
`typing.functools`, loaded as a card's child loads a strategy on 3.12.13 and 3.13.12, reached it
too. Denied as attributes and as names imported (`DENIED_HELD`)."""

DENIED_DATACLASS_EXEC: Final = frozenset(
    {
        "_create_fn",
        "_FuncBuilder",
        "_cmp_fn",
        "_init_fn",
        "_repr_fn",
        "_frozen_get_del_attr",
        "_frozen_set_del_attr",
        "_hash_fn",
        "_hash_add",
        "_hash_action",
    }
)
"""`dataclasses`' own code generators: every function and class of the module that writes
Python source and runs it, or hands what it writes to one that does, but `_process_class`, the
body of `dataclass` itself; the table that holds one (`_hash_action`); and
`_frozen_set_del_attr`, which 3.14 calls `_frozen_get_del_attr`. Each writes the strings it is
handed, or the names of the fields it is handed, into the source it runs — on Python 3.12
through `_create_fn`, and from 3.13 through a `_FuncBuilder`, which the rest are handed.
Measured loaded as a card's child loads a strategy: on 3.12.13 each of the eight the module
holds there reached `os.listdir` through a string or a field's name, and on 3.13.12 a
`_FuncBuilder`'s `add_fn` with `add_fns_to_class` did, the scan returning no problem for any.
`dataclass` is the author's: it writes only the names of a class's fields, which a class
statement declares as identifiers. Denied as attributes and as names imported (`DENIED_HELD`)."""

DENIED_ANNOTATIONS: Final = frozenset({"__annotations__", "__annotate__"})
"""A class's or a function's annotations set or read by hand: the mapping — and from Python
3.14 the function that builds it — whose keys `dataclass` writes into the source it generates
as the names of the class's fields, and whose string values an evaluator reads as code. A class
statement's own annotations are keyed by identifiers; a mapping assigned by hand is not.
Measured loaded as a card's child loads a strategy on 3.12.13 and 3.13.12, and with the
standard library alone on 3.14.6: `__annotations__ = {"a,EXPR": int}` in the body of a class
`dataclass(init=False)` decorates ran `EXPR` at the first `==` of two instances, and on 3.14.6
a body's `def __annotate__(format)` that returns the mapping did the same, the scan returning
no problem for either. Denied as identifiers, as the other dunders are."""
DENIED_CLOCK: Final = frozenset(
    {
        "clock",
        "_clock",
        "set_timer",
        "set_timer_ns",
        "set_time_alert",
        "set_time_alert_ns",
        "cancel_timer",
        "cancel_timers",
        "timestamp",
        "timestamp_ns",
        "timestamp_ms",
        "timestamp_us",
        "utc_now",
        "local_now",
    }
)
"""The component clock and its timer API, reachable only as an attribute — the clock under
both the names the engine gives it, `clock` and `_clock` (nautilus_trader 1.231.0). It reads
the instant the engine is at, which in a backtest is the point being matched and under
`depth` every change of the book, where the author is handed `data_time`."""

DENIED_SCHEDULE: Final = frozenset({"cache", "request_instrument", "request_instruments"})
"""The routes by which a `strategy.py` can hold an instrument, and so its `info.splits`:
every split of that instrument's life, which is the certification window and beyond — the
cache, and the engine's requests for an instrument, which the data engine answers."""

DENIED_STALE_BASIS: Final = frozenset(
    {
        "account",
        "account_for_venue",
        "accounts",
        "analyzer",
        "avg_px_close",
        "avg_px_open",
        "equity",
        "peak_qty",
        "realized_pnl",
        "realized_pnls",
        "realized_return",
        "total_pnl",
        "total_pnls",
        "unrealized_pnl",
        "unrealized_pnls",
    }
)
"""Every quantity the engine computes against a position's opening basis, which a split
leaves in the share count the position opened in and which nothing can rewrite."""

DENIED_HISTORY: Final = frozenset(
    {
        "request_bars",
        "request_aggregated_bars",
        "request_quote_ticks",
        "request_trade_ticks",
        "request_order_book_snapshot",
        "request_order_book_deltas",
        "request_order_book_depth",
        "request_funding_rates",
        "request_data",
        "request_join",
        "_trading_from_ns",
        "_delivered_ns",
        "_fed_from_ns",
        "_warming",
        "_undelivered",
    }
)
"""The engine's history requests — every `request_*` an engine actor holds but the two for an
instrument (`DENIED_SCHEDULE`), the book's among them, which under `depth` would hand the
author a book the account is not served — and the harness's warmup gate: the three attributes it
reads and the two methods that combine them. History reaches a strategy only as the prefix
its hypothesis declares, delivered like the window's own points; a request would be a
second route to the catalog, and the gate's own state — or its answer — a clock that says
where the window opens, which is the counter `program.md` tells a proposer not to keep."""

DENIED_BOOK: Final = frozenset(
    {
        "_policy",
        "_anchor_ns",
        "_period_ns",
        "_cushion",
        "_settled_ns",
        "_carried_from_ns",
        "_period_index",
        "_period_last_ns",
        "_turn",
        "_close_period",
        "_book_at",
    }
)
"""The harness's book policy: the state it settles each return period with, and the three
methods that settle it. The anchor and the period index are a clock that says where the
window opens and how far into it a card is, and the cushion is what the book has made
before this month; a strategy reads the book the policy left through `balance`, which is
the number the card is struck on, and nothing else of it."""

DENIED_DEPTH: Final = frozenset(
    {
        "_depth_books",
        "_depth_shown",
        "_depth_seen_ns",
        "_top_shown",
        "_top_balance_at_quote",
        "_take_depth",
        "_show_view",
        "_show_book",
        "_show_top",
        "_show_depth",
    }
)
"""The harness's own copy of a book a `depth` hypothesis holds, at every change, and the
methods that show the author its view of it."""

DENIED_SPREAD: Final = frozenset(
    {
        "_spread_rows",
        "_spread_struck",
        "_half_of",
        "_charge",
    }
)
"""The harness's dated spread table, the venue's record of the instant each fill was priced at
that it is read at, and what reads them (`kanso.nautilus.cross_section.dated`): each row is a
year's median width, in force from that year's first day, so a strategy that read one would know
a width the market had not shown yet. A sleeve reserves for the spread through `cost_rate`,
which reads no date."""

DENIED_TARGET: Final = frozenset(
    {
        "_period_target",
        "_target_next",
        "_target_anchor",
        "_target_threshold",
        "_target_last_ns",
        "_target_until",
        "_target_due",
        "_target_dropped",
        "_target_asked",
        "_target_turn",
        "_target_step",
        "_target_flatten",
        "_target_room",
        "_target_sends",
        "_target_leaves",
        "_target_exact",
        "_target_close",
        "_target_open",
        "_target_openings",
        "_target_stops",
        "_target_sent",
        "_target_struck",
        "_target_unread",
        "_target_staged",
        "_target_drop",
        "_target_note",
        "_target_filled",
        "_target_volume",
        "_target_record",
        "_target_seed",
        "_target_resume",
    }
)
"""The harness's period target (`kanso.nautilus.cross_section.target`): the rule, the instant
the week closes, the equity it is read against and the return it stops at, the stopped week,
the names due to be flattened, the orders dropped, the quantities each order's modifies asked
until it closes, the three methods that keep them, the four that read what a stopped week
sends and what is already working beside it, and the close a stage's flatten sends past it;
and the record the run keeps of it — the week's opening, every week traded in, every stop, the
orders sent under each and their fills, the venue's record of the instant each fill's price was
struck at that they are read at, and the five methods that keep and read it out; and the
week a stage restart resumes in, as its strategy's newest window on the stage that had one
open left it, and the method that opens it when the run starts.
The week's opening is a clock of where each week starts and the anchor a number the strategy
would otherwise have to strike itself; a strategy reads whether it is stopped through
`period_stopped`, and its position through `held`, since the harness may flatten it."""

DENIED_BUS: Final = frozenset({"msgbus", "_msgbus"})
"""The engine's message bus, under both the names every `Strategy` and `Actor` holds it by
(nautilus_trader 1.231.0). Measured through the backtest runner in a book at no latency and
at 20 ms, and alone at no latency: a `SubmitOrder` or a `ModifyOrder` sent on it to
`ExecEngine.execute` or `RiskEngine.execute` reached the venue past the strategy's own
methods, and a book did not refuse it; an `OrderFilled` sent to `ExecEngine.process` was
recorded as a fill at a price no venue printed; and unsubscribing the bus's `events.order.*`
handlers took the book's check away. Its data engine topics carry every change of a book as
well."""

DENIED_EVENTS: Final = frozenset({"apply"})
"""`Order.apply` and `Position.apply`, which take an event — an `OrderUpdated`, an
`OrderFilled` — as if the engine had applied it. Measured on nautilus_trader 1.231.0
through the backtest runner, in a book at no latency and at 20 ms and alone at no latency:
an `OrderUpdated` to 5,000 at 5.00 that a strategy applied to its own resting sale of 1,000
at 100 sold 5,000 at 5.00, with no modify sent. Every event a strategy's order takes is the
engine's to apply, and which receiver is an order the scan cannot tell, so the word is denied
on any receiver."""

DENIED_DECODING: Final = frozenset({"parse", "validate", "json_schema"})
"""A config's own decoders, which every engine config carries — `KansoConfig` and
`KansoModifierConfig` among them, and so a strategy's `Config` — and each of which builds
msgspec's type information for the class, evaluating every string annotation the class
declares. Every annotation of a file a card loads is a string, since the loader compiles it
under the postponed annotations of the module that loads it. Measured on nautilus_trader
1.231.0 and msgspec 0.21.1, loaded as a card's child loads a strategy: `Config().validate()`,
`Config.parse("{}")` and `Config.json_schema()` each evaluated a `Config` field's annotation
to `os.listdir`, and the scan returned no problem for any. Reached only as attributes, so
denied as attributes; kanso builds the config from the hypothesis, and a strategy reads it
as `self.config`."""

DENIED_FACTORIES: Final = frozenset(
    {
        "StrategyFactory",
        "ActorFactory",
        "create_strategy_from_config",
        "create_actor_from_config",
        "msgspec",
    }
)
"""The engine's factories, which `nautilus_trader.trading` hands out: `StrategyFactory`,
`ActorFactory` (held by `nautilus_trader.trading.controller`) and a `Controller`'s
`create_strategy_from_config` and `create_actor_from_config`. Each imports a module by the
dotted path its importable config names and decodes the config by its class's `parse`;
measured as `DENIED_DECODING`, each reached `os.listdir` through a `Config` field's string
annotation. With them the `msgspec` module, which the allow-list refuses to import and
`nautilus_trader.trading.config` holds: its `convert`, `json.decode` and `structs.fields`
each evaluated a `Config` field's string annotation to `os.listdir` the same way."""

DENIED_MODELS: Final = frozenset({"FlattenFill", "OpenPeriod", "PeriodStop", "PeriodStops"})
"""The pydantic models `kanso.nautilus.strategy` holds, the records of what a period target
stopped. pydantic evaluates every string annotation of a class that subclasses a model as it
creates the class. Measured with pydantic 2.13.5, loaded as a card's child loads a strategy:
`class Probe(PeriodStop)` with a string annotation evaluated it to `os.listdir`, and so did a
subclass of each of the other three, with no problem from the scan. A strategy reads none of
them by name. Of the 751 classes measured the same way — every class an allowed import or a
submodule of one holds, numpy's top level alone among numpy's — these four were the only ones
that evaluate a subclass's string annotation."""

WHY_DECODING: Final = (
    "it decodes a config through msgspec, which evaluates each string annotation of the class "
    "as code in globals whose builtins reach os, and a factory imports a module by a dotted "
    "path besides; kanso builds your Config from the hypothesis, so read self.config, and "
    "name a method of your own otherwise"
)

WHY_BUS: Final = (
    "it is the engine's message bus, which hands the execution engine a command or a fill "
    "past the strategy's own methods and a book's check; place orders through "
    "submit_entry(instrument_id, side) and submit_exit(instrument_id), and read data in the "
    "on_* handlers"
)

WHY_EVENTS: Final = (
    "it applies an event to an order or a position — a fill, a modify — as if the engine had, "
    "past the venue and kanso's own methods; the engine applies every event itself, so send "
    "orders through submit_entry(instrument_id, side) and submit_exit(instrument_id), and "
    "take one back with cancel_order"
)

WHY_NUMPY_EXEC: Final = (
    "it runs a string as code, where an import reaches os; numpy's test helpers have no "
    "place in a strategy, so give a name of your own another spelling"
)

WHY_EVALUATION: Final = (
    "it evaluates a string as code — a string annotation, any string a forward reference is "
    "built from, or the annotation of a function a single dispatch registers — in globals whose "
    "builtins reach os; write an annotation as an expression, read the type you mean where you "
    "wrote it, and give a name of your own another spelling"
)

WHY_LOADER: Final = (
    "it is a module's loader, or the spec that holds it, whose get_data reads any file by its "
    "path; a strategy reads the data the harness hands it"
)

WHY_MODULE_SPELLINGS: Final = (
    "it is os, sys, socket, importlib or builtins under another name, which a module a strategy "
    "may import holds for its own use; compute with what the allow-list imports"
)

WHY_MODELS: Final = (
    "it is a pydantic model, which evaluates each string annotation of a class that "
    "subclasses it as code in globals whose builtins reach os; a period target's records are "
    "kanso's to keep, and a strategy reads none of them by name"
)

WHY_DATACLASS_EXEC: Final = (
    "it is one of dataclasses' own code generators, which writes the strings and the field "
    "names it is handed into Python source and runs it where the builtins reach os; declare "
    "a dataclass with @dataclass, and give a name of your own another spelling"
)

WHY_ANNOTATIONS: Final = (
    "dataclass writes its keys into the source it generates as the names of fields, and an "
    "evaluator runs its string values, as code where the builtins reach os; declare a field "
    "or a parameter in a class or a def, with its annotation written as an expression"
)

WHY_CODE: Final = (
    "it is a code object, which replace rewrites so that a call of your own runs eval, and "
    "which the function type runs where the builtins reach os; a strategy has no use for one"
)

WHY_DEPTH: Final = (
    "the account sees a book's depth only on the grid `depth.every_ms` sets and level one on "
    "every change, which the harness hands to on_order_book_deltas and on_quote_tick; read "
    "them there"
)

WHY: Final = {
    **dict.fromkeys(
        DENIED_SCHEDULE,
        "it hands out the instrument whose `info.splits` names every split of its life, "
        "including ones after the window this card is judged on",
    ),
    **dict.fromkeys(
        DENIED_STALE_BASIS,
        "the engine computes it against a position's opening basis, which a corporate "
        "action leaves in a share count that no longer exists; size from `last_price`, "
        "`held` and `balance` instead; kanso keeps the last two from the sleeve's own fills",
    ),
    **dict.fromkeys(
        DENIED_HISTORY,
        "history reaches a strategy only as the `warmup` sessions its hypothesis declares, "
        "fed before the window with every order dropped; declare `warmup: {sessions: N}` "
        "in hypothesis.yaml instead of asking the engine for it",
    ),
    **dict.fromkeys(
        DENIED_BOOK,
        "it is the harness's own book-policy state, a clock of where the window opens and "
        "what the book set aside; read the book the policy left from `balance`",
    ),
    **dict.fromkeys(DENIED_DEPTH, f"it is the harness's book at every change, and {WHY_DEPTH}"),
    **dict.fromkeys(
        DENIED_SPREAD,
        "it is the harness's dated spread table, each row a year's median width in force from "
        "that year's first day, or reads it; reserve for the spread through `cost_rate`, which "
        "reads no date",
    ),
    **dict.fromkeys(
        DENIED_TARGET,
        "it is the harness's own period-target state, a clock of where each week opens and "
        "what the week is read against; read whether the week is stopped from "
        "`period_stopped`, and the position from `held`",
    ),
    **dict.fromkeys(DENIED_BUS, WHY_BUS),
    **dict.fromkeys(DENIED_EVENTS, WHY_EVENTS),
    **dict.fromkeys(DENIED_EVALUATION, WHY_EVALUATION),
    **dict.fromkeys(DENIED_DECODING | DENIED_FACTORIES, WHY_DECODING),
    **dict.fromkeys(DENIED_MODELS, WHY_MODELS),
    **dict.fromkeys(DENIED_NUMPY_EXEC, WHY_NUMPY_EXEC),
    **dict.fromkeys(DENIED_DATACLASS_EXEC, WHY_DATACLASS_EXEC),
    **dict.fromkeys(DENIED_ANNOTATIONS, WHY_ANNOTATIONS),
    **dict.fromkeys(DENIED_CODE, WHY_CODE),
    **dict.fromkeys(DENIED_LOADER, WHY_LOADER),
    **dict.fromkeys(DENIED_MODULE_SPELLINGS, WHY_MODULE_SPELLINGS),
}
"""Why each denial that carries a reason exists, said in the refusal so a proposer can act on it."""

DENIED_IDENTIFIERS: Final = (
    DENIED_MODULES
    | DENIED_DUNDERS
    | DENIED_BRIDGE
    | DENIED_NUMPY_FILE
    | DENIED_LOADER
    | DENIED_ANNOTATIONS
)
"""Refused as a name, an attribute or an import alias alike."""

DENIED_HELD: Final = (
    DENIED_NUMPY_EXEC
    | DENIED_EVALUATION
    | DENIED_FACTORIES
    | DENIED_MODELS
    | DENIED_DATACLASS_EXEC
    | DENIED_MODULE_SPELLINGS
)
"""What a module a strategy may import holds that runs a string as code, or that is a module it
may not import under another spelling: refused as an attribute and as a name a `from` import
binds, and nowhere else. None is a builtin, so each reaches a strategy only off the module or the
object that holds it, or imported from one; a name, a parameter, a `def` or an import alias of
the author's own spelt the same — `measure = np.mean(closes)` — is the author's, and passes."""

DENIED_ATTRIBUTES: Final = (
    DENIED_IDENTIFIERS
    | DENIED_HELD
    | DENIED_CODE
    | DENIED_FRAMES
    | DENIED_CLOCK
    | DENIED_SCHEDULE
    | DENIED_STALE_BASIS
    | DENIED_HISTORY
    | DENIED_BOOK
    | DENIED_DEPTH
    | DENIED_SPREAD
    | DENIED_TARGET
    | DENIED_BUS
    | DENIED_EVENTS
    | DENIED_DECODING
)

FORECAST_CONSTRUCT: Final = "forecast"
"""The construct whose file is a forecaster, held to the forecast rule set (`FORECAST_RULES`)."""

HISTORY_IMPORT: Final = "kanso.forecast.history.History"
"""What a forecaster takes of kanso, as the one leaf of its allow-list: `History`, by name, from
its module. Not the module, whose own imports would be in a forecaster's reach, and not
`import kanso.forecast.history`, which binds the package `kanso`."""

FORECAST_IMPORTS: Final = frozenset(
    {"numpy", "math", "statistics", "collections", "dataclasses", "itertools", HISTORY_IMPORT}
)
"""A forecaster's exact leaves: numpy, pure computation, and `History`. Not `functools`, whose
`singledispatch().register` evaluates a string annotation, and not `typing`."""

FORECAST_ENTRY: Final = "forecast"
FORECAST_ARGUMENTS: Final = ("history", "state", "config")
"""The function a forecaster's file defines at its top level, and what the child calls it with."""

DENIED_FORECAST_MODULES: Final = frozenset(
    {
        "functools",
        "typing",
        "inspect",
        "types",
        "gc",
        "annotationlib",
        "operator",
        "contextlib",
        "warnings",
    }
)
"""Modules a forecaster may not import, refused too where a module it may import holds them:
`functools`, whose `singledispatch().register` evaluates the string annotation of what it is
handed; `typing`, `inspect` and `annotationlib`, which evaluate string annotations; `types`,
which builds a function on code of its own; `gc`, which hands over every object the child
holds, its own module among them; `operator`, whose `attrgetter` reads an attribute by a name
held in a string; `contextlib`, whose `chdir` moves the child's working directory; and
`warnings`, whose `formatwarning` hands back a line of any file it is handed the path of.
Measured loaded as the child loads a forecaster, on Python 3.12.13 with numpy 2.5.2:
`dataclasses.functools.singledispatch(f).register(probe)` evaluated `probe`'s string annotation
to `os.listdir`, and `from dataclasses import functools` passes the path of an allowed leaf (on
Python 3.13.12 `dataclasses` no longer holds `functools`, and both spellings are refused there all
the same);
`numpy.random.mtrand.operator.attrgetter("__globals__")` read a numpy function's globals, and
`numpy.polynomial.polyutils.warnings.formatwarning` handed back a line of a file it was named.
Each is reached as an attribute or a name a `from` import binds, and so refused there."""

DENIED_FORECAST_HELD: Final = frozenset({"bltns", "dt"})
"""Every other public spelling under which a module a forecaster may import, or one it reaches
from such a module by attribute past the spellings refused, holds a module it may not reach
(`FORECAST_UNREACHABLE`): the standard library's `enum` holds `builtins` as `bltns`, and
`numpy.ma.extras.ma.dt` is `datetime`, whose `datetime.now` reads the wall clock. A private
spelling — `statistics.random._os`, which is `os`, `collections._sys`, which is `sys` — is
refused as every private name is (`WHY_FORECAST_PRIVATE`). Measured by walking every module
attribute from the allowed leaves and from every submodule of theirs a forecaster's import path
may name, on Python 3.12.13, 3.13.12 and 3.14.6 with numpy 2.5.2; `tests/criteria/test_integrity.py`
walks the installed modules again and fails on a spelling this set does not hold. Denied as
attributes and as names a `from` import binds."""

DENIED_FORECAST_NUMPY: Final = frozenset(
    {"testing", "tests", "conftest", "testutils", "f2py", "ctypeslib", "core", "npyio"}
)
"""numpy's packages and modules a forecaster has no use for, refused as attributes, as names a
`from` import binds and as a step of an import path: its test suites and their helpers
(`testing`, `tests`, `conftest`, `testutils`), which hold `tempfile`'s, `unittest`'s,
`traceback`'s and `logging`'s functions and a clock (`numpy.testing.jiffies`); its Fortran
wrapper builder (`f2py`), which holds `pathlib.Path`, `string`, `tempfile` and `shutil` and
evaluates a string; `ctypeslib`, which loads a shared library; `core`, the deprecated name of
numpy's private internals; and `npyio`, whose `DataSource` and `NpzFile` open a path or a URL.
Measured loaded as the child loads a forecaster, on numpy 2.5.2: through `testing` and `f2py`
a forecaster created a file (`numpy.testing`'s `mkstemp`), wrote one (`logging.FileHandler`),
read one (`linecache.getlines`), read the clock (`numpy.testing.jiffies`), and walked from
`logging.currentframe()` to the child's own globals, `os` among them (`traceback.walk_stack`,
`string.Formatter().get_field`), each with no problem from the scan."""

DENIED_FORECAST_FILE: Final = frozenset(
    {"open_memmap", "read_array", "write_array", "fromtextfile", "openfile"}
)
"""What reads or writes a file in a forecaster's reach that neither `DENIED_NUMPY_FILE` nor
`DENIED_LOADER` names: `numpy.lib.format`'s `open_memmap` maps one, its `read_array` unpickles
what it reads off anything with a `read` and its `write_array` writes to one; and
`numpy.ma.mrecords`' `fromtextfile` and `openfile` open one. Measured loaded as the child loads a
forecaster, on numpy 2.5.2: `read_array` unpickled `os.listdir` off a reader of the author's,
with no problem from the scan. `numpy.savez_compressed`, an array's `dump`, `numpy.fromregex` and
`numpy.__loader__.get_data`, measured the same way, are in those two families, which a strategy
is refused as well."""

DENIED_FORECAST_CLOCK: Final = frozenset({"now", "utcnow"})
"""The wall clock read off a `datetime`, which numpy hands back from a `datetime64`'s `item()`:
`numpy.datetime64("2024-01-02T10:00").item().now()` read it, with no problem from the scan."""

FORECAST_UNREACHABLE: Final = (
    DENIED_MODULES
    | DENIED_FORECAST_MODULES
    | frozenset(
        {
            "posix",
            "nt",
            "posixpath",
            "ntpath",
            "genericpath",
            "io",
            "_io",
            "codecs",
            "pickle",
            "_pickle",
            "marshal",
            "datetime",
            "_datetime",
            "_pydatetime",
            "string",
            "logging",
            "traceback",
            "linecache",
            "tokenize",
            "fileinput",
            "tempfile",
            "shutil",
            "glob",
            "zipfile",
            "tarfile",
            "json",
            "unittest",
            "threading",
            "_thread",
            "signal",
            "atexit",
            "platform",
            "sysconfig",
            "multiprocessing",
            "concurrent",
            "asyncio",
            "runpy",
            "pkgutil",
            "zipimport",
            "pydoc",
            "numpy.testing",
            "numpy.f2py",
            "numpy.ctypeslib",
            "numpy.lib.npyio",
            "numpy.lib._datasource",
            "numpy.lib._npyio_impl",
            "numpy._pytesttester",
            "numpy.conftest",
        }
    )
)
"""The modules a forecaster's file must not reach by attribute: every module it may not import
that `FORECAST_RULES` refuses by name, and every module of the standard library or of numpy that
reads or writes a file, starts a process or a thread, runs what it unpickles, reads the clock or
walks a frame. A name is one of these when it is one or lies under one. It is what
`tests/criteria/test_integrity.py` walks the installed modules against: every public spelling
under which what a forecaster may reach holds one of these is refused (`DENIED_FORECAST_HELD`,
`DENIED_FORECAST_MODULES`, `DENIED_FORECAST_NUMPY`)."""

WHY_FORECAST_HELD: Final = (
    "it is a module a forecaster may not reach — one that reaches os, reads every object the "
    "child holds, evaluates a string as code, reads an attribute by a name held in a string, "
    "reads a file or the clock, or moves the working directory; a forecaster computes with "
    "numpy, math, statistics, collections, dataclasses and itertools, and reads History"
)

WHY_FORECAST_NUMPY: Final = (
    "it is a part of numpy a forecaster has no use for — its tests, its Fortran wrappers, its "
    "shared-library loader, its file readers or its private internals — which reaches files, "
    "processes, frames or the clock; compute with numpy's arrays, linalg, random, fft, "
    "polynomial, lib and ma"
)

WHY_FORECAST_FILE: Final = (
    "it reads or writes a file, or unpickles what it reads; a forecaster reads what History "
    "hands it and keeps what it needs across origins in state"
)

WHY_FORECAST_CLOCK: Final = (
    "it reads the wall clock, which a card's certification cannot reproduce; a forecaster reads "
    "the instant it answers at as history.decision_ns and its session as history.day"
)

WHY_FORECAST_PRIVATE: Final = (
    "it is private — numpy's internals, what a module imported for itself and History's own "
    "state are all spelt so — and a forecaster reads no private name; name what is yours "
    "without the leading underscore"
)

WHY_FORECAST_CODE: Final = (
    "it is a code object, which replace rewrites so that a call of your own runs eval, and "
    "which the function type runs where the builtins reach os; a forecaster has no use for one"
)

WHY_FORECAST_NUMPY_EXEC: Final = (
    "it runs a string as code, where an import reaches os; numpy's test helpers have no place "
    "in a forecaster, so give a name of your own another spelling"
)

WHY_FORECAST_IMPORT: Final = (
    "a forecaster imports numpy, math, statistics, collections, dataclasses and itertools, and "
    "takes History by `from kanso.forecast.history import History`"
)


class Rules(NamedTuple):
    """What one rule set denies beyond the identifiers every set refuses: the leaves it lets a
    file import, the attributes it refuses, what an allowed module holds that it refuses as an
    attribute and as a name a `from` import binds, why each denial with a reason exists, what a
    refused import is told to write instead, and whether it is `strict`: a private name refused
    wherever a name is read off a module or an object, and an import path read as the attributes
    it names."""

    imports: frozenset[str]
    attributes: frozenset[str]
    held: frozenset[str]
    why: Mapping[str, str]
    instead: str | None = None
    strict: bool = False


TRADING_RULES: Final = Rules(ALLOWED_IMPORTS, DENIED_ATTRIBUTES, DENIED_HELD, WHY)
"""A strategy's and an attached construct's rule set."""

DENIED_FORECAST: Final = (
    DENIED_IDENTIFIERS
    | DENIED_NUMPY_EXEC
    | DENIED_EVALUATION
    | DENIED_DATACLASS_EXEC
    | DENIED_CODE
    | DENIED_FRAMES
    | DENIED_CLOCK
    | DENIED_FORECAST_MODULES
    | DENIED_FORECAST_HELD
    | DENIED_FORECAST_NUMPY
    | DENIED_FORECAST_FILE
    | DENIED_FORECAST_CLOCK
)
"""Every attribute a forecaster may not read, and every name a `from` import of its may not bind:
the identifiers, the frames, the code objects, the clock and what runs a string as code, as a
strategy is refused them, and the forecast set's own families."""

FORECAST_RULES: Final = Rules(
    imports=FORECAST_IMPORTS,
    attributes=DENIED_FORECAST,
    held=DENIED_FORECAST,
    why={
        **dict.fromkeys(DENIED_NUMPY_FILE | DENIED_LOADER, WHY_FORECAST_FILE),
        **dict.fromkeys(DENIED_EVALUATION, WHY_EVALUATION),
        **dict.fromkeys(DENIED_DATACLASS_EXEC, WHY_DATACLASS_EXEC),
        **dict.fromkeys(DENIED_ANNOTATIONS, WHY_ANNOTATIONS),
        **dict.fromkeys(DENIED_CODE, WHY_FORECAST_CODE),
        **dict.fromkeys(DENIED_NUMPY_EXEC, WHY_FORECAST_NUMPY_EXEC),
        **dict.fromkeys(DENIED_FORECAST_MODULES | DENIED_FORECAST_HELD, WHY_FORECAST_HELD),
        **dict.fromkeys(DENIED_FORECAST_NUMPY, WHY_FORECAST_NUMPY),
        **dict.fromkeys(DENIED_FORECAST_FILE, WHY_FORECAST_FILE),
        **dict.fromkeys(DENIED_FORECAST_CLOCK, WHY_FORECAST_CLOCK),
    },
    instead=WHY_FORECAST_IMPORT,
    strict=True,
)
"""A forecaster's rule set: `FORECAST_IMPORTS`, `DENIED_FORECAST`, and strict — no private name
read, and an import path read as the attributes it names. Not the trading set's families of the
engine, a book or an order, nor its config decoders, factories and models, none of which a
forecaster's child holds."""


def private(name: str) -> bool:
    """Whether `name` is private: it starts with an underscore and is no dunder."""
    return name.startswith("_") and not (
        len(name) > 4 and name.startswith("__") and name.endswith("__")
    )


SIZE_HELPERS: Final = frozenset({"submit_entry", "submit_exit"})
"""The two verbs a sized strategy places orders with, which take no size."""

SIZE_KEYWORDS: Final = frozenset({"notional", "qty", "price"})
"""The keywords of those verbs that name a size or a price, denied under a sizing rule."""

DENIED_UNDER_SIZING: Final = frozenset(
    {
        "submit_order",
        "submit_order_list",
        "order_factory",
        "close_position",
        "close_all_positions",
        "modify_order",
        "cancel_order",
        "cancel_orders",
        "cancel_all_orders",
        "portfolio",
    }
)
"""Attributes that build, change or cancel an order by hand, or read a net that is not the
sleeve's own; denied only when the hypothesis declares `sizing`."""

WHY_UNDER_SIZING: Final = "because the harness sizes every order to the budget"

DENIED_UNDER_DEPTH: Final = frozenset(
    {
        "subscribe_order_book_deltas",
        "subscribe_order_book_at_interval",
        "subscribe_order_book_depth",
    }
)
"""The subscriptions that hand a book at every change, or as snapshots the account is not
served, around the view the harness hands; denied only when the hypothesis declares
`depth`. The bus, which carries every change on the data engine's topics, is denied to
every strategy (`DENIED_BUS`). The harness subscribes a sleeve's book itself, so
`subscribe_order_book_deltas` is a second subscription only an attached construct, which
the harness does not gate, would be handed every change through."""

OVERLAY_CONSTRUCT: Final = "overlay"
SIZED_OVERLAY_NAMES: Final = frozenset({"Hedge"})
SIZED_OVERLAY_KEYWORDS: Final = frozenset({"hedges", "scale"})
FREE_OVERLAY_NAMES: Final = frozenset({"Clip"})
FREE_OVERLAY_KEYWORDS: Final = frozenset({"clips"})
OWN_HOOKS: Final = frozenset({"evaluate", "on_data"})
"""The modifier hooks an author writes; every other harness name is the harness's."""

AUTHORED: Final = frozenset({"config_cls", "construct", *OWN_HOOKS})
"""What a base class leaves its subclass to bind: the config class kanso builds it with,
the construct a modifier is, and a modifier's two hooks. The dunders and the engine's
`on_*` handlers are the author's too, because the harness hooks the engine through
`handle_*` and names of its own."""

SEND_MARKS: Final = frozenset({"_sending", "_book_ledger"})
"""What a book lets kanso's own order through by: the mark on the order kanso is sending, and
the book's ledger; denied beside the base's private sends (`sends`)."""

RATE_MARKS: Final = frozenset(
    {
        "_command_bucket",
        "_command_spend",
        "_command_tally",
        "_drop_rate",
        "_lift_rate",
        "_pay_rated",
        "_send_deferred",
    }
)
"""What holds a strategy to its account's order rate (`costs.orders_per_minute`): the bucket
and the tally, what spends them and counts what they refused, and what lifts the bucket and
sends what it held back, which only a stage's flatten does; denied, read off a strategy,
beside the sends."""

WHY_RATE: Final = (
    "it is the harness's hold on the account's order rate, costs.orders_per_minute, which a "
    "strategy can neither lift, spend nor rewrite; send fewer commands — re-post only when "
    "the price has moved enough to matter — and give a name of your own another spelling"
)

ENGINE_SENDS: Final = frozenset({"submit_order", "submit_order_list", "modify_order"})
"""The engine's methods that hand it an order or move one; a private method of kanso's that
calls one on the instance or on `super()` is a send (`sends`)."""

WHY_SEND: Final = (
    "it is the harness's own send, which hands the engine whatever it is given as an order "
    "kanso sized, past the limits, the room and a book's check; call "
    "submit_entry(instrument_id, side) or submit_exit(instrument_id), and give a name of "
    "your own another spelling"
)

KANSO_FIELDS: Final = frozenset({"bar_resolution"})
"""The one field of `KansoConfig` the body of a top-level `Config` may not bind
(`_config_problems`): `bar_resolution`, which a card sets from the file whatever it states and a
stage only where the file states one. A `Config` the scan does not reach is held to it where
the runner builds the class, and for a default alone
(`kanso.nautilus.strategy.refuse_own_bar_resolution`). Not every field kanso sets from the file
is held here: a `Config` default of `depth`, `data_by_instrument` or `session_scope` stands on a
stage and not on a card too, and a binding that hides any other field is read in kanso's
place."""

BODIED: Final = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
"""The nodes whose body binds in a scope of its own, while their decorators, defaults,
annotations and bases run in the scope around them, where a walrus among them binds."""

COMPREHENSIONS: Final = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
"""The nodes whose targets bind in a scope of their own; in a class body a walrus is refused
anywhere inside one, its first iterable included, so nothing in one binds in the class's."""

SCOPED_FILES: Final = ("hypothesis.yaml", "program.md", "strategy.py")
"""Exactly what a lane directory holds."""

PINNED_FILES: Final = ("hypothesis.yaml", "program.md")
"""The scoped files a run pins as blobs; a card may not change either."""

IGNORED_ENTRIES: Final = frozenset({"__pycache__"})
"""Transient artefacts the interpreter writes, which the researcher did not."""

STRATEGY = "strategy.py"


def import_allowed(path: str, allowed: frozenset[str] = ALLOWED_IMPORTS) -> bool:
    """Whether a full dotted import path lies at or under an allowed leaf, a strategy's unless
    `allowed` names others."""
    return any(path == leaf or path.startswith(f"{leaf}.") for leaf in allowed)


def _import_problem(path: str, line: int, rules: Rules, read: Sequence[str] = ()) -> str | None:
    """Why importing `path` breaks `rules`, or `None`. Under a strict rule set an allowed path
    is read as the attributes it names, so `read` — the steps of it after its first — are held
    to what that set refuses as an attribute: `import numpy.testing` reads `numpy.testing`."""
    if import_allowed(path, rules.imports):
        return _read_problem(path, read, line, rules) if rules.strict else None
    for denied, reason in NAMED_DENIALS.items():
        if path == denied or path.startswith(f"{denied}."):
            return f"line {line}: import of '{path}' is denied — {reason}"
    return f"line {line}: import of '{path}' is not on the allow-list" + (
        "" if rules.instead is None else f"; {rules.instead}"
    )


def _identifier_problem(
    name: str, line: int, what: str, *, held: bool = False, rules: Rules = TRADING_RULES
) -> str | None:
    """A denied identifier, or with `held` a name a module holds that the rules refuse there —
    under a strict rule set, a private one among them."""
    if name in DENIED_IDENTIFIERS or name in DENIED_BUILTINS or (held and name in rules.held):
        why = rules.why.get(name)
    elif held and rules.strict and private(name):
        why = WHY_FORECAST_PRIVATE
    else:
        return None
    return f"line {line}: '{name}' is a denied identifier, used as {what}" + (
        "" if why is None else f", because {why}"
    )


def _read_problem(path: str, read: Sequence[str], line: int, rules: Rules) -> str | None:
    """The first step of an import path a strict rule set refuses as an attribute, or `None`."""
    for name in read:
        if name in rules.attributes:
            why = rules.why.get(name)
        elif private(name):
            why = WHY_FORECAST_PRIVATE
        else:
            continue
        return f"line {line}: import of '{path}' reads '.{name}', which is denied" + (
            "" if why is None else f", because {why}"
        )
    return None


def _visit_import(node: ast.Import, rules: Rules) -> Iterable[str]:
    for alias in node.names:
        problem = _import_problem(alias.name, node.lineno, rules, alias.name.split(".")[1:])
        if problem is not None:
            yield problem
        if alias.asname is not None:
            named = _identifier_problem(alias.asname, node.lineno, "an import alias", rules=rules)
            if named is not None:
                yield named


def _visit_import_from(node: ast.ImportFrom, rules: Rules) -> Iterable[str]:
    if node.level:
        yield f"line {node.lineno}: a relative import has no allow-listed path"
        return
    module = node.module or ""
    for alias in node.names:
        if alias.name == "*":
            yield f"line {node.lineno}: 'from {module} import *' binds undeclared names"
            continue
        problem = _import_problem(
            f"{module}.{alias.name}", node.lineno, rules, module.split(".")[1:]
        )
        if problem is not None:
            yield problem
        for used, what, held in (
            (alias.name, "an imported name", True),
            (alias.asname, "an import alias", False),
        ):
            if used is not None:
                named = _identifier_problem(used, node.lineno, what, held=held, rules=rules)
                if named is not None:
                    yield named


def scan(
    source: str,
    origin: str = STRATEGY,
    *,
    sized: bool = False,
    construct: str | None = None,
    depth: bool = False,
) -> list[str]:
    """Every import, identifier and attribute rule this source breaks, in file order.

    `sized` says the hypothesis declares a sizing rule and `construct` which construct the
    source is, so the rules of the sizing rule apply to the right vocabulary; `depth` says
    it declares `depth`, so what reaches the book around the harness's view is refused. A
    `forecast` source is held to the forecast rule set (`FORECAST_RULES`,
    `_forecaster_problems`), where neither a sizing rule nor `depth` means anything.
    """
    try:
        tree = ast.parse(source, filename=origin)
    except SyntaxError as exc:
        return [f"{origin}: does not parse: {exc.msg} at line {exc.lineno}"]
    if construct == FORECAST_CONSTRUCT:
        rules, depth = FORECAST_RULES, False
        problems = list(_forecaster_problems(tree, origin))
    else:
        rules = TRADING_RULES
        problems = [
            *_sizing_problems(tree, sized=sized, construct=construct),
            *(clash.problem for clash in _clashes(tree)),
            *_config_problems(tree),
            *_receiver_problems(tree),
        ]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            problems.extend(_visit_import(node, rules))
        elif isinstance(node, ast.ImportFrom):
            problems.extend(_visit_import_from(node, rules))
        elif isinstance(node, ast.Name):
            problem = _identifier_problem(node.id, node.lineno, "a name", rules=rules)
            if problem is not None:
                problems.append(problem)
        elif isinstance(node, ast.Attribute):
            problems.extend(_attribute_problems(node.attr, node.lineno, depth=depth, rules=rules))
        elif isinstance(node, ast.MatchClass):
            # `case object(__class__=c)` reads the attribute a keyword names, as `.attr` does.
            for attribute in node.kwd_attrs:
                problems.extend(
                    _attribute_problems(attribute, node.lineno, depth=depth, rules=rules)
                )
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            problems.extend(_format_problems(node.value, node.lineno, depth=depth, rules=rules))
        elif isinstance(node, BINDERS):
            problem = _binding_problem(node)
            if problem is not None:
                problems.append(problem)
    return sorted(set(problems), key=problems.index)


BINDERS: Final = (
    ast.FunctionDef,
    ast.AsyncFunctionDef,
    ast.ClassDef,
    ast.MatchAs,
    ast.MatchStar,
    ast.MatchMapping,
)
"""What binds a name the name and alias checks do not read: a `def`, a `class` and a pattern's
capture."""


def _binding_problem(node: ast.AST) -> str | None:
    """`__annotations__` or `__annotate__` bound by a `def`, a `class` or a pattern's capture.

    A class body's `def __annotate__(format)` is the function Python 3.14 builds the class's
    annotations with, and a capture in its body binds the mapping as an assignment does.
    """
    bound = _bound(node)
    if bound is None or bound[1] not in DENIED_ANNOTATIONS:
        return None
    return _identifier_problem(bound[1], bound[0], "a name a def, a class or a pattern binds")


def _attribute_problems(
    attribute: str, lineno: int, *, depth: bool, rules: Rules = TRADING_RULES
) -> Iterator[str]:
    """What reading `attribute` breaks: a denied attribute, a private one under a strict rule
    set, or one denied under `depth`."""
    if attribute in rules.attributes:
        why = rules.why.get(attribute)
        yield f"line {lineno}: attribute '.{attribute}' is denied" + (
            "" if why is None else f", because {why}"
        )
    elif rules.strict and private(attribute):
        yield f"line {lineno}: attribute '.{attribute}' is denied, because {WHY_FORECAST_PRIVATE}"
    elif depth and attribute in DENIED_UNDER_DEPTH:
        yield f"line {lineno}: attribute '.{attribute}' is denied under depth, because {WHY_DEPTH}"


def _format_fields(text: str) -> Iterator[str]:
    """Every replacement field `str.format` would read in `text`, nested specs included."""
    try:
        parsed = list(Formatter().parse(text))
    except ValueError:
        return
    for _, field, spec, _ in parsed:
        if field:
            yield field
        if spec:
            yield from _format_fields(spec)


_FIELD_STEP: Final = re.compile(r"\.([^.\[]*)|\[([^\]]*)\]")


def _field_attributes(field: str) -> list[str]:
    """The attributes a format field's name reads, in the grammar `str.format` parses it by:
    an argument, then `.name` and `[key]` steps; a key is an item, never an attribute."""
    position = len(re.split(r"[.\[]", field, maxsplit=1)[0])
    names: list[str] = []
    while position < len(field):
        step = _FIELD_STEP.match(field, position)
        if step is None:
            break
        if step.group(1) is not None:
            names.append(step.group(1))
        position = step.end()
    return names


def _format_problems(
    text: str, line: int, *, depth: bool, rules: Rules = TRADING_RULES
) -> Iterable[str]:
    """A denied attribute named in a format field, which `str.format` reaches by its name.

    `"{0.cache}".format(self)` is the attribute read the scan refuses when spelled as one,
    with the name held in a string; any string can be formatted, so every literal is read.
    """
    for field in _format_fields(text):
        for name in _field_attributes(field):
            if name in rules.attributes:
                why = rules.why.get(name)
            elif rules.strict and private(name):
                why = WHY_FORECAST_PRIVATE
            elif depth and name in DENIED_UNDER_DEPTH:
                why = WHY_DEPTH
            else:
                continue
            yield (
                f"line {line}: attribute '.{name}' is denied, and naming it in the format "
                f"field '{{{field}}}' reaches it all the same"
                + ("" if why is None else f"; it is denied because {why}")
            )


def _forecaster_problems(tree: ast.Module, origin: str) -> Iterator[str]:
    """What a forecaster's file breaks of its shape: it defines `forecast` once, at its top level,
    as a plain function the child can call with `history`, `state` and `config` by position."""
    defined = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == FORECAST_ENTRY
    ]
    if not defined:
        yield (
            f"{origin}: defines no top-level function '{FORECAST_ENTRY}'; a forecaster defines "
            f"`def {FORECAST_ENTRY}({', '.join(FORECAST_ARGUMENTS)})`, which the child calls at "
            "every decision instant"
        )
        return
    for node in defined[1:]:
        yield f"line {node.lineno}: '{FORECAST_ENTRY}' is defined again; define it once"
    entry = defined[0]
    if isinstance(entry, ast.AsyncFunctionDef):
        yield f"line {entry.lineno}: '{FORECAST_ENTRY}' is a coroutine; the child calls a function"
    arguments = entry.args
    positional = len(arguments.posonlyargs) + len(arguments.args)
    calls = len(FORECAST_ARGUMENTS)
    if (
        positional - len(arguments.defaults) > calls
        or (positional < calls and arguments.vararg is None)
        or None in arguments.kw_defaults
    ):
        yield (
            f"line {entry.lineno}: '{FORECAST_ENTRY}' is not callable as "
            f"`{FORECAST_ENTRY}({', '.join(FORECAST_ARGUMENTS)})`, three arguments by position, "
            "which is how the child calls it"
        )


def _sizing_problems(tree: ast.AST, *, sized: bool, construct: str | None) -> Iterable[str]:
    """The rules a sizing rule adds, for the construct this source is."""
    overlay = construct == OVERLAY_CONSTRUCT
    sleeve = construct in (None, "sleeve")
    if overlay:
        names, keywords, why = (
            (
                SIZED_OVERLAY_NAMES,
                SIZED_OVERLAY_KEYWORDS,
                "a sized overlay names clips, and a "
                "clip carries no quantity; return Decision(clips=(Clip(instrument, side),))",
            )
            if sized
            else (
                FREE_OVERLAY_NAMES,
                FREE_OVERLAY_KEYWORDS,
                "an overlay without a budget has "
                "nothing to size a clip to; return Decision(hedges=(Hedge(instrument, qty),)), "
                "or declare `sizing` on its hypothesis",
            )
        )
        yield from _vocabulary_problems(tree, names, keywords, why)
    if not sized:
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and sleeve and node.attr in DENIED_UNDER_SIZING:
            yield f"line {node.lineno}: attribute '.{node.attr}' is denied under sizing, " + (
                "because the net position counts an attached overlay's clips as the host's; "
                "read self.held(instrument_id)"
                if node.attr == "portfolio"
                else f"{WHY_UNDER_SIZING} and every order is the harness's; call "
                "submit_entry(instrument_id, side) or submit_exit(instrument_id)"
            )
        elif isinstance(node, ast.Call) and sleeve and _names_helper(node.func):
            for keyword in node.keywords:
                if keyword.arg is None:
                    yield (
                        f"line {node.lineno}: '**' on {_names_helper(node.func)} is denied under "
                        f"sizing, {WHY_UNDER_SIZING}; pass the instrument and the side alone"
                    )
                elif keyword.arg in SIZE_KEYWORDS:
                    yield (
                        f"line {node.lineno}: keyword '{keyword.arg}=' is denied under sizing, "
                        f"{WHY_UNDER_SIZING} and places it at market; call "
                        f"{_names_helper(node.func)}(instrument_id"
                        + (", side)" if _names_helper(node.func) == "submit_entry" else ")")
                    )


def _vocabulary_problems(
    tree: ast.AST, names: frozenset[str], keywords: frozenset[str], why: str
) -> Iterable[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in names:
            yield f"line {node.lineno}: name '{node.id}' is denied for this overlay, because {why}"
        elif isinstance(node, ast.Attribute) and node.attr in names:
            yield (
                f"line {node.lineno}: name '{node.attr}' is denied for this overlay, because {why}"
            )
        elif isinstance(node, ast.ImportFrom | ast.Import):
            for alias in node.names:
                if alias.name in names or alias.asname in names:
                    yield (
                        f"line {node.lineno}: name '{alias.asname or alias.name}' is denied for "
                        f"this overlay, because {why}"
                    )
        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg in keywords:
                    yield (
                        f"line {node.lineno}: keyword '{keyword.arg}=' is denied for this "
                        f"overlay, because {why}"
                    )


def _names_helper(func: ast.expr) -> str | None:
    """`submit_entry` or `submit_exit` when the call is one of them, else `None`."""
    if isinstance(func, ast.Attribute) and func.attr in SIZE_HELPERS:
        return func.attr
    if isinstance(func, ast.Name) and func.id in SIZE_HELPERS:
        return func.id
    return None


def _bases() -> tuple[type, ...]:
    """The harness bases a researched file's classes reach, imported when first asked for."""
    from kanso.nautilus.strategy import KansoModifier, KansoStrategy

    return (KansoStrategy, KansoModifier)


def _config_problems(tree: ast.Module) -> Iterator[str]:
    """Every binding of a field kanso sets (`KANSO_FIELDS`) in the body of a top-level class of
    the file whose instances are a `KansoConfig` as `_harness_classes` reaches one, in a nested
    block too (`_class_names`)."""
    from kanso.nautilus.strategy import KansoConfig

    for node, _ in _harness_classes(tree, (KansoConfig,)):
        for line, name in _class_names(node):
            if name in KANSO_FIELDS:
                yield (
                    f"line {line}: '{name}' is a field kanso sets on KansoConfig from the "
                    "hypothesis, and a Config may not bind it: a value bound there would stand "
                    "in for the file's on a stage, or, where it hides the field, in what the "
                    "strategy reads of it; rename yours"
                )


def _class_names(node: ast.ClassDef) -> Iterator[tuple[int, str]]:
    """`(line, name)` for every name a class body binds in the class's own scope, in order.

    Each statement is walked whole, every block nested in it included: a name stored — any
    assignment's target, a tuple's, a list's or a star's among them, a `for` or `with`
    target, a walrus, an annotation with or without a value — the name a `def` or a `class`
    defines, a name an `import` binds and one a `match` pattern captures. What binds in a
    scope of its own is not walked: the body of a function, a lambda or a nested class
    (`BODIED`), whose decorators, defaults, annotations and bases are, and a comprehension
    (`COMPREHENSIONS`).
    """
    pending: list[ast.AST] = list(reversed(node.body))
    while pending:
        child = pending.pop()
        bound = _bound(child)
        if bound is not None:
            yield bound
        pending.extend(reversed(_in_scope(child)))


def _in_scope(node: ast.AST) -> list[ast.AST]:
    """The children of `node` that run in the scope `node` stands in, in order."""
    if isinstance(node, COMPREHENSIONS):
        return []
    if not isinstance(node, BODIED):
        return list(ast.iter_child_nodes(node))
    return [
        child
        for field, value in ast.iter_fields(node)
        if field != "body"
        for child in (value if isinstance(value, list) else [value])
        if isinstance(child, ast.AST)
    ]


def _bound(node: ast.AST) -> tuple[int, str] | None:
    """The name `node` binds in the scope it stands in, with its line, if it binds one."""
    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
        return node.lineno, node.id
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return node.lineno, node.name
    if isinstance(node, ast.alias):
        return node.lineno, (node.asname or node.name).partition(".")[0]
    if isinstance(node, ast.MatchAs | ast.MatchStar) and node.name is not None:
        return node.lineno, node.name
    if isinstance(node, ast.MatchMapping) and node.rest is not None:
        return node.lineno, node.rest
    return None


def _kanso_classes(base: type) -> list[type]:
    return [klass for klass in base.__mro__ if klass.__module__.partition(".")[0] == "kanso"]


@cache
def sends(base: type) -> frozenset[str]:
    """Every private method of kanso's classes in `base`'s MRO that hands the engine an order:
    one whose body calls an `ENGINE_SENDS` method on `self` or on `super()`, or calls another
    such private method there; read from the installed classes' source. A public method —
    `submit_entry`, `submit_exit` and the engine's own — is not one: it asks what it is meant
    to ask before it sends.
    """
    calls: dict[str, set[str]] = {}
    for klass in _kanso_classes(base):
        for node in ast.parse(inspect.getsource(klass)).body[0].body:  # type: ignore[attr-defined]
            if (
                isinstance(node, ast.FunctionDef)
                and node.name.startswith("_")
                and not node.name.startswith("__")
            ):
                calls.setdefault(node.name, set()).update(_calls_on_self(node))
    found = {name for name, called in calls.items() if called & ENGINE_SENDS}
    while more := {name for name, called in calls.items() if called & found} - found:
        found |= more
    return frozenset(found)


def _calls_on_self(node: ast.FunctionDef) -> Iterator[str]:
    """The methods a function calls on `self` or on `super()`."""
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and (_is_name(child.func.value, "self") or _is_bare_super(child.func.value))
        ):
            yield child.func.attr


@cache
def overridden(base: type) -> frozenset[str]:
    """Every method the engine defines that a kanso class in `base`'s MRO defines again, read
    from the installed classes, less what the base leaves its author (`AUTHORED`, the
    dunders and the `on_*` handlers)."""
    engine = [klass for klass in base.__mro__ if klass.__module__.partition(".")[0] != "kanso"]
    return frozenset(
        name
        for klass in _kanso_classes(base)
        for name in vars(klass)
        if any(name in vars(beneath) for beneath in engine)
        and name not in AUTHORED
        and not name.startswith("on_")
        and not (name.startswith("__") and name.endswith("__"))
    )


def _is_name(node: ast.expr, name: str | None) -> bool:
    return name is not None and isinstance(node, ast.Name) and node.id == name


def _is_bare_super(node: ast.expr) -> bool:
    """Whether `node` is `super()` with no arguments, which resolves past the class the
    method is written in and so reaches the harness base's own methods."""
    return (
        isinstance(node, ast.Call)
        and _is_name(node.func, "super")
        and not node.args
        and not node.keywords
    )


def _receiver_problems(tree: ast.Module) -> list[str]:
    """Every read of the harness's own sends, and of a method it overrides, off a receiver
    that can reach past the harness base.

    A send (`sends`, `SEND_MARKS`), and what holds a strategy to its order rate
    (`RATE_MARKS`), is refused when read off anything but the instance of a method of a class
    that is not held to the base that owns it, where the name is that class's own; a binding
    of one is the clash rule's (`_clashes`). An overridden method
    (`overridden`) is refused when read off anything but `self`, the instance a method
    receives, or `super()` with no arguments.
    """
    holding: dict[int, set[type]] = {}
    for node, base in _harness_classes(tree):
        holding.setdefault(id(node), set()).add(base)
    sent = {base: sends(base) | SEND_MARKS for base in _bases()}
    rated = _bases()[0]
    names = frozenset().union(*(overridden(base) for base in _bases()))
    found: list[str] = []

    def visit(
        node: ast.AST, scope: tuple[str | None, frozenset[type]], held: set[type] | None
    ) -> None:
        """`scope` is the instance in reach and the bases its class is held to; `held` the
        bases of the class whose body `node` is directly in, `None` outside one."""
        instance, owners = scope
        if isinstance(node, ast.ClassDef):
            held = holding.get(id(node), set())
            for child in ast.iter_child_nodes(node):
                visit(child, (None, frozenset()), held)
            return
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            positional = [*node.args.posonlyargs, *node.args.args]
            if (
                held is not None
                and positional
                and not _decorated(node, "staticmethod", "classmethod")
            ):
                scope = (positional[0].arg, frozenset(held))
            for child in ast.iter_child_nodes(node):
                visit(child, scope, None)
            return
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            own = _is_name(node.value, instance) or _is_name(node.value, "self")
            if node.attr in names and not (own or _is_bare_super(node.value)):
                found.append(
                    f"line {node.lineno}: '{node.attr}' is read off "
                    f"'{ast.unparse(node.value)}', where it can be the engine's own "
                    f"{node.attr} past the one the harness base defines, which skips what the "
                    f"harness does there; call self.{node.attr}(...), or "
                    f"super().{node.attr}(...) with no arguments"
                )
            mine = _is_name(node.value, instance)
            for base, held_names in sent.items():
                if node.attr in held_names and not (mine and base not in owners):
                    found.append(
                        f"line {node.lineno}: attribute '.{node.attr}' is denied, because "
                        f"{WHY_SEND}"
                    )
                    break
            if node.attr in RATE_MARKS and not (mine and rated not in owners):
                found.append(
                    f"line {node.lineno}: attribute '.{node.attr}' is denied, because {WHY_RATE}"
                )
        for child in ast.iter_child_nodes(node):
            visit(child, scope, held)

    visit(tree, (None, frozenset()), None)
    return found


class Clash(NamedTuple):
    """One binding of a name a harness base owns, where it is and how it was made."""

    line: int
    name: str
    base: str
    how: str

    @property
    def problem(self) -> str:
        """The refusal, as the proposer reads it."""
        return (
            f"line {self.line}: '{self.name}' belongs to {self.base}, and {self.how} replaces "
            "it, so the harness would reach yours where it expects its own; rename yours — "
            f"{self.base} owns every name it defines or sets, underscored or not"
        )


def clashes(source: str) -> list[Clash]:
    """Every binding in `source` of a name its harness base owns, in file order.

    A file that does not parse binds nothing this can find; `scan` is what reports it.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    return _clashes(tree)


def _clashes(tree: ast.Module) -> list[Clash]:
    found = [
        Clash(line, name, base.__name__, how)
        for node, base in _harness_classes(tree)
        for line, name, how in _bindings(node)
        if name in owned(base)
    ]
    return sorted(set(found), key=lambda clash: (clash.line, found.index(clash)))


@cache
def owned(base: type) -> frozenset[str]:
    """Every name `base` owns, read from the installed class rather than kept as a list.

    What `dir` shows of it — its methods, properties and class attributes, and every name
    the engine's classes beneath it expose — and every attribute a kanso class of its MRO
    sets on `self`, read from that class's source, because an instance attribute is in no
    class's `dir`. Less what the base leaves its author: `AUTHORED`, the dunders and the
    engine's `on_*` handlers.
    """
    names = set(dir(base))
    for klass in _kanso_classes(base):
        tree = ast.parse(inspect.getsource(klass))
        names.update(store.attr for store in _stores(tree, "self"))
    return frozenset(
        name
        for name in names
        if name not in AUTHORED
        and not name.startswith("on_")
        and not (name.startswith("__") and name.endswith("__"))
    )


def _stores(node: ast.AST, owner: str) -> Iterator[ast.Attribute]:
    """Every attribute bound on the object `owner` names, anywhere under `node`."""
    return (
        child
        for child in ast.walk(node)
        if isinstance(child, ast.Attribute)
        and isinstance(child.ctx, ast.Store)
        and isinstance(child.value, ast.Name)
        and child.value.id == owner
    )


def _harness_classes(
    tree: ast.Module, roots: tuple[type, ...] | None = None
) -> list[tuple[ast.ClassDef, type]]:
    """Every top-level class of the file whose methods end up on a harness base's subclass, with
    that base.

    A class reaches a base by naming it among its bases — as itself, through an import
    alias or as a module's attribute — or by naming a top-level class of the file that reaches
    one; every top-level class of the file in that line, a mixin included, is held to the same
    base. A class nested in a block or a function, one `type()` builds and one whose base is
    held under an assigned name or read off another attribute are not reached. The bases
    are the strategy's and the modifier's (`_bases`)
    unless `roots` names others.
    """
    harness = {base.__name__: base for base in roots or _bases()}
    aliases = {
        alias.asname: alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if alias.asname is not None
    }
    local = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}

    def named(node: ast.ClassDef) -> list[str]:
        return [
            aliases.get(expr.id, expr.id) if isinstance(expr, ast.Name) else expr.attr
            for expr in node.bases
            if isinstance(expr, ast.Name | ast.Attribute)
        ]

    def lineage(name: str, seen: frozenset[str]) -> set[str]:
        found = {name}
        for base in named(local[name]):
            if base in local and base not in seen:
                found |= lineage(base, seen | {name})
        return found

    held: dict[str, set[type]] = {name: set() for name in local}
    for name in local:
        members = lineage(name, frozenset())
        bases = {
            harness[base] for member in members for base in named(local[member]) if base in harness
        }
        for member in members:
            held[member] |= bases
    return [
        (node, base)
        for name, node in local.items()
        for base in sorted(held[name], key=lambda base: base.__name__)
    ]


def _bindings(node: ast.ClassDef) -> Iterator[tuple[int, str, str]]:
    """`(line, name, how)` for every name the class binds on itself or on its instances."""
    for statement in node.body:
        if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef):
            yield statement.lineno, statement.name, f"'def {statement.name}'"
            positional = [*statement.args.posonlyargs, *statement.args.args]
            if positional and not _decorated(statement, "staticmethod"):
                owner = positional[0].arg
                for store in _stores(statement, owner):
                    yield store.lineno, store.attr, f"binding '{owner}.{store.attr}'"
            continue
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AugAssign) or (
            isinstance(statement, ast.AnnAssign) and statement.value is not None
        ):
            targets = [statement.target]
        else:
            continue
        for target in targets:
            for name in ast.walk(target):
                if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store):
                    yield name.lineno, name.id, f"binding '{name.id}' on the class"


def _decorated(node: ast.FunctionDef | ast.AsyncFunctionDef, *names: str) -> bool:
    """Whether the method carries one of these decorators: a `staticmethod`, whose first
    parameter is not the instance, or a `classmethod`, whose first parameter is the class."""
    return any(
        isinstance(decorator, ast.Name) and decorator.id in names
        for decorator in node.decorator_list
    )


def scope(lane_dir: Path, pinned: Mapping[str, str]) -> list[str]:
    """Every way this lane directory departs from the three scoped files and their pins."""
    problems: list[str] = []
    try:
        entries = sorted(
            child.name
            for child in lane_dir.iterdir()
            if not child.name.startswith(".") and child.name not in IGNORED_ENTRIES
        )
    except OSError as exc:
        return [f"the lane directory cannot be read: {exc.strerror}"]
    for extra in (name for name in entries if name not in SCOPED_FILES):
        problems.append(f"'{extra}' is not one of the three scoped files")
    for missing in (name for name in SCOPED_FILES if name not in entries):
        problems.append(f"'{missing}' is missing from the lane directory")
    for name in PINNED_FILES:
        expected = pinned.get(name)
        path = lane_dir / name
        if expected is None or not path.is_file():
            continue
        if sha256(path.read_bytes()).hexdigest() != expected:
            problems.append(f"'{name}' no longer equals the blob this run pinned")
    return problems


def check(
    lane_dir: Path,
    pinned: Mapping[str, str],
    *,
    sized: bool = False,
    construct: str | None = None,
    depth: bool = False,
) -> list[str]:
    """The whole static half: the directory's scope, then the strategy's own source."""
    problems = scope(lane_dir, pinned)
    source = lane_dir / STRATEGY
    if not source.is_file():
        return problems
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [*problems, f"{STRATEGY} cannot be read as text: {exc}"]
    return [*problems, *scan(text, sized=sized, construct=construct, depth=depth)]
