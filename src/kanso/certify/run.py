"""Running a certification plan: what is judged, on what data, and what the verdict does.

Certification is the one place a strategy meets the window that was kept away from it.
The subject is a card of the hypothesis — its `best`, or a named one — and it is judged
exactly as it was researched: the same snapshot the run that produced it was pinned to,
the same venue model that card was costed with, the same hypothesis bytes the run pinned.
Nothing about the subject is re-derived from the workspace as it stands now, because a
number that moved because a file moved is not evidence.

**Both windows are run, always, the research window first.** The certification window is
what the plan's gates judge; the research window is run beside it because the gates that
matter most compare the two, and an out-of-sample number means nothing beside an in-sample
one measured under different conditions. A relative construct adds its host's run over each
window, since its objective is a difference, and a hypothesis measured against a benchmark
adds the benchmark's run over each — produced by the runner from the subject's own request
for that window, and held fixed while a perturbation gate moves the subject. Every research
run is made before the certification window is read, so a stall's certification can stop
between the two.

**A stall certifies only a best whose research gates pass on research data.** A cert gate whose
library file says `reads: research` — the search correction the plan pins for the subject's
objective, the gate whose file `deflates` it, beside `walk_forward_consistency` and
`research_plateau`, both of which every plan carries, and `overfit_probability` where the plan
carries it — judges the research window's runs, the trials, the measurements their cards kept
and nothing of the certification window, and a certificate is the conjunction of the gates that
judged, so one of them that judged the subject and refused it fails the certificate whatever
the certification window shows. Reading that window then buys a verdict already known and
spends a look at the one window research never saw. So the research gates are judged first
(`_research_readings`): the correction, then the others in the plan's order, `research_plateau`
last, since it alone costs backtests — two of the research window per parameter it moves, made
only once every cheaper research gate has passed. Before a stall certifies they are judged
twice. In the lane that stalled (`precheck`), on a snapshot that can support a claim, running
nothing: from the measurement the subject card kept, when that measurement was struck the way
certification would strike it now, and from the trials' stored measurements however it was
struck — so the plateau is left to the child. In the certification child itself, on the
research window it has just run, before the certification window is read
(`certify_at_stall`). Either refusal spares the stall: no certification window is read and no
certificate is written. A gate that judged nothing — a plan that carries no correction before
the search has two draws, cards and declared settings together, or a gate that skips on the
research run — spares nothing, since it would judge nothing in the certificate either. The
certificate records each research gate as the child read it, never evaluated again, so a card
another lane records while the window runs does not move it and every backtest is paid once.
`kanso cert run` is the operator's own act and is never spared: every research gate is judged,
the plateau's backtests are not made once another research gate has refused, and the
certification window is read regardless — but a forecast's, below.

**A forecast is certified on one stream, and by hand alone.** A forecaster's card is its stored
answers, scored against the reference its run struck, so what certification runs again is that
card: its panel and reference of the research window (`kanso.research.forecasting.of_run`),
answered afresh by its own bytes under its own seed and compared with the stored answers bit for
bit. One that answers otherwise, or crashes, is refused, since nothing struck of it would be of
the card research kept. The research gates are then judged on the stored answers, the plateau's
moves re-answered over the research window, and once one refuses, the certification window is
not read: the failing certificate says so under `unread` and is no look. Whatever can refuse the
certification without a point of that window is asked before it is read — the snapshot covers the
panel to the window's end, every fold of the window can hold a scored session, the calendar holds
the sessions its last forecasts are for. Only then is the read recorded (`looks.record_read`), by
itself and before it is made, so a run that dies from there on — the forecaster raising in the
window, the process killed — is one look, and one however often it is made again. The window is
then read once, as the panel from the research window's first warmup session to the certification
window's last: the forecaster answers every session of it in one stream, as it would have had
research gone on, so its certification answers follow its research ones with no fresh start, and
its research answers are compared with the card's again inside that stream. The reference is struck
on the certification window in memory and its sha alone kept; the gates that judge the window read
those answers, `param_plateau` by answering the whole stream again for each setting it moves. No
stage of it is bounded in time or memory, since a bound broken after the read would spend a look
on nothing. What it showed is the certificate's `forecast` (`kanso.certify.forecast`).

**Both windows are measured the way a card is.** The objective the certificate records,
and every gate's reading of it, is taken over the workspace's `[research] folds` equal
calendar folds of the window it is read on, the certification window included however
short it is. It is therefore a mean of folds and not of sessions: five sessions in four
folds put two of them in one fold at half a session's weight each, and a fold that holds
no period scores zero, so the certificate's number is not the mean per session of the run
that produced it.

**An inadmissible snapshot fails the plan rather than raising.** A snapshot holding a
dataset whose publication nobody declared, or one whose prices a vendor adjusted as of the
day they were requested, cannot support a point-in-time claim: the first cannot be dated,
the second cannot be fetched again. Certification does not run on it and does not exit
with a code either — every gate of the plan is recorded as failed with the reason, so the
verdict is an ordinary failing verdict that counts toward the failure run and reaches the
operator through the escalation everything else uses. That is the difference between a
gate that cannot reach its context, which passes and says so, and one whose context is
present but inadmissible, which fails.

**A gate the toolbox declares but nothing implements is skipped, not failed.** The
certificate says which gate judged nothing and why, so a plan naming a gate whose
machinery arrives with a later milestone still produces an honest verdict over the gates
that did run.

**A gate that perturbs a parameter runs its window again through this runner** — the
certification window for `param_plateau` and `latency_stress`, the research window for
`research_plateau`. The window is read from the catalog again, a chunk at a time, as the
first run read it, and the perturbed run is extracted by exactly the arithmetic the
unperturbed one was. No window is
held between runs: a certification holds one read and one chunk of the window it is running,
whichever run that is, so what it costs does not grow with the window's length or with how
many runs its plan makes, and a perturbation costs one engine run and one read of the window.
Only the subject's own parameters can move — a sleeve's own configuration fields, or the
construct parameters an attached modifier was composed with — never the capital, the risk
limits or anything else the hypothesis injects. A strategy that refuses a setting
`research_plateau` moved it to — its configuration class rejecting the moved value, the
harness refusing an order it placed there, or its own code raising — has not refused a test:
the card ran where the search left it, so the move is one that kept nothing and the gate
refuses the subject (`MovedRunError`): a stall is spared on that evidence and a certificate
by hand fails on it. Every plan carries that gate, and a refusal there would refuse every
certification of such a best, at every stall. Any other fault of a moved run — one of
kanso's own refusals, a catalog that could not be read, a process out of memory — says
nothing of the move, and refuses the certification as an unmoved run's does (`_ran`). A run
of the certification window that raises, a move of it included, still refuses the
certification, and leaves no certificate: the look a trading subject took at the window is
counted by nothing (`kanso.certify.looks`), so the looks there count one fewer than were taken,
where a forecast's was recorded before it was taken.

**A gate that moves the trades in time reads the window once more.** `entry_timing` prices
the subject's trades at other sessions (`kanso.criteria.timing`), at prices the run does not
carry, so it is handed a reader that reads the certification window again, a chunk at a time
as every run reads it, and folds from each chunk only the readings at the instruments and New
York times of day the trades were struck at — a number per key per session, with the split
schedules the window's definitions carry — and nothing else of the window. No engine runs: the
read is the whole cost, and a plan that does not name the gate never pays it.

**A failed window spares the perturbation backtests, and that read.** The gates are evidence
for a pass, and a certificate is the conjunction of the gates that judged, so once
`embargoed_window` — required of every plan — has judged the subject and refused it, nothing
`param_plateau` could score changes the verdict, nor anything `entry_timing` could price. Those
gates are therefore judged after every other cert gate and, when the window gate failed,
recorded as skipped with the reason instead of running a backtest per parameter or reading the
window again; the certificate lists its gates in the plan's order regardless. A window gate
that judged nothing spares nothing: a skip is an absence of evidence, not a refusal, and the
plateau then refuses a loss itself before moving anything. The research gates were judged
before the window was read, so nothing the window shows spares or moves them.

**A search is priced in full, or no certificate is written.** The deflation a plan must carry
from the search's second draw prices the selection over every card of the hypothesis's family
that ran and acted, under any objective (`kanso.criteria.gates._searched`), against the null
the stored series of the cards scored under the subject's own resample, or the expected
maximum from those cards' spread where they cannot price it: a hypothesis re-pinned to another
objective carries across the strategy the earlier search selected, and it is that search
the certificate prices. The settings the family declares tried outside kanso in the grids
that chose its seeds (`kanso.research.records.prior_trials`) are draws of the same search,
so they join the cards in every count here — the draws, the count of two from which a plan
carries the correction, and the two refusals below — and in no spread, and the
certificate's `n_trials` stays kanso's cards. Two cases are refused before anything runs,
because each would otherwise be a certificate whose correction judged nothing and so
passed. One is a subject behind two or more such draws with fewer than two cards scored in
its objective's units — the carried strategy certified as the first card under its new
objective, or the first card behind a declared grid — whose spread cannot be read
(`unpriced`). The other is a subject scored under an objective whose correction the pinned
plan does not carry, with its threshold, once the search has two draws: `cert run --sha` of
a card from before the re-pin, whose plan was made for the objective the hypothesis has now.
That route is refused too for a subject scored under an objective a cert gate guards —
`entry_timing` on a contribution or a Sharpe — when the plan does not carry the gate with
every parameter set, at any number of cards: its certificate would credit a drift held as
timing.

**Every certificate is a look at its window, and records which.** The looks the subject's
lineage has already taken at a certification window intersecting the subject's
(`kanso.certify.looks`) are counted when the certificate is written, under the write lock its
row is written under, so two certifications of one lineage judged at once are two looks in
the order they were written; the certificate records the window, its look — one more than
those — and the lineage (`holdout`). Two of one subject under one file, plan and engine judged
at once are one certification made twice: the repeat is refused again under that lock
(`certificate.refuse_repeat`), so the one that would be written second leaves the first's file
and row as they were. The window is the subject's, read off the file its run
pinned, and a plan certification makes where none is pinned is shown the looks taken there,
not at the window the hypothesis is registered under now (`plan`'s `sha`), so a card carded
before a re-pin that moved the window is the look after those its planner was told of. The
count is shown and judges nothing: every gate that
judges, the search correction included, does so by the threshold the plan pins at any look, a
stall's precheck as well, and a correction that skips passes at any look as at the first. The
correction's own readings of the search are another count, of the research window rather than
the hold-out, and it prices them itself: each reading is struck at the threshold raised for the
readings of the same search before it (`kanso.criteria.gates.priced`). One struck on a snapshot
that cannot support a claim read no window and records none, nor does a forecast's that a
research gate refused.

The verdict moves the hypothesis and never ends it: a pass certifies it, a fail returns it
to research with the ids of its failing gates recorded where the proposer reads them, and
every `n_fail`-th consecutive failure escalates. The ids alone, because a certification
gate measures the certification window and its evidence carries those numbers; the embargo
does not have an exception for feedback. Ending a line of research is the operator's
decision and `kanso hyp retire` is the whole of it. A pass also
composes the version the certificate implies, because that act follows from the certificate
with no decision left in it, and stops there; a version that cannot be composed escalates
`compose_blocked` and the verdict still stands. A sleeve book and a forecast compose nothing, and
each records that it was certified (`BOOK_CERTIFIED`, `FORECAST_CERTIFIED`).

Engine facts this module relies on (nautilus_trader 1.231.0): a backtest is built and run
in the process certifying by `kanso.nautilus.backtest`, whose window refusal is what keeps a
certification on the window it asked for; every data point carries `ts_event` and
`ts_init` as nanosecond integers, and the difference between them is the publication delay
the availability gate measures.
"""

from __future__ import annotations

import gc
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import partial
from math import inf
from typing import TYPE_CHECKING, Any, ClassVar, Final, cast

from kanso import ext
from kanso.certify import certificate
from kanso.certify import forecast as reporting
from kanso.certify.looks import INADMISSIBLE, UNREAD, Key, read_no_window, record_read
from kanso.certify.looks import looks as looks_at
from kanso.certify.looks import readings as readings_of
from kanso.certify.plan import plan as plan_for
from kanso.certify.power import power, window_params
from kanso.classify.construct import Harness, HostRef
from kanso.classify.construct import get as construct_for
from kanso.criteria import (
    CardRun,
    DatasetFacts,
    ForecastRun,
    GateContext,
    criteria_version,
    gates,
    objectives,
)
from kanso.criteria import catalogue as toolbox
from kanso.criteria.book import PICKS, SelectionNull, combine, selection_null
from kanso.criteria.context import ForecastReading, MovedRunError, skipped
from kanso.criteria.digest import session_edge
from kanso.criteria.library import (
    RETIRED,
    RETIRED_SKIP,
    SEARCH_TRIALS,
    deflation_gate,
    forecast_objectives,
    plannable_for,
    required_cert_gates,
    required_deflation,
    research_gates,
)
from kanso.criteria.objectives import measures_benchmark
from kanso.criteria.run import day_of, midnight_ns
from kanso.criteria.timing import BAR, PRINT, QUOTE, Fold, PriceKey, SessionPrices
from kanso.data.catalog import open_catalog
from kanso.data.closures import calendar_of
from kanso.data.instruments import run_definitions
from kanso.data.manifest import Manifest, catalog_path, manifests
from kanso.data.publication import NANOS_PER_SECOND, PUBLICATION_RULES
from kanso.data.snapshot import Snapshot
from kanso.data.snapshot import read as read_snapshot
from kanso.data.types import type_id_of
from kanso.env.envelope import engine_version
from kanso.errors import Exit, KansoError, PreconditionError
from kanso.forecast import baseline, runner
from kanso.forecast import panel as panels
from kanso.forecast import reference as references
from kanso.forecast.panel import BUILDER, Ints
from kanso.hyp import (
    HYPOTHESIS_FILE,
    Registration,
    host_resolution,
    host_room,
    host_sizing,
    set_status,
)
from kanso.hyp import show as registration_of
from kanso.hyp.registry import hypothesis_of
from kanso.hyp.validate import warmup_start
from kanso.inbox import escalate
from kanso.nautilus import backtest, sizing
from kanso.research import forecasting as fc
from kanso.research import records
from kanso.research.book import BOOK, composition_of, own_draws
from kanso.research.book import searches as book_searches
from kanso.research.lanes import DEFAULT_LANE
from kanso.research.scheduler import CERTIFIABLE as CERTIFIABLE_EVENT
from kanso.schemas import (
    Card,
    Certificate,
    CertificationPlan,
    ConstructRef,
    EvaluatedGate,
    ForecastReport,
    ForecastSpec,
    GateResult,
    Hypothesis,
    NetPerTrade,
    ObjectiveRef,
    ObjectiveResult,
    PeriodStops,
    PlannedGate,
    Power,
    RunRecord,
    StrategyFile,
    VenueModel,
    Verdict,
    load_yaml,
    parse_yaml,
)
from kanso.schemas.certification import HOLDOUT_SKILL
from kanso.screen.pin import covers
from kanso.workspace import find

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from pathlib import Path

    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "CERTIFIABLE",
    "CERT_STAGE",
    "FORECAST_CERTIFIED",
    "LEFT_AT_FORECAST_STALL",
    "LEFT_TO_CHILD",
    "NOTHING_JUDGED",
    "READ_BY_THEN",
    "RESEARCH_FAILED",
    "RESEARCH_REFUSED",
    "TIMING_SPARED",
    "UNIMPLEMENTED",
    "WINDOW_FAILED",
    "ForecastSubject",
    "Measured",
    "Precheck",
    "Subject",
    "certify",
    "certify_at_stall",
    "pinned_sha",
    "precheck",
    "precheck_at_stall",
    "read_precheck",
    "show",
    "subject_run",
    "unpriced",
    "unprovable",
]

CERT_STAGE: Final = "cert"
"""The plan stage certification runs, and the only one a plan holds."""

CERTIFIABLE: Final = frozenset({"classified", "researching", "candidate", "certified"})
"""The statuses certification starts from: a draft has no construct, and the rest are over."""

SKIP_REASON: Final = 200
"""The longest reason a skipped gate records (`kanso.schemas.GateResult.skipped`)."""

BOOK_CERTIFIED: Final = "book_certified"
"""The event a passing sleeve book records in place of a composition: no stage runs a book in
this version, so it is certified and composes no version, and nothing is offered to paper."""

FORECAST_CERTIFIED: Final = "forecast_certified"
"""The event a passing forecast records in place of a composition: a forecaster answers and holds
nothing, so it is certified and composes no version."""

CANDIDATE: Final = "candidate"
CERTIFIED: Final = "certified"
RESEARCHING: Final = "researching"

CERTIFICATE: Final = "certificate"
"""The event kind a finished certification appends, under the hypothesis id."""

CERT_FAILED: Final = "cert_failed"
"""The escalation raised on every `n_fail`-th consecutive certification failure."""

COMPOSE_BLOCKED: Final = "compose_blocked"
"""The escalation raised when a passing certificate's version cannot be composed."""

UNIMPLEMENTED: Final = (
    "the toolbox declares this gate but nothing implements it yet, so it judged nothing"
)

WINDOW: Final = "embargoed_window"
"""The required out-of-sample gate: once it has refused a subject, the verdict is a fail."""

PLATEAU: Final = "param_plateau"
"""The cert gate that costs a backtest per perturbation, judged after all the others."""

LATENCY: Final = "latency_stress"
"""The cert gate that costs a backtest per latency multiple, judged with the plateau."""

RESEARCH_PLATEAU: Final = "research_plateau"
"""The research gate that costs a backtest of the research window per perturbation, judged
after every other research gate."""

RERUNNING: Final = frozenset({PLATEAU, LATENCY, RESEARCH_PLATEAU})
"""The cert gates that re-run the subject, judged after every cheap verdict is in hand: on the
certification window, spared when the window gate has already refused the subject; on the
research window, `research_plateau`, spared when another research gate has refused it, and
never run in the lane, which runs nothing."""

STORED: Final = frozenset({"overfit_probability"})
"""The research gates that read no run in hand: `overfit_probability` scores the trials'
stored measurements on the grid of the subject's newest card, under the reading that card was
struck under, by the installed objective (`records.trial_folds`), and reads none of the settings
a run in hand is struck under, so the lane judges it on a card measured under other
`[research]` settings or another criteria version, where every other research gate judges
nothing, and reads what the child will."""

RESEARCH_FAILED: Final = (
    "a research gate refused the subject on research data and a certificate a gate refused "
    "cannot pass, so the plateau's research-window backtests were not made"
)
"""Why a re-running research gate is skipped once another has refused the subject."""

LEFT_TO_CHILD: Final = (
    "the lane runs nothing: the certification child judges this gate on the research window, "
    "before it reads the certification window"
)
"""Why the lane's precheck records a re-running research gate without judging it."""

LEFT_AT_FORECAST_STALL: Final = (
    "a forecast's stall re-runs nothing and starts no certification child, so this gate is "
    "judged only when the forecaster is certified, on the research window before the "
    "certification window"
)
"""Why a forecast's stall records a re-running research gate without judging it: it starts no
certification child to judge it, and no forecaster is certified at a stall."""

NOTHING_JUDGED: Final = "no research gate the lane read judged the subject"
"""Why a precheck that refused nothing and could read the subject's card is not `ready`: every
reading it made skipped, or was left to certification."""

WINDOW_FAILED: Final = (
    "embargoed_window failed and a certificate whose window failed cannot pass, so the "
    "re-run backtests were not made: a plateau or a slower route around a result the embargo "
    "refused is not evidence"
)

RESEARCH_REFUSED: Final = (
    "a research gate refused the forecaster, so no certificate of it can pass under this plan: "
    "the certification window was not read and no look was taken"
)
"""Why a forecast's every other gate is skipped once a research gate has refused it."""

READ_BY_THEN: Final = (
    "; the certification window had been read by then, so this run counts as a look at it"
)
"""What a forecast's certification that ends without its certificate adds once its window has
been read."""

TIMING: Final = "entry_timing"
"""The cert gate that reads the certification window again, to price the subject's trades at
other sessions; judged with the plateau, and spared with it."""

LAST: Final = RERUNNING | {TIMING}
"""The cert gates judged after every cheap verdict is in hand: the ones that re-run the subject
and the one that reads its window again, each spared once the window gate has refused it."""

TIMING_SPARED: Final = (
    "embargoed_window failed and a certificate whose window failed cannot pass, so the window "
    "was not read again: the timing of a result the embargo refused is not evidence"
)
"""Why `entry_timing` is skipped after a failed window, in words of its own: it re-runs no
backtest, so `WINDOW_FAILED` would say what it did not spare."""

# --- what is being certified --------------------------------------------------


@dataclass(frozen=True)
class Subject:
    """One card of one hypothesis, with everything needed to run it again.

    Every field comes from the record of the run that produced the card rather than from
    the workspace as it stands: the hypothesis bytes the run pinned, the snapshot it was
    pinned to and the venue model the card was costed with. Re-running under anything else
    would compare two different experiments, and the gate that compares the certification
    window against the research one would be comparing nothing.
    """

    hyp: Hypothesis
    construct: ConstructRef
    objective_id: str
    strategy_sha: str
    hypothesis_sha: str
    source: bytes
    snapshot_id: str
    harness: Harness
    venue_model: VenueModel
    capital: float
    folds: int
    period: str
    catalog: Path
    host_source: bytes | None = None
    host_modifiers: tuple[tuple[str, bytes, Mapping[str, Any]], ...] = ()
    grains: tuple[str, ...] = ()
    sleeve_budget: float = 0.0
    sleeve_room: bool = False
    research_prefix: tuple[date, date] | None = None
    certification_prefix: tuple[date, date] | None = None
    """The sessions each window warms on, resolved once when the subject is built so every
    run of a window — the subject's, the host's, a perturbation's — is fed the same span;
    `None` for a hypothesis that declares no warmup."""
    members: tuple[tuple[Subject, float], ...] = ()
    """A sleeve book's members, each the subject its own certification would run — its pinned
    bytes, file, snapshot and venue model, read off the run the book's composition names —
    with its weight; empty for every other subject. A book's run of a window is theirs,
    combined (`kanso.criteria.book.combine`)."""

    @property
    def book(self) -> bool:
        """Whether this subject is a sleeve book, run through its members."""
        return bool(self.members)

    @property
    def certification(self) -> tuple[date, date]:
        """The embargoed window the plan's gates judge."""
        window = self.hyp.windows.certification
        return window.start, window.end

    @property
    def research(self) -> tuple[date, date]:
        """The window the subject was selected on, run again for the gates that compare."""
        window = self.hyp.windows.research
        return window.start, window.end

    def prefix_of(self, window: tuple[date, date]) -> tuple[date, date] | None:
        """The prefix resolved for one of the two windows this subject is run over."""
        return {
            self.research: self.research_prefix,
            self.certification: self.certification_prefix,
        }[window]


@dataclass(frozen=True)
class ForecastSubject:
    """One card of a forecast, read as `Subject` is off the run that produced it: the bytes, the
    hypothesis file and the snapshot that run pinned, the run itself, and `reading`, the answers
    the card kept beside the reference they were scored against, which is what certification
    answers again and compares."""

    hyp: Hypothesis
    spec: ForecastSpec
    construct: ConstructRef
    objective_id: str
    strategy_sha: str
    hypothesis_sha: str
    source: bytes
    snapshot_id: str
    run: RunRecord
    reading: ForecastReading

    venue_model: ClassVar[None] = None
    """A forecaster places no order, so no model charged its card."""

    @property
    def certification(self) -> tuple[date, date]:
        """The embargoed window the plan's gates judge."""
        window = self.hyp.windows.certification
        return window.start, window.end

    @property
    def research(self) -> tuple[date, date]:
        """The window the forecaster was selected on, answered again before the other is read."""
        return runner.research(self.hyp)


@dataclass(frozen=True)
class Measured:
    """What one certification ran: both windows, the host or the benchmark beside them,
    and what the evidence gates read off the certification window's points.

    No point of either window is kept. The evidence the availability and capacity gates
    read is folded from the certification window as the subject's run is handed it
    (`_Evidence`), and a gate that perturbs a parameter reads the window again, a chunk at
    a time, rather than finding it held: a window kept in hand for the perturbations is a
    window's worth of memory for the whole certification, and the window of a hypothesis
    on prints or quotes is what made one too large for any lane.
    """

    certification: CardRun
    research: CardRun
    evidence: _Evidence
    host_certification: CardRun | None = None
    host_research: CardRun | None = None
    benchmark_certification: CardRun | None = None
    benchmark_research: CardRun | None = None
    members: tuple[Measured, ...] = ()
    """A sleeve book's members' own measurements, in its members' order; empty otherwise."""


@dataclass(frozen=True)
class _Researched:
    """The research window's runs: the subject's, and the host's or the benchmark's beside it
    where its objective reads one — everything the search correction reads, run before the
    certification window is."""

    research: CardRun
    host: CardRun | None = None
    benchmark: CardRun | None = None
    members: tuple[_Researched, ...] = ()
    """A sleeve book's members' own research runs, in its members' order; empty otherwise."""
    forecast: ForecastReading | None = None
    """A forecast's answers over the research window with the reference they are scored
    against, `research` then the empty run that stands for the window (`ForecastRun.card`);
    `None` otherwise."""


@dataclass(frozen=True, init=False)
class Precheck:
    """A stall's research gates, judged on research data before any certification window is
    read: what each judged, in the order it was judged (`readings`), or why none was read —
    `reason`, given where there is no reading at all.

    The reading that decides is the first that judged and refused, else the first, else none;
    `gate`, `judged`, `passed`, `evidence` and `reason` are its. The search correction is
    judged first, so they are the correction's unless another research gate spared the stall,
    and a stall is `spared` exactly when some reading judged the subject and refused it.
    `passed` is `None` where the deciding reading judged nothing.

    `measured` says whether the research window was run for it, and every precheck states
    it: `False` in the lane, which runs nothing and reads the measurement the subject card
    kept where it can; `True` in the certification child, on the research window it has just
    run, exactly as the certificate's own research gates read it. The child runs that window
    at every stall it is started for but one on a snapshot that cannot support a claim, where
    certification runs no window at all: its precheck there judges nothing, carries the
    snapshot's reasons as its evidence, and is `False`. A stall that certifies records the
    child's precheck, so it records `True` unless its certificate failed on such a snapshot.

    `unread` is why the lane judged none of the gates that read the subject card's own
    measurement — measured under other settings, no measurement kept, a snapshot that cannot
    support a claim — and `None` where it read it: what a forecast's stall, which starts no
    child to read it instead, records as `ready` turns on it (`ready`, `unjudged`).
    """

    readings: tuple[GateResult, ...]
    measured: bool
    cause: str | None
    unread: str | None

    def __init__(
        self,
        readings: Sequence[GateResult] = (),
        *,
        measured: bool,
        reason: str | None = None,
        unread: str | None = None,
    ) -> None:
        object.__setattr__(self, "readings", tuple(readings))
        object.__setattr__(self, "measured", measured)
        object.__setattr__(self, "cause", reason)
        object.__setattr__(self, "unread", unread)

    @property
    def deciding(self) -> GateResult | None:
        """The first reading that refused the subject, else the first, else `None`."""
        first = self.readings[0] if self.readings else None
        return next((found for found in self.readings if _refused(found)), first)

    @property
    def spared(self) -> bool:
        """Whether a research gate judged the subject and refused it, so no certificate is
        made."""
        return any(_refused(found) for found in self.readings)

    @property
    def unjudged(self) -> str | None:
        """Why the research gates did not judge the subject on what the lane read, or `None`
        where they did, or one refused it: the subject card's measurement unread (`unread`),
        no reading made at all (`reason`), or every reading skipped or left to certification
        (`NOTHING_JUDGED`). A gate that read the card and skipped on its own terms — a
        correction with one draw to price — judged what certification would judge, and is no
        cause."""
        if self.spared:
            return None
        if self.unread is not None:
            return self.unread
        if not self.readings:
            return self.cause or NOTHING_JUDGED
        if all(reading.skipped is not None for reading in self.readings):
            return NOTHING_JUDGED
        return None

    @property
    def ready(self) -> bool | None:
        """What a forecast's stall records of its best, which no child certifies: `False`
        where a research gate judged it and refused it (`spared`); `True` where the lane read
        its card's measurement, some reading judged it and none refused; `None` where they did
        not judge it, and `unjudged` says why."""
        if self.spared:
            return False
        return None if self.unjudged is not None else True

    @property
    def gate(self) -> str | None:
        """The deciding reading's gate, `None` where nothing was read."""
        deciding = self.deciding
        return None if deciding is None else deciding.id

    @property
    def judged(self) -> bool:
        """Whether the deciding reading judged the subject."""
        deciding = self.deciding
        return deciding is not None and deciding.skipped is None

    @property
    def passed(self) -> bool | None:
        """The deciding reading's verdict, `None` where it judged nothing."""
        deciding = self.deciding
        return deciding.passed if deciding is not None and self.judged else None

    @property
    def evidence(self) -> dict[str, object]:
        """The deciding reading's evidence."""
        deciding = self.deciding
        return {} if deciding is None else dict(deciding.evidence)

    @property
    def reason(self) -> str | None:
        """Why the deciding reading judged nothing — or, with no reading, why none was read."""
        deciding = self.deciding
        return self.cause if deciding is None else deciding.skipped

    def payload(self) -> dict[str, object]:
        """The precheck as JSON-shaped data: what a `stalled` event records — the deciding
        reading's keys, and every reading under `gates`."""
        found: dict[str, object] = {
            "gate": self.gate,
            "judged": self.judged,
            "pass": self.passed,
            "measured": self.measured,
            "evidence": self.evidence,
        }
        if self.reason is not None:
            found["reason"] = self.reason
        found["gates"] = [_reading_payload(reading) for reading in self.readings]
        return found


def _refused(reading: GateResult) -> bool:
    """Whether a reading judged the subject and refused it."""
    return reading.skipped is None and not reading.passed


def _reading_payload(reading: GateResult) -> dict[str, object]:
    """One reading as a `stalled` event's `gates` lists it."""
    judged = reading.skipped is None
    found: dict[str, object] = {
        "gate": reading.id,
        "judged": judged,
        "pass": reading.passed if judged else None,
        "evidence": dict(reading.evidence),
    }
    if reading.skipped is not None:
        found["reason"] = reading.skipped
    return found


def read_precheck(payload: Mapping[str, Any]) -> Precheck:
    """A precheck back from its `payload`, as the certification child reports it.

    A payload without `gates` — recorded before a stall judged more than its correction —
    reads as the one reading its own keys state, or as none where they name no gate."""
    listed = payload.get("gates")
    if listed is None:
        listed = [] if payload["gate"] is None else [payload]
    readings = tuple(
        GateResult.model_validate(
            {
                "id": entry["gate"],
                "pass": True if entry["pass"] is None else bool(entry["pass"]),
                "evidence": dict(entry["evidence"]),
                "skipped": entry.get("reason"),
            }
        )
        for entry in listed
    )
    reason = payload.get("reason")
    return Precheck(
        readings,
        measured=bool(payload["measured"]),
        reason=None if readings or reason is None else str(reason),
    )


# --- the entry points ---------------------------------------------------------


def certify(
    ws: Workspace,
    store: StateStore,
    hyp_id: str,
    *,
    sha: str | None = None,
    lane: str = DEFAULT_LANE,
) -> Certificate:
    """Run the plan's certification gates for one card of a hypothesis and record the verdict.

    Plans first when no plan is pinned, and runs the plan that is pinned otherwise, which
    is also where a plan this version can no longer run is refused. Refuses when this
    subject was already certified under this plan version and this engine version, and
    when the target file exists, because a certificate is immutable. The verdict passes
    when every gate that judged something passed.
    """
    made, _ = _certify(ws, store, hyp_id, sha, lane, at_stall=False)
    assert made is not None  # only a stall's certification is spared
    return made


def certify_at_stall(
    ws: Workspace, store: StateStore, hyp_id: str, *, sha: str, lane: str = DEFAULT_LANE
) -> tuple[Certificate | None, Precheck]:
    """Certify the bytes a stall left as the best, unless a research gate refuses them on
    research data.

    `certify`, refusing what it refuses, with the research window run first and the plan's
    research gates judged on that run before the certification window is read — the
    correction for the subject's objective first, `research_plateau` last, its backtests of
    the research window made only once every other has passed — stopping at the first that
    refuses. A refusal returns no certificate beside the precheck that refused: the
    certification window was not read, nothing was written but the plan `certify` pins where
    none is pinned, and the hypothesis's status is as it was. Otherwise the hypothesis becomes
    a candidate there, recorded by a `certifiable` event, and certification goes on exactly as
    `certify` makes it, its certificate recording each research gate as this read it.

    On a snapshot that cannot support a claim certification runs no window at all, at a stall
    as by hand: its failing certificate is written with no move to candidate and no
    `certifiable` event, beside a precheck that judged nothing, `measured` `False`, its
    evidence the snapshot's reasons — the same the certificate's gates fail on. A precheck
    comes back from every stall, so what a stall records is always what its certification
    decided.
    """
    made, checked = _certify(ws, store, hyp_id, sha, lane, at_stall=True)
    assert checked is not None  # a stall's judging always says what it judged, or why not
    return made, checked


_Judged = tuple[
    list[EvaluatedGate],
    ObjectiveResult,
    Power | None,
    NetPerTrade | None,
    PeriodStops | None,
    ForecastReport | None,
]
"""What judging a plan produces: the gates, the objective, the power statement, the window's
net per trade, what its period target did and, for a forecast whose window was read, its report."""


def _certify(
    ws: Workspace, store: StateStore, hyp_id: str, sha: str | None, lane: str, *, at_stall: bool
) -> tuple[Certificate | None, Precheck | None]:
    """The one certification `certify` and `certify_at_stall` make, spared at a stall alone."""
    registration = _registration(ws, store, hyp_id)
    _certifiable(registration)
    subject = _subject(ws, store, hyp_id, sha)
    if at_stall and isinstance(subject, ForecastSubject):
        raise PreconditionError(
            f"{hyp_id} is a forecast, and a forecast is certified by hand alone, never at a stall",
            remedy=f"certify it with `kanso cert run {hyp_id}`",
        )
    plan = plan_for(ws, store, hyp_id, lane=lane, sha=subject.strategy_sha)
    engine = engine_version()
    n_trials = records.n_trials(store, hyp_id)
    _refuse_uncorrected(plan, subject, n_trials + records.prior_trials(store, hyp_id), registration)
    _refuse_unguarded(plan, subject, registration)
    reason = unpriced(store, hyp_id, subject.objective_id, n_trials)
    if reason is not None:
        raise PreconditionError(
            reason,
            remedy=f"research it further with `kanso research begin {hyp_id}` until two cards "
            f"are scored under {subject.objective_id}",
        )
    refuse_repeat = partial(
        certificate.refuse_repeat,
        ws,
        store,
        hyp_id,
        strategy_sha=subject.strategy_sha,
        hypothesis_sha=subject.hypothesis_sha,
        n_trials=n_trials,
        plan_version=plan.plan_version,
        nautilus_version=engine,
        source=subject.source,
    )
    refuse_repeat()

    def spare(readings: Sequence[GateResult]) -> Precheck:
        """The stall's research gates on the research run just made; a candidate if they
        hold."""
        checked = Precheck(readings, measured=True)
        if not checked.spared:
            _candidate(store, registration)
            store.event(CERTIFIABLE_EVENT, hyp_id, {"strategy_sha": subject.strategy_sha})
        return checked

    if not at_stall:
        _candidate(store, registration)
    key = Key(hyp_id, subject.strategy_sha, subject.hypothesis_sha, plan.plan_version, engine)
    judged: _Judged | None
    checked: Precheck | None = None
    if isinstance(subject, ForecastSubject):
        judged = _judge_forecast(ws, store, plan, subject, key)
    else:
        judged, checked = _judge(ws, store, plan, subject, spare if at_stall else None)
    if judged is None:
        return None, checked
    evaluated, objective, stated, struck, stops, report = judged
    read = not read_no_window(gate.evidence for gate in evaluated)
    # The look is counted under the write lock the row is written under, so a certificate of
    # the lineage written while this one was judged — a sibling's lane, a `cert run` by hand —
    # is counted before it, and the next one to write counts this one. A forecast's own recorded
    # read is this look and not one before it, and its family's table is struck here with it. The
    # repeat is asked again first: the same certification may have been written meanwhile.
    with _window_read() if report is not None else nullcontext(), store.transaction():
        refuse_repeat()
        taken = looks_at(store, hyp_id, subject.certification, own=key)
        if report is not None:
            of_family = reporting.family(store, subject.hyp, report, subject.strategy_sha[:7])
            report = report.model_copy(update={"family": of_family})
        made = Certificate(
            hyp_id=hyp_id,
            strategy_sha=subject.strategy_sha,
            hypothesis_sha=subject.hypothesis_sha,
            nautilus_version=engine,
            venue_model=subject.venue_model,
            snapshot_id=subject.snapshot_id,
            criteria_version=criteria_version(),
            plan_version=plan.plan_version,
            construct=subject.construct,
            objective=objective,
            gates=evaluated,
            n_trials=n_trials,
            verdict=_verdict(evaluated),
            created_at=datetime.now(tz=UTC),
            power=stated,
            net_per_trade=struck,
            period_stops=stops,
            holdout=taken.holdout(None if report is None else report.test.level) if read else None,
            forecast=report,
        )
        certificate.write(ws, store, made, subject.source)
    _apply(ws, store, made)
    return made, checked


@contextmanager
def _window_read() -> Iterator[None]:
    """Where a forecast's certification window has been read: whatever ends the certification
    here without its certificate — a refusal, a fault, an operator's interrupt — says the look was
    taken (`READ_BY_THEN`), and ends it as it would have."""
    try:
        yield
    except KeyboardInterrupt as exc:
        raise KeyboardInterrupt(f"interrupted{READ_BY_THEN}") from exc
    except Exception as exc:
        said = exc if isinstance(exc, KansoError) else KansoError(f"{type(exc).__name__}: {exc}")
        raise KansoError(f"{said.message}{READ_BY_THEN}", said.code, said.remedy) from exc


def _candidate(store: StateStore, registration: Registration) -> None:
    """Move the hypothesis to `candidate`: certification is under way."""
    if registration.status != CANDIDATE:
        set_status(store, registration.hyp_id, CANDIDATE)


def show(ws: Workspace, store: StateStore, hyp_id: str) -> Certificate | None:
    """This hypothesis's newest certificate, or `None` when it has none."""
    _registration(ws, store, hyp_id)
    return certificate.latest(store, hyp_id)


def unpriced(store: StateStore, hyp_id: str, objective_id: str, n_trials: int) -> str | None:
    """Why the search behind a card scored under `objective_id` cannot be priced, or `None`.

    The search is priced from `SEARCH_TRIALS` trials on, by the deflation gate the toolbox
    says `deflates` the objective: over every card of the family that ran and acted and the
    settings the family declares tried outside kanso (`records.prior_trials`), with the
    spread of the cards scored in the objective's units. A search of two such draws with
    fewer than two cards in those units has no spread to price it by, and a deflation that
    cannot read its spread skips, which passes — the route a strategy carried across a re-pin
    to another objective took to an uncorrected certificate as the first card scored under
    its new one, and the route a declared grid would take on the
    first card of its hypothesis. `n_trials` is kanso's count of the family's cards; the
    declared settings are added to it here.
    """
    gate = deflation_gate(objective_id)
    prior = records.prior_trials(store, hyp_id)
    if n_trials + prior < SEARCH_TRIALS or gate is None:
        return None
    searched = records.candidates(store, hyp_id)
    scored = len(records.trial_metrics(store, hyp_id, objective_id))
    if searched + prior < SEARCH_TRIALS or scored >= SEARCH_TRIALS:
        return None
    beside = f", beside {prior} settings its family declares tried outside kanso" if prior else ""
    return (
        f"{hyp_id} has {searched} cards that ran and acted behind it and {scored} of them "
        f"scored under {objective_id}{beside}, so {gate} cannot read the spread of the search "
        "that selected this card: it prices the search from two cards in its units"
    )


def precheck_at_stall(
    root: Path, store: StateStore, hyp_id: str, sha: str, *, lane: str = DEFAULT_LANE
) -> Precheck:
    """A stall's plan and its research gates on research data, made in the lane in the place
    of the certification child it would start, on the workspace that child opens.

    Takes the workspace's root and never a workspace. A lane reads `kanso.toml` when it
    starts; the child reads it again (`kanso.certify.child.main`), as `kanso cert run` does,
    so under a daemon an operator has edited `[research] folds`, `return_period` or `capital`
    beneath, the child certifies by the file and the lane remembers the start. Judged on the
    lane's reading, a card measured under the old folds was judged and could be refused —
    the stall spared, a certificate the child would have written withheld — and a plan made
    on it was pinned against folds the child no longer runs. So the workspace is found again
    at `root`, as the child finds it, and both the plan and the precheck are made on that.

    The child turns a fault that is not a refusal into one its lane records and goes on from;
    in the lane nothing does, and the lane dies of it. So the two faults the lane now meets
    in the child's place end as they did in the child. One raised making the plan — a plan
    pinned on a full disk, say — is raised as the refusal the child's report made of it, exit
    1 naming what raised, with `kanso cert run ID` as the way to see it. One raised reading
    the card — a measurement this build cannot decode — reads no gate and says what raised,
    and the stall goes to the child, which judges the research gates on the research run it
    makes: `overfit_probability`, which reads stored measurements there too, judges nothing
    where the subject's own cannot be read (`records.trial_folds`).
    """
    try:
        ws = find(root)
        planned = plan_for(ws, store, hyp_id, lane=lane, sha=sha)
    except KansoError:
        raise
    except Exception as fault:
        raise KansoError(
            f"planning the certification of {sha[:7]} of {hyp_id} raised "
            f"{type(fault).__name__}: {fault}",
            Exit.ERROR,
            remedy=f"certify it by hand with `kanso cert run {hyp_id}` to see the traceback",
        ) from fault
    try:
        return precheck(ws, store, hyp_id, sha, planned)
    except KansoError:
        raise
    except Exception as fault:
        return Precheck(
            measured=False,
            reason=f"reading the newest card of {sha[:7]} raised {type(fault).__name__}: "
            f"{fault}, so the certification child judges it on the research run it makes",
        )


def precheck(
    ws: Workspace, store: StateStore, hyp_id: str, sha: str, plan: CertificationPlan
) -> Precheck:
    """The research gates `plan` carries, judged on the research run the subject card kept.

    Reads, and runs nothing. The subject is the card certification would take: the newest
    card of these bytes, under the hypothesis file its run pinned. Its stored measurement is
    read only when it was struck the way certification in `ws` would strike the research
    window now — the pin's objective, `[research] folds` and `return_period`, the subject's
    capital and the installed `criteria_version` — and otherwise every research gate that
    reads it is recorded as judging nothing, saying which differed, as every research gate is
    for a card that kept no measurement; `overfit_probability`, which reads the trials' stored
    measurements and no run in hand (`STORED`), is judged all the same, as the child will judge
    it on the same grid, so a selection it refuses starts no child whatever the card was
    measured under. A stall reads `ws` as its certification child opens it
    (`precheck_at_stall`). Nor does it judge on a snapshot that cannot support a claim:
    certification runs no window there and judges no research gate, and the failing
    certificate it writes is how that snapshot reaches the operator, so the lane leaves the
    stall to it rather than spare it on a reading certification would not make. Where it does
    judge, each gate is evaluated by its own `evaluate` on the context certification builds
    for it (`_research_context`), the measurement's run in every run slot and the host and
    benchmark it was differenced against beside it, with the trials certification counts: one
    arithmetic, so what this judges is what the certificate's research gates would judge from
    the same run, and `overfit_probability` reads the trials' stored measurements on the
    card's grid exactly as the child will. The correction comes first — or, where the plan
    carries none, a reading saying so — and the others follow in the plan's order, stopping at
    the first that refuses;
    `research_plateau` is recorded as left to the child (`LEFT_TO_CHILD`), since it costs
    backtests of the research window and the lane runs nothing — for a forecast, whose stall
    starts no child, as left to its certification (`LEFT_AT_FORECAST_STALL`). What the lane could
    not read is the precheck's `unread`.

    The same run is what certification makes only where nothing moved since the card was
    measured that the guards cannot see. A run upgraded mid-way to a build that changed a
    return is carded by both builds under one criteria version, which names no engine either,
    so an engine patch moves a return under it too; certification resolves inputs afresh
    rather than reading them off the card — the warmup prefix, from the catalog as it stands,
    which a `kanso data load` adding a session inside the lookback moves, and an attached
    construct's budget and grains, from its host's registration as it stands; and the trials
    are counted when each reading is made. In those cases the certification child's own
    precheck, on the run it makes, is the one the certificate agrees with
    (`certify_at_stall`).

    A card whose run pinned a file without a construct or an objective has no gate to judge
    it by, and reads none: certification refuses that subject itself, with its remedy.
    """
    cards = [card for card in records.cards_of(store, hyp_id) if card.strategy_sha == sha]
    card = cards[-1]
    run = _run_of(store, hyp_id, card.run_id)
    hyp = parse_yaml(
        Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), HYPOTHESIS_FILE
    )
    if hyp.construct is None or hyp.objective is None:
        # Certification refuses this subject outright (`_subject`), with its remedy; there
        # is no objective to judge it by, so the lane reads nothing and leaves the refusal
        # to it.
        return Precheck(
            measured=False,
            reason=f"the newest card of {sha[:7]} was researched without a construct or an "
            "objective, so there is no research gate to judge it by",
        )
    measured = records.measurement_of(store, card)
    if measured is None:
        return _unjudged(
            plan, hyp, f"the newest card of {sha[:7]} kept no measurement to judge it from"
        )
    research = ws.config.research
    reading = measured.forecast
    expected: tuple[tuple[str, object, object], ...] = (
        (
            ("objective", measured.objective.id, hyp.objective.id),
            ("folds", measured.folds, research.folds),
            ("panel builder", reading.reference.builder, BUILDER),
            ("criteria_version", measured.criteria_version, criteria_version()),
        )
        if reading is not None
        else (
            ("objective", measured.objective.id, hyp.objective.id),
            ("folds", measured.folds, research.folds),
            ("return_period", measured.traded.period, research.return_period),
            ("capital", measured.traded.capital, hyp.capital or research.capital),
            ("criteria_version", measured.criteria_version, criteria_version()),
        )
    )
    moved = next(
        (
            f"the newest card of {sha[:7]} was measured under {name} {was}, and "
            f"certification would measure it under {now}"
            for name, was, now in expected
            if was != now
        ),
        None,
    )
    snapshot = read_snapshot(ws, run.snapshot_id)
    blocked = _inadmissible(ws, snapshot)
    if blocked:
        # Certification fails every gate on this snapshot without judging a research gate,
        # and that failing certificate is how such a snapshot reaches the operator.
        return _unsupported(plan, hyp, snapshot, blocked)
    researched = (
        _Researched(reading.run.card(), forecast=reading)
        if reading is not None
        else _Researched(measured.traded, measured.host, measured.benchmark)
    )
    readings = _research_readings(
        store,
        plan,
        hyp,
        run.snapshot_id,
        sha,
        researched,
        measured.folds,
        stop_at_refusal=True,
        unread=moved,
    )
    return Precheck(readings, measured=False, unread=moved)


def _research_order(plan: CertificationPlan, hyp: Hypothesis) -> list[PlannedGate]:
    """The plan's research gates in the order they are judged: the search correction for the
    objective `hyp` pins first, the rest in the plan's order, and the one that re-runs the
    subject last, so every cheap refusal is in hand before a backtest is paid for."""
    correction = deflation_gate(cast("ObjectiveRef", hyp.objective).id)
    reading = research_gates()
    planned = [gate for gate in plan.stage_gates(CERT_STAGE) if gate.id in reading]
    return sorted(planned, key=lambda gate: (gate.id != correction, gate.id in RERUNNING))


def _uncorrected(plan: CertificationPlan, hyp: Hypothesis) -> GateResult | None:
    """The reading that says `plan` carries no search correction for the objective `hyp`
    pins, or `None` when it carries one.

    A plan carries it from the search's second draw — card, or setting of a declared grid —
    so one without it has no search to price, and the correction judges nothing; one made for
    another objective is refused by certification itself.
    """
    objective = cast("ObjectiveRef", hyp.objective).id
    gate = deflation_gate(objective)
    if gate is None or any(found.id == gate for found in plan.stage_gates(CERT_STAGE)):
        return None
    return skipped(
        gate,
        f"plan version {plan.plan_version} carries no {gate}, the search correction for "
        f"{objective}: a plan carries it from {SEARCH_TRIALS} draws, its cards and declared "
        "prior_trials together",
    )


def _unjudged(plan: CertificationPlan, hyp: Hypothesis, reason: str) -> Precheck:
    """A lane precheck that could read no research run: every research gate the plan carries,
    recorded as judging nothing, with the reason — after the plan's word that it carries no
    correction, where it carries none, as `_research_readings` reads it first, so the deciding
    reading is the correction's or that word whatever the lane could read."""
    missing = _uncorrected(plan, hyp)
    return Precheck(
        [
            *([] if missing is None else [missing]),
            *(skipped(gate.id, reason) for gate in _research_order(plan, hyp)),
        ],
        measured=False,
        unread=reason,
    )


def _research_context(
    store: StateStore,
    hyp: Hypothesis,
    planned: PlannedGate,
    snapshot_id: str,
    strategy_sha: str,
    researched: _Researched,
    folds: int,
    *,
    tunable: Mapping[str, float] | None = None,
    rerun: Callable[[Mapping[str, float]], CardRun | ForecastRun] | None = None,
    selection: Callable[[], SelectionNull] | None = None,
) -> GateContext:
    """What a research gate is handed, built from the research window's runs alone.

    Every run slot holds a research run — `run` and the `research_run` slots alike, the host's
    and the benchmark's beside them — and `window` is the research window, so no certification
    run can reach a research gate whatever it reads; the trials are counted as certification
    counts them, and `trial_folds` reads them block by block off the measurements the store
    keeps, on the grid of the subject's newest card (`records.trial_folds`) — never off the
    research run in hand, so the lane and the certification child read one matrix. The search
    correction is handed the readings it judged the search at before
    (`kanso.certify.looks.readings`), none on a sleeve book — read from the store as it stands,
    so the lane's precheck, the child's and the certificate the child writes, none of which
    records a reading before the child has judged, are handed the same, while another
    certification of the family judged at the same time is not seen.
    Nothing the certification window yields is set: no dataset facts, no volume, no cost re-run, no
    session prices. `rerun`, where given, runs the subject over the research
    window again with parameters moved.
    """
    objective = cast("ObjectiveRef", hyp.objective).id
    correction = deflation_gate(objective)
    research = hyp.windows.research
    prior = records.prior_trials(store, hyp.id)
    return GateContext(
        hyp=hyp,
        construct=cast("ConstructRef", hyp.construct).id,
        stage=CERT_STAGE,
        params=dict(planned.params),
        window=(research.start, research.end),
        run=researched.research,
        host_run=researched.host,
        research_folds=folds,
        snapshot_id=snapshot_id,
        strategy_sha=strategy_sha,
        research_run=researched.research,
        host_research_run=researched.host,
        benchmark_run=researched.benchmark,
        benchmark_research_run=researched.benchmark,
        trial_metrics=records.trial_metrics(store, hyp.id, objective),
        trials=max(records.candidates(store, hyp.id) + prior, 1),
        prior_trials=prior,
        trial_folds=lambda blocks: records.trial_folds(store, hyp.id, strategy_sha, blocks),
        trial_series=lambda folds: records.trial_series(store, hyp.id, strategy_sha, folds),
        readings=(
            readings_of(store, hyp.id, planned.id)
            if planned.id == correction and hyp.members is None
            else ()
        ),
        tunable=dict(tunable or {}),
        rerun=rerun,
        selection=selection,
        forecast=researched.forecast,
        research_forecast=researched.forecast,
    )


def _research_readings(
    store: StateStore,
    plan: CertificationPlan,
    hyp: Hypothesis,
    snapshot_id: str,
    strategy_sha: str,
    researched: _Researched,
    folds: int,
    *,
    tunable: Mapping[str, float] | None = None,
    rerun: Callable[[Mapping[str, float]], CardRun | ForecastRun] | None = None,
    stop_at_refusal: bool,
    unread: str | None = None,
    selection: Callable[[], SelectionNull] | None = None,
) -> tuple[GateResult, ...]:
    """The plan's research gates judged on one research run, in the order `_research_order`
    fixes, each by its own `evaluate` on `_research_context`.

    A plan that carries no search correction is read as saying so first (`_uncorrected`). A
    gate nothing implements is recorded as skipped (`UNIMPLEMENTED`). One that re-runs the
    subject is recorded as left to the child where no `rerun` is given (`LEFT_TO_CHILD`) — for
    a forecast, whose stall starts no child, as left to its certification
    (`LEFT_AT_FORECAST_STALL`) — and
    as spared once a reading before it has refused the subject (`RESEARCH_FAILED`), so no
    backtest is made for a certificate that cannot pass. With `stop_at_refusal` — at a stall —
    the readings end at the first that judged and refused. `unread`, where given, is why the
    run in hand is no reading of the arithmetic certification would use — the lane's card,
    measured under other settings — and every gate that reads it is recorded as judging
    nothing for that reason, as `_unjudged` records it, while one that reads no run in hand
    (`STORED`) is judged all the same.
    """
    registry = gates()
    readings: list[GateResult] = []
    missing = _uncorrected(plan, hyp)
    if missing is not None:
        readings.append(missing)
    for gate in _research_order(plan, hyp):
        if unread is not None and gate.id not in STORED:
            readings.append(skipped(gate.id, unread))
            continue
        found = registry.get(gate.id)
        if found is None:
            readings.append(skipped(gate.id, UNIMPLEMENTED))
            continue
        if gate.id in RERUNNING and rerun is None:
            left = LEFT_TO_CHILD if hyp.forecast is None else LEFT_AT_FORECAST_STALL
            readings.append(skipped(gate.id, left))
            continue
        if gate.id in RERUNNING and any(_refused(reading) for reading in readings):
            readings.append(skipped(gate.id, RESEARCH_FAILED))
            continue
        context = _research_context(
            store,
            hyp,
            gate,
            snapshot_id,
            strategy_sha,
            researched,
            folds,
            tunable=tunable,
            rerun=rerun,
            selection=selection,
        )
        reading = found.evaluate(context)
        readings.append(reading)
        if stop_at_refusal and _refused(reading):
            break
    return tuple(readings)


def _refuse_uncorrected(
    plan: CertificationPlan,
    subject: Subject | ForecastSubject,
    n_trials: int,
    registration: Registration,
) -> None:
    """Refuse a subject whose objective's search correction the pinned plan does not carry.

    A plan is made for the objective the hypothesis is registered under, and from the
    search's second draw — `n_trials`, the cards and the declared `prior_trials` together —
    it carries that objective's deflation gate with its threshold. A card scored under
    another — one researched before a re-pin moved the objective, named by `--sha` — would
    be certified with that gate skipping on an objective it does not deflate and its own
    correction absent, so the search that selected it would go unpriced.
    """
    correction = required_deflation(subject.hyp, n_trials)
    if correction is None:
        return
    planned = next((gate for gate in plan.gates if gate.id == correction), None)
    declared = toolbox()[correction].params
    if planned is not None and all(name in planned.params for name in declared):
        return
    raise PreconditionError(
        f"{subject.strategy_sha[:7]} was scored under {subject.objective_id}, and the plan "
        f"pinned for {subject.hyp.id} carries no {correction} with its threshold, the search "
        "correction for it, so the search that selected it would go unpriced",
        remedy=f"certify a card scored under {registration.objective}, as the best is: "
        f"`kanso cert run {subject.hyp.id}`",
    )


def _refuse_unguarded(
    plan: CertificationPlan, subject: Subject | ForecastSubject, registration: Registration
) -> None:
    """Refuse a subject whose objective's guarding cert gates the pinned plan does not carry.

    A plan is made for the objective the hypothesis is registered under, and carries every cert
    gate the toolbox declares `required_for` that one — `entry_timing` on a contribution or a
    Sharpe, `holdout_skill` on a skill — with every parameter set. A card scored under another
    objective — one researched before a re-pin moved it, named by `--sha` — is judged on its
    own, so a plan made for one the gate does not guard would certify a contribution or a Sharpe
    whose timing was never told from its exposure, or a skill its hold-out test never judged.
    """
    unguarded = (
        "a drift it held would be credited as timing"
        if subject.hyp.forecast is None
        else "its skill would be certified without its hold-out test"
    )
    offered = plannable_for(subject.hyp)
    for guard in required_cert_gates(subject.objective_id):
        planned = next((gate for gate in plan.gates if gate.id == guard), None)
        if guard not in offered or (
            planned is not None and all(name in planned.params for name in offered[guard].params)
        ):
            continue
        raise PreconditionError(
            f"{subject.strategy_sha[:7]} was scored under {subject.objective_id}, and the plan "
            f"pinned for {subject.hyp.id} carries no {guard} with every parameter set, which "
            f"every certificate of {subject.objective_id} is judged by, so {unguarded}",
            remedy=f"certify a card scored under {registration.objective}, as the best is: "
            f"`kanso cert run {subject.hyp.id}`",
        )


# --- resolving the subject ----------------------------------------------------


def _registration(ws: Workspace, store: StateStore, hyp_id: str) -> Registration:
    return cast("Registration", registration_of(ws, store, hyp_id))


def _certifiable(registration: Registration) -> None:
    """Refuse a hypothesis whose life has ended, or which was never classified."""
    if registration.status not in CERTIFIABLE:
        raise PreconditionError(
            f"{registration.hyp_id} is {registration.status}, and certification runs on "
            f"{', '.join(sorted(CERTIFIABLE))}",
            remedy=f"a draft is classified with `kanso classify {registration.hyp_id}`; a "
            "hypothesis that is over is replaced by a new one",
        )


def _subject(
    ws: Workspace, store: StateStore, hyp_id: str, sha: str | None
) -> Subject | ForecastSubject:
    """The card to certify, and the run record that says what it was measured against.

    The workspace's extensions are imported first: every run certification makes is made
    in this process, over data that may be of a custom type an extension registers.
    """
    ext.imported(ws)
    chosen = _chosen_sha(store, hyp_id, sha)
    cards = [card for card in records.cards_of(store, hyp_id) if card.strategy_sha == chosen]
    card = cards[-1]
    run = _run_of(store, hyp_id, card.run_id)
    return _subject_of(ws, store, hyp_id, chosen, card, run)


def _subject_of(
    ws: Workspace, store: StateStore, hyp_id: str, chosen: str, card: Card, run: RunRecord
) -> Subject | ForecastSubject:
    """The subject one card of a hypothesis is, read off the run that produced it."""
    hyp = parse_yaml(
        Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), HYPOTHESIS_FILE
    )
    if hyp.construct is None or hyp.objective is None:
        raise PreconditionError(
            f"{hyp_id} was researched without a construct or an objective, so there is nothing "
            "to certify it as",
            remedy=f"run `kanso classify {hyp_id}` and research it again",
        )
    if hyp.forecast is not None:
        return _forecast_subject(ws, store, hyp, chosen, card, run)
    assert card.venue_model is not None  # every card that trades was charged under one
    if hyp.construct.id == BOOK:
        return _book_subject(ws, store, hyp, chosen, card.venue_model, run)
    harness = construct_for(hyp.construct.id, ws).harness(
        hyp, _host(ws, hyp.construct), version=run.host_version
    )
    host_source, modifiers = _host_sources(store, harness.host)
    catalog = catalog_path(ws)
    grains = backtest.grains_of(hyp, host_resolution(ws, store, harness.host))
    windows = hyp.windows
    return Subject(
        hyp=hyp,
        construct=hyp.construct,
        objective_id=hyp.objective.id,
        strategy_sha=chosen,
        hypothesis_sha=run.hypothesis_sha,
        source=store.get_blob(chosen),
        snapshot_id=run.snapshot_id,
        harness=harness,
        venue_model=card.venue_model,
        capital=hyp.capital or ws.config.research.capital,
        folds=ws.config.research.folds,
        period=ws.config.research.return_period,
        catalog=catalog,
        host_source=host_source,
        host_modifiers=modifiers,
        grains=grains,
        sleeve_budget=host_sizing(ws, store, harness.host)
        if harness.host is not None
        else (0.0 if hyp.sizing is None else hyp.sizing.budget),
        sleeve_room=host_room(ws, store, harness.host)
        if harness.host is not None
        else (hyp.sizing is not None and hyp.sizing.cap == "room"),
        research_prefix=backtest.warmup_prefix(
            hyp, (windows.research.start, windows.research.end), catalog, grains
        ),
        certification_prefix=backtest.warmup_prefix(
            hyp, (windows.certification.start, windows.certification.end), catalog, grains
        ),
    )


def _forecast_subject(
    ws: Workspace, store: StateStore, hyp: Hypothesis, chosen: str, card: Card, run: RunRecord
) -> ForecastSubject:
    """A forecast's card as a subject: what it answered, from the measurement it kept.

    Refused where the card kept none — it crashed, or was refused before it answered — and where
    the file its run pinned states another `forecast` block than the hypothesis is registered
    with: the plan is made and checked for the registered one, and the hold-out test divides its
    `max_p` by the family size of the pinned one, so a card from before a family was declared
    would be judged at the family's whole level.
    """
    named = f"{hyp.id}@{chosen[:7]}"
    measurement = records.measurement_of(store, card)
    reading = None if measurement is None else measurement.forecast
    if reading is None:
        raise PreconditionError(
            f"{named} kept no answers to certify: it crashed, or was refused before it answered",
            remedy=f"run `kanso research begin {hyp.id}`, then certify a card that answered",
        )
    if hypothesis_of(ws, store, hyp.id).forecast != hyp.forecast:
        raise PreconditionError(
            f"{named} was carded under another forecast block than {hyp.id} is registered with, "
            "and the plan is made for the registered one, whose family divides max_p",
            remedy=f"certify the best with `kanso cert run {hyp.id}`, or card one under the "
            f"registered block with `kanso research begin {hyp.id}`",
        )
    return ForecastSubject(
        hyp=hyp,
        spec=cast("ForecastSpec", hyp.forecast),
        construct=cast("ConstructRef", hyp.construct),
        objective_id=cast("ObjectiveRef", hyp.objective).id,
        strategy_sha=chosen,
        hypothesis_sha=run.hypothesis_sha,
        source=store.get_blob(chosen),
        snapshot_id=run.snapshot_id,
        run=run,
        reading=reading,
    )


def _book_subject(
    ws: Workspace,
    store: StateStore,
    hyp: Hypothesis,
    chosen: str,
    venue_model: VenueModel,
    run: RunRecord,
) -> Subject:
    """A sleeve book's card as a subject: its composition's members, each read off the run
    the composition names exactly as that member's own certification would read it, with the
    weight the book's rule struck, under the venue model its card was charged under."""
    composition = composition_of(store, chosen)
    members: list[tuple[Subject, float]] = []
    for pinned in composition.members:
        member_run = _run_of(store, pinned.hyp_id, pinned.run_id)
        member_card = next(
            (
                found
                for found in reversed(records.cards_of(store, pinned.hyp_id))
                if found.run_id == pinned.run_id and found.strategy_sha == pinned.strategy_sha
            ),
            None,
        )
        if member_card is None:
            raise PreconditionError(
                f"{hyp.id}: {pinned.hyp_id} has no card of {pinned.strategy_sha[:7]} in run "
                f"{pinned.run_id}, which the book's composition names",
                remedy=f"card the book again with `kanso book card {hyp.id}`",
            )
        member = _subject_of(ws, store, pinned.hyp_id, pinned.strategy_sha, member_card, member_run)
        assert isinstance(member, Subject)  # a book's members are sleeves
        members.append((member, pinned.weight))
    return Subject(
        hyp=hyp,
        construct=cast("ConstructRef", hyp.construct),
        objective_id=cast("ObjectiveRef", hyp.objective).id,
        strategy_sha=chosen,
        hypothesis_sha=run.hypothesis_sha,
        source=store.get_blob(chosen),
        snapshot_id=composition.snapshot_id,
        harness=Harness(
            construct=BOOK,
            hyp=hyp,
            objective_mode="absolute",
            entrypoint="",
            base="",
            template="",
        ),
        venue_model=venue_model,
        capital=composition.capital,
        folds=ws.config.research.folds,
        period=ws.config.research.return_period,
        catalog=catalog_path(ws),
        members=tuple(members),
    )


def _chosen_sha(store: StateStore, hyp_id: str, sha: str | None) -> str:
    """The hypothesis's `best`, or the one card sha the given prefix names.

    A prefix is resolved among this hypothesis's own cards, so a prefix that is unique
    here is accepted however many other blobs the store holds, and one naming a card of
    another hypothesis is refused rather than silently certified.
    """
    if sha is None:
        best, _ = records.best_of(store, hyp_id)
        if best is None:
            raise PreconditionError(
                f"{hyp_id} has no best card, so there is nothing to certify",
                remedy=f"research it with `kanso research begin {hyp_id}` until a card keeps",
            )
        return best
    return records.card_sha(store, hyp_id, sha)


def pinned_sha(store: StateStore, hyp_id: str, sha: str) -> str:
    """The hypothesis file the newest card of these bytes was measured under, as its run
    pinned it — the pin a certification of the card would record."""
    return subject_run(store, hyp_id, sha).hypothesis_sha


def subject_run(store: StateStore, hyp_id: str, sha: str) -> RunRecord:
    """The run that produced the newest card of these bytes: what a certification of them
    is pinned to, and what its lane sized that run's cards by."""
    cards = [card for card in records.cards_of(store, hyp_id) if card.strategy_sha == sha]
    if not cards:
        raise PreconditionError(
            f"{hyp_id} has no card of {sha[:7]}",
            remedy="name a strategy this hypothesis has carded",
        )
    return _run_of(store, hyp_id, cards[-1].run_id)


def _run_of(store: StateStore, hyp_id: str, run_id: str) -> RunRecord:
    """The run that produced the subject card, which is what pinned its data."""
    found = next((run for run in records.runs_of(store, hyp_id) if run.run_id == run_id), None)
    if found is None:  # pragma: no cover - a card's run_id is a foreign key into runs
        raise PreconditionError(f"{hyp_id} has no run {run_id}")
    return found


def _host(ws: Workspace, ref: ConstructRef) -> StrategyFile | None:
    """The certified host strategy a relative construct attaches to, when it names one."""
    if ref.host is None:
        return None
    path = ws.path("strategies", ref.host, "strategy.yaml")
    if not path.is_file():
        raise PreconditionError(
            f"construct.host: {ref.host!r} is not a composed strategy of this workspace",
            remedy="certify and compose the host sleeve before certifying against it",
        )
    return load_yaml(StrategyFile, path)


def _host_sources(
    store: StateStore, host: HostRef | None
) -> tuple[bytes | None, tuple[tuple[str, bytes, Mapping[str, Any]], ...]]:
    """The host version's own sleeve bytes and the constructs already attached to it."""
    if host is None:
        return None, ()
    attached = tuple(
        (ref.construct, store.get_blob(ref.strategy_sha), dict(ref.params or {}))
        for ref in host.attached
    )
    return store.get_blob(host.sleeve.strategy_sha), attached


# --- running both windows -----------------------------------------------------


def _request(
    subject: Subject,
    window: tuple[date, date],
    *,
    host_only: bool = False,
    overrides: Mapping[str, float] | None = None,
    costs: Mapping[str, float] | None = None,
) -> backtest.RunRequest:
    """The backtest one window asks for: the sleeve, or the host with this modifier on it.

    `overrides` moves the subject's own parameters and nothing else. For an absolute
    construct the subject is the sleeve, so they replace fields of its configuration; for
    a relative one the subject is the attached modifier, so they replace the construct
    parameters it was attached with, and the host underneath it is left exactly as it was
    certified. `costs` replaces keys of the venue model's cost block — `latency_ms`, for a
    latency stress — and the venue, the harness and the extraction all read the replaced
    model, as they read the certified one.
    """
    moved = dict(overrides or {})
    venue_model = subject.venue_model.model_dump()
    if costs:
        venue_model["costs"] = {**venue_model["costs"], **costs}
    attached: Sequence[tuple[str, bytes, Mapping[str, Any]]] = ()
    version_source = version_hyp = None
    if subject.host_source is None:
        strategy, own = subject.source, moved
    else:
        strategy, own = subject.host_source, {}
        host = subject.harness.host
        assert host is not None
        version_source, version_hyp = host.sleeve_file, host.sleeve.hyp_id
        attached = (
            subject.host_modifiers
            if host_only
            else (
                *subject.host_modifiers,
                (
                    subject.harness.construct,
                    subject.source,
                    {**dict(subject.construct.params or {}), **_own_budget(subject), **moved},
                ),
            )
        )
    return backtest.RunRequest(
        hyp=subject.hyp,
        strategy_source=strategy,
        window=window,
        snapshot_id=subject.snapshot_id,
        venue_model=venue_model,
        capital=subject.capital,
        modifiers=attached,
        period=subject.period,
        overrides=own,
        grains=subject.grains,
        sleeve_budget=subject.sleeve_budget,
        sleeve_room=subject.sleeve_room,
        prefix=subject.prefix_of(window),
        version_source=version_source,
        version_hyp=version_hyp,
    )


def _own_budget(subject: Subject) -> dict[str, float | bool]:
    """An attached construct's own budget, and its cap, as the parameters its config takes."""
    return sizing.config_fields(subject.hyp.sizing)


def _tunable(subject: Subject) -> dict[str, float]:
    """The subject's own numeric parameters, at the values it was certified at.

    A sleeve's are the numeric fields its configuration class declares beyond the ones the
    hypothesis injects; an attached construct's are the numeric construct parameters it was
    composed with, which is the whole of what a modifier is configured by.
    """
    if subject.book:
        return {
            f"{member.hyp.id}.{name}": value
            for member, _ in subject.members
            for name, value in _tunable(member).items()
        }
    if subject.host_source is None:
        return backtest.tunable(_request(subject, subject.certification))
    return {
        name: value
        for name, value in (subject.construct.params or {}).items()
        if isinstance(value, int | float) and not isinstance(value, bool)
    }


def _research(subject: Subject) -> _Researched:
    """Run the subject over the research window, with the benchmark's run beside it where
    its objective is measured against one and the host's for a relative construct: every
    research run certification makes, made before the certification window is read. A
    sleeve book's are its members', each made as its own certification would make it, and
    combined at the composition's weights."""
    if subject.book:
        own = tuple(_research(member) for member, _ in subject.members)
        return _Researched(
            combine(
                [
                    (weight, found.research)
                    for (_, weight), found in zip(subject.members, own, strict=True)
                ]
            ),
            members=own,
        )
    request = _request(subject, subject.research)
    research = _ran(subject, lambda: backtest.run(request, subject.catalog))
    benchmark, host = _beside(subject, request, subject.research)
    return _Researched(research, host, benchmark)


def _measure(subject: Subject, researched: _Researched | None = None) -> Measured:
    """Run the subject over both windows, with the host beside it for a relative construct.

    The research window's runs come first (`_research`), or are the ones given, and the
    certification window's after them. Every window is read from the catalog a chunk at a
    time and each chunk runs before the next is read, as a card's is (`backtest.run`), so
    the process certifying holds one read
    and one chunk of a window whichever run it is making, and nothing of a window once its
    run has ended. The subject's own run over the certification window is read here rather
    than inside the runner's entry point, because its chunks also pass the evidence fold on
    their way to the engine (`_Evidence`): the delays the availability gate measures and the
    volume the capacity gate compares a day's trading against are taken from the very
    chunks the subject is judged on.

    Every run is made in the process certifying rather than in a child per run, as a card
    is: the subject is a card that already passed the integrity gate and already ran, and
    the window it is run over is fixed here rather than chosen by it. A strategy that
    nevertheless raises stops the certification and says so, so the failure reaches the
    operator as a refusal rather than as a verdict — a card that will not run has not failed
    a test, it has not taken one; only a move of the research plateau at which the author's
    code refused its setting is a verdict, since the card it moves ran (`_ran`). The process
    certifying is the operator's own under `kanso cert run`, and for a stall a child of the
    lane that stalled, watched by that lane under its memory share (`kanso.certify.child`),
    so the daemon lane that asked for it survives to research something else and is left
    holding none of what the windows cost.
    """
    from kanso.nautilus.venue import PRINT_SIZE

    research = _research(subject) if researched is None else researched
    if subject.book:
        own = tuple(
            _measure(member, found)
            for (member, _), found in zip(subject.members, research.members, strict=True)
        )
        weights = [weight for _, weight in subject.members]
        return Measured(
            certification=combine(
                [(w, found.certification) for w, found in zip(weights, own, strict=True)]
            ),
            research=research.research,
            evidence=_merged([found.evidence for found in own]),
            members=own,
        )
    request = _request(subject, subject.certification)
    backtest.stage_of(subject.hyp, subject.certification)
    instruments, chunks = backtest.window_chunks(request, subject.catalog)
    evidence = _Evidence(
        midnight_ns(subject.certification[0]),
        instruments,
        prints=subject.venue_model.costs.limit_fill in PRINT_SIZE,
    )
    certification = _ran(
        subject,
        lambda: backtest.execute_chunked(request, instruments, map(evidence.take, chunks)),
    )
    benchmark_certification, host_certification = _beside(subject, request, subject.certification)
    return Measured(
        certification=certification,
        research=research.research,
        evidence=evidence,
        host_certification=host_certification,
        host_research=research.host,
        benchmark_certification=benchmark_certification,
        benchmark_research=research.benchmark,
    )


def _beside(
    subject: Subject, request: backtest.RunRequest, window: tuple[date, date]
) -> tuple[CardRun | None, CardRun | None]:
    """The benchmark's run over a window where the subject's objective is measured against
    one, then the host's for a relative construct."""
    benchmark = (
        _ran(subject, lambda: backtest.run(backtest.benchmark(request), subject.catalog))
        if measures_benchmark(subject.hyp)
        else None
    )
    host = (
        _ran(
            subject,
            lambda: backtest.run(_request(subject, window, host_only=True), subject.catalog),
        )
        if subject.harness.relative
        else None
    )
    return benchmark, host


def _ran(
    subject: Subject,
    backtest_run: Callable[[], backtest.RunResult],
    *,
    moved: Mapping[str, float] | None = None,
) -> CardRun:
    """One backtest, with an exception turned into a refusal that names what raised — or,
    for a run of the research window with parameters `moved`, where the author's code refused
    the moved setting, into `MovedRunError`, which a perturbation gate reads as a move that
    kept nothing.

    The author's code refused it when its configuration class rejected a moved value, when the
    harness refused an order it placed there, or when what it raised unwound through its own
    file (`backtest.authored`). Anything else a moved run raises — kanso's own refusals of the
    data, a catalog that could not be read, a process out of memory — is no verdict on the
    move, and refuses the certification as a run that is not moved does.

    What the run's engine leaves is collected before the next run begins. A disposed engine
    leaves its orders, positions and components in reference cycles, which only the cyclic
    collector frees and which it reaches when it gets round to them, so a certification
    running one engine after another carried each one's until then: measured on 2026-10-14 on
    eight sessions of one name's quotes, about 150 KB a run, the peak of each run above the
    last's, and nothing of it once collected.
    """
    try:
        return backtest_run().run
    except Exception as exc:
        raised = f"{type(exc).__name__}: {exc}"
        remedy = f"research {subject.hyp.id} further, or certify a card that runs"
        if moved is not None and backtest.authored(exc):
            raise MovedRunError(
                f"{subject.strategy_sha[:7]} raised when certification moved "
                f"{', '.join(f'{name} to {value}' for name, value in moved.items())}: {raised}",
                raised=raised,
                remedy=remedy,
            ) from exc
        if isinstance(exc, KansoError):
            raise
        raise PreconditionError(
            f"{subject.strategy_sha[:7]} raised while certification ran it: {raised}",
            remedy=remedy,
        ) from exc
    finally:
        gc.collect()


# --- what the pinned data supports --------------------------------------------


def unprovable(name: str, manifest: Manifest) -> str | None:
    """Why nothing read off the dataset `name` can support a point-in-time claim, or `None`."""
    if manifest.publication == "unknown":
        return f"{name}: nobody declared when its points became public"
    if manifest.adjusted:
        return (
            f"{name}: its prices are vendor-adjusted as of "
            f"{manifest.as_of or 'the day they were requested'}, so the same request "
            "returns different numbers after the next corporate action"
        )
    return None


def _inadmissible(ws: Workspace, snapshot: Snapshot) -> list[str]:
    """Why this snapshot cannot support a point-in-time claim, or nothing when it can."""
    held = manifests(ws)
    reasons: list[str] = []
    for name in snapshot.datasets:
        manifest = held.get(name)
        if manifest is None:
            reasons.append(f"{name}: this workspace no longer describes it")
        elif (why := unprovable(name, manifest)) is not None:
            reasons.append(why)
    if not reasons and not snapshot.reproducible:
        reasons.append(f"{snapshot.snapshot_id[:12]}: the snapshot records itself irreproducible")
    return reasons


class _Evidence:
    """What the evidence gates read off the certification window, folded a chunk at a time.

    The subject's run over the certification window is handed the window through `take`, a
    chunk at a time, and each chunk is folded here on its way to the engine and handed on
    unchanged: the smallest publication delay seen per instrument and data type, and each
    instrument's traded notional per day. A print its terms mark not lit, handed on as a
    `kanso.nautilus.tape.Unlit`, is a print of its name's `trade` series like any other, its
    delay and its notional counted with theirs. Nothing of a chunk is kept, so the evidence costs
    a number per instrument and type and a number per instrument and day however long the
    window is.

    Only the points from the window's open on are folded. A warmed subject is fed its prefix
    before the window, and the lags and the volume the gates read are the window's own: a
    publication delay observed before the window is not evidence about it.

    A bar's volume counts the instrument's own unit — shares for a share, contracts for a
    perpetual or a future — and the runner strikes a fill's notional as `qty x px x
    multiplier`, so a day's volume is `volume x close x multiplier` of the resolved
    definition the window was run with, read from the same table the extraction reads
    (`backtest.multipliers_of`). A share's multiplier is one; a contract of a thousand DOGE
    is a thousand times the capacity its contract count says, and one of a hundredth of a
    coin a hundredth of it.

    Under the print rules the window carries no bars — they are refused beside quotes — and
    the trade series is the tape the venue fills from, so a name's day's volume is summed from
    its prints instead, each at its own price: `size x price x multiplier` over the day's
    trades, and `capacity_vs_adv` judges a tick hypothesis rather than skipping it. Under
    `touch` and `through` a trade series may be a few prints a session loaded as a signal —
    an operator's session prints, four a day beside a grid of quotes — and summing those
    would read a day's volume a thousandfold too small and refuse every fill against it, so
    prints are read as volume only where the rule says they are the tape (`prints`). Where a
    name carries bars as well, the bars are read and the prints are not, since a day's bars
    already hold its prints' volume and summing both would count it twice.
    """

    def __init__(
        self, opens_ns: int, instruments: Sequence[object], *, prints: bool = False
    ) -> None:
        self.opens_ns = opens_ns
        self.prints = prints
        self.multipliers = backtest.multipliers_of(instruments)
        self.lags: dict[tuple[str, str], float] = {}
        """The smallest delay observed, per instrument and data type, in seconds."""
        self._volume: dict[str, dict[date, float]] = {}
        self._printed: dict[str, dict[date, float]] = {}

    def take(self, groups: Sequence[Sequence[object]]) -> Sequence[Sequence[object]]:
        """Fold one chunk's points from the window's open on, and hand the chunk back."""
        from nautilus_trader.model.data import Bar, TradeTick

        for group in groups:
            for point in group:
                stamped = cast("Any", point)
                if int(stamped.ts_init) < self.opens_ns:
                    continue
                kind = "trade" if isinstance(point, TradeTick) else type_id_of(point)
                key = (_instrument_of(point), kind)
                delay = (int(stamped.ts_init) - int(stamped.ts_event)) / NANOS_PER_SECOND
                self.lags[key] = min(self.lags.get(key, inf), delay)
                if isinstance(point, Bar):
                    name = str(point.bar_type.instrument_id)
                    days = self._volume.setdefault(name, {})
                    day = day_of(int(point.ts_event))
                    days[day] = days.get(day, 0.0) + (
                        float(point.volume) * float(point.close) * self.multipliers.get(name, 1.0)
                    )
                elif self.prints and isinstance(point, TradeTick):
                    name = str(point.instrument_id)
                    days = self._printed.setdefault(name, {})
                    day = day_of(int(point.ts_event))
                    days[day] = days.get(day, 0.0) + (
                        float(point.size) * float(point.price) * self.multipliers.get(name, 1.0)
                    )
        return groups

    @property
    def daily_volume(self) -> dict[str, list[float]]:
        """Each instrument's daily traded notional over the window, oldest first: from its
        bars where the window held any, else from its prints."""
        volumes = {name: [days[day] for day in sorted(days)] for name, days in self._volume.items()}
        for name, days in self._printed.items():
            if name not in volumes:
                volumes[name] = [days[day] for day in sorted(days)]
        return volumes


def _merged(evidences: Sequence[_Evidence]) -> _Evidence:
    """A sleeve book's evidence: the smallest delay any member's window was published under, per
    instrument and type, and each name's daily volume — the same bars whichever member read
    them, so the largest any member folded for a day rather than their sum."""
    first = evidences[0]
    merged = _Evidence(first.opens_ns, (), prints=first.prints)
    for evidence in evidences:
        for key, lag in evidence.lags.items():
            merged.lags[key] = min(merged.lags.get(key, inf), lag)
        for held, into in (
            (evidence._volume, merged._volume),
            (evidence._printed, merged._printed),
        ):
            for name, days in held.items():
                found = into.setdefault(name, {})
                for day, value in days.items():
                    found[day] = max(found.get(day, 0.0), value)
    return merged


def _book_run(
    subject: Subject,
    window: tuple[date, date],
    standing: Sequence[CardRun],
    *,
    overrides: Mapping[str, float] | None = None,
    costs: Mapping[str, float] | None = None,
    moved: bool = False,
) -> CardRun:
    """A sleeve book's run of `window` again with some of it moved, combined at its weights.

    `overrides` are the book's own parameters, each a member's named `<member>.<field>`
    (`_tunable`): a member with one among them is run again with its own moved, through its
    own request, and every other member's run of the window is `standing`'s. `costs` moves
    every member's venue model, so every member is run again under it. `moved` marks a run
    of the research window whose refusal of a moved setting is a verdict (`_ran`).
    """
    parts: list[tuple[float, CardRun]] = []
    for (member, weight), held in zip(subject.members, standing, strict=True):
        prefix = f"{member.hyp.id}."
        own = {
            name[len(prefix) :]: value
            for name, value in (overrides or {}).items()
            if name.startswith(prefix)
        }
        if not own and not costs:
            parts.append((weight, held))
            continue
        request = _request(member, window, overrides=own or None, costs=costs)
        run = _ran(
            member,
            partial(backtest.run, request, member.catalog),
            moved=own if moved and own else None,
        )
        parts.append((weight, run))
    return combine(parts)


def _book_prices(subject: Subject, keys: Sequence[PriceKey]) -> SessionPrices:
    """A sleeve book's certification window read once more for `keys`, through the member whose
    universe holds the most of the names the keys name, the first of them at a tie: one pass, as
    a subject's own is. A book is carded only where one member's universe holds every member's
    (`kanso.research.book`), so that member holds them all; were a name left out, `entry_timing`
    would fail naming it, with the certificate written and the look counted, and never raise
    after the window was read."""
    names = {name for name, _ in keys}
    member, _ = max(subject.members, key=lambda held: len(names & set(held[0].hyp.universe)))
    return _session_prices(member, keys)


def _session_prices(subject: Subject, keys: Sequence[PriceKey]) -> SessionPrices:
    """The subject's certification window read once more and folded to `keys`.

    Read as the subject's own run read it (`backtest.window_chunks`), a chunk at a time, each
    chunk folded and let go before the next is read, so this holds a number per key per session
    and one chunk of the window. Every point is folded at the instant it was published, its
    `ts_init`, the clock the run was handed it on and its fills were struck on, with its
    `ts_event` kept for the dated row a fill struck at it pays. A point of the prefix a warmed
    subject is fed is folded into no session; one published on the evening before the window's
    first New York date, which the window delivers, is that evening's own date's session, the
    date before the first (`Fold`), but for a point of a night session, which is the session's it
    runs into (`backtest.nights_of`). A bar is read at its close and a print at its price; a quote
    keeps its bid and ask. The split schedules are those of the definitions the window was
    resolved with, which the moved trades are restated by and which nothing a gate is handed
    carries otherwise.

    Engine facts this relies on (nautilus_trader 1.231.0): a `Bar` carries its `close` and its
    `bar_type.instrument_id`, a `TradeTick` its `price` and a `QuoteTick` its `bid_price` and
    `ask_price`, each a `Price` that `float` reads, and both ticks their `instrument_id`; every
    point carries `ts_init` and `ts_event` as nanoseconds since the epoch.
    """
    from nautilus_trader.model.data import Bar, QuoteTick, TradeTick

    request = _request(subject, subject.certification)
    instruments, chunks = backtest.window_chunks(request, subject.catalog)
    fold = Fold(
        keys,
        subject.certification,
        backtest.schedules_of(instruments),
        backtest.nights_of(request, instruments),
    )
    for chunk in chunks:
        for group in chunk:
            for point in group:
                if isinstance(point, Bar):
                    close = float(point.close)
                    name = str(point.bar_type.instrument_id)
                    fold.take(BAR, name, point.ts_init, close, close, point.ts_event)
                elif isinstance(point, TradeTick):
                    price = float(point.price)
                    fold.take(
                        PRINT, str(point.instrument_id), point.ts_init, price, price, point.ts_event
                    )
                elif isinstance(point, QuoteTick):
                    fold.take(
                        QUOTE,
                        str(point.instrument_id),
                        point.ts_init,
                        float(point.bid_price),
                        float(point.ask_price),
                        point.ts_event,
                    )
    return fold.prices()


def _dataset_facts(
    ws: Workspace, snapshot: Snapshot, observed: Callable[[Manifest], float]
) -> tuple[DatasetFacts, ...]:
    """Each pinned dataset with the delay it was published under and the one its class needs.

    The delay `observed` of a dataset is the smallest `ts_init - ts_event` seen in the window
    that was just run: per instrument and type for a trading subject (`_Evidence`), which reads
    one size of bar, and per series for a forecast (`_Lags`), whose panel reads two. A dataset the
    window held no point of is recorded as infinitely late, since nothing in it was published too
    early.
    """
    held = manifests(ws)
    return tuple(
        DatasetFacts(
            dataset_id=name,
            type=held[name].type,
            publication=held[name].publication,
            min_lag_s=observed(held[name]),
            required_lag_s=_required_lag(held[name]),
        )
        for name in snapshot.datasets
    )


def _required_lag(manifest: Manifest) -> float:
    """The delay this dataset's class is documented to have, in seconds; zero when none is."""
    rule = PUBLICATION_RULES.get(manifest.publication_rule or "")
    if rule is None or rule.lag is None:
        return 0.0
    return rule.lag.total_seconds()


def _instrument_of(point: object) -> str:
    """The instrument a point belongs to, or the empty name for a market-wide one."""
    inner = getattr(point, "data", point)
    bar_type = getattr(inner, "bar_type", None)
    if bar_type is not None:
        return str(bar_type.instrument_id)
    instrument_id = getattr(inner, "instrument_id", None)
    return "" if instrument_id is None else str(instrument_id)


def _admissibility(ws: Workspace, subject: Subject) -> tuple[Snapshot, list[str]]:
    """The snapshot a subject is judged on and why it cannot support a claim, if it cannot. A
    sleeve book's is its members': the first whose snapshot cannot, with each reason naming
    the member, or the first member's when every one can."""
    if not subject.book:
        snapshot = read_snapshot(ws, subject.snapshot_id)
        return snapshot, _inadmissible(ws, snapshot)
    first: Snapshot | None = None
    for member, _ in subject.members:
        snapshot = read_snapshot(ws, member.snapshot_id)
        first = first or snapshot
        reasons = _inadmissible(ws, snapshot)
        if reasons:
            return snapshot, [f"{member.hyp.id}: {reason}" for reason in reasons]
    assert first is not None  # noqa: S101 - a book holds two members or more
    return first, []


def _facts(
    ws: Workspace, subject: Subject, snapshot: Snapshot, measured: Measured
) -> tuple[DatasetFacts, ...]:
    """Each dataset the subject's runs were pinned to, with the delays its window showed: a
    sleeve book's, every member's snapshot's, each dataset once, at the smallest delay any
    member's window showed it published under (`_merged`)."""

    def observed(dataset: Manifest) -> float:
        return measured.evidence.lags.get((dataset.instrument, dataset.type), inf)

    if not subject.book:
        return _dataset_facts(ws, snapshot, observed)
    found: dict[str, DatasetFacts] = {}
    for member, _ in subject.members:
        held = read_snapshot(ws, member.snapshot_id)
        for fact in _dataset_facts(ws, held, observed):
            found.setdefault(fact.dataset_id, fact)
    return tuple(found[name] for name in sorted(found))


def _selection(
    store: StateStore, subject: Subject, research: CardRun
) -> Callable[[], SelectionNull]:
    """The joint selection null a sleeve book's search correction judges it on, struck once,
    when the gate first asks, from the measurements every member's lineage kept."""
    held: list[SelectionNull] = []

    def strike() -> SelectionNull:
        if not held:
            composition = composition_of(store, subject.strategy_sha)
            held.append(
                selection_null(
                    research.returns,
                    book_searches(store, composition, subject.objective_id, research),
                    composition.weighting,
                    pick=PICKS[subject.objective_id],
                    own_draws=own_draws(
                        store, subject.hyp.id, [member.hyp_id for member in composition.members]
                    ),
                    seed=int(subject.strategy_sha[:16], 16),
                )
            )
        return held[0]

    return strike


# --- judging ------------------------------------------------------------------


def _judge(
    ws: Workspace,
    store: StateStore,
    plan: CertificationPlan,
    subject: Subject,
    spare: Callable[[Sequence[GateResult]], Precheck] | None = None,
) -> tuple[_Judged | None, Precheck | None]:
    """Evaluate the plan's certification gates, measure the objective they judged, state
    what the certification window could resolve from the research window's own dispersion —
    the same statement `cert plan` makes from the card, here from the research window run
    again — and strike the certification window's net per trade from the run the gates
    judged (`net_per_trade`), beside what its period target did over that run.

    The research window is run first and the plan's research gates judged on it
    (`_research_readings`), `research_plateau` re-running the subject over that window, before
    the certification window is read; the certificate records those readings as they were
    taken, in the plan's order beside the rest, and the certification window's gates are
    judged after. `spare`, at a stall, is handed the research readings — taken to the first
    refusal — and a precheck it returns that refused the subject ends the judging there, with
    nothing else judged. By hand every research gate is judged, and once one refuses, the
    plateau's backtests are not made. The precheck `spare` returned comes back beside what was
    judged — at a stall on a snapshot that cannot support a claim, which runs neither window,
    one that judged nothing and says why (`_unsupported`)."""
    planned = plan.stage_gates(CERT_STAGE)
    if not planned:  # pragma: no cover - the planner refuses a plan that reaches no stage
        raise PreconditionError(
            f"plan version {plan.plan_version} of {plan.hyp_id} names no certification gate",
            remedy=f"replan with `kanso cert plan {plan.hyp_id} --replan`",
        )
    objective = objectives()[subject.objective_id]
    snapshot, blocked = _admissibility(ws, subject)
    if blocked:
        return (
            [_blocked(gate, snapshot, blocked) for gate in planned],
            ObjectiveResult(id=objective.id, value=0.0, se=0.0),
            None,
            None,
            None,
            None,
        ), None if spare is None else _unsupported(plan, subject.hyp, snapshot, blocked)
    first = _research(subject)
    parameters = _tunable(subject)

    def rerun_research(overrides: Mapping[str, float]) -> CardRun:
        """The subject over the research window again, with parameters moved, read from the
        catalog a chunk at a time as its first run was. A strategy that refuses the moved
        setting — its configuration rejecting the value, the harness an order it placed, or
        its own code raising (`_ran`) — raises `MovedRunError`, which the plateau records as a
        move that kept nothing: `research_plateau` is in every plan, so a refusal here would
        refuse every certification of a best that runs only where the search left it, at
        every stall."""
        if subject.book:
            standing = [found.research for found in first.members]
            return _book_run(subject, subject.research, standing, overrides=overrides, moved=True)
        request = _request(subject, subject.research, overrides=overrides)
        return _ran(subject, lambda: backtest.run(request, subject.catalog), moved=overrides)

    readings = _research_readings(
        store,
        plan,
        subject.hyp,
        subject.snapshot_id,
        subject.strategy_sha,
        first,
        subject.folds,
        tunable=parameters,
        rerun=rerun_research,
        stop_at_refusal=spare is not None,
        selection=_selection(store, subject, first.research) if subject.book else None,
    )
    checked = None if spare is None else spare(readings)
    if checked is not None and checked.spared:
        return None, checked
    measured = _measure(subject, first)
    value, se = objective.compute(
        measured.certification,
        subject.folds,
        measured.host_certification,
        measured.benchmark_certification,
    )
    researched = objective.compute(
        measured.research, subject.folds, measured.host_research, measured.benchmark_research
    )
    stated = power(*researched, subject.research, subject.certification, window_params(plan))
    facts = _facts(ws, subject, snapshot, measured)
    volume = measured.evidence.daily_volume
    held = [found.certification for found in measured.members]

    def rerun(overrides: Mapping[str, float]) -> CardRun:
        """The subject over the certification window again, with parameters moved, read
        from the catalog a chunk at a time as the first run was."""
        if subject.book:
            return _book_run(subject, subject.certification, held, overrides=overrides)
        request = _request(subject, subject.certification, overrides=overrides)
        return _ran(subject, lambda: backtest.run(request, subject.catalog))

    def rerun_costs(costs: Mapping[str, float]) -> CardRun:
        """The subject over the certification window again under a venue model whose cost
        keys are replaced, the strategy as it was."""
        if subject.book:
            return _book_run(subject, subject.certification, held, costs=costs)
        request = _request(subject, subject.certification, costs=costs)
        return _ran(subject, lambda: backtest.run(request, subject.catalog))

    def session_prices(keys: Sequence[PriceKey]) -> SessionPrices:
        """The certification window read again, folded to the readings at these keys."""
        if subject.book:
            return _book_prices(subject, keys)
        return _session_prices(subject, keys)

    def context(gate: PlannedGate) -> GateContext:
        """What a gate of the certification window reads: both windows' runs and what they
        measured."""
        return GateContext(
            hyp=subject.hyp,
            construct=subject.harness.construct,
            stage=CERT_STAGE,
            params=dict(gate.params),
            window=subject.certification,
            run=measured.certification,
            host_run=measured.host_certification,
            research_folds=subject.folds,
            snapshot_id=subject.snapshot_id,
            strategy_sha=subject.strategy_sha,
            research_run=measured.research,
            host_research_run=measured.host_research,
            benchmark_run=measured.benchmark_certification,
            benchmark_research_run=measured.benchmark_research,
            datasets=facts,
            daily_volume=volume,
            tunable=parameters,
            rerun=rerun,
            rerun_costs=rerun_costs,
            session_prices=session_prices,
        )

    return (
        _window_verdicts(planned, readings, context),
        ObjectiveResult(id=objective.id, value=value, se=se),
        stated,
        net_per_trade(measured.certification),
        measured.certification.period_stops,
        None,
    ), checked


def _window_verdicts(
    planned: Sequence[PlannedGate],
    readings: Sequence[GateResult],
    context: Callable[[PlannedGate], GateContext],
) -> list[EvaluatedGate]:
    """Every gate the plan judges at certification, in the plan's order, once the window is read:
    each research gate as `readings` took it before the window was, never judged again, and
    every other evaluated on what `context` hands it — the ones that re-run the subject or read
    its window again last, and spared once the window gate has refused it."""
    registry = gates()
    research = research_gates()
    taken = {found.id: found for found in readings}
    verdicts: dict[str, EvaluatedGate] = {
        gate.id: _evaluated(gate, taken[gate.id]) for gate in planned if gate.id in research
    }
    for gate in _perturbation_last([gate for gate in planned if gate.id not in research]):
        implemented = registry.get(gate.id)
        if implemented is None:
            verdicts[gate.id] = _skipped(
                gate, RETIRED_SKIP if gate.id in RETIRED else UNIMPLEMENTED
            )
            continue
        if gate.id in LAST and _window_failed(verdicts):
            verdicts[gate.id] = _skipped(
                gate, WINDOW_FAILED if gate.id in RERUNNING else TIMING_SPARED
            )
            continue
        verdicts[gate.id] = _evaluated(gate, implemented.evaluate(context(gate)))
    return [verdicts[gate.id] for gate in planned]


def _judge_forecast(
    ws: Workspace,
    store: StateStore,
    plan: CertificationPlan,
    subject: ForecastSubject,
    key: Key,
) -> _Judged:
    """`_judge` for a forecast (module docstring, "A forecast is certified on one stream"): the
    card answered again and compared, the research gates judged on its stored answers, and only
    where none refused the read recorded under `key` and the certification window judged.

    The order is what it guards: whatever ends it above `record_read` leaves the window unread
    and no look, and whatever ends it below, but a kill, says the look was taken
    (`_window_read`)."""
    planned = plan.stage_gates(CERT_STAGE)
    hyp, card = subject.hyp, subject.reading
    objective = forecast_objectives()[subject.objective_id]
    nothing = ObjectiveResult(id=objective.id, value=0.0, se=0.0)
    snapshot = read_snapshot(ws, subject.snapshot_id)
    blocked = _inadmissible(ws, snapshot)
    if blocked:
        gates_failed = [_blocked(gate, snapshot, blocked) for gate in planned]
        return gates_failed, nothing, None, None, None, None
    _certifiable_window(ws, subject, snapshot)
    forecasting = fc.of_run(ws, store, subject.run, hyp, ws.config.research.folds)
    request = fc.request(
        hyp, forecasting, subject.source, subject.snapshot_id, budget_s=None, mem_cap_gb=None
    )
    _reproduced(subject, runner.card(request), card.reference.days)
    readings = _research_readings(
        store,
        plan,
        hyp,
        subject.snapshot_id,
        subject.strategy_sha,
        _Researched(card.run.card(), forecast=card),
        card.reference.folds,
        tunable=runner.tunable(subject.source),
        rerun=runner.rerun(request),
        stop_at_refusal=False,
    )
    stated = power(
        *objective.compute(card.run, card.reference),
        subject.research,
        subject.certification,
        window_params(plan),
    )
    refused = [found.id for found in readings if _refused(found)]
    if refused:
        return _unread(planned, readings, refused), nothing, stated, None, None, None
    record_read(store, key)
    with _window_read():
        return _judge_holdout(ws, plan, subject, snapshot, readings, stated)


def _judge_holdout(
    ws: Workspace,
    plan: CertificationPlan,
    subject: ForecastSubject,
    snapshot: Snapshot,
    readings: Sequence[GateResult],
    stated: Power | None,
) -> _Judged:
    """A forecast's certification window read, answered and judged: the one place it is read
    before the bytes pass, after which `kanso forecast next` reads it too.

    The panel runs from the research window's first warmup session to the certification window's
    last and is answered in one stream, whose first answers must be the card's. The gates of the
    window read its answers against the reference struck on it, beside the card's own, and a
    setting `param_plateau` moves is answered over the same stream."""
    hyp, card = subject.hyp, subject.reading
    first, last = subject.research[0], subject.certification[1]
    lags = _Lags(midnight_ns(subject.certification[0]))
    panel = panels.build(
        open_catalog(ws),
        subject.spec,
        (first, last),
        resolution=hyp.resolution,
        warmup=hyp.warmup.sessions if hyp.warmup is not None else 0,
        seen=lags,
    )
    reference = references.build(
        panel,
        subject.spec,
        loss=card.reference.loss,
        folds=card.reference.folds,
        window=subject.certification,
    )
    seed = runner.seed_of(subject.snapshot_id, subject.source)

    def answer(overrides: Mapping[str, runner.Setting]) -> runner.ForecastResult:
        """The forecaster over the whole stream, with parameters moved."""
        span = (panel.days[0], last)
        return runner.stream(panel, reference, subject.source, overrides, span, seed=seed)

    made = answer({})
    _reproduced(subject, made, reference.days)
    held = ForecastReading(made.run, reference)
    facts = _dataset_facts(ws, snapshot, lambda dataset: lags.found.get(dataset.filed_under, inf))
    tunable = runner.tunable(subject.source)
    rerun = runner.moved(answer, _another_card(subject))

    def context(gate: PlannedGate) -> GateContext:
        """What a gate of the certification window reads: both windows' answers."""
        return GateContext(
            hyp=hyp,
            construct=subject.construct.id,
            stage=CERT_STAGE,
            params=dict(gate.params),
            window=subject.certification,
            run=held.run.card(),
            research_folds=card.reference.folds,
            snapshot_id=subject.snapshot_id,
            strategy_sha=subject.strategy_sha,
            research_run=card.run.card(),
            datasets=facts,
            tunable=tunable,
            rerun=rerun,
            forecast=held,
            research_forecast=card,
        )

    verdicts = _window_verdicts(plan.stage_gates(CERT_STAGE), readings, context)
    objective = forecast_objectives()[subject.objective_id]
    value, se = objective.compute(held.run, held.reference)
    test = next(gate for gate in verdicts if gate.id == HOLDOUT_SKILL)
    assert test.skipped is None  # `_refuse_unguarded` refused a plan without its max_p
    return (
        verdicts,
        ObjectiveResult(id=objective.id, value=value, se=se),
        stated,
        None,
        None,
        reporting.report(hyp, held, card, objective, test),
    )


def _certifiable_window(ws: Workspace, subject: ForecastSubject, snapshot: Snapshot) -> None:
    """Refuse a forecast whose certification window could never be judged, off the manifests and
    the calendar alone: the run's snapshot does not cover the panel to the window's end, one of
    the window's folds can hold no scored session, or the calendar ends before the sessions its
    last forecasts are for."""
    hyp, spec = subject.hyp, subject.spec
    definitions = run_definitions(ws, hyp.universe, subject.research[0])
    calendar = calendar_of(definitions[spec.target.instrument])
    assert calendar is not None  # the run's begin refused a market without one
    warmup = hyp.warmup.sessions if hyp.warmup is not None else 0
    first, _ = warmup_start(calendar, subject.research[0], warmup)
    last = subject.certification[1]
    wanted, daily = baseline.series(ws, hyp)
    short = [
        key for key in wanted if not covers(ws, snapshot, [key], (first, last), definitions, daily)
    ]
    if short:
        named = ", ".join(" ".join(part for part in key if part) for key in short)
        raise PreconditionError(
            f"the snapshot {snapshot.snapshot_id[:12]} that {subject.strategy_sha[:7]} was carded "
            f"on does not cover {named} over {first}..{last}, the warmup to the end of the "
            "certification window",
            remedy="load the data and run `kanso data snapshot`, then "
            f"`kanso research begin {hyp.id}` for a card on it",
        )
    try:
        references.scorable(calendar, spec, subject.certification, subject.reading.reference.folds)
    except PreconditionError as exc:
        raise PreconditionError(
            exc.message, remedy=f"{exc.remedy}; then `kanso research begin {hyp.id}`"
        ) from exc


def _another_card(subject: ForecastSubject, that: str = "answers") -> str:
    """The way out of a card that cannot be certified as it was answered: another one, which the
    same bytes will not be where the fault is theirs."""
    return (
        f"run `kanso research begin {subject.hyp.id}`, then certify a card that {that}; a "
        "forecaster that fails this way again has to be changed"
    )


def _reproduced(
    subject: ForecastSubject, result: runner.ForecastResult, days: Sequence[date]
) -> None:
    """Refuse a run of the subject's bytes that crashed, or whose answers over the origins its
    card answered are not the card's, bit for bit."""
    sha7, hyp_id = subject.strategy_sha[:7], subject.hyp.id
    if result.crashed:
        said = (result.traceback_tail or "").strip().splitlines()
        tail = f": {said[-1]}" if said else ""
        raise PreconditionError(
            f"{sha7} of {hyp_id} did not answer again: {result.reason}{tail}",
            remedy=_another_card(subject),
        )
    found = reporting.differs(result.run, subject.reading.run, days)
    if found is None:
        return
    day, h, now, was = found
    raise PreconditionError(
        f"{sha7} of {hyp_id} does not reproduce its card: at {day} for {h} session(s) ahead it "
        f"answered {now!r}, and the card holds {was!r}; numpy, Python or the platform moved "
        "since, or it reads more than its history",
        remedy=_another_card(subject, "answers the same twice"),
    )


def _unread(
    planned: Sequence[PlannedGate], readings: Sequence[GateResult], refused: Sequence[str]
) -> list[EvaluatedGate]:
    """The gates of a forecast its research gates `refused`, in the plan's order: each of those
    as it was read, and every other as judging nothing, with the refusals as why its window was
    never read. A gate the toolbox retired since the plan was pinned says only that."""
    taken = {found.id: found for found in readings}
    return [
        _evaluated(gate, taken[gate.id])
        if gate.id in taken
        else _skipped(gate, RETIRED_SKIP)
        if gate.id in RETIRED
        else _skipped(gate, RESEARCH_REFUSED, {UNREAD: list(refused)})
        for gate in planned
    ]


class _Lags:
    """The smallest publication delay of each series a forecast's panel read, in seconds, over its
    points from the certification window's open on: what `_Evidence` folds for a trading
    subject."""

    def __init__(self, opens_ns: int) -> None:
        self.opens_ns = opens_ns
        self.found: dict[panels.FiledUnder, float] = {}

    def __call__(self, series: panels.FiledUnder, stamps: Ints, events: Ints) -> None:
        """Fold one read of one series: its publication instants and its event ones."""
        inside = stamps >= self.opens_ns
        if inside.any():
            delay = float((stamps[inside] - events[inside]).min()) / NANOS_PER_SECOND
            self.found[series] = min(self.found.get(series, inf), delay)


def net_per_trade(run: CardRun) -> NetPerTrade | None:
    """The certification window's mean net per trade, from the run certification made of it.

    Struck here, once, from the run every gate judged — never by running the window again —
    so whoever reads it off the certificate reads the number the certificate was judged on
    (`kanso.criteria.digest.session_edge`). `None` for a window
    that closed no trade.
    """
    edge = session_edge(run)
    if edge is None:
        return None
    value, se, sessions, trades = edge
    return NetPerTrade(
        net_per_trade_bp=value,
        net_se_session=se,
        net_t=None if not se else value / se,
        sessions_with_trades=sessions,
        trades=trades,
    )


def _perturbation_last(planned: Sequence[PlannedGate]) -> list[PlannedGate]:
    """The plan's cert gates with the ones that cost a backtest per move, or a read of the
    window, last.

    Every cheap verdict is then in hand before the expensive ones are paid for, the window
    gate's among them, which is the one that decides whether they are paid for at all. Only
    the judging is reordered: the certificate lists the gates in the plan's order.
    """
    return sorted(planned, key=lambda gate: gate.id in LAST)


def _window_failed(verdicts: Mapping[str, EvaluatedGate]) -> bool:
    """Whether the out-of-sample gate judged this subject and refused it.

    A window gate that skipped is an absence of evidence rather than a refusal, and spares
    nothing: the plateau then runs, and refuses a loss itself before moving anything.
    """
    window = verdicts.get(WINDOW)
    return window is not None and window.skipped is None and not window.passed


def _evaluated(planned: PlannedGate, result: GateResult) -> EvaluatedGate:
    """One gate's verdict, with the values it was given and the evidence it produced."""
    return EvaluatedGate.model_validate(
        {
            "id": result.id,
            "stage": planned.stage,
            "params": dict(planned.params),
            "evidence": dict(result.evidence),
            "pass": result.passed,
            "skipped": result.skipped,
        }
    )


def _skipped(
    planned: PlannedGate, reason: str, evidence: Mapping[str, object] | None = None
) -> EvaluatedGate:
    """A gate that could not judge, recorded as passing and saying what it lacked."""
    return EvaluatedGate.model_validate(
        {
            "id": planned.id,
            "stage": planned.stage,
            "params": dict(planned.params),
            "evidence": dict(evidence or {}),
            "pass": True,
            "skipped": reason,
        }
    )


def _blocked(planned: PlannedGate, snapshot: Snapshot, reasons: Sequence[str]) -> EvaluatedGate:
    """A gate that would have judged data nothing can vouch for, recorded as failed."""
    return EvaluatedGate.model_validate(
        {
            "id": planned.id,
            "stage": planned.stage,
            "params": dict(planned.params),
            "evidence": {"snapshot_id": snapshot.snapshot_id, INADMISSIBLE: list(reasons)},
            "pass": False,
        }
    )


def _unsupported(
    plan: CertificationPlan, hyp: Hypothesis, snapshot: Snapshot, reasons: Sequence[str]
) -> Precheck:
    """A stall's precheck on a snapshot that cannot support a claim: certification runs no
    window there and judges no research gate, so neither the lane nor the child judges one,
    and each records every research gate the plan carries as judging nothing, with the
    evidence the certificate's own gates fail on (`_blocked`). The correction for the
    objective `hyp` pins is read first whether or not the plan carries it, as a plan that
    carries none is read first everywhere else (`_uncorrected`), so the deciding reading is
    always the correction's."""
    evidence = {"snapshot_id": snapshot.snapshot_id, INADMISSIBLE: list(reasons)}
    reason = (
        f"snapshot {snapshot.snapshot_id[:12]} cannot support a claim, so certification runs "
        "no window on it and judges no research gate: its evidence says why"
    )
    missing = _uncorrected(plan, hyp)
    ids = [
        *([] if missing is None else [missing.id]),
        *(gate.id for gate in _research_order(plan, hyp)),
    ]
    return Precheck(
        [
            GateResult.model_validate(
                {"id": gate, "pass": True, "evidence": evidence, "skipped": reason}
            )
            for gate in ids
        ],
        measured=False,
        unread=reason,
    )


def _verdict(evaluated: Sequence[EvaluatedGate]) -> Verdict:
    """A pass exactly when every gate that judged something passed."""
    judged = [gate for gate in evaluated if gate.skipped is None]
    return "pass" if all(gate.passed for gate in judged) else "fail"


# --- what the verdict does ----------------------------------------------------


def _apply(ws: Workspace, store: StateStore, made: Certificate) -> None:
    """Move the hypothesis, and tell the operator on the failure cadence.

    A failing verdict never ends anything. It returns the hypothesis to research and
    escalates on every `n_fail`-th consecutive failure, because how many times an idea
    has failed to certify is worth saying out loud and is not the framework's decision to
    act on. Only an operator ends a line of research, with `kanso hyp retire`.
    """
    hyp_id = made.hyp_id
    store.event(
        CERTIFICATE,
        hyp_id,
        {
            "sha": made.sha7,
            "verdict": made.verdict,
            "plan_version": made.plan_version,
            "nautilus_version": made.nautilus_version,
        },
    )
    if made.verdict == "pass":
        _set_failures(store, hyp_id, 0)
        set_status(store, hyp_id, CERTIFIED)
        if made.construct.id == BOOK:
            store.event(BOOK_CERTIFIED, hyp_id, {"sha": made.sha7, "composed": None})
            return
        if made.venue_model is None:
            store.event(FORECAST_CERTIFIED, hyp_id, {"sha": made.sha7, "composed": None})
            return
        _compose(ws, store, made)
        return
    failures = _set_failures(store, hyp_id, _failures(store, hyp_id) + 1)
    set_status(store, hyp_id, RESEARCHING)
    if failures % ws.config.certify.n_fail:
        return
    failing = ", ".join(gate.id for gate in made.gates if gate.skipped is None and not gate.passed)
    escalate(
        ws,
        store,
        CERT_FAILED,
        hyp_id,
        f"{failures} consecutive certification failures over {made.n_trials} trials;"
        f" {made.sha7} failed on {failing}",
    )


def _compose(ws: Workspace, store: StateStore, made: Certificate) -> None:
    """Compose the version a passing certificate implies, and stop there.

    The version follows from the certificate with no decision left in it — which construct,
    which host — and a loop that runs indefinitely cannot stop at every certificate to ask
    for a command with one possible form, so it is made here. Composing is also what puts an
    idle hypothesis attached to a sleeve back in the queue, and what gives an attached
    construct the host it researches against.

    **Composing never fails the certification.** The certificate is written and immutable
    before this runs, so a refusal — a scope that moved since the run, a host the construct
    was not measured against, a book below its maintenance floor — is escalated as
    `compose_blocked` naming the hypothesis and the way out, and the verdict stands.
    """
    # Composition reads certificates; this is the one call back the other way, so the
    # import is deferred and the cycle exists only while a verdict is being applied.
    from kanso.strategy import compose

    try:
        compose(ws, store, made.hyp_id)
    except KansoError as error:
        escalate(
            ws,
            store,
            COMPOSE_BLOCKED,
            made.hyp_id,
            f"a passing certificate of {made.sha7} could not be composed: {error.message}",
            actions=str(error.remedy or ""),
        )


def _failures(store: StateStore, hyp_id: str) -> int:
    """How many certifications of this hypothesis have failed in a row."""
    row = store.connection.execute(
        "SELECT consecutive_cert_failures FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return int(row[0])


def _set_failures(store: StateStore, hyp_id: str, count: int) -> int:
    store.connection.execute(
        "UPDATE hypotheses SET consecutive_cert_failures = ? WHERE hyp_id = ?", (count, hyp_id)
    )
    return count
