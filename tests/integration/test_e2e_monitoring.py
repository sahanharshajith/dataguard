"""End-to-end integration tests: real PostgreSQL + real DuckDB + FastAPI."""

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.main import app
from app.models import (
    Alert,
    Dataset,
    DatasetMonitoringConfig,
    DatasetSchema,
    FreshnessCheck,
    QualityRule,
    QualityValidationRun,
    SchemaChange,
    VolumeCheck,
)
from app.models.enums import (
    AlertCategory,
    AlertStatus,
    FreshnessStatus,
    Layer,
    QualityDimension,
    RuleType,
    SchemaChangeType,
    Severity,
    SourceType,
    ValidationRunStatus,
    VolumeStatus,
)
from app.services.alert_service import raise_or_update_alert
from app.services.monitoring_service import run_dataset_checks
from pipelines.etl.analytics import build_analytics
from pipelines.etl.raw import load_batch_to_raw
from pipelines.etl.staging import build_staging
from pipelines.generator.generate import Scenario, generate_batch

pytestmark = pytest.mark.integration


def _build_duckdb(base_dir: Path, scenario: Scenario, db_name: str) -> Path:
    landing = base_dir / f"landing_{db_name}"
    batch_dir = generate_batch(scenario, landing, date(2026, 12, 15))
    db_path = base_dir / f"{db_name}.duckdb"
    con = duckdb.connect(str(db_path))
    try:
        load_batch_to_raw(con, batch_dir)
        build_staging(con)
        build_analytics(con)
    finally:
        con.close()
    return db_path


def _register_dataset(
    session: Session,
    *,
    name: str,
    layer: Layer,
    location: str,
) -> Dataset:
    dataset = Dataset(
        name=name,
        layer=layer.value,
        source_type=SourceType.CSV.value,
        location=location,
        monitoring_enabled=True,
        config=DatasetMonitoringConfig(),
    )
    session.add(dataset)
    session.flush()
    return dataset


def test_e2e_dirty_then_clean_deduplication_and_auto_resolve(
    session: Session,
    tmp_path: Path,
):
    dirty_db = _build_duckdb(tmp_path, Scenario.DIRTY, "dirty")
    clean_db = _build_duckdb(tmp_path, Scenario.CLEAN, "clean")

    dataset = _register_dataset(
        session,
        name="orders",
        layer=Layer.STAGING,
        location="staging.orders",
    )
    session.add_all(
        [
            QualityRule(
                dataset_id=dataset.id,
                name="customer_id_not_null",
                rule_type=RuleType.NOT_NULL.value,
                column_name="customer_id",
                dimension=QualityDimension.COMPLETENESS.value,
                severity=Severity.HIGH.value,
            ),
            QualityRule(
                dataset_id=dataset.id,
                name="order_total_non_negative",
                rule_type=RuleType.NUMERIC_RANGE.value,
                column_name="order_total",
                params={"min_value": 0, "max_value": 1000000},
                dimension=QualityDimension.VALIDITY.value,
                severity=Severity.CRITICAL.value,
            ),
        ]
    )
    session.flush()

    # Run 1 on dirty batch -> creates alerts
    summary1 = run_dataset_checks(session, dataset, warehouse_path=dirty_db)
    assert summary1["validation_status"] == ValidationRunStatus.SUCCEEDED.value
    assert summary1["quality_score"] < Decimal("100.00")

    # Run 2 on dirty batch -> deduplicates existing alerts (occurrence_count == 2)
    run_dataset_checks(session, dataset, warehouse_path=dirty_db)
    open_alerts = list(
        session.scalars(
            select(Alert).where(
                Alert.dataset_id == dataset.id,
                Alert.category == AlertCategory.QUALITY.value,
                Alert.status == AlertStatus.OPEN.value,
            )
        )
    )
    assert len(open_alerts) == 2
    assert all(a.occurrence_count == 2 for a in open_alerts)

    # Run 3 on clean batch -> score 100.00 and auto-resolves quality alerts
    summary_clean = run_dataset_checks(session, dataset, warehouse_path=clean_db)
    assert summary_clean["quality_score"] == Decimal("100.00")

    resolved = list(
        session.scalars(
            select(Alert).where(
                Alert.dataset_id == dataset.id,
                Alert.category == AlertCategory.QUALITY.value,
            )
        )
    )
    assert len(resolved) == 2
    assert all(a.status == AlertStatus.RESOLVED.value for a in resolved)
    assert all(a.resolved_at is not None for a in resolved)


def test_e2e_observability_scenarios_schema_volume_and_freshness(
    session: Session,
    tmp_path: Path,
):
    clean_db = _build_duckdb(tmp_path, Scenario.CLEAN, "clean_obs")
    drift_db = _build_duckdb(tmp_path, Scenario.SCHEMA_DRIFT, "drift_obs")
    drop_db = _build_duckdb(tmp_path, Scenario.VOLUME_DROP, "drop_obs")
    late_db = _build_duckdb(tmp_path, Scenario.LATE, "late_obs")

    dataset = _register_dataset(
        session,
        name="orders",
        layer=Layer.RAW,
        location="raw.orders",
    )

    # Baseline on clean
    s1 = run_dataset_checks(session, dataset, warehouse_path=clean_db)
    assert s1["freshness_status"] == FreshnessStatus.FRESH.value
    assert s1["volume_status"] == VolumeStatus.NORMAL.value
    assert session.scalar(select(DatasetSchema).where(DatasetSchema.dataset_id == dataset.id)) is not None

    # Schema drift adds coupon_code
    s2 = run_dataset_checks(session, dataset, warehouse_path=drift_db)
    assert s2["schema_changes_detected"] >= 1
    changes = list(
        session.scalars(select(SchemaChange).where(SchemaChange.dataset_id == dataset.id))
    )
    assert any(
        c.change_type == SchemaChangeType.COLUMN_ADDED.value and c.column_name == "coupon_code"
        for c in changes
    )

    # Volume drop (600 vs 5000)
    s3 = run_dataset_checks(session, dataset, warehouse_path=drop_db)
    assert s3["volume_status"] == VolumeStatus.DROP.value
    latest_vol = session.scalar(
        select(VolumeCheck)
        .where(VolumeCheck.dataset_id == dataset.id)
        .order_by(VolumeCheck.id.desc())
        .limit(1)
    )
    assert latest_vol is not None and latest_vol.row_count == 600

    # Late batch (~3 days old)
    s4 = run_dataset_checks(session, dataset, warehouse_path=late_db)
    assert s4["freshness_status"] == FreshnessStatus.STALE.value
    latest_fresh = session.scalar(
        select(FreshnessCheck)
        .where(FreshnessCheck.dataset_id == dataset.id)
        .order_by(FreshnessCheck.id.desc())
        .limit(1)
    )
    assert latest_fresh is not None and latest_fresh.age_minutes is not None
    assert latest_fresh.age_minutes > 2880


def test_e2e_fastapi_endpoints_with_real_postgres(session: Session):
    app.dependency_overrides[get_db] = lambda: session
    try:
        client = TestClient(app)

        # Create dataset
        resp = client.post(
            "/api/datasets",
            json={
                "name": "customers",
                "layer": "staging",
                "source_type": "csv",
                "location": "staging.customers",
                "owner_name": "Data Eng",
            },
        )
        assert resp.status_code == 201
        ds_id = resp.json()["id"]

        # Create a quality rule
        rule_resp = client.post(
            f"/api/quality/datasets/{ds_id}/rules",
            json={
                "name": "email_not_null",
                "rule_type": "not_null",
                "column_name": "email",
                "dimension": "completeness",
                "severity": "high",
            },
        )
        assert rule_resp.status_code == 201

        # Raise an alert, then acknowledge & resolve via HTTP API
        alert = raise_or_update_alert(
            session,
            category=AlertCategory.QUALITY,
            severity=Severity.HIGH,
            title="Test API alert",
            description="Triggered in e2e test",
            dedup_key=f"quality:{ds_id}:api-test",
            dataset_id=ds_id,
            now=datetime.now(timezone.utc),
        )
        session.commit()

        ack_resp = client.post(
            f"/api/alerts/{alert.id}/acknowledge",
            json={"actor": "e2e_tester", "message": "Checking"},
        )
        assert ack_resp.status_code == 200
        assert ack_resp.json()["status"] == AlertStatus.ACKNOWLEDGED.value

        res_resp = client.post(
            f"/api/alerts/{alert.id}/resolve",
            json={"actor": "e2e_tester", "message": "Fixed"},
        )
        assert res_resp.status_code == 200
        assert res_resp.json()["status"] == AlertStatus.RESOLVED.value

        ov_resp = client.get("/api/dashboard/overview")
        assert ov_resp.status_code == 200
        assert ov_resp.json()["total_datasets"] >= 1
        assert ov_resp.json()["open_alerts_total"] == 0
    finally:
        app.dependency_overrides.clear()
