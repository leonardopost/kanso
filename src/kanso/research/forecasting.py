"""A forecast's research: the panel and the reference a run is scored against, its cards' runs,
their digests and the signature a card's answers are matched by.

**A run strikes its reference once.** `kanso research begin` builds the research panel of the
file it pins — the bars and signals its decision instants read, from the warmup's first session
to the research window's last and from no other window — and the reference over it in the
objective's loss on `[research] folds` folds (`kanso.forecast.baseline.struck`), and stores the
reference as a content-addressed blob, under the sha every card's run names
(`ForecastRun.reference_sha`). Its sha is recorded on the run's `run_begun` event. A card is
answered against that reference and scored against it, so two cards of a run are paired origin
by origin against one bar.

**The panel lives in the lane.** It is the rows each card's child is sent, too large to store
beside every run, so a lane process keeps it, keyed by the run, the snapshot and what the file
declares the panel from (`inputs`). A process that resumes a run it did not begin — a lane
started again, a card made by hand — builds it again from the catalog and refuses the run
when its sha is not the one the stored reference was struck on: a catalog moved beneath a
pinned snapshot is another panel, and a card answered over it would be scored against a bar
it never saw.

**What a card stores.** Its run — every origin's answers as float32 — is the measurement's,
and its digest (`kanso.schemas.ForecastDigest`, `digest_of`) holds each horizon's skill and
error, the bar there and the calibration reading of the answers, which judges nothing; each
fold's skill and each year's are reported and never scored. Its signature (`signature`) is,
per scored origin, its answers rounded to three significant figures: two forecasters that
answer the same to that precision on `[research] redundant_pct` percent of the origins they
share held the same book.
"""

from __future__ import annotations

import json
import platform
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import isfinite
from typing import TYPE_CHECKING, Any, Final, Literal

import numpy as np

from kanso.classify import features
from kanso.criteria import calibration
from kanso.criteria.run import ForecastRun
from kanso.criteria.skill import Scored, error, score
from kanso.data.catalog import open_catalog
from kanso.data.closures import Calendar, calendar_of
from kanso.data.instruments import run_definitions
from kanso.errors import PreconditionError
from kanso.forecast import baseline, naive, runner
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast.panel import BUILDER, Panel
from kanso.forecast.reference import Reference
from kanso.forecast.targets import digest as target_digest
from kanso.forecast.targets import resolve
from kanso.research.passages import BEGUN
from kanso.schemas import ForecastDigest, ForecastHorizon, Hypothesis, RunRecord

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.data.snapshot import Snapshot
    from kanso.state import StateStore
    from kanso.workspace import Workspace

REFERENCE: Final = "reference"
"""The key of a forecast run's `run_begun` event that holds the sha of the reference it struck."""

CALIBRATION_LEVELS: Final = 0.05, 1.0
"""The `min_p` and `max_gap` a digest's calibration reading is struck at. They decide only the
reading's verdict, which a digest does not keep: its `p` and its gap at each horizon are read
off the answers alone."""


@dataclass(frozen=True, eq=False)
class Forecasting:
    """A forecast run's panel and the reference struck on it: `sha` the reference's, and
    `calendar` a digest of the market calendar its decision instants were read off."""

    panel: Panel
    reference: Reference
    sha: str
    calendar: str


_BUILT: dict[tuple[str, str, str], Forecasting] = {}
"""Each run's panel and reference in this lane process, by run, snapshot and `inputs`."""


def inputs(hyp: Hypothesis, folds: int) -> str:
    """A digest of what a file declares its panel and reference from: the forecast block, the
    resolution, the warmup, the objective, the research window and the folds."""
    declared: tuple[object, ...] = (
        None if hyp.forecast is None else hyp.forecast.model_dump(mode="json"),
        hyp.resolution,
        None if hyp.warmup is None else hyp.warmup.sessions,
        None if hyp.objective is None else hyp.objective.id,
        [day.isoformat() for day in runner.research(hyp)],
        folds,
    )
    return sha256(json.dumps(declared, sort_keys=True).encode("utf-8")).hexdigest()


def calendar_digest(calendar: Calendar) -> str:
    """The calendar as the facts it holds: its zone, span, weekend, closures, hours, early
    closes and the days its exchanges ordered."""
    facts = (
        calendar.zone,
        calendar.first.isoformat(),
        calendar.last.isoformat(),
        sorted(calendar.weekend),
        sorted(day.isoformat() for day in calendar.closures),
        None if calendar.hours is None else [str(edge) for edge in calendar.hours],
        sorted((day.isoformat(), str(close)) for day, close in calendar.early_closes.items()),
        sorted(day.isoformat() for day in calendar.ordered),
    )
    return sha256(json.dumps(facts).encode("utf-8")).hexdigest()


def struck(ws: Workspace, hyp: Hypothesis, folds: int) -> tuple[Forecasting, Snapshot]:
    """A run's panel and reference, built for `begin` from the file it pins under the
    definitions the store holds, and the snapshot that covers the panel."""
    found = baseline.struck(
        ws, hyp, run_definitions(ws, hyp.universe, hyp.windows.research.start), folds
    )
    made = Forecasting(
        found.panel, found.reference, found.reference.sha, calendar_digest(found.calendar)
    )
    return made, found.snapshot


def store_reference(store: StateStore, forecasting: Forecasting) -> str:
    """Store the run's reference as the blob its sha addresses, once."""
    return store.put_blob(references.encode(forecasting.reference))


def remember(run: RunRecord, hyp: Hypothesis, folds: int, forecasting: Forecasting) -> None:
    """Keep the panel `begin` built for the run it recorded, so its cards are sent it."""
    _BUILT[(run.run_id, run.snapshot_id, inputs(hyp, folds))] = forecasting


def forget(run_id: str) -> None:
    """Drop what this process keeps of a run that ended."""
    for key in [key for key in _BUILT if key[0] == run_id]:
        del _BUILT[key]


def of_run(
    ws: Workspace, store: StateStore, run: RunRecord, hyp: Hypothesis, folds: int
) -> Forecasting:
    """The panel and reference of `run`, from this process where it built them, else built
    again from the catalog and checked against the reference the run stored. Kept in this
    process for the cards to come only while the run is open: an ended run has none, and the
    setup of one — an exploration's after its stall — leaves nothing behind.

    Refused where the run recorded no reference; where `[research] folds` is no longer the
    count its reference was struck on; where the installed kanso computes the target, or
    offers its naive members, otherwise than the kanso that struck the reference, so a card
    answered now would be checked against arithmetic it was not scored by; and where the panel
    built now is not the one the stored reference was struck on. The way out of each is another
    run, which an open run has to be ended for first."""
    key = (run.run_id, run.snapshot_id, inputs(hyp, folds))
    found = _BUILT.get(key)
    if found is not None:
        return found
    sha = reference_sha(store, run)
    if sha is None:
        raise PreconditionError(
            f"the run {run.tag} of {run.hyp_id} recorded no reference to score its cards against",
            remedy=_another(run),
        )
    reference = references.decode(store.get_blob(sha))
    if reference.folds != folds:
        raise PreconditionError(
            f"the run {run.tag} of {run.hyp_id} was begun on {reference.folds} folds, and "
            f"`[research] folds` is {folds} now; its reference is struck on the folds its "
            "cards are scored on",
            remedy=f"set `[research] folds` back to {reference.folds} in kanso.toml, or "
            + _another(run, "the run"),
        )
    instruments = run_definitions(ws, hyp.universe, hyp.windows.research.start)
    assert hyp.forecast is not None  # a forecast's construct is classified onto its block alone
    target = resolve(hyp.forecast)
    if reference.target != target_digest(target) or tuple(reference.naives) != naive.offered(
        target
    ):
        raise PreconditionError(
            f"the run {run.tag} of {run.hyp_id} was begun under another kanso's forecast "
            "arithmetic: the target or the naive members the library offers it have moved "
            "since its reference was struck, and a card is scored against the reference alone",
            remedy=_another(run),
        )
    warmup = hyp.warmup.sessions if hyp.warmup is not None else 0
    panel = panels.build(
        open_catalog(ws),
        hyp.forecast,
        runner.research(hyp),
        resolution=hyp.resolution,
        warmup=warmup,
    )
    if panel.sha != reference.panel_sha or reference.builder != BUILDER:
        raise PreconditionError(
            f"the catalog no longer holds the panel the run {run.tag} of {run.hyp_id} was "
            f"begun on: built now it is {panel.sha[:12]}, and its reference was struck on "
            f"{reference.panel_sha[:12]} by panel builder {reference.builder}",
            remedy=f"{_another(run)} on the catalog as it stands",
        )
    calendar = calendar_of(instruments[hyp.forecast.target.instrument])
    assert calendar is not None  # the run's begin refused a market without one
    made = Forecasting(panel, reference, sha, calendar_digest(calendar))
    if run.ended_at is None:
        _BUILT[key] = made
    return made


def _another(run: RunRecord, named: str = "it") -> str:
    """How a run that cannot be answered over is left behind: an open one is ended first."""
    if run.ended_at is None:
        return f"end {named} with `kanso research end {run.hyp_id}` and begin another"
    return f"begin another with `kanso research begin {run.hyp_id}`"


def variant(ws: Workspace, hyp: Hypothesis) -> Literal["forecast"] | None:
    """The prompt variant a hypothesis's model calls send (`kanso.models.CallInputs.variant`):
    `forecast` where its construct evaluates a forecast's answers, `None` for every other."""
    if hyp.construct is None or hyp.construct.id not in features.forecasting(ws):
        return None
    return "forecast"


def bar(reference: Reference) -> dict[str, object]:
    """The bar a forecast's proposer is shown: per horizon, every naive member's loss on the
    research window under the objective's loss — `None` where a member is not eligible there —
    and the strongest, which that horizon is scored against. Research numbers alone: a
    reference is struck on the research window and on no other."""
    return {
        "loss": reference.loss,
        "horizons": [
            {
                "h": h,
                "strongest": reference.strongest[at],
                "losses": {
                    name: _rounded(values[at]) for name, values in sorted(reference.losses.items())
                },
            }
            for at, h in enumerate(reference.horizons)
        ],
    }


def _rounded(value: float | None) -> float | None:
    """A loss as a proposer reads it: six places, finer than any of them is known to."""
    return None if value is None else round(float(value), 6)


def reference_sha(store: StateStore, run: RunRecord) -> str | None:
    """The sha of the reference a forecast run struck at its begin, or `None` for a run that
    recorded none."""
    begun = [
        event.detail
        for event in store.events(kind=BEGUN, subject=run.hyp_id)
        if event.detail.get("run_id") == run.run_id
    ]
    sha = begun[-1].get(REFERENCE) if begun else None
    return sha if isinstance(sha, str) and store.has_blob(sha) else None


def measured_under(forecasting: Forecasting, hyp: Hypothesis, folds: int) -> tuple[object, ...]:
    """What a forecast card's number depends on beyond the run's pins: the forecast block, the
    panel and its builder, the reference, the calendar, the folds, and the numpy, Python and
    platform a card's answers are computed and scored on, since a change of any of them moves
    the last bits of an answer and so its loss."""
    assert hyp.forecast is not None
    return (
        hyp.forecast.model_dump(mode="json"),
        forecasting.panel.sha,
        BUILDER,
        forecasting.sha,
        forecasting.calendar,
        folds,
        *runtime(),
    )


def runtime() -> tuple[str, str, str, str]:
    """The numpy, the Python, the system and the machine this process answers and scores on."""
    return np.__version__, platform.python_version(), platform.system(), platform.machine()


def request(
    hyp: Hypothesis,
    forecasting: Forecasting,
    source: bytes,
    snapshot_id: str,
    *,
    budget_s: float | None,
    mem_cap_gb: float | None,
    config: Mapping[str, Any] | None = None,
) -> runner.ForecastRequest:
    """The card a forecaster's bytes ask for: the research window answered over the run's
    panel against its reference, under the card's bounds."""
    return runner.ForecastRequest(
        hyp=hyp,
        window=runner.research(hyp),
        source=source,
        panel=forecasting.panel,
        reference=forecasting.reference,
        snapshot_id=snapshot_id,
        config=dict(config or {}),
        budget_s=budget_s,
        mem_cap_gb=mem_cap_gb,
    )


def answered(run: ForecastRun) -> int:
    """The scored origins a run answered: every one, unless it crashed, when none."""
    return int(np.count_nonzero(np.asarray(run.scored, dtype=bool)))


def read_of(
    run: ForecastRun, reference: Reference, hyp: Hypothesis
) -> tuple[Scored, calibration.Calibration]:
    """`run`'s answers as a report reads them: scored against the reference, and their calibration
    at the levels a report states it at (`CALIBRATION_LEVELS`), which judge nothing here."""
    scored = score(run, reference)
    origins = np.flatnonzero(reference.scored)
    assert hyp.forecast is not None
    target = resolve(hyp.forecast)
    min_p, max_gap = CALIBRATION_LEVELS
    return scored, calibration.reading(
        reference.y[origins],
        run.forecasts[origins].astype(np.float64),
        reference.horizons,
        target.functional,
        target.support,
        reference.tau,
        scored.grid.lags,
        min_p,
        max_gap,
    )


def digest_of(run: ForecastRun, reference: Reference, hyp: Hypothesis) -> ForecastDigest:
    """What `run`'s answers did (`kanso.schemas.ForecastDigest`): per horizon its skill and
    error, the bar and the calibration reading; per fold and per year its skill."""
    scored, read = read_of(run, reference, hyp)
    origins = np.flatnonzero(reference.scored)
    horizons = [
        ForecastHorizon(
            h=h,
            skill=share,
            skill_se=error(scored.influences[:, at], scored.grid),
            naive=name,
            naive_loss=loss,
            calibration_p=found.p,
            calibration_gap=found.gap if isfinite(found.gap) else None,
        )
        for at, (h, share, name, loss, found) in enumerate(
            zip(
                reference.horizons,
                scored.horizons,
                reference.strongest,
                reference.normaliser,
                read.horizons,
                strict=True,
            )
        )
    ]
    counts = np.asarray(scored.grid.counts)
    folds = np.bincount(np.asarray(scored.grid.folds), weights=scored.z, minlength=len(counts))
    years: dict[str, list[float]] = {}
    for at, origin in enumerate(origins.tolist()):
        years.setdefault(str(reference.days[origin].year), []).append(float(scored.z[at]))
    return ForecastDigest(
        loss=reference.loss,
        origins=len(run.forecasts),
        scored=len(origins),
        horizons=horizons,
        folds=[float(value) for value in folds / counts],
        years={year: float(np.mean(values)) for year, values in sorted(years.items())},
    )


def signature(run: ForecastRun, days: tuple[date, ...]) -> dict[str, list[list[object]]]:
    """Per scored origin, keyed by its session's date, the run's answers there rounded to
    three significant figures (module docstring)."""
    return {
        days[origin].isoformat(): [[f"{float(value):.3g}" for value in run.forecasts[origin]]]
        for origin in np.flatnonzero(np.asarray(run.scored)).tolist()
    }
