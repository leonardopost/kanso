"""`kanso research`: the loop an agent drives, through the commands it actually types.

Every property M1 is accepted on is asserted here from the outside: the same bytes over the
same snapshot give the same metric, a card that reaches outside its lane never runs, the
keep rule moves `best` and a discard restores the lane, and the history survives both.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from nautilus_trader.model.instruments import Equity
from typer.testing import CliRunner

from kanso.cli import research as research_cli
from kanso.criteria import criteria_version
from kanso.criteria.gates import periods_margin
from kanso.criteria.run import CardRun, Fill, midnight_ns
from kanso.data.catalog import day_start_ns, open_catalog, resolved_instruments_checksum
from kanso.errors import Exit
from kanso.research import records
from kanso.schemas import Card, ObjectiveParams, ObjectiveRef, PeriodStops, resolve_venue_model
from kanso.state import StateStore
from kanso.workspace import find
from tests.own_bar_size import card_remedy

from .conftest import (
    BETTER,
    CERTIFICATION,
    FIRST,
    FLAT,
    HYP_ID,
    HYPOTHESIS,
    INSTRUMENT,
    RAISING,
    READING,
    RESEARCH,
    REVERTING,
    WEAK,
    at,
    classify,
    edit,
    lane,
    payload,
    schedule_split,
    write_hypothesis,
    write_spec,
    write_split,
)

HYPOTHESIS_COSTS = {"commission_bps": 0.5, "slippage_bps": 1.0}

TICK_FLAT = '''from kanso.nautilus.strategy import KansoConfig, KansoStrategy


class Config(KansoConfig):
    pass


class Strategy(KansoStrategy):
    """Trades nothing on a tape of quotes and prints."""

    config_cls = Config

    def on_quote_tick(self, tick) -> None:
        pass
'''


def begin(runner: CliRunner, root: Path, *args: object) -> dict[str, object]:
    result = at(runner, root, "research", "begin", HYP_ID, *args, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


def card(runner: CliRunner, root: Path, desc: str) -> dict[str, object]:
    result = at(runner, root, "research", "card", HYP_ID, "--desc", desc, "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


# -- begin --------------------------------------------------------------------------


def test_begin_prints_the_lane_directory_because_an_agent_works_there(
    runner: CliRunner, registered: Path
) -> None:
    document = begin(runner, registered)

    assert Path(document["lane_dir"]) == lane(registered)
    assert sorted(path.name for path in lane(registered).iterdir()) == [
        "hypothesis.yaml",
        "program.md",
        "strategy.py",
    ]
    assert document["lane"] == "op"
    assert document["snapshot_id"]
    assert document["baseline"]["desc"] == "baseline"


def test_begin_names_each_name_whose_prints_carry_no_terms_under_a_print_rule(
    runner: CliRunner, loaded: Path
) -> None:
    """A tick hypothesis on quotes and prints resolves to `print_through`, and the snapshot it
    pins holds no `print_terms`: the run says which names fill on every print, on its human
    line, under `--json` and on its `run_begun` event. A run on bars says nothing of it."""
    spec = write_spec(loaded, "tape.yaml", types=["quote", "trade"])
    assert (
        at(runner, loaded, "data", "load", "--loader", "synthetic", "--spec", spec).exit_code == 0
    )
    assert at(runner, loaded, "data", "snapshot").exit_code == 0
    costs = {**HYPOTHESIS_COSTS, "spread": "quotes", "latency_ms": 5}
    path = write_hypothesis(
        loaded, TICK_FLAT, resolution="tick", data_requirements=["quote", "trade"], costs=costs
    )
    assert at(runner, loaded, "hyp", "add", path).exit_code == 0
    classify(loaded)

    shown = at(runner, loaded, "research", "begin", HYP_ID)
    at(runner, loaded, "research", "end", HYP_ID)
    document = begin(runner, loaded)
    with StateStore(find(loaded).path("state.db")) as store:
        begun = store.events(kind="run_begun", subject=HYP_ID)[-1].detail

    assert shown.exit_code == Exit.OK, shown.stdout
    assert f"no print terms held for {INSTRUMENT}" in shown.stdout
    assert document["prints_without_terms"] == [INSTRUMENT]
    assert begun["prints_without_terms"] == [INSTRUMENT]


def load_terms(root: Path, span: tuple[date, date]) -> None:
    """A `print_terms` dataset of the instrument serving every day of `span`, one point a day."""
    from nautilus_trader.model.identifiers import InstrumentId

    from kanso.data import catalog
    from kanso.data.loader import DatasetRef
    from kanso.data.types import PrintTerms

    name = InstrumentId.from_str(INSTRUMENT)
    days = [date.fromordinal(n) for n in range(span[0].toordinal(), span[1].toordinal() + 1)]
    points = [
        PrintTerms(
            instrument_id=name,
            trade_id=f"T{day:%Y%m%d}",
            exchange="11",
            conditions="",
            lit=True,
            ts_event=day_start_ns(day) + 16 * 3_600 * 1_000_000_000,
            ts_init=day_start_ns(day) + 16 * 3_600 * 1_000_000_000,
        )
        for day in days
    ]
    ref = DatasetRef(
        dataset_id="",
        instrument=INSTRUMENT,
        type="print_terms",
        resolution=None,
        span=span,
        adjusted=False,
        publication="realtime",
    )
    catalog.write(find(root), points, ref=ref, source="synthetic")


@pytest.mark.parametrize(
    ("spans", "short"),
    [
        ((RESEARCH,), "certification"),
        ((CERTIFICATION,), "research"),
        ((RESEARCH, CERTIFICATION), None),
    ],
)
def test_begin_refuses_a_name_whose_terms_the_snapshot_pins_over_one_window_alone(
    runner: CliRunner, loaded: Path, spans: tuple[tuple[date, date], ...], short: str | None
) -> None:
    """A card reads the research window and a certificate the certification window, each with
    the terms its snapshot pins over its own days: terms over one window alone would card the
    run under one fill rule and certify it under another, so the begin is refused before
    anything is pinned, naming the window short of them. Over both, the name reads its terms
    everywhere and is not named."""
    spec = write_spec(loaded, "tape.yaml", types=["quote", "trade"])
    assert (
        at(runner, loaded, "data", "load", "--loader", "synthetic", "--spec", spec).exit_code == 0
    )
    for span in spans:
        load_terms(loaded, span)
    assert at(runner, loaded, "data", "snapshot").exit_code == 0
    costs = {**HYPOTHESIS_COSTS, "spread": "quotes", "latency_ms": 5}
    path = write_hypothesis(
        loaded, TICK_FLAT, resolution="tick", data_requirements=["quote", "trade"], costs=costs
    )
    assert at(runner, loaded, "hyp", "add", path).exit_code == 0
    classify(loaded)

    result = at(runner, loaded, "research", "begin", HYP_ID, "--json")

    if short is None:
        assert result.exit_code == Exit.OK, result.stdout
        assert payload(result)["prints_without_terms"] == []
        return
    assert result.exit_code == Exit.PRECONDITION, result.stdout
    refused = payload(result)
    assert f"{INSTRUMENT} (none over the {short} window or its warmup)" in refused["error"]
    assert "kanso data snapshot" in refused["remedy"]
    assert not lane(loaded).exists()
    with StateStore(find(loaded).path("state.db")) as store:
        assert not store.events(kind="run_begun", subject=HYP_ID)


def test_a_run_on_bars_says_nothing_of_print_terms(runner: CliRunner, registered: Path) -> None:
    assert "prints_without_terms" not in begin(runner, registered)


def test_begin_reads_as_the_path_and_the_next_command(runner: CliRunner, registered: Path) -> None:
    result = at(runner, registered, "research", "begin", HYP_ID)

    assert result.exit_code == Exit.OK
    assert str(lane(registered)) in result.stdout
    assert "kanso research card demo_mr" in result.stdout


def test_a_second_run_of_the_same_hypothesis_is_refused(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)

    result = at(runner, registered, "research", "begin", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "already has an active run" in payload(result)["error"]


def test_a_draft_hypothesis_cannot_begin_a_run(runner: CliRunner, loaded: Path) -> None:
    # Genuinely unclassified: no construct, so nothing says what to research it as.
    path = write_hypothesis(loaded, construct=None, objective=None, constraints=None)
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK

    result = at(runner, loaded, "research", "begin", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "kanso classify" in payload(result)["remedy"]


def test_a_run_needs_a_snapshot_covering_its_windows(runner: CliRunner, loaded: Path) -> None:
    from .conftest import classify

    path = write_hypothesis(
        loaded,
        windows={
            "research": {"start": "2023-01-02", "end": "2023-03-29"},
            "certification": {"start": "2023-04-03", "end": "2023-05-31"},
            "forward": {"start": "2023-06-01"},
        },
    )
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)

    result = at(runner, loaded, "research", "begin", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "kanso data snapshot" in payload(result)["remedy"]


def test_a_tick_run_whose_bars_are_held_at_no_snapshot_s_size_names_the_size(
    runner: CliRunner, loaded: Path
) -> None:
    """DEMO's prints are held and its bars at an hour; a tick file reading the bars two minutes
    at a time is refused naming that size, which is the one thing missing, and not only the
    tick grain the prints are held at."""
    from kanso.data.snapshot import covering
    from kanso.schemas import Hypothesis, load_yaml

    prints = write_spec(loaded, name="prints.yaml", types=["trade"])
    loaded_prints = at(runner, loaded, "data", "load", "--loader", "synthetic", "--spec", prints)
    assert loaded_prints.exit_code == Exit.OK, loaded_prints.stdout
    assert at(runner, loaded, "data", "snapshot").exit_code == Exit.OK
    costs = {**HYPOTHESIS["costs"], "latency_ms": 20}
    tick = {"resolution": "tick", "data_requirements": ["trade", "bar"], "costs": costs}
    path = write_hypothesis(loaded, **tick, bar_resolution="2m")
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)

    result = at(runner, loaded, "research", "begin", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert payload(result)["error"] == (
        "no snapshot covers DEMO.SIM over the research and certification windows at tick, bars "
        "at 2m"
    )
    hyp = load_yaml(Hypothesis, path)
    held = covering(find(loaded), hyp.universe, hyp.data_requirements, "1h", hyp.windows)
    assert held is not None, "the prints and the hourly bars are held"


def test_a_run_begins_across_the_weekends_at_its_chunk_edges(
    runner: CliRunner, chunked: Path
) -> None:
    """A chunk edge on a weekend splits what the chunks served, and no session.

    The store defines the instrument as an equity, so it is read on the US equity calendar:
    the snapshot taken straight after the backfill covers, with nothing asked twice.
    """
    taken = payload(at(runner, chunked, "data", "snapshot", "--json"))
    path = write_hypothesis(chunked)
    assert at(runner, chunked, "hyp", "add", path).exit_code == Exit.OK
    classify(chunked)

    assert begin(runner, chunked)["snapshot_id"] == taken["snapshot_id"]


def test_a_tag_names_the_run(runner: CliRunner, registered: Path) -> None:
    document = begin(runner, registered, "--tag", "20240102-9")

    assert document["tag"] == "20240102-9"


# -- cards --------------------------------------------------------------------------


def test_a_card_that_trades_and_passes_its_constraints_keeps(
    runner: CliRunner, registered: Path
) -> None:
    begun = begin(runner, registered)
    edit(registered, REVERTING)

    document = card(runner, registered, "fade the rolling mean")

    assert document["status"] == "keep"
    assert document["n_trades"] > 0
    assert document["metric"] > 0
    assert document["best_sha"] == document["strategy_sha"]
    assert [gate["id"] for gate in document["gate_results"]] == ["strategy_integrity", "min_trades"]
    # The baseline traded nothing, so this card, the first that traded, struck the budget.
    assert (begun["baseline"]["n_trades"], begun["budget_sha"]) == (0, None)
    assert document["budget_sha"] == document["strategy_sha"]
    assert document["card_budget_s"] == max(60.0, 3.0 * document["wall_s"])


def test_a_keep_rewrites_the_workspace_strategy(runner: CliRunner, registered: Path) -> None:
    """The workspace copy is the best so far, and kanso owns it once a best exists."""
    begin(runner, registered)
    edit(registered, REVERTING)

    card(runner, registered, "fade the rolling mean")

    workspace_copy = (registered / "hypotheses" / HYP_ID / "strategy.py").read_text()
    assert workspace_copy == REVERTING


def test_the_same_bytes_over_the_same_snapshot_are_a_known_result_and_a_redundant_card(
    runner: CliRunner, registered: Path
) -> None:
    """Determinism is the property every other card comparison rests on, and it is why
    the second run of the same book is refused: its number is already on a card. The
    refusal is of the turn, not of the record — the result was measured, so it is a card
    of its own status, a trial, and a row in `results.tsv` like any other."""
    begin(runner, registered)
    edit(registered, REVERTING)
    first = card(runner, registered, "fade the rolling mean")

    result = at(runner, registered, "research", "card", HYP_ID, "--desc", "again", "--json")

    assert result.exit_code == Exit.PRECONDITION, result.stdout
    refused = payload(result)
    assert "already known" in refused["error"]
    assert f"--sha {first['strategy_sha'][:7]}" in refused["remedy"]
    with StateStore(registered / "state.db") as store:
        (event,) = store.events(kind="redundant", subject=HYP_ID)
        assert event.detail["metric"] == first["metric"]
        assert event.detail["like"] == first["strategy_sha"][:7]
    rows = [
        row.split("\t")
        for row in (registered / "hypotheses" / HYP_ID / "results.tsv").read_text().splitlines()[1:]
    ]
    assert [(row[7], row[8]) for row in rows] == [
        ("discard", "baseline"),
        ("keep", "fade the rolling mean"),
        ("redundant", "again"),
    ]
    assert rows[-1][1] == rows[-2][1], "the same book measured the same number"
    assert rows[-1][3] == "3", "and it is the third trial"
    assert (lane(registered) / "strategy.py").read_text() == REVERTING


def test_a_card_that_earns_less_than_the_best_discards_and_the_lane_is_restored(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")
    edit(registered, WEAK)

    document = card(runner, registered, "a shorter memory")

    assert document["status"] == "discard"
    assert document["metric"] < kept["metric"]
    assert (lane(registered) / "strategy.py").read_text() == REVERTING


def test_a_better_card_moves_the_best(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    first = card(runner, registered, "fade the rolling mean")
    edit(registered, BETTER)

    document = card(runner, registered, "a longer memory")

    assert document["status"] == "keep"
    assert document["metric"] > first["metric"]
    assert document["best_sha"] == document["strategy_sha"]
    assert (registered / "hypotheses" / HYP_ID / "strategy.py").read_text() == BETTER


def test_code_that_reaches_outside_the_lane_never_runs(runner: CliRunner, registered: Path) -> None:
    """The static half of the integrity gate is read before anything is executed."""
    begin(runner, registered)
    edit(registered, READING)

    document = card(runner, registered, "reach for the catalog")

    assert document["status"] == "discard"
    assert document["metric"] == 0
    assert document["wall_s"] == 0
    assert document["n_trades"] == 0
    [gate] = document["gate_results"]
    assert gate["id"] == "strategy_integrity"
    assert gate["pass"] is False
    assert "persistence" in str(gate["evidence"])
    assert (lane(registered) / "strategy.py").read_text() == FLAT


def test_a_strategy_that_raises_is_a_crash_with_the_tail_recorded(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, RAISING)

    document = card(runner, registered, "raise on the first bar")

    assert document["status"] == "crash"
    assert document["metric"] == 0
    assert "the card asked for the impossible" in document["crash_tail"]


def test_a_card_needs_an_active_run(runner: CliRunner, registered: Path) -> None:
    result = at(runner, registered, "research", "card", HYP_ID, "--desc", "nothing", "--json")

    assert result.exit_code == Exit.PRECONDITION


def test_every_card_is_a_trial_of_the_hypothesis(runner: CliRunner, registered: Path) -> None:
    """`n_trials` counts every card of every run, baselines and crashes included."""
    begin(runner, registered)
    edit(registered, REVERTING)
    first = card(runner, registered, "fade the rolling mean")
    edit(registered, RAISING)
    second = card(runner, registered, "raise on the first bar")

    assert first["n_trials"] == 2
    assert second["n_trials"] == 3


def test_results_tsv_is_rendered_from_state_and_survives_a_restore(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "fade the rolling mean")
    edit(registered, WEAK)
    card(runner, registered, "a shorter memory")

    rows = (registered / "hypotheses" / HYP_ID / "results.tsv").read_text().splitlines()

    assert rows[0].split("\t") == [
        "sha7",
        "metric",
        "metric_se",
        "n_trials",
        "n_trades",
        "wall_s",
        "peak_mem_gb",
        "status",
        "desc",
        "trades_per_session",
        "hit_rate",
        "median_hold_s",
        "maker_share",
        "fill_ratio",
        "gross_bps_per_trade",
        "cost_bps_per_trade",
        "net_bps_per_trade",
        "net_bps_per_trade_se",
        "gross_bps_per_session",
        "cost_bps_per_session",
        "net_bps_per_session",
        "first_fill_s",
        "last_fill_s",
        "active_s",
        "skill_h",
        "calibration_p_h",
    ]
    assert {tuple(row.split("\t")[-2:]) for row in rows[1:]} == {("", "")}, "no forecast here"
    assert [row.split("\t")[8] for row in rows[1:]] == [
        "baseline",
        "fade the rolling mean",
        "a shorter memory",
    ]
    assert [row.split("\t")[7] for row in rows[1:]] == ["discard", "keep", "discard"]


def test_a_constraint_that_judged_nothing_says_why(runner: CliRunner, loaded: Path) -> None:
    """A gate with no parameter to judge by is skipped, and a skipped gate passes."""
    from .conftest import classify

    path = write_hypothesis(
        loaded, constraints=[{"id": "strategy_integrity"}, {"id": "min_trades"}]
    )
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)
    begin(runner, loaded)
    edit(loaded, REVERTING)  # the baseline's own bytes would be a known result, not a card

    result = at(runner, loaded, "research", "card", HYP_ID, "--desc", "the trough rule")

    assert result.exit_code == Exit.OK
    assert "min_trades: pass — skipped:" in result.stdout


def test_a_card_reads_as_a_few_lines_for_a_human(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)

    result = at(runner, registered, "research", "card", HYP_ID, "--desc", "fade")

    assert result.exit_code == Exit.OK
    assert "keep" in result.stdout
    assert "strategy_integrity: pass" in result.stdout
    assert "min_trades: pass" in result.stdout
    assert " a session over " in result.stdout, "how often it traded, beside the metric"
    assert " bp a trade net (gross " in result.stdout, "and what a trade earned"
    struck = payload(at(runner, registered, "research", "show", HYP_ID, "--json"))["card"]
    assert f"s · struck by {struck['strategy_sha'][:7]}\n" in result.stdout, "the budget it struck"
    assert " period(s) filled in · first fill +" in result.stdout, "and when it traded"


def test_a_card_reports_what_its_trades_did_and_the_log_carries_the_same_numbers(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)

    kept = card(runner, registered, "fade the rolling mean")

    digest = kept["digest"]
    assert isinstance(digest, dict)
    assert digest["trades_per_session"] * digest["sessions"] == pytest.approx(kept["n_trades"])
    assert digest["gross_bps_per_trade"] - digest["cost_bps_per_trade"] == pytest.approx(
        digest["net_bps_per_trade"]
    )
    assert digest["fill_ratio"] is None, "the strategy sends market orders only"
    rows = (registered / "hypotheses" / HYP_ID / "results.tsv").read_text().splitlines()
    cells = dict(zip(rows[0].split("\t"), rows[-1].split("\t"), strict=True))
    assert cells["net_bps_per_trade"] == f"{digest['net_bps_per_trade']:.4f}"
    assert cells["fill_ratio"] == ""
    assert digest["period"] == "1d", "the workspace's return period"
    assert 0 < digest["filled_periods"] <= digest["sessions"], "a daily period is a session"
    assert digest["first_fill_s"] <= digest["last_fill_s"] < 86_400.0
    for name in ("first_fill_s", "last_fill_s", "active_s"):
        assert cells[name] == f"{digest[name]:.4f}"


def test_when_a_card_traded_reads_as_offsets_into_its_period() -> None:
    """An offset reads as hours, minutes and seconds, cut to the hundredth, so one a hair short
    of a minute or of a day reads short of it; a span under two minutes once rounded to the
    hundredth reads as seconds to the hundredth, and a longer one as a hold reads; a run that
    filled nothing reads as no time, and a card recorded before the digest kept its timing has
    no line for it."""
    from kanso.cli.research import _offset, _span, _timing_lines
    from kanso.schemas import CardDigest

    timed = CardDigest(
        sessions=0,
        fills=5138,
        period="1d",
        filled_periods=88,
        first_fill_s=0.0532,
        last_fill_s=2.0449,
        active_s=0.5394,
    )
    assert _timing_lines(timed) == [
        "timing     88 period(s) filled in · first fill +0:00:00.05 · last +0:00:02.04 · "
        "active 0.54s"
    ]
    week = CardDigest(
        sessions=0,
        fills=2,
        period="1w",
        filled_periods=1,
        first_fill_s=0.004,
        last_fill_s=4e5,
        active_s=4e5,
    )
    assert "first fill +0:00:00.00 · last +111:06:40.00 · active 111.1h" in _timing_lines(week)[0]
    assert (_offset(59.999), _offset(86_399.996)) == ("+0:00:59.99", "+23:59:59.99")
    assert (_span(119.994), _span(119.996), _span(120.0)) == ("119.99s", "2m", "2m")
    idle = CardDigest(sessions=0, fills=0, period="1d", filled_periods=0)
    assert _timing_lines(idle) == [
        "timing     0 period(s) filled in · first fill n/a · last n/a · active n/a"
    ]
    assert _timing_lines(CardDigest(sessions=0, fills=4)) == []
    assert _timing_lines(None) == []


def test_a_digest_reads_as_two_lines_and_a_number_it_lacks_reads_as_none() -> None:
    """A hold is read in the unit it is easiest to read in, and an absent number is said to
    be absent rather than printed as a zero."""
    from kanso.cli.research import _digest_lines
    from kanso.schemas import CardDigest

    def hold(seconds: float | None) -> str:
        traded = {
            "hit_rate": 0.5,
            "median_hold_s": seconds,
            "gross_bps_per_trade": 3.0,
            "cost_bps_per_trade": 1.0,
            "net_bps_per_trade": 2.0,
            "net_bps_per_trade_se": 0.5,
        }
        if seconds is None:
            traded = dict.fromkeys(traded)
        made = CardDigest(sessions=0, fills=0, **traded)
        lines = _digest_lines(made)
        assert len(lines) == 2 and "filled n/a" in lines[0] and "maker n/a" in lines[0]
        return lines[0].split(" · ")[2]

    assert [hold(s) for s in (None, 45.0, 960.0, 9000.0)] == [
        "hold n/a",
        "hold 45s",
        "hold 16m",
        "hold 2.5h",
    ]
    assert _digest_lines(None) == []


CHASE = REVERTING.replace(
    "deviation < -0.3 and not self.long", "deviation > 0.3 and not self.long"
).replace("deviation > 0.1 and self.long", "deviation < -0.1 and self.long")
"""The fading strategy turned round: it buys a close above its rolling mean and sells one
below, which on a reverting path loses on every round trip it makes."""


def test_a_card_whose_trades_lose_on_average_is_refused_by_edge_per_trade(
    runner: CliRunner, loaded: Path
) -> None:
    """Required by the operator, the gate refuses the card however its book scored, and
    its evidence is the number the card's digest records."""
    from .conftest import classify

    edge = {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 1.0}}
    path = write_hypothesis(loaded, required_constraints=[edge])
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)
    begin(runner, loaded)
    edit(loaded, REVERTING)
    assert card(runner, loaded, "fade the deviation")["n_trades"] > 0
    edit(loaded, CHASE)

    refused = card(runner, loaded, "chase the deviation")

    (judged,) = [gate for gate in refused["gate_results"] if gate["id"] == "edge_per_trade"]
    assert refused["status"] == "discard" and judged["pass"] is False
    assert judged["evidence"]["net_bps_per_trade"] < 0
    assert judged["evidence"]["net_bps_per_trade"] == refused["digest"]["net_bps_per_trade"]
    assert judged["evidence"]["se"] == refused["digest"]["net_bps_per_trade_se"]
    assert refused["n_trades"] > 0
    # One draw of a search of two: the fading card and this one. The flat baseline traded
    # nothing, so it is no draw.
    assert judged["evidence"]["trials"] == 2
    evidence = judged["evidence"]
    assert evidence["normal_margin"] == 1.0, "k_se stands above two trials' 0.52"
    assert evidence["margin"] == periods_margin(1.0, evidence["periods_with_trades"])


# -- end and show -------------------------------------------------------------------


def test_end_removes_the_lane_directory_and_nothing_else(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")

    result = at(runner, registered, "research", "end", HYP_ID, "--json")

    assert result.exit_code == Exit.OK
    document = payload(result)
    assert document["cards"] == 2
    assert document["keeps"] == 1
    assert document["best_sha"] == kept["strategy_sha"]
    assert not lane(registered).exists()
    assert (registered / "hypotheses" / HYP_ID / "results.tsv").is_file()
    assert (registered / "hypotheses" / HYP_ID / "strategy.py").read_text() == REVERTING


def test_end_without_a_run_is_a_precondition_failure(runner: CliRunner, registered: Path) -> None:
    result = at(runner, registered, "research", "end", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION


def test_a_second_run_starts_from_the_best_of_the_first(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "fade the rolling mean")
    assert at(runner, registered, "research", "end", HYP_ID).exit_code == Exit.OK

    begin(runner, registered)

    assert (lane(registered) / "strategy.py").read_text() == REVERTING


def test_from_workspace_starts_from_the_workspace_file(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "fade the rolling mean")
    assert at(runner, registered, "research", "end", HYP_ID).exit_code == Exit.OK
    (registered / "hypotheses" / HYP_ID / "strategy.py").write_text(FLAT, encoding="utf-8")

    begin(runner, registered, "--from-workspace")

    assert (lane(registered) / "strategy.py").read_text() == FLAT
    assert payload(at(runner, registered, "hyp", "show", HYP_ID, "--json"))["best_sha"] is None


SIZED_IN_AN_IF = FLAT.replace(
    "class Config(KansoConfig):\n    pass\n",
    "if True:\n\n"
    "    class Config(KansoConfig):\n"
    '        bar_resolution: str | None = "5m"\n'
    "        every: int = 6\n",
)
"""FLAT with a `Config` under an `if`, which `strategy_integrity` does not read, giving
`bar_resolution` a default of its own: a best card an earlier kanso kept."""


def test_a_best_giving_bar_resolution_a_default_is_begun_again_from_the_file_its_remedy_names(
    runner: CliRunner, registered: Path
) -> None:
    """Without `--from-workspace` this run starts from its best card's bytes, so once that best's
    `Config` gives the field a default of its own, beginning again is refused in the baseline's
    child however the workspace file has been fixed. The remedy names the flag that begins from
    that file, and the command it names, run as worded, begins the run."""
    begin(runner, registered)
    assert at(runner, registered, "research", "end", HYP_ID).exit_code == Exit.OK
    with StateStore(registered / "state.db") as store:
        run = records.runs_of(store, HYP_ID)[-1]
        records.set_best(store, run, store.put_blob(SIZED_IN_AN_IF.encode()), 1.0)
    fixed = SIZED_IN_AN_IF.replace('        bar_resolution: str | None = "5m"\n', "")
    (registered / "hypotheses" / HYP_ID / "strategy.py").write_text(fixed, encoding="utf-8")

    refused = at(runner, registered, "research", "begin", HYP_ID, "--json")
    remedy = str(payload(refused)["remedy"])
    named = remedy.split("`")[1].split()
    followed = at(runner, registered, *named[1:], "--json")

    assert refused.exit_code == Exit.PRECONDITION
    assert "Config gives bar_resolution a default of '5m'" in str(payload(refused)["error"])
    assert remedy == card_remedy(HYP_ID)
    assert named == ["kanso", "research", "begin", HYP_ID, "--from-workspace"]
    assert followed.exit_code == Exit.OK, followed.stdout
    assert (lane(registered) / "strategy.py").read_text() == fixed


def test_show_prints_the_best_card_s_strategy(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")

    result = at(runner, registered, "research", "show", HYP_ID, "--json")

    assert result.exit_code == Exit.OK
    document = payload(result)
    assert document["sha"] == kept["strategy_sha"]
    assert document["source"] == REVERTING
    assert document["card"]["digest"] == kept["digest"], "the card that ran those bytes"
    assert at(runner, registered, "research", "show", HYP_ID).stdout.strip() == REVERTING.strip()


def test_show_takes_any_unique_prefix_of_a_card_of_this_hypothesis(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")

    document = payload(
        at(
            runner,
            registered,
            "research",
            "show",
            HYP_ID,
            "--sha",
            kept["strategy_sha"][:7],
            "--json",
        )
    )

    assert document["sha"] == kept["strategy_sha"]


def test_show_refuses_a_prefix_that_names_no_card_of_this_hypothesis(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)

    result = at(runner, registered, "research", "show", HYP_ID, "--sha", "deadbee", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "names no card" in payload(result)["error"]


def test_show_refuses_an_ambiguous_prefix(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "fade the rolling mean")

    result = at(runner, registered, "research", "show", HYP_ID, "--sha", "", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "ambiguous" in payload(result)["error"]


def test_show_without_a_keep_has_no_best_to_print(runner: CliRunner, registered: Path) -> None:
    begin(runner, registered)

    result = at(runner, registered, "research", "show", HYP_ID, "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "no keep yet" in payload(result)["error"]


def test_show_diffs_two_cards_of_the_hypothesis(runner: CliRunner, registered: Path) -> None:
    document = begin(runner, registered)
    baseline = str(document["baseline"]["strategy_sha"])
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")

    result = at(
        runner,
        registered,
        "research",
        "show",
        HYP_ID,
        "--sha",
        baseline[:7],
        "--diff",
        str(kept["strategy_sha"])[:7],
        "--json",
    )

    assert result.exit_code == Exit.OK
    diff = payload(result)["diff"]
    assert diff.startswith(f"--- {baseline[:7]}/strategy.py")
    assert "+    lookback: int = 12" in diff


def test_show_measured_prints_what_the_card_was_scored_from(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")

    result = at(runner, registered, "research", "show", HYP_ID, "--measured")

    assert result.exit_code == Exit.OK, result.stdout
    lines = result.stdout.splitlines()
    sha7 = str(kept["strategy_sha"])[:7]
    assert lines[0].startswith("card ") and lines[0].endswith(
        f"{sha7} · keep · fade the rolling mean"
    )
    assert lines[1].startswith("measured ") and lines[1].endswith(
        f"net_edge_bps over 4 fold(s) · criteria {criteria_version()}"
    )
    assert f"{kept['metric']:.6f} ± {kept['metric_se']:.6f}" in lines[2]
    assert f"{kept['n_trades']} trade(s)" in lines[2]
    periods = lines[4:]
    assert lines[3].split()[:4] == ["periods", str(len(periods)), "of", "1d"]

    document = payload(at(runner, registered, "research", "show", HYP_ID, "--measured", "--json"))
    stored = document["measurement"]["run"]
    assert lines[2].endswith(f"· {len(stored['fills'])} fill(s)") and stored["fills"]
    assert lines[3].endswith(f"· capital {stored['capital']:.2f} {stored['currency']} · UTC")
    # One line a period end: its UTC date, what that period returned, and the equity after it.
    assert [line.split() for line in periods] == [
        [
            datetime.fromtimestamp(end // 1_000_000_000, tz=UTC).strftime("%Y-%m-%d"),
            f"{change:+.2f}",
            f"{equity:.2f}",
        ]
        for end, change, equity in zip(
            stored["period_ends_ns"], stored["returns"], stored["equity"], strict=True
        )
    ]
    assert document["sha"] == kept["strategy_sha"]
    assert document["card"]["measured_sha"] == kept["measured_sha"]
    assert set(document["measurement"]) == {
        "objective",
        "folds",
        "criteria_version",
        "run",
        "host",
        "benchmark",
    }
    assert document["measurement"]["criteria_version"] == criteria_version()
    assert len(document["measurement"]["run"]["returns"]) == len(periods)
    # The payload is the codec's form, so kanso's own code scores it to the card's number.
    measured = records.read_measurement(document["measurement"])
    assert measured.compute() == (kept["metric"], kept["metric_se"])


def test_an_intraday_measurement_prints_each_end_s_time_and_what_it_was_differenced_against(
    tmp_path: Path,
) -> None:
    """Two ends on one UTC date are told apart by their time, and a host, a benchmark or
    both are named as what the run was differenced against."""
    opened = midnight_ns(date(2024, 1, 2))
    half_hour = 1_800 * 1_000_000_000
    run = CardRun(
        window=(date(2024, 1, 2), date(2024, 1, 2)),
        period="30m",
        period_ends_ns=(opened + 29 * half_hour, opened + 30 * half_hour),
        returns=(12.5, -2.25),
        equity=(100_012.5, 100_010.25),
        trades=(),
        # A position still open when the window closed: a fill no closed trade holds.
        fills=(Fill(opened + 29 * half_hour - 60_000_000_000, "DEMO.SIM", "BUY", 10.0, 50.0, 0.1),),
        capital=100_000.0,
        currency="USD",
        venue_model={"venue": "XNAS"},
    )
    measured = records.Measurement(
        ObjectiveRef(id="marginal_wf_sharpe", params=ObjectiveParams(min_delta=0.0, k_se=0.5)),
        2,
        run,
        host=run,
        criteria_version="0.1.0+000000000000",
    )
    with StateStore(tmp_path / "state.db") as store:
        store.migrate()
        made = Card(
            run_id="r1",
            lane="op",
            strategy_sha=store.put_blob(b"class Strategy: ..."),
            metric=0.0,
            metric_se=0.0,
            n_trials=1,
            n_trades=0,
            wall_s=1.0,
            peak_mem_gb=0.1,
            status="keep",
            desc="baseline",
            venue_model=resolve_venue_model("XNAS", max_leverage=1.0),
            created_at=datetime(2024, 1, 3, tzinfo=UTC),
            measured_sha=records.record_measurement(store, measured),
        )
        # A newer card of the same bytes that kept none is passed over and counted.
        unmeasured = made.model_copy(update={"status": "redundant", "measured_sha": None})
        shown = research_cli._measurement(
            store, HYP_ID, made.strategy_sha, [made, unmeasured, unmeasured]
        )
        # A benchmark is named as the benchmark, and a measurement holding both names both.
        named: dict[str, str] = {}
        for objective, host, benchmark in (
            ("wf_sharpe_vs_hold", None, run),
            ("marginal_wf_sharpe", run, run),
        ):
            ref = measured.objective.model_copy(update={"id": objective})
            other = replace(measured, objective=ref, host=host, benchmark=benchmark)
            kept = made.model_copy(
                update={"measured_sha": records.record_measurement(store, other)}
            )
            named[objective] = research_cli._measurement(
                store, HYP_ID, kept.strategy_sha, [kept]
            ).lines[1]

    assert shown.lines[0].endswith("· keep · baseline · 2 newer card(s) of these bytes kept none")
    # Scored under another kanso, which the line says: this one's objective may compute
    # another number from the same run.
    assert shown.lines[1].endswith(
        "marginal_wf_sharpe over 2 fold(s) · against the host run · criteria "
        f"0.1.0+000000000000, not this kanso's {criteria_version()}"
    )
    assert shown.data["card"]["measured_sha"] == made.measured_sha
    assert shown.lines[2].endswith("· 0 trade(s) · 1 fill(s)")
    assert shown.lines[3].startswith("periods ")
    assert shown.lines[3].endswith(" 2 of 30m · capital 100000.00 USD · UTC")
    # Each end beside its own period's return and the equity after it.
    assert [line.split() for line in shown.lines[4:]] == [
        ["2024-01-02", "14:30:00", "+12.50", "100012.50"],
        ["2024-01-02", "15:00:00", "-2.25", "100010.25"],
    ]
    assert shown.data["measurement"]["host"] == shown.data["measurement"]["run"]
    assert named["wf_sharpe_vs_hold"].endswith(
        "wf_sharpe_vs_hold over 2 fold(s) · against the benchmark run · criteria "
        f"0.1.0+000000000000, not this kanso's {criteria_version()}"
    )
    assert named["marginal_wf_sharpe"].endswith(
        "marginal_wf_sharpe over 2 fold(s) · against the host and the benchmark run · "
        f"criteria 0.1.0+000000000000, not this kanso's {criteria_version()}"
    )


def test_a_measurement_under_a_period_target_says_how_many_of_its_weeks_it_stopped(
    tmp_path: Path,
) -> None:
    """A card of a hypothesis that declares `period_target` was measured from a run that keeps
    what the target did: the `stops` line after `periods` counts the weeks it stopped of the
    target's own weeks the run traded in, never the return periods, and `--json` carries the
    record in the run. A run of a hypothesis with no target prints no such line."""
    opened = midnight_ns(date(2024, 1, 8))
    stop = {
        "opening_ns": opened + 9 * 3_600 * 10**9,
        "anchor": 100_000.0,
        "threshold": 1_000.0,
        "hit_ns": opened + 15 * 3_600 * 10**9,
        "segment": "rth",
        "equity": 101_000.0,
    }
    weeks = PeriodStops.model_validate(
        {"openings": [stop["opening_ns"], stop["opening_ns"] + 7 * 86_400 * 10**9], "stops": [stop]}
    )
    run = CardRun(
        window=(date(2024, 1, 8), date(2024, 1, 19)),
        period="1d",
        period_ends_ns=(opened + 86_400 * 10**9 - 1,),
        returns=(1_000.0,),
        equity=(101_000.0,),
        trades=(),
        fills=(),
        capital=100_000.0,
        currency="USD",
        venue_model={"venue": "XNAS"},
        period_stops=weeks,
    )
    measured = records.Measurement(
        ObjectiveRef(id="wf_sharpe_net", params=ObjectiveParams(min_delta=0.0, k_se=0.5)),
        2,
        run,
        criteria_version=criteria_version(),
    )
    with StateStore(tmp_path / "state.db") as store:
        store.migrate()
        made = Card(
            run_id="r1",
            lane="op",
            strategy_sha=store.put_blob(b"class Strategy: ..."),
            metric=0.0,
            metric_se=0.0,
            n_trials=1,
            n_trades=0,
            wall_s=1.0,
            peak_mem_gb=0.1,
            status="keep",
            desc="baseline",
            venue_model=resolve_venue_model("XNAS", max_leverage=1.0),
            created_at=datetime(2024, 1, 20, tzinfo=UTC),
            measured_sha=records.record_measurement(store, measured),
        )
        shown = research_cli._measurement(store, HYP_ID, made.strategy_sha, [made])
        plain = made.model_copy(
            update={
                "measured_sha": records.record_measurement(
                    store, replace(measured, run=replace(run, period_stops=None))
                )
            }
        )
        unstopped = research_cli._measurement(store, HYP_ID, plain.strategy_sha, [plain])

    assert shown.lines[3].startswith("periods ")
    assert shown.lines[4] == "stops      1 of 2 target periods"
    assert shown.data["measurement"]["run"]["period_stops"] == weeks.model_dump(mode="json")
    assert not any(line.startswith("stops") for line in unstopped.lines)
    assert "period_stops" not in unstopped.data["measurement"]["run"]


def test_show_measured_prints_and_carries_the_stops_its_run_recorded(
    runner: CliRunner, registered: Path
) -> None:
    """Through the command: a newer card of the kept bytes whose measured run kept a period
    target's record — the demo's own measurement with the record of two weeks, one stopped,
    as a run under a target keeps it — prints its `stops` line after `periods` under
    `research show --measured`, and `--json` carries the record in the run."""
    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "fade the rolling mean")
    stop = {
        "opening_ns": 100,
        "anchor": 100_000.0,
        "threshold": 500.0,
        "hit_ns": 150,
        "segment": "rth",
        "equity": 100_600.0,
    }
    weeks = PeriodStops.model_validate({"openings": [100, 200], "stops": [stop]})
    with StateStore(registered / "state.db") as store:
        run = records.require_active(store, HYP_ID)
        newest = records.cards_of(store, HYP_ID)[-1]
        measured = records.measurement_of(store, newest)
        assert measured is not None
        stopped = replace(measured, run=replace(measured.run, period_stops=weeks))
        records.record_card(
            store,
            run,
            newest.model_copy(
                update={
                    "desc": "under a target",
                    "measured_sha": records.record_measurement(store, stopped),
                }
            ),
        )

    shown = at(runner, registered, "research", "show", HYP_ID, "--measured")
    document = payload(at(runner, registered, "research", "show", HYP_ID, "--measured", "--json"))

    assert shown.exit_code == Exit.OK, shown.stdout
    lines = shown.stdout.splitlines()
    assert lines[0].endswith("· under a target")
    assert lines[3].startswith("periods ")
    assert lines[4] == "stops      1 of 2 target periods"
    assert document["measurement"]["run"]["period_stops"] == weeks.model_dump(mode="json")


def test_show_measured_refuses_a_card_that_kept_no_measurement(
    runner: CliRunner, registered: Path
) -> None:
    begin(runner, registered)
    edit(registered, RAISING)
    crashed = card(runner, registered, "raise on the first bar")
    sha7 = str(crashed["strategy_sha"])[:7]

    result = at(
        runner, registered, "research", "show", HYP_ID, "--sha", sha7, "--measured", "--json"
    )

    assert result.exit_code == Exit.PRECONDITION
    refused = payload(result)
    assert f"no card of {HYP_ID} that evaluated {sha7} kept a measurement" in refused["error"]
    assert refused["remedy"] == f"kanso research show {HYP_ID} --sha {sha7} --json"
    assert at(runner, registered, *refused["remedy"].split()[1:]).exit_code == Exit.OK


def test_show_measured_reads_past_a_newer_card_of_the_bytes_that_kept_none(
    runner: CliRunner, registered: Path
) -> None:
    """A card of the same bytes recorded by a kanso that kept no measurement — a lane not yet
    restarted onto this one, say — does not hide what the keep before it kept: the newest
    card that kept one is shown, and the card line says how many were passed over."""
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")
    with StateStore(registered / "state.db") as store:
        run = records.require_active(store, HYP_ID)
        newest = records.cards_of(store, HYP_ID)[-1]
        records.record_card(
            store,
            run,
            newest.model_copy(
                update={"status": "redundant", "desc": "an old lane's card", "measured_sha": None}
            ),
        )
    sha7 = str(kept["strategy_sha"])[:7]

    result = at(runner, registered, "research", "show", HYP_ID, "--measured")

    assert result.exit_code == Exit.OK, result.stdout
    assert result.stdout.splitlines()[0].endswith(
        f"{sha7} · keep · fade the rolling mean · 1 newer card(s) of these bytes kept none"
    )
    document = payload(at(runner, registered, "research", "show", HYP_ID, "--measured", "--json"))
    assert (document["card"]["status"], document["card"]["measured_sha"]) == (
        "keep",
        kept["measured_sha"],
    )
    assert records.read_measurement(document["measurement"]).compute() == (
        kept["metric"],
        kept["metric_se"],
    )
    # The source is still shown with the newest card of the bytes, which kept none.
    shown = payload(at(runner, registered, "research", "show", HYP_ID, "--json"))
    assert (shown["card"]["desc"], shown["card"]["measured_sha"]) == ("an old lane's card", None)


def test_show_measured_shows_the_newest_of_two_cards_of_the_bytes_that_kept_one(
    runner: CliRunner, registered: Path
) -> None:
    """The same bytes judged twice, each card keeping a measurement of its own — a later run's
    baseline of the keep measured another way, say — show the newer card's, and the card line
    counts nothing passed over."""
    begin(runner, registered)
    edit(registered, REVERTING)
    kept = card(runner, registered, "fade the rolling mean")
    with StateStore(registered / "state.db") as store:
        run = records.require_active(store, HYP_ID)
        newest = records.cards_of(store, HYP_ID)[-1]
        first = records.measurement_of(store, newest)
        assert first is not None
        again = replace(first, folds=2)
        metric, metric_se = again.compute()
        again_sha = records.record_measurement(store, again)
        records.record_card(
            store,
            run,
            newest.model_copy(
                update={
                    "status": "redundant",
                    "desc": "measured over two folds",
                    "metric": metric,
                    "metric_se": metric_se,
                    "measured_sha": again_sha,
                }
            ),
        )
    sha7 = str(kept["strategy_sha"])[:7]
    assert again_sha != kept["measured_sha"]

    result = at(runner, registered, "research", "show", HYP_ID, "--measured")

    assert result.exit_code == Exit.OK, result.stdout
    lines = result.stdout.splitlines()
    assert lines[0].endswith(f"{sha7} · redundant · measured over two folds")
    assert "net_edge_bps over 2 fold(s) · " in lines[1]
    assert f"{metric:.6f} ± {metric_se:.6f}" in lines[2]
    document = payload(at(runner, registered, "research", "show", HYP_ID, "--measured", "--json"))
    assert (document["card"]["desc"], document["card"]["measured_sha"]) == (
        "measured over two folds",
        again_sha,
    )
    assert records.read_measurement(document["measurement"]) == again


def test_show_measured_with_a_diff_is_refused_before_anything_is_read(
    runner: CliRunner, registered: Path
) -> None:
    result = at(
        runner, registered, "research", "show", HYP_ID, "--measured", "--diff", "abc", "--json"
    )

    assert result.exit_code == Exit.VALIDATION
    assert "--measured" in payload(result)["error"] and "--diff" in payload(result)["error"]


def test_begin_needs_no_model_register(runner: CliRunner, registered: Path) -> None:
    """A run begun by hand is measurement only: the register is read where a call is made."""
    (registered / "models.yaml").rename(registered / "models.yaml.away")

    result = at(runner, registered, "research", "begin", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["baseline"]["status"] in ("keep", "discard")


def test_a_run_writes_nothing_to_the_instrument_store(runner: CliRunner, registered: Path) -> None:
    """A run is priced under the store its snapshot pins, and its resolution records nothing.

    The store is left holding a definition dated otherwise than the research start, so
    the resolution `begin` makes for the venue model has nothing held to answer from. Were
    it recorded, a definition dated the research start would join the store and move its
    checksum out from under the snapshot the run was pinned to a moment earlier.
    """
    later = ("data", "instruments", "resolve", "--as-of", "2024-02-01")
    assert at(runner, registered, *later).exit_code == Exit.OK
    ws = find(registered)
    start = day_start_ns(FIRST)
    open_catalog(ws).delete_data_range(Equity, INSTRUMENT, start, start)
    assert at(runner, registered, "data", "snapshot").exit_code == Exit.OK
    pinned = resolved_instruments_checksum(ws)
    cache = (registered / "instruments.yaml").read_bytes()

    begin(runner, registered)
    edit(registered, REVERTING)
    card(runner, registered, "the trough rule")

    assert resolved_instruments_checksum(ws) == pinned
    assert (registered / "instruments.yaml").read_bytes() == cache


def test_a_window_holding_a_split_the_definition_does_not_schedule_is_refused(
    runner: CliRunner, loaded: Path
) -> None:
    """The half that protects an operator who has not adopted the schedule.

    The refusal is made in the parent process, before the card's child is spawned, so it
    reaches the operator as a refusal with a remedy rather than as a crash the run records.
    The split point is loadable here because it carries the instant its action was
    announced, which is what an honest `corporate_action` dataset carries; the shipped
    `massive_corporate_actions` loader cannot supply one for a split, so it marks any spec
    including splits `unknown` and no snapshot relies on it in the first place.
    """
    path = write_hypothesis(loaded, REVERTING, data_requirements=["bar", "corporate_action"])
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)
    write_split(loaded)
    assert at(runner, loaded, "data", "snapshot").exit_code == Exit.OK

    result = at(runner, loaded, "research", "begin", HYP_ID, "--tag", "20240101-1")

    assert result.exit_code == Exit.PRECONDITION, result.output
    assert result.output == (
        f"error: {INSTRUMENT}: the window holds a split effective 2024-02-01 at a ratio of "
        "0.1, and its definition schedules none\n"
        "remedy: add the split to `info.splits` in this instrument's `override` in "
        "instruments.yaml, then re-resolve and re-snapshot\n"
    )


def test_a_scheduled_split_the_window_also_carries_runs(runner: CliRunner, loaded: Path) -> None:
    """Agreement is silence: the definition and the data say the same thing, so the card runs."""
    path = write_hypothesis(loaded, REVERTING, data_requirements=["bar", "corporate_action"])
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK
    classify(loaded)
    write_split(loaded)
    schedule_split(runner, loaded)

    begun = at(runner, loaded, "research", "begin", HYP_ID, "--tag", "20240101-1")
    edit(loaded, WEAK)  # a book of its own: the baseline's bytes would be a known result
    result = at(runner, loaded, "research", "card", HYP_ID, "--desc", "fade a declared split")

    assert begun.exit_code == Exit.OK, begun.output
    assert result.exit_code == Exit.OK, result.output
