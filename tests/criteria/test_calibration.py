"""A forecast's calibration reading and its hold-out p, on samples with known answers and on
seeded simulated windows.

What is under test first is the arithmetic: each functional's identification function, its
`z` at the worst factor over its lags and its relative gap; Holm's step-down, by hand; the fail
rule, which needs a horizon both rejected and material; the event floor, which counts the rarer
outcome; a reading that skipped every horizon, which fails; and the readings reported and never
judged.
Then the hold-out's ladder: each Newey–West entry widened by the larger of its Bartlett factor
and the two persistence readings, each block held to a quarter of the origins, the bootstrap's p
counted as `(1 + #{t* ≥ t}) / (R + 1)` over draws widened for persistence, and the worst entry
taken.

Then the rates, on seeded windows at the size the design reads: how often the reading fails a
calibrated forecaster whose horizons overlap, at 3,265 origins, read at the ladder the gate reads
and at its first lag alone — the ladder holding the level where errors persist past that lag and
the lag alone not — and how often it passes one miscalibrated by twice its `max_gap`; that a
calibrated mean of a positive target is not refused
as the sample grows, which a log-scale test would refuse; and how often the hold-out p passes a
forecaster no better than its naive, over 150 to 250 origins whose loss differentials persist
and have heavy tails. Each rate is held within three of its draws' errors of the count the suite
measured at its seed — a band as wide as the draws are few, which a count of two of 250 leaves
from nought to six, so a change that moves a rate by less passes; what the rates rest on is held
by hand above, and the rates the gates bound are held within three errors of their level too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from math import erfc, sqrt
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.criteria import calibration
from kanso.criteria.calibration import (
    EVENT_FLOOR,
    MIN_ATTAINABLE_P,
    SIZE_WINDOWS,
    SIZES,
    Decile,
    holdout,
    holm,
    holm_adjusted,
    judge,
    mincer_zarnowitz,
    reading,
    recalibration,
    reliability,
    size_at,
    sized,
)
from kanso.criteria.library import catalogue
from kanso.criteria.quantities import long_run_factor, mean, variance
from kanso.criteria.reality import (
    Layout,
    Persistence,
    block_length,
    layout,
    long_run_readings,
    measure,
    persistence,
    stationary,
)
from kanso.criteria.skill import ladder
from kanso.errors import ValidationError
from kanso.forecast.losses import LOSSES
from tests.criteria.test_reality import (
    Forecast,
    a_forecast_grid,
    a_reading,
    origins,
    persisting,
)

_NORMAL = NormalDist()

# --- Holm -------------------------------------------------------------------------------------


def test_holm_steps_down_from_the_smallest_p() -> None:
    """At 0.05 over four horizons the smallest p is held to 0.0125, the next to 0.0167, the next
    to 0.025: 0.001 and 0.012 are rejected and 0.04 is not — though it is under 0.05 — so 0.3 is
    not either; three ps of 0.02 are each under 0.05 and none is under 0.0167, so none is; ties
    at a bound are rejected in the order given; and an empty family rejects nothing."""
    assert holm([0.001, 0.04, 0.012, 0.3], 0.05) == (True, False, True, False)
    assert holm([0.04, 0.001, 0.02], 0.05) == (True, True, True)
    assert holm([0.02, 0.02, 0.02], 0.05) == (False, False, False)
    assert holm([0.0125] * 4, 0.05) == (True, True, True, True)
    assert holm([0.5, 0.0125, 0.0125, 0.0125], 0.05) == (False, True, True, True)
    assert holm([], 0.05) == ()


def test_holm_s_adjusted_p_is_the_p_times_the_family_not_yet_rejected() -> None:
    """By hand over a family of five whose other two members recorded no p: the smallest times
    five, the next times four, the third times three but no less than the second's; capped at
    one, and in the order given."""
    assert holm_adjusted([0.012, 0.001, 0.015], 5) == pytest.approx((0.048, 0.005, 0.048))
    assert holm_adjusted([0.3, 0.02], 5) == pytest.approx((1.0, 0.1))
    assert holm_adjusted([0.04], 1) == (0.04,)
    assert holm_adjusted([], 3) == ()


THOUSANDTHS = st.integers(1, 1000).map(lambda count: count / 1000)
"""A p as the hold-out reads one: a count of a thousand."""


@given(
    p=st.lists(THOUSANDTHS, min_size=1, max_size=8),
    unknown=st.integers(0, 4),
    level=st.integers(0, 999).map(lambda count: (count + 0.5) / 1000),
)
def test_an_adjusted_p_is_never_under_its_p_and_rejects_what_holm_does(
    p: list[float], unknown: int, level: float
) -> None:
    """Over a family with `unknown` members that recorded none, counted as the largest: an
    adjusted p is at least its p and at most one, orders as the p's do, and is at most a level
    exactly where `holm` rejects the hypothesis at it — at levels below one, since an adjusted p
    is held to one, and that no product of a p and a count lands on, where the two divisions round
    apart."""
    adjusted = holm_adjusted(p, len(p) + unknown)

    assert all(raw <= found <= 1.0 for raw, found in zip(p, adjusted, strict=True))
    ordered = [found for _, found in sorted(zip(p, adjusted, strict=True))]
    assert ordered == sorted(ordered)
    assert [found <= level for found in adjusted] == list(
        holm([*p, *[1.0] * unknown], level)[: len(p)]
    )


@given(
    p=st.lists(THOUSANDTHS, min_size=1, max_size=8),
    known=st.integers(1, 8),
    spare=st.integers(0, 3),
)
def test_an_adjusted_p_never_rises_as_more_of_its_family_certifies(
    p: list[float], known: int, spare: int
) -> None:
    """The p a member is shown while others have certified nothing is no less than the one it is
    shown once they have, whatever they certify at."""
    size = len(p) + spare
    before = holm_adjusted(p[:known], size)
    after = holm_adjusted(p, size)[: len(before)]
    assert all(late <= early + 1e-12 for late, early in zip(after, before, strict=True))


# --- the reading, by hand ---------------------------------------------------------------------


def by_hand(v: Any, lag: int) -> tuple[float, float]:
    """`z` and its two-sided `p` for an identification series `v` at `lag`, written out."""
    values = [float(x) for x in v]
    z = mean(values) / sqrt(variance(values) * long_run_factor(values, (lag,)) / len(values))
    return z, erfc(abs(z) / sqrt(2))


def test_each_functional_is_read_by_its_identification_and_its_gap() -> None:
    """A mean on real support reads `y − f` over the mean absolute outcome, a mean on positive
    support `y/f − 1` as it is, a quantile `1{y < f} − τ` over the lesser of τ and its complement,
    and a probability `y − p` over the lesser of the event rate and its complement; each `z` is
    the mean over its error at the declared lag, and each `p` two-sided."""
    rng = np.random.default_rng(1)
    y = rng.standard_normal((400, 2)) + 1.0
    f = np.full((400, 2), 0.9)
    real = reading(y, f, (1, 2), "mean", "real", None, (6,), 0.05, 0.1)
    for at, horizon in enumerate(real.horizons):
        v = y[:, at] - f[:, at]
        assert (horizon.horizon, horizon.origins) == ((1, 2)[at], 400)
        assert horizon.mean == pytest.approx(v.mean(), rel=1e-12)
        assert (horizon.z, horizon.p) == pytest.approx(by_hand(v, 6), rel=1e-12)
        assert horizon.gap == pytest.approx(abs(v.mean()) / np.abs(y[:, at]).mean(), rel=1e-12)
        assert horizon.rarer is None and horizon.skipped is None and horizon.outside == 0

    y = np.exp(rng.standard_normal((400, 1)) * 0.5)
    f = np.full((400, 1), 1.2)
    (positive,) = reading(y, f, (3,), "mean", "positive", None, (4,), 0.05, 0.1).horizons
    v = y[:, 0] / 1.2 - 1.0
    assert (positive.z, positive.p) == pytest.approx(by_hand(v, 4), rel=1e-12)
    assert positive.gap == pytest.approx(abs(v.mean()), rel=1e-12)

    y = rng.standard_normal((400, 1))
    f = np.full((400, 1), -1.5)
    (quantile,) = reading(y, f, (1,), "quantile", "real", 0.95, (4,), 0.05, 0.1).horizons
    hits = int((y[:, 0] < -1.5).sum())
    v = (y[:, 0] < -1.5) - 0.95
    assert quantile.rarer == min(hits, 400 - hits)
    assert (quantile.z, quantile.p) == pytest.approx(by_hand(v, 4), rel=1e-12)
    assert quantile.gap == pytest.approx(abs(v.mean()) / 0.05, rel=1e-12)

    y = (rng.random((400, 1)) < 0.8).astype(float)
    f = np.full((400, 1), 0.7)
    (probability,) = reading(y, f, (1,), "probability", "binary", None, (4,), 0.05, 0.1).horizons
    events = int(y.sum())
    assert probability.rarer == 400 - events
    assert (probability.z, probability.p) == pytest.approx(by_hand(y[:, 0] - 0.7, 4), rel=1e-12)
    assert probability.gap == pytest.approx(abs(events / 400 - 0.7) / (1 - events / 400))


def test_a_horizon_is_read_at_the_worst_factor_over_its_lags() -> None:
    """Given a ladder of lags, each horizon's error is widened by the largest long-run factor its
    lags read, never by less than its first lag's: its `z` is the least in size of the ones each
    lag reads alone, and its `p` the largest."""
    rng = np.random.default_rng(4)
    y = (persisting(rng, 0.8, (600,), 0.0) + 1.0)[:, None]
    f = np.full_like(y, 0.9)
    lags = (2, 8, 30)
    (laddered,) = reading(y, f, (1,), "mean", "real", None, lags, 0.05, 0.1).horizons
    values = (y[:, 0] - f[:, 0]).tolist()
    factor = long_run_factor(values, lags)
    assert factor == max(long_run_factor(values, (lag,)) for lag in lags) > 1.0
    assert laddered.z == pytest.approx(
        mean(values) / sqrt(variance(values) * factor / len(values)), rel=1e-12
    )
    alone = [
        reading(y, f, (1,), "mean", "real", None, (lag,), 0.05, 0.1).horizons[0] for lag in lags
    ]
    assert laddered.p == max(one.p for one in alone) > alone[0].p


def test_an_identification_that_does_not_vary_reads_a_certain_answer() -> None:
    """A forecast equal to its outcome everywhere reads `z` nought and `p` one; one off it by a
    constant reads an infinite `z` and `p` nought; and outcomes that are all nought give the gap of
    a mean on real support nought where the forecast is right and infinity where it is not."""
    y = np.zeros((50, 1))
    (exact,) = reading(y, y, (1,), "mean", "real", None, (4,), 0.05, 0.1).horizons
    assert (exact.z, exact.p, exact.gap) == (0.0, 1.0, 0.0)
    off = reading(y, y + 0.5, (1,), "mean", "real", None, (4,), 0.05, 0.1)
    assert (off.horizons[0].z, off.horizons[0].p, off.horizons[0].gap) == (
        -float("inf"),
        0.0,
        float("inf"),
    )
    assert not off.passed


def test_a_horizon_fails_only_where_it_is_rejected_and_its_gap_is_material() -> None:
    """A forecast 0.2 under outcomes near ten is rejected at any level, with a gap of 0.02, and
    passes under a `max_gap` of 0.05; outcomes alternating 3 and −1 against a forecast of nought
    have a gap of 0.5 and a `p` of 0.13 over ten origins, and pass; and a forecast of a positive
    mean 1.3 times under its outcomes is rejected with a gap of 0.3, and fails, the reason naming
    the horizon, its p and its gap."""
    y = np.random.default_rng(2).standard_normal((200, 1)) + 10.0
    immaterial = reading(y, y - 0.2, (1,), "mean", "real", None, (4,), 0.05, 0.05)
    assert immaterial.horizons[0].rejected and not immaterial.horizons[0].failed
    assert immaterial.horizons[0].gap == pytest.approx(0.2 / np.abs(y).mean())
    assert immaterial.passed
    y = np.asarray([[3.0], [-1.0]] * 5)
    unread = reading(y, np.zeros_like(y), (2,), "mean", "real", None, (2,), 0.05, 0.05)
    assert unread.horizons[0].gap == 0.5 and unread.horizons[0].p == pytest.approx(0.134, abs=1e-3)
    assert not unread.horizons[0].rejected and unread.passed
    y = np.exp(np.random.default_rng(3).standard_normal((200, 1)) * 0.3)
    failing = reading(y, y / 1.3, (4,), "mean", "positive", None, (4,), 0.05, 0.05)
    (horizon,) = failing.horizons
    assert horizon.rejected and horizon.failed and not failing.passed
    assert horizon.gap == pytest.approx(0.3)
    assert (
        failing.reason
        == "horizon 4: rejected under Holm at 0.05 (p 0) with a relative gap of 0.3, above 0.05"
    )


def a_quantile_window(hits: int, origins: int = 200) -> tuple[Any, Any]:
    """`origins` outcomes 0, 1, 2, … against a forecast `hits` above the first, so exactly `hits`
    outcomes fall under it."""
    y = np.arange(origins, dtype=np.float64)[:, None]
    return y, np.full_like(y, hits - 0.5)


def test_the_event_floor_counts_the_rarer_outcome() -> None:
    """A quantile horizon is skipped with fewer than fifteen of the rarer of its hits and its
    misses — the misses at τ 0.95, the hits at τ 0.05 — and a probability horizon with fewer
    than fifteen of the rarer of its events and non-events; at fifteen each is judged. A skipped
    horizon names itself and the count, passes, and is no member of Holm's family."""
    assert EVENT_FLOOR == 15
    for hits, tau, rarer in ((186, 0.95, 14), (185, 0.95, 15), (14, 0.05, 14), (15, 0.05, 15)):
        y, f = a_quantile_window(hits)
        (horizon,) = reading(y, f, (3,), "quantile", "real", tau, (4,), 0.05, 0.1).horizons
        assert horizon.rarer == rarer
        assert (horizon.skipped is None) == (rarer >= EVENT_FLOOR)
    (skipped,) = reading(
        *a_quantile_window(186), (3,), "quantile", "real", 0.95, (4,), 0.05, 0.1
    ).horizons
    assert (
        skipped.skipped
        == "horizon 3: 14 of the rarer of its hits and misses, under the floor of 15"
    )
    for events, rarer in ((14, 14), (186, 14), (15, 15), (185, 15)):
        y = (np.arange(200) < events).astype(np.float64)[:, None]
        (horizon,) = reading(
            y, np.full_like(y, 0.5), (2,), "probability", "binary", None, (4,), 0.05, 0.1
        ).horizons
        assert horizon.rarer == rarer
        assert horizon.skipped == (
            None
            if rarer >= EVENT_FLOOR
            else f"horizon 2: {rarer} of the rarer of its events and non-events, under the floor "
            "of 15"
        )


def test_a_skipped_horizon_passes_and_holm_judges_the_rest_alone() -> None:
    """Beside a skipped horizon whose forecast is right, so whose `p` is one, a horizon whose `z`
    is 2.1 at lag nought, so whose `p` lies between half the level and the level, is rejected —
    which it would not be in a family of two, where the smaller `p` is held to half the level —
    and fails, its gap being material; the skipped horizon is neither rejected nor failed, and
    the reason names it after the failure. The same horizons judged again at the level give the
    same reading, and at 0.01 pass."""
    y = (np.random.default_rng(4).random((3000, 1)) < 0.1).astype(np.float64)
    judged = np.full_like(y, y.mean() - 2.1 * y.std(ddof=1) / sqrt(3000))
    rare = (np.arange(3000) < 10).astype(np.float64)[:, None]
    found = reading(
        np.hstack([y, rare]),
        np.hstack([judged, np.full_like(rare, 10 / 3000)]),
        (1, 2),
        "probability",
        "binary",
        None,
        (0,),
        0.05,
        0.01,
    )
    first, second = found.horizons
    assert 0.025 < first.p < 0.05 and first.rejected and first.failed
    assert second.skipped is not None and second.p == pytest.approx(1.0)
    assert holm([first.p, second.p], 0.05) == (False, False)
    assert not second.rejected and not second.failed
    assert not found.passed
    assert found.reason == (
        f"horizon 1: rejected under Holm at 0.05 (p {first.p:.3g}) with a relative gap of "
        f"{first.gap:.3g}, above 0.01; horizon 2: 10 of the rarer of its events and non-events, "
        "under the floor of 15"
    )
    assert judge(found.horizons, "binary", 0.05, 0.01) == found
    stricter = judge(found.horizons, "binary", 0.01, 0.01)
    assert stricter.passed and not stricter.horizons[0].rejected
    assert stricter.reason == (
        "no horizon's calibration was rejected under Holm at 0.01 with a relative gap above "
        "0.01; horizon 2: 10 of the rarer of its events and non-events, under the floor of 15"
    )


def test_a_reading_that_skipped_every_horizon_fails() -> None:
    """A required reading that judged nothing does not pass: every horizon's rarer outcome under
    the floor, the reading fails and names each skip."""
    y, f = a_quantile_window(3)
    found = reading(
        np.hstack([y, y]), np.hstack([f, f]), (1, 5), "quantile", "real", 0.05, (4,), 0.05, 0.1
    )
    assert [horizon.skipped is not None for horizon in found.horizons] == [True, True]
    assert not found.passed
    assert found.reason == (
        "every horizon was skipped, and a reading that judged nothing does not pass: "
        "horizon 1: 3 of the rarer of its hits and misses, under the floor of 15; "
        "horizon 5: 3 of the rarer of its hits and misses, under the floor of 15"
    )
    passing = reading(
        np.hstack([y, y + 100.0]),
        np.hstack([f, np.full_like(f, 150.0)]),
        (1, 5),
        "quantile",
        "real",
        0.25,
        (4,),
        0.05,
        0.1,
    )
    assert passing.passed and passing.reason == (
        "no horizon's calibration was rejected under Holm at 0.05 with a relative gap above 0.1; "
        "horizon 1: 3 of the rarer of its hits and misses, under the floor of 15"
    )


def test_a_forecast_at_or_below_nought_of_a_positive_mean_is_read_by_its_difference() -> None:
    """`y/f − 1` identifies a mean only where every forecast is above nought, so a horizon of a
    mean on positive or nonnegative support with forecasts at or below it is read by `y − f`
    over the mean absolute outcome, as on real support, and judged by the rule every horizon is:
    three such forecasts among a hundred otherwise right pass, the reason naming the horizon,
    the support and the count, and the same three beside forecasts half the outcome fail as
    those forecasts would on real support. A mean on real support reads a forecast of any sign
    by `y − f` and counts none."""
    y = np.exp(np.random.default_rng(5).standard_normal((100, 2)))
    f = y.copy()
    f[:3, 1] = [0.0, -1.0, -2.0]
    for support in ("positive", "nonnegative"):
        found = reading(y, f, (1, 2), "mean", support, None, (4,), 0.05, 0.1)  # type: ignore[arg-type]
        kept, outside = found.horizons
        assert kept.p == 1.0 and kept.outside == 0 and not kept.failed
        v = y[:, 1] - f[:, 1]
        assert outside.outside == 3 and outside.mean == pytest.approx(v.mean(), rel=1e-12)
        assert (outside.z, outside.p) == pytest.approx(by_hand(v, 4), rel=1e-12)
        assert outside.gap == pytest.approx(abs(v.mean()) / np.abs(y[:, 1]).mean(), rel=1e-12)
        assert found.passed and found.reason == (
            "no horizon's calibration was rejected under Holm at 0.05 with a relative gap above "
            f"0.1; horizon 2: 3 forecast(s) at or below nought of a mean on {support} support, so "
            "read by y − f over the mean absolute outcome"
        )
    half = np.hstack([y[:, :1], np.where(f[:, 1:] > 0, f[:, 1:] / 2, f[:, 1:])])
    failing = reading(y, half, (1, 2), "mean", "positive", None, (4,), 0.05, 0.1)
    real = reading(y, half, (1, 2), "mean", "real", None, (4,), 0.05, 0.1)
    assert failing.horizons[1] == replace(real.horizons[1], outside=3)
    assert failing.horizons[1].failed and not failing.passed
    assert failing.reason.endswith(
        "horizon 2: 3 forecast(s) at or below nought of a mean on positive support, so read by "
        "y − f over the mean absolute outcome"
    )
    assert real.horizons[1].outside == 0 and real.reason.startswith("horizon 2: rejected")


def test_a_reading_refuses_what_it_cannot_read() -> None:
    """Outcomes and forecasts are origins by horizons, one column a horizon, at least one
    origin, and finite; a quantile is read at a level inside `(0, 1)`; and at one lag at least,
    each nought or more."""
    y = np.ones((10, 2))
    for outcomes, forecasts, horizons in (
        (y, y, (1,)),
        (y, y[:, :1], (1, 2)),
        (y[:, 0], y[:, 0], (1,)),
        (y[:0], y[:0], (1, 2)),
    ):
        with pytest.raises(ValidationError, match="calibration reads origins by horizons"):
            reading(outcomes, forecasts, horizons, "mean", "real", None, (4,), 0.05, 0.1)
    with pytest.raises(ValidationError, match="finite outcomes and forecasts only"):
        reading(
            y, np.where(np.eye(10, 2) > 0, np.nan, y), (1, 2), "mean", "real", None, (4,), 0.05, 0.1
        )
    for tau in (None, 0.0, 1.0, 1.5):
        with pytest.raises(ValidationError, match=rf"level inside \(0, 1\), not {tau}"):
            reading(y, y, (1, 2), "quantile", "real", tau, (4,), 0.05, 0.1)
    for lags in ((-1,), (10, -1), ()):
        with pytest.raises(
            ValidationError,
            match=re.escape(f"lags: {list(lags)} — calibration is read at one Newey–West lag"),
        ):
            reading(y, y, (1, 2), "mean", "real", None, lags, 0.05, 0.1)


# --- the readings reported and never judged --------------------------------------------------


def test_the_mincer_zarnowitz_regression_is_read_in_levels() -> None:
    """Outcomes on a line `2 + 3f` read intercept 2 and slope 3; a forecast that does not vary
    has no regression."""
    f = np.linspace(0.0, 1.0, 11)
    assert mincer_zarnowitz(2.0 + 3.0 * f, f) == pytest.approx((2.0, 3.0))
    assert mincer_zarnowitz(f, np.ones(11)) is None


def test_the_reliability_table_groups_origins_by_the_forecast_s_rank() -> None:
    """Twenty-five origins fall in ten groups of three and two by the forecast's rank, ties in
    origin order, each group's mean forecast beside its mean outcome — its share of hits for a
    quantile — and seven origins in seven groups."""
    f = np.asarray([5.0 - i % 5 for i in range(25)])
    y = np.arange(25, dtype=np.float64)
    table = reliability(y, f, "mean")
    assert [group.origins for group in table] == [3] * 5 + [2] * 5
    order = np.argsort(f, kind="stable")
    assert table[0] == Decile(3, 1.0, float(y[order[:3]].mean()))
    assert table[-1] == Decile(2, 5.0, float(y[order[-2:]].mean()))
    hits = reliability(y, np.full(25, 12.5), "quantile")
    assert [group.observed for group in hits] == [1.0] * 4 + [1 / 3] + [0.0] * 5
    assert len(reliability(y[:7], f[:7], "probability")) == 7


def test_the_logistic_recalibration_finds_the_slope_it_was_drawn_with() -> None:
    """Outcomes drawn at log-odds `0.3 + 0.5 logit(p)` over 200,000 origins read an intercept
    near 0.3 and a slope near 0.5, and outcomes drawn at the forecast read near nought and one.
    No fit exists, and none is reported, where the log-odds separate the events, where there is
    no event, where every origin is one, where a forecast is 0 or 1, or where the forecast does
    not vary."""
    rng = np.random.default_rng(6)
    p = rng.uniform(0.05, 0.95, 200_000)
    odds = np.log(p / (1 - p))
    drawn = (rng.random(200_000) < 1 / (1 + np.exp(-(0.3 + 0.5 * odds)))).astype(np.float64)
    assert recalibration(drawn, p) == pytest.approx((0.3, 0.5), abs=0.02)
    honest = (rng.random(200_000) < p).astype(np.float64)
    assert recalibration(honest, p) == pytest.approx((0.0, 1.0), abs=0.02)
    few = p[:200]
    assert recalibration((few > 0.5).astype(np.float64), few) is None
    assert recalibration(np.zeros(200), few) is None
    assert recalibration(np.ones(200), few) is None
    assert recalibration(honest[:3], [0.0, 0.5, 0.7]) is None
    assert recalibration(honest[:3], [1.0, 0.5, 0.7]) is None
    assert recalibration(honest[:200], np.full(200, 0.3)) is None


def test_the_descriptive_readings_are_reported_and_never_judged() -> None:
    """A mean forecast that is the outcome's mean plus noise of its own is calibrated, with a
    Mincer–Zarnowitz slope near nought, and passes; a probability forecast twice as extreme as
    the truth, calibrated on average, has a recalibration slope near a half and passes. Each
    reading carries its descriptive readings — a quantile's no regression and no recalibration,
    a mean's no recalibration — and the table."""
    rng = np.random.default_rng(7)
    y = rng.standard_normal((5_000, 1)) + 3.0
    f = 3.0 + rng.standard_normal((5_000, 1))
    found = reading(y, f, (1,), "mean", "real", None, (4,), 0.05, 0.01)
    (horizon,) = found.horizons
    assert found.passed and horizon.mincer_zarnowitz is not None
    assert abs(horizon.mincer_zarnowitz[1]) < 0.05
    assert horizon.recalibration is None and len(horizon.reliability) == 10
    truth = rng.uniform(-1.5, 1.5, (20_000, 1))
    events = (rng.random((20_000, 1)) < 1 / (1 + np.exp(-truth))).astype(np.float64)
    extreme = 1 / (1 + np.exp(-2.0 * truth))
    found = reading(events, extreme, (1,), "probability", "binary", None, (4,), 0.05, 0.1)
    (horizon,) = found.horizons
    assert found.passed and horizon.recalibration is not None
    assert horizon.recalibration[1] == pytest.approx(0.5, abs=0.05)
    assert horizon.mincer_zarnowitz is not None
    (quantile,) = reading(
        *a_quantile_window(20), (1,), "quantile", "real", 0.1, (4,), 0.05, 0.1
    ).horizons
    assert quantile.mincer_zarnowitz is None and quantile.recalibration is None


# --- the hold-out, by hand --------------------------------------------------------------------


def an_atom(rng: np.random.Generator, periods: int, phi: float, centre: float = 0.0) -> Any:
    """A linearised atom over `periods` origins: `centre` plus noise of spread one persisting as
    an AR(1) at `phi`."""
    return centre + persisting(rng, phi, (periods,), 0.0)


def a_grid(periods: int, short: float = 0.0) -> Layout:
    """`periods` origins a day apart in four folds, the second lacking `short` of its days."""
    grid = layout(origins(periods, 4, short), 4)
    assert grid is not None
    return grid


def test_a_hold_out_s_skill_is_its_weighted_mean_and_its_error_the_first_lag_s() -> None:
    """On folds of 89, 36, 89 and 86 origins the skill is the atom's mean weighted `1/(F·n_k)`
    and its error the skill statistic's read at the first lag of the ladder alone."""
    grid = a_grid(300, short=0.6)
    assert grid.counts == (89, 36, 89, 86)
    atom = an_atom(np.random.default_rng(8), 300, 0.5, 0.1)
    found = holdout(atom, grid, (10, 9, 18), (7,), seed=1, resamples=99)
    weights = 1.0 / (4 * np.asarray(grid.counts, dtype=np.float64)[np.asarray(grid.folds)])
    assert found.skill == pytest.approx(float(weights @ atom), rel=1e-12)
    _, error = measure("skill", atom[None, None, :], None, replace(grid, lags=(10,)))
    assert found.error == float(error[0])


def test_each_lag_s_error_is_widened_by_the_larger_of_its_factor_and_the_readings() -> None:
    """Each Newey–West entry's factor is the largest of the Bartlett factor of the influence at
    its lag and the influence's two long-run readings, and its `p` is `1 − Φ(skill / SE)` at that
    factor: over 250 origins of an atom persisting at 0.9, the readings widen the first lag's
    error well past its own Bartlett factor."""
    grid = a_grid(250, short=0.4)
    atom = an_atom(np.random.default_rng(9), 250, 0.9, 0.3)
    found = holdout(atom, grid, (1, 10, 60), (7,), seed=2, resamples=99)
    influence = (atom - found.skill).tolist()
    flat_top, model = (float(each) for each in long_run_readings(atom - found.skill))
    inverse = sum(1.0 / count for count in grid.counts)
    lags = [entry for entry in found.entries if entry.kind == "lag"]
    assert [entry.length for entry in lags] == [1, 10, 60]
    for entry in lags:
        factor = max(long_run_factor(influence, (entry.length,)), flat_top, model)
        assert entry.factor == pytest.approx(factor, rel=1e-12)
        error = sqrt(variance(influence) * factor * inverse) / 4
        assert entry.p == pytest.approx(1.0 - _NORMAL.cdf(found.skill / error), rel=1e-9)
    assert lags[0].factor > 3 * long_run_factor(influence, (1,))


def test_a_block_is_held_to_a_quarter_of_the_origins_and_the_p_is_the_worst_entry() -> None:
    """Blocks of 6, 1,000 and one over 100 origins are drawn at 6, 25 and 1, and a block of two
    over three origins at one; the entries come lags first, then blocks, in the order given; and
    the hold-out's `p` is the largest of them."""
    atom = an_atom(np.random.default_rng(10), 100, 0.3, 0.05)
    found = holdout(atom, a_grid(100), (5, 3), (6, 1000, 1), seed=3, resamples=99)
    assert [(entry.kind, entry.length) for entry in found.entries] == [
        ("lag", 5),
        ("lag", 3),
        ("block", 6),
        ("block", 25),
        ("block", 1),
    ]
    assert found.p == max(entry.p for entry in found.entries)
    assert all(entry.factor >= 1.0 for entry in found.entries)
    few = layout(origins(3, 1), 1)
    assert few is not None
    assert holdout([0.3, 0.1, 0.2], few, (1,), (2,), seed=3, resamples=9).entries[-1].length == 1


def test_a_bootstrap_p_counts_the_draws_at_or_above_the_subject(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Drawn at four fixed sets of positions and with no widening, the block's `p` is one more
    than the count of draws whose recentred estimate over its own error at the first lag reaches
    the subject's `t`, over one more than the draws: the window itself (a deviation of nought,
    under the subject's `t`), one origin repeated (no error, so no `t`), the largest origins
    repeated (counted) and the smallest (not) — two in five."""
    grid = a_grid(40)
    atom = an_atom(np.random.default_rng(11), 40, 0.0, 0.4)
    order = np.argsort(atom)
    positions = [
        np.arange(40),
        np.zeros(40, dtype=np.intp),
        np.resize(order[-10:], 40),
        np.resize(order[:10], 40),
    ]
    drawn = iter(positions)
    monkeypatch.setattr(calibration, "stationary", lambda rng, periods, block: next(drawn))
    monkeypatch.setattr(Persistence, "widened", lambda self, deviations, positions: deviations)
    found = holdout(atom, grid, (3,), (2,), seed=4, resamples=4)
    first = replace(grid, lags=(3,))
    t = found.skill / found.error
    assert t > 0
    counted = 0
    for at in positions:
        estimate, error = measure("skill", atom[at][None, None, :], None, first)
        if float(error[0]) > 0:
            counted += (float(estimate[0]) - float(atom.mean())) / float(error[0]) >= t
    assert counted == 1
    assert found.entries[-1].p == (1 + counted) / 5 == 0.4


def test_a_skill_far_from_nought_reads_the_ends_of_every_entry() -> None:
    """An atom of mean one and spread a tenth reads a Newey–West `p` of nought and a bootstrap
    `p` of one in a thousand at every entry, so a hold-out `p` of a thousandth — the least a
    bootstrap of 999 draws reads, and a hundredth at 99 draws; its negative reads one throughout.
    Each block's factor is the square of the persistence widening of the atom at that block: a
    variance ratio, as each lag's factor is."""
    grid = a_grid(200)
    atom = an_atom(np.random.default_rng(12), 200, 0.5, 0.0) * 0.1 + 1.0
    found = holdout(atom, grid, (10, 14), (6, 12), seed=5)
    assert [entry.p for entry in found.entries] == [0.0, 0.0, 0.001, 0.001]
    assert found.p == 0.001
    for entry in found.entries[2:]:
        held = persistence("skill", atom[None, None, :], None, entry.length)
        assert entry.factor == held.common_widen**2 and held.common_widen > 1.0
    assert holdout(atom, grid, (10, 14), (6, 12), seed=5, resamples=99).p == 0.01
    assert holdout(-atom, grid, (10, 14), (6, 12), seed=5).p == 1.0


def test_a_bootstrap_p_counts_the_draws_widened_for_persistence() -> None:
    """Over 120 origins of an atom persisting at 0.9 each block's `p` is one more than the count
    of its seeded draws whose recentred estimate, widened for the persistence the blocks do not
    carry (`reality.persistence` at that block), over its own error at the first lag reaches the
    subject's `t`, over one more than the draws; the widening moves the count, so a hold-out that
    left it out would read another `p`."""
    grid = a_grid(120)
    atom = an_atom(np.random.default_rng(15), 120, 0.9, 0.12)
    found = holdout(atom, grid, (8, 11), (5, 10, 20), seed=9, resamples=199)
    first = replace(grid, lags=(8,))
    t = found.skill / found.error
    for entry in found.entries[2:]:
        rng = np.random.default_rng((9, entry.length))
        drawn = np.stack([stationary(rng, 120, entry.length) for _ in range(199)])
        estimates, errors = measure("skill", atom[drawn][:, None, :], None, first)
        deviations = (estimates - atom.mean())[:, None]
        held = persistence("skill", atom[None, None, :], None, entry.length)
        widened = held.widened(deviations, drawn)[:, 0]
        assert held.common_widen > 1.0 and bool((errors > 0).all())
        counted = int(np.count_nonzero(widened / errors >= t))
        assert entry.p == (1 + counted) / 200
        assert counted > int(np.count_nonzero(deviations[:, 0] / errors >= t))


def test_a_hold_out_reproduces_from_its_seed_and_each_block_draws_its_own() -> None:
    """The same atom and seed read the same hold-out to the last bit; another seed draws other
    resamples, so other bootstrap `p`s, and the same Newey–West ones."""
    grid = a_grid(150)
    atom = an_atom(np.random.default_rng(13), 150, 0.5, 0.15)
    once = holdout(atom, grid, (10, 9, 13), (6, 12, 24), seed=6)
    assert holdout(atom, grid, (10, 9, 13), (6, 12, 24), seed=6) == once
    other = holdout(atom, grid, (10, 9, 13), (6, 12, 24), seed=7)
    assert other.entries[:3] == once.entries[:3]
    assert [entry.p for entry in other.entries[3:]] != [entry.p for entry in once.entries[3:]]


def test_an_atom_that_does_not_vary_judges_nothing() -> None:
    """A forecaster equal to its naive everywhere has an atom of nought throughout, no error, and
    a `p` of one at every entry."""
    found = holdout(np.zeros(60), a_grid(60), (4, 8), (3, 6), seed=8)
    assert (found.skill, found.error, found.p) == (0.0, 0.0, 1.0)
    assert [(entry.length, entry.factor, entry.p) for entry in found.entries] == [
        (4, 1.0, 1.0),
        (8, 1.0, 1.0),
        (3, 1.0, 1.0),
        (6, 1.0, 1.0),
    ]


def test_a_hold_out_refuses_what_it_cannot_read() -> None:
    """One finite atom per origin of the grid, at a lag and a block at least, each lag nought or
    more and each block one or more — a block below one is refused as the reality check refuses
    one, where one beyond a quarter of the origins is drawn at a quarter."""
    grid = a_grid(60)
    atom = np.ones(60)
    for each, lags, blocks in (
        (atom[None, :], (4,), (3,)),
        (atom[:59], (4,), (3,)),
        (atom, (), (3,)),
        (atom, (4,), ()),
    ):
        with pytest.raises(ValidationError, match="a hold-out reads one atom per origin"):
            holdout(each, grid, lags, blocks, seed=1)
    for value in (np.nan, np.inf, -np.inf):
        with pytest.raises(ValidationError, match="a finite atom at every origin"):
            holdout(np.r_[value, atom[1:]], grid, (4,), (3,), seed=1)
    for lags, blocks in (((4, -1), (3,)), ((4,), (3, 0)), ((4,), (-2,))):
        with pytest.raises(ValidationError, match="lags of nought or more and blocks of one"):
            holdout(atom, grid, lags, blocks, seed=1)


# --- the rates: calibration at 3,265 origins --------------------------------------------------


TAU = 0.05
"""The quantile level the simulated quantile forecasters report."""

RATE = 0.1
"""The share of origins whose event the simulated probability forecasters forecast."""


@dataclass(frozen=True)
class Window:
    """One design of forecaster over `origins` scored origins at horizons one to `deepest`: the
    functional it reports — a mean of a positive target, a quantile at `TAU` or the probability of
    an event at `RATE` — whether it is informed, how far the latent its targets are read off
    persists (`phi`), and the relative gap it is miscalibrated by (`distort`)."""

    functional: str
    informed: bool = True
    phi: float = 0.9
    distort: float = 0.0
    origins: int = 3265
    deepest: int = 5


def windows(rng: np.random.Generator, design: Window, count: int) -> tuple[Any, Any]:
    """`count` windows of `design`'s outcomes and forecasts, windows by origins by horizons.

    A latent persists as a Gaussian AR(1) at `phi` of variance one, and the outcome at origin `t`
    and horizon `h` is read off `X = x_(t+1) + … + x_(t+h)`, of variance `v_h`, so each origin's
    horizons overlap the next origins' — a positive mean target `exp(0.9 X / √v_h)`, lognormal;
    a quantile target `X / √v_h`; the event `X / √v_h ≤ Φ⁻¹(RATE)`. An informed forecaster knows
    `x_t` and reports the functional of `X`'s law given it — normal, of mean `x_t Σ_j φ^j` and the
    rest of the variance — so its identification function is the noise of the `h` sessions to
    come, overlapping across `h − 1` origins and no more. An uninformed one reports the functional
    of `X`'s whole law: calibrated as well, its identification function persists as the latent
    does. Miscalibrated by `distort`, a forecaster's mean is that share under, its quantile's
    level that share over, and its probability that share under the true one, so the relative
    gap of each is `distort`."""
    sessions = design.origins + design.deepest
    x = np.empty((count, sessions))
    shocks = rng.standard_normal((count, sessions))
    x[:, 0] = shocks[:, 0]
    for session in range(1, sessions):
        x[:, session] = (
            design.phi * x[:, session - 1] + sqrt(1 - design.phi**2) * shocks[:, session]
        )
    summed = np.concatenate([np.zeros((count, 1)), np.cumsum(x, axis=1)], axis=1)
    t = np.arange(design.origins)
    shape = (count, design.origins, design.deepest)
    outcomes, forecasts = np.empty(shape), np.empty(shape)
    for at, h in enumerate(range(1, design.deepest + 1)):
        moved = summed[:, t + h + 1] - summed[:, t + 1]
        whole = h + 2 * sum((h - lag) * design.phi**lag for lag in range(1, h))
        loading = sum(design.phi**lag for lag in range(1, h + 1))
        centre = x[:, t] * loading if design.informed else np.zeros((count, design.origins))
        spread = sqrt(whole - loading**2) if design.informed else sqrt(whole)
        if design.functional == "mean":
            scale = 0.9 / sqrt(whole)
            outcomes[..., at] = np.exp(scale * moved)
            truth = np.exp(scale * centre + (scale * spread) ** 2 / 2)
            forecasts[..., at] = truth / (1 + design.distort)
        elif design.functional == "quantile":
            outcomes[..., at] = moved / sqrt(whole)
            level = _NORMAL.inv_cdf(TAU * (1 + design.distort))
            forecasts[..., at] = (centre + spread * level) / sqrt(whole)
        else:
            bar = _NORMAL.inv_cdf(RATE) * sqrt(whole)
            outcomes[..., at] = (moved <= bar).astype(np.float64)
            scaled = ((centre - bar) / (spread * sqrt(2))).ravel().tolist()
            truth = 0.5 * np.asarray([erfc(value) for value in scaled]).reshape(centre.shape)
            forecasts[..., at] = truth * (1 - design.distort)
    return outcomes, forecasts


LADDER = ladder(3265, 5)
"""The lags the gate reads a 3,265-origin window at a deepest horizon of five at — the ladder a
skill's error is read at, 10, 15 and 58."""

LAG_TEN = (10,)
"""The one lag beside it: ten, twice the deepest horizon, above the customary eight — the ladder's
first."""

Counts = dict[tuple[int, ...], tuple[int, int]]
"""How many windows a reading failed at `min_p` 0.05 and at 0.01, by the lags it was read at."""


def failures(design: Window, count: int, seed: int, max_gap: float) -> Counts:
    """How many of `count` seeded windows of `design` the reading fails at `min_p` 0.05 under
    `max_gap`, and at 0.01 where `max_gap` is nought, read at `LADDER` and, on the same windows,
    at `LAG_TEN`."""
    rng = np.random.default_rng(seed)
    support = {"mean": "positive", "quantile": "real", "probability": "binary"}[design.functional]
    tau = TAU if design.functional == "quantile" else None
    horizons = tuple(range(1, design.deepest + 1))
    found = {lags: [0, 0] for lags in (LADDER, LAG_TEN)}
    for start in range(0, count, 100):
        outcomes, forecasts = windows(rng, design, min(100, count - start))
        for y, f in zip(outcomes, forecasts, strict=True):
            for lags, counted in found.items():
                read = reading(y, f, horizons, design.functional, support, tau, lags, 0.05, max_gap)  # type: ignore[arg-type]
                counted[0] += not read.passed
                counted[1] += max_gap == 0.0 and not judge(read.horizons, support, 0.01, 0.0).passed  # type: ignore[arg-type]
    return {lags: (at_five, at_one) for lags, (at_five, at_one) in found.items()}


def near(count: int, stated: int, searches: int) -> bool:
    """Whether `count` of `searches` is within three of its draws' errors of the `stated` count the
    suite measured at its seed — the error at the stated rate, and never under one count — so a
    count moves off what the documentation states only where the arithmetic moved."""
    rate = stated / searches
    return abs(count - stated) <= max(3 * sqrt(searches * rate * (1 - rate)), 1.0)


def at_most(count: int, level: float, searches: int) -> bool:
    """Whether `count` of `searches` is no more than three of its draws' errors over `level`."""
    return count <= level * searches + 3 * sqrt(searches * level * (1 - level))


def as_stated(found: Counts, stated: Counts, searches: int) -> bool:
    """Whether every count is within three errors of the one stated for its lags."""
    return all(
        near(count, expected, searches)
        for lags in stated
        for count, expected in zip(found[lags], stated[lags], strict=True)
    )


OVERLAPPING: dict[Window, Counts] = {
    Window("mean"): {LADDER: (19, 5), LAG_TEN: (26, 6)},
    Window("quantile"): {LADDER: (38, 12), LAG_TEN: (49, 15)},
    Window("probability"): {LADDER: (36, 12), LAG_TEN: (38, 17)},
}
"""Informed forecasters at 3,265 origins and horizons one to five, the latent persisting at 0.9,
whose identification functions overlap across the horizons and persist no further: how many of
1,000 windows each the reading failed at `min_p` 0.05 and 0.01, `max_gap` nought, at seeds 0, 1
and 2, read at the ladder and at lag ten."""

OVERLAPPING_WINDOWS = 1_000


def test_the_reading_fails_a_calibrated_forecaster_whose_horizons_overlap_about_min_p() -> None:
    """Holm at `min_p` over five horizons whose identification functions overlap, read at the
    ladder, fails a calibrated forecaster at about `min_p`: 1.9%, 3.8% and 3.6% of windows at 0.05
    for a mean of a positive target, a five per cent quantile and a probability, and 0.5%, 1.2%
    and 1.2% at 0.01 — the last two over the level, within three of the draws' errors of it; at
    lag ten alone 2.6%, 4.9% and 3.8%, and 0.6%, 1.5% and 1.7%. With `max_gap` nought nothing but
    the test stands between such a forecaster and a failure, so this is the rate the gate's
    `min_p` bounds, and each is held within three errors of the level as well as of the count
    stated."""
    for index, (design, stated) in enumerate(OVERLAPPING.items()):
        found = failures(design, OVERLAPPING_WINDOWS, seed=index, max_gap=0.0)
        assert as_stated(found, stated, OVERLAPPING_WINDOWS), (design, found)
        for counts in found.values():
            for count, level in zip(counts, (0.05, 0.01), strict=True):
                assert at_most(count, level, OVERLAPPING_WINDOWS), found


PERSISTING: dict[Window, Counts] = {
    Window("mean", informed=False, phi=0.5): {LADDER: (9, 5), LAG_TEN: (12, 5)},
    Window("quantile", informed=False, phi=0.5): {LADDER: (19, 5), LAG_TEN: (22, 6)},
    Window("probability", informed=False, phi=0.5): {LADDER: (11, 1), LAG_TEN: (13, 2)},
    Window("mean", informed=False, phi=0.9): {LADDER: (13, 7), LAG_TEN: (29, 19)},
    Window("quantile", informed=False, phi=0.9): {LADDER: (23, 8), LAG_TEN: (41, 24)},
    Window("probability", informed=False, phi=0.9): {LADDER: (21, 10), LAG_TEN: (45, 26)},
}
"""Uninformed forecasters, calibrated as well, whose identification functions persist as the
latent does, at 0.5 and at 0.9: how many of 400 windows each the reading failed at `min_p` 0.05
and 0.01, `max_gap` nought, at seeds 3 to 8, read at the ladder and at lag ten."""

PERSISTING_WINDOWS = 400


def test_where_errors_persist_the_ladder_holds_the_level_one_lag_does_not() -> None:
    """Why the gate reads at the ladder. With the latent at 0.9 — past what a Bartlett window at
    lag ten recovers — lag ten alone failed 7.25%, 10.25% and 11.25% of windows at 0.05, two of
    them beyond three errors of the level, and the ladder 3.25%, 5.75% and 5.25%, each within
    them; at 0.01 the ladder failed 1.75%, 2.0% and 2.5% and lag ten 4.75%, 6.0% and 6.5%, so at
    that level the ladder still fails such a forecaster more often than it says. With the latent
    at 0.5, 2.25%, 4.75% and 2.75% at the ladder, 3.0%, 5.5% and 3.25% at lag ten."""
    beyond = 0
    for index, (design, stated) in enumerate(PERSISTING.items(), start=3):
        found = failures(design, PERSISTING_WINDOWS, seed=index, max_gap=0.0)
        assert as_stated(found, stated, PERSISTING_WINDOWS), (design, found)
        assert at_most(found[LADDER][0], 0.05, PERSISTING_WINDOWS), (design, found)
        assert found[LADDER][0] <= found[LAG_TEN][0], (design, found)
        beyond += not at_most(found[LAG_TEN][0], 0.05, PERSISTING_WINDOWS)
    assert beyond == 2


MISCALIBRATED: dict[Window, dict[float, dict[tuple[int, ...], int]]] = {
    Window("mean", distort=0.2): {0.1: {LADDER: 0, LAG_TEN: 0}},
    Window("quantile", distort=0.2): {0.1: {LADDER: 200, LAG_TEN: 189}},
    Window("probability", distort=0.2): {0.1: {LADDER: 43, LAG_TEN: 20}},
    Window("mean", distort=0.1): {0.05: {LADDER: 0, LAG_TEN: 0}},
    Window("quantile", distort=0.1): {0.05: {LADDER: 349, LAG_TEN: 341}},
    Window("probability", distort=0.1): {0.05: {LADDER: 275, LAG_TEN: 241}},
}
"""Informed forecasters miscalibrated by a relative gap of twice `max_gap` — 0.2 under 0.1, and
0.1 under 0.05 — at 3,265 origins: how many of 400 windows each the reading passed at `min_p`
0.05, at seeds 20 to 25, read at the ladder and at lag ten."""


def test_a_forecaster_miscalibrated_by_twice_max_gap_passes_as_often_as_stated() -> None:
    """The power `max_gap` and the ladder trade: at `min_p` 0.05 and `max_gap` 0.1, a forecaster
    whose mean is a sixth under a positive target's, whose five per cent quantile is hit six per
    cent of the time, or whose probability is a fifth under the truth passes 0%, 50% and 10.75%
    of windows read at the ladder, and 0%, 47.25% and 5% at lag ten; at 0.05 with the gap halved,
    0%, 87.25% and 68.75%, and 0%, 85.25% and 60.25%. A five per cent quantile's identification
    function is an indicator of a rare outcome, and a gap of a fifth of five per cent moves its
    mean by a hundredth over a spread of 0.24."""
    for index, (design, stated) in enumerate(MISCALIBRATED.items(), start=20):
        ((max_gap, passes),) = stated.items()
        found = failures(design, PERSISTING_WINDOWS, seed=index, max_gap=max_gap)
        for lags, expected in passes.items():
            passed = PERSISTING_WINDOWS - found[lags][0]
            assert near(passed, expected, PERSISTING_WINDOWS), (design, lags, passed)
        assert found[LADDER][0] <= found[LAG_TEN][0], (design, found)


def test_a_calibrated_mean_of_a_positive_target_is_not_refused_as_the_sample_grows() -> None:
    """Jensen's inequality, as a regression: a forecast of one of an outcome `exp(0.1 g −
    0.005)`, `g` standard normal, is its mean, and the reading — at the ladder's first lag for one
    horizon, 4, 6, 11 and 18 — refuses it in at most six of forty windows at each of 100, 1,000,
    10,000 and 100,000 origins (5, 3, 3 and 2 at this seed); the log of the same outcome has mean
    −0.005, so a test of the log of `y/f`, the one a log-scale Mincer–Zarnowitz regression makes,
    refuses the same forecaster more often as the sample grows (6, 12, 40 and 40), and every time
    from 10,000 origins."""
    rng = np.random.default_rng(14)
    refused_by_log = []
    for origins_n in (100, 1_000, 10_000, 100_000):
        lag = ladder(origins_n, 1)[0]
        refused = by_log = 0
        for _ in range(40):
            y = np.exp(0.1 * rng.standard_normal((origins_n, 1)) - 0.005)
            found = reading(y, np.ones_like(y), (1,), "mean", "positive", None, (lag,), 0.05, 0.0)
            refused += not found.passed
            by_log += by_hand(np.log(y[:, 0]), lag)[1] <= 0.05
        assert refused <= 6, (origins_n, refused)
        refused_by_log.append(by_log)
    assert [ladder(n, 1)[0] for n in (100, 1_000, 10_000, 100_000)] == [4, 6, 11, 18]
    assert refused_by_log == sorted(refused_by_log) and refused_by_log[2:] == [40, 40]
    assert refused_by_log[0] < 20, refused_by_log


# --- the rates: the hold-out over 150 to 250 origins ------------------------------------------


def atoms_of(y: Any, naive: Any, forecasts: Any, loss: str, tau: float | None, grid: Layout) -> Any:
    """Each forecaster's atom `z`, written out: at each origin, the mean over the horizons of its
    loss differential against the baseline — the library member least lossy on the window under
    the weights, as `skill_of` chooses it — over the baseline's weighted loss `c_h`."""
    scoring = LOSSES[loss]
    counts = np.asarray(grid.counts, dtype=np.float64)
    weights = 1.0 / (len(counts) * counts[np.asarray(grid.folds)])
    theirs = scoring(y[None], naive, tau)
    chosen = np.einsum("t,kth->kh", weights, theirs).argmin(axis=0)
    baseline = theirs[chosen, :, np.arange(y.shape[1])].T
    d = baseline[None] - scoring(y[None], forecasts, tau)
    return (d / (weights @ baseline)).mean(axis=-1)


def skill_of(
    y: Any, naive: Any, forecasts: Any, loss: str, tau: float | None, grid: Layout
) -> tuple[Any, Any, Any]:
    """Each forecaster's skill, its first-order influence and its linearised atom, written out.

    Every origin weighs `1 / (F · n_k)` for the `n_k` origins of its fold. At each horizon the
    baseline is the library member whose weighted loss is least on the window, ties to the
    first, and `c_h` its weighted loss; `d` is the baseline's loss less the forecaster's, `S_h`
    its weighted sum over `c_h`, and the skill the mean of `S_h` over the horizons. The
    influence is `u_t = (1/m) Σ_h (d_th − S_h · L(y, b)_th) / c_h`, which the weights sum to
    nought, and the atom is `a = skill + u`."""
    scoring = LOSSES[loss]
    counts = np.asarray(grid.counts, dtype=np.float64)
    weights = 1.0 / (len(counts) * counts[np.asarray(grid.folds)])
    theirs = scoring(y[None], naive, tau)
    chosen = np.einsum("t,kth->kh", weights, theirs).argmin(axis=0)
    baseline = theirs[chosen, :, np.arange(y.shape[1])].T
    scale = weights @ baseline
    d = baseline[None] - scoring(y[None], forecasts, tau)
    each = np.einsum("t,jth->jh", weights, d) / scale
    influence = ((d - each[:, None, :] * baseline[None]) / scale).mean(axis=-1)
    skill = each.mean(axis=-1)
    return skill, influence, skill[:, None] + influence


def test_a_hold_out_reads_the_atom_whose_weighted_mean_is_the_skill() -> None:
    """The atom `z` and the linearised atom `a` share their weighted mean, the skill, and part
    where the window's skill is away from nought: `a` takes `S_h L(y, b) / c_h` back out of each
    origin, so `z` varies more where the baseline's losses are heavy."""
    cell = Forecast("qlike", phi=0.5, periods=189, library=4, trials=3)
    grid = a_forecast_grid(cell)
    y, naive, forecasts, tau = a_reading(np.random.default_rng(16), cell)
    skill, _, linearised = skill_of(y, naive, forecasts, cell.loss, tau, grid)
    z = atoms_of(y, naive, forecasts, cell.loss, tau, grid)
    for row in range(3):
        assert holdout(z[row], grid, grid.lags, (6,), seed=1, resamples=9).skill == pytest.approx(
            skill[row], rel=1e-9, abs=1e-12
        )
        assert holdout(linearised[row], grid, grid.lags, (6,), seed=1, resamples=9).skill == (
            pytest.approx(skill[row], rel=1e-9, abs=1e-12)
        )
    assert not np.allclose(z, linearised)


def holdout_passes(
    cell: Forecast, searches: int, seed: int, *, linearised: bool = False
) -> dict[float, int]:
    """How many of `searches` seeded windows of a forecaster no better than its naive — one
    trial exchangeable with a library of one, shaped as `cell` — the hold-out `p` passes at each
    level of `SIZES`, one reading of a window serving every level, read off the forecaster's atom
    `z`, or off its linearised atom `a`, at the ladder of lags `cell`'s origins and deepest
    horizon give and at blocks of the cube root of the origins, twice and four times it."""
    rng = np.random.default_rng(seed)
    grid = a_forecast_grid(cell)
    cube = block_length(cell.periods)
    read = []
    for search in range(searches):
        y, naive, forecasts, tau = a_reading(rng, cell)
        if linearised:
            atom = skill_of(y, naive, forecasts, cell.loss, tau, grid)[2][0]
        else:
            atom = atoms_of(y, naive, forecasts, cell.loss, tau, grid)[0]
        read.append(holdout(atom, grid, grid.lags, (cube, 2 * cube, 4 * cube), seed=search).p)
    return {level: sum(p <= level for p in read) for level, _ in SIZES}


HOLDOUTS = {
    Forecast(loss, phi=phi, periods=periods, library=1, trials=1): dict(
        zip((level for level, _ in SIZES), passed, strict=True)
    )
    for loss, phi, periods, passed in (
        ("qlike", 0.9, 150, (19, 7, 5, 5, 3, 3, 3, 0, 0)),
        ("pinball", 0.5, 189, (20, 10, 6, 5, 4, 4, 2, 1, 1)),
        ("brier", 0.0, 150, (20, 8, 6, 3, 1, 1, 0, 0, 0)),
        ("qlike", 0.5, 250, (17, 6, 4, 3, 0, 0, 0, 0, 0)),
    )
}
"""Forecasters no better than their naive over 150 to 250 hold-out origins at horizons one to
five, the target's volatility persisting at 0.95: QLIKE on a lognormal target whose forecasters'
errors persist at 0.9 over 150 origins and at 0.5 over 250, pinball on a heavy-tailed return's
five per cent quantile at 0.5 over 189, and Brier on an event at nought over 150 — how many of
250 windows each the hold-out `p` read off the atom passed at each level of `SIZES`, at seeds 0
to 3."""

HOLDOUT_WINDOWS = 250


def test_the_hold_out_p_holds_its_size_on_forecasters_no_better_than_their_naive() -> None:
    """The hold-out `p`, the worst of three Newey–West and three bootstrap entries each widened
    for persistence and read off the atom, passed 2.8%, 4.0%, 3.2% and 2.4% of windows at 0.05 —
    3.1% of the 1,000 — and 1.2%, 1.6%, 0.4% and none at 0.01, 0.8% of them: each, at those and at
    every other level of `SIZES`, held within three of its draws' errors of the level, and of the
    count stated. `SIZES` is the sum of the four designs' counts, so a table that says otherwise
    than the windows do fails here."""
    assert len(HOLDOUTS) * HOLDOUT_WINDOWS == SIZE_WINDOWS
    for level, passed in SIZES:
        assert sum(stated[level] for stated in HOLDOUTS.values()) == passed, level
    totals = dict.fromkeys((level for level, _ in SIZES), 0)
    for index, (cell, stated) in enumerate(HOLDOUTS.items()):
        found = holdout_passes(cell, HOLDOUT_WINDOWS, seed=index)
        for level, count in found.items():
            assert near(count, stated[level], HOLDOUT_WINDOWS), (cell, level, found)
            assert at_most(count, level, HOLDOUT_WINDOWS), (cell, level, found)
            totals[level] += count
    for level, passed in SIZES:
        assert near(totals[level], passed, SIZE_WINDOWS), (level, totals)
        assert at_most(totals[level], level, SIZE_WINDOWS), (level, totals)


def test_a_level_is_read_off_the_smallest_measured_level_not_under_it() -> None:
    """A level between two measured reads the one above, which passed no fewer of the windows;
    the levels run from the largest `max_p` the toolbox admits to the smallest p the test reads,
    and no row passes more than the one above it."""
    assert [size_at(level) for level, _ in SIZES] == list(SIZES)
    assert size_at(0.011) == (0.0125, 8)
    assert size_at(0.05 / 3) == (0.02, 16)
    assert size_at(0.0015) == (0.002, 1)
    levels = [level for level, _ in SIZES]
    passed = [count for _, count in SIZES]
    assert levels == sorted(levels, reverse=True) and passed == sorted(passed, reverse=True)
    assert (levels[-1], levels[0]) == tuple(catalogue()["holdout_skill"].ranges["max_p"])
    assert levels[-1] == MIN_ATTAINABLE_P


def test_the_kinds_of_window_the_size_was_measured_on_are_the_designs() -> None:
    """Every design's loss, length and horizons are ones the measured size speaks of, and a window
    of another loss, one origin shorter than the shortest or longer than the longest, or one
    horizon deeper is not."""
    assert {cell.loss for cell in HOLDOUTS} == {"qlike", "pinball", "brier"}
    for cell in HOLDOUTS:
        assert sized(cell.loss, cell.periods, cell.deepest), cell
    fewest, most = min(c.periods for c in HOLDOUTS), max(c.periods for c in HOLDOUTS)
    for loss, count, deepest in (
        ("crps", fewest, 5),
        ("qlike", fewest - 1, 5),
        ("qlike", most + 1, 5),
        ("qlike", fewest, 6),
    ):
        assert not sized(loss, count, deepest), (loss, count, deepest)


def test_read_off_its_linearised_atom_or_unwidened_the_hold_out_passes_more_noise(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The atom and the widening are what hold the level: the same 250 QLIKE windows over 150
    origins whose errors persist at 0.9 that the hold-out read off the atom passed seven of at
    0.05 pass eleven read off the linearised atom `a`, whose error is short where the baseline's
    heavy losses make a forecaster no better than it read ahead, and twelve read off the atom
    with each long-run factor the Bartlett factor alone and each resampled deviation as drawn."""
    cell = next(iter(HOLDOUTS))
    linearised = holdout_passes(cell, HOLDOUT_WINDOWS, seed=0, linearised=True)
    assert near(linearised[0.05], 11, HOLDOUT_WINDOWS), linearised
    assert linearised[0.05] > HOLDOUTS[cell][0.05], linearised
    monkeypatch.setattr(
        calibration, "long_run_readings", lambda z: (np.asarray(1.0), np.asarray(1.0))
    )
    monkeypatch.setattr(Persistence, "widened", lambda self, deviations, positions: deviations)
    unwidened = holdout_passes(cell, HOLDOUT_WINDOWS, seed=0)
    assert near(unwidened[0.05], 12, HOLDOUT_WINDOWS), unwidened
    assert unwidened[0.05] > HOLDOUTS[cell][0.05], unwidened
