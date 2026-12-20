"""Retirement: the last move a version makes, recorded in its file and in the store."""

from __future__ import annotations

import pytest

from kanso.errors import Exit, KansoError
from kanso.state import StateStore
from kanso.strategy import files
from kanso.workspace import Workspace

from .conftest import HYP_ID, draft_version


def composed(ws: Workspace, store: StateStore, versions: int = 1, state: str = "composed") -> None:
    """A strategy of `versions` versions, each in `state`, in its file and indexed."""
    first = draft_version(store, HYP_ID).model_copy(update={"state": state})
    held = None
    for number in range(1, versions + 1):
        version = first.model_copy(update={"version": number})
        held = files.appended(held, HYP_ID, version)
        files.record(store, HYP_ID, version)
    assert held is not None
    files.write(ws, held)


def states(ws: Workspace) -> list[str]:
    return [one.state for one in files.require(ws, HYP_ID).versions]


def test_a_composed_version_is_retired_in_its_file_and_its_row(
    ws: Workspace, store: StateStore
) -> None:
    composed(ws, store)

    done = files.retire(ws, store, HYP_ID)

    assert (done.strategy_id, done.version, done.was, done.label) == (
        HYP_ID,
        1,
        "composed",
        f"{HYP_ID}@1",
    )
    assert states(ws) == ["retired"]
    row = store.connection.execute(
        "SELECT state, stage FROM strategy_versions WHERE strategy_id = ? AND version = 1",
        (HYP_ID,),
    ).fetchone()
    assert (row["state"], row["stage"]) == ("retired", None)
    (event,) = [one for one in store.events(subject=f"{HYP_ID}@1") if one.kind == "retired"]
    assert event.detail == {"strategy": HYP_ID, "version": 1, "was": "composed"}


def test_a_version_an_earlier_kanso_left_on_a_stage_is_taken_off_it_in_the_record(
    ws: Workspace, store: StateStore
) -> None:
    """This kanso runs no stage, so leaving one is a fact of the record and nothing else."""
    composed(ws, store, state="paper")
    store.connection.execute(
        "UPDATE strategy_versions SET stage = 'paper', capital = 40000, joined_at = '2024-03-01'"
        " WHERE strategy_id = ?",
        (HYP_ID,),
    )

    done = files.retire(ws, store, HYP_ID)

    assert done.was == "paper"
    row = store.connection.execute(
        "SELECT state, stage, capital, joined_at FROM strategy_versions WHERE strategy_id = ?",
        (HYP_ID,),
    ).fetchone()
    assert tuple(row) == ("retired", None, None, None)


def test_the_version_retired_by_default_is_the_latest(ws: Workspace, store: StateStore) -> None:
    composed(ws, store, versions=2)

    assert files.retire(ws, store, HYP_ID).version == 2
    assert states(ws) == ["composed", "retired"]


def test_a_version_may_be_named(ws: Workspace, store: StateStore) -> None:
    composed(ws, store, versions=2)

    assert files.retire(ws, store, HYP_ID, 1).version == 1
    assert states(ws) == ["retired", "composed"]


@pytest.mark.parametrize("version", [0, 4])
def test_a_version_the_strategy_does_not_have_is_refused(
    ws: Workspace, store: StateStore, version: int
) -> None:
    composed(ws, store)

    with pytest.raises(KansoError) as raised:
        files.retire(ws, store, HYP_ID, version)

    assert raised.value.code == Exit.PRECONDITION
    assert f"has no version {version}; it has 1..1" in raised.value.message


def test_retiring_twice_is_refused(ws: Workspace, store: StateStore) -> None:
    """The second retirement would record a move that changed nothing."""
    composed(ws, store)
    files.retire(ws, store, HYP_ID)

    with pytest.raises(KansoError) as raised:
        files.retire(ws, store, HYP_ID)

    assert raised.value.code == Exit.PRECONDITION
    assert "already retired" in raised.value.message
    assert (
        raised.value.remedy
        == f"run `kanso strat show {HYP_ID}` to see what state its versions are in"
    )
