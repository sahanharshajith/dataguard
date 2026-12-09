"""Alert management endpoints: list, inspect timeline, acknowledge, resolve."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.alert import Alert, AlertEvent
from app.models.enums import AlertCategory, AlertStatus, Severity
from app.schemas.alerts import (
    AlertAcknowledgeRequest,
    AlertDetailOut,
    AlertEventOut,
    AlertOut,
    AlertResolveRequest,
)
from app.services.alert_service import acknowledge_alert, resolve_alert

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


def _get_alert_or_404(db: Session, alert_id: int) -> Alert:
    alert = db.get(Alert, alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found")
    return alert


@router.get("", response_model=list[AlertOut])
def list_alerts(
    status: AlertStatus | None = Query(default=None),
    severity: Severity | None = Query(default=None),
    category: AlertCategory | None = Query(default=None),
    dataset_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[Alert]:
    stmt = select(Alert).order_by(Alert.last_detected_at.desc(), Alert.id.desc())
    if status is not None:
        stmt = stmt.where(Alert.status == status.value)
    if severity is not None:
        stmt = stmt.where(Alert.severity == severity.value)
    if category is not None:
        stmt = stmt.where(Alert.category == category.value)
    if dataset_id is not None:
        stmt = stmt.where(Alert.dataset_id == dataset_id)
    return list(db.scalars(stmt.limit(limit)))


@router.get("/{alert_id}", response_model=AlertDetailOut)
def get_alert(alert_id: int, db: Session = Depends(get_db)) -> AlertDetailOut:
    alert = _get_alert_or_404(db, alert_id)
    events = list(
        db.scalars(
            select(AlertEvent)
            .where(AlertEvent.alert_id == alert.id)
            .order_by(AlertEvent.created_at.asc(), AlertEvent.id.asc())
        )
    )
    base = AlertOut.model_validate(alert)
    return AlertDetailOut(
        **base.model_dump(),
        events=[AlertEventOut.model_validate(e) for e in events],
    )


@router.post("/{alert_id}/acknowledge", response_model=AlertOut)
def acknowledge(
    alert_id: int,
    payload: AlertAcknowledgeRequest,
    db: Session = Depends(get_db),
) -> Alert:
    alert = _get_alert_or_404(db, alert_id)
    try:
        acknowledge_alert(db, alert, actor=payload.actor, message=payload.message)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    db.commit()
    db.refresh(alert)
    return alert


@router.post("/{alert_id}/resolve", response_model=AlertOut)
def resolve(
    alert_id: int,
    payload: AlertResolveRequest | None = None,
    db: Session = Depends(get_db),
) -> Alert:
    alert = _get_alert_or_404(db, alert_id)
    req = payload or AlertResolveRequest()
    resolve_alert(db, alert, actor=req.actor, message=req.message)
    db.commit()
    db.refresh(alert)
    return alert
