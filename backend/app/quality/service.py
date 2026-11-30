"""Orchestrate dataset quality validation runs and persist results to PostgreSQL."""

from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.integrations.duckdb_client import (
    WarehouseUnavailableError,
    open_warehouse,
    read_table_df,
)
from app.models.dataset import Dataset
from app.models.enums import (
    RuleResultStatus,
    ValidationRunStatus,
    ValidationTrigger,
)
from app.models.quality import QualityRule, QualityRuleResult, QualityValidationRun
from app.quality.runner import execute_rules
from app.quality.scoring import compute_scores


def _resolve_target(dataset: Dataset) -> tuple[str, str]:
    """Extract (schema, table) from dataset.location, falling back to (layer, name)."""
    if dataset.location and "." in dataset.location:
        schema, table = dataset.location.split(".", 1)
        return schema.strip(), table.strip()
    return dataset.layer, dataset.name


def run_dataset_validation(
    db: Session,
    dataset: Dataset,
    *,
    trigger_type: ValidationTrigger = ValidationTrigger.MANUAL,
    weights: dict[str, float] | None = None,
    warehouse_path: str | Path | None = None,
) -> QualityValidationRun:
    """Run all enabled quality rules for one dataset and persist the run + results."""
    rules = list(
        db.scalars(
            select(QualityRule)
            .where(QualityRule.dataset_id == dataset.id, QualityRule.is_enabled.is_(True))
            .order_by(QualityRule.id)
        )
    )

    run = QualityValidationRun(
        dataset_id=dataset.id,
        trigger_type=trigger_type.value,
        status=ValidationRunStatus.RUNNING.value,
        rules_total=len(rules),
    )
    db.add(run)
    db.flush()  # Populate run.id before inserting child QualityRuleResult rows.

    schema, table = _resolve_target(dataset)

    try:
        if rules:
            with open_warehouse(warehouse_path) as con:
                df = read_table_df(con, schema, table)
                results = execute_rules(
                    rules,
                    con=con,
                    df=df,
                    schema=schema,
                    table=table,
                )
        else:
            results = []

        for res in results:
            db.add(
                QualityRuleResult(
                    run_id=run.id,
                    rule_id=res.rule_id,
                    status=res.status.value,
                    checked_rows=res.checked_rows,
                    failed_rows=res.failed_rows,
                    failed_percent=res.failed_percent,
                    details=res.details,
                )
            )

        passed = sum(1 for r in results if r.status == RuleResultStatus.PASSED)
        failed = sum(
            1
            for r in results
            if r.status in (RuleResultStatus.FAILED, RuleResultStatus.ERROR)
        )
        scores = compute_scores(rules, results, weights=weights)

        run.rules_passed = passed
        run.rules_failed = failed
        run.quality_score = scores.quality_score
        run.completeness_score = scores.completeness_score
        run.uniqueness_score = scores.uniqueness_score
        run.validity_score = scores.validity_score
        run.consistency_score = scores.consistency_score
        run.scoring_weights = scores.scoring_weights
        run.status = ValidationRunStatus.SUCCEEDED.value
        run.finished_at = datetime.now(timezone.utc)

    except (WarehouseUnavailableError, Exception) as exc:
        run.status = ValidationRunStatus.FAILED.value
        run.error_message = str(exc)
        run.finished_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(run)
    return run