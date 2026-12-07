"""`kanso cert`: planning, running and showing a certification through the commands typed.

The register is the mock on every tier, so the plan here is a real router call over a real
prompt and no socket is opened. The subjects are real cards of a real run: certification
judges the bytes a card recorded, so a card inserted by hand would prove nothing about the
command that certifies one.

What is asserted here is the command surface — the arguments, the exit codes, the one JSON
object, the lines a person reads — and the two things only the command line can be asked
about: that a failing verdict is a result rather than an error, and that the refusals to
certify twice arrive as exit 2.
"""

from __future__ import annotations

from math import ceil, sqrt
from pathlib import Path
from typing import Any

import pytest
import yaml
from typer.testing import CliRunner

from kanso.errors import Exit
from kanso.research import records
from kanso.state import StateStore
from tests.params import pairs

from . import mocked
from .conftest import (
    DRAFT,
    HYP_ID,
    INSTRUMENT,
    RESEARCH,
    at,
    classify,
    payload,
    write_hypothesis,
)


def begin(runner: CliRunner, root: Path) -> dict[str, Any]:
    """Open the run whose baseline card is the flat, non-trading strategy."""
    result = at(runner, root, "research", "begin", HYP_ID, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


def keep(runner: CliRunner, root: Path) -> dict[str, Any]:
    """One driven card: the scripted `revert` proposal, which keeps and becomes `best`."""
    result = at(runner, root, "research", "run", HYP_ID, "--cards", 1, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


@pytest.fixture
def researched(runner: CliRunner, mocked_ws: Path) -> Path:
    """A workspace whose hypothesis has a baseline card and a `best` worth certifying."""
    begin(runner, mocked_ws)
    document = keep(runner, mocked_ws)
    assert document["best_sha"], "the first driven card keeps, or nothing here has a subject"
    return mocked_ws


def plan_document(root: Path) -> dict[str, Any]:
    """The pinned plan as it stands on disk."""
    text = (root / "certificates" / HYP_ID / "plan.yaml").read_text(encoding="utf-8")
    document: dict[str, Any] = yaml.safe_load(text)
    return document


def certificates(root: Path) -> list[Path]:
    """Every certificate file written for the demo hypothesis."""
    directory = root / "certificates" / HYP_ID
    return sorted(path for path in directory.glob("*.yaml") if path.name != "plan.yaml")


def calls(root: Path, task: str) -> int:
    """How many ledgered calls one task class has made, which is what a plan costs."""
    with StateStore(root / "state.db") as store:
        counted = store.connection.execute(
            "SELECT COUNT(*) AS n FROM spend WHERE task_class = ?", (task,)
        ).fetchone()
    return int(counted["n"])


def baseline_sha(root: Path) -> str:
    """The sha of the run's first card — the flat strategy, which never trades."""
    with StateStore(root / "state.db") as store:
        return records.cards_of(store, HYP_ID)[0].strategy_sha


# -- cert plan ----------------------------------------------------------------------


def test_a_plan_is_written_pinned_and_reported(runner: CliRunner, researched: Path) -> None:
    result = at(runner, researched, "cert", "plan", HYP_ID, "--json")

    document = payload(result)
    assert result.exit_code == Exit.OK
    assert document["plan_version"] == 1
    assert [gate["id"] for gate in document["gates"]] == [
        gate["id"] for gate in mocked.PLAN["gates"]
    ]
    assert document["path"] == str(researched / "certificates" / HYP_ID / "plan.yaml")
    assert plan_document(researched)["hyp_id"] == HYP_ID


def test_the_plan_reads_as_the_gates_the_stages_and_the_reasons(
    runner: CliRunner, researched: Path
) -> None:
    result = at(runner, researched, "cert", "plan", HYP_ID)

    assert result.exit_code == Exit.OK
    assert "version 1" in result.stdout
    assert "embargoed_window" in result.stdout and "min_fraction=0.0" in result.stdout
    assert "live_drift" in result.stdout and "no params" in result.stdout
    assert "bootstrap" in result.stdout, "an exclusion is part of the plan"
    assert f"kanso cert run {HYP_ID}" in result.stdout


def sized(min_duration: str) -> dict[str, Any]:
    """The fixture's plan with its paper window set, which is the operator's real choice."""
    gates = [
        dict(gate, params=pairs({"min_duration": min_duration, "horizon_mult": 20.0}))
        if gate["id"] == "paper_forward"
        else gate
        for gate in mocked.PLAN["gates"]
    ]
    return {**mocked.PLAN, "gates": gates}


def test_a_paper_window_too_short_for_its_band_to_refuse_anything_is_warned_about(
    runner: CliRunner, researched: Path
) -> None:
    """The fixture certifies over 61 days and its plan judges paper over five: a warning."""
    result = at(runner, researched, "cert", "plan", HYP_ID)
    document = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))

    assert result.exit_code == Exit.OK
    assert "warning" in result.stdout
    assert "paper window 5d against a 61d certification window" in result.stdout
    (warning,) = document["warnings"]
    assert "as wide as the certification value's own" in warning
    assert plan_document(researched)["plan_version"] == 1, "a warning pins the plan all the same"


def test_a_paper_window_the_certification_window_can_judge_is_not(
    runner: CliRunner, researched: Path
) -> None:
    mocked.scripted(researched, certify_plan=[sized("5d"), sized("30d")])
    assert at(runner, researched, "cert", "plan", HYP_ID, "--json").exit_code == Exit.OK

    result = at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json")

    assert payload(result)["warnings"] == []
    assert "warning" not in at(runner, researched, "cert", "plan", HYP_ID).stdout


def test_the_plan_states_what_the_windows_resolve_for_the_best_card(
    runner: CliRunner, researched: Path
) -> None:
    """Stated from the best card's own metric and error, after the plan is pinned: the window
    gate's bar is a `min_fraction` of nothing, so an edge of zero clears it half the time."""
    result = at(runner, researched, "cert", "plan", HYP_ID)
    document = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))
    with StateStore(researched / "state.db") as store:
        best = records.cards_of(store, HYP_ID)[-1]

    stated = document["power"]
    assert stated["research"] == best.metric
    assert stated["research_se"] == best.metric_se
    assert stated["resolves"] == pytest.approx(2.4865 * stated["standard_error"], rel=1e-4)
    assert stated["bar"] == 0.0 and stated["pass_at_zero"] == 0.5
    assert "power      resolves" in result.stdout
    assert "embargoed_window passes" in result.stdout and "0.50 at zero" in result.stdout


def test_a_plan_with_no_best_card_says_there_is_nothing_to_state_power_from(
    runner: CliRunner, mocked_ws: Path
) -> None:
    result = at(runner, mocked_ws, "cert", "plan", HYP_ID)
    document = payload(at(runner, mocked_ws, "cert", "plan", HYP_ID, "--json"))

    assert result.exit_code == Exit.OK
    assert document["power"] is None
    assert "no best card yet" in result.stdout


def test_the_plan_states_when_the_forward_window_first_judges(
    runner: CliRunner, researched: Path
) -> None:
    """From the best card's metric and error, at the `resolve` the planner chose: how long the
    forward window runs before `forward_holdout` judges, and its error after a year. No
    version is marked `promotable` before that, so it is the wait for live capital, from
    research's value. This best is so many errors clear that research alone would say under a
    day; the gate judges on no fewer periods than one in each of four folds, so the line says
    four."""
    result = at(runner, researched, "cert", "plan", HYP_ID)
    document = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))
    with StateStore(researched / "state.db") as store:
        best = records.cards_of(store, HYP_ID)[-1]
    days = (RESEARCH[1] - RESEARCH[0]).days + 1

    forward = document["forward"]
    assert best.metric > 0 and best.metric_se > 0
    assert (forward["resolve"], forward["period"]) == (1.0, "1d")
    raw, fewest = days * (best.metric_se / best.metric) ** 2, 4
    assert raw < fewest
    assert forward["days_to_judge"] == pytest.approx(max(raw, fewest))
    assert forward["periods_to_judge"] == max(ceil(raw), fewest)
    assert forward["se_after_one_year"] == pytest.approx(best.metric_se * sqrt(days / 365))
    assert "forward    forward_holdout first judges after about" in result.stdout
    assert "periods of 1d) at resolve 1" in result.stdout


def test_a_best_at_or_below_zero_states_no_forward_wait() -> None:
    """No wait can be stated from research's estimate there, and that is all the line says:
    the gate judges the certified value, so a version certified above zero from such a best is
    judged all the same."""
    from kanso.certify.plan import Forward
    from kanso.cli.cert import _forward

    unstated = Forward(
        resolve=1.0,
        period="1d",
        days_to_judge=None,
        periods_to_judge=None,
        se_after_one_year=2.5,
    )

    assert _forward(unstated) == (
        "forward_holdout states no wait at resolve 1: research's estimate is at or too near zero "
        "to state one from, and the gate judges the certified value · se 2.5 after a year"
    )


def test_a_plan_with_no_best_card_states_no_forward_wait(
    runner: CliRunner, mocked_ws: Path
) -> None:
    result = at(runner, mocked_ws, "cert", "plan", HYP_ID)

    assert payload(at(runner, mocked_ws, "cert", "plan", HYP_ID, "--json"))["forward"] is None
    assert "forward    nothing to state" in result.stdout


def test_reading_a_pinned_plan_costs_nothing(runner: CliRunner, researched: Path) -> None:
    assert at(runner, researched, "cert", "plan", HYP_ID, "--json").exit_code == Exit.OK

    again = at(runner, researched, "cert", "plan", HYP_ID, "--json")

    assert payload(again)["plan_version"] == 1
    assert calls(researched, "certify_plan") == 1, "a pinned plan is read, not asked for again"


def test_replan_mints_the_next_version_and_pays_again(runner: CliRunner, researched: Path) -> None:
    at(runner, researched, "cert", "plan", HYP_ID, "--json")

    result = at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json")

    assert payload(result)["plan_version"] == 2
    assert plan_document(researched)["plan_version"] == 2
    assert calls(researched, "certify_plan") == 2


def test_a_hypothesis_that_was_never_classified_cannot_be_planned(
    runner: CliRunner, mocked_ws: Path
) -> None:
    path = write_hypothesis(mocked_ws, base=DRAFT, id="draft_one")
    assert at(runner, mocked_ws, "hyp", "add", path).exit_code == Exit.OK

    result = at(runner, mocked_ws, "cert", "plan", "draft_one", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "not classified" in payload(result)["error"]


def test_a_plan_naming_a_gate_this_version_cannot_run_is_refused(
    runner: CliRunner, researched: Path
) -> None:
    unrunnable: dict[str, Any] = {
        "gates": [
            {**gate, "id": "parity_replay", "params": pairs({"ts_ns": 0})}
            if gate["id"] == "embargoed_window"
            else gate
            for gate in mocked.PLAN["gates"]
        ],
        "excluded": [],
    }
    mocked.scripted(researched, certify_plan=[unrunnable, unrunnable])
    # `parity_replay` needs replay sessions, so this version neither offers it to the
    # planner nor accepts it from one; the plan is complained about and asked for again.

    result = at(runner, researched, "cert", "plan", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "in 2 attempts" in payload(result)["error"], "one retry with the complaints, then out"
    assert not (researched / "certificates" / HYP_ID / "plan.yaml").exists()
    assert calls(researched, "certify_plan") == 2, "both attempts were generated and billed"


# -- cert run -----------------------------------------------------------------------


def test_running_the_plan_writes_the_certificate_and_the_bytes_beside_it(
    runner: CliRunner, researched: Path
) -> None:
    result = at(runner, researched, "cert", "run", HYP_ID, "--json")

    document = payload(result)
    assert result.exit_code == Exit.OK, document
    assert document["verdict"] in ("pass", "fail")
    assert Path(document["path"]).is_file()
    assert Path(document["source"]).read_bytes(), "the certified bytes travel beside it"
    assert certificates(researched) == [Path(document["path"])]
    assert document["plan_version"] == 1, "a run with no plan plans first"


def test_the_certificate_reads_as_the_verdict_then_the_gates(
    runner: CliRunner, researched: Path
) -> None:
    result = at(runner, researched, "cert", "run", HYP_ID)

    assert result.exit_code == Exit.OK
    assert "embargoed_window" in result.stdout
    assert "publication_lag" in result.stdout
    assert "2 skipped" in result.stdout and "no deployed book was supplied" in result.stdout
    assert "fewer than two trials" in result.stdout, "one card that traded is no search yet"
    assert "engine" in result.stdout and "snapshot" in result.stdout
    (folds,) = [line for line in result.stdout.splitlines() if "walk_forward_consistency" in line]
    assert "walk_forward_consistency  " in folds, "the gate column holds the longest id"


def test_the_gate_column_holds_every_gate_id_the_toolbox_ships() -> None:
    """`walk_forward_consistency` is in every plan, so a column narrower than it ran its id into
    its evidence on every certificate."""
    from kanso.cli import cert
    from kanso.criteria import catalogue

    gates = [name for name, item in catalogue().items() if item.kind == "gate"]
    assert max(len(name) for name in gates) + 2 == cert.GATE


def test_a_failing_verdict_is_a_result_and_not_an_error(
    runner: CliRunner, researched: Path
) -> None:
    flat = baseline_sha(researched)

    result = at(runner, researched, "cert", "run", HYP_ID, "--sha", flat[:7], "--json")

    document = payload(result)
    assert result.exit_code == Exit.OK, "a strategy that fails its gates is evidence, not a fault"
    assert document["verdict"] == "fail"
    assert document["status"] == "researching", "a fail short of the allowance returns to research"
    failed = [gate["id"] for gate in document["gates"] if not gate["pass"]]
    assert failed == ["embargoed_window", "walk_forward_consistency"], (
        "bytes that never trade earn nothing out of sample, nor in any research fold"
    )


def test_a_fail_points_at_more_research_rather_than_at_a_replan(
    runner: CliRunner, researched: Path
) -> None:
    result = at(runner, researched, "cert", "run", HYP_ID, "--sha", baseline_sha(researched)[:7])

    assert result.exit_code == Exit.OK
    assert "fail" in result.stdout
    assert f"kanso research run {HYP_ID}" in result.stdout
    assert "--replan" not in result.stdout, "a plan rewritten to pass is not a proof"


def test_certifying_the_same_subject_again_is_refused(runner: CliRunner, researched: Path) -> None:
    assert at(runner, researched, "cert", "run", HYP_ID, "--json").exit_code == Exit.OK

    result = at(runner, researched, "cert", "run", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "immutable" in payload(result)["error"]
    assert len(certificates(researched)) == 1


def test_a_sha_that_names_no_card_of_this_hypothesis_is_refused(
    runner: CliRunner, researched: Path
) -> None:
    result = at(runner, researched, "cert", "run", HYP_ID, "--sha", "deadbee", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "no card" in payload(result)["error"]


def test_a_sha_that_is_not_a_sha_is_refused(runner: CliRunner, researched: Path) -> None:
    result = at(runner, researched, "cert", "run", HYP_ID, "--sha", "the-best-one", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "prefix" in payload(result)["error"]


def unpinned(root: Path, gate_id: str, params: dict[str, Any] | None = None) -> None:
    """Rewrite the pinned plan without one gate, or with its parameters replaced: a plan as
    an earlier kanso, or a planner it did not hold to the rule, could have left it."""
    document = plan_document(root)
    document["gates"] = [
        dict(gate, params=params) if params is not None and gate["id"] == gate_id else gate
        for gate in document["gates"]
        if params is not None or gate["id"] != gate_id
    ]
    (root / "certificates" / HYP_ID / "plan.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False), encoding="utf-8"
    )


@pytest.mark.parametrize(
    ("params", "said"),
    [
        (None, "deflated_edge is the search correction for net_edge_bps"),
        ({}, "gates.deflated_edge.min_probability: is not set"),
    ],
)
def test_a_pinned_plan_that_does_not_price_the_search_is_refused_by_plan_and_run(
    runner: CliRunner, researched: Path, params: dict[str, Any] | None, said: str
) -> None:
    """Behind two cards a plan carries its search correction with its threshold set; one
    pinned without either is refused where it is read, with the replan that writes one."""
    assert at(runner, researched, "cert", "plan", HYP_ID, "--json").exit_code == Exit.OK
    unpinned(researched, "deflated_edge", params)

    for command in ("plan", "run"):
        result = at(runner, researched, "cert", command, HYP_ID, "--json")
        document = payload(result)
        assert result.exit_code == Exit.VALIDATION, document
        assert said in document["error"]
        assert document["remedy"] == f"run `kanso cert plan {HYP_ID} --replan` to plan again"
    assert certificates(researched) == []
    replanned = at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json")
    assert replanned.exit_code == Exit.OK and payload(replanned)["plan_version"] == 2


DATED = {
    "commission_bps": 0.5,
    "slippage_bps": 1.0,
    "spread": "dated",
    "dated": [
        {
            "instrument": INSTRUMENT,
            "from": "2020-01-01",
            **{"pre": 9.0, "open": 4.0, "rth": 2.0, "post": 9.0, "n_sessions": 5, "n_open": 25},
        }
    ],
}
"""A dated spread over the demo's one name, in force from long before its windows."""


def test_a_pinned_plan_that_would_re_price_a_dated_run_at_no_spread_is_refused(
    runner: CliRunner, loaded: Path
) -> None:
    """A scenario's parameters are numbers and carry no table, so on a hypothesis charged a
    dated spread a `cost_scenario` without a `fixed_bps` above zero would re-price every fill at
    none: `cert plan` and `cert run` refuse a plan pinned with one, with the replan as the
    remedy, as they refuse one that does not price the search."""
    path = write_hypothesis(loaded, mocked.SEED, costs=DATED)
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)
    mocked.scripted(loaded)
    begin(runner, loaded)
    assert keep(runner, loaded)["best_sha"]
    assert at(runner, loaded, "cert", "plan", HYP_ID, "--json").exit_code == Exit.OK
    document = plan_document(loaded)
    scenario = {"id": "cost_scenario", "stage": "cert", "params": {"fixed_bps": 0.0}}
    document["gates"] = [*document["gates"], {**scenario, "rationale": "a flat width"}]
    (loaded / "certificates" / HYP_ID / "plan.yaml").write_text(
        yaml.safe_dump(document, sort_keys=False), encoding="utf-8"
    )

    for command in ("plan", "run"):
        result = at(runner, loaded, "cert", command, HYP_ID, "--json")
        refused = payload(result)
        assert result.exit_code == Exit.VALIDATION, refused
        assert "gates.cost_scenario.fixed_bps: is 0.0" in refused["error"]
        assert refused["remedy"] == f"run `kanso cert plan {HYP_ID} --replan` to plan again"
    assert certificates(loaded) == []


def test_a_hypothesis_with_no_card_has_nothing_to_certify(
    runner: CliRunner, mocked_ws: Path
) -> None:
    result = at(runner, mocked_ws, "cert", "run", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "no best card" in payload(result)["error"]


# -- cert show ----------------------------------------------------------------------


def test_show_says_so_before_the_first_certification(runner: CliRunner, researched: Path) -> None:
    result = at(runner, researched, "cert", "show", HYP_ID, "--json")

    assert result.exit_code == Exit.OK
    assert payload(result) == {"id": HYP_ID, "certificate": None}


def test_show_is_the_newest_certificate(runner: CliRunner, researched: Path) -> None:
    made = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))

    result = at(runner, researched, "cert", "show", HYP_ID, "--json")

    document = payload(result)
    assert document["strategy_sha"] == made["strategy_sha"]
    assert document["verdict"] == made["verdict"]
    assert document["path"] == made["path"]


def test_show_reads_as_the_verdict_and_its_gates(runner: CliRunner, researched: Path) -> None:
    at(runner, researched, "cert", "run", HYP_ID)

    result = at(runner, researched, "cert", "show", HYP_ID)

    assert result.exit_code == Exit.OK
    assert HYP_ID in result.stdout
    assert "embargoed_window" in result.stdout
    assert "power      resolves" in result.stdout


def test_a_certificate_states_its_window_s_net_per_trade(
    runner: CliRunner, researched: Path
) -> None:
    """`run` and `show` print the net per trade a book ranks by, and `--json` carries it."""
    made = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))

    net = made["net_per_trade"]
    assert net is not None
    assert net["trades"] >= net["sessions_with_trades"] >= 1
    shown = at(runner, researched, "cert", "show", HYP_ID).stdout
    assert f"per trade  net {net['net_per_trade_bp']:.4g} bp" in shown
    assert f"{net['trades']} trade(s) on {net['sessions_with_trades']} session(s)" in shown


@pytest.mark.parametrize(
    ("se", "t", "error"),
    [
        (None, None, "no session error"),
        (0.0, None, "± 0 by session"),
        (1.5, 2.0, "± 1.5 by session (t 2)"),
    ],
)
def test_the_per_trade_line_says_what_error_the_net_was_struck_with(
    se: float | None, t: float | None, error: str
) -> None:
    """A window whose trades closed on one session has no error by session to state."""
    from types import SimpleNamespace
    from typing import cast

    from kanso.cli.cert import _net_line
    from kanso.schemas import Certificate, NetPerTrade

    net = NetPerTrade(
        net_per_trade_bp=3.0,
        net_se_session=se,
        net_t=t,
        sessions_with_trades=1 if se is None else 4,
        trades=6,
    )
    (line,) = _net_line(cast("Certificate", SimpleNamespace(net_per_trade=net)))

    assert line.endswith(f"net 3 bp {error} · 6 trade(s) on {net.sessions_with_trades} session(s)")


def test_a_certificate_prints_its_period_stops_only_where_it_recorded_them(
    runner: CliRunner, researched: Path
) -> None:
    """The demo declares no period target, so its certificate records no stops: `--json`
    carries `period_stops` as `null` and no `stops` line is printed. One that recorded them —
    the same certificate written again, under the next plan version, with a record of three
    weeks, one stopped, as a certification run under a target keeps it — reads back from its
    row, and `cert show`
    prints how many of its target's weeks the run stopped and carries the record under
    `--json`."""
    from datetime import timedelta
    from types import SimpleNamespace
    from typing import cast

    from kanso.certify import certificate as certificates
    from kanso.cli.cert import _stops_line
    from kanso.schemas import Certificate, PeriodStops
    from kanso.workspace import find

    made = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))
    shown = at(runner, researched, "cert", "show", HYP_ID).stdout
    weeks = PeriodStops.model_validate({"openings": [100, 200, 300]})

    assert made["period_stops"] is None
    assert "stops" not in [line.split()[0] for line in shown.splitlines() if line]
    assert _stops_line(cast("Certificate", SimpleNamespace(period_stops=weeks))) == [
        "stops      0 of 3 target periods"
    ]

    stopped = PeriodStops.model_validate(
        {
            "openings": [100, 200, 300],
            "stops": [
                {
                    "opening_ns": 200,
                    "anchor": 100_000.0,
                    "threshold": 500.0,
                    "hit_ns": 250,
                    "segment": "rth",
                    "equity": 100_600.0,
                }
            ],
        }
    )
    ws = find(researched)
    with StateStore(researched / "state.db") as store:
        held = certificates.latest(store, HYP_ID)
        assert held is not None
        source = certificates.source_file(ws, HYP_ID, held.strategy_sha).read_bytes()
        again = {
            "period_stops": stopped,
            "plan_version": held.plan_version + 1,
            "created_at": held.created_at + timedelta(seconds=1),
        }
        certificates.write(ws, store, held.model_copy(update=again), source)

    recorded = payload(at(runner, researched, "cert", "show", HYP_ID, "--json"))
    printed = at(runner, researched, "cert", "show", HYP_ID).stdout

    assert recorded["period_stops"] == stopped.model_dump(mode="json")
    assert "stops      1 of 3 target periods" in printed.splitlines()


def test_the_certificate_states_the_power_the_plan_stated(
    runner: CliRunner, researched: Path
) -> None:
    """The plan states it from the card, the certificate from the research window run again:
    the same bytes over the same window, so the same numbers."""
    planned = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))["power"]
    made = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))

    assert made["power"] == pytest.approx(planned)


def test_a_certificate_whose_plan_sets_no_fraction_states_no_pass_probability(
    runner: CliRunner, mocked_ws: Path
) -> None:
    gates = [
        dict(gate, params=pairs()) if gate["id"] == "embargoed_window" else gate
        for gate in mocked.PLAN["gates"]
    ]
    mocked.scripted(mocked_ws, certify_plan=[{**mocked.PLAN, "gates": gates}])
    begin(runner, mocked_ws)
    keep(runner, mocked_ws)

    result = at(runner, mocked_ws, "cert", "run", HYP_ID)

    assert result.exit_code == Exit.OK
    assert "embargoed_window sets no min_fraction, so no pass probability" in result.stdout


def recertified(root: Path, **changes: Any) -> None:
    """The newest certificate written again under the next plan version with `changes`, as a
    certification after a replan writes one."""
    from datetime import timedelta

    from kanso.certify import certificate as certificates
    from kanso.workspace import find

    ws = find(root)
    with StateStore(root / "state.db") as store:
        held = certificates.latest(store, HYP_ID)
        assert held is not None
        source = certificates.source_file(ws, HYP_ID, held.strategy_sha).read_bytes()
        again = {
            "plan_version": held.plan_version + 1,
            "created_at": held.created_at + timedelta(seconds=1),
            **changes,
        }
        certificates.write(ws, store, held.model_copy(update=again), source)


def test_a_certificate_says_which_look_at_its_window_it_was(
    runner: CliRunner, researched: Path
) -> None:
    """`run` records and prints the look — the first of the demo's lineage of one — and
    `show` prints a later one as it was recorded."""
    from kanso.schemas import Holdout

    printed = at(runner, researched, "cert", "run", HYP_ID).stdout
    made = payload(at(runner, researched, "cert", "show", HYP_ID, "--json"))

    window = (made["holdout"]["window_start"], made["holdout"]["window_end"])
    assert made["holdout"] == {
        "window_start": window[0],
        "window_end": window[1],
        "look": 1,
        "lineage": [HYP_ID],
    }
    assert window[0] <= window[1]
    assert f"hold-out   look 1 of {window[0]}..{window[1]} by {HYP_ID}" in printed.splitlines()

    recertified(researched, holdout=Holdout.model_validate({**made["holdout"], "look": 2}))

    again = at(runner, researched, "cert", "show", HYP_ID)
    recorded = payload(at(runner, researched, "cert", "show", HYP_ID, "--json"))

    assert recorded["holdout"]["look"] == 2
    expected = f"hold-out   look 2 of {window[0]}..{window[1]} by {HYP_ID}"
    assert expected in again.stdout.splitlines()


def test_a_certificate_that_recorded_no_look_prints_no_hold_out_line(
    runner: CliRunner, researched: Path
) -> None:
    """One written before kanso counted looks, or on a snapshot that read no window."""
    at(runner, researched, "cert", "run", HYP_ID)
    recertified(researched, holdout=None)

    assert payload(at(runner, researched, "cert", "show", HYP_ID, "--json"))["holdout"] is None
    shown = at(runner, researched, "cert", "show", HYP_ID).stdout
    assert "hold-out" not in shown


def test_a_replan_is_told_the_looks_its_lineage_has_taken(
    runner: CliRunner, researched: Path
) -> None:
    first = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))
    at(runner, researched, "cert", "run", HYP_ID)

    second = payload(at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json"))

    assert (first["inputs"]["looks"], second["inputs"]["looks"]) == (0, 1)


def test_a_plan_carries_the_forward_looks_its_lineage_has_taken(
    runner: CliRunner, researched: Path
) -> None:
    """`cert plan --json` prints the count the planner was shown; a replan after a replay of
    the forward window is shown one more."""
    from datetime import date

    from kanso.certify.looks import ForwardRead, record_read

    first = payload(at(runner, researched, "cert", "plan", HYP_ID, "--json"))
    with StateStore(researched / "state.db") as store:
        record_read(
            store,
            ForwardRead(
                hyp_id=HYP_ID,
                via="replay",
                of="session-1",
                target=f"{HYP_ID}@abcdef0",
                where="node",
                session="session-1",
                forward_start=date(2024, 6, 3),
                first=date(2024, 6, 3),
                last=date(2024, 6, 28),
            ),
        )

    second = payload(at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json"))

    assert (first["inputs"]["forward_looks"], second["inputs"]["forward_looks"]) == (0, 1)


def test_status_and_the_planner_count_where_a_carried_best_is_certified(
    runner: CliRunner, researched: Path
) -> None:
    """A re-pin that moves only the certification window keeps the best, which is certified
    on the window of the run that carded it until a run under the new file cards it again: the
    count `status` shows and the planner is told is the one there, so the next certificate is
    the look after it; the run that begins under the new file re-cards the best as its
    baseline, and the count moves to the new window, where nothing has looked yet."""
    from .conftest import HYPOTHESIS

    first = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))["holdout"]
    assert at(runner, researched, "research", "end", HYP_ID, "--json").exit_code == Exit.OK
    windows = {
        **HYPOTHESIS["windows"],
        "certification": {"start": "2024-06-03", "end": "2024-06-21"},
        "forward": {"start": "2024-06-24"},
    }
    path = write_hypothesis(researched, mocked.SEED, windows=windows)
    assert at(runner, researched, "hyp", "add", path, "--json").exit_code == Exit.OK
    classify(researched)

    (shown,) = payload(at(runner, researched, "status", "--json"))["hypotheses"]
    planned = payload(at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json"))
    second = payload(at(runner, researched, "cert", "run", HYP_ID, "--json"))["holdout"]
    (after,) = payload(at(runner, researched, "status", "--json"))["hypotheses"]

    assert second["window_start"] < "2024-06-03" and first["look"] == 1
    assert {**second, "look": 1} == first, "the carried best is read on its run's window"
    assert second["look"] == planned["inputs"]["looks"] + 1 == shown["holdout_looks"] + 1 == 2
    assert after["holdout_looks"] == 2

    begin(runner, researched)
    (moved,) = payload(at(runner, researched, "status", "--json"))["hypotheses"]
    replanned = payload(at(runner, researched, "cert", "plan", HYP_ID, "--replan", "--json"))

    assert moved["best_sha"] == shown["best_sha"]
    assert moved["holdout_looks"] == replanned["inputs"]["looks"] == 0


def test_show_of_something_that_is_not_a_hypothesis_is_refused(
    runner: CliRunner, mocked_ws: Path
) -> None:
    result = at(runner, mocked_ws, "cert", "show", "not_a_hypothesis", "--json")

    assert result.exit_code == Exit.PRECONDITION


# -- the global option ---------------------------------------------------------------


def test_the_json_option_is_the_same_before_or_after_the_command(
    runner: CliRunner, researched: Path
) -> None:
    at(runner, researched, "cert", "plan", HYP_ID)

    result = at(runner, researched, "--json", "cert", "show", HYP_ID)

    assert payload(result) == {"id": HYP_ID, "certificate": None}


# -- the stall path -------------------------------------------------------------------


def test_a_stall_certifies_the_best_it_leaves_behind(runner: CliRunner, mocked_ws: Path) -> None:
    """The loop closes here: research runs until it stalls, and the stall certifies."""
    mocked.tuned(mocked_ws, stall_k=2)
    assert at(runner, mocked_ws, "research", "begin", HYP_ID).exit_code == Exit.OK

    result = at(runner, mocked_ws, "research", "run", HYP_ID, "--json")

    outcome = payload(result)
    assert result.exit_code == Exit.OK, outcome
    assert outcome["reason"] == "stalled", "a keep, a discard and a crash is two misses"
    assert outcome["best_sha"], "the keep is the subject the stall certifies"
    shown = payload(at(runner, mocked_ws, "cert", "show", HYP_ID, "--json"))
    assert shown["strategy_sha"] == outcome["best_sha"]
    assert shown["verdict"] in ("pass", "fail")
    assert Path(shown["path"]).is_file()
    assert certificates(mocked_ws) == [Path(shown["path"])]


def test_a_stalled_hypothesis_comes_back_at_the_lower_priority(
    runner: CliRunner, mocked_ws: Path
) -> None:
    mocked.tuned(mocked_ws, stall_k=2)
    at(runner, mocked_ws, "research", "begin", HYP_ID)

    at(runner, mocked_ws, "research", "run", HYP_ID)

    queue = payload(at(runner, mocked_ws, "research", "status", "--json"))["queue"]
    assert [(item["id"], item["priority"]) for item in queue] == [(HYP_ID, -1)]


def test_a_stall_that_certified_nothing_still_comes_back(
    runner: CliRunner, mocked_ws: Path
) -> None:
    """No keep, no subject: the run ends, nothing is certified, the queue keeps it."""
    mocked.tuned(mocked_ws, stall_k=1)
    mocked.scripted(mocked_ws, propose=[mocked.proposal("boom")])
    at(runner, mocked_ws, "research", "begin", HYP_ID)

    at(runner, mocked_ws, "research", "run", HYP_ID)

    assert payload(at(runner, mocked_ws, "cert", "show", HYP_ID, "--json"))["certificate"] is None
    queue = payload(at(runner, mocked_ws, "research", "status", "--json"))["queue"]
    assert [(item["id"], item["priority"]) for item in queue] == [(HYP_ID, -1)]
