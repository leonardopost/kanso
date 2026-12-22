"""Forecast targets: the catalogue, a target's resolution, and every outcome's arithmetic.

The hand-computed panel holds four sessions of six five-minute slots, decided ten minutes before
each close (after the fourth slot); each slot is open/high/low/close:

* session 0: 100/101/99/100, 100/102/100/102, 102/103/101/101, 101/101/98/99, 99/100/97/98,
  98/99/85/98.5 — O 100, H 103, L 85, C 98.5;
* session 1: 100/104/100/103, no bar, 103/106/103/105, 105/105/102/104, 104/107/104/106,
  106/106/103/104 — O 100, H 107, L 100, C 104;
* session 2: 104/104/95/96, 96/97/93/94, 94/95/94/95, 95/96/94/96, 96/98/96/97, 97/99/92/93 —
  O 104, H 104, L 92, C 93;
* session 3: 90/91/89/90, 90/92/90/91, 91/91/88/89, 89/90/89/90, 90/95/90/94, 94/96/93/95 —
  O 90, H 96, L 88, C 95;

so the decision prices (the fourth slot's close) are 99, 104, 96 and 90.
"""

from __future__ import annotations

import math
import subprocess
import sys
from dataclasses import replace
from datetime import date, timedelta
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kanso.errors import PreconditionError, ValidationError
from kanso.forecast import targets
from kanso.forecast.targets import HIGH, NO_STAMP, Bars, Extended, Outcomes, Signal, Target
from kanso.schemas.forecast import ForecastSpec, QuantityItem
from tests.forecast.panels import DAY, EVENING, MINUTE, cut, outside, panel

HAND_ROWS: list[list[tuple[float, float, float, float] | None]] = [
    [
        (100, 101, 99, 100),
        (100, 102, 100, 102),
        (102, 103, 101, 101),
        (101, 101, 98, 99),
        (99, 100, 97, 98),
        (98, 99, 85, 98.5),
    ],
    [
        (100, 104, 100, 103),
        None,
        (103, 106, 103, 105),
        (105, 105, 102, 104),
        (104, 107, 104, 106),
        (106, 106, 103, 104),
    ],
    [
        (104, 104, 95, 96),
        (96, 97, 93, 94),
        (94, 95, 94, 95),
        (95, 96, 94, 96),
        (96, 98, 96, 97),
        (97, 99, 92, 93),
    ],
    [
        (90, 91, 89, 90),
        (90, 92, 90, 91),
        (91, 91, 88, 89),
        (89, 90, 89, 90),
        (90, 95, 90, 94),
        (94, 96, 93, 95),
    ],
]
HAND = panel(HAND_ROWS)
HOUR = 60 * MINUTE
AROUND = outside(
    HAND,
    [
        (int(HAND.opens[0]) - HOUR, (100, 110, 100, 101)),
        (int(HAND.closes[0]) + 1, (98, 99, 84, 98)),
        (int(HAND.opens[0]) + EVENING, (98, 99, 97, 98)),
        (int(HAND.opens[0]) + EVENING + 1, (98, 120, 98, 99)),
        (int(HAND.opens[1]), (99, 101, 90, 100)),
        (int(HAND.closes[2]) + HOUR, (93, 94, 80, 90)),
        (int(HAND.opens[3]) - HOUR, (90, 99, 90, 90)),
    ],
)
"""The hand panel with bars outside its sessions: before session 0's open to 110; after its close
to 84, and to 97 at the very end of its trade date; one nanosecond later, so session 1's, to 120,
and one stamped at session 1's open to 90; after session 2's close to 80; before session 3's open
to 99. Its trade dates run H 110, L 84; H 120, L 90; H 104, L 80; and session 3's, whose end the
panel does not reach."""
LAST = HAND.opens + 30 * MINUTE
"""Every hand session's last bar is stamped at its close."""
FIRST = HAND.opens + 5 * MINUTE
NAN = math.nan
LN = math.log
PARKINSON = 4 * math.log(2)


def spec(
    quantity: str,
    params: dict[str, Any],
    horizons: tuple[int, ...] = (1, 2),
    functional: Any = "mean",
    signals: tuple[str, ...] = (),
    grid: str = "5m",
    lead: str = "10m",
) -> ForecastSpec:
    return ForecastSpec.model_validate(
        {
            "target": {"instrument": "AAA.XNAS", "quantity": quantity, "params": params},
            "functional": functional,
            "horizons": list(horizons),
            "decision": {"before_close": lead},
            "panel": {
                "grid": grid,
                "instruments": ["AAA.XNAS"],
                "extended": ["AAA.XNAS"] if params.get("hours") == "all" else [],
                "signals": list(signals),
            },
        }
    )


def target(quantity: str, params: dict[str, Any], **kwargs: Any) -> Target:
    return targets.resolve(spec(quantity, params, **kwargs))


def assert_values(actual: np.ndarray, expected: list[list[float]] | list[float]) -> None:
    np.testing.assert_allclose(actual, np.array(expected, dtype=float), rtol=1e-13, atol=0)


def variance(prices: list[float]) -> float:
    return sum(LN(b / a) ** 2 for a, b in zip(prices, prices[1:], strict=False))


GAPS = [NAN, LN(100 / 98.5), 0.0, LN(90 / 93)]
GRID_10M = [[100, 102, 99, 98.5], [100, 103, 104, 104], [104, 94, 96, 93], [90, 91, 90, 95]]
"""Each hand session's prices on a ten-minute grid: its open, then the last close at or before
each stamp (session 1's second slot is empty, so its first stamp reads the first slot's close)."""

SIGNAL = ("breadth", "advancers")
"""The one signal the catalogue tests declare, and the field they read of it."""


def signal_as_of(bars: Bars) -> dict[tuple[str, str], Signal]:
    """A signal that prints every minute, read as of each decision instant: its value is the
    minute of the session it was read at plus the session's index, so two leads read two values."""
    minutes = (bars.decisions - bars.opens) // MINUTE
    values = (minutes + np.arange(bars.sessions)).astype(np.float64)
    return {SIGNAL: Signal(values=values, stamps=bars.decisions.copy())}


def admitted_params(item: QuantityItem) -> list[dict[str, Any]]:
    """Every combination of values each of the entry's parameters may take on HAND: its choices,
    both booleans, a grid on HAND's five-minute slots, the declared signal and a field of it, and
    a range's low end beside five per cent."""
    options: dict[str, list[Any]] = {}
    for name, kind in item.params.items():
        if name in item.choices:
            options[name] = list(item.choices[name])
        elif kind == "bool":
            options[name] = [True, False]
        elif kind == "duration":
            options[name] = ["5m", "10m"]
        elif kind == "signal":
            options[name] = [SIGNAL[0]]
        elif kind == "str":
            options[name] = [SIGNAL[1]]
        else:
            options[name] = [item.ranges[name][0], 0.05]
    return [dict(zip(options, values, strict=True)) for values in product(*options.values())]


def functional_for(item: QuantityItem, params: dict[str, Any]) -> str:
    """A functional some loss scores for the target these params give."""
    return "probability" if params.get("support", item.support[0]) == "binary" else "mean"


def test_the_shipped_catalogue_is_the_six_quantities_each_filed_by_its_id() -> None:
    items = targets.catalogue()
    assert list(items) == [
        "gap",
        "log_return",
        "path_event",
        "range",
        "realised_variance",
        "signal",
    ]
    for item in items.values():
        assert callable(getattr(targets, item.impl.rsplit(".", 1)[1]))


def test_a_misfiled_quantity_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shipped = (targets.LIBRARY / "range.yaml").read_text(encoding="utf-8")
    (tmp_path / "spread.yaml").write_text(shipped, encoding="utf-8")
    monkeypatch.setattr(targets, "LIBRARY", tmp_path)
    targets.catalogue.cache_clear()
    try:
        with pytest.raises(ValidationError, match="spread.yaml: declares id 'range'"):
            targets.catalogue()
    finally:
        targets.catalogue.cache_clear()


def test_the_arithmetic_imports_neither_the_schemas_nor_the_engine() -> None:
    """The forecaster's child computes a quantity with this module: numpy only at import."""
    script = (
        "import sys, kanso.forecast.targets\n"
        "loaded = [m for m in ('pydantic', 'yaml', 'nautilus_trader', 'kanso.schemas') "
        "if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    subprocess.run([sys.executable, "-c", script], check=True)


def test_realised_variance_sums_squared_grid_returns_with_the_gap() -> None:
    day = targets.compute(
        target("realised_variance", {"grid": "10m", "gap": False, "span": "day"}), HAND
    )
    rv = [variance(prices) for prices in GRID_10M]
    assert_values(day.y, [[rv[1], rv[2]], [rv[2], rv[3]], [rv[3], NAN], [NAN, NAN]])
    np.testing.assert_array_equal(day.stamps[:2], [[LAST[1], LAST[2]], [LAST[2], LAST[3]]])
    gapped = targets.compute(
        target("realised_variance", {"grid": "10m", "gap": True, "span": "day"}), HAND
    )
    with_gap = [r + g**2 for r, g in zip(rv, GAPS, strict=True)]
    assert_values(gapped.y[:, 0], [with_gap[1], with_gap[2], with_gap[3], NAN])


def test_realised_variance_through_sums_the_sessions_up_to_the_horizon() -> None:
    through = targets.compute(
        target("realised_variance", {"grid": "10m", "gap": True, "span": "through"}), HAND
    )
    rv = [variance(prices) + g**2 for prices, g in zip(GRID_10M, GAPS, strict=True)]
    assert_values(
        through.y, [[rv[1], rv[1] + rv[2]], [rv[2], rv[2] + rv[3]], [rv[3], NAN], [NAN] * 2]
    )
    np.testing.assert_array_equal(through.stamps[0], [LAST[1], LAST[2]])


def test_the_realised_variance_partial_is_scaled_from_the_stamps_the_decision_has_seen() -> None:
    """Twenty of thirty minutes are seen, two ten-minute returns: the sum times 30/20."""
    plain = targets.compute(
        target("realised_variance", {"grid": "10m", "gap": False, "span": "day"}), HAND
    ).partial
    seen = [variance(prices[:3]) * 30 / 20 for prices in GRID_10M]
    assert plain is not None
    assert_values(plain, seen)
    gapped = targets.compute(
        target("realised_variance", {"grid": "10m", "gap": True, "span": "day"}), HAND
    ).partial
    assert gapped is not None
    assert_values(gapped, [NAN, *(s + g**2 for s, g in zip(seen[1:], GAPS[1:], strict=True))])


def test_a_grid_that_does_not_divide_the_session_leaves_its_last_stretch_out() -> None:
    """Thirty minutes on a twenty-minute grid: one stamp, from the open to minute twenty."""
    rv = targets.compute(
        target("realised_variance", {"grid": "20m", "gap": False, "span": "day"}), HAND
    )
    assert_values(rv.y[0, 0], LN(104 / 100) ** 2)  # session 1: O 100, minute-20 close 104


def test_log_returns_from_the_origin_close_and_from_the_decision_price() -> None:
    day = targets.compute(target("log_return", {"span": "day"}), HAND)
    assert_values(
        day.y,
        [
            [LN(104 / 98.5), LN(93 / 104)],
            [LN(93 / 104), LN(95 / 93)],
            [LN(95 / 93), NAN],
            [NAN, NAN],
        ],
    )
    np.testing.assert_array_equal(day.stamps[0], [LAST[1], LAST[2]])
    assert day.partial is None
    through = targets.compute(target("log_return", {"span": "through"}), HAND)
    assert_values(through.y[:2], [[LN(104 / 98.5), LN(93 / 98.5)], [LN(93 / 104), LN(95 / 104)]])
    decided = targets.compute(target("log_return", {"span": "day", "from": "decision_price"}), HAND)
    assert_values(
        decided.y[:3],
        [[LN(104 / 99), LN(93 / 104)], [LN(93 / 104), LN(95 / 93)], [LN(95 / 96), NAN]],
    )
    decided_through = targets.compute(
        target("log_return", {"span": "through", "from": "decision_price"}), HAND
    )
    assert_values(
        decided_through.y[:2], [[LN(104 / 99), LN(93 / 99)], [LN(93 / 104), LN(95 / 104)]]
    )


def test_the_gap_is_known_at_its_session_s_first_bar() -> None:
    plain = targets.compute(target("gap", {"power": 1}), HAND)
    assert_values(plain.y, [[GAPS[1], GAPS[2]], [GAPS[2], GAPS[3]], [GAPS[3], NAN], [NAN, NAN]])
    np.testing.assert_array_equal(plain.stamps[:2], [[FIRST[1], FIRST[2]], [FIRST[2], FIRST[3]]])
    assert plain.partial is not None
    assert_values(plain.partial, GAPS)
    squared = targets.compute(target("gap", {"power": 2}), HAND)
    assert_values(squared.y[:, 0], [GAPS[1] ** 2, 0.0, GAPS[3] ** 2, NAN])


def test_the_range_and_its_partial_read_highs_and_lows_alone() -> None:
    result = targets.compute(target("range", {}), HAND)
    ranges = [
        LN(h / low) ** 2 / PARKINSON for h, low in ((103, 85), (107, 100), (104, 92), (96, 88))
    ]
    assert_values(result.y[:, 0], [ranges[1], ranges[2], ranges[3], NAN])
    seen = [(103, 98), (106, 100), (104, 93), (92, 88)]
    assert result.partial is not None
    assert_values(result.partial, [LN(h / low) ** 2 / PARKINSON * 30 / 20 for h, low in seen])


def test_a_range_of_all_hours_reads_the_trade_date_and_its_partial_what_has_printed() -> None:
    """A bar at the very end of a trade date is its own, one a nanosecond later the next one's.
    The last session's trade date ends past the panel's reads, so no value of it is defined."""
    item = target("range", {"hours": "all"})
    result = targets.compute(item, AROUND)
    ranges = [LN(h / low) ** 2 / PARKINSON for h, low in ((110, 84), (120, 90), (104, 80))]

    assert_values(result.y, [[ranges[1], ranges[2]], [ranges[2], NAN], [NAN] * 2, [NAN] * 2])
    ends = HAND.opens + EVENING
    assert result.stamps.tolist() == [
        [ends[1], ends[2]],
        [ends[2], NO_STAMP],
        [NO_STAMP] * 2,
        [NO_STAMP] * 2,
    ]
    assert_values(targets.day_values(item, AROUND), [*ranges, NAN])
    seen = [(110, 98), (120, 90), (104, 93), (99, 88)]
    assert result.partial is not None
    assert_values(result.partial, [LN(h / low) ** 2 / PARKINSON * 30 / 20 for h, low in seen])


@pytest.mark.parametrize("start", ["origin_close", "decision_price"])
@pytest.mark.parametrize("direction", ["down", "up"])
def test_a_path_of_all_hours_reads_every_bar_after_its_base_to_the_trade_date_s_end(
    start: str, direction: str
) -> None:
    """The evening after the origin's close is on the path from either base, the origin's morning
    on neither, and each event is stamped at the end of its last trade date."""
    down = direction == "down"
    item = target(
        "path_event",
        {"direction": direction, "threshold": 0.1, "from": start, "hours": "all"},
        horizons=(1, 2),
        functional="probability",
    )
    base = [98.5, 104.0] if start == "origin_close" else [99.0, 104.0]
    # Every bar after the base: session 0's evening to 84, session 1's trade date 120 and 90,
    # session 2's 104 and 80; after session 0's decision its last slots run 100 and 85.
    reached = [[84, 80], [80]] if down else [[120, 120], [107 if down else 104]]
    if not down and start == "decision_price":
        reached[1] = [107]  # session 1's slots after its decision reach 107
    path = targets.excursion(item, AROUND)

    assert_values(path.y[0], [LN(level / base[0]) for level in reached[0]])
    assert_values(path.y[1, :1], [LN(level / base[1]) for level in reached[1]])
    assert np.isnan(path.y[1, 1]) and np.isnan(path.y[2:]).all()
    event = targets.compute(item, AROUND)
    hit = [
        [level <= 0.9 * b if down else level >= 1.1 * b for level in row]
        for row, b in zip(reached, base, strict=True)
    ]
    assert_values(event.y[0], [float(each) for each in hit[0]])
    assert event.y[1, 0] == float(hit[1][0])
    ends = HAND.opens + EVENING
    assert event.stamps[:2].tolist() == [[ends[1], ends[2]], [ends[2], NO_STAMP]]


def test_a_target_of_regular_hours_reads_no_bar_outside_them() -> None:
    for name, params, functional in (
        ("range", {}, "mean"),
        ("path_event", {"direction": "up", "threshold": 0.01}, "probability"),
        ("realised_variance", {"grid": "5m", "gap": True, "span": "day"}, "mean"),
    ):
        item = target(name, params, functional=functional)
        plain, around = targets.compute(item, HAND), targets.compute(item, AROUND)
        np.testing.assert_array_equal(plain.y, around.y)
        np.testing.assert_array_equal(plain.stamps, around.stamps)
    np.testing.assert_array_equal(targets.scale(HAND), targets.scale(AROUND))


def test_all_hours_are_refused_where_the_panel_hands_no_bar_outside_the_sessions() -> None:
    with pytest.raises(ValidationError, match="does not name it") as refused:
        targets.resolve(
            ForecastSpec.model_validate(
                {
                    **spec("range", {}).model_dump(mode="json"),
                    "target": {
                        "instrument": "AAA.XNAS",
                        "quantity": "range",
                        "params": {"hours": "all"},
                    },
                }
            )
        )
    assert refused.value.remedy == "add AAA.XNAS to forecast.panel.extended"
    with pytest.raises(ValidationError, match="hands none of the target") as asked:
        targets.measure("range", {"hours": "all"}, (1,), HAND, {}, grid="5m")
    assert "forecast.panel.extended" in str(asked.value.remedy)


def test_a_path_event_from_the_origin_close_reads_the_sessions_ahead() -> None:
    down = targets.compute(
        target(
            "path_event",
            {"direction": "down", "threshold": 0.1},
            horizons=(1, 2, 3),
            functional="probability",
        ),
        HAND,
    )
    assert_values(down.y, [[0, 0, 1], [1, 1, NAN], [0, NAN, NAN], [NAN] * 3])
    np.testing.assert_array_equal(down.stamps[0], LAST[1:4])
    up = targets.compute(
        target(
            "path_event",
            {"direction": "up", "threshold": 0.05},
            horizons=(1, 2),
            functional="probability",
        ),
        HAND,
    )
    assert_values(up.y[:3], [[1, 1], [0, 0], [0, NAN]])


def test_a_path_event_from_the_decision_price_reads_the_origin_s_slots_after_the_decision() -> None:
    """Session 0 trades at 85 in its last slot, after the decision: 85 ≤ 0.9 × 99, so the event
    has happened by every horizon, though no session ahead trades below 88."""
    result = targets.compute(
        target(
            "path_event",
            {"direction": "down", "threshold": 0.1, "from": "decision_price"},
            horizons=(1, 2),
            functional="probability",
        ),
        HAND,
    )
    assert_values(result.y[:3], [[1, 1], [1, 1], [0, NAN]])
    up = targets.compute(
        target(
            "path_event",
            {"direction": "up", "threshold": 0.05, "from": "decision_price"},
            horizons=(1,),
            functional="probability",
        ),
        HAND,
    )
    assert_values(up.y[:3, 0], [1, 0, 0])


DAILY = [
    ("realised_variance", {"grid": "10m", "gap": True, "span": "day"}),
    ("realised_variance", {"grid": "10m", "gap": True, "span": "through"}),
    ("realised_variance", {"grid": "10m", "gap": False, "span": "day"}),
    ("log_return", {"span": "day"}),
    ("log_return", {"span": "through"}),
    ("gap", {"power": 1}),
    ("gap", {"power": 2}),
    ("range", {}),
]


def test_a_daily_target_s_day_values_are_each_session_s_own_value() -> None:
    rv = [variance(prices) for prices in GRID_10M]
    ranges = [
        LN(h / low) ** 2 / PARKINSON for h, low in ((103, 85), (107, 100), (104, 92), (96, 88))
    ]
    expected = {
        ("realised_variance", True): [r + g**2 for r, g in zip(rv, GAPS, strict=True)],
        ("realised_variance", False): rv,
        ("log_return", None): [NAN, LN(104 / 98.5), LN(93 / 104), LN(95 / 93)],
        ("gap", 1): GAPS,
        ("gap", 2): [g**2 for g in GAPS],
        ("range", None): ranges,
    }
    for quantity, params in DAILY:
        item = target(quantity, params)
        values = targets.day_values(item, HAND)
        key = params.get("gap", params.get("power"))
        assert_values(values, expected[(quantity, key)])
        outcomes = targets.compute(item, HAND).y
        for column, h in enumerate(item.horizons):
            ahead = [
                sum(values[s + 1 : s + h + 1]) if params.get("span") == "through" else values[s + h]
                for s in range(HAND.sessions - h)
            ]
            assert_values(outcomes[: HAND.sessions - h, column], ahead)


@pytest.mark.parametrize(
    ("quantity", "params", "functional"),
    [
        ("log_return", {"span": "day", "from": "decision_price"}, "mean"),
        ("log_return", {"span": "through", "from": "decision_price"}, "mean"),
        ("path_event", {"direction": "down", "threshold": 0.1}, "probability"),
        ("signal", {"name": SIGNAL[0], "field": SIGNAL[1], "support": "real"}, "mean"),
    ],
)
def test_an_outcome_that_reads_its_origin_or_a_decision_has_no_day_values(
    quantity: str, params: dict[str, Any], functional: str
) -> None:
    item = target(quantity, params, functional=functional, signals=(SIGNAL[0],))
    assert not targets.daily(item)
    with pytest.raises(ValueError, match="no daily series"):
        targets.day_values(item, HAND)
    assert all(targets.daily(target(quantity, params)) for quantity, params in DAILY)


def test_a_session_is_decided_where_it_holds_a_bar_by_its_decision_instant() -> None:
    quote = (100.0, 100.0, 100.0, 100.0)
    # Six five-minute slots decided ten minutes before the close: slots 0 to 3 end by then.
    bars = panel(
        [[quote] * 6, [None] * 4 + [quote] * 2, None, [quote] + [None] * 5, [quote] * 6],
        lengths=[6] * 5,
    )
    assert targets.decided(bars).tolist() == [True, False, False, True, True]
    held = cut(bars, int(bars.decisions[3]))
    assert targets.decided(held).tolist() == [True, False, False, True, False]


def test_a_path_event_s_excursion_is_the_log_of_its_extreme_over_its_base() -> None:
    down = target(
        "path_event",
        {"direction": "down", "threshold": 0.1},
        horizons=(1, 2, 3),
        functional="probability",
    )
    found = targets.excursion(down, HAND)
    assert_values(
        found.y,
        [
            [LN(100 / 98.5), LN(92 / 98.5), LN(88 / 98.5)],
            [LN(92 / 104), LN(88 / 104), NAN],
            [LN(88 / 93), NAN, NAN],
            [NAN] * 3,
        ],
    )
    event = targets.compute(down, HAND)
    np.testing.assert_array_equal(found.stamps, event.stamps)
    shown = ~np.isnan(found.y)
    assert ((found.y[shown] <= LN(0.9)) == (event.y[shown] == 1)).all()
    up = target(
        "path_event",
        {"direction": "up", "threshold": 0.05, "from": "decision_price"},
        horizons=(1,),
        functional="probability",
    )
    assert_values(targets.excursion(up, HAND).y[:3, 0], [LN(107 / 99), LN(107 / 104), LN(99 / 96)])
    decided = target(
        "path_event",
        {"direction": "down", "threshold": 0.1, "from": "decision_price"},
        horizons=(1,),
        functional="probability",
    )
    assert_values(targets.excursion(decided, HAND).y[0, 0], LN(85 / 99))
    with pytest.raises(ValueError, match="range reads no path"):
        targets.excursion(target("range", {}), HAND)


def test_the_scale_s_variance_is_each_session_s_on_five_minutes_with_the_gap() -> None:
    item = target("realised_variance", {"grid": "5m", "gap": True, "span": "day"})
    value, partial = targets.scale_variance(HAND)
    assert_values(value, targets.day_values(item, HAND))
    outcomes = targets.compute(item, HAND)
    assert outcomes.partial is not None
    assert_values(partial, outcomes.partial)


def test_a_signal_is_read_as_of_each_target_session_s_decision() -> None:
    read = Signal(
        values=np.array([1.5, NAN, -2.0, 4.0]),
        stamps=np.array([HAND.decisions[0] - 1, NO_STAMP, HAND.decisions[2], HAND.decisions[3]]),
    )
    params = {"name": "breadth", "field": "advancers", "support": "real"}
    item = target("signal", params, signals=("breadth",))
    result = targets.compute(item, HAND, {("breadth", "advancers"): read})
    assert_values(result.y, [[NAN, -2.0], [-2.0, 4.0], [4.0, NAN], [NAN, NAN]])
    np.testing.assert_array_equal(result.stamps[1], HAND.decisions[2:4])
    assert result.partial is not None
    assert_values(result.partial, [1.5, NAN, -2.0, 4.0])


def test_a_signal_handed_wrong_is_refused() -> None:
    item = target(
        "signal", {"name": "breadth", "field": "a", "support": "real"}, signals=("breadth",)
    )
    with pytest.raises(ValueError, match=r"breadth\.a: not handed to the arithmetic"):
        targets.compute(item, HAND)
    short = Signal(values=np.zeros(3), stamps=np.zeros(3, dtype=np.int64))
    with pytest.raises(ValueError, match="one value and one stamp per session"):
        targets.compute(item, HAND, {("breadth", "a"): short})
    late = Signal(values=np.zeros(4), stamps=HAND.decisions + 1)
    with pytest.raises(ValueError, match="never after it"):
        targets.compute(item, HAND, {("breadth", "a"): late})


def test_an_outcome_is_stamped_when_it_became_known_and_never_before() -> None:
    """Session 2 prints no bar after its decision, so its last bar is ten minutes before its
    close; a daily signal prints once and is carried. Each outcome is stamped where the panel cut
    there first defines it: a session's close, a gap's first bar, a signal's decision instant."""
    rows = [list(row or []) for row in HAND_ROWS]
    rows[2] = [*rows[2][:4], None, None]
    bars = panel(rows, lengths=[6] * 4)
    day = targets.compute(target("log_return", {"span": "day"}), bars)
    assert day.stamps[1, 0] == bars.closes[2] > bars.stamps[2, 3]
    for at, defined in ((int(bars.closes[2]) - 1, False), (int(bars.closes[2]), True)):
        held = targets.compute(target("log_return", {"span": "day"}), cut(bars, at))
        assert np.isfinite(held.y[1, 0]) == defined
    gapped = targets.compute(target("gap", {"power": 1}), bars)
    np.testing.assert_array_equal(gapped.stamps[:2, 0], bars.opens[1:3] + 5 * MINUTE)
    printed = int(bars.decisions[0]) - MINUTE
    carried = Signal(values=np.full(4, 3.0), stamps=np.full(4, printed, dtype=np.int64))
    item = target(
        "signal", {"name": "breadth", "field": "a", "support": "real"}, signals=("breadth",)
    )
    read = targets.compute(item, bars, {("breadth", "a"): carried})
    np.testing.assert_array_equal(read.stamps[0], bars.decisions[1:3])
    assert (read.stamps[0] > bars.decisions[0]).all()


def test_a_grid_off_the_bars_slots_is_refused_by_the_arithmetic() -> None:
    item = target("realised_variance", {"grid": "5m", "gap": True, "span": "day"})
    coarse = panel([[(1, 1, 1, 1)] * 3], slot=10 * MINUTE)
    with pytest.raises(ValueError, match="grid: 5m is not a whole number of 600000000000 ns slots"):
        targets.compute(item, coarse)


def test_an_early_close_is_its_own_session_length() -> None:
    """A session three slots long reads its own close; one of six does not wait for slots it
    never has, and a missing session leaves undefined everything that reads it."""
    bars = panel(
        [
            [(10, 10, 10, 10)] * 6,
            [(10, 11, 9, 11), (11, 12, 10, 12), (12, 12, 8, 9)],
            None,
            [(9, 9, 9, 9)] * 6,
        ],
        lengths=[6, 3, 6, 6],
    )
    day = targets.compute(target("log_return", {"span": "day"}), bars)
    assert_values(day.y[:, 0], [LN(9 / 10), NAN, NAN, NAN])
    np.testing.assert_array_equal(day.stamps[0, 0], bars.closes[1])
    rv = targets.compute(
        target("realised_variance", {"grid": "5m", "gap": True, "span": "day"}), bars
    )
    assert_values(rv.y[:, 0], [variance([10, 11, 12, 9]), NAN, NAN, NAN])
    assert rv.partial is not None
    assert_values(rv.partial[1], variance([10, 11]) * 15 / 5)  # decided 10 minutes before 15


def test_the_scale_is_the_root_mean_of_four_completed_variances_and_today_s_partial() -> None:
    """Sessions of two five-minute slots, decided after the first; session 3 holds no bar, so it
    and session 4, whose gap reads its close, have no variance, and σ̂ reaches back past them."""
    rows: list[list[tuple[float, float, float, float]] | None] = []
    prices = [
        (100, 101, 102),
        (102, 104, 103),
        (103, 101, 100),
        None,
        (99, 100, 98),
        (98, 97, 99),
        (99, 101, 103),
        (104, 104, 102),
        (102, 101, 101),
    ]
    for row in prices:
        rows.append(None if row is None else [(row[0], 105, 95, row[1]), (row[1], 105, 95, row[2])])
    bars = panel(rows, lengths=[2] * len(rows), lead=5 * MINUTE)
    rv: list[float] = []
    partial: list[float] = []
    for s, row in enumerate(prices):
        before = prices[s - 1] if s else None
        if row is None or before is None:
            rv.append(NAN)
            partial.append(NAN if row is None else 2 * LN(row[1] / row[0]) ** 2)
            continue
        gap_squared = LN(row[0] / before[2]) ** 2
        rv.append(variance(list(row)) + gap_squared)
        partial.append(2 * LN(row[1] / row[0]) ** 2 + gap_squared)
    sigma = targets.scale(bars)
    defined = [s for s, value in enumerate(rv) if not math.isnan(value)]
    expected = []
    for t in range(len(prices)):
        earlier = [rv[s] for s in defined if s < t][-4:]
        known = len(earlier) == 4 and not math.isnan(partial[t])
        expected.append(math.sqrt((sum(earlier) + partial[t]) / 5) if known else NAN)
    assert sum(not math.isnan(value) for value in expected) == 2  # sessions 7 and 8
    assert_values(sigma, expected)


def test_the_scale_s_grid_is_the_whole_number_of_slots_at_or_above_five_minutes() -> None:
    rng = np.random.default_rng(7)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, size=(6, 30)), axis=1))
    rows = [[(c, c * 1.001, c * 0.999, c) for c in row] for row in closes]
    bars = panel(rows, slot=2 * MINUTE, lead=8 * MINUTE)
    rv = targets.compute(
        target("realised_variance", {"grid": "6m", "gap": True, "span": "day"}, grid="2m"), bars
    )
    assert rv.partial is not None
    earlier = rv.y[0:4, 0]  # sessions 1..4, each origin's next session
    np.testing.assert_allclose(
        targets.scale(bars)[5], math.sqrt((earlier.sum() + rv.partial[5]) / 5), rtol=1e-13
    )
    assert np.isnan(targets.scale(bars)[:5]).all()
    assert np.isnan(targets.scale(panel(rows[:3], slot=2 * MINUTE))).all()


def test_an_outcome_the_loss_cannot_score_is_refused_with_the_losses_that_can() -> None:
    flat = panel(
        [[(100, 100, 100, 100)] * 6, [(100, 100, 100, 100)] * 6, [(100, 101, 99, 101)] * 6]
    )
    item = target("realised_variance", {"grid": "5m", "gap": True, "span": "day"}, horizons=(1,))
    outcomes = targets.compute(item, flat)
    days = [date(2024, 1, 2) + timedelta(days=s) for s in range(3)]
    scored = np.array([True, True, False])
    with pytest.raises(
        PreconditionError,
        match="realised_variance is 0 at origin 2024-01-02, h = 1, "
        "read through the session of 2024-01-03; qlike scores only y > 0",
    ) as refused:
        targets.check_outcomes(item, "qlike", outcomes, days, scored)
    assert refused.value.remedy == "set objective.id to skill_squared or skill_poisson"
    targets.check_outcomes(item, "poisson", outcomes, days, scored)
    targets.check_outcomes(item, "qlike", outcomes, days, np.array([False, True, True]))


def test_an_outcome_no_admitted_loss_can_score_is_refused_with_no_remedy() -> None:
    item = target(
        "path_event", {"direction": "up", "threshold": 0.1}, horizons=(1,), functional="probability"
    )
    half = Outcomes(y=np.array([[0.5]]), stamps=np.array([[1]]), partial=None)
    with pytest.raises(PreconditionError, match=r"brier scores only y in \{0, 1\}") as refused:
        targets.check_outcomes(
            item, "brier", half, [date(2024, 1, 2), date(2024, 1, 3)], np.array([True])
        )
    assert refused.value.remedy is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"closes": np.array([1])}, "one instant per session each"),
        ({"ohlcv": np.zeros((4, 6, 4))}, "sessions × slots"),
        ({"stamps": np.zeros((4, 5), dtype=np.int64)}, "one per slot"),
        ({"slot": 0}, "spans nothing"),
        ({"decisions": HAND.closes}, "before its close"),
        ({"decisions": HAND.opens}, "after its session's open"),
        ({"decisions": HAND.decisions + MINUTE}, "on its session's slot grid"),
        ({"closes": HAND.closes + MINUTE}, "whole number of the slots"),
        ({"closes": HAND.closes + 5 * MINUTE}, "whole number of the slots"),
        ({"through": int(LAST[3]) - 1}, "stamped after through"),
    ],
)
def test_bars_that_break_a_statement_are_refused(change: dict[str, Any], message: str) -> None:
    fields = {
        name: getattr(HAND, name)
        for name in ("opens", "closes", "decisions", "slot", "ohlcv", "stamps", "through")
    }
    fields.update(change)
    with pytest.raises(ValueError, match=message):
        Bars(**fields)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"ends": HAND.closes}, "ends after its session's close and before the next open"),
        ({"ends": HAND.opens + DAY}, "ends after its session's close and before the next open"),
        ({"ends": HAND.closes[1:] + 1}, "ends after its session's close"),
        ({"stamps": HAND.opens[:1] - 1}, "one stamp and one"),
        ({"stamps": np.array([5, 4])}, "in ts_init order"),
        ({"ohlcv": np.full((2, 5), NAN)}, "each bar holds its five numbers"),
        ({"stamps": HAND.opens[:2] + 1}, "a bar of a regular session"),
        ({"stamps": HAND.closes[:2]}, "a bar of a regular session"),
        ({"stamps": HAND.closes[2:] + 1}, "stamped after through"),
    ],
)
def test_bars_outside_the_sessions_that_break_a_statement_are_refused(
    change: dict[str, Any], message: str
) -> None:
    whole: dict[str, Any] = {
        "ohlcv": np.ones((2, 5)),
        "stamps": HAND.opens[:2] - 1,
        "ends": HAND.opens + EVENING,
    }
    replace(HAND, extended=Extended(**whole))
    with pytest.raises(ValueError, match=message):
        replace(HAND, extended=Extended(**{**whole, **change}))


def test_bars_whose_slots_disagree_with_their_stamps_are_refused() -> None:
    def broken(edit: Any) -> None:
        ohlcv, stamps = HAND.ohlcv.copy(), HAND.stamps.copy()
        edit(ohlcv, stamps)
        Bars(HAND.opens, HAND.closes, HAND.decisions, HAND.slot, ohlcv, stamps, HAND.through)

    def unstamped(ohlcv: np.ndarray, stamps: np.ndarray) -> None:
        stamps[0, 0] = NO_STAMP

    def priceless(ohlcv: np.ndarray, stamps: np.ndarray) -> None:
        ohlcv[0, 0, HIGH] = NAN

    def early(ohlcv: np.ndarray, stamps: np.ndarray) -> None:
        stamps[0, 1] = HAND.opens[0] + 5 * MINUTE

    def late(ohlcv: np.ndarray, stamps: np.ndarray) -> None:
        stamps[0, 1] = HAND.opens[0] + 10 * MINUTE + 1

    for edit in (unstamped, priceless):
        with pytest.raises(ValueError, match="four prices exactly where it holds a stamp"):
            broken(edit)
    for edit in (early, late):
        with pytest.raises(ValueError, match="lies in the slot its ts_init falls in"):
            broken(edit)
    short = panel([[(1, 1, 1, 1)] * 6, [(1, 1, 1, 1)] * 6], lengths=[6, 6])
    ohlcv = short.ohlcv.copy()
    with pytest.raises(ValueError, match="after its session's close is no bar of it"):
        Bars(
            short.opens,
            short.closes - 5 * MINUTE,
            short.decisions - 5 * MINUTE,
            short.slot,
            ohlcv,
            short.stamps,
            short.through,
        )


def test_a_target_resolves_with_its_defaults_and_its_shortest_durations() -> None:
    item = target("realised_variance", {"grid": "300s", "gap": True, "span": "through"})
    assert dict(item.params) == {"grid": "5m", "gap": True, "span": "through"}
    assert (item.support, item.functional, item.tau, item.horizons) == (
        "positive",
        "mean",
        None,
        (1, 2),
    )
    assert item.impl == "kanso.forecast.targets.realised_variance"
    assert dict(target("log_return", {"span": "day"}).params) == {
        "span": "day",
        "from": "origin_close",
    }
    assert target("gap", {"power": 1}).support == "real"
    assert target("gap", {"power": 2}).support == "nonnegative"
    assert (
        target(
            "path_event", {"direction": "up", "threshold": 1e-3}, functional="probability"
        ).params["threshold"]
        == 0.001
    )
    signal = target(
        "signal", {"name": "vix", "field": "close", "support": "positive"}, signals=("vix",)
    )
    assert signal.support == "positive"
    quantile = target("range", {}, functional={"quantile": 0.05})
    assert (quantile.functional, quantile.tau) == ("quantile", 0.05)


def test_two_spellings_of_one_question_share_a_digest_and_no_other_change_does() -> None:
    base = targets.digest(target("realised_variance", {"grid": "5m", "gap": True, "span": "day"}))
    assert base == targets.digest(
        target("realised_variance", {"span": "day", "gap": True, "grid": "300s"})
    )
    assert targets.digest(target("log_return", {"span": "day"})) == targets.digest(
        target("log_return", {"span": "day", "from": "origin_close"})
    )
    others = {
        targets.digest(target("realised_variance", {"grid": "10m", "gap": True, "span": "day"})),
        targets.digest(target("realised_variance", {"grid": "5m", "gap": False, "span": "day"})),
        targets.digest(
            target("realised_variance", {"grid": "5m", "gap": True, "span": "day"}, horizons=(1,))
        ),
        targets.digest(
            target(
                "realised_variance",
                {"grid": "5m", "gap": True, "span": "day"},
                functional={"quantile": 0.5},
            )
        ),
        targets.digest(
            target(
                "realised_variance",
                {"grid": "5m", "gap": True, "span": "day"},
                functional={"quantile": 0.25},
            )
        ),
        targets.digest(target("range", {})),
    }
    assert base not in others and len(others) == 6
    assert len(base) == 64 and int(base, 16) >= 0
    assert base == targets.digest(
        target("realised_variance", {"grid": "5m", "gap": True, "span": "day"}, lead="20m")
    )


@pytest.mark.parametrize(
    ("quantity", "params", "functional", "sha"),
    [
        ("range", {}, "mean", "7f6597c233a4bd3dff14078d07d229b895f4dd0731c754698fad3dc2e2785d60"),
        (
            "path_event",
            {"direction": "up", "threshold": 0.1},
            "probability",
            "51c991b1707243c42112fa7f75a2b5f2dc75705c38a932fc4d87e56aa70d9e38",
        ),
        (
            "path_event",
            {"direction": "down", "threshold": 0.05, "from": "decision_price"},
            "probability",
            "d6eaf6a778650ec59b1267972382021fe90f35194f13d81665bc36f072e26be0",
        ),
        (
            "realised_variance",
            {"grid": "30m", "gap": True, "span": "day"},
            "mean",
            "a1dc61eb35a087047cc260b5661c2e26f94bbef664a08272ca7056c6714dd830",
        ),
    ],
)
def test_a_target_digested_before_hours_could_be_stated_keeps_its_digest(
    quantity: str, params: dict[str, Any], functional: str, sha: str
) -> None:
    """The digests are those of kanso at 69ff270b, before a path event or a range took `hours`:
    a stored reference is found by them. Regular hours, stated or not, are that question, and all
    hours another."""
    assert targets.digest(target(quantity, params, functional=functional)) == sha
    if quantity != "realised_variance":
        stated = target(quantity, {**params, "hours": "regular"}, functional=functional)
        every = target(quantity, {**params, "hours": "all"}, functional=functional)
        assert targets.digest(stated) == sha != targets.digest(every)


def test_two_leads_are_two_questions_exactly_where_an_outcome_reads_the_decision() -> None:
    """A decision price, or a signal read as of the decision, moves with the lead, so the digest
    tells the leads apart; a lead that moves only what a forecaster may read leaves the question
    and its digest alone. `600s` and `10m` are one lead."""
    priced = {"span": "day", "from": "decision_price"}
    assert targets.digest(target("log_return", priced)) != targets.digest(
        target("log_return", priced, lead="20m")
    )
    assert targets.digest(target("log_return", priced)) == targets.digest(
        target("log_return", priced, lead="600s")
    )
    read = {"name": SIGNAL[0], "field": SIGNAL[1], "support": "real"}
    assert targets.digest(target("signal", read, signals=(SIGNAL[0],))) != targets.digest(
        target("signal", read, signals=(SIGNAL[0],), lead="20m")
    )
    assert target("log_return", priced, lead="600s").before_close == "10m"


def test_the_digest_shares_a_lead_only_where_the_outcomes_do_not_move_with_it() -> None:
    """Every shipped quantity, under every value its parameters take on HAND, decided ten and
    twenty minutes before the close: where the digest is one, so is every outcome, and each kind
    of target whose digest splits on the lead moves an outcome under some parameters."""
    early = replace(panel(HAND_ROWS, lead=20 * MINUTE), extended=AROUND.extended)
    split: dict[tuple[str, object], bool] = {}
    for item in targets.catalogue().values():
        for params in admitted_params(item):
            kwargs: dict[str, Any] = {
                "horizons": (1, 2),
                "functional": functional_for(item, params),
                "signals": (SIGNAL[0],),
            }
            ten, twenty = (
                target(item.id, params, **kwargs),
                target(item.id, params, lead="20m", **kwargs),
            )
            moved = not np.array_equal(
                targets.compute(ten, AROUND, signal_as_of(AROUND)).y,
                targets.compute(twenty, early, signal_as_of(early)).y,
                equal_nan=True,
            )
            if targets.digest(ten) == targets.digest(twenty):
                assert not moved, (item.id, params)
            else:
                kind = (item.id, params.get("from"))
                split[kind] = split.get(kind, False) or moved
    assert split == {
        ("log_return", "decision_price"): True,
        ("path_event", "decision_price"): True,
        ("signal", None): True,
    }


def test_every_shipped_entry_declares_what_its_arithmetic_does() -> None:
    """Under every value its parameters take on HAND: a partial proxy exactly where the entry
    declares one, a support among those it lists and every listed support reached, and, where it
    says its through value sums its day values, a through outcome equal to that sum."""
    for item in targets.catalogue().values():
        reached = set()
        for params in admitted_params(item):
            kwargs: dict[str, Any] = {
                "horizons": (1, 2, 3),
                "functional": functional_for(item, params),
                "signals": (SIGNAL[0],),
            }
            resolved = target(item.id, params, **kwargs)
            assert resolved.support in item.support, (item.id, params)
            reached.add(resolved.support)
            outcomes = targets.compute(resolved, AROUND, signal_as_of(AROUND))
            assert (outcomes.partial is not None) == item.partial, (item.id, params)
            if item.additive and params["span"] == "through":
                day = targets.compute(
                    target(item.id, {**params, "span": "day"}, **kwargs), HAND, signal_as_of(HAND)
                )
                assert np.isfinite(outcomes.y[0]).all()
                np.testing.assert_allclose(
                    outcomes.y, np.cumsum(day.y, axis=1), rtol=1e-13, atol=0, equal_nan=True
                )
        assert reached == set(item.support), item.id


def test_an_entry_that_declares_no_parameter_admits_none(monkeypatch: pytest.MonkeyPatch) -> None:
    bare = targets.catalogue()["range"].model_copy(
        update={"params": {}, "choices": {}, "defaults": {}}
    )
    monkeypatch.setattr(targets, "catalogue", lambda: {"range": bare})
    assert target("range", {}).params == {}
    with pytest.raises(ValidationError, match="grid is not a parameter of range") as refused:
        target("range", {"grid": "5m"})
    assert refused.value.remedy == "state none"


def test_a_support_the_entry_does_not_declare_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    shipped = targets.catalogue()
    narrowed = shipped["gap"].model_copy(update={"support": ["real"]})
    monkeypatch.setattr(targets, "catalogue", lambda: {**shipped, "gap": narrowed})
    assert target("gap", {"power": 1}).support == "real"
    with pytest.raises(ValidationError, match="quantities/gap.yaml: these params give a nonneg"):
        target("gap", {"power": 2})


@pytest.mark.parametrize(
    ("quantity", "params", "functional", "message", "remedy"),
    [
        (
            "variance",
            {},
            "mean",
            "'variance' is not a quantity this version computes",
            "name one of gap, log_return, path_event, range, realised_variance, signal",
        ),
        ("range", {"grid": "5m"}, "mean", "grid is not a parameter of range", "state only hours"),
        (
            "gap",
            {"power": 1, "span": "day"},
            "mean",
            "span is not a parameter of gap",
            "state only power",
        ),
        (
            "realised_variance",
            {"gap": True, "span": "day"},
            "mean",
            "grid: realised_variance reads it, and it has no default",
            "state grid under forecast.target.params",
        ),
        (
            "log_return",
            {},
            "mean",
            "span: log_return reads it",
            "state span under forecast.target.params, one of day, through",
        ),
        (
            "realised_variance",
            {"grid": 300, "gap": True, "span": "day"},
            "mean",
            "grid: 300 is not a duration",
            None,
        ),
        (
            "realised_variance",
            {"grid": "5m", "gap": "yes", "span": "day"},
            "mean",
            "gap: 'yes' is not a bool",
            None,
        ),
        ("gap", {"power": "2"}, "mean", "power: '2' is not a int", None),
        ("gap", {"power": True}, "mean", "power: True is not a int", None),
        (
            "path_event",
            {"direction": "up", "threshold": True},
            "probability",
            "threshold: True is not a float",
            None,
        ),
        ("log_return", {"span": 1}, "mean", "span: 1 is not a str", None),
        (
            "log_return",
            {"span": "week"},
            "mean",
            "span: 'week' is not one of day, through",
            "state one of day, through",
        ),
        ("gap", {"power": 3}, "mean", "power: 3 is not one of 1, 2", "state one of 1, 2"),
        (
            "realised_variance",
            {"grid": "2h", "gap": True, "span": "day"},
            "mean",
            r"grid: 2h is outside the realised_variance range \[1s, 1h\]",
            "choose a value inside the range of "
            "kanso/forecast/library/quantities/realised_variance.yaml",
        ),
        (
            "path_event",
            {"direction": "up", "threshold": 1},
            "probability",
            r"threshold: 1.0 is outside the path_event range",
            None,
        ),
        (
            "realised_variance",
            {"grid": "90s", "gap": True, "span": "day"},
            "mean",
            "grid: 90s is not a whole number of the panel's 1m slots",
            "state a grid that is a whole multiple of forecast.panel.grid",
        ),
        (
            "signal",
            {"name": "vix", "field": "close", "support": "real"},
            "mean",
            "vix is not a signal the panel declares",
            "declare vix under forecast.panel.signals",
        ),
        (
            "path_event",
            {"direction": "up", "threshold": 0.1},
            "mean",
            "no loss scores a mean of a binary target",
            "state functional: probability",
        ),
        (
            "realised_variance",
            {"grid": "5m", "gap": True, "span": "day"},
            "probability",
            "no loss scores a probability of a positive target",
            "forecast a binary target, a path_event or a signal stated binary, "
            "or state functional: mean",
        ),
    ],
)
def test_a_target_the_catalogue_does_not_admit_is_refused_with_a_remedy(
    quantity: str, params: dict[str, Any], functional: Any, message: str, remedy: str | None
) -> None:
    with pytest.raises(ValidationError, match=message) as refused:
        target(quantity, params, functional=functional, grid="1m")
    if remedy is not None:
        assert refused.value.remedy == remedy


def test_a_binary_target_s_remedy_is_its_probability_and_that_probability_is_admitted() -> None:
    """The remedy for a mean of a binary target names its probability, and the schema admits
    the file that follows it: `forecast_calibration` ships, so no probability is refused."""
    with pytest.raises(ValidationError, match="no loss scores a mean of a binary") as refused:
        target("path_event", {"direction": "up", "threshold": 0.1}, functional="mean", grid="1m")
    assert refused.value.remedy == "state functional: probability"

    resolved = target(
        "path_event", {"direction": "up", "threshold": 0.1}, functional="probability", grid="1m"
    )
    assert resolved.support == "binary"


@st.composite
def random_bars(draw: st.DrawFn, sessions: tuple[int, int] = (2, 7)) -> Bars:
    """A few sessions of five-minute slots, some early, some empty, some slots empty, every bar
    stamped somewhere inside its slot, decided at any slot's end inside the session."""
    count = draw(st.integers(*sessions))
    lengths = [draw(st.sampled_from([3, 4, 6])) for _ in range(count)]
    rows: list[list[Any] | None] = []
    offsets: list[list[int]] = []
    price = 100.0
    for length in lengths:
        if draw(st.integers(0, 6)) == 0:
            rows.append(None)
            offsets.append([0] * length)
            continue
        row: list[Any] = []
        for _ in range(length):
            if draw(st.integers(0, 4)) == 0:
                row.append(None)
                continue
            start = price
            price = price * math.exp(draw(st.sampled_from([-0.03, -0.01, 0.0, 0.0, 0.01, 0.02])))
            spread = draw(st.sampled_from([0.0, 0.005, 0.04]))
            row.append(
                (start, max(start, price) * (1 + spread), min(start, price) * (1 - spread), price)
            )
        rows.append(row)
        offsets.append([draw(st.integers(0, 5 * MINUTE - 1)) for _ in range(length)])
    leads = [draw(st.integers(1, length - 1)) * 5 * MINUTE for length in lengths]
    bars = panel(rows, lengths=lengths, offsets=offsets, lead=leads)
    ends = int(bars.opens[-1]) + EVENING
    bars = replace(bars, through=draw(st.sampled_from([bars.through, ends - 1, ends])))
    printed = []
    for s in range(count):
        close, ends, following = (
            int(at) for at in (bars.closes[s], bars.opens[s] + EVENING, bars.opens[s] + DAY)
        )
        for stamp in (close + 1, ends, ends + 1, following):
            if stamp <= bars.through and draw(st.booleans()):
                level = 100.0 * math.exp(draw(st.sampled_from([-0.06, -0.01, 0.0, 0.03, 0.07])))
                printed.append((stamp, (level, level * 1.01, level * 0.99, level)))
    return outside(bars, printed)


@st.composite
def random_signals(draw: st.DrawFn, bars: Bars) -> Signal:
    """A signal read as of each decision instant: before its first print it has none, and on a
    session it does not print it carries the last value, stamped where that value printed."""
    values = np.full(bars.sessions, np.nan)
    stamps = np.full(bars.sessions, NO_STAMP, dtype=np.int64)
    value, stamp = math.nan, NO_STAMP
    for s in range(bars.sessions):
        if draw(st.booleans()):
            value = draw(st.sampled_from([-1.0, 0.0, 2.5]))
            stamp = int(bars.opens[s]) + draw(
                st.integers(1, int(bars.decisions[s] - bars.opens[s]))
            )
        values[s], stamps[s] = value, stamp
    return Signal(values=values, stamps=stamps)


def cut_signal(read: Signal, bars: Bars, instant: int) -> Signal:
    """The signal as the parent holds it at `instant`: a value as of a decision not yet reached
    is not known."""
    known = bars.decisions <= instant
    return Signal(np.where(known, read.values, np.nan), np.where(known, read.stamps, NO_STAMP))


def cut_instant(bars: Bars, data: st.DataObject) -> int:
    """An instant the bars are read to, at, or a nanosecond either side of, an open, a decision, a
    close, the end of a trade date or a stamp."""
    instants = sorted(
        {
            *bars.opens,
            *bars.decisions,
            *bars.closes,
            *bars.stamps[bars.stamps != NO_STAMP],
            *(() if bars.extended is None else (*bars.extended.ends, *bars.extended.stamps)),
        }
    )
    instant = int(data.draw(st.sampled_from(instants))) + data.draw(st.sampled_from([-1, 0, 1]))
    return min(instant, bars.through)


def settles(params: dict[str, Any], bars: Bars) -> np.ndarray:
    """When the last point an outcome of a session reads is public: its close, or the end of its
    trade date."""
    if params.get("hours") != "all":
        return bars.closes
    assert bars.extended is not None
    return bars.extended.ends


FROMS = ["origin_close", "decision_price"]

QUANTITIES = st.sampled_from(
    [
        ("realised_variance", {"grid": grid, "gap": with_gap, "span": span}, "mean")
        for grid, with_gap, span in product(["5m", "10m", "15m"], [True, False], ["day", "through"])
    ]
    + [
        ("log_return", {"span": s, "from": f}, "mean")
        for s, f in product(["day", "through"], ["origin_close", "decision_price"])
    ]
    + [("gap", {"power": 1}, "mean"), ("gap", {"power": 2}, "mean")]
    + [("range", {"hours": hours}, "mean") for hours in ("regular", "all")]
    + [
        ("path_event", {"direction": d, "threshold": t, "from": f, "hours": w}, "probability")
        for d, t, f, w in product(["down", "up"], [0.01, 0.05], FROMS, ["regular", "all"])
    ]
    + [("signal", {"name": SIGNAL[0], "field": SIGNAL[1], "support": "real"}, "mean")]
)


@settings(max_examples=300)
@given(random_bars(), QUANTITIES, st.data())
def test_a_panel_cut_at_any_instant_agrees_with_the_whole_where_it_holds_what_it_reads(
    bars: Bars, quantity: tuple[str, dict[str, Any], str], data: st.DataObject
) -> None:
    name, params, functional = quantity
    item = target(name, params, horizons=(1, 2, 3), functional=functional, signals=(SIGNAL[0],))
    read = data.draw(random_signals(bars))
    instant = cut_instant(bars, data)
    whole = targets.compute(item, bars, {SIGNAL: read})
    held = targets.compute(item, cut(bars, instant), {SIGNAL: cut_signal(read, bars, instant)})
    shown = ~np.isnan(held.y)
    np.testing.assert_array_equal(held.y[shown], whole.y[shown])
    np.testing.assert_array_equal(held.stamps[shown], whole.stamps[shown])
    assert (held.stamps[shown] <= instant).all()
    known = ~np.isnan(whole.y) & (whole.stamps <= instant)
    assert not np.isnan(held.y[known]).any(), "an outcome is stamped before it became known"
    assert (held.stamps[~shown] == NO_STAMP).all() and (
        whole.stamps[np.isnan(whole.y)] == NO_STAMP
    ).all()
    for column, h in enumerate(item.horizons):
        last = np.arange(bars.sessions) + h
        closed = np.zeros(bars.sessions, dtype=bool)
        inside = last < bars.sessions
        closed[inside] = settles(params, bars)[last[inside]] <= instant
        expect = closed & ~np.isnan(whole.y[:, column])
        assert not np.isnan(held.y[expect, column]).any()
        assert (whole.stamps[expect, column] <= settles(params, bars)[last[expect]]).all()
    if whole.partial is not None:
        assert held.partial is not None
        decided = bars.decisions <= instant
        np.testing.assert_array_equal(held.partial[decided], whole.partial[decided])
        assert np.isnan(held.partial[~decided]).all()


@settings(max_examples=150)
@given(random_bars(sessions=(8, 15)), st.data())
def test_the_scale_over_a_panel_cut_at_any_instant_agrees_with_the_whole_where_decided(
    bars: Bars, data: st.DataObject
) -> None:
    """`σ̂_t` reads the completed sessions before `t` and today's partial, nothing after `τ_t`."""
    instant = cut_instant(bars, data)
    whole, held = targets.scale(bars), targets.scale(cut(bars, instant))
    decided = bars.decisions <= instant
    np.testing.assert_array_equal(held[decided], whole[decided])
    assert np.isnan(held[~decided]).all()


@settings(max_examples=150)
@given(random_bars(), st.sampled_from([*DAILY, ("range", {"hours": "all"})]), st.data())
def test_a_day_value_over_a_panel_cut_after_its_session_closed_is_the_whole_s(
    bars: Bars, quantity: tuple[str, dict[str, Any]], data: st.DataObject
) -> None:
    """A naive forecaster reads the day values of the sessions closed by its decision."""
    item = target(*quantity, horizons=(1, 2, 3))
    instant = cut_instant(bars, data)
    whole, held = targets.day_values(item, bars), targets.day_values(item, cut(bars, instant))
    closed = settles(quantity[1], bars) <= instant
    np.testing.assert_array_equal(held[closed], whole[closed])
    shown = ~np.isnan(held)
    np.testing.assert_array_equal(held[shown], whole[shown])


@settings(max_examples=150)
@given(random_bars(), st.sampled_from(["down", "up"]), st.data())
def test_an_excursion_over_a_panel_cut_at_any_instant_agrees_with_the_whole_where_known(
    bars: Bars, direction: str, data: st.DataObject
) -> None:
    item = target(
        "path_event",
        {"direction": direction, "threshold": 0.05, "from": data.draw(st.sampled_from(FROMS))},
        horizons=(1, 2, 3),
        functional="probability",
    )
    instant = cut_instant(bars, data)
    whole, held = targets.excursion(item, bars), targets.excursion(item, cut(bars, instant))
    shown = ~np.isnan(held.y)
    np.testing.assert_array_equal(held.y[shown], whole.y[shown])
    known = ~np.isnan(whole.y) & (whole.stamps <= instant)
    assert not np.isnan(held.y[known]).any()
