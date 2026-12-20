"""A sleeve book's composition: its members' pinned bytes and the weights its rule struck."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kanso.errors import ValidationError
from kanso.schemas import WEIGHTINGS, BookComposition, dump_yaml, parse_yaml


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
