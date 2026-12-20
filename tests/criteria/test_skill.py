"""The skill objectives: a forecast's share of its strongest naive's loss removed, and its error.

The arithmetic is checked against sums written out here from the reference's own pieces — the
weights, the outcomes, the strongest member and its loss — and its statistical claims against
searches of forecasters drawn to a design (`tests.criteria.forecasts`), seeded, so each count
the docstrings state reproduces.
"""

from __future__ import annotations

from dataclasses import replace
from math import fsum, sqrt
from typing import Final

import numpy as np
import pytest

from kanso.criteria import skill
from kanso.criteria.objectives import REGISTRY as TRADING
from kanso.criteria.objectives import applies_to, difference
from kanso.criteria.quantities import variances_of_means
from kanso.criteria.reality import PLUGINS, measure
from kanso.criteria.run import CardRun
from kanso.errors import ValidationError
from kanso.forecast.losses import LOSSES
from kanso.forecast.reference import Reference
from kanso.schemas import Applies
from tests.criteria.builders import build_run, make_hyp
from tests.criteria.forecasts import a_panel, a_reference, a_run, make_forecast_hyp

ONE_SIDED: float = 1.6448536269514722
"""The normal's 95% quantile: a card's one-sided test of a skill above nought at 0.05."""

CARD_TEST_PASSES: Final = {0.5: (37, 51), 0.8: (38, 52), 0.9: (41, 51)}
"""By the persistence of every forecaster's errors, how many of 600 readings of a forecaster no
better than its naive passed a card's one-sided test at 0.05, read at the ladder of lags and at
the customary lag (`test_the_card_test_s_size_where_the_errors_persist`); measured 2026-12-13,
and stated in docs/constructs.md."""

ERROR_SHARES: Final = {"qlike": (0.93, 0.92), "squared": (0.84, 0.89)}
"""By loss, the delta-method error's share of the skill's spread across 300 draws, for a
forecaster removing part of the naive's loss and one adding to it, to two places
(`test_the_error_is_the_spread_of_the_skill_across_draws`); measured 2026-12-13, and stated in
docs/constructs.md."""


def a_library(loss: str, origins: int = 120, seed: int = 0) -> tuple[Reference, np.ndarray]:
    """A reference of four library members scored by `loss` on folds one of which lost
    three-fifths of its origins, and one trial's answers: outcomes and answers of the loss's
    own functional and support, drawn independently."""
    rng = np.random.default_rng(seed)
    shape = (origins, 3)
    tau = 0.1 if loss == "pinball" else None
    functional = LOSSES[loss].functional
    if functional == "probability":
        y = (rng.random(shape) < 0.3).astype(np.float64)
        members = [rng.uniform(0.05, 0.95, shape) for _ in range(4)]
        trial = rng.uniform(0.05, 0.95, shape)
    elif functional == "quantile":
        y = rng.standard_normal(shape)
        members = [rng.normal(-1.3, 0.3, shape) for _ in range(4)]
        trial = rng.normal(-1.3, 0.3, shape)
    else:
        y = np.exp(rng.standard_normal(shape))
        if loss == "poisson":
            y[rng.random(shape) < 0.2] = 0.0
        members = [np.exp(rng.normal(0.4, 0.4, shape)) for _ in range(4)]
        trial = np.exp(rng.normal(0.4, 0.4, shape))
    library = {f"m{index}": values for index, values in enumerate(members)}
    return a_reference(y, library, loss=loss, tau=tau, short=0.6), trial


OBJECTIVES = {found.loss: found for found in skill.REGISTRY.values()}


def test_the_registry_holds_one_absolute_skill_objective_per_loss() -> None:
    """Six objectives, one per loss, each absolute — the naive it is scored against is inside
    its score — and each read as the `skill` statistic."""
    assert sorted(skill.REGISTRY) == [
        "skill_brier",
        "skill_log",
        "skill_pinball",
        "skill_poisson",
        "skill_qlike",
        "skill_squared",
    ]
    assert set(OBJECTIVES) == set(LOSSES)
    for name, found in skill.REGISTRY.items():
        assert name == f"skill_{found.loss}"
        assert (found.mode, found.statistic) == ("absolute", "skill")
    assert not set(skill.REGISTRY) & set(TRADING)


def test_the_ladder_reads_three_lags_each_at_most_a_quarter_of_the_origins() -> None:
    """10, 15 and 58 over 3,265 origins at a deepest horizon of five, 10, 9 and 14 over 189,
    10, 9 and 18 over 300, 20, 14 and 16 over 250 at ten; and over eight origins, two each."""
    assert skill.ladder(3265, 5) == (10, 15, 58)
    assert skill.ladder(189, 5) == (10, 9, 14)
    assert skill.ladder(300, 5) == (10, 9, 18)
    assert skill.ladder(250, 10) == (20, 14, 16)
    assert skill.ladder(8, 5) == (2, 2, 2)


def test_a_grid_lays_out_the_scored_origins_at_their_ladder() -> None:
    """A run's grid is its scored origins in the reference's folds, read at the ladder of its
    count and deepest horizon; folds that leave a span empty lay out nothing."""
    reference, trial = a_library("qlike", origins=300)
    run = a_run(reference, trial)
    laid = skill.grid(run, 4)
    assert laid is not None
    assert laid.counts == (89, 36, 89, 86) and laid.lags == skill.ladder(300, 3)
    assert skill.grid(run, 600) is None


@pytest.mark.parametrize("loss", sorted(LOSSES))
def test_skill_is_the_mean_of_the_horizons_shares_on_unequal_folds(loss: str) -> None:
    """On folds of 36, 14, 36 and 34 origins, each horizon's share is one less the trial's
    weighted loss over the strongest naive's, the skill their mean, and the folds' means of the
    atom average to it."""
    reference, trial = a_library(loss)
    run = a_run(reference, trial)
    scored = skill.score(run, reference)
    assert scored.grid.counts == (36, 14, 36, 34)
    rule = LOSSES[loss]
    kept = reference.scored
    weights = reference.weights[kept]
    for column, share in enumerate(scored.horizons):
        theirs = rule(reference.y[kept, column], trial[:, column].astype(np.float32), reference.tau)
        assert share == pytest.approx(1 - weights @ theirs / reference.normaliser[column])
    value, _ = OBJECTIVES[loss].compute(run, reference)
    assert value == fsum(scored.horizons) / 3
    folds = OBJECTIVES[loss].fold_values(run, reference)
    assert len(folds) == 4
    assert fsum(folds) / 4 == pytest.approx(value, rel=1e-12, abs=1e-15)
    assert weights @ scored.z == pytest.approx(value, rel=1e-12, abs=1e-15)


@pytest.mark.parametrize("loss", sorted(LOSSES))
def test_the_weights_sum_the_influence_to_nought(loss: str) -> None:
    """`Σ w u = 0`: the influence of a ratio of weighted means, under the weights it is a ratio
    of, on any folds."""
    reference, trial = a_library(loss)
    scored = skill.score(a_run(reference, trial), reference)
    assert abs(reference.weights[reference.scored] @ scored.u) < 1e-14


@pytest.mark.parametrize("loss", sorted(LOSSES))
def test_each_horizon_s_influence_is_its_own_and_their_mean_is_the_influence(loss: str) -> None:
    """`u_th = (d_th − S_h · L(y_th, b_th)) / c_h`, written out from the reference's pieces on
    folds one of which lost three-fifths of its origins: the weights sum each horizon's to
    nought, as its share is a ratio of weighted means under them, and their mean over the
    horizons is `u`."""
    reference, trial = a_library(loss)
    scored = skill.score(a_run(reference, trial), reference)
    rule = LOSSES[loss]
    kept = reference.scored
    weights = reference.weights[kept]
    assert scored.influences.shape == (int(kept.sum()), 3)
    for column, share in enumerate(scored.horizons):
        y = reference.y[kept, column]
        strongest = reference.naives[reference.strongest[column]][kept, column]
        base = rule(y, strongest.astype(np.float64), reference.tau)
        theirs = rule(y, trial[:, column].astype(np.float32).astype(np.float64), reference.tau)
        expected = (base - theirs - share * base) / reference.normaliser[column]
        assert scored.influences[:, column] == pytest.approx(expected, rel=1e-12, abs=1e-15)
        assert abs(weights @ scored.influences[:, column]) < 1e-14
    assert scored.u == pytest.approx(scored.influences.sum(axis=1) / 3, rel=1e-12, abs=1e-15)


@pytest.mark.parametrize("loss", sorted(LOSSES))
def test_a_copy_of_any_library_member_scores_at_most_nought(loss: str) -> None:
    """Each member answered back scores at or under nought, to the last bit, on folds one of
    which lost three-fifths of its origins; the strongest member scores nought exactly, at no
    error, at every horizon it is the strongest at."""
    reference, _ = a_library(loss)
    objective = OBJECTIVES[loss]
    for name, values in reference.naives.items():
        copied = a_run(reference, values[reference.scored])
        value, error = objective.compute(copied, reference)
        assert value <= 0.0, name
        shares = skill.score(copied, reference).horizons
        for column, share in enumerate(shares):
            assert share <= 0.0
            assert (share == 0.0) == (reference.strongest[column] == name)
        if set(reference.strongest) == {name}:
            assert (value, error) == (0.0, 0.0)


def test_the_error_is_read_at_the_worst_lag_of_the_ladder() -> None:
    """A forecaster whose errors persist at 0.95 over horizons one to five: its error is the
    largest of the errors read at each of the ladder's lags alone, and above the error read at
    the customary lag or at the ladder's first."""
    rng = np.random.default_rng(3)
    panel = a_panel(rng, 300, phi=0.95, members=2)
    reference = a_reference(panel.y, panel.library, loss="qlike")
    run = a_run(reference, panel.trials[0])
    scored = skill.score(run, reference)
    _, error = skill.skill_qlike.compute(run, reference)
    lags = scored.grid.lags
    alone = [skill.error(scored.u, replace(scored.grid, lags=(lag,))) for lag in lags]
    assert error == max(alone)
    assert error > alone[0]
    assert error > skill.error(scored.u, replace(scored.grid, lags=()))
    expected = sqrt(fsum(variances_of_means(scored.u.tolist(), scored.grid.counts, lags))) / 4
    assert error == expected


def spread_of(
    loss: str, member: float, trial: float, *, draws: int, origins: int, seed: int
) -> tuple[float, float, float]:
    """Over `draws` seeded readings of a forecaster of spread `trial` against one member of
    spread `member`: the mean skill, the mean error read off the influence over the spread of
    the skill across the draws, and the same of an error read off the atom instead."""
    rng = np.random.default_rng(seed)
    values, by_u, by_z = [], [], []
    for _ in range(draws):
        panel = a_panel(rng, origins, vol=0.0, member_spread=member, spreads=(trial,))
        reference = a_reference(panel.y, panel.library, loss=loss, warmup=1)
        scored = skill.score(a_run(reference, panel.trials[0]), reference)
        values.append(scored.skill)
        by_u.append(skill.error(scored.u, scored.grid))
        by_z.append(skill.error(scored.z, scored.grid))
    spread = float(np.std(values, ddof=1))
    return float(np.mean(values)), float(np.mean(by_u)) / spread, float(np.mean(by_z)) / spread


def test_the_error_is_the_spread_of_the_skill_across_draws() -> None:
    """The delta-method error, read off `u`, is about the skill's spread across draws: over 300
    readings of 1,000 origins scored by QLIKE, a forecaster removing about 36% of the naive's
    loss read an error 0.93 of its spread and one adding about 42% read 0.92, where an error
    read off the atom `z`, which ignores that `c_h` is estimated, read 1.40 and 0.87. Under
    squared loss, whose losses on this heavy-tailed target have tails a first-order error does
    not carry, it read 0.84 and 0.89 of the spread: short, and no more is claimed of it."""
    strong, by_u, by_z = spread_of("qlike", 0.6, 0.15, draws=300, origins=1000, seed=8)
    assert strong > 0.3
    assert 0.85 <= by_u <= 1.15 < 1.25 <= by_z
    assert round(by_u, 2) == ERROR_SHARES["qlike"][0]
    weak, by_u, by_z = spread_of("qlike", 0.3, 0.6, draws=300, origins=1000, seed=9)
    assert weak < -0.3
    assert 0.85 <= by_u <= 1.15
    assert round(by_u, 2) == ERROR_SHARES["qlike"][1]
    for (member, trial, seed), share in zip(
        ((0.6, 0.15, 10), (0.3, 0.6, 11)), ERROR_SHARES["squared"], strict=True
    ):
        _, by_u, _ = spread_of("squared", member, trial, draws=300, origins=1000, seed=seed)
        assert 0.75 <= by_u <= 0.95
        assert round(by_u, 2) == share


def test_two_cards_of_one_reference_differ_paired_origin_by_origin() -> None:
    """Two forecasters that share most of their answers differ by their skills' difference,
    at an error read off the difference of their influences — far under the two errors summed
    as independent — and a card differs from itself by nothing, at no error."""
    rng = np.random.default_rng(5)
    panel = a_panel(rng, 300, phi=0.5, members=3)
    reference = a_reference(panel.y, panel.library, loss="qlike", short=0.6)
    first = a_run(reference, panel.trials[0])
    moved = panel.trials[0] * np.exp(0.02 * rng.standard_normal(panel.trials[0].shape))
    second = a_run(reference, moved)
    a, error_a = skill.skill_qlike.compute(first, reference)
    b, error_b = skill.skill_qlike.compute(second, reference)
    delta, error = skill.skill_qlike.difference(first, second, reference)
    assert delta == pytest.approx(a - b, rel=1e-12)
    u = skill.score(first, reference).u - skill.score(second, reference).u
    assert error == skill.error(u, skill.score(first, reference).grid)
    assert error < 0.2 * sqrt(error_a**2 + error_b**2)
    assert skill.skill_qlike.difference(first, first, reference) == (0.0, 0.0)


def test_a_forecast_s_difference_is_its_objective_s_own() -> None:
    """The keep rule's `difference` hands two forecasts to their skill objective with the
    reference both are scored against, and refuses a forecast beside a card's run, a pair with
    no reference, or a pair handed a trading objective."""
    reference, trial = a_library("qlike")
    first, second = a_run(reference, trial), a_run(reference, reference.naives["m0"][3:])
    objective = skill.skill_qlike
    assert difference(objective, first, second, 4, reference) == objective.difference(
        first, second, reference
    )
    card = build_run((1.0, 2.0))
    for run, other in ((first, card), (card, first)):
        with pytest.raises(ValidationError, match="forecast's answers and a card's run"):
            difference(objective, run, other, 4, reference)
    with pytest.raises(ValidationError, match="against the reference both are scored"):
        difference(objective, first, second, 4)
    with pytest.raises(ValidationError, match="skill objective's arithmetic"):
        difference(TRADING["wf_contribution_bps"], first, second, 4, reference)
    assert isinstance(card, CardRun)


def test_a_run_is_scored_only_against_the_reference_it_answered() -> None:
    """A run answered against another reference, one whose shape is not its reference's, one
    whose scored origins leave a fold empty, one that answered outside the loss's domain at a
    scored origin, and an objective handed another loss's reference are refused, each saying
    which; an answer outside the domain at a warmup origin is never read."""
    reference, trial = a_library("qlike")
    run = a_run(reference, trial)
    other, _ = a_library("qlike", seed=1)
    with pytest.raises(ValidationError, match="answered against the reference .* not"):
        skill.score(run, other)
    shifted = replace(run, window=(reference.window[0], reference.window[1].replace(year=2025)))
    with pytest.raises(ValidationError, match="are not those of the reference"):
        skill.score(shifted, reference)
    spread = replace(reference, folds=400)
    with pytest.raises(ValidationError, match="leave one of the reference's 400 folds empty"):
        skill.score(replace(run, reference_sha=spread.sha), spread)
    negative = trial.copy()
    negative[7, 2] = -1.0
    with pytest.raises(ValidationError, match=r"answered -1.0 at 2024-01-08 for 3 session\(s\)"):
        skill.score(a_run(reference, negative), reference)
    assert np.isnan(run.forecasts[0]).all()
    with pytest.raises(ValidationError, match="skill_squared: scores the squared loss"):
        skill.skill_squared.compute(run, reference)


def test_a_reference_s_sha_is_struck_once() -> None:
    """The sha a run is checked against is the reference's own, struck once per object."""
    reference, _ = a_library("brier")
    assert skill.sha_of(reference) == reference.sha
    assert skill._SHAS[reference] == reference.sha
    assert skill.sha_of(reference) is skill.sha_of(reference)


def test_the_atoms_are_the_skill_plus_the_influence_on_the_grid() -> None:
    """A run's atoms are one channel, `skill + u` at each scored origin; the skill statistic on
    the identity resample reads them as the skill and its error, a resample is recentred at
    their window's mean, and a grid of other origins holds no atoms of the run."""
    reference, trial = a_library("qlike", origins=200)
    run = a_run(reference, trial)
    laid = skill.grid(run, 4)
    assert laid is not None
    found = skill.atoms(run, reference, laid)
    assert found is not None and found.shape == (1, 200)
    value, error = skill.skill_qlike.compute(run, reference)
    estimate, read = measure("skill", found[None], None, laid)
    assert float(estimate[0]) == pytest.approx(value, rel=1e-12)
    assert float(read[0]) == pytest.approx(error, rel=1e-12)
    plugin = float(PLUGINS["skill"](found[None], None, laid)[0])
    assert plugin == pytest.approx(float(found[0].mean()), rel=1e-12), "the window's mean"
    shorter, _ = a_library("qlike", origins=150)
    elsewhere = skill.grid(a_run(shorter, trial[:150]), 4)
    assert elsewhere is not None
    assert skill.atoms(run, reference, elsewhere) is None


def card_test(phi: float, *, draws: int, origins: int, seed: int) -> tuple[int, int]:
    """How many of `draws` seeded readings of a forecaster exchangeable with its one naive —
    no better in expectation, scored by QLIKE at horizons one to five, every forecaster's
    errors persisting at `phi` — a card's one-sided test of a skill above nought rejects at
    0.05, its error read at the ladder of lags; and how many at the customary lag."""
    rng = np.random.default_rng(seed)
    laddered = customary = 0
    for _ in range(draws):
        panel = a_panel(rng, origins, phi=phi)
        reference = a_reference(panel.y, panel.library, loss="qlike", warmup=1)
        scored = skill.score(a_run(reference, panel.trials[0]), reference)
        laddered += scored.skill > ONE_SIDED * skill.error(scored.u, scored.grid)
        customary += scored.skill > ONE_SIDED * skill.error(scored.u, replace(scored.grid, lags=()))
    return laddered, customary


@pytest.mark.parametrize(("phi", "measured"), sorted(CARD_TEST_PASSES.items()))
def test_the_card_test_s_size_where_the_errors_persist(
    phi: float, measured: tuple[int, int]
) -> None:
    """A forecaster no better than its naive passes a card's one-sided test at 0.05 a little
    more often than 0.05: over 600 readings of 1,500 origins at seed 6, with every forecaster's
    errors persisting at 0.5, 0.8 and 0.9, 37, 38 and 41 of them read at the ladder of lags and
    51, 52 and 51 read at the customary lag. Pooled with 2,000 more readings at that size the
    ladder passed 0.057, 0.060 and 0.064 and the customary lag 0.075, 0.080 and 0.087; over
    3,265 origins 0.055, 0.062 and 0.058 of 600; over 1,000 origins about 0.07 of 2,000, and over
    500 from 0.066 to 0.084. So the ladder narrows the test's excess over its level by about
    half, and does not remove it: a card's t is not read as an exact 0.05 test."""
    laddered, customary = card_test(phi, draws=600, origins=1500, seed=6)
    assert abs(laddered - measured[0]) <= 2, laddered
    assert abs(customary - measured[1]) <= 2, customary
    assert laddered < customary


def test_a_skill_objective_applies_to_a_forecast_of_its_functional_and_support_alone() -> None:
    """A predicate that states a functional applies to a forecast alone, of that functional and
    of a target whose support it states; one that states none, to a hypothesis without a
    forecast alone."""
    forecast, trading = make_forecast_hyp(), make_hyp()
    mean_positive = Applies(objective_mode="absolute", functional=["mean"], support=["positive"])
    assert applies_to(mean_positive, forecast, "absolute")
    assert not applies_to(mean_positive, forecast, "relative")
    assert not applies_to(mean_positive, trading, "absolute")
    assert not applies_to(Applies(objective_mode="absolute"), forecast, "absolute")
    assert applies_to(Applies(objective_mode="absolute"), trading, "absolute")
    real = Applies(functional=["mean"], support=["real"])
    assert not applies_to(real, forecast, "absolute")
    assert applies_to(Applies(functional=["mean"]), forecast, "absolute")
    returns = make_forecast_hyp(
        target={"instrument": "DEMO", "quantity": "log_return", "params": {"span": "day"}}
    )
    assert applies_to(real, returns, "absolute")
    assert not applies_to(mean_positive, returns, "absolute")
    quantile = Applies(functional=["quantile"])
    assert not applies_to(quantile, forecast, "absolute")
