"""The shared book block: the operator's leverage, a name cap, and a ranking it must state."""

from __future__ import annotations

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.errors import ValidationError
from kanso.schemas import WEIGHTINGS, BookComposition, SharedBook, dump_yaml, parse_yaml
from kanso.schemas.book import OVERNIGHT_LEVERAGE, RTH_LEVERAGE

BLOCK: dict[str, Any] = {
    "capital": 40_000.0,
    "leverage": {"rth": 4},
    "rank_key": "net_per_trade_bp",
    "k_min": 15,
}


@st.composite
def shared_books(draw: st.DrawFn) -> SharedBook:
    return SharedBook.model_validate(
        {
            "capital": draw(st.floats(1.0, 1e9, allow_nan=False)),
            "leverage": {
                "rth": RTH_LEVERAGE,
                **({"overnight": OVERNIGHT_LEVERAGE} if draw(st.booleans()) else {}),
            },
            "max_name_c": draw(st.none() | st.floats(0.01, 4.0, allow_nan=False)),
            "rank_key": "net_per_trade_bp",
            "k_min": draw(st.integers(1, 250)),
        }
    )


@given(shared_books())
def test_a_shared_book_round_trips_and_its_venue_leverage_is_the_largest_it_declares(
    value: SharedBook,
) -> None:
    assert parse_yaml(SharedBook, dump_yaml(value)) == value
    assert value.leverage.largest == RTH_LEVERAGE, "four intraday is above two overnight"


def test_the_block_names_its_ranking_and_carries_no_name_cap_unless_told() -> None:
    made = SharedBook.model_validate(BLOCK)

    assert (made.rank_key, made.k_min, made.max_name_c) == ("net_per_trade_bp", 15, None)


@pytest.mark.parametrize("missing", ["k_min", "rank_key", "capital", "leverage"])
def test_a_block_without_what_the_plan_must_state_is_refused(missing: str) -> None:
    with pytest.raises(ValidationError, match=missing):
        SharedBook.model_validate({k: v for k, v in BLOCK.items() if k != missing})


@pytest.mark.parametrize(
    ("leverage", "said"),
    [
        ({"rth": 5}, "not the book's 4x intraday"),
        ({"rth": 4, "overnight": 3}, "not the book's 2x overnight"),
        ({"rth": 4, "pre": 2}, "pre: the leverage outside regular hours is not set"),
        ({"rth": 4, "post": 4}, "post: the leverage outside regular hours is not set"),
        ({}, "rth"),
    ],
)
def test_a_leverage_other_than_the_operator_s_is_refused(
    leverage: dict[str, float], said: str
) -> None:
    with pytest.raises(ValidationError, match=said):
        SharedBook.model_validate({**BLOCK, "leverage": leverage})


@pytest.mark.parametrize(
    ("extra", "said"),
    [
        ({"daily_stop_bp": 50}, "a book has no daily stop"),
        ({"daily_target_bp": 100}, "daily exit is not built"),
        ({"daily_exit_pnl": "marked"}, "daily exit is not built"),
        ({"rank_key": "net_t"}, "rank_key"),
        ({"k_min": 0}, "k_min"),
        ({"max_name_c": 0}, "max_name_c"),
    ],
)
def test_what_a_book_does_not_do_is_refused_rather_than_read(
    extra: dict[str, Any], said: str
) -> None:
    with pytest.raises(ValidationError, match=said):
        SharedBook.model_validate({**BLOCK, **extra})


# --- a sleeve book's composition --------------------------------------------------


@st.composite
def compositions(draw: st.DrawFn) -> BookComposition:
    """A composition of two to six members whose weights are struck to sum to one."""
    ids = draw(
        st.lists(
            st.from_regex(r"[a-z][a-z0-9_]{2,12}", fullmatch=True),
            min_size=2,
            max_size=6,
            unique=True,
        )
    )
    raw = draw(st.lists(st.floats(0.01, 100.0), min_size=len(ids), max_size=len(ids)))
    total = sum(raw)
    shas = st.from_regex(r"[0-9a-f]{64}", fullmatch=True)
    return BookComposition.model_validate(
        {
            "book": "a_book_of_them",
            "weighting": draw(st.sampled_from(WEIGHTINGS)),
            "criteria_version": draw(
                st.from_regex(r"0\.[0-9]{1,2}\.[0-9]\+[0-9a-f]{12}", fullmatch=True)
            ),
            "capital": draw(st.floats(1.0, 1e9)),
            "members": [
                {
                    "hyp_id": hyp_id,
                    "strategy_sha": draw(shas),
                    "hypothesis_sha": draw(shas),
                    "run_id": draw(st.from_regex(r"[0-9a-f]{32}", fullmatch=True)),
                    "snapshot_id": draw(st.from_regex(r"[0-9a-f]{12}", fullmatch=True)),
                    "measured_sha": draw(shas),
                    "weight": value / total,
                }
                for hyp_id, value in sorted(zip(ids, raw, strict=True))
            ],
        }
    )


@given(compositions())
def test_a_composition_round_trips_and_its_weights_sum_to_one(value: BookComposition) -> None:
    assert parse_yaml(BookComposition, dump_yaml(value)) == value
    assert abs(sum(value.weights().values()) - 1.0) < 1e-9
    assert value.snapshot_id.split("+") == sorted({m.snapshot_id for m in value.members})


@given(compositions(), st.floats(1.01, 3.0))
def test_a_composition_whose_weights_do_not_sum_to_one_is_refused(
    value: BookComposition, scale: float
) -> None:
    data = value.model_dump(mode="json", by_alias=True)
    data["members"][0]["weight"] = min(1.0, data["members"][0]["weight"] * scale)
    if abs(sum(m["weight"] for m in data["members"]) - 1.0) <= 1e-9:
        return
    with pytest.raises(ValidationError, match="the weights sum to"):
        BookComposition.model_validate(data)


@given(compositions())
def test_a_composition_lists_its_members_by_id_once_and_never_itself(
    value: BookComposition,
) -> None:
    data = value.model_dump(mode="json", by_alias=True)
    with pytest.raises(ValidationError, match="listed by id"):
        BookComposition.model_validate({**data, "members": data["members"][::-1]})
    with pytest.raises(ValidationError, match="cannot hold itself"):
        BookComposition.model_validate({**data, "book": data["members"][0]["hyp_id"]})
    twice = [data["members"][0], data["members"][0], *data["members"][1:]]
    with pytest.raises(ValidationError, match="twice|listed by id"):
        BookComposition.model_validate({**data, "members": twice})
