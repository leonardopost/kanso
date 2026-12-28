"""The research loop: begin a run, evaluate a card, end the run.

One hypothesis, one lane, one pinned snapshot, and a file that only ever improves. The
loop is deliberately small, because everything that makes it trustworthy lives elsewhere
and is merely sequenced here.

**A run pins what it is judged against.** `begin` copies `hypothesis.yaml` and
`program.md` into the lane directory and stores both as blobs; every later card is
evaluated against the pinned bytes rather than the workspace's, so editing the hypothesis
mid-run changes nothing except the card that notices. `strategy.py` starts from the
hypothesis's best blob when there is one — research resumes where it left off — from the
blob the scheduler re-seeded it to when the last stalls all ended on that best, and from
the workspace only when the operator asks for it, which also clears the best, because
starting from a worse file and keeping the old best would compare two ancestries. A
re-seeded run does not clear it: it climbs its own ancestry, and `records.set_best`
moves the hypothesis's best only when a keep beats it.

**The baseline calibrates the run.** It runs the unmodified `strategy.py` under
`[research] baseline_budget_s` with memory uncapped, and what it costs becomes what a
card is allowed: for memory, the lane's own share floored at three times what the
baseline actually needed; for time, three times the wall of the run's first card that
acted, by trading or by answering a forecast's scored origins (never under a minute) — the
baseline's own, when the baseline acted, and three times the baseline's until a card has —
and the run records which card struck it (`RunRecord.budget_sha`). A turn that runs several
cards at once allows each the same: its clock is the card budget times the cards the turn
runs, because they share the lane's cores, and its memory is the share divided across them,
never under that floor — a width
whose part of the share would fall under it is refused before the turn is proposed
(`mem_cap`). A baseline that times out or raises leaves no run record at all — a
hypothesis whose starting point cannot run has nothing to research.

**A kill is not a fault in the code.** A card the runner killed for its memory or its
clock measured nothing and is a crash, but it carries a failed `resources` verdict naming
the limit and what the card reached, and the driver owes it no repair: a repair is the
same idea with its traceback's fault fixed, and a kill has no traceback to fix.

**The order of the card sequence is the embargo.** The static half of
`strategy_integrity` is evaluated *before* the backtest, so a `strategy.py` that reaches
for the catalog, the filesystem or a wall clock is discarded without ever being executed.
Only then does the engine run, on research-window data alone, in a subprocess with no
path to a catalog.

**A discard costs nothing but the trial.** Keep or not, the card is recorded and its
bytes are a blob, and so — for a card that ran to a result, a redundant one and the
baseline included — is what its metric was computed from (`records.Measurement`), stored
before the card row that names it; a keep that moves the hypothesis's best rewrites
`hypotheses/<id>/strategy.py`, so the file is always the champion, and anything else
restores the lane copy from the best blob, or from the run's base before the first keep.
`results.tsv` is rendered from the records afterwards, so no restore can lose history.

**A result already known is still a result.** After the keep rule has had its say, a card
that did not keep is compared by what it held — its signature, `research/records.py` —
against every strategy judged under the run's pins, and one that held the same book on
`[research] redundant_pct` percent of their shared sessions *and* scored within the
hypothesis's own noise floor of what that book earned is *redundant*: the card is recorded
with that status and the metric it measured, the lane copy is restored as every non-keep
restores it, a `redundant` event names the card it repeats and both numbers, and
`RedundantError` reaches the caller. Both clauses, because "its result is already known" is
a claim about the result: a candidate whose number differs from the book it repeats by more
than that floor has measured something the stored card did not, and refusing it as a repeat
asserts what the two numbers deny. That candidate is an ordinary discard and it still
appends a `same_book` event, because the book it matched is a fact about the search
whichever way its number went, and the proposer that is told to move the number of a
measured book cannot apply that rule unless it is shown the books that were measured. It is
a card because the backtest ran: the engine time was spent, a real number came back, and
the selection ranked that number and declined it. Refusing it without a record cost three
things, all measured in a live workspace — the trial, so certificates deflated a Sharpe by
a search fifty times narrower than the one that was run; the coverage entry, so a corner
walked a thousand times read as unwalked to the proposer; and the idea itself, which the
runs after this one could no longer see. What a redundant card may never be is a keep: the
keep rule runs first, so a candidate that beats the best is a keep whatever it resembles,
and the baseline is never redundant, since it is the best blob of the last run and its own
signature is already stored.

**A program already run is judged on its run.** Before a card's backtest, its file is read
as a program (`rerun.fingerprint`: its syntax tree without comments, layout or bare string
statements, and none at all for a file that names a word by which it could read its own text;
a forecaster's program is its bytes, since its seed is struck from them, `_program`)
and looked up among the cards replayed under the run's pins and the card's reading by the
runner that would replay it now (`_runner`, `records.same_program`). When one is found, the
card is judged on that card's stored run, which is the run a replay would build again,
through every step a replayed card is judged by: its gates under its own trial count and its
own sha, its measurement, the keep rule against the run's best and the card's own lines, its
signature and the redundancy check. Before it is, the stored run is scored again with this
card's host-alone and benchmark runs, and a measurement that is not the stored blob to the
byte is no match, nor is a run a replay under this card's limits could have been killed in
(`_same_program`). So the card is a card, with its trial and the number a replay would have
given it — most often redundant, since the book it repeats is stored with its number, and a
keep where it beats the best, as a replay would have made it. What it does not cost is the
backtest; a `same_program` event names the card whose run it was, and it strikes the run's card
budget, when it is the run's first card that acted, from that card's backtest. A card
replayed to a result records the runner, its program and the width of its turn
(`records.record_runner`); the baseline is always replayed, because it calibrates the run's
budgets on the host as it is, and is recorded the same way. The runner is the code this
process loaded and the data its snapshot pins (`rerun.runner`, `_as_pinned`): a process whose
code or extensions changed on disk since it started, or whose snapshot's datasets no longer
carry the checksums it recorded, judges no card on a stored run and records no runner, since
the parent half of a card — reading the window, building the request, scoring the result —
runs the code it loaded and not the code on disk.

**A benchmark is run once per run.** A hypothesis whose objective is measured against a
hold of its first leg has that hold produced by the runner — the card's own request with
the strategy replaced (`backtest.benchmark`) — in a child of the lane, as a card is, before
the baseline, and every card of the run is differenced against the same one, exactly as an
attached construct's cards are against one host-alone run. The lane keeps the run the
child reported and none of what producing it cost.

**A probe is a card nobody records.** `probe` runs one strategy as a card of a run — the
run's pinned file, snapshot and host version (`setup_of`), its card budget and memory cap,
its research window and nothing else, in a child with no path to the catalog — by the same
steps a card runs it by (`_card_run`), and scores it with the installed objective as a card
of a resumed run is scored. It reads what a card reads of the store: the books stored under
the run's pins and the probe's reading, which it is matched against by the redundancy rule's
two clauses (`records.matched_book`), and how many there were (`records.books`). It writes
nothing: no card, no signature, no measurement, no trial, no event, and it moves no best and
no stall. The signature above all, because a stored book is an anchor every later card of
the run is judged against: a probe's book on record would make the run's own cards
redundant against a book none of its cards held, and `kanso research show --sha` would find
no card of it. A probe executes only bytes its caller scanned under the same setup: the
static half of `strategy_integrity` is its caller's to run first, as a card runs it first,
because the order is the embargo. `kanso hyp explore` is the caller, measuring a draft's
seed as one more card of its parent before the draft is written.
"""

from __future__ import annotations

import json
import math
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import partial
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, NoReturn, cast

from kanso import __version__, ext, rerun
from kanso.classify.construct import Construct, Harness, HostRef
from kanso.classify.construct import get as construct_for
from kanso.criteria import CardRun, GateContext, check_folds, criteria_version, gates
from kanso.criteria import catalogue as toolbox
from kanso.criteria.context import ForecastReading, verdict
from kanso.criteria.digest import digest as digest_of
from kanso.criteria.gates import strategy_integrity
from kanso.criteria.integrity import check as check_integrity
from kanso.criteria.objectives import measures_benchmark
from kanso.criteria.run import ForecastRun
from kanso.data.instruments import run_definitions
from kanso.data.manifest import Manifest, catalog_path, manifest_file, snapshots_path
from kanso.data.snapshot import Snapshot, covering, snapshot_file, with_terms
from kanso.env import read as read_envelope
from kanso.errors import KansoError, PreconditionError, ValidationError
from kanso.forecast import runner as forecasts
from kanso.hyp import (
    HYPOTHESIS_FILE,
    PROGRAM_FILE,
    STRATEGY_FILE,
    Registration,
    check_tick_costs,
    host_resolution,
    host_room,
    host_sizing,
    hypothesis_dir,
    hypothesis_file,
    read_source,
    set_status,
    show,
    venue_models,
)
from kanso.hyp.registry import PAIRED
from kanso.hyp.registry import keep_rule as pinned_keep_rule
from kanso.nautilus import backtest, sizing
from kanso.research import forecasting as fc
from kanso.research import lanes, records
from kanso.research.keep import Against, compared, noise_floor
from kanso.research.keep import grew_by as lines_added
from kanso.research.keep import keep as keep_rule
from kanso.research.passages import BEGUN, RESEED_FROM, WITHOUT_TERMS, reseed_of, taken
from kanso.research.results import write_results
from kanso.schemas import (
    Card,
    CardStatus,
    GateResult,
    Hypothesis,
    RunRecord,
    StrategyFile,
    Tag,
    VenueModel,
    load_yaml,
    parse_duration,
    parse_yaml,
)
from kanso.schemas.run import Digest

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "BASELINE",
    "BASELINE_FAILED",
    "HEADROOM",
    "INPUTS",
    "MIN_CARD_BUDGET_S",
    "OverBudgetError",
    "Probe",
    "REDUNDANT",
    "RESEARCHABLE",
    "RESOURCES",
    "RUNNER_UP",
    "SAME_BOOK",
    "SAME_PROGRAM",
    "RedundantError",
    "Setup",
    "TakenError",
    "baseline_inputs",
    "begin",
    "card",
    "end",
    "mem_cap",
    "ongoing",
    "probe",
    "setup_of",
]

BASELINE: Final = "baseline"
"""The description the run's first card carries; every later one is the researcher's."""

MIN_CARD_BUDGET_S: Final = 60.0
"""No card budget is shorter than this, however fast the baseline was."""

HEADROOM: Final = 3.0
"""What a card is allowed over what the baseline needed, in time and in memory alike."""

RUNNER_UP: Final = "runner_up"
"""The status of a card of a turn that ran several which cleared the keep floor against the
best the turn began from while a sibling scored higher and was kept. Not a discard, which
says the change did not beat the best: this one did, against the best it was judged by, and
lost only to a card it was never compared with. Never a keep, since a turn keeps one."""

RESOURCES: Final = "resources"
"""The verdict a card killed for its memory or its clock carries, failed, beside the
integrity verdict: what killed it (`memory` or `budget`), the limit and what the card
reached, and how many cards its turn ran at once. Not a gate of the criteria library: a
card is judged by none of those once it is killed, and this says why."""

RESEARCHABLE: Final = frozenset({"classified", "researching", "candidate", "certified", "failed"})
"""The statuses a run may begin from: every one but a draft, which has no construct yet.

`failed` is here because a hypothesis carrying it was ended by a version of kanso that
ended one, and the queue now takes it back (`research/scheduler.py`). Leaving it out would
let such a hypothesis be queued and then refused at `begin`, which is a lane spinning
rather than a refusal anyone reads."""

CARDED: Final = "card"
ENDED: Final = "run_ended"
REDUNDANT: Final = "redundant"
"""The event a redundant card appends under the hypothesis id, and the status it carries:
the candidate held the same book as a strategy already judged under the pins, and scored
what that strategy scored. The event is what names the card it repeats and the two numbers
that agreed, which no column of `cards` holds."""

SAME_BOOK: Final = "same_book"
"""The event a card appends when it held a book already judged under the pins and earned
a number further than the noise floor from it.

It is no repeat — the two numbers deny it — so the card is an ordinary discard, nothing is
refused and the status is not this. What the event carries is the half the card cannot:
which book it matched and on how much of it. The argument for recording a repeat is the
corner it fills in and the record the next run reads, and that argument says nothing about
which way the number went, so it is made here too; the proposer is shown both kinds, and
told which is which, because the rule it is given — hold a book already measured and move
the number, and it is an experiment — cannot be applied by a model shown only the refusals.
Measured on the live workspace of 2026-09-18, 106 of 3,092 refusals were this rather than
a repeat, and each of them stores its own anchor, so a book re-trodden this way costs
roughly `ceil(spread / 2 x floor)` backtests before matching resumes."""

SAME_PROGRAM: Final = "same_program"
"""The event a card appends when it was judged on a stored run rather than a replay: its file
is one program with a strategy this runner already ran under the run's pins and the card's
reading (`_same_program`). It names that strategy's card and the wall its backtest took, which
is what this card did not spend; nothing in `cards` says the card ran no backtest."""


class RedundantError(PreconditionError):
    """The candidate's result is already known: it held what a judged strategy held and
    earned, within this hypothesis's noise floor, what that strategy earned.

    Raised after the card is recorded, not instead of recording it. The card is the
    measurement; this is the answer to whoever asked for another experiment and got none.
    """


class TakenError(PreconditionError):
    """The operator took the hypothesis out of this lane's hands: out of the queue before its
    run began (`research queue remove`), or by ending the run the lane was working
    (`research end`).

    Not a failure: nothing was wrong with the hypothesis or the lane, so a lane that meets
    it records nothing, owes the queue nothing and takes the next hypothesis at once.
    """


class OverBudgetError(PreconditionError):
    """The baseline was killed for its clock: it ran out of `[research] baseline_budget_s`."""


BASELINE_FAILED: Final = "baseline_failed"
"""The event kinds this module appends, all under the hypothesis id as subject."""

INPUTS: Final = "inputs"
"""The key a `baseline_failed` event of a baseline killed for its clock records what that
baseline ran on under (`baseline_inputs`)."""

RESEARCHING: Final = "researching"

_HOST_RUNS: dict[str, dict[str, CardRun]] = {}
"""Host-alone and benchmark runs, by run and then by what they were run on. The same host,
or the same hold, over the same data gives the same run for every card of a run, so each
is computed once and reused; `end` drops the run's entry, so a process that researches all
day holds one of each per live run."""

BENCHMARK_KEY: Final = "benchmark"
"""The cache entries a benchmark run is kept under, beside the host runs of `_HOST_RUNS`."""

Result = backtest.RunResult | forecasts.ForecastResult
"""What a card's run came back as: a backtest's, or a forecaster's answers."""

Request = backtest.RunRequest | forecasts.ForecastRequest
"""What a card asked its child for: a backtest, or a forecaster's answers."""


@dataclass(frozen=True)
class Setup:
    """Everything a card of this run needs that the run record does not carry.

    Rebuilt for each card from the run's *pinned* hypothesis rather than the workspace
    file, which is what makes `hypothesis.yaml` immutable within a run.
    """

    hyp: Hypothesis
    harness: Harness
    impl: Construct
    venue_model: VenueModel | None
    """The model every fill of a card is charged under; `None` for a forecast, which fills
    nothing."""
    capital: float
    folds: int
    period: str
    max_lines: int
    catalog: Path
    host_source: bytes | None = None
    host_modifiers: tuple[tuple[str, bytes, Mapping[str, Any]], ...] = field(default=())
    grains: tuple[str, ...] = ()
    sleeve_budget: float = 0.0
    sleeve_room: bool = False
    prefix: tuple[date, date] | None = None
    """The sessions a card is fed before the research window, resolved in the parent from
    the catalog as it stands when the card is built, so the child — which has no catalog —
    is handed a span rather than computing one; `None` for a hypothesis that declares no
    warmup. The run pins its snapshot, not this span: a `kanso data load` that adds a
    session inside the lookback between two cards moves the prefix by that day, and
    the certificate records the count it was warmed on, not the days."""
    extensions: tuple[tuple[str, str], ...] = ()
    """The workspace extensions imported while the setup was built, each by its directory
    and module name: what a card child imports before it unpickles the points it is handed,
    so a custom type an extension registers is one it can read (`kanso.ext.imported`)."""
    forecasting: fc.Forecasting | None = None
    """A forecast's panel and the reference its cards are scored against, struck once for the
    run (`kanso.research.forecasting`); `None` for a construct evaluated on a backtest."""

    @property
    def window(self) -> tuple[date, date]:
        """The research window: the only window a card is ever run over."""
        research = self.hyp.windows.research
        return research.start, research.end

    @property
    def construct(self) -> str:
        return self.harness.construct

    @property
    def hourly(self) -> bool:
        """Whether a card's signature reads what a day held by the hour: for a hypothesis
        held under a day, whose candidates hold the same names on the same days and differ
        in when (`records.signature`). The horizon is pinned with the file, so the books this
        kanso stores under one set of pins are all read one way."""
        return parse_duration(self.hyp.horizon, "horizon") < timedelta(days=1)

    @property
    def measured_under(self) -> str:
        """A digest of what a card's number depends on and the run's pins do not carry.

        A signature is selected by four pins — the hypothesis id and file, the snapshot
        and the criteria version — on the premise that two runs under them ask the same
        question of the same data. That is a premise about the *book*, and it is exactly
        true of one. The number beside the book is also `[research] capital`, the balance
        the harness starts with; `folds`, how many walk-forward folds the objective is
        averaged over; `return_period`, the period its returns are struck on; the venue
        model each fill is charged under, which `[research] broker` and `portfolio.yaml`
        resolve together with the hypothesis's own costs; and, for an attached construct,
        the version of the host the card is differenced against. The first three are
        `kanso.toml` keys and the fourth is resolved from `kanso.toml` and
        `portfolio.yaml`, all of them files an operator may edit between two cards; the
        last is a per-run pin; and not one of them moves a hypothesis file, a snapshot id
        or a package version. So the stored number carries this beside itself, and a row
        measured under another reading is no anchor: `records.matched_book`.

        Three more are resolved rather than declared, and each moves a number with every
        pin and every `kanso.toml` key standing still.

        `sleeve_budget` is what the run sizes to, and it reaches every fill as
        `RunRequest.sleeve_budget`. For an attached construct it is the host's budget read
        from the host's *currently registered* hypothesis (`_sleeve_budget` →
        `hyp.registry.host_sizing`), and re-registering that file with another budget
        composes no host version, so the host version above does not cover it. `sleeve_room`,
        whether that rule states `cap: room`, is read the same way and digested beside the
        budget only where it is set, so a setup without the cap digests as it always did.
        `grains`, the bar sizes the run loads, is the host's registered resolution beside the
        sleeve's own and moves by the same edit.

        `prefix` is the warmup sessions a card is fed before the window, and `Setup` is
        rebuilt for every card, so it is resolved from the catalog again for every card:
        `backtest.warmup_prefix` takes the last N distinct sessions it finds — days of a
        name's market it printed on while the market was open, dated below a bar of a day on
        the market's own clock — and a `kanso data load` that adds one inside the lookback
        moves the prefix by that day between two cards of one run. `_benchmark_run` keys its
        cache on the snapshot and the prefix together, which is this package's own statement
        that the prefix is part of what a card's data is.

        The claim is completeness against this dataclass, not against the world. Every
        field of `Setup` is either digested here or moves no number, and
        `tests/research/test_loop.py::test_every_field_of_a_setup_is_a_reading_or_is_not`
        fails on a field that is neither. `hyp`, `harness`, `impl`, `host_source` and
        `host_modifiers` are pinned already — the hypothesis file by its sha, this package
        by the criteria version, the host's bytes by its version; `max_lines` is the keep
        rule's line budget and no term of a metric; `catalog` is a path, and so are the
        `extensions` a card imports its data's classes from. What this cannot
        carry is data. It fixes the *span* a card warms on and never the bars the catalog
        holds inside it: those are the snapshot's business, a run pins one at `begin` and
        holds it for its life, and a load that rewrites a day inside a span whose ends do
        not move is a pin gone stale rather than a second reading.

        `[research] account` and `currency` reach a card's number as a layer of the venue
        model — `hyp.validate.venue_models` resolves them beneath the broker's declaration
        and the operator's `venues.<MIC>` override — so the venue model digested above
        carries them. Nothing else `[research]` declares reaches it. `annualisation` looks
        as though it would and does not: no objective is passed one, which
        `tests/research/test_loop.py::test_the_settings_the_digest_leaves_out_move_no_number`
        measures by changing it and reading back the same metric. Wiring it is what makes
        that test fail, and it belongs here on the same day.

        A forecast's number reads none of the trading terms: it is digested from its forecast
        block, its panel and the panel's builder, its reference, the calendar its decision
        instants were read off, its folds, and the numpy, Python and platform its answers are
        computed and scored on (`kanso.research.forecasting.measured_under`).
        """
        digest = sha256()
        if self.forecasting is not None:
            digest.update(
                json.dumps(
                    fc.measured_under(self.forecasting, self.hyp, self.folds), sort_keys=True
                ).encode("utf-8")
            )
            return digest.hexdigest()[:12]
        assert self.venue_model is not None  # every setup but a forecast's charges its fills
        measured: tuple[object, ...] = (
            self.capital,
            self.folds,
            self.period,
            self.venue_model.model_dump(mode="json"),
            None if self.harness.host is None else self.harness.host.version,
            [self.sleeve_budget, "room"] if self.sleeve_room else self.sleeve_budget,
            self.grains,
            None if self.prefix is None else [day.isoformat() for day in self.prefix],
        )
        # No `default=`: a field this cannot serialise must raise here rather than be
        # digested as a repr, which for an object without one carries an address and
        # would give the same card two readings in two processes.
        digest.update(json.dumps(measured, sort_keys=True).encode("utf-8"))
        return digest.hexdigest()[:12]


# --- setting a run up --------------------------------------------------------


def _registered_sha(store: StateStore, hyp_id: str) -> str | None:
    """The sha of the `hypothesis.yaml` the registry holds for `hyp_id` now, read off its row
    alone: `begin` asks it in the write that records a run, where the workspace file is not
    what is being compared."""
    row = store.connection.execute(
        "SELECT hypothesis_sha FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return None if row is None else cast("str | None", row["hypothesis_sha"])


def _pinned(ws: Workspace, store: StateStore, run: RunRecord) -> Hypothesis:
    """The hypothesis this run was pinned to, parsed from the blob it stored."""
    text = store.get_blob(run.hypothesis_sha).decode("utf-8")
    return parse_yaml(Hypothesis, text, f"{run.dir}/{HYPOTHESIS_FILE}")


def _one_venue_model(models: Mapping[str, VenueModel]) -> VenueModel:
    """The one model this run is costed with, refusing a universe that needs two.

    The runner applies one cost model to every fill of a card, so venues that resolve to
    different models cannot share a card: the number would be a mixture nothing records.
    """
    chosen = models[sorted(models)[0]]
    shape = chosen.model_dump(exclude={"venue", "origins"})
    disagree = sorted(
        venue
        for venue, model in models.items()
        if model.model_dump(exclude={"venue", "origins"}) != shape
    )
    if disagree:
        raise ValidationError(
            f"venues: {', '.join(disagree)} resolve to a different trading model than "
            f"{chosen.venue}, and one card is costed with one model",
            remedy="give the venues the same model in portfolio.yaml, or split the universe",
        )
    return chosen


def _host(ws: Workspace, hyp: Hypothesis) -> StrategyFile | None:
    """The certified host strategy a relative construct attaches to, when it names one."""
    ref = hyp.construct
    if ref is None or ref.host is None:
        return None
    path = ws.path("strategies", ref.host, "strategy.yaml")
    if not path.is_file():
        raise PreconditionError(
            f"construct.host: {ref.host!r} is not a composed strategy of this workspace",
            remedy="certify and compose the host sleeve before researching against it",
        )
    return load_yaml(StrategyFile, path)


def _host_sources(
    store: StateStore, host: HostRef
) -> tuple[bytes, tuple[tuple[str, bytes, Mapping[str, Any]], ...]]:
    """The host version's own sleeve bytes and the constructs already attached to it."""
    sleeve = _blob(store, host.sleeve.strategy_sha, f"the sleeve of {host.strategy_id}")
    attached = tuple(
        (
            ref.construct,
            _blob(store, ref.strategy_sha, f"the {ref.construct} attached to {host.strategy_id}"),
            dict(ref.params or {}),
        )
        for ref in host.attached
    )
    return sleeve, attached


def _blob(store: StateStore, sha: str, what: str) -> bytes:
    if not store.has_blob(sha):
        raise PreconditionError(
            f"{what} is recorded under {sha[:7]}, and this workspace holds no such bytes",
            remedy="restore the state store this strategy was certified in",
        )
    return store.get_blob(sha)


def _setup(
    ws: Workspace,
    store: StateStore,
    hyp: Hypothesis,
    version: int | None = None,
    forecasting: fc.Forecasting | None = None,
) -> Setup:
    """The construct's harness, the venue model and the run's numeric settings.

    `version` is the host version the run is pinned to, so every card of a run differences
    against the same host however often the host is re-certified while the run is open.

    The venue model is built from the definitions the card is priced under — the ones the
    store holds, which its snapshot pins — so neither a run's start nor any of its cards
    asks a reference adapter about an instrument the store defines: lanes starting together
    would otherwise each ask the vendor for every instrument at once, and be throttled out
    of their runs. Nothing is recorded, because a definition written here would move the
    store under that pin; only `kanso data instruments resolve` writes the store.

    Refused where the card gates carry values `[research] folds` no longer admits
    (`_refuse_unadmitted`), so no card is scored under folds its gates' ranges exclude.

    A forecast's setup is `forecasting`, its run's panel and reference: no venue model, no
    host, no grains and no warmup prefix, since a forecaster's child is sent the panel's rows
    and fills nothing.
    """
    ref = hyp.construct
    if ref is None:
        raise PreconditionError(
            f"{hyp.id} is not classified, so there is no construct to research it as",
            remedy=f"run `kanso classify {hyp.id}`",
        )
    extensions = ext.imported(ws)
    impl = construct_for(ref.id, ws)
    harness = impl.harness(hyp, _host(ws, hyp), version=version)
    research = ws.config.research
    if forecasting is not None:
        _refuse_unadmitted(ws, hyp, research.folds)
        return Setup(
            hyp=hyp,
            harness=harness,
            impl=impl,
            venue_model=None,
            capital=research.capital,
            folds=research.folds,
            period=research.return_period,
            max_lines=research.max_lines_per_keep,
            catalog=catalog_path(ws),
            extensions=extensions,
            forecasting=forecasting,
        )
    instruments = run_definitions(ws, hyp.universe, hyp.windows.research.start)
    model = _one_venue_model(venue_models(ws, hyp, instruments))
    _refuse_unadmitted(ws, hyp, research.folds)
    host_source: bytes | None = None
    modifiers: tuple[tuple[str, bytes, Mapping[str, Any]], ...] = ()
    if harness.host is not None:
        host_source, modifiers = _host_sources(store, harness.host)
    catalog = catalog_path(ws)
    grains = backtest.grains_of(hyp, host_resolution(ws, store, harness.host))
    window = (hyp.windows.research.start, hyp.windows.research.end)
    return Setup(
        hyp=hyp,
        harness=harness,
        impl=impl,
        venue_model=model,
        capital=hyp.capital or research.capital,
        folds=research.folds,
        period=research.return_period,
        max_lines=research.max_lines_per_keep,
        catalog=catalog,
        host_source=host_source,
        host_modifiers=modifiers,
        grains=grains,
        sleeve_budget=_sleeve_budget(ws, store, hyp, harness.host),
        sleeve_room=_sleeve_room(ws, store, hyp, harness.host),
        prefix=backtest.warmup_prefix(hyp, window, catalog, grains),
        extensions=extensions,
    )


def _refuse_unadmitted(ws: Workspace, hyp: Hypothesis, folds: int) -> None:
    """Refuse card gates whose values a range that scales with `folds` does not admit.

    A card gate's range can scale with `[research] folds` — `positive_folds` counts to it —
    and `kanso hyp validate` checked the file under the folds of its day. Lowered beneath a
    registered count, every card would fail that gate with every fold positive: each one a
    discard, the run never keeping, and nothing saying why. So the card gates are held to
    those ranges here, under the folds every card of the run is set up and scored in, as
    `cert plan` holds a pinned plan to the folds it would run at. Only to those
    (`check_folds`): the rest of what `hyp validate` asks is the file's own and did not move
    under the pin, and a toolbox rule made since it was pinned is the next registration's to
    hold it to.
    """
    items = toolbox()
    problems = [
        f"{ref.id}.{problem}"
        for ref in hyp.card_gates
        if ref.id in items
        for problem in check_folds(items[ref.id], ref.params, hyp, folds)
    ]
    if not problems:
        return
    path = hypothesis_file(ws, hyp.id).relative_to(ws.root)
    raise ValidationError(
        f"{hyp.id} is pinned with card gates `[research] folds` {folds} does not admit: "
        + "; ".join(problems),
        remedy="set `[research] folds` in kanso.toml back to the folds they were chosen under, "
        f"or change them in {path} until `kanso hyp validate {path}` passes and re-pin it with "
        f"`kanso hyp add {path}`",
    )


def setup_of(ws: Workspace, store: StateStore, run: RunRecord) -> Setup:
    """The setup every card of `run` is judged under: its pinned `hypothesis.yaml`, parsed
    from the blob it stored, at the host version it pinned.

    The one way a card, a turn of cards and a probe set themselves up, so the three cannot
    read one run two ways. Refused, as `_setup` refuses, when the pins can no longer be set
    up: a host that is gone, venues that resolve to two models, a definition missing — and,
    for a forecast, a panel the catalog no longer builds as the run's reference was struck
    on (`kanso.research.forecasting.of_run`).

    The extensions and the adapters are imported first, because a forecast's panel is built
    here and a run resumed in another process — a card asked for by hand, a lane started
    again — has imported neither when its panel names a signal's type.
    """
    hyp = _pinned(ws, store, run)
    ext.imported(ws)
    found = (
        None if hyp.forecast is None else fc.of_run(ws, store, run, hyp, ws.config.research.folds)
    )
    return _setup(ws, store, hyp, run.host_version, found)


def _sleeve_budget(
    ws: Workspace, store: StateStore, hyp: Hypothesis, host: HostRef | None
) -> float:
    """What the sleeve of this run sizes to: its own rule, or its host's when attached."""
    if host is not None:
        return host_sizing(ws, store, host)
    return 0.0 if hyp.sizing is None else hyp.sizing.budget


def _sleeve_room(ws: Workspace, store: StateStore, hyp: Hypothesis, host: HostRef | None) -> bool:
    """Whether the sleeve of this run caps its entries to the room: its own rule's `cap`, or
    its host's when attached."""
    if host is not None:
        return host_room(ws, store, host)
    return hyp.sizing is not None and hyp.sizing.cap == "room"


# --- running one backtest ----------------------------------------------------


def _request(
    setup: Setup,
    source: bytes,
    snapshot_id: str,
    *,
    budget_s: float | None,
    mem_cap_gb: float | None,
    host_only: bool = False,
) -> backtest.RunRequest:
    """The backtest this card asks for: the sleeve, or the host with this modifier on it."""
    attached: Sequence[tuple[str, bytes, Mapping[str, Any]]] = ()
    version_source = version_hyp = None
    if setup.host_source is None:
        strategy = source
    else:
        strategy = setup.host_source
        host = setup.harness.host
        assert host is not None
        version_source, version_hyp = host.sleeve_file, host.sleeve.hyp_id
        params = dict((setup.hyp.construct.params if setup.hyp.construct else None) or {})
        params.update(sizing.config_fields(setup.hyp.sizing))
        attached = (
            setup.host_modifiers
            if host_only
            else (*setup.host_modifiers, (setup.construct, source, params))
        )
    return backtest.RunRequest(
        hyp=setup.hyp,
        strategy_source=strategy,
        window=setup.window,
        snapshot_id=snapshot_id,
        venue_model=_charged(setup).model_dump(),
        capital=setup.capital,
        modifiers=attached,
        budget_s=budget_s,
        mem_cap_gb=mem_cap_gb,
        period=setup.period,
        grains=setup.grains,
        sleeve_budget=setup.sleeve_budget,
        sleeve_room=setup.sleeve_room,
        prefix=setup.prefix,
        version_source=version_source,
        version_hyp=version_hyp,
    )


def _charged(setup: Setup) -> VenueModel:
    """The venue model a backtest's fills are charged under: every setup but a forecast's
    has one, and a forecast runs no backtest."""
    assert setup.venue_model is not None
    return setup.venue_model


def _forecast_request(
    setup: Setup,
    source: bytes,
    snapshot_id: str,
    *,
    budget_s: float | None,
    mem_cap_gb: float | None,
) -> forecasts.ForecastRequest:
    """The answers a forecast's card asks for: `source` over the run's panel, against its
    reference, under the card's bounds."""
    assert setup.forecasting is not None
    return fc.request(
        setup.hyp,
        setup.forecasting,
        source,
        snapshot_id,
        budget_s=budget_s,
        mem_cap_gb=mem_cap_gb,
    )


def _warmup_spans(setup: Setup) -> tuple[tuple[date, date], ...]:
    """The sessions both windows warm on, resolved now so the snapshot pinned covers them.

    A run's cards are fed the research prefix, and the certification that judges the run's
    best is fed the certification one; a snapshot that pins neither would refuse the card
    or the certificate at data load, so both are resolved before the snapshot is chosen.
    Empty for a hypothesis that declares no warmup.
    """
    certification = setup.hyp.windows.certification
    spans = (
        setup.prefix,
        backtest.warmup_prefix(
            setup.hyp, (certification.start, certification.end), setup.catalog, setup.grains
        ),
    )
    return tuple(span for span in spans if span is not None)


def _host_run(
    setup: Setup,
    *,
    snapshot_id: str,
    budget_s: float,
    directory: Path,
    cache: dict[str, CardRun],
) -> CardRun | None:
    """The host-alone run a relative objective differences against, computed once.

    Computed before the card it serves — including before the baseline — so a host that
    does not run is reported as a host that does not run rather than as a failed card, with
    the remedy its failure named when kanso raised it with one — the host's own, for a version
    whose `Config` gives `bar_resolution` a default (`backtest._sleeve`) — and otherwise to
    re-certify the host or attach elsewhere.
    """
    host = setup.harness.host
    if not setup.harness.relative or host is None:
        return None

    def compute(ref: HostRef) -> CardRun:
        request = _request(
            setup,
            b"",
            snapshot_id,
            budget_s=budget_s,
            mem_cap_gb=None,
            host_only=True,
        )
        result = backtest.run_subprocess(request, setup.catalog, directory, setup.extensions)
        if result.refused is not None:
            raise PreconditionError(
                f"host: {ref.strategy_id} version {ref.version} did not run over the research "
                f"window (sizing refused {result.refused.rule} at {result.refused.instrument_id}: "
                f"{result.refused.why}), so there is nothing to measure against",
                remedy="re-certify the host under its sizing rule, or attach this construct "
                "to another one",
            )
        if result.crashed:
            raise PreconditionError(
                f"host: {ref.strategy_id} version {ref.version} did not run over the research "
                f"window ({result.reason}: {result.traceback_tail or 'no output'}), so there is "
                "nothing to measure against",
                remedy=result.remedy
                or "re-certify the host, or attach this construct to another one",
            )
        return result.run

    return setup.impl.host_run(host, snapshot_id, compute, cache)


def _benchmark_run(
    setup: Setup, *, snapshot_id: str, directory: Path, cache: dict[str, CardRun]
) -> CardRun | None:
    """The hold a benchmark objective differences against, computed once per run.

    Its request is the card's with only the strategy replaced — the same snapshot, warmup
    prefix, money and grains — and it runs over the research window in a child of the lane,
    streamed to it a chunk at a time exactly as a card's window is
    (`backtest.run_subprocess`), so what a whole window of the hold costs goes when the child
    exits rather than staying with a process that researches all day. Like the baseline it
    has no memory cap, because it is what the cards are measured against, and unlike the
    baseline no wall time either: `backtest.benchmark` takes both bounds off its request.
    A window the catalog cannot give is refused while it is read, as a card's is, and a hold
    that does not run in its child is a refusal naming why (`_no_hold`). Keyed by the
    snapshot and the prefix, because those are what a card's data is; `None` for an
    objective that measures no benchmark.
    """
    if not measures_benchmark(setup.hyp):
        return None
    key = f"{BENCHMARK_KEY}@{snapshot_id}@{setup.prefix}"
    if key not in cache:
        request = _request(setup, b"", snapshot_id, budget_s=None, mem_cap_gb=None)
        held = backtest.run_subprocess(
            backtest.benchmark(request), setup.catalog, directory, setup.extensions
        )
        refused = held.refused
        if refused is not None:
            raise _no_hold(
                setup,
                f"sizing refused {refused.rule} at {refused.instrument_id}: {refused.why}",
                f"declare a `sizing` rule a hold of the first leg can take, then run "
                f"`kanso hyp add hypotheses/{setup.hyp.id}/hypothesis.yaml`",
            )
        if held.crashed:
            raise _no_hold(
                setup, f"{held.reason}: {held.traceback_tail or 'no output'}", held.remedy
            )
        cache[key] = held.run
    return cache[key]


def _beside(
    setup: Setup, snapshot_id: str, budget_s: float, directory: Path, cache: dict[str, CardRun]
) -> tuple[CardRun | None, CardRun | None]:
    """The host-alone run and then the benchmark run a card is scored beside (`_host_run`,
    `_benchmark_run`), each computed once per `cache`; neither for a forecast, which is
    scored against its reference alone."""
    if setup.forecasting is not None:
        return None, None
    return (
        _host_run(
            setup, snapshot_id=snapshot_id, budget_s=budget_s, directory=directory, cache=cache
        ),
        _benchmark_run(setup, snapshot_id=snapshot_id, directory=directory, cache=cache),
    )


def _no_hold(setup: Setup, why: str, remedy: str | None = None) -> PreconditionError:
    """Why a run has no benchmark to measure against: its hold did not run.

    The remedy is the rule's when a sizing rule refused the hold, the one the failure named
    when kanso raised it with one, and otherwise `kanso doctor` — never an edit to
    `strategy.py`: the hold is kanso's own sleeve, so a hold that did not run is not the
    strategy's to fix.
    """
    return PreconditionError(
        f"benchmark: the hold of {setup.hyp.id}'s first leg did not run over the research "
        f"window ({why}), so there is nothing to measure against",
        remedy=remedy or "run `kanso doctor`",
    )


def mem_cap(ws: Workspace, run: RunRecord, *, slots: int = 1) -> float:
    """What a card of this run may hold resident: the lane's share, never below the floor.

    `slots` is how many cards of this turn run at once. The share is divided across them,
    so a batch of three is killed at a third of what one card of the lane would be. A
    child that crosses its own third is a crash of that slot; its siblings are not.

    A stall's certification is one child and keeps the undivided lane share: the lane is
    not also running the turn's other cards (`kanso.certify.child`). The floor is three
    times what the baseline actually needed, so a run whose own
    starting point is heavier than the lane plan expected still gets cards rather than a
    string of kills. The lane's share is `[env] mem_per_lane_gb` where one is declared,
    which is the only way this threshold falls under the plan's own 4 GB floor
    (`docs/workspace.md`, `envelope.yaml`).

    No card is held to less than the floor, one at a time or several, so a width whose
    part of the share falls under it is refused rather than run, with the widest turn the
    share funds and the share the width needs as the remedy. A child of a dense tick
    window holds about 0.4 GB (`backtest.CHUNK_POINTS`), and before this 0.18.0 divided a
    2.5 GB share across seven cards to 0.36 GB each, under what any of them needs.
    """
    floor = HEADROOM * run.baseline_peak_mem_gb
    envelope = read_envelope(ws)
    share = floor if envelope is None else max(envelope.plan.mem_per_lane_gb, floor)
    width = max(1, slots)
    if round(share / width, 6) < round(floor, 6):
        funded = max(1, int(round(share / floor, 6)))
        needed = math.ceil(round(width * floor * 100, 6)) / 100
        raise PreconditionError(
            f"memory: {run.hyp_id}'s lane share of {share:.2f} GB across {width} cards a turn "
            f"is {share / width:.2f} GB a card, under the {floor:.2f} GB no card of this run is "
            f"held to less than — {HEADROOM:g} times the {run.baseline_peak_mem_gb:.2f} GB its "
            "baseline needed — so a card doing what the baseline did could be killed for it",
            remedy=f"set `[research] cards_per_turn = {funded}` in kanso.toml, or declare "
            f"`[env] mem_per_lane_gb = {needed:.2f}` and run `kanso env detect`",
        )
    return share / width


def _killed(result: Result, request: Request, slots: int = 1) -> list[GateResult]:
    """The failed `RESOURCES` verdict of a card the runner killed for its memory or its
    clock, or nothing for any other card."""
    if result.reason == backtest.MEMORY:
        limit = {
            "cap_gb": round(request.mem_cap_gb or 0.0, 3),
            "peak_gb": round(result.peak_mem_gb, 3),
        }
    elif result.reason == backtest.BUDGET:
        limit = {"budget_s": round(request.budget_s or 0.0, 1), "wall_s": round(result.wall_s, 1)}
    else:
        return []
    return [verdict(RESOURCES, False, {"killed": result.reason, **limit, "slots": slots})]


# --- judging one card --------------------------------------------------------


def _context(
    setup: Setup,
    run: RunRecord,
    card_run: CardRun,
    *,
    host_run: CardRun | None,
    strategy_sha: str,
    directory: Path,
    params: Mapping[str, Any] | None = None,
    benchmark_run: CardRun | None = None,
    trials: int = 1,
    prior_trials: int = 0,
    forecast: ForecastReading | None = None,
) -> GateContext:
    """What a card gate is handed. A forecast's run slot holds the empty run that stands for
    its window (`ForecastRun.card`) and its answers are `forecast`, read beside the reference
    they are scored against, so `forecast_calibration` and `horizon_floor` judge them."""
    return GateContext(
        hyp=setup.hyp,
        construct=setup.construct,
        stage="card",
        params=dict(params or {}),
        window=setup.window,
        run=card_run,
        host_run=host_run,
        benchmark_run=benchmark_run,
        research_folds=setup.folds,
        snapshot_id=run.snapshot_id,
        strategy_sha=strategy_sha,
        lane_dir=directory,
        pinned={HYPOTHESIS_FILE: run.hypothesis_sha, PROGRAM_FILE: run.program_sha},
        trials=trials,
        prior_trials=prior_trials,
        forecast=forecast,
        research_forecast=forecast,
    )


def _empty_run(setup: Setup) -> CardRun:
    """A run over the research window that measured nothing: what a static failure gets, and
    what a forecast's card gates are handed in the run slot, charged under no venue model."""
    if setup.venue_model is None:
        return CardRun(
            window=setup.window,
            period=setup.period,
            period_ends_ns=(),
            returns=(),
            equity=(),
            trades=(),
            fills=(),
            capital=setup.capital,
            currency="",
            venue_model={},
        )
    return CardRun(
        window=setup.window,
        period=setup.period,
        period_ends_ns=(),
        returns=(),
        equity=(),
        trades=(),
        fills=(),
        capital=setup.capital,
        currency=setup.venue_model.currency,
        venue_model=setup.venue_model.model_dump(),
    )


def _integrity(setup: Setup, run: RunRecord, strategy_sha: str, directory: Path) -> GateResult:
    """The static half of `strategy_integrity`, evaluated before anything runs."""
    ctx = _context(
        setup,
        run,
        _empty_run(setup),
        host_run=None,
        strategy_sha=strategy_sha,
        directory=directory,
    )
    return strategy_integrity.evaluate(ctx)


def _constraints(
    setup: Setup,
    run: RunRecord,
    card_run: CardRun | ForecastRun,
    *,
    host_run: CardRun | None,
    strategy_sha: str,
    directory: Path,
    benchmark_run: CardRun | None = None,
    trials: int,
    prior_trials: int,
) -> list[GateResult]:
    """Every card-stage gate the classification chose, apart from the one already run.

    `trials` is the search this card is one draw of: the hypothesis's cards that ran to a
    result and acted before it, this one, and the `prior_trials` its family declares tried
    outside kanso (`kanso.research.records.prior_trials`). A forecast's answers are handed
    to each gate beside the reference they are scored against.
    """
    registry = gates()
    results: list[GateResult] = []
    reading: ForecastReading | None = None
    if isinstance(card_run, ForecastRun):
        assert setup.forecasting is not None
        reading = ForecastReading(card_run, setup.forecasting.reference)
        card_run = card_run.card()
    for ref in setup.hyp.card_gates:
        if ref.id == strategy_integrity.id:
            continue
        ctx = _context(
            setup,
            run,
            card_run,
            host_run=host_run,
            strategy_sha=strategy_sha,
            directory=directory,
            params=ref.params,
            benchmark_run=benchmark_run,
            trials=trials,
            prior_trials=prior_trials,
            forecast=reading,
        )
        results.append(registry[ref.id].evaluate(ctx))
    return results


def _measure(
    setup: Setup,
    card_run: CardRun | ForecastRun,
    host_run: CardRun | None,
    benchmark_run: CardRun | None = None,
) -> records.Measurement:
    """What a card is scored from: the objective, the folds and the runs it reads, under the
    criteria version of the kanso scoring it now.

    Its `compute` is the objective over the run's folds and the error of that mean, which is
    the card's metric; the card keeps it whole (`records.record_measurement`), so the number
    and what it was computed from are one object and cannot be stored apart.
    """
    ref = setup.hyp.objective
    if ref is None:  # pragma: no cover - a classified hypothesis always carries one
        raise PreconditionError(
            f"{setup.hyp.id} names no objective, so a card of it is scored on nothing",
            remedy=f"run `kanso classify {setup.hyp.id}`",
        )
    return records.Measurement(
        ref,
        setup.folds,
        card_run,
        host_run,
        benchmark_run,
        criteria_version=criteria_version(),
        reference=None if setup.forecasting is None else setup.forecasting.reference,
    )


def _held(setup: Setup, card_run: CardRun | ForecastRun) -> records.Signature:
    """What a card held, for the redundancy check: a backtest's book (`records.signature`), or
    a forecast's answers at its scored origins (`kanso.research.forecasting.signature`)."""
    if isinstance(card_run, ForecastRun):
        assert setup.forecasting is not None
        return fc.signature(card_run, setup.forecasting.reference.days)
    return records.signature(card_run, setup.hourly)


def _acted(result: Result) -> tuple[int, int]:
    """The trades a card's run made and the scored origins it answered: a backtest makes
    trades and answers none, a forecaster answers and makes none."""
    if isinstance(result, forecasts.ForecastResult):
        return 0, fc.answered(result.run)
    return len(result.run.trades), 0


def _digest(setup: Setup, result: Result) -> Digest:
    """What a card's trades or answers did."""
    if isinstance(result, forecasts.ForecastResult):
        assert setup.forecasting is not None
        return fc.digest_of(result.run, setup.forecasting.reference, setup.hyp)
    return digest_of(result.run, result.intents, result.firsts_ns, result.commands)


def _grew_by(store: StateStore, run: RunRecord, source: bytes) -> int:
    """The lines this candidate adds to the file the run is currently climbing from."""
    return lines_added(source, store.get_blob(run.best_sha or run.base_sha))


def _against(
    store: StateStore,
    run: RunRecord,
    measured: records.Measurement,
    metric: float,
    se: float,
) -> Against | None:
    """What a card is compared with the run's best on (`keep.compared`), or `None` before
    the run's first keep: the best's measurement read from the store, and the keep rule the
    hypothesis was pinned under (`kanso.hyp.registry.keep_rule`)."""
    if run.best_sha is None or run.best_metric is None:
        return None
    return compared(
        run.best_sha,
        run.best_metric,
        records.best_measurement(store, run),
        measured,
        metric,
        se,
        floored=pinned_keep_rule(store, run.hyp_id) != PAIRED,
    )


def _keeps(
    setup: Setup,
    store: StateStore,
    run: RunRecord,
    source: bytes,
    against: Against | None,
) -> bool:
    """Whether a card whose constraints all passed beats the run's best by the keep rule."""
    ref = setup.hyp.objective
    if ref is None:  # pragma: no cover - a classified hypothesis always carries one
        return False
    return keep_rule(against, ref.params, _grew_by(store, run, source), setup.max_lines)


def _record(
    ws: Workspace,
    store: StateStore,
    setup: Setup,
    run: RunRecord,
    *,
    strategy_sha: str,
    source: bytes,
    desc: str,
    status: CardStatus,
    metric: float,
    se: float,
    n_trades: int,
    wall_s: float,
    peak_mem_gb: float,
    n_trials: int,
    gate_results: Sequence[GateResult],
    crash_tail: str | None,
    directory: Path,
    tags: Sequence[Tag] = (),
    restore_all: bool = False,
    digest: Digest | None = None,
    n_forecasts: int = 0,
    measured_sha: str | None = None,
    against: Against | None = None,
    runner: str | None = None,
    reused: records.Stored | None = None,
    slots: int = 1,
) -> Card:
    """Write the card, then move `best` or restore the lane copy, then render the log.

    The workspace `strategy.py` is the hypothesis's champion, so a keep writes it only
    when the hypothesis's best is now these bytes: a keep that moved no more than its
    run's best — a re-seeded run's baseline, a lesser keep under new pins — leaves it.
    `against` is what the keep rule compared the card with, which the `card` event carries
    as `keep` for every card the rule was asked of with a best to beat.

    `runner` is the runner that replayed the card (`rerun.runner`), recorded beside the card
    when it ran to a result and its file is a program (`records.record_runner`), so a later
    card of that program may be judged on its run; `None` where no runner can vouch for it.
    `reused` is the replayed card whose stored run this card was judged on instead
    (`_same_program`): such a card records no runner, appends a `same_program` event naming
    that card, and strikes the run's card budget, when it is the run's first card that
    acted, from that card's backtest as a child of a turn running `slots` children at once
    would have taken it —
    its own wall is a lookup's. `n_forecasts` is the scored origins a forecast's card
    answered, and a card acted when it traded or answered one.
    """
    made = Card(
        run_id=run.run_id,
        lane=run.lane,
        strategy_sha=strategy_sha,
        metric=metric,
        metric_se=se,
        n_trials=n_trials,
        n_trades=n_trades,
        n_forecasts=n_forecasts,
        wall_s=wall_s,
        peak_mem_gb=peak_mem_gb,
        status=status,
        desc=desc,
        tags=list(tags),
        gate_results=list(gate_results),
        crash_tail=crash_tail,
        venue_model=setup.venue_model,
        created_at=records.now(),
        digest=digest,
        measured_sha=measured_sha,
    )
    card_id = records.record_card(store, run, made)
    struck = wall_s if reused is None else reused.single_wall_s * max(1, slots)
    if n_trades > 0 or n_forecasts > 0:
        records.strike_budget(store, run, strategy_sha, _budget(struck))
    program = None if runner is None or measured_sha is None else _program(setup, source)
    if reused is None and runner is not None and program is not None:
        records.record_runner(
            store,
            run,
            card_id,
            program=program,
            measured=setup.measured_under,
            runner=runner,
            slots=max(1, slots),
        )
    if status == "keep":
        records.set_best(store, run, strategy_sha, metric)
        if records.best_of(store, run.hyp_id)[0] == strategy_sha:
            lanes.write_atomic(hypothesis_dir(ws, run.hyp_id) / STRATEGY_FILE, source)
    else:
        restored = {STRATEGY_FILE: run.best_sha or run.base_sha}
        if restore_all:
            restored[HYPOTHESIS_FILE] = run.hypothesis_sha
            restored[PROGRAM_FILE] = run.program_sha
        lanes.restore(store, directory, restored)
    write_results(ws, store, run.hyp_id)
    carded: dict[str, object] = {
        "run_id": run.run_id,
        "sha": strategy_sha[:7],
        "status": status,
        "metric": metric,
    }
    if against is not None:
        carded["keep"] = against.payload()
    store.event(CARDED, run.hyp_id, carded)
    if reused is not None:
        _same_program_event(store, run, strategy_sha, reused)
    return made


def _judge(
    ws: Workspace,
    store: StateStore,
    setup: Setup,
    run: RunRecord,
    *,
    strategy_sha: str,
    source: bytes,
    desc: str,
    integrity: GateResult,
    result: Result,
    host_run: CardRun | None,
    directory: Path,
    tags: Sequence[Tag] = (),
    baseline: bool = False,
    benchmark_run: CardRun | None = None,
    request: Request | None = None,
    runner: str | None = None,
    reused: records.Stored | None = None,
) -> Card:
    """Steps 3 to 5: the constraints, the keep rule, the redundancy check and the record.

    `baseline` exempts the run's first card from the redundancy check and nothing else.
    `runner` is the runner that built `result`, and `reused` the replayed card whose stored
    run `result` is, for a card judged without a backtest, which carries that card's digest
    (`_record`, `_same_program`).
    The signature is taken and the card is written whatever the check says: a candidate
    that ran is a card, and the check decides which status it carries and whether the
    caller is refused, never whether there is a record. The measurement comes before the
    check, which is what lets the check ask whether the result repeats as well as whether
    the book does; the signature is stored with that measurement, so the next candidate is
    compared against both.
    """
    record = partial(
        _record,
        ws,
        store,
        setup,
        run,
        strategy_sha=strategy_sha,
        source=source,
        desc=desc,
        wall_s=result.wall_s,
        peak_mem_gb=result.peak_mem_gb,
        n_trials=records.n_trials(store, run.hyp_id) + 1,
        directory=directory,
        tags=tags,
    )
    refused = result.refused if isinstance(result, backtest.RunResult) else None
    if refused is not None:
        return record(
            status="discard",
            metric=0.0,
            se=0.0,
            n_trades=0,
            gate_results=[integrity, verdict(sizing.GATE, False, refused.payload())],
            crash_tail=None,
        )
    n_trades, n_forecasts = _acted(result)
    if result.crashed:
        return record(
            status="crash",
            metric=0.0,
            se=0.0,
            n_trades=n_trades,
            gate_results=[integrity, *([] if request is None else _killed(result, request))],
            crash_tail=result.traceback_tail or result.reason,
        )
    prior = records.prior_trials(store, run.hyp_id)
    constraints = _constraints(
        setup,
        run,
        result.run,
        host_run=host_run,
        strategy_sha=strategy_sha,
        directory=directory,
        benchmark_run=benchmark_run,
        trials=records.candidates(store, run.hyp_id) + 1 + prior,
        prior_trials=prior,
    )
    measured = _measure(setup, result.run, host_run, benchmark_run)
    metric, se = measured.compute()
    measured_sha = records.record_measurement(store, measured)
    passed = integrity.passed and all(gate.passed for gate in constraints)
    against = _against(store, run, measured, metric, se) if passed else None
    kept = passed and _keeps(setup, store, run, source, against)
    held = _held(setup, result.run)
    floor = _noise_floor(setup, se)
    like = (
        None
        if kept or baseline
        else records.matched_book(
            store,
            run,
            held,
            ws.config.research.redundant_pct,
            metric,
            floor,
            setup.measured_under,
        )
    )
    repeat = like is not None and like.agreed
    records.record_signature(store, run, strategy_sha, held, metric, setup.measured_under)
    made = record(
        status="keep" if kept else REDUNDANT if repeat else "discard",
        metric=metric,
        se=se,
        n_trades=n_trades,
        n_forecasts=n_forecasts,
        gate_results=[integrity, *constraints],
        crash_tail=None,
        digest=_digest(setup, result) if reused is None else reused.digest,
        measured_sha=measured_sha,
        against=against,
        runner=runner,
        reused=reused,
    )
    if like is not None:
        _same_book(
            store,
            run,
            made.strategy_sha,
            desc,
            metric,
            floor,
            like,
            forecast=setup.forecasting is not None,
        )
    return made


def _noise_floor(setup: Setup, se: float) -> float:
    """The scale on which two cards of this hypothesis are two results rather than one.

    The redundancy rule's floor, on the candidate's own error and never doubled:
    `research/keep.py` says why a complexity clause belongs to an improvement and not to a
    comparison.
    """
    ref = setup.hyp.objective
    if ref is None:  # pragma: no cover - a classified hypothesis always carries one
        return 0.0
    return noise_floor(se, ref.params)


def _same_book(
    store: StateStore,
    run: RunRecord,
    strategy_sha: str,
    desc: str,
    metric: float,
    floor: float,
    like: records.Match,
    *,
    refuse: bool = True,
    forecast: bool = False,
) -> None:
    """Name the book this card matched in an event, and refuse the caller when it repeats it.

    The card is already written and the lane is already restored, both by `_record`, so
    what is left here is what a card has no column for: which stored signature it matched,
    on how many of their shared sessions, the metric it measured while doing it, the
    metric that signature earned, and the floor the two of them sat inside. Those five
    facts are the same whichever way the two numbers went, so one event shape carries both
    kinds and the kind says which it is — `redundant` when they agreed and the turn is
    refused, `same_book` when they did not and the card is an ordinary discard.

    The refusal is what stops a redundant result being taken for a new one — the driver
    counts it toward the stall, and an operator gets a non-zero exit — and it says both
    halves, because a reader told only that two books matched cannot tell this refusal
    from the one kanso used to make on a book alone. A match that did not agree refuses
    nothing and returns: it was an experiment, and the record is all it owes. A `forecast`'s
    book is its answers at the run's scored origins, and its refusal says so and names what
    moves a forecaster's number.
    """
    store.event(
        REDUNDANT if like.agreed else SAME_BOOK,
        run.hyp_id,
        {
            "run_id": run.run_id,
            "lane": run.lane,
            "sha": strategy_sha[:7],
            "like": like.like[:7],
            "matched": like.matched,
            "sessions": like.shared,
            "pct": round(like.pct, 2),
            "metric": metric,
            "like_metric": like.earned,
            "floor": floor,
            "desc": desc,
        },
    )
    if not like.agreed or not refuse:
        return
    if forecast:
        raise RedundantError(
            f"{strategy_sha[:7]} answered as {like.like[:7]} did, to three significant figures, "
            f"at {like.matched} of the {like.shared} scored origins they share "
            f"({like.pct:.0f}%) and scored {metric:.6g} against its {like.earned:.6g}, inside "
            f"the {floor:.6g} that separates two results here, so its result is already known "
            "and it is not an experiment; it is recorded as a redundant card and the lane copy "
            "has been restored",
            remedy=(
                f"move the result further than {floor:.6g} — change what the forecaster reads "
                "or how it combines it, not how its answers are spelt; "
                f"`kanso forecast show {run.hyp_id} --sha {like.like[:7]}` prints the card it "
                "repeats"
            ),
        )
    raise RedundantError(
        f"{strategy_sha[:7]} held the same book as {like.like[:7]} on {like.matched} of "
        f"{like.shared} sessions ({like.pct:.0f}%) and scored {metric:.6g} against its "
        f"{like.earned:.6g}, inside the {floor:.6g} that separates two results here, so its "
        "result is already known and it is not an experiment; it is recorded as a redundant "
        "card and the lane copy has been restored",
        remedy=(
            f"move the result further than {floor:.6g} — a different instrument, side, set of "
            "sessions or holding over a session's end, or a size that changes the number and "
            "not only the book; "
            f"`kanso research show {run.hyp_id} --sha {like.like[:7]}` prints the card it repeats"
        ),
    )


# --- the three entry points --------------------------------------------------


def begin(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    tag: str | None = None,
    lane: str = lanes.DEFAULT_LANE,
    from_workspace: bool = False,
) -> RunRecord:
    """Start a run: the lane directory, the pins, the snapshot and the baseline card.

    Refuses a hypothesis that is not registered, is not classified, already has an active
    run, whose workspace `hypothesis.yaml` no longer equals its pin, or which no snapshot
    covers or whose snapshot pins a name's print terms over one window and not the other
    (`_without_terms`), and one at tick resolution whose venue model, as the workspace
    resolves it now, a validation would refuse (`kanso.hyp.validate.check_tick_costs`) — a
    file registered before the rule, or a `portfolio.yaml` edited since — and one whose card
    gates carry a value its range excludes under `[research] folds` as `kanso.toml` now sets
    it, lowered beneath a `positive_folds` count, say (`_refuse_unadmitted`). A baseline that
    will not run leaves no record and no lane directory.

    Nor does a begin whose `hypothesis.yaml` a re-pin replaced while its baseline ran. The file
    is read and pinned before the baseline and the run recorded after it, and a re-pin waits
    only on a recorded run (`kanso.hyp.registry.pin`), never on a lane's claim, so the
    registered sha is read again in the write transaction that records the run and its
    `run_begun`, and a pin it no longer equals is refused there, with no `baseline_failed`,
    since the baseline ran. So every run is pinned to the bytes registered when its `run_begun`
    was written, and a re-pin recorded before that event is one the run was measured under —
    which is what lets a stall's park count read a clearing after its run's `run_begun` as one
    the run was not measured under (`kanso.research.scheduler`).

    One the operator takes out of `lane`'s hands (`research queue remove`) is refused with
    `TakenError` wherever the begin has got to: before anything is read, at the next
    catalog read of the warmup, the benchmark or the baseline's window, within
    `backtest.WANTED_POLL_S` of a removal while the hold or the baseline card runs — the
    child is killed — and once more before the run is recorded. It leaves no lane directory and no
    `baseline_failed`, because the baseline did not fail; nor does a baseline a lane told to
    drain did not start (`backtest.DrainedError`).
    """
    lane = lanes.check_lane(lane)
    registration = cast(Registration, show(ws, store, hyp_id))
    if registration.status not in RESEARCHABLE:
        raise PreconditionError(
            f"{hyp_id} is {registration.status}, and a run begins from "
            f"{', '.join(sorted(RESEARCHABLE))}",
            remedy=f"run `kanso classify {hyp_id}`",
        )
    if registration.active_run is not None:
        raise PreconditionError(
            f"{hyp_id} already has an active run ({registration.active_run})",
            remedy=f"end it with `kanso research end {hyp_id}`",
        )
    _admitted(store, hyp_id, lane)
    path = hypothesis_file(ws, hyp_id)
    source = read_source(path)
    if not registration.pinned:
        raise PreconditionError(
            f"{path} is not the file {hyp_id} is registered under; a run is pinned to the "
            "registered bytes",
            remedy=f"run `kanso hyp add {path}` to re-pin it, then begin again",
        )
    hyp = parse_yaml(Hypothesis, source.decode("utf-8"), str(path))
    envelope = read_envelope(ws)
    if envelope is None:
        raise PreconditionError(
            "this workspace has no envelope, so no lane has a memory share",
            remedy="run `kanso env detect`",
        )
    held = partial(_admitted, store, hyp_id, lane)
    panel_snapshot: Snapshot | None = None
    with backtest.wanted(held):
        if hyp.forecast is None:
            setup = _setup(ws, store, hyp)
            model = _charged(setup)
            check_tick_costs(ws, hyp, {model.venue: model})
            prefixes = _warmup_spans(setup)
        else:
            struck, panel_snapshot = fc.struck(ws, hyp, ws.config.research.folds)
            setup = _setup(ws, store, hyp, forecasting=struck)
            prefixes = ()
    snapshot = panel_snapshot or covering(
        ws,
        hyp.universe,
        hyp.data_requirements,
        hyp.bar_size,
        hyp.windows,
        prefixes,
        hyp.data_by_instrument,
    )
    if snapshot is None:
        warmed = " and the warmup sessions before each" if prefixes else ""
        raise PreconditionError(
            f"no snapshot covers {', '.join(hyp.universe)} over the research and certification "
            f"windows{warmed} at {hyp.grain}",
            remedy="load the data and run `kanso data snapshot`",
        )
    bare = (
        None
        if setup.forecasting is not None
        else _without_terms(ws, hyp, snapshot, setup, prefixes)
    )
    program = hypothesis_dir(ws, hyp_id) / PROGRAM_FILE
    if not program.is_file():
        raise PreconditionError(
            f"{program} is missing, and a run pins the program it follows",
            remedy=f"run `kanso hyp new {hyp_id}` in another directory and copy program.md over",
        )
    base, from_best, reseeded = _base_source(
        ws, store, hyp_id, from_workspace=from_workspace, reseed=reseed_of(store, hyp_id)
    )
    pins = {
        HYPOTHESIS_FILE: store.put_blob(source),
        PROGRAM_FILE: store.put_blob(program.read_bytes()),
        STRATEGY_FILE: store.put_blob(base),
    }
    directory = lanes.prepare(lanes.lane_dir(ws, lane, hyp_id))
    lanes.restore(store, directory, pins)
    host_cache: dict[str, CardRun] = {}
    built = _runner(ws, setup, snapshot.snapshot_id)
    try:
        with backtest.wanted(held):
            host_run, benchmark_run = _beside(
                setup,
                snapshot.snapshot_id,
                float(ws.config.research.baseline_budget_s),
                directory,
                host_cache,
            )
            result = _baseline(
                ws, setup, snapshot.snapshot_id, directory, pins, from_best=from_best
            )
        held()  # the card's last poll may have come before a removal did
        vouched = None if built != _runner(ws, setup, snapshot.snapshot_id) else built
    except (TakenError, backtest.DrainedError):
        lanes.remove(directory)  # the operator's word, not a failure of the baseline
        raise
    except KansoError as exc:
        # Nothing a card could be judged against ran, so the run leaves no trace but the
        # event the scheduler reads to requeue the hypothesis at a lower priority.
        lanes.remove(directory)
        failed: dict[str, object] = {"reason": exc.message}
        if isinstance(exc, OverBudgetError):
            failed[INPUTS] = _inputs(
                ws, pins[STRATEGY_FILE], pins[HYPOTHESIS_FILE], pins[PROGRAM_FILE]
            )
        store.event(BASELINE_FAILED, hyp_id, failed)
        raise
    run = RunRecord(
        run_id=uuid.uuid4().hex,
        hyp_id=hyp_id,
        tag=tag or records.next_tag(store, hyp_id, date.today()),
        lane=lane,
        dir=str(directory.relative_to(ws.root)),
        base_sha=pins[STRATEGY_FILE],
        hypothesis_sha=pins[HYPOTHESIS_FILE],
        program_sha=pins[PROGRAM_FILE],
        snapshot_id=snapshot.snapshot_id,
        criteria_version=criteria_version(),
        host_version=setup.harness.host.version if setup.harness.host else None,
        card_budget_s=_budget(result.wall_s),
        baseline_wall_s=result.wall_s,
        baseline_peak_mem_gb=result.peak_mem_gb,
        started_at=records.now(),
    )
    begun: dict[str, object] = {"run_id": run.run_id, "tag": run.tag, "lane": lane}
    if reseeded is not None:
        begun[RESEED_FROM] = reseeded
    if bare is not None:
        begun[WITHOUT_TERMS] = list(bare)
    if setup.forecasting is not None:
        begun[fc.REFERENCE] = fc.store_reference(store, setup.forecasting)
    with store.transaction():
        repinned = _registered_sha(store, hyp_id) != pins[HYPOTHESIS_FILE]
        if not repinned:
            records.insert(store, run)
            store.event(BEGUN, hyp_id, begun)
    if repinned:
        lanes.remove(directory)
        raise PreconditionError(
            f"{hyp_id} was re-pinned while its baseline ran, and a run is pinned to the "
            "registered bytes, so no run begins on the bytes the re-pin replaced",
            remedy=f"`kanso research begin {hyp_id}` begins it under the new pin; a daemon "
            "lane puts it back in the queue and begins it when it is served again",
        )
    _HOST_RUNS[run.run_id] = host_cache
    if setup.forecasting is not None:
        fc.remember(run, hyp, setup.folds, setup.forecasting)
    if registration.status != RESEARCHING:
        set_status(store, hyp_id, RESEARCHING)
    _judge(
        ws,
        store,
        setup,
        run,
        strategy_sha=pins[STRATEGY_FILE],
        source=base,
        desc=BASELINE,
        integrity=_integrity(setup, run, pins[STRATEGY_FILE], directory),
        result=result,
        host_run=host_run,
        directory=directory,
        baseline=True,
        benchmark_run=benchmark_run,
        runner=vouched,
    )
    return records.require_active(store, hyp_id)


def _without_terms(
    ws: Workspace,
    hyp: Hypothesis,
    snapshot: Snapshot,
    setup: Setup,
    prefixes: Sequence[tuple[date, date]],
) -> tuple[str, ...] | None:
    """Under a print rule, each name the hypothesis asks for `trade` whose prints the pinned
    snapshot holds no terms for, by the rule the runner reads terms by
    (`kanso.data.snapshot.with_terms`): its resting orders fill on every print the tape holds,
    each read as lit (`kanso.nautilus.tape`). `None` under any other rule, where a print's
    terms move no fill.

    A card is fed the research window and its warmup, and the certificate that judges the
    run's best the certification window and its warmup (`prefixes`, research first, empty for
    a hypothesis that declares no warmup), each read with the terms the snapshot pins over its
    own span. A name read with terms over one and without them over the other would be carded
    under one fill rule and certified under another, so it is refused, naming the window
    short of terms; every other name reads alike over both, and the names returned are those
    read without terms over both."""
    from kanso.nautilus.venue import PRINT_SIZE

    if _charged(setup).costs.limit_fill not in PRINT_SIZE:
        return None
    names = [name for name in sorted(hyp.universe) if "trade" in hyp.required_of(name)]
    certification = hyp.windows.certification
    spans = {
        "research": (setup.window[0] if setup.prefix is None else setup.prefix[0], setup.window[1]),
        "certification": (
            certification.start if not prefixes else prefixes[-1][0],
            certification.end,
        ),
    }
    read = {
        window: with_terms(catalog_path(ws), snapshot.snapshot_id, names, span)
        for window, span in spans.items()
    }
    split = [
        f"{name} (none over the {'certification' if name in read['research'] else 'research'} "
        "window or its warmup)"
        for name in names
        if (name in read["research"]) != (name in read["certification"])
    ]
    if split:
        raise PreconditionError(
            f"snapshot {snapshot.snapshot_id} pins print terms over one window and not the other "
            f"for {', '.join(split)}, so its cards and its certificate would fill resting "
            "orders on different prints",
            remedy=(
                "load the prints' terms over both windows, each with its warmup, then run "
                "`kanso data snapshot`"
            ),
        )
    return tuple(name for name in names if name not in read["research"])


def baseline_inputs(ws: Workspace, store: StateStore, hyp_id: str) -> dict[str, object]:
    """What a baseline a lane began now would run on: the strategy its run would start from,
    the workspace `hypothesis.yaml` and `program.md`, the snapshots the workspace holds,
    `[research] baseline_budget_s` and the kanso version — in the form `begin` records them
    on a baseline killed for its clock (`INPUTS`)."""
    base, _, _ = _base_source(
        ws, store, hyp_id, from_workspace=False, reseed=reseed_of(store, hyp_id)
    )
    return _inputs(
        ws,
        sha256(base).hexdigest(),
        sha256(read_source(hypothesis_file(ws, hyp_id))).hexdigest(),
        sha256((hypothesis_dir(ws, hyp_id) / PROGRAM_FILE).read_bytes()).hexdigest(),
    )


def _inputs(ws: Workspace, strategy: str, hypothesis: str, program: str) -> dict[str, object]:
    return {
        "strategy": strategy,
        "hypothesis": hypothesis,
        "program": program,
        "snapshots": sorted(path.stem for path in snapshots_path(ws).glob("*.yaml")),
        "budget_s": float(ws.config.research.baseline_budget_s),
        "kanso": __version__,
    }


def _budget(wall_s: float) -> float:
    """What a card is allowed against the wall of the card its budget is struck from."""
    return max(MIN_CARD_BUDGET_S, HEADROOM * wall_s)


def _base_source(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    *,
    from_workspace: bool,
    reseed: str | None = None,
) -> tuple[bytes, bool, str | None]:
    """The `strategy.py` a run starts from, whether it is the hypothesis's best, and the
    sha it was re-seeded from when it was.

    The best blob when one exists and the workspace copy otherwise; `reseed` — the sha
    the scheduler put on the queue passage after a spell of stalls — takes that blob
    instead of the best and leaves the best alone; `--from-workspace` takes the workspace
    copy regardless and clears the best, so the history says the run started over.
    """
    best, _ = records.best_of(store, hyp_id)
    if reseed is not None and not from_workspace and store.has_blob(reseed):
        return store.get_blob(reseed), False, reseed
    if best is not None and not from_workspace:
        return store.get_blob(best), True, None
    path = hypothesis_dir(ws, hyp_id) / STRATEGY_FILE
    if not path.is_file():
        raise PreconditionError(
            f"{path} is missing, and a run starts from a strategy",
            remedy=f"run `kanso classify {hyp_id}` to render the construct's stub",
        )
    if from_workspace and best is not None:
        records.unset_best(store, hyp_id)
        store.event(
            "best_cleared", hyp_id, {"reason": "the run starts from the workspace strategy"}
        )
    return path.read_bytes(), False, None


def _baseline(
    ws: Workspace,
    setup: Setup,
    snapshot_id: str,
    directory: Path,
    pins: Mapping[str, str],
    *,
    from_best: bool,
) -> Result:
    """Run the unmodified `strategy.py`, or refuse the run outright.

    The static half of `strategy_integrity` is checked here too, and for the same reason
    as on a card: a starting point that reaches outside the lane must not be executed.
    Anything wrong here refuses the run outright, because a run whose baseline did not
    run has no budget to give its cards. `from_best` says whether the file that did not
    run was the best card's, which decides what beginning again would take.
    """
    problems = check_integrity(
        directory,
        dict(pins),
        sized=setup.hyp.sizing is not None,
        construct=setup.construct,
        depth=setup.hyp.depth is not None,
    )
    if problems:
        _refuse_baseline(setup.hyp.id, "; ".join(problems[:5]), from_best=from_best)
    if setup.forecasting is not None:
        answered = forecasts.card(
            _forecast_request(
                setup,
                (directory / STRATEGY_FILE).read_bytes(),
                snapshot_id,
                budget_s=float(ws.config.research.baseline_budget_s),
                mem_cap_gb=None,
            )
        )
        if answered.crashed:
            _refuse_baseline(
                setup.hyp.id,
                f"{answered.reason}: {answered.traceback_tail or 'no output'}",
                from_best=from_best,
                over_budget=answered.reason == backtest.BUDGET,
            )
        return answered
    result = backtest.run_subprocess(
        _request(
            setup,
            (directory / STRATEGY_FILE).read_bytes(),
            snapshot_id,
            budget_s=float(ws.config.research.baseline_budget_s),
            mem_cap_gb=None,
        ),
        setup.catalog,
        directory,
        setup.extensions,
    )
    if result.refused is not None:
        _refuse_baseline(
            setup.hyp.id,
            f"sizing refused {result.refused.rule} at {result.refused.instrument_id}: "
            f"{result.refused.why}",
            from_best=from_best,
        )
    if result.crashed:
        _refuse_baseline(
            setup.hyp.id,
            f"{result.reason}: {result.traceback_tail or 'no output'}",
            result.remedy,
            from_best=from_best,
            over_budget=result.reason == backtest.BUDGET,
        )
    return result


def _refuse_baseline(
    hyp_id: str,
    why: str,
    remedy: str | None = None,
    *,
    from_best: bool = False,
    over_budget: bool = False,
) -> NoReturn:
    """Refuse the run, naming what the baseline did instead of running.

    A baseline fails for causes that are not the strategy's — a catalog that no longer
    holds the window's rows is the one an operator meets — and each wants a different
    next action. Where the cause named its own remedy and that remedy crossed the card's
    process boundary, it is the one reported; fixing `strategy.py` is what is left when
    nothing else was named, which is the case for a strategy that raised. When the
    strategy that raised was the best card's, beginning again would take that blob
    again, so the remedy names the flag that starts from the workspace file instead.
    """
    if remedy is None:
        remedy = f"fix hypotheses/{hyp_id}/{STRATEGY_FILE} and begin again"
        if from_best:
            remedy += (
                f" with `kanso research begin {hyp_id} --from-workspace`, since a run "
                "otherwise starts from the best card's strategy, which is what did not run"
            )
    refusal = OverBudgetError if over_budget else PreconditionError
    raise refusal(f"the baseline card of {hyp_id} did not run: {why}", remedy=remedy)


def _card_run(
    ws: Workspace,
    setup: Setup,
    run: RunRecord,
    source: bytes,
    directory: Path,
    *,
    cache: dict[str, CardRun],
) -> tuple[Request, Result, CardRun | None, CardRun | None]:
    """A card's backtest: the host-alone and benchmark runs it reads, each computed once per
    `cache`, then `source` under the run's card budget and memory cap over the research
    window, in a child of `directory`. The request, the result and the two runs beside it.
    A forecast's card is its answers over the run's panel, with no run beside them.

    Shared by `card` and `probe`, so one strategy is never run two ways as a card of a run.
    """
    if setup.forecasting is not None:
        asked = _forecast_request(
            setup,
            source,
            run.snapshot_id,
            budget_s=run.card_budget_s,
            mem_cap_gb=mem_cap(ws, run),
        )
        return asked, forecasts.card(asked), None, None
    host_run, benchmark_run = _beside(setup, run.snapshot_id, run.card_budget_s, directory, cache)
    request = _request(
        setup,
        source,
        run.snapshot_id,
        budget_s=run.card_budget_s,
        mem_cap_gb=mem_cap(ws, run),
    )
    result = backtest.run_subprocess(request, setup.catalog, directory, setup.extensions)
    return request, result, host_run, benchmark_run


def _runner(ws: Workspace, setup: Setup, snapshot_id: str) -> str | None:
    """The runner a card would be replayed by now (`rerun.runner`), or `None` when it cannot be
    vouched for: the code on disk is not what this process loaded, or the data the snapshot
    pins has been rewritten under its id (`_as_pinned`)."""
    built = rerun.runner(setup.extensions)
    return built if built is not None and _as_pinned(ws, snapshot_id) else None


_READ: dict[Path, tuple[tuple[int, int, int], object]] = {}


def _read(path: Path, read: Callable[[Path], object]) -> object:
    """`read(path)`, again only when the file's size, modification time or inode moved."""
    stat = path.stat()
    key = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
    held = _READ.get(path)
    if held is None or held[0] != key:
        held = (key, read(path))
        _READ[path] = held
    return held[1]


def _as_pinned(ws: Workspace, snapshot_id: str) -> bool:
    """Whether every dataset the snapshot names still carries the checksum the snapshot
    recorded for it.

    A snapshot id is derived from those checksums, and a load that supersedes a pinned dataset
    over the same span keeps the dataset's id and writes a manifest with a new checksum,
    so a run under the same snapshot id can read other bytes. No
    card is judged on a stored run, and none vouched for, while that is so."""
    try:
        pinned = cast(
            "Snapshot", _read(snapshot_file(ws, snapshot_id), partial(load_yaml, Snapshot))
        )
        return all(
            cast(
                "Manifest", _read(manifest_file(ws, dataset), partial(load_yaml, Manifest))
            ).checksum
            == checksum
            for dataset, checksum in pinned.checksum_of.items()
        )
    except (OSError, KansoError):
        return False


@dataclass(frozen=True)
class _Reused:
    """A card's run read from the store instead of replayed (`_same_program`): the card it was
    stored by, the run as a result whose wall is the lookup's, and the host-alone and benchmark
    runs it was scored with again."""

    stored: records.Stored
    result: Result
    host_run: CardRun | None
    benchmark_run: CardRun | None


def _same_program(
    store: StateStore,
    setup: Setup,
    run: RunRecord,
    source: bytes,
    directory: Path,
    *,
    cache: dict[str, CardRun],
    runner: str,
    budget_s: float,
    mem_cap_gb: float,
) -> _Reused | None:
    """The stored run a replay of `source` would build again, or `None` when there is none to
    be sure of.

    There is one when `source` is one program with a strategy `runner` already ran under the
    run's pins and the card's reading (`_program`, `records.same_program`), and when
    that strategy's run, scored again with this card's host-alone and benchmark runs by the
    installed objective, is its stored measurement to the byte. The second check is what lets
    nothing else the measurement holds — the objective, the folds, the two runs beside it, the
    criteria version — differ from what a replay would be scored with. A stored run whose
    backtest took longer than `budget_s`, a card's budget alone, or held more than
    `mem_cap_gb`, the memory a child of this card's turn may hold, is no match either: that
    replay could have been killed, and a card judged on a run it might not have finished is
    not the card it would have made. The wall is set beside the budget as a card's alone
    (`records.Stored.single_wall_s`), since a turn's children share the lane's cores and a
    turn's budget is the card budget times its width. A file that does not parse, or names a
    word by which it could read its own text (`rerun.fingerprint`), has no program and is
    replayed. Every miss costs a replay and nothing else, which is the direction the rule is
    built to fail in.
    """
    started = time.monotonic()
    found = _program(setup, source)
    if found is None:
        return None
    stored = records.same_program(store, run, found, setup.measured_under, runner)
    if stored is None or stored.single_wall_s > budget_s or stored.peak_mem_gb > mem_cap_gb:
        return None
    measured = stored.measured(store)
    host_run, benchmark_run = _beside(setup, run.snapshot_id, run.card_budget_s, directory, cache)
    again = _measure(setup, measured.run, host_run, benchmark_run)
    if sha256(records.encode_measurement(again)).hexdigest() != stored.measured_sha:
        return None
    wall = time.monotonic() - started
    result: Result = (
        forecasts.ForecastResult(run=measured.run, wall_s=wall, peak_mem_gb=0.0)
        if isinstance(measured.run, ForecastRun)
        else backtest.RunResult(run=measured.run, wall_s=wall, peak_mem_gb=0.0, intents=())
    )
    return _Reused(stored, result, host_run, benchmark_run)


def _program(setup: Setup, source: bytes) -> str | None:
    """The program `source` is, as a stored run is matched by (`_same_program`): its syntax
    tree for a strategy (`rerun.fingerprint`), and for a forecaster the digest of its bytes,
    since a forecast card's seed is struck from those (`kanso.forecast.runner.seed_of`) and
    `history.seed` hands it to the forecaster — two files differing in a comment draw
    different numbers, and only the same bytes answer the same."""
    if setup.forecasting is not None:
        return sha256(source).hexdigest()
    return rerun.fingerprint(source)


def _same_program_event(
    store: StateStore, run: RunRecord, strategy_sha: str, stored: records.Stored
) -> None:
    """Name the card whose stored run this card was judged on, and the backtest it saved."""
    store.event(
        SAME_PROGRAM,
        run.hyp_id,
        {
            "run_id": run.run_id,
            "lane": run.lane,
            "sha": strategy_sha[:7],
            "like": stored.sha7,
            "card_id": stored.card_id,
            "saved_s": stored.wall_s,
        },
    )


@dataclass(frozen=True)
class Probe:
    """One strategy run as a card of a run and recorded as nothing (`probe`).

    `measured` is what it was scored from, `None` when the run crashed or its sizing refused
    an order; `metric` and `se` are that score, zero without one. `like` is the stored book
    it matched under the run's pins and its reading, with whether its number agreed, and
    `books` how many stored books there were to match: a check against none is reported as
    none rather than read as a pass. `floor` is the noise floor the two numbers were
    compared on. `killed` is the failed `RESOURCES` verdict a card killed for its memory or
    its clock carries, and empty for every other run.
    """

    request: Request
    result: Result
    measured: records.Measurement | None
    metric: float = 0.0
    se: float = 0.0
    like: records.Match | None = None
    books: int = 0
    floor: float = 0.0
    killed: tuple[GateResult, ...] = ()


def probe(
    ws: Workspace,
    store: StateStore,
    run: RunRecord,
    setup: Setup,
    source: bytes,
    *,
    directory: Path,
    cache: dict[str, CardRun],
) -> Probe:
    """Run `source` as one more card of `run` and record nothing.

    `setup` is `setup_of(run)`, and the run is the card's own: the pinned file, snapshot and
    host version, the card budget and memory cap, the research window, and the host-alone
    or hold run computed once per `cache`. It is scored by the installed kanso, as a card of
    a run resumed across an upgrade is (`_measure`), and matched by both clauses of the
    redundancy rule against the books stored under the run's pins and the probe's reading.
    Nothing is written: no card, signature, measurement, trial or event.

    A probe executes only bytes its caller scanned under the same setup — the static half of
    `strategy_integrity` is not run here, and the caller runs it first, as a card does —
    and in a directory of the caller's that is never a lane directory a card is running in,
    whose transfer room the child empties.
    """
    request, result, host_run, benchmark_run = _card_run(
        ws, setup, run, source, directory, cache=cache
    )
    refused = result.refused if isinstance(result, backtest.RunResult) else None
    if refused is not None or result.crashed:
        return Probe(request, result, None, killed=tuple(_killed(result, request)))
    measured = _measure(setup, result.run, host_run, benchmark_run)
    metric, se = measured.compute()
    floor = _noise_floor(setup, se)
    like = records.matched_book(
        store,
        run,
        _held(setup, result.run),
        ws.config.research.redundant_pct,
        metric,
        floor,
        setup.measured_under,
    )
    books = records.books(store, run, setup.measured_under)
    return Probe(request, result, measured, metric, se, like, books, floor)


def card(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    desc: str,
    lane: str = lanes.DEFAULT_LANE,
    tags: Sequence[Tag] = (),
) -> Card:
    """Evaluate the lane directory's `strategy.py` as one card of the active run.

    Stores the bytes, checks the static half of `strategy_integrity` before anything
    runs, backtests the research window in a subprocess under the run's budgets,
    evaluates the constraints and the keep rule, and records the card. A candidate that
    ran, held what a judged strategy already held and scored what it scored is recorded all
    the same, with the status `redundant` and the metric it measured, and then
    `RedundantError` refuses the caller another experiment: the check decides the status,
    never whether there is a record. A file that is one program with a strategy this runner
    already ran under the run's pins and the card's reading is judged on that run rather than
    a replay (`_same_program`), and appends a `same_program` event. `tags` are the proposer's
    account of the change, from `kanso.schemas.TAGS`; a card made by hand carries none.

    A run the operator ends while its card runs is no longer one to record a card of: the
    card is refused with `TakenError` at the next catalog read of its window, or within
    `backtest.WANTED_POLL_S` of the end once its child runs — the child is killed — and
    nothing is recorded (`ongoing`).
    """
    run = records.require_active(store, hyp_id, lanes.check_lane(lane))
    setup = setup_of(ws, store, run)
    directory = ws.root / run.dir
    source = _lane_source(store, run, directory)
    strategy_sha = store.put_blob(source)
    integrity = _integrity(setup, run, strategy_sha, directory)
    if not integrity.passed:
        return _record(
            ws,
            store,
            setup,
            run,
            strategy_sha=strategy_sha,
            source=source,
            desc=desc,
            status="discard",
            metric=0.0,
            se=0.0,
            n_trades=0,
            wall_s=0.0,
            peak_mem_gb=0.0,
            n_trials=records.n_trials(store, hyp_id) + 1,
            gate_results=[integrity],
            crash_tail=None,
            directory=directory,
            tags=tags,
            restore_all=True,
        )
    still = partial(ongoing, store, run)
    cache = _HOST_RUNS.setdefault(run.run_id, {})
    built = _runner(ws, setup, run.snapshot_id)
    request: Request | None = None
    with backtest.wanted(still):
        reused = (
            None
            if built is None
            else _same_program(
                store,
                setup,
                run,
                source,
                directory,
                cache=cache,
                runner=built,
                budget_s=run.card_budget_s,
                mem_cap_gb=mem_cap(ws, run),
            )
        )
        if reused is None:
            request, result, host_run, benchmark_run = _card_run(
                ws, setup, run, source, directory, cache=cache
            )
        else:
            result, host_run, benchmark_run = reused.result, reused.host_run, reused.benchmark_run
    still()  # the card's last poll may have come before the end did
    return _judge(
        ws,
        store,
        setup,
        run,
        strategy_sha=strategy_sha,
        source=source,
        desc=desc,
        integrity=integrity,
        result=result,
        host_run=host_run,
        directory=directory,
        tags=tags,
        benchmark_run=benchmark_run,
        request=request,
        runner=(
            None if reused is not None or built != _runner(ws, setup, run.snapshot_id) else built
        ),
        reused=None if reused is None else reused.stored,
    )


@dataclass(frozen=True)
class _Decided:
    """One slot of a turn as it was judged, before it is recorded: what `_record` takes,
    and the book it matched, when it matched one, for the event that names it."""

    desc: str
    source: bytes
    sha: str
    tags: Sequence[Tag]
    status: CardStatus
    gates: list[GateResult]
    metric: float = 0.0
    se: float = 0.0
    n_trades: int = 0
    wall_s: float = 0.0
    peak_mem_gb: float = 0.0
    crash_tail: str | None = None
    like: records.Match | None = None
    measured_sha: str | None = None
    digest: Digest | None = None
    against: Against | None = None
    reused: records.Stored | None = None
    n_forecasts: int = 0


def run_batch(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    proposals: Sequence[tuple[str, bytes, Sequence[Tag]]],
    lane: str = lanes.DEFAULT_LANE,
    slots: int = 1,
) -> list[Card]:
    """Evaluate every proposal of one turn against the best the turn started from.

    The backtests that integrity lets through run together, from one read of the window,
    each under `slots`' share of the lane's memory (`mem_cap`, which refuses a width the
    share cannot fund) and `slots` times the run's card budget, because the children share
    the lane's cores. On 0.18.0 every slot had one card's budget, so on a host whose lanes
    already fill its cores each child of a turn of `w` had about a `w`-th of its baseline's
    core and would run about `w` times its wall: four at the three-times kill line, eight all
    killed. Gates and the
    keep rule see that pre-turn best and a trial count that already includes every proposal
    of the turn.
    The highest metric that clears the floor is the one keep; a tie keeps the earlier
    slot, and every other slot that cleared it is a `RUNNER_UP`. Every proposal is
    recorded, in slot order, and a redundant one does not refuse the rest of the turn.

    A forecast's cards are answered in turn rather than together, each under one card's
    budget and the lane's whole share: every child is sent the whole panel, which the lane
    holds once, and a turn's children at once would each be sent it at once.
    """
    run = records.require_active(store, hyp_id, lanes.check_lane(lane))
    setup = setup_of(ws, store, run)
    directory = ws.root / run.dir
    frozen = run
    prior = records.prior_trials(store, hyp_id)
    margin = records.candidates(store, hyp_id) + len(proposals) + prior
    in_turn = setup.forecasting is not None
    cap = mem_cap(ws, run, slots=1 if in_turn else slots)
    budget = frozen.card_budget_s * (1 if in_turn else max(1, slots))
    prepared: list[tuple[str, bytes, Sequence[Tag], str, GateResult]] = []
    running: list[tuple[int, Request]] = []
    still = partial(ongoing, store, frozen)
    cache = _HOST_RUNS.setdefault(frozen.run_id, {})
    built = _runner(ws, setup, frozen.snapshot_id)
    reused: dict[int, _Reused] = {}
    for desc, source, tags in proposals:
        digest_sha = store.put_blob(source)
        lanes.write_atomic(directory / STRATEGY_FILE, source)
        integrity = _integrity(setup, frozen, digest_sha, directory)
        prepared.append((desc, source, tags, digest_sha, integrity))
        if integrity.passed:
            with backtest.wanted(still):
                found = (
                    None
                    if built is None
                    else _same_program(
                        store,
                        setup,
                        frozen,
                        source,
                        directory,
                        cache=cache,
                        runner=built,
                        budget_s=frozen.card_budget_s,
                        mem_cap_gb=cap,
                    )
                )
            if found is not None:
                reused[len(prepared) - 1] = found
                continue
            asking = _forecast_request if in_turn else _request
            running.append(
                (
                    len(prepared) - 1,
                    asking(setup, source, frozen.snapshot_id, budget_s=budget, mem_cap_gb=cap),
                )
            )
    results: dict[int, Result] = {index: found.result for index, found in reused.items()}
    asked: dict[int, Request] = {}
    host_run: CardRun | None = None
    benchmark_run: CardRun | None = None
    vouched: str | None = None
    if running:
        with backtest.wanted(still):
            host_run, benchmark_run = _beside(
                setup, frozen.snapshot_id, frozen.card_budget_s, directory, cache
            )
            ran: Sequence[Result] = (
                [
                    forecasts.card(request)
                    for _index, request in running
                    if isinstance(request, forecasts.ForecastRequest)
                ]
                if in_turn
                else backtest.run_subprocesses(
                    [
                        request
                        for _index, request in running
                        if isinstance(request, backtest.RunRequest)
                    ],
                    setup.catalog,
                    directory,
                    setup.extensions,
                )
            )
        still()
        for (index, request_made), result in zip(running, ran, strict=True):
            results[index] = result
            asked[index] = request_made
        vouched = None if built != _runner(ws, setup, frozen.snapshot_id) else built
    elif reused:
        still()  # no child ran to poll it, and the run may have ended since the turn began
        first = next(iter(reused.values()))
        host_run, benchmark_run = first.host_run, first.benchmark_run
    decided: list[_Decided] = []
    for index, (desc, source, tags, digest_sha, integrity) in enumerate(prepared):
        if not integrity.passed:
            decided.append(_Decided(desc, source, digest_sha, tags, "discard", [integrity]))
            continue
        result = results[index]
        refused = result.refused if isinstance(result, backtest.RunResult) else None
        if refused is not None:
            decided.append(
                _Decided(
                    desc,
                    source,
                    digest_sha,
                    tags,
                    "discard",
                    [integrity, verdict(sizing.GATE, False, refused.payload())],
                    wall_s=result.wall_s,
                    peak_mem_gb=result.peak_mem_gb,
                )
            )
            continue
        n_trades, n_forecasts = _acted(result)
        if result.crashed:
            decided.append(
                _Decided(
                    desc,
                    source,
                    digest_sha,
                    tags,
                    "crash",
                    [integrity, *_killed(result, asked[index], 1 if in_turn else slots)],
                    n_trades=n_trades,
                    wall_s=result.wall_s,
                    peak_mem_gb=result.peak_mem_gb,
                    crash_tail=result.traceback_tail or result.reason,
                )
            )
            continue
        constraints = _constraints(
            setup,
            frozen,
            result.run,
            host_run=host_run,
            strategy_sha=digest_sha,
            directory=directory,
            benchmark_run=benchmark_run,
            trials=margin,
            prior_trials=prior,
        )
        measured = _measure(setup, result.run, host_run, benchmark_run)
        metric, se = measured.compute()
        measured_sha = records.record_measurement(store, measured)
        found = reused.get(index)
        passed = all(gate.passed for gate in constraints)
        against = _against(store, frozen, measured, metric, se) if passed else None
        kept = passed and _keeps(setup, store, frozen, source, against)
        held = _held(setup, result.run)
        floor = _noise_floor(setup, se)
        like = (
            None
            if kept
            else records.matched_book(
                store,
                frozen,
                held,
                ws.config.research.redundant_pct,
                metric,
                floor,
                setup.measured_under,
            )
        )
        records.record_signature(store, frozen, digest_sha, held, metric, setup.measured_under)
        status: CardStatus = (
            "keep" if kept else REDUNDANT if like is not None and like.agreed else "discard"
        )
        decided.append(
            _Decided(
                desc,
                source,
                digest_sha,
                tags,
                status,
                [integrity, *constraints],
                metric=metric,
                se=se,
                n_trades=n_trades,
                wall_s=result.wall_s,
                peak_mem_gb=result.peak_mem_gb,
                like=like,
                measured_sha=measured_sha,
                digest=_digest(setup, result) if found is None else found.stored.digest,
                against=against,
                reused=None if found is None else found.stored,
                n_forecasts=n_forecasts,
            )
        )
    best_at: int | None = None
    for index, item in enumerate(decided):
        if item.status == "keep" and (best_at is None or item.metric > decided[best_at].metric):
            best_at = index
    if best_at is not None:
        for index, item in enumerate(decided):
            if item.status == "keep" and index != best_at:
                decided[index] = replace(item, status=RUNNER_UP)
    made: list[Card] = []
    current = frozen
    for item in decided:
        made.append(
            _record(
                ws,
                store,
                setup,
                current,
                strategy_sha=item.sha,
                source=item.source,
                desc=item.desc,
                status=item.status,
                metric=item.metric,
                se=item.se,
                n_trades=item.n_trades,
                wall_s=item.wall_s,
                peak_mem_gb=item.peak_mem_gb,
                n_trials=records.n_trials(store, hyp_id) + 1,
                gate_results=item.gates,
                crash_tail=item.crash_tail,
                directory=directory,
                tags=item.tags,
                digest=item.digest,
                n_forecasts=item.n_forecasts,
                measured_sha=item.measured_sha,
                against=item.against,
                runner=vouched,
                reused=item.reused,
                slots=1 if in_turn else len(running) + (item.reused is not None),
            )
        )
        if item.status == "keep":
            current = records.set_best(store, current, item.sha, item.metric)
        if item.like is not None:
            _same_book(
                store,
                current,
                item.sha,
                item.desc,
                item.metric,
                _noise_floor(setup, item.se),
                item.like,
                refuse=False,
            )
    kept_bytes = decided[best_at].source if best_at is not None else None
    if kept_bytes is not None:
        lanes.write_atomic(directory / STRATEGY_FILE, kept_bytes)
    else:
        lanes.restore(store, directory, {STRATEGY_FILE: frozen.best_sha or frozen.base_sha})
    return made


def _lane_source(store: StateStore, run: RunRecord, directory: Path) -> bytes:
    """The lane's `strategy.py`, restored and refused when the researcher removed it."""
    path = directory / STRATEGY_FILE
    if path.is_file():
        return path.read_bytes()
    lanes.restore(store, directory, {STRATEGY_FILE: run.best_sha or run.base_sha})
    raise PreconditionError(
        f"{path} is missing, so there was nothing to evaluate; it has been restored",
        remedy="edit the restored strategy.py and run the card again",
    )


def _admitted(store: StateStore, hyp_id: str, lane: str) -> None:
    """Refuse to begin a run for a hypothesis the operator took out of this lane's hands."""
    if taken(store, hyp_id, lane):
        raise TakenError(
            f"{hyp_id} was taken out of the queue while lane {lane} held it, so this lane "
            "does not begin its run",
            remedy=f"`kanso research queue add {hyp_id}` when you want it researched again",
        )


def ongoing(store: StateStore, run: RunRecord) -> RunRecord:
    """`run` as it stands now, refused with `TakenError` once it has ended.

    `research end` closes a run from another process and removes its lane directory there,
    whatever the lane working it is doing. The lane asks this before it writes a proposal
    into the directory, before every catalog read of a card's window, every
    `backtest.WANTED_POLL_S` while the card runs — the child is killed — once the child has
    exited and before its output is read, before the driver's every alignment check and once
    the judge has answered (`kanso.research.align.check`), and before the next proposal; so
    an end costs the card or the answer in flight and nothing else, and is never read as the
    card's failure or the lane's. Measured before this, on 0.16.0: a run ended while its card
    ran left the card running to its end, and the lane then died with a `FileNotFoundError`
    reading the card's output from the directory the end had removed. What the lane cached
    for the run goes with it.
    """
    current = records.active(store, run.hyp_id)
    if current is not None and current.run_id == run.run_id:
        return current
    _HOST_RUNS.pop(run.run_id, None)
    fc.forget(run.run_id)
    raise TakenError(
        f"the run {run.tag} of {run.hyp_id} was ended while lane {run.lane} worked it, so "
        "nothing more is recorded for it",
        remedy=f"`kanso research queue add {run.hyp_id}` when you want it researched again",
    )


def end(ws: Workspace, store: StateStore, hyp_id: str) -> RunRecord:
    """End the active run, removing the lane directory and nothing else.

    The cards, the blobs and the hypothesis's `best` stay in state, and so does the run's
    log beside the lane directory: what a run produced outlives where it produced it.
    """
    run = records.require_active(store, hyp_id)
    closed = records.close(store, run)
    lanes.remove(ws.root / run.dir)
    _HOST_RUNS.pop(run.run_id, None)
    fc.forget(run.run_id)
    store.event(ENDED, hyp_id, {"run_id": run.run_id, "tag": run.tag, "lane": run.lane})
    return closed
