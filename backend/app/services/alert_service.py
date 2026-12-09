"""Alert management service with incident deduplication and event history."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.alert import Alert, AlertEvent
from app.models.enums import AlertCategory, AlertEventType, AlertStatus, Severity


def raise_or_update_alert(
    db: Session,
    *,
    category: AlertCategory,
    severity: Severity,
    title: str,
    description: str | None,
    dedup_key: str,
    dataset_id: int | None = None,
    pipeline_id: int | None = None,
    rule_id: int | None = None,
    now: datetime | None = None,
) -> Alert:
    """
    Create a new alert or update the active (non-resolved) alert for `dedup_key`.

    Satisfies O5 ("one alert per ongoing incident") and the partial unique index
    `uq_alerts_active_dedup_key`.
    """
    if dataset_id is None and pipeline_id is None:
        raise ValueError("Alert must reference a dataset_id or pipeline_id")

    ts = now or datetime.now(timezone.utc)
    existing = db.scalar(
        select(Alert).where(
            Alert.dedup_key == dedup_key,
            Alert.status != AlertStatus.RESOLVED.value,
        )
    )

    if existing is None:
        alert = Alert(
            category=category.value,
            severity=severity.value,
            status=AlertStatus.OPEN.value,
            title=title[:255],
            description=description,
            dataset_id=dataset_id,
            pipeline_id=pipeline_id,
            rule_id=rule_id,
            dedup_key=dedup_key[:500],
            first_detected_at=ts,
            last_detected_at=ts,
            occurrence_count=1,
        )
        db.add(alert)
        db.flush()
        db.add(
            AlertEvent(
                alert_id=alert.id,
                event_type=AlertEventType.OPENED.value,
                actor="system",
                message=description,
                created_at=ts,
            )
        )
        return alert

    existing.occurrence_count += 1
    existing.last_detected_at = ts
    existing.severity = severity.value
    existing.title = title[:255]
    existing.description = description
    db.add(
        AlertEvent(
            alert_id=existing.id,
            event_type=AlertEventType.OCCURRENCE.value,
            actor="system",
            message=description,
            created_at=ts,
        )
    )
    return existing


def resolve_by_dedup_key(
    db: Session,
    dedup_key: str,
    *,
    actor: str = "system",
    message: str | None = None,
    now: datetime | None = None,
) -> Alert | None:
    """Resolve an active alert matching `dedup_key` if one exists."""
    alert = db.scalar(
        select(Alert).where(
            Alert.dedup_key == dedup_key,
            Alert.status != AlertStatus.RESOLVED.value,
        )
    )
    if alert is None:
        return None
    return resolve_alert(db, alert, actor=actor, message=message, now=now)


def acknowledge_alert(
    db: Session,
    alert: Alert,
    *,
    actor: str,
    message: str | None = None,
    now: datetime | None = None,
) -> Alert:
    """Mark an open alert as acknowledged."""
    if alert.status == AlertStatus.RESOLVED.value:
        raise ValueError("Cannot acknowledge an already resolved alert")

    ts = now or datetime.now(timezone.utc)
    if alert.status == AlertStatus.OPEN.value:
        alert.status = AlertStatus.ACKNOWLEDGED.value
        alert.acknowledged_at = ts
        alert.acknowledged_by = actor

    db.add(
        AlertEvent(
            alert_id=alert.id,
            event_type=AlertEventType.ACKNOWLEDGED.value,
            actor=actor,
            message=message,
            created_at=ts,
        )
    )
    return alert


def resolve_alert(
    db: Session,
    alert: Alert,
    *,
    actor: str = "user",
    message: str | None = None,
    now: datetime | None = None,
) -> Alert:
    """Mark an alert as resolved and record the resolution event."""
    if alert.status == AlertStatus.RESOLVED.value:
        return alert

    ts = now or datetime.now(timezone.utc)
    alert.status = AlertStatus.RESOLVED.value
    alert.resolved_at = ts

    db.add(
        AlertEvent(
            alert_id=alert.id,
            event_type=AlertEventType.RESOLVED.value,
            actor=actor,
            message=message,
            created_at=ts,
        )
    )
    return alert
