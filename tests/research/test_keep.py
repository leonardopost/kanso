"""The keep rule: a strict improvement over a noise floor on the error of the difference,
doubled for a bigger file."""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import cache
from statistics import NormalDist

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from kanso.criteria.library import objectives
from kanso.criteria.run import CardRun, Trade, midnight_ns
from kanso.research.keep import (
    COMPLEXITY_FACTOR,
    RESOLUTION,
    UNMEASURED,
    UNPAIRED,
    UNREAD,
    Against,
    compared,
    false_keep,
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


def test_a_difference_that_is_rounding_is_no_improvement_whatever_the_bar() -> None:
    """Equal includes one number computed twice: a difference within `RESOLUTION` of the
    comparison's scale is never a keep, even on an error of zero and `min_delta` 0."""
    tied = Against("b" * 64, 1e-16, 0.0, scale=1.0)
    assert tied.tied and not keep(tied, PARAMS, grew=0, max_lines=40)
    assert tied.payload()["tied"] is True
    apart = Against("b" * 64, 2 * RESOLUTION, 0.0, scale=1.0)
    assert not apart.tied and keep(apart, PARAMS, grew=0, max_lines=40)
    assert "tied" not in apart.payload()


def test_an_error_that_is_not_a_number_never_keeps() -> None:
    """`max(min_delta, nan)` is `min_delta`, so a bar on a NaN error would keep any gain."""
    assert not keep(by(1e6, math.nan), PARAMS, grew=0, max_lines=40)


def test_k_se_states_the_rate_a_change_worth_nothing_is_kept_at() -> None:
    assert false_keep(1.0) == 1 - NormalDist().cdf(1.0)
    assert round(false_keep(2.0), 4) == 0.0228


# --- what the rule keeps, on kanso's own arithmetic, through what the loop calls -------------

SESSIONS = tuple(
    day for day in (date(2024, 1, 1) + timedelta(days=i) for i in range(366)) if day.weekday() < 5
)[:250]
ENDS = tuple(midnight_ns(day) + 21 * 3_600 * 10**9 for day in SESSIONS)
CAPITAL = 100_000.0
CONTRIBUTION = ObjectiveRef.model_validate({"id": "wf_contribution_bps", "params": PARAMS})
VS_HOLD = ObjectiveRef.model_validate({"id": "wf_sharpe_vs_hold", "params": PARAMS})
SHARPE = ObjectiveRef.model_validate({"id": "wf_sharpe_net", "params": PARAMS})
EDGE = ObjectiveRef.model_validate({"id": "net_edge_bps", "params": PARAMS})
K_SE = (0.5, 1.0, 2.0)
DRAWS = 600
PHI = NormalDist().cdf


def run_of(bps: np.ndarray, trades: tuple[Trade, ...] = (), *, room: bool = False) -> CardRun:
    """A run earning `bps` of the capital each of 250 weekday sessions, or with `room` of the
    lesser of the capital and its equity, the room an entry kanso sizes is sized off."""
    equity, returns = CAPITAL, []
    for x in bps:
        returns.append(float(x) * (min(CAPITAL, equity) if room else CAPITAL) / 10_000.0)
        equity += returns[-1]
    return CardRun(
        window=(SESSIONS[0], SESSIONS[-1]),
        period="1d",
        period_ends_ns=ENDS,
        returns=tuple(returns),
        equity=tuple(CAPITAL + total for total in np.cumsum(returns)),
        trades=trades,
        fills=(),
        capital=CAPITAL,
        currency="USD",
        venue_model={},
    )


def planted(
    ref: ObjectiveRef, bps: np.ndarray, hold: CardRun | None = None, *, room: bool = False
) -> Measurement:
    """A card earning `bps` a session, of its room where `room`, over four folds, beside
    `hold` where it has one."""
    return Measurement(ref, 4, run_of(bps, room=room), None, hold, criteria_version="planted")


def judge(best: Measurement, card: Measurement, *, floored: bool = False) -> Against:
    """`card` compared with `best` exactly as the loop compares a card with its run's best."""
    best_metric, _ = best.compute()
    metric, se = card.compute()
    return compared("b" * 64, best_metric, best, card, metric, se, floored=floored)


def kept_at(against: Against, k_se: float) -> bool:
    return keep(against, {"min_delta": 0.0, "k_se": k_se}, 0, 40)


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
    better than either number. `nothing` is the candidate with nothing in its edit: no better
    than the best, so the rate it is kept at is the rule's false keep. `refined` is the same
    candidate a true 3 bp a day better. `unrelated` is an independent strategy as good as the
    best, whose difference is known less well than either. Beside the rates, the spread of
    `nothing`'s differences across draws — the error the rule's `se` claims — and the mean
    `se` it reported, and `refined`'s mean difference."""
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
            against = judge(best, planted(ref, bps, hold))
            assert against.unpaired is None
            if name == "nothing":
                nothing.append(against.difference)
                reported.append(against.se)
            if name == "refined":
                refined.append(against.difference)
            for k_se in K_SE:
                kept[name][k_se] += kept_at(against, k_se)
    return Planted(
        {name: {k: n / DRAWS for k, n in counts.items()} for name, counts in kept.items()},
        float(np.std(nothing)),
        float(np.mean(reported)),
        float(np.mean(refined)),
    )


def near(rate: float, expected: float) -> bool:
    """Whether a rate over `DRAWS` draws is within three binomial errors of `expected`: at
    `k_se` 2 that excludes none, where a bar floored by the card's own error keeps."""
    return abs(rate - expected) <= 3 * (expected * (1 - expected) / DRAWS) ** 0.5 + 1e-9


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
                assert near(rates[k_se], false_keep(k_se)), (objective, name, k_se, rates)
        assert found.rates["nothing"][2.0] > 0.0, "a floored bar keeps none at 2"


def test_a_true_step_is_kept_as_often_as_its_size_in_errors_of_the_difference_says() -> None:
    """A refinement truly 3 bp a day better — two errors of its difference, under half an
    error of either card's own — is kept `Φ(z − k_se)` of the time, `z` its difference over
    the spread differences have: about 0.93, 0.84 and 0.50 at `k_se` 0.5, 1 and 2. On the
    card's own error it was kept about a quarter of the time at 0.5 and almost never at 1."""
    for objective in OBJECTIVES:
        found = planted_rates(objective)
        z = found.step / found.spread
        rates = found.rates["refined"]
        for k_se in K_SE:
            assert near(rates[k_se], PHI(z - k_se)), (objective, k_se, z, rates)
        assert rates[1.0] > 0.75


def test_a_pin_from_before_the_paired_rule_is_judged_on_the_larger_error() -> None:
    """A hypothesis pinned before the bar was struck on the difference chose its `k_se` for
    the larger of the two errors, and is judged on it: the refinement the paired bar keeps at
    `k_se` 1 is not kept, and the comparison says which rule judged it."""
    rng = np.random.default_rng(1)
    lane = 15.0 + 120.0 * rng.standard_normal(250)
    edits = 1.5 * (250 / 2) ** 0.5 * rng.standard_normal((2, 250))
    best = planted(CONTRIBUTION, lane + edits[0])
    card = planted(CONTRIBUTION, lane + 6.0 + edits[1])
    paired, floored = judge(best, card), judge(best, card, floored=True)
    _, own = card.compute()
    assert paired.se < 0.5 * own and floored.se == own
    assert kept_at(paired, 1.0) and not kept_at(floored, 1.0)
    assert floored.payload()["floored"] is True and "floored" not in paired.payload()


def test_a_best_with_nothing_to_pair_is_compared_on_the_card_s_own_error() -> None:
    rng = np.random.default_rng(2)
    best = planted(CONTRIBUTION, 15.0 + 120.0 * rng.standard_normal(250))
    card = planted(CONTRIBUTION, 15.0 + 120.0 * rng.standard_normal(250))
    metric, own = card.compute()
    best_metric, _ = best.compute()
    unmeasured = compared("b" * 64, best_metric, None, card, metric, own)
    assert (unmeasured.se, unmeasured.unpaired) == (own, UNMEASURED)
    other = Measurement(SHARPE, 4, best.run, criteria_version="planted")
    unpaired = compared("b" * 64, best_metric, other, card, metric, own)
    assert (unpaired.se, unpaired.unpaired) == (own, UNPAIRED)
    assert unpaired.difference == metric - best_metric


def rescaled(ref: ObjectiveRef, rng: np.random.Generator) -> tuple[Measurement, Measurement]:
    """A best and the same strategy at 1.01 to 3 times its size: scored by `ref`, which a
    scale does not move, the same number computed twice. Over a hold, the size is a fraction
    of the room, as kanso sizes an entry; a fixed size is
    `test_a_fixed_size_rescaled_below_its_capital_is_told_from_the_best_over_a_hold`."""
    scale = float(rng.uniform(1.01, 3.0))
    hold = run_of(4.0 + 100.0 * rng.standard_normal(250)) if ref is VS_HOLD else None
    if ref is not EDGE:
        bps = 15.0 + 120.0 * rng.standard_normal(250)
        room = ref is VS_HOLD
        return planted(ref, bps, hold, room=room), planted(ref, bps * scale, hold, room=room)
    spec = [
        (end, float(rng.uniform(50, 150)), float(30 * rng.standard_normal()))
        for end in ENDS
        for _ in range(int(rng.integers(3, 8)))
    ]

    def sized(size: float) -> Measurement:
        trades = tuple(
            Trade(
                end - 3_600 * 10**9,
                end - 60 * 10**9,
                "X.SIM",
                37 * size,
                px,
                px,
                37 * size * px * bps / 10_000,
                0.0,
                (),
            )
            for end, px, bps in spec
        )
        daily = np.zeros(250)
        for trade in trades:
            daily[min(bisect_left(ENDS, trade.closed_ns), 249)] += trade.pnl_net
        return Measurement(
            ref, 4, run_of(daily * 10_000 / CAPITAL, trades), criteria_version="planted"
        )

    return sized(1.0), sized(scale)


def test_a_rescaled_best_is_a_tie_under_an_objective_a_scale_does_not_move() -> None:
    """A Sharpe, a Sharpe over a hold and a per-trade edge score a strategy at twice its size
    what they scored it at once, to the last few bits, and the error of the difference rounds
    to zero or near it: none of them is a keep at `min_delta` 0 and any `k_se`, where the
    bar on the difference alone kept about three in ten."""
    rng = np.random.default_rng(3)
    for ref in (SHARPE, VS_HOLD, EDGE):
        for _ in range(40):
            best, card = rescaled(ref, rng)
            against = judge(best, card)
            assert abs(against.difference) < 1e-12, ref.id
            assert not kept_at(against, 0.5), (ref.id, against)


def test_a_fixed_size_rescaled_below_its_capital_is_told_from_the_best_over_a_hold() -> None:
    """The known limitation of reading a strategy on its room. A strategy that asks for a
    fixed quantity or notional and is rescaled earns the same multiple of its best's currency
    changes; while its equity is at or above the capital its room is the capital and the two
    read one Sharpe, but below it each is read on its own equity, the larger book's further
    down, so it reads a Sharpe of its own. Scored without a hold, in the currency, the same
    pair ties."""
    rng = np.random.default_rng(3)
    bps = 15.0 + 120.0 * rng.standard_normal(250)
    bps[:20] = -abs(bps[:20])
    hold = run_of(4.0 + 100.0 * rng.standard_normal(250))
    over = judge(planted(VS_HOLD, bps, hold), planted(VS_HOLD, bps * 2.0, hold))
    alone = judge(planted(SHARPE, bps), planted(SHARPE, bps * 2.0))
    assert run_of(bps).equity[19] < CAPITAL
    assert not over.tied and abs(over.difference) > 1e-6
    assert alone.tied and abs(alone.difference) < 1e-12


def test_a_zero_error_of_the_difference_is_judged_on_the_card_s_own() -> None:
    """Two runs that never differed have an error of the difference of zero — a
    contribution's exactly, a Sharpe's to rounding — which says nothing varied: the card's
    own error is the one there is where it reads zero, and the difference is a tie either
    way."""
    rng = np.random.default_rng(4)
    bps = 15.0 + 120.0 * rng.standard_normal(250)
    for ref in (CONTRIBUTION, SHARPE):
        best = planted(ref, bps)
        against = judge(best, replace(best))
        _, own = best.compute()
        assert against.tied and not kept_at(against, 0.5), ref.id
        if ref is CONTRIBUTION:
            assert (against.se, against.unpaired) == (own, UNREAD)


@cache
def serial_ratios() -> dict[str, float]:
    """The error the rule reports over the spread the difference has, where each card's edit
    follows an AR(1) at 0.5 from one session to the next: a contribution's and a Sharpe's,
    and beside them what `marginal_wf_sharpe` reports as its own error for the same pairs."""
    found: dict[str, float] = {}
    marginal = objectives()["marginal_wf_sharpe"]
    owns: list[float] = []
    for ref in (CONTRIBUTION, SHARPE):
        rng = np.random.default_rng(7)
        differences, errors = [], []
        for _ in range(300):
            lane = 15.0 + 120.0 * rng.standard_normal(250)
            edits = np.empty((2, 250))
            shocks = rng.standard_normal((2, 250))
            edits[:, 0] = shocks[:, 0]
            for day in range(1, 250):
                edits[:, day] = 0.5 * edits[:, day - 1] + 0.75**0.5 * shocks[:, day]
            best, card = planted(ref, lane + 20 * edits[0]), planted(ref, lane + 20 * edits[1])
            against = judge(best, card)
            differences.append(against.difference)
            errors.append(against.se)
            if ref is SHARPE:
                owns.append(marginal.compute(card.run, 4, best.run)[1])
        found[ref.id] = float(np.mean(errors)) / float(np.std(differences))
        if ref is SHARPE:
            found[marginal.id] = float(np.mean(owns)) / float(np.std(differences))
    return found


def test_a_sharpe_difference_is_widened_for_its_own_serial_correlation() -> None:
    """A Sharpe pair is widened by the factor of the difference's own influence as well as
    each run's, as a contribution's is by its differences': with the edits persisting from
    one session to the next and the runs' shared noise not, it reads what the contribution
    reads — about 0.83 of the spread, Newey–West's short lag at 250 sessions — where each
    run's factor alone left it at 0.59. Only the keep rule's difference of two cards is
    widened so: an objective's own error, a marginal Sharpe's here, is read as it was."""
    ratios = serial_ratios()
    assert 0.75 < ratios[SHARPE.id] < 1.0, ratios
    assert abs(ratios[SHARPE.id] - ratios[CONTRIBUTION.id]) < 0.08, ratios
    assert ratios["marginal_wf_sharpe"] < 0.7, ratios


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
        against = judge(planted(CONTRIBUTION, best), planted(CONTRIBUTION, card))
        for k_se in kept:
            kept[k_se] += kept_at(against, k_se)
    return {k_se: n / draws for k_se, n in kept.items()}


def test_an_edit_that_moves_one_period_is_kept_on_its_sign_under_one_error_never_above() -> None:
    """A difference held in one period is about one of its own errors whatever its size, so a
    bar under one error keeps such an edit about half the time — whenever it moved the
    session up — and a bar much over one never does. `1 − Φ(k_se)` holds for a change spread
    over many periods, and the documentation says which."""
    rates = one_period_rates()
    assert 0.4 < rates[0.5] < 0.6
    assert rates[1.5] == 0.0
