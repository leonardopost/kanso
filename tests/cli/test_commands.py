"""`kanso commands`: the command set, read off the application, held to `docs/cli.md`.

The listing is the parser walked, so it cannot miss a command; what it can get wrong is what a
command declares of itself. So the declarations are held to the page's table row for row, in
both directions, and the two a caller is most likely to lean on — that a command writes
nothing, and that it never opens the state store — are held to what running it does to a
workspace holding a registered, classified hypothesis.
"""

from __future__ import annotations

import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import pytest
import typer
from typer.testing import CliRunner

from kanso.cli import app
from kanso.cli.commands import EXIT_MEANINGS, TYPES, declares, listing, walk
from kanso.cli.context import STATE_DB
from kanso.errors import Exit
from tests.docs.test_pages import page, section

from .conftest import HYP_ID, at, payload, run

SECTION = "Discovering what this build can do"
TABLE = "### What each command declares"
ROW = re.compile(r"\| `([a-z ]+)` \| ([0-4 ]+) \| (yes|no) \| (yes|no) \| (yes|no) \|")


class Colour(StrEnum):
    """A parameter the parser reads as a choice."""

    RED = "red"
    BLUE = "blue"


UNIVERSAL = {Exit.OK, Exit.ERROR, Exit.PRECONDITION}
"""Open to every command: success, a fault, and the parser's own refusal of a usage error."""

OPEN = {*UNIVERSAL, Exit.VALIDATION}
"""Every code a command may end with: 4 is reserved, and no command declares it."""


def documented() -> list[dict[str, object]]:
    """The page's table, in the shape `kanso commands --json` states each command."""
    table = section(page("cli.md"), SECTION).split(TABLE, 1)[1]
    lines = [line for line in table.splitlines() if line.startswith("| `")]
    rows = [ROW.fullmatch(line) for line in lines]
    assert all(rows), [line for line, row in zip(lines, rows, strict=True) if row is None]
    return [
        {
            "name": row.group(1),
            "exits": [int(code) for code in row.group(2).split()],
            "calls_model": row.group(3) == "yes",
            "writes_workspace": row.group(4) == "yes",
            "reads_store": row.group(5) == "yes",
        }
        for row in rows
        if row is not None
    ]


def listed(runner: CliRunner) -> dict[str, Any]:
    result = run(runner, "commands", "--json")
    assert result.exit_code == Exit.OK, result.stdout
    return payload(result)


def declared(entry: dict[str, Any]) -> dict[str, object]:
    keys = ("name", "exits", "calls_model", "writes_workspace", "reads_store")
    return {key: entry[key] for key in keys}


def test_every_command_declares_what_the_page_states_of_it(runner: CliRunner) -> None:
    """A command added without a row, a row left for a command removed, or a declaration the
    page does not state fails here, naming the row the page needs."""
    commands = listed(runner)["commands"]
    undeclared = [entry["name"] for entry in commands if entry["exits"] is None]
    assert undeclared == []
    expected = [declared(entry) for entry in commands]
    assert documented() == expected, "\n".join(
        f"| `{row['name']}` | {' '.join(map(str, row['exits']))} | "  # type: ignore[call-overload]
        + " | ".join(
            "yes" if row[key] else "no"
            for key in ("calls_model", "writes_workspace", "reads_store")
        )
        + " |"
        for row in expected
    )


def test_every_command_takes_json_and_declares_the_universal_codes() -> None:
    for name, command in walk(typer.main.get_command(app)):
        assert any("--json" in param.opts for param in command.params), name
    for entry in documented():
        codes = entry["exits"]
        assert isinstance(codes, list)
        assert codes == sorted(set(codes)), entry["name"]
        assert UNIVERSAL <= set(codes) <= OPEN, entry["name"]


def test_the_exit_codes_mean_what_the_page_says() -> None:
    table = section(page("cli.md"), "Exit codes")
    stated = dict(re.findall(r"^\| ([0-9]) \| (.+) \|$", table, re.M))
    assert stated == {str(int(code)): meaning for code, meaning in EXIT_MEANINGS.items()}
    assert set(EXIT_MEANINGS) == set(Exit)


def test_the_listing_is_one_object_and_needs_no_workspace(
    runner: CliRunner, tmp_path: Path
) -> None:
    early = at(runner, tmp_path / "nowhere", "--json", "commands")
    late = at(runner, tmp_path / "nowhere", "commands", "--json")

    assert early.exit_code == late.exit_code == Exit.OK
    document = payload(late)
    assert payload(early) == document
    assert set(document) == {"kanso", "exit_codes", "global_options", "commands"}
    assert [option["name"] for option in document["global_options"]] == [
        "--workspace",
        "--json",
        "--version",
    ]
    names = [entry["name"] for entry in document["commands"]]
    assert names == sorted(names, key=lambda name: name.split())
    # A group that runs when named alone is a command, and so is each of its subcommands.
    assert {"inbox", "inbox ack", "data instruments resolve", "commands"} <= set(names)
    for entry in document["commands"]:
        assert all(option["name"] != "--json" for option in entry["options"]), entry["name"]
        assert entry["help"], entry["name"]


def test_an_entry_states_each_parameter_as_the_parser_holds_it(runner: CliRunner) -> None:
    commands = {entry["name"]: entry for entry in listed(runner)["commands"]}

    (ids,) = commands["data instruments resolve"]["arguments"]
    assert ids == {
        "name": "ID...",
        "type": "string",
        "required": False,
        "default": None,
        "many": True,
        "metavar": "ID...",
        "help": "Ids (default: the cache's own).",
    }
    (directory,) = commands["init"]["arguments"]
    assert directory["type"] == "path"
    demo = next(option for option in commands["init"]["options"] if option["name"] == "--demo")
    assert demo["flag"] is True and demo["default"] is False and demo["aliases"] == []
    plan = commands["cert plan"]
    assert plan["calls_model"] and plan["writes_workspace"] and plan["reads_store"]
    assert plan["help"].startswith("Decide what would count as proof")
    assert commands["strat retire"]["exits"] == [0, 1, 2, 3]
    used = {
        param["type"]
        for entry in commands.values()
        for param in [*entry["arguments"], *entry["options"]]
    }
    assert used <= set(TYPES.values())


def test_the_human_list_gives_each_command_a_line_and_its_help(runner: CliRunner) -> None:
    result = run(runner, "commands")

    assert result.exit_code == Exit.OK
    lines = result.stdout.splitlines()
    assert lines[0].startswith("commands")
    plan = next(line for line in lines if line.startswith("cert plan "))
    assert plan.endswith("exits 0 1 2 3 · model · writes · store")
    assert lines[lines.index(plan) + 1].strip().startswith("Decide what would count as proof")
    assert any(line.endswith("exits 0 1 2") for line in lines if line.startswith("commands "))


def test_a_command_that_declares_nothing_is_listed_all_the_same() -> None:
    """What a new command is before anyone states its codes: on the list, its four `null`, and
    the page's table failing until they are stated. The rest of the parser's shapes are here
    too: a choice, a default JSON has no type for, a flag with a negative form, a group that
    runs when named alone and one that does not."""
    probe = typer.Typer()
    group = typer.Typer()
    quiet = typer.Typer(no_args_is_help=True)
    probe.add_typer(group, name="box")
    probe.add_typer(quiet, name="quiet")

    @probe.callback()
    def root() -> None:
        """Not a command: the root carries the global options."""

    @probe.command("bare")
    def bare(
        where: Annotated[Path, typer.Option(help="A place.")] = Path("here"),
        colour: Annotated[Colour, typer.Option(help="A colour.")] = Colour.RED,
        loud: Annotated[bool, typer.Option("--loud/--soft", help="How.")] = False,
    ) -> None:
        pass

    @group.callback(invoke_without_command=True)
    @declares(exits=(0, 1, 2), calls_model=False, writes_workspace=False, reads_store=False)
    def box() -> None:
        """Open the box."""

    @quiet.command("hush")
    @declares(exits=(0, 1, 2, 3), calls_model=True, writes_workspace=True, reads_store=True)
    def hush() -> None:
        """Hush."""

    report = listing(typer.main.get_command(probe))
    commands = {entry["name"]: entry for entry in report.data["commands"]}  # type: ignore[attr-defined]

    assert list(commands) == ["bare", "box", "quiet hush"]
    assert {key: commands["bare"][key] for key in ("help", "exits", "reads_store")} == {
        "help": "",
        "exits": None,
        "reads_store": None,
    }
    where, colour, loud = commands["bare"]["options"]
    assert where["default"] == "here" and where["type"] == "path"
    assert colour["type"] == "choice" and colour["choices"] == ["red", "blue"]
    assert loud["flag"] is True and loud["aliases"] == ["--soft"]
    assert commands["box"]["help"] == "Open the box." and commands["box"]["exits"] == [0, 1, 2]
    assert "bare                      undeclared" in report.lines
    assert any(
        line.startswith("quiet hush") and "model · writes · store" in line for line in report.lines
    )


# -- what running a command does to a workspace ---------------------------------------------


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Every file and directory under `root`, a file by its bytes.

    The store's journal files come and go with every connection, and an extension's bytecode
    is Python's to write, so neither is a write of the command's.
    """
    held: dict[str, bytes | None] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if "__pycache__" in path.parts or re.search(r"\.db-(wal|shm|journal)$", relative):
            continue
        held[relative] = path.read_bytes() if path.is_file() else None
    return held


def stand_ins(entry: dict[str, Any], root: Path) -> list[str]:
    """Values for a command's required arguments and options: the registered hypothesis's id
    for an id, its file for a path, and a word for anything else."""
    hypothesis = str(root / "hypotheses" / HYP_ID / "hypothesis.yaml")
    values = {"ID": HYP_ID, "PATH": hypothesis}
    words = [
        values.get(str(argument["name"]), "x")
        for argument in entry["arguments"]
        if argument["required"]
    ]
    for option in entry["options"]:
        if option["required"]:
            words += [str(option["name"]), "x"]
    return words


def read_only(runner: CliRunner) -> list[dict[str, Any]]:
    return [entry for entry in listed(runner)["commands"] if not entry["writes_workspace"]]


def test_a_command_that_declares_no_write_leaves_the_workspace_as_it_found_it(
    runner: CliRunner, registered: Path
) -> None:
    before = snapshot(registered)
    ran = []
    for entry in read_only(runner):
        name = str(entry["name"])
        result = at(runner, registered, *name.split(), *stand_ins(entry, registered), "--json")
        assert isinstance(json.loads(result.stdout), dict), name
        assert snapshot(registered) == before, name
        ran.append(name)
    assert {"commands", "hyp show", "status", "doctor", "construct list"} <= set(ran)


def test_a_command_that_declares_no_store_never_opens_it(
    runner: CliRunner, registered: Path
) -> None:
    """Opening the store creates its file, so a command that opened it would leave one."""
    for path in registered.glob(f"{STATE_DB}*"):
        path.unlink()
    ran = []
    for entry in read_only(runner):
        if entry["reads_store"]:
            continue
        name = str(entry["name"])
        at(runner, registered, *name.split(), *stand_ins(entry, registered), "--json")
        assert not (registered / STATE_DB).exists(), name
        ran.append(name)
    assert {"commands", "criteria list", "hyp validate", "construct list"} <= set(ran)


@pytest.mark.parametrize("name", ["criteria list", "screen measures", "construct list"])
def test_a_catalogue_listing_declares_it_touches_nothing(runner: CliRunner, name: str) -> None:
    commands = {entry["name"]: entry for entry in listed(runner)["commands"]}
    entry = commands[name]
    assert not (entry["calls_model"] or entry["writes_workspace"] or entry["reads_store"])
