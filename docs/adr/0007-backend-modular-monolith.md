# ADR 0007: Structure the backend as a layered modular monolith

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
DataGuard's backend handles dataset CRUD, quality validation, freshness/volume/schema observability, Airflow syncing, and alert management. Splitting these into separate microservices would add network latency, extra containers, and distributed-transaction complexity with little benefit for a portfolio/MVP system.

## Decision
Implement the backend (`backend/app/`) as a single FastAPI modular monolith organized by responsibility:
- `api/`: 6 HTTP routers (29 endpoints) handling routing, `Depends(get_db)`, and HTTP status mapping.
- `schemas/`: Pydantic v2 request/response models.
- `services/`: cross-cutting orchestration (`monitoring_service.py`) and alert lifecycle (`alert_service.py`).
- `quality/` & `observability/`: domain engines for rules, scoring, freshness, volume, schema tracking, and Airflow sync.
- `integrations/`: external clients (`duckdb_client.py`, `airflow_client.py`).
- `models/` & `db/`: 15 SQLAlchemy 2 ORM models and session factory.

Explicit repository classes (`app/repositories/`) were omitted for the MVP to avoid boilerplate over SQLAlchemy 2's `select()` API.

## Consequences
- Simple local deployment (one `backend` container) and atomic PostgreSQL transactions across checks and alerts.
- Clear package boundaries allow extracting a worker service or repository layer later if scale demands it.
- Long-running validation checks currently execute synchronously inside HTTP requests.
