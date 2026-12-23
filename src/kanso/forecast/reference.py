"""A forecast run's reference: its outcomes, the window it scores, and the bar a forecaster must
beat there.

`build` reads a decision panel once and computes, in package arithmetic, everything a forecast
is scored against on one window by one loss: the outcomes `Y` and their stamps, the target's
partial proxy, every offered naive member's forecasts `N`, the scored set `T`, each scored
origin's weight, and per horizon the strongest eligible member `k*_h` with its weighted loss
`c_h`, which every forecast scored against the reference shares. `encode` and `decode` turn a
reference into canonical bytes and back, losing nothing, and `Reference.sha` is the sha256 of
those bytes, the address it is stored under.

**The history before the window.** A reference is struck only on a window with
`kanso.forecast.naive.NAIVE_HISTORY + h_m` sessions of the panel before it, the history that
defines every member of the library at every horizon from the window's first origin. On less, the
members it leaves undefined would be ineligible and the bar set among the rest, lower than the
library's; so `build` refuses it, naming the warmup that would hold it.

**The scored set.** Origin `t` is scored where all of these hold:

* session `t`'s date lies in the window being read;
* every `y_{t,h}` is defined, which no outcome read to the end of the window's last trade date
  is (`hours: all`, `kanso.forecast.targets`);
* the last target session, `t + h_m`, is a session of the panel dated no later than the window's
  end;
* no session from `t − 1` to `t + h_m` is missing (`kanso.forecast.panel.Panel.missing`);
* session `t` holds a bar at or before `τ_t` (`kanso.forecast.targets.decided`).

The last two rules are what a missing session means for scoring. Every session an outcome of `t`
reads lies in `t+1..t+h_m`. Session `t`, to `τ_t`, is read by the partial, by `σ̂_t` and by
every decision price the outcomes and members take there; and session `t − 1`'s close by the gap
`σ̂_t` always carries, as does a partial with the gap in it — a gap's own, a realised variance's
with `gap: true`. So an origin is scored only where all of that is held: none of those sessions
missing, and session `t` holding a bar by its decision, without which nothing its partial or
`σ̂_t` reads has printed. Both are known by `τ_t`. Scored where either failed, every member that
reads the partial or the scale would be undefined at that origin, and so ineligible across the
whole window: one hole would lower the bar at every origin.

A session that is missing is never blanked: blanking would hide bars stamped before a later
decision behind a fact — that the session is missing — learnt only after it, and a forecast
could then read the future. A missing session with no bar leaves every value that reads it
undefined, which the history of every naive member skips; a full day whose stream ends like an
early close's keeps the bars it holds, read as a forecaster at a later origin reads them.

**Fold weights.** The window's bounds `[its first day's midnight, the day after its last's)` are
cut into `folds` equal calendar spans, exactly as `kanso.criteria.reality.layout` and
`CardRun.folds` cut them, and origin `t` falls in the span holding its decision instant `τ_t`.
Each scored origin weighs `w_t = 1 / (folds · n_k(t))`, `n_k` the scored origins in its fold, so
the weights sum to one and each fold counts alike; on equal folds `w_t = 1/n`. A fold that scores
no origin is refused: it would carry a weight nothing holds.

**The bar.** Each member's forecasts are kept as float32, the width a forecaster's answers are
stored at, and eligibility, the selection and `c_h` all read those float32 values, so a forecaster
that answers a stored member's forecast scores exactly that member's loss, which is never below
`c_h` (`kanso.forecast.naive.strongest`). A horizon with no eligible member is refused, naming why
each is not — with the history the window has, it takes the catalog's holes before an origin to
leave every member undefined there — and so is one whose strongest member's loss is zero: the bar
is exact there, and there is nothing to forecast.

**The caller's mistakes.** A panel of another instrument than the target's, a window outside the
panel's, and a scored origin decided outside its window raise `ValueError`, as a malformed `Bars`
does: the caller builds the panel from the same block, over the window it scores, and every
session the calendar holds hours for lies inside its own UTC date, so no hypothesis reaches them.

**What the bytes pin.** The target's digest, the loss and its level, the window, the folds, the
panel's sha — which pins every session's date, open, close and decision instant, and the
builder's version — and every array, little-endian, under a `FORMAT` that moves whenever these
bytes would be laid out differently.
"""

from __future__ import annotations

import base64
import json
from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.run import NS_PER_SECOND, midnight_ns
from kanso.data.closures import Calendar
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast import naive, targets
from kanso.forecast.losses import admitted
from kanso.forecast.panel import BUILDER, Panel, _closing, _schedule, _sessions
from kanso.schemas.duration import parse_duration
from kanso.schemas.forecast import ForecastSpec

Array = NDArray[np.float64]
Ints = NDArray[np.int64]
Mask = NDArray[np.bool_]

FORMAT: Final = 1
"""The layout of a reference's bytes; it moves whenever `encode` would write one differently."""

HYPOTHESIS: Final = "hypotheses/ID/hypothesis.yaml"
"""The file a remedy edits, `ID` the hypothesis's id: a reference is built from its block."""

REPIN: Final = f"re-pin it with `kanso hyp add {HYPOTHESIS}`"
"""What follows an edit of that file, so that the next run reads it."""


@dataclass(frozen=True, eq=False)
class Reference:
    """What every card of a run is scored against.

    `target` is the target's digest, `loss` the objective's loss and `tau` its level; `window`
    the window scored and `folds` the spans it is weighted in; `days` and `decisions` each
    session's date and decision instant; `y` and `stamps` the outcomes, sessions × horizons;
    `partial` the target's partial proxy, where its quantity has one; `naives` each offered
    member's forecasts, float32, sessions × horizons; `scored` the scored set and `weights` each
    session's weight, zero off it; `refused` each member the target's shape does not admit, with
    the reason; `reasons` why each offered member is not eligible at each horizon, `None` where
    it is; `strongest` and `normaliser` `k*_h` and `c_h` per horizon; `losses` each member's
    weighted loss per horizon, `None` where it is not eligible; `panel_sha` and `builder` the
    panel it was read from.
    """

    target: str
    loss: str
    tau: float | None
    horizons: tuple[int, ...]
    window: tuple[date, date]
    folds: int
    days: tuple[date, ...]
    decisions: Ints
    y: Array
    stamps: Ints
    partial: Array | None
    naives: Mapping[str, NDArray[np.float32]]
    scored: Mask
    weights: Array
    refused: Mapping[str, str]
    reasons: Mapping[str, tuple[str | None, ...]]
    strongest: tuple[str, ...]
    normaliser: tuple[float, ...]
    losses: Mapping[str, tuple[float | None, ...]]
    panel_sha: str
    builder: int

    @property
    def sha(self) -> str:
        """The sha256 of the reference's canonical bytes: the address it is stored under."""
        return sha256(encode(self)).hexdigest()

    @property
    def baseline(self) -> Array:
        """`b_{t,h}`: the strongest member's forecast at every origin and horizon, as float64."""
        return np.column_stack(
            [
                self.naives[name][:, column].astype(np.float64)
                for column, name in enumerate(self.strongest)
            ]
        )


def build(
    panel: Panel,
    spec: ForecastSpec,
    *,
    loss: str,
    folds: int,
    window: tuple[date, date] | None = None,
) -> Reference:
    """The reference of `spec`'s target over `panel`, scored on `window` — the panel's own
    unless given, and inside it either way — by `loss` on `folds` equal spans."""
    target = targets.resolve(spec)
    if panel.target != target.instrument:
        raise ValueError(f"reference: the panel is of {panel.target}, not {target.instrument}")
    scores = admitted(target.functional, target.support)
    if loss not in scores:
        raise ValidationError(
            f"objective: {loss} does not score a {target.functional} of a {target.support} target",
            remedy=f"set objective.id to {' or '.join(f'skill_{each}' for each in scores)}",
        )
    read = panel.window if window is None else window
    if not panel.window[0] <= read[0] <= read[1] <= panel.window[1]:
        raise ValueError(f"reference: the window {read} is not inside the panel's {panel.window}")
    before = bisect_left(panel.days, read[0])
    needed = naive.NAIVE_HISTORY + max(target.horizons)
    if before < needed:
        raise PreconditionError(
            f"{read[0]} to {read[1]} has {before} session(s) of {target.instrument} before it, "
            "and every naive member is defined at every horizon from the first origin only "
            f"behind {needed}: the library's longest history, {naive.NAIVE_HISTORY} sessions, "
            f"and the longest horizon, {max(target.horizons)}",
            remedy=f"raise warmup.sessions to at least {needed} in {HYPOTHESIS}, then {REPIN}",
        )
    bars = panel.bars[panel.target]
    outcomes = targets.compute(target, bars, panel.signals)
    scored = scored_set(panel, outcomes.y, target.horizons, read)
    if not scored.any():
        raise PreconditionError(
            f"{read[0]} to {read[1]} scores no origin of {target.instrument}: none has every "
            "horizon's outcome defined inside the window, a bar by its decision and no missing "
            f"session from the one before it, among {_listed(panel.missing_days)}",
            remedy=f"declare a window that holds more sessions than the longest horizon, clear "
            f"of the missing ones, in {HYPOTHESIS}, then {REPIN}",
        )
    targets.check_outcomes(target, loss, outcomes, panel.days, scored)
    weights = fold_weights(bars.decisions, scored, read, folds)
    forecasts = naive.forecasts(naive.inputs(target, bars, outcomes))
    stored = {name: values.astype(np.float32) for name, values in forecasts.items()}
    chosen = naive.strongest(
        outcomes.y, stored, scored, weights, loss, target.tau, list(panel.days)
    )
    _check(chosen, target.horizons, panel, scored)
    return Reference(
        target=targets.digest(target),
        loss=loss,
        tau=target.tau,
        horizons=target.horizons,
        window=read,
        folds=folds,
        days=panel.days,
        decisions=bars.decisions.astype(np.int64),
        y=outcomes.y,
        stamps=outcomes.stamps.astype(np.int64),
        partial=outcomes.partial,
        naives=stored,
        scored=scored,
        weights=weights,
        refused=naive.refusals(target),
        reasons=chosen.reasons,
        strongest=tuple(name for name in chosen.members if name is not None),
        normaliser=chosen.normaliser,
        losses=chosen.losses,
        panel_sha=panel.sha,
        builder=BUILDER,
    )


def scored_set(
    panel: Panel, y: Array, horizons: tuple[int, ...], window: tuple[date, date]
) -> Mask:
    """The origins of `panel` that `window` scores: dated inside it, every outcome `y` at
    `horizons` defined, the last target session a session of the panel dated no later than its
    end, no session from the one before the origin to that one missing, and the origin's own
    session holding a bar by its decision instant."""
    days, missing = panel.days, panel.missing
    decided = targets.decided(panel.bars[panel.target])
    count, reach = len(days), max(horizons)
    found = np.zeros(count, dtype=bool)
    for t, day in enumerate(days):
        last = t + reach
        found[t] = (
            window[0] <= day <= window[1]
            and last < count
            and days[last] <= window[1]
            and bool(decided[t])
            and not np.isnan(y[t]).any()
            and not missing[max(t - 1, 0) : last + 1].any()
        )
    return found


def scorable(calendar: Calendar, spec: ForecastSpec, window: tuple[date, date], folds: int) -> None:
    """Refuse a window one of whose folds can score no origin however whole the data is, read off
    the target's calendar alone: the origins `scored_set` finds where every session holds its bars
    and every outcome is defined that the window's reads can define, weighed as `fold_weights`
    weighs them; and one whose last origins are for sessions past the calendar's span, which no
    panel of it can schedule. So a window of certification is refused before a point of it is
    read."""
    days = _sessions(calendar, window, 0)
    _schedule(calendar, days, max(spec.horizons))
    lead = parse_duration(spec.decision.before_close, "forecast.decision.before_close")
    decisions = np.array(
        [int((_closing(calendar, day) - lead).timestamp()) * NS_PER_SECOND for day in days],
        dtype=np.int64,
    )
    ended = len(days) - int(targets.all_hours(spec.target.params))
    scored = np.arange(len(days)) + max(spec.horizons) < ended
    fold_weights(decisions, scored, window, folds)


def fold_weights(decisions: Ints, scored: Mask, window: tuple[date, date], folds: int) -> Array:
    """Each origin's weight: `1 / (folds · n_k)` on a scored origin, `n_k` the scored origins in
    the span of `folds` equal spans of `window` holding its decision instant; zero elsewhere."""
    if folds < 1:
        raise ValidationError(f"folds: {folds} is not a positive number of folds")
    opens = midnight_ns(window[0])
    closes = midnight_ns(window[1] + timedelta(days=1))
    edges = np.array([opens + ((closes - opens) * i) // folds for i in range(folds + 1)])
    fold = np.searchsorted(edges, decisions, side="right") - 1
    if np.any(scored & ((fold < 0) | (fold >= folds))):
        raise ValueError("fold_weights: a scored origin is decided outside the window")
    counts = np.bincount(fold[scored], minlength=folds)
    if (counts == 0).any():
        empty = [str(i + 1) for i in np.flatnonzero(counts == 0)]
        raise PreconditionError(
            f"fold {', '.join(empty)} of the {folds} equal spans of {window[0]} to {window[1]} "
            "scores no origin, so it would carry a weight no origin holds",
            remedy="set `[research] folds` in kanso.toml to fewer folds, or declare a longer "
            f"window in {HYPOTHESIS}, then {REPIN}",
        )
    return np.where(scored, 1.0 / (folds * counts[np.clip(fold, 0, folds - 1)]), 0.0)


def encode(reference: Reference) -> bytes:
    """The reference as canonical JSON: keys sorted, no whitespace, each array base64 of its
    little-endian bytes beside its dtype and shape."""
    document = {
        "format": FORMAT,
        "target": reference.target,
        "loss": reference.loss,
        "tau": reference.tau,
        "horizons": list(reference.horizons),
        "window": [reference.window[0].isoformat(), reference.window[1].isoformat()],
        "folds": reference.folds,
        "days": [day.isoformat() for day in reference.days],
        "decisions": _array(reference.decisions),
        "y": _array(reference.y),
        "stamps": _array(reference.stamps),
        "partial": None if reference.partial is None else _array(reference.partial),
        "naives": {name: _array(values) for name, values in reference.naives.items()},
        "scored": _array(reference.scored),
        "weights": _array(reference.weights),
        "refused": dict(reference.refused),
        "reasons": {name: list(values) for name, values in reference.reasons.items()},
        "strongest": list(reference.strongest),
        "normaliser": list(reference.normaliser),
        "losses": {name: list(values) for name, values in reference.losses.items()},
        "panel_sha": reference.panel_sha,
        "builder": reference.builder,
    }
    text = json.dumps(document, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8")


def decode(payload: bytes) -> Reference:
    """The reference `encode` wrote; a format this version does not read is refused."""
    document = json.loads(payload)
    if document.get("format") != FORMAT:
        raise ValidationError(
            f"reference: format {document.get('format')!r} is not the {FORMAT} this version reads",
            remedy="run kanso at the version that wrote it, or begin a new run with "
            "`kanso research begin ID`",
        )
    return Reference(
        target=document["target"],
        loss=document["loss"],
        tau=document["tau"],
        horizons=tuple(document["horizons"]),
        window=(
            date.fromisoformat(document["window"][0]),
            date.fromisoformat(document["window"][1]),
        ),
        folds=document["folds"],
        days=tuple(date.fromisoformat(day) for day in document["days"]),
        decisions=_read(document["decisions"]),
        y=_read(document["y"]),
        stamps=_read(document["stamps"]),
        partial=None if document["partial"] is None else _read(document["partial"]),
        naives={name: _read(values) for name, values in document["naives"].items()},
        scored=_read(document["scored"]),
        weights=_read(document["weights"]),
        refused=document["refused"],
        reasons={name: tuple(values) for name, values in document["reasons"].items()},
        strongest=tuple(document["strongest"]),
        normaliser=tuple(document["normaliser"]),
        losses={name: tuple(values) for name, values in document["losses"].items()},
        panel_sha=document["panel_sha"],
        builder=document["builder"],
    )


def _check(chosen: naive.Strongest, horizons: tuple[int, ...], panel: Panel, scored: Mask) -> None:
    """Refuse a horizon no member is eligible at, or one the strongest member forecasts
    exactly."""
    first = panel.days[int(np.argmax(scored))]
    for column, h in enumerate(horizons):
        name = chosen.members[column]
        if name is None:
            reasons = "; ".join(f"{member} {why[column]}" for member, why in chosen.reasons.items())
            raise PreconditionError(
                f"no naive member is eligible at h = {h} from {first}: {reasons or 'none offered'}"
                f"; the sessions of {panel.target} missing: {_listed(panel.missing_days)}",
                remedy="fill the missing sessions with `kanso data backfill --loader ID --spec "
                f"FILE`, or start the window after them in {HYPOTHESIS}, then {REPIN}",
            )
        if chosen.normaliser[column] == 0.0:
            raise PreconditionError(
                f"{name} forecasts every scored outcome at h = {h} exactly, so there is "
                "nothing to forecast there",
                remedy=f"forecast another target, or drop this horizon from forecast.horizons, "
                f"in {HYPOTHESIS}, then {REPIN}",
            )


def _listed(days: tuple[date, ...]) -> str:
    return ", ".join(day.isoformat() for day in days) if days else "none"


def _array(values: NDArray[Any]) -> dict[str, Any]:
    little = values.dtype.newbyteorder("<")
    return {
        "dtype": little.str,
        "shape": list(values.shape),
        "data": base64.b64encode(np.ascontiguousarray(values, dtype=little).tobytes()).decode(),
    }


def _read(payload: Mapping[str, Any]) -> Any:
    raw = base64.b64decode(payload["data"])
    values = np.frombuffer(raw, dtype=np.dtype(payload["dtype"])).reshape(payload["shape"])
    return values.astype(values.dtype.newbyteorder("="))


__all__ = [
    "FORMAT",
    "Reference",
    "build",
    "decode",
    "encode",
    "fold_weights",
    "scorable",
    "scored_set",
]
