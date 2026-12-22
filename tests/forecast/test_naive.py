"""The naive library: its catalogue, every member's arithmetic, causality, what each reads, and the
strongest-naive rule.

Each member is held to a second, deliberately plain implementation of its definition — a loop
over origins that collects the history known at each one and applies the formula to the list —
on random inputs with holes, at windows a few sessions fill; to a few hand-computed values; and,
over real slot panels, to prefix invariance: a forecast at an origin decided by a cut is the same
over the panel cut there as over the whole.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from statistics import NormalDist
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kanso.errors import ValidationError
from kanso.forecast import naive, targets
from kanso.forecast.losses import LOSSES
from kanso.forecast.naive import Inputs
from kanso.forecast.targets import SCALE_SESSIONS, Bars, Target
from kanso.schemas.forecast import NaiveItem
from tests.forecast.panels import cut, outside
from tests.forecast.test_targets import (
    SIGNAL,
    cut_instant,
    cut_signal,
    random_bars,
    random_signals,
    target,
)

CATALOGUE = naive.catalogue()
NAN = math.nan
HORIZONS = (1, 2, 3)

CASES: list[tuple[str, dict[str, Any], Any]] = [
    ("realised_variance", {"grid": "5m", "gap": True, "span": "day"}, "mean"),
    ("realised_variance", {"grid": "5m", "gap": True, "span": "through"}, "mean"),
    ("realised_variance", {"grid": "5m", "gap": False, "span": "day"}, {"quantile": 0.9}),
    ("log_return", {"span": "day"}, "mean"),
    ("log_return", {"span": "through"}, "mean"),
    ("log_return", {"span": "through", "from": "decision_price"}, "mean"),
    ("log_return", {"span": "day", "from": "decision_price"}, {"quantile": 0.1}),
    ("gap", {"power": 1}, "mean"),
    ("range", {}, "mean"),
    ("path_event", {"direction": "down", "threshold": 0.02}, "probability"),
    ("path_event", {"direction": "up", "threshold": 0.01, "from": "decision_price"}, "probability"),
    ("signal", {"name": SIGNAL[0], "field": SIGNAL[1], "support": "real"}, "mean"),
    ("signal", {"name": SIGNAL[0], "field": SIGNAL[1], "support": "binary"}, "probability"),
    ("range", {"hours": "all"}, "mean"),
    ("path_event", {"direction": "up", "threshold": 0.04, "hours": "all"}, "probability"),
]
"""A target of every shape, functional and support the library tells apart."""


def around(bars: Bars) -> Bars:
    """`bars` with one bar ending at each open and one just after each close, at the price of the
    session's last bar and wider than the session."""
    printed = []
    for opened, closed, day in zip(bars.opens, bars.closes, bars.ohlcv, strict=True):
        level = float(day[np.isfinite(day[:, 3]), 3][-1])
        for stamp in (int(opened), int(closed) + 1):
            if stamp <= bars.through:
                printed.append((stamp, (level, level * 1.03, level * 0.97, level)))
    return outside(bars, printed)


def case_target(index: int) -> Target:
    quantity, params, functional = CASES[index]
    return target(quantity, params, horizons=HORIZONS, functional=functional, signals=(SIGNAL[0],))


def member(name: str, **changes: Any) -> NaiveItem:
    return CATALOGUE[name].model_copy(update=changes)


def shrunk(item: NaiveItem, window: int, minimum: int = 1) -> NaiveItem:
    """The member at a window a few sessions fill."""
    params = dict(item.params)
    if "minimum" in params:
        params["minimum"] = minimum
    if item.window is None:
        return item.model_copy(update={"params": params})
    return item.model_copy(update={"window": window, "params": params})


def inputs(
    target: Target,
    y: np.ndarray,
    *,
    day: np.ndarray | None = None,
    partial: np.ndarray | None = None,
    sigma: np.ndarray | None = None,
    variance: np.ndarray | None = None,
    variance_partial: np.ndarray | None = None,
    excursion: np.ndarray | None = None,
) -> Inputs:
    blank = np.full(len(y), NAN)
    return Inputs(
        target=target,
        y=np.asarray(y, dtype=float),
        day=day,
        partial=partial,
        sigma=blank if sigma is None else sigma,
        variance=blank if variance is None else variance,
        variance_partial=blank if variance_partial is None else variance_partial,
        excursion=excursion,
    )


# --- the catalogue -----------------------------------------------------------------------------


def test_the_library_ships_its_members_each_with_its_arithmetic_in_id_order() -> None:
    assert list(CATALOGUE) == sorted(CATALOGUE)
    assert set(CATALOGUE) == {
        "zero",
        "expanding_mean",
        *(f"trailing_mean_{w}" for w in (5, 22, 66, 250)),
        "last_value",
        "partial_mean_5",
        "partial_mean_22",
        "ewma_94",
        "ewma_97",
        "expanding_quantile",
        "trailing_quantile_250",
        "trailing_quantile_500",
        "scaled_quantile_250",
        "scaled_quantile_500",
        "ewma_scaled_quantile",
        "trailing_rate_250",
        "bucketed_rate_10",
        "reflection_gauss",
        "reflection_empirical",
    }
    for name, item in CATALOGUE.items():
        assert callable(getattr(naive, item.impl.rsplit(".", 1)[1])), name
        digits = name.rsplit("_", 1)[-1]
        if digits.isdigit() and not name.startswith(("ewma_", "bucketed")):
            assert item.window == int(digits), name
    assert CATALOGUE["ewma_94"].params == {"decay": 0.94}
    assert CATALOGUE["reflection_gauss"].params["count"] == CATALOGUE["reflection_empirical"].window


def test_the_history_every_member_needs_is_held_by_naive_history() -> None:
    # The longest window of known values, each an origin's whose σ̂ is defined, behind the
    # sessions before σ̂ first is: the completed variances it averages, and the first session,
    # whose variance has no previous close for its gap.
    longest = max(item.window or 0 for item in CATALOGUE.values())
    assert longest + SCALE_SESSIONS + 1 <= naive.NAIVE_HISTORY


def test_naive_history_and_the_horizon_define_every_member_and_one_session_fewer_does_not() -> None:
    from tests.forecast.test_reference import walk

    bars = around(walk(naive.NAIVE_HISTORY + max(HORIZONS) + 2))
    rng = np.random.default_rng(5)
    signal = targets.Signal(rng.integers(0, 2, bars.sessions).astype(float), bars.opens + 1)
    assert int(np.argmax(np.isfinite(targets.scale(bars)))) == SCALE_SESSIONS + 1
    first: dict[int, int] = dict.fromkeys(HORIZONS, 0)
    for index in range(len(CASES)):
        tg = case_target(index)
        read = naive.inputs(tg, bars, targets.compute(tg, bars, {SIGNAL: signal}))
        for name, values in naive.forecasts(read).items():
            for column, h in enumerate(HORIZONS):
                defined = np.isfinite(values[:, column])
                assert defined[naive.NAIVE_HISTORY + h :].all(), (CASES[index], name, h)
                first[h] = max(first[h], int(np.argmax(defined)))
    # The slowest member — a scaled quantile, an empirical reflection — is defined exactly there.
    assert first == {h: naive.NAIVE_HISTORY + h for h in HORIZONS}


def test_a_member_filed_under_another_id_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    text = (naive.LIBRARY / "zero.yaml").read_text(encoding="utf-8")
    (tmp_path / "nought.yaml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(naive, "LIBRARY", tmp_path)
    naive.catalogue.cache_clear()
    try:
        with pytest.raises(ValidationError, match="nought.yaml: declares id 'zero'"):
            naive.catalogue()
    finally:
        naive.catalogue.cache_clear()


# --- what a target admits -------------------------------------------------------------------


def test_each_shape_of_target_is_offered_the_members_its_files_admit() -> None:
    offered = {index: naive.offered(case_target(index)) for index in range(len(CASES))}
    assert offered[0] == (
        "ewma_94",
        "ewma_97",
        "expanding_mean",
        "last_value",
        "partial_mean_22",
        "partial_mean_5",
        "trailing_mean_22",
        "trailing_mean_250",
        "trailing_mean_5",
        "trailing_mean_66",
    )
    assert "last_value" not in offered[1] and "partial_mean_5" in offered[1]
    assert offered[2] == (
        "ewma_scaled_quantile",
        "expanding_quantile",
        "scaled_quantile_250",
        "scaled_quantile_500",
        "trailing_quantile_250",
        "trailing_quantile_500",
    )
    assert "zero" in offered[3] and "ewma_94" in offered[3] and "partial_mean_5" not in offered[3]
    assert "ewma_94" in offered[4] and "last_value" not in offered[4]
    assert "ewma_94" not in offered[5] and "zero" in offered[5]
    assert offered[9] == (
        "bucketed_rate_10",
        "expanding_mean",
        "reflection_empirical",
        "reflection_gauss",
        "trailing_mean_22",
        "trailing_mean_250",
        "trailing_mean_5",
        "trailing_mean_66",
        "trailing_rate_250",
    )
    assert "partial_mean_5" in offered[11] and "last_value" not in offered[11]
    assert "reflection_gauss" not in offered[12] and "bucketed_rate_10" in offered[12]
    for index in range(len(CASES)):
        assert set(offered[index]) | set(naive.refusals(case_target(index))) == set(CATALOGUE)


@pytest.mark.parametrize(
    ("index", "name", "reason"),
    [
        (0, "zero", "forecasts a real target, not a positive one"),
        (0, "expanding_quantile", "forecasts a quantile, not a mean"),
        (2, "expanding_mean", "forecasts a mean or a probability, not a quantile"),
        (12, "reflection_gauss", "reads only a path_event target, not a signal"),
        (1, "last_value", "realised_variance's outcome at a horizon is not one session's value"),
        (5, "ewma_94", "log_return's through value is not the sum of its day values"),
        (5, "partial_mean_5", "log_return's through value is not the sum of its day values"),
        (3, "partial_mean_5", "log_return has no partial at the decision instant"),
        (11, "last_value", "signal's outcome at a horizon is not one session's value"),
    ],
)
def test_a_member_a_target_does_not_admit_is_refused_with_the_reason(
    index: int, name: str, reason: str
) -> None:
    found = naive.refusal(CATALOGUE[name], case_target(index))
    assert found is not None and reason in found
    assert naive.refusals(case_target(index))[name] == found


PARAMS: dict[str, dict[str, Any]] = {
    "realised_variance": {"grid": "5m", "gap": True},
    "log_return": {},
    "gap": {"power": 1},
    "range": {},
    "path_event": {"direction": "down", "threshold": 0.02},
    "signal": {"name": SIGNAL[0], "field": SIGNAL[1], "support": "real"},
}
"""What each shipped quantity needs stated besides its span and its base."""


def test_a_target_sums_a_daily_series_exactly_where_its_quantity_is_additive_from_its_close() -> (
    None
):
    shipped = targets.catalogue()
    assert set(PARAMS) == set(shipped)
    for name, item in shipped.items():
        for span in item.choices.get("span", [None]):
            for start in item.choices.get("from", [None]):
                params = {
                    **PARAMS[name],
                    **({"span": span} if span else {}),
                    **({"from": start} if start else {}),
                }
                functional = "probability" if name == "path_event" else "mean"
                tg = target(name, params, functional=functional, signals=(SIGNAL[0],))
                summed = span == "through" and item.additive and start != "decision_price"
                assert (naive.shape(tg) == "sum") == summed, (name, params)


def test_the_catalogue_s_additive_is_what_makes_a_through_target_a_sum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shipped = targets.catalogue()
    tg = target("log_return", {"span": "through"})
    assert naive.shape(tg) == "sum" and "ewma_94" in naive.offered(tg)
    apart = shipped["log_return"].model_copy(update={"additive": False})
    monkeypatch.setattr(targets, "catalogue", lambda: {**shipped, "log_return": apart})
    assert naive.shape(tg) == "outcome" and "ewma_94" not in naive.offered(tg)


def test_each_target_s_shape_says_which_history_its_members_read() -> None:
    shapes = [naive.shape(case_target(index)) for index in range(len(CASES))]
    assert shapes == [
        "day",
        "sum",
        "day",
        "day",
        "sum",
        "outcome",
        "outcome",
        "day",
        "day",
        "outcome",
        "outcome",
        "outcome",
        "outcome",
        "day",
        "outcome",
    ]


# --- each member's arithmetic, by hand ------------------------------------------------------


DAY = np.array([1.0, 2.0, NAN, 4.0, 5.0, 6.0, 7.0])
PARTIAL = np.array([0.5, 0.25, 0.5, 0.5, 0.5, 0.75, 0.5])


def test_a_daily_target_s_members_read_the_days_before_the_origin() -> None:
    rv = target("realised_variance", {"grid": "5m", "gap": True, "span": "day"})
    y = np.column_stack([np.roll(DAY, -1), np.roll(DAY, -2)])
    read = inputs(rv, y, day=DAY, partial=PARTIAL)
    found = naive.forecasts(
        read,
        [
            member("expanding_mean"),
            member("trailing_mean_5", window=2),
            member("last_value"),
            member("partial_mean_5", window=3),
            member("ewma_94", params={"decay": 0.5}),
        ],
    )
    both = lambda values: np.column_stack([values, values])  # noqa: E731
    np.testing.assert_allclose(
        found["expanding_mean"], both([NAN, 1, 1.5, 1.5, 7 / 3, 3, 3.6]), rtol=1e-15
    )
    np.testing.assert_allclose(
        found["trailing_mean_5"], both([NAN, NAN, 1.5, 1.5, 3, 4.5, 5.5]), rtol=1e-15
    )
    np.testing.assert_array_equal(found["last_value"], both([NAN, 1, 2, 2, 4, 5, 6]))
    np.testing.assert_allclose(
        found["partial_mean_5"],
        both([NAN, NAN, 3.5 / 3, 3.5 / 3, 6.5 / 3, 9.75 / 3, 11.5 / 3]),
        rtol=1e-15,
    )
    # The EWMA runs over 1, 2, 4, 5, 6: 1, 1.5, 2.75, 3.875, 4.9375, and meets today's partial.
    np.testing.assert_allclose(
        found["ewma_94"],
        both([NAN, 0.625, 1.0, 1.0, 1.625, 2.3125, 2.71875]),
        rtol=1e-15,
    )
    through = target("realised_variance", {"grid": "5m", "gap": True, "span": "through"})
    summed = naive.forecasts(
        inputs(through, y + 1.0, day=DAY, partial=PARTIAL),
        [member("ewma_94", params={"decay": 0.5})],
    )
    np.testing.assert_allclose(summed["ewma_94"], found["ewma_94"] * [1, 2], rtol=1e-15)


def test_an_outcome_target_s_members_read_each_horizon_s_outcomes_known_by_the_origin() -> None:
    lr = target("log_return", {"span": "day", "from": "decision_price"})
    y = np.array([[1.0, 10.0], [2.0, 20.0], [3.0, NAN], [4.0, 40.0], [5.0, 50.0], [6.0, 60.0]])
    found = naive.forecasts(inputs(lr, y), [member("expanding_mean"), member("zero")])
    # y[s, h] is known at t once s + h <= t - 1.
    np.testing.assert_allclose(
        found["expanding_mean"],
        [[NAN, NAN], [NAN, NAN], [1, NAN], [1.5, 10], [2, 15], [2.5, 15]],
        rtol=1e-15,
    )
    np.testing.assert_array_equal(found["zero"], np.zeros((6, 2)))
    fallback = naive.forecasts(inputs(lr, y), [member("ewma_94", params={"decay": 0.5})])
    np.testing.assert_allclose(fallback["ewma_94"][:, 0], [NAN, NAN, 1, 1.5, 2.25, 3.125])


def test_the_quantile_members_read_the_tau_quantile_of_the_history_scaled_where_stated() -> None:
    lr = target(
        "log_return",
        {"span": "day", "from": "decision_price"},
        horizons=(1,),
        functional={"quantile": 0.5},
    )
    y = np.array([[0.02], [-0.04], [0.06], [0.01], [NAN], [NAN]])
    sigma = np.array([0.01, 0.02, 0.03, 0.01, 0.02, 0.04])
    variance = np.array([1e-4, 4e-4, NAN, 1e-4, 1e-4, 1e-4])
    found = naive.forecasts(
        inputs(lr, y, sigma=sigma, variance=variance, variance_partial=variance / 2),
        [
            member("expanding_quantile"),
            member("trailing_quantile_250", window=2),
            member("scaled_quantile_250", window=2),
            member("ewma_scaled_quantile", params={"decay": 0.5}),
        ],
    )
    np.testing.assert_allclose(
        found["expanding_quantile"][:, 0], [NAN, NAN, 0.02, -0.01, 0.02, 0.015], rtol=1e-15
    )
    np.testing.assert_allclose(
        found["trailing_quantile_250"][:, 0], [NAN, NAN, NAN, -0.01, 0.01, 0.035], rtol=1e-15
    )
    # Standardised by the origin's own scale: 2, -2, 2, 1; the median of the last two at t = 5
    # is 1.5, read at today's scale of 0.04.
    np.testing.assert_allclose(
        found["scaled_quantile_250"][:, 0], [NAN, NAN, NAN, 0.0, 0.0, 0.06], rtol=1e-15
    )
    # The EWMA of the variance runs over 1e-4, 4e-4, 1e-4 (the third session's is undefined) and
    # meets each session's partial, half its variance: undefined where that partial is.
    root = np.sqrt([NAN, 1.5e-4, NAN, 1.5e-4, 1.125e-4, 0.9375e-4])
    expected = [
        NAN,
        NAN,
        NAN,
        root[3] * (-0.04 / root[1]),
        root[4] * (-0.04 / root[1]),
        root[5] * np.median([-0.04 / root[1], 0.01 / root[3]]),
    ]
    np.testing.assert_allclose(found["ewma_scaled_quantile"][:, 0], expected, rtol=1e-13)


def test_the_rate_members_are_smoothed_and_the_reflections_clipped_inside_zero_and_one() -> None:
    event = target("path_event", {"direction": "down", "threshold": 0.01}, functional="probability")
    count = 30
    sigma = np.full(count, 0.02)
    sigma[::3] = 0.04
    for outcome in (0.0, 1.0):
        y = np.full((count, 2), outcome)
        excursion = np.full((count, 2), -1.0 if outcome else 0.0)
        found = naive.forecasts(
            inputs(event, y, sigma=sigma, excursion=excursion),
            [
                member("expanding_mean"),
                member("trailing_mean_5"),
                member("trailing_rate_250", window=10, params={"minimum": 3}),
                member("bucketed_rate_10", params={"buckets": 2}),
                member("reflection_gauss"),
                member("reflection_empirical", window=5),
            ],
        )
        for name, values in found.items():
            shown = values[np.isfinite(values)]
            assert shown.size and (shown > 0).all() and (shown < 1).all(), name
            assert LOSSES["log"].inside(shown).all(), name
        rate = found["expanding_mean"][11, 0]
        assert rate == (10 * outcome + 0.5) / 11
        assert found["trailing_mean_5"][11, 0] == (5 * outcome + 0.5) / 6
        assert found["trailing_rate_250"][11, 0] == (9 * outcome + 0.5) / 10
        assert found["reflection_empirical"][20, 0] == (1 - 0.5 / 6 if outcome else 0.5 / 6)
    gauss = found["reflection_gauss"]
    assert gauss[1, 0] == pytest.approx(2 * NormalDist().cdf(math.log(0.99) / 0.02), rel=1e-12)
    assert gauss[0, 1] == pytest.approx(
        2 * NormalDist().cdf(math.log(0.99) / (0.04 * math.sqrt(2))), rel=1e-12
    )
    far = target("path_event", {"direction": "down", "threshold": 0.5}, functional="probability")
    clipped = naive.forecasts(
        inputs(far, np.zeros((count, 2)), sigma=sigma), [member("reflection_gauss")]
    )
    assert (clipped["reflection_gauss"] == 0.5 / 501).all()


@pytest.mark.parametrize(("direction", "threshold"), [("down", 0.01), ("up", 0.01)])
def test_an_excursion_on_today_s_border_counts_as_through_it(
    direction: str, threshold: float
) -> None:
    event = target(
        "path_event",
        {"direction": direction, "threshold": threshold},
        horizons=(1,),
        functional="probability",
    )
    border = math.log(1 - threshold) if direction == "down" else math.log(1 + threshold)
    excursion = np.array([[border], [border], [-border], [border], [NAN]])
    found = naive.forecasts(
        inputs(event, np.zeros((5, 1)), sigma=np.full(5, 0.02), excursion=excursion),
        [member("reflection_empirical", window=3)],
    )
    # At t = 4 the last three known are origins 0, 1 and 2: two on the border, one across zero.
    assert found["reflection_empirical"][4, 0] == 2 / 3


def test_a_rate_bucketed_by_scale_counts_the_origins_in_today_s_decile() -> None:
    event = target(
        "path_event", {"direction": "up", "threshold": 0.1}, horizons=(1,), functional="probability"
    )
    sigma = np.array([1.0, 2.0, 3.0, 4.0, 1.5, 3.5, NAN, 2.5])
    y = np.array([[1.0], [0.0], [1.0], [1.0], [0.0], [1.0], [1.0], [NAN]])
    found = naive.forecasts(
        inputs(event, y, sigma=sigma), [member("bucketed_rate_10", params={"buckets": 2})]
    )
    # At t = 5 the known origins 0..3 split at their median 2.5, and today's 3.5 is above it with
    # origins 2 and 3: two events of two. At t = 6 today's scale is undefined, so no forecast. At
    # t = 7 origins 0..5 split at 2.5 again, and 2.5 itself falls in the lower half, with origins
    # 0, 1 and 4: one event of three.
    assert np.isnan(found["bucketed_rate_10"][6, 0])
    assert found["bucketed_rate_10"][7, 0] == (1 + 0.5) / 4
    assert found["bucketed_rate_10"][5, 0] == (2 + 0.5) / 3


# --- each member against its definition, on random inputs -----------------------------------


def plain(item: NaiveItem, read: Inputs, t: int, column: int) -> float:
    """`item`'s forecast at origin `t`, column `column`, straight from its definition."""
    tg = read.target
    h = tg.horizons[column]
    form = naive.shape(tg)
    y, sigma = read.y[:, column], read.sigma
    known = lambda value: bool(np.isfinite(value))  # noqa: E731
    if form == "day":
        assert read.day is not None
        history = [read.day[s] for s in range(t) if known(read.day[s])]
    else:
        history = [y[s] for s in range(t - h) if known(y[s])]
    name = item.impl.rsplit(".", 1)[1]
    window = item.window or 0
    probability = tg.functional == "probability"
    tau = tg.tau or 0.0

    def rate(values: list[float]) -> float:
        return (sum(values) + 0.5) / (len(values) + 1)

    def average(values: list[float]) -> float:
        return rate(values) if probability else sum(values) / len(values)

    def positive(value: float) -> bool:
        return known(value) and value > 0

    if name == "zero":
        return 0.0
    if name == "expanding_mean":
        return average(history) if history else NAN
    if name == "trailing_mean":
        return average(history[len(history) - window :]) if len(history) >= window else NAN
    if name == "last_value":
        return history[-1] if history else NAN
    if name in ("partial_mean", "ewma"):
        series = history
        if form in ("day", "sum"):
            assert read.day is not None
            series = [read.day[s] for s in range(t) if known(read.day[s])]
        partial = None if read.partial is None else read.partial[t]
        if name == "partial_mean":
            assert partial is not None
            kept = series[len(series) - (window - 1) :] if window > 1 else []
            level = (sum(kept) + partial) / window if len(series) >= window - 1 else NAN
        else:
            decay = float(item.params["decay"])
            running = None
            for value in series:
                running = value if running is None else decay * running + (1 - decay) * value
            if running is None:
                level = NAN
            else:
                level = running if partial is None else decay * running + (1 - decay) * partial
        return level * (h if form == "sum" else 1)
    if name == "expanding_quantile":
        return float(np.quantile(history, tau)) if history else NAN
    if name == "trailing_quantile":
        return float(np.quantile(history[-window:], tau)) if len(history) >= window else NAN
    if name == "scaled_quantile":
        pairs = [y[o] / sigma[o] for o in range(t - h) if known(y[o]) and positive(sigma[o])]
        if len(pairs) < window or not positive(sigma[t]):
            return NAN
        return float(sigma[t] * np.quantile(pairs[-window:], tau))
    if name == "ewma_scaled_quantile":
        decay = float(item.params["decay"])
        roots: list[float] = []
        running = None
        for o in range(len(read.variance)):
            level = (
                NAN if running is None else decay * running + (1 - decay) * read.variance_partial[o]
            )
            roots.append(math.sqrt(level) if positive(level) else NAN)
            if known(read.variance[o]):
                value = read.variance[o]
                running = value if running is None else decay * running + (1 - decay) * value
        pairs = [y[o] / roots[o] for o in range(t - h) if known(y[o]) and known(roots[o])]
        if not pairs or not known(roots[t]):
            return NAN
        return float(roots[t] * np.quantile(pairs, tau))
    if name == "trailing_rate":
        values = [y[s] for s in range(max(0, t - window), t - h) if known(y[s])]
        return rate(values) if len(values) >= int(item.params["minimum"]) else NAN
    if name == "bucketed_rate":
        origins = [s for s in range(t - h) if known(y[s]) and known(sigma[s])]
        if not origins or not known(sigma[t]):
            return NAN
        buckets = int(item.params["buckets"])
        cuts = list(np.quantile([sigma[s] for s in origins], np.linspace(0, 1, buckets + 1)[1:-1]))
        today = bisect_left(cuts, sigma[t])
        return rate([y[s] for s in origins if bisect_left(cuts, sigma[s]) == today])
    threshold = float(tg.params["threshold"])
    down = tg.params["direction"] == "down"
    border = math.log(1 - threshold) if down else math.log(1 + threshold)
    if not positive(sigma[t]):
        return NAN
    edge = border / (sigma[t] * math.sqrt(h))
    if name == "reflection_gauss":
        bound = 0.5 / (int(item.params["count"]) + 1)
        return min(max(2 * NormalDist().cdf(-abs(edge)), bound), 1 - bound)
    assert name == "reflection_empirical" and read.excursion is not None
    excursion = read.excursion[:, column]
    standard = [
        excursion[o] / (sigma[o] * math.sqrt(h))
        for o in range(t - h)
        if known(excursion[o]) and positive(sigma[o])
    ]
    if len(standard) < window:
        return NAN
    latest = standard[-window:]
    share = sum(value <= edge if down else value >= edge for value in latest) / window
    bound = 0.5 / (window + 1)
    return min(max(share, bound), 1 - bound)


@st.composite
def random_inputs(draw: st.DrawFn) -> tuple[Inputs, list[NaiveItem]]:
    """A target of any case, its history arrays with holes, and every member at small windows."""
    tg = case_target(draw(st.integers(0, len(CASES) - 1)))
    rng = np.random.default_rng(draw(st.integers(0, 2**32 - 1)))
    count = draw(st.integers(6, 36))
    width = len(tg.horizons)

    def holed(values: np.ndarray, share: float = 0.15) -> np.ndarray:
        return np.where(rng.random(values.shape) < share, NAN, values)

    if tg.support == "binary":
        y = holed(rng.integers(0, 2, (count, width)).astype(float))
    elif tg.support == "real":
        y = holed(rng.normal(0.0, 0.02, (count, width)))
    else:
        y = holed(rng.lognormal(-8.0, 1.0, (count, width)))
    sigma = holed(rng.uniform(0.005, 0.05, count))
    sigma[rng.random(count) < 0.05] = 0.0
    variance = holed(rng.lognormal(-8.0, 1.0, count))
    variance_partial = holed(rng.lognormal(-9.0, 1.0, count))
    variance_partial[rng.random(count) < 0.05] = 0.0
    has_partial = targets.catalogue()[tg.quantity].partial
    read = Inputs(
        target=tg,
        y=y,
        day=holed(rng.lognormal(-8.0, 1.0, count)) if targets.daily(tg) else None,
        partial=holed(rng.lognormal(-9.0, 1.0, count)) if has_partial else None,
        sigma=sigma,
        variance=variance,
        variance_partial=variance_partial,
        excursion=holed(rng.normal(-0.01, 0.03, (count, width)))
        if tg.quantity == "path_event"
        else None,
    )
    window = draw(st.integers(1, 6))
    items = [shrunk(item, window, draw(st.integers(1, 3))) for item in CATALOGUE.values()]
    return read, items


@settings(max_examples=120)
@given(random_inputs())
def test_every_member_is_its_definition_at_every_origin(
    case: tuple[Inputs, list[NaiveItem]],
) -> None:
    read, items = case
    found = naive.forecasts(read, items)
    assert list(found) == list(naive.offered(read.target))
    by_id = {item.id: item for item in items}
    for name, values in found.items():
        assert values.shape == read.y.shape
        expected = [
            [plain(by_id[name], read, t, column) for column in range(read.y.shape[1])]
            for t in range(read.y.shape[0])
        ]
        np.testing.assert_allclose(values, expected, rtol=1e-11, atol=1e-15, err_msg=name)


# --- causal by construction -----------------------------------------------------------------


@settings(max_examples=150)
@given(random_bars(sessions=(7, 13)), st.integers(0, len(CASES) - 1), st.data())
def test_every_member_s_forecast_before_a_cut_is_the_same_over_the_panel_cut_there(
    bars: Bars, index: int, data: st.DataObject
) -> None:
    tg = case_target(index)
    instant = cut_instant(bars, data)
    held = cut(bars, instant)
    signal = data.draw(random_signals(bars))
    whole_signals, held_signals = {SIGNAL: signal}, {SIGNAL: cut_signal(signal, bars, instant)}
    items = [shrunk(item, 2) for item in CATALOGUE.values()]
    whole = naive.forecasts(naive.inputs(tg, bars, targets.compute(tg, bars, whole_signals)), items)
    then = naive.forecasts(naive.inputs(tg, held, targets.compute(tg, held, held_signals)), items)
    decided = bars.decisions <= instant
    assert list(whole) == list(then)
    for name, values in whole.items():
        np.testing.assert_array_equal(then[name][decided], values[decided], err_msg=name)


def test_a_long_panel_defines_every_offered_member_and_only_after_its_history_fills() -> None:
    from tests.forecast.test_parity import fixture, panel

    bars = around(panel(fixture(count=60)))
    for index, (quantity, _, _) in enumerate(CASES):
        if quantity == "signal":
            continue
        tg = case_target(index)
        items = [shrunk(item, 8, 4) for item in CATALOGUE.values()]
        found = naive.forecasts(naive.inputs(tg, bars, targets.compute(tg, bars)), items)
        for name, values in found.items():
            assert np.isfinite(values[40:55]).all(), (CASES[index], name)
            if name != "zero":
                assert np.isnan(values[0]).all(), (CASES[index], name)


# --- what each member reads -----------------------------------------------------------------


def perturbed(read: Inputs, what: str, rng: np.random.Generator) -> Inputs:
    """`read` with one kind of input moved by a different amount at every session."""
    count = len(read.y)

    def moved(values: np.ndarray | None) -> np.ndarray | None:
        if values is None:
            return None
        return values * (1.0 + rng.uniform(0.1, 0.9, values.shape))

    if what == "partial":
        return replace(read, partial=moved(read.partial))
    if what == "scale":
        return replace(
            read,
            sigma=moved(read.sigma),
            variance=moved(read.variance),
            variance_partial=moved(read.variance_partial),
        )
    y = 1.0 - read.y if read.target.support == "binary" else read.y + rng.normal(0, 0.1, (count, 3))
    return replace(read, y=y, day=moved(read.day), excursion=moved(read.excursion))


@pytest.mark.parametrize("index", range(len(CASES)))
def test_a_member_moves_with_exactly_the_inputs_it_declares(index: int) -> None:
    from tests.forecast.test_parity import fixture, panel

    rng = np.random.default_rng(index)
    bars = around(panel(fixture(count=40)))
    tg = case_target(index)
    signal = targets.Signal(rng.integers(0, 2, bars.sessions).astype(float), bars.decisions.copy())
    read = naive.inputs(tg, bars, targets.compute(tg, bars, {SIGNAL: signal}))
    items = [shrunk(item, 6, 3) for item in CATALOGUE.values()]
    before = naive.forecasts(read, items)
    for what in ("history", "partial", "scale"):
        after = naive.forecasts(perturbed(read, what, rng), items)
        for name, values in before.items():
            declared = what in CATALOGUE[name].reads
            same = np.array_equal(values, after[name], equal_nan=True)
            if not declared:
                assert same, (what, name)
            elif what != "partial" or read.partial is not None:
                assert not same, (what, name)


# --- the scaled quantile's coverage ---------------------------------------------------------


def test_a_scaled_quantile_covers_its_level_at_every_volatility_where_a_raw_one_does_not() -> None:
    count = 4000
    rng = np.random.default_rng(7)
    omega, alpha, beta = 2e-6, 0.10, 0.88
    variance = np.empty(count + 1)
    returns = np.empty(count + 1)
    variance[0] = omega / (1 - alpha - beta)
    for t in range(count + 1):
        returns[t] = math.sqrt(variance[t]) * rng.standard_normal()
        if t < count:
            variance[t + 1] = omega + alpha * returns[t] ** 2 + beta * variance[t]
    lr = target(
        "log_return",
        {"span": "day", "from": "decision_price"},
        horizons=(1,),
        functional={"quantile": 0.05},
    )
    y = returns[1:, None].copy()
    y[-1] = NAN
    sigma = np.sqrt(variance[1:])
    found = naive.forecasts(
        inputs(lr, y, sigma=sigma),
        [CATALOGUE["scaled_quantile_250"], CATALOGUE["trailing_quantile_250"]],
    )
    rows = np.arange(600, count - 1)
    low, high = np.quantile(sigma[rows], [0.25, 0.75])
    quiet, busy = sigma[rows] <= low, sigma[rows] >= high
    error = lambda n: 4 * math.sqrt(0.05 * 0.95 / n)  # noqa: E731
    scaled = y[rows, 0] < found["scaled_quantile_250"][rows, 0]
    raw = y[rows, 0] < found["trailing_quantile_250"][rows, 0]
    assert abs(scaled.mean() - 0.05) < error(len(rows))
    assert abs(scaled[quiet].mean() - 0.05) < error(quiet.sum())
    assert abs(scaled[busy].mean() - 0.05) < error(busy.sum())
    assert raw[busy].mean() > 0.05 + error(busy.sum())


# --- eligibility and the strongest naive ----------------------------------------------------


DAYS = [date(2024, 1, 1) + timedelta(days=n) for n in range(10)]


def test_a_member_undefined_or_outside_the_loss_s_domain_at_a_scored_origin_is_not_eligible() -> (
    None
):
    scored = np.array([False, False] + [True] * 8)
    good = np.full((10, 2), 0.5)
    late = good.copy()
    late[:4, 1] = NAN
    negative = good.copy()
    negative[[5, 7], 0] = -0.1
    negative[0, 1] = -1.0
    found = naive.eligibility(
        {"good": good, "late": late, "negative": negative}, scored, "qlike", DAYS
    )
    assert found["good"] == (None, None)
    assert found["late"] == (None, "undefined at 2 of 8 scored origins, the first 2024-01-03")
    assert found["negative"] == (
        "not finite or outside the qlike loss's domain, f > 0, at 2 of 8 scored origins, the "
        "first 2024-01-06",
        None,
    )


def test_the_strongest_naive_is_chosen_under_the_objective_s_weights_on_unequal_folds() -> None:
    y = np.array([[1.0]] + [[0.0]] * 9)
    picked = np.array([[1.0]] + [[0.2]] * 9)
    passed = np.array([[0.6]] + [[0.0]] * 9)
    scored = np.ones(10, dtype=bool)
    # Fold one holds origin 0 alone, fold two the other nine: w = 1/2, then 1/18 each.
    weights = np.array([0.5] + [1 / 18] * 9)
    chosen = naive.strongest(
        y, {"passed": passed, "picked": picked}, scored, weights, "squared", None, DAYS
    )
    assert chosen.members == ("picked",)
    assert chosen.losses["picked"][0] == pytest.approx(0.02)
    assert chosen.losses["passed"][0] == pytest.approx(0.08)
    assert chosen.normaliser == (chosen.losses["picked"][0],)
    for name in ("passed", "picked"):
        loss = chosen.losses[name][0]
        assert loss is not None and 1 - loss / chosen.normaliser[0] <= 0
    # Chosen by unweighted means instead, the passed member would be the bar (0.016 < 0.036),
    # and a forecaster copying the picked one would score 0.75 under the objective's weights.
    flat = naive.strongest(
        y, {"passed": passed, "picked": picked}, scored, np.full(10, 0.1), "squared", None, DAYS
    )
    assert flat.members == ("passed",)
    assert 1 - chosen.losses["picked"][0] / chosen.losses["passed"][0] == pytest.approx(0.75)


def test_a_tie_goes_to_the_member_listed_first() -> None:
    y = np.array([[1.0], [2.0], [3.0]])
    same = np.array([[1.5], [1.5], [1.5]])
    scored, weights = np.ones(3, dtype=bool), np.full(3, 1 / 3)
    one = naive.strongest(y, {"a": same, "b": same.copy()}, scored, weights, "squared", None, DAYS)
    other = naive.strongest(
        y, {"b": same, "a": same.copy()}, scored, weights, "squared", None, DAYS
    )
    assert (one.members, other.members) == (("a",), ("b",))
    assert one.losses["a"] == one.losses["b"]


def test_a_horizon_no_member_is_eligible_at_has_no_bar() -> None:
    y = np.array([[1.0, 1.0], [2.0, 2.0]])
    forecasts = np.array([[1.0, NAN], [1.0, 1.0]])
    chosen = naive.strongest(
        y, {"only": forecasts}, np.ones(2, dtype=bool), np.full(2, 0.5), "squared", None, DAYS
    )
    assert chosen.members == ("only", None)
    assert chosen.normaliser[0] == 0.5 and math.isnan(chosen.normaliser[1])
    assert chosen.losses["only"] == (0.5, None)
    assert chosen.reasons["only"][1] is not None


def test_an_outcome_the_loss_cannot_score_at_a_scored_origin_is_refused() -> None:
    y = np.array([[1.0], [NAN]])
    with pytest.raises(ValueError, match="a scored outcome its loss cannot score"):
        naive.strongest(
            y,
            {"one": np.ones((2, 1))},
            np.ones(2, dtype=bool),
            np.full(2, 0.5),
            "squared",
            None,
            DAYS,
        )


@settings(max_examples=200)
@given(st.data())
def test_a_copy_of_any_eligible_member_scores_at_most_zero_on_any_folds(
    data: st.DataObject,
) -> None:
    count = data.draw(st.integers(4, 30))
    rng = np.random.default_rng(data.draw(st.integers(0, 2**32 - 1)))
    folds = data.draw(st.integers(1, 4))
    fold = np.sort(rng.integers(0, folds, count))
    present = np.unique(fold)
    counts = np.bincount(fold, minlength=folds)
    weights = 1.0 / (len(present) * counts[fold])
    loss = data.draw(st.sampled_from(["squared", "qlike", "pinball", "brier", "log"]))
    tau = 0.2 if loss == "pinball" else None
    binary = loss in ("brier", "log")
    y = rng.integers(0, 2, (count, 2)).astype(float) if binary else rng.lognormal(0, 1, (count, 2))
    members = {
        f"m{k}": (
            rng.uniform(0.05, 0.95, (count, 2)) if binary else rng.lognormal(0, 1, (count, 2))
        ).astype(np.float32)
        for k in range(4)
    }
    chosen = naive.strongest(y, members, np.ones(count, dtype=bool), weights, loss, tau, DAYS * 3)
    for column in range(2):
        for values in members.values():
            copy = values[:, column].astype(np.float64)
            scores = LOSSES[loss](y[:, column], copy, tau)
            total = math.fsum((weights * scores).tolist())
            assert 1 - total / chosen.normaliser[column] <= 0
