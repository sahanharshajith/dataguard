"""Unit tests for the read-only Airflow REST API client and sync helpers."""

from datetime import datetime, timezone

import httpx
import pytest

from app.integrations.airflow_client import AirflowClient, AirflowUnavailableError
from app.observability.airflow_sync import _compute_duration, _parse_dt


def test_airflow_client_auth_and_list_endpoints():
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path == "/auth/token":
            return httpx.Response(200, json={"access_token": "tok-123"})
        assert request.headers.get("Authorization") == "Bearer tok-123"
        if request.url.path == "/api/v2/dags":
            return httpx.Response(200, json={"dags": [{"dag_id": "ecommerce_ingestion"}]})
        if request.url.path == "/api/v2/dags/ecommerce_ingestion/dagRuns":
            return httpx.Response(200, json={"dag_runs": [{"dag_run_id": "manual__1"}]})
        if request.url.path == "/api/v2/dags/ecommerce_ingestion/dagRuns/manual__1/taskInstances":
            return httpx.Response(200, json={"task_instances": [{"task_id": "load_raw"}]})
        return httpx.Response(404)

    http = httpx.Client(base_url="http://airflow:8080", transport=httpx.MockTransport(handler))
    with AirflowClient("http://airflow:8080", "airflow", "secret", http_client=http) as client:
        dags = client.list_dags()
        runs = client.list_dag_runs("ecommerce_ingestion")
        tasks = client.list_task_instances("ecommerce_ingestion", "manual__1")

    assert dags == [{"dag_id": "ecommerce_ingestion"}]
    assert runs == [{"dag_run_id": "manual__1"}]
    assert tasks == [{"task_id": "load_raw"}]
    assert calls[0] == ("POST", "/auth/token")


def test_airflow_client_raises_on_http_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    http = httpx.Client(base_url="http://airflow:8080", transport=httpx.MockTransport(handler))
    with AirflowClient("http://airflow:8080", "airflow", "secret", http_client=http) as client:
        with pytest.raises(AirflowUnavailableError):
            client.list_dags()


def test_airflow_sync_time_helpers():
    t1 = _parse_dt("2026-11-26T13:00:00Z")
    t2 = _parse_dt("2026-11-26T13:02:30Z")
    assert t1 == datetime(2026, 11, 26, 13, 0, 0, tzinfo=timezone.utc)
    assert _compute_duration(t1, t2) == 150
    assert _compute_duration(t1, t2, raw_duration=-5) == 0