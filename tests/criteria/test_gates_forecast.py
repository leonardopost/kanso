"""A forecast before the gates: `deflated_skill`, the search correction of a skill, and the
forecast arm of every gate that claims forecasts, which reads its objective over the
forecaster's answers and the reference they are scored against."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from kanso.criteria import skill
from kanso.criteria.context import ForecastReading, GateContext, Reading, TrialSeries
from kanso.criteria.gates import (
    EXPECTED_MAXIMUM,
    NO_FORECAST,
    NO_OBJECTIVE,
    NO_READER,
    NO_RESEARCH_RUN,
    NO_SERIES,
    REALITY_CHECK,
    _resampled,
    embargoed_window,
    expected_maximum,
    positive_folds,
    priced,
    robust_variance,
    walk_forward_consistency,
)
from kanso.criteria.gates import forecast as forecast_gates
from kanso.criteria.gates.forecast import blocks, deflated_skill
from kanso.criteria.gates.overfit_probability import gate as overfit_probability
from kanso.criteria.gates.param_plateau import gate as param_plateau
from kanso.criteria.gates.param_plateau import research as research_plateau
from kanso.criteria.reality import Layout
from kanso.criteria.run import ForecastRun
from kanso.errors import ValidationError
from kanso.forecast.reference import Reference
from tests.criteria.builders import build_run, context, make_hyp, trade
from tests.criteria.forecasts import a_reference, a_run, make_forecast_hyp

OBJECTIVE = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}
FORECAST = make_forecast_hyp(objective=OBJECTIVE)
"""A forecast of a positive target's mean, scored on its skill under QLIKE."""

THRESHOLD = {"min_probability": 0.95}


@dataclass(frozen=True)
class Search:
    """A search of forecasters over one reference: each trial's answers, its skill and its
    linearised atom on the reference's grid, read at the ladder of lags."""

    reference: Reference
    runs: tuple[ForecastRun, ...]
    skills: tuple[float, ...]
    atoms: NDArray[np.float64]
    laid: Layout


def a_search(
    trials: int = 24, *, origins: int = 240, edge: float | None = None, seed: int = 0
) -> Search:
    """`trials` forecasters of a positive target's mean at horizons one to three, each off the
    truth by a lognormal error of spread 0.35 at every origin and horizon, as are the library's
    two members; with an `edge`, the first is off by an error of that spread instead, so it
    removes part of the strongest naive's loss."""
    rng = np.random.default_rng(seed)
    deepest = 3
    level = np.exp(0.5 * rng.standard_normal(origins + deepest))
    target = np.arange(origins)[:, None] + np.arange(1, deepest + 1)[None, :]
    truth = level[target]
    y = truth * np.exp(0.9 * rng.standard_normal(truth.shape) - 0.405)
    library = {f"m{i}": truth * np.exp(0.35 * rng.standard_normal(truth.shape)) for i in range(2)}
    answers = truth[None] * np.exp(0.35 * rng.standard_normal((trials, *truth.shape)))
    if edge is not None:
        answers[0] = truth * np.exp(edge * rng.standard_normal(truth.shape))
    reference = a_reference(y, library, loss="qlike")
    runs = tuple(a_run(reference, answer) for answer in answers)
    laid = skill.grid(runs[0], 4)
    assert laid is not None
    atoms = np.vstack([skill.atoms(run, reference, laid) for run in runs])
    skills = tuple(skill.skill_qlike.compute(run, reference)[0] for run in runs)
    return Search(reference, runs, skills, atoms, laid)


def series_of(search: Search, subject: int, stored: int | None = None) -> TrialSeries:
    """The trials' stored atoms as the store's reader serves them: the subject's row first,
    `stored` rows in all — every trial's where none is named."""
    order = [subject, *(row for row in range(len(search.runs)) if row != subject)]
    kept = order[: stored or len(order)]
    return TrialSeries(
        statistic=skill.STATISTIC,
        own=search.atoms[kept][:, None, :],
        against=None,
        layout=search.laid,
        subject=0,
        keys=tuple(f"trial{row:03d}" for row in kept),
        covered=len(kept),
        excluded={},
    )


def deflating(
    search: Search, subject: int, *, stored: int | None = None, **overrides: Any
) -> GateContext:
    """The context certification hands the correction: the subject's research answers and
    their reference, every trial's skill, and the reader of their stored atoms."""
    held = series_of(search, subject, stored)
    fields: dict[str, Any] = {
        "hyp": FORECAST,
        "construct": "forecast",
        "stage": "cert",
        "params": THRESHOLD,
        "window": search.reference.window,
        "run": search.runs[subject].card(),
        "research_folds": 4,
        "research_forecast": ForecastReading(search.runs[subject], search.reference),
        "trial_metrics": search.skills,
        "trials": len(search.skills),
        "trial_series": lambda _folds: held,
    }
    return GateContext(**{**fields, **overrides})


@pytest.fixture(scope="module")
def skilled() -> Search:
    return a_search(edge=0.05)


@pytest.fixture(scope="module")
def null() -> Search:
    return a_search(seed=1)


# --- the ladder of blocks --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("periods", "expected"),
    [(240, (7, 14, 28)), (3265, (15, 30, 60)), (40, (4, 8, 10)), (20, (3, 5)), (3, (1,))],
)
def test_the_null_is_drawn_at_the_cube_root_twice_and_four_times_it(
    periods: int, expected: tuple[int, ...]
) -> None:
    """Each at most a quarter of the origins and never under one, each once: a short window
    draws fewer blocks than three rather than one block twice."""
    assert blocks(periods) == expected


# --- deflated_skill --------------------------------------------------------------------------


def test_a_forecaster_with_skill_passes_on_the_worst_of_three_nulls(skilled: Search) -> None:
    """Every block drawn: the smallest probability of the three and the largest bar, the bar
    in the skill's own units, and one reading of the search."""
    result = deflated_skill.evaluate(deflating(skilled, 0))
    evidence = result.evidence
    estimate, error = skill.skill_qlike.compute(skilled.runs[0], skilled.reference)

    assert result.passed and result.skipped is None
    assert evidence["method"] == REALITY_CHECK
    assert (evidence["skill"], evidence["standard_error"]) == (estimate, error)
    assert evidence["t"] == estimate / error
    drawn = evidence["blocks"]
    assert [one["block"] for one in drawn] == [7, 14, 28]
    assert evidence["probability"] == min(one["probability"] for one in drawn)
    assert evidence["bar"] == max(one["bar_t"] for one in drawn) * error
    assert len({one["seed"] for one in drawn}) == 3, "each block seeded by its length"
    assert (evidence["rows"], evidence["unstored"], evidence["trials"]) == (24, 0, 24)
    assert (evidence["readings"], evidence["level"]) == (1, 0.95)
    assert not {"block", "seed", "tail", "effective_periods"} & set(evidence)


def test_each_block_s_probability_is_the_check_drawn_at_that_block(skilled: Search) -> None:
    """What the reading lists for a block is `gates._resampled` at that block, on the trials'
    series read once."""
    ctx = deflating(skilled, 0)
    result = deflated_skill.evaluate(ctx)
    t = result.evidence["t"]
    for one in result.evidence["blocks"]:
        drawn = _resampled(ctx, skilled.skills, t, 0.95, block=one["block"])
        assert not isinstance(drawn, str)
        checked, evidence = drawn
        assert (checked.probability, checked.block) == (one["probability"], one["block"])
        assert evidence["seed"] == one["seed"]


def test_the_best_of_forecasters_with_no_skill_fails(null: Search) -> None:
    best = int(np.argmax(null.skills))
    result = deflated_skill.evaluate(deflating(null, best))

    assert result.passed is False and result.skipped is None
    assert result.evidence["method"] == REALITY_CHECK
    assert result.evidence["probability"] < 0.95


def test_the_reading_is_one_reading_of_the_search(skilled: Search) -> None:
    """Read once before, on half the draws, the level rises as `priced` raises it, and the
    three blocks are still one reading."""
    earlier = (Reading(12, 0.95),)
    result = deflated_skill.evaluate(deflating(skilled, 0, readings=earlier))

    assert result.evidence["readings"] == 2
    assert result.evidence["level"] == priced(24, earlier, 0.95).level > 0.95


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"params": {}}, "no minimum was chosen, so no deflation was required"),
        ({"hyp": make_hyp()}, NO_OBJECTIVE),
        ({"research_forecast": None}, NO_RESEARCH_RUN),
        ({"trial_metrics": (0.1,)}, "fewer than two trials, so the trial spread is unknown"),
    ],
)
def test_a_correction_without_what_it_judges_skips(
    skilled: Search, change: dict[str, Any], reason: str
) -> None:
    result = deflated_skill.evaluate(deflating(skilled, 0, **change))
    assert (result.passed, result.skipped) == (True, reason)


def test_a_copy_of_the_strongest_naive_skips_for_an_influence_that_does_not_vary() -> None:
    """A library of one member, answered back: no skill, and no influence to read an error
    from, so no t to deflate."""
    search = a_search()
    (member,) = (values for name, values in search.reference.naives.items() if name == "m0")
    alone = a_reference(
        search.reference.y[search.reference.scored],
        {"m0": member[search.reference.scored].astype(np.float64)},
        loss="qlike",
    )
    copied = a_run(alone, member[search.reference.scored])
    ctx = deflating(search, 0, research_forecast=ForecastReading(copied, alone))

    result = deflated_skill.evaluate(ctx)

    assert result.skipped == "the research skill's influence does not vary"


def fallback(search: Search, subject: int, read: object, **overrides: Any) -> None:
    """The reading fell back to the expected maximum whole, saying why in `resampled`."""
    result = deflated_skill.evaluate(deflating(search, subject, **overrides))
    evidence = result.evidence
    estimate, error = skill.skill_qlike.compute(search.runs[subject], search.reference)
    spread = robust_variance(list(search.skills))
    expected = expected_maximum(spread, len(search.skills))
    probability = NormalDist().cdf((estimate - expected) / error)

    assert evidence["method"] == EXPECTED_MAXIMUM
    assert evidence["resampled"] == read
    assert evidence["probability"] == probability
    assert evidence["expected_maximum"] == expected
    assert result.passed is (probability >= 0.95)
    assert "blocks" not in evidence and "t" not in evidence


def test_with_no_reader_or_no_series_the_reading_falls_back(skilled: Search) -> None:
    fallback(skilled, 0, NO_READER, trial_series=None)
    fallback(skilled, 0, NO_SERIES, trial_series=lambda _folds: None)


def test_unstored_draws_beside_too_few_rows_send_every_block_to_the_fallback(
    skilled: Search,
) -> None:
    """Five stored rows of twenty-four cannot price the other nineteen draws at any block, and
    the evidence says so block by block."""
    why = "the 5 stored rows, fewer than 20, are too few to price 19 unstored draws"
    fallback(
        skilled,
        0,
        [{"block": block, "refused": why} for block in (7, 14, 28)],
        stored=5,
    )


def test_no_probability_is_taken_when_one_block_returned_a_reason(
    skilled: Search, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The two shorter blocks drawn and the longest refused: the reading is the expected
    maximum's, and the drawn blocks are recorded beside the refusal, not judged by."""
    drawn = _resampled
    refusal = "the longest block could not be drawn"

    def refusing(ctx: GateContext, *args: Any, block: int | None = None) -> Any:
        return refusal if block == 28 else drawn(ctx, *args, block=block)

    monkeypatch.setattr(forecast_gates, "_resampled", refusing)
    result = deflated_skill.evaluate(deflating(skilled, 0))
    read = result.evidence["resampled"]

    assert result.evidence["method"] == EXPECTED_MAXIMUM
    assert [one["block"] for one in read] == [7, 14, 28]
    assert read[2] == {"block": 28, "refused": refusal}
    assert all(one["probability"] > 0.95 for one in read[:2])
    assert result.evidence["probability"] not in [one["probability"] for one in read[:2]]


def test_a_window_too_short_to_resample_falls_back() -> None:
    """Twelve origins: one block, and fewer periods than a resample carries."""
    search = a_search(8, origins=12, edge=0.05)
    why = "the research window holds 12 periods, fewer than 15, too few to resample"
    fallback(search, 0, [{"block": 3, "refused": why}])


# --- the forecast arm of the gates that claim forecasts --------------------------------------


def reading(search: Search, row: int) -> ForecastReading:
    return ForecastReading(search.runs[row], search.reference)


def judged(search: Search, **overrides: Any) -> GateContext:
    """A forecast's certification context: the subject's answers over the window it is judged
    on (trial 0's) and over the research window (trial 1's), each beside its reference."""
    fields: dict[str, Any] = {
        "hyp": FORECAST,
        "construct": "forecast",
        "stage": "cert",
        "run": search.runs[0].card(),
        "forecast": reading(search, 0),
        "research_forecast": reading(search, 1),
    }
    return context(search.runs[0].card(), **{**fields, **overrides})


def test_the_embargoed_window_holds_a_forecast_s_skill_to_its_research_skill(
    skilled: Search,
) -> None:
    ctx = judged(skilled, params={"min_fraction": 0.5})
    result = embargoed_window.evaluate(ctx)
    certified = skill.skill_qlike.compute(skilled.runs[0], skilled.reference)[0]
    researched = skill.skill_qlike.compute(skilled.runs[1], skilled.reference)[0]

    assert researched <= 0 < certified, "the skilled trial on the window, a null one before"
    assert result.passed
    assert result.evidence == {
        "objective": "skill_qlike",
        "certification": certified,
        "research": researched,
        "min_fraction": 0.5,
    }
    missing = embargoed_window.evaluate(replace(ctx, forecast=None))
    assert missing.skipped == NO_FORECAST
    unread = embargoed_window.evaluate(replace(ctx, research_forecast=None))
    assert unread.skipped == NO_RESEARCH_RUN


@pytest.mark.parametrize(
    ("gate", "row", "slot"),
    [
        (positive_folds, 0, "forecast"),
        (walk_forward_consistency, 1, "research_forecast"),
    ],
)
def test_a_forecast_s_folds_are_its_skill_fold_by_fold(
    skilled: Search, gate: Any, row: int, slot: str
) -> None:
    ctx = judged(skilled, params={"min_positive_folds": 3})
    result = gate.evaluate(ctx)
    folds = skill.skill_qlike.fold_values(skilled.runs[row], skilled.reference)

    assert result.evidence["objective"] == "skill_qlike"
    assert result.evidence["folds"] == list(folds)
    assert result.evidence["positive_folds"] == sum(value > 0 for value in folds)
    assert result.passed is (sum(value > 0 for value in folds) >= 3)
    missing = gate.evaluate(replace(ctx, **{slot: None}))
    assert missing.skipped == (NO_FORECAST if slot == "forecast" else NO_RESEARCH_RUN)


PLATEAU = {"perturb_pct": 10.0, "keep_fraction": 0.0}


@pytest.mark.parametrize(("gate", "row"), [(param_plateau, 0), (research_plateau, 1)])
def test_a_plateau_scores_a_forecaster_s_moved_answers_by_its_skill(
    skilled: Search, gate: Any, row: int
) -> None:
    """Each move answered again over the window and scored against the reference the window's
    answers are scored against."""
    moved: list[dict[str, float]] = []

    def rerun(overrides: dict[str, float]) -> ForecastRun:
        moved.append(dict(overrides))
        return skilled.runs[0]

    subject = skilled if row == 0 else replace(skilled, runs=(skilled.runs[0], skilled.runs[0]))
    ctx = judged(subject, params=PLATEAU, tunable={"span": 20}, rerun=rerun)
    result = gate.evaluate(ctx)
    expected = skill.skill_qlike.compute(skilled.runs[0], skilled.reference)[0]

    assert moved == [{"span": 22}, {"span": 18}]
    assert result.passed
    assert result.evidence["objective"] == "skill_qlike"
    assert result.evidence["unperturbed"] == expected
    assert [one["metric"] for one in result.evidence["perturbations"]] == [expected, expected]


def test_a_plateau_refuses_a_rerun_of_the_other_kind(skilled: Search) -> None:
    """A forecast moved into a card's run, or a trading subject moved into a forecast's
    answers, is a caller's fault and is refused, not scored."""
    forecasting = judged(
        replace(skilled, runs=(skilled.runs[0], skilled.runs[0])),
        params=PLATEAU,
        tunable={"span": 20},
        rerun=lambda _overrides: build_run((1.0, 2.0, 3.0)),
    )
    with pytest.raises(ValidationError, match="rerun: returned a card's run for a forecast"):
        research_plateau.evaluate(forecasting)

    earning = build_run(
        (3.0, -1.0, 4.0, 1.0, 5.0, -2.0, 6.0, 2.0),
        trades=tuple(trade(date(2024, 1, 1 + day), pnl=pnl) for day, pnl in enumerate((9, 7))),
    )
    trading = context(
        earning,
        stage="cert",
        params=PLATEAU,
        research_run=earning,
        tunable={"fast": 10.0},
        rerun=lambda _overrides: skilled.runs[0],
    )
    with pytest.raises(ValidationError, match="rerun: answered a forecast for a hypothesis that"):
        research_plateau.evaluate(trading)


def test_a_plateau_with_no_answers_over_its_window_skips(skilled: Search) -> None:
    ctx = judged(skilled, params=PLATEAU, tunable={"span": 20}, rerun=lambda _o: skilled.runs[0])

    assert param_plateau.evaluate(replace(ctx, forecast=None)).skipped == NO_FORECAST
    unread = research_plateau.evaluate(replace(ctx, research_forecast=None))
    assert unread.skipped == "no research-window run was supplied to score"


def test_the_selection_s_overfit_is_priced_on_a_skill_objective(skilled: Search) -> None:
    """A skill objective is an objective to `overfit_probability`: it reaches the reader."""
    result = overfit_probability.evaluate(
        judged(skilled, params={"half_blocks": 2, "max_pbo": 0.25})
    )
    assert result.skipped == "no reader of the trials' stored measurements was supplied"
