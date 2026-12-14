"""`portfolio.yaml`: the venue overrides, and what an earlier kanso's stages left beside them."""

from __future__ import annotations

from typing import Any

import pytest

from kanso.errors import ValidationError
from kanso.schemas import Limits, Portfolio

EARLIER: dict[str, Any] = {
    "schema": 1,
    "stages": {
        "paper": {
            "exec": "sandbox",
            "data": "replay",
            "speed": 1,
            "capital": 100000,
            "kill_switch": False,
            "strategies": [{"id": "demo_mr", "version": 1, "capital": 40000}],
        },
        "live": {"exec": "alpaca", "data": "alpaca", "speed": 1, "capital": 0, "strategies": []},
    },
    "limits": {
        "max_gross_pct": 100,
        "max_net_pct": 100,
        "per_strategy_max_pct": 40,
        "daily_loss_pct": 3,
    },
}
"""A file an earlier kanso rendered and deployed into."""


def test_the_file_needs_nothing_but_its_schema() -> None:
    portfolio = Portfolio.model_validate({"schema": 1})
    assert (portfolio.venues, portfolio.stages, portfolio.limits) == (None, None, None)


def test_an_earlier_kanso_s_stages_and_limits_are_read_and_held_to_nothing() -> None:
    """A workspace upgraded in place keeps its file: the blocks this kanso deploys nothing
    with are read as they stand, whatever they hold, and nothing reads them."""
    portfolio = Portfolio.model_validate(EARLIER)
    assert portfolio.stages == EARLIER["stages"]
    assert portfolio.limits == EARLIER["limits"]
    assert Portfolio.model_validate({**EARLIER, "stages": {"shadow": {}}}).stages == {"shadow": {}}


def test_venue_overrides_are_optional_and_typed() -> None:
    portfolio = Portfolio.model_validate(
        {**EARLIER, "venues": {"XNAS": {"account": "margin", "currency": "USD"}}}
    )
    assert portfolio.venues is not None
    assert portfolio.venues["XNAS"].currency == "USD"
    with pytest.raises(ValidationError, match="venues"):
        Portfolio.model_validate({"schema": 1, "venues": {"xnas": {"currency": "USD"}}})
    with pytest.raises(ValidationError, match="Extra inputs"):
        Portfolio.model_validate({"schema": 1, "venues": {"XNAS": {"leverage": 2}}})


def test_any_other_key_is_refused() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        Portfolio.model_validate({"schema": 1, "deployments": []})


def test_a_stage_node_s_limits_are_percentages() -> None:
    limits = Limits(max_gross_pct=100, max_net_pct=50, per_strategy_max_pct=40, daily_loss_pct=3)
    assert limits.per_strategy_max_pct == 40
    with pytest.raises(ValidationError, match="per_strategy_max_pct"):
        Limits(max_gross_pct=100, max_net_pct=50, per_strategy_max_pct=101, daily_loss_pct=3)
