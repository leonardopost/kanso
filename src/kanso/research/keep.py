"""The keep rule: when a card's number is an improvement rather than an accident.

Three ideas, and the whole of the loop's defence against fitting noise.

**An improvement is a difference, and it is judged on the error of that difference.** The
objective is computed on each of the research window's contiguous folds; the metric is their
mean and `metric_se` the error of that mean, read off the window's per-period returns or
per-trade edges and widened for serial correlation (`kanso.criteria.objectives`). A candidate
is compared with the run's best by their difference, which counts as an improvement only
when it clears `max(min_delta, k_se x se)` — `min_delta` the operator's smallest interesting
difference, in the objective's own units, and `k_se` how many errors of the difference it
must clear — with `se` the error of the difference, read off the two cards' runs period by
period as the objective reads any paired difference (`records.Measurement.against`): a
contribution's per-period differences, two Sharpes by Memmel, a Sharpe over a hold included,
whose hold is in both and cancels, two per-trade edges linearised and differenced period by
period. Two cards measured on the same sessions share most of their day-to-day noise, so a
local change has a difference far better known than either number and is held to that, and
two unrelated strategies have a difference known less well than either and are held to
that. The candidate's own error is not a floor under the bar: it is the error of the
number, not of the difference, and a bar struck on it held a local change to several errors
of its difference, which at any one rate of keeping changes worth nothing keeps fewer real
ones than a bar on the difference does. So `k_se` states that rate: a candidate no better
than the best clears it about `1 − Φ(k_se)` of the time where the difference is spread over
many periods. Both parameters come from the hypothesis's own `objective.params`, chosen at
classification, so the bar is set before any result is seen. Where the best card kept
nothing to pair with — one recorded before cards kept their measurement — the two do not
pair, or the error of their difference is not a positive number, the error is the
candidate's own alone, the only one there is, and the comparison says so (`Against`). An
error of the difference reads zero only where the two runs never differed but by rounding —
the same book, or one scaled under an objective a scale does not move — so it is no error to
judge on.

A hypothesis pinned before the bar was struck on the difference chose its `k_se` for the
rule it replaced, which held the same `k_se` to the larger of the card's own error and the
difference's and so kept a change worth nothing a tenth as often or less. Its cards are
judged under that rule, `floored`, until a re-pin moves the hypothesis onto this one
(`kanso.hyp.registry.keep_rule`): a `k_se` is never read under a meaning it was not chosen
for.

**The comparison is strict.** Equal is not better. A loop that kept ties would drift
across a plateau of indistinguishable strategies and call the drift progress. Equal includes
one number computed twice: a difference within `RESOLUTION` of the larger of the two metrics
and the card's own error is rounding, not a result, and is no improvement whatever the bar —
under an objective a scale does not move, a rescaled best scores what it scored to the last
few bits, and its error of the difference rounds to zero.

**Complexity pays double.** A keep that grows `strategy.py` by more than
`[research] max_lines_per_keep` lines must clear twice `k_se`, because added lines are
added parameters however they are spelled, and the cheapest way to move a metric is to
add enough of them. Growth is measured against the file the run is currently climbing
from — its `best`, or its base before the first keep — not against the previous card,
which may have been discarded.

The first keep has nothing to beat: with `best` unset, passing every constraint is the
whole rule, and the complexity clause has no baseline to be a growth over.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import isnan
from statistics import NormalDist
from typing import TYPE_CHECKING, Final

from kanso.schemas import ObjectiveParams

if TYPE_CHECKING:
    from kanso.research.records import Measurement

__all__ = [
    "COMPLEXITY_FACTOR",
    "RESOLUTION",
    "UNMEASURED",
    "UNPAIRED",
    "UNREAD",
    "Against",
    "compared",
    "grew_by",
    "keep",
    "line_count",
    "false_keep",
    "noise_floor",
    "threshold",
]

COMPLEXITY_FACTOR: Final = 2.0
"""What `k_se` is multiplied by when a keep grows the file past the line budget."""

RESOLUTION: Final = 1e-9
"""The fraction of a comparison's scale within which a difference is the same number
computed twice. A metric is a mean of fold statistics each summed over hundreds to thousands
of periods, so two computations of one number disagree in their last few bits — about
`1e-16` of their size — and nothing a strategy edit does moves a metric by a billionth of
itself and of its own error."""


@dataclass(frozen=True)
class Against:
    """What a candidate is compared with the run's best on: the best's sha, the candidate's
    metric less the best's, and the error of that difference the bar is struck on.

    `unpaired` is `None` when that error was read off both cards' runs period by period, and
    otherwise why it is the candidate's own error instead. `floored` says the hypothesis was
    pinned before the bar was struck on the difference, so `se` is the larger of the card's
    own error and the difference's. `scale` is the size the difference is read against for
    rounding: the larger of the two metrics and the card's own error (`RESOLUTION`).
    """

    best: str
    difference: float
    se: float
    unpaired: str | None = None
    floored: bool = False
    scale: float = 0.0

    @property
    def tied(self) -> bool:
        """Whether the difference is rounding: within `RESOLUTION` of the comparison's
        scale."""
        return abs(self.difference) <= RESOLUTION * self.scale

    def payload(self) -> dict[str, object]:
        """The comparison as the `card` event records it."""
        found: dict[str, object] = {
            "best": self.best[:7],
            "difference": self.difference,
            "se": self.se,
            "paired": self.unpaired is None,
        }
        if self.unpaired is not None:
            found["unpaired"] = self.unpaired
        if self.floored:
            found["floored"] = True
        if self.tied:
            found["tied"] = True
        return found


UNMEASURED: Final = "the best card kept no measurement"
UNPAIRED: Final = "the two cards' measurements do not pair"
UNREAD: Final = "the error of the difference is not a positive number"
"""Why a comparison with the run's best reads the candidate's own error and no error of the
difference: `Against.unpaired`."""


def compared(
    best: str,
    best_metric: float,
    best_measured: Measurement | None,
    measured: Measurement,
    metric: float,
    se: float,
    *,
    floored: bool = False,
) -> Against:
    """What a card measured as `measured`, scoring `metric` with its own error `se`, is
    compared with the run's best on: the best's sha, its metric and what it was measured
    from, `None` where it kept nothing.

    The difference and its error are read off both measurements period by period
    (`records.Measurement.against`), and the bar is struck on that error alone — on the
    larger of it and `se` under `floored`, a pin's older rule. A best that kept nothing, a
    pair whose runs do not pair, or an error of the difference that is not a positive number
    — which rounding gives two runs that never differed, and a NaN anything — leaves the
    card's metric less the best's on `se`, the one error there is, and `unpaired` says
    which. The difference is read for rounding against the larger of the two metrics and
    `se` (`RESOLUTION`).
    """
    scale = max(abs(metric), abs(best_metric), se)
    paired = None if best_measured is None else measured.against(best_measured)
    if paired is not None and paired[1] > 0:
        difference, error = paired
        error = max(se, error) if floored else error
        return Against(best, difference, error, floored=floored, scale=scale)
    why = UNMEASURED if best_measured is None else UNPAIRED if paired is None else UNREAD
    return Against(best, metric - best_metric, se, why, floored=floored, scale=scale)


def false_keep(k_se: float) -> float:
    """`1 − Φ(k_se)`: how often a candidate no better than the best clears `k_se` errors of a
    difference spread over many periods."""
    return NormalDist().cdf(-k_se)


def line_count(source: bytes) -> int:
    """Lines of a `strategy.py`, counted as an editor would count them."""
    return len(source.decode("utf-8", errors="replace").splitlines())


def grew_by(candidate: bytes, previous: bytes) -> int:
    """How many lines this candidate adds to the file the run is climbing from."""
    return line_count(candidate) - line_count(previous)


def _params(params: Mapping[str, float] | ObjectiveParams) -> tuple[float, float]:
    if isinstance(params, ObjectiveParams):
        return params.min_delta, params.k_se
    return float(params["min_delta"]), float(params["k_se"])


def noise_floor(se: float, params: Mapping[str, float] | ObjectiveParams) -> float:
    """`max(min_delta, k_se x se)`: the smallest difference that is a difference at all.

    With no complexity clause in it. The redundancy rule asks whether a candidate's number
    is the *same* number as one already measured, on the candidate's own error, which is
    two-sided and has nothing to do with how the file was written, so it takes this floor
    undoubled; the keep rule asks whether a candidate is *better* than the best, on the
    error of their difference, and doubles the `k_se` term when the file grew
    (`threshold`).
    """
    min_delta, k_se = _params(params)
    return max(min_delta, k_se * se)


def threshold(
    se: float,
    params: Mapping[str, float] | ObjectiveParams,
    grew: int,
    max_lines: int,
) -> float:
    """The margin a candidate must beat `best` by, doubled for an oversized keep."""
    min_delta, k_se = _params(params)
    coefficient = k_se * COMPLEXITY_FACTOR if grew > max_lines else k_se
    return max(min_delta, coefficient * se)


def keep(
    against: Against | None,
    params: Mapping[str, float] | ObjectiveParams,
    grew: int,
    max_lines: int,
) -> bool:
    """Whether this card, whose constraints already passed, becomes the new `best`.

    `against` is the comparison with the run's current best, or `None` before its first
    keep; `grew` is the lines this candidate adds to that best, and `max_lines` the run's
    line budget. A difference that is rounding is never a keep, and nor is one whose error
    is not a number, since `max(min_delta, nan)` would strike the bar at `min_delta` alone.
    """
    if against is None:
        return True
    if against.tied or isnan(against.se):
        return False
    return against.difference > threshold(against.se, params, grew, max_lines)
