"""What every watched child does for itself, with no engine import: end when its parent goes,
and load the code it was handed.

A child a lane watches — a card, a stall's certification, a monitor's demotion, a forecaster —
leads a session of its own, so that its watcher can kill it without killing the lane; which also
means the lane cannot take it down by dying (`end_with`). And a child that runs an author's file
loads it from the bytes it was handed rather than from a path, under a name made of their digest
(`module_of`). Both live here rather than in `kanso.nautilus.backtest` because a forecaster's child
never imports the engine, and that module imports it before anything else; `backtest` imports
them back, so a card's child does exactly what it did.

This module imports the standard library alone, and nothing of kanso or of the engine.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from types import ModuleType
from typing import Final

PARENT_POLL_S: Final = 0.5
"""How often a card asks whether the process that started it is still its parent."""

ORPHANED: Final = 3
"""The status a card exits with when it ended itself because the lane that started it was
gone; nothing reads it, since whatever would have read it is what went."""


def end_with(parent: int) -> None:
    """In a card, a stall's certification or a forecaster's child: end the process the moment
    `parent` is no longer the one it answers to.

    A card leads its own session so that its watcher can kill it without killing the lane,
    which also means the lane cannot take it down by dying: a lane killed outright — by the
    daemon after its grace, by `research stop`'s last resort, by the kernel — leaves the
    card running, unbudgeted, with its result going nowhere. The kernel hands an orphan to
    another parent, so the card asks every `PARENT_POLL_S` whose child it is, and exits the
    moment the answer is not the lane that started it — including at once, when the lane
    was gone before the card began. It exits without cleaning up, because nothing is left
    to read what it would have written. A certification child is watched by its lane the
    same way and ends itself the same way (`kanso.certify.child`), and so is a forecaster's
    (`kanso.forecast.child`).
    """
    while os.getppid() == parent:
        time.sleep(PARENT_POLL_S)
    os._exit(ORPHANED)


def module_of(source: bytes, kind: str) -> ModuleType:
    """The bytes of a strategy file as a module, named after the digest of those bytes, and
    compiled under `<kind>`.

    Naming by digest means the same file loaded twice is one entry rather than one per
    run, and two different files never collide however they are spelled. The source is
    compiled under the future features of this module, `annotations` among them, so every
    annotation the file writes is held as the string it was written as and evaluated by
    nothing that loads it.
    """
    name = f"kanso_{kind}_{hashlib.sha256(source).hexdigest()[:12]}"
    module = ModuleType(name)
    module.__file__ = f"<{kind}>"
    sys.modules[name] = module
    exec(compile(source, module.__file__, "exec"), module.__dict__)
    return module


__all__ = ["ORPHANED", "PARENT_POLL_S", "end_with", "module_of"]
