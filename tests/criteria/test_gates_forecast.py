"""A forecast before the gates: `deflated_skill`, the search correction of a skill, and the
forecast arm of every gate that claims forecasts, which reads its objective over the
forecaster's answers and the reference they are scored against."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from math import fsum, sqrt
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from kanso.criteria import calibration, skill
from kanso.criteria.context import ForecastReading, GateContext, LookCount, Reading, TrialSeries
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
from kanso.criteria.quantities import variances_of_means
from kanso.criteria.reality import RESAMPLES, Layout, seed_of
from kanso.criteria.run import ForecastRun
from kanso.errors import ValidationError
from kanso.forecast.reference import Reference
from kanso.schemas.forecast import Family
from tests.criteria.builders import build_run, context, make_hyp, trade
from tests.criteria.forecasts import FORECAST_HYPOTHESIS, a_reference, a_run, make_forecast_hyp
from tests.criteria.test_calibration import HOLDOUT_WINDOWS, HOLDOUTS, at_most, near
from tests.criteria.test_reality import a_reading

OBJECTIVE = {"id": "skill_qlike", "params": {"min_delta": 0.0, "k_se": 1.0}}
FORECAST = make_forecast_hyp(objective=OBJECTIVE)
"""A forecast of a positive target's mean, scored on its skill under QLIKE."""

THRESHOLD = {"min_probability": 0.95}

FORECAST_BLOCK: dict[str, Any] = FORECAST_HYPOTHESIS["forecast"]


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


# --- forecast_calibration, horizon_floor and holdout_skill -----------------------------------

CALIBRATED = {"min_p": 0.05, "max_gap": 0.2}
FLOOR = {"min_skill": 0.0, "k_se": 1.0}
HOLD_OUT = {"max_p": 0.05}


def quantile_hyp(**overrides: Any) -> Any:
    """A forecast of a daily log return's five per cent quantile, scored on its pinball skill."""
    block = {
        **FORECAST_BLOCK,
        "target": {"instrument": "DEMO", "quantity": "log_return", "params": {"span": "day"}},
        "functional": {"quantile": 0.05},
    }
    return make_forecast_hyp(
        objective={"id": "skill_pinball", "params": {"min_delta": 0.0, "k_se": 1.0}},
        forecast={**block, **overrides},
    )


def probability_hyp() -> Any:
    """A forecast of the chance the price trades two per cent under its close, on its Brier
    skill."""
    block = {
        **FORECAST_BLOCK,
        "target": {
            "instrument": "DEMO",
            "quantity": "path_event",
            "params": {"direction": "down", "threshold": 0.02},
        },
        "functional": "probability",
    }
    return make_forecast_hyp(
        objective={"id": "skill_brier", "params": {"min_delta": 0.0, "k_se": 1.0}}, forecast=block
    )


def scored_reading(
    y: NDArray[np.float64],
    library: dict[str, NDArray[np.float64]],
    answers: NDArray[np.float64],
    *,
    loss: str,
    tau: float | None = None,
) -> ForecastReading:
    reference = a_reference(y, library, loss=loss, tau=tau)
    return ForecastReading(a_run(reference, answers), reference)


def on(read: ForecastReading, hyp: Any, params: dict[str, Any], **overrides: Any) -> GateContext:
    """A gate's context over one reading of a forecast."""
    fields: dict[str, Any] = {
        "hyp": hyp,
        "construct": "forecast",
        "stage": "card",
        "params": params,
        "forecast": read,
    }
    return context(read.run.card(), **{**fields, **overrides})


def test_a_calibrated_mean_passes_and_its_reading_is_the_arithmetic_s(skilled: Search) -> None:
    """The card's answers read through the mean's identification on a positive target, at the
    ladder of lags the card's error is read at: what the gate records of each horizon is what
    `calibration.reading` reads, and a significant gap no wider than `max_gap` fails nothing."""
    result = forecast_gates.forecast_calibration.evaluate(judged(skilled, params=CALIBRATED))
    reference = skilled.reference
    laid = skill.score(skilled.runs[0], reference).grid
    kept = np.flatnonzero(reference.scored)
    found = calibration.reading(
        reference.y[kept],
        skilled.runs[0].forecasts[kept].astype(np.float64),
        reference.horizons,
        "mean",
        "positive",
        None,
        laid.lags,
        0.05,
        0.2,
    )
    evidence = result.evidence

    assert result.passed and result.skipped is None and found.passed
    assert (evidence["functional"], evidence["support"], evidence["tau"]) == (
        "mean",
        "positive",
        None,
    )
    assert evidence["lags"] == list(laid.lags) == [6, 7, 16]
    assert [one["p"] for one in evidence["horizons"]] == [one.p for one in found.horizons]
    assert [one["gap"] for one in evidence["horizons"]] == [one.gap for one in found.horizons]
    first = evidence["horizons"][0]
    assert first["rejected"] and not first["failed"], "significant, and inside max_gap"
    assert first["reliability"] and first["mincer_zarnowitz"] is not None
    assert evidence["reason"] == found.reason


def test_a_mean_forecast_under_the_target_fails(skilled: Search) -> None:
    """Three-fifths of the skilled forecaster's answers, a gap of two-thirds of the mean at the
    deepest horizon: rejected under Holm and wider than `max_gap` at every horizon."""
    shrunk = a_run(skilled.reference, skilled.runs[0].forecasts[skilled.reference.scored] * 0.6)
    read = ForecastReading(shrunk, skilled.reference)
    result = forecast_gates.forecast_calibration.evaluate(
        judged(skilled, params=CALIBRATED, forecast=read)
    )

    assert result.passed is False and result.skipped is None
    assert [one["failed"] for one in result.evidence["horizons"]] == [True, True, True]
    assert result.evidence["reason"].startswith("horizon 1: rejected under Holm at 0.05")


def test_a_quantile_is_judged_by_its_hits_against_its_level() -> None:
    """A five per cent quantile of a normal outcome reported at the normal's own, hit about one
    origin in twenty, passes; one moved 0.65 toward the median, hit about one in six, fails at
    every horizon, its relative gap past one and a half."""
    rng = np.random.default_rng(6)
    y = rng.standard_normal((600, 3))
    library = {"wide": np.full_like(y, -2.5), "narrow": np.full_like(y, -1.0)}
    truth = np.full_like(y, NormalDist().inv_cdf(0.05))
    hyp = quantile_hyp()
    held = forecast_gates.forecast_calibration.evaluate(
        on(scored_reading(y, library, truth, loss="pinball", tau=0.05), hyp, CALIBRATED)
    )
    shifted = forecast_gates.forecast_calibration.evaluate(
        on(scored_reading(y, library, truth + 0.65, loss="pinball", tau=0.05), hyp, CALIBRATED)
    )

    assert held.passed and held.evidence["functional"] == "quantile"
    assert (held.evidence["support"], held.evidence["tau"]) == ("real", 0.05)
    assert shifted.passed is False
    assert all(one["failed"] and one["gap"] > 1.5 for one in shifted.evidence["horizons"])


def test_a_probability_too_low_fails_and_one_too_rare_to_read_fails_too() -> None:
    """A probability of an event that happens three times in ten passes stated at three in ten
    and fails at half that; an event too rare to read at any horizon — fourteen of 600 — is
    skipped there, and a reading that skipped every horizon fails, since a required gate that
    judged nothing must not pass."""
    rng = np.random.default_rng(6)
    y = (rng.random((600, 3)) < 0.3).astype(np.float64)
    library = {"half": np.full_like(y, 0.5), "tenth": np.full_like(y, 0.1)}
    hyp = probability_hyp()
    held = forecast_gates.forecast_calibration.evaluate(
        on(scored_reading(y, library, np.full_like(y, 0.3), loss="brier"), hyp, CALIBRATED)
    )
    low = forecast_gates.forecast_calibration.evaluate(
        on(scored_reading(y, library, np.full_like(y, 0.15), loss="brier"), hyp, CALIBRATED)
    )
    rare = np.zeros_like(y)
    rare[:14] = 1.0
    unread = forecast_gates.forecast_calibration.evaluate(
        on(scored_reading(rare, library, np.full_like(y, 0.05), loss="brier"), hyp, CALIBRATED)
    )

    assert held.passed and (held.evidence["functional"], held.evidence["support"]) == (
        "probability",
        "binary",
    )
    assert low.passed is False
    assert unread.passed is False and unread.skipped is None
    assert all(one["skipped"] is not None for one in unread.evidence["horizons"])


@pytest.mark.parametrize(
    "gate",
    [
        forecast_gates.forecast_calibration,
        forecast_gates.horizon_floor,
        forecast_gates.holdout_skill,
    ],
)
def test_a_forecast_gate_without_what_it_judges_skips(gate: Any, skilled: Search) -> None:
    """No thresholds, a hypothesis scored on no skill objective, or no answers over the window:
    each skips, saying which."""
    params = {
        "forecast_calibration": CALIBRATED,
        "horizon_floor": FLOOR,
        "holdout_skill": HOLD_OUT,
    }[gate.id]
    assert gate.evaluate(judged(skilled)).skipped is not None
    assert gate.evaluate(judged(skilled, params=params, hyp=make_hyp())).skipped == NO_OBJECTIVE
    trading = make_forecast_hyp(
        objective={"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    assert gate.evaluate(judged(skilled, params=params, hyp=trading)).skipped == NO_OBJECTIVE
    assert gate.evaluate(judged(skilled, params=params, forecast=None)).skipped == NO_FORECAST


@pytest.mark.parametrize(
    "gate",
    [
        forecast_gates.forecast_calibration,
        forecast_gates.horizon_floor,
        forecast_gates.holdout_skill,
    ],
)
def test_a_forecast_gate_refuses_a_reference_struck_for_another_loss(gate: Any) -> None:
    """A pinball reference handed to a gate of a hypothesis scored on QLIKE is the caller's
    mistake, refused as the objective refuses it."""
    rng = np.random.default_rng(7)
    y = rng.standard_normal((120, 3))
    read = scored_reading(y, {"zero": np.zeros_like(y)}, y * 0.5, loss="pinball", tau=0.05)
    params = {"min_p": 0.05, "max_gap": 0.2, "min_skill": 0.0, "k_se": 1.0, "max_p": 0.05}
    with pytest.raises(ValidationError, match="scores the qlike loss, and the reference scores"):
        gate.evaluate(on(read, FORECAST, params))


def test_every_horizon_of_a_skilled_forecaster_clears_its_floor(skilled: Search) -> None:
    """Each horizon's skill is its share `S_h`, and its error is the one its own influence reads
    at the ladder of lags, `sqrt(Σ_k s²_k λ_k / n_k) / F` over the folds, written out here."""
    result = forecast_gates.horizon_floor.evaluate(judged(skilled, params=FLOOR))
    scored = skill.score(skilled.runs[0], skilled.reference)
    counts, lags = scored.grid.counts, scored.grid.lags

    assert result.passed and result.evidence["below"] == []
    for at, horizon in enumerate(result.evidence["horizons"]):
        influence = scored.influences[:, at].tolist()
        error = sqrt(fsum(variances_of_means(influence, counts, lags))) / len(counts)
        assert horizon["horizon"] == at + 1
        assert horizon["skill"] == scored.horizons[at]
        assert horizon["standard_error"] == pytest.approx(error, rel=1e-12)
        assert horizon["floor"] == horizon["skill"] - horizon["standard_error"]
    assert result.evidence["lags"] == list(lags)


def test_a_horizon_worse_than_its_naive_fails_the_floor_however_the_average_reads(
    skilled: Search,
) -> None:
    """The skilled forecaster with its deepest horizon tripled: that horizon's skill is far
    under nought, so the floor fails it alone, and a floor of minus a half with no errors
    still fails it, where the skill averaged over the horizons need not."""
    answers = skilled.runs[0].forecasts[skilled.reference.scored].astype(np.float64)
    answers[:, 2] *= 3.0
    read = ForecastReading(a_run(skilled.reference, answers), skilled.reference)
    result = forecast_gates.horizon_floor.evaluate(judged(skilled, params=FLOOR, forecast=read))
    loose = forecast_gates.horizon_floor.evaluate(
        judged(skilled, params={"min_skill": -0.5, "k_se": 0.0}, forecast=read)
    )

    assert result.passed is False and result.evidence["below"] == [3]
    assert [one["passed"] for one in result.evidence["horizons"]] == [True, True, False]
    assert loose.passed is False and loose.evidence["below"] == [3]


def test_the_hold_out_is_judged_off_the_atom_at_its_worst_widened_entry(skilled: Search) -> None:
    """The hold-out p is `calibration.holdout` of the atom `z` at the ladder of lags and the
    blocks of `blocks`, seeded by the subject and its reference: the largest of its entries'
    p's, at the error `z` reads and not the one the linearised atom `a = skill + u` does."""
    ctx = judged(skilled, params=HOLD_OUT, strategy_sha="f" * 64)
    result = forecast_gates.holdout_skill.evaluate(ctx)
    scored = skill.score(skilled.runs[0], skilled.reference)
    seed = seed_of(("f" * 64, skilled.runs[0].reference_sha), skill.STATISTIC, RESAMPLES, 0)
    held = calibration.holdout(scored.z, scored.grid, scored.grid.lags, blocks(240), seed)
    evidence = result.evidence

    assert result.passed and result.skipped is None
    assert evidence["p"] == held.p == max(entry.p for entry in held.entries)
    assert (evidence["skill"], evidence["standard_error"]) == (held.skill, held.error)
    assert evidence["seed"] == f"{seed:016x}"
    assert (evidence["lags"], evidence["blocks"]) == ([6, 7, 16], [7, 14, 28])
    assert [entry["p"] for entry in evidence["entries"]] == [entry.p for entry in held.entries]
    worst = max(held.entries, key=lambda entry: entry.p)
    assert evidence["worst"] == {"kind": worst.kind, "length": worst.length}
    assert (evidence["level"], evidence["family"], evidence["family_size"]) == (0.05, None, 1)
    linearised = scored.skill + scored.u
    a = calibration.holdout(linearised, scored.grid, scored.grid.lags, blocks(240), seed)
    assert a.skill == pytest.approx(held.skill, rel=1e-12)
    assert a.error != held.error == evidence["standard_error"], "z is read, never a"


@pytest.fixture(scope="module")
def between() -> Search:
    """A forecaster whose hold-out p lies between a twentieth and a hundredth."""
    return a_search(trials=2, edge=0.2, seed=4)


def test_a_declared_family_divides_max_p_by_its_size(between: Search) -> None:
    """A forecaster whose hold-out p is 0.0486 passes at a `max_p` of 0.05 alone and fails one of
    a family of five, judged at 0.01; a family of one judges at `max_p` itself."""
    alone = forecast_gates.holdout_skill.evaluate(judged(between, params=HOLD_OUT))
    p = alone.evidence["p"]
    assert 0.01 < p <= 0.05 and p == pytest.approx(0.0486, abs=5e-5)
    assert alone.passed

    for size, passed in ((1, True), (5, False)):
        block = {**FORECAST_BLOCK, "family": {"id": "rv_family", "size": size}}
        hyp = make_forecast_hyp(objective=OBJECTIVE, forecast=block)
        result = forecast_gates.holdout_skill.evaluate(judged(between, params=HOLD_OUT, hyp=hyp))
        assert result.passed is passed
        assert result.evidence["p"] == p
        assert (result.evidence["family"], result.evidence["family_size"]) == ("rv_family", size)
        assert result.evidence["level"] == 0.05 / size


def test_the_hold_out_reads_no_p_under_a_thousandth_so_a_level_under_it_passes_nothing(
    skilled: Search,
) -> None:
    """The skilled forecaster's hold-out p is the smallest its bootstrap reads, recorded as
    `min_attainable_p`: at a `max_p` of 0.004 it passes alone, and shared by a family of five,
    judged at 0.0008, the same p fails — as it would whatever the skill, which is why the
    toolbox refuses a plan whose level falls under it."""
    floor = {"max_p": 0.004}
    alone = forecast_gates.holdout_skill.evaluate(judged(skilled, params=floor))
    block = {**FORECAST_BLOCK, "family": {"id": "rv_family", "size": 5}}
    hyp = make_forecast_hyp(objective=OBJECTIVE, forecast=block)
    shared = forecast_gates.holdout_skill.evaluate(judged(skilled, params=floor, hyp=hyp))

    assert calibration.MIN_ATTAINABLE_P == 1 / (RESAMPLES + 1)
    assert alone.evidence["min_attainable_p"] == calibration.MIN_ATTAINABLE_P
    assert alone.evidence["p"] == shared.evidence["p"] == calibration.MIN_ATTAINABLE_P
    assert alone.passed and shared.passed is False
    assert shared.evidence["level"] == pytest.approx(0.0008, rel=1e-12)


def test_the_hold_out_records_the_look_its_caller_counted(skilled: Search) -> None:
    """The look is copied into the evidence and judges nothing: the level is the plan's at
    every look."""
    looks = LookCount(look=3, looks=3, lineage=("rv_forecast", "rv_child"))
    counted = forecast_gates.holdout_skill.evaluate(judged(skilled, params=HOLD_OUT, looks=looks))
    alone = forecast_gates.holdout_skill.evaluate(judged(skilled, params=HOLD_OUT))

    assert (counted.evidence["look"], counted.evidence["looks"]) == (3, 3)
    assert counted.evidence["lineage"] == ["rv_forecast", "rv_child"]
    assert counted.evidence["level"] == alone.evidence["level"] == 0.05
    assert counted.passed == alone.passed
    assert "look" not in alone.evidence


def test_the_best_of_forecasters_with_no_skill_fails_its_hold_out(null: Search) -> None:
    result = forecast_gates.holdout_skill.evaluate(judged(null, params=HOLD_OUT))
    assert result.passed is False and result.evidence["p"] > 0.05


HYPS_BY_LOSS = {
    "qlike": FORECAST,
    "pinball": quantile_hyp(),
    "brier": probability_hyp(),
}


def test_the_gate_holds_the_hold_out_s_size_on_forecasters_no_better_than_their_naive() -> None:
    """Through the gate, on the designs and seeds the arithmetic's size is held on (`HOLDOUTS`),
    its answers stored as float32 and its reference's naive chosen after the fact as
    certification hands them over, each bootstrap seeded by its subject: 2.8%, 4.0%, 3.2% and
    2.4% of windows passed at a `max_p` of 0.05, 3.1% of the 1,000, and 1.2%, 1.6%, 0.4% and
    none over a family of five, judged at 0.01, 0.8% of them — each within three of its draws'
    errors of the level and of the count the arithmetic's suite states for its design.
    A family's windows are judged again only where the gate passed alone, since a smaller level
    passes nothing a larger one failed."""
    totals = [0, 0]
    for index, (cell, stated) in enumerate(HOLDOUTS.items()):
        rng = np.random.default_rng(index)
        hyp = HYPS_BY_LOSS[cell.loss]
        family = hyp.model_copy(
            update={
                "forecast": hyp.forecast.model_copy(
                    update={"family": Family(id="family_of_five", size=5)}
                )
            }
        )
        found = [0, 0]
        for search in range(HOLDOUT_WINDOWS):
            y, naive, forecasts, tau = a_reading(rng, cell)
            read = scored_reading(y, {"m0": naive[0]}, forecasts[0], loss=cell.loss, tau=tau)
            sha = f"{search:064x}"
            ctx = on(read, hyp, HOLD_OUT, stage="cert", strategy_sha=sha)
            alone = forecast_gates.holdout_skill.evaluate(ctx)
            if not alone.passed:
                continue
            found[0] += 1
            shared = forecast_gates.holdout_skill.evaluate(replace(ctx, hyp=family))
            assert shared.passed == (alone.evidence["p"] <= 0.01)
            found[1] += shared.passed
        assert all(
            near(count, expected, HOLDOUT_WINDOWS) and at_most(count, level, HOLDOUT_WINDOWS)
            for count, expected, level in zip(found, stated, (0.05, 0.01), strict=True)
        ), (cell, found)
        totals = [total + count for total, count in zip(totals, found, strict=True)]
    windows_n = HOLDOUT_WINDOWS * len(HOLDOUTS)
    assert near(totals[0], 31, windows_n) and near(totals[1], 8, windows_n), totals
    assert at_most(totals[0], 0.05, windows_n) and at_most(totals[1], 0.01, windows_n), totals
