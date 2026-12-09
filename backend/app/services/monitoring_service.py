"""Orchestrate quality + observability checks and emit deduplicated alerts."""

from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.airflow_client import AirflowClient
from app.models.dataset import Dataset
from app.models.enums import (
    AlertCategory,
    FreshnessStatus,
    PipelineRunStatus,
    RuleResultStatus,
    Severity,
    ValidationTrigger,
    VolumeStatus,
)
from app.models.pipeline import Pipeline, PipelineRun
from app.models.quality import QualityRule, QualityRuleResult
from app.observability.airflow_sync import sync_airflow_pipelines
from app.observability.freshness import check_dataset_freshness
from app.observability.schema_tracker import check_dataset_schema
from app.observability.volume import check_dataset_volume
from app.quality.service import run_dataset_validation
from app.services.alert_service import raise_or_update_alert, resolve_by_dedup_key


def run_dataset_checks(
    db: Session,
    dataset: Dataset,
    *,
    trigger_type: ValidationTrigger = ValidationTrigger.MANUAL,
    weights: dict[str, float] | None = None,
    warehouse_path: str | Path | None = None,
) -> dict[str, object]:
    """Run quality validation, freshness, volume, and schema checks for one dataset."""
    run = run_dataset_validation(
        db,
        dataset,
        trigger_type=trigger_type,
        weights=weights,
        warehouse_path=warehouse_path,
    )
    freshness = check_dataset_freshness(db, dataset, warehouse_path=warehouse_path)
    volume = check_dataset_volume(db, dataset, warehouse_path=warehouse_path)
    schema_changes = check_dataset_schema(db, dataset, warehouse_path=warehouse_path)

    # 1. Quality rule alerts
    rule_results = list(
        db.scalars(select(QualityRuleResult).where(QualityRuleResult.run_id == run.id))
    )
    rules_by_id = {
        r.id: r
        for r in db.scalars(select(QualityRule).where(QualityRule.dataset_id == dataset.id))
    }
    for res in rule_results:
        rule = rules_by_id.get(res.rule_id)
        if rule is None:
            continue
        dedup_key = f"quality:{dataset.id}:{rule.id}"
        if res.status in (RuleResultStatus.FAILED.value, RuleResultStatus.ERROR.value):
            raise_or_update_alert(
                db,
                category=AlertCategory.QUALITY,
                severity=Severity(rule.severity),
                title=f"Rule '{rule.name}' {res.status} on {dataset.layer}.{dataset.name}",
                description=(
                    f"{res.failed_rows}/{res.checked_rows} rows failed "
                    f"({res.failed_percent}%)."
                    if res.checked_rows is not None
                    else str(res.details.get("error", "Rule execution error"))
                ),
                dedup_key=dedup_key,
                dataset_id=dataset.id,
                rule_id=rule.id,
            )
        else:
            resolve_by_dedup_key(
                db,
                dedup_key,
                message=f"Rule '{rule.name}' passed on {dataset.layer}.{dataset.name}.",
            )

    # 2. Freshness alerts
    freshness_key = f"freshness:{dataset.id}"
    if freshness.status == FreshnessStatus.STALE.value:
        raise_or_update_alert(
            db,
            category=AlertCategory.FRESHNESS,
            severity=Severity.HIGH,
            title=f"{dataset.layer}.{dataset.name} is stale",
            description=(
                f"Data age is {freshness.age_minutes} min "
                f"(threshold: {freshness.threshold_minutes} min)."
            ),
            dedup_key=freshness_key,
            dataset_id=dataset.id,
        )
    elif freshness.status == FreshnessStatus.WARNING.value:
        raise_or_update_alert(
            db,
            category=AlertCategory.FRESHNESS,
            severity=Severity.MEDIUM,
            title=f"{dataset.layer}.{dataset.name} refresh delayed",
            description=(
                f"Data age is {freshness.age_minutes} min "
                f"(expected: {freshness.expected_refresh_minutes} min)."
            ),
            dedup_key=freshness_key,
            dataset_id=dataset.id,
        )
    elif freshness.status == FreshnessStatus.FRESH.value:
        resolve_by_dedup_key(
            db,
            freshness_key,
            message=f"{dataset.layer}.{dataset.name} is fresh again.",
        )

    # 3. Volume alerts
    volume_key = f"volume:{dataset.id}"
    if volume.status == VolumeStatus.EMPTY.value:
        raise_or_update_alert(
            db,
            category=AlertCategory.VOLUME,
            severity=Severity.CRITICAL,
            title=f"{dataset.layer}.{dataset.name} is empty",
            description="Row count is 0.",
            dedup_key=volume_key,
            dataset_id=dataset.id,
        )
    elif volume.status in (VolumeStatus.DROP.value, VolumeStatus.SPIKE.value):
        raise_or_update_alert(
            db,
            category=AlertCategory.VOLUME,
            severity=Severity.HIGH,
            title=f"Volume {volume.status} on {dataset.layer}.{dataset.name}",
            description=(
                f"Row count {volume.row_count} vs baseline {volume.baseline_row_count} "
                f"({volume.change_pct}%)."
            ),
            dedup_key=volume_key,
            dataset_id=dataset.id,
        )
    elif volume.status == VolumeStatus.NORMAL.value:
        resolve_by_dedup_key(
            db,
            volume_key,
            message=f"Volume returned to normal ({volume.row_count} rows).",
        )

    # 4. Schema change alerts
    for change in schema_changes:
        raise_or_update_alert(
            db,
            category=AlertCategory.SCHEMA,
            severity=Severity.MEDIUM,
            title=f"Schema change ({change.change_type}) on {dataset.layer}.{dataset.name}",
            description=(
                f"Column '{change.column_name}': "
                f"old={change.old_value!r}, new={change.new_value!r}."
            ),
            dedup_key=f"schema:{dataset.id}:{change.change_type}:{change.column_name}",
            dataset_id=dataset.id,
        )

    db.commit()
    return {
        "dataset_id": dataset.id,
        "validation_run_id": run.id,
        "validation_status": run.status,
        "quality_score": run.quality_score,
        "freshness_status": freshness.status,
        "volume_status": volume.status,
        "schema_changes_detected": len(schema_changes),
    }


def sync_and_alert_pipelines(
    db: Session,
    *,
    client: AirflowClient | None = None,
) -> dict[str, int]:
    """Sync Airflow pipelines and raise/resolve alerts based on latest run status."""
    counts = sync_airflow_pipelines(db, client=client)

    for pipeline in db.scalars(select(Pipeline)):
        latest_run = db.scalar(
            select(PipelineRun)
            .where(PipelineRun.pipeline_id == pipeline.id)
            .order_by(PipelineRun.started_at.desc().nullslast(), PipelineRun.id.desc())
            .limit(1)
        )
        if latest_run is None:
            continue

        dedup_key = f"pipeline:{pipeline.id}"
        if latest_run.status == PipelineRunStatus.FAILED.value:
            raise_or_update_alert(
                db,
                category=AlertCategory.PIPELINE,
                severity=Severity.HIGH,
                title=f"Pipeline '{pipeline.dag_id}' failed",
                description=f"Run {latest_run.airflow_run_id} ended in failed state.",
                dedup_key=dedup_key,
                pipeline_id=pipeline.id,
            )
        elif latest_run.status == PipelineRunStatus.SUCCESS.value:
            resolve_by_dedup_key(
                db,
                dedup_key,
                message=f"Pipeline '{pipeline.dag_id}' succeeded ({latest_run.airflow_run_id}).",
            )

    db.commit()
    return counts
