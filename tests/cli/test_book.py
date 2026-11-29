"""`kanso book`: a sleeve book registered, carded and shown, and what each refuses.

Two sleeves on the synthetic OU series are researched for real — a baseline card each — and a
book of them is registered with `kanso hyp add`, carded from their stored measurements with
`kanso book card` and shown with `kanso book show`. The refusals are the file's (exit 3, at
`hyp validate` and `hyp add`) and the act's (exit 2): a member with no best, a book carded
before it is classified, and a book handed to a lane.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from kanso.errors import Exit
from tests.params import pairs

from . import mocked
from .conftest import BETTER, HYPOTHESIS, REVERTING, at, payload, write_hypothesis

FIRST, SECOND, BOOK = "demo_fast", "demo_slow", "demo_book"
EVIDENCE = (
    "# How this book's members were chosen\n\n"
    "The members were fixed before any member's research was read.\n"
)
EVIDENCE_SHA = "3e8db0fad0d4ca05749fb93de9af03678f0b52b8f139b6e9b08cc57d6db5403a"

CONTRIBUTION: dict[str, Any] = {
    "objective": {"id": "wf_contribution_bps", "params": {"min_delta": 0.0, "k_se": 0.5}},
    "constraints": [
        {"id": "strategy_integrity"},
        {"id": "edge_per_trade", "params": {"min_bps": 0.0, "k_se": 0.0}},
    ],
}
"""A period objective with the gate the toolbox requires beside it: what a book is scored on."""

BOOK_DOC: dict[str, Any] = {
    **{key: value for key, value in HYPOTHESIS.items() if key != "costs"},
    **CONTRIBUTION,
    "id": BOOK,
    "title": "Demo: a book of the two fades",
    "thesis": "Two fades researched apart earn more together, at one capital.",
    "members": [FIRST, SECOND],
    "derived_from": [FIRST, SECOND],
    "construct": {"id": "sleeve_book", "params": {"weighting": "inverse_vol"}},
    "prior_trials": {"count": 1, "source": "evidence/book.md", "sha256": EVIDENCE_SHA},
}
"""The book, its members declared fixed before any member's research was read."""


def researched(runner: CliRunner, root: Path, hyp_id: str, strategy: str) -> None:
    """Register a sleeve and run its baseline, which keeps."""
    path = write_hypothesis(root, strategy, id=hyp_id, **CONTRIBUTION)
    assert at(runner, root, "hyp", "add", path).exit_code == Exit.OK
    begun = at(runner, root, "research", "begin", hyp_id, "--json")
    assert begun.exit_code == Exit.OK, begun.stdout
    assert at(runner, root, "research", "end", hyp_id).exit_code == Exit.OK


@pytest.fixture
def members(runner: CliRunner, loaded: Path) -> Path:
    (loaded / "evidence").mkdir(exist_ok=True)
    (loaded / "evidence" / "book.md").write_text(EVIDENCE, encoding="utf-8")
    researched(runner, loaded, FIRST, REVERTING)
    researched(runner, loaded, SECOND, BETTER)
    return loaded


CLASSIFIED = ("construct", "objective", "constraints")
"""The three keys classification owns."""


def book_file(root: Path, *, base: dict[str, Any] | None = None, **changes: Any) -> Path:
    return write_hypothesis(root, "", base={**(BOOK_DOC if base is None else base), **changes})


def test_a_book_is_registered_carded_and_shown(runner: CliRunner, members: Path) -> None:
    assert at(runner, members, "hyp", "add", book_file(members)).exit_code == Exit.OK

    carded = at(runner, members, "book", "card", BOOK, "--json")

    assert carded.exit_code == Exit.OK, carded.stdout
    made = payload(carded)
    assert made["card"]["status"] == "keep", made["card"]["gate_results"]
    weights = {member["hyp_id"]: member["weight"] for member in made["composition"]["members"]}
    assert set(weights) == {FIRST, SECOND} and abs(sum(weights.values()) - 1) < 1e-12
    assert made["trials"] == 4, (
        "both members' baselines, the book's own card and the composition its file declares"
    )
    assert made["prior_trials"] == 1
    shown = payload(at(runner, members, "book", "show", BOOK, "--json"))
    assert shown["best_sha"] == made["composition_sha"]
    assert shown["composition"] == made["composition"]
    text = at(runner, members, "book", "show", BOOK).stdout
    assert "weighting" in text and FIRST in text and SECOND in text
    again = at(runner, members, "book", "card", BOOK, "--json")
    assert again.exit_code == Exit.PRECONDITION
    assert "already carded composition" in payload(again)["error"]
    shown_cards = at(runner, members, "research", "show", BOOK, "--json")
    assert shown_cards.exit_code == Exit.OK, shown_cards.stdout
    status = at(runner, members, "status", "--json")
    assert status.exit_code == Exit.OK, status.stdout


def test_a_book_handed_to_a_lane_is_refused(runner: CliRunner, members: Path) -> None:
    assert at(runner, members, "hyp", "add", book_file(members)).exit_code == Exit.OK

    begun = at(runner, members, "research", "begin", BOOK, "--json")
    queued = at(runner, members, "research", "queue", "add", BOOK, "--json")

    assert begun.exit_code == Exit.PRECONDITION, begun.stdout
    assert "kanso book card" in payload(begun)["remedy"]
    assert queued.exit_code == Exit.PRECONDITION, queued.stdout
    assert "kanso book card" in payload(queued)["remedy"]


def test_a_member_with_no_best_is_refused_at_the_card(runner: CliRunner, members: Path) -> None:
    third = write_hypothesis(members, REVERTING, id="demo_third", **CONTRIBUTION)
    assert at(runner, members, "hyp", "add", third).exit_code == Exit.OK
    path = book_file(members, members=[FIRST, "demo_third"], derived_from=[FIRST, "demo_third"])
    assert at(runner, members, "hyp", "add", path).exit_code == Exit.OK

    carded = at(runner, members, "book", "card", BOOK, "--json")

    assert carded.exit_code == Exit.PRECONDITION, carded.stdout
    assert "demo_third has no best card" in payload(carded)["error"]


def test_show_refuses_a_sleeve(runner: CliRunner, members: Path) -> None:
    shown = at(runner, members, "book", "show", FIRST, "--json")

    assert shown.exit_code == Exit.PRECONDITION
    assert "not a sleeve book" in payload(shown)["error"]


@pytest.mark.parametrize(
    ("changes", "said"),
    [
        ({"members": [FIRST]}, "2 or more sleeves"),
        ({"prior_trials": None}, "prior_trials: a sleeve_book declares the choice"),
        ({"members": [FIRST, "nonesuch"]}, "nonesuch is not a registered hypothesis"),
        ({"derived_from": [FIRST]}, f"names none of {SECOND}"),
        ({"construct": {"id": "sleeve_book"}}, "construct.params.weighting"),
        ({"construct": {"id": "sleeve"}}, "only a sleeve_book holds"),
        ({"costs": HYPOTHESIS["costs"]}, "costs: a sleeve_book runs no strategy"),
        ({"data_requirements": ["bar", "quote"]}, "data_requirements: a sleeve_book's"),
        ({"horizon": "8h"}, "horizon"),
        (
            {"objective": {"id": "net_edge_bps", "params": {"min_delta": 0.0, "k_se": 0.5}}},
            "objective.id: a sleeve_book is scored on",
        ),
        (
            {
                "constraints": [
                    *CONTRIBUTION["constraints"],
                    {"id": "leg_edge", "params": {"leg": "DEMO.SIM", "min_sharpe": 0.0}},
                ]
            },
            "constraints.leg_edge",
        ),
    ],
)
def test_a_book_that_may_not_hold_what_it_names_is_refused(
    runner: CliRunner, members: Path, changes: dict[str, Any], said: str
) -> None:
    validated = at(runner, members, "hyp", "validate", book_file(members, **changes), "--json")

    assert validated.exit_code == Exit.VALIDATION, validated.stdout
    assert said in payload(validated)["error"], payload(validated)["error"]


def test_two_members_of_one_lineage_are_refused(runner: CliRunner, members: Path) -> None:
    child = write_hypothesis(
        members, REVERTING, id="demo_child", derived_from=[FIRST], **CONTRIBUTION
    )
    assert at(runner, members, "hyp", "add", child).exit_code == Exit.OK
    path = book_file(members, members=[FIRST, "demo_child"], derived_from=[FIRST, "demo_child"])

    validated = at(runner, members, "hyp", "validate", path, "--json")

    assert validated.exit_code == Exit.VALIDATION
    assert "are one lineage" in payload(validated)["error"]


def test_a_member_s_whole_lineage_is_named_in_derived_from(
    runner: CliRunner, members: Path
) -> None:
    child = write_hypothesis(
        members, REVERTING, id="demo_child", derived_from=[FIRST], **CONTRIBUTION
    )
    assert at(runner, members, "hyp", "add", child).exit_code == Exit.OK

    refused = at(runner, members, "hyp", "validate", book_file(members), "--json")
    named = book_file(members, derived_from=[FIRST, SECOND, "demo_child"])
    admitted = at(runner, members, "hyp", "validate", named, "--json")

    assert refused.exit_code == Exit.VALIDATION
    assert "demo_child" in payload(refused)["remedy"]
    assert admitted.exit_code == Exit.OK, admitted.stdout


def test_a_book_with_no_card_shows_none_yet(runner: CliRunner, members: Path) -> None:
    assert at(runner, members, "hyp", "add", book_file(members)).exit_code == Exit.OK

    shown = at(runner, members, "book", "show", BOOK, "--json")

    assert shown.exit_code == Exit.OK, shown.stdout
    assert (payload(shown)["best_sha"], payload(shown)["composition"]) == (None, None)
    assert "none yet" in at(runner, members, "book", "show", BOOK).stdout


def test_a_book_draft_is_classified_a_sleeve_book_on_its_members_objective(
    runner: CliRunner, members: Path
) -> None:
    """The classifying model is offered a `sleeve_book` alone for a file that names members, and
    its answer is held to the members' objective; the file gets no strategy stub."""
    draft = {key: value for key, value in BOOK_DOC.items() if key not in CLASSIFIED}
    assert at(runner, members, "hyp", "add", book_file(members, base=draft)).exit_code == Exit.OK
    mocked.scripted(
        members,
        classify=[
            {
                "construct": {
                    "id": "sleeve_book",
                    "params": pairs({"weighting": "equal"}),
                },
                "objective": "wf_contribution_bps",
                "objective_params": {"min_delta": 0.0, "k_se": 0.5},
                "constraints": [
                    {"id": "strategy_integrity", "params": pairs()},
                    {"id": "edge_per_trade", "params": pairs({"min_bps": 0.0, "k_se": 0.0})},
                ],
                "rationale": "A file naming members is a book of them.",
            }
        ],
    )

    classified = at(runner, members, "classify", BOOK, "--json")

    assert classified.exit_code == Exit.OK, classified.stdout
    answer = payload(classified)
    assert answer["construct"]["id"] == "sleeve_book"
    assert answer["construct"]["params"] == {"weighting": "equal"}
    assert answer["objective"]["id"] == "wf_contribution_bps"
    assert (members / "hypotheses" / BOOK / "strategy.py").read_text(encoding="utf-8") == ""
