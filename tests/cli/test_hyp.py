"""`kanso hyp`: scaffolding, validating, registering, listing and retiring a hypothesis."""

from __future__ import annotations

from pathlib import Path

import yaml
from typer.testing import CliRunner

from kanso.errors import Exit

from .conftest import (
    HYP_ID,
    HYPOTHESIS,
    INSTRUMENT,
    RESEARCH,
    SHADOWING,
    at,
    payload,
    write_hypothesis,
)


def test_new_renders_the_three_scoped_files(runner: CliRunner, workspace: Path) -> None:
    result = at(runner, workspace, "hyp", "new", "trial_one", "--json")

    assert result.exit_code == Exit.OK
    document = payload(result)
    assert document["id"] == "trial_one"
    assert document["files"] == ["hypothesis.yaml", "program.md", "strategy.py"]
    assert Path(document["dir"]) == workspace / "hypotheses" / "trial_one"


def test_new_points_the_operator_at_the_next_command(runner: CliRunner, workspace: Path) -> None:
    result = at(runner, workspace, "hyp", "new", "trial_one")

    assert result.exit_code == Exit.OK
    assert "kanso hyp add" in result.stdout


def test_new_scaffolds_a_forecast_with_its_protocol_and_a_forecaster(
    runner: CliRunner, workspace: Path
) -> None:
    result = at(runner, workspace, "hyp", "new", "trial_one", "--forecast", "--json")

    assert result.exit_code == Exit.OK, result.stdout
    directory = Path(payload(result)["dir"])
    assert "research protocol for forecast" in (directory / "program.md").read_text()
    assert "def forecast(" in (directory / "strategy.py").read_text()


def test_new_refuses_an_id_that_is_not_one(runner: CliRunner, workspace: Path) -> None:
    result = at(runner, workspace, "hyp", "new", "Not An Id", "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "a-z" in payload(result)["remedy"]


def test_new_refuses_to_write_over_an_existing_hypothesis(
    runner: CliRunner, workspace: Path
) -> None:
    assert at(runner, workspace, "hyp", "new", "trial_one").exit_code == Exit.OK

    result = at(runner, workspace, "hyp", "new", "trial_one", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "scaffolded once" in payload(result)["error"]


def test_validate_reports_the_hypothesis_and_changes_nothing(
    runner: CliRunner, loaded: Path
) -> None:
    from kanso.state import StateStore

    path = write_hypothesis(loaded)

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.OK
    document = payload(result)
    assert document["id"] == HYP_ID
    assert document["universe"] == [INSTRUMENT]
    assert document["construct"] == "sleeve"
    assert document["objective"] == "net_edge_bps"
    assert document["constraints"] == ["strategy_integrity", "min_trades"]
    with StateStore(loaded / "state.db") as store:
        assert store.connection.execute("SELECT count(*) FROM hypotheses").fetchone()[0] == 0


def test_validate_and_add_carry_the_warnings_a_file_is_admitted_with(
    runner: CliRunner, loaded: Path
) -> None:
    """A tick hypothesis over quotes and prints resolves to the print rule, and with no maker
    schedule its resting fills are charged as any fill at their price: admitted, and said."""
    path = write_hypothesis(
        loaded,
        resolution="tick",
        data_requirements=["quote", "trade"],
        costs={"commission_bps": 0.0, "slippage_bps": 0.0, "spread": "quotes", "latency_ms": 20},
    )

    validated = at(runner, loaded, "hyp", "validate", path, "--json")
    added = at(runner, loaded, "hyp", "add", path, "--json")
    plain = at(runner, loaded, "hyp", "validate", path)

    assert validated.exit_code == added.exit_code == plain.exit_code == Exit.OK
    (warning,) = payload(validated)["warnings"]
    assert warning.startswith("costs: no maker_bps or maker_per_share on ")
    assert payload(added)["warnings"] == [warning]
    assert f"warning {warning}" in " ".join(plain.output.split())
    clean = at(runner, loaded, "hyp", "validate", write_hypothesis(loaded), "--json")
    assert payload(clean)["warnings"] == []


def test_validate_refuses_a_tick_hypothesis_with_no_latency(
    runner: CliRunner, loaded: Path
) -> None:
    path = write_hypothesis(
        loaded,
        resolution="tick",
        data_requirements=["quote", "trade"],
        costs={"commission_bps": 0.0, "slippage_bps": 0.0, "spread": "quotes"},
    )

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert payload(result)["error"].startswith("costs.latency_ms: 0 on ")
    assert "state costs.latency_ms" in payload(result)["remedy"]


TICK_BARS = {
    "resolution": "tick",
    "data_requirements": ["trade", "bar"],
    "costs": {
        "commission_bps": 0.0,
        "slippage_bps": 0.0,
        "spread": "fixed_bps",
        "fixed_bps": 1.0,
        "latency_ms": 20,
    },
}


def test_validate_refuses_bars_beside_ticks_at_no_size_and_names_the_size_once_stated(
    runner: CliRunner, loaded: Path
) -> None:
    """The combination that passed validation, and that `research begin` then refused for want
    of a snapshot at `tick`, is refused here with the remedy, and the file that follows it is
    reported with the size its bars are read at."""
    refused = at(runner, loaded, "hyp", "validate", write_hypothesis(loaded, **TICK_BARS), "--json")
    path = write_hypothesis(loaded, **TICK_BARS, bar_resolution="1m")
    stated = at(runner, loaded, "hyp", "validate", path, "--json")
    plain = at(runner, loaded, "hyp", "validate", path)

    assert refused.exit_code == Exit.VALIDATION
    assert "bar_resolution: resolution 'tick' is no bar size" in payload(refused)["error"]
    assert payload(refused)["remedy"].startswith("state bar_resolution")
    assert stated.exit_code == Exit.OK
    assert (payload(stated)["resolution"], payload(stated)["bar_resolution"]) == ("tick", "1m")
    assert "tick, bars at 1m · trade, bar" in plain.output
    clean = at(runner, loaded, "hyp", "validate", write_hypothesis(loaded), "--json")
    assert payload(clean)["bar_resolution"] is None


def test_validate_refuses_a_rate_below_what_a_cancel_spends(
    runner: CliRunner, loaded: Path
) -> None:
    """A bucket of one token never holds the two requests a cancel spends: the sleeve's first
    cancel would wait for ever and every entry and modify behind it be dropped, so the file is
    refused before anything runs, naming both keys, both figures and the venue."""
    path = write_hypothesis(
        loaded,
        costs={
            "commission_bps": 0.5,
            "slippage_bps": 1.0,
            "spread": "fixed_bps",
            "fixed_bps": 2,
            "orders_per_minute": 1,
            "requests_per_cancel": 2,
        },
    )

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert payload(result)["error"].startswith(
        "costs.orders_per_minute: 1 on SIM is below costs.requests_per_cancel: 2; a bucket of 1 "
        "token(s) never holds the 2 one cancel spends"
    )
    assert payload(result)["remedy"].startswith(
        "state costs.orders_per_minute of at least 2 — the share of the account's rate this "
        "sleeve may spend — in the hypothesis costs or under venues.SIM.costs"
    )


def test_validate_refuses_a_period_target_with_no_base_and_admits_one_that_states_it(
    runner: CliRunner, loaded: Path
) -> None:
    """What the "+10%" of a weekly target is a percent of is the operator's to state: a target
    without `of` is refused naming the key, and the same file stating it validates."""
    target = {"period": "week", "opens": "Mon 04:00", "tz": "America/New_York", "target_bp": 1000}

    refused = at(
        runner, loaded, "hyp", "validate", write_hypothesis(loaded, period_target=target), "--json"
    )
    stated = write_hypothesis(loaded, period_target={**target, "of": "capital"})
    admitted = at(runner, loaded, "hyp", "validate", stated, "--json")

    assert refused.exit_code == Exit.VALIDATION
    assert "hypothesis.yaml: period_target: states no of; every key" in payload(refused)["error"]
    assert "of: capital or of: period_open" in payload(refused)["remedy"]
    assert admitted.exit_code == Exit.OK, admitted.stdout


def test_a_data_type_a_vendor_adapter_registers_is_admissible(
    runner: CliRunner, loaded: Path
) -> None:
    """A type introduced by an adapter is known to validation before anything has loaded it.

    Registration happens when the adapter's loaders are listed, which costs no credential,
    so a hypothesis may require a vendor's own type in a workspace holding none.
    """
    path = write_hypothesis(loaded, data_requirements=["bar", "financial_statement"])

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.OK, result.stdout


def test_validate_refuses_a_hypothesis_whose_universe_does_not_resolve(
    runner: CliRunner, loaded: Path
) -> None:
    path = write_hypothesis(loaded, universe=["GONE.SIM"])

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "GONE.SIM" in payload(result)["error"]


def test_validate_refuses_an_account_currency_the_engine_does_not_register(
    runner: CliRunner, loaded: Path
) -> None:
    config = loaded / "kanso.toml"
    text = config.read_text(encoding="utf-8").replace('currency = "USD"', 'currency = "USTD"')
    config.write_text(text, encoding="utf-8")
    path = write_hypothesis(loaded)

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert "'USTD'" in payload(result)["error"]
    assert "[research] currency in kanso.toml" in payload(result)["remedy"]


def test_validate_refuses_a_strategy_that_binds_a_name_its_base_owns(
    runner: CliRunner, loaded: Path
) -> None:
    """The baseline card would refuse it, so the operator hears it before a run begins; `add`
    pins the hypothesis file alone, because the strategy is the loop's to change."""
    path = write_hypothesis(loaded, SHADOWING)

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    error = payload(result)["error"]
    assert f"hypotheses/{HYP_ID}/strategy.py" in error
    assert "line 14: '_close' belongs to KansoStrategy, and binding 'self._close'" in error
    assert f"kanso hyp validate hypotheses/{HYP_ID}/hypothesis.yaml" in payload(result)["remedy"]
    assert at(runner, loaded, "hyp", "add", path).exit_code == Exit.OK


FORECAST_FILE = {
    **{
        key: value
        for key, value in HYPOTHESIS.items()
        if key not in ("costs", "risk_limits", "construct", "objective", "constraints")
    },
    "horizon": "11d",
    "resolution": "30m",
    "windows": {
        "research": {"start": str(RESEARCH[0]), "end": str(RESEARCH[1])},
        "certification": {"start": "2024-06-03", "end": "2024-06-28"},
        "forward": {"start": "2024-07-01"},
    },
    "warmup": {"sessions": 510},
    "forecast": {
        "target": {
            "instrument": INSTRUMENT,
            "quantity": "realised_variance",
            "params": {"grid": "30m", "gap": True, "span": "day"},
        },
        "functional": "mean",
        "horizons": [1, 2, 3, 4, 5],
        "decision": {"before_close": "30m"},
        "panel": {"grid": "30m", "instruments": [INSTRUMENT]},
    },
}
"""A mean forecast of realised variance on the US equity calendar's sessions, warmed long
enough, beside nothing that trades: its 30m grid divides a full day and an early close, and
its horizon spans the eleven calendar days five sessions can reach."""


def test_validate_and_add_admit_a_forecast_the_workspace_answers_for(
    runner: CliRunner, loaded: Path
) -> None:
    """A forecast asks no venue model, cost or risk limit, so it is validated against what the
    workspace answers for its block and registered as a draft."""
    path = write_hypothesis(loaded, base=FORECAST_FILE)

    checked = at(runner, loaded, "hyp", "validate", path, "--json")
    added = at(runner, loaded, "hyp", "add", path, "--json")

    assert checked.exit_code == Exit.OK, checked.stdout
    assert payload(checked)["warnings"] == []
    assert added.exit_code == Exit.OK, added.stdout
    shown = payload(at(runner, loaded, "hyp", "show", HYP_ID, "--json"))
    assert (shown["status"], shown["pinned"]) == ("draft", True)


def test_validate_refuses_a_forecast_the_workspace_cannot_answer_for(
    runner: CliRunner, loaded: Path
) -> None:
    """A grid finer than the bars the panel reads is refused (exit 3) with its remedy, and
    nothing is registered."""
    from kanso.state import StateStore

    path = write_hypothesis(loaded, base={**FORECAST_FILE, "resolution": "1h"})

    for command in ("validate", "add"):
        result = at(runner, loaded, "hyp", command, path, "--json")

        assert result.exit_code == Exit.VALIDATION, (command, result.stdout)
        assert payload(result)["error"] == (
            "forecast.panel.grid: 30m is not a whole number of the 1h bars the panel reads"
        )
        assert "a whole multiple of resolution 1h" in payload(result)["remedy"]
    with StateStore(loaded / "state.db") as store:
        assert store.connection.execute("SELECT count(*) FROM hypotheses").fetchone()[0] == 0


def test_a_forecast_horizon_short_of_its_deepest_outcome_is_refused_as_the_page_shows(
    runner: CliRunner, loaded: Path
) -> None:
    """Five sessions from the Friday before Christmas 2022 reach eleven calendar days, so a week
    is refused naming the stretch and the days to write, line for line as the workspace page
    shows it."""
    windows = {
        "research": {"start": "2022-06-01", "end": "2023-05-31"},
        "certification": {"start": "2023-07-10", "end": "2023-09-29"},
        "forward": {"start": "2023-10-02"},
    }
    week = {**FORECAST_FILE, "id": "fc_rv", "windows": windows, "horizon": "1w"}
    path = write_hypothesis(loaded, base=week)

    result = at(runner, loaded, "hyp", "validate", path)

    assert result.exit_code == Exit.VALIDATION, result.stderr
    typed = "$ kanso hyp validate hypotheses/fc_rv/hypothesis.yaml"
    shown = "\n".join([typed, *result.stderr.splitlines()])
    page = (Path(__file__).resolve().parents[2] / "docs" / "workspace.md").read_text("utf-8")
    assert f"{shown}\n" in page


def test_add_registers_the_file_under_the_sha_of_its_bytes(runner: CliRunner, loaded: Path) -> None:
    from hashlib import sha256

    path = write_hypothesis(loaded)

    result = at(runner, loaded, "hyp", "add", path, "--json")

    assert result.exit_code == Exit.OK
    document = payload(result)
    # The fixture file carries a classification, and a file that states one registers as
    # classified: the operator has said what the thesis is, so no model need repeat it.
    assert document["status"] == "classified"
    assert document["hypothesis_sha"] == sha256(path.read_bytes()).hexdigest()
    assert document["pinned"] is True


def test_add_of_an_edited_file_re_pins_it(runner: CliRunner, loaded: Path) -> None:
    path = write_hypothesis(loaded)
    first = payload(at(runner, loaded, "hyp", "add", path, "--json"))
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    document["title"] = "Demo: the same idea, better said"
    path.write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")

    second = payload(at(runner, loaded, "hyp", "add", path, "--json"))

    assert second["hypothesis_sha"] != first["hypothesis_sha"]
    assert second["status"] == "classified"


def test_add_is_refused_while_a_run_is_active(runner: CliRunner, registered: Path) -> None:
    """A run is pinned to the bytes it began with, so the pin does not move under it."""
    assert at(runner, registered, "research", "begin", HYP_ID).exit_code == Exit.OK

    result = at(
        runner,
        registered,
        "hyp",
        "add",
        registered / "hypotheses" / HYP_ID / "hypothesis.yaml",
        "--json",
    )

    assert result.exit_code == Exit.PRECONDITION
    assert "active run" in payload(result)["error"]


def test_show_and_add_say_which_keep_rule_judges_the_cards(
    runner: CliRunner, registered: Path
) -> None:
    """A hypothesis pinned before pins recorded a keep rule is judged under the floored rule
    its `k_se` was chosen for, and `hyp show` says so; `hyp add` moves it to the paired rule
    and prints how often that `k_se` keeps a change worth nothing."""
    import sqlite3

    with sqlite3.connect(registered / "state.db") as connection:
        connection.execute("UPDATE hypotheses SET pins = json_remove(pins, '$.keep_rule')")
    shown = at(runner, registered, "hyp", "show", HYP_ID)
    assert "own_floor · pinned before the bar was struck on the error of the difference" in (
        shown.stdout
    )
    assert payload(at(runner, registered, "hyp", "show", HYP_ID, "--json"))["keep_rule"] == (
        "own_floor"
    )

    added = at(
        runner, registered, "hyp", "add", registered / "hypotheses" / HYP_ID / "hypothesis.yaml"
    )

    assert added.exit_code == Exit.OK
    assert "paired · k_se 0.5 errors of the difference from the best" in added.stdout
    assert "kept about 0.31 of the time" in added.stdout
    assert payload(at(runner, registered, "hyp", "show", HYP_ID, "--json"))["keep_rule"] == (
        "paired"
    )


def test_show_lists_every_registration(runner: CliRunner, registered: Path) -> None:
    result = at(runner, registered, "hyp", "show", "--json")

    assert result.exit_code == Exit.OK
    [entry] = payload(result)["hypotheses"]
    assert entry["id"] == HYP_ID
    assert entry["status"] == "classified"


def test_show_of_one_reports_its_pins_and_its_best(runner: CliRunner, registered: Path) -> None:
    result = at(runner, registered, "hyp", "show", HYP_ID)

    assert result.exit_code == Exit.OK
    assert "classified" in result.stdout
    assert "no keep yet" in result.stdout
    assert "none active" in result.stdout
    assert "prior_trials" not in result.stdout, "a file that states no grid prints no line"


def test_validate_add_and_show_carry_the_grid_a_file_declares(
    runner: CliRunner, loaded: Path
) -> None:
    """The count, the evidence and its digest, in the JSON and on one line; a file stating
    none carries `null` and no line."""
    from hashlib import sha256

    grid = b"# pre-registered: 27 settings\n"
    (loaded / "evidence").mkdir()
    (loaded / "evidence" / "grid.md").write_bytes(grid)
    digest = sha256(grid).hexdigest()
    block = {"count": 27, "source": "evidence/grid.md", "sha256": digest}
    line = f"27 · evidence/grid.md · {digest[:7]}"
    plain = write_hypothesis(loaded, id="demo_plain")
    path = write_hypothesis(loaded, prior_trials=block)

    checked = at(runner, loaded, "hyp", "validate", path, "--json")
    said = at(runner, loaded, "hyp", "validate", path)
    added = at(runner, loaded, "hyp", "add", path, "--json")
    repinned = at(runner, loaded, "hyp", "add", path)
    assert at(runner, loaded, "hyp", "add", plain).exit_code == Exit.OK
    one = at(runner, loaded, "hyp", "show", HYP_ID, "--json")
    shown = at(runner, loaded, "hyp", "show", HYP_ID)
    listed = at(runner, loaded, "hyp", "show", "--json")

    assert (checked.exit_code, said.exit_code, added.exit_code) == (Exit.OK,) * 3
    assert payload(checked)["prior_trials"] == payload(added)["prior_trials"] == block
    assert "prior_trials" in said.stdout and line in said.stdout
    assert repinned.exit_code == Exit.OK
    assert "prior_trials" in repinned.stdout and line in repinned.stdout
    assert payload(one)["prior_trials"] == block
    assert "prior_trials" in shown.stdout and line in shown.stdout
    assert {entry["id"]: entry["prior_trials"] for entry in payload(listed)["hypotheses"]} == {
        HYP_ID: block,
        "demo_plain": None,
    }


def test_validate_refuses_a_grid_whose_evidence_hashes_otherwise(
    runner: CliRunner, loaded: Path
) -> None:
    (loaded / "evidence").mkdir()
    (loaded / "evidence" / "grid.md").write_bytes(b"# edited after the count was stated\n")
    path = write_hypothesis(
        loaded, prior_trials={"count": 27, "source": "evidence/grid.md", "sha256": "3f" * 32}
    )

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert payload(result)["error"].startswith("prior_trials.sha256: the bytes of evidence/grid.md")
    assert "shasum -a 256" in payload(result)["remedy"]


def test_show_of_an_unregistered_id_is_a_precondition_failure(
    runner: CliRunner, workspace: Path
) -> None:
    result = at(runner, workspace, "hyp", "show", "nobody", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "kanso hyp add" in payload(result)["remedy"]


def test_an_empty_registry_lists_nothing(runner: CliRunner, workspace: Path) -> None:
    result = at(runner, workspace, "hyp", "show")

    assert result.exit_code == Exit.OK
    assert "none registered" in result.stdout


def test_retire_ends_a_hypothesis_and_leaves_its_records(
    runner: CliRunner, registered: Path
) -> None:
    result = at(runner, registered, "hyp", "retire", HYP_ID, "--json")

    assert result.exit_code == Exit.OK
    assert payload(result)["status"] == "retired"
    assert (registered / "hypotheses" / HYP_ID / "hypothesis.yaml").is_file()


def test_resume_puts_a_retired_hypothesis_back_and_names_the_next_step(
    runner: CliRunner, registered: Path
) -> None:
    at(runner, registered, "hyp", "retire", HYP_ID, "--json")

    result = at(runner, registered, "hyp", "resume", HYP_ID, "--json")

    assert result.exit_code == Exit.OK
    assert payload(result)["status"] == "researching"
    assert payload(result)["was"] == "retired"
    plain = at(runner, registered, "hyp", "resume", HYP_ID)
    assert plain.exit_code == Exit.PRECONDITION, "twice is a no-op it says out loud"


def test_retire_of_an_unregistered_id_is_a_precondition_failure(
    runner: CliRunner, workspace: Path
) -> None:
    result = at(runner, workspace, "hyp", "retire", "nobody", "--json")

    assert result.exit_code == Exit.PRECONDITION
    assert "not a registered hypothesis" in payload(result)["error"]


def test_a_registration_shows_the_best_once_a_card_has_kept(
    runner: CliRunner, registered: Path
) -> None:
    from .conftest import REVERTING, edit

    assert at(runner, registered, "research", "begin", HYP_ID).exit_code == Exit.OK
    edit(registered, REVERTING)
    assert at(runner, registered, "research", "card", HYP_ID, "--desc", "fade").exit_code == Exit.OK

    result = at(runner, registered, "hyp", "show", HYP_ID, "--json")

    document = payload(result)
    assert document["best_sha"] is not None
    assert document["best_metric"] > 0
    assert f"{document['best_sha'][:7]} at " in at(runner, registered, "hyp", "show", HYP_ID).stdout


def test_the_scaffold_filled_in_without_costs_is_refused_naming_the_fixed_spread(
    runner: CliRunner, loaded: Path
) -> None:
    """A bar-only hypothesis has no quotes to take a spread from, so the scaffold's own defaults
    do not validate: the operator must write `fixed_bps`, as the scaffold's comment says."""
    import re

    assert at(runner, loaded, "hyp", "new", "mr_draft").exit_code == Exit.OK
    path = loaded / "hypotheses" / "mr_draft" / "hypothesis.yaml"
    text = path.read_text(encoding="utf-8")
    filled = {
        "title": 'title: "draft"',
        "thesis": 'thesis: "it reverts"',
        "mechanism": "mechanism: mean_reversion",
        "universe": f"universe: [{INSTRUMENT}]",
        "horizon": "horizon: 30m",
        "resolution": "resolution: 1m",
    }
    for key, line in filled.items():
        text = re.sub(rf"^{key}:.*$", line, text, count=1, flags=re.M)
    text = text.replace(
        "research:      {start: , end: }", "research:      {start: 2024-01-02, end: 2024-06-28}"
    )
    text = text.replace(
        "certification: {start: , end: }", "certification: {start: 2024-07-01, end: 2024-09-30}"
    )
    text = text.replace("forward:       {start: }", "forward:       {start: 2024-10-01}")
    path.write_text(text, encoding="utf-8")

    result = at(runner, loaded, "hyp", "validate", path, "--json")

    assert result.exit_code == Exit.VALIDATION
    assert payload(result)["error"].startswith("costs.fixed_bps: no value declared")
    assert "fixed_bps" in "\n".join(line for line in text.splitlines() if line.startswith("#"))
