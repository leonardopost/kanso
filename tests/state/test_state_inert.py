"""The tables an earlier kanso's stages wrote stay in the store, and nothing touches them.

`approvals` held the operator's named sign-off a promotion moved capital against, and
`sessions` the node, engine, paper and live sessions a stage ran. kanso deploys nothing and
places no order, so no module of the package names either in a statement, and no migration
drops, alters or rewrites them: a workspace that recorded them keeps every row it recorded.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import kanso
from kanso.state import SCHEMA_VERSION, TABLES, StateStore, migrations

INERT = ("approvals", "sessions")

_PACKAGE = Path(kanso.__file__).parent
_CREATED_BY = "0001_init.sql"
"""The one migration that names them: it created them."""

_STATEMENT = re.compile(
    rf"\b(?:FROM|INTO|UPDATE|JOIN|TABLE)\s+[\"'`]?({'|'.join(INERT)})\b", re.IGNORECASE
)


def statements_on_inert_tables(text: str) -> list[str]:
    """Every inert table a SQL statement in `text` reads, writes, creates or drops."""
    return [match.group(1).lower() for match in _STATEMENT.finditer(text)]


def test_the_scan_sees_a_statement_on_either_table_and_nothing_else() -> None:
    assert statements_on_inert_tables("SELECT count(*) FROM approvals") == ["approvals"]
    assert statements_on_inert_tables('INSERT INTO "sessions" (mode) VALUES (?)') == ["sessions"]
    assert statements_on_inert_tables("update Sessions set ended_at = ?") == ["sessions"]
    assert statements_on_inert_tables("DROP TABLE approvals") == ["approvals"]
    assert statements_on_inert_tables("a JOIN sessions s ON s.target = v.strategy_id") == [
        "sessions"
    ]
    assert statements_on_inert_tables("warmed on the sessions before the window") == []
    assert statements_on_inert_tables("SELECT * FROM approvals_log") == []
    assert statements_on_inert_tables("SELECT sessions FROM signatures") == []


def test_no_module_of_the_package_reads_or_writes_either_table() -> None:
    touching = {
        str(path.relative_to(_PACKAGE)): found
        for path in sorted(_PACKAGE.rglob("*.py"))
        if (found := statements_on_inert_tables(path.read_text(encoding="utf-8")))
    }

    assert touching == {}


def test_no_migration_after_the_first_touches_either_table() -> None:
    later = {
        migration.name: found
        for migration in migrations()
        if migration.name != _CREATED_BY and (found := statements_on_inert_tables(migration.sql))
    }

    assert later == {}


def test_both_tables_stay_in_the_schema_and_keep_the_rows_an_earlier_kanso_wrote(
    previous_release_db: Path,
) -> None:
    """Rows a release that deployed wrote read back unchanged once every later migration ran."""
    conn = sqlite3.connect(previous_release_db)
    with conn:
        conn.execute(
            "INSERT INTO approvals (action, subject, approved_by, created_at)"
            " VALUES ('promote', 'demo_mr@1', 'operator', '2026-01-02T00:00:00+00:00')"
        )
        conn.execute(
            "INSERT INTO sessions (session_id, mode, target, started_at)"
            " VALUES ('s1', 'paper', 'demo_mr@1', '2026-01-02T00:00:00+00:00')"
        )
    conn.close()

    with StateStore(previous_release_db) as store:
        assert store.migrate(), "the later migrations ran over the rows"
        assert store.schema_version() == SCHEMA_VERSION
        assert set(INERT) <= set(store.tables()) and set(INERT) <= set(TABLES)
        approvals = store.connection.execute("SELECT action, subject FROM approvals").fetchall()
        sessions = store.connection.execute("SELECT mode, target FROM sessions").fetchall()

    assert [tuple(row) for row in approvals] == [("promote", "demo_mr@1")]
    assert [tuple(row) for row in sessions] == [("paper", "demo_mr@1")]
