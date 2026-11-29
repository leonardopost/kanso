"""The keep rule: a strict improvement over a noise floor on the error of the difference,
doubled for a bigger file."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from statistics import NormalDist

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from kanso.criteria.run import CardRun, midnight_ns
from kanso.research.keep import (
    COMPLEXITY_FACTOR,
    Against,
    grew_by,
    keep,
    line_count,
    threshold,
)
from kanso.research.records import Measurement
from kanso.schemas import ObjectiveParams, ObjectiveRef

PARAMS = {"min_delta": 0.0, "k_se": 1.0}


def by(difference: float, se: float) -> Against:
    """A comparison with a best, by its difference and that difference's error."""
    return Against("b" * 64, difference, se)


def test_the_first_keep_has_nothing_to_beat() -> None:
    assert keep(None, PARAMS, grew=1000, max_lines=40)


def test_an_improvement_must_clear_the_noise_floor() -> None:
    assert keep(by(1.01, 1.0), PARAMS, grew=0, max_lines=40)
    assert not keep(by(0.99, 1.0), PARAMS, grew=0, max_lines=40)


def test_an_equal_metric_is_not_an_improvement() -> None:
    assert not keep(by(0.0, 0.0), {"min_delta": 0.0, "k_se": 0.5}, grew=0, max_lines=40)


def test_min_delta_is_the_floor_when_the_difference_is_known_exactly() -> None:
    params = {"min_delta": 0.5, "k_se": 1.0}
    assert not keep(by(0.4, 0.0), params, grew=0, max_lines=40)
    assert keep(by(0.6, 0.0), params, grew=0, max_lines=40)


def test_growing_the_file_past_the_budget_doubles_the_coefficient() -> None:
    assert threshold(1.0, PARAMS, grew=40, max_lines=40) == 1.0
    assert threshold(1.0, PARAMS, grew=41, max_lines=40) == COMPLEXITY_FACTOR
    assert keep(by(1.5, 1.0), PARAMS, grew=40, max_lines=40)
    assert not keep(by(1.5, 1.0), PARAMS, grew=41, max_lines=40)


def test_the_parameters_may_arrive_as_the_model_that_holds_them() -> None:
    params = ObjectiveParams(min_delta=0.5, k_se=1.0)
    assert threshold(0.1, params, grew=0, max_lines=40) == 0.5


def test_growth_is_measured_in_lines() -> None:
    assert line_count(b"a\nb\n") == 2
    assert line_count(b"a\nb") == 2
    assert grew_by(b"a\nb\nc\n", b"a\n") == 2
    assert grew_by(b"a\n", b"a\nb\nc\n") == -2


def test_a_comparison_says_whether_it_was_paired_and_why_not() -> None:
    assert by(1.0, 0.5).payload() == {
        "best": "bbbbbbb",
        "difference": 1.0,
        "se": 0.5,
        "paired": True,
    }
    unpaired = Against("c" * 64, 1.0, 2.0, "the best card kept no measurement")
    assert unpaired.payload() == {
        "best": "ccccccc",
        "difference": 1.0,
        "se": 2.0,
        "paired": False,
        "unpaired": "the best card kept no measurement",
    }


@given(
    difference=st.floats(-1e6, 1e6),
    se=st.floats(0.0, 1e3),
    wider=st.floats(0.0, 1e3),
    min_delta=st.floats(0.0, 1e3),
    k_se=st.floats(0.5, 3.0),
    grew=st.integers(-100, 100),
)
def test_a_keep_strictly_beats_its_threshold_and_a_wider_error_never_keeps_more(
    difference: float, se: float, wider: float, min_delta: float, k_se: float, grew: int
) -> None:
    params = {"min_delta": min_delta, "k_se": k_se}
    kept = keep(by(difference, se), params, grew, max_lines=40)
    margin = threshold(se, params, grew, max_lines=40)
    assert kept == (difference > margin)
    assert margin >= 0.0
    assert keep(by(difference, se + wider), params, grew, max_lines=40) <= kept


# --- what the rule keeps, on kanso's own arithmetic -----------------------------------------

SESSIONS = tuple(
    day for day in (date(2024, 1, 1) + timedelta(days=i) for i in range(366)) if day.weekday() < 5
)[:250]
CAPITAL = 100_000.0
CONTRIBUTION = ObjectiveRef.model_validate({"id": "wf_contribution_bps", "params": PARAMS})
VS_HOLD = ObjectiveRef.model_validate({"id": "wf_sharpe_vs_hold", "params": PARAMS})
K_SE = (0.5, 1.0, 2.0)
DRAWS = 600
PHI = NormalDist().cdf


def run_of(bps: np.ndarray) -> CardRun:
    """A run earning `bps` of the capital each of 250 weekday sessions."""
    returns = tuple(float(x) * CAPITAL / 10_000.0 for x in bps)
    return CardRun(
        window=(SESSIONS[0], SESSIONS[-1]),
        period="1d",
        period_ends_ns=tuple(midnight_ns(day) + 21 * 3_600 * 10**9 for day in SESSIONS),
        returns=returns,
        equity=tuple(CAPITAL + total for total in np.cumsum(returns)),
        trades=(),
        fills=(),
        capital=CAPITAL,
        currency="USD",
        venue_model={},
    )


def planted(ref: ObjectiveRef, bps: np.ndarray, hold: CardRun | None = None) -> Measurement:
    """A card earning `bps` a session, over four folds, beside `hold` where it has one."""
    return Measurement(ref, 4, run_of(bps), None, hold, criteria_version="planted")


@dataclass(frozen=True)
class Planted:
    """What the planted lane measured: each candidate's keep rate at each `k_se`, the spread
    of the null candidate's differences across draws, the mean error the rule reported for
    them, and the refined candidate's mean difference."""

    rates: dict[str, dict[float, float]]
    spread: float
    se: float
    step: float


@cache
def planted_rates(objective: str) -> Planted:
    """How often the rule keeps three candidates against a best, at each of `K_SE`.

    On kanso's own arithmetic, a lane earning 15 bp a day at 120 bp of spread over 250
    sessions, scored on its contribution or on its Sharpe over a hold of 4 bp a day at 100.
    Best and candidate share that lane and each carries an edit's own noise, so they are
    exchangeable and the difference between them is known to about 1.5 bp a day, five times
    better than either number. `nothing` is the candidate with nothing
    in its edit: no better than the best, so the rate it is kept at is the rule's false keep.
    `refined` is the same candidate a true 3 bp a day better. `unrelated` is an independent
    strategy as good as the best, whose difference is known less well than either. Beside
    the rates, the spread of `nothing`'s differences across draws — the error the rule's
    `se` claims — and the mean `se` it reported, and `refined`'s mean difference."""
    rng = np.random.default_rng(20261129)
    ref = CONTRIBUTION if objective == CONTRIBUTION.id else VS_HOLD
    kept = {name: dict.fromkeys(K_SE, 0) for name in ("nothing", "refined", "unrelated")}
    nothing: list[float] = []
    reported: list[float] = []
    refined: list[float] = []
    for _ in range(DRAWS):
        hold = run_of(4.0 + 100.0 * rng.standard_normal(250)) if ref is VS_HOLD else None
        lane = 15.0 + 120.0 * rng.standard_normal(250)
        edits = 1.5 * (250 / 2) ** 0.5 * rng.standard_normal((3, 250))
        best = planted(ref, lane + edits[0], hold)
        for name, bps in (
            ("nothing", lane + edits[1]),
            ("refined", lane + 3.0 + edits[1]),
            ("unrelated", 15.0 + 120.0 * rng.standard_normal(250) + edits[2]),
        ):
            paired = planted(ref, bps, hold).against(best)
            assert paired is not None
            difference, se = paired
            if name == "nothing":
                nothing.append(difference)
                reported.append(se)
            if name == "refined":
                refined.append(difference)
            for k_se in K_SE:
                params = {"min_delta": 0.0, "k_se": k_se}
                kept[name][k_se] += keep(by(difference, se), params, 0, 40)
    return Planted(
        {name: {k: n / DRAWS for k, n in counts.items()} for name, counts in kept.items()},
        float(np.std(nothing)),
        float(np.mean(reported)),
        float(np.mean(refined)),
    )


def near(rate: float, expected: float) -> bool:
    """Whether a rate over `DRAWS` draws is within four binomial errors of `expected`."""
    return abs(rate - expected) <= 4 * (expected * (1 - expected) / DRAWS) ** 0.5 + 1e-9


OBJECTIVES = (CONTRIBUTION.id, VS_HOLD.id)


def test_the_error_of_the_difference_is_the_spread_the_difference_has() -> None:
    """Memmel's error for two Sharpes over one hold, and a contribution's per-period
    differences, report the spread a difference of two exchangeable cards has across draws,
    and about a fifth of either card's own."""
    for objective in OBJECTIVES:
        found = planted_rates(objective)
        assert 0.9 < found.se / found.spread < 1.15, objective


def test_a_change_worth_nothing_is_kept_at_the_rate_k_se_states() -> None:
    """The rule's false keep is `1 − Φ(k_se)` — 0.31 at 0.5, 0.16 at 1, 0.023 at 2 — for a
    local edit with nothing in it and for an unrelated strategy no better than the best
    alike. A bar floored by the card's own error, five times the difference's here, kept the
    local edit almost never and so held a real one to five times the bar."""
    for objective in OBJECTIVES:
        found = planted_rates(objective)
        for name in ("nothing", "unrelated"):
            rates = found.rates[name]
            for k_se in K_SE:
                assert near(rates[k_se], 1 - PHI(k_se)), (objective, name, k_se, rates)


def test_a_true_step_is_kept_as_often_as_its_size_in_errors_of_the_difference_says() -> None:
    """A refinement truly 3 bp a day better — two errors of its difference on a contribution,
    under half an error of either card's own — is kept `Φ(z − k_se)` of the time, `z` its
    difference over the spread differences have: about 0.93, 0.84 and 0.50 at `k_se` 0.5, 1
    and 2. On the card's own error it was kept about a quarter of the time at 0.5 and almost
    never at 1."""
    for objective in OBJECTIVES:
        found = planted_rates(objective)
        z = found.step / found.spread
        rates = found.rates["refined"]
        for k_se in K_SE:
            assert near(rates[k_se], PHI(z - k_se)), (objective, k_se, z, rates)
    assert planted_rates(CONTRIBUTION.id).rates["refined"][1.0] > 0.75


@cache
def one_period_rates() -> dict[float, float]:
    """How often an edit that moves one session's P&L and nothing else, a null one, is kept
    on a contribution, at `k_se` 0.5 and 1.5."""
    rng = np.random.default_rng(20261130)
    kept = {0.5: 0, 1.5: 0}
    draws = 400
    for _ in range(draws):
        lane = 15.0 + 120.0 * rng.standard_normal(250)
        at = int(rng.integers(250))
        best, card = lane.copy(), lane.copy()
        best[at] += 40.0 * rng.standard_normal()
        card[at] += 40.0 * rng.standard_normal()
        paired = planted(CONTRIBUTION, card).against(planted(CONTRIBUTION, best))
        assert paired is not None
        for k_se in kept:
            kept[k_se] += keep(by(*paired), {"min_delta": 0.0, "k_se": k_se}, 0, 40)
    return {k_se: n / draws for k_se, n in kept.items()}


def test_an_edit_that_moves_one_period_is_kept_on_its_sign_below_one_error_and_never_above() -> (
    None
):
    """A difference held in one period is about one of its own errors whatever its size, so a
    bar under one error keeps such an edit about half the time — whenever it moved the
    session up — and a bar much over one never does. `1 − Φ(k_se)` holds for a change spread
    over many periods, and the documentation says which."""
    rates = one_period_rates()
    assert 0.4 < rates[0.5] < 0.6
    assert rates[1.5] == 0.0
