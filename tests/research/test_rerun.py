"""One program, two spellings; two programs, one character apart; and the runner's digest."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import kanso
from kanso.research import rerun

from .conftest import FLAT, RAISING, REVERTING, WEAK

RESPELT = b'''
from kanso.nautilus.strategy import (
    KansoConfig,
    KansoStrategy,
)


class Config(KansoConfig):
    """The order size, and nothing else."""
    notional: float = 5000.0  # a fixed clip


class Strategy(KansoStrategy):
    """Waits for two falls, buys, and waits for two rises to sell.

    A docstring may mention inspect, __doc__ or traceback: it is dropped before anything
    is read for a word, because nothing can read it except by naming `__doc__`."""

    config_cls = Config

    def on_start(self) -> None:
        self.closes = []
        "a string statement compiles to nothing"
        self.long = False

    def on_bar(self, bar) -> None:
        self.closes.append(float(bar.close))
        if len(self.closes) < 3:
            return  # not enough history yet
        first, second, third = self.closes[-3:]
        if (first > second > third) and not self.long:
            self.submit_entry(
                bar.bar_type.instrument_id,
                'BUY',
                notional=self.kanso_config.notional,
            )
            self.long = True
        elif first < second < third and self.long:
            self.submit_exit(bar.bar_type.instrument_id)
            self.long = False
'''
"""`REVERTING` with every difference a compiler drops: imports wrapped, a literal respelt
(`5_000.0` as `5000.0`), quotes swapped, parentheses added, comments, docstrings changed and a
bare string statement inserted."""


def test_comments_layout_docstrings_and_string_statements_are_one_program() -> None:
    assert RESPELT != REVERTING
    assert rerun.fingerprint(RESPELT) == rerun.fingerprint(REVERTING) is not None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"first > second > third", b"first >= second > third"),
        (b"first > second > third", b"first < second < third"),
        (b"< 3:", b"< 4:"),
        (b"5_000.0", b"5_001.0"),
        (b"5_000.0", b"5_000"),
        (b'"BUY"', b'"SELL"'),
        (b"self.closes[-3:]", b"self.closes[-4:-1]"),
        (b"and not self.long", b"or not self.long"),
        (b"self.long = True", b"self.long = 1"),
    ],
)
def test_bytes_a_character_apart_that_trade_differently_are_two_programs(
    old: bytes, new: bytes
) -> None:
    """A constant, an operator, an int for a float and a string an order is sent with are all
    part of the program; only a string that is a statement of its own is dropped."""
    changed = REVERTING.replace(old, new, 1)
    assert changed != REVERTING
    assert rerun.fingerprint(changed) is not None
    assert rerun.fingerprint(changed) != rerun.fingerprint(REVERTING)


def test_the_suite_s_strategies_are_each_their_own_program() -> None:
    found = {rerun.fingerprint(source) for source in (FLAT, REVERTING, WEAK, RAISING)}
    assert len(found) == 4 and None not in found


@pytest.mark.parametrize(
    "line",
    [
        "self.tag = __doc__",
        "self.tag = type(self).__module__",
        "self.tag = __name__",
        "self.tag = __file__",
        "self.tag = '{0.__doc__}'.format(self)",
        "self.tag = str(self.on_bar.__code__.co_firstlineno)",
    ],
)
def test_a_file_that_can_read_its_own_text_has_no_program(line: str) -> None:
    """Its docstrings, its line numbers and the name the runner gives its module are what two
    files of one fingerprint differ in, so a file naming a route to one is always replayed."""
    reading = REVERTING.replace(
        b"        self.long = False\n\n    def on_bar",
        f"        self.long = False\n        {line}\n\n    def on_bar".encode(),
        1,
    )
    assert reading != REVERTING
    assert rerun.fingerprint(reading) is None


@pytest.mark.parametrize(
    "header",
    [
        "import inspect",
        "from dataclasses import inspect",
        "import traceback as tb",
        "from math import pi as __doc__",
    ],
)
def test_a_file_importing_a_reader_of_source_text_has_no_program(header: str) -> None:
    """`from dataclasses import inspect` is the `inspect` module, which the integrity scan's
    allow-list passes (`kanso.criteria.integrity`, *What the scan does not see*)."""
    assert rerun.fingerprint(f"{header}\n".encode() + REVERTING) is None


def test_a_file_that_does_not_parse_has_no_program() -> None:
    assert rerun.fingerprint(b"def broken(:\n") is None
    assert rerun.fingerprint(b"x = 1\x00\n") is None


def test_a_body_that_was_only_a_string_is_still_a_body() -> None:
    """`class A: "doc"` and `class A: pass` are one class; neither is `class A: x = 1`."""
    assert rerun.fingerprint(b'class A:\n    "doc"\n') == rerun.fingerprint(b"class A:\n    pass\n")
    assert rerun.fingerprint(b"class A:\n    pass\n") != rerun.fingerprint(b"class A:\n    x = 1\n")


def test_a_stored_file_is_read_once() -> None:
    reads: list[int] = []

    def read() -> bytes:
        reads.append(1)
        return WEAK

    sha = "f" * 64
    assert rerun.stored(sha, read) == rerun.fingerprint(WEAK)
    assert rerun.stored(sha, read) == rerun.fingerprint(WEAK)
    assert reads == [1]


_COMMENT = st.text(alphabet="abcdefghij klmnop,.;:-", max_size=20)


@settings(max_examples=50, deadline=None)
@given(
    comments=st.lists(st.tuples(st.integers(min_value=0, max_value=60), _COMMENT), max_size=8),
    blank=st.integers(min_value=0, max_value=3),
)
def test_comments_and_blank_lines_anywhere_never_move_the_program(
    comments: list[tuple[int, str]], blank: int
) -> None:
    lines = REVERTING.decode().splitlines()
    for at, text in comments:
        index = at % max(1, len(lines))
        lines[index] = f"{lines[index]}  # {text}" if lines[index].strip() else f"# {text}"
    source = ("\n" * blank + "\n".join(lines) + "\n").encode()
    assert rerun.fingerprint(source) == rerun.fingerprint(REVERTING)


_NUMBER = re.compile(rb"(?<![\w.])\d[\d_]*(?:\.\d+)?")


@settings(max_examples=50, deadline=None)
@given(data=st.data())
def test_any_number_the_file_holds_moved_is_another_program(data: st.DataObject) -> None:
    found = list(_NUMBER.finditer(REVERTING))
    match = data.draw(st.sampled_from(found))
    old = float(match.group().replace(b"_", b""))
    new = data.draw(st.integers(min_value=0, max_value=10_000).filter(lambda value: value != old))
    changed = REVERTING[: match.start()] + str(new).encode() + REVERTING[match.end() :]
    assert rerun.fingerprint(changed) not in (None, rerun.fingerprint(REVERTING))


# --- the runner ---------------------------------------------------------------


def _package(root: Path) -> Path:
    package = root / "kanso"
    (package / "sub").mkdir(parents=True)
    (package / "__init__.py").write_text("VERSION = 1\n")
    (package / "sub" / "leaf.py").write_text("X = 1\n")
    (package / "__pycache__").mkdir()
    (package / "__pycache__" / "leaf.cpython-312.pyc").write_bytes(b"compiled")
    return package


def _touch(path: Path, text: str) -> None:
    """Write `text` and move the file's modification time, as any editor or install does."""
    before = path.stat().st_mtime_ns
    path.write_text(text)
    os.utime(path, ns=(before + 1_000_000_000, before + 1_000_000_000))


def test_the_runner_moves_with_a_file_of_the_package_and_with_nothing_the_interpreter_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A criteria version does not move between two development builds of one version; this
    does, with any file of the package."""
    package = _package(tmp_path)
    monkeypatch.setattr(kanso, "__file__", str(package / "__init__.py"))
    first = rerun.runner()
    assert rerun.runner() == first, "nothing moved, so nothing is read again"

    (package / "__pycache__" / "leaf.cpython-312.pyc").write_bytes(b"compiled again")
    assert rerun.runner() == first

    _touch(package / "sub" / "leaf.py", "X = 2\n")
    assert rerun.runner() != first


def test_the_runner_moves_with_an_extension_the_card_child_imports(tmp_path: Path) -> None:
    """A package extension and a single-module one, as `kanso.ext.sources` names them."""
    (tmp_path / "pkg_ext").mkdir()
    (tmp_path / "pkg_ext" / "__init__.py").write_text("PROVIDES = {}\n")
    (tmp_path / "mod_ext.py").write_text("PROVIDES = {}\n")
    found = ((str(tmp_path), "pkg_ext"), (str(tmp_path), "mod_ext"))
    first = rerun.runner(found)
    assert first != rerun.runner(), "an extension is part of what runs"

    _touch(tmp_path / "mod_ext.py", "PROVIDES = {'data_types': []}\n")
    second = rerun.runner(found)
    assert second != first

    _touch(tmp_path / "pkg_ext" / "__init__.py", "PROVIDES = {'loaders': []}\n")
    assert rerun.runner(found) not in (first, second)


def test_the_runner_moves_with_what_is_installed_beside_the_package(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An install or a removal modifies a directory on `sys.path`, which is when the
    distributions are read again."""
    site = tmp_path / "site"
    site.mkdir()
    monkeypatch.setattr(sys, "path", [str(site), ""])
    installed = [SimpleNamespace(metadata={"Name": "nautilus_trader"}, version="1.231.0")]
    monkeypatch.setattr(rerun.metadata, "distributions", lambda: list(installed))
    first = rerun.runner()
    installed[0] = SimpleNamespace(metadata={"Name": "nautilus_trader"}, version="1.231.1")
    assert rerun.runner() == first, "no directory on the path moved"

    (site / "nautilus_trader-1.231.1.dist-info").mkdir()
    stamp = site.stat().st_mtime_ns + 1_000_000_000
    os.utime(site, ns=(stamp, stamp))
    assert rerun.runner() != first
