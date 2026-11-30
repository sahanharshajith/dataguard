"""Dataset management, monitoring config, and observability history endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.db.session import get_db
from app.models.dataset import Dataset, DatasetMonitoringConfig
from app.models.observability import FreshnessCheck, VolumeCheck
from app.models.schema_tracking import DatasetColumn, DatasetSchema, SchemaChange
from app.schemas.datasets import (
    DatasetCreate,
    DatasetOut,
    DatasetUpdate,
    MonitoringConfigOut,
    MonitoringConfigUpdate,
)
from app.schemas.observability import (
    DatasetCheckSummaryOut,
    DatasetColumnOut,
    DatasetSchemaOut,
    FreshnessCheckOut,
    SchemaChangeOut,
    VolumeCheckOut,
)
from app.services.monitoring_service import run_dataset_checks

router = APIRouter(prefix="/api/datasets", tags=["datasets"])


def _get_dataset_or_404(db: Session, dataset_id: int) -> Dataset:
    dataset = db.scalar(
        select(Dataset).options(joinedload(Dataset.config)).where(Dataset.id == dataset_id)
    )
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"Dataset {dataset_id} not found")
    return dataset


@router.get("", response_model=list[DatasetOut])
def list_datasets(
    layer: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> list[Dataset]:
    stmt = select(Dataset).options(joinedload(Dataset.config)).order_by(Dataset.id)
    if layer is not None:
        stmt = stmt.where(Dataset.layer == layer)
    return list(db.scalars(stmt).unique())


@router.post("", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
def create_dataset(payload: DatasetCreate, db: Session = Depends(get_db)) -> Dataset:
    dataset = Dataset(
        name=payload.name,
        layer=payload.layer.value,
        description=payload.description,
        source_type=payload.source_type.value,
        source_name=payload.source_name,
        owner_name=payload.owner_name,
        owner_email=payload.owner_email,
        location=payload.location,
        monitoring_enabled=payload.monitoring_enabled,
        config=DatasetMonitoringConfig(),
    )
    db.add(dataset)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Dataset {payload.layer.value}.{payload.name} already exists",
        ) from exc
    db.refresh(dataset)
    return dataset


@router.get("/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: int, db: Session = Depends(get_db)) -> Dataset:
    return _get_dataset_or_404(db, dataset_id)


@router.patch("/{dataset_id}", response_model=DatasetOut)
def update_dataset(
    dataset_id: int,
    payload: DatasetUpdate,
    db: Session = Depends(get_db),
) -> Dataset:
    dataset = _get_dataset_or_404(db, dataset_id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(dataset, field, value)
    db.commit()
    db.refresh(dataset)
    return dataset


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)) -> None:
    dataset = _get_dataset_or_404(db, dataset_id)
    db.delete(dataset)
    db.commit()


@router.get("/{dataset_id}/config", response_model=MonitoringConfigOut)
def get_monitoring_config(dataset_id: int, db: Session = Depends(get_db)) -> DatasetMonitoringConfig:
    dataset = _get_dataset_or_404(db, dataset_id)
    if dataset.config is None:
        dataset.config = DatasetMonitoringConfig(dataset_id=dataset.id)
        db.commit()
        db.refresh(dataset.config)
    return dataset.config


@router.put("/{dataset_id}/config", response_model=MonitoringConfigOut)
def update_monitoring_config(
    dataset_id: int,
    payload: MonitoringConfigUpdate,
    db: Session = Depends(get_db),
) -> DatasetMonitoringConfig:
    dataset = _get_dataset_or_404(db, dataset_id)
    cfg = dataset.config or DatasetMonitoringConfig(dataset_id=dataset.id)
    if dataset.config is None:
        db.add(cfg)

    updates = payload.model_dump(exclude_unset=True)
    new_expected = updates.get("expected_refresh_minutes", cfg.expected_refresh_minutes)
    new_threshold = updates.get("freshness_threshold_minutes", cfg.freshness_threshold_minutes)
    if new_threshold is not None and new_expected is not None and new_threshold < new_expected:
        raise HTTPException(
            status_code=422,
            detail="freshness_threshold_minutes must be >= expected_refresh_minutes",
        )

    for field, value in updates.items():
        setattr(cfg, field, value)

    db.commit()
    db.refresh(cfg)
    return cfg


@router.post("/{dataset_id}/check", response_model=DatasetCheckSummaryOut)
def trigger_dataset_checks(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> DatasetCheckSummaryOut:
    dataset = _get_dataset_or_404(db, dataset_id)
    summary = run_dataset_checks(db, dataset)
    return DatasetCheckSummaryOut(**summary)


@router.get("/{dataset_id}/freshness", response_model=list[FreshnessCheckOut])
def list_freshness_checks(
    dataset_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[FreshnessCheck]:
    _get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(FreshnessCheck)
            .where(FreshnessCheck.dataset_id == dataset_id)
            .order_by(FreshnessCheck.checked_at.desc(), FreshnessCheck.id.desc())
            .limit(limit)
        )
    )


@router.get("/{dataset_id}/volume", response_model=list[VolumeCheckOut])
def list_volume_checks(
    dataset_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[VolumeCheck]:
    _get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(VolumeCheck)
            .where(VolumeCheck.dataset_id == dataset_id)
            .order_by(VolumeCheck.checked_at.desc(), VolumeCheck.id.desc())
            .limit(limit)
        )
    )


@router.get("/{dataset_id}/schema", response_model=DatasetSchemaOut | None)
def get_latest_schema(
    dataset_id: int,
    db: Session = Depends(get_db),
) -> DatasetSchemaOut | None:
    _get_dataset_or_404(db, dataset_id)
    snapshot = db.scalar(
        select(DatasetSchema)
        .where(DatasetSchema.dataset_id == dataset_id)
        .order_by(DatasetSchema.version.desc())
        .limit(1)
    )
    if snapshot is None:
        return None
    columns = list(
        db.scalars(
            select(DatasetColumn)
            .where(DatasetColumn.schema_id == snapshot.id)
            .order_by(DatasetColumn.position)
        )
    )
    return DatasetSchemaOut(
        id=snapshot.id,
        dataset_id=snapshot.dataset_id,
        version=snapshot.version,
        schema_hash=snapshot.schema_hash,
        captured_at=snapshot.captured_at,
        columns=[DatasetColumnOut.model_validate(c) for c in columns],
    )


@router.get("/{dataset_id}/schema/changes", response_model=list[SchemaChangeOut])
def list_schema_changes(
    dataset_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[SchemaChange]:
    _get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(SchemaChange)
            .where(SchemaChange.dataset_id == dataset_id)
            .order_by(SchemaChange.detected_at.desc(), SchemaChange.id.desc())
            .limit(limit)
        )
    )
