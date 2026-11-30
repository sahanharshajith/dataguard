"""Volume anomaly detector: tracks row counts against rolling history and thresholds."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.duckdb_client import (
    WarehouseUnavailableError,
    open_warehouse,
    validate_identifier,
)
from app.models.dataset import Dataset
from app.models.enums import VolumeStatus
from app.models.observability import VolumeCheck

DEFAULT_CHANGE_THRESHOLD_PCT = Decimal("50.00")
DEFAULT_HISTORY_WINDOW = 7
DEFAULT_MIN_ROWS = 1

_Q2 = Decimal("0.01")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_Q2, rounding=ROUND_HALF_UP)


def _resolve_target(dataset: Dataset) -> tuple[str, str]:
    if dataset.location and "." in dataset.location:
        schema, table = dataset.location.split(".", 1)
        return schema.strip(), table.strip()
    return dataset.layer, dataset.name


def classify_volume(
    row_count: int,
    change_pct: Decimal | None,
    *,
    min_rows: int,
    threshold_pct: Decimal,
) -> VolumeStatus:
    """Classify volume status from row count and percentage change vs baseline."""
    if row_count == 0:
        return VolumeStatus.EMPTY
    if row_count < min_rows:
        return VolumeStatus.DROP
    if change_pct is not None:
        if change_pct <= -threshold_pct:
            return VolumeStatus.DROP
        if change_pct >= threshold_pct:
            return VolumeStatus.SPIKE
    return VolumeStatus.NORMAL


def check_dataset_volume(
    db: Session,
    dataset: Dataset,
    *,
    now: datetime | None = None,
    warehouse_path: str | Path | None = None,
) -> VolumeCheck:
    """Count rows in DuckDB, compare against rolling baseline, and persist VolumeCheck."""
    cfg = dataset.config
    threshold_pct = (
        cfg.volume_change_threshold_pct if cfg else DEFAULT_CHANGE_THRESHOLD_PCT
    )
    history_window = cfg.volume_history_window if cfg else DEFAULT_HISTORY_WINDOW
    min_rows = cfg.volume_min_rows if cfg else DEFAULT_MIN_ROWS

    checked_at = now or datetime.now(timezone.utc)
    schema, table = _resolve_target(dataset)

    try:
        safe_schema = validate_identifier(schema)
        safe_table = validate_identifier(table)

        with open_warehouse(warehouse_path) as con:
            row_count = int(
                con.execute(
                    f'SELECT COUNT(*) FROM "{safe_schema}"."{safe_table}"'
                ).fetchone()[0]
            )
    except (WarehouseUnavailableError, Exception):
        record = VolumeCheck(
            dataset_id=dataset.id,
            checked_at=checked_at,
            row_count=0,
            baseline_row_count=None,
            change_pct=None,
            status=VolumeStatus.UNKNOWN.value,
            threshold_pct=threshold_pct,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record

    recent_counts = list(
        db.scalars(
            select(VolumeCheck.row_count)
            .where(
                VolumeCheck.dataset_id == dataset.id,
                VolumeCheck.status != VolumeStatus.UNKNOWN.value,
            )
            .order_by(VolumeCheck.checked_at.desc(), VolumeCheck.id.desc())
            .limit(history_window)
        )
    )

    baseline: Decimal | None = None
    change_pct: Decimal | None = None
    if recent_counts:
        baseline = _q2(Decimal(sum(recent_counts)) / Decimal(len(recent_counts)))
        if baseline > 0:
            change_pct = _q2(((Decimal(row_count) - baseline) / baseline) * Decimal("100"))

    status = classify_volume(
        row_count,
        change_pct,
        min_rows=min_rows,
        threshold_pct=threshold_pct,
    )

    record = VolumeCheck(
        dataset_id=dataset.id,
        checked_at=checked_at,
        row_count=row_count,
        baseline_row_count=baseline,
        change_pct=change_pct,
        status=status.value,
        threshold_pct=threshold_pct,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record