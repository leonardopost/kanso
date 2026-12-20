"""Hand-built forecasts for the criteria suite: a forecast hypothesis, a reference, the answers
scored against it, and searches of forecasters drawn to a design.

A reference here is built the way `kanso.forecast.reference.build` builds one from a panel,
from the pieces that matter to a score — each session's decision instant, the scored set and
its fold weights (`fold_weights`), the outcomes, the library's answers and the strongest member
of them at each horizon (`naive.strongest`) — without a catalog or a panel, so a test states
every outcome and every answer itself.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil, sqrt
from typing import Any

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.run import NS_PER_DAY, ForecastRun, midnight_ns
from kanso.forecast import naive
from kanso.forecast.naive import NAIVE_HISTORY
from kanso.forecast.reference import Reference, fold_weights
from kanso.schemas import Hypothesis

START = date(2024, 1, 1)
DECIDED_NS = (19 * 60 + 50) * 60 * 1_000_000_000
"""Every session's decision instant after its midnight: ten minutes before a 16:00 New York
close in winter, as UTC."""

FORECAST_HYPOTHESIS: dict[str, Any] = {
    "schema": 1,
    "id": "rv_forecast",
    "title": "Tomorrow's realised variance",
    "thesis": "Today's partial variance carries tomorrow's.",
    "mechanism": "vol",
    "universe": ["DEMO"],
    "horizon": "1w",
    "resolution": "1m",
    "data_requirements": ["bar"],
    "windows": {
        "research": {"start": "2022-01-03", "end": "2024-12-31"},
        "certification": {"start": "2025-03-03", "end": "2025-12-31"},
        "forward": {"start": "2026-01-05"},
    },
    "warmup": {"sessions": NAIVE_HISTORY + 5},
    "forecast": {
        "target": {
            "instrument": "DEMO",
            "quantity": "realised_variance",
            "params": {"grid": "5m", "gap": True, "span": "day"},
        },
        "functional": "mean",
        "horizons": [1, 2, 3, 4, 5],
        "decision": {"before_close": "10m"},
        "panel": {"grid": "1m", "instruments": ["DEMO"]},
    },
}
"""A forecast of a positive target's mean, unclassified."""


def make_forecast_hyp(**overrides: Any) -> Hypothesis:
    """The forecast hypothesis, with any field replaced; `target` replaces its target alone."""
    fields = {**FORECAST_HYPOTHESIS, **overrides}
    if "target" in overrides:
        fields["forecast"] = {**FORECAST_HYPOTHESIS["forecast"], "target": fields.pop("target")}
    return Hypothesis.model_validate(fields)


def session_days(
    origins: int, folds: int, short: float = 0.0
) -> tuple[list[date], tuple[date, date]]:
    """`origins` days in a window of `folds` equal spans, a day apart but for the second span,
    which lacks `short` of its days — sessions the calendar opened and the catalog left empty —
    so its fold scores fewer origins than the others; and the window."""
    per = ceil(origins / (folds - short))
    span = per * folds
    kept = [day for day in range(span) if not per <= day < per + round(short * per)][:origins]
    return [START + timedelta(days=day) for day in kept], (START, START + timedelta(days=span - 1))


def a_reference(
    y: NDArray[np.float64],
    naives: Mapping[str, NDArray[np.float64]],
    *,
    loss: str,
    tau: float | None = None,
    folds: int = 4,
    short: float = 0.0,
    warmup: int = 3,
) -> Reference:
    """The reference of outcomes `y` and library answers `naives`, each scored origins by
    horizons, at horizons one to the columns' count: `warmup` unscored sessions before the
    window, whose outcomes and answers are NaN, and the scored ones laid out by
    `session_days`, the strongest member chosen at each horizon after the fact."""
    origins, deepest = y.shape
    scored_days, window = session_days(origins, folds, short)
    days = [START - timedelta(days=warmup - i) for i in range(warmup)] + scored_days
    decisions = np.asarray([midnight_ns(day) + DECIDED_NS for day in days], dtype=np.int64)
    scored = np.asarray([False] * warmup + [True] * origins)
    blank = np.full((warmup, deepest), np.nan)
    full_y = np.vstack([blank, y])
    members = {
        name: np.vstack([blank, values]).astype(np.float32) for name, values in naives.items()
    }
    weights = fold_weights(decisions, scored, window, folds)
    chosen = naive.strongest(full_y, members, scored, weights, loss, tau, days)
    horizons = tuple(range(1, deepest + 1))
    return Reference(
        target="0" * 64,
        loss=loss,
        tau=tau,
        horizons=horizons,
        window=window,
        folds=folds,
        days=tuple(days),
        decisions=decisions,
        y=full_y,
        stamps=decisions[:, None] + np.asarray(horizons, dtype=np.int64)[None, :] * NS_PER_DAY,
        partial=None,
        naives=members,
        scored=scored,
        weights=weights,
        refused={},
        reasons=chosen.reasons,
        strongest=tuple(str(member) for member in chosen.members),
        normaliser=chosen.normaliser,
        losses=chosen.losses,
        panel_sha="1" * 64,
        builder=1,
    )


def a_run(reference: Reference, answers: NDArray[np.floating]) -> ForecastRun:
    """A forecaster's run against `reference`: `answers` at its scored origins, scored origins
    by horizons, and NaN at the warmup's, which no score reads."""
    full = np.full(reference.y.shape, np.nan, dtype=np.float32)
    full[reference.scored] = np.asarray(answers, dtype=np.float32)
    return ForecastRun(
        window=reference.window,
        origins_ns=tuple(int(at) for at in reference.decisions),
        scored=tuple(bool(kept) for kept in reference.scored),
        horizons=reference.horizons,
        forecasts=full,
        reference_sha=reference.sha,
    )


@dataclass(frozen=True)
class Panel:
    """A drawn reading: the outcomes, the library's answers and the trials', each origins by
    horizons, the trials' stacked first."""

    y: NDArray[np.float64]
    library: dict[str, NDArray[np.float64]]
    trials: NDArray[np.float64]


def persisting(rng: np.random.Generator, phi: float, shape: tuple[int, ...]) -> Any:
    """Normal noise of spread one, an AR(1) at `phi` along its last axis."""
    x = rng.standard_normal(shape)
    shock = x.copy()
    for step in range(1, shape[-1]):
        x[..., step] = phi * x[..., step - 1] + sqrt(1 - phi * phi) * shock[..., step]
    return x


def a_panel(
    rng: np.random.Generator,
    origins: int,
    deepest: int = 5,
    *,
    phi: float = 0.0,
    vol: float = 0.9,
    members: int = 1,
    spreads: tuple[float, ...] = (0.35,),
    member_spread: float = 0.35,
) -> Panel:
    """A positive target's outcomes at horizons one to `deepest` — a lognormal of mean one
    times a variance whose log is an AR(1) at `vol` of spread a half — and its mean forecast by
    `members` library members and one trial per entry of `spreads`. Every forecaster reports
    the variance times `exp(e)`, `e = s (ζ + ν/2)` for its spread `s`: `ζ` its error on each
    target session, an AR(1) at `phi` shared by every origin that forecasts that session, so
    the horizons overlap, and `ν` its error at each origin and horizon. A trial of the members'
    spread is exchangeable with each member, so no better in expectation than the strongest
    of them; one of a narrower spread is better than every one of them."""
    sessions = origins + deepest
    target = np.arange(origins)[:, None] + np.arange(1, deepest + 1)[None, :]
    log_variance = persisting(rng, vol, (sessions,)) * 0.5
    variance = np.exp(log_variance)
    outcome = variance * np.exp(0.9 * rng.standard_normal(sessions) - 0.405)

    def answered(spread: float) -> Any:
        own = persisting(rng, phi, (sessions,))[target]
        noise = 0.5 * rng.standard_normal(target.shape)
        return variance[target] * np.exp(spread * (own + noise))

    library = {f"m{index}": answered(member_spread) for index in range(members)}
    trials = np.stack([answered(spread) for spread in spreads])
    return Panel(y=outcome[target], library=library, trials=trials)
