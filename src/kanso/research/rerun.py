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
text, and the runner names a strategy's module after the digest of its bytes, so in the
name of their module as well. A strategy reaches each of those only by naming it: a
docstring by `__doc__`; its own text and lines through `inspect`, `linecache`, `traceback`,
a frame or a code object; its module's name by `__name__`, `__module__`, `__spec__`,
`__loader__` or `__file__`. Many of those routes are refused by `strategy_integrity` already.
`SELF_READING` names all of them, and a file that names any of them, as a name, an
attribute, an import or a word inside a string it keeps, has no fingerprint and is always
replayed.

The failure the rule is built against is one fingerprint for two files that trade
differently, which would judge a new book on another book's run. The price it accepts is
the converse, two fingerprints for two files that trade alike, and that is every respelling
but the four above: a renamed variable, two assignments swapped, a helper inlined, a
threshold no point crosses. One route stays open, and it is stated rather than closed: the
`repr` of a class or a function carries its module's name, so a strategy whose orders
depend on the text of its own class's `repr`, reached without naming any word of
`SELF_READING`, would read two names where one fingerprint says one program. Nothing in the
engine's fill path reads a module's name; the engine's own use of it is the importable path
a configuration carries, which a backtest never imports.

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
did not write — while their metrics agree. So a stored run is another card's run only when
the runner that built it is this one, and the card that stored it says which
(`records.record_runner`). The digest is cached against the files' sizes and modification
times and the modification times of the directories distributions are installed in, so an
install or an edit between two cards moves it and a card that changes nothing pays a stat of
each file rather than a read.
"""

from __future__ import annotations

import ast
import os
import platform
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from hashlib import sha256
from importlib import metadata
from pathlib import Path
from typing import Final

import kanso

__all__ = ["SELF_READING", "fingerprint", "runner", "stored"]

SELF_READING: Final = frozenset(
    {
        # A docstring, which `fingerprint` drops.
        "__doc__",
        # The module's name, which the runner takes from the digest of the file's bytes.
        "__name__",
        "__module__",
        "__spec__",
        "__loader__",
        "__file__",
        # The file's own text and line numbers.
        "inspect",
        "linecache",
        "traceback",
        "tokenize",
        "dis",
        "pydoc",
        "warnings",
        "sys",
        "__code__",
        "__traceback__",
        "co_filename",
        "co_firstlineno",
        "co_lines",
        "co_positions",
        "co_linetable",
        "co_lnotab",
        "f_back",
        "f_code",
        "f_lasti",
        "f_lineno",
        "f_trace",
        "tb_frame",
        "tb_lasti",
        "tb_lineno",
        "tb_next",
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
"""The words by which a file reads what `fingerprint` does not keep: its docstrings, its text,
its line numbers and the name the runner gives its module. A file naming one is always run."""

_WORD: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

_FINGERPRINTS: dict[str, str | None] = {}
"""Fingerprints by the sha256 of the bytes they were read from: a pure function of the bytes
and the interpreter, so a process computes each once."""


def fingerprint(source: bytes) -> str | None:
    """The program `source` is: the digest of its syntax tree without its bare string
    statements, or `None` when it does not parse or names a word of `SELF_READING`."""
    return stored(sha256(source).hexdigest(), lambda: source)


def stored(sha: str, read: Callable[[], bytes]) -> str | None:
    """The fingerprint of the bytes whose sha256 is `sha`, read by `read` only the first time
    this process is asked: a blob's sha is that digest, so a stored file is parsed once."""
    if sha not in _FINGERPRINTS:
        _FINGERPRINTS[sha] = _fingerprint(read())
    return _FINGERPRINTS[sha]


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
    if any(word in SELF_READING for word in _words(tree)):
        return None
    return sha256(ast.dump(tree).encode("utf-8")).hexdigest()


def _bare_string(statement: ast.stmt) -> bool:
    """A statement that is a string and nothing else: a docstring, or one that compiles to
    nothing at all."""
    return (
        isinstance(statement, ast.Expr)
        and isinstance(statement.value, ast.Constant)
        and isinstance(statement.value.value, str)
    )


def _words(tree: ast.AST) -> Iterator[str]:
    """Every identifier the tree names, and every word inside a string it keeps."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            yield node.id
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.alias):
            yield from node.name.split(".")
            if node.asname is not None:
                yield node.asname
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield from _WORD.findall(node.value)


# --- the runner --------------------------------------------------------------

_TREES: dict[Path, tuple[tuple[tuple[str, int, int], ...], str]] = {}
_INSTALLED: list[tuple[tuple[tuple[str, int], ...], str]] = []


def runner(extensions: Sequence[tuple[str, str]] = ()) -> str:
    """A digest of what turns a card's request into its run besides the request: this
    package's files, the distributions installed beside it, the interpreter, the machine,
    and the files of `extensions`, each a directory and a module name as
    `kanso.ext.imported` answers them."""
    digest = sha256()
    for part in (
        sys.version,
        platform.machine(),
        _tree(Path(kanso.__file__).parent),
        _installed(),
        *(_extension(directory, name) for directory, name in extensions),
    ):
        digest.update(part.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def _extension(directory: str, name: str) -> str:
    """An extension's files: its package directory, or its single module."""
    base = Path(directory)
    return _tree(base / name) + _tree(base / f"{name}.py")


def _tree(root: Path) -> str:
    """The digest of every file under `root`, or `root` itself when it is a file, by path and
    bytes; computed again only when a file's size or modification time moved."""
    stamp = tuple(sorted(_files(str(root), "")))
    held = _TREES.get(root)
    if held is not None and held[0] == stamp:
        return held[1]
    digest = sha256()
    for relative, _size, _mtime in stamp:
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update((root / relative if relative else root).read_bytes())
    _TREES[root] = (stamp, digest.hexdigest())
    return _TREES[root][1]


def _files(path: str, relative: str) -> Iterator[tuple[str, int, int]]:
    """Each file under `path` by its path relative to the root, with its size and modification
    time; `path` itself when it is a file, and nothing under a `__pycache__`, which the
    interpreter writes."""
    if os.path.isfile(path):
        stat = os.stat(path)
        yield relative, stat.st_size, stat.st_mtime_ns
        return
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
                yield inner, stat.st_size, stat.st_mtime_ns


def _installed() -> str:
    """The digest of every installed distribution by name and version, computed again only
    when a directory on `sys.path` was modified, which an install or a removal does."""
    stamp = tuple(
        (entry, os.stat(entry).st_mtime_ns) for entry in sys.path if entry and os.path.isdir(entry)
    )
    if _INSTALLED and _INSTALLED[0][0] == stamp:
        return _INSTALLED[0][1]
    named = sorted(
        (str(found.metadata["Name"]).lower(), found.version) for found in metadata.distributions()
    )
    digest = sha256("\n".join(f"{name}=={version}" for name, version in named).encode("utf-8"))
    _INSTALLED[:] = [(stamp, digest.hexdigest())]
    return _INSTALLED[0][1]
