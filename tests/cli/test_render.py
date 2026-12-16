"""The two-column human layout: what it aligns, and what it does when it cannot; and the
numbers a JSON object cannot hold."""

from __future__ import annotations

import json
import math

from kanso.cli.render import LABEL, field, finite


def test_a_short_label_is_padded_to_the_column() -> None:
    assert field("best", "f729a53") == "best       f729a53"


def test_a_label_as_long_as_the_column_keeps_a_space() -> None:
    """`kanso hyp show` labels a row with a hypothesis id, which may be forty characters."""
    long = "a" * LABEL
    assert field(long, "researching") == f"{long} researching"
    assert field("instruments", "none resolved") == "instruments none resolved"


def test_a_number_json_cannot_hold_is_stated_as_none() -> None:
    """`json.dumps` writes an infinity as `Infinity`, which a strict parser refuses."""
    value = {"ranges": {"a": (0.0, math.inf), "b": [-math.inf, 3]}, "nan": [math.nan], "n": 2}

    made = finite(value)

    assert made == {"ranges": {"a": [0.0, None], "b": [None, 3]}, "nan": [None], "n": 2}
    json.loads(
        json.dumps(made), parse_constant=lambda name: (_ for _ in ()).throw(ValueError(name))
    )
