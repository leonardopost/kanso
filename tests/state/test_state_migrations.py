"""Migrations, the stamped version and the connection settings the store guarantees."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from kanso.errors import KansoError, PreconditionError
from kanso.state import BUSY_TIMEOUT_MS, SCHEMA_VERSION, TABLES, StateStore, migrations, usable
from kanso.state import store as store_module


def test_shipped_migrations_are_ordered_and_well_named() -> None:
    shipped = migrations()
    assert shipped, "the package ships at least one migration"
    versions = [m.version for m in shipped]
    assert versions == sorted(versions)
    assert len(set(versions)) == len(versions)
    assert versions[0] == 1
    assert versions[-1] == SCHEMA_VERSION
    for migration in shipped:
        assert migration.name.startswith(f"{migration.version:04d}_")
        assert migration.name.endswith(".sql")
        assert migration.sql.strip().endswith(";")


def test_fresh_database_is_version_zero_with_everything_pending(db_path: Path) -> None:
    with StateStore(db_path) as store:
        assert store.schema_version() == 0
        assert store.pending() == [m.name for m in migrations()]
        assert store.tables() == []


def test_migrate_applies_everything_and_stamps_user_version(db_path: Path) -> None:
    with StateStore(db_path) as store:
        applied = store.migrate()
        assert applied == [m.name for m in migrations()]
        assert store.schema_version() == SCHEMA_VERSION
        assert store.pending() == []

    # PRAGMA user_version is authoritative: a plain sqlite3 connection reads the same number.
    raw = sqlite3.connect(db_path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    finally:
        raw.close()


def test_migrate_is_idempotent(store: StateStore) -> None:
    assert store.migrate() == []
    assert store.migrate() == []
    assert store.schema_version() == SCHEMA_VERSION


def test_every_named_table_exists(store: StateStore) -> None:
    assert store.tables() == sorted(TABLES)


def test_no_table_declares_a_foreign_key_into_cards(store: StateStore) -> None:
    """`cards` has been rebuilt by migration twice (`0005_redundant_cards.sql`,
    `0015_runner_up_cards.sql`), and migrations run with foreign keys on, so a row of another
    table naming a card by a foreign key would fail the next rebuild. A table that names a card
    — `measured_by` does — names it by its id and declares nothing."""
    referencing = [
        table
        for table in TABLES
        for row in store.connection.execute(f"PRAGMA foreign_key_list({table})")
        if row["table"] == "cards"
    ]
    assert referencing == []


def test_wal_and_busy_timeout_are_set(store: StateStore) -> None:
    journal = store.connection.execute("PRAGMA journal_mode").fetchone()[0]
    assert str(journal).lower() == "wal"
    assert store.connection.execute("PRAGMA busy_timeout").fetchone()[0] >= 5_000
    assert BUSY_TIMEOUT_MS >= 5_000
    assert store.connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_wal_survives_reopen_and_a_second_store_sees_the_schema(db_path: Path) -> None:
    with StateStore(db_path) as first:
        first.migrate()
    with StateStore(db_path) as second:
        assert second.pending() == []
        assert second.schema_version() == SCHEMA_VERSION
        journal = second.connection.execute("PRAGMA journal_mode").fetchone()[0]
        assert str(journal).lower() == "wal"


def test_a_failed_migration_leaves_the_version_untouched(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = (store_module.Migration(9999, "9999_broken.sql", "SELECT nonexistent_fn();"),)
    monkeypatch.setattr(store_module, "migrations", lambda: broken)
    with StateStore(db_path) as store:
        with pytest.raises(KansoError, match="9999_broken.sql"):
            store.migrate()
        assert store.schema_version() == 0
        assert store.connection.in_transaction is False


def test_a_write_rolls_back_on_failure(store: StateStore) -> None:
    before = len(store.events())
    with pytest.raises(sqlite3.Error), store._write() as conn:
        conn.execute("INSERT INTO events (ts, kind, subject) VALUES ('t', 'k', 's')")
        conn.execute("INSERT INTO no_such_table (x) VALUES (1)")
    assert store.connection.in_transaction is False
    assert len(store.events()) == before


def test_a_closed_store_refuses_every_call(db_path: Path) -> None:
    store = StateStore(db_path)
    store.migrate()
    store.close()
    store.close()  # idempotent
    with pytest.raises(PreconditionError, match="closed"):
        store.schema_version()


def test_a_store_refuses_to_cross_a_process_boundary(store: StateStore) -> None:
    store._pid += 1
    with pytest.raises(PreconditionError, match="opened by process"):
        store.event("nope", "nope")


class _FakeFile:
    def __init__(self, name: str, text: str = "SELECT 1;") -> None:
        self.name = name
        self._text = text

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._text


class _FakeDir:
    def __init__(self, children: list[_FakeFile]) -> None:
        self._children = children

    def __truediv__(self, other: str) -> _FakeDir:
        return self

    def iterdir(self) -> list[_FakeFile]:
        return self._children


@pytest.fixture
def _uncached_migrations() -> Iterator[None]:
    migrations.cache_clear()
    yield
    migrations.cache_clear()


def _patch_files(monkeypatch: pytest.MonkeyPatch, children: list[_FakeFile]) -> None:
    def fake_files(_package: str) -> Any:
        return _FakeDir(children)

    monkeypatch.setattr(store_module.resources, "files", fake_files)


@pytest.mark.usefixtures("_uncached_migrations")
def test_a_misnamed_migration_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_files(monkeypatch, [_FakeFile("init.sql"), _FakeFile("README.md")])
    with pytest.raises(KansoError, match="NNNN_name.sql"):
        migrations()


@pytest.mark.usefixtures("_uncached_migrations")
def test_two_migrations_sharing_a_version_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_files(monkeypatch, [_FakeFile("0001_a.sql"), _FakeFile("0001_b.sql")])
    with pytest.raises(KansoError, match="share version 1"):
        migrations()


@pytest.mark.usefixtures("_uncached_migrations")
def test_non_sql_files_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_files(
        monkeypatch, [_FakeFile("0002_b.sql"), _FakeFile("notes.txt"), _FakeFile("0001_a.sql")]
    )
    assert [m.name for m in migrations()] == ["0001_a.sql", "0002_b.sql"]


class _Result:
    def __init__(self, value: object) -> None:
        self._value = value

    def fetchone(self) -> tuple[object]:
        return (self._value,)


class _ScriptedConn:
    """A connection stub whose journal-mode pragmas follow a scripted sequence."""

    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = outcomes

    def execute(self, _sql: str) -> _Result:
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return _Result(outcome)


def test_enabling_wal_retries_while_another_process_holds_the_lock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    slept: list[float] = []
    monkeypatch.setattr(store_module.time, "sleep", slept.append)
    conn = _ScriptedConn(
        ["delete", sqlite3.OperationalError("database is locked"), "delete", "WAL"]
    )
    assert store_module._enable_wal(conn, 5.0) == "wal"  # type: ignore[arg-type]
    assert slept == [0.01]


def test_enabling_wal_gives_up_at_the_timeout() -> None:
    conn = _ScriptedConn(["delete", "delete"])
    assert store_module._enable_wal(conn, 0.0) == "delete"  # type: ignore[arg-type]


def test_a_database_that_cannot_run_in_wal_is_refused(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(store_module, "_enable_wal", lambda _conn, _timeout: "delete")
    with pytest.raises(PreconditionError, match="WAL"):
        StateStore(db_path)


@pytest.mark.parametrize("nth", range(1, len(migrations()) + 1))
def test_a_migration_another_process_applied_first_is_not_reported_as_ours(
    db_path: Path, nth: int
) -> None:
    """The loser of a concurrent migrate re-reads the version under the write lock.

    The handover is the interleaving two processes were measured taking: the loser reads
    the version, decides its `nth` migration is pending, and only then reaches
    `BEGIN IMMEDIATE`, by which time the winner has applied everything and committed. It
    is driven here by a trace callback on the loser's connection, which SQLite calls
    before the statement it names runs — so the winner takes the write lock the loser has
    not taken yet, on a second connection, and no version number is invented.

    Under a check made only before the lock, `nth` 4 and 5 leave the database unusable
    for good: both migrations succeed a second time and stamp their older number over the
    winner's, and the ALTER in 0006 then fails against a column that is already there.
    """
    winner_applied: list[str] = []
    begins: list[str] = []
    with StateStore(db_path) as winner, StateStore(db_path) as loser:

        def hand_over(statement: str) -> None:
            if not statement.upper().startswith("BEGIN"):
                return
            begins.append(statement)
            if len(begins) == nth:
                winner_applied.extend(winner.migrate())

        loser.connection.set_trace_callback(hand_over)
        applied = loser.migrate()
        loser.connection.set_trace_callback(None)

        assert applied == [m.name for m in migrations()[: nth - 1]], (
            "the loser reports what it applied itself and nothing the winner did"
        )
        assert winner_applied == [m.name for m in migrations()[nth - 1 :]]
        assert loser.schema_version() == SCHEMA_VERSION
        assert loser.pending() == []
        assert loser.tables() == sorted(TABLES)
        assert loser.connection.in_transaction is False
        usable(loser, db_path)


def test_a_migration_file_is_cut_where_sqlite_says_a_statement_ends() -> None:
    """Comments and their semicolons are not statement boundaries; the last `;` is the end."""
    sql = "-- one; two\nCREATE TABLE a (x TEXT DEFAULT 'a;b');\nDROP TABLE a;\n-- trailing\n"
    assert list(store_module._statements(sql)) == [
        "-- one; two\nCREATE TABLE a (x TEXT DEFAULT 'a;b');",
        "\nDROP TABLE a;",
    ]
    assert list(store_module._statements("")) == []


def test_every_shipped_migration_is_cut_into_statements_that_run() -> None:
    """Each shipped file yields at least one statement, and none of them is empty."""
    for migration in migrations():
        cut = list(store_module._statements(migration.sql))
        assert cut, migration.name
        assert "".join(cut) == migration.sql[: migration.sql.rindex(";") + 1], migration.name


def test_a_card_recorded_before_the_memory_migration_reads_back_with_no_tags(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0003 adds `cards.tags` over rows that exist: each reads as a card nobody tagged."""
    from kanso.research import records
    from kanso.schemas import resolve_venue_model

    venue = resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json")
    older = migrations()[:2]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        assert "signatures" not in store.tables()
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("a" * 64,)
        )
        conn.execute(
            "INSERT INTO runs (run_id, hyp_id, tag, lane, dir, base_sha, hypothesis_sha,"
            " program_sha, snapshot_id, criteria_version, card_budget_s, baseline_wall_s,"
            " baseline_peak_mem_gb, started_at) VALUES ('r', 'old', '20260101-1', 'op', 'd',"
            " ?, ?, ?, 's', '0.7.0', 60, 1, 1, '2026-01-01T00:00:00+00:00')",
            ("a" * 64, "a" * 64, "a" * 64),
        )
        conn.execute(
            "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
            " n_trials, n_trades, wall_s, venue_model, created_at) VALUES ('r', 'old', 1, 'op',"
            " ?, 'keep', 1.0, 1, 3, 1.0, ?, '2026-01-01T00:00:00+00:00')",
            ("a" * 64, json.dumps(venue)),
        )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[2:]]
        assert "signatures" in store.tables()
        (card,) = records.cards_of(store, "old")
        assert card.tags == []


def test_signatures_written_under_the_old_reading_are_emptied_by_the_migration(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0004 empties `signatures`: a signature read at period ends alone cannot be
    compared with one that also reads what a position spanned, and cannot be recomputed
    without the backtest that produced it, so the row goes and the card stays."""
    older = migrations()[:3]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("b" * 64,)
        )
        conn.execute(
            "INSERT INTO signatures (strategy_sha, hyp_id, hypothesis_sha, snapshot_id,"
            " criteria_version, signature, sessions, created_at) VALUES (?, 'old', 'h', 's',"
            " '0.8.1', '{\"2026-01-01\": []}', 1, 't')",
            ("b" * 64,),
        )
        conn.commit()
        assert conn.execute("SELECT COUNT(*) FROM signatures").fetchone()[0] == 1
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[3:]]
        assert store.connection.execute("SELECT COUNT(*) FROM signatures").fetchone()[0] == 0


def test_the_cards_table_is_rebuilt_to_admit_a_redundant_card_and_keeps_its_rows(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`status` carries a CHECK, which ALTER TABLE cannot widen, so 0005 rebuilds the
    table. The rows, the autoincrement and the indexes come across; the old shape refuses
    a redundant card and the new one takes it."""
    from kanso.schemas import resolve_venue_model

    venue = json.dumps(resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json"))
    older = migrations()[:4]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("c" * 64,)
        )
        conn.execute(
            "INSERT INTO runs (run_id, hyp_id, tag, lane, dir, base_sha, hypothesis_sha,"
            " program_sha, snapshot_id, criteria_version, card_budget_s, baseline_wall_s,"
            " baseline_peak_mem_gb, started_at) VALUES ('r', 'old', '20260101-1', 'op', 'd',"
            " ?, ?, ?, 's', '0.8.1', 60, 1, 1, '2026-01-01T00:00:00+00:00')",
            ("c" * 64, "c" * 64, "c" * 64),
        )
        conn.execute(
            "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
            " n_trials, n_trades, wall_s, venue_model, tags, created_at) VALUES ('r', 'old', 1,"
            " 'op', ?, 'keep', 1.0, 1, 3, 1.0, ?, '[\"exit_stop\"]',"
            " '2026-01-01T00:00:00+00:00')",
            ("c" * 64, venue),
        )
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
                " n_trials, n_trades, wall_s, venue_model, created_at) VALUES ('r', 'old', 2,"
                " 'op', ?, 'redundant', 1.0, 2, 3, 1.0, ?, '2026-01-01T00:00:00+00:00')",
                ("c" * 64, venue),
            )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[4:]]
        conn = store.connection
        (kept,) = conn.execute("SELECT card_id, status, tags FROM cards").fetchall()
        assert (kept["card_id"], kept["status"], kept["tags"]) == (1, "keep", '["exit_stop"]')
        conn.execute(
            "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
            " n_trials, n_trades, wall_s, venue_model, created_at) VALUES ('r', 'old', 2, 'op',"
            " ?, 'redundant', 1.0, 2, 3, 1.0, ?, '2026-01-01T00:00:00+00:00')",
            ("c" * 64, venue),
        )
        assert conn.execute("SELECT MAX(card_id) FROM cards").fetchone()[0] == 2
        # AUTOINCREMENT or not, the id after a one-row table is 2; the difference is
        # whether a freed id is handed out again, so the rebuilt table is asked that.
        conn.execute("DELETE FROM cards WHERE card_id = 2")
        conn.execute(
            "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
            " n_trials, n_trades, wall_s, venue_model, created_at) VALUES ('r', 'old', 3, 'op',"
            " ?, 'redundant', 1.0, 3, 3, 1.0, ?, '2026-01-01T00:00:00+00:00')",
            ("c" * 64, venue),
        )
        assert conn.execute("SELECT MAX(card_id) FROM cards").fetchone()[0] == 3, (
            "the high-water mark came across, so no card_id is ever reused"
        )
        assert sorted(
            str(row[0])
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name = 'cards'"
                " AND name NOT LIKE 'sqlite_%'"
            )
        ) == ["cards_hyp", "cards_run", "cards_strategy_sha"]
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
                " n_trials, n_trades, wall_s, venue_model, created_at) VALUES ('r', 'old', 4,"
                " 'op', ?, 'promising', 1.0, 4, 3, 1.0, ?, '2026-01-01T00:00:00+00:00')",
                ("c" * 64, venue),
            )


def test_a_signature_written_before_the_metric_column_reads_back_without_a_number(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0006 adds `signatures.metric` over rows that exist, and such a row has no number.

    Nothing released can hold one — 0004 empties this table in the same version — but the
    column is nullable, so the reading has to be stated: a stored book with no result on
    record is not an anchor, because the premise it would be matched against cannot be
    tested. The row is reached the only way it can be: by stopping the migrations one
    short and writing it by hand.
    """
    older = migrations()[:5]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("d" * 64,)
        )
        conn.execute(
            "INSERT INTO signatures (strategy_sha, hyp_id, hypothesis_sha, snapshot_id,"
            " criteria_version, signature, sessions, created_at) VALUES (?, 'old', 'h', 's',"
            " '0.9.0', '{\"2026-01-01\": []}', 1, 't')",
            ("d" * 64,),
        )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[5:]]
        (row,) = store.connection.execute("SELECT sessions, metric FROM signatures").fetchall()
        assert (row["sessions"], row["metric"]) == (1, None)


def test_a_signature_written_before_the_reading_column_reads_back_without_one(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0007 adds `signatures.measured_under`, and such a row says nothing about its number.

    The four pins a signature is selected by fix the question and the data and nothing
    about the arithmetic — the capital, the folds, the return period, the cost model and
    an attached construct's host version all move a number while every pin stands still —
    so the number carries what it was measured under, and a row that carries none is no
    anchor. `research/records.py` gets that for free: SQL's `=` is false for NULL.
    """
    older = migrations()[:6]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("e" * 64,)
        )
        conn.execute(
            "INSERT INTO signatures (strategy_sha, hyp_id, hypothesis_sha, snapshot_id,"
            " criteria_version, signature, sessions, metric, created_at) VALUES (?, 'old', 'h',"
            " 's', '0.9.0', '{\"2026-01-01\": []}', 1, 1.5, 't')",
            ("e" * 64,),
        )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[6:]]
        (row,) = store.connection.execute(
            "SELECT metric, measured_under FROM signatures"
        ).fetchall()
        assert (row["metric"], row["measured_under"]) == (1.5, None)
        (matched,) = store.connection.execute(
            "SELECT COUNT(*) FROM signatures WHERE measured_under = ?", ("any reading",)
        ).fetchone()
        assert matched == 0, "a row with no reading matches no reading, which is the rule"


def test_the_reading_becomes_part_of_the_signature_key_and_the_rows_come_across(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0007 left the reading out of the key, so two readings of one strategy collided.

    `record_signature` writes with `INSERT OR REPLACE`, and the selection reads a row only
    under the reading it was measured with, so the older reading's anchor was dropped by
    the newer one and no run under it could find a repeat again. 0008 rebuilds the table
    with the reading as a fifth key column: the rows come across, and the same bytes under
    two readings are two rows where the old shape kept one.
    """
    older = migrations()[:7]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        conn.execute(
            "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", ("f" * 64,)
        )
        write = (
            "INSERT OR REPLACE INTO signatures (strategy_sha, hyp_id, hypothesis_sha,"
            " snapshot_id, criteria_version, signature, sessions, metric, measured_under,"
            " created_at) VALUES (?, 'old', 'h', 's', '0.9.0', '{\"2026-01-01\": []}',"
            " 1, ?, ?, 't')"
        )
        conn.execute(write, ("f" * 64, 1.0, "four folds"))
        conn.execute(write, ("f" * 64, 2.0, "three folds"))
        assert [
            tuple(row) for row in conn.execute("SELECT metric, measured_under FROM signatures")
        ] == [(2.0, "three folds")], "the older reading's anchor was replaced by the newer one"
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[7:]]
        conn = store.connection
        assert [
            tuple(row) for row in conn.execute("SELECT metric, measured_under FROM signatures")
        ] == [(2.0, "three folds")], "the row that survived comes across"
        conn.execute(write, ("f" * 64, 1.0, "four folds"))
        assert sorted(
            tuple(row) for row in conn.execute("SELECT measured_under, metric FROM signatures")
        ) == [("four folds", 1.0), ("three folds", 2.0)], "and now both readings stand"
        conn.execute(write, ("f" * 64, 1.5, "four folds"))
        assert sorted(
            tuple(row) for row in conn.execute("SELECT measured_under, metric FROM signatures")
        ) == [("four folds", 1.5), ("three folds", 2.0)], (
            "the same bytes under one reading are still one row"
        )


def test_a_run_whose_baseline_traded_is_given_its_base_as_the_card_its_budget_was_struck_from(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0016 adds `runs.budget_sha` over runs that exist: the budget of one whose baseline
    traded was struck from that baseline, which is its base; one whose baseline traded
    nothing holds NULL, so its next card that trades strikes its budget."""
    from kanso.research import records
    from kanso.schemas import resolve_venue_model

    venue = json.dumps(resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json"))
    older = migrations()[:15]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        for hyp_id, base, trades in (("traded", "a" * 64, 7), ("idle", "b" * 64, 0)):
            conn.execute(
                "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
                " VALUES (?, 'researching', 't', 't')",
                (hyp_id,),
            )
            conn.execute(
                "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')",
                (base,),
            )
            conn.execute(
                "INSERT INTO runs (run_id, hyp_id, tag, lane, dir, base_sha, hypothesis_sha,"
                " program_sha, snapshot_id, criteria_version, card_budget_s, baseline_wall_s,"
                " baseline_peak_mem_gb, started_at) VALUES (?, ?, '20260101-1', 'op', 'd',"
                " ?, ?, ?, 's', '0.20.0', 60, 1, 1, '2026-01-01T00:00:00+00:00')",
                (f"r-{hyp_id}", hyp_id, base, base, base),
            )
            conn.execute(
                "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
                " n_trials, n_trades, wall_s, venue_model, description, created_at) VALUES"
                " (?, ?, 1, 'op', ?, 'discard', 0.0, 1, ?, 1.0, ?, 'baseline',"
                " '2026-01-01T00:00:00+00:00')",
                (f"r-{hyp_id}", hyp_id, base, trades, venue),
            )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[15:]]
        assert records.require_active(store, "traded").budget_sha == "a" * 64
        assert records.require_active(store, "idle").budget_sha is None


def test_a_certificate_recorded_before_looks_were_counted_reads_back_with_no_hold_out(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0018 adds `certificates.holdout` over certificates that exist: one written before
    holds NULL and reads back as a certificate that recorded no look — and, struck from the
    rows each time, it is a look at its window at once."""
    from datetime import date

    from kanso.certify import certificate
    from kanso.certify.looks import looks
    from kanso.schemas import resolve_venue_model

    venue = json.dumps(resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json"))
    gates = json.dumps([{"id": "embargoed_window", "stage": "cert", "pass": True}])
    older = migrations()[:17]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('demo_mr', 'certified', 't', 't')"
        )
        conn.execute(
            "INSERT INTO certificates (hyp_id, hypothesis_sha, strategy_sha, plan_version,"
            " nautilus_version, venue_model, snapshot_id, criteria_version, construct, objective,"
            " gates, n_trials, verdict, path, created_at) VALUES ('demo_mr', '', ?, 1,"
            " '1.231.0', ?, 's1', '0.20.0', '{\"id\": \"sleeve\"}',"
            ' \'{"id": "wf_sharpe_net", "value": 1.0, "se": 0.5}\', ?, 4, \'pass\', \'p\','
            " '2026-01-01T00:00:00+00:00')",
            ("a" * 64, venue, gates),
        )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[17:]]
        (held,) = certificate.of(store, "demo_mr")
        assert held.holdout is None
        found = looks(store, "demo_mr", (date(2024, 1, 1), date(2024, 12, 31)))
        assert found.look == 2, "a hypothesis whose pin is unknown cannot show it looked elsewhere"


def test_a_card_recorded_before_forecasts_were_counted_answered_none_and_traded_as_it_did(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0020 adds `cards.n_forecasts` over cards that exist: each answered no forecast, so a
    card that traded still acted and one that traded nothing still did not."""
    from kanso.research import records
    from kanso.schemas import resolve_venue_model

    venue = json.dumps(resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json"))
    older = migrations()[:19]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('old', 'researching', 't', 't')"
        )
        for sha in ("a" * 64, "b" * 64):
            conn.execute(
                "INSERT INTO blobs (sha, data, size, created_at) VALUES (?, X'00', 1, 't')", (sha,)
            )
        conn.execute(
            "INSERT INTO runs (run_id, hyp_id, tag, lane, dir, base_sha, hypothesis_sha,"
            " program_sha, snapshot_id, criteria_version, card_budget_s, baseline_wall_s,"
            " baseline_peak_mem_gb, started_at) VALUES ('r', 'old', '20260101-1', 'op', 'd',"
            " ?, ?, ?, 's', '0.20.0', 60, 1, 1, '2026-01-01T00:00:00+00:00')",
            ("a" * 64, "a" * 64, "a" * 64),
        )
        for seq, sha, trades in ((1, "a" * 64, 3), (2, "b" * 64, 0)):
            conn.execute(
                "INSERT INTO cards (run_id, hyp_id, seq, lane, strategy_sha, status, metric,"
                " n_trials, n_trades, wall_s, venue_model, description, created_at) VALUES"
                " ('r', 'old', ?, 'op', ?, 'discard', 0.0, 1, ?, 1.0, ?, 'old',"
                " '2026-01-01T00:00:00+00:00')",
                (seq, sha, trades, venue),
            )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[19:]]
        cards = records.cards_of(store, "old")
        assert [(c.n_trades, c.n_forecasts) for c in cards] == [(3, 0), (0, 0)]
        assert all(c.venue_model is not None for c in cards)
        assert records.candidates(store, "old") == 1, "only the card that traded acted"


# --- a database this package cannot correctly write, in either direction ------


def test_a_migrated_database_is_neither_behind_nor_ahead(db_path: Path) -> None:
    with StateStore(db_path) as store:
        store.migrate()

        assert store.pending() == []
        assert store.ahead_by() == 0
        usable(store, db_path)


def test_a_database_behind_the_package_is_refused_with_the_migration_to_run(
    db_path: Path,
) -> None:
    with StateStore(db_path) as store:
        with pytest.raises(PreconditionError, match="behind this kanso") as caught:
            usable(store, db_path)

        assert "kanso migrate" in (caught.value.remedy or "")


def test_a_database_ahead_of_the_package_is_refused_by_how_far(db_path: Path) -> None:
    """`pending` only looks upward, so a downgrade would otherwise read as up to date."""
    with StateStore(db_path) as store:
        store.migrate()
        newest = max(m.version for m in migrations())
        store.connection.execute(f"PRAGMA user_version = {newest + 3}")

        assert store.pending() == []
        assert store.ahead_by() == 3
        with pytest.raises(PreconditionError, match="written by a later kanso"):
            usable(store, db_path)


def test_the_daemon_entry_point_refuses_before_it_takes_the_lock(
    db_path: Path, tmp_path: Path
) -> None:
    """A service unit starts `serve`, and the supervisor never opens the store itself.

    Checking only where a store is opened for work would let a unit come up and restart
    lanes that each refuse, so the refusal has to happen here, before anything is spawned.
    """
    from kanso.research.daemon import main
    from kanso.workspace import init

    root = tmp_path / "ws"
    init(root)
    with StateStore(root / "state.db") as store:
        store.migrate()
        newest = max(m.version for m in migrations())
        store.connection.execute(f"PRAGMA user_version = {newest + 1}")

    with pytest.raises(PreconditionError, match="written by a later kanso"):
        main(["serve", str(root)])


def test_a_certificate_recorded_before_forecasts_were_certified_reads_back_with_no_report(
    db_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """0021 adds `certificates.forecast` over certificates that exist: one written before holds
    NULL and reads back as the trading certificate it is, its look stating no bound."""
    from kanso.certify import certificate
    from kanso.schemas import resolve_venue_model

    venue = json.dumps(resolve_venue_model("XNAS", max_leverage=1.0).model_dump(mode="json"))
    gates = json.dumps([{"id": "embargoed_window", "stage": "cert", "pass": True}])
    look = {"window_start": "2024-01-01", "window_end": "2024-12-31", "look": 1}
    older = migrations()[:20]
    monkeypatch.setattr(store_module, "migrations", lambda: older)
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in older]
        conn = store.connection
        conn.execute(
            "INSERT INTO hypotheses (hyp_id, status, created_at, updated_at)"
            " VALUES ('demo_mr', 'certified', 't', 't')"
        )
        conn.execute(
            "INSERT INTO certificates (hyp_id, hypothesis_sha, strategy_sha, plan_version,"
            " nautilus_version, venue_model, snapshot_id, criteria_version, construct, objective,"
            " gates, n_trials, verdict, path, created_at, holdout) VALUES ('demo_mr', '', ?, 1,"
            " '1.231.0', ?, 's1', '0.20.0', '{\"id\": \"sleeve\"}',"
            ' \'{"id": "wf_sharpe_net", "value": 1.0, "se": 0.5}\', ?, 4, \'pass\', \'p\','
            " '2026-01-01T00:00:00+00:00', ?)",
            ("a" * 64, venue, gates, json.dumps({**look, "lineage": ["demo_mr"]})),
        )
        conn.commit()
    monkeypatch.undo()
    with StateStore(db_path) as store:
        assert store.migrate() == [m.name for m in migrations()[20:]]
        (held,) = certificate.of(store, "demo_mr")
        assert held.forecast is None and held.venue_model is not None
        assert held.holdout is not None and held.holdout.bound is None
