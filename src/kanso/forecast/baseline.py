"""A forecast's baseline: the strongest naive on its research window, the bar a forecaster
must beat there.

`research` reads a registered forecast as it is pinned, checks its block against the
workspace as `kanso hyp validate` does (`kanso.hyp.validate.check_forecast`), and builds the
decision panel and the reference of its research window — the window `stage_of` names
research, and no other, so the certification window is never read here — under the loss of
its objective, on `[research] folds` spans (`kanso.forecast.panel`,
`kanso.forecast.reference`). Nothing is stored: the reference a run is scored against is the
one `research begin` builds, and this is the same arithmetic read ahead of it.

The panel is read from the catalog only where a snapshot covers what it reads: every
`panel.instruments` member's bars at the hypothesis's `resolution` and every `panel.daily`
member's 1-DAY bars, over each day the market opened from the first warmup session to the
research window's last, read as a screen's series are (`kanso.screen.pin.newest`). A dataset
of unknown publication covers nothing, and a snapshot whose instrument definitions the store
no longer holds is refused by name. A signal is one series filed under any of the panel's
instruments or the market, so no snapshot is asked for it by name; the panel reads it as of
each decision from what the catalog holds, and none before its first point.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from kanso.criteria.library import forecast_objectives
from kanso.data.catalog import open_catalog
from kanso.data.closures import calendar_of
from kanso.data.instruments import current_definitions, resolve_universe
from kanso.data.snapshot import Snapshot
from kanso.errors import PreconditionError
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast.panel import DAILY, Panel
from kanso.forecast.reference import Reference
from kanso.hyp import registry
from kanso.hyp.validate import check_forecast, warmup_start
from kanso.nautilus import backtest
from kanso.schemas import Hypothesis
from kanso.screen.pin import newest

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

BAR_TYPE = "bar"


@dataclass(frozen=True)
class Baseline:
    """A forecast's research panel and the reference struck on it.

    `objective` is the skill objective whose loss the reference is struck in, `snapshot` the
    snapshot that covers the panel, and `early_closes` the window's sessions the calendar
    closes early."""

    hyp: Hypothesis
    objective: str
    snapshot: Snapshot
    panel: Panel
    reference: Reference
    early_closes: tuple[date, ...]


def research(ws: Workspace, store: StateStore, hyp_id: str) -> Baseline:
    """The baseline of `hyp_id`'s research window, under the hypothesis as it is pinned."""
    registry.show(ws, store, hyp_id)
    hyp = registry.hypothesis_of(ws, store, hyp_id)
    spec = hyp.forecast
    if spec is None:
        raise PreconditionError(
            f"{hyp_id} states no forecast block, so no naive is a bar for it to beat"
        )
    window = (hyp.windows.research.start, hyp.windows.research.end)
    assert backtest.stage_of(hyp, window) == backtest.RESEARCH  # noqa: S101 - the embargo
    instruments = resolve_universe(ws, hyp.universe, window[0], record=False)
    check_forecast(ws, hyp, instruments)
    if hyp.objective is None:
        raise PreconditionError(
            f"{hyp_id} names no objective, so there is no loss to strike its baseline in",
            remedy=f"run `kanso classify {hyp_id}`, or state objective.id in "
            f"hypotheses/{hyp_id}/hypothesis.yaml and re-pin it with `kanso hyp add`",
        )
    calendar = calendar_of(instruments[spec.target.instrument])
    assert calendar is not None  # noqa: S101 - `check_forecast` refused a market without one
    warmup = hyp.warmup.sessions if hyp.warmup is not None else 0
    first, _ = warmup_start(calendar, window[0], warmup)
    wanted = [
        *((name, BAR_TYPE, hyp.resolution) for name in spec.panel.instruments),
        *((name, BAR_TYPE, DAILY) for name in spec.panel.daily),
    ]
    defined = current_definitions(ws)
    snapshot = newest(ws, wanted, (first, window[1]), defined, reader="a forecast's panel")
    if snapshot is None:
        series = ", ".join(f"{name} {kind} {grain}" for name, kind, grain in wanted)
        raise PreconditionError(
            f"no snapshot covers {series} over {first}..{window[1]}, the warmup sessions and "
            "the research window",
            remedy="load the data and run `kanso data snapshot`",
        )
    loss = forecast_objectives()[hyp.objective.id].loss
    built = panels.build(open_catalog(ws), spec, window, resolution=hyp.resolution, warmup=warmup)
    struck = references.build(built, spec, loss=loss, folds=ws.config.research.folds)
    early = tuple(
        day for day in built.days if window[0] <= day <= window[1] and day in calendar.early_closes
    )
    return Baseline(hyp, hyp.objective.id, snapshot, built, struck, early)
