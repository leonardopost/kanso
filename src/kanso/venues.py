"""The operator's venue overrides: `venues.<MIC>` in `portfolio.yaml`.

Research resolves every venue's model through layers (`kanso.hyp.validate.venue_models`):
the `[research]` account and currency, the configured broker's declaration, the operator's
entry for the venue here, then the hypothesis's own costs. This module reads the third
layer, for the hypothesis validator, a screen's hurdle and `kanso doctor` alike, so the
three cannot read it differently. Each entry it returns is digested into the venue model a
card is measured under, which is why it is a research input and lives apart from anything
that deploys.

A workspace with no `portfolio.yaml`, or one whose file has no `venues` key, has no
overrides: it inherits every venue from its broker, so the absence is an answer here rather
than a refusal.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from kanso.schemas import Portfolio, VenueOverride, load_yaml

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from pathlib import Path

    from kanso.workspace import Workspace

__all__ = ["PORTFOLIO_FILE", "portfolio_file", "venue_overrides"]

PORTFOLIO_FILE: Final = "portfolio.yaml"
"""The workspace file the operator's `venues.<MIC>` entries are written in; `init` writes it."""


def portfolio_file(ws: Workspace) -> Path:
    """Where this workspace's venue overrides are written."""
    return ws.path(PORTFOLIO_FILE)


def venue_overrides(ws: Workspace) -> dict[str, VenueOverride]:
    """The operator's `venues.<MIC>` entries, or none when the file or the key is absent."""
    path = portfolio_file(ws)
    if not path.is_file():
        return {}
    return dict(load_yaml(Portfolio, path).venues or {})
