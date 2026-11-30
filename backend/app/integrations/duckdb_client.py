"""Read-only DuckDB warehouse connector with lock-contention handling."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import re
import time

import duckdb
import pandas as pd

from app.core.config import get_settings

_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class WarehouseUnavailableError(Exception):
    """Raised when the DuckDB warehouse cannot be opened."""


class WarehouseLockedError(WarehouseUnavailableError):
    """Raised when another process (e.g. Airflow) holds the DuckDB write lock."""


def validate_identifier(name: str) -> str:
    """Ensure a schema or table name is a safe SQL identifier."""
    if not _IDENTIFIER_RE.match(name):
        raise ValueError(f"Invalid SQL identifier: {name!r}")
    return name


@contextmanager
def open_warehouse(
    path: str | Path | None = None,
    *,
    retries: int = 3,
    delay_seconds: float = 0.5,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """
    Open the DuckDB warehouse in read-only mode with brief retries on lock errors.

    Always closes the connection on exit.
    """
    target = Path(path) if path is not None else Path(get_settings().warehouse_path)
    if str(target) != ":memory:" and not target.exists():
        raise WarehouseUnavailableError(f"Warehouse file not found: {target}")

    con: duckdb.DuckDBPyConnection | None = None
    for attempt in range(retries):
        try:
            con = duckdb.connect(str(target), read_only=True)
            break
        except duckdb.IOException as exc:
            if "lock" in str(exc).lower():
                if attempt < retries - 1:
                    time.sleep(delay_seconds * (attempt + 1))
                    continue
                raise WarehouseLockedError(
                    f"Warehouse is locked by another process: {target}"
                ) from exc
            raise WarehouseUnavailableError(f"Cannot open warehouse {target}: {exc}") from exc

    assert con is not None
    try:
        yield con
    finally:
        con.close()


def read_table_df(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> pd.DataFrame:
    """Read a DuckDB table into a pandas DataFrame for validation."""
    safe_schema = validate_identifier(schema)
    safe_table = validate_identifier(table)
    return con.execute(f'SELECT * FROM "{safe_schema}"."{safe_table}"').df()