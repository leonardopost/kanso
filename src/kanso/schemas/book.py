"""A sleeve book's composition: what one card of a sleeve book measured.

A sleeve book (`docs/constructs.md`, `sleeve_book`) is a hypothesis whose subject is a
fixed-weight book of other hypotheses' research bests. Its `BookComposition` is what one
card of it measured — each member's pinned bytes, the run and measurement they were read
from, and the weight the book's rule struck — and is the card's `strategy_sha`, so
certification reads the weights from it and never strikes them again.
"""

from __future__ import annotations

from math import fsum, isclose
from typing import Final, Literal

from pydantic import Field, model_validator

from kanso.schemas.base import HypId, KansoModel, NonEmpty, Sha256, Versioned

__all__ = [
    "WEIGHTINGS",
    "BookComposition",
    "BookMember",
]

WEIGHTINGS: Final = ("inverse_vol", "equal")
"""The rules a sleeve book's weights are struck by: the inverse of each member's standard
deviation of per-period returns over the research window, or one over the member count."""

WEIGHT_TOLERANCE: Final = 1e-9
"""How far from one the weights of a composition may sum: float addition, nothing more."""


class BookMember(KansoModel):
    """One member of a sleeve book's composition: the bytes it holds and where they were read.

    `strategy_sha` is the member's best when the card was made, `hypothesis_sha` the file the
    run that carded it pinned, `run_id` that run, `snapshot_id` the data it pinned, and
    `measured_sha` the measurement the card kept, which the book's research run was struck
    from. `weight` is the share of the book's capital it holds.
    """

    hyp_id: HypId
    strategy_sha: Sha256
    hypothesis_sha: Sha256
    run_id: NonEmpty
    snapshot_id: NonEmpty
    measured_sha: Sha256
    weight: float = Field(gt=0, le=1)


class BookComposition(Versioned):
    """What one card of a sleeve book measured: its members' pinned bytes and their weights.

    The members are listed by id, each once, two or more, and their weights sum to one: the
    book holds `weight` of each member's run at the book's `capital`, the one capital every
    member was run at. `weighting` is the rule the weights were struck by, recorded beside
    them so a reader can strike them again from the members' measurements and find the same
    numbers.
    """

    book: HypId
    weighting: Literal["inverse_vol", "equal"]
    capital: float = Field(gt=0)
    criteria_version: NonEmpty
    """The criteria version every member's measurement was struck under, one for them all: the
    book's research run is their runs combined, and the book's card scores it under the kanso
    installed when it was carded, which the card's own measurement records."""
    members: list[BookMember] = Field(min_length=2)

    @model_validator(mode="after")
    def _one_book(self) -> BookComposition:
        ids = [member.hyp_id for member in self.members]
        if ids != sorted(ids):
            raise ValueError("members: are listed by id")
        if len(set(ids)) != len(ids):
            raise ValueError("members: names a member twice")
        if self.book in ids:
            raise ValueError(f"members: {self.book!r} cannot hold itself")
        total = fsum(member.weight for member in self.members)
        if not isclose(total, 1.0, abs_tol=WEIGHT_TOLERANCE):
            raise ValueError(f"members: the weights sum to {total!r}, not one")
        return self

    def weights(self) -> dict[str, float]:
        """Each member's weight, by id."""
        return {member.hyp_id: member.weight for member in self.members}

    @property
    def snapshot_id(self) -> str:
        """The members' snapshots, each once, joined by `+`: what a run and a certificate of
        the book record, since each member is run on its own."""
        return "+".join(sorted({member.snapshot_id for member in self.members}))
