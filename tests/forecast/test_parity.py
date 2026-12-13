"""Parity with a reference arithmetic for five daily targets, the partial realised variance and the
naive baselines.

The reference is a numpy port of a pre-registered study's session and target formulas, run on a
synthetic one-minute fixture of 29 sessions from 2015-11-02 — the Thanksgiving closure among them
and the 13:00 early close after it — and compared with the package's arithmetic over the same bars:
realised variance on five minutes with the gap, its partial at the decision (`RVd`), the daily log
return, the squared gap, and the event `1{1 − min(L_{t+1..t+h}) / C_t ≥ 10%}`.

The port takes its conventions as arguments. Under the package's it equals the package to rounding
at every entry. Under its own, three deliberate differences show, and only at the entries that read
the sessions they touch:

* a session's close comes from the calendar, never from its last bar, so its grid's last stamp, its
  decision instant and the partial's scaling do not move when the 16:00 bar is missing;
* the closing-cross minute and anything after it are outside the session on an early close as on a
  full day, where the reference kept bars stamped 09:31 to 16:00 by the clock and so took a later
  bar as an early close's close, high and low;
* there is no thirty-bar session filter: a short session is a session.

The study's first session reads its gap as zero, which the package leaves undefined; the port's own
conventions keep that too, and nothing compared here reads it.

A fourth difference is arithmetic and shows under either set of conventions: the package tests the
event as `min L ≤ (1 − threshold)·C_t`, as its catalogue writes it, where the reference tests
`1 − min L / C_t ≥ threshold`. The two agree except at an exact tie, which rounding can put on
either side of the threshold, so the fixture keeps every entry off the tie and one test sets the
package against the reference on it.

The naive library is held to the study's baselines on a longer fixture of 300 sessions, under the
package's conventions, from the study's first origin (the 24th session): its expanding mean and its
mean of the last 22 sessions of realised variance, the squared gap and the log return as
`expanding_mean` and `trailing_mean_22`; its expanding and 250-session 5% quantiles of the log
return as `expanding_quantile` and `trailing_quantile_250`; its zero-drift forecast of the return
as `zero`; its event rates, the share of every known outcome and of the known outcomes of the last
250 origins, as `expanding_mean` and `trailing_rate_250`; its EWMA of realised variance updated
with today's partial as `ewma_94`; and its Gaussian reflection formula as `reflection_gauss`.
Each is equal to rounding but for four named differences:

* the first session's gap is undefined, so the study's expanding means of realised variance and
  its EWMA start at the second session, the first whose value is defined;
* the study's event rates are raw shares, and the package's are smoothed to
  `(events + ½) / (count + 1)`, so the comparison smooths the study's counts;
* the study's reflection reads the mean variance over the horizon forecast by its regression of
  realised variance on its own daily, weekly and monthly means, and the package's reads the scale
  `σ̂_t`, so the formula is compared at `σ̂²`;
* the package clips the reflection into `[1/1002, 1 − 1/1002]`.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from kanso.forecast import naive, targets
from kanso.forecast.targets import NO_STAMP, Bars
from kanso.schemas.forecast import ForecastSpec
from tests.forecast import panels

NEW_YORK = ZoneInfo("America/New_York")
MINUTE = 60 * 10**9
OPEN_HM = 570
FULL_HM = 960
EARLY_HM = 780
HORIZONS = (1, 2, 3, 4, 5)
CLOSED = {date(2015, 11, 26)}
EARLY = {date(2015, 11, 27)}
NO_CLOSING_BAR = date(2015, 11, 18)
THRESHOLD = 0.10


@dataclass(frozen=True)
class Day:
    """One day's one-minute bars as a vendor serves them: minutes after New York midnight at each
    bar's end, pre-market and closing-cross bars among them, and the calendar's close."""

    day: date
    close_hm: int
    hm: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray


def schedule(first: date, count: int) -> Iterator[date]:
    day = first
    while count:
        if day.weekday() < 5 and day not in CLOSED:
            yield day
            count -= 1
        day += timedelta(days=1)


def fixture(count: int = 29, short: date | None = None, seed: int = 20151102) -> list[Day]:
    """Bars that never sit on the event's boundary, gaps of exactly zero on some days, a missing
    minute here and there but never the decision bar, and a 16:00 bar missing on one day."""
    rng = np.random.default_rng(seed)
    days: list[Day] = []
    close = 40.0
    for day in schedule(date(2015, 11, 2), count):
        close_hm = EARLY_HM if day in EARLY else FULL_HM
        minutes = [m for m in range(OPEN_HM + 1, close_hm + 1) if rng.random() > 0.02]
        minutes = sorted(
            {*minutes, close_hm - 10, close_hm} - ({FULL_HM} if day == NO_CLOSING_BAR else set())
        )
        if day == short:
            minutes = list(range(OPEN_HM + 1, OPEN_HM + 21))
        after = [close_hm + 1] + (
            list(range(close_hm + 2, close_hm + 31)) if close_hm < FULL_HM else []
        )
        hm = [540, *minutes, *after]
        opening = close if rng.random() < 0.3 else close * np.exp(rng.normal(0, 0.02))
        price = opening * np.exp(rng.normal(0, 0.01))  # the pre-market bar's own open
        o, h, low, c = [], [], [], []
        for minute in hm:
            start = opening if minute == hm[1] else price
            drift = 0.004 if minute > close_hm else 0.0
            price = start * np.exp(rng.normal(drift, 0.003))
            o.append(start)
            h.append(max(start, price) * np.exp(abs(rng.normal(0, 0.001))))
            low.append(min(start, price) * np.exp(-abs(rng.normal(0, 0.001))))
            c.append(price)
        days.append(Day(day, close_hm, np.array(hm), *(np.array(x) for x in (o, h, low, c))))
        inside = np.array(hm) <= close_hm
        close = float(np.array(c)[inside][-1])
    return days


def reference(days: list[Day], calendar: bool) -> dict[str, np.ndarray]:
    """The study's `sessions()`, ported to numpy: with `calendar`, under the package's three
    conventions; without, under its own."""
    rows: list[dict[str, Any]] = []
    for d in days:
        keep = (d.hm >= OPEN_HM + 1) & (d.hm <= (d.close_hm if calendar else FULL_HM))
        hm, c = d.hm[keep], d.c[keep]
        last = d.close_hm if calendar else int(hm[-1])
        dec = np.flatnonzero(hm <= last - 10)
        if (not calendar and len(hm) < 30) or len(dec) == 0:
            continue
        o0 = d.o[keep][0]
        stamps = np.arange(OPEN_HM + 5, last + 1, 5)
        idx = np.searchsorted(hm, stamps, side="right") - 1
        grid = np.concatenate([[o0], np.where(idx >= 0, c[np.clip(idx, 0, None)], o0)])
        lr = np.diff(np.log(grid))
        dstamp = last - 10 if calendar else int(hm[dec[-1]])
        reached = int(np.searchsorted(stamps, dstamp, side="right"))
        part = lr[:reached]
        elapsed = reached * 5 if calendar else max(dstamp - OPEN_HM, 1)
        rows.append(
            {
                "O": o0,
                "H": d.h[keep].max(),
                "L": d.low[keep].min(),
                "C": c[-1],
                "rv_in": float(np.sum(lr**2)),
                "rv_in_dec": float(np.sum(part**2)) * ((last - OPEN_HM) / elapsed),
            }
        )
    s = {key: np.array([row[key] for row in rows]) for key in rows[0]}
    ov = np.log(s["O"] / np.r_[np.nan, s["C"][:-1]]) ** 2
    s["ov"] = ov if calendar else np.nan_to_num(ov, nan=0.0)
    s["RV"], s["RVd"] = s["rv_in"] + s["ov"], s["rv_in_dec"] + s["ov"]
    s["r"] = np.r_[np.nan, np.log(s["C"][1:] / s["C"][:-1])]
    return s


def reference_targets(s: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    n = len(s["C"])

    def shift(a: np.ndarray, h: int) -> np.ndarray:
        out = np.full(n, np.nan)
        out[: max(n - h, 0)] = a[h:]
        return out

    mae = np.full((n, len(HORIZONS)), np.nan)
    for column, h in enumerate(HORIZONS):
        for t in range(n - h):
            mae[t, column] = 1 - np.min(s["L"][t + 1 : t + h + 1]) / s["C"][t]
    assert np.nanmin(np.abs(mae - THRESHOLD)) > 1e-9, "the fixture sits on the event's boundary"
    return {
        "rv": np.column_stack([shift(s["RV"], h) for h in HORIZONS]),
        "log_return": np.column_stack([shift(s["r"], h) for h in HORIZONS]),
        "gap": np.column_stack([shift(s["ov"], h) for h in HORIZONS]),
        "event": np.where(np.isfinite(mae), (mae >= THRESHOLD).astype(float), np.nan),
        "rvd": s["RVd"],
    }


def instant(day: date, hm: int) -> int:
    local = datetime.combine(day, time()) + timedelta(minutes=hm)
    return int(local.replace(tzinfo=NEW_YORK).timestamp()) * 10**9


def panel(days: list[Day]) -> Bars:
    """The package's slots: one-minute, from the calendar's open to its close, by `ts_init`."""
    opens = np.array([instant(d.day, OPEN_HM) for d in days], dtype=np.int64)
    closes = np.array([instant(d.day, d.close_hm) for d in days], dtype=np.int64)
    width = FULL_HM - OPEN_HM
    ohlcv = np.full((len(days), width, 5), np.nan)
    stamps = np.full((len(days), width), NO_STAMP, dtype=np.int64)
    for s, d in enumerate(days):
        for k, minute in enumerate(d.hm):
            if OPEN_HM < minute <= d.close_hm:
                slot = minute - OPEN_HM - 1
                ohlcv[s, slot] = (d.o[k], d.h[k], d.low[k], d.c[k], 1.0)
                stamps[s, slot] = instant(d.day, int(minute))
    return Bars(opens, closes, closes - 10 * MINUTE, MINUTE, ohlcv, stamps, int(closes[-1]))


def spec(quantity: str, params: dict[str, Any], functional: Any = "mean") -> ForecastSpec:
    return ForecastSpec.model_validate(
        {
            "target": {"instrument": "AAA.XNAS", "quantity": quantity, "params": params},
            "functional": functional,
            "horizons": list(HORIZONS),
            "decision": {"before_close": "10m"},
            "panel": {"grid": "1m", "instruments": ["AAA.XNAS"]},
        }
    )


def package_targets(bars: Bars) -> dict[str, np.ndarray]:
    def run(quantity: str, params: dict[str, Any], functional: str = "mean") -> targets.Outcomes:
        return targets.compute(targets.resolve(spec(quantity, params, functional)), bars)

    rv = run("realised_variance", {"grid": "5m", "gap": True, "span": "day"})
    event = {"direction": "down", "threshold": THRESHOLD, "from": "origin_close"}
    assert rv.partial is not None
    return {
        "rv": rv.y,
        "log_return": run("log_return", {"span": "day"}).y,
        "gap": run("gap", {"power": 2}).y,
        "event": run("path_event", event, "probability").y,
        "rvd": rv.partial,
    }


def reads(name: str, sessions: int) -> np.ndarray:
    """Which sessions each entry of a target reads: origins × horizons × sessions (the partial:
    origins × sessions)."""
    t = np.arange(sessions)[:, None, None]
    h = np.array(HORIZONS)[None, :, None]
    s = np.arange(sessions)[None, None, :]
    if name == "event":
        return (s == t) | ((s > t) & (s <= t + h))
    if name == "rvd":
        return (s[0] == t[:, :, 0]) | (s[0] == t[:, :, 0] - 1)
    return (s == t + h) | (s == t + h - 1)


DAYS = fixture()
BARS = panel(DAYS)
PACKAGE = package_targets(BARS)
SESSIONS = [d.day for d in DAYS]


def test_the_fixture_holds_what_the_comparison_needs() -> None:
    assert len(SESSIONS) == 29 and date(2015, 11, 26) not in SESSIONS
    assert set(SESSIONS) >= EARLY and NO_CLOSING_BAR in SESSIONS
    assert np.nansum(PACKAGE["event"]) > 0 and np.nansum(1 - PACKAGE["event"]) > 0
    assert (PACKAGE["gap"][np.isfinite(PACKAGE["gap"])] == 0).any()


@pytest.mark.parametrize("name", ["rv", "log_return", "gap", "event", "rvd"])
def test_the_package_reproduces_the_reference_under_the_package_s_conventions(name: str) -> None:
    expected = reference_targets(reference(DAYS, calendar=True))[name]
    np.testing.assert_allclose(PACKAGE[name], expected, rtol=1e-12, atol=0)
    assert np.isfinite(PACKAGE[name]).sum() >= 20


@pytest.mark.parametrize("name", ["rv", "log_return", "gap", "event", "rvd"])
def test_the_reference_s_own_conventions_differ_only_where_its_sessions_differ(name: str) -> None:
    own = reference_targets(reference(DAYS, calendar=False))[name]
    differing = [SESSIONS.index(day) for day in sorted(EARLY | {NO_CLOSING_BAR})]
    touched = reads(name, len(SESSIONS))[..., differing].any(axis=-1)
    if name == "rvd":
        touched[0] = True  # the study's first gap is zero
    np.testing.assert_allclose(PACKAGE[name][~touched], own[~touched], rtol=1e-12, atol=0)
    early = reads(name, len(SESSIONS))[..., SESSIONS.index(min(EARLY))]
    moved = ~np.isclose(PACKAGE[name], own, rtol=1e-12, atol=0, equal_nan=True)
    if name != "event":
        assert moved[early].any(), "the early close's closing cross no longer moves the reference"
    if name in ("rv", "rvd"):
        missing = reads(name, len(SESSIONS))[..., SESSIONS.index(NO_CLOSING_BAR)]
        assert moved[missing].any(), "a missing 16:00 bar no longer moves the reference's grid"


def test_a_short_session_is_kept_where_the_reference_dropped_it() -> None:
    short = date(2015, 11, 10)
    days = fixture(count=12, short=short)
    bars = panel(days)
    package = package_targets(bars)
    at = [d.day for d in days].index(short)
    np.testing.assert_allclose(
        package["rv"], reference_targets(reference(days, calendar=True))["rv"], rtol=1e-12, atol=0
    )
    assert np.isfinite(package["rv"][at - 1, 0]) and np.isfinite(package["log_return"][at - 1, 0])
    own = reference(days, calendar=False)
    assert len(own["C"]) == len(days) - 1
    kept = [s for s in range(1, len(days)) if s not in (at, at + 1)]
    session_rv = np.r_[np.nan, package["rv"][:-1, 0]]  # origin s − 1's next session is s
    rows = [s if s < at else s - 1 for s in kept]
    np.testing.assert_allclose(session_rv[kept], own["RV"][rows], rtol=1e-12, atol=0)


def test_at_an_exact_tie_the_package_counts_the_event_the_reference_s_ratio_rounds_away() -> None:
    """A close of 50 and a low of 45 the next session is a fall of exactly ten per cent: the
    package's `45 ≤ 0.9 × 50` holds, and the reference's `1 − 45/50`, rounded to
    0.09999999999999998, falls short of 0.10."""
    flat, tie = [(50.0, 50.0, 50.0, 50.0)] * 6, [(50.0, 50.0, 45.0, 48.0)] * 6
    bars = panels.panel([flat, tie, *[flat] * len(HORIZONS)])
    event = {"direction": "down", "threshold": THRESHOLD, "from": "origin_close"}
    package = targets.compute(targets.resolve(spec("path_event", event, "probability")), bars)
    assert package.y[0].tolist() == [1.0] * len(HORIZONS)
    low, close = 45.0, 50.0
    assert not 1 - low / close >= THRESHOLD and low <= (1 - THRESHOLD) * close


# --- the naive library ----------------------------------------------------------------------

LONG = 300
"""The long fixture's sessions: enough for the study's 250-session windows to fill."""
STUDY = np.arange(23, LONG)
"""The origins the study computes its baselines at."""


@pytest.fixture(scope="module")
def long() -> tuple[dict[str, np.ndarray], Bars]:
    days = fixture(count=LONG)
    return reference(days, calendar=True), panel(days)


def members(
    bars: Bars,
    quantity: str,
    params: dict[str, Any],
    names: tuple[str, ...],
    functional: Any = "mean",
) -> dict[str, np.ndarray]:
    target = targets.resolve(spec(quantity, params, functional))
    read = naive.inputs(target, bars, targets.compute(target, bars))
    return naive.forecasts(read, [naive.catalogue()[name] for name in names])


def every_horizon(values: np.ndarray) -> np.ndarray:
    return np.repeat(np.asarray(values, dtype=float)[:, None], len(HORIZONS), axis=1)


def test_the_mean_members_reproduce_the_study_s_baselines_of_realised_variance(
    long: tuple[dict[str, np.ndarray], Bars],
) -> None:
    s, bars = long
    found = members(
        bars,
        "realised_variance",
        {"grid": "5m", "gap": True, "span": "day"},
        ("expanding_mean", "trailing_mean_22", "ewma_94"),
    )
    rv, rvd = s["RV"], s["RVd"]
    assert np.isnan(rv[0]) and np.isfinite(rv[1:]).all()
    exp_rv = [np.mean(rv[1:t]) for t in STUDY]
    tr_rv = [np.mean(rv[t - 22 : t]) for t in STUDY]
    ewma = np.full(LONG, np.nan)
    ewma[1] = rv[1]
    for t in range(2, LONG):
        ewma[t] = 0.94 * ewma[t - 1] + 0.06 * rv[t]
    ewma_dec = np.full(LONG, np.nan)
    ewma_dec[2:] = 0.94 * ewma[1:-1] + 0.06 * rvd[2:]
    np.testing.assert_allclose(found["expanding_mean"][STUDY], every_horizon(exp_rv), rtol=1e-12)
    np.testing.assert_allclose(found["trailing_mean_22"][STUDY], every_horizon(tr_rv), rtol=1e-12)
    np.testing.assert_allclose(found["ewma_94"][2:], every_horizon(ewma_dec[2:]), rtol=1e-12)


def test_the_quantile_members_reproduce_the_study_s_baselines_of_the_log_return(
    long: tuple[dict[str, np.ndarray], Bars],
) -> None:
    s, bars = long
    found = members(
        bars,
        "log_return",
        {"span": "day"},
        ("expanding_quantile", "trailing_quantile_250"),
        {"quantile": 0.05},
    )
    r = s["r"]
    exq = [np.quantile(r[1:t], 0.05) for t in STUDY]
    trq = [np.quantile(r[t - 250 : t], 0.05) for t in range(251, LONG)]
    np.testing.assert_allclose(found["expanding_quantile"][STUDY], every_horizon(exq), rtol=1e-12)
    np.testing.assert_allclose(found["trailing_quantile_250"][251:], every_horizon(trq), rtol=1e-12)
    assert np.isnan(found["trailing_quantile_250"][:250]).all()


def test_the_mean_members_reproduce_the_study_s_baselines_of_the_squared_gap_and_the_return(
    long: tuple[dict[str, np.ndarray], Bars],
) -> None:
    s, bars = long
    gaps = members(bars, "gap", {"power": 2}, ("expanding_mean", "trailing_mean_22"))
    g2 = s["ov"]
    exp_g2 = [np.mean(g2[1:t]) for t in STUDY]
    tr_g2 = [np.mean(g2[t - 22 : t]) for t in STUDY]
    np.testing.assert_allclose(gaps["expanding_mean"][STUDY], every_horizon(exp_g2), rtol=1e-12)
    np.testing.assert_allclose(gaps["trailing_mean_22"][STUDY], every_horizon(tr_g2), rtol=1e-12)
    returns = members(bars, "log_return", {"span": "day"}, ("zero", "expanding_mean"))
    exp_r = [np.mean(s["r"][1:t]) for t in STUDY]
    np.testing.assert_array_equal(returns["zero"], np.zeros((LONG, len(HORIZONS))))
    np.testing.assert_allclose(returns["expanding_mean"][STUDY], every_horizon(exp_r), rtol=1e-12)


def test_the_rate_members_are_the_study_s_event_baselines_smoothed(
    long: tuple[dict[str, np.ndarray], Bars],
) -> None:
    s, bars = long
    event = {"direction": "down", "threshold": THRESHOLD, "from": "origin_close"}
    found = members(
        bars, "path_event", event, ("expanding_mean", "trailing_rate_250"), "probability"
    )
    target = targets.resolve(spec("path_event", event, "probability"))
    y = targets.compute(target, bars).y
    count = len(s["C"])
    for column, h in enumerate(HORIZONS):
        mae = np.full(count, np.nan)
        for t in range(count - h):
            mae[t] = 1 - np.min(s["L"][t + 1 : t + h + 1]) / s["C"][t]
        e = np.where(np.isfinite(mae), (mae >= THRESHOLD).astype(float), np.nan)
        np.testing.assert_array_equal(y[:, column], e)
        assert 0 < np.nansum(e) < np.isfinite(e).sum()
        for t in range(h + 30, count):
            known = e[: t - h]
            known = known[np.isfinite(known)]
            b0 = known.mean()  # the study's share of every known outcome, unsmoothed
            assert found["expanding_mean"][t, column] == pytest.approx(
                (b0 * len(known) + 0.5) / (len(known) + 1), rel=1e-12
            )
            recent = e[max(0, t - 250) : t - h]
            recent = recent[np.isfinite(recent)]
            if len(recent) < 50:
                assert np.isnan(found["trailing_rate_250"][t, column])
                continue
            b1 = recent.mean()  # the study's share over the last 250 origins, unsmoothed
            assert found["trailing_rate_250"][t, column] == pytest.approx(
                (b1 * len(recent) + 0.5) / (len(recent) + 1), rel=1e-12
            )


def test_the_gaussian_reflection_is_the_study_s_formula_at_the_scale(
    long: tuple[dict[str, np.ndarray], Bars],
) -> None:
    s, bars = long
    event = {"direction": "down", "threshold": THRESHOLD, "from": "origin_close"}
    found = members(bars, "path_event", event, ("reflection_gauss",), "probability")
    rv, rvd = s["RV"], s["RVd"]
    sigma = np.full(LONG, np.nan)
    for t in range(5, LONG):
        sigma[t] = math.sqrt((rv[t - 4 : t].sum() + rvd[t]) / 5)
    bound = 0.5 / 501
    for column, h in enumerate(HORIZONS):
        # The study's reflection, min(2Φ(ln(1 − thr) / √(h F̄)), 1), with σ̂² for its forecast F̄.
        z = math.log(1 - THRESHOLD) / np.sqrt(h * sigma**2)
        study = np.minimum(2 * 0.5 * (1.0 + np.vectorize(math.erf)(z / math.sqrt(2.0))), 1.0)
        np.testing.assert_allclose(
            found["reflection_gauss"][:, column], np.clip(study, bound, 1 - bound), rtol=1e-12
        )
    assert np.isnan(found["reflection_gauss"][:5]).all()
    assert np.isfinite(found["reflection_gauss"][5:]).all()
