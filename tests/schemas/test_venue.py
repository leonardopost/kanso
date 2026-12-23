"""The venue model, its inheritance chain and the execution-client declarations."""

from __future__ import annotations

import json
from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.errors import Exit, ValidationError
from kanso.schemas import (
    Costs,
    CostsOverride,
    VenueDeclaration,
    VenueModel,
    VenueOverride,
    resolve_venue_model,
    single_currency,
)
from kanso.schemas.venue import DatedSpread, first_new_york_day
from tests.schemas.strategies import CURRENCIES


def test_the_shipped_defaults() -> None:
    model = resolve_venue_model("XNAS", max_leverage=1.0)
    assert model.account == "margin"
    assert model.default_leverage == 1.0
    assert model.currency == "USD"
    assert model.costs == Costs(commission_bps=0, slippage_bps=1.0, spread="quotes")
    assert model.origins.account == "default"
    assert model.origins.currency == "default"
    assert model.origins.costs == "default"


def test_without_quotes_a_fixed_spread_needs_a_width() -> None:
    with pytest.raises(ValidationError) as caught:
        resolve_venue_model("XNAS", quotes_available=False)
    assert "costs.fixed_bps" in caught.value.message
    assert caught.value.code is Exit.VALIDATION
    model = resolve_venue_model(
        "XNAS",
        quotes_available=False,
        hypothesis_costs=CostsOverride(fixed_bps=2),
    )
    assert model.costs.spread == "fixed_bps"
    assert model.costs.fixed_bps == 2


def test_the_broker_declares_and_the_operator_overrides() -> None:
    model = resolve_venue_model(
        "XNAS",
        broker="house",
        declaration=VenueDeclaration(
            account="cash", currency="EUR", costs=CostsOverride(commission_bps=3)
        ),
        override=VenueOverride(currency="GBP"),
    )
    assert model.broker == "house"
    assert model.account == "cash"
    assert model.origins.account == "broker"
    assert model.currency == "GBP"
    assert model.origins.currency == "venue_override"
    assert model.costs.commission_bps == 3
    assert model.origins.costs == "broker"
    assert model.default_leverage is None


def test_a_hypothesis_overrides_only_the_costs() -> None:
    model = resolve_venue_model(
        "XNAS",
        declaration=VenueDeclaration(currency="EUR", costs=CostsOverride(slippage_bps=0.5)),
        hypothesis_costs=CostsOverride(slippage_bps=9.0),
        max_leverage=2.0,
    )
    assert model.costs.slippage_bps == 9.0
    assert model.origins.costs == "hypothesis"
    assert model.currency == "EUR"


def test_the_limit_fill_rule_is_inherited_and_overridden_like_any_cost() -> None:
    assert resolve_venue_model("XNAS").costs.limit_fill == "touch"
    declared = VenueDeclaration(costs=CostsOverride(limit_fill="through"))

    inherited = resolve_venue_model("XNAS", declaration=declared)
    restated = resolve_venue_model(
        "XNAS",
        declaration=declared,
        override=VenueOverride(costs=CostsOverride(slippage_bps=2.0)),
        hypothesis_costs=CostsOverride(limit_fill="touch"),
    )

    assert (inherited.costs.limit_fill, inherited.origins.costs) == ("through", "broker")
    assert (restated.costs.limit_fill, restated.origins.costs) == ("touch", "hypothesis")
    assert restated.costs.slippage_bps == 2.0
    with pytest.raises(ValidationError, match="limit_fill"):
        CostsOverride.model_validate({"limit_fill": "sometimes"})


def test_the_rule_a_hypothesis_defaults_to_is_a_default_any_layer_overrides() -> None:
    """A tick hypothesis over quotes and prints hands the print rule in as the default: it
    leaves the costs' origin where the layers leave it, and a rule any layer states wins."""
    defaulted = resolve_venue_model("XNAS", default_limit_fill="print_through")
    declared = resolve_venue_model(
        "XNAS",
        declaration=VenueDeclaration(costs=CostsOverride(limit_fill="touch")),
        default_limit_fill="print_through",
    )

    assert (defaulted.costs.limit_fill, defaulted.origins.costs) == ("print_through", "default")
    assert (declared.costs.limit_fill, declared.origins.costs) == ("touch", "broker")


def test_a_latency_is_zero_by_default_and_inherited_like_any_cost() -> None:
    """Zero when nobody states it; the broker, the venue entry and the hypothesis override it
    in that order; a negative or infinite one is refused."""
    assert resolve_venue_model("XNAS").costs.latency_ms == 0.0
    stated = resolve_venue_model(
        "XNAS",
        declaration=VenueDeclaration(costs=CostsOverride(latency_ms=45)),
        hypothesis_costs=CostsOverride(latency_ms=20),
    )
    assert stated.costs.latency_ms == 20.0
    assert stated.origins.costs == "hypothesis"
    for bad in (-1, float("inf")):
        with pytest.raises(ValidationError):
            CostsOverride(latency_ms=bad)


def test_an_order_rate_is_unstated_by_default_and_inherited_like_any_cost() -> None:
    """Unstated, no rate holds a sleeve; the broker states its published figure, the venue
    entry the plan's, and the hypothesis its own share, in that order."""
    assert resolve_venue_model("XNAS").costs.orders_per_minute is None
    declared = VenueDeclaration(costs=CostsOverride(orders_per_minute=200))
    plan = VenueOverride(costs=CostsOverride(orders_per_minute=1_000))

    broker = resolve_venue_model("XNAS", declaration=declared)
    workspace = resolve_venue_model("XNAS", declaration=declared, override=plan)
    share = resolve_venue_model(
        "XNAS",
        declaration=declared,
        override=plan,
        hypothesis_costs=CostsOverride(orders_per_minute=166),
    )

    assert (broker.costs.orders_per_minute, broker.origins.costs) == (200, "broker")
    assert (workspace.costs.orders_per_minute, workspace.origins.costs) == (1_000, "venue_override")
    assert (share.costs.orders_per_minute, share.origins.costs) == (166, "hypothesis")
    assert VenueModel.model_validate(share.model_dump()) == share


def test_what_a_cancel_costs_is_unstated_by_default_and_inherited_key_by_key() -> None:
    """A broker states the requests its client sends for a cancel beside its rate; a plan's
    rate stated in the venue entry replaces the rate and keeps the cancel's cost."""
    assert resolve_venue_model("XNAS").costs.requests_per_cancel is None
    declared = VenueDeclaration(costs=CostsOverride(orders_per_minute=190, requests_per_cancel=2))
    plan = VenueOverride(costs=CostsOverride(orders_per_minute=1_000))

    workspace = resolve_venue_model("XNAS", declaration=declared, override=plan)

    assert (workspace.costs.orders_per_minute, workspace.costs.requests_per_cancel) == (1_000, 2)
    assert VenueModel.model_validate(workspace.model_dump()) == workspace


def test_a_rate_below_what_a_cancel_spends_is_refused_where_the_model_is_resolved() -> None:
    """A bucket of one token never holds the two an Alpaca cancel spends, so the sleeve's first
    cancel would wait for ever and drop every entry and modify behind it. A workspace stating a
    share of one a minute under that declaration is refused as the model is resolved, naming
    the venue, both keys and both figures, with the figure that admits a cancel in the remedy;
    a share as large as a cancel's cost resolves; and a `Costs`, or a recorded model, stating
    the pair is refused as well."""
    declared = VenueDeclaration(costs=CostsOverride(orders_per_minute=190, requests_per_cancel=2))
    share = VenueOverride(costs=CostsOverride(orders_per_minute=1))

    with pytest.raises(ValidationError) as caught:
        resolve_venue_model("XNAS", declaration=declared, override=share)

    assert caught.value.code is Exit.VALIDATION
    assert caught.value.message.startswith(
        "costs.orders_per_minute: 1 on XNAS is below costs.requests_per_cancel: 2; a bucket of "
        "1 token(s) never holds the 2 one cancel spends"
    )
    assert caught.value.remedy == (
        "state costs.orders_per_minute of at least 2 — the share of the account's rate this "
        "sleeve may spend — in the hypothesis costs or under venues.XNAS.costs in portfolio.yaml"
    )
    fits = resolve_venue_model(
        "XNAS", declaration=declared, hypothesis_costs=CostsOverride(orders_per_minute=2)
    )
    assert (fits.costs.orders_per_minute, fits.costs.requests_per_cancel) == (2, 2)
    with pytest.raises(ValidationError, match="is below costs.requests_per_cancel: 2"):
        Costs(
            commission_bps=0,
            slippage_bps=0,
            spread="quotes",
            orders_per_minute=1,
            requests_per_cancel=2,
        )
    with pytest.raises(ValidationError, match="is below costs.requests_per_cancel: 3"):
        VenueModel.model_validate(
            {**fits.model_dump(), "costs": {**fits.model_dump()["costs"], "requests_per_cancel": 3}}
        )


@pytest.mark.parametrize("key", ["orders_per_minute", "requests_per_cancel"])
@pytest.mark.parametrize("value", [0, -5, 166.5])
def test_an_order_rate_that_admits_nothing_or_is_not_a_whole_count_is_refused(
    key: str, value: float
) -> None:
    with pytest.raises(ValidationError, match=key):
        CostsOverride.model_validate({key: value})


def test_a_model_stating_no_rate_dumps_exactly_as_one_did_before_the_key_existed() -> None:
    """Every card, certificate and version records its venue model, and a run digests it into
    what a number was measured under: with no rate stated the key is not written at all, so
    neither moves, and a model recorded without it reads back as stating none."""
    unstated = resolve_venue_model("XNAS", max_leverage=1.0)
    stated = resolve_venue_model(
        "XNAS",
        max_leverage=1.0,
        hypothesis_costs=CostsOverride(orders_per_minute=200, requests_per_cancel=2),
    )

    for key in ("orders_per_minute", "requests_per_cancel"):
        assert key not in unstated.model_dump()["costs"]
        assert key not in unstated.model_dump(mode="json")["costs"]
        assert f'"{key}"' not in unstated.model_dump_json()
    assert stated.model_dump()["costs"]["orders_per_minute"] == 200
    assert stated.model_dump()["costs"]["requests_per_cancel"] == 2
    assert VenueModel.model_validate(unstated.model_dump()) == unstated
    assert list(unstated.model_dump()["costs"]) == [
        "commission_bps",
        "commission_per_share",
        "slippage_bps",
        "slippage_ticks",
        "spread",
        "fixed_bps",
        "maker_bps",
        "maker_per_share",
        "sell_fee_bps",
        "sell_fee_per_share",
        "limit_fill",
        "latency_ms",
    ]


def test_a_venue_model_recorded_before_the_latency_key_reads_as_no_delay() -> None:
    document = resolve_venue_model("XNAS").model_dump()
    del document["costs"]["latency_ms"]

    assert VenueModel.model_validate(document).costs.latency_ms == 0.0


def test_a_maker_rate_is_unstated_by_default_and_may_be_a_rebate() -> None:
    """`None` charges a resting fill like any other; zero is a maker paying nothing."""
    assert resolve_venue_model("XNAS").costs.maker_bps is None

    rebate = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(maker_bps=-0.25)),
        hypothesis_costs=CostsOverride(commission_bps=0.35),
    )
    free = resolve_venue_model("XNAS", hypothesis_costs=CostsOverride(maker_bps=0.0))

    assert (rebate.costs.maker_bps, rebate.costs.commission_bps) == (-0.25, 0.35)
    assert rebate.origins.costs == "hypothesis"
    assert free.costs.maker_bps == 0.0


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_a_maker_rate_that_is_not_a_number_is_refused(value: float) -> None:
    with pytest.raises(ValidationError, match="maker_bps"):
        CostsOverride(maker_bps=value)


def test_a_venue_model_recorded_before_the_limit_fill_rule_reads_as_touch() -> None:
    """Every card, certificate and version pinned before the key fills a touched limit, and
    charges a resting fill like any other."""
    recorded = resolve_venue_model("XNAS").model_dump()
    del recorded["costs"]["limit_fill"]
    del recorded["costs"]["maker_bps"]

    read = VenueModel.model_validate(recorded)

    assert (read.costs.limit_fill, read.costs.maker_bps) == ("touch", None)


def test_a_cash_account_cannot_borrow() -> None:
    with pytest.raises(ValidationError, match="default_leverage"):
        VenueModel(
            venue="XNAS",
            account="cash",
            default_leverage=2.0,
            currency="USD",
            costs=Costs(commission_bps=0, slippage_bps=1, spread="quotes"),
            origins={"account": "default", "currency": "default", "costs": "default"},
        )


def test_a_single_currency_universe_resolves() -> None:
    models = {
        venue: resolve_venue_model(venue, override=VenueOverride(currency="USD"))
        for venue in ("XNAS", "XNYS")
    }
    assert single_currency(models) == "USD"


def test_a_mixed_currency_universe_is_refused() -> None:
    models = {
        "XNAS": resolve_venue_model("XNAS", override=VenueOverride(currency="USD")),
        "XLON": resolve_venue_model("XLON", override=VenueOverride(currency="GBP")),
    }
    with pytest.raises(ValidationError) as caught:
        single_currency(models)
    assert caught.value.code is Exit.VALIDATION
    assert "more than one account currency" in caught.value.message
    assert "USD (XNAS)" in caught.value.message
    assert "GBP (XLON)" in caught.value.message


def test_an_empty_universe_has_no_currency() -> None:
    with pytest.raises(ValidationError, match="no venue resolved"):
        single_currency({})


def test_costs_refuse_a_fixed_spread_without_a_width() -> None:
    with pytest.raises(ValidationError, match="fixed_bps"):
        Costs(commission_bps=0, slippage_bps=1, spread="fixed_bps")


def test_a_per_share_commission_is_zero_unless_stated_and_layers_like_the_rest() -> None:
    assert resolve_venue_model("XNAS").costs.commission_per_share == 0.0
    stated = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(commission_per_share=0.004)),
        hypothesis_costs=CostsOverride(commission_per_share=0.0055, commission_bps=0.0),
    )
    assert stated.costs.commission_per_share == 0.0055
    assert stated.costs.commission_bps == 0.0
    assert stated.origins.costs == "hypothesis"
    with pytest.raises(ValidationError):
        CostsOverride(commission_per_share=-0.01)


def test_the_sell_side_fees_are_zero_unless_stated_and_layer_like_the_rest() -> None:
    plain = resolve_venue_model("XNAS").costs
    assert (plain.sell_fee_bps, plain.sell_fee_per_share) == (0.0, 0.0)
    stated = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(sell_fee_bps=0.1)),
        hypothesis_costs=CostsOverride(sell_fee_bps=0.206, sell_fee_per_share=0.000166),
    )
    assert stated.costs.sell_fee_bps == 0.206
    assert stated.costs.sell_fee_per_share == 0.000166
    with pytest.raises(ValidationError):
        CostsOverride(sell_fee_bps=-0.1)


def test_a_currency_code_is_any_code_the_engine_could_register() -> None:
    """A crypto code is longer than three letters; a lowercase or a nine-character one is
    nothing the engine registers under any name."""
    assert VenueDeclaration(currency="USDT").currency == "USDT"
    for bad in ("usdt", "ABCDEFGHI", "1USD", ""):
        with pytest.raises(ValidationError, match="currency"):
            VenueDeclaration(currency=bad)


@given(CURRENCIES)
def test_every_code_the_grammar_admits_resolves_and_round_trips(code: str) -> None:
    model = resolve_venue_model("XNAS", config=VenueDeclaration(currency=code))

    assert model.currency == code
    assert VenueModel.model_validate(model.model_dump()) == model


def test_the_configuration_sits_between_the_defaults_and_the_broker() -> None:
    """`[research]` states an account and a currency for every venue; a broker's declaration
    still wins over it, and the operator's `venues.<MIC>` entry wins over the broker."""
    configured = resolve_venue_model("SIM", config=VenueDeclaration(currency="USDT"))
    assert (configured.currency, configured.origins.currency) == ("USDT", "config")
    assert configured.origins.account == "default"

    declared = resolve_venue_model(
        "SIM",
        config=VenueDeclaration(currency="USDT", account="cash"),
        declaration=VenueDeclaration(currency="USD"),
    )
    assert (declared.currency, declared.origins.currency) == ("USD", "broker")
    assert (declared.account, declared.origins.account) == ("cash", "config")
    assert declared.default_leverage is None

    overridden = resolve_venue_model(
        "SIM",
        config=VenueDeclaration(currency="USDT"),
        declaration=VenueDeclaration(currency="USD"),
        override=VenueOverride(currency="USDT"),
    )
    assert (overridden.currency, overridden.origins.currency) == ("USDT", "venue_override")


def test_the_configuration_layer_carries_no_cost() -> None:
    """A cost stated on the configuration layer is not a layer: costs come from the broker,
    the venue entry and the hypothesis, and from nowhere else."""
    model = resolve_venue_model(
        "SIM", config=VenueDeclaration(costs=CostsOverride(commission_bps=9.0))
    )

    assert model.costs.commission_bps == 0.0
    assert model.origins.costs == "default"


def test_a_maker_per_share_charge_is_unstated_by_default_and_layers_like_the_rest() -> None:
    """`None` charges a resting fill like any other; zero is a maker schedule charging nothing;
    the hypothesis's layer wins over the operator's, and a rebate is negative."""
    assert resolve_venue_model("XNAS").costs.maker_per_share is None

    stated = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(maker_per_share=0.003)),
        hypothesis_costs=CostsOverride(maker_per_share=0.004, commission_per_share=0.014),
    )
    kept = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(maker_per_share=-0.002)),
        hypothesis_costs=CostsOverride(commission_bps=0.0),
    )

    assert (stated.costs.maker_per_share, stated.costs.maker_bps) == (0.004, None)
    assert stated.origins.costs == "hypothesis"
    assert kept.costs.maker_per_share == -0.002


def test_a_maker_per_share_over_a_layer_s_maker_rate_charges_both_until_zeroed() -> None:
    """The two maker keys are inherited one by one like the rest: a hypothesis stating only
    `maker_per_share` over a venue entry stating `maker_bps` keeps that rate, and a maker's
    fill pays both; stating `maker_bps: 0.0` beside it charges the share alone."""
    from kanso.nautilus.costs import fill_cost

    venue = VenueOverride(costs=CostsOverride(maker_bps=0.5))
    both = resolve_venue_model(
        "XNAS", override=venue, hypothesis_costs=CostsOverride(maker_per_share=0.004)
    ).costs
    alone = resolve_venue_model(
        "XNAS",
        override=venue,
        hypothesis_costs=CostsOverride(maker_per_share=0.004, maker_bps=0.0),
    ).costs

    def charged(costs: Costs) -> float:
        return fill_cost(
            10_000.0,
            100.0,
            costs.commission_bps,
            costs.slippage_bps,
            0.0,
            costs.maker_bps,
            costs.commission_per_share,
            maker=True,
            maker_per_share=costs.maker_per_share,
        )

    assert (both.maker_bps, both.maker_per_share) == (0.5, 0.004)
    assert (alone.maker_bps, alone.maker_per_share) == (0.0, 0.004)
    assert charged(both) == pytest.approx(10_000.0 * 0.5 / 10_000 + 100.0 * 0.004)
    assert charged(alone) == pytest.approx(100.0 * 0.004)


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan")])
def test_a_maker_per_share_charge_that_is_not_a_number_is_refused(value: float) -> None:
    with pytest.raises(ValidationError, match="maker_per_share"):
        CostsOverride(maker_per_share=value)


def test_a_venue_model_recorded_before_the_maker_per_share_key_reads_as_unstated() -> None:
    """Every card, certificate and version pinned before the key charges a resting fill as it
    was charged then."""
    recorded = resolve_venue_model("XNAS").model_dump()
    del recorded["costs"]["maker_per_share"]

    assert VenueModel.model_validate(recorded).costs.maker_per_share is None


def test_a_tick_charge_is_zero_unless_stated_and_layers_like_the_rest() -> None:
    assert resolve_venue_model("XNAS").costs.slippage_ticks == 0.0

    stated = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(slippage_ticks=2.0)),
        hypothesis_costs=CostsOverride(slippage_ticks=1.0),
    )
    kept = resolve_venue_model(
        "XNAS",
        override=VenueOverride(costs=CostsOverride(slippage_ticks=2.0)),
        hypothesis_costs=CostsOverride(commission_bps=0.0),
    )

    assert (stated.costs.slippage_ticks, stated.origins.costs) == (1.0, "hypothesis")
    assert kept.costs.slippage_ticks == 2.0


@pytest.mark.parametrize("value", [-1.0, float("inf"), float("nan")])
def test_a_tick_charge_that_is_negative_or_not_a_number_is_refused(value: float) -> None:
    with pytest.raises(ValidationError, match="slippage_ticks"):
        CostsOverride(slippage_ticks=value)


def test_a_venue_model_recorded_before_the_tick_charge_reads_as_none_charged() -> None:
    recorded = resolve_venue_model("XNAS").model_dump()
    del recorded["costs"]["slippage_ticks"]

    assert VenueModel.model_validate(recorded).costs.slippage_ticks == 0.0


@pytest.mark.parametrize("rule", ["touch", "through", "print_through", "print_through_whole"])
def test_each_limit_fill_rule_is_stated_and_layered_like_the_rest(rule: str) -> None:
    model = resolve_venue_model("XNAS", hypothesis_costs=CostsOverride(limit_fill=rule))  # type: ignore[arg-type]

    assert model.costs.limit_fill == rule
    assert VenueModel.model_validate(model.model_dump()).costs.limit_fill == rule


def test_a_limit_fill_rule_kanso_does_not_know_is_refused() -> None:
    with pytest.raises(ValidationError, match="limit_fill"):
        CostsOverride(limit_fill="print")  # type: ignore[arg-type]


_ROW = {"pre": 10.0, "open": 4.0, "rth": 1.0, "post": 20.0, "n_sessions": 5, "n_open": 25}


def _dated(*rows: tuple[str, str]) -> list[dict[str, object]]:
    return [{"instrument": name, "from": day, **_ROW} for name, day in rows]


@given(
    st.lists(
        st.tuples(
            st.sampled_from(["A.XNAS", "B.XNAS"]),
            st.dates(min_value=date(2000, 1, 1), max_value=date(2030, 12, 31)),
            st.lists(
                st.floats(min_value=0.0, max_value=5_000.0, allow_nan=False),
                min_size=4,
                max_size=4,
            ),
            st.none() | st.floats(min_value=0.0, max_value=5_000.0, allow_nan=False),
        ),
        min_size=1,
        max_size=8,
        unique_by=lambda row: (row[0], row[1]),
    )
)
def test_a_dated_table_round_trips_in_order_and_refuses_one_out_of_it(
    drawn: list[tuple[str, date, list[float], float | None]],
) -> None:
    """Rows in force one after another per instrument round trip through a resolved model as
    text, one that states no `overnight` width without the key; the same rows out of order are
    refused wherever they are stated, with a remedy."""
    rows = [
        {
            "instrument": name,
            "from": day,
            "pre": pre,
            "open": open_,
            "rth": rth,
            "post": post,
            "n_sessions": 5,
            "n_open": 25,
            **({} if night is None else {"overnight": night, "n_overnight": 7}),
        }
        for name, day, (pre, open_, rth, post), night in sorted(drawn, key=lambda row: row[1])
    ]
    model = resolve_venue_model(
        "XNAS", hypothesis_costs=CostsOverride.model_validate({"spread": "dated", "dated": rows})
    )
    dumped = model.model_dump()
    assert all(list(row)[:3] == ["instrument", "from", "pre"] for row in dumped["costs"]["dated"])
    assert [row["from"] for row in dumped["costs"]["dated"]] == [
        row["from"].isoformat()
        for row in rows  # type: ignore[attr-defined]
    ]
    assert [set(row) for row in dumped["costs"]["dated"]] == [set(row) for row in rows]
    assert VenueModel.model_validate(dumped) == model
    assert VenueModel.model_validate(json.loads(json.dumps(dumped))) == model
    names = [row["instrument"] for row in rows]
    if len(set(names)) < len(names):  # some instrument has two rows: backwards, they are refused
        with pytest.raises(ValidationError) as refused:
            CostsOverride.model_validate({"spread": "dated", "dated": rows[::-1]})
        assert "strictly increasing in `from`" in refused.value.message
        assert refused.value.remedy == "order each instrument's rows by `from`, one row per date"


def test_two_rows_of_one_instrument_from_one_day_are_refused() -> None:
    rows = _dated(("A.XNAS", "2020-01-01"), ("B.XNAS", "2020-01-01"), ("A.XNAS", "2020-01-01"))
    with pytest.raises(ValidationError, match="A.XNAS's row from 2020-01-01 follows its row"):
        CostsOverride.model_validate({"spread": "dated", "dated": rows})
    assert CostsOverride.model_validate({"spread": "dated", "dated": rows[:2]}).dated


def test_a_dated_spread_needs_its_rows_and_rows_need_a_dated_spread() -> None:
    """Where the spread a fill pays is read — the model a hypothesis resolves to — and not by a
    cost layer alone, which a venue entry is too: one there is refused naming its venue."""
    with pytest.raises(ValidationError) as caught:
        Costs(commission_bps=0, slippage_bps=0, spread="dated")
    assert "costs.dated: required when spread is dated" in caught.value.message
    assert "{instrument, from, pre, open, rth, post, n_sessions, n_open}" in (
        caught.value.remedy or ""
    )
    with pytest.raises(ValidationError) as caught:
        Costs.model_validate(
            {
                "commission_bps": 0,
                "slippage_bps": 0,
                "spread": "fixed_bps",
                "fixed_bps": 1,
                "dated": _dated(("A", "2020-01-01")),
            }
        )
    assert "costs.spread is fixed_bps" in caught.value.message
    assert caught.value.remedy == "state costs.spread: dated beside the rows, or drop costs.dated"
    assert CostsOverride.model_validate({"spread": "dated"}).dated is None
    assert CostsOverride.model_validate({"dated": _dated(("A", "2020-01-01"))}).spread is None


@pytest.mark.parametrize("key", ["pre", "open", "rth", "post"])
@pytest.mark.parametrize("value", [-1.0, float("inf"), float("nan")])
def test_a_width_that_is_negative_or_not_a_number_is_refused_with_a_remedy(
    key: str, value: float
) -> None:
    row = {**_dated(("A.XNAS", "2020-01-01"))[0], key: value}
    with pytest.raises(ValidationError) as refused:
        CostsOverride.model_validate({"spread": "dated", "dated": [row]})
    assert f"dated.0: {key}: {value} in A.XNAS's row from 2020-01-01" in refused.value.message
    assert refused.value.remedy == (
        f"state {key} of A.XNAS's row from 2020-01-01 as the full width measured, in bp of the mid"
    )


def test_a_row_that_states_no_overnight_width_dumps_byte_for_byte_as_it_did() -> None:
    """The keys came after rows were recorded, digested into cards and certificates: a row that
    states neither writes the text it wrote before them."""
    (row,) = _dated(("A.XNAS", "2020-01-01"))
    assert json.dumps(DatedSpread.model_validate(row).model_dump()) == (
        '{"instrument": "A.XNAS", "from": "2020-01-01", "pre": 10.0, "open": 4.0, "rth": 1.0, '
        '"post": 20.0, "n_sessions": 5, "n_open": 25}'
    )


@pytest.mark.parametrize(
    ("stated", "said", "remedy"),
    [
        ({"overnight": 9.0}, "overnight: stated without n_overnight", "state n_overnight beside"),
        ({"n_overnight": 9}, "n_overnight: stated without overnight", "state overnight beside"),
        ({"overnight": -1.0, "n_overnight": 9}, "overnight: -1.0 in", "state overnight of"),
        ({"overnight": float("nan"), "n_overnight": 9}, "overnight: nan in", "state overnight of"),
        ({"overnight": 9.0, "n_overnight": 0}, "n_overnight: 0 in", "state n_overnight of"),
    ],
)
def test_an_overnight_width_is_stated_with_its_nights_and_held_to_the_same_rules(
    stated: dict[str, object], said: str, remedy: str
) -> None:
    row = {**_dated(("A.XNAS", "2020-01-01"))[0], **stated}
    with pytest.raises(ValidationError) as refused:
        CostsOverride.model_validate({"spread": "dated", "dated": [row]})
    assert f"dated.0: {said}" in refused.value.message
    assert "A.XNAS's row from 2020-01-01" in refused.value.message
    assert remedy in (refused.value.remedy or "")


@pytest.mark.parametrize("key", ["n_sessions", "n_open"])
def test_a_row_rests_on_at_least_one_measurement(key: str) -> None:
    row = {**_dated(("A.XNAS", "2020-01-01"))[0], key: 0}
    with pytest.raises(ValidationError) as refused:
        CostsOverride.model_validate({"spread": "dated", "dated": [row]})
    assert f"{key}: 0 in A.XNAS's row from 2020-01-01" in refused.value.message
    assert f"state {key} of A.XNAS's row from 2020-01-01" in (refused.value.remedy or "")


@pytest.mark.parametrize("layer", ["declaration", "override"])
@pytest.mark.parametrize(
    "stated",
    [
        {"spread": "dated", "dated": _dated(("A.XNAS", "2020-01-01"))},
        {"spread": "dated"},
        {"dated": _dated(("A.XNAS", "2020-01-01"))},
    ],
)
def test_a_dated_spread_from_a_broker_or_a_venue_entry_is_refused_naming_the_venue(
    layer: str, stated: dict[str, object]
) -> None:
    """A table a venue layer stated would reach every hypothesis on the venue; it is stated
    in a hypothesis's own costs and nowhere else."""
    costs = CostsOverride.model_validate(stated)
    layers = (
        {"declaration": VenueDeclaration(costs=costs)}
        if layer == "declaration"
        else {"override": VenueOverride(costs=costs)}
    )
    with pytest.raises(ValidationError) as refused:
        resolve_venue_model("ARCX", **layers)  # type: ignore[arg-type]
    where = "the broker's declaration" if layer == "declaration" else "venues.ARCX.costs"
    assert f"costs.spread: dated on ARCX is stated in {where}" in refused.value.message
    remedy = refused.value.remedy or ""
    if layer == "declaration":  # its adapter's code: no portfolio.yaml entry takes a key out
        assert "from the costs the broker's adapter declares for ARCX" in remedy
        assert "portfolio.yaml" not in remedy
    else:
        assert "from venues.ARCX.costs in portfolio.yaml" in remedy


def test_a_venue_entry_stating_a_dated_spread_parses_and_is_refused_where_a_model_resolves() -> (
    None
):
    """A venue entry stating `spread: dated` alone is not told to add rows there: it is read as
    any other entry, and refused naming the venue where a model is resolved over it."""
    entry = VenueOverride.model_validate({"costs": {"spread": "dated"}})
    with pytest.raises(ValidationError) as refused:
        resolve_venue_model("ARCX", override=entry)
    assert "costs.spread: dated on ARCX is stated in venues.ARCX.costs" in refused.value.message


def test_the_first_new_york_day_of_a_utc_day_is_the_one_before_in_either_season() -> None:
    """00:00 UTC is 19:00 or 20:00 the evening before in New York, under either clock."""
    from kanso.criteria.run import midnight_ns
    from kanso.nautilus.clock import segment_of

    for day in (date(2024, 1, 3), date(2024, 7, 3), date(2024, 3, 11), date(2024, 11, 4)):
        assert first_new_york_day(day) == segment_of(midnight_ns(day))[1]
        assert first_new_york_day(day) == date.fromordinal(day.toordinal() - 1)


def test_a_model_stating_no_dated_table_dumps_without_the_key() -> None:
    model = resolve_venue_model("XNAS", hypothesis_costs=CostsOverride(fixed_bps=2))
    assert "dated" not in model.model_dump()["costs"]
    assert "dated" not in model.model_dump(mode="json")["costs"]
