"""Schema change detector: snapshots DuckDB table schemas and diffs consecutive versions."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

import duckdb
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.duckdb_client import (
    WarehouseUnavailableError,
    open_warehouse,
    validate_identifier,
)
from app.models.dataset import Dataset
from app.models.enums import SchemaChangeType
from app.models.schema_tracking import DatasetColumn, DatasetSchema, SchemaChange


@dataclass(frozen=True)
class ColumnSpec:
    """Normalized column metadata from DuckDB or PostgreSQL."""

    position: int
    name: str
    data_type: str
    is_nullable: bool


def _resolve_target(dataset: Dataset) -> tuple[str, str]:
    if dataset.location and "." in dataset.location:
        schema, table = dataset.location.split(".", 1)
        return schema.strip(), table.strip()
    return dataset.layer, dataset.name


def compute_schema_hash(columns: list[ColumnSpec]) -> str:
    """Return a deterministic 64-char SHA-256 hex digest for a column list."""
    payload = [
        {
            "position": c.position,
            "name": c.name,
            "data_type": c.data_type,
            "is_nullable": c.is_nullable,
        }
        for c in sorted(columns, key=lambda col: col.position)
    ]
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def inspect_duckdb_columns(
    con: duckdb.DuckDBPyConnection,
    schema: str,
    table: str,
) -> list[ColumnSpec]:
    """Read column definitions from DuckDB using DESCRIBE."""
    safe_schema = validate_identifier(schema)
    safe_table = validate_identifier(table)
    rows = con.execute(f'DESCRIBE "{safe_schema}"."{safe_table}"').fetchall()
    return [
        ColumnSpec(
            position=idx,
            name=str(row[0]),
            data_type=str(row[1]),
            is_nullable=(str(row[2]).upper() == "YES"),
        )
        for idx, row in enumerate(rows, start=1)
    ]


def diff_columns(
    old_cols: list[ColumnSpec],
    new_cols: list[ColumnSpec],
) -> list[tuple[SchemaChangeType, str, str | None, str | None]]:
    """Compare two column lists and return detected SchemaChange tuples."""
    old_by_name = {c.name: c for c in old_cols}
    new_by_name = {c.name: c for c in new_cols}

    removed = [c for c in old_cols if c.name not in new_by_name]
    added = [c for c in new_cols if c.name not in old_by_name]

    changes: list[tuple[SchemaChangeType, str, str | None, str | None]] = []

    # Heuristic: if a single removed and added column share the same type, treat as rename.
    matched_removed: set[str] = set()
    matched_added: set[str] = set()
    if len(removed) == 1 and len(added) == 1 and removed[0].data_type == added[0].data_type:
        old_c, new_c = removed[0], added[0]
        changes.append((SchemaChangeType.COLUMN_RENAMED, new_c.name, old_c.name, new_c.name))
        matched_removed.add(old_c.name)
        matched_added.add(new_c.name)

    for col in removed:
        if col.name not in matched_removed:
            changes.append((SchemaChangeType.COLUMN_REMOVED, col.name, col.data_type, None))

    for col in added:
        if col.name not in matched_added:
            changes.append((SchemaChangeType.COLUMN_ADDED, col.name, None, col.data_type))

    for name, new_col in new_by_name.items():
        old_col = old_by_name.get(name)
        if old_col is None:
            continue
        if old_col.data_type != new_col.data_type:
            changes.append(
                (SchemaChangeType.TYPE_CHANGED, name, old_col.data_type, new_col.data_type)
            )
        if old_col.is_nullable != new_col.is_nullable:
            changes.append(
                (
                    SchemaChangeType.NULLABILITY_CHANGED,
                    name,
                    str(old_col.is_nullable),
                    str(new_col.is_nullable),
                )
            )

    return changes


def check_dataset_schema(
    db: Session,
    dataset: Dataset,
    *,
    now: datetime | None = None,
    warehouse_path: str | Path | None = None,
) -> list[SchemaChange]:
    """Snapshot DuckDB schema if changed and persist any detected SchemaChange rows."""
    checked_at = now or datetime.now(timezone.utc)
    schema, table = _resolve_target(dataset)

    try:
        with open_warehouse(warehouse_path) as con:
            new_cols = inspect_duckdb_columns(con, schema, table)
    except (WarehouseUnavailableError, Exception):
        return []

    if not new_cols:
        return []

    new_hash = compute_schema_hash(new_cols)
    latest = db.scalar(
        select(DatasetSchema)
        .where(DatasetSchema.dataset_id == dataset.id)
        .order_by(DatasetSchema.version.desc())
        .limit(1)
    )

    if latest is not None and latest.schema_hash == new_hash:
        return []

    next_version = 1 if latest is None else latest.version + 1
    snapshot = DatasetSchema(
        dataset_id=dataset.id,
        version=next_version,
        schema_hash=new_hash,
        captured_at=checked_at,
    )
    db.add(snapshot)
    db.flush()

    for col in new_cols:
        db.add(
            DatasetColumn(
                schema_id=snapshot.id,
                position=col.position,
                name=col.name,
                data_type=col.data_type,
                is_nullable=col.is_nullable,
            )
        )

    detected_changes: list[SchemaChange] = []
    if latest is not None:
        old_rows = list(
            db.scalars(
                select(DatasetColumn)
                .where(DatasetColumn.schema_id == latest.id)
                .order_by(DatasetColumn.position)
            )
        )
        old_cols = [
            ColumnSpec(
                position=r.position,
                name=r.name,
                data_type=r.data_type,
                is_nullable=r.is_nullable,
            )
            for r in old_rows
        ]
        for change_type, col_name, old_val, new_val in diff_columns(old_cols, new_cols):
            change = SchemaChange(
                dataset_id=dataset.id,
                from_schema_id=latest.id,
                to_schema_id=snapshot.id,
                change_type=change_type.value,
                column_name=col_name,
                old_value=old_val,
                new_value=new_val,
                detected_at=checked_at,
            )
            db.add(change)
            detected_changes.append(change)

    db.commit()
    for change in detected_changes:
        db.refresh(change)
    return detected_changes