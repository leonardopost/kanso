"""What the Alpaca package declares, and how the registry reaches it.

The package is a venue declaration and nothing else: kanso places no order, so it holds no
execution client, no live feed and no credential. The values are the ones every card was
measured against, so a change to any of them moves every card's `measured_under`; the venue
model a card is costed under is pinned byte for byte in `tests/hyp/test_validate.py`.
"""

from __future__ import annotations

import sys
import types

import pytest

from kanso.nautilus import adapters
from kanso.nautilus.adapters.alpaca import BROKER, ID
from kanso.nautilus.adapters.alpaca import venue as venues
from kanso.schemas import VenueOverride, resolve_venue_model


def test_the_registry_finds_the_broker_by_reading_the_directory() -> None:
    assert adapters.packaged()[ID] is BROKER
    assert BROKER.engine_facts == ()


def test_a_module_beside_the_adapters_that_declares_nothing_is_passed_over(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A shared helper living next to the adapters is not a broker and not an error."""
    bare = types.ModuleType(f"{adapters.PACKAGE}.helper")
    monkeypatch.setitem(sys.modules, f"{adapters.PACKAGE}.helper", bare)
    monkeypatch.setattr(
        adapters.pkgutil,
        "iter_modules",
        lambda path: [types.SimpleNamespace(name="helper"), types.SimpleNamespace(name="alpaca")],
    )

    assert sorted(adapters.packaged()) == [ID]


def test_the_package_holds_the_venue_declaration_and_nothing_else() -> None:
    """No execution client, live feed, provider, overlay or `[adapters.alpaca]` model."""
    package = sys.modules["kanso.nautilus.adapters.alpaca"]
    found = sorted(
        info.name
        for info in adapters.pkgutil.iter_modules(package.__path__)  # type: ignore[attr-defined]
    )
    assert found == ["venue"]


def test_the_venue_declaration_is_reached_through_the_registry() -> None:
    declared = adapters.venue_declaration(ID, "XNAS")

    assert declared is not None
    assert (declared.account, declared.currency) == ("margin", "USD")


def test_an_unknown_broker_declares_nothing_rather_than_failing() -> None:
    """A workspace naming a broker it has no adapter for still resolves its venues."""
    assert adapters.venue_declaration("nobody", "XNAS") is None
    assert adapters.venue_declaration(None, "XNAS") is None


def test_the_broker_declares_a_margin_account_in_dollars_charging_no_commission() -> None:
    declared = BROKER.venue_declaration("XNAS")

    assert declared is not None
    assert (declared.account, declared.currency) == ("margin", "USD")
    assert declared.costs is not None
    assert declared.costs.commission_bps == 0.0


def test_the_broker_declares_its_rate_and_a_plan_s_is_the_workspace_s() -> None:
    """190 requests a minute, under the standard plan's published 200, and two for a cancel:
    every venue the broker serves resolves to both. A plan that grants more is stated in
    `venues.<MIC>` and wins over the rate, the cancel's two kept."""
    declared = BROKER.venue_declaration("XNAS")
    assert declared is not None and declared.costs is not None
    assert declared.costs.orders_per_minute == venues.ORDERS_PER_MINUTE == 190
    assert declared.costs.requests_per_cancel == venues.REQUESTS_PER_CANCEL == 2

    model = resolve_venue_model("XNAS", broker="alpaca", declaration=declared)
    elite = resolve_venue_model(
        "XNAS",
        broker="alpaca",
        declaration=declared,
        override=VenueOverride.model_validate({"costs": {"orders_per_minute": 1_000}}),
    )
    assert (model.costs.orders_per_minute, elite.costs.orders_per_minute) == (190, 1_000)
    assert model.costs.requests_per_cancel == elite.costs.requests_per_cancel == 2


def test_slippage_and_the_spread_are_left_to_the_shipped_defaults() -> None:
    """The broker publishes neither, so it declares neither and nothing invents one."""
    declared = venues.US_EQUITY

    assert declared.costs is not None
    assert declared.costs.slippage_bps is None
    assert declared.costs.spread is None


def test_every_listing_venue_the_broker_names_is_one_it_declares() -> None:
    assert sorted(venues.VENUES) == sorted(set(venues.EXCHANGES.values()))
    assert venues.EXCHANGES["NASDAQ"] == "XNAS"


def test_a_venue_this_broker_does_not_trade_gets_no_declaration() -> None:
    assert BROKER.venue_declaration("XLON") is None
