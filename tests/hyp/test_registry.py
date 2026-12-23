"""Registration: the pin, the status a re-pin keeps, and what clears the best.

A registration is refused outright while a run is active, because the run is pinned to
the bytes registered when it began.
"""

from __future__ import annotations

import json
from hashlib import sha256
from typing import Any

import pytest
import yaml

from kanso import hyp
from kanso.errors import Exit, KansoError
from kanso.hyp.registry import KEEP_RULE, OWN_FLOOR, PAIRED, RESCOPED, keep_rule
from kanso.schemas import Hypothesis, parse_yaml
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.criteria.forecasts import FORECAST_HYPOTHESIS
from tests.hyp.conftest import (
    DOCUMENT,
    FILTER_CLASSIFICATION,
    HOST_ID,
    HYP_ID,
    SLEEVE_CLASSIFICATION,
    begin_run,
    document,
    write_hypothesis,
    write_strategy,
)


def register(ws: Workspace, store: StateStore, doc: dict[str, Any] = DOCUMENT) -> Any:
    """Write and register a document, as `kanso hyp add` does."""
    return hyp.add(ws, store, write_hypothesis(ws, doc))


def record(ws: Workspace, store: StateStore, hyp_id: str = HYP_ID) -> hyp.Registration:
    found = hyp.show(ws, store, hyp_id)
    assert isinstance(found, hyp.Registration)
    return found


def set_best(store: StateStore, sha: str = "c" * 64, metric: float = 1.5) -> None:
    """Record a best card, as a keep would."""
    store.connection.execute(
        "UPDATE hypotheses SET best_sha = ?, best_metric = ?, best_run_id = 'r1' WHERE hyp_id = ?",
        (sha, metric, HYP_ID),
    )


# -- the first registration ----------------------------------------------------


def test_registering_pins_the_file_by_the_sha256_of_its_bytes(
    ws: Workspace, store: StateStore
) -> None:
    path = write_hypothesis(ws, DOCUMENT)

    hyp.add(ws, store, path)

    assert record(ws, store).hypothesis_sha == sha256(path.read_bytes()).hexdigest()


def test_registering_stores_the_bytes_so_the_pin_can_be_read_back(
    ws: Workspace, store: StateStore
) -> None:
    path = write_hypothesis(ws, DOCUMENT)

    hyp.add(ws, store, path)

    assert store.get_blob(record(ws, store).hypothesis_sha or "") == path.read_bytes()


def test_a_first_registration_is_a_draft(ws: Workspace, store: StateStore) -> None:
    register(ws, store)

    assert record(ws, store).status == "draft"


def test_a_draft_stating_its_objective_alone_registers_as_a_draft(
    ws: Workspace, store: StateStore
) -> None:
    stated = {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}

    register(ws, store, document(objective=stated))

    held = record(ws, store)
    assert held.status == "draft"
    assert held.construct is None
    assert held.objective == "wf_contribution_bps"


def test_registering_records_the_classification_ids(ws: Workspace, store: StateStore) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))

    found = record(ws, store)
    assert found.construct == "sleeve"
    assert found.objective == "net_edge_bps"


def test_registering_pins_the_scope_a_best_is_comparable_under(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store)

    assert record(ws, store).pins == {
        "hypothesis_sha": record(ws, store).hypothesis_sha,
        "keep_rule": "paired",
        "universe": ["DEMO"],
        "resolution": "1m",
        "bar_resolution": None,
        "data_requirements": ["bar"],
        "data_by_instrument": None,
        "session_scope": None,
        "construct": None,
        "sizing": None,
        "objective": None,
        "warmup": None,
        "benchmark": None,
        "book": None,
        "costs": {
            "commission_bps": 0.5,
            "slippage_bps": 1.0,
            "spread": "fixed_bps",
            "fixed_bps": 2.0,
        },
        "depth": None,
        "period_target": None,
        "members": None,
        "forecast": None,
    }


def test_registering_appends_an_event(ws: Workspace, store: StateStore) -> None:
    register(ws, store)

    assert [event.kind for event in store.events(subject=HYP_ID)] == ["registered"]


def test_registering_an_inadmissible_file_registers_nothing(
    ws: Workspace, store: StateStore
) -> None:
    with pytest.raises(KansoError) as failure:
        register(ws, store, document(universe=["NOPE"]))

    assert failure.value.code is Exit.VALIDATION
    assert hyp.show(ws, store) == []


# -- re-registering ------------------------------------------------------------


def test_re_registering_moves_the_pin(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    first = record(ws, store).hypothesis_sha

    register(ws, store, document(title="A better title"))

    assert record(ws, store).hypothesis_sha != first


def test_re_registering_appends_a_repin_event(ws: Workspace, store: StateStore) -> None:
    register(ws, store)

    register(ws, store, document(title="A better title"))

    assert [event.kind for event in store.events(subject=HYP_ID)] == ["registered", "repinned"]


def test_a_pin_records_the_keep_rule_and_a_re_pin_moves_an_older_one_saying_so(
    ws: Workspace, store: StateStore
) -> None:
    """Every pin is judged under the paired keep rule; a row pinned before pins recorded one
    reads the floored rule its `k_se` was chosen for, until a re-pin moves it and the
    `repinned` event says from what."""
    register(ws, store)
    assert keep_rule(store, HYP_ID) == PAIRED == record(ws, store).keep_rule
    assert keep_rule(store, "never_registered") == PAIRED
    store.connection.execute(
        "UPDATE hypotheses SET pins = json_remove(pins, '$.keep_rule') WHERE hyp_id = ?",
        (HYP_ID,),
    )
    assert keep_rule(store, HYP_ID) == OWN_FLOOR == record(ws, store).keep_rule
    assert record(ws, store).payload()["keep_rule"] == OWN_FLOOR

    register(ws, store)

    assert keep_rule(store, HYP_ID) == PAIRED
    moved = store.events(subject=HYP_ID)[1:]
    assert moved[-1].detail[KEEP_RULE] == {"from": OWN_FLOOR, "to": PAIRED}
    register(ws, store, document(title="A better title"))
    again = store.events(subject=HYP_ID)[-1]
    assert KEEP_RULE not in again.detail, "a pin already paired moves nothing"


def test_a_re_registration_keeps_the_status_of_a_still_classified_hypothesis(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    hyp.set_status(store, HYP_ID, "researching")

    register(ws, store, document(title="A better title", **SLEEVE_CLASSIFICATION))

    assert record(ws, store).status == "researching"


def test_a_re_registration_that_lost_its_classification_returns_to_draft(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    hyp.set_status(store, HYP_ID, "researching")

    register(ws, store, DOCUMENT)

    found = record(ws, store)
    assert found.status == "draft"
    assert found.construct is None


def test_a_re_registration_keeps_the_creation_time(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    created = record(ws, store).created_at

    register(ws, store, document(title="A better title"))

    found = record(ws, store)
    assert found.created_at == created
    assert found.updated_at >= created


# -- what clears the best ------------------------------------------------------


def test_a_re_registration_within_the_same_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store)
    set_best(store)

    register(ws, store, document(title="A better title"))

    found = record(ws, store)
    assert found.best_sha == "c" * 64
    assert found.best_metric == 1.5


def test_a_re_pin_that_only_declares_a_grid_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """`prior_trials` is not scope: the best's metric means what it meant, and the next
    baseline judges it under the margin the grid widens."""
    register(ws, store)
    set_best(store)
    grid = b"# 27 pre-registered settings\n"
    (ws.root / "evidence").mkdir()
    (ws.root / "evidence" / "grid.md").write_bytes(grid)
    block = {"count": 27, "source": "evidence/grid.md", "sha256": sha256(grid).hexdigest()}

    register(ws, store, document(prior_trials=block))

    found = record(ws, store)
    assert found.best_sha == "c" * 64
    assert found.best_metric == 1.5
    assert "prior_trials" not in found.pins
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


DATED_ROW: dict[str, Any] = {
    "pre": 872.9,
    "open": 37.2,
    "rth": 9.0,
    "post": 90.0,
    "n_sessions": 5,
    "n_open": 25,
}
"""A year's widths, as a dated spread states them."""

DATED_COSTS: dict[str, Any] = {
    "commission_bps": 0.5,
    "slippage_bps": 1.0,
    "spread": "dated",
    "dated": [
        {"instrument": "DEMO", "from": "2023-01-01", **DATED_ROW},
        {"instrument": "DEMO", "from": "2024-01-01", **DATED_ROW},
    ],
}


def test_a_re_pin_under_the_same_dated_spread_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """The pin holds the table as JSON reads it back and the file states it as rows the
    model holds; they are one table, so a re-pin that moves nothing else keeps the best.
    Measured clearing seven bests with "costs changed" from a table to the same table, on a
    re-pin that only declared each hypothesis's grid."""
    register(ws, store, document(costs=DATED_COSTS))
    set_best(store)

    register(ws, store, document(costs=DATED_COSTS, title="A better title"))

    found = record(ws, store)
    assert found.best_sha == "c" * 64
    assert found.best_metric == 1.5
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


def test_a_re_pin_that_moves_a_row_of_a_dated_spread_clears_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(costs=DATED_COSTS))
    set_best(store)
    wider = {**DATED_COSTS["dated"][1], "rth": 12.0}

    register(ws, store, document(costs={**DATED_COSTS, "dated": [DATED_COSTS["dated"][0], wider]}))

    found = record(ws, store)
    assert found.best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert "costs changed" in str(cleared[-1].detail["reason"])


def test_reordering_the_universe_is_not_a_change_of_scope(ws: Workspace, store: StateStore) -> None:
    register(ws, store, document(universe=["DEMO", "EURO"]))
    set_best(store)

    register(ws, store, document(universe=["EURO", "DEMO"]))

    assert record(ws, store).best_sha == "c" * 64


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("universe", ["EURO"]),
        ("resolution", "5m"),
        ("data_requirements", ["bar", "quote"]),
        ("sizing", {"mode": "full_book", "budget": 100.0}),
        ("warmup", {"sessions": 20}),
        ("benchmark", {"hold": "first_leg"}),
        (
            "costs",
            {
                "commission_bps": 0.5,
                "slippage_bps": 1.0,
                "spread": "fixed_bps",
                "fixed_bps": 2,
                "maker_bps": 0.12,
            },
        ),
        (
            "costs",
            {
                "commission_bps": 0.5,
                "slippage_bps": 1.0,
                "spread": "fixed_bps",
                "fixed_bps": 2,
                "maker_per_share": 0.004,
            },
        ),
        (
            "costs",
            {
                "commission_bps": 0.5,
                "slippage_bps": 1.0,
                "spread": "fixed_bps",
                "fixed_bps": 2,
                "slippage_ticks": 1,
            },
        ),
    ],
)
def test_a_change_of_scope_clears_the_best(
    ws: Workspace, store: StateStore, field: str, value: Any
) -> None:
    """Held a day, so a benchmark is admissible; the horizon itself is not scope."""
    register(ws, store, document(horizon="1d"))
    set_best(store)

    register(ws, store, document(horizon="1d", **{field: value}))

    found = record(ws, store)
    assert found.best_sha is None
    assert found.best_metric is None
    assert found.best_run_id is None


def test_a_change_of_construct_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """The override path: the operator states another construct and re-pins."""
    write_strategy(ws, HOST_ID)
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)

    register(ws, store, document(**FILTER_CLASSIFICATION))

    found = record(ws, store)
    assert found.construct == "filter"
    assert found.best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "construct changed from 'sleeve' to 'filter'; "
        "objective changed from 'net_edge_bps' to 'marginal_net_edge_bps'"
    ]


def test_clearing_the_classification_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """A draft has no construct, and the best was earned as one."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)

    register(ws, store, DOCUMENT)

    found = record(ws, store)
    assert found.status == "draft"
    assert found.best_sha is None


def test_a_re_registration_under_the_same_construct_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)

    register(ws, store, document(title="A better title", **SLEEVE_CLASSIFICATION))

    assert record(ws, store).best_sha == "c" * 64


def test_a_row_pinned_before_the_construct_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from the first release pinned the construct in its column only."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["construct"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title", **SLEEVE_CLASSIFICATION))

    assert record(ws, store).best_sha == "c" * 64


def test_a_row_pinned_before_sizing_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before 0.4.0 has no `sizing` key in its pins, which reads as no rule."""
    register(ws, store)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["sizing"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64


SIZED: dict[str, Any] = {"mode": "full_book", "budget": 100.0}


def test_a_full_book_file_that_states_no_cap_keeps_the_pins_it_had_before_the_key() -> None:
    """A pin written before `cap` existed held the mode and the budget alone, so a file that
    does not state it dumps the same two and a re-pin after the upgrade keeps its best."""
    assert (
        hyp.registry.scope_of(Hypothesis.model_validate(document(sizing=SIZED)))["sizing"] == SIZED
    )


def test_a_row_pinned_with_full_book_keeps_the_best_and_adding_the_cap_clears_it(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(sizing=SIZED))
    set_best(store)

    register(ws, store, document(title="A better title", sizing=SIZED))
    assert record(ws, store).best_sha == "c" * 64

    register(ws, store, document(sizing={**SIZED, "cap": "room"}))
    assert record(ws, store).best_sha is None


def pin_before_costs(store: StateStore) -> None:
    """Rewrite the row's pins in the shape a release before 0.13 wrote: no `costs` key."""
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["costs"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )


LATER: dict[str, Any] = {**DOCUMENT["costs"], "latency_ms": 20}
"""The fixture's schedule with the venue seeing each order 20 ms late."""


def test_a_row_pinned_before_costs_joined_the_scope_keeps_the_best_under_the_same_costs(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before 0.13 has no `costs` key in its pins, but the file it pinned has one,
    and it charges what the file charges now."""
    register(ws, store)
    set_best(store)
    pin_before_costs(store)

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


def test_a_row_pinned_before_costs_joined_the_scope_clears_the_best_the_file_charged_otherwise(
    ws: Workspace, store: StateStore
) -> None:
    """Measured on four hypotheses pinned under 0.12 and re-pinned with a latency added: the
    missing key read as the new schedule, and each kept the best it scored at zero delay."""
    register(ws, store)
    set_best(store)
    pin_before_costs(store)

    register(ws, store, document(costs=LATER))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "costs changed from {'commission_bps': 0.5, 'slippage_bps': 1.0, 'spread': "
        "'fixed_bps', 'fixed_bps': 2.0} to {'commission_bps': 0.5, 'slippage_bps': 1.0, "
        "'spread': 'fixed_bps', 'fixed_bps': 2.0, 'latency_ms': 20.0}"
    ]


@pytest.mark.parametrize(
    "pinned",
    [None, "d" * 64, b"schema: 2\n"],
    ids=["no-sha", "no-bytes", "unreadable-bytes"],
)
def test_a_row_pinned_before_costs_joined_the_scope_whose_file_is_gone_keeps_the_best(
    ws: Workspace, store: StateStore, pinned: str | bytes | None
) -> None:
    """With no pinned file to read — no sha, no bytes under it, or bytes this kanso does not
    read as a hypothesis — nothing says what the old pin charged, and an upgrade must not
    clear every best in a workspace, so the missing key reads as the schedule it meets."""
    register(ws, store)
    set_best(store)
    pin_before_costs(store)
    sha = store.put_blob(pinned) if isinstance(pinned, bytes) else pinned
    store.connection.execute(
        "UPDATE hypotheses SET hypothesis_sha = ? WHERE hyp_id = ?", (sha, HYP_ID)
    )

    register(ws, store, document(costs=LATER))

    assert record(ws, store).best_sha == "c" * 64


def test_a_change_of_warmup_names_the_sessions_that_moved(ws: Workspace, store: StateStore) -> None:
    """A run warmed on a prefix and one run cold measured different things over the same days."""
    register(ws, store, document(warmup={"sessions": 10}))
    set_best(store)

    register(ws, store, document(warmup={"sessions": 20}))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "warmup changed from {'sessions': 10} to {'sessions': 20}"
    ]


def test_a_row_pinned_before_warmup_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before 0.8.0 has no `warmup` key in its pins, which reads as no prefix."""
    register(ws, store)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["warmup"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64


def test_a_benchmark_names_the_leg_it_holds(ws: Workspace, store: StateStore) -> None:
    """Under a benchmark the universe's order is scope: its first name is what is held."""
    held = {"horizon": "1d", "benchmark": {"hold": "first_leg"}}
    register(ws, store, document(universe=["DEMO", "EURO"], **held))
    set_best(store)

    register(ws, store, document(universe=["EURO", "DEMO"], **held))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "benchmark changed from {'hold': 'first_leg', 'leg': 'DEMO'} to "
        "{'hold': 'first_leg', 'leg': 'EURO'}"
    ]


def test_a_change_of_book_policy_names_the_rule_that_moved(
    ws: Workspace, store: StateStore
) -> None:
    """A reset, a carry and a maintenance floor each change the equity path a metric reads."""
    register(ws, store, document(book={"reset": "monthly"}))
    set_best(store)

    register(ws, store, document(book={"reset": "monthly", "financing_rate_bps": 100}))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "book changed from {'financing_rate_bps': 0.0, 'maintenance_pct': None, "
        "'reset': 'monthly'} to {'reset': 'monthly', 'financing_rate_bps': 100.0, "
        "'maintenance_pct': None}"
    ], "the pinned side reads back from JSON with its keys sorted"


def test_a_change_of_depth_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """A rule that saw the book every tenth of a second and one that saw it every second are
    different strategies over the same days, so the grid and the levels shown are scope."""
    booked = {
        "resolution": "tick",
        "data_requirements": ["book", "trade"],
        "costs": {**DOCUMENT["costs"], "latency_ms": 20},
    }
    register(ws, store, document(**booked, depth={"every_ms": 100, "levels": 3}))
    set_best(store)

    register(ws, store, document(**booked, depth={"every_ms": 1000, "levels": 3}))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "depth changed from {'every_ms': 100, 'levels': 3} to {'every_ms': 1000, 'levels': 3}"
    ]


WEEKLY: dict[str, Any] = {
    "period": "week",
    "opens": "Mon 04:00",
    "tz": "America/New_York",
    "target_bp": 1000,
    "of": "capital",
}


def test_adding_a_period_target_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """A card stopped for the rest of each week it reached its target and one that traded
    through every week are different books over the same days."""
    register(ws, store)
    set_best(store)

    register(ws, store, document(period_target=WEEKLY))

    assert record(ws, store).best_sha is None
    assert [reason.split(" changed")[0] for reason in cleared_reasons(store)] == ["period_target"]


def test_a_change_of_period_target_clears_the_best(ws: Workspace, store: StateStore) -> None:
    register(ws, store, document(period_target=WEEKLY))
    set_best(store)

    register(ws, store, document(period_target={**WEEKLY, "of": "period_open"}))

    assert record(ws, store).best_sha is None
    (reason,) = cleared_reasons(store)
    assert reason.startswith("period_target changed from ")
    assert "'of': 'capital'" in reason and "'of': 'period_open'" in reason


def test_a_row_pinned_before_period_target_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """No file could state the key before it existed, so a pin without it reads as none."""
    register(ws, store)
    set_best(store)
    pin_before(store, "period_target")

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


TICK_BARS: dict[str, Any] = {
    "universe": ["DEMO", "EURO"],
    "resolution": "tick",
    "data_requirements": ["bar", "trade"],
    "data_by_instrument": {"DEMO": ["trade"], "EURO": ["bar"]},
    "costs": {**DOCUMENT["costs"], "latency_ms": 20},
}
"""One name's prints beside another's bars, at tick resolution: bars read at a size the file
states."""


def test_a_change_of_bar_resolution_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """A rule that read its signal's bars a minute at a time and one that read them five
    minutes at a time measured different runs over the same days."""
    register(ws, store, document(**TICK_BARS, bar_resolution="1m"))
    set_best(store)

    register(ws, store, document(**TICK_BARS, bar_resolution="5m"))

    assert record(ws, store).best_sha is None
    assert cleared_reasons(store) == ["bar_resolution changed from '1m' to '5m'"]


def test_a_row_pinned_before_bar_resolution_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """No file could state the key before it existed, so a pin without it reads as none."""
    register(ws, store)
    set_best(store)
    pin_before(store, "bar_resolution")

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_row_pinned_before_depth_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before `depth` has no key for it in its pins, which reads as no depth."""
    register(ws, store)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["depth"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64


def cleared_reasons(store: StateStore) -> list[str]:
    """Why each `best_cleared` event of the hypothesis says its best went, in order."""
    return [
        str(event.detail["reason"])
        for event in store.events(subject=HYP_ID)
        if event.kind == "best_cleared"
    ]


def pin_before(store: StateStore, *names: str) -> None:
    """Rewrite the row's pins in the shape a release before `names` joined the scope wrote."""
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    for name in names:
        del pins[name]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )


MIXED: dict[str, Any] = {"universe": ["DEMO", "EURO"], "data_requirements": ["bar", "trade"]}
"""Two names that may be asked for different types: either one's prints, or both."""


def test_a_change_of_the_types_an_instrument_is_asked_for_clears_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A rule handed one leg's prints and one that never saw them measured different runs over
    the same days, though `data_requirements` names the same types in both."""
    register(ws, store, document(**MIXED))
    set_best(store)

    register(ws, store, document(**MIXED, data_by_instrument={"EURO": ["bar"]}))

    assert record(ws, store).best_sha is None
    assert cleared_reasons(store) == ["data_by_instrument changed from None to {'EURO': ['bar']}"]


def test_listing_an_instrument_with_every_required_type_is_not_a_change_of_scope(
    ws: Workspace, store: StateStore
) -> None:
    """An instrument listed with every required type, in any order, is asked for what an
    unlisted one is: it sees the same data, so the best stands."""
    register(ws, store, document(**MIXED))
    set_best(store)

    register(ws, store, document(**MIXED, data_by_instrument={"EURO": ["trade", "bar"]}))

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_row_pinned_before_data_by_instrument_joined_the_scope_reads_its_file(
    ws: Workspace, store: StateStore
) -> None:
    """A file could narrow an instrument's types before the narrowing was scope. Its row
    keeps its best while the file narrows the same way, and loses it when the file moves."""
    narrowed = document(**MIXED, data_by_instrument={"EURO": ["bar"]})
    register(ws, store, narrowed)
    set_best(store)
    pin_before(store, "data_by_instrument", "session_scope")

    register(ws, store, {**narrowed, "title": "A better title"})

    assert record(ws, store).best_sha == "c" * 64
    pin_before(store, "data_by_instrument", "session_scope")

    register(ws, store, document(**MIXED, data_by_instrument={"DEMO": ["bar"]}))

    assert record(ws, store).best_sha is None
    assert cleared_reasons(store) == [
        "data_by_instrument changed from {'EURO': ['bar']} to {'DEMO': ['bar']}"
    ]


SCOPED: dict[str, Any] = {
    "universe": ["DEMO", "EURO"],
    "data_requirements": ["bar", "scope_tape"],
}
"""Two names and the custom series a session scope reads its flag off."""

TAPE: dict[str, Any] = {"series": "scope_tape", "flag": "in_play", "always": ["DEMO"]}
"""DEMO every session, EURO on the sessions the tape's `in_play` admits it."""


def pin_document(store: StateStore, doc: dict[str, Any]) -> None:
    """Pin a document as `hyp add` does once the workspace has validated it.

    A session scope's series is a custom type an extension registers, and a registration
    lasts the life of the process, so these pin the schema-valid document directly. The
    scope is decided by the pin, which `hyp add` and `classify` both go through.
    """
    source = yaml.safe_dump(doc, sort_keys=False)
    hyp.pin(store, parse_yaml(Hypothesis, source, "hypothesis.yaml"), source.encode("utf-8"))


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        (
            None,
            TAPE,
            "session_scope changed from None to "
            "{'series': 'scope_tape', 'flag': 'in_play', 'always': ['DEMO']}",
        ),
        (
            TAPE,
            {**TAPE, "always": []},
            "session_scope changed from {'always': ['DEMO'], 'flag': 'in_play', "
            "'series': 'scope_tape'} to {'series': 'scope_tape', 'flag': 'in_play', "
            "'always': []}",
        ),
        (
            TAPE,
            None,
            "session_scope changed from {'always': ['DEMO'], 'flag': 'in_play', "
            "'series': 'scope_tape'} to None",
        ),
    ],
    ids=["adopted", "changed", "dropped"],
)
def test_a_change_of_session_scope_clears_the_best(
    ws: Workspace,
    store: StateStore,
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
    reason: str,
) -> None:
    """A strategy handed every name of a pool every session and one handed the names a flag
    admitted measured different runs over the same days."""
    pin_document(store, document(**SCOPED, session_scope=before))
    set_best(store)

    pin_document(store, document(**SCOPED, session_scope=after))

    assert record(ws, store).best_sha is None
    assert cleared_reasons(store) == [reason]


def test_an_unrelated_change_under_a_session_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A title is not scope, and nor is the order of the names a scope always delivers."""
    pin_document(store, document(**SCOPED, session_scope={**TAPE, "always": ["DEMO", "EURO"]}))
    set_best(store)

    pin_document(
        store,
        document(
            **SCOPED,
            title="A better title",
            session_scope={**TAPE, "always": ["EURO", "DEMO"]},
        ),
    )

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_row_pinned_before_session_scope_joined_the_scope_reads_its_file(
    ws: Workspace, store: StateStore
) -> None:
    """A session scope could be stated from 0.12.0, before it was scope, so its absence from
    a row's pins says nothing: read as no scope, every scoped hypothesis would lose its best
    on its next re-pin whatever changed; read as unchanged, none would on any change."""
    pin_document(store, document(**SCOPED, session_scope=TAPE))
    set_best(store)
    pin_before(store, "data_by_instrument", "session_scope")

    pin_document(store, document(**SCOPED, title="A better title", session_scope=TAPE))

    assert record(ws, store).best_sha == "c" * 64
    pin_before(store, "data_by_instrument", "session_scope")

    pin_document(store, document(**SCOPED, session_scope={**TAPE, "flag": "gapped"}))

    assert record(ws, store).best_sha is None
    assert cleared_reasons(store) == [
        "session_scope changed from {'series': 'scope_tape', 'flag': 'in_play', "
        "'always': ['DEMO']} to {'series': 'scope_tape', 'flag': 'gapped', 'always': ['DEMO']}"
    ]


def test_a_row_pinned_before_session_scope_joined_whose_file_is_gone_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """With no pinned file to read, nothing says what the old pin scoped, and an upgrade must
    not clear every best in a workspace, so the missing key reads as the scope it meets."""
    pin_document(store, document(**SCOPED, session_scope=TAPE))
    set_best(store)
    pin_before(store, "data_by_instrument", "session_scope")
    store.connection.execute(
        "UPDATE hypotheses SET hypothesis_sha = ? WHERE hyp_id = ?", ("d" * 64, HYP_ID)
    )

    pin_document(store, document(**SCOPED, session_scope={**TAPE, "flag": "gapped"}))

    assert record(ws, store).best_sha == "c" * 64


FORECASTING: dict[str, Any] = {**FORECAST_HYPOTHESIS, "id": HYP_ID}
"""A forecast of the next five sessions' realised variance, under the id these tests read."""


def forecasting(**changes: Any) -> dict[str, Any]:
    """The forecast with these fields of its block replaced."""
    return {**FORECASTING, "forecast": {**FORECASTING["forecast"], **changes}}


@pytest.mark.parametrize(
    ("change", "moved"),
    [
        (
            {
                "target": {
                    "instrument": "DEMO",
                    "quantity": "range",
                    "params": {},
                }
            },
            ("'quantity': 'realised_variance'", "'quantity': 'range'"),
        ),
        ({"horizons": [1, 2]}, ("'horizons': [1, 2, 3, 4, 5]", "'horizons': [1, 2]")),
        ({"decision": {"before_close": "5m"}}, ("'before_close': '10m'", "'before_close': '5m'")),
        (
            {"panel": {**FORECASTING["forecast"]["panel"], "extended": ["DEMO"]}},
            ("'panel': {", "'extended': ['DEMO']"),
        ),
    ],
    ids=["target", "horizons", "decision", "panel"],
)
def test_a_change_of_forecast_clears_the_best(
    ws: Workspace, store: StateStore, change: dict[str, Any], moved: tuple[str, str]
) -> None:
    """A forecast's skill is a share of the strongest naive's loss at its target and horizons,
    read at its decision instant: a skill at one is no number at another. A forecast file is
    pinned directly, as the session scope's are, since `hyp add` validates none yet."""
    pin_document(store, FORECASTING)
    set_best(store)

    pin_document(store, forecasting(**change))

    assert record(ws, store).best_sha is None
    (reason,) = cleared_reasons(store)
    assert reason.startswith("forecast changed from ")
    before, after = moved
    assert reason.index(before) < reason.index(" to ") < reason.index(after)


def test_an_unrelated_change_to_a_forecast_s_file_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    pin_document(store, FORECASTING)
    set_best(store)

    pin_document(store, {**FORECASTING, "title": "A better title"})

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_forecast_pinned_before_its_panel_could_name_extended_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """The pins hold the block without the key where nothing is named there, as every row did
    before the key existed, so an upgrade and a new title clear nothing."""
    pin_document(store, FORECASTING)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    kept = json.loads(held["pins"])["forecast"]["panel"]
    assert set(kept) == {"grid", "instruments", "daily", "signals"}

    pin_document(store, forecasting(panel={**FORECASTING["forecast"]["panel"], "extended": []}))

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_row_pinned_before_forecast_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """No file could state the key before it existed, so a pin without it reads as none."""
    register(ws, store)
    set_best(store)
    pin_before(store, "forecast")

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64
    assert cleared_reasons(store) == []


def test_a_row_pinned_before_benchmark_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before 0.8.0 has no `benchmark` key in its pins, which reads as none."""
    register(ws, store)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["benchmark"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64


def test_a_row_pinned_before_book_joined_the_scope_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """A row from before 0.8.0 has no `book` key in its pins, which reads as no policy."""
    register(ws, store)
    set_best(store)
    held = store.connection.execute(
        "SELECT pins FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    pins = json.loads(held["pins"])
    del pins["book"]
    store.connection.execute(
        "UPDATE hypotheses SET pins = ? WHERE hyp_id = ?", (json.dumps(pins), HYP_ID)
    )

    register(ws, store, document(title="A better title"))

    assert record(ws, store).best_sha == "c" * 64


def test_a_change_of_objective_clears_the_best(ws: Workspace, store: StateStore) -> None:
    """A best is a number in its objective's units; under another objective it means nothing."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    daily = {
        **SLEEVE_CLASSIFICATION,
        "horizon": "1d",
        "objective": {"id": "wf_sharpe_net", "params": {"min_delta": 0.1, "k_se": 1.0}},
    }

    register(ws, store, document(**daily))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["reason"] for event in cleared] == [
        "objective changed from 'net_edge_bps' to 'wf_sharpe_net'"
    ]


def test_a_row_pinned_before_the_objective_joined_the_scope_answers_from_its_column(
    ws: Workspace, store: StateStore
) -> None:
    """An upgrade must not clear every best in a workspace on the next re-pin."""
    register(ws, store)
    set_best(store)
    pins = json.loads(store.connection.execute("SELECT pins FROM hypotheses").fetchone()["pins"])
    pins.pop("objective")
    store.connection.execute("UPDATE hypotheses SET pins = ?", (json.dumps(pins, sort_keys=True),))

    register(ws, store)

    assert record(ws, store).best_sha == "c" * 64
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


def test_a_card_gate_added_clears_the_best_and_names_it(ws: Workspace, store: StateStore) -> None:
    """A best kept without a gate was never judged by it. Kept across the re-pin
    that added `edge_per_trade`, it was what the next run started from and what `research
    show` printed, a strategy whose trades lose on average included."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    guard = {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 1.0}}

    register(ws, store, document(**SLEEVE_CLASSIFICATION, required_constraints=[guard]))

    assert record(ws, store).best_sha is None
    cleared = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert [event.detail["gates_added"] for event in cleared] == [
        ['edge_per_trade {"k_se": 1.0, "min_bps": 0.0}']
    ]
    assert (
        cleared[0]
        .detail["reason"]
        .startswith(
            'card gates added: edge_per_trade {"k_se": 1.0, "min_bps": 0.0}; the best was kept '
            "without them"
        )
    )


def test_a_card_gate_spelled_again_at_the_same_values_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    """`2` and `2.0` are one threshold to the gate, so a re-pin that only re-spells them has
    added nothing; keyed by their JSON spelling they read as a gate added and cleared the
    best."""
    guard = {"id": "edge_per_trade", "params": {"min_bps": 2, "k_se": 1}}
    register(ws, store, document(**SLEEVE_CLASSIFICATION, required_constraints=[guard]))
    set_best(store)
    respelled = {"id": "edge_per_trade", "params": {"min_bps": 2.0, "k_se": 1.0}}

    register(ws, store, document(**SLEEVE_CLASSIFICATION, required_constraints=[respelled]))

    assert record(ws, store).best_sha == "c" * 64
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


def test_a_card_gate_moved_to_other_parameters_clears_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    stricter = {
        **SLEEVE_CLASSIFICATION,
        "constraints": [{"id": "strategy_integrity"}, {"id": "min_trades", "params": {"min": 60}}],
    }

    register(ws, store, document(**stricter))

    assert record(ws, store).best_sha is None


def test_a_card_gate_dropped_keeps_the_best(ws: Workspace, store: StateStore) -> None:
    """The best passed every gate it is still held to."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    fewer = {**SLEEVE_CLASSIFICATION, "constraints": [{"id": "strategy_integrity"}]}

    register(ws, store, document(**fewer))

    assert record(ws, store).best_sha == "c" * 64
    assert "best_cleared" not in [event.kind for event in store.events(subject=HYP_ID)]


def test_a_gate_moved_between_the_two_lists_at_the_same_parameters_keeps_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    moved = {**SLEEVE_CLASSIFICATION, "constraints": [{"id": "strategy_integrity"}]}

    register(
        ws,
        store,
        document(**moved, required_constraints=[{"id": "min_trades", "params": {"min": 30}}]),
    )

    assert record(ws, store).best_sha == "c" * 64


def test_a_gate_added_beside_a_change_of_scope_is_named_with_it(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    guard = {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 1.0}}

    register(
        ws,
        store,
        document(**SLEEVE_CLASSIFICATION, resolution="5m", required_constraints=[guard]),
    )

    (cleared,) = [event for event in store.events(subject=HYP_ID) if event.kind == "best_cleared"]
    assert cleared.detail["reason"].startswith(
        "resolution changed from '1m' to '5m'; card gates added: edge_per_trade"
    )


def test_a_row_whose_pinned_file_is_gone_says_no_gate_was_added(
    ws: Workspace, store: StateStore
) -> None:
    """As a scope the store cannot read says nothing moved."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    set_best(store)
    store.connection.execute("UPDATE hypotheses SET hypothesis_sha = ?", ("d" * 64,))
    guard = {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 1.0}}

    register(ws, store, document(**SLEEVE_CLASSIFICATION, required_constraints=[guard]))

    assert record(ws, store).best_sha == "c" * 64


def test_clearing_the_best_says_so_in_the_event_log(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    set_best(store)

    register(ws, store, document(resolution="5m"))

    events = store.events(subject=HYP_ID)
    assert [event.kind for event in events] == ["registered", "best_cleared", "repinned"]
    assert events[1].detail["reason"] == "resolution changed from '1m' to '5m'"


@pytest.mark.parametrize("best", [True, False])
def test_a_re_pin_records_on_its_own_event_whether_it_moved_the_scope_or_added_a_gate(
    ws: Workspace, store: StateStore, best: bool
) -> None:
    """With a best to clear or none: a stall measured before either move was measured under
    what it replaced, and with no best there is no `best_cleared` to say so."""
    register(ws, store, document(**SLEEVE_CLASSIFICATION))
    if best:
        set_best(store)
    guard = {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 1.0}}
    retitled = {**SLEEVE_CLASSIFICATION, "title": "A better title"}

    register(ws, store, document(**retitled))
    register(ws, store, document(**retitled, resolution="5m"))
    register(ws, store, document(**retitled, resolution="5m", required_constraints=[guard]))

    events = store.events(subject=HYP_ID)
    assert RESCOPED not in events[0].detail, "a first registration replaces nothing"
    assert [e.detail[RESCOPED] for e in events if e.kind == "repinned"] == [False, True, True]
    cleared = [event for event in events if event.kind == "best_cleared"]
    assert len(cleared) == (1 if best else 0), "the second move had no best left to clear"


def test_a_registration_whose_pins_record_no_scope_clears_the_best(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store)
    set_best(store)
    store.connection.execute("UPDATE hypotheses SET pins = '{}' WHERE hyp_id = ?", (HYP_ID,))

    register(ws, store, DOCUMENT)

    assert record(ws, store).best_sha is None


# -- the refusal while a run is active -----------------------------------------


def test_re_registering_is_refused_while_a_run_is_active(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    begin_run(store, HYP_ID)

    with pytest.raises(KansoError) as failure:
        register(ws, store, document(title="A better title"))

    assert failure.value.code is Exit.PRECONDITION
    assert "active run (r1)" in failure.value.message


def test_the_pin_does_not_move_while_a_run_is_active(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    pinned = record(ws, store).hypothesis_sha
    begin_run(store, HYP_ID)

    with pytest.raises(KansoError):
        register(ws, store, document(title="A better title"))

    assert record(ws, store).hypothesis_sha == pinned


def test_an_ended_run_no_longer_refuses_a_registration(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    begin_run(store, HYP_ID)
    store.connection.execute("UPDATE runs SET ended_at = '2026-01-02' WHERE run_id = 'r1'")

    register(ws, store, document(title="A better title"))

    assert record(ws, store).active_run is None


# -- showing -------------------------------------------------------------------


def test_show_without_an_id_lists_every_registration(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    register(ws, store, document(id="another_one"))

    listed = hyp.show(ws, store)

    assert isinstance(listed, list)
    assert [found.hyp_id for found in listed] == ["another_one", HYP_ID]


def test_show_reports_the_active_run(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    begin_run(store, HYP_ID)

    assert record(ws, store).active_run == "r1"


def test_show_notices_a_file_that_has_moved_off_its_pin(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    assert record(ws, store).pinned

    write_hypothesis(ws, document(title="Edited since"))

    found = record(ws, store)
    assert not found.pinned
    assert found.file_sha != found.hypothesis_sha


def test_show_reports_a_missing_file(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    ws.path("hypotheses", HYP_ID, "hypothesis.yaml").unlink()

    found = record(ws, store)
    assert found.file_sha is None
    assert not found.pinned


def test_show_refuses_an_unregistered_id(ws: Workspace, store: StateStore) -> None:
    with pytest.raises(KansoError) as failure:
        hyp.show(ws, store, "never_seen")

    assert failure.value.code is Exit.PRECONDITION
    assert "not a registered hypothesis" in failure.value.message


def test_the_payload_is_one_json_object(ws: Workspace, store: StateStore) -> None:
    register(ws, store, document(**SLEEVE_CLASSIFICATION))

    payload = record(ws, store).payload()

    assert payload["id"] == HYP_ID
    # A file that arrives already classified registers as classified: the operator has
    # stated what the thesis is, and no model is needed to repeat it back.
    assert payload["status"] == "classified"
    assert payload["construct"] == "sleeve"
    assert payload["pinned"] is True
    assert payload["path"] == f"hypotheses/{HYP_ID}/hypothesis.yaml"


def test_a_hypothesis_the_registry_holds_no_pin_for_is_read_from_its_committed_file(
    ws: Workspace, store: StateStore
) -> None:
    """A clone whose `state.db` never travelled reads a hypothesis from the file committed
    with the workspace, as it would read the pin."""
    path = write_hypothesis(ws, DOCUMENT)

    assert hyp.hypothesis_of(ws, store, HYP_ID) == parse_yaml(
        Hypothesis, path.read_text(encoding="utf-8"), path.name
    )


def test_a_hypothesis_neither_registered_nor_committed_is_refused_with_the_command_to_add_it(
    ws: Workspace, store: StateStore
) -> None:
    with pytest.raises(KansoError, match="neither registered nor present") as refused:
        hyp.hypothesis_of(ws, store, HYP_ID)

    assert refused.value.code == Exit.PRECONDITION
    assert refused.value.remedy == f"run `kanso hyp add hypotheses/{HYP_ID}/hypothesis.yaml`"


# -- retiring ------------------------------------------------------------------


def test_retiring_ends_a_hypothesis(ws: Workspace, store: StateStore) -> None:
    register(ws, store)

    hyp.retire(ws, store, HYP_ID)

    assert record(ws, store).status == "retired"
    assert store.events(subject=HYP_ID)[-1].kind == "retired"


def test_retiring_is_refused_while_a_run_is_active(ws: Workspace, store: StateStore) -> None:
    register(ws, store)
    begin_run(store, HYP_ID)

    with pytest.raises(KansoError) as failure:
        hyp.retire(ws, store, HYP_ID)

    assert failure.value.code is Exit.PRECONDITION
    assert record(ws, store).status == "draft"


def test_resuming_undoes_a_retire_and_clears_the_failure_count(
    ws: Workspace, store: StateStore
) -> None:
    """The inverse of `retire`, which for a while did not exist."""
    register(ws, store)
    store.connection.execute(
        "UPDATE hypotheses SET consecutive_cert_failures = 4 WHERE hyp_id = ?", (HYP_ID,)
    )
    hyp.retire(ws, store, HYP_ID)

    assert hyp.resume(ws, store, HYP_ID) == "retired"

    assert record(ws, store).status == "researching"
    assert store.events(subject=HYP_ID)[-1].kind == "researching"
    held = store.connection.execute(
        "SELECT consecutive_cert_failures FROM hypotheses WHERE hyp_id = ?", (HYP_ID,)
    ).fetchone()
    assert int(held[0]) == 0, "saying keep going is saying the failures are not the reason to stop"


def test_resuming_takes_back_a_hypothesis_an_older_kanso_ended(
    ws: Workspace, store: StateStore
) -> None:
    """`failed` was written by a version that ended a hypothesis on n_fail failures."""
    register(ws, store)
    hyp.set_status(store, HYP_ID, "failed")

    assert hyp.resume(ws, store, HYP_ID) == "failed"
    assert record(ws, store).status == "researching"


def test_resuming_something_research_has_not_ended_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    register(ws, store)

    with pytest.raises(KansoError) as failure:
        hyp.resume(ws, store, HYP_ID)

    assert failure.value.code is Exit.PRECONDITION
    assert "nothing to resume" in str(failure.value)


def test_resuming_an_unregistered_id_is_refused(ws: Workspace, store: StateStore) -> None:
    with pytest.raises(KansoError) as failure:
        hyp.resume(ws, store, "never_seen")

    assert failure.value.code is Exit.PRECONDITION


def test_a_retired_hypothesis_does_not_move_until_it_is_resumed(
    ws: Workspace, store: StateStore
) -> None:
    """Work in flight must not undo the operator's own ending."""
    register(ws, store)
    hyp.retire(ws, store, HYP_ID)

    hyp.set_status(store, HYP_ID, "researching")

    assert record(ws, store).status == "retired"


def test_retiring_an_unregistered_id_is_refused(ws: Workspace, store: StateStore) -> None:
    with pytest.raises(KansoError) as failure:
        hyp.retire(ws, store, "never_seen")

    assert failure.value.code is Exit.PRECONDITION


def test_active_run_is_none_without_one(ws: Workspace, store: StateStore) -> None:
    register(ws, store)

    assert hyp.active_run(store, HYP_ID) is None
    hyp.refuse_active_run(store, HYP_ID, "re-pin")


def test_a_cost_model_that_states_no_maker_per_share_or_tick_charge_pins_the_scope_it_did() -> None:
    """`maker_per_share` and `slippage_ticks` joined the block with nothing stated by default, so
    a hypothesis that states neither keeps the scope it was pinned under and its best survives
    the upgrade."""
    parsed = Hypothesis.model_validate(DOCUMENT)

    assert hyp.registry.scope_of(parsed)["costs"] == {
        "commission_bps": 0.5,
        "slippage_bps": 1.0,
        "spread": "fixed_bps",
        "fixed_bps": 2.0,
    }
