"""Strategies: what a certificate composes into.

A hypothesis that survives its embargo becomes a version of a strategy. The construct
decides the shape — a sleeve is version 1 of a new strategy or version n+1 of its own, an
attached construct is its host's next version — and composition records it in
`strategies/<id>/strategy.yaml`, with what it was certified under. A version names the
certified bytes by their digest, which the state store holds; nothing is generated beside it
and nothing runs it again. kanso deploys nothing: what an operator does with a version beyond
that is theirs.
"""

from __future__ import annotations

from kanso.strategy.composition import COMPOSED, compose
from kanso.strategy.files import (
    IMPL,
    STRATEGIES,
    STRATEGY_FILE,
    read,
    require,
    strategies,
    strategy_dir,
    strategy_file,
)

__all__ = [
    "COMPOSED",
    "IMPL",
    "STRATEGIES",
    "STRATEGY_FILE",
    "compose",
    "read",
    "require",
    "strategies",
    "strategy_dir",
    "strategy_file",
]
