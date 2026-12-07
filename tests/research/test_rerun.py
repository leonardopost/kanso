"""One program, two spellings; two programs, one character apart; and the runner's digest."""

from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kanso import rerun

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
        "self.tag = type(self).__firstlineno__",
        "self.tag = type(self).__static_attributes__",
        "self.tag = self.on_bar.__wrapped__",
        "self.tag = (lambda: (yield 1))().gi_code.co_consts",
        "self.tag = dict(__doc__=1)",
        "self.tag = [c for c in [self] if c.f_lineno]",
        "match self:\n            case object(__doc__=d):\n                self.tag = d",
    ],
)
def test_a_file_that_can_read_its_own_text_has_no_program(line: str) -> None:
    """Its docstrings, its line numbers and the name the runner gives its module are what two
    files of one fingerprint differ in, so a file naming a route to one — any dunder but a
    protocol method, a frame's or a code object's attribute, a class pattern's keyword — is
    always replayed. The last three before the pattern are the reviewer's probes of #200: a
    generator's code object reaches a docstring as `co_consts[0]`, and a class's
    `__firstlineno__` (3.13) is a line number."""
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
        "from numpy import info",
        "import numpy as np\nhelp_text = np.source",
        "import numpy\nshown = numpy.lib.info",
        "from numpy import lib\nshown = lib.info",
        "shown = help",
        "path = Strategy.fully_qualified_name()",
        "path = Strategy.to_importable_config",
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


def test_protocol_methods_and_a_variable_spelt_like_a_code_attribute_keep_the_program() -> None:
    """`__init__` is the one dunder the stored strategies name by the thousand; a protocol
    method says how a class behaves and reads nothing of the file's text. A name of a
    strategy's own may start like a code object's attribute; read off an object, it may not."""
    defined = (
        b"class A:\n    __slots__ = ('x',)\n    def __init__(self):\n        self.x = 1\n"
        b"    def __eq__(self, other):\n        return True\n"
    )
    assert rerun.fingerprint(defined) is not None
    assert rerun.fingerprint(b"co_cap = 1\nf_cap = co_cap\n") is not None
    assert rerun.fingerprint(b"x = object().co_cap\n") is None


def test_numpy_s_writers_of_a_docstring_are_self_reading_and_a_logger_s_info_is_not() -> None:
    """The reviewer's probe of #200: `numpy.info(S, output=w)` writes a class's docstring to a
    writer the strategy holds, so a file naming it is replayed; the engine's `self.log.info`
    is a logging call and keeps the program, and so does the rest of numpy."""
    probe = (
        b"import numpy\n\n\nclass W:\n    def write(self, s):\n        pass\n\n\n"
        b'class S:\n    "a"\n\n    def f(self):\n        numpy.info(S, output=W())\n'
    )
    assert rerun.fingerprint(probe) is None
    assert rerun.fingerprint(probe.replace(b"numpy.info", b"numpy.mean")) is not None
    logs = REVERTING.replace(
        b"        self.long = False\n\n    def on_bar",
        b"        self.long = False\n        self.log.info('started')\n\n    def on_bar",
        1,
    )
    assert logs != REVERTING
    assert rerun.fingerprint(logs) is not None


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


def _loaded_from(package: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make `package` the one this process loaded, as `kanso.rerun` notes it at import."""
    monkeypatch.setattr(rerun, "_PACKAGE", package)
    monkeypatch.setattr(rerun, "_LOADED_PACKAGE", rerun._stamp(package))


def test_the_runner_is_what_the_process_loaded_and_none_once_the_disk_differs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lane runs the parent half of every card with the code it loaded when it started, so a
    package changed under it — an upgrade, an editable install updated in place — leaves it no
    runner to vouch with until it starts again; nothing the interpreter writes moves it."""
    package = _package(tmp_path)
    _loaded_from(package, monkeypatch)
    first = rerun.runner()
    assert first is not None and rerun.runner() == first

    (package / "__pycache__" / "leaf.cpython-312.pyc").write_bytes(b"compiled again")
    assert rerun.runner() == first

    _touch(package / "sub" / "leaf.py", "X = 2\n")
    assert rerun.runner() is None, "the disk is not what this process loaded"
    _loaded_from(package, monkeypatch)
    assert rerun.runner() not in (None, first), "a process that loaded it vouches anew"

    (package / "sub" / "new.py").write_text("Y = 1\n")
    assert rerun.runner() is None, "a file added is a change too"


def test_an_edit_in_place_whose_modification_time_was_set_back_still_moves_the_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reviewer's probe of #200: the same size, the same inode, the modification time put
    back. Only the change time says the bytes moved, and no tool can set it back."""
    package = _package(tmp_path)
    leaf = package / "sub" / "leaf.py"
    before = leaf.stat()
    _loaded_from(package, monkeypatch)
    assert rerun.runner() is not None
    time.sleep(0.01)
    with leaf.open("r+b") as handle:
        handle.write(b"X = 7\n")
    os.utime(leaf, ns=(before.st_atime_ns, before.st_mtime_ns))
    after = leaf.stat()
    assert (after.st_size, after.st_ino, after.st_mtime_ns) == (
        before.st_size,
        before.st_ino,
        before.st_mtime_ns,
    )
    assert rerun.runner() is None


def test_the_runner_answers_for_an_extension_only_as_this_process_imported_it(
    tmp_path: Path,
) -> None:
    """A package extension and a single-module one, as `kanso.ext.sources` names them: each is
    noted as `kanso.ext` imports it, and an extension never noted, or edited since, leaves no
    runner."""
    (tmp_path / "pkg_ext").mkdir()
    (tmp_path / "pkg_ext" / "__init__.py").write_text("PROVIDES = {}\n")
    (tmp_path / "mod_ext.py").write_text("PROVIDES = {}\n")
    found = ((str(tmp_path), "pkg_ext"), (str(tmp_path), "mod_ext"))
    assert rerun.runner(found) is None, "never imported here, so never noted"

    for directory, name in found:
        rerun.loaded(directory, name)
    first = rerun.runner(found)
    assert first is not None and first != rerun.runner(), "an extension is part of what runs"

    _touch(tmp_path / "mod_ext.py", "PROVIDES = {'data_types': []}\n")
    assert rerun.runner(found) is None
    assert rerun.runner(found[:1]) is None, "one directory, so one note for both"


def test_a_helper_an_extension_imports_from_its_directory_is_part_of_the_runner(
    tmp_path: Path,
) -> None:
    """The reviewer's finding on #200: a sibling module an extension imports from its
    directory, which `kanso.ext` does not load as an extension of its own, was in no stamp."""
    (tmp_path / "pkg_ext").mkdir()
    (tmp_path / "pkg_ext" / "__init__.py").write_text("from _common import X\n")
    (tmp_path / "_common.py").write_text("X = 1\n")
    found = ((str(tmp_path), "pkg_ext"),)
    rerun.loaded(str(tmp_path), "pkg_ext")
    assert rerun.runner(found) is not None

    _touch(tmp_path / "_common.py", "X = 2\n")
    assert rerun.runner(found) is None


@pytest.mark.filterwarnings("error")
def test_the_runner_is_none_once_an_install_moves_what_a_directory_on_the_path_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every directory on `sys.path` that holds a distribution's metadata is noted by that
    metadata: an install moves it, and a `__pycache__` the interpreter writes beside it does
    not; a directory holding none, as a project's root, is not one of them."""
    site, root = tmp_path / "site", tmp_path / "root"
    site.mkdir()
    root.mkdir()
    (site / "numpy-2.5.2.dist-info").mkdir()
    monkeypatch.setattr(sys, "path", [str(root), str(site), str(tmp_path / "gone")])
    assert rerun._install_dirs() == (str(site),)
    monkeypatch.setattr(rerun, "_INSTALL_DIRS", (str(site),))
    monkeypatch.setattr(rerun, "_LOADED_SITES", rerun._sites((str(site),)))
    assert rerun.runner() is not None

    (site / "__pycache__").mkdir()
    (root / ".coverage.host.1").write_text("")
    assert rerun.runner() is not None

    (site / "nautilus_trader-1.231.1.dist-info").mkdir()
    assert rerun.runner() is None
    assert rerun._sites((str(tmp_path / "gone"),)) is None
    assert rerun._stamp(tmp_path / "gone") == (), "an extensions directory not there holds none"


def test_the_distributions_installed_are_part_of_the_runner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    installed = [SimpleNamespace(metadata={"Name": "nautilus_trader", "Version": "1.231.0"})]
    monkeypatch.setattr(rerun.metadata, "distributions", lambda path: list(installed))
    held: tuple[tuple[str, tuple[tuple[str, int, int, int], ...]], ...] = (("a", ()),)
    first = rerun._installed(held)
    installed[0] = SimpleNamespace(metadata={"Name": "nautilus_trader", "Version": "1.231.1"})
    assert rerun._installed(held) == first, "read again only when the metadata moved"
    assert rerun._installed((("a", (("x.dist-info", 1, 1, 1),)),)) != first

    def unreadable(path: object) -> list[object]:
        raise PermissionError("an install directory being rewritten")

    monkeypatch.setattr(rerun.metadata, "distributions", unreadable)
    assert rerun._installed((("b", ()),)) is None


def test_a_tree_an_install_is_replacing_leaves_no_runner(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A file listed and gone before it is read, or a directory that cannot be read, raises
    nothing into the lane: there is no runner, and the card is replayed."""
    package = _package(tmp_path)
    stamp = rerun._stamp(package)
    assert stamp is not None
    (package / "sub" / "leaf.py").unlink()
    assert rerun._content(package, stamp) is None

    (package / "sub").chmod(0)
    try:
        assert rerun._stamp(package) is None
        _loaded_from(package, monkeypatch)
        assert rerun.runner() is None
    finally:
        (package / "sub").chmod(0o755)
    _loaded_from(package, monkeypatch)
    monkeypatch.setattr(rerun, "_content", lambda root, stamp: None)
    assert rerun.runner() is None, "a file whose stat held and whose bytes could not be read"
