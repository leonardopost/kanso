"""`kanso replay`: running a target on either code path, comparing them, and reading a session.

The replay machinery is proved in its own slice. What is asserted here is the command — how
a target is named, what the range defaults to, that a session is written where the object
says it is, and that `parity` reports agreement rather than merely not raising.
"""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from kanso.errors import Exit
from kanso.replay.parity import Parity
from kanso.replay.record import Intent

from .conftest import HYP_ID, at, payload


def on_stage(root: Path) -> None:
    """The read an earlier kanso's paper stage recorded of the composed version over the
    forward window the catalog holds, showing the version its own decisions every day of it."""
    from datetime import date

    from kanso.certify.looks import STAGE, ForwardRead, record_read
    from kanso.state import StateStore
    from kanso.workspace import find

    days = (date(2024, 6, 3), date(2024, 6, 28))
    with StateStore(find(root).path("state.db")) as store:
        record_read(
            store,
            ForwardRead(
                hyp_id=HYP_ID,
                via=STAGE,
                of=f"{HYP_ID}@1",
                target=f"{HYP_ID}@1",
                where="paper",
                session="paper-1",
                forward_start=days[0],
                first=days[0],
                last=days[1],
                shown=days,
            ),
        )


def test_a_strategy_replays_on_the_live_code_path_by_default(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    session = payload(result)
    assert session["mode"] == "node"
    assert session["target"] == f"{HYP_ID}@1"
    assert session["exec"] == "sandbox", "a replay never reaches a broker"
    assert session["from"] == "2024-06-03", "the range opens at the forward window"
    assert session["to"] == "2024-06-28", "and closes where the catalog does"
    assert session["released"] > 0
    assert len(session["stream_sha256"]) == 64
    held = sorted(path.name for path in Path(session["path"]).iterdir())
    assert held == ["intents.jsonl", "session.yaml"], "the stream is recorded by its digest"


def test_the_research_code_path_is_asked_for_by_name(runner: CliRunner, composed: Path) -> None:
    result = at(
        runner, composed, "replay", "run", "--strategy", HYP_ID, "--mode", "engine", "--json"
    )

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["mode"] == "engine"


def test_a_range_may_be_given_explicitly(runner: CliRunner, composed: Path) -> None:
    result = at(
        runner,
        composed,
        "replay",
        "run",
        "--strategy",
        HYP_ID,
        "--from",
        "2024-06-10",
        "--to",
        "2024-06-20",
        "--json",
    )

    session = payload(result)
    assert (session["from"], session["to"]) == ("2024-06-10", "2024-06-20")


def test_a_hypothesis_replays_its_best_card(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "run", "--hyp", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["target"].startswith(f"{HYP_ID}@")


def test_naming_neither_target_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "run", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "exactly one" in payload(result)["error"]


def test_naming_both_targets_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--hyp", HYP_ID, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "exactly one" in payload(result)["error"]


def test_a_mode_that_is_not_a_code_path_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--mode", "live", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "not a code path" in payload(result)["error"]


def test_a_date_that_is_not_a_date_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(
        runner, composed, "replay", "run", "--strategy", HYP_ID, "--from", "last week", "--json"
    )

    assert result.exit_code == Exit.VALIDATION
    assert "is not a date" in payload(result)["error"]


def test_a_version_the_strategy_does_not_have_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "run", "--strategy", f"{HYP_ID}@7", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "has no version 7" in payload(result)["error"]


def test_parity_runs_both_paths_and_reports_that_they_agree(
    runner: CliRunner, composed: Path
) -> None:
    """The claim the whole design rests on, asked for in one command. No layer states a rate
    here, so neither session records its commands, the paths are judged on their streams and
    their orders, and the object carries no commands field, as before kanso counted."""
    result = at(runner, composed, "replay", "parity", "--strategy", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    parity = payload(result)
    assert parity["identical"] is True
    assert parity["divergence"] is None
    assert parity["compared"] > 0, "two silent paths agree about nothing"
    assert parity["node_intents"] == parity["engine_intents"]
    assert parity["max_ts_delta_ns"] == 0
    assert parity["node"] != parity["engine"]
    assert parity["node_released"] == parity["engine_released"] > 0
    assert parity["node_stream"] == parity["engine_stream"] is not None
    assert "node_commands" not in parity and "engine_commands" not in parity


def test_parity_reads_as_the_verdict_and_the_two_sessions(
    runner: CliRunner, composed: Path
) -> None:
    result = at(runner, composed, "replay", "parity", "--strategy", HYP_ID)

    assert result.exit_code == Exit.OK
    assert "identical" in result.stdout
    assert "node" in result.stdout
    assert "engine" in result.stdout


def parted(node: float, engine: float) -> Parity:
    """A comparison of two intent sequences that differ only in quantity."""

    def order(qty: float) -> Intent:
        return Intent(
            ts_event=1_000, instrument="DEMO.XNAS", side="BUY", qty=qty, order_type="MARKET"
        )

    return Parity(
        node="n",
        engine="e",
        ts_ns=0,
        node_orders=(order(node),),
        engine_orders=(order(engine),),
        max_ts_delta_ns=0,
    ).at(0)


def test_a_divergence_is_rendered_as_the_two_values_and_nothing_else() -> None:
    """No divergence carries an explanation any more.

    One used to: while the node executed against the engine's own convenience venue, an
    order larger than a single book state was under-filled there and not in a backtest,
    so a lower quantity on the node path was reported with that cause. kanso assembles
    its own exchange now and the two paths fill that order identically, so an explanation
    would send a reader to check the one thing that has been repaired.
    """
    found = parted(node=739.0, engine=976.0)

    assert found.divergence is not None
    assert "likely_cause" not in found.payload()
    assert found.payload()["divergence"] == found.divergence.render()


def test_a_replay_of_the_forward_window_says_which_look_it_was(
    runner: CliRunner, composed: Path
) -> None:
    """Nothing of the lineage has read its forward window, so a replay of the best card over
    it is the first look, and the next replay the second."""
    result = at(runner, composed, "replay", "run", "--hyp", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["forward_look"] == {
        "hyp": HYP_ID,
        "forward_start": "2024-06-03",
        "from": "2024-06-03",
        "to": "2024-06-28",
        "exempt": None,
        "look": 1,
        "looks": 1,
        "lineage": [HYP_ID],
    }
    said = at(runner, composed, "replay", "run", "--hyp", HYP_ID)
    assert said.exit_code == Exit.OK
    assert f"look 2 of 2 at {HYP_ID}'s forward window from 2024-06-03 · by {HYP_ID}" in (
        said.stdout
    )


def test_a_replay_that_reads_no_forward_day_says_so(runner: CliRunner, composed: Path) -> None:
    result = at(
        runner,
        composed,
        "replay",
        "run",
        "--strategy",
        HYP_ID,
        "--from",
        "2024-05-01",
        "--to",
        "2024-05-31",
        "--json",
    )

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["forward_look"] is None
    said = at(
        runner,
        composed,
        "replay",
        "run",
        "--strategy",
        HYP_ID,
        "--from",
        "2024-05-01",
        "--to",
        "2024-05-31",
    )
    assert said.exit_code == Exit.OK, said.stdout
    assert "no look: the range reads no day of its hypothesis's forward window" in said.stdout


def test_parity_carries_its_look_beside_a_payload_the_gate_reads_unchanged(
    runner: CliRunner, composed: Path
) -> None:
    """A guard: `Parity.payload` is the evidence a certificate struck before `parity_replay`
    retired holds, so the look goes beside it in the command's object and never inside it."""
    result = at(runner, composed, "replay", "parity", "--hyp", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    parity = payload(result)
    look = parity.pop("forward_look")
    assert look["look"] == 1 and look["exempt"] is None, "a card is never exempt"
    assert set(parity) == {
        "node",
        "engine",
        "ts_ns",
        "identical",
        "compared",
        "node_intents",
        "engine_intents",
        "node_released",
        "engine_released",
        "node_stream",
        "engine_stream",
        "max_ts_delta_ns",
        "divergence",
    }


def test_parity_inside_a_stage_s_days_says_it_was_no_look(
    runner: CliRunner, composed: Path
) -> None:
    """An earlier kanso's paper stage showed the version every day of its forward window the
    catalog holds, so a parity of it over them is recorded and counts nothing."""
    on_stage(composed)
    result = at(runner, composed, "replay", "parity", "--strategy", HYP_ID, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    look = payload(result)["forward_look"]
    assert (look["exempt"], look["look"], look["looks"]) == ("stage", None, 1)
    said = at(runner, composed, "replay", "parity", "--strategy", HYP_ID)
    assert said.exit_code == Exit.OK
    assert f"no look: the paper or live stage already ran {HYP_ID}@1 over these days" in (
        said.stdout
    )


def test_show_lists_the_sessions_the_workspace_holds(runner: CliRunner, composed: Path) -> None:
    made = payload(at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json"))

    result = at(runner, composed, "replay", "show", "--json")

    assert result.exit_code == Exit.OK
    identifiers = [one["session_id"] for one in payload(result)["sessions"]]
    assert made["session_id"] in identifiers
    assert identifiers == [made["session_id"]], "certification runs no replay and leaves none"


def test_show_of_one_session_is_that_session(runner: CliRunner, composed: Path) -> None:
    made = payload(at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json"))

    result = at(runner, composed, "replay", "show", made["session_id"], "--json")

    assert result.exit_code == Exit.OK
    assert payload(result)["session_id"] == made["session_id"]
    assert payload(result)["intents"] == made["intents"]


def test_show_reads_as_what_ran_what_it_was_fed_and_what_came_back(
    runner: CliRunner, composed: Path
) -> None:
    made = payload(at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json"))

    result = at(runner, composed, "replay", "show", made["session_id"])

    assert result.exit_code == Exit.OK
    assert f"{made['released']} point(s) · sha256 {made['stream_sha256']}" in result.stdout
    assert "intents" in result.stdout


def test_a_session_from_before_the_digest_shows_none(runner: CliRunner, composed: Path) -> None:
    """A record an earlier kanso wrote is listed and shown, and says it carries no digest."""
    from tests.replay.test_record import LEGACY

    held = composed / "sessions" / "20261001T025018Z-node-9994868"
    held.mkdir(parents=True)
    (held / "session.yaml").write_text(LEGACY)

    result = at(runner, composed, "replay", "show", "20261001T025018Z-node-9994868")

    assert result.exit_code == Exit.OK
    assert "2212224 point(s) · sha256 not recorded" in result.stdout


def test_a_session_prints_the_commands_it_counted_only_where_it_recorded_them(
    runner: CliRunner, composed: Path
) -> None:
    """No layer states a rate here, so no session records its commands, and `--json` prints
    each as it printed before kanso counted, with no `commands` field — what `replay run` wrote,
    that session shown, and the listing alike. A session that ran under a stated rate recorded
    them, and prints them."""
    made = payload(at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json"))
    shown = payload(at(runner, composed, "replay", "show", made["session_id"], "--json"))
    listed = payload(at(runner, composed, "replay", "show", "--json"))["sessions"]

    assert "commands" not in made and "commands" not in shown
    assert [held["session_id"] for held in listed if "commands" in held] == []

    from tests.replay.test_record import LEGACY

    counted = composed / "sessions" / "20261001T025018Z-node-9994868"
    counted.mkdir(parents=True)
    recorded = "commands:\n  submits: 3\n  cancels: 1\n  peak_60s: 4\n  p99_60s: 4\n"
    (counted / "session.yaml").write_text(LEGACY + recorded)
    result = at(runner, composed, "replay", "show", counted.name, "--json")

    assert result.exit_code == Exit.OK, result.stdout
    assert payload(result)["commands"]["submits"] == 3
    assert payload(result)["commands"]["cancels"] == 1


def test_a_session_prints_its_period_stops_only_where_it_recorded_them(
    runner: CliRunner, composed: Path
) -> None:
    """The demo declares no period target, so its sessions record no stops and `--json`
    prints each with no `period_stops` field, as before kanso kept them, and no `stops` line.
    A session of a hypothesis that declares one recorded them: `--json` carries the record,
    and the human view counts the weeks stopped of the target's weeks it traded in."""
    made = payload(at(runner, composed, "replay", "run", "--strategy", HYP_ID, "--json"))
    plain = at(runner, composed, "replay", "show", made["session_id"])

    assert "period_stops" not in made
    assert "stops" not in [line.split()[0] for line in plain.stdout.splitlines() if line]

    from tests.replay.test_record import LEGACY

    stopped = composed / "sessions" / "20261001T025018Z-node-9994868"
    stopped.mkdir(parents=True)
    recorded = (
        "period_stops:\n  openings: [100, 200]\n  stops:\n  - opening_ns: 100\n"
        "    anchor: 100000.0\n    threshold: 500.0\n    hit_ns: 150\n    segment: rth\n"
        "    equity: 100520.0\n"
    )
    (stopped / "session.yaml").write_text(LEGACY + recorded)
    shown = at(runner, composed, "replay", "show", stopped.name, "--json")
    read = at(runner, composed, "replay", "show", stopped.name)

    assert shown.exit_code == Exit.OK, shown.stdout
    assert payload(shown)["period_stops"]["openings"] == [100, 200]
    assert payload(shown)["period_stops"]["stops"][0]["hit_ns"] == 150
    assert "stops      1 of 2 target periods" in read.stdout


def test_parity_prints_each_path_s_stops_where_either_recorded_them() -> None:
    """A `stops` line beside the verdict, each path's count or `none`, and no line where
    neither session recorded any."""
    from kanso.cli.replay import _stops_lines
    from kanso.schemas import PeriodStops

    weeks = PeriodStops.model_validate({"openings": [100, 200]})

    assert _stops_lines(None, None) == ()
    assert _stops_lines(weeks, None) == ("stops      node 0 of 2 target periods · engine none",)


def test_a_session_this_workspace_never_ran_is_refused(runner: CliRunner, composed: Path) -> None:
    result = at(runner, composed, "replay", "show", "nothing-like-this", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "no session" in payload(result)["error"]
