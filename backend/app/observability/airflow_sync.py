"""Sync Airflow DAGs, runs, and task instances into PostgreSQL."""

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.airflow_client import AirflowClient
from app.models.enums import PipelineRunStatus, TaskStatus
from app.models.pipeline import Pipeline, PipelineRun, PipelineTask

_RUN_STATUS_MAP: dict[str | None, PipelineRunStatus] = {
    "queued": PipelineRunStatus.QUEUED,
    "running": PipelineRunStatus.RUNNING,
    "success": PipelineRunStatus.SUCCESS,
    "failed": PipelineRunStatus.FAILED,
}

_TASK_STATUS_MAP: dict[str | None, TaskStatus] = {
    None: TaskStatus.QUEUED,
    "none": TaskStatus.QUEUED,
    "scheduled": TaskStatus.QUEUED,
    "queued": TaskStatus.QUEUED,
    "running": TaskStatus.RUNNING,
    "deferred": TaskStatus.RUNNING,
    "restarting": TaskStatus.RUNNING,
    "success": TaskStatus.SUCCESS,
    "failed": TaskStatus.FAILED,
    "skipped": TaskStatus.SKIPPED,
    "upstream_failed": TaskStatus.UPSTREAM_FAILED,
    "up_for_retry": TaskStatus.UP_FOR_RETRY,
    "up_for_reschedule": TaskStatus.UP_FOR_RETRY,
}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _compute_duration(
    started_at: datetime | None,
    ended_at: datetime | None,
    raw_duration: float | int | None = None,
) -> int | None:
    if raw_duration is not None:
        return max(0, int(round(raw_duration)))
    if started_at is not None and ended_at is not None and ended_at >= started_at:
        return max(0, int((ended_at - started_at).total_seconds()))
    return None


def _upsert_pipeline(db: Session, dag: dict[str, Any]) -> Pipeline:
    dag_id = dag["dag_id"]
    pipeline = db.scalar(select(Pipeline).where(Pipeline.dag_id == dag_id))
    is_active = not bool(dag.get("is_paused", False))
    description = dag.get("description")

    if pipeline is None:
        pipeline = Pipeline(
            dag_id=dag_id,
            description=description,
            is_active=is_active,
        )
        db.add(pipeline)
        db.flush()
    else:
        pipeline.description = description
        pipeline.is_active = is_active
    return pipeline


def _upsert_run(db: Session, pipeline_id: int, raw_run: dict[str, Any]) -> PipelineRun:
    airflow_run_id = raw_run["dag_run_id"]
    run = db.scalar(
        select(PipelineRun).where(
            PipelineRun.pipeline_id == pipeline_id,
            PipelineRun.airflow_run_id == airflow_run_id,
        )
    )
    status = _RUN_STATUS_MAP.get(raw_run.get("state"), PipelineRunStatus.QUEUED).value
    logical_date = _parse_dt(raw_run.get("logical_date"))
    started_at = _parse_dt(raw_run.get("start_date"))
    ended_at = _parse_dt(raw_run.get("end_date"))
    if started_at and ended_at and ended_at < started_at:
        ended_at = started_at
    duration = _compute_duration(started_at, ended_at)

    if run is None:
        run = PipelineRun(
            pipeline_id=pipeline_id,
            airflow_run_id=airflow_run_id,
            status=status,
            logical_date=logical_date,
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=duration,
        )
        db.add(run)
        db.flush()
    else:
        run.status = status
        run.logical_date = logical_date
        run.started_at = started_at
        run.ended_at = ended_at
        run.duration_seconds = duration
    return run


def _upsert_task(db: Session, pipeline_run_id: int, raw_task: dict[str, Any]) -> PipelineTask:
    task_id = raw_task["task_id"]
    task = db.scalar(
        select(PipelineTask).where(
            PipelineTask.pipeline_run_id == pipeline_run_id,
            PipelineTask.task_id == task_id,
        )
    )
    status = _TASK_STATUS_MAP.get(raw_task.get("state"), TaskStatus.QUEUED).value
    try_number = max(1, int(raw_task.get("try_number") or 1))
    max_tries = raw_task.get("max_tries")
    started_at = _parse_dt(raw_task.get("start_date"))
    ended_at = _parse_dt(raw_task.get("end_date"))
    if started_at and ended_at and ended_at < started_at:
        ended_at = started_at
    duration = _compute_duration(started_at, ended_at, raw_task.get("duration"))

    if task is None:
        task = PipelineTask(
            pipeline_run_id=pipeline_run_id,
            task_id=task_id,
            status=status,
            try_number=try_number,
            max_tries=int(max_tries) if max_tries is not None else None,
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=duration,
        )
        db.add(task)
    else:
        task.status = status
        task.try_number = try_number
        task.max_tries = int(max_tries) if max_tries is not None else None
        task.started_at = started_at
        task.ended_at = ended_at
        task.duration_seconds = duration
    return task


def sync_airflow_pipelines(
    db: Session,
    *,
    client: AirflowClient | None = None,
    runs_per_dag: int = 25,
) -> dict[str, int]:
    """Pull DAGs, recent runs, and task instances from Airflow into PostgreSQL."""
    counts = {"dags": 0, "runs": 0, "tasks": 0}
    own_client = client is None
    active_client = client or AirflowClient()

    try:
        for dag in active_client.list_dags():
            pipeline = _upsert_pipeline(db, dag)
            counts["dags"] += 1

            for raw_run in active_client.list_dag_runs(pipeline.dag_id, limit=runs_per_dag):
                run = _upsert_run(db, pipeline.id, raw_run)
                counts["runs"] += 1

                for raw_task in active_client.list_task_instances(
                    pipeline.dag_id, run.airflow_run_id
                ):
                    _upsert_task(db, run.id, raw_task)
                    counts["tasks"] += 1

        db.commit()
    finally:
        if own_client:
            active_client.close()

    return counts