"""When two proposals are one program, and which runner measured a stored run.

A card is a deterministic function of what it runs and what it runs it under: the bytes of
`strategy.py`, the run's pins, the reading the card is struck under
(`loop.Setup.measured_under`) and the runner that replays it — this package, the engine and
the libraries beside them — in a child whose hash seed and random state are fixed
(`kanso.nautilus.backtest`). The driver refuses bytes already carded under the pins on that
premise. Most bytes a proposer returns are new and hold a book that is already measured, and
nothing short of running them can say so. Some are new bytes and an old program: an edit to
a comment, the layout, a docstring or a string statement, which compiles to nothing. This
module recognises those, so the loop can judge one on the run already stored for its
program rather than replaying it (`loop._same_program`).

**One program.** `fingerprint` is the syntax tree of a file with every bare string statement
dropped, docstrings among them, read by `ast.dump` without positions, so no comment and no
layout reaches it. Two files with one fingerprint compile to the same instructions on the
same names and constants and differ only in their docstrings, their line numbers and their
text, and the runner names a strategy's module after the digest of its bytes, so in the name
of their module as well. A strategy reads those through a dunder — `__doc__`, `__name__`,
`__module__`, `__file__`, `__code__`, a class's `__firstlineno__`, a traceback's
`__traceback__` — through a frame or a code object, reached by a generator's, a coroutine's
or a traceback's attributes, or through a module that reads source text: `inspect`,
`linecache`, `traceback` and their kin (`SELF_READING`). So a file that names any of those —
as a name, an attribute, a class pattern's keyword, an import, a keyword argument or a word
inside a string it keeps — or any dunder other than the protocol methods a class defines
(`PROTOCOL`) has no fingerprint and is always replayed. Many of those routes are refused by
`strategy_integrity` already. Measured on the 15,095 parseable strategy files of soxmr's store
and the 8,247 of scalp's, the only dunders named were `__init__` in 3,334 of them, and
`__import__`, `__dict__` and `__wrapped__` in four, which the integrity scan refuses or this
rule replays.

The failure the rule is built against is one fingerprint for two files that trade
differently, which would judge a new book on another book's run. The price it accepts is
the converse, two fingerprints for two files that trade alike, and that is every respelling
but the four above: a renamed variable, two assignments swapped, a helper inlined, a
threshold no point crosses. The rule reads spellings, so a function of an allowed library
that reads an object's docstring or its module's name is a route only once it is named: the
builtin `help`, numpy's `info`, `source` and `lookfor` (`NUMPY_READING`), and the engine's
`fully_qualified_name` and `to_importable_config` are, each found by probing what an
allowed import reaches. What stays open is stated rather than closed: the `repr` of a class
or a function carries its module's name, and so would a library function not named here that
reads a docstring or a module's name, under a spelling this scan does not know. Nothing in
the engine's fill path reads either.

What the rule reaches was measured, read-only, on the two live stores of 2026-11-29, by
fingerprinting every stored `strategy.py` and walking the cards in order under each set of
pins. In soxmr, 338 of 15,856 cards shared a fingerprint with an earlier card of other bytes
under the same pins, 12.2 of 668.4 card wall-hours (1.8%); in scalp 236 of 9,025, 6.7 of
265.4 (2.5%). Every one of them that ran to a result earned its earlier card's metric to the
bit, 335 of 335 and 235 of 235, and in soxmr every one also carried its trade count and its
digest. Renaming function-local variables as well would have added 24 and 8 cards, about a
tenth of a percent of wall, at the price of a scope analysis whose every slip is a false
match, so it is not done. The rest of the cards labelled redundant after their backtest —
8,750 and 5,780 in all — are other programs that held the same book, which no reading of the
source can establish and no slice of the window can either: matched on the first quarter of
the window alone, books flag 34 of 84 soxmr keeps and 10 of 66 scalp keeps as repeats.

**One runner.** `runner` is a digest of what turns a card's request into its run besides the
request itself: every file of the installed `kanso` package, every distribution installed
beside it by name and version, the interpreter and the machine, and the files of the
workspace extensions a card child imports before it unpickles its points. A criteria version
is not that: it is the package's version and a digest of the criteria library, which two
development builds of one version share. Measured on soxmr's store, 24 of the 331 pairs of
program-identical cards scored under one criteria version and one reading hold stored runs
that differ — a `worst_ratio` series, and keys for period stops and splits the older build
did not write — while their metrics agree.

A card has two halves, and the digest must describe both. The child imports the package from
disk when it starts. The parent — the lane that reads the window, builds the request and
scores what comes back — runs the code it imported when it started, and a lane lives for a
whole run, across an upgrade, an editable install updated in place, or an extension edited
mid-run. So the digest is of what this process loaded, and it is given only while the disk
still holds it. The package's files are noted by path, size, modification time, inode and
change time as this module is imported, which every kanso process that can run a card does as
it starts — the change time because an edit in place can set the modification time back and
nothing sets the change time back. The distributions installed in every directory on
`sys.path` that holds one are noted alongside, by their metadata, so a `__pycache__` the
interpreter writes beside them moves nothing. An extensions directory's files are noted, all
of them, as `kanso.ext` first imports from it (`loaded`), since an extension may import a
sibling module from its directory. Whenever the disk differs from what was noted, or cannot be
read — an install half done — `runner` is `None`, and the loop then judges no card on a stored
run and vouches for none it replays. A content digest is read only
while the stat of every file still matches, and once per stat, so a card that changes nothing
pays a stat of each file rather than a read.
"""

from __future__ import annotations

import ast
import os
import platform
import re
import sys
from collections.abc import Iterator, Sequence
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from typing import Final

import kanso

__all__ = ["PROTOCOL", "SELF_READING", "fingerprint", "loaded", "runner"]

SELF_READING: Final = frozenset(
    {
        # Modules that read a file's text, its lines or a frame.
        "inspect",
        "linecache",
        "traceback",
        "tokenize",
        "dis",
        "pydoc",
        "warnings",
        "sys",
        "logging",
        # The builtin that prints a docstring, and the engine's methods that return the module
        # name the runner gives a strategy: a class's dotted path, and a config naming it.
        "help",
        "fully_qualified_name",
        "to_importable_config",
        # A frame's attributes; a generator's, a coroutine's or a traceback's are below.
        "f_back",
        "f_builtins",
        "f_code",
        "f_globals",
        "f_lasti",
        "f_lineno",
        "f_locals",
        "f_trace",
        "f_trace_lines",
        "f_trace_opcodes",
        # The functions that hand a frame, a line or a source back.
        "currentframe",
        "_getframe",
        "getframeinfo",
        "getsource",
        "getsourcelines",
        "getdoc",
        "exc_info",
        "extract_stack",
        "extract_tb",
        "format_exc",
        "format_exception",
        "format_stack",
        "print_exc",
    }
)
"""The words by which a file reads what `fingerprint` does not keep, besides a dunder and the
attribute families of `SELF_READING_PREFIXES`. A file naming one is always replayed."""

NUMPY_READING: Final = frozenset({"info", "source", "lookfor"})
"""numpy's functions that write an object's docstring or source to a writer a strategy can hand
them (`numpy.info(obj, output=w)`): self-reading when read off numpy or imported from it, and
not otherwise, since `self.log.info(...)` is the engine's logging call."""

SELF_READING_PREFIXES: Final = ("co_", "gi_", "cr_", "ag_", "tb_")
"""A code object's attributes, and the generator's, coroutine's, async generator's and
traceback's that reach a frame or a code object: an attribute or a word starting so is
self-reading. A name is not, since a strategy's own variables may start so."""

PROTOCOL: Final = frozenset(
    {
        "__init__",
        "__new__",
        "__post_init__",
        "__init_subclass__",
        "__set_name__",
        "__call__",
        "__len__",
        "__iter__",
        "__next__",
        "__contains__",
        "__getitem__",
        "__setitem__",
        "__delitem__",
        "__missing__",
        "__enter__",
        "__exit__",
        "__eq__",
        "__ne__",
        "__lt__",
        "__le__",
        "__gt__",
        "__ge__",
        "__hash__",
        "__bool__",
        "__float__",
        "__int__",
        "__index__",
        "__round__",
        "__abs__",
        "__neg__",
        "__pos__",
        "__add__",
        "__sub__",
        "__mul__",
        "__truediv__",
        "__floordiv__",
        "__mod__",
        "__pow__",
        "__radd__",
        "__rsub__",
        "__rmul__",
        "__rtruediv__",
        "__slots__",
        "__match_args__",
        "__future__",
        "__all__",
    }
)
"""The dunders a file may name and keep its fingerprint: the protocol methods a class defines,
which say how it behaves and read nothing of the file's text, and the module-level names a
compiler reads. Every other dunder is self-reading."""

_DUNDER: Final = re.compile(r"__\w+__")
_WORD: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

_FINGERPRINTS: dict[str, str | None] = {}
"""Fingerprints by the sha256 of the bytes they were read from: a pure function of the bytes
and the interpreter, so a process computes each once."""


def fingerprint(source: bytes) -> str | None:
    """The program `source` is: the digest of its syntax tree without its bare string
    statements, or `None` when it does not parse or names a self-reading word."""
    key = sha256(source).hexdigest()
    if key not in _FINGERPRINTS:
        _FINGERPRINTS[key] = _fingerprint(source)
    return _FINGERPRINTS[key]


def _fingerprint(source: bytes) -> str | None:
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):  # ValueError: a null byte
        return None
    for node in ast.walk(tree):
        for name in ("body", "orelse", "finalbody"):
            block = getattr(node, name, None)
            if not isinstance(block, list) or not block or not isinstance(block[0], ast.stmt):
                continue
            kept = [statement for statement in block if not _bare_string(statement)]
            if len(kept) != len(block):
                setattr(node, name, kept or [ast.Pass()])
    if any(_self_reading(word, named) for word, named in _words(tree)) or _numpy_reads(tree):
        return None
    return sha256(ast.dump(tree).encode("utf-8")).hexdigest()


def _numpy_reads(tree: ast.AST) -> bool:
    """Whether the tree reaches `NUMPY_READING` through numpy: imported from it, or read off a
    name an import of numpy, or of anything from it, binds."""
    bound: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bound.update(
                alias.asname or alias.name.split(".")[0]
                for alias in node.names
                if alias.name.split(".")[0] == "numpy"
            )
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "numpy":
            if any(alias.name in NUMPY_READING for alias in node.names):
                return True
            bound.update(alias.asname or alias.name for alias in node.names)
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in NUMPY_READING:
            root = node.value
            while isinstance(root, ast.Attribute):
                root = root.value
            if isinstance(root, ast.Name) and root.id in bound:
                return True
    return False


def _bare_string(statement: ast.stmt) -> bool:
    """A statement that is a string and nothing else: a docstring, or one that compiles to
    nothing at all."""
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _self_reading(word: str, named: bool) -> bool:
    """Whether `word` reads what a fingerprint does not keep; `named` says it is a name, which
    a strategy may spell with a code object's prefix as a variable of its own."""
    if word in SELF_READING:
        return True
    if _DUNDER.fullmatch(word):
        return word not in PROTOCOL
    return not named and word.startswith(SELF_READING_PREFIXES)


def _words(tree: ast.AST) -> Iterator[tuple[str, bool]]:
    """Every identifier the tree names, each with whether it is a bare name, and every word
    inside a string it keeps."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id, True
        elif isinstance(node, ast.Attribute):
            yield node.attr, False
        elif isinstance(node, ast.MatchClass):
            yield from ((attribute, False) for attribute in node.kwd_attrs)
        elif isinstance(node, ast.alias):
            yield from ((part, False) for part in node.name.split("."))
            if node.asname is not None:
                yield node.asname, False
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            yield from ((part, False) for part in node.module.split("."))
        elif isinstance(node, ast.keyword) and node.arg is not None:
            yield node.arg, False
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield from ((word, False) for word in _WORD.findall(node.value))


# --- the runner --------------------------------------------------------------

_Stamp = tuple[tuple[str, int, int, int, int], ...]
"""Each file of a tree by its path relative to the root, its size, its modification time, its
inode and its change time: what a write in place, a file put in its place, or an edit whose
modification time was set back moves — the change time is the kernel's, and no tool sets it."""

_Sites = tuple[tuple[str, tuple[tuple[str, int, int, int], ...]], ...]
"""Each directory distributions are installed in, with the name, inode, modification time and
change time of every distribution's metadata it holds: what an install or a removal moves, and
what a `__pycache__` the interpreter writes beside them does not."""

_PACKAGE: Final = Path(kanso.__file__).parent
_METADATA: Final = (".dist-info", ".egg-info")


def _stamp(root: Path) -> _Stamp | None:
    """The files under the directory `root`, each by its path relative to it, and none for a
    directory that is not there; `None` when one cannot be read, as one an install is
    replacing."""
    try:
        return tuple(sorted(_files(str(root), "")))
    except OSError:
        return None


def _files(path: str, relative: str) -> Iterator[tuple[str, int, int, int, int]]:
    """Each file under the directory `path` with its size, modification time, inode and change
    time, and nothing under a `__pycache__`, which the interpreter writes."""
    if not os.path.isdir(path):
        return
    with os.scandir(path) as entries:
        for entry in entries:
            inner = f"{relative}/{entry.name}" if relative else entry.name
            if entry.is_dir(follow_symlinks=False):
                if entry.name != "__pycache__":
                    yield from _files(entry.path, inner)
            elif entry.is_file():
                stat = entry.stat()
                yield inner, stat.st_size, stat.st_mtime_ns, stat.st_ino, stat.st_ctime_ns


def _install_dirs() -> tuple[str, ...]:
    """Every directory on `sys.path` that holds a distribution's metadata: where
    `importlib.metadata` finds what is installed, a virtual environment's site-packages or any
    other. A directory on the path that holds none — a project's root, a source tree — is not
    one, so the files a test run or a coverage tool writes there move nothing."""
    found: list[str] = []
    for entry in dict.fromkeys(sys.path):
        try:
            with os.scandir(entry or ".") as listed:
                if any(item.name.endswith(_METADATA) for item in listed):
                    found.append(os.path.abspath(entry or "."))
        except OSError:
            continue
    return tuple(found)


def _sites(directories: Sequence[str]) -> _Sites | None:
    """Each of `directories` with every distribution's metadata it holds; `None` when one
    cannot be read."""
    try:
        sites: list[tuple[str, tuple[tuple[str, int, int, int], ...]]] = []
        for directory in directories:
            with os.scandir(directory) as listed:
                held = sorted(
                    (item.name, *_inode_times(item.stat(follow_symlinks=False)))
                    for item in listed
                    if item.name.endswith(_METADATA)
                )
            sites.append((directory, tuple(held)))
        return tuple(sites)
    except OSError:
        return None


def _inode_times(stat: os.stat_result) -> tuple[int, int, int]:
    return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns


_INSTALL_DIRS: Final = _install_dirs()
_LOADED_PACKAGE: Final = _stamp(_PACKAGE)
_LOADED_SITES: Final = _sites(_INSTALL_DIRS)
_LOADED_EXTENSIONS: dict[str, _Stamp | None] = {}
"""What this process loaded: its package's files and the distributions installed beside it as
this module was imported, and each extensions directory's files as `kanso.ext` first imported
from it."""

_CONTENTS: dict[tuple[Path, _Stamp], str] = {}
_INSTALLED: dict[_Sites, str] = {}


def loaded(directory: str, name: str) -> None:
    """Note an extensions directory's files as this process first imports from it: what the
    parent half of every card that reads an extension's types runs until the process ends.

    The whole directory, and not the extension's own package or module alone, because an
    extension is imported with its directory on `sys.path` and may import a sibling — a helper
    module `kanso.ext` does not load as an extension of its own — from there. `name` is the
    extension being imported, which every extension of the directory shares the note with."""
    del name
    _LOADED_EXTENSIONS.setdefault(directory, _stamp(Path(directory)))


def runner(extensions: Sequence[tuple[str, str]] = ()) -> str | None:
    """A digest of what turns a card's request into its run besides the request — this
    package's files, the distributions installed beside it, the interpreter, the machine and
    the files of the directories `extensions` were imported from, each a directory and a module
    name as `kanso.ext.imported` answers them — or `None` when the disk no longer holds what
    this process loaded, or cannot be read."""
    package = _stamp(_PACKAGE)
    sites = _sites(_INSTALL_DIRS)
    if package is None or package != _LOADED_PACKAGE or sites is None or sites != _LOADED_SITES:
        return None
    parts = [sys.version, platform.machine(), _content(_PACKAGE, package), _installed(sites)]
    for directory in dict.fromkeys(directory for directory, _name in extensions):
        held = _stamp(Path(directory))
        if held is None or _LOADED_EXTENSIONS.get(directory) != held:
            return None
        parts.append(_content(Path(directory), held))
    if None in parts:
        return None
    digest = sha256()
    for part in parts:
        digest.update(str(part).encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _content(root: Path, stamp: _Stamp) -> str | None:
    """The digest of the files `stamp` lists, each by its path under `root` and its bytes;
    read once per stamp, and `None` when one cannot be read."""
    key = (root, stamp)
    if key not in _CONTENTS:
        digest = sha256()
        try:
            for relative, *_held in stamp:
                digest.update(relative.encode("utf-8"))
                digest.update(b"\0")
                digest.update((root / relative).read_bytes())
        except OSError:
            return None
        _CONTENTS[key] = digest.hexdigest()
    return _CONTENTS[key]


def _installed(sites: _Sites) -> str | None:
    """The digest of every distribution installed in the directories `sites` names, by name and
    version, read again only when their metadata moved; `None` when it cannot be read. A
    distribution whose metadata is not there yet, as one an install is writing, is read as one
    with neither, rather than raised into the lane."""
    if sites not in _INSTALLED:
        try:
            named = sorted(
                (
                    str(found.metadata.get("Name") or "").lower(),
                    str(found.metadata.get("Version") or ""),
                )
                for found in metadata.distributions(path=[directory for directory, _held in sites])
            )
        except OSError:
            return None
        text = "\n".join(f"{name}=={version}" for name, version in named)
        _INSTALLED[sites] = sha256(text.encode("utf-8")).hexdigest()
    return _INSTALLED[sites]
