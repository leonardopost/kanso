"""`kanso commands`: every command this build has, read off the application itself.

The list is never kept by hand. It is the typer application, walked as the command line
parses it: every leaf command, and every group whose callback runs when it is named with no
subcommand (`kanso inbox`). A command added to the application is listed the moment it is
registered, with its arguments and options as the parser holds them — kind, type, whether
required, default, metavar and help text — and its own help, which is its docstring.

What the parser cannot know, a command states beside its definition with `declares`: the
exit codes it can end with; whether it, or a process it starts, can call a model; whether it
can write the workspace — a file or directory under it, the catalog and the state store
included — by itself or through a process it starts or stops; and whether it, or a process it
starts, opens the state store. A command that states none is still listed, with those four
as `null`, and `tests/cli/test_commands.py` fails until it states them and `docs/cli.md`
agrees, row for row.

Three codes are open to every command: 0, success; 1, an unexpected fault; and 2, which is
also how the parser refuses a usage error — an unknown option, a missing argument. 3 is open
to every command that reads an existing workspace's configuration, since a malformed
`kanso.toml` is operator input; 4 to none, since it is reserved: an earlier kanso's `promote`
ended with it.

`--json` is every command's own option as well as a global one, so it is listed once, among
the application's global options, and left out of each command's.

Nothing this listing reads can hold certification-window evidence: it reads the parser and
the declarations beside each command, and opens no workspace, no store and no catalog.

Typer 0.27.2 builds the parser it runs with `typer.main.get_command`, which hands back a
group whose `commands` maps each name to a subcommand and whose `params` and `callback` are
a command's own; `typer.main.get_callback` wraps each callback with `functools.update_wrapper`,
so the function a command was declared on is the wrapper's `__wrapped__`, and an attribute
set on it is on the wrapper too. The parser's types are read by their `name`, never by class,
because typer vendors its parser and its classes are not this package's to import.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, TypeVar

from kanso import __version__
from kanso.cli.render import Report, field, indent
from kanso.errors import Exit

ATTRIBUTE: Final = "kanso_declared"
"""Where `declares` leaves what a command states, on the function it decorates."""

JSON_OPTION: Final = "--json"
"""Every command's own option, listed among the global ones rather than once per command."""

EXIT_MEANINGS: Final = {
    Exit.OK: "success",
    Exit.ERROR: "an unexpected fault",
    Exit.PRECONDITION: "a precondition failed: workspace or engine state forbids the action",
    Exit.VALIDATION: "validation failed: operator-authored input is malformed or wrong",
    Exit.APPROVAL: (
        "reserved: no command in this kanso exits with it — an earlier kanso's `promote` did, "
        "missing its named approval"
    ),
}
"""What each exit code means, in the words of `docs/cli.md`'s table."""

TYPES: Final = {
    "str": "string",
    "text": "string",
    "boolean": "boolean",
    "int": "integer",
    "integer": "integer",
    "float": "number",
    "path": "path",
    "choice": "choice",
}
"""The parser's type names, as the listing states them."""

COMMAND = 26
"""Width of the command column of the human list: `data instruments resolve` and a space."""

TOUCHES: Final = (
    ("model", "calls_model"),
    ("writes", "writes_workspace"),
    ("store", "reads_store"),
)
"""The word the human list prints for each of the three a command can touch."""

F = TypeVar("F", bound=Callable[..., Any])


@dataclass(frozen=True)
class Declared:
    """What a command states about itself that its parser cannot say."""

    exits: tuple[Exit, ...]
    calls_model: bool
    writes_workspace: bool
    reads_store: bool

    def payload(self) -> dict[str, object]:
        return {
            "exits": [int(code) for code in self.exits],
            "calls_model": self.calls_model,
            "writes_workspace": self.writes_workspace,
            "reads_store": self.reads_store,
        }


def declares(
    *, exits: tuple[int, ...], calls_model: bool, writes_workspace: bool, reads_store: bool
) -> Callable[[F], F]:
    """Leave on a command what it states: its exit codes and what it can touch."""
    declared = Declared(
        exits=tuple(Exit(code) for code in exits),
        calls_model=calls_model,
        writes_workspace=writes_workspace,
        reads_store=reads_store,
    )

    def mark(function: F) -> F:
        setattr(function, ATTRIBUTE, declared)
        return function

    return mark


def walk(root: Any) -> list[tuple[str, Any]]:
    """Every command the parser `root` runs, by name in parse order, each with its parser.

    A group is a command of its own when naming it alone runs its callback; the root's
    callback carries the global options and is not one.
    """
    found: list[tuple[str, Any]] = []

    def visit(command: Any, path: tuple[str, ...]) -> None:
        subcommands: Mapping[str, Any] | None = getattr(command, "commands", None)
        if subcommands is None or (
            path and command.callback is not None and command.invoke_without_command
        ):
            found.append((" ".join(path), command))
        for name, subcommand in sorted((subcommands or {}).items()):
            visit(subcommand, (*path, name))

    visit(root, ())
    return found


def declared(command: Any) -> Declared | None:
    """What the command's function states, or `None` where it states nothing."""
    found = getattr(inspect.unwrap(command.callback), ATTRIBUTE, None)
    return found if isinstance(found, Declared) else None


def listing(root: Any) -> Report:
    """The whole command set of `root`, as one object and one line per command."""
    entries = [_entry(name, command) for name, command in walk(root)]
    data: dict[str, object] = {
        "kanso": __version__,
        "exit_codes": {str(int(code)): meaning for code, meaning in EXIT_MEANINGS.items()},
        "global_options": [_parameter(param) for param in root.params],
        "commands": entries,
    }
    lines = [field("commands", f"{len(entries)} · every one takes {JSON_OPTION}")]
    lines += [line for entry in entries for line in _lines(entry)]
    return Report(data=data, lines=tuple(lines))


def _entry(name: str, command: Any) -> dict[str, object]:
    params = [param for param in command.params if JSON_OPTION not in param.opts]
    stated = declared(command)
    return {
        "name": name,
        "help": inspect.getdoc(inspect.unwrap(command.callback)) or "",
        "arguments": [_parameter(p) for p in params if p.param_type_name == "argument"],
        "options": [_parameter(p) for p in params if p.param_type_name == "option"],
        **(
            stated.payload()
            if stated is not None
            else dict.fromkeys(("exits", "calls_model", "writes_workspace", "reads_store"))
        ),
    }


def _parameter(param: Any) -> dict[str, object]:
    option = param.param_type_name == "option"
    described: dict[str, object] = {
        "name": param.opts[0] if option else param.metavar or param.name.upper(),
        "type": TYPES.get(param.type.name, param.type.name),
        "required": bool(param.required),
        "default": _default(param.default),
        "many": param.nargs == -1 or bool(param.multiple),
        "metavar": param.metavar,
        "help": getattr(param, "help", None),
    }
    if option:
        described["flag"] = bool(param.is_flag)
        described["aliases"] = [*param.opts[1:], *param.secondary_opts]
    choices = getattr(param.type, "choices", None)
    if choices is not None:
        described["choices"] = [str(choice) for choice in choices]
    return described


def _default(value: object) -> object:
    """A default as JSON states it: itself where JSON has the type, its text otherwise."""
    if value is None or isinstance(value, bool | int | float | str):
        return value
    return str(value)


def _lines(entry: Mapping[str, object]) -> list[str]:
    """One command of the human list: its name, its exit codes, what it touches, and the
    first line of its help beneath."""
    name, exits, help_text = str(entry["name"]), entry["exits"], str(entry["help"])
    if isinstance(exits, list):
        touches = [word for word, key in TOUCHES if entry[key]]
        text = " · ".join([f"exits {' '.join(map(str, exits))}", *touches])
    else:
        text = "undeclared"
    lines = [f"{name:<{COMMAND}}{text}" if len(name) < COMMAND else f"{name} {text}"]
    if help_text:
        lines.append(indent(help_text.splitlines()[0], COMMAND))
    return lines
