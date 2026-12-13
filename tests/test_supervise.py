"""What a watched child does for itself: end when its parent goes, and load the code it was
handed — the card's child and the forecaster's alike, from one module that imports no engine."""

from __future__ import annotations

import subprocess
import sys
from hashlib import sha256

import pytest

from kanso import supervise
from kanso.nautilus import backtest


def test_the_watch_and_the_loader_import_nothing_but_the_standard_library() -> None:
    """The forecaster's child ends with its parent and loads its file through this module, and
    imports no engine: neither may this."""
    script = (
        "import sys, kanso.supervise\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in "
        "('nautilus_trader', 'numpy', 'pydantic', 'yaml', 'msgspec') or "
        "(m.startswith('kanso.') and m != 'kanso.supervise'))\n"
        "assert not loaded, loaded\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_the_card_runner_keeps_the_names_it_had() -> None:
    """The runner reads them back from here: one watch and one loader, the same objects."""
    assert backtest.end_with is supervise.end_with
    assert backtest._module is supervise.module_of
    assert (backtest.ORPHANED, backtest.PARENT_POLL_S) == (3, 0.5)
    assert (supervise.ORPHANED, supervise.PARENT_POLL_S) == (3, 0.5)


def test_a_child_ends_itself_once_its_parent_is_gone(monkeypatch: pytest.MonkeyPatch) -> None:
    parents = iter([4242, 4242, 1])
    slept: list[float] = []
    ended: list[int] = []
    monkeypatch.setattr(supervise.os, "getppid", lambda: next(parents))
    monkeypatch.setattr(supervise.time, "sleep", slept.append)
    monkeypatch.setattr(supervise.os, "_exit", ended.append)

    supervise.end_with(4242)

    assert slept == [supervise.PARENT_POLL_S] * 2
    assert ended == [supervise.ORPHANED]


def test_a_file_is_loaded_under_its_sha_with_its_annotations_as_strings() -> None:
    """Compiled under this module's postponed annotations, as every loaded file always was: the
    integrity scan's account of string annotations rests on it."""
    source = b"def f(x: int) -> undefined_name:\n    return x\nSEEN = __name__\n"
    module = supervise.module_of(source, "forecast")
    name = f"kanso_forecast_{sha256(source).hexdigest()[:12]}"
    assert name == module.SEEN
    assert sys.modules[name] is module
    assert module.__file__ == "<forecast>"
    assert module.f.__annotations__ == {"x": "int", "return": "undefined_name"}
