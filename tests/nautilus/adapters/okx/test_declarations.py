"""What the OKX package declares, and nothing it could send.

Three properties are under test. The registry finds the broker by reading the directory,
and the package holds no execution client and no account's credential. The `[adapters.okx]`
table accepts the engine's regions and nothing else, holds no credential and has no default
region. And the venue declaration states the account, the currency and the two fee rates
and leaves the spread and slippage to kanso's defaults — so a bar-only hypothesis with no
spread width is refused rather than costed at a spread of zero.

Nothing here resolves a credential or opens a socket; the public reference beside these
declarations is driven against its recordings in `test_reference.py`.
"""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.errors import PreconditionError, ValidationError
from kanso.nautilus import adapters
from kanso.nautilus import facts as engine_facts
from kanso.nautilus.adapters.okx import BROKER, ID, OkxConfig, Region, facts, venue
from kanso.nautilus.adapters.okx import config as configuration
from kanso.nautilus.adapters.okx.config import DEFAULT_RATE_PER_SECOND
from kanso.nautilus.adapters.okx.venue import VENUE, declaration, instrument_id
from kanso.schemas import resolve_venue_model
from kanso.workspace import Workspace, init

from .recorded import FUTURES_MODE, SPOT_MODE, account_answer


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    """A fresh workspace."""
    return init(tmp_path / "ws")


def table(ws: Workspace, **values: object) -> Workspace:
    """The same workspace with an `[adapters.okx]` table."""
    return replace(ws, config=ws.config.model_copy(update={"adapters": {ID: values}}))


# --- the registry ----------------------------------------------------------------


def test_the_registry_finds_the_broker_and_it_holds_no_client_and_no_credential() -> None:
    """A venue declaration and the engine claims it rests on, and nothing that opens an
    account: no execution client, no live feed, no credential name."""
    assert adapters.packaged()[ID] is BROKER
    assert BROKER.engine_facts == facts.CLAIMS
    assert not [name for name in vars(configuration) if "CLIENT" in name or "credential" in name]
    assert not hasattr(BROKER, "credentials")


# --- the table -------------------------------------------------------------------


@pytest.mark.parametrize("region", ["global", "eea", "us"])
def test_each_engine_region_is_accepted(ws: Workspace, region: str) -> None:
    settings = configuration.table(table(ws, region=region))

    assert settings.require_region() is Region(region)


@given(st.sampled_from(list(Region)), st.sampled_from([str.upper, str.lower, str.title]))
def test_a_region_is_read_in_any_case_as_the_engine_parses_one(
    region: Region, case: object
) -> None:
    assert OkxConfig(region=case(region.value)).region is region  # type: ignore[operator]


def test_a_region_the_engine_does_not_serve_is_refused_by_name(ws: Workspace) -> None:
    with pytest.raises(ValidationError) as refused:
        configuration.table(table(ws, region="au"))

    message = str(refused.value)
    assert "region" in message and "'au'" in message
    assert "global, eea, us" in message


def test_the_region_has_no_default_and_is_refused_rather_than_guessed(ws: Workspace) -> None:
    """The engine's own default sends a key to the global host, which refuses most of them."""
    assert OkxConfig(region=None).region is None
    with pytest.raises(PreconditionError) as refused:
        configuration.table(ws).require_region()

    assert "us = https://us.okx.com" in str(refused.value)
    assert refused.value.remedy is not None and "region" in refused.value.remedy


def test_the_quota_is_read_back_from_the_table(ws: Workspace) -> None:
    assert configuration.table(ws).rate_per_second == DEFAULT_RATE_PER_SECOND
    assert configuration.table(table(ws, region="us", rate_per_second=12)).rate_per_second == 12
    with pytest.raises(ValidationError, match="rate_per_second"):
        configuration.table(table(ws, rate_per_second=0))


def test_no_credential_may_be_written_into_the_table(ws: Workspace) -> None:
    with pytest.raises(ValidationError):
        configuration.table(table(ws, api_key="nope"))


# --- the venue -------------------------------------------------------------------


def test_the_venue_declares_the_account_the_currency_and_the_two_rates_only() -> None:
    declared = adapters.venue_declaration(ID, VENUE)

    assert declared is not None and declared is declaration("OKX")
    assert (declared.account, declared.currency) == ("margin", "USDT")
    assert declared.costs is not None
    assert declared.costs.model_dump(exclude_none=True) == {
        "commission_bps": 5.0,
        "maker_bps": 2.0,
    }
    assert declaration("XNAS") is None


def test_the_declaration_is_the_global_tier_and_not_the_australian_entity_s() -> None:
    """The declared rates are what the account answered for swaps while it was in spot
    mode — the exchange's global figures. Its own entity's tier, recorded the next day in
    futures mode, is 7 and 5, and the docstring says which is which, and when."""

    def taker_and_maker(day: str) -> tuple[Decimal, Decimal]:
        name = f"trade-fee_instType-SWAP_{day}.json"
        [row] = json.loads(account_answer(name).body)["data"]
        return (-Decimal(row["takerU"]) * 10_000, -Decimal(row["makerU"]) * 10_000)

    declared = declaration(VENUE)
    assert declared is not None and declared.costs is not None
    rates = (declared.costs.commission_bps, declared.costs.maker_bps)
    assert taker_and_maker(SPOT_MODE) == rates == (5.0, 2.0)
    assert taker_and_maker(FUTURES_MODE) == (7, 5)
    told = " ".join(str(venue.__doc__).split())
    assert "the exchange's **global** Regular (Lv1) perpetual tier" in told
    assert "each with a Regular tier of its own" in told
    assert "Australian entity: on 2026-10-01" in told


def test_the_declared_model_resolves_with_the_default_slippage_and_a_quoted_spread() -> None:
    model = resolve_venue_model(VENUE, broker=ID, declaration=declaration(VENUE))

    assert (model.costs.commission_bps, model.costs.maker_bps) == (5.0, 2.0)
    assert (model.costs.slippage_bps, model.costs.spread) == (1.0, "quotes")
    assert (model.currency, model.origins.costs) == ("USDT", "broker")


def test_a_bar_only_hypothesis_with_no_spread_width_is_refused_not_costed_at_zero() -> None:
    with pytest.raises(ValidationError, match="costs.fixed_bps"):
        resolve_venue_model(VENUE, declaration=declaration(VENUE), quotes_available=False)


def test_an_instrument_id_is_the_exchange_s_own_with_the_venue_appended() -> None:
    assert instrument_id("BTC-USDT-SWAP") == "BTC-USDT-SWAP.OKX"


# --- the engine facts ------------------------------------------------------------


def test_each_engine_fact_holds_and_is_among_the_claims_doctor_re_checks() -> None:
    """Checked one by one here; `tests/nautilus/test_facts.py` runs the whole set."""
    every = [claim for claim, _ in engine_facts.claims()]

    for claim, check in facts.CLAIMS:
        holds, evidence = check()
        assert holds, (claim, evidence)
        assert claim in every
