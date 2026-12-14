"""The five task classes: their prompts, their schemas and the stability of the prefix."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from kanso.models import ANSWER_SCHEMAS, INSTRUCTIONS, CallInputs, build, canonical, validate
from kanso.models.tasks import (
    PARAM_PAIRS,
    VARIANTS,
    classify_schema,
    collapse,
    instruction,
    propose_schema,
)
from kanso.schemas.models import ROUTING_DEFAULTS, TASK_CLASSES, Route, TaskClass
from kanso.workspace import TEMPLATES

ROUTE = Route(tier="mid", effort="medium", max_output=4096)


def inputs(**changes: Any) -> CallInputs:
    base: dict[str, Any] = {
        "subject": "demo_mr",
        "stable": {"thesis": "reverts within four sessions", "horizon": "1d"},
        "dynamic": {"cards": []},
    }
    base.update(changes)
    return CallInputs(**base)


def test_every_task_class_has_an_instruction_and_a_schema() -> None:
    assert set(INSTRUCTIONS) == set(TASK_CLASSES)
    assert set(ANSWER_SCHEMAS) == set(TASK_CLASSES)


def test_the_classify_instruction_states_the_keep_rule_bounds_the_wire_no_longer_can() -> None:
    """The two bounds left the schema when a provider refused the keyword that carried them.

    `minimum` is not a keyword a provider accepts, so `min_delta` and `k_se` go out as bare
    numbers and the only place a model is told their range is the instruction. Prose is not
    machine-checked, so this reads the range off `ObjectiveParams` itself: a bound loosened
    or tightened in the data model and not mirrored here fails, and so does deleting the
    sentence, which would otherwise leave the model told neither bound by anything.
    """
    from kanso.schemas.hypothesis import ObjectiveParams

    bounds = {
        name: {
            key: getattr(meta, key)
            for meta in field.metadata
            for key in ("ge", "gt")
            if hasattr(meta, key)
        }
        for name, field in ObjectiveParams.model_fields.items()
    }
    assert bounds["min_delta"] == {"ge": 0} and bounds["k_se"] == {"gt": 0}, (
        "the keep rule's bounds moved; the instruction below must move with them"
    )
    said = INSTRUCTIONS["classify"]
    assert "`min_delta` is zero or more" in said
    assert "`k_se` is above zero" in said
    assert "the schema states no numeric range" in said, (
        "the instruction must say why it carries the bounds, or a reader will put them back "
        "on the wire and earn a 400"
    )


def test_no_prompt_or_schema_mentions_the_spec() -> None:
    """Nothing that outlives the build may point at the document that drove it."""
    for text in INSTRUCTIONS.values():
        assert "SPEC" not in text


def test_a_forecast_is_told_it_answers_where_a_strategy_trades() -> None:
    """A forecaster's lane proposes, judges and explores under texts of its own, which name the
    forecaster's contract and nothing that trades; every other task class sends its one text,
    which says what a forecast is where the task meets one."""
    assert set(VARIANTS) == {"forecast"}
    assert set(VARIANTS["forecast"]) == {"propose", "align_check", "explore"}
    for task in TASK_CLASSES:
        sent = build(task, ROUTE, inputs(variant="forecast")).system
        assert sent.startswith(instruction(task, "forecast"))
        assert instruction(task, None) == INSTRUCTIONS[task]
        if task in VARIANTS["forecast"]:
            assert instruction(task, "forecast") != INSTRUCTIONS[task]
            assert "forecaster" in instruction(task, "forecast")
            assert "SPEC" not in instruction(task, "forecast")
        else:
            assert instruction(task, "forecast") == INSTRUCTIONS[task]
    assert (
        build("propose", ROUTE, inputs()).system
        != build("propose", ROUTE, inputs(variant="forecast")).system
    )
    assert "forecast" in INSTRUCTIONS["classify"] and "skill_" in INSTRUCTIONS["classify"]
    assert "forecast_calibration" in INSTRUCTIONS["classify"]
    assert "places no order" in INSTRUCTIONS["certify_plan"]


def test_a_forecast_explore_keeps_only_fields_a_forecast_may_state() -> None:
    """The forecast `explore` text names the fields its candidate keeps from the parent; each
    is one a forecast may state, so the model is never told to keep `bar_resolution`, which
    `hyp validate` refuses beside a `forecast` block."""
    from kanso.schemas.hypothesis import _NOT_A_FORECAST

    text = instruction("explore", "forecast")
    start = text.index("keeps its `forecast` block")
    kept = re.findall(r"`(\w+)`", text[start : text.index(" — ", start)])
    assert kept and "forecast" in kept
    assert not set(kept) & set(_NOT_A_FORECAST), kept
    assert "states no `bar_resolution`" in text


def test_the_system_turn_is_byte_stable_across_a_subject() -> None:
    first = build("propose", ROUTE, inputs(dynamic={"cards": [1]}))
    second = build("propose", ROUTE, inputs(dynamic={"cards": [2, 3], "crash": "boom"}))
    assert first.system == second.system
    assert first.user != second.user


def test_the_stable_half_is_order_independent() -> None:
    """A mapping built in a different order must render the same bytes, or no cache hits."""
    one = build("classify", ROUTE, inputs(stable={"a": 1, "b": 2}))
    two = build("classify", ROUTE, inputs(stable={"b": 2, "a": 1}))
    assert one.system == two.system


def test_the_call_carries_the_route_it_was_built_from() -> None:
    call = build("align_check", ROUTING_DEFAULTS["align_check"], inputs())
    assert (call.tier, call.effort, call.max_output) == ("cheap", "none", 256)
    assert call.task_class == "align_check"


@pytest.mark.parametrize("width", [1, 2, 8])
def test_a_call_that_asks_for_several_answers_is_capped_for_each(width: int) -> None:
    """A route's cap is what one answer may spend, thinking included. Before this a turn of
    eight proposals went out under one proposal's 4096 tokens, where eight diffs of a
    several-hundred-line strategy and the thinking beside them do not fit, and an answer cut
    off is not JSON: the turn climbed the ladder and failed the step."""
    call = build("propose", ROUTE, inputs(answer_schema=propose_schema(width), answers=width))
    assert call.max_output == ROUTE.max_output * width
    assert call.retrying(["no"]).max_output == call.at("frontier").max_output == call.max_output


def test_the_system_turn_holds_the_instruction_the_schema_and_the_subject() -> None:
    call = build("classify", ROUTE, inputs())
    assert INSTRUCTIONS["classify"] in call.system
    assert '"objective_params"' in call.system
    assert "demo_mr" in call.system
    assert "reverts within four sessions" in call.system


def test_the_classify_answer_names_its_objective_from_the_ids_it_is_given() -> None:
    """The hypothesis decides which objectives are admissible; the wire holds the model to
    them. With none to name, the field stays a string and the caller's check refuses it."""
    narrowed = classify_schema(["net_edge_bps", "wf_contribution_bps"])

    assert narrowed["properties"]["objective"] == {  # type: ignore[index]
        "type": "string",
        "enum": ["net_edge_bps", "wf_contribution_bps"],
    }
    assert "objective" in ANSWER_SCHEMAS["classify"]["required"]  # type: ignore[operator]
    assert ANSWER_SCHEMAS["classify"]["properties"]["objective"] == {  # type: ignore[index]
        "type": "string",
        "minLength": 1,
    }, "the shared schema is not narrowed by a call"
    assert classify_schema([]) is ANSWER_SCHEMAS["classify"]


def test_a_proposal_owes_at_least_one_tag_from_the_vocabulary() -> None:
    """The tags are the key of the coverage table, so every card must carry one on the
    wire — as an enum array, the one shape a provider accepts and a free string is not."""
    from kanso.schemas import TAGS

    schema = ANSWER_SCHEMAS["propose"]
    answer: dict[str, Any] = {"desc": "widen the band", "diff": "--- a\n+++ b\n"}
    assert any("tags" in complaint for complaint in validate(answer, schema))
    assert any("tags" in c for c in validate({**answer, "tags": []}, schema))
    assert any("tags" in c for c in validate({**answer, "tags": ["clever"]}, schema))
    assert validate({**answer, "tags": ["exit_stop", "horizon_shorter"]}, schema) == []
    assert schema["properties"]["tags"]["items"]["enum"] == list(TAGS)  # type: ignore[index]
    assert "`coverage`" in INSTRUCTIONS["propose"]
    assert "`structural` phase" in INSTRUCTIONS["propose"], "a refusal is never hidden"


def test_the_proposer_is_told_how_to_read_an_earlier_direction() -> None:
    """A proposal walked back into a direction an earlier run of its
    hypothesis was rewound for and was carded, a trial, before any check could rewind it — one
    hypothesis changed its exit in eight keeps across runs. The lines it is now shown are data
    it reads as it likes unless it is told what each part means and what the check does with
    such a change."""
    said = INSTRUCTIONS["propose"]
    assert "`rewound_in_earlier_runs`, when given, is one line for each direction" in said
    assert "newest first and each once: the run's tag and the reason the alignment check" in said
    assert "a change that returns in one of those directions is rewound again unless" in said
    assert (
        "a line marked `under another program.md` or `under another hypothesis.yaml` was "
        "refused under files this run does not pin, and this run's may permit it"
    ) in said
    assert "do not spend one in a direction already refused" in said


EXPLORATION: dict[str, Any] = {
    "id": "demo_breakout",
    "hypothesis_yaml": "id: demo_breakout\n",
    "program_md": "# program\n",
    "strategy_py": "class Strategy: ...\n",
    "rationale": "the parent only faded falls; this buys the break",
    "tags": ["signal_breakout"],
}


@pytest.mark.parametrize("missing", sorted(EXPLORATION))
def test_an_exploration_owes_every_field(missing: str) -> None:
    schema = ANSWER_SCHEMAS["explore"]
    answer = {key: value for key, value in EXPLORATION.items() if key != missing}

    assert validate(answer, schema) == [f"the answer: {missing!r} is required and missing"]


def test_an_exploration_owes_a_bounded_rationale_and_tags_from_the_vocabulary() -> None:
    """The decisions pin the answer: one candidate whole, a rationale an inbox line can
    carry, tags from the vocabulary the coverage table is keyed by, and nothing else."""
    from kanso.schemas import TAGS

    schema = ANSWER_SCHEMAS["explore"]
    assert validate(EXPLORATION, schema) == []
    assert validate({**EXPLORATION, "rationale": "r" * 240}, schema) == []
    assert validate({**EXPLORATION, "rationale": "r" * 241}, schema) == [
        "the answer.rationale: 241 characters, and at most 240 are allowed"
    ]
    assert any("tags" in c for c in validate({**EXPLORATION, "tags": []}, schema))
    assert any("tags" in c for c in validate({**EXPLORATION, "tags": ["clever"]}, schema))
    assert validate({**EXPLORATION, "also": "a second candidate"}, schema) == [
        "the answer: 'also' is not a field of this object"
    ]
    assert schema["properties"]["tags"]["items"]["enum"] == list(TAGS)  # type: ignore[index]


def test_the_explorer_is_told_to_keep_its_parent_s_mechanism() -> None:
    """The old sentences invited the three momentum drafts the operator rejected: an idea
    that "tests a mechanism the parent's cards have not reached", in a file following the
    parent's "with your `id`, your thesis and mechanism"."""
    said = " ".join(INSTRUCTIONS["explore"].split())

    assert (
        "Keep the parent's `mechanism`, or take one listed in `mechanisms`; any other is refused."
    ) in said
    assert "State in `thesis` the entry, exit, filter or timing your seed tests" in said
    assert "another entry, exit, filter, timing or reading of the effect its thesis names" in said
    assert "tests a mechanism the parent's cards have not reached" not in said
    assert "your thesis and mechanism" not in said


def test_the_explorer_is_told_its_seed_is_measured_as_the_parent_s_card() -> None:
    """A seed is run once under the parent's file before the draft is written, so it is told
    what that file confines it to and what refuses it, rather than learning it from a
    complaint after the run."""
    said = " ".join(INSTRUCTIONS["explore"].split())

    assert (
        "Keep the parent's `windows`, `resolution` and `bar_resolution`, and keep or narrow its "
        "`universe` and `data_requirements`"
    ) in said
    assert "Your `strategy_py` is run once as one more card of the parent" in said
    assert "A seed whose book and score repeat a card the parent already ran is refused" in said
    assert "What it scores reaches the operator with the draft." in said
    assert "unless the rationale says why a change is the idea" not in said


def test_an_empty_dynamic_half_still_asks_for_an_answer() -> None:
    call = build("classify", ROUTE, inputs(dynamic={}))
    assert call.user == "Answer for the facts already given."


def test_retrying_appends_the_complaints_and_leaves_the_prefix_alone() -> None:
    call = build("propose", ROUTE, inputs())
    retry = call.retrying(["the answer: 'diff' is required and missing"])
    assert retry.system == call.system
    assert retry.user.startswith(call.user)
    assert "'diff' is required and missing" in retry.user
    assert (retry.tier, retry.effort, retry.max_output) == (
        call.tier,
        call.effort,
        call.max_output,
    )


def test_escalating_changes_the_tier_and_nothing_else() -> None:
    call = build("propose", ROUTE, inputs())
    higher = call.at("frontier")
    assert higher.tier == "frontier"
    assert (higher.system, higher.user, higher.effort, higher.max_output) == (
        call.system,
        call.user,
        call.effort,
        call.max_output,
    )


def test_canonical_renders_a_date_rather_than_failing() -> None:
    assert canonical({"start": date(2024, 1, 2)}) == '{\n  "start": "2024-01-02"\n}'


@pytest.mark.parametrize("task", TASK_CLASSES)
def test_a_dated_value_anywhere_in_the_facts_still_builds(task: TaskClass) -> None:
    call = build(task, ROUTE, inputs(stable={"window": {"start": date(2024, 1, 1)}}))
    assert "2024-01-01" in call.system


# --- the parameter map, on the wire and back -----------------------------------

CLASSIFY: dict[str, Any] = ANSWER_SCHEMAS["classify"]


def classification(construct_params: Any, constraint_params: Any) -> dict[str, Any]:
    """A classify answer carrying those two parameter values, whatever shape they are."""
    return {
        "construct": {"id": "sleeve", "params": construct_params},
        "objective": "net_edge_bps",
        "objective_params": {"min_delta": 0.0, "k_se": 1.0},
        "constraints": [{"id": "min_trades", "params": constraint_params}],
        "rationale": "a sleeve",
    }


def test_a_parameter_list_is_read_back_as_the_mapping_every_step_expects() -> None:
    """The pairs are transport: nothing past the router has ever seen one."""
    answer = classification(
        [{"name": "scope", "value": "time"}],
        [{"name": "min", "value": 30}, {"name": "strict", "value": True}],
    )
    assert validate(answer, CLASSIFY) == []

    collapsed, complaints = collapse(answer, CLASSIFY)

    assert complaints == []
    assert collapsed["construct"] == {"id": "sleeve", "params": {"scope": "time"}}
    assert collapsed["constraints"] == [{"id": "min_trades", "params": {"min": 30, "strict": True}}]
    assert collapsed["rationale"] == "a sleeve"


def test_an_empty_parameter_list_reads_back_as_an_empty_mapping() -> None:
    collapsed, complaints = collapse(classification([], []), CLASSIFY)
    assert complaints == []
    assert collapsed["construct"] == {"id": "sleeve", "params": {}}


def test_a_name_given_twice_is_a_complaint_rather_than_a_quiet_winner() -> None:
    """kanso has no rule saying the first wins, so the model is asked again instead."""
    answer = classification([], [{"name": "min", "value": 30}, {"name": "min", "value": 40}])
    assert validate(answer, CLASSIFY) == []

    _, complaints = collapse(answer, CLASSIFY)

    assert complaints == [
        "the answer.constraints[0].params: 'min' is named twice; give each parameter once"
    ]


def test_a_value_the_schema_says_nothing_about_is_carried_through() -> None:
    """Collapsing reads the parameter lists and rewrites nothing else."""
    collapsed, complaints = collapse({"kept": [1, 2], "also": {"a": "b"}}, {})
    assert (collapsed, complaints) == ({"kept": [1, 2], "also": {"a": "b"}}, [])


def test_a_parameter_value_that_is_not_a_list_of_pairs_is_left_where_it_is() -> None:
    """Only a caller that skipped the schema can produce one, and the schema reports it."""
    schema: dict[str, Any] = {"type": "object", "properties": {"params": PARAM_PAIRS}}
    assert collapse({"params": "not a list"}, schema) == ({"params": "not a list"}, [])
    assert collapse({"params": [7]}, schema) == ({"params": [7]}, [])


@given(
    st.dictionaries(
        st.text(min_size=1, max_size=8),
        st.one_of(st.integers(), st.text(max_size=8), st.booleans()),
        max_size=6,
    )
)
def test_a_parameter_mapping_survives_the_wire_shape_whole(params: dict[str, Any]) -> None:
    """What the model decided is what the step receives: every name, every type."""
    pairs = [{"name": name, "value": value} for name, value in params.items()]
    answer = classification(pairs, [])
    assert validate(answer, CLASSIFY) == []
    collapsed, complaints = collapse(answer, CLASSIFY)
    construct = collapsed["construct"]
    assert isinstance(construct, dict)
    assert construct["params"] == params
    assert complaints == []


def test_the_shipped_demo_script_answers_every_class_it_lists() -> None:
    """The demo must classify, plan, align and propose with no provider and no network."""
    script = yaml.safe_load((TEMPLATES / "demo" / "responses.yaml").read_text(encoding="utf-8"))
    assert set(script) <= set(TASK_CLASSES)
    for task, answers in script.items():
        for index, answer in enumerate(answers):
            assert validate(answer, ANSWER_SCHEMAS[task]) == [], f"{task}[{index}]"


def test_a_batch_propose_schema_is_a_list_and_one_card_is_the_object() -> None:
    assert propose_schema(1) is ANSWER_SCHEMAS["propose"]
    schema = propose_schema(3)
    assert schema["properties"]["proposals"]["maxItems"] == 3
    answer = {
        "proposals": [
            {"desc": "one", "diff": "--- a\n", "tags": ["refactor"]},
        ]
    }
    assert validate(answer, schema) == []


@given(st.dictionaries(st.text(max_size=8), st.integers(), max_size=6))
def test_canonical_is_the_same_bytes_for_the_same_content(mapping: dict[str, int]) -> None:
    shuffled = dict(reversed(list(mapping.items())))
    assert canonical(mapping) == canonical(shuffled)
