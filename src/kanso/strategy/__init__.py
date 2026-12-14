"""Strategies: what a certificate composes into, and the one implementation it runs.

A hypothesis that survives its embargo becomes a version of a strategy. The construct
decides the shape — a sleeve is version 1 of a new strategy or version n+1 of its own, an
attached construct is its host's next version — and composition writes it:
`strategies/<id>/strategy.yaml` lists the versions, `strategies/<id>/impl/<version>/`
holds a verbatim copy of every certified source beside a manifest naming the classes and
the configuration each is built with.

That directory is the whole of what a replay loads. A backtest and a replay resolve the same
`module:Class` pairs out of the same files, so the thing that was certified and the thing
that is replayed cannot be two different programs. kanso deploys nothing: what an operator
does with a version beyond that is theirs.
"""

from __future__ import annotations

from kanso.strategy.composition import (
    COMPOSED,
    REPLICATIONS,
    compose,
    expectation,
    strategy_id_of,
)
from kanso.strategy.files import (
    IMPL,
    STRATEGIES,
    STRATEGY_FILE,
    impl_dir,
    read,
    require,
    strategies,
    strategy_dir,
    strategy_file,
)
from kanso.strategy.impl import (
    MANIFEST_FILE,
    Built,
    Component,
    ImplManifest,
    Loaded,
    load,
    manifest_file,
    read_manifest,
    sources,
)

__all__ = [
    "COMPOSED",
    "IMPL",
    "MANIFEST_FILE",
    "REPLICATIONS",
    "STRATEGIES",
    "STRATEGY_FILE",
    "Built",
    "Component",
    "ImplManifest",
    "Loaded",
    "compose",
    "expectation",
    "impl_dir",
    "load",
    "manifest_file",
    "read",
    "read_manifest",
    "require",
    "sources",
    "strategies",
    "strategy_dir",
    "strategy_file",
    "strategy_id_of",
]
