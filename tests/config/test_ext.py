"""Extension discovery: what loads, what is skipped, and what is merely reported."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from kanso.ext import (
    KINDS,
    REFUSAL,
    REFUSED,
    Extension,
    discover,
    imported,
    reimport,
    shadows,
    sources,
)
from kanso.workspace import init


@pytest.fixture(autouse=True)
def _leave_the_interpreter_as_found() -> Iterator[None]:
    modules = set(sys.modules)
    path = list(sys.path)
    yield
    for name in set(sys.modules) - modules:
        if not name.startswith("kanso."):  # an adapter's types are registered once a process
            del sys.modules[name]
    sys.path[:] = path


def package(root: Path, name: str, body: str = "") -> Path:
    directory = root / name
    directory.mkdir(parents=True)
    (directory / "__init__.py").write_text(body, encoding="utf-8")
    return directory


def module(root: Path, name: str, body: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{name}.py"
    path.write_text(body, encoding="utf-8")
    return path


def test_an_absent_extensions_directory_yields_nothing(tmp_path: Path) -> None:
    assert discover(tmp_path, ["kanso_ext"]) == []


def test_a_file_where_the_directory_should_be_yields_nothing(tmp_path: Path) -> None:
    (tmp_path / "kanso_ext").write_text("not a directory", encoding="utf-8")
    assert discover(tmp_path, ["kanso_ext"]) == []


def test_a_package_is_imported_and_its_declaration_collected(tmp_path: Path) -> None:
    path = package(
        tmp_path / "kanso_ext",
        "ext_alpha",
        'PROVIDES = {"loaders": ["my_loader"], "data_types": ("my_type",)}\nLOADED = True\n',
    )
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.name == "ext_alpha"
    assert found.path == path
    assert found.ok
    assert found.error is None
    assert found.provides == {"loaders": ("my_loader",), "data_types": ("my_type",)}
    assert getattr(found.module, "LOADED", False) is True


def test_a_single_file_extension_is_imported(tmp_path: Path) -> None:
    path = module(tmp_path / "kanso_ext", "ext_solo", 'PROVIDES = {"loaders": ["solo"]}\n')
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert (found.name, found.path, found.ok) == ("ext_solo", path, True)
    assert found.provides == {"loaders": ("solo",)}


def test_an_extension_without_a_declaration_provides_nothing(tmp_path: Path) -> None:
    package(tmp_path / "kanso_ext", "ext_quiet", "X = 1\n")
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.ok
    assert found.provides == {}


def test_a_package_may_import_its_own_submodules(tmp_path: Path) -> None:
    directory = package(tmp_path / "kanso_ext", "ext_deep", "from ext_deep.inner import PROVIDES\n")
    (directory / "inner.py").write_text('PROVIDES = {"adapters": ["deep"]}\n', encoding="utf-8")
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.ok
    assert found.provides == {"adapters": ("deep",)}


def test_a_broken_extension_is_reported_and_never_fatal(tmp_path: Path) -> None:
    root = tmp_path / "kanso_ext"
    package(root, "ext_bad", 'raise RuntimeError("no credentials for you")\n')
    package(root, "ext_good", 'PROVIDES = {"loaders": ["fine"]}\n')
    bad, good = discover(tmp_path, ["kanso_ext"])
    assert bad.name == "ext_bad"
    assert bad.module is None
    assert not bad.ok
    assert bad.error is not None
    assert "RuntimeError" in bad.error
    assert good.ok


def test_an_unparsable_extension_is_reported(tmp_path: Path) -> None:
    module(tmp_path / "kanso_ext", "ext_syntax", "def (\n")
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert not found.ok
    assert found.error is not None
    assert "SyntaxError" in found.error


def test_a_name_already_taken_by_an_imported_module_is_reported(tmp_path: Path) -> None:
    package(tmp_path / "kanso_ext", "json", "PROVIDES = {}\n")
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert not found.ok
    assert found.error is not None
    assert "already taken" in found.error


@pytest.mark.parametrize(
    ("kind", "name"),
    [
        ("dir", "_private"),
        ("dir", "__pycache__"),
        ("dir", "plain"),
        ("file", "_hidden"),
    ],
)
def test_what_is_not_an_extension_is_skipped(tmp_path: Path, kind: str, name: str) -> None:
    root = tmp_path / "kanso_ext"
    root.mkdir()
    if kind == "file":
        (root / f"{name}.py").write_text("X = 1\n", encoding="utf-8")
    else:
        (root / name).mkdir()  # a directory with no __init__.py is not a package
    (root / "readme.txt").write_text("hello", encoding="utf-8")
    (root / "ext-with-dashes.py").write_text("X = 1\n", encoding="utf-8")
    assert [e.name for e in discover(tmp_path, ["kanso_ext"])] == []


def test_declarations_that_are_not_a_table_of_ids_are_reported(tmp_path: Path) -> None:
    root = tmp_path / "kanso_ext"
    package(root, "ext_wrong", "PROVIDES = [1, 2, 3]\n")
    package(
        root, "ext_partly", 'PROVIDES = {"constructs": ["c"], "widgets": ["w"], "loaders": "l"}\n'
    )
    partly, wrong = discover(tmp_path, ["kanso_ext"])
    assert wrong.provides == {}
    assert wrong.error is not None
    assert "PROVIDES" in wrong.error
    assert partly.provides == {"constructs": ("c",)}
    assert partly.error is not None
    assert "loaders" in partly.error
    assert "widgets" in partly.error


def test_every_kind_is_declarable(tmp_path: Path) -> None:
    body = "PROVIDES = {" + ", ".join(f'"{k}": ["{k}_id"]' for k in KINDS) + "}\n"
    package(tmp_path / "kanso_ext", "ext_full", body)
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.error is None
    assert set(found.provides) == set(KINDS)


def test_a_gate_or_an_objective_is_refused_where_it_is_declared(tmp_path: Path) -> None:
    """No registry reads either kind, so collecting one would promise what it cannot keep.

    A workspace gate that is merely collected reads as `doctor` green and the extension
    loaded, and is then refused by `hyp validate` as an id the toolbox does not hold. The
    declaration is the one place that mismatch can be named while the author is still
    looking at the file, so it is refused here and the message says where one goes.
    """
    package(
        tmp_path / "kanso_ext",
        "ext_rules",
        'PROVIDES = {"gates": ["min_holding_period"], "objectives": ["net_edge_per_turn"]}\n',
    )
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.module is not None  # it imported; what it said about itself is refused
    assert not found.ok
    assert found.provides == {}
    assert found.error == REFUSAL.format(kinds="gates, objectives")
    assert "docs/extensions.md" in found.error


def test_a_quantity_or_a_naive_forecaster_is_refused_where_it_is_declared(
    tmp_path: Path,
) -> None:
    """A forecast is scored on a target from the package's quantity catalogue against the
    package's naive library, and neither reads a workspace, so an extension claiming either
    is refused as a gate is, with the message saying where one goes."""
    package(
        tmp_path / "kanso_ext",
        "ext_forecasts",
        'PROVIDES = {"quantities": ["vix_close"], "naive": ["har_rv"]}\n',
    )
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert not found.ok
    assert found.provides == {}
    assert found.error == REFUSAL.format(kinds="naive, quantities")
    assert "a quantity or a naive forecaster is written in the package" in found.error


def test_a_refused_kind_leaves_the_kinds_beside_it_readable(tmp_path: Path) -> None:
    """Refusing one kind is not refusing the table: the rest is read as it always was."""
    package(
        tmp_path / "kanso_ext",
        "ext_mixed",
        'PROVIDES = {"gates": ["mine"], "loaders": ["house_bars"], "widgets": ["w"]}\n',
    )
    (found,) = discover(tmp_path, ["kanso_ext"])
    assert found.provides == {"loaders": ("house_bars",)}
    assert found.error is not None
    # Both problems in one line, the one with a repair first.
    assert found.error.startswith(REFUSAL.format(kinds="gates"))
    assert found.error.endswith("PROVIDES has unusable kinds: widgets")


def test_a_refused_kind_is_not_also_an_accepted_one() -> None:
    """The two tables are read in one pass, and a kind in both would make it order."""
    assert set(KINDS).isdisjoint(REFUSED)


def test_paths_are_visited_in_order_and_children_by_name(tmp_path: Path) -> None:
    package(tmp_path / "second", "ext_zulu", "")
    package(tmp_path / "first", "ext_bravo", "")
    package(tmp_path / "first", "ext_alfa", "")
    found = discover(tmp_path, ["first", "second"])
    assert [e.name for e in found] == ["ext_alfa", "ext_bravo", "ext_zulu"]


def test_shadowing_of_a_built_in_id_is_reported_not_resolved(tmp_path: Path) -> None:
    package(
        tmp_path / "kanso_ext",
        "ext_shadow",
        'PROVIDES = {"loaders": ["synthetic", "mine"], "data_types": ["bar"]}\n',
    )
    found = discover(tmp_path, ["kanso_ext"])
    builtins = {"loaders": ["synthetic", "file"], "data_types": ["bar"]}
    assert shadows(found, builtins) == [
        ("ext_shadow", "data_types", "bar"),
        ("ext_shadow", "loaders", "synthetic"),
    ]
    assert found[0].ok  # reported, and the extension still loaded


def test_nothing_shadows_when_the_registries_are_empty(tmp_path: Path) -> None:
    package(tmp_path / "kanso_ext", "ext_free", 'PROVIDES = {"loaders": ["mine"]}\n')
    assert shadows(discover(tmp_path, ["kanso_ext"]), {}) == []


def test_a_broken_extension_shadows_nothing() -> None:
    broken = Extension(name="ext_broken", path=Path("nowhere"), error="ImportError: boom")
    assert shadows([broken], {"loaders": ["g"]}) == []


# --- handing extensions to another process -----------------------------------


def test_where_each_loaded_extension_came_from_is_its_directory_and_name(tmp_path: Path) -> None:
    root = tmp_path / "kanso_ext"
    package(root, "ext_whole", "X = 1\n")
    module(root, "ext_single", "Y = 2\n")
    module(root, "ext_failing", "raise RuntimeError('boom')\n")

    found = discover(tmp_path, ["kanso_ext"])

    assert [one.name for one in found] == ["ext_failing", "ext_single", "ext_whole"]
    assert sources(found) == ((str(root), "ext_single"), (str(root), "ext_whole"))


def test_a_workspace_imports_its_extensions_and_says_where_they_live(tmp_path: Path) -> None:
    ws = init(tmp_path / "ws")
    module(ws.root / "kanso_ext", "ext_housed", "Z = 3\n")

    assert imported(ws) == ((str(ws.root / "kanso_ext"), "ext_housed"),)
    assert "ext_housed" in sys.modules


@pytest.mark.parametrize(
    ("type_id", "name", "said"),
    [
        ("vix_index", "HouseFear", "'vix_index' is already registered to VixIndex"),
        ("house_fear", "VixIndex", "VixIndex"),
    ],
    ids=["the id", "the class name"],
)
def test_an_extension_claiming_a_packaged_type_is_the_one_that_fails(
    tmp_path: Path, type_id: str, name: str, said: str
) -> None:
    """In a fresh process, where nothing has imported the adapters yet: the packaged type is
    registered first, so the clash is that extension's report and no command's refusal. Asked
    twice, as a command does: the engine holds the class by then, and the reason is still the
    first."""
    ws = init(tmp_path / "ws")
    module(
        ws.root / "kanso_ext",
        "ext_clashing",
        "from nautilus_trader.core.data import Data\n"
        "from nautilus_trader.model.custom import customdataclass\n"
        "from kanso.data.types import register_custom_type\n"
        f"@customdataclass\nclass {name}(Data):\n    value: float = 0.0\n"
        f"register_custom_type({type_id!r}, {name})\n",
    )
    asked = (
        "import sys; from pathlib import Path; from kanso.ext import installed, shipped; "
        "from kanso.workspace import find; ws = find(Path(sys.argv[1])); "
        "installed(ws); print(*(one.error for one in installed(ws))); "
        "print(*shipped(ws)['data_types'])"
    )

    error, types = subprocess.run(
        [sys.executable, "-c", asked, str(ws.root)], capture_output=True, text=True, check=True
    ).stdout.splitlines()

    assert said in error
    assert {"bar", "vix_index", "financial_statement"} <= set(types.split())
    assert "house_fear" not in types.split()


def test_a_process_that_imports_them_knows_the_types_the_data_adapters_register(
    tmp_path: Path,
) -> None:
    """A screen, a lane, a certification and a forecast call `imported` and nothing that lists
    a loader, so a type an adapter registers has to be known from that call alone. Asked of a
    fresh process, because this one has imported the adapters already."""
    ws = init(tmp_path / "ws")
    asked = (
        "import sys; from pathlib import Path; from kanso.ext import imported; "
        "from kanso.data.types import custom_types; from kanso.workspace import find; "
        "imported(find(Path(sys.argv[1]))); print(*custom_types())"
    )

    known = subprocess.run(
        [sys.executable, "-c", asked, str(ws.root)], capture_output=True, text=True, check=True
    ).stdout.split()

    assert {"vxn_index", "financial_statement"} <= set(known)


def test_another_process_imports_them_under_the_names_they_were_imported_by(
    tmp_path: Path,
) -> None:
    """What a card child does with what its parent imported: the same module, by name."""
    root = tmp_path / "kanso_ext"
    path = module(root, "ext_handed", "HANDED = True\n")
    handed = sources(discover(tmp_path, ["kanso_ext"]))
    del sys.modules["ext_handed"]

    (again,) = reimport(handed)
    missing = reimport([(str(tmp_path / "nowhere"), "ext_absent")])

    assert again.ok and getattr(again.module, "HANDED", False) is True
    assert Path(str(getattr(again.module, "__file__", ""))) == path
    assert sys.modules["ext_handed"] is again.module
    assert [(one.name, one.ok) for one in missing] == [("ext_absent", False)]
    assert "ModuleNotFoundError" in str(missing[0].error)
