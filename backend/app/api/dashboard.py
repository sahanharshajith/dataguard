"""Dashboard overview aggregation endpoint."""

from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.alert import Alert
from app.models.dataset import Dataset
from app.models.enums import (
    AlertStatus,
    FreshnessStatus,
    PipelineRunStatus,
    Severity,
    VolumeStatus,
)
from app.models.observability import FreshnessCheck, VolumeCheck
from app.models.pipeline import Pipeline, PipelineRun
from app.models.quality import QualityValidationRun
from app.schemas.dashboard import OverviewResponse

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=OverviewResponse)
def get_overview(db: Session = Depends(get_db)) -> OverviewResponse:
    total_datasets = db.scalar(select(func.count(Dataset.id))) or 0
    monitored_datasets = (
        db.scalar(select(func.count(Dataset.id)).where(Dataset.monitoring_enabled.is_(True)))
        or 0
    )

    # Latest quality score per dataset
    latest_scores: list[Decimal] = []
    stale_count = 0
    volume_anomaly_count = 0

    for ds_id in db.scalars(select(Dataset.id)):
        score = db.scalar(
            select(QualityValidationRun.quality_score)
            .where(
                QualityValidationRun.dataset_id == ds_id,
                QualityValidationRun.quality_score.is_not(None),
            )
            .order_by(QualityValidationRun.started_at.desc(), QualityValidationRun.id.desc())
            .limit(1)
        )
        if score is not None:
            latest_scores.append(score)

        freshness_status = db.scalar(
            select(FreshnessCheck.status)
            .where(FreshnessCheck.dataset_id == ds_id)
            .order_by(FreshnessCheck.checked_at.desc(), FreshnessCheck.id.desc())
            .limit(1)
        )
        if freshness_status == FreshnessStatus.STALE.value:
            stale_count += 1

        volume_status = db.scalar(
            select(VolumeCheck.status)
            .where(VolumeCheck.dataset_id == ds_id)
            .order_by(VolumeCheck.checked_at.desc(), VolumeCheck.id.desc())
            .limit(1)
        )
        if volume_status in (
            VolumeStatus.EMPTY.value,
            VolumeStatus.DROP.value,
            VolumeStatus.SPIKE.value,
        ):
            volume_anomaly_count += 1

    avg_score = (
        (sum(latest_scores) / Decimal(len(latest_scores))).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if latest_scores
        else None
    )

    unresolved = list(
        db.scalars(select(Alert).where(Alert.status != AlertStatus.RESOLVED.value))
    )
    open_critical = sum(1 for a in unresolved if a.severity == Severity.CRITICAL.value)
    open_high = sum(1 for a in unresolved if a.severity == Severity.HIGH.value)

    failed_pipelines = 0
    for pipeline_id in db.scalars(select(Pipeline.id)):
        latest_run_status = db.scalar(
            select(PipelineRun.status)
            .where(PipelineRun.pipeline_id == pipeline_id)
            .order_by(PipelineRun.started_at.desc().nullslast(), PipelineRun.id.desc())
            .limit(1)
        )
        if latest_run_status == PipelineRunStatus.FAILED.value:
            failed_pipelines += 1

    return OverviewResponse(
        total_datasets=int(total_datasets),
        monitored_datasets=int(monitored_datasets),
        average_quality_score=avg_score,
        open_alerts_total=len(unresolved),
        open_alerts_critical=open_critical,
        open_alerts_high=open_high,
        stale_datasets=stale_count,
        volume_anomalies=volume_anomaly_count,
        failed_pipeline_runs=failed_pipelines,
    )
