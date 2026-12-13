"""A forecast hypothesis's cards aligned origin by origin, for a stack of them.

`series` reads every forecaster of one hypothesis that a card answered to a result — the newest
such card of each set of bytes, from the measurement it kept — and lays their answers side by
side at the scored origins of the research window, beside the outcomes there, every naive
member's forecasts and the strongest member at each horizon. It reads what the store kept and
runs nothing: each answer is the card's own, and the outcomes and the naive forecasts are the
reference its run struck at its begin, which is struck on the research window and on no other.

Two cards are aligned only where their references agree on what was being forecast: the same
scored sessions, the same horizons and the same outcomes there, bit for bit. A hypothesis whose
runs struck references that disagree — a catalog corrected between two runs, a window moved by a
re-pin — is refused rather than aligned on the days they share, since a stack fitted to one
reading of the outcomes and scored against another is fitted to neither.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from kanso.errors import PreconditionError
from kanso.research import records

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore


@dataclass(frozen=True, eq=False)
class Series:
    """The answers of a hypothesis's forecasters at the scored origins of its research window.

    `days` is each scored origin's session and `horizons` the sessions ahead each column is
    for; `answers` each forecaster's answers by its strategy sha, origins × horizons, as
    float32 as it wrote them; `y` the outcomes; `naives` each offered member's forecasts; and
    `strongest` the member each horizon is scored against.
    """

    days: tuple[date, ...]
    horizons: tuple[int, ...]
    answers: dict[str, NDArray[np.float32]]
    y: NDArray[np.float64]
    naives: dict[str, NDArray[np.float32]]
    strongest: tuple[str, ...]


def series(store: StateStore, hyp_id: str) -> Series:
    """Every forecaster of `hyp_id` a card answered, aligned at its research window's scored
    origins (module docstring).

    Refused where no card of it answered to a result, and where two of their references
    disagree on the sessions scored, the horizons or the outcomes."""
    newest: dict[str, records.Measurement] = {}
    for card in records.cards_of(store, hyp_id):
        if card.n_forecasts == 0:
            continue
        measured = records.measurement_of(store, card)
        if measured is not None and measured.forecast is not None:
            newest[card.strategy_sha] = measured
    if not newest:
        raise PreconditionError(
            f"no card of {hyp_id} answered a forecast to a result, so there is nothing to align",
            remedy=f"run cards with `kanso research card {hyp_id}`",
        )
    first_sha, first = next(iter(newest.items()))
    held = first.forecast
    assert held is not None
    reference = held.reference
    scored = np.flatnonzero(reference.scored)
    days = tuple(reference.days[origin] for origin in scored.tolist())
    y = reference.y[scored]
    answers: dict[str, NDArray[np.float32]] = {}
    for sha, measured in newest.items():
        reading = measured.forecast
        assert reading is not None
        theirs = reading.reference
        at = np.flatnonzero(theirs.scored)
        if (
            theirs.horizons != reference.horizons
            or tuple(theirs.days[origin] for origin in at.tolist()) != days
            or not np.array_equal(theirs.y[at], y)
        ):
            raise PreconditionError(
                f"{hyp_id}: the card of {sha[:7]} was scored against outcomes that the card of "
                f"{first_sha[:7]} was not — references {theirs.sha[:12]} and "
                f"{reference.sha[:12]} disagree on the sessions scored, the horizons or the "
                "outcomes — so their answers are not forecasts of one series",
                remedy=f"align cards of one run: end it with `kanso research end {hyp_id}` and "
                "card the forecasters again under one reference",
            )
        answers[sha] = reading.run.forecasts[at]
    return Series(
        days=days,
        horizons=reference.horizons,
        answers=answers,
        y=y,
        naives={name: values[scored] for name, values in sorted(reference.naives.items())},
        strongest=reference.strongest,
    )
