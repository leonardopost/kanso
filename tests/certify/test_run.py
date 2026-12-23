"""Running a certification: the subject, the two windows, the verdict and what it does.

The workspace is the research suite's synthetic saw-tooth, so every backtest here is a
real engine run over real catalog data and no network is touched. The subject is a card
inserted directly rather than researched, because what is under test is what certification
does with a card, not how the card was produced.

The plan is written to `certificates/<hyp>/plan.yaml` by hand: the planner has its own
tests, and pinning a plan is what a first certification does anyway. Every plan here is
one the planner would accept, since the runner reads it through the planner.
"""

from __future__ import annotations

import shutil
import sys
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
import yaml
from nautilus_trader.model.data import Bar, BarType, QuoteTick, TradeTick
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.objects import Price, Quantity

from kanso.certify import certificate, run
from kanso.certify.run import certify, show
from kanso.config import CertifyConfig
from kanso.criteria import library
from kanso.criteria.digest import session_edge
from kanso.criteria.objectives import wf_contribution_bps, wf_sharpe_net, wf_sharpe_vs_hold
from kanso.criteria.run import BPS, day_of, midnight_ns
from kanso.data import snapshot as snapshots
from kanso.data.manifest import Manifest, dataset_id, write_manifest
from kanso.errors import PreconditionError, ValidationError
from kanso.hyp import set_status
from kanso.inbox import inbox_file, unread
from kanso.nautilus import backtest
from kanso.research import driver, records
from kanso.schemas import (
    Card,
    Certificate,
    CertificationPlan,
    Costs,
    RunRecord,
    VenueModel,
    load_yaml,
    resolve_venue_model,
    write_yaml,
)
from kanso.state import StateStore
from kanso.workspace import Workspace
from tests.criteria.builders import build_run
from tests.own_bar_size import REFUSED, version_remedy
from tests.research.conftest import (
    BOOK,
    CERTIFICATION,
    DOCUMENT,
    ENVELOPE,
    FLAT,
    HYP_ID,
    INSTRUMENT,
    RAISING,
    RESEARCH,
    REVERTING,
    SHALLOW,
    SIZED_HOST,
    SPAN,
    bar_type,
    bars,
    classify,
    dataset,
    document,
    load_december,
    price,
    write_instruments,
)
from tests.research.test_attached import ALLOWING, DECLARING_HOST, FILTER, HOST, compose_host

NOW = datetime(2024, 2, 1, tzinfo=UTC)

REQUIRED_GATES: list[dict[str, Any]] = [
    {
        "id": "embargoed_window",
        "stage": "cert",
        "params": {"min_fraction": 0.0},
        "rationale": "the certification window, past the embargo",
    },
    {
        "id": "publication_lag",
        "stage": "cert",
        "params": {"tolerance_s": 0.0},
        "rationale": "availability is the load-bearing invariant",
    },
    {
        "id": "walk_forward_consistency",
        "stage": "cert",
        "params": {"min_positive_folds": 1},
        "rationale": "required; the edge recurs across the research folds",
    },
    {
        "id": "research_plateau",
        "stage": "cert",
        "params": {"perturb_pct": 10.0, "keep_fraction": 0.0},
        "rationale": "required; the research score survives a move of every parameter",
    },
]
"""The four cert gates every plan must carry, since all four are structural invariants: the
research plateau at values every subject here clears that clears the research window at all."""

TIMING_GATE: dict[str, Any] = {
    "id": "entry_timing",
    "stage": "cert",
    "params": {"max_p": 0.1},
    "rationale": "required for a Sharpe: timing told from what holding the series earns",
}
"""The cert gate every plan for the demo's Sharpe carries beside them."""

CERT_GATES: list[dict[str, Any]] = [*REQUIRED_GATES, TIMING_GATE]
"""What a plan for the demo's Sharpe carries at the cert stage before it chooses anything."""

SEARCHED: dict[str, Any] = {
    "id": "deflated_sharpe",
    "stage": "cert",
    "params": {"min_dsr": 0.9},
    "rationale": "required behind two trials: the search correction for a Sharpe",
}
"""The gate a plan for the demo's Sharpe carries once the search has two trials."""


# --- building a workspace that has something to certify -----------------------


def write_plan(ws: Workspace, hyp_id: str = HYP_ID, *, gates: Any = None) -> CertificationPlan:
    """Pin a plan for a hypothesis, as a first `cert plan` would."""
    plan = CertificationPlan.model_validate(
        {
            "schema": 1,
            "hyp_id": hyp_id,
            "plan_version": 1,
            "planned_at": NOW,
            "planned_by": "mock",
            "inputs": {
                "hypothesis_sha": "0" * 64,
                "construct": {"id": "sleeve"},
                "data_availability": {"types": ["bar"], "spans": {}},
                "n_trials": 1,
            },
            "gates": list(CERT_GATES if gates is None else gates),
            "excluded": [],
        }
    )
    path = certificate.certificates_dir(ws, hyp_id) / "plan.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    write_yaml(plan, path)
    return plan


def snapshot_id(ws: Workspace) -> str:
    """The newest snapshot this workspace holds."""
    return max(snapshots.snapshots(ws), key=lambda s: s.created_at).snapshot_id


def pin_of(document: dict[str, Any] | None = None) -> str:
    """The sha `a_card` pins its run to: the hypothesis file as it stood, byte for byte."""
    return sha256(yaml.safe_dump(document or DOCUMENT, sort_keys=False).encode("utf-8")).hexdigest()


def a_card(
    ws: Workspace,
    store: StateStore,
    source: bytes,
    *,
    hyp_id: str = HYP_ID,
    document: dict[str, Any] | None = None,
    seq: int = 1,
    metric: float = 1.0,
    best: bool = True,
    status: str = "keep",
    n_trades: int = 4,
    model: VenueModel | None = None,
    measured_sha: str | None = None,
) -> str:
    """One recorded card of a closed run, and the run record that pinned its data.

    `model` is the venue model the card was measured under; the demo's on XNAS unless the
    subject trades somewhere else. `measured_sha` is the measurement it kept, none unless
    given.
    """
    pinned = yaml.safe_dump(document or DOCUMENT, sort_keys=False).encode("utf-8")
    run_record = records.insert(
        store,
        RunRecord.model_validate(
            {
                "run_id": f"{hyp_id}-run{seq}",
                "hyp_id": hyp_id,
                "tag": f"20240201-{seq}",
                "lane": "op",
                "dir": f"runs/op/{hyp_id}",
                "base_sha": store.put_blob(source),
                "hypothesis_sha": store.put_blob(pinned),
                "program_sha": store.put_blob(b"# program\n"),
                "snapshot_id": snapshot_id(ws),
                "criteria_version": "0.1.0",
                "card_budget_s": 60.0,
                "baseline_wall_s": 1.0,
                "baseline_peak_mem_gb": 0.5,
                "started_at": NOW,
            }
        ),
    )
    sha = store.put_blob(source)
    records.record_card(
        store,
        run_record,
        Card.model_validate(
            {
                "run_id": run_record.run_id,
                "lane": "op",
                "strategy_sha": sha,
                "metric": metric,
                "metric_se": 0.25,
                "n_trials": seq,
                "n_trades": n_trades,
                "wall_s": 1.0,
                "peak_mem_gb": 0.5,
                "status": status,
                "desc": "a card",
                "venue_model": model or venue_model(),
                "created_at": NOW,
                "measured_sha": measured_sha,
            }
        ),
    )
    if best:
        records.set_best(store, run_record, sha, metric)
    records.close(store, run_record)
    return sha


def venue_model() -> VenueModel:
    """The model the demo hypothesis's costs resolve to on its one venue."""
    return resolve_venue_model(
        "XNAS",
        hypothesis_costs=Costs.model_validate(DOCUMENT["costs"]),
        max_leverage=1.0,
        quotes_available=False,
    )


def a_manifest(ws: Workspace, **changes: Any) -> Manifest:
    """One more dataset in the workspace, so a snapshot can be frozen holding it."""
    values: dict[str, Any] = {
        "source": "synthetic",
        "instrument": "OTHER.XNAS",
        "type": "bar",
        "resolution": "1d",
        "span": (date(2024, 1, 1), date(2024, 2, 29)),
        "adjusted": False,
        "row_count": 10,
        "checksum": "c" * 64,
        "publication": "realtime",
    }
    values.update(changes)
    values["dataset_id"] = dataset_id(
        values["instrument"],
        values["type"],
        values["resolution"],
        values["adjusted"],
        values["span"][1],
    )
    manifest = Manifest.model_validate(values)
    write_manifest(ws, manifest)
    return manifest


def with_n_fail(ws: Workspace, limit: int) -> Workspace:
    """The same workspace whose certification policy allows `limit` failures."""
    return replace(ws, config=ws.config.model_copy(update={"certify": CertifyConfig(n_fail=limit)}))


def blob_from(prefix: str) -> bytes:
    """Bytes whose sha256 starts with `prefix`, found by counting rather than by luck."""
    for index in range(1_000_000):  # pragma: no branch - a one-character prefix arrives at once
        candidate = f"# {index}\n".encode()
        if sha256(candidate).hexdigest().startswith(prefix):
            return candidate
    raise AssertionError(f"no blob found for {prefix!r}")  # pragma: no cover - unreachable


# --- a passing certification --------------------------------------------------


def test_a_passing_plan_certifies_the_hypothesis_and_writes_its_bytes_beside_it(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "pass"
    assert made.strategy_sha == sha
    assert made.objective.id == "wf_sharpe_net"
    assert made.objective.value > 0, "the saw-tooth pays in the certification window too"
    path = certificate.certificate_file(ws, made)
    assert path.is_file()
    assert path.name == f"{sha[:7]}-h{pin_of()[:7]}-1-p1-e{made.nautilus_version}.yaml"
    beside = certificate.source_file(ws, HYP_ID, sha)
    assert beside.read_bytes() == REVERTING
    assert beside.name == f"{sha[:7]}.py"


def test_a_pass_makes_the_hypothesis_certified_by_way_of_candidate(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    certify(ws, store, HYP_ID)

    moves = [event.kind for event in store.events(subject=HYP_ID)]
    assert moves.index("candidate") < moves.index("certificate") < moves.index("certified")


def test_the_certificate_records_everything_it_was_produced_under(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    plan = write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.snapshot_id == snapshot_id(ws)
    assert made.plan_version == plan.plan_version
    assert made.construct.id == "sleeve"
    assert made.venue_model.venue == "XNAS"
    assert made.criteria_version and made.nautilus_version
    assert made.n_trials == records.n_trials(store, HYP_ID) == 1


WEEK = (date(2024, 2, 12), date(2024, 2, 16))
"""Monday to Friday: five sessions, which the demo workspace's four folds cannot split evenly."""

A_WEEK = document(
    windows={
        "research": {"start": date(2024, 1, 1), "end": date(2024, 1, 31)},
        "certification": {"start": WEEK[0], "end": WEEK[1]},
        "forward": {"start": date(2024, 3, 1)},
    },
    objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    required_constraints=[{"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.0}}],
)
"""The demo sleeve certified over one week, on its return on the capital."""


def test_a_certificate_measures_its_window_in_the_research_folds_not_by_the_session(
    ws: Workspace, store: StateStore
) -> None:
    """The certified bytes run in process earn the certificate's sessions; its number is
    their mean over four calendar folds. A session's period ends at its bar, published at
    16:00 UTC, so Wednesday's and Thursday's share the third fold and weigh half as much."""
    classify(ws, store, A_WEEK, REVERTING)
    a_card(ws, store, REVERTING, document=A_WEEK)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    subject = run._subject(ws, store, HYP_ID, None)
    alone = backtest.run(run._request(subject, subject.certification), subject.catalog).run
    monday, tuesday, wednesday, thursday, friday = (
        earned / alone.capital * BPS for earned in alone.returns
    )
    assert subject.folds == ws.config.research.folds == 4
    assert wf_contribution_bps.fold_values(alone, subject.folds) == pytest.approx(
        (monday, tuesday, (wednesday + thursday) / 2, friday)
    )
    assert (made.objective.value, made.objective.se) == pytest.approx(
        wf_contribution_bps.compute(alone, subject.folds)
    )
    (window,) = [gate for gate in made.gates if gate.id == "embargoed_window"]
    assert window.evidence["certification"] == pytest.approx(made.objective.value)
    per_session = (monday + tuesday + wednesday + thursday + friday) / 5
    assert made.objective.value != pytest.approx(per_session), "a mean of folds, not sessions"


def test_a_certificate_is_immutable_and_reads_back_as_it_was_written(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert load_yaml(Certificate, certificate.certificate_file(ws, made)) == made
    assert show(ws, store, HYP_ID) == made
    assert made.power is not None, "the row reads back the power the file states"
    assert made.period_stops is None, "the demo declares no period target"


def test_a_certificate_states_its_power_from_the_research_window_it_ran_again(
    ws: Workspace, store: StateStore
) -> None:
    """The research estimate and its error are the objective's over the research window the
    certification ran again; the certification window's expected error is that one scaled by
    the root of the two windows' lengths; the bar is the plan's `min_fraction` of research."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=[{**CERT_GATES[0], "params": {"min_fraction": 0.5}}, *CERT_GATES[1:]])

    made = certify(ws, store, HYP_ID)

    subject = run._subject(ws, store, HYP_ID, None)
    measured = run._measure(subject)
    research, error = wf_sharpe_net.compute(measured.research, subject.folds)
    days = [(end - start).days + 1 for start, end in (subject.research, subject.certification)]
    stated = made.power
    assert stated is not None
    assert (stated.research, stated.research_se) == pytest.approx((research, error))
    assert stated.standard_error == pytest.approx(error * (days[0] / days[1]) ** 0.5)
    assert stated.bar == pytest.approx(max(0.0, 0.5 * research))


def test_a_certificate_records_its_window_s_net_per_trade_from_the_run_it_judged(
    ws: Workspace, store: StateStore
) -> None:
    """The net per trade a certificate records is the certification run's own, struck
    once and read back from the file: the run the gates judged, made again here only to
    show the arithmetic is the session-clustered edge of that very run."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    subject = run._subject(ws, store, HYP_ID, None)
    measured = run._measure(subject)
    assert made.net_per_trade is not None, "the reverting sleeve closes trades there"
    assert made.net_per_trade == run.net_per_trade(measured.certification)
    value, se, sessions, trades = session_edge(measured.certification) or (0.0, None, 0, 0)
    assert made.net_per_trade.net_per_trade_bp == value
    assert (made.net_per_trade.sessions_with_trades, made.net_per_trade.trades) == (
        sessions,
        trades,
    )
    assert made.net_per_trade.net_se_session == se
    assert load_yaml(Certificate, certificate.certificate_file(ws, made)).net_per_trade == (
        made.net_per_trade
    )


def test_a_certificate_records_what_its_period_target_did_over_the_run_it_judged(
    ws: Workspace, store: StateStore
) -> None:
    """A hypothesis that declares `period_target` is certified on a run its harness held to the
    target, and the certificate keeps that run's record of it — every week the certification
    window traded in, each week it stopped — struck from the run the gates judged, never from a
    second run of the window, in its file and in the row `cert show` reads back."""
    target = {
        "period": "week",
        "opens": "Mon 04:00",
        "tz": "America/New_York",
        "target_bp": 1.0,
        "of": "capital",
    }
    targeted = {**DOCUMENT, "period_target": target}
    classify(ws, store, targeted, REVERTING)
    a_card(ws, store, REVERTING, document=targeted)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    measured = run._measure(run._subject(ws, store, HYP_ID, None))
    assert made.period_stops is not None and made.period_stops.stops
    assert made.period_stops == measured.certification.period_stops
    assert show(ws, store, HYP_ID) == made
    assert load_yaml(Certificate, certificate.certificate_file(ws, made)).period_stops == (
        made.period_stops
    )


def test_a_window_that_closed_no_trade_records_no_net_per_trade() -> None:
    assert run.net_per_trade(build_run((0.0, 0.0))) is None


def test_the_name_the_refusal_checks_is_the_certificate_own(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert (
        certificate.filename(
            made.strategy_sha,
            made.hypothesis_sha,
            made.n_trials,
            made.plan_version,
            made.nautilus_version,
        )
        == made.filename()
    )


def test_show_says_nothing_before_the_first_certification(ws: Workspace, store: StateStore) -> None:
    classify(ws, store, DOCUMENT, REVERTING)

    assert show(ws, store, HYP_ID) is None


# --- a failing certification --------------------------------------------------


def test_a_failing_gate_returns_the_hypothesis_to_research(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, FLAT)
    a_card(ws, store, FLAT)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail"
    failed = [gate.id for gate in made.gates if not gate.passed]
    assert failed == ["embargoed_window", "walk_forward_consistency"], (
        "a strategy that never trades earns nothing, in the certification window or in any "
        "research fold"
    )
    assert _status(store, HYP_ID) == "researching"
    assert _failures(store, HYP_ID) == 1
    assert not unread(store), "one failure is not an escalation"


def test_a_failing_certificate_never_ends_a_hypothesis(ws: Workspace, store: StateStore) -> None:
    """Whether an idea is worth another lane is the operator's call, not the framework's."""
    classify(ws, store, DOCUMENT, FLAT)
    a_card(ws, store, FLAT)
    write_plan(ws)

    made = certify(with_n_fail(ws, 1), store, HYP_ID)

    assert made.verdict == "fail"
    assert _status(store, HYP_ID) == "researching", "a fail returns it to research"
    (entry,) = unread(store)
    assert entry.kind == "cert_failed"
    assert entry.subject == HYP_ID
    assert "embargoed_window" in entry.summary
    assert f"{made.n_trials} trials" in entry.summary
    assert entry.escalation_id in inbox_file(ws).read_text(encoding="utf-8")


def test_the_failure_count_escalates_on_a_cadence_rather_than_once(
    ws: Workspace, store: StateStore
) -> None:
    """Every `n_fail`-th failure speaks. A threshold would have spoken once and stopped."""
    classify(ws, store, DOCUMENT, FLAT)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])
    policy = with_n_fail(ws, 2)

    seen: list[int] = []
    for attempt in range(1, 5):
        # Each keep beats the last, as a keep beats its run's base; at one metric the best
        # would not move and the second certificate would be a repeat.
        a_card(
            ws, store, FLAT + f"# attempt {attempt}\n".encode(), seq=attempt, metric=float(attempt)
        )
        certify(policy, store, HYP_ID)
        seen.append(len(unread(store)))

    assert seen == [0, 1, 1, 2], "escalates on the 2nd and 4th failure, and on no other"
    assert _status(store, HYP_ID) == "researching", "four failures still end nothing"


def test_a_failing_certificate_hands_the_proposer_gate_ids_and_no_measurement(
    ws: Workspace, store: StateStore
) -> None:
    """The proposer learns which gate to work on. It never learns what the gate measured.

    `embargoed_window` records the objective over the certification window in its
    evidence, and the proposer writes the next `strategy.py`. Handing it that dict is a
    route from the embargoed window into research, arriving as feedback rather than as a
    backtest request.
    """
    classify(ws, store, DOCUMENT, FLAT)
    a_card(ws, store, FLAT)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    lines = driver._failing_gates(store, HYP_ID)
    assert lines == ["embargoed_window", "walk_forward_consistency"]
    (gate,) = [found for found in made.gates if found.id == "embargoed_window"]
    assert "certification" in gate.evidence, "the gate does record it, on the certificate"
    assert all(str(gate.evidence["certification"]) not in line for line in lines)


def test_a_pass_clears_the_failures_a_hypothesis_had_run_up(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    store.connection.execute(
        "UPDATE hypotheses SET consecutive_cert_failures = 2 WHERE hyp_id = ?", (HYP_ID,)
    )

    certify(ws, store, HYP_ID)

    assert _failures(store, HYP_ID) == 0


# --- immutability -------------------------------------------------------------


def test_recertifying_the_same_subject_under_the_same_plan_and_engine_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    certify(ws, store, HYP_ID)

    with pytest.raises(PreconditionError, match="immutable"):
        certify(ws, store, HYP_ID)


def test_a_new_engine_version_makes_it_a_plain_recertification(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    first = certify(ws, store, HYP_ID)

    monkeypatch.setattr(run, "engine_version", lambda: "9.9.9")
    second = certify(ws, store, HYP_ID)

    assert second.nautilus_version == "9.9.9" != first.nautilus_version
    assert second.strategy_sha == first.strategy_sha
    assert certificate.certificate_file(ws, first).is_file()
    assert certificate.certificate_file(ws, second).is_file()
    assert [held.nautilus_version for held in certificate.of(store, HYP_ID)] == [
        "9.9.9",
        first.nautilus_version,
    ]


def test_a_target_file_that_already_exists_is_never_overwritten(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    write_plan(ws)
    target = certificate.certificates_dir(ws, HYP_ID) / certificate.filename(
        sha, pin_of(), 1, 1, run.engine_version()
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("not a certificate\n", encoding="utf-8")

    with pytest.raises(PreconditionError, match="already exists"):
        certify(ws, store, HYP_ID)


def test_re_pinning_the_hypothesis_makes_the_same_bytes_a_fresh_certification(
    ws: Workspace, store: StateStore
) -> None:
    """A certificate is of the hypothesis as pinned: the same bytes under a moved file are
    a new claim, not a repeat, and the two certificates sit side by side under two names."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])
    first = certify(ws, store, HYP_ID)

    moved = {**DOCUMENT, "costs": {**DOCUMENT["costs"], "commission_bps": 2.0}}
    classify(ws, store, moved, REVERTING)
    a_card(ws, store, REVERTING, document=moved, seq=2)
    second = certify(ws, store, HYP_ID)

    assert second.strategy_sha == first.strategy_sha
    assert (first.hypothesis_sha, second.hypothesis_sha) == (pin_of(), pin_of(moved))
    assert certificate.certificate_file(ws, second) != certificate.certificate_file(ws, first)
    assert certificate.certificate_file(ws, first).is_file()
    assert certificate.certificate_file(ws, second).is_file()
    assert [held.hypothesis_sha for held in certificate.of(store, HYP_ID)] == [
        pin_of(moved),
        pin_of(),
    ]


def test_the_same_bytes_under_the_same_pin_are_still_a_repeat(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])
    certify(ws, store, HYP_ID)
    a_card(ws, store, REVERTING, seq=2)

    with pytest.raises(PreconditionError, match="immutable"):
        certify(ws, store, HYP_ID)


def test_a_certificate_that_names_no_pin_refuses_a_repeat_under_any_pin(
    ws: Workspace, store: StateStore
) -> None:
    """A certificate written before the pin was recorded keeps its immutability whole:
    with no pin to compare, the same bytes under the same plan and engine are a repeat."""
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    write_plan(ws)
    directory = certificate.certificates_dir(ws, HYP_ID)
    directory.mkdir(parents=True, exist_ok=True)
    legacy = directory / f"{sha[:7]}-4-p1-e{run.engine_version()}.yaml"
    legacy.write_text("verdict: pass\n", encoding="utf-8")

    with pytest.raises(PreconditionError, match="immutable") as refused:
        certify(ws, store, HYP_ID)

    assert legacy.name in refused.value.message


def test_the_second_of_two_certifications_made_at_once_is_refused_as_a_repeat(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each finds nothing to repeat when it starts, so the repeat is asked again under the lock
    the certificate is written under: the file the first wrote stands, and the store says what
    it says."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    judge = run._judge
    first: list[Certificate] = []

    def overtaken(*args: Any) -> Any:
        monkeypatch.setattr(run, "_judge", judge)
        first.append(certify(ws, store, HYP_ID))
        return judge(*args)

    monkeypatch.setattr(run, "_judge", overtaken)

    with pytest.raises(PreconditionError, match="immutable") as refused:
        certify(ws, store, HYP_ID)

    assert run.READ_BY_THEN not in refused.value.message, "a trading read is recorded as no look"
    [made] = first
    assert load_yaml(Certificate, certificate.certificate_file(ws, made)) == made
    assert certificate.of(store, HYP_ID) == [made]


def test_certified_bytes_are_never_written_over_another_subject_bytes(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    write_plan(ws)
    beside = certificate.source_file(ws, HYP_ID, sha)
    beside.parent.mkdir(parents=True, exist_ok=True)
    beside.write_bytes(b"# somebody else's strategy\n")

    with pytest.raises(PreconditionError, match="share the prefix"):
        certify(ws, store, HYP_ID)


def test_a_certificate_on_disk_refuses_a_repeat_when_state_has_no_record(
    ws: Workspace, store: StateStore
) -> None:
    """A clone certifies from an empty state.db, so the refusal must read the files it has.

    The committed certificate is named with the trial count that stood when it was minted;
    a clone re-certifying the same bytes from trial one would write a second file under a
    different name unless the refusal ignores the trial count and matches the subject, the
    plan and the engine — which is what keeps the count from being laundered.
    """
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    write_plan(ws)
    directory = certificate.certificates_dir(ws, HYP_ID)
    directory.mkdir(parents=True, exist_ok=True)
    committed = directory / certificate.filename(sha, pin_of(), 4, 1, run.engine_version())
    committed.write_text("verdict: pass\n", encoding="utf-8")

    with pytest.raises(PreconditionError, match="immutable") as refused:
        certify(ws, store, HYP_ID)

    assert committed.name in refused.value.message
    assert certificate.filename(sha, pin_of(), 1, 1, run.engine_version()) != committed.name
    assert {path.name for path in directory.glob("*.yaml")} == {committed.name, "plan.yaml"}


def test_whether_bytes_were_judged_reads_what_a_repeat_would_contradict(
    ws: Workspace, store: StateStore
) -> None:
    """The question a stall asks before it certifies: the subject, the plan and the engine."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    made = certify(ws, store, HYP_ID)

    def judged(plan_version: int | None, engine: str = run.engine_version(), sha: str = "") -> bool:
        return certificate.judged(
            ws,
            store,
            HYP_ID,
            strategy_sha=sha or made.strategy_sha,
            hypothesis_sha=pin_of(),
            plan_version=plan_version,
            nautilus_version=engine,
        )

    assert judged(1) is True
    assert judged(None) is True, "with no plan pinned, a certificate under any plan counts"
    assert judged(2) is False, "a replanned hypothesis certifies the same bytes again"
    assert judged(1, engine="0.0.0") is False, "and so does an upgraded engine"
    assert judged(1, sha="f" * 64) is False


def test_bytes_judged_under_another_pin_are_not_judged_under_this_one(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    made = certify(ws, store, HYP_ID)
    moved = {**DOCUMENT, "costs": {**DOCUMENT["costs"], "commission_bps": 2.0}}

    def judged(pin: str) -> bool:
        return certificate.judged(
            ws,
            store,
            HYP_ID,
            strategy_sha=made.strategy_sha,
            hypothesis_sha=pin,
            plan_version=1,
            nautilus_version=run.engine_version(),
        )

    assert judged(pin_of()) is True
    assert judged(pin_of(moved)) is False, "the same bytes under a re-pinned file are unjudged"


def test_a_certificate_on_disk_is_judged_when_state_has_no_record(
    ws: Workspace, store: StateStore
) -> None:
    """A clone's committed certificate is a judgement too, as the refusal already reads it."""
    classify(ws, store, DOCUMENT, REVERTING)
    sha = a_card(ws, store, REVERTING)
    directory = certificate.certificates_dir(ws, HYP_ID)
    directory.mkdir(parents=True, exist_ok=True)
    engine = run.engine_version()
    (directory / certificate.filename(sha, pin_of(), 4, 1, engine)).write_text(
        "verdict: pass\n", "utf-8"
    )

    def judged(plan_version: int | None) -> bool:
        return certificate.judged(
            ws,
            store,
            HYP_ID,
            strategy_sha=sha,
            hypothesis_sha=pin_of(),
            plan_version=plan_version,
            nautilus_version=engine,
        )

    assert judged(1) is True
    assert judged(None) is True
    assert judged(2) is False


# --- what the pinned data has to support --------------------------------------


def test_a_snapshot_of_unknown_publication_records_a_failing_verdict(
    ws: Workspace, store: StateStore
) -> None:
    a_manifest(ws, publication="unknown")
    snapshots.freeze(ws)
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail"
    assert all(not gate.passed for gate in made.gates)
    assert "nobody declared when its points became public" in str(made.gates[0].evidence)
    assert made.power is None, "nothing was measured, so nothing is stated about power"
    assert _status(store, HYP_ID) == "researching", "a recorded fail, not an exit code"


def test_a_vendor_adjusted_snapshot_records_a_failing_verdict(
    ws: Workspace, store: StateStore
) -> None:
    a_manifest(ws, adjusted=True, adjustment_basis="split_and_dividend", as_of=date(2024, 3, 1))
    snapshots.freeze(ws)
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail"
    assert "vendor-adjusted" in str(made.gates[0].evidence)


def test_a_snapshot_naming_a_dataset_the_workspace_forgot_records_a_failing_verdict(
    ws: Workspace, store: StateStore
) -> None:
    manifest = a_manifest(ws)
    snapshots.freeze(ws)
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    ws.path("catalog", "manifests", f"{manifest.dataset_id}.yaml").unlink()

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail"
    assert "no longer describes it" in str(made.gates[0].evidence)


def test_a_snapshot_that_calls_itself_irreproducible_records_a_failing_verdict(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    held = snapshots.read(ws, snapshot_id(ws))
    snapshots.write(ws, held.model_copy(update={"reproducible": False}))

    made = certify(ws, store, HYP_ID)

    assert made.verdict == "fail"
    assert "irreproducible" in str(made.gates[0].evidence)


def test_a_delayed_dataset_is_measured_against_the_delay_its_class_documents(
    ws: Workspace, store: StateStore
) -> None:
    a_manifest(ws, publication="delayed", publication_rule="delayed_quote", type="quote")
    a_manifest(
        ws,
        publication="delayed",
        publication_rule="fundamental",
        type="fundamental",
        resolution=None,
        instrument="OTHER2.XNAS",
    )
    snapshots.freeze(ws)
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    made = certify(ws, store, HYP_ID)

    (lag,) = [gate for gate in made.gates if gate.id == "publication_lag"]
    assert lag.passed, "no point of either delayed set was seen, so none was published early"
    assert lag.evidence["n_datasets"] == 3
    assert lag.evidence["published_too_early"] == []


def test_the_certification_window_supplies_the_lags_and_the_volume_the_gates_read(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(
        ws,
        gates=[
            *CERT_GATES,
            {
                "id": "capacity_vs_adv",
                "stage": "cert",
                "params": {"participation": 0.2, "adv_days": 5},
                "rationale": "a day's trading is a share of a day's volume",
            },
        ],
    )

    made = certify(ws, store, HYP_ID)

    (capacity,) = [gate for gate in made.gates if gate.id == "capacity_vs_adv"]
    assert capacity.skipped is None, "the window's bars carry the volume series"
    assert INSTRUMENT in capacity.evidence["instruments"]
    (lag,) = [gate for gate in made.gates if gate.id == "publication_lag"]
    assert lag.evidence["n_datasets"] == 1


# --- choosing the subject -----------------------------------------------------


def test_the_named_sha_is_certified_rather_than_the_best(ws: Workspace, store: StateStore) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, FLAT, seq=1)
    named = a_card(ws, store, REVERTING, seq=2, best=False)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])

    made = certify(ws, store, HYP_ID, sha=named[:10])

    assert made.strategy_sha == named
    assert made.verdict == "pass"


@pytest.mark.parametrize(
    ("sha", "message"),
    [
        ("zzz", "not a strategy sha"),
        ("", "not a strategy sha"),
        ("deadbeef", "no card of"),
    ],
)
def test_a_sha_that_names_no_card_of_this_hypothesis_is_refused(
    ws: Workspace, store: StateStore, sha: str, message: str
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)

    with pytest.raises(ValidationError, match=message) as refused:
        certify(ws, store, HYP_ID, sha=sha)
    assert refused.value.remedy == f"cut -f1 hypotheses/{HYP_ID}/results.tsv"


def test_an_ambiguous_prefix_is_refused_rather_than_resolved(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, blob_from("a"), seq=1)
    a_card(ws, store, blob_from("ab"), seq=2)
    write_plan(ws)

    with pytest.raises(ValidationError, match="is ambiguous within"):
        certify(ws, store, HYP_ID, sha="a")


def test_the_pin_of_bytes_is_the_one_their_newest_card_was_measured_under(
    ws: Workspace, store: StateStore
) -> None:
    """Carded again under a re-pinned hypothesis, the bytes carry the later pin."""
    classify(ws, store, DOCUMENT, REVERTING)
    repinned = document(thesis="The series reverts within five sessions.")
    a_card(ws, store, REVERTING, seq=1)
    sha = a_card(ws, store, REVERTING, seq=2, document=repinned)

    assert run.pinned_sha(store, HYP_ID, sha) == pin_of(repinned) != pin_of()


def test_bytes_the_hypothesis_never_carded_have_no_pin(ws: Workspace, store: StateStore) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    uncarded = sha256(FLAT).hexdigest()

    with pytest.raises(
        PreconditionError, match=f"{HYP_ID} has no card of {uncarded[:7]}"
    ) as raised:
        run.pinned_sha(store, HYP_ID, uncarded)
    assert raised.value.remedy == "name a strategy this hypothesis has carded"


def test_a_hypothesis_with_no_best_card_has_nothing_to_certify(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    write_plan(ws)

    with pytest.raises(PreconditionError, match="no best card"):
        certify(ws, store, HYP_ID)


@pytest.mark.parametrize("status", ["draft", "failed", "retired"])
def test_a_hypothesis_that_is_over_or_unclassified_is_not_certified(
    ws: Workspace, store: StateStore, status: str
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    set_status(store, HYP_ID, status)  # type: ignore[arg-type]

    with pytest.raises(PreconditionError, match="certification runs on"):
        certify(ws, store, HYP_ID)


def test_a_card_pinned_to_an_unclassified_hypothesis_has_nothing_to_certify_as(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    unclassified = {name: value for name, value in DOCUMENT.items() if name != "construct"}
    a_card(ws, store, REVERTING, document=unclassified)
    write_plan(ws)

    with pytest.raises(PreconditionError, match="without a construct or an objective"):
        certify(ws, store, HYP_ID)


def test_a_subject_that_raises_on_the_certification_window_is_a_refusal_not_a_verdict(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, RAISING)
    write_plan(ws)

    with pytest.raises(PreconditionError, match="raised while certification ran it"):
        certify(ws, store, HYP_ID)

    assert show(ws, store, HYP_ID) is None, "a card that did not run took no test"
    assert _failures(store, HYP_ID) == 0


def test_a_window_the_catalog_cannot_serve_is_reported_as_the_data_problem_it_is(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    unserved = {
        **DOCUMENT,
        "windows": {
            **DOCUMENT["windows"],
            "research": {"start": date(2023, 11, 1), "end": date(2023, 11, 30)},
        },
    }
    a_card(ws, store, REVERTING, document=unserved)
    write_plan(ws)

    with pytest.raises(PreconditionError, match="the catalog holds nothing"):
        certify(ws, store, HYP_ID)


# --- gates the runner cannot run ----------------------------------------------


def test_a_gate_with_no_implementation_is_skipped_rather_than_failed(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    unbuilt = ("publication_lag", "walk_forward_consistency")
    without = {name: gate for name, gate in run.gates().items() if name not in unbuilt}
    monkeypatch.setattr(run, "gates", lambda: without)

    made = certify(ws, store, HYP_ID)

    for name in unbuilt:  # one judged on the certification window, one on research data
        (missing,) = [gate for gate in made.gates if gate.id == name]
        assert missing.skipped == run.UNIMPLEMENTED, name
        assert missing.passed, "a gate that judged nothing does not fail a certificate"
    assert made.verdict == "pass"


def test_a_pinned_plan_naming_a_retired_gate_certifies_with_it_skipped(
    ws: Workspace, store: StateStore
) -> None:
    """A plan pinned before `parity_replay` left the toolbox still names it. It is not
    refused and not replanned: the rest of the plan is held to the toolbox, and the gate is
    recorded as having judged nothing, which passes."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    retired = {
        "id": "parity_replay",
        "stage": "cert",
        "params": {"ts_ns": 0},
        "rationale": "required; the deployed code path must be the researched one",
    }
    write_plan(ws, gates=[*CERT_GATES, retired])

    made = certify(ws, store, HYP_ID)

    (parity,) = [gate for gate in made.gates if gate.id == "parity_replay"]
    assert parity.skipped == library.RETIRED_SKIP
    assert parity.passed, "a gate that judged nothing does not fail a certificate"
    assert made.verdict == "pass"


def test_a_planned_deflated_sharpe_counts_the_cards_that_were_trials(
    ws: Workspace, store: StateStore
) -> None:
    """A crash and a card that placed no order are edits that failed, not candidates."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, FLAT, seq=1, metric=0.5, best=False)
    a_card(ws, store, REVERTING, seq=2, metric=1.5)
    a_card(ws, store, b"# no order\n", seq=3, metric=0.0, best=False, status="discard", n_trades=0)
    a_card(ws, store, b"# a card that crashed\n", seq=4, metric=0.0, best=False, status="crash")
    write_plan(
        ws,
        gates=[
            *CERT_GATES,
            {
                "id": "deflated_sharpe",
                "stage": "cert",
                "params": {"min_dsr": 0.9},
                "rationale": "how wide the search was",
            },
        ],
    )

    made = certify(ws, store, HYP_ID)

    (deflated,) = [gate for gate in made.gates if gate.id == "deflated_sharpe"]
    trials = records.trial_metrics(store, HYP_ID, "wf_sharpe_net")
    assert deflated.evidence["trials"] == len(trials) == 2
    assert records.n_trials(store, HYP_ID) == made.n_trials == 4


# --- a grid declared tried outside kanso ---------------------------------------


def a_grid(ws: Workspace, count: int = 27, name: str = "evidence/grid.md") -> dict[str, Any]:
    """Evidence of an offline grid of `count` settings, copied into the workspace, and the
    `prior_trials` block that states it."""
    body = f"# pre-registered grid: {count} settings\n".encode()
    path = ws.root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)
    return {"count": count, "source": name, "sha256": sha256(body).hexdigest()}


def test_a_declared_grid_is_among_the_draws_a_certificate_deflates_by_and_not_its_n_trials(
    ws: Workspace, store: StateStore
) -> None:
    """The grid's settings widen how many draws the maximum is taken over, beside the cards
    that ran and acted; the spread is still the scored cards', and the certificate is still
    stamped with kanso's own cards, which its filename carries."""
    classify(ws, store, {**DOCUMENT, "prior_trials": a_grid(ws, 27)}, REVERTING)
    a_card(ws, store, FLAT, seq=1, metric=0.5, best=False)
    a_card(ws, store, REVERTING, seq=2, metric=1.5)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])

    made = certify(ws, store, HYP_ID)

    (deflated,) = [gate for gate in made.gates if gate.id == "deflated_sharpe"]
    assert deflated.skipped is None
    assert deflated.evidence["trials"] == records.candidates(store, HYP_ID) + 27 == 29
    assert deflated.evidence["prior_trials"] == 27
    assert deflated.evidence["scored_trials"] == 2
    assert made.n_trials == records.n_trials(store, HYP_ID) == 2


def test_a_declared_grid_does_not_price_a_search_whose_spread_no_two_cards_read(
    ws: Workspace, store: StateStore
) -> None:
    """A grid is a count with no units: the first card behind it has a search of 28 draws
    and no spread to price it by, so it is refused until a second card is scored."""
    classify(ws, store, {**DOCUMENT, "prior_trials": a_grid(ws, 27)}, REVERTING)
    a_card(ws, store, REVERTING, seq=1, metric=1.5)
    write_plan(ws, gates=[*CERT_GATES, SEARCHED])

    with pytest.raises(PreconditionError) as refused:
        certify(ws, store, HYP_ID)

    assert refused.value.message == (
        "demo_mr has 1 cards that ran and acted behind it and 1 of them scored under "
        "wf_sharpe_net, beside 27 settings its family declares tried outside kanso, so "
        "deflated_sharpe cannot read the spread of the search that selected this card: it "
        "prices the search from two cards in its units"
    )
    assert run.unpriced(store, HYP_ID, "wf_sharpe_net", 1) == refused.value.message
    assert store.connection.execute("SELECT COUNT(*) FROM certificates").fetchone()[0] == 0


def test_a_plan_pinned_without_its_correction_is_refused_once_a_grid_is_declared(
    ws: Workspace, store: StateStore
) -> None:
    """One card is no search, but one card behind a grid of 27 is the best of 28: the plan
    must carry the correction for it, whatever it was pinned behind."""
    classify(ws, store, {**DOCUMENT, "prior_trials": a_grid(ws, 27)}, REVERTING)
    a_card(ws, store, REVERTING, seq=1, metric=1.5)
    write_plan(ws)

    with pytest.raises(ValidationError) as refused:
        certify(ws, store, HYP_ID)

    assert (
        "deflated_sharpe is the search correction for wf_sharpe_net, and a plan includes it "
        "once n_trials, every card of the hypothesis, and the prior_trials its family declares "
        "reach 2 together (they are 28)"
    ) in refused.value.message
    assert refused.value.remedy == "run `kanso cert plan demo_mr --replan` to plan again"


# --- a search carried across a re-pin to another objective ---------------------

SWITCHED = document(
    objective={"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    required_constraints=[{"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.0}}],
)
"""The demo sleeve re-pinned from its Sharpe to its return on the capital."""

PRICED: dict[str, Any] = {
    "id": "deflated_contribution",
    "stage": "cert",
    "params": {"min_probability": 0.9},
    "rationale": "required behind two trials: the search correction for a contribution",
}


def searched_then_switched(ws: Workspace, store: StateStore, *, after: int) -> str:
    """Three cards scored on the Sharpe, then `after` scored on the contribution, the last
    of them the best: the strategy the Sharpe's search chose, carried across the re-pin."""
    classify(ws, store, SWITCHED, REVERTING)
    for seq, metric in enumerate((0.4, 0.9, 1.3), start=1):
        a_card(ws, store, blob_from(str(seq)), seq=seq, metric=metric, best=False)
    best = ""
    for seq in range(4, 4 + after):
        best = a_card(
            ws,
            store,
            REVERTING if seq == 3 + after else FLAT,
            document=SWITCHED,
            seq=seq,
            metric=0.5 + seq / 10,
            best=seq == 3 + after,
        )
    write_plan(ws, gates=[*CERT_GATES, PRICED])
    return best


def test_the_carried_strategy_is_not_certified_before_two_cards_score_it(
    ws: Workspace, store: StateStore
) -> None:
    """A re-pin to another objective cleared the best, the carried bytes became the next run's
    baseline and its best, and the first certificate deflated it by one trial — which skipped,
    and a skip passes — while it was stamped with the four cards behind it."""
    searched_then_switched(ws, store, after=1)

    with pytest.raises(PreconditionError) as refused:
        certify(ws, store, HYP_ID)

    assert refused.value.message == (
        "demo_mr has 4 cards that ran and acted behind it and 1 of them scored under "
        "wf_contribution_bps, so deflated_contribution cannot read the spread of the search "
        "that selected this card: it prices the search from two cards in its units"
    )
    assert refused.value.remedy == (
        "research it further with `kanso research begin demo_mr` until two cards are scored "
        "under wf_contribution_bps"
    )
    assert store.connection.execute("SELECT COUNT(*) FROM certificates").fetchone()[0] == 0


def test_the_carried_strategy_is_priced_for_every_card_behind_it(
    ws: Workspace, store: StateStore
) -> None:
    """The spread is the contribution's own, from its two cards; the count of draws the
    maximum is taken over is all five, the three the Sharpe's search spent among them."""
    searched_then_switched(ws, store, after=2)

    made = certify(ws, store, HYP_ID)

    (deflated,) = [gate for gate in made.gates if gate.id == "deflated_contribution"]
    assert deflated.skipped is None
    assert deflated.evidence["trials"] == records.candidates(store, HYP_ID) == 5
    assert deflated.evidence["scored_trials"] == 2
    assert made.n_trials == 5


def test_a_card_scored_under_the_objective_before_the_re_pin_is_not_certified_by_name(
    ws: Workspace, store: StateStore
) -> None:
    """`cert run --sha` of a pre-switch card: the plan was made for the contribution, so it
    carries the contribution's correction, which skips on a Sharpe, and not the Sharpe's."""
    searched_then_switched(ws, store, after=2)
    before = a_card(ws, store, blob_from("9"), seq=9, metric=2.0, best=False)

    with pytest.raises(PreconditionError) as refused:
        certify(ws, store, HYP_ID, sha=before[:12])

    assert refused.value.message == (
        f"{before[:7]} was scored under wf_sharpe_net, and the plan pinned for demo_mr "
        "carries no deflated_sharpe with its threshold, the search correction for it, so the "
        "search that selected it would go unpriced"
    )
    assert refused.value.remedy == (
        "certify a card scored under wf_contribution_bps, as the best is: `kanso cert run demo_mr`"
    )


def test_a_card_scored_before_the_re_pin_is_not_certified_by_name_behind_one_card_and_a_grid(
    ws: Workspace, store: StateStore
) -> None:
    """One card is no search, but one card behind a declared grid is the best of 28: the plan
    made for the contribution carries no correction for the Sharpe that card was scored
    under, and that is what refuses it, before its spread is asked for."""
    classify(ws, store, {**SWITCHED, "prior_trials": a_grid(ws, 27)}, REVERTING)
    before = a_card(ws, store, blob_from("9"), seq=1, metric=2.0, best=False)
    write_plan(ws, gates=[*CERT_GATES, PRICED])

    with pytest.raises(PreconditionError) as refused:
        certify(ws, store, HYP_ID, sha=before[:12])

    assert refused.value.message == (
        f"{before[:7]} was scored under wf_sharpe_net, and the plan pinned for demo_mr "
        "carries no deflated_sharpe with its threshold, the search correction for it, so the "
        "search that selected it would go unpriced"
    )


def test_a_card_of_another_objective_is_certified_when_the_plan_carries_its_correction(
    ws: Workspace, store: StateStore
) -> None:
    searched_then_switched(ws, store, after=2)
    before = a_card(ws, store, REVERTING, seq=9, metric=2.0, best=False)
    write_plan(ws, gates=[*CERT_GATES, PRICED, SEARCHED])

    made = certify(ws, store, HYP_ID, sha=before[:12])

    (deflated,) = [gate for gate in made.gates if gate.id == "deflated_sharpe"]
    assert deflated.skipped is None
    assert deflated.evidence["trials"] == 6 and deflated.evidence["scored_trials"] == 4


# --- a construct attached to a host -------------------------------------------


def test_an_attached_construct_is_certified_against_its_host(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    classify(ws, store, FILTER, ALLOWING)
    a_card(ws, store, ALLOWING, hyp_id=str(FILTER["id"]), document=FILTER)
    write_plan(ws, str(FILTER["id"]))

    made = certify(ws, store, str(FILTER["id"]))

    assert made.construct.host == HOST
    assert made.objective.id == "marginal_wf_sharpe"
    assert made.objective.value == 0.0, "a filter that allows everything is the host"


def test_an_attached_construct_s_certification_runs_its_host_as_the_version_it_is(
    ws: Workspace, store: StateStore
) -> None:
    """The sleeve under a construct's certification is the host version's certified bytes, so a
    `Config` there giving `bar_resolution` a default is refused naming the copy of them the
    host's certificate keeps, with the host's version remedy."""
    compose_host(ws, store, DECLARING_HOST)
    classify(ws, store, FILTER, ALLOWING)
    a_card(ws, store, ALLOWING, hyp_id=str(FILTER["id"]), document=FILTER)
    subject = run._subject(ws, store, str(FILTER["id"]), None)

    request = run._request(subject, subject.certification)
    with pytest.raises(ValidationError) as refused:
        backtest._sleeve(request)

    copy = f"certificates/{HOST}/{sha256(DECLARING_HOST).hexdigest()[:7]}.py"
    assert (request.version_source, request.version_hyp) == (copy, HOST)
    assert refused.value.message == f"{copy}: {REFUSED}"
    assert refused.value.remedy == version_remedy(HOST)


def test_certifying_against_a_host_the_workspace_no_longer_holds_is_refused(
    ws: Workspace, store: StateStore
) -> None:
    compose_host(ws, store)
    classify(ws, store, FILTER, ALLOWING)
    a_card(ws, store, ALLOWING, hyp_id=str(FILTER["id"]), document=FILTER)
    write_plan(ws, str(FILTER["id"]))
    shutil.rmtree(ws.path("strategies", HOST))

    with pytest.raises(PreconditionError, match="not a composed strategy"):
        certify(ws, store, str(FILTER["id"]))


# --- the small readings the gates depend on -----------------------------------


def a_quote() -> QuoteTick:
    """One quote of the demo instrument, for the readings that are not about bars."""
    return QuoteTick(
        InstrumentId.from_str(INSTRUMENT),
        Price.from_str("10.00"),
        Price.from_str("10.02"),
        Quantity.from_int(1),
        Quantity.from_int(1),
        ts_event=0,
        ts_init=0,
    )


def test_the_instrument_a_point_belongs_to_is_read_off_the_point() -> None:
    assert run._instrument_of(a_quote()) == INSTRUMENT
    assert run._instrument_of(object()) == "", "a market-wide series belongs to no instrument"


def test_a_quote_carries_no_volume_a_capacity_gate_reads() -> None:
    evidence = run._Evidence(0, ())
    evidence.take([(a_quote(),)])

    assert evidence.daily_volume == {}, "a quote is not a day's traded notional"
    assert evidence.lags == {(INSTRUMENT, "quote"): 0.0}, "but it was published, and when"


def a_print_of(instrument: Any, size: int, price: str, hour: int = 15) -> TradeTick:
    """One print of the instrument, `size` of its unit at `price`, on 2024-01-02."""
    from nautilus_trader.model.enums import AggressorSide
    from nautilus_trader.model.identifiers import TradeId

    ts = midnight_ns(date(2024, 1, 2)) + hour * 3_600 * 1_000_000_000
    return TradeTick(
        instrument.id,
        Price.from_str(price),
        Quantity.from_int(size),
        AggressorSide.BUYER,
        TradeId(f"T-{size}-{price}-{hour}"),
        ts_event=ts,
        ts_init=ts,
    )


def test_under_the_print_rules_a_day_s_volume_is_summed_from_its_prints() -> None:
    """Under the print rules a window holds no bars and the trade series is the tape the
    venue fills from, so the prints are the day's volume: each at its own price, summed over
    the day, through the contract multiplier."""
    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    evidence = run._Evidence(0, (share,), prints=True)

    evidence.take([(a_print_of(share, 300, "10.00", 10), a_print_of(share, 100, "12.00", 11))])

    assert evidence.daily_volume == {"OTHER.XNAS": [300 * 10.0 + 100 * 12.0]}


def test_under_touch_and_through_prints_are_a_signal_and_no_volume() -> None:
    """A trade series under `touch` or `through` may be a few prints a session loaded beside
    a grid of quotes; read as the day's volume they would refuse every fill against a
    thousandth of the market, so they are not read, and the gate skips as it did."""
    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    evidence = run._Evidence(0, (share,))

    evidence.take([(a_print_of(share, 300, "10.00", 10), a_print_of(share, 100, "12.00", 11))])

    assert evidence.daily_volume == {}
    assert evidence.lags == {("OTHER.XNAS", "trade"): 0.0}


def test_a_print_its_terms_mark_not_lit_is_a_print_of_its_name_s_trade_series() -> None:
    """A window read with its prints' terms hands the fold an `Unlit` for each print they mark
    not lit, which no type is registered under: its delay and its notional are the trade
    series' own, as the print it was."""
    from nautilus_trader.model.enums import AggressorSide
    from nautilus_trader.model.identifiers import TradeId

    from kanso.nautilus.tape import Unlit

    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    lit = a_print_of(share, 300, "10.00", 10)
    late = int(lit.ts_init) + 3_600 * 1_000_000_000
    unlit = Unlit(
        lit.instrument_id,
        Price.from_str("12.00"),
        Quantity.from_int(100),
        AggressorSide.SELLER,
        TradeId("U-1"),
        ts_event=late,
        ts_init=late + 2_000_000_000,
    )
    evidence = run._Evidence(0, (share,), prints=True)

    evidence.take([(unlit,), (lit,)])

    assert evidence.lags == {("OTHER.XNAS", "trade"): 0.0}
    assert evidence.daily_volume == {"OTHER.XNAS": [100 * 12.0 + 300 * 10.0]}


def test_a_name_with_bars_beside_its_prints_is_read_from_the_bars_alone() -> None:
    """A day's bars already hold its prints' volume, so where both are carried the bars are
    the volume and the prints are not counted a second time."""
    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    evidence = run._Evidence(0, (share,), prints=True)

    evidence.take([(a_bar_of(share, 1_000, "10.00"),), (a_print_of(share, 300, "10.00"),)])

    assert evidence.daily_volume == {"OTHER.XNAS": [10_000.0]}


def test_the_evidence_is_folded_a_chunk_at_a_time_and_each_chunk_handed_on_as_it_came() -> None:
    """Two chunks of one day sum into the day; a chunk passes through the fold unchanged."""
    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    first, second = [(a_bar_of(share, 100, "10.00"),)], [(a_bar_of(share, 300, "10.00"),)]
    evidence = run._Evidence(0, (share,))

    assert evidence.take(first) is first and evidence.take(second) is second
    assert evidence.daily_volume == {"OTHER.XNAS": [4_000.0]}


def a_manual(nautilus_id: str, override: dict[str, str], asset_class: str = "EQUITY") -> Any:
    """One manual entry resolved into the engine's definition, as `instruments.yaml` would be."""
    from kanso.data import instruments
    from kanso.schemas import InstrumentsFile

    entry = InstrumentsFile.model_validate(
        {
            nautilus_id: {
                "nautilus_id": nautilus_id,
                "asset_class": asset_class,
                "manual": True,
                "corporate_actions": "none",
                "override": override,
            }
        }
    )[nautilus_id]
    return instruments.build(entry, instruments.conventions_for(entry, date(2024, 1, 2)))


def a_bar_of(instrument: Any, volume: int, close: str) -> Bar:
    """One daily bar of the instrument that traded `volume` of its unit at `close`."""
    return Bar(
        BarType.from_str(f"{instrument.id}-1-DAY-LAST-EXTERNAL"),
        Price.from_str(close),
        Price.from_str(close),
        Price.from_str(close),
        Price.from_str(close),
        Quantity.from_int(volume),
        ts_event=midnight_ns(date(2024, 1, 2)),
        ts_init=midnight_ns(date(2024, 1, 2)),
    )


def test_a_day_s_volume_is_notional_in_contracts_and_in_shares_alike() -> None:
    """A bar's volume counts the instrument's unit — contracts for a perpetual, shares for a
    share — and a fill's notional is `qty x px x multiplier`, so the day's volume a fill is
    held to is `volume x close x multiplier` of the same definition. A share's multiplier is
    one and its numbers do not move."""
    perpetual = a_manual(
        "BTCUSDT-PERP.SIM",
        {
            "instrument_class": "swap",
            "base_currency": "BTC",
            "quote_currency": "USDT",
            "settlement_currency": "USDT",
            "multiplier": "0.01",
            "price_increment": "0.1",
            "size_increment": "1",
            "lot_size": "1",
        },
        asset_class="CRYPTOCURRENCY",
    )
    share = a_manual("OTHER.XNAS", {"currency": "USD", "price_increment": "0.01", "lot_size": "1"})
    assert type(perpetual).__name__ == "CryptoPerpetual" and float(perpetual.multiplier) == 0.01
    assert float(share.multiplier) == 1.0
    traded = [(a_bar_of(perpetual, 1_000, "40000.0"), a_bar_of(share, 1_000, "40000.00"))]
    evidence = run._Evidence(0, (perpetual, share))

    evidence.take(traded)

    assert evidence.daily_volume == {
        "BTCUSDT-PERP.SIM": [1_000 * 40_000.0 * 0.01],
        "OTHER.XNAS": [1_000 * 40_000.0],
    }, "a thousand contracts of a hundredth of a coin are ten coins, not a thousand"


def test_a_data_class_whose_instant_comes_from_the_source_documents_no_delay(
    ws: Workspace,
) -> None:
    derived = a_manifest(ws, publication="delayed", publication_rule="official_close")
    supplied = a_manifest(
        ws, publication="delayed", publication_rule="fundamental", instrument="OTHER3.XNAS"
    )
    realtime = a_manifest(ws, instrument="OTHER4.XNAS")

    assert run._required_lag(derived) == 900.0
    assert run._required_lag(supplied) == 0.0, "a filing's instant is a fact about the filing"
    assert run._required_lag(realtime) == 0.0


def _status(store: StateStore, hyp_id: str) -> str:
    row = store.connection.execute(
        "SELECT status FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return str(row["status"])


def _failures(store: StateStore, hyp_id: str) -> int:
    row = store.connection.execute(
        "SELECT consecutive_cert_failures FROM hypotheses WHERE hyp_id = ?", (hyp_id,)
    ).fetchone()
    return int(row[0])


def test_an_attached_subject_carries_its_own_budget_as_a_parameter() -> None:
    from types import SimpleNamespace

    from kanso.certify.run import _own_budget
    from tests.criteria.builders import make_hyp

    assert _own_budget(SimpleNamespace(hyp=make_hyp())) == {}
    sized = make_hyp(sizing={"mode": "full_book", "budget": 2_500.0})
    assert _own_budget(SimpleNamespace(hyp=sized)) == {"sizing_budget": 2_500.0}
    capped = make_hyp(sizing={"mode": "full_book", "budget": 2_500.0, "cap": "room"})
    assert _own_budget(SimpleNamespace(hyp=capped)) == {
        "sizing_budget": 2_500.0,
        "sizing_room": True,
    }


def test_a_capped_sleeve_is_certified_as_its_cards_ran(ws: Workspace, store: StateStore) -> None:
    """`cap: room` is read off the file the run pinned and reaches the run of every window a
    certificate asks for, so the certificate sizes as the cards it certifies did."""
    capped = document(sizing={"mode": "full_book", "budget": 10_000, "cap": "room"}, **BOOK)
    classify(ws, store, capped, SIZED_HOST)
    a_card(ws, store, SIZED_HOST, document=capped)

    subject = run._subject(ws, store, HYP_ID, None)

    assert (subject.sleeve_budget, subject.sleeve_room) == (10_000.0, True)
    for window in (subject.research, subject.certification):
        assert run._request(subject, window).sleeve_room is True


# --- warming ------------------------------------------------------------------

WARMED = document(warmup={"sessions": 3})

CAPACITY_OVER_THE_WINDOW: dict[str, Any] = {
    "id": "capacity_vs_adv",
    "stage": "cert",
    "params": {"participation": 0.2, "adv_days": 30},
    "rationale": "averaged over more days than the window holds, so every day counts",
}


def a_warmed_subject(ws: Workspace, store: StateStore) -> None:
    """The reverting sleeve carded under a warmed hypothesis, with December in the pin."""
    load_december(ws)
    classify(ws, store, WARMED, REVERTING)
    a_card(ws, store, REVERTING, document=WARMED)
    write_plan(ws, gates=[*CERT_GATES, CAPACITY_OVER_THE_WINDOW])


def test_a_subject_resolves_both_prefixes_once_and_every_run_of_a_window_is_handed_it(
    ws: Workspace, store: StateStore
) -> None:
    a_warmed_subject(ws, store)

    subject = run._subject(ws, store, HYP_ID, None)

    assert subject.research_prefix == (date(2023, 12, 29), date(2023, 12, 31))
    assert subject.certification_prefix == (date(2024, 2, 3), date(2024, 2, 5))
    assert run._request(subject, subject.research).prefix == subject.research_prefix
    assert (
        run._request(subject, subject.certification, overrides={"notional": 1.0}).prefix
        == subject.certification_prefix
    )


def test_the_evidence_gates_are_shown_the_window_and_never_the_prefix(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The lags and the volume are the certification window's own: the subject's run is fed
    the prefix, and the fold its chunks pass through on the way takes none of it."""
    a_warmed_subject(ws, store)
    handed: list[int] = []
    take = run._Evidence.take

    def watched(evidence: Any, groups: Any) -> Any:
        handed.extend(int(point.ts_init) for group in groups for point in group)
        return take(evidence, groups)

    monkeypatch.setattr(run._Evidence, "take", watched)

    made = certify(ws, store, HYP_ID)

    failed = [gate for gate in made.gates if gate.skipped is None and not gate.passed]
    assert [gate.id for gate in failed] == ["entry_timing"], (
        "warmed, the sleeve trades every cycle of the window, so a shift by whole cycles "
        "trades each of them again: a tie with what it made, which counts against it"
    )
    (timing,) = failed
    assert timing.evidence["null_max"] == timing.evidence["observed_bps_per_trade"]
    opens = midnight_ns(CERTIFICATION[0])
    assert min(handed) < opens, "the subject's run was handed its prefix through the fold"
    assert len([stamp for stamp in handed if stamp >= opens]) == (
        (CERTIFICATION[1] - CERTIFICATION[0]).days + 1
    )
    (capacity,) = [gate for gate in made.gates if gate.id == "capacity_vs_adv"]
    window = [
        float(bar.volume) * float(bar.close)
        for bar in bars(SPAN)
        if CERTIFICATION[0] <= day_of(int(bar.ts_init)) <= CERTIFICATION[1]
    ]
    assert capacity.evidence["instruments"][INSTRUMENT]["adv"] == pytest.approx(
        sum(window) / len(window)
    )


# --- a benchmark ---------------------------------------------------------------


HELD = document(
    benchmark={"hold": "first_leg"},
    objective={"id": "wf_sharpe_vs_hold", "params": {"min_delta": 0.0, "k_se": 0.5}},
)
"""The demo sleeve, measured against a hold of its one instrument."""

PLATEAU = {
    "id": "param_plateau",
    "stage": "cert",
    "params": {"perturb_pct": 10.0, "keep_fraction": 0.0},
    "rationale": "the perturbed subject is measured against the same hold",
}


def test_both_windows_are_measured_against_their_own_hold_and_a_perturbation_moves_neither(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify(ws, store, HELD, REVERTING)
    a_card(ws, store, REVERTING, document=HELD)
    write_plan(ws, gates=[*CERT_GATES, PLATEAU])
    derived: list[tuple[date, date]] = []
    original = backtest.benchmark

    def counted(request: backtest.RunRequest) -> backtest.RunRequest:
        derived.append(request.window)
        return original(request)

    monkeypatch.setattr(run.backtest, "benchmark", counted)
    made = certify(ws, store, HYP_ID)

    assert derived == [(date(2024, 1, 1), date(2024, 1, 31)), CERTIFICATION], (
        "one hold per window for the certificate, the research window's first, whatever "
        "param_plateau moved; composing the pass runs nothing"
    )
    subject = run._subject(ws, store, HYP_ID, None)
    measured = run._measure(subject)
    for hold in (measured.benchmark_certification, measured.benchmark_research):
        assert hold is not None and len(hold.fills) == 1 and hold.trades == ()
    assert made.objective.id == "wf_sharpe_vs_hold"
    assert (made.objective.value, made.objective.se) == pytest.approx(
        wf_sharpe_vs_hold.compute(
            measured.certification, subject.folds, benchmark=measured.benchmark_certification
        )
    )
    (window,) = [gate for gate in made.gates if gate.id == "embargoed_window"]
    assert window.evidence["research"] == pytest.approx(
        wf_sharpe_vs_hold.compute(
            measured.research, subject.folds, benchmark=measured.benchmark_research
        )[0]
    )
    (plateau,) = [gate for gate in made.gates if gate.id == "param_plateau"]
    assert plateau.evidence["n_backtests"] == 2
    assert plateau.evidence["unperturbed"] == pytest.approx(made.objective.value)


def test_a_sleeve_without_a_benchmark_runs_no_hold(ws: Workspace, store: StateStore) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)

    measured = run._measure(run._subject(ws, store, HYP_ID, None))

    assert (measured.benchmark_certification, measured.benchmark_research) == (None, None)


# --- entry timing -------------------------------------------------------------

MIRROR = REVERTING.replace(
    b"first > second > third and not", b"first < second < third and not"
).replace(b"first < second < third and self.long", b"first > second > third and self.long")
"""The reverter the wrong way round: it buys the peak and sells the trough, so it loses out of
sample and `embargoed_window` refuses it."""


def timing_reads(monkeypatch: pytest.MonkeyPatch) -> list[tuple[date, date]]:
    """The window of every read `entry_timing`'s reader makes, as it makes it."""
    read: list[tuple[date, date]] = []
    original = backtest.window_chunks

    def counted(request: backtest.RunRequest, catalog: Any) -> Any:
        if sys._getframe(1).f_code is run._session_prices.__code__:
            read.append(request.window)
        return original(request, catalog)

    monkeypatch.setattr(run.backtest, "window_chunks", counted)
    return read


def test_the_reverting_sleeve_s_timing_is_told_from_the_same_trades_a_cycle_later(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every shift by whole cycles lands one of its trades on the window's shallow first cycle,
    and every other shift buys off the trough, so no draw earns what it did: the smallest p the
    window can resolve, one read of the window, and its own value the runner's."""
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws)
    read = timing_reads(monkeypatch)

    made = certify(ws, store, HYP_ID)

    (timing,) = [gate for gate in made.gates if gate.id == "entry_timing"]
    assert made.verdict == "pass" and timing.skipped is None and timing.passed
    assert read == [CERTIFICATION], "one more read of the certification window, for the gate"
    evidence = timing.evidence
    assert (evidence["sessions"], evidence["min_offset"], evidence["draws"]) == (24, 3, 19)
    assert evidence["p"] == evidence["min_attainable_p"] == 1 / 20
    assert evidence["null_max"] < evidence["observed_bps_per_trade"]
    assert evidence["observed_bps_per_trade"] == pytest.approx(
        evidence["observed_runner_bps_per_trade"]
    )


def test_offset_zero_charges_a_real_run_s_fills_what_the_runner_charged_them(
    ws: Workspace, store: StateStore
) -> None:
    from kanso.criteria.timing import draw, keys_of, place

    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    subject = run._subject(ws, store, HYP_ID, None)
    window = run._measure(subject).certification

    prices = run._session_prices(subject, keys_of(window))
    own = draw([place(t, prices) for t in window.trades], prices, window.venue_model, 0)

    assert own.costs == tuple(tuple(f.cost for f in t.fills) for t in window.trades)
    assert own.kept == len(window.trades) == 5


def test_a_failed_window_spares_the_read_and_says_what_it_spared(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    classify(ws, store, DOCUMENT, MIRROR)
    a_card(ws, store, MIRROR)
    write_plan(ws)
    read = timing_reads(monkeypatch)

    made = certify(ws, store, HYP_ID)

    (window,) = [gate for gate in made.gates if gate.id == "embargoed_window"]
    (timing,) = [gate for gate in made.gates if gate.id == "entry_timing"]
    assert window.skipped is None and not window.passed
    assert (timing.skipped, timing.passed, timing.evidence) == (run.TIMING_SPARED, True, {})
    assert read == [], "the window was not read again"
    assert len(run.TIMING_SPARED) <= 200


def test_a_failed_window_still_spares_the_gates_that_run_or_read_it_again(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The research gates are judged before the certification window is read and record what
    they judged; the gates that re-run the subject over that window, or read it again, are
    spared by the window gate's refusal exactly as before."""
    from kanso.criteria import gates as implemented
    from kanso.criteria.context import verdict

    class Refusing:
        id = "embargoed_window"

        def evaluate(self, _: Any) -> Any:
            return verdict(self.id, False, {"refused": "by the test"})

    registry = {**implemented(), "embargoed_window": Refusing()}
    monkeypatch.setattr(run, "gates", lambda: registry)
    latency = {
        "id": "latency_stress",
        "stage": "cert",
        "params": {"mult_a": 2.0, "mult_b": 5.0, "keep_fraction": 0.5},
        "rationale": "a slower route",
    }
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=[*CERT_GATES, PLATEAU, latency])
    read = timing_reads(monkeypatch)
    moved: list[tuple[tuple[date, date], dict[str, float], bool]] = []
    original = backtest.execute_chunked

    def counted(request: backtest.RunRequest, *args: Any, **kwargs: Any) -> Any:
        stressed = request.venue_model != venue_model().model_dump()
        if request.overrides or stressed:
            moved.append((request.window, dict(request.overrides), stressed))
        return original(request, *args, **kwargs)

    monkeypatch.setattr(backtest, "execute_chunked", counted)

    made = certify(ws, store, HYP_ID)

    found = {gate.id: gate for gate in made.gates}
    assert made.verdict == "fail" and not found["embargoed_window"].passed
    for spared in ("param_plateau", "latency_stress"):
        assert (found[spared].skipped, found[spared].passed) == (run.WINDOW_FAILED, True)
    assert found["entry_timing"].skipped == run.TIMING_SPARED
    assert read == [], "the window was not read again"
    plateau = found["research_plateau"]
    assert plateau.skipped is None and plateau.passed, "judged before the window, and kept"
    assert [window for window, _, _ in moved] == [RESEARCH] * plateau.evidence["n_backtests"]
    assert not any(stressed for _, _, stressed in moved)


def test_a_card_scored_on_a_sharpe_before_a_re_pin_is_not_certified_without_entry_timing(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`cert run --sha` of a card scored on `wf_sharpe_net` before a re-pin to the Sharpe against
    a hold: the plan, made for the hold, rightly carries no `entry_timing`, and the card is
    judged on its own objective, which no certificate is judged on without it."""
    classify(ws, store, HELD, REVERTING)
    before = a_card(ws, store, REVERTING)
    write_plan(ws, gates=REQUIRED_GATES)
    read = timing_reads(monkeypatch)

    with pytest.raises(PreconditionError) as refused:
        certify(ws, store, HYP_ID, sha=before[:12])

    assert refused.value.message == (
        f"{before[:7]} was scored under wf_sharpe_net, and the plan pinned for demo_mr carries "
        "no entry_timing with every parameter set, which every certificate of wf_sharpe_net is "
        "judged by, so a drift it held would be credited as timing"
    )
    assert refused.value.remedy == (
        "certify a card scored under wf_sharpe_vs_hold, as the best is: `kanso cert run demo_mr`"
    )
    assert store.connection.execute("SELECT COUNT(*) FROM certificates").fetchone()[0] == 0
    assert read == []

    write_plan(ws, gates=CERT_GATES)
    made = certify(ws, store, HYP_ID, sha=before[:12])

    assert made.objective.id == "wf_sharpe_net"
    (timing,) = [gate for gate in made.gates if gate.id == "entry_timing"]
    assert timing.skipped is None and read == [CERTIFICATION]


def test_a_plan_that_does_not_name_entry_timing_reads_the_window_no_more(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Sharpe against a hold is not held to the gate; a plan that leaves it out pays nothing."""
    classify(ws, store, HELD, REVERTING)
    a_card(ws, store, REVERTING, document=HELD)
    write_plan(ws, gates=REQUIRED_GATES)
    read = timing_reads(monkeypatch)

    made = certify(ws, store, HYP_ID)

    assert "entry_timing" not in [gate.id for gate in made.gates]
    assert read == []


def test_a_pinned_plan_for_a_sharpe_without_entry_timing_is_refused_with_the_replan(
    ws: Workspace, store: StateStore
) -> None:
    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    write_plan(ws, gates=REQUIRED_GATES)

    with pytest.raises(ValidationError) as refused:
        certify(ws, store, HYP_ID)

    assert refused.value.message == (
        "the plan pinned for demo_mr is not one this kanso can run: gates: entry_timing is "
        "required for wf_sharpe_net, its objective, and every plan for it includes the gate "
        "with every parameter set"
    )
    assert refused.value.remedy == "run `kanso cert plan demo_mr --replan` to plan again"


def test_the_reader_folds_bars_prints_and_quotes_and_nothing_before_the_window(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bar is read at its close, a print at its price and a quote at its bid and ask, each
    name from the first series it has, and a point of the prefix belongs to no session."""
    from nautilus_trader.model.enums import AggressorSide
    from nautilus_trader.model.identifiers import TradeId

    from kanso.criteria.timing import BAR, PRINT, QUOTE, Reading, instant_at

    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    subject = run._subject(ws, store, HYP_ID, None)
    day = CERTIFICATION[0]
    at = instant_at(day, 16 * 3_600 * 1_000_000_000)
    early = midnight_ns(day) - 1
    printed, quoted = InstrumentId.from_str("P.XNAS"), InstrumentId.from_str("Q.XNAS")
    bar = Bar(
        BarType.from_str(f"{INSTRUMENT}-1-DAY-LAST-EXTERNAL"),
        *(Price.from_str("10.00"),) * 4,
        Quantity.from_int(1),
        ts_event=at,
        ts_init=at,
    )
    stale = Bar(bar.bar_type, *(Price.from_str("99.00"),) * 4, Quantity.from_int(1), early, early)
    trade_tick = TradeTick(
        printed,
        Price.from_str("20.00"),
        Quantity.from_int(1),
        AggressorSide.BUYER,
        TradeId("T-1"),
        ts_event=at,
        ts_init=at,
    )
    quote = QuoteTick(
        quoted,
        Price.from_str("29.90"),
        Price.from_str("30.10"),
        Quantity.from_int(1),
        Quantity.from_int(1),
        ts_event=at,
        ts_init=at,
    )
    monkeypatch.setattr(
        run.backtest,
        "window_chunks",
        lambda *_: ((), iter([((stale,), (bar,), (trade_tick,), (quote,), (object(),))])),
    )
    wall = 16 * 3_600 * 1_000_000_000
    keys = [(INSTRUMENT, wall), (str(printed), wall), (str(quoted), wall)]

    prices = run._session_prices(subject, keys)

    assert prices.sessions == (day,)
    assert prices.source == {INSTRUMENT: BAR, str(printed): PRINT, str(quoted): QUOTE}
    assert [prices.marks[key][0] for key in keys] == [
        Reading(at, 10.0, 10.0),
        Reading(at, 20.0, 20.0),
        Reading(at, 29.9, 30.1),
    ]
    assert prices.schedules == {}


def test_the_reader_reads_a_delayed_feed_at_the_instants_it_was_published(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One-minute bars published fifteen minutes after the minute they close, as kanso's own
    `delayed_trade` rule stamps them: the venue fills a buy at 10:30 at the 10:15 bar it has
    applied and a sale at 10:50 at the 10:35 one, and the reader prices the trade at offset 0
    where the runner struck it, never at a bar the market had yet to publish."""
    from nautilus_trader.model.data import BarSpecification
    from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType

    from kanso.criteria.timing import draw, instant_at, place, wall_of
    from kanso.data.publication import stamp
    from tests.criteria.test_entry_timing import MODEL, a_fill, a_trade

    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    subject = run._subject(ws, store, HYP_ID, None)
    minute, day = 60 * 1_000_000_000, CERTIFICATION[0] + timedelta(days=1)
    one_minute = BarType(
        InstrumentId.from_str(INSTRUMENT),
        BarSpecification(1, BarAggregation.MINUTE, PriceType.LAST),
        AggregationSource.EXTERNAL,
    )
    made = []
    for at in range(9 * 60 + 31, 11 * 60 + 1):
        close = Price(10.0 if at < 10 * 60 + 20 else 11.0, 2)
        stamped = instant_at(day, at * minute)
        made.append(
            Bar(one_minute, close, close, close, close, Quantity.from_int(100), stamped, stamped)
        )
    points = list(stamp(made, "delayed_trade"))
    monkeypatch.setattr(run.backtest, "window_chunks", lambda *_: ((), iter([[points]])))

    def struck(at: int) -> float:
        public = [p for p in points if p.ts_init <= instant_at(day, at * minute)]
        return float(max(public, key=lambda p: p.ts_init).close)

    buy, sell = 10 * 60 + 30, 10 * 60 + 50
    trade = a_trade(
        a_fill(day, "BUY", 100.0, struck(buy), name=INSTRUMENT, wall=buy * minute),
        a_fill(day, "SELL", 100.0, struck(sell), name=INSTRUMENT, wall=sell * minute),
    )
    keys = sorted({(f.instrument_id, wall_of(f.ts_ns)[1]) for f in trade.fills})

    prices = run._session_prices(subject, keys)
    own = draw([place(trade, prices)], prices, MODEL, 0)

    assert (struck(buy), struck(sell)) == (10.0, 11.0)
    session = prices.sessions.index(day)
    reading = prices.marks[(INSTRUMENT, buy * minute)][session]
    assert reading is not None
    assert reading.ask == 10.0 and reading.ts_ns <= instant_at(day, buy * minute)
    assert own.pnl == (pytest.approx(trade.pnl_net),)


def test_the_reader_dates_a_night_s_bars_to_the_session_the_night_runs_into(
    ws: Workspace, store: StateStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A minute subject certified over the week the first US equity night session opened: the bars
    of Sunday evening are Monday's session, read off the definition's own market, so the window
    holds five sessions and a trade opened in one night and closed in the next prices at its own
    instants, each leg at its own night's bar."""
    from nautilus_trader.model.data import BarSpecification
    from nautilus_trader.model.enums import AggregationSource, BarAggregation, PriceType

    from kanso.criteria.timing import draw, instant_at, keys_of, place
    from tests.criteria.test_entry_timing import MODEL, a_fill, a_run, a_trade

    classify(ws, store, DOCUMENT, REVERTING)
    a_card(ws, store, REVERTING)
    subject = run._subject(ws, store, HYP_ID, None)
    definition = backtest.window_chunks(
        run._request(subject, subject.certification), subject.catalog
    )[0]
    monday, friday = date(2026, 12, 7), date(2026, 12, 11)
    span = subject.hyp.windows.certification.model_copy(update={"start": monday, "end": friday})
    windows = subject.hyp.windows.model_copy(update={"certification": span})
    week = replace(
        subject,
        hyp=subject.hyp.model_copy(update={"resolution": "1m", "windows": windows}),
    )
    hour = 3_600 * 1_000_000_000
    one_minute = BarType(
        InstrumentId.from_str(INSTRUMENT),
        BarSpecification(1, BarAggregation.MINUTE, PriceType.LAST),
        AggregationSource.EXTERNAL,
    )
    days = [monday + timedelta(days=n) for n in range(5)]
    stamps = [instant_at(day, wall * hour) for day in days for wall in (-2, 2, 10, 16)]
    points = [
        Bar(one_minute, *(Price(10.0 + n, 2),) * 4, Quantity.from_int(1), at, at)
        for n, at in enumerate(stamps)
    ]
    monkeypatch.setattr(run.backtest, "window_chunks", lambda *_: (definition, iter([[points]])))
    sunday = monday - timedelta(days=1)
    trade = a_trade(
        a_fill(sunday, "BUY", 100.0, 10.0, name=INSTRUMENT, wall=22 * hour),
        a_fill(monday, "SELL", 100.0, 14.0, name=INSTRUMENT, wall=22 * hour),
    )

    prices = run._session_prices(week, keys_of(a_run([trade], days)))
    placed = place(trade, prices)

    assert prices.sessions == tuple(days)
    assert (placed.first, placed.last) == (0, 1)
    assert draw([placed], prices, MODEL, 0).pnl == (pytest.approx(trade.pnl_net),)


def midnight_bars(rule: str) -> list[Bar]:
    """The saw-tooth of `bars`, one bar a day stamped at the New York midnight that ends it — a
    vendor's daily aggregate — and published as `rule` says, a delay after it."""
    from kanso.criteria.timing import instant_at
    from kanso.data.publication import stamp

    first = SPAN[0] - timedelta(days=1)
    made: list[Bar] = []
    for index in range((SPAN[1] - first).days):
        day = first + timedelta(days=index)
        close = Price(SHALLOW[1] if day == SHALLOW[0] else price(index), 2)
        at = instant_at(day + timedelta(days=1), 0)
        made.append(
            Bar(
                bar_type(),
                close,
                Price(close.as_double() + 0.25, 2),
                Price(close.as_double() - 0.25, 2),
                close,
                Quantity.from_int(10_000),
                ts_event=at,
                ts_init=at,
            )
        )
    return list(stamp(made, rule))


def test_daily_bars_published_after_new_york_midnight_are_judged(tmp_path: Path) -> None:
    """Daily bars stamped at the New York midnight that ends each day and published fifteen
    minutes later, under the declared `official_close` rule: each fill is struck at a bar the
    window holds, at the instant it was published, so the gate prices every trade at its own
    instants and judges the book rather than failing it as unplaced."""
    from kanso.data import catalog, snapshot
    from kanso.data.instruments import resolve_universe
    from kanso.env import write as write_envelope
    from kanso.workspace import init

    made = init(tmp_path / "ws")
    with StateStore(made.path("state.db")) as opened:
        opened.migrate()
        write_instruments(made)
        resolve_universe(made, [INSTRUMENT], RESEARCH[0])
        ref = replace(dataset(), publication="delayed", publication_rule="official_close")
        catalog.write(made, midnight_bars("official_close"), ref=ref, source="synthetic")
        snapshot.freeze(made)
        write_envelope(made, ENVELOPE)
        classify(made, opened, DOCUMENT, REVERTING)
        a_card(made, opened, REVERTING)
        write_plan(made)

        certified = certify(made, opened, HYP_ID)

    (window,) = [gate for gate in certified.gates if gate.id == "embargoed_window"]
    (timing,) = [gate for gate in certified.gates if gate.id == "entry_timing"]
    assert window.passed and timing.skipped is None
    assert "observed_dropped" not in timing.evidence, timing.evidence
    assert timing.evidence["draws"] > 0
    assert timing.evidence["observed_bps_per_trade"] == pytest.approx(
        timing.evidence["observed_runner_bps_per_trade"]
    )
