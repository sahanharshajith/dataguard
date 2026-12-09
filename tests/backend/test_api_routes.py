"""Unit tests for Phase 8 FastAPI routes, validation, and error handling."""

from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.db.session import get_db
from app.main import app


def test_phase_8_routes_are_registered():
    paths = set(app.openapi()["paths"])
    expected = {
        "/health",
        "/health/db",
        "/api/datasets",
        "/api/datasets/{dataset_id}",
        "/api/datasets/{dataset_id}/config",
        "/api/datasets/{dataset_id}/check",
        "/api/datasets/{dataset_id}/freshness",
        "/api/datasets/{dataset_id}/volume",
        "/api/datasets/{dataset_id}/schema",
        "/api/datasets/{dataset_id}/schema/changes",
        "/api/quality/datasets/{dataset_id}/rules",
        "/api/quality/rules/{rule_id}",
        "/api/quality/datasets/{dataset_id}/validate",
        "/api/quality/datasets/{dataset_id}/runs",
        "/api/quality/runs/{run_id}",
        "/api/pipelines/sync",
        "/api/pipelines",
        "/api/pipelines/{pipeline_id}/runs",
        "/api/alerts",
        "/api/alerts/{alert_id}",
        "/api/alerts/{alert_id}/acknowledge",
        "/api/alerts/{alert_id}/resolve",
        "/api/dashboard/overview",
    }
    assert expected <= paths


def test_get_missing_dataset_returns_404():
    mock_db = MagicMock()
    mock_db.scalar.return_value = None
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.get("/api/datasets/999")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_get_missing_alert_returns_404():
    mock_db = MagicMock()
    mock_db.get.return_value = None
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.get("/api/alerts/999")
        assert resp.status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_create_dataset_rejects_invalid_layer_with_422():
    mock_db = MagicMock()
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.post(
            "/api/datasets",
            json={
                "name": "orders",
                "layer": "gold",  # invalid Layer enum
                "source_type": "csv",
                "location": "gold.orders",
            },
        )
        assert resp.status_code == 422
    finally:
        app.dependency_overrides.clear()
