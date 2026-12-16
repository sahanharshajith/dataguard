# DataGuard – Data Quality & Observability Platform

![Status](https://img.shields.io/badge/status-MVP%20complete-brightgreen)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)
![CI](https://github.com/sahanharshajith/dataguard/actions/workflows/ci.yml/badge.svg)

> **✅ MVP Complete.** DataGuard is a full-stack Data Quality & Observability portfolio project covering Phases 1–11 (DuckDB warehouse layers, Airflow 3 orchestration, Great Expectations quality engine, freshness/volume/schema observability, FastAPI backend, Next.js dashboard with Light/Dark mode, 172 tests, and GitHub Actions CI/CD).

## What is DataGuard?

DataGuard is a centralized platform that monitors data pipelines, validates datasets, tracks freshness, detects schema and volume changes, and raises actionable alerts through a web dashboard.

Data pipelines often finish "successfully" while loading duplicate rows, renamed columns, or half the usual volume. DataGuard is designed to catch these silent failures by answering five questions:

1. Is the data **correct**?
2. Is the data **complete**?
3. Is the data arriving **on time**?
4. Are the **pipelines** running successfully?
5. Has the dataset **changed unexpectedly**?

## Planned features (MVP)

- **Dataset management:** register datasets, owners, source systems, layers, and schemas
- **Data quality rules:** NOT NULL, uniqueness, data type, accepted values, numeric range, referential integrity, custom SQL, schema checks
- **Quality engine:** validations executed with Great Expectations, with stored run history
- **Quality score:** transparent, configurable scoring across completeness, uniqueness, validity, and consistency
- **Freshness monitoring:** expected refresh schedules, thresholds, and delayed-dataset detection
- **Schema change detection:** snapshots compared across runs (added, removed, type-changed columns)
- **Volume anomaly detection:** threshold and rolling-history checks on row counts
- **Pipeline observability:** Apache Airflow DAG and task status, duration, and retries
- **Alerting:** in-app alerts with severity, deduplication, acknowledge, and resolve
- **Dashboard:** overview, dataset details, pipeline monitoring, quality issues, alerts, and configuration pages

## Planned architecture

Data moves through a layered **RAW → STAGING → ANALYTICS** architecture (DuckDB). Platform metadata, results, and alerts are stored in PostgreSQL.

```mermaid
flowchart LR
    A[Source: CSV / API / DB] --> B[Airflow ingestion DAG]
    B --> C[RAW]
    C --> D[STAGING]
    D --> E[ANALYTICS]
    C & D & E --> G[Monitoring checks]
    G --> H[GX validation + quality score]
    G --> I[Schema / volume / freshness]
    H & I --> K[(PostgreSQL metadata)]
    K --> L[Alert engine]
    K --> M[FastAPI]
    L --> M
    M --> N[Next.js dashboard]
```

*This is the planned design. It is subject to change as the project evolves.*

## Tech stack

| Area | Technology |
|------|-----------|
| Language | Python 3.12+, SQL, Pandas |
| Orchestration | Apache Airflow |
| Data quality | Great Expectations (GX Core), pytest |
| Databases | PostgreSQL (metadata), DuckDB (analytics layers) |
| Backend | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Frontend | Next.js, TypeScript, Tailwind CSS |
| Infrastructure | Docker, Docker Compose |
| Later | GitHub Actions, OpenLineage, Marquez, Prometheus, Grafana |

## Project status

| Phase | Status |
|-------|--------|
| 1. Requirement analysis | ✅ Done ([docs/requirements.md](docs/requirements.md)) |
| 2. Architecture and system design | ✅ Done (20 Mermaid diagrams, C4, DFDs, ADRs) ([architecture](docs/architecture/README.md)) |
| 3. Database design | ✅ Done (15 tables, Alembic migrations, 80 tests) ([design](docs/database-design.md)) |
| 4. Infrastructure setup (Docker) | ✅ Done (PostgreSQL, FastAPI, Airflow, Next.js) |
| 5. Data engineering (RAW/STAGING/ANALYTICS) | ✅ Done ([docs/pipelines.md](docs/pipelines.md)) |
| 6. Data quality engine | ✅ Done (Great Expectations, DuckDB client, scoring) |
| 7. Observability (freshness, schema, volume, Airflow) | ✅ Done (freshness, volume, schema tracker, Airflow sync) |
| 8. Backend development | ✅ Done (FastAPI routers, schemas, services, alert deduplication) |
| 9. Frontend development | ✅ Done (Next.js, shadcn/ui, Recharts, Light/Dark mode) |
| 10. Integration and testing | ✅ Done (172 tests: unit, pipeline, PostgreSQL + DuckDB e2e) |
| 11. CI/CD and documentation | ✅ Done (GitHub Actions CI + GHCR CD, architecture & demo docs) |
| 12. Advanced enhancements | 🔜 Planned |

See [docs/ROADMAP.md](docs/ROADMAP.md) for details.

## Repository structure

```
dataguard/
├── backend/          # FastAPI API, Great Expectations runner, observability & alert services
├── frontend/         # Next.js 16 dashboard (shadcn/ui, Recharts, Light/Dark mode)
├── pipelines/        # E-commerce data generator and DuckDB RAW/STAGING/ANALYTICS SQL + ETL
├── airflow/dags/     # Airflow 3 DAGs (generate -> ingest -> transform)
├── docker/           # Custom Airflow Dockerfile & PostgreSQL init scripts
├── tests/            # 172 pytest tests (backend unit, pipeline acceptance, PostgreSQL + DuckDB e2e)
├── docs/
│   ├── architecture/ # As-built C4, DFD, workflow, DB, app, and deployment docs
│   ├── adr/          # Architecture Decision Records (0001-0013)
│   ├── database-design.md
│   ├── development.md
│   ├── pipelines.md
│   ├── requirements.md
│   └── ROADMAP.md
├── .github/workflows/ # CI (tests, Docker smoke, frontend build) & CD (GHCR image publish)
├── docker-compose.yml
├── .env.example
└── README.md
```

## End-to-end demo walkthrough

1. **Start the full stack:**
   ```bash
   cp .env.example .env      # edit passwords and JWT secret
   docker compose up -d --build
   docker compose exec backend alembic upgrade head
   ```
2. **Generate & load data in Airflow (`http://localhost:8081`):**
   - Trigger `ecommerce_generate_batch` with `scenario = dirty` (automatically chains `ecommerce_ingestion` → `ecommerce_transform`).
3. **Monitor in the DataGuard dashboard (`http://localhost:3000`):**
   - Open **Pipelines** → click **Sync Airflow** to pull DAG runs and task metrics.
   - Open **Datasets** → register `raw.orders`, `staging.orders`, and `analytics.fct_orders`.
   - Open **Configuration** → add quality rules (e.g., `not_null` on `customer_id`, `numeric_range` on `order_total`) and tune freshness/volume thresholds.
   - Click **Run Checks** on **Datasets**, then inspect **Overview**, **Quality Issues**, and **Alerts** (acknowledge & resolve incidents, toggle Light/Dark mode).
   - Re-run Airflow with `clean`, `schema_drift`, `volume_drop`, or `late` and click **Run Checks** again to watch alerts auto-resolve or detect drift/volume/freshness anomalies.

## Getting started

Prerequisites: Docker Desktop.

```bash
cp .env.example .env      # then edit the passwords and the JWT secret
docker compose up --build
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API docs | http://localhost:8000/docs |
| Airflow | http://localhost:8080 |

## Database

The schema is managed with Alembic migrations (`backend/migrations/`). With the stack running:

```bash
docker compose exec backend alembic upgrade head   # apply all migrations
docker compose exec backend alembic current        # show the applied revision
```

After changing a model, generate a migration and **review it before applying**:

```bash
docker compose exec backend alembic revision --autogenerate -m "describe the change"
```

Design: [docs/database-design.md](docs/database-design.md)

## Tests

```bash
pip install -r backend/requirements-dev.txt
pytest        # unit tests run; integration tests are skipped
```

See [docs/development.md](docs/development.md) for the Git workflow and everyday commands.

Integration tests run against a real PostgreSQL. They drop and recreate a database whose name
ends in `_test`, apply the real migrations, and roll back after every test. The port is the
`POSTGRES_HOST_PORT` from your `.env` (5432 by default):

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://dataguard:<password>@localhost:5432/dataguard_test?connect_timeout=10"
pytest
```

## License

MIT, see [LICENSE](LICENSE).
