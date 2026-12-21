"""Composition: what a passing certificate turns into.

A certificate says a hypothesis survived its embargo. Composition turns that into a
recorded version of a strategy. The construct decides the shape and this module decides
nothing about it: a sleeve becomes version 1 of a new strategy — or version n+1 of its
own when it is certified again with different bytes or under another engine — an attached construct
becomes its host's next version with itself appended, and everything else here serves
those two.

**The version records what it was certified under, and nothing is run to make it.** `pins`
are copied from the certificate — the engine, the toolbox, the plan, the snapshot and the
venue model — so a version whose engine has moved is told apart and a number can be traced
back to the conditions that produced it. The certificate's own evidence is the measurement:
composition runs no engine, writes no implementation directory and strikes no expectation. A
version an earlier kanso composed carries the expectation it measured then, read and never
measured again.

**The same bytes under the same engine are one version**, whatever position or state that
version is in: certification is automatic and so is this, so a plan re-run on the same
card returns the version it already has. Under a new engine they are a new version,
because a version is certified on one engine. A certificate is composed under the scope its
bytes were certified in, and an attached construct onto the host version its run measured
against; either mismatch is a refusal that stands as a `compose_blocked` escalation rather
than a version of something that was never certified.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Final, cast

from kanso import __version__
from kanso.certify import certificate
from kanso.classify.construct import HostRef
from kanso.classify.construct import get as construct_for
from kanso.classify.constructs.forecast import NEVER_COMPOSED
from kanso.errors import PreconditionError
from kanso.hyp import HYPOTHESIS_FILE, Registration, moved, scope_of
from kanso.hyp import show as registration_of
from kanso.nautilus.sizing import config_fields
from kanso.research import records
from kanso.schemas import (
    Certificate,
    Hypothesis,
    Pins,
    RunRecord,
    StrategyFile,
    StrategyVersion,
    parse_yaml,
)
from kanso.strategy import files

if TYPE_CHECKING:  # pragma: no cover - annotations only
    from kanso.state import StateStore
    from kanso.workspace import Workspace

__all__ = [
    "COMPOSED",
    "compose",
]

COMPOSED: Final = "composed"
"""The state a fresh version is in, and the event kind composition appends."""

NO_HOST: Final = "none"
"""What a construct that is a strategy of its own declares it attaches to."""


def compose(ws: Workspace, store: StateStore, hyp_id: str) -> StrategyVersion:
    """Turn this hypothesis's newest passing certificate into a strategy version.

    Appends the version to `strategy.yaml` and indexes it. Refuses a forecast, whether or not it
    has been certified, and any other hypothesis with no passing certificate, and returns the
    version already composed when this subject has been composed before.
    """
    current = _hypothesis(ws, store, hyp_id)
    if current.forecast is not None:
        raise PreconditionError(f"{hyp_id}: {NEVER_COMPOSED}", remedy=f"kanso cert show {hyp_id}")
    passed = _certificate(store, hyp_id)
    construct = construct_for(passed.construct.id, ws)
    strategy_id = _strategy_id(construct, passed, hyp_id)
    held = files.read(ws, strategy_id)
    already = _composed(held, passed, construct)
    if already is not None:
        return already
    run = _run_of(store, passed)
    if run is not None:
        _check_scope(store, passed, run, current)
        _check_host(held, passed, run, hyp_id)

    # A sleeve records no params: its budget is read from its hypothesis. An attached
    # construct's travels in its ref.
    params = (
        passed.construct.params
        if construct.needs_host == NO_HOST
        else _with_budget(passed.construct.params, current)
    )
    version = construct.compose(
        held,
        hyp_id,
        passed.strategy_sha,
        params,
        pins=_pins(passed),
        created_at=datetime.now(tz=UTC),
    )
    files.write(ws, files.appended(held, strategy_id, version))
    files.record(store, strategy_id, version)
    store.event(
        COMPOSED,
        strategy_id,
        {
            "version": version.version,
            "hyp_id": hyp_id,
            "construct": passed.construct.id,
            "strategy_sha": passed.strategy_sha,
        },
    )
    if construct.needs_host == NO_HOST:
        # A sleeve's new version is one its attached constructs were not measured against.
        # Research schedules that; the import is deferred so the cycle exists only here.
        from kanso.research import scheduler

        scheduler.on_host_composed(ws, store, hyp_id, version.version)
    return version


# --- what is being composed ---------------------------------------------------


def _certificate(store: StateStore, hyp_id: str) -> Certificate:
    """This hypothesis's newest passing certificate, which is what composes."""
    passed = [held for held in certificate.of(store, hyp_id) if held.verdict == "pass"]
    if not passed:
        raise PreconditionError(
            f"{hyp_id} has no passing certificate, and a version is composed from one",
            remedy=f"run `kanso cert run {hyp_id}` until it passes",
        )
    return passed[0]


def _strategy_id(construct: Any, passed: Certificate, hyp_id: str) -> str:
    """The strategy this certificate composes into: a new one, or the host it names."""
    if construct.needs_host == NO_HOST:
        return hyp_id
    host = passed.construct.host
    if host is None:
        raise PreconditionError(
            f"{hyp_id} is classified as a {passed.construct.id} but names no host, so there "
            "is no strategy for it to compose onto",
            remedy=f"run `kanso classify {hyp_id}` against a certified sleeve",
        )
    return host


def _composed(
    held: StrategyFile | None, passed: Certificate, construct: Any
) -> StrategyVersion | None:
    """The version this certificate already composed, when it composed one.

    The same bytes under the same engine are one version, whatever position or state that
    version is in; under another engine they are a new one, because a version is measured
    only on the engine it was certified on. A sleeve's is the bare version of its bytes —
    an attached version copies the sleeve's sha and would otherwise shadow it — and an
    attached construct's is the version on the host's current sleeve that carries it.
    """
    if held is None:
        return None
    engine = passed.nautilus_version
    if construct.needs_host == NO_HOST:
        return next(
            (
                version
                for version in held.versions
                if not version.attached
                and version.sleeve.strategy_sha == passed.strategy_sha
                and version.pins.nautilus_version == engine
            ),
            None,
        )
    latest = held.latest().sleeve.strategy_sha
    return next(
        (
            version
            for version in held.versions
            if version.attached
            and version.attached[-1].hyp_id == passed.hyp_id
            and version.attached[-1].strategy_sha == passed.strategy_sha
            and version.pins.nautilus_version == engine
            and version.sleeve.strategy_sha == latest
        ),
        None,
    )


def _run_of(store: StateStore, passed: Certificate) -> RunRecord | None:
    """The run the certified card belongs to: what certification itself pinned.

    The newest card of the certificate's bytes at or before the certificate, because a run
    begun from `best` records the best's bytes again as its own baseline, and the newer
    card would name a run pinned to a host the certificate never measured. `None` when this
    record holds no such card — a clone whose state did not travel — in which case the
    certificate composes with neither the scope nor the host check; certification cannot
    run in such a workspace, so the automatic path is always checked.
    """
    cards = [
        card
        for card in records.cards_of(store, passed.hyp_id)
        if card.strategy_sha == passed.strategy_sha and card.created_at <= passed.created_at
    ]
    if not cards:
        return None
    run_id = cards[-1].run_id
    return next(
        (run for run in records.runs_of(store, passed.hyp_id) if run.run_id == run_id), None
    )


def _check_scope(
    store: StateStore, passed: Certificate, run: RunRecord, current: Hypothesis
) -> None:
    """A certificate composes under the scope its bytes were certified in.

    Certification reads the run's pinned hypothesis and composition the registry's; the
    two differ only between runs, when `hyp add` re-pinned the file. The fields compared are
    exactly the ones a re-pin clears `best` on, so a best the daemon certifies was earned
    under the scope it composes in, and a hand-run `strat compose` of an older certificate
    under a moved file is refused. The one exception is a best kept across a change made
    before its field joined the scope — a `session_scope` moved under 0.12.0 to 0.13.x —
    whose certificate, when it is pinned to the run before the change, is refused here too;
    on the daemon's path that is a `compose_blocked` escalation.
    """
    certified = parse_yaml(
        Hypothesis, store.get_blob(run.hypothesis_sha).decode("utf-8"), HYPOTHESIS_FILE
    )
    before, after = scope_of(certified), scope_of(current)
    if before != after:
        raise PreconditionError(
            f"{passed.hyp_id}'s certificate of {passed.sha7} was earned under a hypothesis "
            f"whose {moved(before, after)}; a version is composed under the scope its bytes "
            "were certified in",
            remedy=f"research and certify {passed.hyp_id} again under "
            f"hypotheses/{passed.hyp_id}/hypothesis.yaml as it is now",
        )


def _check_host(
    held: StrategyFile | None, passed: Certificate, run: RunRecord, hyp_id: str
) -> None:
    """A construct composes onto the host it was measured against.

    Every card of a run differences against one host version, and a sleeve certified again
    gives its strategy a new latest; a certificate earned against the old sleeve would then
    be appended to bytes it never ran with. The refusal names both, and stands as a
    `compose_blocked` escalation on the automatic path.
    """
    if held is None or run.host_version is None:
        return
    pinned = HostRef.of(held, run.host_version)
    latest = held.latest()
    if pinned.sleeve.strategy_sha == latest.sleeve.strategy_sha:
        return
    raise PreconditionError(
        f"{hyp_id} was certified against {held.id}@{pinned.version}, whose sleeve is "
        f"{pinned.sleeve.strategy_sha[:7]}; {held.id}@{latest.version} is "
        f"{latest.sleeve.strategy_sha[:7]}, and a construct composes onto the host it was "
        "measured against",
        remedy=f"end {hyp_id}'s run if one is active (`kanso research end {hyp_id}`), then "
        f"`kanso research begin {hyp_id} --from-workspace`: the next run pins "
        f"{held.id}@{latest.version} and clears the best measured against @{pinned.version}",
    )


def _pins(passed: Certificate) -> Pins:
    """What the version was certified under, copied from the certificate and nowhere else."""
    assert passed.venue_model is not None  # every subject that composes was charged its fills
    return Pins(
        kanso_version=__version__,
        nautilus_version=passed.nautilus_version,
        criteria_version=passed.criteria_version,
        plan_version=passed.plan_version,
        snapshot_id=passed.snapshot_id,
        venue_model=passed.venue_model,
    )


def _hypothesis(ws: Workspace, store: StateStore, hyp_id: str) -> Hypothesis:
    """The hypothesis, as the bytes this workspace registered it under.

    The registered bytes rather than the file as it stands, so the scope a certificate is
    composed under is the one the registry pinned rather than whatever an editor left behind.
    """
    registration = cast(Registration, registration_of(ws, store, hyp_id))
    sha = registration.hypothesis_sha
    if sha is None:  # pragma: no cover - `hyp add` pins the bytes it registers
        raise PreconditionError(f"{hyp_id} is registered without bytes, so it cannot be read")
    return parse_yaml(Hypothesis, store.get_blob(sha).decode("utf-8"), HYPOTHESIS_FILE)


def _with_budget(params: Mapping[str, Any] | None, hyp: Hypothesis) -> dict[str, Any] | None:
    """An attached construct's parameters, its own budget and cap among them when it sizes."""
    if hyp.sizing is None:
        return None if params is None else dict(params)
    return {**dict(params or {}), **config_fields(hyp.sizing)}
