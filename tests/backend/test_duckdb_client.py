"""Unit tests for the read-only DuckDB client."""

from unittest.mock import patch

import duckdb
import pytest

from app.integrations.duckdb_client import (
    WarehouseLockedError,
    WarehouseUnavailableError,
    open_warehouse,
    read_table_df,
    validate_identifier,
)


def test_validate_identifier_accepts_valid_and_rejects_injection():
    assert validate_identifier("raw") == "raw"
    assert validate_identifier("fct_orders_2") == "fct_orders_2"
    with pytest.raises(ValueError):
        validate_identifier("orders; DROP TABLE users")


def test_open_warehouse_missing_file_raises_unavailable(tmp_path):
    missing = tmp_path / "does_not_exist.duckdb"
    with pytest.raises(WarehouseUnavailableError):
        with open_warehouse(missing):
            pass


def test_open_warehouse_lock_retries_then_raises(tmp_path):
    db_file = tmp_path / "locked.duckdb"
    db_file.write_bytes(b"placeholder")

    with patch(
        "app.integrations.duckdb_client.duckdb.connect",
        side_effect=duckdb.IOException("Could not set lock on file"),
    ) as mock_connect:
        with pytest.raises(WarehouseLockedError):
            with open_warehouse(db_file, retries=2, delay_seconds=0):
                pass
        assert mock_connect.call_count == 2


def test_open_warehouse_reads_table_read_only(tmp_path):
    db_file = tmp_path / "test.duckdb"
    writer = duckdb.connect(str(db_file))
    writer.execute("CREATE SCHEMA staging")
    writer.execute("CREATE TABLE staging.orders (order_id BIGINT, status VARCHAR)")
    writer.execute("INSERT INTO staging.orders VALUES (1, 'completed'), (2, 'pending')")
    writer.close()

    with open_warehouse(db_file) as con:
        df = read_table_df(con, "staging", "orders")

    assert len(df) == 2
    assert list(df.columns) == ["order_id", "status"]