"""`sleeve_book`: a fixed-weight book of other hypotheses' research bests, one subject.

A book runs no code of its own. Its members are registered sleeves, each run from its own
pinned bytes by the runner; the book is their combination at weights its `weighting` rule
struck from research before any hold-out was read (`docs/constructs.md`). So nothing here
builds a harness: a card of a book is made by `kanso book card` from its members' stored
measurements (`kanso.research.book`), and certification runs each member as its own
certification would and combines them (`kanso.certify.run`). Every entry point of the
construct protocol that would run a `strategy.py` refuses, naming the route that does, and
composition refuses because no stage runs a book in this version: a passing book is certified
and composes nothing.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, MutableMapping
from datetime import datetime
from typing import ClassVar, Final, TypeVar

from kanso.classify.construct import Base, Construct, Harness, HostRef
from kanso.errors import PreconditionError
from kanso.schemas import (
    WEIGHTINGS,
    Expectation,
    Hypothesis,
    Params,
    Pins,
    StrategyFile,
    StrategyVersion,
)

T = TypeVar("T")

ID: Final = "sleeve_book"
WEIGHTING: Final = "weighting"
"""The construct's one parameter: the rule a book's weights are struck by."""


class SleeveBook(Base):
    """A book of sleeves: absolute, hosted by nothing, run through its members alone."""

    id = ID
    needs_host = "none"
    objective_mode = "absolute"
    params: ClassVar[Mapping[str, tuple[str, ...]]] = {WEIGHTING: WEIGHTINGS}

    def harness(
        self, hyp: Hypothesis, host: StrategyFile | None = None, *, version: int | None = None
    ) -> Harness:
        """Refused: a book has no `strategy.py` a lane could research."""
        self.classification(hyp)
        raise PreconditionError(
            f"{hyp.id} is a sleeve_book, which runs no strategy.py of its own: no lane "
            "researches a composition, and its members are researched in their own",
            remedy=f"card it with `kanso book card {hyp.id}`, and certify it with "
            f"`kanso cert run {hyp.id}`",
        )

    def compose(
        self,
        strategy: StrategyFile | None,
        hyp_id: str,
        strategy_sha: str,
        params: Params | None = None,
        *,
        pins: Pins,
        expectation: Expectation,
        created_at: datetime | None = None,
    ) -> StrategyVersion:
        """Refused: no stage runs a book in this version, so no version is composed."""
        raise PreconditionError(
            f"{hyp_id} is a sleeve_book, and no stage runs one in this version, so a "
            "certified book composes no strategy version",
            remedy="run its members as their own sleeves; a book's paper route is not built",
        )

    def host_run(
        self,
        host: HostRef,
        snapshot_id: str,
        compute: Callable[[HostRef], T],
        cache: MutableMapping[str, T] | None = None,
    ) -> T:
        """Refused: a book attaches to nothing, so it has no host to run."""
        raise PreconditionError(f"a {ID} attaches to nothing, so it has no host run")


CONSTRUCT: Final[Construct] = SleeveBook()
