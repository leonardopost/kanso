"""`docs/` and `README.md` describe the package that ships, and disagree with it nowhere.

Each test here pins one place a page and the package once said different things: a
check `doctor` runs that the page did not name, a path the page named that did not
import, a count the page stated that the table did not hold. A page is a promise, so a
page that drifts is a defect and this is where it fails.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import pkgutil
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Final

import pytest
import yaml

from kanso.classify import catalogue
from kanso.config import Config, ResearchConfig, render_config
from kanso.criteria import catalogue as criteria_catalogue
from kanso.data.closures import US_EQUITY
from kanso.env.envelope import MIN_DECLARED_MEM_PER_LANE_GB
from kanso.errors import ValidationError
from kanso.hyp.registry import SCOPE
from kanso.models.wire import REQUEST_TIMEOUT_S
from kanso.nautilus import clock, facts, venue
from kanso.nautilus.adapters.okx.reference import PAUSE_S, RETRIES
from kanso.nautilus.clock import NEW_YORK, segment_of, session_of
from kanso.nautilus.costs import maintenance_ratio
from kanso.nautilus.strategy import KansoConfig, KansoStrategy, refuse_own_bar_resolution
from kanso.research import driver
from kanso.research.explore import Seed
from kanso.schemas import CostsOverride
from tests.cli.test_doctor import CHECKS

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"


def page(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


def prose(text: str) -> str:
    """The text with its line wrapping undone, so a sentence is matched as one string."""
    return re.sub(r"\s+", " ", text)


def section(text: str, heading: str) -> str:
    """The body of one `## heading`, up to the next heading of that level."""
    start = text.index(f"\n## {heading}")
    rest = text[start + 1 :]
    end = rest.find("\n## ", 1)
    return rest if end < 0 else rest[:end]


# -- docs/cli.md --------------------------------------------------------------------


def test_the_doctor_row_names_every_check_doctor_runs() -> None:
    row = next(line for line in page("cli.md").splitlines() if line.startswith("| `kanso doctor"))
    for name in CHECKS:
        assert f"`{name}`" in row, name


def test_the_deploy_refusal_counts_the_cli_page_states_are_the_refusals_it_lists() -> None:
    """The page once said eleven above twelve refusals; the counts it states must hold. The
    refusals with exit 2 are listed one to a clause, and one clause refuses two things, an
    `account` type or a `currency` that differ, which opens the ones that name both
    versions."""
    text = prose(page("cli.md"))
    stated = re.search(r"\*\*`deploy` refuses (\w+) things with exit 2\*\*", text)
    last = re.search(r"Each of the last (\w+) names both versions", text)
    every = re.search(r"All (\w+) are refused before the stage is written", text)
    assert stated is not None and last is not None and every is not None
    clauses = text.split("With exit 2:", 1)[1].split("Each of the last", 1)[0].split(";")
    pairs = [n for n, clause in enumerate(clauses) if " or in `currency`" in clause]
    assert len(pairs) == 1
    assert spelled(stated.group(1)) == len(clauses) + 1
    assert spelled(last.group(1)) == spelled(every.group(1)) == len(clauses) - pairs[0] + 1


def test_the_pages_state_how_often_a_lane_explores_as_the_template_ships_it() -> None:
    """An operator learns from these two pages that a lane writes drafts unasked, and how
    often; a page still saying never would hide a model call from every workspace whose
    `kanso.toml` holds the template's number or omits the key. One initialised on 0.8.0 to
    0.13.x states 0 and keeps it, because `init` never rewrites `kanso.toml`."""
    stated = f"({ResearchConfig().explore_after_stalls} in the template; 0 is never)"
    assert stated in prose(page("cli.md"))
    assert stated in prose(page("concepts.md"))


def test_the_pages_state_that_a_hypothesis_parks_only_once_the_operator_says_how_often() -> None:
    """A park reorders the queue a lane serves, so an operator reads here that nothing parks
    until `kanso.toml` says how often, and that a park never ends a hypothesis."""
    default = ResearchConfig().park_after_stalls
    assert f"\npark_after_stalls = {default} " in render_config("0.1.0"), "the template's value"
    stated = f"({default} in the template; 0 is never)"
    for name in ("cli.md", "concepts.md"):
        text = prose(page(name))
        assert f"park_after_stalls` {stated}" in text, name
        assert "at −3" in text, name
    assert "it never ends, retires or removes anything" in prose(page("cli.md"))
    assert "A park ends nothing" in prose(page("concepts.md"))


def test_the_pages_state_when_a_park_holds_as_the_queue_reads_it() -> None:
    """A return goes to −3 while the park holds (`scheduler.parked`): its newest stall since the
    best was last cleared, or a re-pin last moved the scope or added a card gate, parked it on the
    best it still holds — not while it merely holds the best it parked on, which a best cleared
    and kept again on the same bytes does, and a park on no best a re-pin lifted does too."""
    since = "since its best was last cleared, or a re-pin last moved its scope or added a card gate"
    queue_add = next(
        line
        for line in page("cli.md").splitlines()
        if line.startswith("| `kanso research queue add")
    )
    assert f"while the park holds — while its newest stall {since}" in queue_add
    assert "`hypotheses[].parked`" in queue_add
    cli = prose(page("cli.md"))
    assert f"at −3 while its newest stall {since}, parked it on the best it still holds" in cli
    assert "while it still holds the best it parked on" not in cli
    assert "records itself and returns the hypothesis to the queue in one write transaction" in cli


def explore_row() -> str:
    return next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso hyp explore")
    )


def test_the_pages_say_a_draft_states_its_parent_s_mechanism() -> None:
    """Three drafts declared momentum under mean-reversion parents, as the instruction then
    invited. The pages say a draft states its parent's mechanism or one the workspace lists,
    that the key widens and never narrows, and that the rule reads the field, not the code."""
    assert ResearchConfig().explore_mechanisms == []
    concepts = prose(page("concepts.md"))
    assert "A candidate also *states* its parent's `mechanism`" in concepts
    assert "never removes the parent's" in concepts
    assert "nothing reads its code for a mechanism" in concepts
    assert (
        "states the parent's `mechanism` or one `[research] explore_mechanisms` lists"
        in explore_row()
    )
    toml = prose(section(page("workspace.md"), "`kanso.toml`"))
    assert "`[research] explore_mechanisms` lists the mechanisms" in toml
    assert "The template writes `[]`, and a file without the key reads the same" in toml
    assert "naming `research.explore_mechanisms` (exit 3" in toml


SUMMARY: Final = "as its card the seed scored M ± SE on N trades (best B), T trials inherited"
"""The head of an `explored` entry's summary as the pages spell it, its numbers named."""


def test_the_pages_say_a_draft_is_measured_once_as_its_parent_s_card() -> None:
    """Sixteen drafts reached the operator with no number, and the pages promised none; the
    pages now say a seed is run once as the parent's card before the draft is written, what
    refuses it, and that the inbox entry leads with its score, spelt as the code spells it."""
    seed = Seed(
        metric=1.5,
        se=0.25,
        trades=7,
        objective="wf_sharpe_net",
        window=(date(2024, 1, 1), date(2024, 1, 31)),
        snapshot="s",
        run_tag="t",
        measured_sha="m",
        books=3,
        same_book=None,
        parent_best=2.5,
        inherited_trials=9,
    )
    spelt = {"M": "1.5", "SE": "0.25", "N": "7", "B": "2.5", "T": "9"}
    assert re.sub(r"\b(M|SE|N|B|T)\b", lambda m: spelt[m.group(1)], SUMMARY) == seed.said()
    concepts = prose(page("concepts.md"))
    assert "is **measured once, as its parent's card**, before anything is written" in concepts
    assert "The probe is not a card: it writes no card, no signature and no trial" in concepts
    assert "Its summary leads with what the draft's seed scored" in concepts
    row = explore_row()
    assert "**measured once as one more card of `ID`** before anything is written" in row
    assert f"`{SUMMARY}`" in row
    assert "keeps or narrows the parent's `universe` and `data_requirements`" in row
    assert "leaves no event and asks the model nothing more" in row
    inbox = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso inbox` |")
    )
    assert "an `explored` entry's summary leads with what the draft's seed scored" in inbox


def test_the_pages_say_what_a_draft_s_trials_and_rationale_are() -> None:
    """`T` was every card of the parent's family, crashes and flat cards in, and no grid, while
    the draft is priced on the traded cards and the grids, so the pages named a count off by a
    grid; and the summary's cap cut a rationale after the score, which no command then showed."""
    row = explore_row()
    assert (
        "the cards of the families its `derived_from` names that ran and acted, plus the "
        "settings their `prior_trials` grids declared"
    ) in row
    assert "with the whole rationale, which `kanso inbox` shows" in row
    inbox = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso inbox` |")
    )
    assert "carries the draft's whole rationale beneath it (`rationale` under `--json`" in inbox
    concepts = prose(page("concepts.md"))
    assert "`kanso inbox` prints the whole rationale beneath the entry" in concepts
    assert "not `n_trials`, which counts crashes and cards that placed no order" in concepts


def test_the_cli_page_says_explore_mechanisms_is_no_search_rule() -> None:
    """The paragraph naming the `[research]` keys said all of them were search rules; the
    mechanisms a draft may move to are the operator's scope, which no agent sets."""
    rules = prose(page("cli.md")).split("## The daemon and the queue")[0]
    assert "and all are framework search rules" not in rules
    assert "all but `explore_mechanisms` are framework search rules" in rules
    assert "which no agent sets" in rules


def test_the_cli_page_says_research_begin_needs_no_register() -> None:
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research begin")
    )
    assert "Needs no model and opens no register" in row


def test_the_cli_page_says_start_reads_the_envelope_as_last_detected() -> None:
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research start`")
    )
    assert "does not re-detect" in row


def test_the_cli_page_says_the_daemon_starts_a_child_that_died_again() -> None:
    """A lane the kernel takes mid-card used to stay gone until the next `start`, its run
    worked by no one; an operator reading the page has to learn it now comes back, and
    where to see that it did."""
    rows = page("cli.md").splitlines()
    start = next(line for line in rows if line.startswith("| `kanso research start`"))
    assert "started again under the same name" in start
    assert "`lane_died`" in start and "`monitor_died`" in start
    assert "doubling" in start and "five minutes" in start
    stop = next(line for line in rows if line.startswith("| `kanso research stop"))
    assert "is not started again" in stop
    status = next(line for line in rows if line.startswith("| `kanso research status`"))
    assert "started again" in status


def test_the_pages_say_a_drain_kills_nothing_and_name_its_signal() -> None:
    """`stop --drain` was added so a card in flight is not the price of a stop; the pages name
    the signal the supervisor is sent, which `daemon.DRAIN` is, and what a drain begins."""
    import signal

    from kanso.research import daemon

    stop = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research stop")
    )
    assert stop.startswith("| `kanso research stop [--drain]` |")
    assert daemon.DRAIN == signal.SIGUSR1
    assert "**`--drain` kills nothing:** the supervisor is sent `SIGUSR1` instead" in stop
    assert (
        "the card in flight runs to its own end — its time budget included — and is recorded"
        in stop
    )
    assert "(`daemon     drained · pid N`; `--json`: `drain` is `true`)" in stop
    lanes = prose(section(page("concepts.md"), "Run, lane and the envelope"))
    assert "**A drain stops a lane after its card, not inside it.**" in lanes
    assert "`kanso research stop --drain` removes neither" in prose(page("workspace.md"))


def test_the_pages_name_what_a_baseline_killed_for_its_clock_waits_on() -> None:
    """A lane began such a baseline again `BACKOFF_S` later on the same inputs; the pages name
    every input `loop.baseline_inputs` reads, so one added there and not here fails."""
    from kanso.research import daemon, loop, scheduler

    cli = prose(page("cli.md"))
    assert "**A baseline killed for its clock waits until what it ran on moves.**" in cli
    assert f"back in the queue at −{-scheduler.BASELINE_PRIORITY}," in cli
    assert daemon.BACKOFF_S == 30.0 and "began it again thirty seconds later" in cli
    named = {
        "strategy": "the strategy the run would start from",
        "hypothesis": "the workspace `hypothesis.yaml` and `program.md`",
        "program": "the workspace `hypothesis.yaml` and `program.md`",
        "snapshots": "the snapshots the workspace holds",
        "budget_s": "`[research] baseline_budget_s` as the lane read `kanso.toml` when it started",
        "kanso": "the kanso version",
    }
    assert set(re.findall(r'"(\w+)":', inspect.getsource(loop._inputs))) == set(named)
    for phrase in named.values():
        assert phrase in cli
    lanes = prose(section(page("concepts.md"), "Run, lane and the envelope"))
    assert "**A hypothesis whose baseline was killed for its clock waits in the queue.**" in lanes


def test_the_pages_say_a_card_budget_is_struck_from_the_first_card_that_acted() -> None:
    """Struck once from a baseline that traded nothing, a card that traded spent the headroom on
    its fills; the pages say which card strikes it now — the first that acted, by trading or by
    answering a forecast's scored origins, as `records.ACTED` reads one — and that one card's
    wall can still be short for a card that makes several times its fills."""
    from kanso.research import loop

    assert (loop.MIN_CARD_BUDGET_S, loop.HEADROOM) == (60.0, 3.0)
    card = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research card")
    )
    struck = (
        "The time budget is three times the wall of the run's first card that acted — traded, or "
        "answered a forecast's scored origins — never under 60 s"
    )
    assert struck in card
    assert "(`budget`: the seconds, then `struck by` that card's sha7 or `the baseline's`" in card
    concepts = prose(section(page("concepts.md"), "Card"))
    assert (
        "The wall-time budget is three times the wall of the run's first card that acted — "
        "traded, or answered a forecast's scored origins — and never under 60 s"
    ) in concepts
    assert (
        "Struck from one card's wall, the budget can still kill a card that makes several times "
        "that card's fills"
    ) in concepts


def test_the_pages_say_a_program_already_run_is_judged_on_its_stored_run() -> None:
    """A card skips its backtest only as the pages say: one program, one runner as the process
    loaded it, the event it appends and the budget it strikes; and every word the concepts
    page names as keeping a file replayed leaves a file naming it with no fingerprint."""
    from kanso import rerun
    from kanso.research import loop

    card = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research card")
    )
    concepts = prose(section(page("concepts.md"), "Card"))
    skill = prose((ROOT / "src/kanso/skills/kanso-research/SKILL.md").read_text("utf-8"))
    for text in (card, concepts, skill):
        assert f"`{loop.SAME_PROGRAM}` event" in text
    for text in (card, concepts):
        assert "every distribution installed beside it by name and version" in text
        assert "first card that acted" in text
        assert (
            "a dataset the snapshot pins carries another checksum than the snapshot recorded"
            in text
        )
        assert "over its own span leaves under the same snapshot id" in text
    assert "strikes the budget from that backtest's wall" in card
    assert "strikes the card budget from that backtest's wall" in concepts
    assert "a lane started before an upgrade judges nothing on a stored run" in card
    for word in ("__doc__", "__name__", "__module__", "__file__", "__code__", "inspect"):
        assert f"`{word}`" in concepts
        assert rerun.fingerprint(f"x = y.{word}\n".encode()) is None
    assert rerun.fingerprint(b"class A:\n    def __init__(self):\n        pass\n") is not None
    assert "`kanso.rerun.fingerprint`" in card


def test_the_cli_page_says_stop_sees_the_cards_it_left_end() -> None:
    """`stop` once slept a second for the cards its kills left and called that their end; CI
    found one still running when it returned. The page says what it waits on now, what it
    says when the wait runs out, and that it is silent until then."""
    rows = page("cli.md").splitlines()
    stop = next(line for line in rows if line.startswith("| `kanso research stop"))
    assert "`stop` waits on those locks" in stop
    assert "is named under `ending`" in stop
    assert "`stop` prints nothing until it is done" in stop
    assert "since the supervisor's pid is on its command line" in stop
    # Read while a lane it had just killed still held its lock, they read as the lane's own.
    assert "It reads them only once every lane and monitor it killed has let go of its own" in stop
    assert "one killed with the supervisor's group is not one of them" in stop
    status = next(line for line in rows if line.startswith("| `kanso research status`"))
    assert "(`ending`, the same shape)" in status
    prune = next(line for line in rows if line.startswith("| `kanso state prune"))
    assert "a certification or a demotion writes the store itself" in prune
    assert "runs/<child>.<pid>.work" in page("workspace.md")
    assert "Stop the daemon before you upgrade kanso" in prose(page("maintainers.md"))


def test_the_cli_page_says_the_transport_is_the_loader_the_spec_names() -> None:
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso data backfill")
    )
    assert "never for you" in row


def chunked_loaders() -> set[str]:
    """Every packaged loader that declares `chunk_days`, read off the classes that ship."""
    found: set[str] = set()
    for root in ("kanso.data.loaders", "kanso.data.adapters", "kanso.nautilus.adapters"):
        package = importlib.import_module(root)
        for info in pkgutil.walk_packages(package.__path__, f"{root}."):
            for value in vars(importlib.import_module(info.name)).values():
                loader_id = getattr(value, "id", None)
                days = getattr(value, "chunk_days", None)
                if isinstance(value, type) and isinstance(loader_id, str) and isinstance(days, int):
                    found.add(loader_id)
    return found


def test_the_data_load_row_names_every_loader_that_declares_chunk_days() -> None:
    """A loader that declares `chunk_days` is written a dataset per chunk, a batch at a time;
    the row named the two OKX loaders and not the two Massive ones that declare a day too,
    so an operator loading Massive ticks read that the span would be gathered whole."""
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso data load")
    )
    chunked = chunked_loaders()
    assert {"massive_quotes", "massive_trades", "okx_book", "okx_trades"} <= chunked
    for loader_id in sorted(chunked):
        assert f"`{loader_id}`" in row, loader_id


def scope_names() -> list[str]:
    """Every field a re-pin clears `best` on, as the pages spell it."""
    spelled = {"construct": "construct.id", "objective": "objective.id"}
    return [f"`{spelled.get(name, name)}`" for name in SCOPE]


def test_the_hyp_add_row_names_every_field_a_re_pin_clears_the_best_on() -> None:
    """The row is where an operator learns which edits cost the best; it left out `depth`,
    which cleared it, and `session_scope`, which another page said cleared it."""
    row = next(line for line in page("cli.md").splitlines() if line.startswith("| `kanso hyp add"))
    for name in scope_names():
        assert name in row, name


def test_the_workspace_page_names_every_field_a_re_pin_clears_the_best_on() -> None:
    """The re-pin paragraph of the `hypotheses/<id>/` section is the page's own list; it
    stopped at `depth` while `data_by_instrument` and `session_scope` cleared the best too."""
    text = prose(page("workspace.md"))
    start = text.index("A re-pin keeps `best` while the file still asks the same question.")
    listed = text[start : text.index(" clears it ", start)]
    for name in scope_names():
        assert name in listed, name


def test_the_cli_page_says_a_stage_speed_paces_nothing_in_this_version() -> None:
    text = prose(page("cli.md"))
    assert "a stage's `speed` paces nothing yet" in text
    assert "the catch-up itself runs unpaced" in text


def test_the_pages_say_a_stall_certifies_only_a_best_whose_research_gates_pass() -> None:
    """A stall a research gate refuses on research data reads no certification window
    (`kanso.certify.run.precheck`, `certify_at_stall`). The pages say so where the stall's
    rule and its two commands are described, and name every key the `stalled` event records
    for it — every reading under `gates` among them — so an operator reading one can tell a
    spared stall from one that judged nothing, and which gate spared it."""
    from kanso.certify.run import Precheck
    from kanso.criteria.context import skipped

    cli = prose(page("cli.md"))
    concepts = prose(page("concepts.md"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    rule = "A stall certifies only a best whose research gates pass on research data."
    for text in (cli, concepts, changelog):
        assert f"**{rule}**" in text
    recorded = Precheck([skipped("deflated_edge", "why")], measured=False).payload()
    assert "gates" in recorded
    for key in [*recorded, *recorded["gates"][0]]:  # type: ignore[misc]
        assert f"`{key}`" in cli, key
    for gate in ("walk_forward_consistency", "overfit_probability", "research_plateau"):
        for text in (cli, concepts, changelog):
            assert gate in text, gate
    # The selection's refusal is printed in the terms of its own evidence, and every key of
    # that evidence is named where the `stalled` event's keys are.
    assert "`overfit_probability 0.667 > 0.250`" in cli
    assert (
        "The plan's research gates — its correction, `walk_forward_consistency`, "
        "`overfit_probability` where the plan carries it, and `research_plateau` — are judged on "
        "the research window before the certification window is read"
    ) in cli, "`cert run` by hand judges the selection before the window too"
    for key in ("pbo", "max_pbo", "rows", "subject_row", "searched", "excluded", "oos_loss"):
        assert f"`{key}`" in cli, key
    assert "`gates`, every reading in the order it was taken" in cli
    assert "every reading under `gates`" in concepts
    assert "never judged again" in cli and "never judged again" in concepts
    research_run = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research run")
    )
    assert "carries `stall`" in research_run and "`certification` line" in research_run
    assert "never read back from an earlier stall's event" in research_run
    assert "which a spared stall leaves newest, is not this run's outcome" in research_run
    assert "under the pin the stall judged them by, the pinned plan" in research_run
    # The child runs no window on a snapshot that cannot support a claim, so the one stall
    # that certifies without `measured: true` is named wherever the rule is stated.
    exception = "but one on a snapshot that cannot support a claim"
    assert f"so every stall that certified records `measured: true` {exception}" in cli
    assert f"`measured` is `true` on every stall that certified {exception}" in changelog
    assert "the child's wherever one was, judged or not" in cli
    # A lane that judged nothing starts the child, so the lane's precheck a stall records is a
    # spare; and the lane judges nothing on a snapshot certification judges nothing on, so its
    # failing certificate, never a spare, is how that snapshot reaches the operator.
    assert "a spare, since a lane that judged nothing starts one, so its reason is" in cli
    for text in (cli, concepts, changelog):
        assert "so a stall on one is never spared" in text
    # The lane stands in for the child it would start, so it reads `kanso.toml` as the child
    # does — again, at the stall — and a fault there ends as it did in the child.
    assert "read again as the certification child reads it" in cli
    assert "as the certification child reads them, not as the lane read them" in concepts
    assert "read again, as the certification child reads it, not as the lane read it" in changelog
    assert "remedy `kanso cert run ID`. Nor" in cli
    workspace = prose(page("workspace.md"))
    assert "A stall's certification is the exception" in workspace
    assert "`dsr` and `min_dsr` under `deflated_sharpe`" in cli
    status = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso status`")
    )
    assert "`last_stall`" in status and "stall spared:" in status
    assert "`cert run` by hand is never spared" in concepts
    assert "measured on the research suite's synthetic workspace, a card the loop itself" in (
        concepts
    )


def test_the_pages_say_how_hold_out_looks_are_counted_and_that_they_move_no_bar() -> None:
    """Every certificate is a look at its window, counted over the lineage and recorded
    (`kanso.certify.looks`), and the count judges nothing: each look's correction judges by the
    threshold of the plan that judged it, where it judges, which bounds the lineage's false
    passes by the sum of every look's complement, not by the threshold — `L` times one
    complement only where every look judged by it, since a replan or a sibling's plan sets its
    own — and every page that
    states the count says so, so no reader takes a later look for a stricter test than it was,
    or the planner's threshold for the lineage's level."""
    from kanso.schemas import Holdout

    concepts = prose(page("concepts.md"))
    cli = prose(page("cli.md"))
    workspace = prose(page("workspace.md"))
    agents = prose((ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    bound = "`L × (1 − threshold)`"
    for text in (concepts, cli, changelog):
        assert bound in text
    assert "lineage's chance of a false pass over its looks at one window is up to the sum of" in (
        concepts
    )
    assert "it is more where an earlier plan, or a sibling's, sat lower" in concepts
    for text in (cli, changelog, agents):
        assert "up to the sum of each look's complement of the threshold its correction judged" in (
            text
        )
    for text in (concepts, cli, changelog, agents):
        assert "only where all `L` judged by one" in text or (
            "Over `L` looks whose corrections all judged by one threshold that sum is "
            "`L × (1 − threshold)`" in text
        )
    assert "over `L` looks at one window the lineage's chance of a false pass" not in concepts
    assert "chance of a false pass over `L` looks is up to" not in cli + changelog
    assert "a false pass up to `L × (1 − threshold)`, not the threshold" not in agents
    assert "the gate holds the threshold the plan pins at every look" not in agents
    assert "wherever the gate judges, at every look, it judges by the threshold the plan pins" in (
        agents
    )
    assert "but one struck on a snapshot that cannot support a claim, which read no window" in (
        agents
    )
    # A plan `cert run --sha` makes, none being pinned, is shown the looks at the named card's
    # window (`kanso.certify.plan.plan`), not the best's, so a page saying the planner always
    # counts at the best's window has a reader take that plan's count for the best's looks.
    assert "the certification window its best is certified on" not in concepts
    assert "at the window of the best it was made for" not in concepts
    assert (
        "the trial count and how many certificates the hypothesis's lineage has already made "
        "that read the certification window its subject is certified on — its best's, or the "
        "named card's where `cert run --sha` made the plan"
    ) in concepts
    assert (
        "a plan already pinned was shown those at the window of the card it was made for — "
        "the best's, or the named card's where `cert run --sha` made it"
    ) in concepts
    assert "a re-pin that drops a `derived_from` link can split the lineage" in concepts
    assert "one onto a window sharing no day with the last" in concepts
    assert "starts a new one once the subject is read there" in concepts
    for where, text, said in (
        (
            "concepts",
            concepts,
            "the count `kanso status` shows and the planner is shown is the "
            "one at the window the next certificate of the best reads",
        ),
        ("cli", cli, "the certification window the next certificate of its best reads"),
        ("CHANGELOG", changelog, "Both count at the window the next certificate of the best reads"),
    ):
        assert said in text, (where, "a carried best is counted where it is certified")
    assert "where there are any, `N hold-out look(s)`" in changelog, "the line is shown with looks"
    for text in (concepts, changelog, cli, workspace, agents):
        assert "1 − (1 − threshold) / L" not in text, "no rule splits the threshold"
    assert "**Hold-out looks are counted and shown, and they move no bar.**" in concepts
    assert "The count judges nothing." in concepts and "The count judges nothing" in changelog
    assert "a sibling certified on the same window looked at the same data" in concepts
    assert "struck on a snapshot that cannot support a claim read no window and is no look" in (
        concepts
    )
    assert "two certifications of one lineage judged at once are two looks" in concepts
    for key in Holdout.model_fields:
        assert f"`{key}`" in cli and f"`{key}`" in workspace, key
    assert "`holdout_looks`" in cli and "`inputs.looks`" in cli
    assert "leaving out any struck on a snapshot that cannot support a claim" in cli
    assert "counting one whose own window cannot be read as one that did" in cli, (
        "`kanso status` counts a look whose window cannot be read, and its row says so"
    )
    assert "hold-out look 2 of 2025-01-06..2025-05-30 by demo_mr" in concepts
    assert "demo_mr certified 9.986730 4 card(s) · 2 hold-out look(s)" in concepts
    assert "**Migration 0018**" in changelog and "`kanso migrate`" in changelog


def test_every_page_stating_the_bound_says_a_skipped_correction_judged_its_look_by_none() -> None:
    """A deflation gate the plan carries with its threshold still skips — while fewer than
    two cards behind the subject ran and acted, among other cases — and a skip passes, so
    that look was judged by no correction and adds up to one to the lineage's bound, though
    the gate's `params` still show the threshold. Each place that states the bound says so,
    and none says the threshold holds at every look unqualified, or names a plan that carried
    no correction as the only look held to none: summing each look's threshold off its
    `params` undercounts every look whose correction skipped."""
    import kanso.certify.plan as planning

    statements = {
        "concepts": prose(page("concepts.md")),
        "cli": prose(page("cli.md")),
        "AGENTS": prose((ROOT / "AGENTS.md").read_text(encoding="utf-8")),
        "CHANGELOG": prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8")),
        "skill": prose(
            (ROOT / "src" / "kanso" / "skills" / "kanso-certify" / "SKILL.md").read_text(
                encoding="utf-8"
            )
        ),
        "plan": prose(planning.__doc__ or ""),
    }
    for name, text in statements.items():
        assert "a look whose correction judged nothing" in text, name
        assert "skipped" in text, name
        for claim in (
            "held to the threshold the plan pins at every look",
            "the gate holds the threshold the plan pins at every look",
            "its own plan held it to",
            "up to one for a look judged under no correction",
            "the threshold you set at every look this plan judges.",
            "a plan that carried no correction — as one made before the hypothesis's second "
            "card is — adds up to one",
            "Each certificate keeps the threshold it was held to among its gates' `params`",
            "held to the threshold of the plan that judged it",
            "holds at every look its own plan judges",
            "holds at every look the new plan judges",
        ):
            assert claim not in text, (name, claim)
    concepts, cli = statements["concepts"], statements["cli"]
    assert "a correction that skipped records why under `skipped` with its `params` unchanged" in (
        concepts
    )
    assert "one for a correction that skipped or a plan that carried none" in concepts
    assert "read the gate's `skipped` before its threshold" in statements["skill"]
    assert "a search correction that skipped, which passes, judged that look by none" in cli
    assert (
        "under a plan that carried none, or one that skipped, which passes, as it does while "
        "fewer than two cards behind the subject ran and traded"
    ) in statements["CHANGELOG"], "the CHANGELOG's own statement of the skip, not any `skipped`"
    assert "one whose certification window cannot be read counts as one that did" in cli, (
        "a look whose window cannot be read is counted, and the planner's page says so"
    )


def test_the_cli_page_states_both_sides_of_the_paper_gate() -> None:
    monitoring = prose(section(page("cli.md"), "Monitoring"))
    assert "a short window is a fail" in monitoring
    assert "a result above the band fails exactly as one below it does" in monitoring


# -- docs/workspace.md and docs/concepts.md -------------------------------------------


def test_both_pages_say_a_lane_writes_no_log_of_its_own() -> None:
    for name in ("workspace.md", "concepts.md"):
        text = prose(page(name))
        assert "A lane writes no log of its own" in text, name
        assert "`kanso research show`" in text, name
        assert "`events` table" in text, name


def test_the_pages_say_a_prune_holds_the_daemon_off_and_copies_the_store_first() -> None:
    """A prune deletes research memory, so what makes that safe — the daemon held off, a
    whole copy first, room on the disk — and where the copy is have to be on the page."""
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso state prune")
    )
    assert "Refused (exit 2) while a daemon runs" in row
    assert "`runs/state-<instant>.db`" in row
    assert "that copy and twice what is kept" in row
    assert "`--dry-run` counts what would go and writes nothing" in row
    workspace = prose(page("workspace.md"))
    assert "runs/state-<instant>.db" in workspace
    assert "`kanso state prune` deletes the books no run can select" in workspace
    assert "until `kanso state prune` deletes them" in prose(page("concepts.md"))


def test_both_pages_say_the_run_s_base_is_never_judged() -> None:
    """A model asked about the bytes a run was handed judged a seed nobody proposed, and
    each drift it reported "rewound" a run onto the bytes it was already on."""
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso align check")
    )
    assert "The run's base is never judged" in row
    assert "Nor is the file the last check left the lane on" in row
    assert "`judged: false`" in row
    alignment = prose(section(page("concepts.md"), "Alignment"))
    assert "The run's base is never judged" in alignment
    assert "Nor is the file the last check left the lane on judged again" in alignment
    assert "`judged: false`" in alignment


def test_both_pages_say_the_judge_reads_the_rewinds_of_earlier_runs() -> None:
    """A run kept a filter an earlier run of its hypothesis had been rewound for, its judge
    shown nothing of that verdict."""
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso align check")
    )
    assert "those the hypothesis was rewound for in its earlier runs" in row
    alignment = prose(section(page("concepts.md"), "Alignment"))
    assert "A direction refused in one run is not met fresh in the next" in alignment
    assert "`same_program` and `same_thesis`" in alignment
    # a re-pin of what the syntax tree reads can lift a refusal, so it is said
    assert "`bar_resolution` or `data_requirements` the syntax tree reads" in alignment
    assert "cut to forty lines with the rest counted" in alignment
    # a drift the syntax tree finds shows no model a diff, and records `from` all the same
    assert "`from`, the bytes the run's last check left the lane on" in alignment
    assert "the diff it was shown began from" not in alignment


def test_the_pages_say_the_proposer_reads_the_rewinds_of_earlier_runs() -> None:
    """The judge alone was shown the earlier runs' rewinds, and a proposal back into one of those
    directions was carded, a trial, before a check could rewind it. The pages say what the
    proposer is now shown, how much, and in which half of its prompt."""
    row = prose(
        next(
            line for line in page("cli.md").splitlines() if line.startswith("| `kanso research run")
        )
    )
    assert "It is shown, as `rewound_in_earlier_runs`, the directions the hypothesis's" in row
    assert "one line per direction" in row
    assert "the newest ten, each once, in the prompt's cached system turn" in row
    alignment = prose(section(page("concepts.md"), "Alignment"))
    assert "**The proposer is told the directions earlier runs were refused.**" in alignment
    assert "as `rewound_in_earlier_runs`, the directions the hypothesis's earlier runs" in alignment
    assert "one line per direction, the newest ten, each once, in the cached system turn" in (
        alignment
    )
    assert "every earlier direction the judge is shown is one the proposer was told" in alignment
    assert "the judge is never shown more of them than the proposer" in alignment
    assert "the judge is shown fewer of them" not in alignment, "equal when few were refused"
    assert "the proposals of the hypothesis's later runs" in alignment
    card = prose(section(page("concepts.md"), "Card"))
    assert "The stable half also carries `rewound_in_earlier_runs`" in card


def test_the_pages_say_a_keep_is_judged_as_it_is_made_and_what_it_costs() -> None:
    """On the clock alone a drift keep was built on for up to `align_every` cards, and a keep
    followed by a spell of misses stalled unjudged, was certified and became the next run's
    base. The pages say when a check runs now, what it costs, and what is left: a run ended by
    hand, whose remedy differs by lane — `kanso align check` refuses a run a daemon lane owns,
    so no page offers it as the remedy there."""
    alignment = prose(section(page("concepts.md"), "Alignment"))
    assert "on every keep the research driver makes, as it is made; every" in alignment
    assert "**A keep is judged before it is built on.**" in alignment
    assert "the clock is the backstop" in alignment
    assert "one `align_check` call per keep the judge answers, and never more than one" in (
        alignment
    )
    assert "`kanso research run ID --cards 0` makes it and proposes nothing" in alignment
    assert "So is a keep you carded by hand in a run the driver then resumes, and it is judged" in (
        alignment
    )
    assert "so the driver puts the best back in the lane first" in alignment
    assert "A run ended by hand ends where you end it" in alignment
    assert "For a run in lane `op`, `kanso align check ID` before `kanso research end ID`" in (
        alignment
    )
    assert "For a run in a daemon lane it does not" in alignment
    batch = prose(section(page("concepts.md"), "Card"))
    assert "a turn that kept is judged once, on its kept slot" in batch
    rows = {
        name: prose(
            next(
                line for line in page("cli.md").splitlines() if line.startswith(f"| `kanso {name}")
            )
        )
        for name in ("research run", "research end", "research stop")
    }
    assert (
        "Every keep it makes — a card, or a turn's kept slot — is put to the alignment"
        in (rows["research run"])
    )
    assert (
        "A judge that cannot answer fails the command after the keep is recorded"
        in (rows["research run"])
    )
    assert "`--cards 0` judges an owed keep and proposes nothing" in rows["research run"]
    assert "on the run's best, which the driver puts back in the lane first" in rows["research run"]
    assert "becomes the next run's base unjudged" in rows["research end"]
    assert (
        "For a run in lane `op`, `kanso align check ID` first; for a run in a daemon"
        in (rows["research end"])
    )
    assert (
        "let the lane work it once (`kanso research start`) before ending it"
        in (rows["research end"])
    )
    assert "is owed, and judged when a lane next works the run" in rows["research stop"]
    cli = prose(page("cli.md"))
    assert "Every keep a run makes under the driver is checked as it is made" in cli
    workspace = prose(page("workspace.md"))
    assert "`[research] align_every` is the drift clock, and it is a backstop" in workspace
    assert "one `align_check` call per keep and never more than one per card" in workspace
    assert "for a run in a daemon lane, which `align check` refuses, the lane's own next turn" in (
        workspace
    )
    for name, text in (("concepts", alignment), ("cli", cli), ("workspace", workspace)):
        assert not re.search(r"daemon lane[^.]*`kanso align check ID` first", text), name
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "a periodic check" not in readme
    assert "| alignment | a check, on every keep the research driver makes" in readme


def test_the_pages_say_a_closed_day_is_no_hole_and_an_answer_closes_nothing() -> None:
    """A chunk edge on a weekend split a series with no session missing, and the rule that
    first joined it counted an empty answer as coverage, a trading day the source lost
    included. The pages state the rule that replaced it: the market's calendar closes a
    day, and nothing a source says does."""
    row = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso data show")
    )
    assert "so every gap holds a day the market opened" in row
    assert "it is why the gap persists, and it closes nothing" in row
    concepts = prose(section(page("concepts.md"), "Snapshot"))
    assert "A day the market was closed is not a hole" in concepts
    assert "`kanso.data.closures`" in concepts
    assert "nothing a source says closes one" in concepts
    workspace = page("workspace.md")
    assert "Coverage counts only the days a market opened" in prose(workspace)
    assert "DEMO.SIM bar 1m · 2024-01-02..2024-04-30 · 33540 rows" in workspace


def test_the_workspace_page_lists_every_section_the_parser_declares() -> None:
    toml = section(page("workspace.md"), "`kanso.toml`")
    for name in Config.model_fields:
        if name in ("kanso_version", "schema_version"):
            assert f"`{name}`" in toml, name
        elif name in ("extensions_paths", "skills_targets"):
            assert f"`[{name.split('_')[0]}]`" in toml, name
        elif name == "adapters":
            assert "`[adapters.<id>]`" in toml
        else:
            assert f"`[{name}]`" in toml, name
    for header in re.findall(r"^\[([a-z]+)\]", render_config("0.1.0"), re.M):
        assert f"`[{header}]`" in toml, header


def test_the_workspace_page_says_the_two_top_level_keys_are_read_by_nothing() -> None:
    toml = prose(section(page("workspace.md"), "`kanso.toml`"))
    assert "written by `init` and read by nothing" in toml
    assert "`PRAGMA user_version`" in toml


def test_the_workspace_page_states_the_currency_check_as_the_account_currency() -> None:
    assert "it is the account currency that `kanso hyp validate` checks" in prose(
        page("workspace.md")
    )
    refusals = section(page("workspace.md"), "What the workspace refuses")
    assert "different account currencies" in refusals


def test_the_pages_state_the_settlement_check_and_the_fee_rate_refusal() -> None:
    """Both refusals landed with the perpetual, and the pages that stated the first's absence
    say what it refuses now."""
    workspace = prose(page("workspace.md"))
    assert "An instrument's own quote currency is not compared" not in workspace
    assert "settles in a currency other than its venue's account currency" in workspace
    assert "a non-zero `maker_fee` or `taker_fee`" in workspace
    doctor = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso doctor")
    )
    assert "non-zero maker or taker rate" in doctor


def test_the_concepts_page_says_what_a_perpetual_is_not_yet() -> None:
    concepts = prose(page("concepts.md"))
    assert "**A perpetual is a linear contract" in concepts
    assert "neither margin nor liquidation is simulated" in concepts


def test_the_concepts_page_states_how_funding_is_booked() -> None:
    """What is booked, when, the sign, the tie, where it lands, what the cost gates ignore
    and what the node lacks: each is a claim the funding suite checks."""
    concepts = prose(page("concepts.md"))
    assert "**A perpetual's funding is booked once, by the runner, beside every other cost.**" in (
        concepts
    )
    assert "`qty x mark x multiplier x rate` out of cash" in concepts
    assert "A long pays a positive rate and a short receives it" in concepts
    assert "of several prints at the instant, the greatest" in concepts
    assert "every fill stamped before the instant and no fill stamped at it" in concepts
    assert "deliberately not the `<=` rule" in concepts
    assert "an order placed in answer to the settlement changes nothing it settled" in concepts
    assert "inside the return and the equity of the period" in concepts
    assert "Its `pnl_net` is net of that and its `cost` is not" in concepts
    assert "leave funding exactly as it was booked" in concepts
    assert "fetched by the OKX package's `okx_funding` loader" in concepts


def test_the_workspace_page_states_the_funding_contract_and_its_refusal() -> None:
    """The type, its file columns, the realised-not-predicted rule, the validation refusal
    and the booking, each where an operator loading a perpetual reads."""
    from kanso.data.loaders.csv_parquet import columns_for
    from kanso.hyp.validate import FUNDING

    workspace = prose(page("workspace.md"))
    assert "**A perpetual's funding is data it requires.**" in workspace
    assert f"lists `{FUNDING}` in `data_requirements`" in workspace
    assert "remedy: add funding to data_requirements and load its realised funding history" in (
        workspace
    )
    assert "The rate is the **realised** rate of the period that just settled" in workspace
    required, optional = columns_for(FUNDING)
    assert required == ("ts_event", "rate") and optional == ("ts_init", "instrument_id")
    assert "A file maps `ts_event` and `rate`, and `instrument_id` where it holds one" in (
        workspace
    )
    assert "**The runner books each settlement once**" in workspace
    assert "`funding` is required of a hypothesis and asked of its perpetuals alone" in workspace
    assert "does not span the research and certification windows" in workspace
    refusals = section(page("workspace.md"), "What the workspace refuses")
    assert "does not list `funding`" in refusals
    concepts = prose(page("concepts.md"))
    assert "a held perpetual pays nothing past the last settlement loaded" in concepts


def test_the_pages_say_a_certification_groups_a_wrapped_custom_point_by_its_payload() -> None:
    """A custom point read back from the catalog travels inside `CustomData`; the pages say
    every in-process reader groups it by the type inside."""
    extensions = prose(page("extensions.md"))
    assert "travels inside the engine's `CustomData` wrapper" in extensions
    assert "a certification's evidence gates among it" in extensions


def test_the_pages_say_the_venue_is_settled_at_a_marker_as_the_research_path_settles() -> None:
    """A command that came due by a held point lands before the marker hands that point to
    the author on both code paths; the concepts page says where, and the workspace page says it
    under `costs.latency_ms`."""
    concepts = prose(section(page("concepts.md"), "Delivery"))
    assert "The simulated venue is settled where the research path settles it." in concepts
    assert "now settle at each marker, above the sleeve" in concepts
    assert "A change to the book also stamps `data_time`" in concepts
    workspace = prose(page("workspace.md"))
    assert "the command lands before the sleeve's handler for it on both code paths" in workspace


def test_the_concepts_page_reads_a_bar_s_session_as_the_clock_reads_it() -> None:
    """The minutes the page gives for the bars stamped 09:30, 09:31 and 16:00, and for a daily
    bar stamped at the next midnight, are the clock's in winter and in summer, and the page
    says a strategy that binds the name is refused."""
    concepts = prose(section(page("concepts.md"), "Delivery"))
    stated = (
        ((9, 30), "the bar stamped 09:30 is the pre-market's last, minute 569", ("pre", 569)),
        ((9, 31), "the one stamped 09:31 is the first regular bar, minute 570", ("rth", 570)),
        ((16, 0), "the one stamped 16:00 is the last regular bar, minute 959", ("rth", 959)),
    )
    for day in (date(2024, 1, 2), date(2024, 7, 2)):
        for (hour, minute), said, (segment, of_day) in stated:
            assert said in concepts
            stamp = int(datetime.combine(day, time(hour, minute), NEW_YORK).timestamp()) * 10**9
            assert session_of(stamp) == (segment, day, of_day)
        midnight = (
            int(datetime.combine(day + timedelta(days=1), time(), NEW_YORK).timestamp()) * 10**9
        )
        assert session_of(midnight) == ("overnight", day, 1439)
    assert "a daily bar stamped at the next New York midnight as minute 1439" in concepts
    assert "is refused by `strategy_integrity` once its workspace runs a kanso" in concepts


def ny(day: date, hour: int, minute: int) -> int:
    """A New York wall-clock reading, in nanoseconds since the epoch."""
    return int(datetime.combine(day, time(hour, minute), NEW_YORK).timestamp()) * 10**9


def test_the_pages_say_where_a_bar_s_session_and_the_book_s_hours_part() -> None:
    """A sleeve reads the minute a bar covers and the book the instant it places an entry, so
    the two part at the bars stamped 09:30 and 16:00; and a close published after its 16:00
    reference time reads the minute it describes while its orders go in after it. The page
    says so, the release note says what the book does with an entry sent on the second — it
    refuses it — the clock reads so, and `test_shared_book.py` holds the book to it."""
    concepts = prose(section(page("concepts.md"), "Delivery"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert "that is the last minute the bar covers, whatever its size" in concepts
    for stated in (concepts, changelog):
        assert (
            "an entry sent on the bar stamped 09:30, which a sleeve reads as `pre`, is placed in "
            "regular hours, and one sent on the bar stamped 16:00, which it reads as `rth`, is "
            "placed outside them and refused there while the book's leverage outside regular "
            "hours is unset (`outside_rth_unset`)"
        ) in stated
    assert (
        "a close stamped 16:00 and published at 16:15 reads `rth`, minute 959, and an order "
        "sent on it goes in during the post-market"
    ) in concepts
    assert "it reads its host's as `session_of(ctx.ts_event)`" in concepts
    for day in (date(2024, 1, 2), date(2024, 7, 2)):
        assert session_of(ny(day, 9, 30))[::2] == ("pre", 569)
        assert segment_of(ny(day, 9, 30)) == ("rth", day)
        assert session_of(ny(day, 16, 0))[::2] == ("rth", 959)
        assert segment_of(ny(day, 16, 0)) == ("post", day)
        assert segment_of(ny(day, 16, 15)) == ("post", day)
        assert session_of(ny(day, 10, 0))[::2] == ("rth", 599)

    clock_doc = prose(clock.__doc__ or "")
    assert "the ledger places an entry sent on the first in regular hours" in clock_doc
    assert "refuses one sent on the second as outside them" in clock_doc


def test_the_workspace_page_names_the_session_among_a_sleeve_s_readers() -> None:
    """An operator writing a seed `strategy.py` from the workspace page learns the base hands
    it the session, and that the name is the base's."""
    hypotheses = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert "`self.session` is New York time for the point being handled" in hypotheses
    assert "of one-minute bars the one stamped 09:31 is the first regular bar" in hypotheses
    assert "`session` is a name the base owns" in hypotheses
    day = date(2024, 1, 2)
    assert session_of(ny(day, 9, 31))[::2] == ("rth", 570)


ZONE: Final = '`splits.ZoneInfo("America/New_York")`'
CONVERTED: Final = '`unix_nanos_to_dt(self.data_time).tz_convert("America/New_York")`'
SEGMENT: Final = '`Session.segment = property(lambda self: "rth")`'


def test_the_clock_and_the_concepts_page_state_what_a_strategy_can_still_reach() -> None:
    """The clock and the concepts page say a strategy is handed New York time as values, and
    state the routes past them the integrity scan admits: the zone's class through `splits`,
    New York's clock through a timestamp the engine converts, the machine's clock through
    `datetime`, and a store on what its import binds, which changes what every sleeve beside
    it is handed. Each route is a source the scan returns no problem for, beside the
    `zoneinfo` import it refuses, so the pages change the day the scan closes one."""
    from kanso.criteria.integrity import scan

    said = prose(clock.__doc__ or "")
    for spelling in (ZONE, CONVERTED, SEGMENT):
        assert spelling in said, spelling
    assert "a store on `kanso.nautilus.strategy.session_of` or on `Session`" in said
    delivery = prose(section(page("concepts.md"), "Delivery"))
    assert ZONE in delivery and CONVERTED in delivery
    embargo = prose(section(page("concepts.md"), "The embargo"))
    assert "`datetime.datetime.now()`, `datetime.datetime.utcnow()` and" in embargo
    assert "Nor does the gate refuse a store on what a strategy imports" in embargo
    assert "`harness.session_of = …` on `kanso.nautilus.strategy`" in embargo
    routes = (
        "from kanso.nautilus.strategy import splits\n\n"
        'ZONE = splits.ZoneInfo("America/New_York")\n',
        "from nautilus_trader.core.datetime import unix_nanos_to_dt\n\n\n"
        "def read(self):\n"
        '    return unix_nanos_to_dt(self.data_time).tz_convert("America/New_York")\n',
        "import datetime\n\nNOW = datetime.datetime.now()\n",
        "import kanso.nautilus.strategy as harness\n\nharness.session_of = None\n",
        "from kanso.nautilus.strategy import Session\n\n"
        'Session.segment = property(lambda self: "rth")\n',
    )
    for route in routes:
        assert scan(route) == [], route
    assert scan("import zoneinfo\n") != []


def test_the_pages_say_nothing_sent_in_a_stopped_week_takes_the_sleeve_past_flat() -> None:
    """A stopped week holds every order `submit_exit` did not size to what is left to close,
    counting every exit still working, resting ones included, drops one sized in the quote's
    currency and every modify asking more than the least the order holds or has been asked to
    hold, and reads an order at no less than the most its modifies asked until it closes
    (`tests/nautilus/strategy/test_period_target.py`). The workspace page, the strategy base,
    the release note and the program template say so, none of them says a resting exit is read
    as an exit whatever else is on its way, that a modify is dropped only past what is left, or
    that only a growth against the order's last answer is, and the workspace page states the
    route `submit_exit` keeps outside a stopped week."""
    from kanso.nautilus import strategy

    workspace = prose(page("workspace.md"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    template = prose((ROOT / "src" / "kanso" / "templates" / "program.md").read_text("utf-8"))
    assert "So nothing the sleeve sends in a stopped week takes it past flat." in workspace
    assert "into a short smaller than the long or larger" in workspace
    assert "is read as an exit whatever else is on its way" not in workspace
    assert "So nothing the sleeve sends while stopped can take it past flat" in prose(
        strategy.__doc__ or ""
    )
    assert "so nothing sent in a stopped week takes the sleeve past flat" in changelog
    assert "an order built by hand that opens never sent" not in changelog
    assert "is sent only where it closes no more than you hold" in template
    assert "never when it is sized in the quote's currency" in template
    assert "asks more than the least the order holds or has been asked to hold is dropped" in (
        template
    )
    for text in (workspace, prose(strategy.__doc__ or ""), changelog):
        assert "more than the least" in text
        assert "holds or has been asked to hold" in text
        assert "at no less than the most any" in text
        assert "grows an order is dropped whatever it grows it by" not in text
        assert "by more than is left is dropped" not in text
    assert "at the most it could close" in workspace
    assert "sized in the quote's currency (`quote_quantity`)" in workspace
    assert "is sized against the smaller order, and the two can sell past flat" in workspace
    assert "A stopped week reads such an order at the most any modify kanso sent of it asked" in (
        workspace
    )


def test_the_pages_say_a_stage_restart_resumes_the_week() -> None:
    """A stage restart reads the week the strategy's newest window left open and resumes it
    (`tests/portfolio/test_stage_run.py`): the workspace page and the Stages section say so, and
    no page still says a window opens with no stopped week or is seeded with nothing."""
    workspace = prose(page("workspace.md"))
    stages = prose(section(page("concepts.md"), "Stages"))
    assert "the week carries across the restart" in workspace
    assert "one that had made 600 of a 1,000 bp target stops at 400 more" in workspace
    assert "A week that had stopped stays stopped" in workspace
    assert "seeded on a restart with the week its strategy's newest window on that stage" in stages
    assert "a new version that replaces one on the stage" in workspace
    assert "resumes it when it resumes trading inside that week" in workspace
    assert "an entry sent from `on_start` among them" in workspace
    assert "an order sent from `on_start` is held to it too" in stages
    assert "resumes it when its own first point falls in" not in workspace
    assert "resumes when its first point falls in it" not in stages
    assert "does not carry to the other at a promotion or a demotion" in workspace
    assert "The week keeps its bounds as it keeps its threshold" in workspace
    assert "with another `opens` leaves a week struck under the old reading in force" in workspace
    assert "the new reading's week holds the stop, whichever way the reading moved" in workspace
    assert "so the `stops` line counts two weeks over the span they share" in workspace
    assert "falls later in the week than the old" not in workspace
    assert "a week the target had stopped stays stopped" in stages
    for text in (workspace, stages):
        assert "opens flat at the capital with no stopped week" not in text
        assert "seeded with nothing" not in text


def test_the_pages_say_the_fill_path_replays_the_runner_s_splits_and_holdings() -> None:
    """A run records the splits its venue applied, and the fill path replays them and sets
    every position to the runner's holdings at each end (`tests/criteria/test_gates.py`,
    `tests/nautilus/backtest/test_splits.py`): the gate row, the measurement and the
    `research show` row say so."""
    gates = prose(section(page("concepts.md"), "What a card must satisfy"))
    concepts = prose(page("concepts.md"))
    assert "each split the venue applied to a held position is replayed" in gates
    assert "every position is replaced by what the runner held there" in gates
    assert "under zero where that was" in gates
    assert "its path holds a split's lost shares until the next end" in gates
    assert "A run whose venue applied a split to a position it held keeps each as" in concepts
    assert "the ratio of the split the venue's event names" in concepts
    assert "how many (`fills_before`), which come first among them in `fills`" in concepts
    assert "after the fills of its name the venue matched before it there" in gates
    assert "and `fills_before` where the venue matched some of that instant's fills" in (
        prose(page("cli.md"))
    )
    assert "says so (`below_zero`), since its notional is an absolute" in concepts
    cli = prose(page("cli.md"))
    assert "`adjustments` — `ts_ns`, `instrument_id`, `qty`, `paid` and `ratio` each" in cli
    assert "a holding in `held` whose mark was under zero carrying `below_zero: true`" in cli


def test_the_pages_say_a_period_is_read_in_the_shares_held_at_its_end() -> None:
    """The runner restates a split name's prices into the era in force at each period end
    (`tests/nautilus/backtest/test_split_basis.py`): the gate row and the workspace page say
    so; the concepts page states what still reads a split name's price in the old count — the
    stage's end-of-window book, the quote a fill is read against, two gates, a trade's ledger
    and the two code paths under a latency — and the workspace page that the key plays no part
    in it."""
    gates = prose(section(page("concepts.md"), "What a card must satisfy"))
    concepts = prose(page("concepts.md"))
    workspace = prose(page("workspace.md"))
    assert "read in the shares held at the end, so a low printed before a split" in gates
    assert "the runner marks it the same way at a period end" in concepts
    actions = prose(section(page("concepts.md"), "Corporate actions"))
    assert "**A period is read in the shares held at its end.**" in actions
    assert "printed past the split's instant reaches it" in actions
    assert "at the instant that point was published, and the runner books the split" in actions
    assert "read off the stage's or the book's feed, not their own" in actions
    assert "a point the node never released was never handed to the venue" in actions
    assert "The runner reads a period in the shares held at its end." in workspace
    assert "a stage-mate's or another member's — at the instant that point was published" in (
        workspace
    )
    assert "an eve's daily bar published after the midnight it is stamped at" in workspace
    assert "a point a halt left unreleased was never handed to the venue" in workspace
    assert "read in the shares held at the end, so a price printed before a split" in workspace
    assert "`corporate_actions` plays no part in it, and in nothing else at run time" in workspace
    assert "values the restated shares at the old count's price" in actions
    for still in (
        "is compared with a quote in the old count",
        "count a position from its fills alone",
        "match each split adjustment to the latest split of its name effective at or before",
        "land a command due at an instant at different points",
    ):
        assert still in concepts, still


def test_the_pages_say_a_record_kept_for_a_split_alone_keeps_no_point() -> None:
    """A record a run keeps for a split alone is heard on the bus and loads no venue half
    (`Struck.points`; `tests/nautilus/backtest/test_split_basis.py`), so it keeps no point and
    no fill's priced instant. `_refuse_members`, `execute_book` and `sandbox.attach` once said
    a book's venues and a stage's kept each name's last point in it wherever a split was
    declared."""
    from kanso.nautilus import book, sandbox

    refused = prose(book._refuse_members.__doc__ or "")
    runner = prose(book.execute_book.__doc__ or "")
    attach = prose(sandbox.attach.__doc__ or "")
    assert "keeps that record only where a split is declared" not in refused
    assert "then only the order its bus carried the fills and the splits in" in refused
    assert "with no point and no fill's priced instant (`Struck.points`)" in refused
    assert "venues keep wherever a split is declared" not in runner
    assert "hears on its bus alone" in runner
    assert "it keeps no point and no fill's priced instant (`Struck.points`)" in runner
    assert "given `struck`, keeping each name's last point" not in attach
    assert "where the record keeps points (`Struck.points`" in attach
    assert "A record kept for a split alone keeps no point." in attach


def test_the_restart_seed_is_said_as_it_is_read() -> None:
    """The seed is the week the newest window that had one open left (`records.target_seed`),
    a newer idle window passed over (`tests/portfolio/test_records.py`), where several
    docstrings once said the strategy's last window; and a week a halt ended marks each name at
    the last price the sleeve was handed of it, a fill struck after that price included
    (`tests/portfolio/test_stage_run.py`), where `_target_record` once said a fill handed no
    price after was marked at its own."""
    from kanso.criteria import integrity
    from kanso.nautilus import backtest, cross_section, node, strategy

    sources = {
        "RunRequest": prose(backtest.RunRequest.__doc__ or ""),
        "Placement.target_seed": prose(
            inspect.getsource(node.Placement).split("target_seed:")[1].split("@property")[0]
        ),
        "cross_section.target": prose(cross_section.target.__doc__ or ""),
        "DENIED_TARGET": prose(
            inspect.getsource(integrity).split("\nDENIED_TARGET: Final")[1].split('"""')[1]
        ),
        "strategy": prose(strategy.__doc__ or ""),
        "_target_resume": prose(strategy.KansoStrategy._target_resume.__doc__ or ""),
    }
    for name, text in sources.items():
        assert "last window on the stage" not in text, name
        assert "the last window of the same strategy" not in text, name
        assert "newest window" in text, name
    halted = prose(strategy.KansoStrategy._target_record.__doc__ or "")
    assert "at the fill's own" not in halted
    assert "a fill struck after that price at that price" in halted
    assert "at all at its own split-aware cost" in halted


SCANS = frozenset({"check", "clashes", "scan"})
"""What `kanso.criteria.integrity` scans a strategy's bytes with."""


def imports_a_scan(node: ast.AST) -> bool:
    """Whether the node imports the integrity module, or a scan from it."""
    if isinstance(node, ast.Import):
        return any(alias.name == "kanso.criteria.integrity" for alias in node.names)
    if not isinstance(node, ast.ImportFrom):
        return False
    names = {alias.name for alias in node.names}
    return "integrity" in names or (
        (node.module or "").endswith("integrity") and bool(SCANS & names)
    )


def scanning() -> tuple[set[str], set[str]]:
    """The modules of the package that import a scan of a strategy's bytes, and those that
    hand the `strategy_integrity` gate a lane directory, without which it skips."""
    package = ROOT / "src"
    imports: set[str] = set()
    lanes: set[str] = set()
    for path in sorted((package / "kanso").rglob("*.py")):
        parts = path.relative_to(package).with_suffix("").parts
        module = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if imports_a_scan(node):
                imports.add(module)
            elif isinstance(node, ast.Call) and any(
                keyword.arg == "lane_dir" for keyword in node.keywords
            ):
                lanes.add(module)
    return imports, lanes


def test_the_pages_name_every_step_that_runs_older_stored_bytes_unscanned() -> None:
    """Of a card's or a version's stored bytes, only the baseline a research run begins from is
    scanned again: the scans are imported by the research loop, by the `strategy_integrity`
    gate — which skips without a lane directory, and only the research loop hands it one — by
    the two commands that read the workspace's own files, by exploration, which scans an
    answer's seed before it runs as the parent's card and refuses bytes the workspace already
    stores, so it runs none of them, and by a sleeve book's card, which scans every member's
    stored bytes again as the book's `strategy_integrity` and runs none of them either. So
    certification — a book's included, which runs its members as stored — composition, a
    deploy's measurement, a replay, a stage and a construct's research on its host run them as
    stored. The concepts page and the release note name each of those steps, what bytes made
    before `session` was the base's do there, and the way back: `kanso research end` first
    while a run is active, and `--from-workspace`, which clears the hypothesis's `best`. They
    say research meets the raise where the scan does not read the binding, as
    `tests/research/test_loop.py` shows it does."""
    imports, lanes = scanning()
    assert imports == {
        "kanso.cli.doctor",
        "kanso.criteria.gates",
        "kanso.hyp.validate",
        "kanso.research.book",
        "kanso.research.explore",
        "kanso.research.loop",
    }
    assert lanes == {"kanso.research.loop"}

    concepts = prose(section(page("concepts.md"), "Delivery"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert "kanso scans again only those a research run begins from, at its baseline" in concepts
    assert (
        "Every other step runs them as they were stored: certification (`kanso cert run`), "
        "composition (`kanso strat compose`, and the one that follows a passing certificate), "
        "the measurement a deploy, a promotion or a demotion makes again of a version at another "
        "share, a replay, a stage, and the research of a construct attached to a version, which "
        "runs the host's bytes beside its own"
    ) in concepts
    assert (
        "or in a class before `KansoStrategy` in its method resolution order, such as a mixin "
        "listed before it — keeps its own"
    ) in concepts
    assert "one in a mixin listed after `KansoStrategy` included, raises at that assignment" in (
        concepts
    )
    assert (
        "ends its run if one is active (`kanso research end ID`), renames the name in "
        "`hypotheses/<id>/strategy.py`, and begins again with `kanso research begin ID "
        "--from-workspace`, which starts from that file and clears the hypothesis's `best`"
    ) in concepts
    assert "(`kanso strat retire STRATEGY@V`)" in concepts
    assert (
        "kanso scans again only those a research run begins from; certification, composition, "
        "the measurement a deploy, a promotion or a demotion makes again at another share, a "
        "replay, a stage and the research of a construct attached to a version run them as stored"
    ) in changelog
    assert (
        "end its run if one is active (`kanso research end ID`), rename the name in "
        "`hypotheses/<id>/strategy.py` and begin again with `kanso research begin ID "
        "--from-workspace`, which also clears its `best`; retire such a version with "
        "`kanso strat retire STRATEGY@V`"
    ) in changelog
    assert "Certification, a replay and a stage run" not in concepts + changelog
    assert "never meets that raise" not in concepts
    assert "refused at its baseline's scan instead" not in changelog
    assert (
        "A sleeve's research meets that raise only where the scan does not read the binding"
    ) in concepts
    assert (
        "one that assigns it another way, through another name for `self` say, raises at its "
        "baseline, which refuses the run naming the error"
    ) in concepts
    assert (
        "a sleeve's research is refused at its baseline instead: by the scan, naming the name, "
        "where the best binds it as `self.session = …` or in a class body, and by the raise "
        "where it assigns it another way"
    ) in changelog


def test_the_pages_say_kanso_checks_each_name_s_book_itself_of_every_point() -> None:
    """The engine's check that a level-two venue holds each name's book counts one point of
    each batch it is handed, and refused a quiet name with its book on every day; the
    workspace page says kanso makes that check itself, the concepts page names the window
    of two names every chunking is held to, and the engine fact is one `doctor` re-checks."""
    from kanso.nautilus import facts

    workspace = prose(page("workspace.md"))
    assert (
        "neither is a name whose changes all follow another name's in what the engine is handed"
        in workspace
    )
    assert "so kanso makes the check itself, of every point, and the engine's is off" in workspace
    concepts = prose(section(page("concepts.md"), "Card"))
    assert "and of two whose quieter one's book changes always follow the other's" in concepts
    assert any(
        "counts only the first point of each validated add_data call" in claim
        for claim, _ in facts.claims()
    )


def test_the_pages_say_a_day_s_volume_is_struck_with_the_instrument_s_multiplier() -> None:
    """A bar counts the instrument's unit and a fill is `qty x px x multiplier`; the pages
    say the capacity gate reads a day's volume in the same unit."""
    concepts = prose(page("concepts.md"))
    assert "The volume a certification holds a day's fills to is the same product." in concepts
    assert (
        "`capacity_vs_adv` reads each day's volume as `volume x close x multiplier` of the "
        "resolved definition the window was run with"
    ) in concepts
    assert "contracts against contracts, never contracts against the coins inside them" in concepts
    cert_run = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso cert run")
    )
    assert "each day's volume struck as `volume x close x multiplier`" in cert_run


def test_the_pages_state_the_venue_model_s_precedence_and_its_five_origins() -> None:
    """`[research]` is a layer between the defaults and the broker, a restated default is
    not one, and the code must be one the engine registers."""
    research = prose(page("workspace.md"))
    assert "then these two `[research]` keys, then the broker's declaration" in research
    assert "a broker's declared currency still wins over `[research] currency`" in research
    assert "is not a layer and leaves the origin at `default`" in research
    assert "The code must be one the engine registers" in research
    origins = "`default`, `config`, `broker`, `venue_override` or `hypothesis`"
    assert origins in research
    assert "`config` (`[research]` in `kanso.toml`)" in prose(page("concepts.md"))
    refusals = section(page("workspace.md"), "What the workspace refuses")
    assert "an account currency the engine does not register" in refusals
    validate = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso hyp validate")
    )
    assert "an account currency the engine registers" in validate


def test_the_workspace_page_says_which_refuses_a_config_s_own_bar_size_and_where() -> None:
    """The page said `strategy_integrity` discards a `Config` binding `bar_resolution` however it
    does it, while the scan reads a top-level class's body alone: a class under an `if`, one off
    a base under another name or off `KansoStrategy.config_cls`, and one `type()` builds passed
    it, and the default stood on a stage. The runner refuses the default where it builds the
    class, and the page says which refuses what and where, with the card's refusal as raised."""
    text = prose(page("workspace.md"))
    sized = type(
        "Config",
        (KansoConfig,),
        {"__annotations__": {"bar_resolution": "str | None"}, "bar_resolution": "5m"},
    )
    with pytest.raises(ValidationError) as refused:
        refuse_own_bar_resolution(sized, "strategy.py", "demo_mr")

    assert "The runner refuses such a class wherever it builds it, whatever made it" in text
    shown = "`strategy.py: Config gives bar_resolution a default of '5m', …`"
    assert f"in a card's child, where the card fails with {shown}" in text
    assert refused.value.message.startswith(shown.strip("`…"))
    begun = "`kanso research begin ID --from-workspace`"
    assert f"and begin from that file with {begun}" in text
    assert begun.replace("ID", "demo_mr") in (refused.value.remedy or "")
    assert (
        "where `strat compose` writes a version's manifest; where `portfolio deploy` loads a "
        "manifest an earlier kanso wrote; where such a version is replayed, on either path, "
        "or its expectation struck again at another capital; and where a construct attached to "
        "such a version is carded, certified or replayed, since the sleeve under it is that "
        "version's — those four naming the generated module, with the remedy to research from "
        "the file of the hypothesis the version was certified from, the host's under a "
        "construct" in text
    )
    assert "with the line and the remedy to rename the field; it reads no other class" in text


def test_the_workspace_page_states_the_fixed_spread_a_bar_only_hypothesis_needs() -> None:
    text = page("workspace.md")
    assert "`costs.fixed_bps`" in text
    assert "`fixed_bps`" in section(text, "What the workspace refuses")


def test_the_workspace_page_says_an_exit_counts_the_exits_still_working() -> None:
    """`submit_exit` sizes against what the working exits leave, a cancel in flight among
    them under a latency (`tests/nautilus/backtest/test_exit_flat.py`)."""
    text = prose(page("workspace.md"))
    assert "An exit never goes past flat, counting the exits still working." in text
    assert "Under a stated latency a cancel is not instant" in text
    assert "What the cancel in flight held back is owed, not dropped" in text
    assert "With no latency stated, an exit at market is never held back by a resting one" in text
    assert "A cancel on that side takes back only an owed exit that has a price" in text
    assert "An order the engine's order emulator holds" in text
    assert "`cancel_orders` cancels it on its own, through the emulator" in text


def test_the_pages_say_the_balance_at_quote_is_the_mid_and_read_by_no_part_of_kanso() -> None:
    """`balance_at_quote` marks at the quote's mid and, without a valid quote, at the last trade
    or bar close; only a strategy reads it; a read of it books what a read of `balance` books
    (`tests/replay/test_quote_mark.py`, `tests/nautilus/strategy/test_quote_mark.py`)."""
    workspace = prose(page("workspace.md"))
    assert (
        "`self.balance_at_quote` is that balance with each open position marked at the mid of"
        " its name's last quote instead of its last print"
    ) in workspace
    assert (
        "is marked at its last trade or bar close and never at an invalid quote's mid"
    ) in workspace
    assert "nothing kanso sizes or measures reads it" in workspace
    assert (
        "A read books the fills the venue has made since the last read, as a read of `balance`"
        " does, and nothing else"
    ) in workspace
    concepts = prose(page("concepts.md"))
    assert "**A strategy's own limits can be read at the quote.**" in concepts
    assert "is marked at its last trade or bar close, never at that quote's mid" in concepts
    assert "Nothing kanso sizes, reserves or measures reads it" in concepts


def test_the_research_template_says_an_exit_can_return_none_while_exits_are_working() -> None:
    """The loop model writes `strategy.py` from `program.md`, so it is told what the docs say:
    `submit_exit` returns `None` while working exits cover it, and a cancel is not instant."""
    text = prose((ROOT / "src" / "kanso" / "templates" / "program.md").read_text())
    assert "An exit never goes past flat, counting the exits still working" in text
    assert "Under a latency a cancel is not instant" in text


def test_the_workspace_page_says_a_stage_speed_paces_nothing_in_this_version() -> None:
    assert "it paces nothing" in prose(section(page("workspace.md"), "`portfolio.yaml`"))


def test_the_wait_the_workspace_page_states_is_the_one_the_client_waits() -> None:
    """The page tells an operator what their own shim's timeout has to stay under."""
    models = prose(section(page("workspace.md"), "`models.yaml`"))
    stated = re.search(r"waits \*\*(\w+) minutes\*\*", models)
    assert stated is not None
    assert spelled(stated.group(1)) * 60 == REQUEST_TIMEOUT_S


def test_the_pages_say_a_run_asks_no_vendor_about_what_the_store_holds() -> None:
    """Five lanes beginning together each asked the reference for every instrument, and the
    exchange throttled four of them out of their runs; the pages say a run reads the store."""
    instruments = prose(section(page("workspace.md"), "`instruments.yaml`"))
    assert "A run asks the reference adapter nothing about an instrument the store holds." in (
        instruments
    )
    assert "`hyp validate` and `hyp add` build the definition in memory to check it" in (
        instruments
    )
    snapshot = prose(section(page("concepts.md"), "Snapshot"))
    assert "a run asks no reference adapter about an instrument its snapshot pins" in snapshot


def test_the_throttle_wait_the_adapters_page_states_is_the_one_the_client_waits() -> None:
    """The reference and the public history wait out a throttle through one client."""
    waits = [f"{PAUSE_S * attempt:g}" for attempt in range(1, RETRIES)]
    stated = f"is asked again after {', '.join(waits[:-1])} and {waits[-1]} seconds"
    okx = prose(section(page("adapters.md"), "The OKX adapter"))
    assert okx.count(stated) == 2
    fifth = re.search(r"does not lift by the (\w+) attempt", okx)
    assert fifth is not None
    assert _ORDINALS.index(fifth.group(1)) + 1 == RETRIES


_ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth")


def test_the_lane_memory_floor_the_workspace_page_states_is_the_one_the_package_clamps_to() -> None:
    """The page tells an operator what a small `[env] mem_per_lane_gb` is read as."""
    envelope = prose(section(page("workspace.md"), "`envelope.yaml`"))
    stated = re.search(r"figure under ([\d.]+) GB", envelope)
    assert stated is not None
    assert float(stated.group(1)) == MIN_DECLARED_MEM_PER_LANE_GB


def test_the_who_writes_what_table_lists_the_mock_script() -> None:
    table = section(page("workspace.md"), "Who writes what")
    assert "| `mock/responses.yaml` | `init --demo` |" in table


def test_the_concepts_page_states_both_sides_of_the_paper_gate() -> None:
    promotion = prose(section(page("concepts.md"), "Promotion and demotion"))
    assert "a shorter window is a `fail`, not a skip" in promotion
    assert "above the band as much a fail as below it" in promotion


def test_the_pages_state_the_band_a_paper_window_is_judged_by_and_its_coverage() -> None:
    """The band is a prediction band for the paper window, and what its evidence records is
    what the gate records; the bootstrap's three statistics are the ones it names."""
    from kanso.criteria.band import COVERAGE, SHARPE_FOLD
    from kanso.criteria.gates import CONTRIBUTION_BAND, EDGE_BAND, SHARPE_BAND
    from kanso.criteria.gates.paper_forward import gate
    from tests.monitor.builders import gate_context, stage_record

    promotion = prose(section(page("concepts.md"), "Promotion and demotion"))
    assert "expected ± 1.645 × √(se² + se² × N × Σ w(m_k) / K²)" in promotion
    assert SHARPE_FOLD == 4 and "fewer than four periods strikes no band" in promotion
    assert "Its coverage is nominal" in promotion
    assert "whatever the window's length" not in promotion
    monitoring = prose(section(page("cli.md"), "Monitoring"))
    evidence = gate.evaluate(
        gate_context(params={"min_duration": "5d", "horizon_mult": 5.0}, record=stage_record())
    ).evidence
    for key in ("expected", "band", "coverage", "n_periods", "fold_periods", "fold_minimum"):
        assert key in evidence and f"`{key}`" in monitoring, key
    assert evidence["coverage"] == COVERAGE == 0.9 and "nominally nine times" in monitoring
    assert "`floor_of: ci90`" in monitoring
    certification = prose(
        section(page("concepts.md"), "Certification, the plan and the certificate")
    )
    for name in (CONTRIBUTION_BAND, EDGE_BAND, SHARPE_BAND):
        assert f"(`{name}`" in certification, name


def test_the_pages_state_the_forward_check_and_every_key_its_evidence_records() -> None:
    """The forward check fails until it can judge, never skips, and the monitoring section
    names every key its evidence carries, from the gate's own output."""
    from kanso.criteria.gates.forward_holdout import gate
    from tests.monitor.builders import gate_context, stage_record

    promotion = prose(section(page("concepts.md"), "Promotion and demotion"))
    assert "The forward window is an extra check, never a replacement." in promotion
    assert "Before that the gate **fails** — it does not skip" in promotion
    monitoring = prose(section(page("cli.md"), "Monitoring"))
    evidence = gate.evaluate(
        gate_context(params={"resolve": 1.0, "min_fraction": 0.0}, record=stage_record())
    ).evidence
    for key in set(evidence) - {"objective", "expected", "resolve", "min_fraction"}:
        assert f"`{key}`" in monitoring, key


def test_the_pages_say_what_the_forward_check_reads_and_what_it_leaves_promotable() -> None:
    """The monitor joins every window a version closed on a stage (`kanso.monitor.realised`),
    so a redeploy restarts nothing the paper gates read, and `paper_forward`'s library text,
    which the planner reads, says a redeploy keeps that window and claims no more, so no page
    says it says otherwise; a pass marks and never unmarks, so a version marked before the
    gate existed stays `promotable`; both paper gates are required; and the demo's `cert plan`
    and `inbox` transcripts carry what this kanso prints for them."""
    from kanso.criteria import catalogue as toolbox

    concepts, cli = page("concepts.md"), page("cli.md")
    promotion = prose(section(concepts, "Promotion and demotion"))
    monitoring = prose(section(cli, "Monitoring"))
    promote = prose(next(line for line in cli.splitlines() if line.startswith("| `kanso promote")))
    told = toolbox()["paper_forward"].meaningful_when

    for text in (promotion, monitoring):
        assert "a redeploy adds a window and restarts nothing" in text
        assert "a redeploy restarts it" not in text
        assert "says otherwise" not in text
    assert told is not None and "a redeploy keeps that window" in told
    assert "restarts nothing" not in told
    assert "a redeploy restarts it" not in told
    assert "every plan carries two, both required: `paper_forward` and `forward_holdout`" in (
        promotion
    )
    assert "one marked before it stays `promotable` (below), and `promote --live` takes it" in (
        promotion
    )
    assert "one already `promotable` before this release stays so, and this command takes it" in (
        promote
    )
    plan_block = concepts[concepts.index("$ kanso cert plan demo_mr ") :].split("```")[0]
    lines = [line.split()[0] for line in plan_block.splitlines()[1:] if line.strip()]
    assert lines == ["power", "forward", "warning"], lines
    assert "passed every paper gate (paper_forward, forward_holdout)" in concepts


def test_the_cert_plan_row_says_a_pinned_plan_s_refusal_calls_no_value_its_reader_s() -> None:
    """`as_pinned` leaves every ownership suffix off a complaint said of a plan already pinned
    (`tests/certify/test_plan.py`); the row once said a pinned plan's refusal told its reader
    a search correction's threshold or a scenario's width was theirs, which it then did."""
    row = prose(
        next(line for line in page("cli.md").splitlines() if line.startswith("| `kanso cert plan"))
    )

    assert "None of these refusals of a pinned plan tells its reader a value is theirs" in row
    assert "the value is yours" not in row
    assert "the width is yours" not in row


def test_the_pages_say_book_correlation_never_judges_and_no_skill_blames_an_empty_book() -> None:
    """Nothing hands a gate the deployed books (`tests/criteria/test_gates.py`), so
    `book_correlation` skips wherever a plan names it, while versions run as much as before:
    its library text, its skip reason, the certification page and the certify skill say so,
    and none of them puts the skip down to nothing being deployed."""
    from kanso.criteria import catalogue as toolbox
    from kanso.criteria.gates import NO_DEPLOYED_BOOK

    concepts = page("concepts.md")
    certification = prose(section(concepts, "Certification, the plan and the certificate"))
    skill = prose((ROOT / "src/kanso/skills/kanso-certify/SKILL.md").read_text(encoding="utf-8"))
    told = toolbox()["book_correlation"].meaningful_when

    assert "`book_correlation` judges nothing in this version." in certification
    assert "while versions run on a stage as much as before any does" in certification
    assert (
        "its reason, where the plan sets `max_corr`, saying no deployed book was supplied"
    ) in certification
    assert NO_DEPLOYED_BOOK.startswith("no deployed book was supplied")
    assert told is not None and told.startswith("Never judges in this version")
    assert "`book_correlation` always skips in this version, whatever is deployed" in skill
    assert "no deployed strategies" not in skill


def test_the_card_gate_rows_say_what_min_trades_and_max_hold_read() -> None:
    """`min_trades` passes a metric one fold earned so long as every fold closed a trade, and
    `max_hold` reads an attached construct at period ends (`tests/criteria/test_gates.py`): the
    rows once said the first refused a metric earned on one fold alone, and that the second's
    attached reading was a floor on the hold, which a stretch read in calendar days as a period
    more than its ends span is not, and which a leg closed and reopened between two ends, read
    as one hold across both, is not either."""
    gates = prose(section(page("concepts.md"), "What a card must satisfy"))

    assert "| `min_trades` | a metric earned on too few trades, or with a fold that closed no " in (
        gates
    )
    assert "where the metric was earned is `positive_folds`'s question" in gates
    assert "on one fold alone" not in gates
    assert (
        "read in calendar days as one period more than the whole periods between its first end "
        "and its last, and in trading days as the ends it spans"
    ) in gates
    assert "a leg closed and reopened between two ends is read as one hold across both" in gates
    assert "a floor on the hold" not in gates


def test_the_pages_say_which_objectives_the_forward_check_drops_an_earlier_trade_under() -> None:
    """`_forward` drops a trade opened before the forward start from `trades`, which only a
    per-trade edge reads; a returns objective counts every period from the start, whatever was
    open across it. Every page that says what the check credits says which, and none says no
    trade opened before the start is counted at all."""
    from kanso.criteria.gates import forward_holdout

    texts = {
        "concepts": prose(page("concepts.md")),
        "cli": prose(section(page("cli.md"), "Monitoring")),
        "CHANGELOG": prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8")),
        "gate": prose(str(forward_holdout.__doc__)),
    }
    for name, text in texts.items():
        assert "per-trade objective" in text, name
        assert "returns objective" in text, name
        assert "closed inside a period not counted" in text, name
    for unscoped in (
        "nor with a trade that opened before it or a period",
        "A trade opened before that midnight is not counted",
        "on — no trade opened before it,",
        "A trade opened before it is not counted, wherever it closed.",
    ):
        assert all(unscoped not in text for text in texts.values()), unscoped


def test_the_pages_state_no_forward_wait_and_no_fresh_memory_the_code_does_not_keep() -> None:
    """A best at or below zero is one research's estimate states no forward wait from, not one
    no window judges: the gate judges the certified value. An open run keeps the pins it began
    under across an upgrade, so the proposer's memory starts afresh only at each hypothesis's
    next run. `cert run` refuses a plan short of either paper gate, and the monitor's outcome is
    quoted as it prints it."""
    from kanso.certify.plan import Forward

    cli = page("cli.md")
    skill = (ROOT / "src/kanso/skills/kanso-certify/SKILL.md").read_text(encoding="utf-8")
    for name, text in {"cli": cli, "skill": skill, "Forward": str(Forward.__doc__)}.items():
        stated = prose(text)
        assert "no forward window judges" not in stated, name
        assert "which it never judges" not in stated, name
        assert "at or too near zero to state a wait from" in stated, name
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    entry = next(line for line in changelog.splitlines() if "before it is promotable.**" in line)
    assert "start afresh from the upgrade" not in entry
    assert "from each hypothesis's first run begun after the upgrade" in entry
    assert "a run left open across the upgrade keeps its pins and its window" in entry
    run_row = next(line for line in cli.splitlines() if line.startswith("| `kanso cert run"))
    assert "`paper_forward` and `forward_holdout`, each with both its parameters" in run_row
    monitoring = prose(section(cli, "Monitoring"))
    assert "``its plan lacks forward_holdout; run `kanso cert plan ID --replan` ``" in monitoring


def test_the_concepts_page_says_the_venue_holds_every_point() -> None:
    """The engine's top-of-book venue ignored a quote or a print stamped before its book's
    last update while the sleeve was handed it; the page says the venue now applies it, and
    names the module that makes it so."""
    delivery = prose(section(page("concepts.md"), "Delivery"))
    assert "**The venue holds every point the sleeve is handed.**" in delivery
    assert "(`kanso.nautilus.availability`)" in delivery


def test_the_pages_say_a_point_beyond_a_limit_fills_all_of_it() -> None:
    """Both pages said a print fills a resting limit by its own size and no more; that holds
    only at the price, and the engine fills an order whole once a point goes beyond it
    (`kanso.nautilus.facts`), which a posting thesis sized above its prints is credited."""
    delivery = prose(section(page("concepts.md"), "Delivery"))
    assert (
        "**A print or a quote *beyond* the price fills all that is left of the order**" in delivery
    )
    assert "A print fills the order by its own size and no more" not in delivery
    workspace = prose(page("workspace.md"))
    assert "**A print at a resting limit's price fills it by its own size**" in workspace
    assert "**A print fills a resting limit by its own size**" not in workspace


def test_the_pages_say_a_point_is_credited_to_each_order_it_fills() -> None:
    """The honesty of a fill was stated for one order; with several resting, one point at a
    price is credited whole to each, and one beyond several fills only the best-priced
    (`kanso.nautilus.facts`), so both pages say whose statement it is."""
    delivery = prose(section(page("concepts.md"), "Delivery"))
    assert "Each of these is a statement about one order." in delivery
    assert "only an order alone at its price" in delivery
    workspace = prose(page("workspace.md"))
    assert "of two orders resting beyond one point it fills only the better-priced" in workspace
    assert "only for an order alone at its price" in workspace
    assert "exactly as honest as the print sizes it is fed" not in workspace


def test_the_concepts_page_says_where_the_two_paths_part_and_what_it_costs_parity() -> None:
    """The paths part wherever a command lands, a quote or a print being matched again on the
    research path alone, not only where a print stands as the book; and a sleeve that acts on
    its fills then fails `kanso replay parity`, more often since v0.15.0.
    Under the print rules they do not part where a sleeve sends no cancel (v0.15.0), and the
    pages say so no more broadly than it was measured."""
    delivery = prose(section(page("concepts.md"), "Delivery"))
    assert (
        "Under `touch` and `through` they part where a command lands — for any instrument, on "
        "any venue," in delivery
    )
    assert "a subject that passed parity on 0.14.0 can fail it" in delivery
    assert "They part where a command lands while a print stands as the book" not in delivery


YAML_11_BOOLEANS = ("y", "n", "yes", "no", "true", "false", "on", "off")
"""The words the YAML 1.1 type repository lists as booleans; which of them PyYAML reads as
one is what the test below measures."""


def test_the_catalog_section_names_the_words_pyyaml_reads_as_booleans() -> None:
    """The page tells an operator which tickers to quote; the loader decides, not the spec."""
    catalog = prose(section(page("workspace.md"), "`catalog/`"))
    start = catalog.index("PyYAML reads a bare")
    named = set(re.findall(r"`([A-Z]+)`", catalog[start : catalog.index("as a boolean", start)]))
    read_as_boolean = {
        word.upper()
        for word in YAML_11_BOOLEANS
        if all(
            isinstance(yaml.safe_load(case(word)), bool)
            for case in (str.lower, str.title, str.upper)
        )
    }
    assert named == read_as_boolean
    assert "`Y` and `N` are read as strings and need no quotes." in catalog
    assert [yaml.safe_load(word) for word in ("Y", "N")] == ["Y", "N"]


def test_the_pages_say_a_full_book_entry_reads_no_ceiling_and_no_balance_at_run_time() -> None:
    """`venue` and `facts` said the sleeve's room bounded every sleeve, and `concepts.md` that
    a strategy that had lost money could not keep its size; a `full_book` sleeve has no room,
    and its ceilings are read once, on the capital, at `hyp validate`."""
    workspace = prose(page("workspace.md"))
    assert (
        "**Under the key the budget is the same at every entry, however much the account has "
        "lost.** `kanso hyp validate` refuses (exit 3) a budget above `max_position_pct` of the "
        "capital or above `max_leverage` x the capital, and that is the only place either "
        "ceiling is read"
    ) in workspace
    assert "at a balance of zero or below it still buys the whole budget" in workspace
    assert "Only in a shared book is a sized entry cut" in workspace
    assert "an unsized one that lost keeps trading on what is left" in workspace
    assert "one that lost keeps trading on what is left, borrowing" not in workspace
    concepts = prose(page("concepts.md"))
    assert "An unsized strategy that has lost money therefore cannot keep entering" in concepts
    assert "the budget is funded by definition" not in concepts
    assert "what bounds a perpetual book is the sleeve's room" not in concepts
    assert (
        "what bounds an unsized perpetual book is the sleeve's room, `max_leverage` and the "
        "`maintenance_margin` gate; what bounds a `sizing: full_book` one is its budget"
    ) in concepts
    assert "only a shared book's room cuts it" not in concepts
    assert "A proposal that names a size is discarded by `strategy_integrity`" in concepts
    assert "The budget is the same at every entry, however much the account has lost." in concepts
    for module in (venue, facts):
        doc = prose(module.__doc__ or "")
        assert "A `sizing: full_book` sleeve has none" in doc or (
            "nothing at run time holds it to either ceiling" in doc
        ), module.__name__
    assert "the sleeve's own room" not in prose(facts.__doc__ or "")
    assert "only a shared book's cut makes it smaller: its room, its cap on the name" in prose(
        facts.__doc__ or ""
    )
    entry = prose(KansoStrategy.submit_entry.__doc__ or "")
    assert "**Under a sizing rule the room is not read.**" in entry
    assert "The bucket and the filters are still asked" in entry


def test_the_book_section_s_full_book_floor_is_the_ratio_the_gate_reads() -> None:
    """The fall a full-book long may take before the floor, as the section states it, is what
    `maintenance_ratio` reads on that book: equity over gross at the period's low."""
    text = prose(page("workspace.md"))
    start = text.index("**Under `sizing: full_book` the floor moves with the balance.**")
    stated = text[start : text.index("a size that follows the book is an unsized one", start)]
    budget, floor = 34_500.0, 0.75

    def worst(balance: float) -> float:
        """The low, as a fraction of the entry price, at which the ratio reaches the floor."""
        return (1.0 - balance / budget) / (1.0 - floor)

    for balance in (30_000.0, 29_000.0, 25_875.0):
        cash = balance - budget
        assert maintenance_ratio(cash, [budget * worst(balance)]) == pytest.approx(floor)
    assert "budget of 34,500 on 30,000 of capital and a floor of 75" in stated
    assert f"{(1.0 - worst(30_000.0)) * 100:.1f}% below its entry" in stated
    assert f"about {(worst(29_000.0) - worst(30_000.0)) * 100:.1f} points" in stated
    assert worst(25_875.0) == pytest.approx(1.0)
    assert worst(25_875.0 - 1.0) > 1.0, "below 25,875 the ratio is under the floor at entry"
    assert "at a balance of 25,875 it sits on the floor at entry, and below it breaches" in stated


# -- docs/constructs.md ---------------------------------------------------------------

ATTACHES = {"none": "nothing", "sleeve": "a sleeve", "portfolio": "the portfolio"}


def test_the_construct_table_attaches_each_construct_where_its_item_says() -> None:
    rows = {
        cells[1].strip("` "): cells
        for line in section(page("constructs.md"), "The catalogue").splitlines()
        if line.startswith("| `")
        for cells in [line.split("|")]
    }
    for construct_id, entry in catalogue().entries.items():
        attaches = rows[construct_id][3].strip()
        stated = re.split(r" \(|;", attaches)[0].strip()
        assert stated == ATTACHES[entry.item.needs_host], construct_id


def test_the_construct_table_says_what_this_version_runs_as_each_item_declares() -> None:
    """A construct this version cannot run is classification only, and one it runs is never
    described as refused at `research begin`: the forecast row said so after its runner
    shipped."""
    rows = {
        cells[1].strip("` "): cells[5].strip()
        for line in section(page("constructs.md"), "The catalogue").splitlines()
        if line.startswith("| `")
        for cells in [line.split("|")]
    }
    for construct_id, entry in catalogue().entries.items():
        stated = rows[construct_id]
        if entry.item.runnable:
            assert "classification only" not in stated, construct_id
            assert "research begin" not in stated, construct_id
        else:
            assert stated == "classification only", construct_id


def test_the_objectives_table_has_a_row_for_every_objective_in_the_toolbox() -> None:
    """The page is where an operator reads which objective scores what; the six skill
    objectives joined the toolbox beside the trading seven."""
    listed = {
        line.split("|")[1].strip("` ")
        for line in section(page("constructs.md"), "Objectives").splitlines()
        if line.startswith("| `")
    }
    held = {item.id for item in criteria_catalogue().values() if item.kind == "objective"}
    assert held <= listed, sorted(held - listed)


def _listed(values: list[object]) -> str:
    """Values as the pages list them: `a, b and c`."""
    spelled = [str(value) for value in values]
    return f"{', '.join(spelled[:-1])} and {spelled[-1]}"


def test_the_skill_error_s_limits_are_stated_as_the_suite_measures_them() -> None:
    """A known limitation is stated beside the behaviour it limits, and pinned: the card test's
    excess over its level and the squared loss's short error are what `test_skill` holds."""
    from tests.criteria.test_skill import CARD_TEST_PASSES, ERROR_SHARES

    text = prose(section(page("constructs.md"), "Objectives"))
    start = text.index("**What the error does not do, measured on 2026-12-13.**")
    stated = text[start : text.index("Neither is claimed beyond those readings.", start)]
    persistence = sorted(CARD_TEST_PASSES)
    assert f"persisting at {_listed(persistence)}" in stated
    laddered = [CARD_TEST_PASSES[phi][0] for phi in persistence]
    customary = [CARD_TEST_PASSES[phi][1] for phi in persistence]
    assert f"it passed {_listed(laddered)} read at the three lags" in stated
    assert f"and {_listed(customary)} read at the customary lag alone" in stated
    assert f"{_listed(list(ERROR_SHARES['squared']))} of it" in stated
    assert f"under QLIKE it read {_listed(list(ERROR_SHARES['qlike']))}" in stated


# -- docs/workspace.md: a forecast ------------------------------------------------------


def test_the_workspace_page_names_every_field_a_forecast_refuses_and_its_warmup() -> None:
    """The fields refused beside `forecast` and the warmup a forecast needs are the schema's
    own: the paragraph and the refusal table name each field, and the sessions are the naive
    library's history and the deepest horizon's."""
    from kanso.forecast.naive import NAIVE_HISTORY
    from kanso.schemas.hypothesis import _NOT_A_FORECAST

    text = prose(page("workspace.md"))
    start = text.index("**`forecast` is yours, and it makes the file a forecast.**")
    paragraph = text[start : text.index("`costs` is optional", start)]
    row = next(
        line
        for line in page("workspace.md").splitlines()
        if line.startswith("| declare `forecast` beside")
    )
    for name in _NOT_A_FORECAST:
        assert f"`{name}`" in paragraph, name
        assert f"`{name}`" in row, name
    assert f"at least {NAIVE_HISTORY} sessions" in paragraph
    assert f"{NAIVE_HISTORY + 5} at horizons to five" in paragraph
    assert f"warmup: {{sessions: {NAIVE_HISTORY + 5}}}" in paragraph


# -- a forecast lane ---------------------------------------------------------------------


def test_the_concepts_page_states_how_a_forecast_card_is_made_after_screens() -> None:
    """`## Forecast` sits between `## Screen` and `## Card`, and states each property a card of
    a forecast rests on in the words the code keeps: the decision instants, the slots, the
    lock-step, the after-the-fact bar, the card test's measured size, the stall and the
    limitations."""
    from kanso.forecast.naive import NAIVE_HISTORY
    from tests.criteria.test_skill import CARD_TEST_PASSES

    raw = page("concepts.md")
    assert raw.index("\n## Screen") < raw.index("\n## Forecast") < raw.index("\n## Card")
    text = prose(section(raw, "Forecast"))
    for said in (
        "less the declared lead, and is never read off the data",
        "A panel slot holds the points whose `ts_init` falls in it and no other",
        "a split rescales only the points stamped at or after it",
        "writes row `t` only once it has read answer `t − 1`, so no later point is in the child "
        "or its pipe when it answers",
        "which can only favour the naive. No model and no operator names it.",
        f"`NAIVE_HISTORY + h` sessions before an origin, {NAIVE_HISTORY} plus the horizon",
        "a copy of any member scores at most nought, and the strongest itself exactly nought",
        "starts no certification child however they fall",
        "`kanso cert run` refuses a forecast card",
        "The panel holds bars and declared signals, and no quote, print or book",
        "Its slots are the regular session's",
        "not the official closing print",
    ):
        assert said in text, said
    persistence = sorted(CARD_TEST_PASSES)
    laddered = [CARD_TEST_PASSES[phi][0] for phi in persistence]
    customary = [CARD_TEST_PASSES[phi][1] for phi in persistence]
    assert f"persisting at {_listed(persistence)}" in text
    assert f"passed {_listed(laddered)}, where the customary lag alone passed" in text
    assert f"alone passed {_listed(customary)}" in text


def test_the_pages_say_a_forecast_card_digests_its_answers_in_two_more_columns() -> None:
    """The columns `results.tsv` appends for a forecast are the row's own, and every field of
    the forecast digest is named where the card is described."""
    from kanso.schemas import FORECAST_COLUMNS, RESULTS_HEADER, ForecastDigest
    from kanso.schemas.forecast import ForecastHorizon

    columns = " ".join(f"`{name}`" for name in FORECAST_COLUMNS).replace("` `", "` and `")
    assert columns in prose(page("workspace.md"))
    assert columns in prose(page("concepts.md"))
    assert RESULTS_HEADER in page("concepts.md"), "the sample's header is the row's"
    card = prose(section(page("concepts.md"), "Card"))
    fields = set(ForecastDigest.model_fields) | set(ForecastHorizon.model_fields)
    fields -= {"h", "horizons"}  # the digest is described a horizon at a time
    assert [name for name in sorted(fields) if f"`{name}`" not in card] == []
    assert "`n_forecasts`" in card and "**ran and acted**" in card


def test_no_page_says_a_trial_ran_and_traded() -> None:
    """A trial is a card that ran and acted — traded or answered — on every page, skill and
    docstring, since a forecast card answers and never trades."""
    sources = [ROOT / "README.md", ROOT / "AGENTS.md", *DOCS.rglob("*.md")]
    sources += [*(ROOT / "src" / "kanso").rglob("*.md"), *(ROOT / "src" / "kanso").rglob("*.py")]
    said = [path for path in sources if re.search(r"ran\s+and\s+traded", path.read_text())]
    assert said == []


def test_the_pages_say_a_forecast_is_runnable_and_certified_by_nothing_in_this_version() -> None:
    """`forecast` is among the runnable constructs, `forecast show` has its row, a stall of one
    certifies nothing, and AGENTS.md states each invariant the forecast path keeps."""
    constructs = page("constructs.md")
    runnable = section(constructs, "The five runnable constructs")
    assert "\n### `forecast`\n" in runnable
    assert "### `forecast`" not in section(constructs, "The three that classify but do not run")
    runs = sorted(name for name, entry in catalogue().entries.items() if entry.item.runnable)
    assert runs == ["exit", "filter", "forecast", "overlay", "sleeve", "sleeve_book"]
    cli = page("cli.md")
    assert any(
        line.startswith("| `kanso forecast show ID [--sha S] [--series]` |")
        for line in cli.splitlines()
    )
    assert "**A forecast is not certified at a stall.**" in cli
    agents = prose((ROOT / "AGENTS.md").read_text(encoding="utf-8"))
    for said in (
        "A forecaster's card is held the same way without the engine",
        "A forecast's decision instants are the calendar's scheduled closes",
        "A forecaster places no order and is charged nothing",
        "A forecaster is carded by the forecast runner (`forecast/runner.py`) alone, never "
        "through the engine",
        "its horizons are averaged with equal weights in units of the strongest naive's loss",
        "A forecaster is never certified at a stall",
        "| `forecast/` | the forecast path:",
    ):
        assert said in agents, said


# -- docs/extensions.md and docs/adapters.md -------------------------------------------


def test_the_provider_is_named_at_the_path_it_imports_from() -> None:
    for name in ("extensions.md", "adapters.md"):
        assert "`kanso.data.instruments.InstrumentProvider`" in page(name), name
    assert "`kanso.data.instruments.ResolveError`" in page("extensions.md")


def resolves(dotted: str) -> bool:
    """Whether a dotted path names an attribute of its parent module or a module of its own.

    A submodule is an attribute of its package only once something has imported it, so the
    attribute alone would make the answer depend on which tests ran first. A name that is
    neither is refused; a module that exists and fails to import raises rather than reading
    as absent.
    """
    module, _, attribute = dotted.rpartition(".")
    if hasattr(importlib.import_module(module), attribute):
        return True
    try:
        importlib.import_module(dotted)
    except ModuleNotFoundError as error:
        if error.name != dotted:
            raise
        return False
    return True


def test_every_dotted_kanso_path_the_docs_name_resolves() -> None:
    found = set()
    for path in [*DOCS.glob("*.md"), ROOT / "README.md"]:
        found.update(re.findall(r"`(kanso\.[a-z_]+(?:\.[A-Za-z_]+)+)`", path.read_text()))
    assert found
    for dotted in sorted(found):
        assert resolves(dotted), dotted


def test_a_submodule_resolves_before_anything_imported_it_and_nothing_else_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measured 2026-10-02: `kanso.certify.child` failed under `pytest tests/docs` alone and
    passed in the suite, because only the suite had imported it first."""
    package = tmp_path / "kanso_docs_probe"
    package.mkdir()
    (package / "__init__.py").write_text("NAMED = 1\n")
    (package / "child.py").write_text("")
    monkeypatch.syspath_prepend(tmp_path)
    try:
        assert not hasattr(importlib.import_module("kanso_docs_probe"), "child")
        assert resolves("kanso_docs_probe.child")
        assert resolves("kanso_docs_probe.NAMED")
        assert not resolves("kanso_docs_probe.absent")
        assert not resolves("kanso_docs_probe.child.Absent")
    finally:
        for name in ("kanso_docs_probe.child", "kanso_docs_probe"):
            sys.modules.pop(name, None)


# -- docs/maintainers.md --------------------------------------------------------------


def test_the_maintainer_page_records_how_credentialed_acceptance_is_run() -> None:
    text = prose(page("maintainers.md"))
    assert "no `tests/live/` tree and no `live` marker" in text
    assert "maintainer-driven CLI run, recorded in the pull request" in text


def test_the_maintainer_page_does_not_ask_for_a_schema_version_bump() -> None:
    text = prose(page("maintainers.md"))
    assert "`schema_version` bump" not in text
    assert "follows from the newest migration file" in text


def test_the_maintainer_page_says_the_supervisor_checks_the_schema() -> None:
    text = prose(page("maintainers.md"))
    assert "the supervisor entry point does not check" not in text
    assert "the supervisor entry point checks the same thing" in text


def test_the_maintainer_page_says_the_supervisor_does_not_redetect() -> None:
    assert "does not re-detect at startup" in prose(page("maintainers.md"))


def test_the_card_gate_count_the_concepts_page_states_is_the_count_its_table_holds() -> None:
    """The page once said five above a six-row table; a count it states must hold."""
    body = section(page("concepts.md"), "What a card must satisfy")
    stated = re.search(r"There are (\w+)\.", body)
    assert stated is not None
    rows = [line for line in body.splitlines() if line.startswith("| `")]
    assert spelled(stated.group(1)) == len(rows)


# -- README.md ------------------------------------------------------------------------

_UNITS = [
    *["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"],
    *["ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen"],
    *["seventeen", "eighteen", "nineteen"],
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def spelled(word: str) -> int:
    head, _, tail = word.partition("-")
    if head in _UNITS:
        return _UNITS.index(head)
    return (_TENS.index(head) + 2) * 10 + (spelled(tail) if tail else 0)


@pytest.mark.parametrize("word, number", [("seven", 7), ("thirty-four", 34), ("twenty", 20)])
def test_spelled_numbers_read_as_the_test_expects(word: str, number: int) -> None:
    assert spelled(word) == number


POINTERS: Final = (
    re.compile(r"backlog[.]md|docs[/]backlog", re.IGNORECASE),
    re.compile(r"backlog[ ](?:rows?|entr(?:y|ies))\b", re.IGNORECASE),
    re.compile(r"(?<![\w`])[Rr]ows? \d{1,3}\b"),
)
"""A pointer at a record of limitations kept apart from the pages: its file, or one of its
rows by name or by number. None of the three matches its own spelling here."""


def test_no_page_docstring_skill_template_or_test_points_at_a_record_kept_elsewhere() -> None:
    """A known limitation is stated on the `docs/` page that documents the behaviour it limits,
    beside that behaviour, so nothing points at a list of them kept apart: not a page, a
    docstring, a skill, a template, a test, nor a changelog line not yet released. A released
    entry is history and is not read. The scan reads files and runs nothing."""
    assert not (DOCS / "backlog").with_suffix(".md").exists()
    sources = [ROOT / "README.md", ROOT / "AGENTS.md", *DOCS.rglob("*.md")]
    sources += (ROOT / "skills").rglob("*.md")
    for suffix in ("py", "md", "yaml", "toml"):
        sources += (ROOT / "src" / "kanso").rglob(f"*.{suffix}")
    sources += (ROOT / "tests").rglob("*.py")
    texts = {path.relative_to(ROOT).as_posix(): path.read_text("utf-8") for path in sources}
    assert {"src/kanso/nautilus/node.py", "tests/docs/test_pages.py"} <= set(texts)
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    texts["CHANGELOG.md, Unreleased"] = changelog.split("\n## Unreleased", 1)[1].split("\n## ")[0]
    # a comment wrapped over lines is read as one sentence, as a page's prose is
    joined = {name: prose(re.sub(r"\n\s*#", "\n", text)) for name, text in texts.items()}
    found = [
        f"{name}: {text[max(hit.start() - 60, 0) : hit.end() + 20]}"
        for name, text in joined.items()
        for pointer in POINTERS
        for hit in pointer.finditer(text)
    ]
    assert found == []


def test_the_repair_budget_the_cli_page_states_is_the_one_the_driver_enforces() -> None:
    """A bound written in words on a page and held as a constant in a module: the two
    drifted apart once, when the driver spent it on the run's crash streak while the page
    promised it per idea."""
    stated = re.search(r"(\w+) repairs per idea", prose(page("cli.md")))
    assert stated is not None
    assert spelled(stated.group(1).lower()) == driver.REPAIRS


def test_the_pages_state_the_calendar_s_session_and_its_early_closes() -> None:
    """Early closes are dated facts with a count and a span, measured and published; the pages
    state both, what `close_at` refuses, that nothing timed by the runner reads them yet, and
    how a release extends them."""
    snapshot = prose(section(page("concepts.md"), "Snapshot"))
    count = len(US_EQUITY.early_closes)
    assert (
        f"closed at 13:00 on {count} early closes from {US_EQUITY.first} to {US_EQUITY.last}"
        in snapshot
    )
    assert "measured from 1m bars to 2026-12-11" in snapshot
    assert (
        "Eleven sessions, from 2010-10-15 to 2010-10-29, were measured by no 1m series held"
        in snapshot
    )
    assert "has no answer outside the span on file or on a day the market did not open" in snapshot
    assert "the runner's own session clock keeps 16:00 on every day" in snapshot
    assert "a day that closed early is `rth` to 16:00" in prose(page("concepts.md"))
    gates = prose(section(page("concepts.md"), "What a card must satisfy"))
    assert "the gate reads none of the early closes `kanso.data.closures` holds" in gates
    assert "no calendar of early closes is on file" not in prose(page("concepts.md"))
    catalog = prose(section(page("workspace.md"), "`catalog/`"))
    assert "`calendar: us_equity`" in catalog
    assert "09:30 to 16:00 in `America/New_York` and to 13:00 on its early closes" in catalog
    assert "a continuous or US equity dataset records its calendar" in catalog
    assert "a resolution that does not divide both its sessions, 6h30 and an early close's" in (
        catalog
    )
    assert "calendar 'weekdays' has no settlements to generate" in catalog
    maintainers = prose(page("maintainers.md"))
    assert "`US_EQUITY_EARLY_CLOSES`, run to the same `last`" in maintainers
    assert "the cut is never moved to fit, and nor is the window" in maintainers
    assert "Its start, 13:15, was set on one session, as the record says: 2026-11-27" in maintainers


def test_both_pages_state_the_utc_period_rule_a_continuous_calendar_relies_on() -> None:
    """A round-the-clock series is annualised, warmed and scoped on the same UTC clock as
    an equity one; the pages say where its bars land and what the synthetic loader
    refuses."""
    card = prose(section(page("concepts.md"), "Card"))
    assert "Return periods are cut on the UTC clock" in card
    assert "closes at 00:00Z and lands in the following UTC period" in card
    assert "daily bar a vendor stamps at 05:00Z" in card
    assert "trading days are calendar days" in card
    assert "about 365 periods a year" in card
    assert "the calendar days that printed" in card
    assert "`[00:00Z, first market point)`" in card
    catalog = prose(section(page("workspace.md"), "`catalog/`"))
    assert "`calendar: continuous`" in catalog
    assert "`timezone`, `session_start` or `session_end` is refused (exit 3)" in catalog
    assert "`calendar: weekdays` is the default and is recorded in no manifest" in catalog


def test_the_pages_define_the_plateau_around_an_edge_and_the_bootstrap_on_both_its_numbers() -> (
    None
):
    """A fraction of a loss lies above the loss, so the pages say the plateau fails a
    non-positive objective before moving anything, that a failed window spares its
    backtests, and that the bootstrap judges the band it records."""
    concepts = prose(section(page("concepts.md"), "Certification, the plan and the certificate"))
    assert (
        "An unperturbed objective at or below zero therefore fails the gate before any "
        "parameter is moved" in concepts
    )
    assert (
        "The plateau, the latency stress and `entry_timing` are judged after every other cert gate"
        in concepts
    )
    assert "A window gate that judged nothing spares nothing." in concepts
    assert "`bootstrap` judges both of the numbers it records" in concepts
    assert "a band that lies at or below zero says the population of trades carries no edge" in (
        concepts
    )
    cli = prose(page("cli.md"))
    assert (
        "`param_plateau`, `latency_stress` and `entry_timing` are judged after every other cert "
        "gate, and once `embargoed_window` has failed each is recorded as skipped with the reason"
        in cli
    )


def test_the_pages_say_a_stall_certifies_in_a_child_held_to_the_lane_s_share() -> None:
    """A lane that certified in its own process kept what the windows cost and stopped
    answering `SIGTERM`; the pages say where a stall's certification is made, what bounds it,
    what records its cost, and that a lane stops whatever it ran."""
    lanes = prose(section(page("concepts.md"), "Run, lane and the envelope"))
    assert "A stall's certification is a child held to the same figure" in lanes
    assert "(`cert_peak_mem_gb`, `cert_wall_s`)" in lanes
    assert "or `kanso cert run` by hand" in lanes
    assert "**A lane stops at its next safe point, whatever it ran.**" in lanes
    envelope = prose(section(page("workspace.md"), "`envelope.yaml`"))
    assert "A stall's certification is held to the same figure." in envelope
    cli = prose(page("cli.md"))
    assert "The certification is made in a child of the lane, exactly as `cert run` makes it" in cli
    stop = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research stop")
    )
    assert "a stall's certification in flight is killed the same way" in stop


def test_the_pages_say_a_lane_runs_its_benchmark_hold_in_a_child() -> None:
    """The hold a benchmark objective differences against was the one whole-window run a lane
    still made in its own process; the pages say a child runs it as a card is run."""
    lanes = prose(section(page("concepts.md"), "Run, lane and the envelope"))
    assert "it makes no run in its own process" in lanes
    assert "the hold a benchmark objective differences against" in lanes
    assert "one run it still makes in its own process" not in lanes
    assert "it is the same run, element by element, as the lane made of it" in lanes
    hold = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert "each card of a run (once per run, in a child of the lane as a card is" in hold


def test_the_pages_say_the_monitor_demotes_in_a_child() -> None:
    """A monitor pass that demoted ran its stages' nodes in a process that runs all day; the
    pages say a child makes it, and that a stop leaves it to finish."""
    stages = prose(section(page("concepts.md"), "Stages"))
    assert "**except a demotion the monitor makes**, which runs in a child of the monitor" in stages
    moves = prose(section(page("concepts.md"), "Promotion and demotion"))
    assert "**The monitor demotes in a child of its own process.**" in moves
    assert "leaves it to finish" in moves
    monitoring = prose(section(page("cli.md"), "Monitoring"))
    assert (
        "A pass demotes in a child of its own process, exactly as `kanso demote` does" in monitoring
    )
    stop = next(
        line for line in page("cli.md").splitlines() if line.startswith("| `kanso research stop")
    )
    assert "A demotion the monitor is making is not: it is left to finish" in stop


def test_the_screen_ranges_the_docs_state_are_the_library_s() -> None:
    """`docs/workspace.md` tables every measure parameter's range; the library is the source,
    so a range changed in one and not the other fails here."""
    from kanso.screen.library import catalogue as measures

    text = (DOCS / "workspace.md").read_text(encoding="utf-8")
    stated = {
        (measure, name): (low, high)
        for measure, name, low, high in re.findall(
            r"^\| `(lead_lag|response|catch_up|condition)` \| `(\w+)`[^|]*"
            r"\| `([^`]+)` \| `([^`]+)` \|$",
            text,
            re.M,
        )
    }
    declared = {
        (item.id, name): tuple(_spelled(end) for end in span)
        for item in measures().values()
        for name, span in item.ranges.items()
    }
    assert stated == declared


def _spelled(end: float | str) -> str:
    """A range end as the page writes it: a span as it is, a whole number in full."""
    if isinstance(end, str):
        return end
    return str(int(end)) if float(end).is_integer() else f"{end:g}"


def test_every_cost_key_is_described_on_the_workspace_page_and_named_in_the_template() -> None:
    """A key of `costs:` an operator cannot find is a charge nobody states: each is named under
    `hypotheses/<id>/`, in its prose or a block it shows, and on a commented line of the
    hypothesis template."""
    hypotheses = section(page("workspace.md"), "`hypotheses/<id>/`")
    template = (ROOT / "src" / "kanso" / "templates" / "hypothesis.yaml").read_text()
    for name in CostsOverride.model_fields:
        assert re.search(rf"`(costs\.)?{name}`|^\s+{name}:", hypotheses, re.M), name
        assert re.search(rf"^#\s+{name}:", template, re.M), name


def test_the_pages_say_what_slippage_ticks_charges_and_what_it_leaves_open() -> None:
    """The key is the taker's tick over the touch, charged in the instrument's own increment and
    never past an order's limit; the page says what it leaves open: it does not know what the
    venue already did to the price."""
    costs = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert "pays `slippage_ticks` times the instrument's price increment on each share" in costs
    assert "A fill the venue reports as a maker's never pays it" in costs
    assert "an order that carries a limit is never charged past it" in costs.lower()
    assert "So it does not know what the venue already did to the price" in costs
    assert "pays that increment in its price and the stated ticks on top" in costs
    assert "a fill at an official open or close, which has no touch, pays them as any taker's" in (
        costs
    )


def _print_rule_block() -> dict[str, object]:
    """The cost block the workspace page shows for an account priced as the operator's is."""
    hypotheses = section(page("workspace.md"), "`hypotheses/<id>/`")
    lead = (
        "a tick over the touch to take, with the regulatory fees passed through on sales, states:"
    )
    assert lead in prose(hypotheses)
    block = hypotheses[hypotheses.index("on sales, states:\n\n```yaml\n") :].split("```")[1]
    return dict(yaml.safe_load(block.removeprefix("yaml\n"))["costs"])


def test_the_workspace_page_s_block_for_the_operator_s_rule_validates_as_stated() -> None:
    """The block an operator copies is the one the lanes run: $0.0040 a share both ways, a tick
    over the touch to take, the sale fees, the print rule and 30 ms; it resolves as written."""
    from kanso.schemas import CostsOverride, resolve_venue_model

    block = _print_rule_block()

    assert block == {
        "commission_bps": 0.0,
        "commission_per_share": 0.004,
        "slippage_ticks": 1,
        "maker_per_share": 0.004,
        "slippage_bps": 0.0,
        "spread": "fixed_bps",
        "fixed_bps": 0.0,
        "sell_fee_bps": 0.206,
        "sell_fee_per_share": 0.000195,
        "limit_fill": "print_through",
        "latency_ms": 30,
    }
    costs = resolve_venue_model("XNAS", hypothesis_costs=CostsOverride.model_validate(block)).costs
    assert (costs.limit_fill, costs.slippage_ticks, costs.maker_per_share) == (
        "print_through",
        1.0,
        0.004,
    )


def test_the_workspace_page_s_dated_block_resolves_as_shown_and_charges_what_it_says() -> None:
    """The dated table an operator copies resolves as written, and a bar the page says pays
    `open` pays the open's width of the row the page says is in force."""
    from datetime import UTC, datetime

    from kanso.nautilus.costs import dated_half_spread
    from kanso.schemas import CostsOverride, resolve_venue_model

    hypotheses = section(page("workspace.md"), "`hypotheses/<id>/`")
    start = hypotheses.index(
        "```yaml\ncosts:\n  commission_bps: 0.0\n  slippage_bps: 1.0\n  spread: dated"
    )
    block = yaml.safe_load(hypotheses[start:].split("```")[1].removeprefix("yaml\n"))["costs"]
    rows = resolve_venue_model(
        "SIM", hypothesis_costs=CostsOverride.model_validate(block)
    ).costs.dated
    assert rows is not None
    opened = int(datetime(2024, 7, 2, 13, 33, tzinfo=UTC).timestamp()) * 1_000_000_000  # 09:33 EDT

    assert dated_half_spread(rows, "DEMO.SIM", opened) == pytest.approx(8 / 2 / 10_000)
    text = prose(hypotheses)
    assert "`open` the bars stamped 09:31 to 09:35" in text
    assert "The instant is the price's, never the fill's" in text
    assert "They are stated in the hypothesis's own `costs` and nowhere else" in text


def test_the_pages_say_a_daily_close_under_charges_a_row_whose_rth_is_wider_than_both_ends() -> (
    None
):
    """A daily bar is stamped at the next New York midnight, so a fill at its close pays the
    overnight width, the larger of its row's `pre` and `post`, and the reserve beside it reads
    that width. A row's parts are held to no order, so a row whose `rth` is wider than both is
    admitted and charged less at a daily close than at the regular close, fill and reserve
    alike; the workspace page says so, and claims no over-charge the code does not keep."""
    from kanso.nautilus.costs import dated_half_spread, dated_part, dated_reserve_bps
    from kanso.schemas import CostsOverride, resolve_venue_model

    block = {
        "spread": "dated",
        "dated": [
            {
                "instrument": "DEMO.SIM",
                "from": "2024-01-01",
                "pre": 5.0,
                "open": 12.0,
                "rth": 9.0,
                "post": 4.0,
                "n_sessions": 5,
                "n_open": 25,
            }
        ],
    }
    rows = resolve_venue_model(
        "SIM", hypothesis_costs=CostsOverride.model_validate(block)
    ).costs.dated
    assert rows is not None
    daily = int(datetime(2024, 3, 2, tzinfo=NEW_YORK).timestamp()) * 1_000_000_000
    close = int(datetime(2024, 3, 1, 16, tzinfo=NEW_YORK).timestamp()) * 1_000_000_000

    assert dated_part(daily) == ("overnight", date(2024, 3, 1))
    assert dated_part(close) == ("rth", date(2024, 3, 1))
    assert dated_half_spread(rows, "DEMO.SIM", daily) == pytest.approx(5 / 2 / 10_000)
    assert dated_half_spread(rows, "DEMO.SIM", close) == pytest.approx(9 / 2 / 10_000)
    assert dated_reserve_bps(rows, "DEMO.SIM", daily) == 5.0
    assert dated_reserve_bps(rows, "DEMO.SIM", close) == 9.0
    hypotheses = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert (
        "pays the larger of `pre` and `post`, which is less than `rth` where a row states its "
        "`rth` wider than both; no rule holds a row's parts to an order"
    ) in hypotheses
    assert "is under-charged at a daily close, fill and reserve alike" in hypotheses
    assert "never an under-charge" not in hypotheses


def test_the_pages_say_what_print_through_fills_and_what_it_approximates() -> None:
    costs = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert (
        "**`print_through` fills a resting limit on the prints that reach it once the size ahead"
        in (costs)
    )
    assert "fills it by that print's own size, shared across the orders it reaches" in costs
    assert "A print at its price fills it only once the size ahead of it there has traded" in costs
    assert "`print_through_whole` is the same rule with the other reading" in costs
    assert "so a buy limit never pays above its limit" in costs
    assert (
        "sizes a clip down to the displayed size are approximated: a taker whose first point after "
        "its delay is a print fills on the quote before it"
    ) in costs
    assert "under `limit_fill: print_through` a command due by a print's instant lands before" in (
        costs
    )
    delivery = prose(page("concepts.md"))
    assert "**Under `print_through` a resting order fills on the lit prints that reach it" in (
        delivery
    )
    assert "Where a sleeve sends no cancel the venue's rule is built not to part the two" in (
        delivery
    )
    assert "one of them a tape whose script sends no cancel" in delivery
    assert "With cancels the paths can still part" in delivery
    assert "The venue no longer parts the two code paths" not in delivery
    assert "a print that trades strictly outside that quote ends it" in delivery
    assert "133 of 4,456 market orders, 26 of them priced otherwise" in costs
    assert "a marketable limit's rest past the displayed size is not sized down" in costs
    assert "The quote in force is the last one the venue applied, until a print trades" in costs
    assert (
        "under the print rules at the seventh, eighth and ninth, as on the book, past the 500 the "
        "quote showed ahead of it"
    ) in delivery


def test_the_pages_say_what_a_print_s_terms_leave_as_it_was() -> None:
    """A print's terms move which prints fill a resting order and nothing else, and the pages say
    what that leaves: a late print still moves the sleeve and the marks
    (`tests/data/adapters/massive/test_conditions.py`), a record that amends a print is still
    read as one, a print outside the quote ends it whatever its terms
    (`tests/nautilus/test_tape.py::test_an_unlit_print_fills_nothing_and_moves_no_queue_and_
    still_ends_the_quote`), so a card that rests no order reads a tape with terms as one without
    (`tests/nautilus/backtest/test_print_terms.py`), and a stage reads a print as lit unless it
    replays the catalog under a snapshot that pins the print's terms: the runner's `termed`,
    which reads the catalog, is the one place a print is handed on unlit, so a broker's live
    feed hands on none."""
    adapters = prose(page("adapters.md"))
    assert "Nor does `massive_trades` drop a print by its conditions" in adapters
    assert "moves the sleeve and the marks like any other" in adapters
    assert "a print outside the quote in force still ends it, whatever its terms" in adapters
    assert "13,842 cancel and 1,804 correction records" in adapters
    assert "Whether the request path serves such records was not measured" in adapters
    costs = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    assert (
        "a card that rests no order and takes no more than a quote shows reads a tape with terms "
        "exactly as it reads one without"
    ) in costs
    assert "A live feed hands a stage plain prints, which it reads as lit" in costs
    assert "only where the version's snapshot pins them over the stage's days" in costs
    assert "fills more often on its stage than in its certificate" in costs
    assert (
        "so `research begin` refuses (exit 2) a name whose terms its snapshot pins over one of "
        "the two and not the other"
    ) in costs
    assert (
        "it is fed one series of a name's prints: read with their terms only where every version "
        "reading the name's prints reads them so"
    ) in costs
    assert (
        "a market order's rest past the displayed size — what the quote shows less what the "
        "venue's earlier takers took from it, any version's or member's that shares it — walks "
        "one increment"
    ) in costs
    concepts = prose(page("concepts.md"))
    assert "`massive_print_terms` keeps both beside each print as `print_terms`" in concepts
    assert "so no halt or reopening is told from the tape" in concepts
    assert "a cross trade, which the reference lets set the last price, is not among them" in (
        adapters
    )
    built = {
        path.relative_to(ROOT).as_posix()
        for path in (ROOT / "src" / "kanso").rglob("*.py")
        if re.search(r"(?<!class )\bUnlit\(", path.read_text(encoding="utf-8"))
    }
    assert built == {"src/kanso/nautilus/backtest.py"}


def test_the_pages_say_every_taker_on_a_print_rule_venue_shares_its_quote() -> None:
    """Under the print rules one fill model serves a venue and every strategy on it, so a
    stage's versions and a book's members share the quote in force and a price's queue
    (`tests/replay/test_print_through.py`, two strategies on one venue). The pages said a
    stage's versions were each filled against the whole touch as if they traded alone, that the
    venue fills two takers of one touch from all of it, and that the takers sharing a quote
    were one sleeve's own: true under `touch` and `through`, which the doctor's fact probes,
    and false under the print rules."""
    from kanso.nautilus import book, tape

    concepts = prose(page("concepts.md"))
    workspace = prose(section(page("workspace.md"), "`hypotheses/<id>/`"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    modelled = prose(tape.__doc__ or "")
    booked = prose(book.__doc__ or "")
    held = prose(
        " ".join(
            each.__doc__ or ""
            for each in (tape.PrintThrough, tape._ahead, tape._less, tape._shares)
        )
    )
    assert (
        "Nor do they compete for the market: each is filled against the whole touch" not in concepts
    )
    assert (
        "Under `touch` and `through` they do not compete for the touch either: each taker is "
        "filled against the whole touch as if it traded alone (`kanso doctor` checks it). Under "
        "the print rules they do: one fill model serves the venue (`kanso.nautilus.tape`), so "
        "the quote in force is shared among every version's takers"
    ) in concepts
    assert "and a price's queue among every version's resting orders" in concepts
    assert "is where versions share one capital, one room and, under every rule, one touch" in (
        concepts
    )
    assert (
        "instant: under `touch` and `through` the venue fills two takers of one touch from all of "
        "it (`kanso doctor` checks it), and the book does not. Under the print rules the venue "
        "shares the quote in force among every taker on it too, but by the quote and not the "
        "instant, and among exits as well as entries"
    ) in concepts
    assert (
        "A taker takes what the quote in force shows less what the venue's takers took from it — "
        "the sleeve's own, and on a stage or in a book, which share one venue, every version's "
        "or member's"
    ) in concepts
    assert (
        "The venue's takers and its resting orders are every strategy's on it, not one sleeve's: "
        "a stage's versions share one venue, as a book's members do"
    ) in workspace
    assert "less what the venue's takers have taken from it since" in workspace
    assert "**One model serves a venue, and every strategy on it.**" in modelled
    assert (
        "the takers that share the quote in force and the orders that queue at a price are all "
        "of theirs, not one sleeve's"
    ) in modelled
    assert (
        "**The touch budget is the book's, not the venue's.** Under `touch` and `through`, with "
        "`liquidity_consumption` off"
    ) in booked
    assert "Under the print rules the venue shares too" in booked
    assert "the budget is one per instant and drawn by entries alone" in booked
    assert "every taker on the venue has taken from it, whichever strategy sent it" in held
    assert "less what the venue's earlier takers took from it — every version's on a stage" in (
        changelog
    )
    for text in (concepts, workspace, modelled, held, changelog):
        said = text.lower()
        assert "sleeve's own takers" not in said
        assert "sleeve's earlier takers" not in said
        assert "sleeve's own orders at one price" not in said


def test_no_page_says_nothing_kanso_loads_reaches_the_level_one_fill() -> None:
    """Measured false on 1.231.0: a fill model's zero-quantity fill ends the engine's fill before
    it fills a resting limit's remainder whole, which is how `print_through` fills by size."""
    claims = ("No kanso seam reaches", "nothing kanso loads reaches", "No kanso seam reaches the")
    sources = [*DOCS.glob("*.md"), *(ROOT / "src").rglob("*.py")]
    for path in sources:
        text = prose(path.read_text(encoding="utf-8"))
        for claim in claims:
            assert claim not in text, f"{path}: {claim}"


def test_the_concepts_page_says_a_window_reads_through_a_file_replaced_while_it_streams() -> None:
    """A window lists the catalog once, so a replace landing while it streamed removed a file
    the window had listed, and its parent raised FileNotFoundError where a read listing the
    catalog itself read what took the file's place. The page states what a window does."""
    card = prose(page("concepts.md"))
    assert "each window lists the catalog's files once, rather than once a query" in card
    assert "is found gone by the read that wants it, which lists that type's files again" in card
    assert "is refused (exit 2), naming the series" in card
    assert "is read by a later read only once one of that type has listed afresh" in card


def test_the_pages_say_an_entry_past_the_rate_is_dropped_and_counted_and_the_card_runs_on() -> None:
    """Past `costs.orders_per_minute` an entry and a modify are dropped and counted, and the
    card runs on; once the pages said the card was refused, and a proposer told so stops
    sending what the rate would have let through. Each page names the fields that carry the
    count and still names the one refusal the rate makes: an exit the strategy built itself,
    since kanso owes only an exit `submit_exit` sized. Once the pages said an exit built by
    hand at market or at a good-till-cancelled limit was owed, which sent an order kanso built
    in its place, one the strategy could neither cancel nor move."""
    for name in ("concepts.md", "workspace.md", "cli.md"):
        said = prose(page(name))
        assert "dropped unsent and counted" in said, name
        assert "`order_rate`" in said and "one the strategy built itself" in said, name
        assert "`submit_exit` sized" in said, name
        assert "exit kanso cannot send again as it was asked" not in said, name
        assert "an entry, a modify and an order list are refused" not in said, name
        assert "an entry is refused" not in said, name
    for name in ("concepts.md", "workspace.md"):
        assert "`refused_submits`" in page(name) and "`refused_modifies`" in page(name), name


def test_the_pages_promise_no_order_among_what_waits_that_the_code_does_not_keep() -> None:
    """Of when what waits for a token goes, the pages keep what the replay tests pin on both
    paths and an operator acts on: no entry or modify takes a token while a cancel waits, an
    exit takes one the bucket holds, so exits asked for on every point can keep a cancel
    waiting while its order fills, and what waits goes on a later point, after the venue has
    matched it. They once said more, and each time it was more than the code kept: that what
    waited took every token that came back before the handler could, though an exit owed behind
    a deferred cancel is asked for after the handler of the point its cancel goes on; that an
    exit owed for want of a token went before anything asked after it, though the deferred
    cancels take the tokens first, and what an order that came to rest meanwhile cuts from it is
    owed behind that order's deferred cancel, where an entry can go first; that a whole
    `submit_exit` could not keep a cancel waiting, though an order on the opening side whose
    cancel waits keeps filling; that what waited went on the first point a token came back for
    it; that a second cancel of an order whose cancel waits goes at once when the bucket holds
    what it costs, which no test pinned and no operator acts on; and that a deferred cancel
    keeps its place in line, though an exit takes a token the bucket holds while it waits."""
    said = {name: prose(page(name)) for name in ("concepts.md", "workspace.md", "cli.md")}
    for name, text in said.items():
        for promise in (
            "before anything asked after it",
            "before any entry or modify asked after it",
            "takes the tokens it waits for first",
            "goes to what waited for it",
            "finds the bucket as they left it",
            "leaves nothing to close once it has gone",
            "first point at or after the instant",
            "before the strategy's handler of the first point",
            "take what tokens came back",
            "goes at once if the bucket",
            "its place in line",
        ):
            assert promise not in text, (name, promise)
    assert "can keep a cancel waiting" in said["workspace.md"]
    assert "can keep a cancel waiting" in said["concepts.md"]
    assert "goes on a later point, after the venue has matched it" in said["workspace.md"]


def test_the_pages_say_an_overlay_s_leg_or_clip_past_the_rate_is_not_told_to_use_submit_exit() -> (
    None
):
    """An overlay answers with legs and clips and cannot itself close with `submit_exit`, so the
    refusal of its leg or clip past the rate names fewer commands or the account's own figure,
    and only the strategy's own exit is told to close with `submit_exit`; and an exit kanso did
    not size neither drops nor waits, but refuses the card."""
    row = prose(next(line for line in page("workspace.md").splitlines() if "`order_rate`" in line))
    assert "for an exit the strategy built itself, to close with `submit_exit`" in row
    assert "for an overlay's leg or clip, to send fewer commands" in row
    assert "when kanso did not size it, refuses the card" in prose(page("concepts.md"))


def test_the_pages_say_a_second_exit_past_the_rate_leaves_an_exit_rule_s_owed_exit_alone() -> None:
    """kanso owes one exit a side of a name, so a second `submit_exit` asked past the rate while
    the first is owed replaces it rather than adding to it — but not an exit rule's, which its
    host's ask neither replaces nor adds to, as the replay tests pin on both paths
    (`test_an_exit_rule_s_owed_exit_is_not_replaced_by_its_host_s`)."""
    said = prose(page("workspace.md"))
    assert "replaces it rather than adding to it" in said
    assert "unless the first was an exit rule's, which its host's ask neither" in said


def test_the_pages_say_how_forward_looks_are_counted_and_that_they_move_no_bar() -> None:
    """Every read of a forward window is in `state.db`, which the forward looks are counted
    from, so deleting it forgets every look it counted; the concepts page says what a look at
    the forward window is, what its one exemption is, how looks are counted and what is not
    counted; the replay rows name what each command prints; and looks across lineages are
    said to go uncounted."""
    concepts = prose(page("concepts.md"))
    cli = prose(page("cli.md"))
    changelog = prose((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert "**Looks at the forward window are counted and shown too, and they move no bar.**" in (
        concepts
    )
    assert "Looks across lineages are not counted." in concepts
    for anchor in (
        "a replay that reads any day on or after its target's `windows.forward.start` is a look",
        "`kanso replay parity` of a version inside the days a stage already ran it over is no look",
        "A version is one look however many windows its stages close and however many passes "
        "judge it",
        "Stage windows realised and replays made before this release recorded no read and are "
        "not counted",
        "but one that joined a stage already running was never shown that day's earlier part, "
        "and a parity of it over that day is a look",
        "it exempts none of its days until a later window that did not halt covers them",
        "Nor are screens, reads across windows",
        "replays of a certification window, and the passes within one version",
        "forward look 1 of 1 at demo_mr's forward window from 2025-06-02 · by demo_mr",
    ):
        assert anchor in concepts, anchor
    forward = concepts[
        concepts.index("**Looks at the forward window are counted") : concepts.index(
            "**A failing verdict is not an error"
        )
    ]
    assert "demo_child" not in forward and "2024-03-01" not in forward, "the demo has neither"
    for name in ("`forward_look`", '`exempt: "stage"`', "`where: parity`"):
        assert name in cli, name
    assert "a replay that reads any day of it is counted as a look at it" in cli
    assert "The judgements at the forward window are counted nowhere" not in concepts
    assert "`forward_holdout`'s evidence says which look the version is" in concepts
    assert "whatever look it is" in concepts
    assert "`forward_holdout`'s evidence records `look`, which look this version is" in cli
    assert "`looks`, how many the lineage has taken" in cli
    assert "`inputs.forward_looks`" in cli
    assert "a pinned plan is not asked again as looks accrue" in concepts
    assert "replanned with `kanso cert plan ID --replan`" in concepts
    assert "the planner is shown `forward_looks` beside `n_trials` and `looks`" in changelog
    assert "`kanso status` prints `N forward look(s)`" in changelog
    assert "demo_mr researching 9.986730 4 card(s) · 1 forward look(s)" in concepts
    assert "`forward_looks`, how many looks its lineage has taken at its own forward window" in cli
    assert "`· N forward look(s)`" in cli
    assert "and the passes within one version; nor looks across lineages" in concepts
    assert "A free screen whose window lies wholly after a hypothesis's certification end is" in (
        concepts
    )
    assert "kept from choosing or tuning anything only by the `kanso-replay` skill's" in concepts
    assert (
        "**Looks at the forward window are counted per lineage and shown; they move no bar.**"
        in changelog
    )
    assert "Skills `kanso-replay`" in changelog
    state = prose(section(page("workspace.md"), "`state.db`"))
    assert (
        "every read of a hypothesis's forward window, a paper or live stage's and a replay's"
        in (state)
    )
    assert "which the forward looks are counted from" in state
    assert (
        "nor any record of the forward window's reads, so every look it counted is forgotten"
        in (state)
    )


def test_the_pages_say_a_stage_showed_a_version_only_as_far_as_its_series_were_served() -> None:
    """A version whose series lagged its stage-mates' was shown its decisions only as far as the
    catalog served them, and no later window shows it the rest, so a parity past that day is a
    look."""
    concepts = prose(page("concepts.md"))
    for anchor in (
        "The days a stage showed a version are its windows' days, less three kinds.",
        "a universe whose sync lagged its stage-mates', a pair's leg or a quote series behind its "
        "bars",
        "its days end on the last day the catalog served every series it reads when the window "
        "ran, and a parity past it, once a sync has filled those days, is a look",
    ):
        assert anchor in concepts, anchor
    assert "less two kinds" not in concepts
    assert (
        "less the days past the last on which the catalog served every series the version reads "
        "when the window ran" in prose(page("cli.md"))
    )


def test_the_pages_say_a_replay_s_read_is_written_before_its_session_s_files() -> None:
    """A store that refuses the read leaves no session, and one that fails after it counts a look
    rather than missing one."""
    concepts = prose(page("concepts.md"))
    cli = prose(page("cli.md"))
    assert "A replay's read is recorded just before its session's files are written" in concepts
    assert (
        "a write that fails after the read leaves a look nobody took, counted rather than missed"
        in concepts
    )
    assert "recorded as soon as its session's files are on disk" not in concepts
    for anchor in (
        "a store that refuses the read leaves nothing in `sessions/`, and no session on disk is "
        "uncounted",
        "a write that fails after it leaves a read with no session, which counts a look rather "
        "than missing one",
    ):
        assert anchor in cli, anchor
    assert "recorded as soon as the session's files are written" not in cli


def test_the_pages_say_forward_holdout_carries_its_look_on_a_skip() -> None:
    """A skip passes, so the version it passes is promotable at a look the evidence must name."""
    assert (
        "whether the gate judged or skipped, since a skip passes and its version is promotable "
        "at its look" in prose(page("cli.md"))
    )
