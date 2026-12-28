"""Workspace extension discovery.

A workspace may carry packages of its own that provide constructs, loaders, adapters and
custom data types through the same interfaces the shipped ones use.
They live under the directories the configuration lists (`kanso_ext` by default), and they
are found at startup: every package or single-module file directly under such a directory
is imported, and what it declares is collected.

An extension is operator code, so importing one is expected to fail sometimes. A failure
is recorded on the extension and never raised: a broken extension degrades the workspace
to the extensions that do load, and `doctor` shows what went wrong.

An extension declares what it registers in a module-level `PROVIDES` table, mapping a
kind to the ids it claims. Discovery reads that declaration and compares it against the
ids that ship, read from the registries themselves by `shipped`. It does not resolve a
clash: shadowing is reported, and which definition wins is not decided here.

A kind a registry cannot read is refused here rather than collected, so that a declaration
which could never take effect is a message at the declaration instead of a silence at the
command that wanted it. Gates, objectives, a screen's measures, a forecast's quantities and
its naive forecasters are the five: certification plans from, and judges by, the criteria
library in the package, a screen measures by the measure library in the package, a forecast is
scored on the quantity catalogue and the naive library in the package, and no workspace path
reaches any of them.

**Every process that touches a hypothesis's data imports the extensions first.** A custom
data type exists in a process only once the extension that registers it has been imported
there: until then the catalog read cannot name its class and an unpickler cannot find it.
So research, certification and composition call `imported` before they load anything, a
forecast's panel included, and a card — a child process with no workspace and no path to one — is
handed what `imported` answered and calls `reimport` before it unpickles its points: each
extension's directory and module name, so it is imported under the very name the parent
pickled its classes by. A type a data adapter in this package registers is known the same
way, from `imported` on in the parent; its child is handed the module each required type
lives in and imports it.
"""

from __future__ import annotations

import contextlib
import importlib
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from kanso import rerun
from kanso.workspace import Workspace

KINDS = ("constructs", "loaders", "adapters", "data_types")
"""The kinds of thing an extension may declare in `PROVIDES`.

Each is a kind some registry reads from an extension, and shadowing one that ships is worth
reporting: a packaged id wins, so an extension declaring it would be registered nowhere and
its author would have no way to find out. `exec_clients`, which an earlier kanso read, is no
longer one: this kanso deploys nothing, so an extension declaring it is reported as declaring
an unusable kind.
"""

REFUSED = ("gates", "objectives", "measures", "quantities", "naive")
"""The kinds a workspace may not provide, refused where they are declared.

A plan is drawn from, and judged by, the criteria library in the package, a screen
measures by the measure library beside it, and a forecast is scored on a target from the
quantity catalogue against the naive library: no function that builds any of them takes a
workspace, so an extension's gate, objective, measure, quantity or naive forecaster would be
registered nowhere while `doctor` read green and the extension read loaded. Refusing the
declaration is what turns that silence into a sentence at the file the author wrote.
"""

REFUSAL = (
    "PROVIDES declares {kinds}, which a workspace cannot provide: the toolbox a plan is "
    "drawn from and judged by, the measures a screen measures by, and the quantities and "
    "naive forecasters a forecast is scored on are the package's own libraries, so a gate, an "
    "objective, a measure, a quantity or a naive forecaster is written in the package "
    "(docs/extensions.md)"
)
"""What an author is told about a refused kind, and where the two files that make one are
described."""


@dataclass(frozen=True)
class Extension:
    """One imported (or unimportable) workspace extension."""

    name: str
    path: Path
    module: object | None = None
    provides: dict[str, tuple[str, ...]] = field(default_factory=dict)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.module is not None and self.error is None


def discover(workspace: Path, paths: list[str]) -> list[Extension]:
    """Import every extension under each configured path, in configuration order.

    A path that does not exist is not an error: the default one is absent from most
    workspaces. Within a path, extensions are visited in name order, so the result is
    the same on every host.
    """
    found: list[Extension] = []
    for entry in paths:
        directory = workspace / entry
        if not directory.is_dir():
            continue
        for child in sorted(directory.iterdir(), key=lambda p: p.name):
            name = _module_name(child)
            if name is not None:
                found.append(_load(name, child, directory))
    return found


Source = tuple[str, str]
"""Where an extension was imported from: its extensions directory and its module name."""


def installed(ws: Workspace) -> list[Extension]:
    """This workspace's extensions, each imported after the package's own adapters.

    A type id and a class name are each taken once for the life of a process, by whichever
    module registers first. Listing the packaged adapters' loaders imports the modules that
    register their types, so the packaged one is always that, and an extension claiming its id
    or its class name fails to load and says so here, as a clash in every other registry is
    reported rather than raised. The other way round the package's own import would be what
    failed, in every command that lists a loader. Building nothing, it needs no credential.
    """
    from kanso.data.registry import adapter_loaders

    adapter_loaders(ws)
    return discover(ws.root, ws.config.extensions_paths)


def imported(ws: Workspace) -> tuple[Source, ...]:
    """Import this workspace's extensions, and say where each one that loaded came from.

    What a process calls before it loads, unpickles or delivers a hypothesis's data, so an
    extension's `register_custom_type(...)` has run in it, and a data adapter's: the package's
    own first (`installed`), then those of an adapter an extension provides. An extension that
    did not load is left out: another process importing it would fail the same way, and the
    refusal that matters is the one naming the type it did not register.
    """
    from kanso.data.registry import adapter_loaders

    found = installed(ws)
    adapter_loaders(ws, found)
    return sources(found)


def sources(extensions: Iterable[Extension]) -> tuple[Source, ...]:
    """Each loaded extension's directory and module name, in discovery order."""
    return tuple((str(found.path.parent), found.name) for found in extensions if found.ok)


def reimport(found: Iterable[Source]) -> list[Extension]:
    """Import extensions another process discovered, by the directory and name it used.

    A module is imported under the name its classes were pickled by, which is its bare name
    with its directory briefly on `sys.path` — exactly as `discover` imported it. A failure
    is recorded rather than raised, as there.
    """
    return [_load(name, Path(directory) / name, Path(directory)) for directory, name in found]


def shipped(ws: Workspace) -> dict[str, frozenset[str]]:
    """The ids that ship, per kind `PROVIDES` accepts: what an extension's own would shadow.

    Every kind is here, because a packaged id wins in every one of those registries: an
    extension declaring one is registered nowhere, and a check that read some of them
    would grade that silence `ok`. `adapters` carries the data adapters a broker's package
    exposes beside the packaged ones, and `loaders` the ones every such adapter provides for
    `ws` beside the built-in two; `data_types`, the market types and the ones those adapters
    register, told from an extension's by the package their class is defined in.

    Read rather than listed, so a registry that grows an id does not have to remember to
    grow this too, and read at the call and not at import: these registries import the
    adapter packages and every packaged construct's implementation, and neither `doctor`
    nor `ext show` is the reason to do that until it is actually asked.
    """
    from kanso.classify.construct import builtin as builtin_constructs
    from kanso.data.loaders import BUILTIN_LOADERS
    from kanso.data.registry import adapter_loaders, adapters
    from kanso.data.types import BUILTIN_TYPES, custom_types

    listed = adapter_loaders(ws)
    own = {name for name, held in custom_types().items() if held.__module__.startswith("kanso.")}
    return {
        "loaders": frozenset({*BUILTIN_LOADERS, *listed}),
        "adapters": frozenset(adapters()),
        "constructs": frozenset(builtin_constructs()),
        "data_types": frozenset({*BUILTIN_TYPES, *own}),
    }


def shadows(
    extensions: Iterable[Extension], builtins: Mapping[str, Iterable[str]]
) -> list[tuple[str, str, str]]:
    """Every `(extension, kind, id)` where a declared id is also one that ships."""
    known = {kind: set(ids) for kind, ids in builtins.items()}
    return sorted(
        (ext.name, kind, item)
        for ext in extensions
        for kind, ids in ext.provides.items()
        for item in ids
        if item in known.get(kind, ())
    )


def _module_name(child: Path) -> str | None:
    """The importable name of a child of an extensions directory, if it is one."""
    if child.is_dir() and (child / "__init__.py").is_file():
        name = child.name
    elif child.is_file() and child.suffix == ".py":
        name = child.stem
    else:
        return None
    return name if name.isidentifier() and not name.startswith("_") else None


_FAILED: dict[Path, str] = {}
"""Why each extension that has not loaded in this process first failed to."""


def _load(name: str, path: Path, directory: Path) -> Extension:
    """One extension imported, or the reason it was not: the first one this process met.

    A command discovers the extensions more than once, and a module that failed after its class
    was registered with the engine is told the next time that the class is taken, which is
    nothing its author can act on.
    """
    try:
        module = _import(name, directory)
    except Exception as exc:  # operator code: any failure is a report, never a stop
        reason = _FAILED.setdefault(path, f"{type(exc).__name__}: {exc}")
        return Extension(name=name, path=path, error=reason)
    _FAILED.pop(path, None)
    origin = getattr(module, "__file__", None)
    if origin is None or not Path(origin).resolve().is_relative_to(directory.resolve()):
        return Extension(
            name=name,
            path=path,
            error=f"the name '{name}' was already taken by {origin or 'a namespace package'}",
        )
    provides, error = _read_provides(module)
    return Extension(name=name, path=path, module=module, provides=provides, error=error)


def _import(name: str, directory: Path) -> object:
    """Import an extension by its bare name, with its directory briefly on `sys.path`, having
    noted its files as this process loads them: a card may be judged on a stored run only
    while they are what was imported (`kanso.rerun.loaded`)."""
    root = str(directory)
    rerun.loaded(root, name)
    sys.path.insert(0, root)
    try:
        importlib.invalidate_caches()
        return importlib.import_module(name)
    finally:
        with contextlib.suppress(ValueError):
            sys.path.remove(root)


def _read_provides(module: object) -> tuple[dict[str, tuple[str, ...]], str | None]:
    """One module's declaration, and the one line describing everything wrong with it.

    A refused kind is reported before an unusable one, because the first has a repair the
    author can act on and the second is a typo. Both are reported together when both are
    there: an author fixing a declaration should see the whole of it once.
    """
    declared = getattr(module, "PROVIDES", None)
    if declared is None:
        return {}, None
    if not isinstance(declared, Mapping):
        return {}, "PROVIDES is not a table of kind to ids"
    provides: dict[str, tuple[str, ...]] = {}
    refused: list[str] = []
    unknown: list[str] = []
    for kind, ids in declared.items():
        if kind in REFUSED:
            refused.append(str(kind))
        elif kind not in KINDS or isinstance(ids, str) or not isinstance(ids, Iterable):
            unknown.append(str(kind))
        else:
            provides[str(kind)] = tuple(str(i) for i in ids)
    problems: list[str] = []
    if refused:
        problems.append(REFUSAL.format(kinds=", ".join(sorted(refused))))
    if unknown:
        problems.append(f"PROVIDES has unusable kinds: {', '.join(sorted(unknown))}")
    return provides, "; ".join(problems) or None
