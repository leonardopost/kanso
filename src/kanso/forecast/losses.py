"""The forecast losses: six scoring rules, what each is consistent for, the outcomes it scores
and the forecasts it accepts.

A forecast `f` of an outcome `y` is scored by a loss `L(y, f)`, lower being better. A loss is
*consistent* for a functional of the outcome's law — its mean, a τ-quantile, the probability of
an event — when the forecast that reports that functional minimises the expected loss under the
law, and *strictly* consistent when no other forecast does. Only a consistent loss ranks an
honest forecaster above one that reports something else, so these pairs are the only ones
admitted:

| id | `L(y, f)` | consistent for | admits support | forecast domain |
|---|---|---|---|---|
| `squared` | `(y − f)²` | mean | real, positive, nonnegative | any real |
| `qlike` | `y/f − ln(y/f) − 1` | mean | positive | `f > 0` |
| `poisson` | `y ln(y/f) − y + f`, with `0 ln 0 = 0` | mean | positive, nonnegative | `f > 0` |
| `pinball` | `(τ − 1{y < f})(y − f)` | τ-quantile | real, positive, nonnegative | any real |
| `brier` | `(y − p)²` | probability | binary | `0 ≤ p ≤ 1` |
| `log` | `−y ln p − (1 − y) ln(1 − p)` | probability | binary | `0 < p < 1` |

**The form is fixed.** Every loss is at or above zero, and `L(y, y) = 0` for the mean and
probability losses (for `log` as the limit `p → y`, which it takes exactly at `p` = 0 or 1 since
`0 ln 0` is read as zero). A skill — the share of a baseline's loss a forecaster removes — moves
with any constant a loss carries, so the form is the package's and nobody chooses it. QLIKE and
Poisson are evaluated through `log1p` so that a forecast near its outcome is not scored by a
difference of nearly equal numbers, and a loss that rounding would put a hair below zero is read
as zero.

**Strictness.** The three mean losses are Bregman divergences, strictly consistent for the mean
of any law that has one, discrete or continuous; `brier` and `log` are strictly consistent for
the probability of a binary event. `pinball` is strictly consistent for the τ-quantile wherever
that quantile is unique — a law continuous with mass on both sides of it — and consistent, with a
minimiser that may be an interval, where it is not: a law with atoms, such as a squared gap that
is exactly zero on many sessions, or a discrete signal. `tests/forecast/test_losses.py` holds
each statement over sampled laws, computing every expected loss with the losses defined here.

**Supports.** A target's support is where its outcomes live. QLIKE reads `ln y`, so it admits
only a positive support, and an observed zero is refused where a window is read
(`kanso.forecast.targets.check_outcomes`); Poisson reads `0 ln 0 = 0` and admits a zero; a
probability is of a binary outcome alone. `admitted` is the table's two middle columns: the
losses a functional and a support admit, in this order.

**Identification functions.** Each functional has a function `V(y, f)` whose expectation is
zero under a forecast that reports it: `y − f` for a mean on a real support, `y/f − 1` for a
mean on a positive or nonnegative one (read where `f > 0`; the log of a calibrated mean forecast
is biased low by Jensen's inequality, so a log-scale test would refuse every calibrated
forecaster as the sample grows), `1{y < f} − τ` for a τ-quantile and `y − p` for a probability.

Numpy and the standard library only: the forecaster's child may import this module.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

import numpy as np
from numpy.typing import ArrayLike, NDArray

if TYPE_CHECKING:
    from kanso.schemas.forecast import FunctionalKind, Support

Array = NDArray[np.float64]

SUPPORTS: Final = ("real", "positive", "nonnegative", "binary")
"""Every support a target can have, as `kanso.schemas.forecast.Support` spells them."""

FUNCTIONALS: Final = ("mean", "quantile", "probability")
"""Every functional a forecast can report, as `kanso.schemas.forecast.FunctionalKind` spells
them."""


@dataclass(frozen=True)
class Loss:
    """One scoring rule: its arithmetic, what it is consistent for, and where it is defined.

    `domain` and `outcomes` say in words which forecasts it accepts and which outcomes it can
    score, as a refusal states them; `inside` and `scores` are the same statements as masks.
    """

    id: str
    functional: FunctionalKind
    supports: tuple[Support, ...]
    domain: str
    outcomes: str
    value: Callable[[Array, Array, float], Array]
    accepts: Callable[[Array], NDArray[np.bool_]]
    scorable: Callable[[Array], NDArray[np.bool_]]

    def __call__(self, y: ArrayLike, f: ArrayLike, tau: float | None = None) -> Array:
        """`L(y, f)` element by element; `tau` is the quantile level, which only pinball reads."""
        if self.functional == "quantile":
            if tau is None or not 0 < tau < 1:
                raise ValueError(f"{self.id}: needs a quantile level inside (0, 1), not {tau}")
        elif tau is not None:
            raise ValueError(f"{self.id}: reads no quantile level")
        with np.errstate(divide="ignore", invalid="ignore", over="ignore"):
            return self.value(_floats(y), _floats(f), 0.0 if tau is None else tau)

    def inside(self, f: ArrayLike) -> NDArray[np.bool_]:
        """Which forecasts are finite and inside the loss's domain."""
        return self.accepts(_floats(f))

    def scores(self, y: ArrayLike) -> NDArray[np.bool_]:
        """Which outcomes the loss can score."""
        return self.scorable(_floats(y))


def _floats(values: ArrayLike) -> Array:
    return np.asarray(values, dtype=np.float64)


def _xlogy(x: Array, y: Array) -> Array:
    """`x ln y`, with `0 ln y` read as zero whatever `y` is."""
    return np.where(x == 0, 0.0, x * np.log(np.where(x == 0, 1.0, y)))


def _squared(y: Array, f: Array, tau: float) -> Array:
    return (y - f) ** 2


def _qlike(y: Array, f: Array, tau: float) -> Array:
    excess = (y - f) / f
    return np.maximum(excess - np.log1p(excess), 0.0)


def _poisson(y: Array, f: Array, tau: float) -> Array:
    zero = y == 0
    excess = np.where(zero, 0.0, (y - f) / f)
    return np.maximum(np.where(zero, 0.0, y * np.log1p(excess)) - (y - f), 0.0)


def _pinball(y: Array, f: Array, tau: float) -> Array:
    return (tau - (y < f)) * (y - f)


def _brier(y: Array, p: Array, tau: float) -> Array:
    return (y - p) ** 2


def _log(y: Array, p: Array, tau: float) -> Array:
    return -(_xlogy(y, p) + _xlogy(1.0 - y, 1.0 - p))


def _real(values: Array) -> NDArray[np.bool_]:
    return np.isfinite(values)


def _above_zero(values: Array) -> NDArray[np.bool_]:
    return np.isfinite(values) & (values > 0)


def _at_or_above_zero(values: Array) -> NDArray[np.bool_]:
    return np.isfinite(values) & (values >= 0)


def _unit(values: Array) -> NDArray[np.bool_]:
    return np.isfinite(values) & (values >= 0) & (values <= 1)


def _open_unit(values: Array) -> NDArray[np.bool_]:
    return np.isfinite(values) & (values > 0) & (values < 1)


def _binary(values: Array) -> NDArray[np.bool_]:
    return np.equal(values, 0.0) | np.equal(values, 1.0)


LOSSES: Final[dict[str, Loss]] = {
    loss.id: loss
    for loss in (
        Loss(
            "squared",
            "mean",
            ("real", "positive", "nonnegative"),
            "any real number",
            "any real number",
            _squared,
            _real,
            _real,
        ),
        Loss("qlike", "mean", ("positive",), "f > 0", "y > 0", _qlike, _above_zero, _above_zero),
        Loss(
            "poisson",
            "mean",
            ("positive", "nonnegative"),
            "f > 0",
            "y >= 0",
            _poisson,
            _above_zero,
            _at_or_above_zero,
        ),
        Loss(
            "pinball",
            "quantile",
            ("real", "positive", "nonnegative"),
            "any real number",
            "any real number",
            _pinball,
            _real,
            _real,
        ),
        Loss(
            "brier",
            "probability",
            ("binary",),
            "0 <= p <= 1",
            "y in {0, 1}",
            _brier,
            _unit,
            _binary,
        ),
        Loss(
            "log", "probability", ("binary",), "0 < p < 1", "y in {0, 1}", _log, _open_unit, _binary
        ),
    )
}
"""Every loss, by id, in the order the catalogue lists them."""


def admitted(functional: FunctionalKind, support: Support) -> tuple[str, ...]:
    """The losses consistent for `functional` that admit a target of `support`, in order."""
    return tuple(
        loss.id
        for loss in LOSSES.values()
        if loss.functional == functional and support in loss.supports
    )


def identification(
    functional: FunctionalKind,
    support: Support,
    y: ArrayLike,
    f: ArrayLike,
    tau: float | None = None,
) -> Array:
    """`V(y, f)`, whose expectation is zero under a forecast that reports `functional`."""
    outcome, forecast = _floats(y), _floats(f)
    if functional == "quantile":
        if tau is None or not 0 < tau < 1:
            raise ValueError(f"a quantile's identification needs a level inside (0, 1), not {tau}")
        return (outcome < forecast).astype(np.float64) - tau
    if functional == "mean" and support != "real":
        with np.errstate(divide="ignore", invalid="ignore"):
            return outcome / forecast - 1.0
    return outcome - forecast
