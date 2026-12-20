"""A forecast's baseline: the strongest naive on its research window, the bar a forecaster
must beat there.

`research` reads a registered forecast as it is pinned, checks its block against the
workspace as `kanso hyp validate` does (`kanso.hyp.validate.check_forecast`), and builds the
decision panel and the reference of its research window — built from `hyp.windows.research`
and from no other window, so the certification window is never read here — under the loss
of its objective, on `[research] folds` spans (`kanso.forecast.panel`,
`kanso.forecast.reference`). Nothing is stored: the reference a run is scored against is the
one `research begin` builds and stores — `struck` on the file the run pins, under the
definitions the store holds — and this is the same arithmetic read ahead of it.

The panel is read from the catalog only where a snapshot covers what it reads, over each day
the market opened from the first warmup session to the research window's last, read as a
screen's series are (`kanso.screen.pin.newest`): every `panel.instruments` member's bars at
the hypothesis's `resolution`; every `panel.daily` member's 1-DAY bars, each stamped at the
close of the session it covers, on the next date, so a dataset of them spans the dates after
its sessions and is read a day earlier; and every signal's series — its custom type filed
under each of the panel's instruments the workspace holds it under, or under the target where
it holds it under none, so a signal nothing covers is refused by name. A market-wide series is
filed under the instrument its load named, so one is covered here when that is the panel's.
A dataset of unknown publication covers nothing, so a series whose availability nobody
declared is never read into a panel, and a snapshot whose instrument definitions the store no
longer holds is refused by name.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from kanso.criteria.library import forecast_objectives
from kanso.data.catalog import open_catalog
from kanso.data.closures import Calendar, calendar_of
from kanso.data.instruments import current_definitions, resolve_universe
from kanso.data.manifest import manifests
from kanso.data.snapshot import Snapshot
from kanso.errors import PreconditionError
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast import runner
from kanso.forecast.panel import DAILY, Panel
from kanso.forecast.reference import Reference
from kanso.hyp import registry
from kanso.hyp.validate import BAR_TYPE, check_forecast, warmup_start
from kanso.schemas import Hypothesis
from kanso.schemas.forecast import ForecastSpec
from kanso.screen.pin import newest

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

Series = tuple[str, str, str | None]
"""A series as a dataset is filed under it: an instrument, a type and a resolution."""


@dataclass(frozen=True)
class Baseline:
    """A forecast's research panel and the reference struck on it.

    `objective` is the skill objective whose loss the reference is struck in, `snapshot` the
    snapshot that covers the panel, `early_closes` the window's sessions the calendar closes
    early, and `calendar` the target's market calendar the decision instants are read off."""

    hyp: Hypothesis
    objective: str
    snapshot: Snapshot
    panel: Panel
    reference: Reference
    early_closes: tuple[date, ...]
    calendar: Calendar


def research(ws: Workspace, store: StateStore, hyp_id: str) -> Baseline:
    """The baseline of `hyp_id`'s research window, under the hypothesis as it is pinned."""
    registry.show(ws, store, hyp_id)
    hyp = registry.hypothesis_of(ws, store, hyp_id)
    if hyp.forecast is None:
        raise PreconditionError(
            f"{hyp_id} states no forecast block, so no naive is a bar for it to beat"
        )
    instruments = resolve_universe(ws, hyp.universe, runner.research(hyp)[0], record=False)
    return struck(ws, hyp, instruments, ws.config.research.folds)


def struck(ws: Workspace, hyp: Hypothesis, instruments: Mapping[str, Any], folds: int) -> Baseline:
    """The baseline of a forecast `hyp`'s research window over `folds` folds, its universe
    priced under `instruments`: the panel read from the catalog the newest snapshot covering it
    pins, and the reference struck on it in the loss of the objective the file names.

    `kanso forecast baseline` strikes it for the registered file, and `kanso research begin`
    for the file a run pins, under the definitions the store holds."""
    spec = hyp.forecast
    assert spec is not None  # noqa: S101 - both callers read a forecast's file
    window = runner.research(hyp)
    check_forecast(ws, hyp, instruments)
    if hyp.objective is None:
        raise PreconditionError(
            f"{hyp.id} names no objective, so there is no loss to strike its baseline in",
            remedy=f"run `kanso classify {hyp.id}`, or state objective.id in "
            f"hypotheses/{hyp.id}/hypothesis.yaml and re-pin it with `kanso hyp add`",
        )
    calendar = calendar_of(instruments[spec.target.instrument])
    assert calendar is not None  # noqa: S101 - `check_forecast` refused a market without one
    warmup = hyp.warmup.sessions if hyp.warmup is not None else 0
    first, _ = warmup_start(calendar, window[0], warmup)
    wanted, daily = series(ws, hyp)
    defined = current_definitions(ws)
    snapshot = newest(
        ws, wanted, (first, window[1]), defined, reader="a forecast's panel", stamped=daily
    )
    if snapshot is None:
        named = ", ".join(" ".join(part for part in key if part) for key in wanted)
        raise PreconditionError(
            f"no snapshot covers {named} over {first}..{window[1]}, the warmup sessions and "
            "the research window",
            remedy="load the data and run `kanso data snapshot`; a dataset of unknown "
            "publication covers nothing, and `kanso data show` names each one's",
        )
    loss = forecast_objectives()[hyp.objective.id].loss
    built = panels.build(
        open_catalog(ws), spec, runner.research(hyp), resolution=hyp.resolution, warmup=warmup
    )
    reference = references.build(built, spec, loss=loss, folds=folds)
    early = tuple(
        day for day in built.days if window[0] <= day <= window[1] and day in calendar.early_closes
    )
    return Baseline(hyp, hyp.objective.id, snapshot, built, reference, early, calendar)


def series(ws: Workspace, hyp: Hypothesis) -> tuple[list[Series], list[Series]]:
    """Every series a forecast `hyp`'s panel reads, whatever its window, and those of them that
    are daily bars, each stamped on the date after the session it covers."""
    spec = hyp.forecast
    assert spec is not None  # noqa: S101 - its callers read a forecast's file
    daily: list[Series] = [(name, BAR_TYPE, DAILY) for name in spec.panel.daily]
    bars: list[Series] = [(name, BAR_TYPE, hyp.resolution) for name in spec.panel.instruments]
    return [*bars, *daily, *_signals(ws, spec)], daily


def _signals(ws: Workspace, spec: ForecastSpec) -> list[Series]:
    """Each signal's series: its type filed under each of the panel's instruments the
    workspace holds a dataset of it under, or under the target instrument where it holds
    none, so a signal nothing covers is refused by name rather than read as nothing."""
    names = {*spec.panel.instruments, *spec.panel.daily}
    filed = {(held.instrument, held.type) for held in manifests(ws).values()}
    found: list[Series] = []
    for type_id in spec.panel.signals:
        under = sorted(name for name in names if (name, type_id) in filed)
        found += [(name, type_id, None) for name in under or [spec.target.instrument]]
    return found
