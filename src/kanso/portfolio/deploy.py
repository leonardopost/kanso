"""Deployment: admitting composed versions to a stage, funding them, and restarting the node.

`deploy --stage S` is the only way a version reaches a stage. It admits what composition
produced, applies the capital rule, validates what the stage's execution client declares,
renders the node configuration and (re)starts the node. Each step is a refusal waiting to
happen, and each refusal exists because the alternative is a book nobody intended.

* **A halted stage stays halted.** The kill switch is the operator's, and a deployment that
  cleared it by starting a node would make the switch advisory.
* **An engine pin must match.** A version was certified under one engine; running it under
  another is running something that was never measured. The way out is a plain `cert run` on
  the same commit under the new engine, not a deployment that looks away.
* **A stage needs data at or after the forward window's start.** The forward window is what a
  deployed book lives in and the only window nothing may backtest, so a stage with no data in
  it has nothing to trade and nothing to be judged on.
* **A wall-clock execution client cannot be fed a replay, or run at any speed but one.** A
  broker matches against current prices; feeding it history would fill orders at prices
  unrelated to the data that triggered them.
* **Versions sharing a venue must agree about it.** One venue is one account and one
  exchange, built as the card's venue was: two versions on it certified under different
  account types, currencies, `limit_fill` rules, latencies or books are refused before the
  stage is written, so a refusal leaves the file, the strategy files and the rows as they
  were — rather than when the node is built, after the stage already records the pair, or
  never, on a stage with no new data to run.
* **Real capital needs a named approval on record, per version.** `deploy --stage live`
  refuses a version that has none, so editing `portfolio.yaml` by hand can never move real
  money — the file says what is deployed, and the approval says what was allowed.
* **A stage node executes against the simulated venue, so a wall-clock client is refused.**
  The node this version builds is a bounded run: it releases what the catalog holds that the
  stage has not replayed, flattens and returns — which is what a `clock: replay` client
  declares it is fed by. A `clock: wall` client fills against current prices and needs a node
  that outlives the command; running one through this node would fill every order in
  simulation while the stage record — and the gates that read it — called the money the
  broker's. The refusal comes after the approval check, so real capital still fails first for
  the approval it is missing rather than for the node it would have run in.

**Capital is inherited, then rationed.** A new version of a strategy the stage already holds
takes its predecessor's share; anything else takes the largest slice the limits leave. A
strategy that would be funded at nothing is not deployed at all: it is escalated as
`deploy_blocked`, because a version trading no size produces no evidence and would sit on a
stage forever without ever becoming promotable.

**A version is judged at the capital it is given.** Its expectation — the value, error and
period count its paper and live gates strike their band from — was measured at one capital,
and a stage that funds it with another reads its objective on that other: a strategy whose
dollar result does not scale with the money it is handed reads a contribution in basis points
of the capital that many times larger or smaller. So a version admitted at a share other than
the one its expectation was struck at — or one composed before an expectation recorded its
capital — has it measured again at the share (`kanso.strategy.restruck`, one run over the
certification window) before anything is written, and the strategy file, its row and an
`expected` event carry the new one. Composition strikes it at the paper share in the first
place, and `promote` at the live share before it records the approval, so this is a share
the limits have since moved, a demoted version's return to paper, or an upgraded
workspace's first deploy. A measurement that refuses — a book below its maintenance floor at
the smaller share — blocks that version and nothing else: it is not admitted, it is
escalated as `deploy_blocked` with `kanso strat retire` as the way out, and the rest of the
stage deploys, so one version a share cannot hold never halts a stage every other version
is on. It is measured again, and refused again, at each deploy of the stage until it is
retired or funded at a share its book holds.

**A node flattens before every stop, so a stage always restarts flat.** Simulated execution
keeps no position across a restart, and the alternative — a record claiming a book the new
node does not hold — loses positions silently. Each redeploy therefore closes a window and
realises its result into the record the paper and live gates read. The monitor joins every
window a version has closed on a stage into one run (`kanso.monitor.realised`), and the next
window resumes at the stage clock, so a redeploy shortens nothing those gates read: what it
costs is the flatten at the seam and, for a version that declares no `warmup`, the sessions
after it that its indicators spend filling.

**Every window is a read of each version's forward window.** Every stage window reaches each
version's forward window — deploy refuses one that does not — so every window is a read of it,
and the version a look of its sleeve's lineage there (`kanso.certify.looks`); the read is on
record before the window's result is, so no realised P&L is ever on record without it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from math import isclose
from typing import TYPE_CHECKING, Final

from kanso import strategy as strategies
from kanso.certify.looks import STAGE, ForwardRead, record_read
from kanso.criteria.run import day_of
from kanso.data.manifest import Manifest, manifests
from kanso.env.envelope import engine_version
from kanso.errors import ApprovalError, KansoError, PreconditionError
from kanso.inbox import escalate
from kanso.nautilus import node
from kanso.nautilus.cross_section import without_markers
from kanso.nautilus.node import Placement, StageNode, StageRun
from kanso.nautilus.sizing import SIZING_BUDGET, SIZING_ROOM
from kanso.portfolio import files, records
from kanso.portfolio.capital import assign
from kanso.portfolio.clients import check_runnable
from kanso.portfolio.clients import get as exec_client
from kanso.replay import record
from kanso.replay.record import Intent, Point, Session
from kanso.replay.run import last_day
from kanso.replay.target import Target
from kanso.replay.target import resolve as resolve_target
from kanso.schemas import (
    Expectation,
    Limits,
    Stage,
    StrategyFile,
    StrategyVersion,
    check_execution_client,
)
from kanso.schemas.strategy import PAPER_STATES
from kanso.strategy import files as strategy_files
from kanso.strategy import impl as strategy_impl

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.portfolio.records import StageResult
    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "BLOCKED",
    "LIVE",
    "PAPER",
    "RETIRED",
    "Admitted",
    "Deployment",
    "clock_of",
    "budgets",
    "deploy",
    "record_expected",
    "restrike",
    "served_to",
]

BLOCKED: Final = "deploy_blocked"
"""The escalation a stage with no capital left to give produces."""

PAPER: Final = "paper"
LIVE: Final = "live"
RETIRED: Final = "retired"


@dataclass(frozen=True)
class Admitted:
    """One version this deployment put on the stage, and the money it was given."""

    strategy_id: str
    version: int
    capital: float
    joined_at: datetime
    replaced: int | None = None

    @property
    def label(self) -> str:
        """How this version is named to an operator."""
        return records.subject_of(self.strategy_id, self.version)


@dataclass(frozen=True)
class Deployment:
    """What one `deploy` did: what is on the stage, what left it, and what the node ran."""

    stage: str
    admitted: tuple[Admitted, ...] = ()
    retired: tuple[str, ...] = ()
    blocked: tuple[str, ...] = ()
    session: Session | None = None
    results: tuple[StageResult, ...] = ()
    halted: str | None = None

    @property
    def capital(self) -> float:
        """The stage capital this deployment committed."""
        return sum(one.capital for one in self.admitted)


def deploy(ws: Workspace, store: StateStore, stage: str) -> Deployment:
    """Admit, fund and run this stage, refusing everything that would trade the wrong thing."""
    portfolio = files.read(ws)
    configured = files.stage_of(portfolio, stage)
    if configured.kill_switch:
        raise PreconditionError(
            f"stages.{stage}.kill_switch is on, so the stage is halted and nothing deploys to it",
            remedy=f"clear stages.{stage}.kill_switch in portfolio.yaml, then deploy again",
        )
    spec = exec_client(configured.exec, ws)
    check_execution_client(
        stage, spec, data_client=configured.data, speed=configured.speed, approved=True
    )
    chosen = _candidates(ws, store, stage)
    _check_pins(chosen)
    chosen = tuple(replace(one, target=_target(ws, store, one)) for one in chosen)
    _check_data(ws, chosen)
    node.agree((one.subject, one.resolved.hyp, one.resolved.venue_model) for one in chosen)
    if spec.capital == "real":
        _check_approvals(store, stage, chosen)
    check_runnable(stage, spec)

    admitted, blocked = _fund(ws, store, stage, portfolio.limits, chosen)
    if not admitted:
        return Deployment(stage=stage, blocked=tuple(blocked))
    ran = _restart(
        ws, store, stage, files.stage_of(files.read(ws), stage), portfolio.limits, chosen, admitted
    )
    store.event(
        records.DEPLOYED,
        stage,
        {
            "stage": stage,
            "exec": spec.id,
            "data": configured.data,
            "speed": configured.speed,
            "strategies": [one.label for one in admitted],
            "capital": sum(one.capital for one in admitted),
            "session": None if ran.session is None else ran.session.session_id,
        },
    )
    return Deployment(
        stage=stage,
        admitted=tuple(admitted),
        retired=tuple(
            records.subject_of(one.strategy_id, one.replaced)
            for one in admitted
            if one.replaced is not None
        ),
        blocked=tuple(blocked),
        session=ran.session,
        results=ran.results,
        halted=ran.halted,
    )


def clock_of(store: StateStore, stage: str) -> int | None:
    """The stage's session clock: the availability instant its last node reached.

    Held as digits rather than as a timestamp, because a nanosecond does not survive a
    `datetime` and losing the last one means resuming a nanosecond early or late.
    """
    row = store.connection.execute(
        "SELECT clock_ts FROM sessions WHERE mode = ? AND clock_ts IS NOT NULL"
        " ORDER BY started_at DESC, session_id DESC LIMIT 1",
        (stage,),
    ).fetchone()
    return None if row is None else int(row[0])


# --- what the stage admits ----------------------------------------------------


@dataclass(frozen=True)
class _Candidate:
    """One strategy's answer to "what runs on this stage?", and what it displaces."""

    file: StrategyFile
    version: StrategyVersion
    replaced: StrategyVersion | None
    state: str
    target: Target | None = None

    @property
    def subject(self) -> str:
        """How this version is named in a refusal and an escalation."""
        return records.subject_of(self.file.id, self.version.version)

    @property
    def resolved(self) -> Target:
        """The pinned target, once it has been resolved."""
        if self.target is None:  # pragma: no cover - resolved before every use of it
            raise PreconditionError(f"{self.subject} was not resolved before it was deployed")
        return self.target


def _candidates(ws: Workspace, store: StateStore, stage: str) -> tuple[_Candidate, ...]:
    """Every version this stage will hold after the deployment, and what each replaces.

    The paper stage admits composition's output: the newest composed version of each
    strategy, replacing whatever that strategy already had on paper. The live stage admits
    nothing on its own — a version reaches it through `promote` and no other way — so
    deploying it renders and restarts what promotion already moved there.

    A version the state record does not know is never a candidate, even when `strategy.yaml`
    marks it composed or deployed. What a stage holds is what a deployment wrote into the
    store, and a version with no `strategy_versions` row was never composed into this
    workspace's record — the state of a fresh clone whose `state.db` did not travel. Reading
    only versions the record knows is what makes `deploy` agree with `portfolio show`, which
    reads the same record: neither deploys nor reports as deployed a version the record
    forgot, rather than one command trusting the file while the other trusts the record.
    """
    found: list[_Candidate] = []
    for file in strategies.strategies(ws):
        recorded = _recorded_versions(store, file.id)
        if stage == LIVE:
            live = file.deployed(LIVE)
            if live is not None and live.version in recorded:
                found.append(_Candidate(file, live, None, LIVE))
            continue
        current = next(
            (v for v in file.versions if v.state in PAPER_STATES and v.version in recorded), None
        )
        composed = next(
            (
                v
                for v in reversed(file.versions)
                if v.state == strategies.COMPOSED and v.version in recorded
            ),
            None,
        )
        if composed is not None and (current is None or composed.version > current.version):
            found.append(_Candidate(file, composed, current, PAPER))
        elif current is not None:
            found.append(_Candidate(file, current, None, current.state))
    return tuple(found)


def _recorded_versions(store: StateStore, strategy_id: str) -> frozenset[int]:
    """Which versions of a strategy the state record knows, whatever stage each is on."""
    rows = store.connection.execute(
        "SELECT version FROM strategy_versions WHERE strategy_id = ?", (strategy_id,)
    ).fetchall()
    return frozenset(int(row[0]) for row in rows)


def _target(ws: Workspace, store: StateStore, candidate: _Candidate) -> Target:
    """What this version runs as: its implementation, its pinned hypothesis and its model."""
    return resolve_target(ws, store, strategy=candidate.file.id, version=candidate.version.version)


def _check_pins(chosen: tuple[_Candidate, ...]) -> None:
    """Refuse a version certified under an engine other than the installed one."""
    installed = engine_version()
    for candidate in chosen:
        pinned = candidate.version.pins.nautilus_version
        if pinned != installed:
            raise PreconditionError(
                f"{candidate.subject} was certified under nautilus_trader {pinned} and this "
                f"workspace runs {installed}; a version is deployed only on the engine it was "
                "measured on",
                remedy=f"run `kanso cert run {candidate.version.sleeve.hyp_id}` under this "
                "engine, compose it, and deploy again",
            )


def _check_data(ws: Workspace, chosen: tuple[_Candidate, ...]) -> None:
    """Refuse a stage whose catalog holds nothing at or after the forward window's start."""
    for candidate in chosen:
        universe = candidate.resolved.universe
        opens = candidate.resolved.hyp.windows.forward.start
        served = served_to(ws, universe)
        if served is None or served < opens:
            held = "nothing" if served is None else f"data only to {served}"
            raise PreconditionError(
                f"data: {candidate.subject} trades a forward window opening {opens} and the "
                f"catalog holds {held} for {', '.join(universe)}",
                remedy="run `kanso data sync` for the universe, then deploy again",
            )


def served_to(ws: Workspace, universe: tuple[str, ...]) -> date | None:
    """The last day the catalog serves for a universe, or nothing when it serves none.

    Read from the manifests, which record what a source actually served rather than what
    was asked of it, so a stage ends where its data ends. A universe the catalog holds
    nothing for is not an error here — it is one of the things `deploy` refuses, and it is
    what `show` reports as a stage with no data behind it.
    """
    if not universe:
        return None
    try:
        return last_day(ws, universe)
    except PreconditionError:
        return None


def _check_approvals(store: StateStore, stage: str, chosen: tuple[_Candidate, ...]) -> None:
    """Refuse real capital for any version with no named approval on record."""
    for candidate in chosen:
        if records.approved(store, candidate.file.id, candidate.version.version):
            continue
        raise ApprovalError(
            f"stages.{stage}.exec trades real capital and {candidate.subject} has no recorded "
            "operator approval; an entry in portfolio.yaml is not an approval",
            remedy=f"kanso promote {candidate.file.id} --live --as NAME",
        )


# --- funding and writing ------------------------------------------------------


def _fund(
    ws: Workspace,
    store: StateStore,
    stage: str,
    limits: Limits,
    chosen: tuple[_Candidate, ...],
) -> tuple[list[Admitted], list[str]]:
    """Give every admitted version its share, write the file and the rows, and report both.

    The stage is rebuilt strategy by strategy, so each allocation sees the money the ones
    before it took; the file is written once at the end, and only when the rebuilt stage
    differs from the one on disk, so a refusal partway through leaves it exactly as it was
    and a redeploy that changes nothing does not rewrite an operator's file.
    """
    joined = datetime.now(tz=UTC)
    portfolio = files.read(ws)
    working = files.stage_of(portfolio, stage)
    admitted: list[Admitted] = []
    blocked: list[str] = []
    struck: dict[str, Expectation] = {}

    def block(subject: str, summary: str, actions: str = "") -> None:
        blocked.append(subject)
        escalate(ws, store, BLOCKED, subject, summary, actions=actions)

    for candidate in chosen:
        strategy_id = candidate.file.id
        version = candidate.version.version
        share = assign(working, limits, strategy_id)
        held = files.held(working, strategy_id)
        if share <= 0:
            block(
                candidate.subject, f"stages.{stage} has no capital left to fund {candidate.subject}"
            )
            continue
        needed = budgets(ws, strategy_id, version)
        if share < needed:
            block(
                candidate.subject,
                f"stages.{stage} funds {candidate.subject} with {share:g} and its budgets sum "
                f"to {needed:g}; a sized version deployed below its budgets would size every "
                "order over the money it has — raise limits.per_strategy_max_pct or the "
                "stage's capital",
            )
            continue
        try:
            restruck = restrike(ws, store, strategy_id, candidate.version, share)
        except KansoError as refused:
            block(
                candidate.subject,
                f"stages.{stage} funds {candidate.subject} with {share:g}, and measured again "
                f"at that share it is refused: {refused.message}",
                " · ".join((f"kanso strat retire {candidate.subject}", "kanso portfolio show")),
            )
            continue
        if restruck is not None:
            struck[strategy_id] = restruck
        joined_at = held.joined_at if held is not None and held.version == version else joined
        working = files.place(working, strategy_id, version, share, joined_at)
        admitted.append(
            Admitted(
                strategy_id=strategy_id,
                version=version,
                capital=share,
                joined_at=joined_at,
                replaced=None if candidate.replaced is None else candidate.replaced.version,
            )
        )
    if working != files.stage_of(portfolio, stage):
        files.write(ws, files.with_stage(portfolio, stage, working))
    _restate(ws, store, stage, chosen, admitted, struck)
    return admitted, blocked


def restrike(
    ws: Workspace, store: StateStore, strategy_id: str, version: StrategyVersion, share: float
) -> Expectation | None:
    """This version's expectation measured again at `share`, or `None` when it was struck at
    `share` already; a measurement's refusal is raised to the caller."""
    held = version.expectation.capital
    if held is not None and isclose(held, share):
        return None
    return strategies.restruck(ws, store, strategy_id, version, share)


def _restate(
    ws: Workspace,
    store: StateStore,
    stage: str,
    chosen: tuple[_Candidate, ...],
    admitted: list[Admitted],
    struck: Mapping[str, Expectation],
) -> None:
    """Write the version states — and any expectation struck again at the share — into the
    strategy files and into the state rows together."""
    by_strategy = {one.strategy_id: one for one in admitted}
    for candidate in chosen:
        placed = by_strategy.get(candidate.file.id)
        if placed is None:
            continue
        updates: dict[int, str] = {}
        if candidate.replaced is not None:
            updates[candidate.replaced.version] = RETIRED
            records.clear_stage(store, candidate.file.id, stage)
            records.set_stage(
                store, candidate.file.id, candidate.replaced.version, state=RETIRED, stage=None
            )
        updates[placed.version] = candidate.state
        records.set_stage(
            store,
            candidate.file.id,
            placed.version,
            state=candidate.state,
            stage=stage,
            capital=placed.capital,
            joined_at=placed.joined_at,
        )
        expected = struck.get(candidate.file.id)
        written = restated(
            candidate.file, updates, {} if expected is None else {placed.version: expected}
        )
        strategy_files.write(ws, written)
        if expected is not None:
            record_expected(store, written, placed.version, stage)


def record_expected(store: StateStore, file: StrategyFile, version: int, stage: str) -> None:
    """Index the expectation a written strategy file's version now carries, struck for this
    stage, and append the `expected` event that says so."""
    held = _version_of(file, version)
    strategy_files.expect(store, file.id, held)
    expected = held.expectation
    store.event(
        strategies.EXPECTED,
        records.subject_of(file.id, version),
        {
            "stage": stage,
            "capital": expected.capital,
            "objective": expected.objective_id,
            "value": expected.value,
            "se": expected.se,
        },
    )


def restated(
    file: StrategyFile,
    updates: Mapping[int, str],
    expectations: Mapping[int, Expectation] | None = None,
) -> StrategyFile:
    """The strategy file with these versions moved to these states, and carrying these
    expectations."""
    struck = expectations or {}

    def changed(version: StrategyVersion) -> StrategyVersion:
        update: dict[str, object] = {}
        if version.version in updates:
            update["state"] = updates[version.version]
        if version.version in struck:
            update["expectation"] = struck[version.version]
        return version.model_copy(update=update) if update else version

    return file.model_copy(update={"versions": [changed(version) for version in file.versions]})


def _version_of(file: StrategyFile, number: int) -> StrategyVersion:
    """One version of a strategy file, which the caller knows it holds."""
    return next(version for version in file.versions if version.version == number)


# --- restarting the node ------------------------------------------------------


@dataclass(frozen=True)
class _Ran:
    """What the stage node left behind."""

    session: Session | None = None
    results: tuple[StageResult, ...] = ()
    halted: str | None = None


def _restart(
    ws: Workspace,
    store: StateStore,
    stage: str,
    configured: Stage,
    limits: Limits,
    chosen: tuple[_Candidate, ...],
    admitted: list[Admitted],
) -> _Ran:
    """Build this stage's node, run it over what it has not replayed yet, and record it."""
    targets = {candidate.file.id: candidate.resolved for candidate in chosen}
    placements = tuple(
        _seeded(store, stage, _placement(ws, targets[one.strategy_id], one)) for one in admitted
    )
    clock = clock_of(store, stage)
    opens = _opens(placements, clock)
    closes = max(served_to(ws, tuple(placed.hyp.universe)) or opens for placed in placements)
    if closes < opens:
        return _Ran()
    ran = node.run(
        StageNode(
            stage=stage,
            capital=configured.capital,
            limits=limits,
            placements=placements,
            window=(opens, closes),
            catalog=targets[admitted[0].strategy_id].catalog,
            after=clock,
        )
    )
    session = _session(ws, store, stage, configured, placements, ran)
    _forward_reads(ws, store, stage, session, placements, ran, clock)
    return _Ran(
        session=session,
        results=tuple(records.record_stage_run(store, stage, session.session_id, ran.realised)),
        halted=ran.halted,
    )


def _forward_reads(
    ws: Workspace,
    store: StateStore,
    stage: str,
    session: Session,
    placements: tuple[Placement, ...],
    ran: StageRun,
    clock: int | None,
) -> None:
    """Record each version's window as a read of its sleeve's forward window, before the
    window's result is on record.

    The read is of the version `S@V`, judged against the forward start of the file the stage
    placed it under — its sleeve's registered pin — and over the window's days from that start
    on. Every window reaches it: `_check_data` refused any candidate whose universe the catalog
    does not serve on or after its forward start, and the window closes at the latest day any
    placement's universe is served, so no window is left out for ending before it.

    `shown` is the days on which the stage released the version's own decisions, which is what
    a parity is exempted by, and it is narrower than the window's forward days in three cases.
    A window that resumed past the stage's clock opens on the clock's day but releases only the
    points after it, so its `shown` starts the day after. A window ends at the latest day any
    placement's data is served, so a version one of whose series the catalog serves only to an
    earlier day was released nothing of that series past it — and a later window releases
    nothing at or before its clock, so the stage never will — and its `shown` ends on the last
    day every series it reads is served (`_served_through`). And a window that halted stopped
    releasing at the halt while the version is marked to its end, so it shows nothing, though
    the read counts."""
    held = manifests(ws)
    placed = {(one.strategy_id, one.version): one for one in placements}
    for one in ran.realised:
        version = records.subject_of(one.strategy_id, one.version)
        placement = placed[(one.strategy_id, one.version)]
        start = placement.hyp.windows.forward.start
        opens, closes = one.run.window
        released = max(start, opens if clock is None else opens + timedelta(days=1))
        through = min(closes, _served_through(held, placement))
        record_read(
            store,
            ForwardRead(
                hyp_id=placement.hyp.id,
                via=STAGE,
                of=version,
                target=version,
                where=stage,
                session=session.session_id,
                forward_start=start,
                first=max(opens, start),
                last=closes,
                shown=None if ran.halted is not None or released > through else (released, through),
            ),
        )


def _served_through(held: Mapping[str, Manifest], placed: Placement) -> date:
    """The last day the catalog serves every series a version reads, as `held` records it.

    A series is one instrument of the version's universe, one type its hypothesis requires of
    that instrument, and one resolution — none, as quotes and prints are held, or a size it
    reads bars at — served to the end of its newest dataset; the earliest of those ends is the
    day. A series served only to an earlier day than its stage-mates' — a universe whose sync
    lagged, a leg or a quote series behind its bars — ends it there, and one held only through
    the windows the version was certified on ends it before the forward window opens, so the
    stage showed the version none of its forward days. `date.min` where the catalog serves none
    of them."""
    hyp = placed.hyp
    sizes = {hyp.bar_size, *placed.grains}
    tips: dict[tuple[str, str, str | None], date] = {}
    for manifest in held.values():
        if (
            manifest.instrument in hyp.universe
            and manifest.type in hyp.required_of(manifest.instrument)
            and (manifest.resolution is None or manifest.resolution in sizes)
        ):
            series = manifest.filed_under
            tips[series] = max(manifest.end, tips.get(series, manifest.end))
    return min(tips.values(), default=date.min)


def _opens(placements: tuple[Placement, ...], clock: int | None) -> date:
    """The day this stage resumes on: its clock's day, or the earliest forward start."""
    if clock is not None:
        return day_of(clock)
    return min(placed.hyp.windows.forward.start for placed in placements)


def _seeded(store: StateStore, stage: str, placed: Placement) -> Placement:
    """The placement with its book policy and its period target where the last windows on this
    stage left them.

    The book is per version and per stage: a new version's book, and a version's book on a
    stage it has not run on, start with nothing set aside. The target is per strategy and per
    stage, read whether or not the version has a book, at the share it is placed at: a week
    is the strategy's, so a new version that replaces one on the stage — a passing
    certificate composes it and deploys paper with no one asked — resumes the week the
    version before it left, and a strategy on a stage it has not run on begins no week. Each
    is read narrowed by the store's own query before any event is parsed: the target to the
    strategy's events, every version's, and the book to the version's own, never another
    version's; each keeps the stage's windows before decoding any run (`records.stage_results`)."""
    if placed.hyp.period_target is not None:
        results = records.stage_results(store, strategy_id=placed.strategy_id, stage=stage)
        placed = replace(placed, target_seed=records.target_seed(results, placed.capital))
    if placed.hyp.book is None:
        return placed
    cushion, settled_ns = records.book_seed(
        records.stage_results(
            store, strategy_id=placed.strategy_id, version=placed.version, stage=stage
        )
    )
    return replace(placed, cushion=cushion, settled_ns=settled_ns)


def budgets(ws: Workspace, strategy_id: str, version: int) -> float:
    """What a sized version needs funded: the sleeve's budget and its sized overlays' together."""
    manifest = strategy_impl.read_manifest(ws, strategy_id, version)
    return sum(
        float(component.config.get("sizing_budget", 0.0) or 0.0)
        for component in manifest.components
    )


def _placement(ws: Workspace, target: Target, admitted: Admitted) -> Placement:
    """One deployed version as the node runs it, funded with what deployment gave it."""
    loaded = strategies.load(ws, admitted.strategy_id, admitted.version)
    config = loaded.manifest.sleeve.config
    return Placement(
        strategy_id=admitted.strategy_id,
        version=admitted.version,
        capital=admitted.capital,
        hyp=target.hyp,
        venue_model=target.venue_model,
        snapshot_id=target.snapshot_id,
        period=target.period,
        source=target.strategy_source,
        loaded=loaded,
        grains=(str(config["resolution"]), *(str(g) for g in config.get("extra_resolutions", ()))),
        sleeve_budget=float(config.get(SIZING_BUDGET, 0.0) or 0.0),
        sleeve_room=bool(config.get(SIZING_ROOM, False)),
    )


def _session(
    ws: Workspace,
    store: StateStore,
    stage: str,
    configured: Stage,
    placements: tuple[Placement, ...],
    ran: StageRun,
) -> Session:
    """Write the stage's session, which is what carries its clock to the next restart."""
    started = record.now()
    universe = sorted({name for placed in placements for name in placed.hyp.universe})
    made = Session.model_validate(
        {
            "session_id": record.session_id(stage, stage, ran.window, started),
            "mode": stage,
            "target": stage,
            "instruments": universe,
            "from": ran.window[0],
            "to": ran.window[1],
            "speed": configured.speed,
            "exec": configured.exec,
            "released": ran.released,
            "intents": len(ran.intents),
            "clock_ns": ran.clock_ns,
            "started_at": started,
            "ended_at": record.now(),
        }
    )
    written = record.write(
        ws,
        made,
        (Point.of(point) for point in without_markers(ran.points)[: ran.released]),
        (Intent.of(row) for row in ran.intents),
    )
    record.insert(store, written)
    return written
