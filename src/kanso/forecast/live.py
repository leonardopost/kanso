"""The forecast of the sessions ahead: given once, under the label it has earned, and recorded.

`ahead` runs one forecaster of a hypothesis on what is held up to the last session to have
closed, and gives its number for each declared horizon. `issued` sets every forecast `ahead`
recorded beside what it met. Beside certification this is the one reader of the catalog past a
research window, so what it may read, what it calls its numbers and who may read them are fixed
here.

**A window that is not certified is not read.** The panel is built from
`kanso.forecast.seal.sealed`, and until the bytes are certified the registered certification
window is sealed in it: those sessions stand as sessions without data. The bytes are certified
(`_standing`) while the newest certificate of them is a pass, struck under the objective, the
forecast block and the research and certification windows the hypothesis is registered with, and
the newest card of them still answers what the card it judged did: the same bytes carded again
under another numpy or on other data answer otherwise, and no certificate ever judged those
answers. The objective is part of the question, because its loss is what the forecast is scored
by; how high a gate set its bar is the certificate's own record, and more trials since, carded or
declared, take no pass away.

**A number is `certified` or it is `unproven`.** It is certified when its bytes are and nothing
its panel reads takes the word away: a dataset that could not support a certificate
(`kanso.certify.run.unprovable`), or an input older at the origin than at every origin research
scored, which is a forecaster reading what it was never judged on. Every reason is stated.

**The origin is the last session to have closed, by the market's calendar, and never an older
one.** It is never read off what the catalog holds. Where that session or the one before it is
not held whole the forecast is refused, because a forecast from an older session would pass for
today's. Held whole is holding a bar by its decision and one after it, and stopping no further
from the close than some origin research scored; and, for a target of whole trade dates, holding a
bar in each stretch of its date the panel asks one of (`kanso.forecast.panel`). Each horizon names
the session its outcome is scored on, by the calendar as it stands, which a day the exchanges
closed by order is not.

**The forecaster must still be the one that was carded.** One stream answers the research window
again and goes on to the origin, and its research answers must be the card's bit for bit
(`kanso.certify.run`). An answer at the origin that is not finite or outside the loss's domain
gives no forecast, at any horizon. Nothing here scores anything: the reference is struck on the
research window alone and no statistic of a later one is computed, so this is no look at it.

**The record is written before the forecast is given and never changed.** Each is one event of
the store holding a `kanso.schemas.IssuedForecast`; asked again with nothing changed, the first
is given back with the instant it was first given, and no certificate since changes the label an
old one carries. `issued` reads them back with each session's outcome and its loss by the
arithmetic a card is scored with, through the same seal, and states no mean, skill or count of
them: a handful of sessions certifies nothing.

No other module reads what is recorded, and only the command line names this one
(`tests/forecast/test_isolation.py`): the research loop, the planner and every prompt are built
without it.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, Final, Literal
from zoneinfo import ZoneInfo

import numpy as np
from numpy.typing import NDArray

from kanso import ext
from kanso.certify import certificate as certificates
from kanso.certify import run as certifying
from kanso.criteria.library import forecast_objectives
from kanso.criteria.run import NS_PER_SECOND
from kanso.data.closures import Calendar
from kanso.data.instruments import current_definitions
from kanso.data.manifest import manifests
from kanso.env.envelope import engine_version
from kanso.errors import PreconditionError
from kanso.forecast import baseline, runner, seal, targets
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast.losses import LOSSES
from kanso.forecast.panel import DAILY, Panel
from kanso.forecast.reference import Mask
from kanso.forecast.targets import NO_STAMP
from kanso.hyp import HYPOTHESIS_FILE, Registration, registry
from kanso.research import forecasting, records
from kanso.schemas import (
    Card,
    Certificate,
    Hypothesis,
    IssuedCertificate,
    IssuedForecast,
    IssuedHorizon,
    IssuedInput,
    IssuedSeal,
    parse_yaml,
)
from kanso.schemas.forecast import ForecastSpec

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

Ints = NDArray[np.int64]
Window = tuple[date, date]
Chosen = Literal["certified_bytes", "best", "sha"]
State = Literal["open", "sealed", "missing", "known"]

ISSUED: Final = "forecast_issued"
"""The kind of the event that holds one forecast given, its subject the hypothesis's id."""

_ANOTHER: Final = "another objective, another forecast block or other windows"
"""What a card or a certificate was struck under that is not the question the hypothesis asks."""

_RELOAD: Final = (
    "run `kanso data sync` once the source has published the session; a day loaded before the "
    "source published it whole, which `data sync` never fetches again because it resumes after the "
    "last day a dataset covers, is loaded again with `kanso data load --loader ID --spec FILE "
    "--supersedes DATASET` for every series the forecaster reads; a day the market did not open "
    "that kanso's calendar does not know is corrected by a release"
)


@dataclass(frozen=True)
class Given:
    """One forecast as `ahead` gives it: the file its card was run under, how the card was
    chosen, the best card's sha where that is another one, whether the same forecast had been
    given before, the record, and when it was asked for, which is the record's `issued_at` only
    where it was not given before."""

    hyp: Hypothesis
    chosen: Chosen
    best: str | None
    repeated: bool
    record: IssuedForecast
    asked_at: datetime


@dataclass(frozen=True)
class Met:
    """What one horizon of a recorded forecast met. `open` is a session that has not closed, or,
    for a target of whole trade dates, one the next session has not closed after;
    `sealed` one the bytes may not read, or reached through one; `missing` one that is not held
    whole, or reached through one, or whose outcome is not defined; and `known` an outcome, with
    the forecast's loss and the naive's, each `None` where the loss cannot score it."""

    h: int
    state: State
    outcome: float | None = None
    loss: float | None = None
    naive_loss: float | None = None


@dataclass(frozen=True)
class Standing:
    """Whether a certificate of some bytes stands: the newest one of them, and why it does not
    certify them now, `None` where it does."""

    certificate: Certificate | None
    reason: str | None


def ahead(ws: Workspace, store: StateStore, hyp_id: str, sha: str | None = None) -> Given:
    """The forecast of the sessions after the last one to have closed, recorded: by the card
    `sha` names, or by the newest certified bytes, or by the best. Every refusal records
    nothing."""
    registered = _forecastable(ws, store, hyp_id)
    chosen, strategy_sha = _choose(store, registered, sha)
    named = f"{hyp_id}@{strategy_sha[:7]}"
    pinned = _pinned(store, certifying.pinned_sha(store, hyp_id, strategy_sha))
    if _asked(pinned) != _asked(registered):
        raise PreconditionError(
            f"{named} was carded under {_ANOTHER} than {hyp_id} is registered with",
            remedy=f"run `kanso research begin {hyp_id}` for a card under the registered file",
        )
    subject = certifying._subject(ws, store, hyp_id, strategy_sha)
    assert isinstance(subject, certifying.ForecastSubject)  # its file states a forecast block
    hyp, spec = subject.hyp, subject.spec
    standing, window = _standing(store, registered, strategy_sha), _certification(registered)
    calendar, now = _calendar(ws, spec), records.now()
    origin, before = _last_closed(calendar, now)
    shut = _shut(registered, standing, origin)
    inside = _inside_said(origin, before, shut)
    if inside is not None:
        raise PreconditionError(
            f"{inside} in the certification window {window[0]}..{window[1]}, which {named} may "
            "not read before it is certified on it",
            remedy=f"ask again once {_sessions_after(calendar, window[1], 2)[1]} has closed; or "
            f"certify the bytes with `kanso cert run {hyp_id}`, which reads the certification "
            "window and counts a look at it",
        )
    panel = _panel(ws, hyp, shut, origin, calendar)
    scored = _scored(panel, hyp)
    short = _short(panel, scored)
    _held_whole(panel, scored, short)
    was = subject.reading.reference
    reference = references.build(
        panel, spec, loss=was.loss, folds=was.folds, window=subject.research
    )
    result = runner.stream(
        panel,
        reference,
        subject.source,
        {},
        (panel.days[0], origin),
        seed=runner.seed_of(subject.snapshot_id, subject.source),
    )
    certifying._reproduced(subject, result, reference.days)
    answers = result.run.forecasts[-1].astype(np.float64)
    _answered(named, answers, reference, origin)
    inputs = _inputs(panel, hyp.resolution, scored)
    why = [
        *([] if standing.reason is None else [standing.reason]),
        *_unprovable(ws, hyp),
        *(said for each in inputs if (said := _stale(each)) is not None),
    ]
    ahead_of = _sessions_after(calendar, origin, max(reference.horizons))
    horizons = [
        _horizon(calendar, ahead_of, reference, was.strongest[column], column, float(value))
        for column, value in enumerate(answers)
    ]
    numpy, python, system, machine = forecasting.runtime()
    after = np.array([day > subject.research[1] for day in panel.days])
    sealed = _inside(panel, shut)
    record = IssuedForecast(
        strategy_sha=strategy_sha,
        hypothesis_sha=subject.hypothesis_sha,
        snapshot_id=subject.snapshot_id,
        issued_at=now,
        origin=origin,
        decided_at=_moment(int(panel.bars[panel.target].decisions[-1])),
        certified=None if why else horizons,
        unproven=horizons if why else None,
        why=why,
        certificate=_certificate(standing.certificate),
        sealed=None
        if shut is None
        else IssuedSeal(
            start=shut[0],
            end=shut[1],
            sessions=int(sealed.sum()),
            since=sum(day > shut[1] for day in panel.days),
        ),
        missing=_dated(panel, panel.missing & after & ~sealed),
        cut_short=_dated(panel, short & after),
        inputs=inputs,
        panel_sha=panel.sha,
        nautilus_version=engine_version(),
        numpy=numpy,
        python=python,
        platform=f"{system} {machine}",
    )
    kept, repeated = _keep(store, hyp_id, record)
    best, _ = records.best_of(store, hyp_id)
    return Given(hyp, chosen, None if best == strategy_sha else best, repeated, kept, now)


def issued(
    ws: Workspace, store: StateStore, hyp_id: str
) -> list[tuple[Hypothesis, IssuedForecast, tuple[Met, ...]]]:
    """Every forecast recorded for the hypothesis, in the order they were given: the file each
    was given under, the record, and what each of its horizons met by now."""
    registry.show(ws, store, hyp_id)
    given = [
        IssuedForecast.model_validate(event.detail)
        for event in store.events(kind=ISSUED, subject=hyp_id)
    ]
    ext.imported(ws)
    now, registered = records.now(), registry.hypothesis_of(ws, store, hyp_id)
    files = {sha: _pinned(store, sha) for sha in {record.hypothesis_sha for record in given}}
    calendars = {sha: _calendar(ws, _spec(hyp)) for sha, hyp in files.items()}
    standing = {
        sha: _standing(store, registered, sha) for sha in {record.strategy_sha for record in given}
    }
    read: dict[tuple[str, Window | None], _Realised] = {}
    found = []
    for record in given:
        hyp, calendar = files[record.hypothesis_sha], calendars[record.hypothesis_sha]
        until, _ = _last_closed(calendar, now)
        shut = _shut(registered, standing[record.strategy_sha], until)
        key = record.hypothesis_sha, shut
        if key not in read:
            read[key] = _realised(_panel(ws, hyp, shut, until, calendar), hyp, shut)
        found.append((hyp, record, _met(record, read[key])))
    return found


def loss_of(hyp: Hypothesis) -> str:
    """The loss a forecast of `hyp` is scored by: its objective's."""
    assert hyp.objective is not None  # a file a card was run under names one
    return forecast_objectives()[hyp.objective.id].loss


def early_closes(ws: Workspace, hyp: Hypothesis) -> frozenset[date]:
    """The days the market of `hyp`'s target closes before its regular close, by its calendar."""
    return frozenset(_calendar(ws, _spec(hyp)).early_closes)


# --- which forecaster, and whether it is certified ---------------------------------------


def _forecastable(ws: Workspace, store: StateStore, hyp_id: str) -> Hypothesis:
    """The hypothesis as registered, refused where it has no forecaster to run."""
    held = registry.show(ws, store, hyp_id)
    assert isinstance(held, Registration)  # one id was asked for
    registered = registry.hypothesis_of(ws, store, hyp_id)
    if registered.forecast is None:
        raise PreconditionError(
            f"{hyp_id} states no forecast block, so it has no forecaster to run",
            remedy="`kanso hyp show` lists what is registered",
        )
    if held.status not in certifying.CERTIFIABLE:
        raise PreconditionError(
            f"{hyp_id} is {held.status}, and a forecast is given for a hypothesis that is "
            "classified and not ended",
            remedy=f"`kanso classify {hyp_id}` for a draft, `kanso hyp resume {hyp_id}` for one "
            "that ended",
        )
    return registered


def _choose(store: StateStore, registered: Hypothesis, sha: str | None) -> tuple[Chosen, str]:
    """The bytes to run, and how they were chosen. The newest certified ones come before the
    best, which research moves after a certificate, so that no keep takes the command from a
    certified forecaster to one that was never tested. Bytes chosen for being certified are
    `certified_bytes` and never `certified`, which a forecast of them is only while nothing it
    reads takes the word away."""
    if sha is not None:
        return "sha", records.card_sha(store, registered.id, sha)
    for each in dict.fromkeys(made.strategy_sha for made in certificates.of(store, registered.id)):
        if _standing(store, registered, each).reason is None:
            return "certified_bytes", each
    best, _ = records.best_of(store, registered.id)
    if best is None:
        raise PreconditionError(
            f"{registered.id} has kept no card, so there is no forecaster to run",
            remedy=f"run `kanso research begin {registered.id}`",
        )
    return "best", best


def _pinned(store: StateStore, sha: str) -> Hypothesis:
    """The hypothesis file a run pinned."""
    return parse_yaml(Hypothesis, store.get_blob(sha).decode("utf-8"), HYPOTHESIS_FILE)


def _spec(hyp: Hypothesis) -> ForecastSpec:
    assert hyp.forecast is not None  # only a file that states the block is forecast from
    return hyp.forecast


def _certification(hyp: Hypothesis) -> Window:
    window = hyp.windows.certification
    return window.start, window.end


def _asked(hyp: Hypothesis) -> tuple[object, ...]:
    """What a certificate answers for: the objective, whose loss scores the forecast, the
    forecast block and the two windows."""
    objective = None if hyp.objective is None else hyp.objective.id
    return objective, hyp.forecast, runner.research(hyp), _certification(hyp)


def _standing(store: StateStore, registered: Hypothesis, strategy_sha: str) -> Standing:
    """Whether the bytes are certified under the file the hypothesis is registered with, read
    off the newest certificate of them and, where that is a pass, the newest card.

    A certification takes the newest card of its bytes and records that card's pins, so the
    newest one recorded before the certificate under those pins is the one it judged.
    """
    made = next(
        (
            each
            for each in certificates.of(store, registered.id)
            if each.strategy_sha == strategy_sha
        ),
        None,
    )
    if made is None:
        return Standing(None, "no certificate of these bytes")
    day = made.created_at.date()
    if made.verdict != "pass":
        return Standing(made, f"failed certification on {day}")
    if made.hypothesis_sha is None or _asked(_pinned(store, made.hypothesis_sha)) != _asked(
        registered
    ):
        return Standing(
            made,
            f"passed on {day}, under {_ANOTHER} than {registered.id} is registered with",
        )
    pins = {
        run.run_id: (run.hypothesis_sha, run.snapshot_id)
        for run in records.runs_of(store, registered.id)
    }
    cards = [
        card for card in records.cards_of(store, registered.id) if card.strategy_sha == strategy_sha
    ]
    judged = [
        card
        for card in cards
        if card.created_at < made.created_at
        and pins[card.run_id] == (made.hypothesis_sha, made.snapshot_id)
    ]
    was = _answers(store, judged[-1]) if judged else None
    if was is None or was != _answers(store, cards[-1]):
        return Standing(made, f"passed on {day}, and was carded again since with other answers")
    return Standing(made, None)


def _answers(store: StateStore, card: Card) -> tuple[tuple[int, ...], bytes] | None:
    """What a card answered at which instants, bit for bit, or `None` where it kept none."""
    measured = records.measurement_of(store, card)
    reading = None if measured is None else measured.forecast
    return None if reading is None else (reading.run.origins_ns, reading.run.forecasts.tobytes())


def _inside_said(origin: date, before: date, shut: Window | None) -> str | None:
    """Those of the last session to close and the one before it that lie in `shut`, named, or
    `None` where neither does."""
    if shut is None:
        return None
    return {
        (True, True): f"the last session to close, {origin}, and the one before it, {before}, lie",
        (True, False): f"the last session to close, {origin}, lies",
        (False, True): f"the session before the last to close, {before}, lies",
        (False, False): None,
    }[shut[0] <= origin <= shut[1], shut[0] <= before <= shut[1]]


def _shut(registered: Hypothesis, standing: Standing, until: date) -> Window | None:
    """The window withheld from a panel ending on `until`: the certification window, until the
    bytes are certified on it."""
    window = _certification(registered)
    return window if standing.reason is not None and window[0] <= until else None


def _unprovable(ws: Workspace, hyp: Hypothesis) -> list[str]:
    """Why each dataset on file of a series the panel reads could support no certificate."""
    wanted = set(baseline.series(ws, hyp)[0])
    said = (
        certifying.unprovable(name, held)
        for name, held in sorted(manifests(ws).items())
        if held.filed_under in wanted
    )
    return [each for each in said if each is not None]


def _certificate(made: Certificate | None) -> IssuedCertificate | None:
    if made is None:
        return None
    return IssuedCertificate(
        verdict=made.verdict,
        created_at=made.created_at,
        plan_version=made.plan_version,
        nautilus_version=made.nautilus_version,
    )


# --- the origin, and what is held of it --------------------------------------------------


def _calendar(ws: Workspace, spec: ForecastSpec) -> Calendar:
    """The target's calendar, off its definition alone: no point of data is read for it."""
    target = spec.target.instrument
    held = current_definitions(ws).get(target)
    if held is None:
        raise PreconditionError(
            f"forecast.panel: the store holds no definition for {target}",
            remedy="run `kanso data instruments resolve` for it, then `kanso data snapshot`",
        )
    return panels._calendar(held, target)


def _last_closed(calendar: Calendar, now: datetime) -> Window:
    """The last session to have closed by `now`, and the one before it. Past the span the
    calendar holds its closes for this is the span's last, which no panel can name the sessions
    after, so it is refused there and never given as current."""
    day = now.astimezone(ZoneInfo(calendar.zone)).date()
    found: list[date] = []
    while len(found) < 2:
        closing = calendar.close_at(day)
        if closing is not None and closing <= now:
            found.append(day)
        day -= timedelta(days=1)
    return found[0], found[1]


def _sessions_after(calendar: Calendar, day: date, reach: int) -> list[date]:
    """The `reach` sessions after `day` on the calendar as it stands, which are the ones a card's
    horizons count. A day the exchanges closed by order is none of them, though the schedule a
    forecaster is handed, the calendar as published in advance, names it (`kanso.forecast.panel`).
    """
    span = (day + timedelta(days=n) for n in range(1, (calendar.last - day).days + 1))
    found = [each for each in span if calendar.close_at(each) is not None][:reach]
    if len(found) < reach:
        raise PreconditionError(
            f"the calendar holds its closes only to {calendar.last}, {len(found)} session(s) "
            f"after {day}, and {reach} are asked for",
            remedy="a later release of kanso holds the calendar further on",
        )
    return found


def _panel(
    ws: Workspace, hyp: Hypothesis, shut: Window | None, until: date, calendar: Calendar
) -> Panel:
    """The panel from the research window's start, behind the card's own warmup, to `until`,
    with `shut` never asked for."""
    spec, span = _spec(hyp), (runner.research(hyp)[0], until)
    return panels.build(
        seal.sealed(ws, spec, shut, span, zone=calendar.zone),
        spec,
        span,
        resolution=hyp.resolution,
        warmup=hyp.warmup.sessions if hyp.warmup is not None else 0,
    )


def _inside(panel: Panel, shut: Window | None) -> Mask:
    """The panel's sessions inside the sealed window."""
    return np.array([shut is not None and shut[0] <= day <= shut[1] for day in panel.days])


def _scored(panel: Panel, hyp: Hypothesis) -> Mask:
    """The panel's origins the research window scores, as a card's reference counts them."""
    target = targets.resolve(_spec(hyp))
    y = targets.compute(target, panel.bars[panel.target], panel.signals).y
    return references.scored_set(panel, y, target.horizons, runner.research(hyp))


def _early(panel: Panel) -> Ints:
    """How long before each session's scheduled close its last bar of the target is stamped."""
    bars = panel.bars[panel.target]
    return bars.closes - bars.stamps.max(axis=1)


def _short(panel: Panel, scored: Mask) -> Mask:
    """The sessions the target's bars stop early in: at or before the decision instant, or
    further from the scheduled close than on any origin research scored. Neither alone is
    enough: a day loaded just after its decision holds a bar past it, and a research window with
    one early halt would let any day stop as early."""
    bars, early = panel.bars[panel.target], _early(panel)
    undecided = bars.stamps.max(axis=1) <= bars.decisions
    return ~panel.missing & (undecided | (early > early[scored].max(initial=0)))


def _held_whole(panel: Panel, scored: Mask, short: Mask) -> None:
    """Refuse an origin, or a session before it, that a card's own scored set would not read: one
    with no data, one cut short, or an origin with no bar by its decision. One with no data says
    the newest session before it the forecast reads a bar of, so a catalog left weeks behind
    reads as that and not as one missing day."""
    bars, early = panel.bars[panel.target], _early(panel)
    decided, last = targets.decided(bars), bars.stamps.max(axis=1)
    minute = 60 * NS_PER_SECOND
    for t in (len(panel.days) - 1, len(panel.days) - 2):
        at = f"{_moment(int(bars.decisions[t])):%H:%M}Z"
        if last[t] == NO_STAMP:
            held = [
                day
                for day, stamp in zip(panel.days[:t], last[:t], strict=True)
                if stamp != NO_STAMP
            ]
            newest = f" (the newest session it reads a bar of is {held[-1]})" if held else ""
            why = f"no bar of its session{newest}"
        elif t == len(panel.days) - 1 and not decided[t]:
            why = f"no bar by its decision at {at}"
        elif not panel.missing[t] and not short[t]:
            continue
        elif panel.clipped[t]:
            why = "no bar in a stretch of its trade date the market trades outside regular hours"
        elif last[t] <= bars.decisions[t]:
            why = f"no bar after its decision at {at}"
        else:
            why = (
                f"its last bar is {early[t] // minute} minute(s) before the close, and no scored "
                f"research session's was more than {early[scored].max(initial=0) // minute}"
            )
        raise PreconditionError(
            f"{panel.target} is not held whole on {panel.days[t]}: {why}, and a forecast from an "
            "older session would pass for today's",
            remedy=_RELOAD,
        )


def _inputs(panel: Panel, resolution: str, scored: Mask) -> list[IssuedInput]:
    """How old each input but the target's own bars is at the origin, and the oldest it was at an
    origin research scored, in sessions, a forecaster being handed values and no stamps.

    An instrument's bars are as new as they can be when the session being decided holds one by
    its decision, and are otherwise as old as the sessions since the last session that holds any:
    at a decision its newest bar is the newest of today's slots to it and of every slot of the
    sessions before, which a forecaster is handed whole, and a session with none by its decision
    hands it nothing of that session however late the last one before it printed. A daily bar, a
    bar outside regular hours or a signal is as old as the sessions between the decision that first
    could read its newest point and the one that reads it, the freshest of each being published
    before the session it is read in closes."""
    at = panel.bars[panel.target].decisions
    days = np.arange(len(at))
    read: dict[str, tuple[Ints, Ints]] = {}
    for name, bars in panel.bars.items():
        if name != panel.target:
            today = np.where(bars.stamps <= at[:, None], bars.stamps, NO_STAMP).max(axis=1)
            whole = np.concatenate([[NO_STAMP], bars.stamps.max(axis=1)[:-1]])
            any_bar = (bars.stamps != NO_STAMP).any(axis=1)
            held = np.maximum.accumulate(np.where(any_bar, days, -1))
            last = np.where(today != NO_STAMP, days, np.concatenate([[-1], held[:-1]]))
            stamps = np.maximum(np.maximum.accumulate(whole), today)
            read[f"{name} {resolution}"] = (stamps, days - last)
    for name, bars in panel.bars.items():
        if bars.extended is not None:
            printed = bars.extended.stamps
            stamps = np.concatenate([[NO_STAMP], printed])[np.searchsorted(printed, at, "right")]
            aged = days - np.searchsorted(at, stamps, side="left")
            read[f"{name} {resolution} outside regular hours"] = (stamps, aged)
    for name, daily in panel.daily.items():
        stamps = np.concatenate([[NO_STAMP], daily.stamps])[daily.seen]
        read[f"{name} {DAILY}"] = (stamps, days - np.searchsorted(at, stamps, side="left"))
    for (type_id, _), signal in panel.signals.items():
        stamps = signal.stamps
        read.setdefault(type_id, (stamps, days - np.searchsorted(at, stamps, side="left")))
    found = []
    for name, (stamps, age) in read.items():
        known, newest = stamps != NO_STAMP, int(stamps[-1])
        held = scored & known
        found.append(
            IssuedInput(
                name=name,
                published_at=_moment(newest) if known[-1] else None,
                sessions=int(age[-1]) if known[-1] else None,
                scored_on=int(age[held].max()) if held.any() else None,
            )
        )
    return found


def _stale(read: IssuedInput) -> str | None:
    """Why an input at the origin is not one research scored a forecaster on, or `None`."""
    if read.scored_on is None:
        return None
    if read.sessions is None:
        return f"{read.name} has published nothing by this origin"
    if read.sessions <= read.scored_on:
        return None
    return (
        f"{read.name} is {read.sessions} session(s) old, and no scored research origin read one "
        f"older than {read.scored_on}"
    )


# --- the number, and its record ----------------------------------------------------------


def _answered(
    named: str, answers: NDArray[np.float64], reference: references.Reference, origin: date
) -> None:
    """Refuse the whole forecast where one horizon's answer is none. The runner checks the
    origins the reference scores, and the last origin is never one of them."""
    loss = LOSSES[reference.loss]
    outside = np.flatnonzero(~loss.inside(answers))
    if outside.size:
        column = int(outside[0])
        raise PreconditionError(
            f"{named} answered {float(answers[column])!r} at {origin} for "
            f"{reference.horizons[column]} session(s) ahead, and a forecast is finite and inside "
            f"the {loss.id} loss's domain, {loss.domain}; none of its horizons is given",
            remedy="name another card with `--sha`; `kanso forecast show ID --sha S` prints what "
            "this one answered on research",
        )


def _horizon(
    calendar: Calendar,
    ahead_of: list[date],
    reference: references.Reference,
    naive: str,
    column: int,
    value: float,
) -> IssuedHorizon:
    """One horizon at the reference's last session: the session it is of, the `h`-th of
    `ahead_of`, with its open and close on the calendar as it stands, the answer and the naive's,
    `None` where the naive has none there."""
    h = reference.horizons[column]
    session, beside = ahead_of[h - 1], float(reference.naives[naive][-1, column])
    closes = calendar.close_at(session)
    assert closes is not None and calendar.hours is not None  # a session of the calendar's hours
    opens = panels._instant(session, calendar.hours[0], ZoneInfo(calendar.zone))
    return IssuedHorizon(
        h=h,
        session=session,
        opens_at=_moment(opens),
        closes_at=closes.astimezone(UTC),
        value=value,
        naive=naive,
        naive_value=beside if np.isfinite(beside) else None,
    )


def _keep(store: StateStore, hyp_id: str, record: IssuedForecast) -> tuple[IssuedForecast, bool]:
    """The forecast recorded, or the one already recorded that differs from it in nothing but
    when it was given, and whether it was."""
    detail = record.model_dump(mode="json")
    with store.transaction():
        for event in store.events(kind=ISSUED, subject=hyp_id):
            if {**event.detail, "issued_at": None} == {**detail, "issued_at": None}:
                return IssuedForecast.model_validate(event.detail), True
        store.event(ISSUED, hyp_id, detail)
    return record, False


def _moment(ns: int) -> datetime:
    """An instant in nanoseconds as a UTC one, to the second."""
    return datetime.fromtimestamp(ns // NS_PER_SECOND, tz=UTC)


def _dated(panel: Panel, kept: Mask) -> list[date]:
    return [day for day, held in zip(panel.days, kept, strict=True) if held]


# --- what a recorded forecast met --------------------------------------------------------


@dataclass(frozen=True, eq=False)
class _Realised:
    """What the sessions held by now say of one file's target: its panel's `days`, how many of
    them have ended for it — every one, or, of a target that reads whole trade dates, all but the
    last, whose evening is read with the session after it — which are not held whole and which are
    sealed, and the outcomes, sessions × `horizons`, with the loss they are scored by."""

    days: tuple[date, ...]
    ended: int
    lacking: Mask
    sealed: Mask
    horizons: tuple[int, ...]
    y: NDArray[np.float64]
    loss: str
    tau: float | None


def _realised(panel: Panel, hyp: Hypothesis, shut: Window | None) -> _Realised:
    target = targets.resolve(_spec(hyp))
    return _Realised(
        days=panel.days,
        ended=len(panel.days) - int(targets.all_hours(target.params)),
        lacking=panel.missing | _short(panel, _scored(panel, hyp)),
        sealed=_inside(panel, shut),
        horizons=target.horizons,
        y=targets.compute(target, panel.bars[panel.target], panel.signals).y,
        loss=loss_of(hyp),
        tau=target.tau,
    )


def _met(record: IssuedForecast, held: _Realised) -> tuple[Met, ...]:
    """Each horizon's state, outcome and losses, the `h`-th session after the origin counted as
    a card counts it."""
    t = bisect_left(held.days, record.origin)
    return tuple(_met_at(each, held, t) for each in record.horizons)


def _met_at(given: IssuedHorizon, held: _Realised, t: int) -> Met:
    reached = slice(t, t + given.h + 1)
    if t + given.h >= held.ended:
        return Met(given.h, "open")
    if held.sealed[reached].any():
        return Met(given.h, "sealed")
    y = float(held.y[t, held.horizons.index(given.h)])
    if held.lacking[reached].any() or np.isnan(y):
        return Met(given.h, "missing")
    return Met(given.h, "known", y, _lost(held, y, given.value), _lost(held, y, given.naive_value))


def _lost(held: _Realised, y: float, f: float | None) -> float | None:
    """The loss of `f` on `y` by the rule a card is scored with, `None` where it scores none."""
    loss = LOSSES[held.loss]
    if f is None or not loss.scores(y) or not loss.inside(f):
        return None
    return float(loss(y, f, held.tau))


__all__ = ["ISSUED", "Given", "Met", "Standing", "ahead", "early_closes", "issued", "loss_of"]
