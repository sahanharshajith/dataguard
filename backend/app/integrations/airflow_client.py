"""Read-only client for the Apache Airflow 3 REST API."""

from typing import Any

import httpx

from app.core.config import get_settings


class AirflowUnavailableError(Exception):
    """Raised when the Airflow API cannot be reached or rejects authentication."""


class AirflowClient:
    """Thin read-only wrapper around Airflow's /api/v2 endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        username: str | None = None,
        password: str | None = None,
        *,
        http_client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.airflow_api_url).rstrip("/")
        self.username = username if username is not None else settings.airflow_admin_user
        self.password = password if password is not None else settings.airflow_admin_password
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(base_url=self.base_url, timeout=10.0)
        self._token: str | None = None

    def __enter__(self) -> "AirflowClient":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _authenticate(self) -> str:
        try:
            resp = self._client.post(
                "/auth/token",
                json={"username": self.username, "password": self.password},
            )
            resp.raise_for_status()
            token = resp.json().get("access_token")
            if not token:
                raise AirflowUnavailableError("Airflow /auth/token did not return access_token")
            self._token = token
            return token
        except httpx.HTTPError as exc:
            raise AirflowUnavailableError(f"Airflow auth failed: {exc}") from exc

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if self._token is None:
            self._authenticate()
        try:
            resp = self._client.get(
                path,
                params=params,
                headers={"Authorization": f"Bearer {self._token}"},
            )
            if resp.status_code == 401:
                self._authenticate()
                resp = self._client.get(
                    path,
                    params=params,
                    headers={"Authorization": f"Bearer {self._token}"},
                )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPError as exc:
            raise AirflowUnavailableError(f"Airflow GET {path} failed: {exc}") from exc

    def list_dags(self, limit: int = 100) -> list[dict[str, Any]]:
        data = self._get("/api/v2/dags", params={"limit": limit})
        return list(data.get("dags", []))

    def list_dag_runs(self, dag_id: str, limit: int = 25) -> list[dict[str, Any]]:
        data = self._get(
            f"/api/v2/dags/{dag_id}/dagRuns",
            params={"limit": limit, "order_by": "-start_date"},
        )
        return list(data.get("dag_runs", []))

    def list_task_instances(self, dag_id: str, dag_run_id: str) -> list[dict[str, Any]]:
        data = self._get(
            f"/api/v2/dags/{dag_id}/dagRuns/{dag_run_id}/taskInstances",
        )
        return list(data.get("task_instances", []))