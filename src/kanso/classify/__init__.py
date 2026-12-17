"""Classification: what a hypothesis is, and the catalogue of what it could be.

The construct catalogue is this package's public interface. `Construct` is the contract an
implementation satisfies, shipped or provided by a workspace extension; `constructs`,
`catalogue` and `get` are how the rest of kanso reaches them.
"""

from __future__ import annotations

# The package of shipped implementations is named as the catalogue's `constructs` is, and a
# package is bound on its parent the first time it loads. Loading it here, before the function is
# bound, leaves `kanso.classify.constructs` the function whatever imports one of its modules later.
from kanso.classify import constructs as _shipped  # noqa: F401
from kanso.classify.construct import (
    Attached,
    Base,
    Catalogue,
    Construct,
    Entry,
    Harness,
    HostRef,
    Seam,
    Shadow,
    Sleeve,
    catalogue,
    constructs,
    get,
    run_key,
)

__all__ = [
    "Attached",
    "Base",
    "Catalogue",
    "Construct",
    "Entry",
    "Harness",
    "HostRef",
    "Seam",
    "Shadow",
    "Sleeve",
    "catalogue",
    "constructs",
    "get",
    "run_key",
]
