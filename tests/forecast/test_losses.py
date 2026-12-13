"""The forecast losses: their form, their domains, and their consistency over sampled laws.

Every expectation here is computed with the package's own losses over a law built as a mixture
of uniform pieces and atoms: each piece is integrated by Gauss–Legendre quadrature, split where
the loss has a kink, so that the part of an expected loss that moves with the forecast is
integrated exactly — a polynomial or `y·c` term on every piece — and two forecasts are compared
to rounding. A continuous law carries one piece over its whole range, so its quantile is unique.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import get_args

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.forecast.losses import FUNCTIONALS, LOSSES, SUPPORTS, admitted, identification
from kanso.schemas.forecast import FunctionalKind, Support

NODES, WEIGHTS = np.polynomial.legendre.leggauss(64)
LEVELS = st.floats(min_value=0.02, max_value=0.98)


@dataclass(frozen=True)
class Law:
    """A mixture of uniform pieces `(weight, low, high)` and atoms `(weight, value)`."""

    pieces: tuple[tuple[float, float, float], ...]
    atoms: tuple[tuple[float, float], ...] = ()

    def expect(self, fn: Callable[[np.ndarray], np.ndarray], kinks: Sequence[float] = ()) -> float:
        total = 0.0
        for weight, low, high in self.pieces:
            cuts = sorted({low, high, *(kink for kink in kinks if low < kink < high)})
            for start, end in zip(cuts, cuts[1:], strict=False):
                half = (end - start) / 2
                points = half * NODES + (start + end) / 2
                total += weight / (high - low) * half * float(np.dot(WEIGHTS, fn(points)))
        for weight, value in self.atoms:
            total += weight * float(fn(np.array([value]))[0])
        return total

    @property
    def mean(self) -> float:
        return sum(w * (a + b) / 2 for w, a, b in self.pieces) + sum(w * x for w, x in self.atoms)

    @property
    def span(self) -> tuple[float, float]:
        ends = [a for _, a, _ in self.pieces] + [b for _, _, b in self.pieces]
        ends += [x for _, x in self.atoms]
        return min(ends), max(ends)

    def cdf(self, x: float) -> float:
        smooth = sum(w * min(max((x - a) / (b - a), 0.0), 1.0) for w, a, b in self.pieces)
        return smooth + sum(w for w, value in self.atoms if value <= x)

    def quantile(self, tau: float) -> float:
        """The smallest `x` with `F(x) ≥ τ`: exact on atoms alone, bisected otherwise."""
        if not self.pieces:
            ordered = sorted(self.atoms, key=lambda atom: atom[1])
            reached = 0.0
            for weight, value in ordered:
                reached += weight
                if reached >= tau:
                    return value
            return ordered[-1][1]
        low, high = self.span
        for _ in range(200):
            middle = (low + high) / 2
            low, high = (low, middle) if self.cdf(middle) >= tau else (middle, high)
        return high


@st.composite
def laws(draw: st.DrawFn, low: float, high: float, zero_atom: bool = False) -> Law:
    """A continuous law on a range inside `[low, high]`, one piece covering all of it, and up to
    three pieces inside; with `zero_atom`, an atom at zero beside them."""
    start = draw(st.floats(min_value=low, max_value=high - 1.0))
    end = start + draw(st.floats(min_value=0.5, max_value=high - start))
    weights = [draw(st.floats(min_value=0.1, max_value=1.0))]
    pieces = [(start, end)]
    for _ in range(draw(st.integers(0, 3))):
        first = draw(st.floats(min_value=0.0, max_value=0.9))
        last = draw(st.floats(min_value=first + 0.05, max_value=1.0))
        pieces.append((start + first * (end - start), start + last * (end - start)))
        weights.append(draw(st.floats(min_value=0.0, max_value=1.0)))
    atoms = [(draw(st.floats(min_value=0.05, max_value=0.5)), 0.0)] if zero_atom else []
    total = sum(weights) + sum(w for w, _ in atoms)
    return Law(
        tuple((w / total, a, b) for w, (a, b) in zip(weights, pieces, strict=True)),
        tuple((w / total, x) for w, x in atoms),
    )


@st.composite
def discrete_laws(draw: st.DrawFn, low: int = -50, high: int = 50) -> Law:
    """Atoms alone, at up to six of the tenths from `low / 10` to `high / 10`."""
    values = draw(st.lists(st.integers(low, high), min_size=1, max_size=6, unique=True))
    weights = draw(
        st.lists(st.floats(min_value=0.05, max_value=1.0), min_size=len(values), max_size=6)
    )[: len(values)]
    total = sum(weights)
    return Law((), tuple((w / total, v / 10) for w, v in zip(weights, values, strict=True)))


def expected(law: Law, loss: str, forecast: float, tau: float | None = None) -> float:
    rule = LOSSES[loss]
    return law.expect(lambda y: rule(y, np.full_like(y, forecast), tau), kinks=(forecast,))


def assert_strict_minimum(
    law: Law, loss: str, best: float, scale: float, tau: float | None = None
) -> None:
    """`best` beats every nearby forecast inside the domain, and no forecast on a grid beats it."""
    rule = LOSSES[loss]
    at = expected(law, loss, best, tau)
    for step in (1e-3, 1e-2, 1e-1):
        for other in (best - step * scale, best + step * scale):
            if rule.inside(other):
                assert expected(law, loss, other, tau) > at, (loss, best, other)
    low, high = law.span
    grid = np.linspace(low - scale, high + scale, 41)
    assert all(at <= expected(law, loss, f, tau) + 1e-12 * abs(at) for f in grid if rule.inside(f))


@given(laws(-5.0, 5.0))
def test_squared_is_strictly_consistent_for_the_mean_of_a_real_law(law: Law) -> None:
    assert_strict_minimum(law, "squared", law.mean, law.span[1] - law.span[0])


@given(laws(0.05, 8.0), st.sampled_from(["squared", "qlike", "poisson"]))
def test_every_mean_loss_is_strictly_consistent_for_a_positive_law(law: Law, loss: str) -> None:
    assert_strict_minimum(law, loss, law.mean, law.mean)


@given(laws(0.0, 8.0, zero_atom=True), st.sampled_from(["squared", "poisson"]))
def test_a_mean_loss_admitting_zero_is_strictly_consistent_beside_an_atom_at_zero(
    law: Law, loss: str
) -> None:
    assert_strict_minimum(law, loss, law.mean, law.mean)


@given(discrete_laws(1, 80), st.sampled_from(["squared", "qlike", "poisson"]))
def test_every_mean_loss_is_strictly_consistent_for_the_mean_of_a_discrete_positive_law(
    law: Law, loss: str
) -> None:
    assert_strict_minimum(law, loss, law.mean, law.mean)


@given(
    discrete_laws(0, 80).filter(lambda law: law.mean > 0), st.sampled_from(["squared", "poisson"])
)
def test_a_mean_loss_admitting_zero_is_strictly_consistent_for_a_discrete_law_with_zeros(
    law: Law, loss: str
) -> None:
    assert_strict_minimum(law, loss, law.mean, law.mean)


@given(discrete_laws())
def test_squared_is_strictly_consistent_for_the_mean_of_a_discrete_real_law(law: Law) -> None:
    assert_strict_minimum(law, "squared", law.mean, max(law.span[1] - law.span[0], 1.0))


@given(laws(-5.0, 5.0), LEVELS)
def test_pinball_is_strictly_consistent_for_the_quantile_of_a_continuous_law(
    law: Law, tau: float
) -> None:
    assert_strict_minimum(law, "pinball", law.quantile(tau), law.span[1] - law.span[0], tau)


@given(discrete_laws(), LEVELS)
def test_pinball_is_minimised_at_a_quantile_of_a_discrete_law(law: Law, tau: float) -> None:
    best = expected(law, "pinball", law.quantile(tau), tau)
    low, high = law.span
    values = [x for _, x in law.atoms]
    candidates = [*np.linspace(low - 1, high + 1, 61), *values, *(v + 1e-3 for v in values)]
    assert all(best <= expected(law, "pinball", f, tau) + 1e-12 for f in candidates)


def test_pinball_s_minimiser_on_a_law_with_atoms_may_be_an_interval() -> None:
    """With `F(0) = τ` exactly, every forecast in [0, 1] is a quantile, and each scores the same."""
    tau = 0.25
    law = Law((), ((tau, 0.0), (1 - tau, 1.0)))
    inside = [expected(law, "pinball", f, tau) for f in (0.0, 0.3, 0.7, 1.0)]
    assert inside == pytest.approx([tau * (1 - tau)] * 4, rel=1e-12)
    assert expected(law, "pinball", -0.5, tau) > inside[0] < expected(law, "pinball", 1.5, tau)


@given(st.floats(min_value=0.01, max_value=0.99), st.sampled_from(["brier", "log"]))
def test_every_probability_loss_is_strictly_consistent_for_a_binary_event(
    p: float, loss: str
) -> None:
    law = Law((), ((1 - p, 0.0), (p, 1.0)))
    assert_strict_minimum(law, loss, p, min(p, 1 - p))


def test_qlike_is_minimised_at_the_mean_and_not_at_a_quantile_so_no_quantile_admits_it() -> None:
    law = Law(((1.0, 0.5, 4.0),))
    tau = 0.05
    assert expected(law, "qlike", law.mean) < expected(law, "qlike", law.quantile(tau))
    assert "qlike" not in admitted("quantile", "positive")


def test_the_admitted_losses_are_exactly_the_consistent_pairs() -> None:
    table = {
        ("mean", "real"): ("squared",),
        ("mean", "positive"): ("squared", "qlike", "poisson"),
        ("mean", "nonnegative"): ("squared", "poisson"),
        ("quantile", "real"): ("pinball",),
        ("quantile", "positive"): ("pinball",),
        ("quantile", "nonnegative"): ("pinball",),
        ("probability", "binary"): ("brier", "log"),
    }
    functionals: tuple[FunctionalKind, ...] = FUNCTIONALS
    supports: tuple[Support, ...] = SUPPORTS
    for functional in functionals:
        for support in supports:
            assert admitted(functional, support) == table.get((functional, support), ())


def test_the_supports_and_functionals_are_the_schema_s() -> None:
    assert get_args(Support) == SUPPORTS
    assert get_args(FunctionalKind) == FUNCTIONALS
    assert list(LOSSES) == ["squared", "qlike", "poisson", "pinball", "brier", "log"]


@st.composite
def scored_pairs(draw: st.DrawFn) -> tuple[str, float, float, float | None]:
    loss = draw(st.sampled_from(list(LOSSES)))
    rule = LOSSES[loss]
    if rule.functional == "probability":
        return loss, float(draw(st.integers(0, 1))), draw(st.floats(0.001, 0.999)), None
    positive = st.floats(min_value=1e-6, max_value=1e6)
    real = st.floats(min_value=-1e6, max_value=1e6)
    y = draw(
        positive if loss == "qlike" else st.just(0.0) | positive if loss == "poisson" else real
    )
    f = draw(positive if loss in ("qlike", "poisson") else real)
    return loss, y, f, draw(LEVELS) if rule.functional == "quantile" else None


@given(scored_pairs())
def test_every_loss_is_at_or_above_zero_and_zero_at_its_outcome(
    pair: tuple[str, float, float, float | None],
) -> None:
    loss, y, f, tau = pair
    rule = LOSSES[loss]
    assert rule.scores(y) and rule.inside(f)
    assert rule(y, f, tau) >= 0
    assert rule(y, y, tau) == 0


@pytest.mark.parametrize(
    ("loss", "y", "f", "tau", "value"),
    [
        ("squared", 3.0, 1.0, None, 4.0),
        ("qlike", 2.0, 1.0, None, 2.0 - math.log(2.0) - 1.0),
        ("qlike", 1.0, 4.0, None, 0.25 + math.log(4.0) - 1.0),
        ("poisson", 2.0, 1.0, None, 2.0 * math.log(2.0) - 2.0 + 1.0),
        ("poisson", 0.0, 1.5, None, 1.5),
        ("pinball", 1.0, 2.0, 0.1, 0.9),
        ("pinball", 2.0, 1.0, 0.1, 0.1),
        ("brier", 1.0, 0.3, None, 0.49),
        ("log", 1.0, 0.3, None, -math.log(0.3)),
        ("log", 0.0, 0.3, None, -math.log(0.7)),
        ("log", 1.0, 1.0, None, 0.0),
        ("log", 0.0, 1.0, None, math.inf),
    ],
)
def test_each_loss_scores_a_hand_computed_case(
    loss: str, y: float, f: float, tau: float | None, value: float
) -> None:
    assert float(LOSSES[loss](y, f, tau)) == pytest.approx(value, rel=1e-12)


def test_qlike_and_poisson_score_a_forecast_beside_its_outcome_without_cancelling() -> None:
    """`r − ln r − 1` taken as written loses every digit at `r = 1 + 1e-8`; log1p keeps them."""
    excess = 1e-8
    assert float(LOSSES["qlike"](1.0 + excess, 1.0)) == pytest.approx(excess**2 / 2, rel=1e-6)
    assert float(LOSSES["poisson"](1.0 + excess, 1.0)) == pytest.approx(excess**2 / 2, rel=1e-6)


@pytest.mark.parametrize(
    ("loss", "inside", "outside"),
    [
        ("squared", [-1e9, 0.0, 3.0], [math.nan, math.inf]),
        ("qlike", [1e-12, 2.0], [0.0, -1.0, math.inf]),
        ("poisson", [1e-12, 2.0], [0.0, -1.0, math.nan]),
        ("pinball", [-5.0, 5.0], [-math.inf]),
        ("brier", [0.0, 0.5, 1.0], [-0.01, 1.01]),
        ("log", [0.01, 0.99], [0.0, 1.0]),
    ],
)
def test_each_loss_accepts_exactly_its_domain(
    loss: str, inside: list[float], outside: list[float]
) -> None:
    rule = LOSSES[loss]
    assert rule.inside(inside).all() and not rule.inside(outside).any()


@pytest.mark.parametrize(
    ("loss", "scored", "unscored"),
    [
        ("squared", [-1.0, 0.0, 2.0], [math.inf]),
        ("qlike", [1e-9, 3.0], [0.0, -1.0]),
        ("poisson", [0.0, 3.0], [-1e-9]),
        ("pinball", [-3.0, 0.0], [math.nan]),
        ("brier", [0.0, 1.0], [0.5, 2.0]),
        ("log", [0.0, 1.0], [0.25]),
    ],
)
def test_each_loss_scores_exactly_the_outcomes_it_admits(
    loss: str, scored: list[float], unscored: list[float]
) -> None:
    rule = LOSSES[loss]
    assert rule.scores(scored).all() and not rule.scores(unscored).any()
    assert rule.domain and rule.outcomes


def test_a_quantile_level_is_read_by_pinball_alone() -> None:
    with pytest.raises(ValueError, match="needs a quantile level inside"):
        LOSSES["pinball"](1.0, 1.0)
    with pytest.raises(ValueError, match="needs a quantile level inside"):
        LOSSES["pinball"](1.0, 1.0, 1.0)
    with pytest.raises(ValueError, match="reads no quantile level"):
        LOSSES["squared"](1.0, 1.0, 0.5)


@given(laws(0.05, 8.0), LEVELS)
def test_each_identification_function_has_mean_zero_at_its_functional(law: Law, tau: float) -> None:
    """`V` averages to zero under the law at the functional, as calibration reads it."""

    def mean_of(
        functional: FunctionalKind, support: Support, f: float, level: float | None
    ) -> float:
        return law.expect(
            lambda y: identification(functional, support, y, np.full_like(y, f), level),
            kinks=(f,),
        )

    assert mean_of("mean", "real", law.mean, None) == pytest.approx(0.0, abs=1e-9)
    assert mean_of("mean", "positive", law.mean, None) == pytest.approx(0.0, abs=1e-9)
    assert mean_of("quantile", "real", law.quantile(tau), tau) == pytest.approx(0.0, abs=1e-9)
    event = Law((), ((1 - tau, 0.0), (tau, 1.0)))
    zero = event.expect(lambda y: identification("probability", "binary", y, np.full_like(y, tau)))
    assert zero == pytest.approx(0.0, abs=1e-12)


def test_identification_functions_read_as_the_table_says() -> None:
    assert identification("mean", "real", [3.0], [1.0]).tolist() == [2.0]
    assert identification("mean", "nonnegative", [3.0], [2.0]).tolist() == [0.5]
    assert identification("quantile", "real", [1.0, 3.0], [2.0, 2.0], 0.1).tolist() == [0.9, -0.1]
    assert identification("probability", "binary", [1.0], [0.25]).tolist() == [0.75]
    with pytest.raises(ValueError, match="needs a level inside"):
        identification("quantile", "positive", [1.0], [1.0])
