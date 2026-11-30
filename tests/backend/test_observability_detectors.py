"""Unit tests for freshness, volume, and schema change detectors."""

from decimal import Decimal

import duckdb

from app.models.enums import FreshnessStatus, SchemaChangeType, VolumeStatus
from app.observability.freshness import classify_freshness
from app.observability.schema_tracker import (
    ColumnSpec,
    compute_schema_hash,
    diff_columns,
    inspect_duckdb_columns,
)
from app.observability.volume import classify_volume


def test_classify_freshness():
    assert classify_freshness(None, 1440, 2880) == FreshnessStatus.UNKNOWN
    assert classify_freshness(60, 1440, 2880) == FreshnessStatus.FRESH
    assert classify_freshness(1440, 1440, 2880) == FreshnessStatus.FRESH
    assert classify_freshness(2000, 1440, 2880) == FreshnessStatus.WARNING
    assert classify_freshness(4320, 1440, 2880) == FreshnessStatus.STALE


def test_classify_volume():
    threshold = Decimal("50.00")
    assert classify_volume(0, None, min_rows=1, threshold_pct=threshold) == VolumeStatus.EMPTY
    assert classify_volume(5, None, min_rows=10, threshold_pct=threshold) == VolumeStatus.DROP
    assert (
        classify_volume(600, Decimal("-88.00"), min_rows=1, threshold_pct=threshold)
        == VolumeStatus.DROP
    )
    assert (
        classify_volume(9000, Decimal("80.00"), min_rows=1, threshold_pct=threshold)
        == VolumeStatus.SPIKE
    )
    assert (
        classify_volume(5100, Decimal("2.00"), min_rows=1, threshold_pct=threshold)
        == VolumeStatus.NORMAL
    )


def test_inspect_duckdb_columns_and_hash():
    con = duckdb.connect(":memory:")
    con.execute("CREATE SCHEMA raw")
    con.execute("CREATE TABLE raw.orders (order_id BIGINT NOT NULL, status VARCHAR)")

    cols = inspect_duckdb_columns(con, "raw", "orders")
    con.close()

    assert cols == [
        ColumnSpec(position=1, name="order_id", data_type="BIGINT", is_nullable=False),
        ColumnSpec(position=2, name="status", data_type="VARCHAR", is_nullable=True),
    ]
    assert len(compute_schema_hash(cols)) == 64
    assert compute_schema_hash(cols) == compute_schema_hash(list(reversed(cols)))


def test_diff_columns_detects_add_remove_type_and_nullability():
    old = [
        ColumnSpec(1, "order_id", "BIGINT", False),
        ColumnSpec(2, "status", "VARCHAR", True),
        ColumnSpec(3, "legacy_flag", "BOOLEAN", True),
    ]
    new = [
        ColumnSpec(1, "order_id", "VARCHAR", True),
        ColumnSpec(2, "status", "VARCHAR", True),
        ColumnSpec(3, "coupon_code", "VARCHAR", True),
    ]

    changes = diff_columns(old, new)
    assert (SchemaChangeType.COLUMN_REMOVED, "legacy_flag", "BOOLEAN", None) in changes
    assert (SchemaChangeType.COLUMN_ADDED, "coupon_code", None, "VARCHAR") in changes
    assert (SchemaChangeType.TYPE_CHANGED, "order_id", "BIGINT", "VARCHAR") in changes
    assert (SchemaChangeType.NULLABILITY_CHANGED, "order_id", "False", "True") in changes


def test_diff_columns_detects_likely_rename():
    old = [ColumnSpec(1, "unit_price", "DECIMAL(10,2)", True)]
    new = [ColumnSpec(1, "price", "DECIMAL(10,2)", True)]

    changes = diff_columns(old, new)
    assert changes == [
        (SchemaChangeType.COLUMN_RENAMED, "price", "unit_price", "price")
    ]