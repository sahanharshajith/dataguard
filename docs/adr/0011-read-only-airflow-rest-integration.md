# ADR 0011: Observe Apache Airflow via read-only REST API polling

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
DataGuard needs to display Airflow DAGs, run statuses, task durations, and retry counts, and raise alerts when DAG runs fail. Querying Airflow's PostgreSQL metadata database directly would tightly couple DataGuard to Airflow's internal schema and risk accidental writes.

## Decision
Observe Airflow exclusively through its official Airflow 3 REST API (`/api/v2/*`) using `backend/app/integrations/airflow_client.py` (`httpx.Client` with Bearer JWT from `POST /auth/token`, auto-refresh on `401`) and `backend/app/observability/airflow_sync.py`:
- Call only read-only `GET` endpoints (`dags`, `dagRuns`, `taskInstances`).
- Upsert `pipelines`, `pipeline_runs`, and `pipeline_tasks` idempotently using unique constraints on `dag_id`, `(pipeline_id, airflow_run_id)`, and `(pipeline_run_id, task_id)`.
- Translate unreachable Airflow errors into HTTP `503` on `POST /api/pipelines/sync`.

## Consequences
- Strict read-only isolation from Airflow's metadata DB and resilience across Airflow schema changes.
- Re-syncing is idempotent and safe to trigger repeatedly.
- Pipeline status in DataGuard reflects the latest manual sync until a background sync scheduler is added.
