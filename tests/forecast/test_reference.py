"""A run's reference: the scored set, the fold weights, the strongest naive per horizon, every
refusal, and the bytes it is stored as.

The panels here are built by hand — one session a calendar day of six five-minute slots on a
seeded random walk, decided ten minutes before each close — except the last test's, which is read
from a catalog on the US equity calendar. Each holds `HISTORY` sessions before its window, the
fewest a reference is struck on at the horizons 1 and 2, so every member of the library is defined
from the window's first origin.
"""

from __future__ import annotations

import json
import math
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from kanso.criteria import reality
from kanso.criteria.run import day_of, midnight_ns
from kanso.data.closures import US_EQUITY
from kanso.errors import PreconditionError, ValidationError
from kanso.forecast import naive, reference, targets
from kanso.forecast.losses import LOSSES
from kanso.forecast.panel import BUILDER, Panel
from kanso.forecast.targets import Bars
from tests.forecast import test_panel
from tests.forecast.panels import DAY, ahead, panel
from tests.forecast.test_targets import spec

RV = spec("realised_variance", {"grid": "5m", "gap": True, "span": "day"})
INSTRUMENT = RV.target.instrument
HISTORY = naive.NAIVE_HISTORY + 2
"""The sessions before a window that the library needs at the horizons 1 and 2."""
QUANTILE = spec("log_return", {"span": "day"}, functional={"quantile": 0.05})
EVENT = spec("path_event", {"direction": "down", "threshold": 0.01}, functional="probability")
SCORED_BY = [(RV, "qlike"), (QUANTILE, "pinball"), (EVENT, "brier")]
"""A target whose partial members, one whose scaled members and one whose reflections a hole
could knock out of the bar, each with a loss that scores it."""


def walk(
    sessions: int, seed: int = 3, flat: tuple[int, ...] = (), empty: tuple[int, ...] = ()
) -> Bars:
    """Six five-minute slots a session on a random walk; a `flat` session trades at the last
    close all day, an `empty` one holds no bar."""
    rng = np.random.default_rng(seed)
    price = 100.0
    rows: list[Any] = []
    for s in range(sessions):
        if s in empty:
            rows.append(None)
            continue
        row = []
        for _ in range(6):
            start = price
            if s not in flat:
                price *= math.exp(rng.normal(0.0, 0.01))
            high, low = max(start, price), min(start, price)
            if s not in flat:
                high, low = high * 1.002, low * 0.998
            row.append((start, high, low, price))
        rows.append(row)
    return panel(rows, lengths=[6] * sessions)


def made(bars: Bars, first: int, missing: tuple[int, ...] = (), target: str = INSTRUMENT) -> Panel:
    """A panel of `bars` whose window runs from session `first` to the last."""
    days = tuple(day_of(int(opened)) for opened in bars.opens)
    return Panel(
        target=target,
        window=(days[first], days[-1]),
        warmup=first,
        days=days,
        span=(midnight_ns(days[0]), midnight_ns(days[-1]) + DAY),
        bars={target: bars},
        daily={},
        signals={},
        missing=np.isin(np.arange(len(days)), missing),
        clipped=np.zeros(len(days), dtype=bool),
        grid="5m",
        basis={target: np.ones(len(days))},
        schedule=ahead(bars, 2),
        sha="5" * 64,
    )


def test_a_reference_scores_the_window_against_its_strongest_eligible_member() -> None:
    bars = walk(HISTORY + 20)
    found = reference.build(made(bars, HISTORY), RV, loss="qlike", folds=3)
    resolved = targets.resolve(RV)
    outcomes = targets.compute(resolved, bars)

    assert found.scored.tolist() == [HISTORY <= t <= HISTORY + 17 for t in range(HISTORY + 20)]
    assert found.weights.sum() == pytest.approx(1.0)
    assert (found.weights[~found.scored] == 0).all()
    assert list(found.naives) == list(naive.offered(resolved))
    assert all(values.dtype == np.float32 for values in found.naives.values())
    assert found.refused == naive.refusals(resolved) and "zero" in found.refused
    np.testing.assert_array_equal(found.y, outcomes.y)
    np.testing.assert_array_equal(found.stamps, outcomes.stamps)
    assert found.partial is not None and outcomes.partial is not None
    np.testing.assert_array_equal(found.partial, outcomes.partial)
    np.testing.assert_array_equal(found.decisions, bars.decisions)
    assert (found.target, found.loss, found.tau, found.horizons) == (
        targets.digest(resolved),
        "qlike",
        None,
        (1, 2),
    )
    assert (found.panel_sha, found.builder, found.folds) == ("5" * 64, BUILDER, 3)
    assert all(why == (None, None) for why in found.reasons.values())
    for column in range(2):
        eligible = {
            name: losses[column]
            for name, losses in found.losses.items()
            if losses[column] is not None
        }
        assert found.strongest[column] == min(eligible, key=lambda name: eligible[name])
        assert found.normaliser[column] == eligible[found.strongest[column]]
        np.testing.assert_array_equal(
            found.baseline[:, column], found.naives[found.strongest[column]][:, column]
        )


def test_a_copy_of_any_stored_member_scores_at_most_zero_under_the_reference_s_weights() -> None:
    found = reference.build(made(walk(HISTORY + 30, seed=11), HISTORY), RV, loss="squared", folds=4)
    origins = np.flatnonzero(found.scored)
    rule = LOSSES["squared"]
    for column in range(len(found.horizons)):
        for name, values in found.naives.items():
            if found.reasons[name][column] is not None:
                continue
            answer = values[origins, column].astype(np.float64)
            loss = math.fsum(
                (found.weights[origins] * rule(found.y[origins, column], answer)).tolist()
            )
            assert 1 - loss / found.normaliser[column] <= 0, name


def test_no_origin_is_scored_whose_stretch_from_the_session_before_holds_a_missing_one() -> None:
    gone = HISTORY + 5
    bars = walk(HISTORY + 20, empty=(gone,))
    found = reference.build(made(bars, HISTORY, missing=(gone,)), RV, loss="qlike", folds=2)
    # Origins gone − 2 and gone − 1 read it as an outcome, gone is it, and gone + 1's gap reads
    # its close.
    assert not found.scored[gone - 2 : gone + 2].any()
    assert found.scored[[gone - 3, gone + 2]].all()


@pytest.mark.parametrize(("forecast", "loss"), SCORED_BY)
def test_a_missing_session_inside_the_window_leaves_every_member_eligible(
    forecast: Any, loss: str
) -> None:
    gone = HISTORY + 15
    whole = reference.build(made(walk(HISTORY + 40), HISTORY), forecast, loss=loss, folds=3)
    holed = made(walk(HISTORY + 40, empty=(gone,)), HISTORY, missing=(gone,))
    found = reference.build(holed, forecast, loss=loss, folds=3)
    # Scored, the origin after it would hold no σ̂ — its gap reads the missing close — and every
    # member that reads the scale or a partial with the gap would leave the bar at every origin.
    assert np.isnan(targets.scale(holed.bars[INSTRUMENT])[gone + 1])
    assert not found.scored[gone + 1]
    assert found.reasons == whole.reasons
    assert all(why == (None, None) for why in found.reasons.values())


@pytest.mark.parametrize(("forecast", "loss"), SCORED_BY)
def test_a_session_whose_bars_all_print_after_its_decision_is_unscored_and_bars_no_member(
    forecast: Any, loss: str
) -> None:
    late = HISTORY + 15
    bars = walk(HISTORY + 40)
    ohlcv, stamps = bars.ohlcv.copy(), bars.stamps.copy()
    ohlcv[late, :5], stamps[late, :5] = math.nan, targets.NO_STAMP
    held = Bars(bars.opens, bars.closes, bars.decisions, bars.slot, ohlcv, stamps, bars.through)
    found = reference.build(made(held, HISTORY), forecast, loss=loss, folds=3)
    whole = reference.build(made(bars, HISTORY), forecast, loss=loss, folds=3)
    assert not targets.decided(held)[late] and np.isnan(targets.scale(held)[late])
    assert not found.scored[late] and found.scored[[late - 1, late + 1]].all()
    assert found.reasons == whole.reasons
    assert all(why == (None, None) for why in found.reasons.values())


def test_a_missing_session_that_keeps_its_bars_is_unscored_and_still_history() -> None:
    gone = HISTORY + 5
    count = HISTORY + 20
    bars = walk(count)
    whole = reference.build(made(bars, HISTORY), RV, loss="qlike", folds=2)
    quiet = reference.build(made(bars, HISTORY, missing=(gone,)), RV, loss="qlike", folds=2)
    touched = list(range(gone - 2, gone + 2))
    assert whole.scored[touched].all() and not quiet.scored[touched].any()
    np.testing.assert_array_equal(quiet.scored, whole.scored & ~np.isin(range(count), touched))
    for name, values in whole.naives.items():
        np.testing.assert_array_equal(quiet.naives[name], values)


def test_only_origins_dated_in_the_window_whose_last_target_session_is_in_it_are_scored() -> None:
    count = HISTORY + 20
    held = made(walk(count), HISTORY)
    window = (held.days[HISTORY + 5], held.days[HISTORY + 15])
    found = reference.build(held, RV, loss="qlike", folds=1, window=window)
    assert found.scored.tolist() == [HISTORY + 5 <= t <= HISTORY + 13 for t in range(count)]
    assert found.window == window
    np.testing.assert_allclose(found.weights[found.scored], 1 / 9)


def test_each_fold_weighs_alike_however_many_origins_it_scores() -> None:
    bars = walk(12)
    days = tuple(day_of(int(opened)) for opened in bars.opens)
    window = (days[0], days[9])
    scored = np.array([True] * 8 + [False] * 4)
    weights = reference.fold_weights(bars.decisions, scored, window, 3)
    # Ten days in three spans of 3⅓, each origin decided at 14:50 UTC: the first span holds days
    # 0-2, the second 3-6 and the third 7-9, so the eight scored origins fall three, four and one.
    np.testing.assert_allclose(weights, [1 / 9] * 3 + [1 / 12] * 4 + [1 / 3] + [0] * 4)
    assert weights.sum() == pytest.approx(1.0)
    equal = reference.fold_weights(bars.decisions, np.array([True] * 10 + [False] * 2), window, 2)
    np.testing.assert_allclose(equal[:10], 1 / 10)


def test_an_origin_decided_on_a_fold_edge_falls_in_the_later_fold_as_the_reality_check_s() -> None:
    window = (date(2024, 1, 1), date(2024, 1, 2))
    edge, hour = midnight_ns(window[1]), 3600 * 10**9
    decisions = np.array([edge - hour, edge, edge + hour], dtype=np.int64)
    weights = reference.fold_weights(decisions, np.ones(3, dtype=bool), window, 2)
    # The spans are [1 Jan, 2 Jan) and [2 Jan, 3 Jan): the instant on the edge opens the second.
    np.testing.assert_allclose(weights, [1 / 2, 1 / 4, 1 / 4])
    bounds = (midnight_ns(window[0]), midnight_ns(window[1] + timedelta(days=1)))
    grid = reality.layout(SimpleNamespace(bounds=bounds, period_ends_ns=decisions), 2)  # type: ignore[arg-type]
    assert grid is not None and grid.folds == (0, 1, 1)


@pytest.mark.parametrize("hours", ["regular", "all"])
def test_what_a_window_can_score_is_read_off_the_calendar_as_the_scored_set_finds_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, hours: str
) -> None:
    """Thanksgiving week whole: the sessions, the decision instants — the early close's among
    them — and the scored origins that weigh the folds are the ones a panel of the window gives a
    reference, with no point of it read. A window a fold of which can score nothing is refused as
    the reference refuses it."""
    before: list[date] = []
    day = test_panel.WINDOW[0]
    while len(before) < HISTORY:
        day -= timedelta(days=1)
        if not US_EQUITY.closed(day):
            before.append(day)
    inside = [day for day in test_panel.SESSIONS if day >= test_panel.WINDOW[0]]
    days = [*reversed(before), *inside]
    asked, points = test_panel.spec(), test_panel.week(days=days)
    if hours == "all":
        asked = test_panel.all_hours(horizons=[1])
        points += [each for day in days for each in test_panel.outside_bars("AAA", day)]
    held = test_panel.made(test_panel.store(tmp_path, points), asked, warmup=HISTORY)
    built = reference.build(held, asked, loss="qlike", folds=2)
    weighed: list[Any] = []
    weigh = reference.fold_weights

    def spy(*given: Any) -> Any:
        weighed.append(given)
        return weigh(*given)

    monkeypatch.setattr(reference, "fold_weights", spy)
    reference.scorable(US_EQUITY, asked, test_panel.WINDOW, 2)

    ((decisions, scored, window, folds),) = weighed
    own = slice(HISTORY, None)
    assert decisions.tolist() == built.decisions[own].tolist()
    assert scored.tolist() == built.scored[own].tolist()
    # Two sessions ahead leave the last two origins out, and so does one session ahead over whole
    # trade dates: the last session's ends after the window's reads do.
    assert scored.tolist() == [True] * 4 + [False] * 2
    assert (window, folds) == (test_panel.WINDOW, 2)
    assert date(2024, 11, 29) in held.days, "the early close is one of its sessions"
    with pytest.raises(PreconditionError, match="fold 3 of the 3 equal spans"):
        reference.scorable(US_EQUITY, asked, test_panel.WINDOW, 3)


def test_a_window_the_calendar_ends_with_is_refused_as_its_panel_would_be(tmp_path: Path) -> None:
    """The sessions a window's last origins forecast are dates a panel of it states, so one that
    ends with its calendar is refused off the calendar, in the words its panel is refused in."""
    ends = replace(US_EQUITY, last=test_panel.WINDOW[1])
    said = f"window: its last session, {test_panel.WINDOW[1]}, names the"
    with pytest.raises(PreconditionError) as refused:
        reference.scorable(ends, test_panel.spec(), test_panel.WINDOW, 2)
    assert refused.value.message.startswith(said)


def test_a_fold_that_scores_no_origin_is_refused() -> None:
    bars = walk(12)
    days = tuple(day_of(int(opened)) for opened in bars.opens)
    scored = np.array([True] * 5 + [False] * 7)
    with pytest.raises(PreconditionError, match="fold 2 of the 2 equal spans") as refused:
        reference.fold_weights(bars.decisions, scored, (days[0], days[9]), 2)
    assert refused.value.remedy is not None and "[research] folds" in refused.value.remedy
    with pytest.raises(ValidationError, match="folds: 0 is not a positive number"):
        reference.fold_weights(bars.decisions, scored, (days[0], days[9]), 0)
    with pytest.raises(ValueError, match="decided outside the window"):
        reference.fold_weights(bars.decisions, scored, (days[1], days[9]), 1)


@pytest.mark.parametrize(
    ("change", "error", "message"),
    [
        ({"loss": "brier"}, ValidationError, "objective: brier does not score a mean"),
        ({"target": "BBB.XNAS"}, ValueError, "the panel is of BBB.XNAS"),
        ({"window": "outside"}, ValueError, "is not inside the panel's"),
        ({"window": "last"}, PreconditionError, "scores no origin of AAA.XNAS"),
        (
            {"first": HISTORY - 1},
            PreconditionError,
            f"has {HISTORY - 1} session\\(s\\) of AAA.XNAS before it",
        ),
    ],
)
def test_a_reference_that_cannot_be_struck_is_refused_by_name(
    change: dict[str, Any], error: type[Exception], message: str
) -> None:
    bars = walk(HISTORY + 15)
    held = made(bars, change.get("first", HISTORY), target=change.get("target", INSTRUMENT))
    windows = {
        "outside": (held.days[0], held.days[-1] + timedelta(days=1)),
        "last": (held.days[-1], held.days[-1]),
    }
    with pytest.raises(error, match=message) as refused:
        reference.build(
            held,
            RV,
            loss=change.get("loss", "qlike"),
            folds=1,
            window=windows.get(change.get("window", "")),
        )
    remedy = getattr(refused.value, "remedy", None)
    if change.get("loss"):
        assert remedy == "set objective.id to skill_squared or skill_qlike or skill_poisson"
    if change.get("first"):
        assert remedy == (
            f"raise warmup.sessions to at least {HISTORY} in hypotheses/ID/hypothesis.yaml, "
            "then re-pin it with `kanso hyp add hypotheses/ID/hypothesis.yaml`"
        )
    if change.get("window") == "last":
        assert remedy is not None and remedy.endswith(f"`kanso hyp add {reference.HYPOTHESIS}`")


def test_a_horizon_no_member_is_eligible_at_is_refused_naming_each_member_s_reason() -> None:
    # The catalog holds nothing before the window: the first origin is unscored, since the gap of
    # its session reads a missing close, and the next has no defined value behind it.
    count = HISTORY + 15
    held = made(walk(count, empty=tuple(range(HISTORY))), HISTORY, missing=tuple(range(HISTORY)))
    first = held.days[HISTORY + 1]
    with pytest.raises(
        PreconditionError, match=f"no naive member is eligible at h = 1 from {first}: ewma_94 "
    ) as refused:
        reference.build(held, RV, loss="qlike", folds=1)
    assert f"undefined at 1 of 12 scored origins, the first {first}" in refused.value.message
    assert refused.value.remedy is not None
    assert refused.value.remedy.startswith("fill the missing sessions with `kanso data backfill")


def test_an_observed_outcome_the_loss_cannot_score_is_refused_naming_the_session() -> None:
    plain = spec("realised_variance", {"grid": "5m", "gap": False, "span": "day"})
    held = made(walk(HISTORY + 15, flat=(HISTORY + 2,)), HISTORY)
    with pytest.raises(
        PreconditionError, match=f"realised_variance is 0 at origin {held.days[HISTORY]}, h = 2"
    ):
        reference.build(held, plain, loss="qlike", folds=1)
    assert reference.build(held, plain, loss="squared", folds=1).scored[HISTORY + 1]


def test_a_horizon_a_member_forecasts_exactly_is_refused() -> None:
    still = spec("log_return", {"span": "day"})
    count = HISTORY + 15
    with pytest.raises(
        PreconditionError, match="forecasts every scored outcome at h = 1 exactly"
    ) as refused:
        reference.build(
            made(walk(count, flat=tuple(range(count))), HISTORY), still, loss="squared", folds=1
        )
    assert refused.value.remedy is not None
    assert refused.value.remedy.endswith(f"`kanso hyp add {reference.HYPOTHESIS}`")


def test_a_reference_round_trips_through_its_bytes_and_its_sha_pins_them() -> None:
    held = made(walk(HISTORY + 20), HISTORY)
    found = reference.build(held, RV, loss="qlike", folds=3)
    payload = reference.encode(found)
    back = reference.decode(payload)
    assert reference.encode(back) == payload and back.sha == found.sha
    assert found.sha == reference.build(held, RV, loss="qlike", folds=3).sha
    assert found.sha != reference.build(held, RV, loss="squared", folds=3).sha
    assert back.days == found.days and back.window == found.window
    assert back.naives["ewma_94"].dtype == np.float32 and back.scored.dtype == np.bool_
    np.testing.assert_array_equal(back.naives["ewma_94"], found.naives["ewma_94"])
    np.testing.assert_array_equal(back.y, found.y)
    assert back.losses == found.losses and back.reasons == found.reasons
    document = json.loads(payload)
    assert list(document) == sorted(document) and document["format"] == reference.FORMAT
    returns = reference.build(held, spec("log_return", {"span": "day"}), loss="squared", folds=1)
    assert returns.partial is None and reference.decode(reference.encode(returns)).partial is None
    quantile = spec("log_return", {"span": "day"}, functional={"quantile": 0.1})
    pinned = reference.build(held, quantile, loss="pinball", folds=1)
    assert reference.decode(reference.encode(pinned)).tau == 0.1


def test_a_reference_in_a_format_this_version_does_not_read_is_refused() -> None:
    held = made(walk(HISTORY + 20), HISTORY)
    payload = reference.encode(reference.build(held, RV, loss="qlike", folds=1))
    document = json.loads(payload)
    document["format"] = reference.FORMAT + 1
    with pytest.raises(
        ValidationError, match="format 2 is not the 1 this version reads"
    ) as refused:
        reference.decode(json.dumps(document).encode())
    assert refused.value.remedy is not None
    assert refused.value.remedy.endswith("`kanso research begin ID`")


def test_a_reference_read_from_a_catalog_leaves_out_the_origins_a_missing_session_touches(
    tmp_path: Path,
) -> None:
    gone = date(2024, 12, 2)
    before: list[date] = []
    day = test_panel.WINDOW[0]
    while len(before) < HISTORY:
        day -= timedelta(days=1)
        if not US_EQUITY.closed(day):
            before.append(day)
    inside = [day for day in test_panel.SESSIONS if day >= test_panel.WINDOW[0] and day != gone]
    points = test_panel.week(days=[*reversed(before), *inside])
    held = test_panel.made(test_panel.store(tmp_path, points), warmup=HISTORY)
    assert held.missing_days == (gone,)
    found = reference.build(held, test_panel.spec(), loss="qlike", folds=1)
    # The origins of 2024-11-25 and 2024-11-26 reach their second session before the missing one;
    # every later origin's stretch holds it or runs past the window.
    assert [day for day, kept in zip(held.days, found.scored, strict=True) if kept] == [
        date(2024, 11, 25),
        date(2024, 11, 26),
    ]
    assert found.strongest[0] in found.naives and found.normaliser[0] > 0
    assert found.panel_sha == held.sha
