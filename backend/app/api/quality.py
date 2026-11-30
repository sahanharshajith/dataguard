"""Quality rules and validation run endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.dataset import Dataset
from app.models.quality import QualityRule, QualityRuleResult, QualityValidationRun
from app.quality.service import run_dataset_validation
from app.schemas.quality import (
    QualityRuleCreate,
    QualityRuleOut,
    QualityRuleResultOut,
    QualityRuleUpdate,
    QualityValidationRunDetailOut,
    QualityValidationRunOut,
    ValidationTriggerRequest,
)

router = APIRouter(prefix="/api/quality", tags=["quality"])


def _get_dataset_or_404(db: Session, dataset_id: int) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail=f"Dataset {dataset_id} not found")
    return dataset


@router.get("/datasets/{dataset_id}/rules", response_model=list[QualityRuleOut])
def list_rules(dataset_id: int, db: Session = Depends(get_db)) -> list[QualityRule]:
    _get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(QualityRule)
            .where(QualityRule.dataset_id == dataset_id)
            .order_by(QualityRule.id)
        )
    )


@router.post(
    "/datasets/{dataset_id}/rules",
    response_model=QualityRuleOut,
    status_code=status.HTTP_201_CREATED,
)
def create_rule(
    dataset_id: int,
    payload: QualityRuleCreate,
    db: Session = Depends(get_db),
) -> QualityRule:
    _get_dataset_or_404(db, dataset_id)
    rule = QualityRule(
        dataset_id=dataset_id,
        name=payload.name,
        rule_type=payload.rule_type.value,
        column_name=payload.column_name,
        params=payload.params,
        dimension=payload.dimension.value,
        severity=payload.severity.value,
        is_enabled=payload.is_enabled,
    )
    db.add(rule)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Rule {payload.name!r} already exists for dataset {dataset_id}",
        ) from exc
    db.refresh(rule)
    return rule


@router.patch("/rules/{rule_id}", response_model=QualityRuleOut)
def update_rule(
    rule_id: int,
    payload: QualityRuleUpdate,
    db: Session = Depends(get_db),
) -> QualityRule:
    rule = db.get(QualityRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")

    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if hasattr(value, "value"):
            value = value.value
        setattr(rule, field, value)

    db.commit()
    db.refresh(rule)
    return rule


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, db: Session = Depends(get_db)) -> None:
    rule = db.get(QualityRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule {rule_id} not found")
    db.delete(rule)
    db.commit()


@router.post("/datasets/{dataset_id}/validate", response_model=QualityValidationRunOut)
def trigger_validation(
    dataset_id: int,
    payload: ValidationTriggerRequest | None = None,
    db: Session = Depends(get_db),
) -> QualityValidationRun:
    dataset = _get_dataset_or_404(db, dataset_id)
    req = payload or ValidationTriggerRequest()
    return run_dataset_validation(
        db,
        dataset,
        trigger_type=req.trigger_type,
        weights=req.weights,
    )


@router.get("/datasets/{dataset_id}/runs", response_model=list[QualityValidationRunOut])
def list_validation_runs(
    dataset_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[QualityValidationRun]:
    _get_dataset_or_404(db, dataset_id)
    return list(
        db.scalars(
            select(QualityValidationRun)
            .where(QualityValidationRun.dataset_id == dataset_id)
            .order_by(QualityValidationRun.started_at.desc(), QualityValidationRun.id.desc())
            .limit(limit)
        )
    )


@router.get("/runs/{run_id}", response_model=QualityValidationRunDetailOut)
def get_validation_run(
    run_id: int,
    db: Session = Depends(get_db),
) -> QualityValidationRunDetailOut:
    run = db.get(QualityValidationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Validation run {run_id} not found")

    results = list(
        db.scalars(
            select(QualityRuleResult)
            .where(QualityRuleResult.run_id == run.id)
            .order_by(QualityRuleResult.id)
        )
    )
    base = QualityValidationRunOut.model_validate(run)
    return QualityValidationRunDetailOut(
        **base.model_dump(),
        results=[QualityRuleResultOut.model_validate(r) for r in results],
    )
