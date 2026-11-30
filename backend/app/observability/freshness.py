"""Freshness detector: measures data age against dataset monitoring thresholds."""

from datetime import date, datetime, time, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.integrations.duckdb_client import (
    WarehouseUnavailableError,
    open_warehouse,
    validate_identifier,
)
from app.models.dataset import Dataset
from app.models.enums import FreshnessStatus
from app.models.observability import FreshnessCheck

DEFAULT_EXPECTED_REFRESH_MINUTES = 1440
DEFAULT_FRESHNESS_THRESHOLD_MINUTES = 2880
DEFAULT_TIMESTAMP_COLUMN = "_loaded_at"


def _resolve_target(dataset: Dataset) -> tuple[str, str]:
    if dataset.location and "." in dataset.location:
        schema, table = dataset.location.split(".", 1)
        return schema.strip(), table.strip()
    return dataset.layer, dataset.name


def _to_utc_datetime(value: datetime | date | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return None


def classify_freshness(
    age_minutes: int | None,
    expected_refresh_minutes: int,
    threshold_minutes: int,
) -> FreshnessStatus:
    """Classify freshness status from data age in minutes."""
    if age_minutes is None:
        return FreshnessStatus.UNKNOWN
    if age_minutes <= expected_refresh_minutes:
        return FreshnessStatus.FRESH
    if age_minutes <= threshold_minutes:
        return FreshnessStatus.WARNING
    return FreshnessStatus.STALE


def check_dataset_freshness(
    db: Session,
    dataset: Dataset,
    *,
    now: datetime | None = None,
    warehouse_path: str | Path | None = None,
) -> FreshnessCheck:
    """Measure MAX(timestamp_column) in DuckDB and persist a FreshnessCheck row."""
    cfg = dataset.config
    expected_minutes = cfg.expected_refresh_minutes if cfg else DEFAULT_EXPECTED_REFRESH_MINUTES
    threshold_minutes = cfg.freshness_threshold_minutes if cfg else DEFAULT_FRESHNESS_THRESHOLD_MINUTES
    ts_col = (cfg.timestamp_column if cfg and cfg.timestamp_column else DEFAULT_TIMESTAMP_COLUMN)

    checked_at = now or datetime.now(timezone.utc)
    schema, table = _resolve_target(dataset)

    last_data_at: datetime | None = None
    age_minutes: int | None = None

    try:
        safe_schema = validate_identifier(schema)
        safe_table = validate_identifier(table)
        safe_col = validate_identifier(ts_col)

        with open_warehouse(warehouse_path) as con:
            raw_val = con.execute(
                f'SELECT MAX("{safe_col}") FROM "{safe_schema}"."{safe_table}"'
            ).fetchone()[0]

        last_data_at = _to_utc_datetime(raw_val)
        if last_data_at is not None:
            age_minutes = max(0, int((checked_at - last_data_at).total_seconds() // 60))
    except (WarehouseUnavailableError, Exception):
        # Never crash monitoring if DuckDB is locked, missing, or table isn't loaded yet.
        last_data_at = None
        age_minutes = None

    status = classify_freshness(age_minutes, expected_minutes, threshold_minutes)

    record = FreshnessCheck(
        dataset_id=dataset.id,
        checked_at=checked_at,
        last_data_at=last_data_at,
        age_minutes=age_minutes,
        status=status.value,
        expected_refresh_minutes=expected_minutes,
        threshold_minutes=threshold_minutes,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record