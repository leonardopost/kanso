"""A forecast's skill: the share of its strongest naive's loss it removes, and that share's
error.

A forecast hypothesis is scored on the answers its forecaster gave (`ForecastRun`) against the
reference every card of its run shares (`kanso.forecast.reference.Reference`): the outcomes,
each origin's weight, and at each horizon the strongest naive `k*_h` with its weighted loss
`c_h`, chosen after the fact on the window being read. Over the scored origins `T`, each
weighing `w_t = 1 / (F · n_k)` for the `n_k` scored origins of its fold, and the `m` horizons:

    d_th = L(y_th, b_th) − L(y_th, f_th)               the loss differential, above nought better
    S_h  = 1 − Σ_t w_t L(y_th, f_th) / c_h             the window's skill at horizon h
    z_t  = (1/m) Σ_h d_th / c_h                         the atom, one number per origin
    u_t  = (1/m) Σ_h (d_th − S_h · L(y_th, b_th)) / c_h  its first-order influence

The objective is `skill = (1/m) Σ_h S_h = Σ_t w_t z_t`: the mean of the horizons' shares, each
horizon weighing alike, nought for no better than the strongest naive and 0.11 for removing
11% of its loss. A fold's value is the fold's mean of `z`, so the objective is the mean of its
fold values, as every objective is. Its error is the first-order error of that ratio of means,
read off `u` — which carries the estimation of `c_h` and equals `z` only where `S_h` is nought —
as `sqrt(Σ_k s_u² λ_u / n_k) / F`, the long-run factor `λ_u` the worst over the ladder of lags
(`ladder`). The weights sum `u` to nought.

**A copy of a naive scores at most nought, exactly.** `S_h` is struck from the forecaster's
weighted loss summed as the reference summed every member's — the same weights, the same order,
`math.fsum` — against `c_h` as the reference stored it, so a forecaster that answers with any
member of the library has a weighted loss at or above the least of them, and a skill at or
below nought at every horizon on any folds, to the last bit.

**The ladder.** The horizons overlap — an origin's answer at five sessions and the next
origin's at four read four of the same sessions — and a loss differential persists well past
that overlap where volatility does, so an error read at the customary Newey–West lag is read
short. Each long-run factor is the worst of three lags, `max(⌊4(n/100)^(2/9)⌋, 2·h_m)`,
`max(h_m + 4, ⌈n^(1/3)⌉)` and `⌈√n⌉`, each at most a quarter of the `n` scored origins, `h_m`
the deepest horizon: 10, 15 and 58 over 3,265 origins at a deepest horizon of five, 10, 9 and 14
over 189. A reality check of the skill reads the same ladder on the same grid (`grid`), so the
subject and its null are studentized by one rule.

**The keep rule** compares two cards of one reference origin by origin: their difference is
`skill_A − skill_B`, with its error read off `u_A − u_B` over the same ladder, since the
baseline's loss and `c_h` are the same number in both and cancel. Two runs scored against
different references are not paired: the comparison is refused, never approximated.

**The linearised atom** `a_t = skill + u_t` is what a reality check resamples (`atoms`): with
`c_h` held, a resample of `z` varies like `z` while its error, read off `u`, varies like `u`,
and the two part where a forecaster's `S_h` is away from nought; a resample of `a` varies like
`u`, the first-order expansion of re-choosing `c_h` on every resample, in one channel.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from math import ceil, floor, fsum, sqrt
from types import MappingProxyType
from typing import TYPE_CHECKING, Final
from weakref import WeakKeyDictionary

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.quantities import variances_of_means
from kanso.criteria.reality import Layout, layout
from kanso.criteria.run import ForecastRun
from kanso.errors import ValidationError
from kanso.forecast.losses import LOSSES

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from collections.abc import Mapping

    from kanso.criteria.objectives import ForecastObjective
    from kanso.forecast.reference import Reference

Array = NDArray[np.float64]

STATISTIC: Final = "skill"
"""What every skill objective's statistic is called, in `kanso.criteria.reality` and wherever a
search of them is resampled."""

_SHAS: WeakKeyDictionary[Reference, str] = WeakKeyDictionary()


def ladder(periods: int, deepest: int) -> tuple[int, ...]:
    """The lags a skill's error is read at, over `periods` scored origins whose deepest horizon
    is `deepest` sessions: the larger of the customary lag and twice the deepest horizon, the
    larger of that horizon and four more and the cube root of the origins, and the root of the
    origins, each at most a quarter of them."""
    customary = floor(4 * (periods / 100) ** (2 / 9))
    return tuple(
        min(periods // 4, lag)
        for lag in (
            max(customary, 2 * deepest),
            max(deepest + 4, ceil(periods ** (1 / 3))),
            ceil(sqrt(periods)),
        )
    )


def grid(run: ForecastRun, folds: int) -> Layout | None:
    """`run`'s scored origins laid out in `folds` equal spans of its window, read at its ladder
    of lags, or `None` where a span holds no scored origin (`kanso.criteria.reality.layout`)."""
    found = layout(run, folds)
    if found is None:
        return None
    return replace(found, lags=ladder(len(found.folds), max(run.horizons)))


@dataclass(frozen=True)
class Scored:
    """One forecaster's skill against its reference: the objective, each horizon's `S_h`, the
    atoms `z` and influences `u` of the scored origins in order, each horizon's own influence
    `u_th = (d_th − S_h · L(y_th, b_th)) / c_h` — scored origins by horizons, whose mean over the
    horizons is `u` and whose error is `S_h`'s (`error`) — and the grid they lie on."""

    skill: float
    horizons: tuple[float, ...]
    z: Array
    u: Array
    grid: Layout
    influences: Array


def score(run: ForecastRun, reference: Reference) -> Scored:
    """`run` scored against `reference` by the reference's own loss (module docstring).

    Refused where the run was answered against another reference, where its origins, scored
    set, horizons or window are not the reference's, where the scored origins leave a fold of
    the reference's empty, or where an answer at a scored origin is not finite and inside the
    loss's domain — the runner refuses that answer first, as a crash naming the origin."""
    sha = sha_of(reference)
    if run.reference_sha != sha:
        raise ValidationError(
            f"run: answered against the reference {run.reference_sha[:12]}, not {sha[:12]}, "
            "and a forecast is scored against the reference its answers were made for"
        )
    if (
        run.window != reference.window
        or run.horizons != reference.horizons
        or run.origins_ns != tuple(reference.decisions.tolist())
        or run.scored != tuple(reference.scored.tolist())
    ):
        raise ValidationError(
            f"run: its window, horizons, origins or scored set are not those of the reference "
            f"{sha[:12]} it names"
        )
    laid = grid(run, reference.folds)
    if laid is None:
        raise ValidationError(
            f"run: its scored origins leave one of the reference's {reference.folds} folds "
            "empty, so no weight is an origin's"
        )
    rule = LOSSES[reference.loss]
    origins = np.flatnonzero(reference.scored)
    weight = reference.weights[origins]
    answers = run.forecasts[origins].astype(np.float64)
    outside = ~rule.inside(answers)
    if outside.any():
        at, column = (int(index) for index in np.argwhere(outside)[0])
        day = reference.days[int(origins[at])]
        raise ValidationError(
            f"run: answered {float(answers[at, column])!r} at {day} for "
            f"{reference.horizons[column]} session(s) ahead, and a forecast is finite and inside "
            f"the {reference.loss} loss's domain, {rule.domain}, at every scored origin"
        )
    count = len(reference.horizons)
    z = np.zeros(len(origins))
    u = np.zeros(len(origins))
    influences = np.zeros((len(origins), count))
    shares: list[float] = []
    for column, (name, scale) in enumerate(
        zip(reference.strongest, reference.normaliser, strict=True)
    ):
        y = reference.y[origins, column]
        base = rule(y, reference.naives[name][origins, column].astype(np.float64), reference.tau)
        theirs = rule(y, answers[:, column], reference.tau)
        share = (scale - fsum((weight * theirs).tolist())) / scale
        shares.append(share)
        d = base - theirs
        z += d / scale
        influences[:, column] = (d - share * base) / scale
        u += influences[:, column]
    return Scored(
        skill=fsum(shares) / count,
        horizons=tuple(shares),
        z=z / count,
        u=u / count,
        grid=laid,
        influences=influences,
    )


def sha_of(reference: Reference) -> str:
    """The reference's sha, struck once per reference object: its canonical bytes are every
    session's outcomes and every member's answers, which a search scores thousands of times."""
    found = _SHAS.get(reference)
    if found is None:
        found = _SHAS[reference] = reference.sha
    return found


def error(u: Array, laid: Layout) -> float:
    """The error of a mean of fold means of a series whose first-order influence is `u`:
    `sqrt(Σ_k s_u² λ_u / n_k) / F`, `λ_u` the worst long-run factor over the grid's lags."""
    spread = variances_of_means(u.tolist(), laid.counts, laid.lags)
    return sqrt(fsum(spread)) / len(laid.counts)


def atoms(run: ForecastRun, reference: Reference, laid: Layout) -> Array | None:
    """`run`'s linearised atoms on `laid` — one channel, `skill + u` at each scored origin, in
    order — or `None` where its scored origins are not the grid's periods."""
    scored = score(run, reference)
    if scored.grid.folds != laid.folds or scored.grid.counts != laid.counts:
        return None
    return np.asarray([scored.skill + scored.u], dtype=np.float64)


@dataclass(frozen=True)
class _Skill:
    """A skill objective: the share of the strongest naive's loss under `loss` a forecaster
    removes (module docstring). Every skill objective is absolute: the naive it is scored
    against is already inside its score, so it attaches to no host."""

    id: str
    loss: str
    mode: str = "absolute"
    statistic: str = STATISTIC

    def fold_values(self, run: ForecastRun, reference: Reference) -> tuple[float, ...]:
        """Each fold's mean of the atom `z`, in window order: their mean is the skill."""
        scored = self._scored(run, reference)
        sums = np.bincount(
            np.asarray(scored.grid.folds), weights=scored.z, minlength=len(scored.grid.counts)
        )
        return tuple(float(value) for value in sums / np.asarray(scored.grid.counts))

    def compute(self, run: ForecastRun, reference: Reference) -> tuple[float, float]:
        """The skill and its error, read off the influence `u` at the ladder of lags."""
        scored = self._scored(run, reference)
        return scored.skill, error(scored.u, scored.grid)

    def difference(
        self, run: ForecastRun, other: ForecastRun, reference: Reference
    ) -> tuple[float, float]:
        """`run`'s skill less `other`'s and the error of that difference, paired origin by
        origin: read off `u_run − u_other` over the same ladder of lags."""
        mine, theirs = self._scored(run, reference), self._scored(other, reference)
        moved = fsum(a - b for a, b in zip(mine.horizons, theirs.horizons, strict=True))
        return moved / len(mine.horizons), error(mine.u - theirs.u, mine.grid)

    def _scored(self, run: ForecastRun, reference: Reference) -> Scored:
        if reference.loss != self.loss:
            raise ValidationError(
                f"{self.id}: scores the {self.loss} loss, and the reference scores "
                f"{reference.loss}; a reference is built for the objective it scores"
            )
        return score(run, reference)


skill_squared: Final = _Skill("skill_squared", "squared")
skill_qlike: Final = _Skill("skill_qlike", "qlike")
skill_poisson: Final = _Skill("skill_poisson", "poisson")
skill_pinball: Final = _Skill("skill_pinball", "pinball")
skill_brier: Final = _Skill("skill_brier", "brier")
skill_log: Final = _Skill("skill_log", "log")

REGISTRY: Final[Mapping[str, ForecastObjective]] = MappingProxyType(
    {
        found.id: found
        for found in (
            skill_squared,
            skill_qlike,
            skill_poisson,
            skill_pinball,
            skill_brier,
            skill_log,
        )
    }
)
"""Every skill objective, by id: what a forecast hypothesis is scored on."""
