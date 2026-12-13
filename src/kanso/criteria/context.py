"""What a gate is handed, and the small records that carry the context it cannot derive.

A gate is a pure evaluator: it reads this context, returns a verdict with its evidence and
writes nothing. Everything it needs therefore arrives here — the hypothesis it is judging,
the run over the window it is judging, and, for the gates that compare two windows or two
books, the second subject as well.

The optional members are the ones a stage may not have. A gate that finds its context
absent passes and says why it was skipped rather than failing, because a missing deployed
book, a missing volume series or a threshold the planner chose not to set is an absence of
evidence, not evidence of a fault. The single exception in spirit is `strategy_integrity`,
whose absence of a lane directory means the caller asked the wrong question; it still
reports a skip rather than a failure, and the runner always supplies one.

`window` is the span `run` covers, so the same gate reads a research window on a card, a
certification window during certification and a stage window in paper or live.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, ClassVar, Protocol

import numpy as np
from numpy.typing import NDArray

from kanso.criteria.reality import Layout
from kanso.criteria.run import CardRun, ForecastRun
from kanso.errors import PreconditionError
from kanso.schemas import GateResult, Hypothesis, ParamValue

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.criteria.book import SelectionNull
    from kanso.criteria.timing import PriceKey, SessionPrices
    from kanso.forecast.reference import Reference


@dataclass(frozen=True)
class DeployedBook:
    """A book already carrying capital, as a return series a candidate is compared to."""

    id: str
    period_ends_ns: tuple[int, ...]
    returns: tuple[float, ...]


@dataclass(frozen=True)
class DatasetFacts:
    """One dataset of a pinned snapshot, as the availability gates need to see it.

    `min_lag_s` is the smallest publication delay actually observed in the data — the
    minimum of `ts_init - ts_event` — and `required_lag_s` is the minimum its data class
    is documented to have. A dataset whose publication is unknown carries no defensible
    lag at all.
    """

    dataset_id: str
    type: str
    publication: str
    min_lag_s: float
    required_lag_s: float


@dataclass(frozen=True)
class LookCount:
    """How many looks a subject's lineage has taken at the hold-out window a gate reads, as the
    gate's caller counted them (`kanso.certify.looks`): which look the subject is — `None` where
    none of its own is counted — how many the lineage has taken, the subject's included, and who
    the lineage is. Plain data, so a gate copies it into its evidence without reaching the
    counter; it judges nothing."""

    look: int | None
    looks: int
    lineage: tuple[str, ...]


@dataclass(frozen=True)
class TrialFolds:
    """The trials of a search scored block by block on one grid, as the gate's caller read them
    off the cards the store keeps (`kanso.research.records.trial_folds`).

    `values` holds one row per trial and one column per block: the objective's own fold
    arithmetic at that many equal calendar blocks of the grid's window, a block holding no
    period scoring zero as a fold does. Every row was struck at the grid's instants, over its
    window, against its host and benchmark, and under its reading — the capital, the account
    currency and the venue model the subject's run states — so the rows are one number each
    for one question; the warmup and a sizing budget, which no stored run holds, are not asked.
    `subject` is the row of the card being judged, `periods` how many period ends the grid
    holds, and `excluded` how many trials made no row, by why. Plain data, so a gate reads it
    without reaching the store."""

    values: tuple[tuple[float, ...], ...]
    subject: int
    excluded: Mapping[str, int]
    periods: int


@dataclass(frozen=True)
class ForecastReading:
    """A forecast over one window as a gate reads it: the forecaster's answers and the reference
    they are scored against (`kanso.criteria.skill`), which the hypothesis's skill objective
    scores. Plain data, so a gate reads it without reaching the store or the catalog."""

    run: ForecastRun
    reference: Reference


@dataclass(frozen=True, order=True)
class Reading:
    """One reading of a search by its correction: how many draws it judged (`trials` in its
    evidence) and the level it was struck at — the `level` it recorded, or, for a reading
    recorded before readings were priced, its plan's threshold, the level it was struck at
    then (`kanso.certify.looks.readings`)."""

    trials: int
    level: float


@dataclass(frozen=True)
class TrialSeries:
    """The trials of a search as per-period atoms on one grid, as the gate's caller read them
    off the cards the store keeps (`kanso.research.records.trial_series`): what a search
    correction resamples (`kanso.criteria.reality`).

    `own` holds one row per trial, the atoms of `statistic` by period — a contribution's
    returns on the capital, a Sharpe's returns, a per-trade edge's summed edges and trade count
    — and `against` the atoms of the run every row on the grid is differenced against, `None`
    for an absolute objective. `layout` is how the grid's periods fall into its folds,
    `subject` the row of the card being judged and `keys` each row's strategy, in row order.
    `covered` is how many of the family's candidate cards are cards of a row's bytes, which
    the rows stand for, and `excluded` how many strategies made no row, by why. Plain data, so
    a gate reads it without reaching the store."""

    statistic: str
    own: NDArray[np.float64]
    against: NDArray[np.float64] | None
    layout: Layout
    subject: int
    keys: tuple[str, ...]
    covered: int
    excluded: Mapping[str, int]


@dataclass(frozen=True)
class GateContext:
    """Everything one gate evaluation may read.

    `run` covers `window`, and `host_run` is the host's run over the same window for a
    relative construct. `benchmark_run` is the benchmark's run over that window for a
    hypothesis whose objective is measured against one — a slot of its own, because a gate
    that reads `host_run` as the construct's host (what a modifier added to its sleeve)
    must never read a hold as one. The rest is what individual gates need and cannot
    derive:

    * `research_run` (and `host_research_run`, `benchmark_research_run`) is the research
      window, for the gates that compare a certification result against the estimate
      selection acted on;
    * `trial_metrics` are the metrics of this hypothesis's trials — the cards that ran to
      a result and traded — whose count and spread are how wide the search that produced
      the candidate was. A crash and a card that placed no order are edits that failed,
      not attempts at the hypothesis, so neither is a trial here even though both are
      cards and both are counted by the `n_trials` a certificate records. A card refused
      as redundant is a trial: it ran, it traded, and the keep rule was asked before its
      signature was, so the selection ranked its number and declined it;
    * `trials` is how many candidates the search behind `run` has drawn, `run` among them:
      on a card, the hypothesis's cards that ran to a result and traded under any
      objective, and this one; at certification, every such card. Either way it includes
      `prior_trials`, the settings the hypothesis's family declared tried outside kanso in
      the grids that chose its seeds, which the evidence states beside it. A deflation prices
      the selection as the best of this many draws — those `trial_series` holds no row of as
      draws of its resampled null, or all of them at the expected maximum from the spread of
      `trial_metrics` — since a count has no units to keep apart and a spread does. It is 1
      — no search — wherever no caller counts one;
    * `trial_folds` reads the same search block by block: handed a block count, it returns
      every trial whose stored measurement shares the subject's grid and its reading, scored
      on that many equal blocks of it (`TrialFolds`), or `None` where the subject's card kept
      no measurement to be the grid — what a gate that asks how the search's selection ranks
      out of sample needs, read off stored measurements, so it runs nothing;
    * `trial_series` reads the same search as per-period atoms: handed the fold count, it
      returns every trial whose stored measurement shares the subject's grid and its reading
      (`TrialSeries`), or `None` where the subject's card kept none a resample could stand on
      — what a search correction resamples its null from, read off stored measurements, so it
      runs nothing;
    * `readings` are the readings at which the search's correction judged it before — at a
      stall's precheck or a certificate, of the hypothesis or of any it derives from
      (`kanso.certify.looks.readings`) — which a deflation prices beside `trials`, since a
      search read again at a larger count had another chance to pass
      (`kanso.criteria.gates.priced`). Empty wherever no caller counted them;
    * `lane_dir` and `pinned` are the lane directory and the sha256 of each blob the run
      pinned, which is what the scope rule is checked against;
    * `datasets` are the pinned snapshot's datasets with their observed and documented
      publication delays;
    * `daily_volume` maps an instrument id to its daily traded notional in the run's
      currency — each bar's volume, in the instrument's own unit, times its close times
      the instrument's multiplier, so a day's contracts and a day's fills are the same kind
      of number — oldest first, so a participation limit has something to be a share of;
    * `tunable` are the subject's own numeric parameters at the values it ran with, and
      `rerun` runs it again over `window` with some of them replaced — the pair a
      perturbation gate needs, and the one thing here that costs a backtest to use. A
      `rerun` may raise `MovedRunError` where the strategy refused the moved setting, which
      the gate reads as a move that kept nothing;
    * `rerun_costs` runs it again over `window` under a venue model whose cost keys are
      replaced — `latency_ms`, the one a latency stress moves — with the strategy as it
      was: what a gate that asks how the result survives a slower route needs, since a
      latency changes which fills a run has and cannot be re-applied to recorded ones;
    * `session_prices` reads `window` again for the prices at the instruments and New York
      times of day it is asked for, session by session (`kanso.criteria.timing.SessionPrices`),
      with the split schedules the window's definitions carry — what a gate that moves the
      run's trades to other sessions needs, and the one thing here besides a re-run that
      reads the window to use;
    * `looks` is how many looks the subject's lineage has taken at the hold-out window the gate
      reads, counted by its caller (`kanso.certify.looks`) and copied into the evidence of the
      gate that reads that window; it judges nothing, and is `None` wherever no caller counted;
    * `forecast` and `research_forecast` are, for a forecast hypothesis alone, the forecaster's
      answers over `window` and over the research window, each with the reference it is scored
      against (`ForecastReading`): what a gate claiming forecasts scores in place of `run` and
      `research_run`. For a forecast, `run` is the empty run that stands for its window
      (`ForecastRun.card`), which no gate claiming forecasts reads, and `rerun` returns the
      forecaster's moved answers;
    * `selection` is, for a sleeve book alone, the joint selection null its search is priced by
      (`kanso.criteria.book.selection_null`), struck by its caller from the measurements every
      member's lineage kept, once and only when a deflation gate asks: a book is no draw of its
      trials, so the search correction judges it on this rather than on their expected maximum.

    A gate never runs anything itself: `rerun`, `rerun_costs` and `session_prices` are
    supplied by whoever ran the subject in the first place, so a perturbed run is measured,
    and a moved trade priced, exactly as the unperturbed one was.
    """

    hyp: Hypothesis
    construct: str
    stage: str
    params: Mapping[str, ParamValue]
    window: tuple[date, date]
    run: CardRun
    host_run: CardRun | None = None
    research_folds: int = 1
    snapshot_id: str = ""
    strategy_sha: str = ""
    expectation: Mapping[str, object] | None = None
    deployed: Sequence[DeployedBook] = ()
    session: object | None = None
    research_run: CardRun | None = None
    host_research_run: CardRun | None = None
    benchmark_run: CardRun | None = None
    benchmark_research_run: CardRun | None = None
    trial_metrics: Sequence[float] = ()
    trials: int = 1
    prior_trials: int = 0
    trial_folds: Callable[[int], TrialFolds | None] | None = None
    trial_series: Callable[[int], TrialSeries | None] | None = None
    readings: Sequence[Reading] = ()
    lane_dir: Path | None = None
    pinned: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    datasets: Sequence[DatasetFacts] = ()
    daily_volume: Mapping[str, Sequence[float]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    tunable: Mapping[str, float] = field(default_factory=lambda: MappingProxyType({}))
    rerun: Callable[[Mapping[str, float]], CardRun | ForecastRun] | None = None
    rerun_costs: Callable[[Mapping[str, float]], CardRun] | None = None
    session_prices: Callable[[Sequence[PriceKey]], SessionPrices] | None = None
    looks: LookCount | None = None
    selection: Callable[[], SelectionNull] | None = None
    forecast: ForecastReading | None = None
    research_forecast: ForecastReading | None = None


class MovedRunError(PreconditionError):
    """A re-run of the subject with its parameters moved, whose setting its strategy refused:
    its configuration class rejected a moved value, the harness refused an order it placed,
    or its own code raised.

    The subject's own run did not, so what refused is the setting a perturbation gate moved
    it to: the result does not survive that move, it never ran there. A `rerun` raises this,
    `raised` naming the exception, and the gate that asked records the move as keeping
    nothing (`kanso.criteria.gates.param_plateau`). A fault that is not the strategy's — a
    catalog that could not be read, say — is never one of these. Anything else that meets it
    reads the refusal it is.
    """

    def __init__(self, message: str, *, raised: str, remedy: str | None = None) -> None:
        super().__init__(message, remedy)
        self.raised = raised


class Gate(Protocol):
    """One test with a verdict and its evidence."""

    id: ClassVar[str]

    def evaluate(self, ctx: GateContext) -> GateResult:
        """Judge this context, or pass with a reason for judging nothing."""
        ...


def verdict(gate: str, ok: bool, evidence: Mapping[str, object]) -> GateResult:
    """A gate that judged, either way, with the numbers it judged on."""
    return GateResult.model_validate({"id": gate, "pass": ok, "evidence": dict(evidence)})


def skipped(gate: str, reason: str) -> GateResult:
    """A gate that lacked its context: it passes, and says what it did not have."""
    return GateResult.model_validate({"id": gate, "pass": True, "skipped": reason})


def number(ctx: GateContext, name: str) -> float | None:
    """A numeric parameter, or `None` when the planner did not choose one."""
    value = ctx.params.get(name)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def count(ctx: GateContext, name: str) -> int | None:
    """A whole-number parameter, or `None` when the planner did not choose one."""
    value = ctx.params.get(name)
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def text(ctx: GateContext, name: str) -> str | None:
    """A string parameter, or `None` when the planner did not choose one."""
    value = ctx.params.get(name)
    return value if isinstance(value, str) else None
