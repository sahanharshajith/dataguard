"""Unit tests for alert deduplication, lifecycle transitions, and event history."""

from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from app.models.alert import Alert, AlertEvent
from app.models.enums import AlertCategory, AlertEventType, AlertStatus, Severity
from app.services.alert_service import (
    acknowledge_alert,
    raise_or_update_alert,
    resolve_alert,
    resolve_by_dedup_key,
)


def _mock_db_with_scalar(existing_alert: Alert | None = None):
    db = MagicMock()
    db.scalar.return_value = existing_alert
    added = []
    db.add.side_effect = added.append
    return db, added


def test_raise_or_update_alert_creates_new_when_none_active():
    db, added = _mock_db_with_scalar(None)
    now = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

    alert = raise_or_update_alert(
        db,
        category=AlertCategory.QUALITY,
        severity=Severity.HIGH,
        title="Rule failed",
        description="5 rows failed",
        dedup_key="quality:1:2",
        dataset_id=1,
        rule_id=2,
        now=now,
    )

    assert alert.status == AlertStatus.OPEN.value
    assert alert.occurrence_count == 1
    assert alert.first_detected_at == now
    assert any(
        isinstance(item, AlertEvent) and item.event_type == AlertEventType.OPENED.value
        for item in added
    )


def test_raise_or_update_alert_deduplicates_active_incident():
    existing = Alert(
        id=10,
        category=AlertCategory.FRESHNESS.value,
        severity=Severity.MEDIUM.value,
        status=AlertStatus.OPEN.value,
        title="Delayed",
        description="Old",
        dataset_id=1,
        dedup_key="freshness:1",
        occurrence_count=1,
    )
    db, added = _mock_db_with_scalar(existing)
    later = datetime(2026, 11, 30, 13, 0, tzinfo=timezone.utc)

    alert = raise_or_update_alert(
        db,
        category=AlertCategory.FRESHNESS,
        severity=Severity.HIGH,
        title="Stale",
        description="Age 3000m",
        dedup_key="freshness:1",
        dataset_id=1,
        now=later,
    )

    assert alert is existing
    assert existing.occurrence_count == 2
    assert existing.severity == Severity.HIGH.value
    assert existing.last_detected_at == later
    assert len(added) == 1
    assert isinstance(added[0], AlertEvent)
    assert added[0].event_type == AlertEventType.OCCURRENCE.value


def test_acknowledge_and_resolve_transitions():
    alert = Alert(
        id=5,
        category=AlertCategory.VOLUME.value,
        severity=Severity.CRITICAL.value,
        status=AlertStatus.OPEN.value,
        title="Empty table",
        dataset_id=1,
        dedup_key="volume:1",
        occurrence_count=1,
    )
    db, added = _mock_db_with_scalar(alert)

    acknowledge_alert(db, alert, actor="sahan", message="Investigating")
    assert alert.status == AlertStatus.ACKNOWLEDGED.value
    assert alert.acknowledged_by == "sahan"
    assert alert.acknowledged_at is not None

    resolve_alert(db, alert, actor="sahan", message="Backfilled")
    assert alert.status == AlertStatus.RESOLVED.value
    assert alert.resolved_at is not None

    with pytest.raises(ValueError):
        acknowledge_alert(db, alert, actor="sahan")

    assert [e.event_type for e in added] == [
        AlertEventType.ACKNOWLEDGED.value,
        AlertEventType.RESOLVED.value,
    ]


def test_resolve_by_dedup_key_returns_none_when_no_active_alert():
    db, _ = _mock_db_with_scalar(None)
    assert resolve_by_dedup_key(db, "quality:1:99") is None
