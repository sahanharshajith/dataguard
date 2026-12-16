# ADR 0010: Access DuckDB read-only with lock retry and graceful degradation

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
DataGuard's FastAPI backend and Apache Airflow share one DuckDB warehouse file (`/data/warehouse/ecommerce.duckdb`) via a named Docker volume. DuckDB allows either one writer or multiple concurrent readers, never both simultaneously. Without coordination, checks triggered during an Airflow load crash with `duckdb.IOException: Could not set lock on file`.

## Decision
Coordinate access on both the writer and reader sides:
- **Writer (Airflow):** Serialize all DuckDB write tasks (`load_raw`, `staging`, `analytics`) through a 1-slot Airflow pool named `warehouse` (`docker-compose.yml`).
- **Reader (Backend):** Centralize access in `backend/app/integrations/duckdb_client.py` (`open_warehouse`) using `duckdb.connect(path, read_only=True)`, 3 retries with linear backoff (`0.5s`, `1.0s`, `1.5s`), and identifier validation (`validate_identifier`).
- Raise `WarehouseLockedError` / `WarehouseUnavailableError` when retries are exhausted; quality and observability callers catch it and record `failed` / `unknown` cleanly.

## Consequences
- Backend monitoring is guaranteed read-only and never corrupts warehouse data or crashes on transient Airflow writes.
- Checks triggered during a long ETL write may still fail with a lock error and require a retry once the write finishes.
