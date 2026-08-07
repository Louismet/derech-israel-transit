import sqlite3

import pytest

from transit_backend.sqlite_runtime import sqlite_connection


def test_sqlite_connection_commits_rolls_back_configures_and_closes(tmp_path) -> None:
    path = tmp_path / "managed.sqlite3"
    with sqlite_connection(
        path,
        row_factory=sqlite3.Row,
        pragmas=("PRAGMA foreign_keys=ON",),
    ) as connection:
        connection.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, value TEXT)")
        connection.execute("INSERT INTO events(value) VALUES ('saved')")
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        closed_connection = connection

    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        closed_connection.execute("SELECT 1")

    with pytest.raises(RuntimeError, match="roll back"), sqlite_connection(path) as connection:
        connection.execute("INSERT INTO events(value) VALUES ('discarded')")
        raise RuntimeError("roll back")

    with sqlite_connection(path, row_factory=sqlite3.Row) as connection:
        rows = connection.execute("SELECT value FROM events ORDER BY id").fetchall()
    assert [row["value"] for row in rows] == ["saved"]
