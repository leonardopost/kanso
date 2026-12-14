"""The generated implementation: what it holds, that it imports, and that it runs."""

from __future__ import annotations

import sys
from hashlib import sha256
from types import ModuleType
from typing import get_type_hints

import pytest

from kanso.certify.certificate import source_file
from kanso.criteria import drawdown_pct
from kanso.criteria.integrity import scan
from kanso.data.manifest import catalog_path
from kanso.errors import ValidationError
from kanso.nautilus import backtest
from kanso.nautilus.strategy import (
    KansoConfig,
    KansoModifier,
    KansoModifierConfig,
    KansoStrategy,
)
from kanso.schemas import Certificate, StrategyVersion, load_yaml
from kanso.state import StateStore
from kanso.strategy import files, impl
from kanso.strategy.composition import compose
from kanso.workspace import Workspace
from tests.own_bar_size import (
    DECLARING,
    REFUSED,
    UNRESOLVED,
    UNRESOLVED_DECLARING,
    version_remedy,
)
from tests.research.conftest import DOCUMENT, HYP_ID

from .conftest import ALLOWING, BLOCKING, FILTER_ID, VARYING, certified_filter, pinned


def test_the_directory_holds_the_certified_bytes_verbatim(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, version.version)

    directory = files.impl_dir(ws, HYP_ID, 1)
    copied = (directory / manifest.sleeve.source).read_bytes()

    assert copied == VARYING, "the implementation is the certified source, unrewritten"
    assert sha256(copied).hexdigest() == sleeve.strategy_sha
    assert manifest.sleeve.strategy_sha == sleeve.strategy_sha
    held = sorted(p.name for p in directory.iterdir() if p.suffix in (".py", ".yaml"))
    assert held == sorted([impl.MANIFEST_FILE, manifest.sleeve.source])


def test_the_manifest_names_the_classes_by_import_path(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 1)
    component = manifest.sleeve

    assert component.path == f"{component.module}:Strategy"
    assert component.config_path == f"{component.module}:Config"
    assert component.source == f"{component.module}.py"
    assert component.module.startswith(impl.MODULE_PREFIX)
    assert component.construct == "sleeve"


def test_the_module_name_carries_a_digest_of_its_own_bytes(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 1)

    assert manifest.sleeve.module == impl.module_name("sleeve", HYP_ID, VARYING)
    assert impl.module_name("sleeve", HYP_ID, VARYING) != impl.module_name(
        "sleeve", HYP_ID, VARYING + b"\n"
    ), "two different sources never share a module"


def test_the_generated_implementation_imports_and_configures_its_components(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    certified_filter(ws, store)
    compose(ws, store, FILTER_ID)

    loaded = impl.load(ws, HYP_ID, 2)

    assert issubclass(loaded.sleeve.cls, KansoStrategy)
    assert loaded.sleeve.config.hyp_id == HYP_ID
    assert loaded.sleeve.config.universe == ("DEMO.XNAS",), "a list becomes a tuple again"
    assert loaded.sleeve.config.capital == 100_000.0
    assert loaded.sleeve.config.max_drawdown_pct == 40.0
    assert loaded.sleeve.config.notional == 2_000.0, "the author's own field survives"
    assert [built.construct for built in loaded.attached] == ["filter"]
    assert issubclass(loaded.attached[0].cls, KansoModifier)
    assert loaded.attached[0].config.host_strategy_id == "Strategy"
    assert loaded.attached[0].config.hyp_id == FILTER_ID
    assert loaded.attached[0].config.scope == "time"


def test_the_loaded_components_build_into_engine_objects(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    certified_filter(ws, store)
    compose(ws, store, FILTER_ID)

    loaded = impl.load(ws, HYP_ID, 2)
    strategy = loaded.strategy()
    actors = loaded.actors()

    assert isinstance(strategy, KansoStrategy)
    assert len(actors) == 1
    assert isinstance(actors[0], KansoModifier)
    assert actors[0].host_strategy_id == "Strategy"
    assert loaded.manifest.components == (loaded.manifest.sleeve, *loaded.manifest.attached)


def test_the_implementation_runs_and_reproduces_the_expectation(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 1)
    source, attached = impl.sources(ws, manifest)

    result = backtest.run(
        backtest.RunRequest(
            hyp=pinned(ws, store),
            strategy_source=source,
            window=(version.expectation.window.start, version.expectation.window.end),
            snapshot_id=version.pins.snapshot_id,
            venue_model=version.pins.venue_model.model_dump(),
            capital=100_000.0,
            modifiers=attached,
        ),
        catalog_path(ws),
    )

    assert not result.crashed
    assert len(result.run.trades) > 1, "the sleeve trades the certification window"
    assert drawdown_pct(result.run) >= 0


def test_an_attached_implementation_hands_the_runner_its_modifier(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    certified_filter(ws, store, source=BLOCKING)
    compose(ws, store, FILTER_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 2)

    source, attached = impl.sources(ws, manifest)

    assert source == VARYING
    assert [(construct, bytes_) for construct, bytes_, _ in attached] == [("filter", BLOCKING)]
    assert [params for _, _, params in attached] == [{"scope": "time"}]


def test_a_version_with_no_implementation_is_refused_rather_than_guessed(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)

    with pytest.raises(ValidationError, match="has no implementation"):
        impl.read_manifest(ws, HYP_ID, 2)


# -- the version is the certified bytes, or it is refused --------------------------


def test_an_edited_source_is_refused_rather_than_loaded(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    """What a stage loads is hashed first, so an edited file is named rather than run."""
    compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 1)
    edited = files.impl_dir(ws, HYP_ID, 1) / manifest.sleeve.source
    edited.write_bytes(VARYING + b"\nEDITED = True\n")

    with pytest.raises(ValidationError, match="is not the sleeve that was certified") as refused:
        impl.load(ws, HYP_ID, 1)

    assert str(edited) in refused.value.message
    assert sha256(edited.read_bytes()).hexdigest()[:7] in refused.value.message
    assert sleeve.strategy_sha[:7] in refused.value.message, "the digest it should hash to"
    assert str(source_file(ws, HYP_ID, sleeve.strategy_sha)) in str(refused.value.remedy)


def test_an_edited_source_is_refused_where_a_replay_reads_it(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    """A replay runs the directory rather than the blobs, so it is checked the same way."""
    compose(ws, store, HYP_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 1)
    (files.impl_dir(ws, HYP_ID, 1) / manifest.sleeve.source).write_bytes(VARYING + b"\n")

    with pytest.raises(ValidationError, match="hashes to"):
        impl.sources(ws, manifest)


def test_an_edited_construct_is_refused_by_the_name_of_its_own_file(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    """Every component is checked, so an edit to an attached construct is found too."""
    compose(ws, store, HYP_ID)
    certified_filter(ws, store)
    compose(ws, store, FILTER_ID)
    manifest = impl.read_manifest(ws, HYP_ID, 2)
    edited = files.impl_dir(ws, HYP_ID, 2) / manifest.attached[0].source
    edited.write_bytes(ALLOWING.replace(b'"time"', b'"instrument"'))

    with pytest.raises(ValidationError, match="is not the filter that was certified") as refused:
        impl.sources(ws, manifest)
    assert str(edited) in refused.value.message

    with pytest.raises(ValidationError, match=f"{HYP_ID}@2 was certified with"):
        impl.load(ws, HYP_ID, 2)


def test_a_deleted_source_is_refused_rather_than_run_from_the_interpreter_cache(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    """A module imported once in this process would otherwise load out of `sys.modules`."""
    compose(ws, store, HYP_ID)
    impl.load(ws, HYP_ID, 1)
    manifest = impl.read_manifest(ws, HYP_ID, 1)
    (files.impl_dir(ws, HYP_ID, 1) / manifest.sleeve.source).unlink()

    with pytest.raises(ValidationError, match=f"is missing, so {HYP_ID}@1 has no sleeve to run"):
        impl.load(ws, HYP_ID, 1)


def test_a_second_composition_replaces_the_directory_rather_than_adding_to_it(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    directory = files.impl_dir(ws, HYP_ID, 1)
    (directory / "left_over.py").write_bytes(b"# from an attempt that failed\n")

    impl.generate(ws, store, HYP_ID, version, pinned(ws, store), 100_000.0)

    assert not (directory / "left_over.py").exists()
    assert (directory / impl.MANIFEST_FILE).is_file()


def test_a_source_that_does_not_import_is_refused_by_name(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    broken = version.model_copy(
        update={
            "sleeve": version.sleeve.model_copy(
                update={
                    "strategy_sha": store.put_blob(
                        b"raise RuntimeError('this file cannot be imported')\n"
                    )
                }
            )
        }
    )

    with pytest.raises(ValidationError, match="does not import"):
        impl.generate(ws, store, HYP_ID, broken, pinned(ws, store), 100_000.0)


def test_a_source_defining_no_entrypoint_is_refused(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    empty = version.model_copy(
        update={
            "sleeve": version.sleeve.model_copy(
                update={"strategy_sha": store.put_blob(b"VALUE = 1\n")}
            )
        }
    )

    with pytest.raises(ValidationError, match="defines no class Strategy"):
        impl.generate(ws, store, HYP_ID, empty, pinned(ws, store), 100_000.0)


def test_a_configuration_the_module_does_not_name_is_refused(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    version = compose(ws, store, HYP_ID)
    nested = version.model_copy(
        update={
            "sleeve": version.sleeve.model_copy(
                update={"strategy_sha": store.put_blob(HIDDEN_CONFIG)}
            )
        }
    )

    with pytest.raises(ValidationError, match="under a name of its own"):
        impl.generate(ws, store, HYP_ID, nested, pinned(ws, store), 100_000.0)


def test_a_modifier_source_must_define_a_modifier(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    certified_filter(ws, store, source=ALLOWING)
    version = compose(ws, store, FILTER_ID)
    swapped = version.model_copy(
        update={
            "attached": [
                version.attached[0].model_copy(
                    update={"strategy_sha": store.put_blob(b"class Modifier:\n    pass\n")}
                )
            ]
        }
    )

    with pytest.raises(ValidationError, match="subclassing KansoModifier"):
        impl.generate(ws, store, HYP_ID, swapped, pinned(ws, store), 100_000.0)


VARYING_CONFIG = b"class Config(KansoConfig):\n    notional: float = 2_000.0\n"
"""`VARYING`'s own configuration class."""


def _with_sleeve(version: StrategyVersion, strategy_sha: str) -> StrategyVersion:
    """The version with its sleeve's bytes replaced by the blob under `strategy_sha`."""
    return version.model_copy(
        update={"sleeve": version.sleeve.model_copy(update={"strategy_sha": strategy_sha})}
    )


@DECLARING
def test_a_sleeve_whose_config_gives_bar_resolution_a_default_of_its_own_writes_no_manifest(
    ws: Workspace, store: StateStore, config: bytes
) -> None:
    """A manifest carries `bar_resolution` only where the file states one, so the class's own
    5m would stand on every stage the version is deployed to where its card was passed the
    file's. The version is refused before its manifest is written, naming the class however the
    file made it, with the remedy for certified bytes: researched again, not edited."""
    from .conftest import draft_hypothesis, draft_version

    hyp = draft_hypothesis(ws, store, "demo_sized")
    source = VARYING.replace(VARYING_CONFIG, config)
    version = _with_sleeve(draft_version(store, "demo_sized"), store.put_blob(source))

    with pytest.raises(ValidationError) as refused:
        impl.generate(ws, store, "demo_sized", version, hyp, 1.0)

    module = impl.module_name(impl.SLEEVE, "demo_sized", source)
    assert refused.value.message == f"{module}.py: {REFUSED}"
    assert refused.value.remedy == version_remedy("demo_sized")
    assert not impl.manifest_file(ws, "demo_sized", 1).exists()


def test_a_config_annotated_with_a_type_only_a_type_checker_imports_is_composed_as_any_other(
    ws: Workspace, store: StateStore
) -> None:
    """Composition reads the class's default off its struct, which resolves no annotation, so a
    field annotated with a type imported under `if TYPE_CHECKING:` has its manifest written, as
    on main; the same class giving `bar_resolution` a default of its own is refused naming the
    class, with the remedy for certified bytes, and leaves no manifest."""
    from .conftest import draft_hypothesis, draft_version

    hyp = draft_hypothesis(ws, store, "demo_sized")
    plain = VARYING.replace(VARYING_CONFIG, UNRESOLVED)
    sized = VARYING.replace(VARYING_CONFIG, UNRESOLVED_DECLARING)
    version = draft_version(store, "demo_sized")

    written = impl.generate(
        ws, store, "demo_sized", _with_sleeve(version, store.put_blob(plain)), hyp, 1.0
    )
    with pytest.raises(ValidationError) as refused:
        impl.generate(
            ws, store, "demo_sized", _with_sleeve(version, store.put_blob(sized)), hyp, 1.0
        )

    assert written.sleeve.source == f"{impl.module_name(impl.SLEEVE, 'demo_sized', plain)}.py"
    module = impl.module_name(impl.SLEEVE, "demo_sized", sized)
    assert refused.value.message == f"{module}.py: {REFUSED}"
    assert refused.value.remedy == version_remedy("demo_sized")
    assert not impl.manifest_file(ws, "demo_sized", 1).exists()


@DECLARING
def test_a_manifest_an_earlier_kanso_wrote_for_such_a_sleeve_is_refused_where_a_node_loads_it(
    ws: Workspace, store: StateStore, config: bytes, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A version composed before the refusal existed has a manifest naming the class, and a
    stage node builds its sleeve from it (an earlier kanso's deployment loaded every version it
    placed this way); the class is refused there as composition now refuses it, rather than built to read
    bars at its own size."""
    from kanso.nautilus import strategy

    from .conftest import draft_hypothesis, draft_version

    hyp = draft_hypothesis(ws, store, "demo_sized")
    source = VARYING.replace(VARYING_CONFIG, config)
    version = _with_sleeve(draft_version(store, "demo_sized"), store.put_blob(source))
    with monkeypatch.context() as earlier:
        earlier.setattr(strategy, "refuse_own_bar_resolution", lambda *_, **__: None)
        impl.generate(ws, store, "demo_sized", version, hyp, 1.0)

    with pytest.raises(ValidationError) as refused:
        impl.load(ws, "demo_sized", 1)

    module = impl.module_name(impl.SLEEVE, "demo_sized", source)
    assert refused.value.message == f"{module}.py: {REFUSED}"
    assert refused.value.remedy == version_remedy("demo_sized")


HIDDEN_CONFIG = b'''
from kanso.nautilus.strategy import KansoConfig, KansoStrategy


def _make():
    class Config(KansoConfig):
        pass

    return Config


class Strategy(KansoStrategy):
    """Hides its configuration inside a function, so no import path names it."""

    config_cls = _make()
'''


def test_the_manifest_round_trips_through_its_own_file(
    ws: Workspace, store: StateStore, sleeve: Certificate
) -> None:
    compose(ws, store, HYP_ID)
    written = impl.read_manifest(ws, HYP_ID, 1)

    reread = load_yaml(impl.ImplManifest, impl.manifest_file(ws, HYP_ID, 1))

    assert reread == written
    assert reread.strategy_id == HYP_ID
    assert reread.version == 1


def test_the_manifest_config_carries_the_overlays_extra_grain_and_the_sleeves_budget(
    ws: Workspace, store: StateStore
) -> None:
    from .conftest import draft_hypothesis, draft_version

    sleeve = draft_hypothesis(
        ws,
        store,
        "demo_host",
        capital=30_000,
        sizing={"mode": "full_book", "budget": 30_000},
        risk_limits={"max_position_pct": 100, "max_drawdown_pct": 40, "max_leverage": 1},
    )
    draft_hypothesis(ws, store, "demo_fine", resolution="1s", horizon="1h")
    draft_hypothesis(ws, store, "demo_same")
    draft_hypothesis(ws, store, "demo_filter", resolution="1s", horizon="1h")
    draft = draft_version(
        store,
        "demo_host",
        (("demo_fine", "overlay"), ("demo_same", "overlay"), ("demo_filter", "filter")),
    )

    assert impl._extra_grains(ws, store, sleeve, draft) == ("1s",)
    config = impl._sleeve_config(sleeve, 30_000.0, draft, extra_resolutions=("1s",))
    assert (config["sizing_budget"], config["extra_resolutions"]) == (30_000.0, ["1s"])
    assert (
        impl._sleeve_config(draft_hypothesis(ws, store, "demo_free"), 1.0, draft)["sizing_budget"]
        == 0.0
    )


def test_a_stage_reads_a_tick_sleeve_s_bars_at_the_size_a_card_read_them(
    ws: Workspace, store: StateStore
) -> None:
    """A stage node configures a deployed sleeve from its manifest, so the bar size a tick
    hypothesis states reaches it there, and a version without one is configured as before."""
    from .conftest import draft_hypothesis, draft_version

    ticked = draft_hypothesis(
        ws,
        store,
        "demo_ticks",
        resolution="tick",
        bar_resolution="1m",
        data_requirements=["bar", "trade"],
        costs={**DOCUMENT["costs"], "latency_ms": 1},
    )
    plain = draft_hypothesis(ws, store, "demo_plain")
    draft = draft_version(store, "demo_ticks", ())

    assert impl._sleeve_config(ticked, 1.0, draft)["bar_resolution"] == "1m"
    assert "bar_resolution" not in impl._sleeve_config(plain, 1.0, draft)


def test_a_stage_configures_a_sleeve_without_its_dated_spread_s_table(
    ws: Workspace, store: StateStore
) -> None:
    """The rows are each a year's median, in force from its first day, so a deployed sleeve's
    manifest carries the pinned model without them, as a card's configuration does; the node
    hands the harness the table apart, from the request it builds off the pins."""
    from kanso.schemas import CostsOverride, resolve_venue_model

    from .conftest import draft_hypothesis, draft_version

    row = {"pre": 9.0, "open": 4.0, "rth": 1.0, "post": 9.0, "n_sessions": 5, "n_open": 25}
    costs = CostsOverride.model_validate(
        {"spread": "dated", "dated": [{"instrument": "DEMO.XNAS", "from": "2020-01-01", **row}]}
    )
    model = resolve_venue_model("XNAS", max_leverage=1.0, hypothesis_costs=costs)
    plain = draft_hypothesis(ws, store, "demo_plain")
    draft = draft_version(store, "demo_plain", ())
    dated = draft.model_copy(update={"pins": draft.pins.model_copy(update={"venue_model": model})})

    configured = impl._sleeve_config(plain, 1.0, dated)["venue_model"]["costs"]
    assert configured["spread"] == "dated"
    assert "dated" not in configured
    assert impl._sleeve_config(plain, 1.0, draft)[
        "venue_model"
    ] == draft.pins.venue_model.model_dump(mode="json")


def test_a_stage_shows_a_depth_sleeve_the_book_a_card_showed_it(
    ws: Workspace, store: StateStore
) -> None:
    """The grid and the levels reach a deployed sleeve as the runner injects them into a
    card's, and come back from the manifest's YAML as the pair the configuration declares."""
    from kanso.nautilus.strategy import KansoConfig

    from .conftest import draft_hypothesis, draft_version

    shown = draft_hypothesis(
        ws,
        store,
        "demo_depth",
        resolution="tick",
        data_requirements=["book", "trade"],
        depth={"every_ms": 100, "levels": 3},
        costs={**DOCUMENT["costs"], "latency_ms": 1},
    )
    plain = draft_hypothesis(ws, store, "demo_plain")
    draft = draft_version(store, "demo_depth", ())

    assert impl._sleeve_config(shown, 1.0, draft)["depth"] == [100_000_000, 3]
    assert "depth" not in impl._sleeve_config(plain, 1.0, draft)
    assert impl._typed(KansoConfig, {"depth": [100_000_000, 3], "fixed_params": []}) == {
        "depth": (100_000_000, 3),
        "fixed_params": (),
    }


REACHED: list[object] = []
"""Where the stage probe's annotation, evaluated, puts `os.listdir`: reached by builtins alone,
so whichever module's globals an evaluation used, the reach shows here."""

STAGE_SOURCE = (
    "from kanso.nautilus.strategy import KansoConfig\n"
    "class Config(KansoConfig):\n"
    "    windows: tuple[int, ...] = (5, 20)\n"
    "    marks: list[int] = []\n"
    "    lookback: \"__import__('tests.strategy.test_impl', fromlist=['REACHED']).REACHED"
    ".append(__import__('os').listdir) or tuple[int, ...]\" = (1,)\n"
)
"""A sleeve's configuration as a stage imports it: annotations written as expressions are
evaluated as the class is made, and the one written as a string would hand `os.listdir` to
`REACHED` if anything evaluated it."""


def _imported(source: str, name: str) -> ModuleType:
    """`source` made a module as an import makes one, its annotations not postponed."""
    module = ModuleType(name)
    exec(compile(source, f"<{name}>", "exec", dont_inherit=True), module.__dict__)
    return module


@pytest.mark.parametrize("claimed", ["impl_stage_probe", "kanso.nautilus.strategy"])
def test_a_stage_reads_an_author_s_annotations_as_written_and_evaluates_none(
    claimed: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Measured first: `_typed` resolved the author's `Config` with `get_type_hints`, which
    evaluated a field's string annotation and reached `os.listdir` on every stage that loaded
    the version. It now resolves nothing, whatever module a class claims: a tuple written as an
    expression is still restored, a list stays one, and a string is read as the expression it
    spells, which here names no tuple, so its field is handed on as it was stored."""
    source = STAGE_SOURCE.replace("    windows:", f"    __module__ = {claimed!r}\n    windows:")
    module = _imported(source, "impl_stage_probe")
    monkeypatch.setitem(sys.modules, "impl_stage_probe", module)
    REACHED.clear()

    typed = impl._typed(
        module.Config,
        {"windows": [3, 9], "marks": [1, 2], "lookback": [4], "fixed_params": []},
    )

    assert REACHED == []
    assert typed == {"windows": (3, 9), "marks": [1, 2], "lookback": [4], "fixed_params": ()}


REACH = (
    "__import__('tests.strategy.test_impl', fromlist=['REACHED']).REACHED"
    ".append(__import__('os').listdir)"
)
"""An expression that, evaluated anywhere, hands `os.listdir` to `REACHED`."""


def test_a_stage_evaluates_no_annotation_of_a_class_that_claims_to_equal_kanso_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured first: `_typed` resolved the harness configuration it found in the class's
    order with `in`, which asks `==`, so a metaclass whose `__eq__` says yes to `KansoConfig`
    made the author's own `Config` the one resolved, and its string annotation reached
    `os.listdir` on a stage, from a file the scan passes. Nothing is resolved now."""
    source = (
        "from kanso.nautilus.strategy import KansoConfig\n"
        "class Claim(type(KansoConfig)):\n"
        "    def __eq__(cls, other):\n"
        "        return other is KansoConfig or cls is other\n"
        "    def __hash__(cls):\n"
        "        return id(cls)\n"
        "class Config(KansoConfig, metaclass=Claim):\n"
        f"    lookback: {REACH + ' or int'!r} = 1\n"
    )
    module = _imported(source, "impl_claim_probe")
    monkeypatch.setitem(sys.modules, "impl_claim_probe", module)
    REACHED.clear()

    typed = impl._typed(module.Config, {"lookback": 2, "universe": ["AAA.XNAS"]})

    assert scan(source) == []
    assert REACHED == []
    assert typed == {"lookback": 2, "universe": ("AAA.XNAS",)}


def test_a_stage_evaluates_no_name_a_strategy_rebinds_in_the_engine_s_module(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measured first: with `KansoConfig` alone resolved, found by identity, `get_type_hints`
    evaluated the engine's string annotation `PositiveInt` in `nautilus_trader.trading.config`,
    where a strategy the stage had imported had rebound the name to a generic holding a forward
    reference, and evaluated the reference's string to `os.listdir`; the scan passes the file.
    Every annotation is read as written now, kanso's and the engine's among them."""
    from nautilus_trader.trading import config as engine_config

    monkeypatch.setattr(engine_config, "PositiveInt", engine_config.PositiveInt)
    source = (
        "import typing\n"
        "from nautilus_trader.trading import config as engine\n"
        "from kanso.nautilus.strategy import KansoConfig\n"
        f"engine.PositiveInt = typing.List[{REACH!r}]\n"
        "class Config(KansoConfig):\n"
        "    lookback: int = 1\n"
    )
    module = _imported(source, "impl_rebind_probe")
    REACHED.clear()

    typed = impl._typed(module.Config, {"universe": ["AAA.XNAS"], "market_exit_interval_ms": 9})

    assert scan(source) == []
    assert REACHED == []
    assert typed == {"universe": ("AAA.XNAS",), "market_exit_interval_ms": 9}


@pytest.mark.parametrize("config_cls", [KansoConfig, KansoModifierConfig])
def test_kanso_s_tuple_fields_read_as_written_are_the_ones_its_annotations_resolve_to(
    config_cls: type,
) -> None:
    """kanso's own annotations are strings, read as the expressions they spell; resolved here,
    where nothing has rebound a name they read, they name the same tuple fields, so a field
    kanso comes to spell through an alias fails here rather than staying a list on a stage."""
    written = impl._hints(config_cls)
    resolved = get_type_hints(config_cls)

    assert {name for name, hint in written.items() if impl._a_tuple(hint)} == {
        name for name, hint in resolved.items() if impl._a_tuple(hint)
    }
    assert config_cls is KansoModifierConfig or impl._a_tuple(written["universe"])


def test_a_configuration_on_no_harness_base_is_read_as_written() -> None:
    """A class deriving from neither harness configuration is read as any other: its tuple is
    restored, written as an expression or as a string that spells one."""
    module = _imported(
        "class Plain:\n    windows: tuple[int, ...] = ()\n    marks: 'tuple[int, ...]' = ()\n",
        "impl_plain_probe",
    )

    assert impl._typed(module.Plain, {"windows": [1], "marks": [2]}) == {
        "windows": (1,),
        "marks": (2,),
    }


@pytest.mark.parametrize(
    ("written", "a_tuple"),
    [
        ("tuple[int, ...]", True),
        ("typing.Tuple[int]", True),
        ("tuple[int, int] | None", True),
        ("None | int | tuple[int]", True),
        ("Optional[tuple[int]]", True),
        ("tuple", False),
        ("int", False),
        ("int | None", False),
        ("dict[str, int]", False),
        ("make()[int]", False),
        ("pairs or tuple[int]", False),
        ("tuple[", False),
        ("-" * 100_000 + "1", False),
    ],
)
def test_a_string_annotation_is_read_as_the_expression_it_spells(
    written: str, a_tuple: bool
) -> None:
    """As `get_args` would hand the type back: a subscripted tuple alone, a member of a union
    or an argument of a subscript; nothing that does not parse, and nothing evaluated."""
    assert impl._a_tuple(written) is a_tuple
