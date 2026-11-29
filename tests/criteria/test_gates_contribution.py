"""The gates a per-period objective, a per-trade objective and a per-share account needed:
the contribution and the per-trade edge deflated for the search that found them, a floor on
the sessions an edge was seen on, and the recorded fills re-priced under another cost
model."""

from __future__ import annotations

from datetime import date, timedelta
from math import fsum
from typing import Any

import pytest

from kanso.criteria.gates import (
    CONTRIBUTION_BAND,
    bootstrap,
    cost_scenario,
    deflated_contribution,
    deflated_edge,
    min_event_days,
    null_maximum,
    null_quantile,
    repriced,
    stressed,
)
from kanso.criteria.objectives import wf_contribution_bps
from kanso.criteria.run import Fill
from tests.criteria.builders import START, at, build_run, context, fill, make_hyp, trade

CONTRIBUTION_HYP = {
    "objective": {"id": "wf_contribution_bps", "params": {"min_delta": 0.5, "k_se": 1.0}}
}
MARGINAL_HYP = {
    "objective": {"id": "marginal_wf_contribution_bps", "params": {"min_delta": 0.5, "k_se": 1.0}}
}
RETURNS = (30.0, -10.0, 40.0, 10.0, 50.0, -20.0, 60.0, 20.0)


def contribution_context(**overrides: Any) -> Any:
    research = build_run(RETURNS)
    fields: dict[str, Any] = {
        "hyp": make_hyp(**CONTRIBUTION_HYP),
        "stage": "cert",
        "params": {"min_probability": 0.5},
        "research_run": research,
        "trial_metrics": (2.0, 2.4, 1.8, 2.2),
    }
    return context(research, **{**fields, **overrides})


# --- deflated_contribution ----------------------------------------------------


def test_deflated_contribution_reports_a_probability_in_the_units_of_the_objective() -> None:
    result = deflated_contribution.evaluate(contribution_context())

    assert 0.0 <= result.evidence["probability"] <= 1.0
    assert result.evidence["trials"] == 4 and result.evidence["periods"] == 8
    assert result.evidence["contribution_bps"] > 0
    assert result.evidence["standard_error_bps"] > 0


def test_a_wider_search_deflates_a_contribution_further_and_a_noisier_one_no_further() -> None:
    """Only the count of draws and the estimate's own error set the bar: trials forty apart
    and trials a hundredth apart, two each, are the same search to the gate."""
    narrow = deflated_contribution.evaluate(contribution_context(trial_metrics=(2.0, 2.4)))
    wide = deflated_contribution.evaluate(contribution_context(trial_metrics=(2.0, 2.4) * 2500))
    tight = deflated_contribution.evaluate(contribution_context(trial_metrics=(2.0, 2.01)))
    loose = deflated_contribution.evaluate(contribution_context(trial_metrics=(-40.0, 40.0)))

    assert wide.evidence["probability"] < narrow.evidence["probability"]
    assert loose.evidence == tight.evidence


def test_the_search_is_counted_across_objectives() -> None:
    """Row 173: a hypothesis re-pinned from a per-trade edge to a contribution carries the
    strategy three hundred cards chose, and its deflation used to price two. The count of
    draws is every card that ran and traded, under any objective."""
    scored = (2.0, 2.4)
    alone = deflated_contribution.evaluate(contribution_context(trial_metrics=scored))
    carried = deflated_contribution.evaluate(contribution_context(trial_metrics=scored, trials=300))

    assert alone.evidence["trials"] == alone.evidence["scored_trials"] == 2
    assert carried.evidence["trials"] == 300 and carried.evidence["scored_trials"] == 2
    error = carried.evidence["standard_error_bps"]
    assert carried.evidence["bar_bps"] == pytest.approx(null_quantile(0.5, error, 300, 7))
    assert carried.evidence["bar_bps"] > alone.evidence["bar_bps"]
    assert carried.evidence["probability"] < alone.evidence["probability"]


def test_a_count_below_the_scored_set_is_never_used() -> None:
    """`trials` is 1 wherever nothing counted, so the scored set's own count is the floor."""
    result = deflated_contribution.evaluate(contribution_context(trials=1))

    assert result.evidence["trials"] == 4


def test_a_few_ruinous_trials_are_two_more_draws_and_nothing_else() -> None:
    """A rule that traded itself to ruin is a draw the selection weighed, and no more: the
    search is priced at its count, never at the width a ruin would read as."""
    steady = (2.0, 2.4, 2.2, 2.3, 2.1, 2.5)
    calm = deflated_contribution.evaluate(contribution_context(trial_metrics=steady, trials=8))
    ruined = deflated_contribution.evaluate(
        contribution_context(trial_metrics=(*steady, -400.0, -250.0))
    )

    assert ruined.evidence == {**calm.evidence, "scored_trials": 8}


def test_deflated_contribution_fails_below_the_floor() -> None:
    result = deflated_contribution.evaluate(
        contribution_context(params={"min_probability": 0.999}, trial_metrics=(-40.0, 40.0))
    )

    assert not result.passed and result.skipped is None


def test_the_marginal_form_deflates_the_differences_against_the_host() -> None:
    host = build_run(tuple(r / 2 for r in RETURNS))
    over = deflated_contribution.evaluate(
        contribution_context(hyp=make_hyp(**MARGINAL_HYP), host_research_run=host, host_run=host)
    )
    alone = deflated_contribution.evaluate(contribution_context())

    assert over.evidence["contribution_bps"] < alone.evidence["contribution_bps"]
    assert over.evidence["contribution_bps"] == pytest.approx(
        alone.evidence["contribution_bps"] / 2
    )


def test_deflated_contribution_is_skipped_on_a_sharpe_objective() -> None:
    result = deflated_contribution.evaluate(
        contribution_context(
            hyp=make_hyp(
                objective={"id": "wf_sharpe_net", "params": {"min_delta": 0.0, "k_se": 1.0}}
            )
        )
    )

    assert result.passed and result.skipped is not None and "not a contribution" in result.skipped


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {}},
        {"hyp": make_hyp(objective=None, constraints=None)},
        {"trial_metrics": (1.0,)},
        {"research_run": None},
        {"research_run": build_run((1.0, 1.0)), "run": build_run((1.0, 1.0)), "research_folds": 1},
        {"research_run": build_run((1.0,) * 8)},
        {"hyp": make_hyp(**MARGINAL_HYP), "host_research_run": None},
    ],
)
def test_deflated_contribution_without_its_context_judges_nothing(overrides: Any) -> None:
    result = deflated_contribution.evaluate(contribution_context(**overrides))

    assert result.passed and result.skipped is not None


def test_deflated_contribution_deflates_by_the_error_the_card_carried() -> None:
    """The estimate and its error are the objective's own over the research window, the
    numbers a card of these bytes carried, so the gate computes no error of its own."""
    research = build_run(RETURNS)
    estimate, error = wf_contribution_bps.compute(research, 4)
    result = deflated_contribution.evaluate(contribution_context())

    assert result.evidence["standard_error_bps"] == pytest.approx(error)
    assert result.evidence["freedom"] == 7, "eight periods"
    assert result.evidence["probability"] == pytest.approx(null_maximum(estimate, error, 4, 7))
    assert result.evidence["bar_bps"] == pytest.approx(null_quantile(0.5, error, 4, 7))
    assert (result.evidence["readings"], result.evidence["priced_trials"]) == (1, 4.0)
    assert "expected_maximum_bps" not in result.evidence


@pytest.mark.parametrize(
    ("gate", "made"),
    [(deflated_contribution, "contribution"), (deflated_edge, "edge")],
    ids=["deflated_contribution", "deflated_edge"],
)
def test_a_mean_s_deflation_prices_the_readings_of_its_search_before_this_one(
    gate: Any, made: str
) -> None:
    """Readings at 100 and 200 draws price a reading at 400 at 400 × (1 + 1/2 + 1/2) draws,
    which only a higher bar clears; a reading recorded at 400 or above read nothing this one
    does not, and the evidence says how many readings it priced and at how many draws."""
    build = contribution_context if made == "contribution" else edge_context
    alone = gate.evaluate(build(trials=400)).evidence
    read = gate.evaluate(build(trials=400, readings=(100, 200, 200))).evidence
    again = gate.evaluate(build(trials=400, readings=(400, 900))).evidence

    assert (alone["readings"], alone["priced_trials"]) == (1, 400.0)
    assert (read["readings"], read["priced_trials"]) == (3, 800.0)
    assert read["bar_bps"] > alone["bar_bps"] and read["probability"] < alone["probability"]
    assert read["probability"] == pytest.approx(
        null_maximum(
            read.get("contribution_bps", read.get("edge_bps")),
            read["standard_error_bps"],
            800.0,
            read["freedom"],
        )
    )
    assert again == alone


# --- deflated_edge --------------------------------------------------------------

EDGE_DAYS = [date(2024, 1, 1 + i) for i in range(8)]
EDGES = tuple(trade(day, pnl=pnl) for day, pnl in zip(EDGE_DAYS, (10.0, 30.0) * 4, strict=True))
"""A trade a day for eight days, at 10 and 30 bp in turn: a mean of 20 bp a trade whose eight
sessions alternate, so the error is the plain 10.69/sqrt(8)."""


def edge_context(**overrides: Any) -> Any:
    research = build_run((0.0,) * 8, trades=EDGES)
    fields: dict[str, Any] = {
        "hyp": make_hyp(),
        "stage": "cert",
        "params": {"min_probability": 0.95},
        "research_run": research,
        "trial_metrics": (18.0, 20.0, 22.0),
    }
    return context(research, **{**fields, **overrides})


def test_deflated_edge_deflates_the_research_edge_by_its_per_trade_error() -> None:
    """20 bp a trade over eight trades of variance 800/7, one a session, is read as 3.78 bp
    on seven degrees of freedom. The best of three Student's t variates of seven reaches 2.63
    one time in twenty, so the bar is 9.94 bp, and 20 bp clears it by more than two and a
    half of its errors."""
    error = (800 / 7) ** 0.5 / 8**0.5

    result = deflated_edge.evaluate(edge_context())

    assert result.passed and result.skipped is None
    assert result.evidence["edge_bps"] == pytest.approx(20.0)
    assert result.evidence["standard_error_bps"] == pytest.approx(error)
    assert result.evidence["freedom"] == 7, "eight sessions closed a trade"
    assert result.evidence["bar_bps"] == pytest.approx(9.941, abs=1e-3)
    assert result.evidence["bar_bps"] == pytest.approx(null_quantile(0.95, error, 3, 7))
    assert result.evidence["probability"] == pytest.approx(null_maximum(20.0, error, 3, 7))
    assert (result.evidence["trials"], result.evidence["trades"]) == (3, 8)


@pytest.mark.parametrize(
    ("gate", "made"),
    [(deflated_contribution, contribution_context), (deflated_edge, edge_context)],
    ids=["deflated_contribution", "deflated_edge"],
)
def test_a_mean_s_deflation_states_how_many_of_its_draws_a_grid_declared(
    gate: Any, made: Any
) -> None:
    """`trials` is every draw the maximum is taken over, a declared grid's settings among
    them; `prior_trials` says how many no card made, and changes nothing else."""
    carded = gate.evaluate(made(trials=30))
    gridded = gate.evaluate(made(trials=30, prior_trials=27))

    assert carded.evidence["prior_trials"] == 0
    assert gridded.evidence["prior_trials"] == 27
    assert gridded.evidence["trials"] == 30
    assert {**gridded.evidence, "prior_trials": 0} == carded.evidence


def test_deflated_edge_fails_an_edge_a_wide_search_would_have_found_by_chance() -> None:
    """20 bp a trade is 5.29 of its errors over seven degrees of freedom: clear of the
    0.95-quantile of the best of three such draws of noise, 2.63, and short of the best of
    600, 7.24 — a search that wide finds that much by chance."""
    cleared = deflated_edge.evaluate(edge_context())
    result = deflated_edge.evaluate(edge_context(trials=600))

    assert cleared.passed and cleared.evidence["bar_bps"] < 20.0
    assert not result.passed and result.skipped is None
    assert result.evidence["bar_bps"] > 20.0


def test_a_mean_s_deflation_floors_its_error_at_the_median_the_trials_recorded() -> None:
    """The best by estimate is the sample whose own error reads short where returns skew left;
    the median of the errors the trials recorded floors it, and a narrower median moves
    nothing."""
    alone = deflated_edge.evaluate(edge_context()).evidence
    floored = deflated_edge.evaluate(edge_context(trial_errors=(8.0, 9.0, 10.0))).evidence
    narrow = deflated_edge.evaluate(edge_context(trial_errors=(0.5, 1.0))).evidence

    assert (floored["trial_error_bps"], floored["standard_error_bps"]) == (
        9.0,
        alone["standard_error_bps"],
    )
    assert floored["bar_bps"] == pytest.approx(null_quantile(0.95, 9.0, 3, 7))
    assert not floored["probability"] > alone["probability"]
    assert {**narrow, "trial_error_bps": None} == alone


def test_the_marginal_edge_is_deflated_against_the_host_paired_by_period() -> None:
    """20 bp a trade against a host's 5, 15, -5 and 25 twice over: ten more a trade, and an
    error read off the period-by-period differences of the two runs' influence on their
    edges."""
    host = build_run(
        (0.0,) * 8,
        trades=tuple(
            trade(day, pnl=pnl)
            for day, pnl in zip(EDGE_DAYS, (5.0, 15.0, -5.0, 25.0) * 2, strict=True)
        ),
    )
    marginal = make_hyp(
        objective={"id": "marginal_net_edge_bps", "params": {"min_delta": 0.0, "k_se": 1.0}}
    )
    result = deflated_edge.evaluate(
        edge_context(hyp=marginal, host_research_run=host, host_run=host)
    )

    assert result.evidence["edge_bps"] == pytest.approx(10.0)
    assert result.evidence["standard_error_bps"] > 0.0


def test_deflated_edge_is_skipped_on_a_contribution() -> None:
    result = deflated_edge.evaluate(edge_context(hyp=make_hyp(**CONTRIBUTION_HYP)))

    assert result.passed and result.skipped is not None and "not a per-trade edge" in result.skipped


@pytest.mark.parametrize(
    "overrides",
    [
        {"params": {}},
        {"trial_metrics": (1.0,)},
        {"research_run": None},
        {"research_run": build_run((0.0,) * 8, trades=EDGES[:2])},
        {"research_run": build_run((0.0,) * 8, trades=tuple(trade(d, pnl=5.0) for d in EDGE_DAYS))},
        {
            "research_run": build_run(
                (0.0,) * 8, trades=tuple(trade(d, pnl=p) for d in EDGE_DAYS for p in (10.0, 30.0))
            )
        },
    ],
)
def test_deflated_edge_without_its_context_judges_nothing(overrides: Any) -> None:
    result = deflated_edge.evaluate(edge_context(**overrides))

    assert result.passed and result.skipped is not None


# --- min_event_days -----------------------------------------------------------


def test_min_event_days_counts_the_distinct_sessions_with_a_fill() -> None:
    fills = tuple(fill(START + timedelta(days=d)) for d in (0, 0, 0, 3, 3, 5))
    run = build_run((1.0,) * 8, fills=fills)

    result = min_event_days.evaluate(context(run, params={"min": 3}))

    assert result.passed and result.evidence == {"event_days": 3, "min": 3}
    assert not min_event_days.evaluate(context(run, params={"min": 4})).passed


def test_min_event_days_without_a_minimum_judges_nothing() -> None:
    result = min_event_days.evaluate(context(build_run((1.0,) * 4)))

    assert result.passed and result.skipped is not None


# --- cost_scenario --------------------------------------------------------------


def priced_run() -> Any:
    """Four days, one round trip a day on a 10,000 notional at 100, charged 1 bp a fill."""
    trades = tuple(trade(START + timedelta(days=i), pnl=20.0, cost=1.0) for i in range(4))
    fills = tuple(f for t in trades for f in t.fills)
    return build_run((19.0, 19.0, 19.0, 19.0), trades=trades, fills=fills)


def test_repriced_recharges_every_fill_under_the_scenario_and_moves_the_series() -> None:
    run = priced_run()

    under = repriced(run, {"commission_per_share": 0.01, "fixed_bps": 2.0})

    # 100 shares at a cent is 1.00, plus half of 2 bp on 10,000 is 1.00: 2.00 a fill against 1.00
    assert [f.cost for f in under.fills] == pytest.approx([2.0] * 4)
    assert under.returns == pytest.approx(tuple(r - 1.0 for r in run.returns))
    assert [t.pnl_net for t in under.trades] == pytest.approx([19.0] * 4)
    assert under.equity[-1] == pytest.approx(run.equity[-1] - 4.0)
    assert fsum(f.cost for f in under.fills) == pytest.approx(8.0)


def test_repriced_charges_the_sell_side_fees_on_sales_alone() -> None:
    """A scenario of one bp and a cent a share on sells alone: a sale of 100 at 100 pays 2.00
    and a purchase nothing, whoever filled it."""
    fills = tuple(
        Fill(
            ts_ns=at(START),
            instrument_id="DEMO",
            side=side,
            qty=100.0,
            px=100.0,
            cost=1.0,
            maker=maker,
        )
        for side, maker in (("BUY", False), ("SELL", False), ("BUY", True), ("SELL", True))
    )
    run = build_run((19.0, 19.0, 19.0, 19.0), fills=fills)

    under = repriced(run, {"sell_fee_bps": 1.0, "sell_fee_per_share": 0.01})

    assert [f.cost for f in under.fills] == pytest.approx([0.0, 2.0, 0.0, 2.0])


def test_repriced_charges_a_maker_the_stated_rate_alone_and_a_taker_the_rest() -> None:
    maker = Fill(
        ts_ns=at(START), instrument_id="DEMO", side="BUY", qty=100.0, px=100.0, cost=1.0, maker=True
    )
    taker = Fill(
        ts_ns=at(START + timedelta(days=1)),
        instrument_id="DEMO",
        side="SELL",
        qty=100.0,
        px=100.0,
        cost=1.0,
    )
    run = build_run((10.0, 10.0), fills=(maker, taker))

    under = repriced(run, {"commission_per_share": 0.005, "maker_bps": 0.0, "fixed_bps": 2.0})

    assert under.fills[0].cost == pytest.approx(0.0), "the maker pays the maker rate alone"
    assert under.fills[1].cost == pytest.approx(0.5 + 1.0), (
        "the taker pays per share and half the width"
    )


def test_repriced_charges_a_contract_on_its_multiplied_notional() -> None:
    """Two contracts of a 50-times future at 100: 10,000 of notional, so a fixed width of 2 bp
    is 1.00 a fill and a cent a contract 0.02 — not the 20 of a two-share notional."""
    contract = Fill(
        ts_ns=at(START),
        instrument_id="ESZ4.XCME",
        side="BUY",
        qty=2.0,
        px=100.0,
        cost=0.0,
        multiplier=50.0,
    )
    run = build_run((10.0,), fills=(contract,))

    under = repriced(run, {"commission_per_share": 0.01, "fixed_bps": 2.0})

    assert under.fills[0].cost == pytest.approx(1.0 + 0.02)
    assert under.fills[0].multiplier == 50.0


def test_cost_scenario_recomputes_the_objective_under_the_scenario() -> None:
    run = priced_run()
    ctx = context(
        run,
        hyp=make_hyp(**CONTRIBUTION_HYP),
        stage="cert",
        params={"commission_per_share": 0.01, "fixed_bps": 2.0, "min_metric": 0.0},
    )

    result = cost_scenario.evaluate(ctx)

    assert result.passed
    assert result.evidence["objective"] == "wf_contribution_bps"
    assert result.evidence["metric_scenario"] < result.evidence["metric_recorded"]
    assert result.evidence["cost_scenario"] == pytest.approx(8.0)
    assert result.evidence["scenario"] == {"commission_per_share": 0.01, "fixed_bps": 2.0}


def test_cost_scenario_fails_an_edge_the_schedule_eats() -> None:
    run = priced_run()
    ctx = context(
        run,
        hyp=make_hyp(**CONTRIBUTION_HYP),
        stage="cert",
        params={
            "commission_bps": 50.0,
            "min_metric": 0.0,
        },  # 50 bp a fill on 10,000 is 50 a fill against 20 a trade
    )

    assert not cost_scenario.evaluate(ctx).passed


def test_cost_scenario_without_a_model_judges_nothing() -> None:
    result = cost_scenario.evaluate(context(priced_run(), hyp=make_hyp(**CONTRIBUTION_HYP)))

    assert result.passed and result.skipped is not None


def test_cost_scenario_without_an_objective_judges_nothing() -> None:
    result = cost_scenario.evaluate(
        context(
            priced_run(),
            hyp=make_hyp(objective=None, constraints=None),
            params={"commission_per_share": 0.01},
        )
    )

    assert result.passed and result.skipped is not None


def test_cost_scenario_handed_the_card_s_own_schedule_reproduces_the_card_s_own_costs() -> None:
    """The sell-side fees are keys of a scenario like the rest, so a card priced under them is
    re-priced to the same number, sale by sale, where a scenario without them charged none."""
    schedule = {
        "commission_per_share": 0.014,
        "maker_bps": 0.0,
        "sell_fee_bps": 0.206,
        "sell_fee_per_share": 0.000195,
    }
    fills = tuple(
        Fill(
            ts_ns=at(START + timedelta(days=day)),
            instrument_id="DEMO",
            side=side,
            qty=1_000.0,
            px=20.0,
            cost=0.0,
            maker=maker,
        )
        for day in range(4)
        for side, maker in (("BUY", True), ("SELL", False))
    )
    priced = repriced(build_run((10.0,) * 4, fills=fills), schedule)
    ctx = context(
        priced,
        hyp=make_hyp(**CONTRIBUTION_HYP),
        stage="cert",
        params={**schedule, "min_metric": 0.0},
    )

    result = cost_scenario.evaluate(ctx)

    assert result.evidence["scenario"] == schedule
    assert result.evidence["cost_scenario"] == pytest.approx(result.evidence["cost_recorded"])
    assert result.evidence["cost_recorded"] == pytest.approx(
        4 * (1_000 * 0.014 + 20_000 * 0.206 / 10_000 + 1_000 * 0.000195)
    )


def test_cost_scenario_of_a_maker_s_and_a_sale_s_charges_alone_judges_nothing() -> None:
    """Those keys charge a resting fill and a sale alone; stated without a taker's charge they
    would re-price every other fill at nothing, which is no cost model."""
    result = cost_scenario.evaluate(
        context(
            priced_run(),
            hyp=make_hyp(**CONTRIBUTION_HYP),
            params={
                "maker_bps": 0.0,
                "maker_per_share": 0.004,
                "sell_fee_bps": 0.206,
                "sell_fee_per_share": 0.000195,
            },
        )
    )

    assert result.passed and result.skipped is not None


def test_repriced_charges_a_maker_its_per_share_charge_alone_and_a_taker_the_rest() -> None:
    maker = Fill(
        ts_ns=at(START), instrument_id="DEMO", side="BUY", qty=100.0, px=100.0, cost=1.0, maker=True
    )
    taker = Fill(
        ts_ns=at(START + timedelta(days=1)),
        instrument_id="DEMO",
        side="SELL",
        qty=100.0,
        px=100.0,
        cost=1.0,
    )
    run = build_run((10.0, 10.0), fills=(maker, taker))

    under = repriced(run, {"commission_per_share": 0.014, "maker_per_share": 0.004})

    assert under.fills[0].cost == pytest.approx(0.4), "the maker pays $0.004 a share alone"
    assert under.fills[1].cost == pytest.approx(1.4), "the taker pays $0.014 a share"


def test_cost_scenario_reproduces_a_card_charged_its_maker_per_share() -> None:
    """The maker's per-share charge is a key of a scenario like the rest, so a card priced under
    it is re-priced to the same number, fill by fill."""
    schedule = {
        "commission_per_share": 0.014,
        "maker_per_share": 0.004,
        "sell_fee_bps": 0.206,
        "sell_fee_per_share": 0.000195,
    }
    fills = tuple(
        Fill(
            ts_ns=at(START + timedelta(days=day)),
            instrument_id="DEMO",
            side=side,
            qty=1_000.0,
            px=20.0,
            cost=0.0,
            maker=maker,
        )
        for day in range(4)
        for side, maker in (("BUY", True), ("SELL", False))
    )
    priced = repriced(build_run((10.0,) * 4, fills=fills), schedule)
    ctx = context(
        priced,
        hyp=make_hyp(**CONTRIBUTION_HYP),
        stage="cert",
        params={**schedule, "min_metric": 0.0},
    )

    result = cost_scenario.evaluate(ctx)

    assert result.evidence["scenario"] == schedule
    assert result.evidence["cost_scenario"] == pytest.approx(result.evidence["cost_recorded"])
    assert result.evidence["cost_recorded"] == pytest.approx(
        4 * (1_000 * 0.004 + 1_000 * 0.014 + 20_000 * 0.206 / 10_000 + 1_000 * 0.000195)
    )


@pytest.mark.parametrize(("per_share", "doubled"), [(0.004, 0.8), (-0.002, -0.1)])
def test_a_stress_multiplies_a_maker_s_per_share_charge_and_divides_its_rebate(
    per_share: float, doubled: float
) -> None:
    """The charge is part of the fill's recorded cost, so `cost_stress` reads it as it reads
    every other: twice $0.004 on 100 shares is 0.80, and half a $0.002 rebate is 0.10."""
    maker = Fill(
        ts_ns=at(START), instrument_id="DEMO", side="BUY", qty=100.0, px=100.0, cost=0.0, maker=True
    )
    priced = repriced(build_run((10.0,), fills=(maker,)), {"maker_per_share": per_share})

    assert stressed(priced, 2.0).fills[0].cost == pytest.approx(doubled)


def test_repriced_charges_a_taker_its_ticks_within_the_limit_it_recorded() -> None:
    """Two ticks of a cent on 100 shares: a market order pays 2.00; a buy limited a cent over
    its fill pays the cent it has room for, 1.00; a maker nothing; and a fill recorded before
    its increment was kept nothing either."""

    def made(**fields: object) -> Fill:
        base: dict[str, object] = {
            "ts_ns": at(START),
            "instrument_id": "DEMO",
            "side": "BUY",
            "qty": 100.0,
            "px": 10.01,
            "cost": 0.0,
            "tick": 0.01,
        }
        return Fill(**{**base, **fields})  # type: ignore[arg-type]

    fills = (
        made(),
        made(limit=10.02),
        made(limit=10.01, maker=True),
        made(tick=0.0),
    )
    under = repriced(build_run((10.0,), fills=fills), {"slippage_ticks": 2.0})

    assert [fill.cost for fill in under.fills] == pytest.approx([2.0, 1.0, 0.0, 0.0])


def test_cost_scenario_reproduces_a_card_charged_its_ticks() -> None:
    """A tick is a taker's charge, so a scenario stating it alone re-prices; and the card's own
    schedule reproduces the card's own costs, the cap included."""
    schedule = {"commission_per_share": 0.004, "slippage_ticks": 1.0, "maker_per_share": 0.004}
    fills = tuple(
        Fill(
            ts_ns=at(START + timedelta(days=day)),
            instrument_id="DEMO",
            side=side,
            qty=1_000.0,
            px=20.0,
            cost=0.0,
            maker=maker,
            tick=0.01,
            limit=limit,
        )
        for day in range(4)
        for side, maker, limit in (("BUY", True, 20.0), ("SELL", False, 19.995))
    )
    priced = repriced(build_run((10.0,) * 4, fills=fills), schedule)
    ctx = context(
        priced,
        hyp=make_hyp(**CONTRIBUTION_HYP),
        stage="cert",
        params={**schedule, "min_metric": 0.0},
    )

    result = cost_scenario.evaluate(ctx)

    assert result.evidence["cost_scenario"] == pytest.approx(result.evidence["cost_recorded"])
    assert result.evidence["cost_recorded"] == pytest.approx(
        4 * (1_000 * 0.004 + 1_000 * 0.004 + 1_000 * 0.005)
    ), "the sale has half a cent of room under its limit"
    alone = cost_scenario.evaluate(
        context(priced, hyp=make_hyp(**CONTRIBUTION_HYP), params={"slippage_ticks": 1.0})
    )
    assert alone.skipped is None


# --- bootstrap ----------------------------------------------------------------


def test_a_contribution_is_banded_in_its_own_unit_from_its_return_periods() -> None:
    """Eight days earning 40 a day on 100,000 is 4 bp of capital a day, whatever the trades'
    own edge: one 10,000-notional trade a day earns 40 bp of its notional, which is what the
    band used to be — ten times the value it was recorded beside."""
    run = build_run(
        (40.0,) * 8,
        trades=tuple(trade(START + timedelta(days=day), pnl=40.0) for day in range(8)),
    )
    ctx = context(run, hyp=make_hyp(**CONTRIBUTION_HYP), params={"n": 200}, strategy_sha="d" * 64)

    result = bootstrap.evaluate(ctx)

    assert result.evidence["statistic"] == CONTRIBUTION_BAND
    assert result.evidence["objective_ci90"] == pytest.approx([4.0, 4.0])
    assert wf_contribution_bps.compute(run, 4)[0] == pytest.approx(4.0)
    assert result.passed


def test_a_contribution_s_band_holds_its_value_and_a_losing_one_fails() -> None:
    run = build_run(RETURNS)
    value = wf_contribution_bps.compute(run, 4)[0]

    result = bootstrap.evaluate(
        context(run, hyp=make_hyp(**CONTRIBUTION_HYP), params={"n": 2_000}, strategy_sha="d" * 64)
    )
    losing = bootstrap.evaluate(
        context(
            build_run(tuple(-abs(r) for r in RETURNS)),
            hyp=make_hyp(**CONTRIBUTION_HYP),
            params={"n": 2_000},
            strategy_sha="d" * 64,
        )
    )

    low, high = result.evidence["objective_ci90"]
    assert low < value < high
    assert result.passed
    assert losing.evidence["objective_ci90"][1] < 0 and not losing.passed


def test_a_contribution_s_drawdown_is_drawn_from_its_periods_not_its_trades() -> None:
    """Three good days and one that loses a fifth of the capital, with no closed trade at all:
    the path the objective's periods trace is the one whose depth is judged."""
    run = build_run((60.0, -200.0, 60.0, 60.0), capital=1_000.0)

    result = bootstrap.evaluate(
        context(run, hyp=make_hyp(**CONTRIBUTION_HYP), params={"n": 200}, strategy_sha="d" * 64)
    )

    assert result.skipped is None
    assert result.evidence["mdd_p95"] >= 20.0 > result.evidence["limit_pct"]
    assert not result.passed


def test_a_contribution_with_one_period_has_nothing_to_resample_however_many_trades() -> None:
    run = build_run((40.0,), trades=tuple(trade(START, pnl=10.0) for _ in range(5)))

    result = bootstrap.evaluate(
        context(run, hyp=make_hyp(**CONTRIBUTION_HYP), params={"n": 200}, strategy_sha="d" * 64)
    )

    assert result.passed
    assert result.skipped == "fewer than two return periods, so there is nothing to resample"
