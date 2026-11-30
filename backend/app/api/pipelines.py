"""Airflow pipeline observability and sync endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.integrations.airflow_client import AirflowUnavailableError
from app.models.pipeline import Pipeline, PipelineRun, PipelineTask
from app.schemas.observability import (
    AirflowSyncOut,
    PipelineOut,
    PipelineRunOut,
    PipelineTaskOut,
)
from app.services.monitoring_service import sync_and_alert_pipelines

router = APIRouter(prefix="/api/pipelines", tags=["pipelines"])


@router.post("/sync", response_model=AirflowSyncOut)
def sync_pipelines(db: Session = Depends(get_db)) -> AirflowSyncOut:
    try:
        counts = sync_and_alert_pipelines(db)
    except AirflowUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return AirflowSyncOut(**counts)


@router.get("", response_model=list[PipelineOut])
def list_pipelines(db: Session = Depends(get_db)) -> list[Pipeline]:
    return list(db.scalars(select(Pipeline).order_by(Pipeline.dag_id)))


@router.get("/{pipeline_id}/runs", response_model=list[PipelineRunOut])
def list_pipeline_runs(
    pipeline_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[PipelineRunOut]:
    pipeline = db.get(Pipeline, pipeline_id)
    if pipeline is None:
        raise HTTPException(status_code=404, detail=f"Pipeline {pipeline_id} not found")

    runs = list(
        db.scalars(
            select(PipelineRun)
            .where(PipelineRun.pipeline_id == pipeline_id)
            .order_by(PipelineRun.started_at.desc().nullslast(), PipelineRun.id.desc())
            .limit(limit)
        )
    )

    out: list[PipelineRunOut] = []
    for run in runs:
        tasks = list(
            db.scalars(
                select(PipelineTask)
                .where(PipelineTask.pipeline_run_id == run.id)
                .order_by(PipelineTask.id)
            )
        )
        out.append(
            PipelineRunOut(
                id=run.id,
                pipeline_id=run.pipeline_id,
                airflow_run_id=run.airflow_run_id,
                status=run.status,
                logical_date=run.logical_date,
                started_at=run.started_at,
                ended_at=run.ended_at,
                duration_seconds=run.duration_seconds,
                tasks=[PipelineTaskOut.model_validate(t) for t in tasks],
            )
        )
    return out
