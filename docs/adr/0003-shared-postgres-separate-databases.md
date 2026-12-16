# ADR 0003: Share one PostgreSQL server with separate databases for DataGuard and Airflow

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Both DataGuard (15 platform metadata tables) and Apache Airflow 3 (DAG/run/task metadata) require PostgreSQL. Running two separate PostgreSQL containers locally doubles memory usage, port configuration, and backup/volume management for a single-developer Docker Compose stack.

## Decision
Run one `postgres:16` container in `docker-compose.yml` and isolate the two systems into separate databases and roles:
- `dataguard` database owned by `POSTGRES_USER` (managed by DataGuard's Alembic migrations in `backend/migrations/`).
- `airflow` database owned by `AIRFLOW_DB_USER`, created on first startup by `docker/postgres/init/01-create-airflow-db.sh`.

Neither application connects to the other's database.

## Consequences
- Lower local RAM/CPU footprint and a single `pgdata` volume.
- Complete schema isolation: Airflow's internal migrations and DataGuard's Alembic migrations never collide.
- In production, either database can be moved to its own PostgreSQL server by changing a single connection string.
