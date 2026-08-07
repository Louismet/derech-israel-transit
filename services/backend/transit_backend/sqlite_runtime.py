import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

RowFactory = Callable[[sqlite3.Cursor, tuple[Any, ...]], Any]


@contextmanager
def sqlite_connection(
    database: str | Path,
    *,
    timeout: float = 5,
    uri: bool = False,
    row_factory: RowFactory | None = None,
    pragmas: tuple[str, ...] = (),
) -> Iterator[sqlite3.Connection]:
    """Commit or roll back each unit of work, then always close its SQLite handle."""
    connection = sqlite3.connect(database, timeout=timeout, uri=uri)
    try:
        if row_factory is not None:
            connection.row_factory = row_factory
        for pragma in pragmas:
            connection.execute(pragma)
        with connection:
            yield connection
    finally:
        connection.close()
