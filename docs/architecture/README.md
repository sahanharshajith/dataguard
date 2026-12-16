# DataGuard – Architecture & System Design (As Built)

This documentation describes **DataGuard** as it is actually implemented across Phases 1 and 3–11. Every diagram, table, endpoint, and design decision is verified directly against the codebase.

---

## How DataGuard Answers the Five Core Questions

Data pipelines frequently succeed with exit code `0` while silently delivering broken, incomplete, stale, or altered data. DataGuard answers five questions automatically:

1. **Is the data correct?** — The quality engine (`backend/app/quality/runner.py`) validates DuckDB tables against configured rules using Great Expectations (6 single-table rule types) and read-only DuckDB SQL (`referential_integrity`, `custom_sql`), scoring validity and consistency on a 0–100 scale.
2. **Is the data complete?** — `not_null` and `unique` quality rules measure completeness and uniqueness, while `backend/app/observability/volume.py` tracks row counts against a rolling baseline to flag empty tables, sudden drops, or spikes.
3. **Is the data arriving on time?** — `backend/app/observability/freshness.py` checks `MAX(timestamp_column)` (default `_loaded_at`) against per-dataset `expected_refresh_minutes` and `freshness_threshold_minutes` to classify datasets as `fresh`, `warning`, `stale`, or `unknown`.
4. **Are the pipelines healthy?** — `backend/app/integrations/airflow_client.py` and `backend/app/observability/airflow_sync.py` poll the Apache Airflow 3 REST API (`/api/v2/*`) in read-only mode to sync DAGs, runs, task statuses, durations, and retry counts into PostgreSQL.
5. **Has the dataset changed unexpectedly?** — `backend/app/observability/schema_tracker.py` runs `DESCRIBE` on DuckDB tables, hashes the column layout with SHA-256, stores versioned snapshots, and records added, removed, renamed, type-changed, and nullability-changed columns.

All five detectors feed into `backend/app/services/alert_service.py`, which deduplicates ongoing incidents using PostgreSQL's partial unique index `uq_alerts_active_dedup_key` so teams see **one alert per active incident** rather than alert storms.

---

## Reading Order & Diagram Catalogue

| Document | Diagrams | What it covers |
|---|---|---|
| [01-system-overview.md](01-system-overview.md) | **#1** System Context (C4 L1), **#2** High-Level Architecture, **#3** Container (C4 L2), **#4** Backend Components (C4 L3) | Actors, runtime containers, ports, volumes, and backend internal structure |
| [02-data-architecture.md](02-data-architecture.md) | **#5** DFD Level 0, **#6** DFD Level 1, **#7** ETL/ELT Pipeline Architecture, **#8** RAW–STAGING–ANALYTICS | Data movement, synthetic scenario generator, 3 chained Airflow DAGs, and DuckDB warehouse layers |
| [03-workflows.md](03-workflows.md) | **#9** Quality Validation, **#10** Airflow DAG & Sync, **#11** Freshness, **#12** Schema Change, **#13** Volume Anomaly, **#14** Alert Lifecycle | Step-by-step execution flows for every detector and alert deduplication |
| [04-database.md](04-database.md) | **#15** Entity Relationship Diagram, **#16** PostgreSQL Schema Diagram | All 15 PostgreSQL tables, relationships, types, constraints, and indexes |
| [05-application-architecture.md](05-application-architecture.md) | **#17** Backend API Architecture (+ 29-endpoint table), **#18** Frontend Component Architecture | FastAPI layering, DI, error handling, Next.js 16 routes, theming, and API client |
| [06-deployment-and-delivery.md](06-deployment-and-delivery.md) | **#19** Deployment Architecture, **#20** CI/CD Workflow | Docker Compose topology, healthchecks, env var groups, GitHub Actions CI/CD, Dependabot |
| [07-key-integrations.md](07-key-integrations.md) | *(Deep-dive reference)* | Great Expectations wrapper, 4-dimension weighted scoring (with worked example), Airflow REST access, DuckDB lock retry |
| [design-vs-as-built.md](design-vs-as-built.md) | *(Audit table)* | Verification of original decisions D1–D6 plus every doc-vs-code discrepancy |

---

## Architectural Principles Followed

1. **Read-only observation:** DataGuard never modifies monitored data in DuckDB (`read_only=True`) and never writes to Airflow's metadata database (REST API `GET` only).
2. **Failure isolation:** A locked DuckDB file, unreachable Airflow API, or misconfigured quality rule records a clean `failed` / `error` / `unknown` state instead of crashing the monitoring service.
3. **Database-enforced invariants:** Allowed enum values, score bounds (`0..100`), non-negative counts, and active-alert deduplication live in PostgreSQL `CHECK` constraints and partial unique indexes, verified by integration tests.
4. **Separation of concerns:** Pipeline transformation logic lives in plain Python/SQL (`pipelines/`) decoupled from thin Airflow DAGs (`airflow/dags/`), enabling fast in-memory DuckDB unit tests without running Airflow.
5. **Single-command local reproducibility:** The entire platform runs via `docker compose up -d --build` with no external cloud dependencies.

---

## Technology Selection Justification

| Concern | Chosen Technology | Why chosen over obvious alternatives |
|---|---|---|
| **Analytical warehouse** | **DuckDB** (single file on shared volume) | Zero-daemon embedded OLAP engine with fast SQL/Parquet/CSV support; lighter than Snowflake/BigQuery or a separate ClickHouse cluster for a single-developer local stack ([ADR 0006](../adr/0006-duckdb-warehouse-layers.md)). |
| **Metadata store** | **PostgreSQL 16** | Strict ACID transactions, `CHECK` constraints, `JSONB`, and partial unique indexes (`WHERE status <> 'resolved'`) that SQLite lacks ([ADR 0002](../adr/0002-technology-stack.md), [ADR 0003](../adr/0003-shared-postgres-separate-databases.md)). |
| **Orchestration** | **Apache Airflow 3 (LocalExecutor)** | Industry-standard DAG orchestration; LocalExecutor avoids Redis and Celery worker overhead while preserving real scheduler/API-server/DAG-processor separation ([ADR 0004](../adr/0004-airflow-localexecutor.md)). |
| **Data quality engine** | **Great Expectations (GX Core)** + DuckDB SQL | Provides declarative, industry-recognized expectations for single-table rules; supplemented with direct DuckDB SQL for cross-table `referential_integrity` and `custom_sql` ([ADR 0008](../adr/0008-great-expectations-integration.md)). |
| **Backend API** | **FastAPI + SQLAlchemy 2 + Alembic** | Automatic OpenAPI docs, Pydantic v2 validation, type-safe ORM, and versioned schema migrations ([ADR 0007](../adr/0007-backend-modular-monolith.md)). |
| **Frontend dashboard** | **Next.js 16 + TypeScript + Tailwind v4 + shadcn/ui + Recharts** | App Router file-based routing, accessible composable primitives (Base UI), CSS-variable Light/Dark theming, and declarative React charts ([ADR 0012](../adr/0012-frontend-dashboard-stack.md)). |
| **CI/CD & Packaging** | **Docker Compose + GitHub Actions + GHCR** | Reproducible local stack, automated unit/integration/smoke CI on every PR, and automated container publishing to GHCR on `main`/tags ([ADR 0005](../adr/0005-continuous-integration.md), [ADR 0013](../adr/0013-cd-ghcr-container-publishing.md)). |

---

## Glossary

| Term | Plain-language meaning in DataGuard |
|---|---|
| **C4 Model** | A 4-level way to zoom into software architecture: Context (L1), Containers (L2), Components (L3), Code (L4). |
| **DFD (Data Flow Diagram)** | A diagram showing how data moves between external actors, processing steps, and data stores (Level 0 = whole system as one box; Level 1 = main sub-processes). |
| **ELT (Extract, Load, Transform)** | Load raw data into the warehouse first (`raw.*`), then transform it inside the warehouse using SQL (`staging.*` → `analytics.*`). |
| **Medallion / Layered Architecture** | Organizing warehouse tables into progressive quality tiers: `raw` (as-is text), `staging` (typed, cleaned, deduplicated), and `analytics` (business-ready facts/dimensions). |
| **Expectation** | A declarative assertion about a dataset in Great Expectations (e.g., `ExpectColumnValuesToNotBeNull`). |
| **Quality Dimension** | One of four scoring pillars: `completeness`, `uniqueness`, `validity`, and `consistency`. |
| **Dedup Key (`dedup_key`)** | A deterministic string (e.g., `quality:1:2` or `freshness:1`) identifying an ongoing incident so repeated failures update the same active alert instead of creating duplicates. |
| **Partial Unique Index** | A PostgreSQL unique index with a `WHERE` filter (`WHERE status <> 'resolved'`), enforcing uniqueness only among active alerts while allowing past resolved alerts to stay in history. |
| **Airflow Pool** | A concurrency throttle in Airflow; DataGuard's `warehouse` pool has `1` slot so only one task writes to DuckDB at a time. |
| **Schema Drift** | An unexpected structural change in a table (added, removed, renamed, or re-typed column). |

---

## How to Explain This in an Interview

- **Start with the problem:** "Data pipelines often exit green while delivering duplicates, nulls, stale data, or schema changes. DataGuard is a self-hosted observability platform that catches those silent failures across five pillars: quality, freshness, volume, schema, and pipeline health."
- **Explain the dual-database split:** "Analytical tables live in DuckDB (`raw`/`staging`/`analytics`), while transactional metadata—rules, check history, and alerts—lives in PostgreSQL so we get ACID guarantees, `CHECK` constraints, and partial unique indexes."
- **Highlight real engineering constraints you solved:** "DuckDB only allows one writer at a time, so Airflow serializes writes through a 1-slot `warehouse` pool, and the FastAPI backend opens DuckDB read-only with exponential lock retry."
- **Mention alert deduplication:** "Instead of spamming a new alert on every failed run, PostgreSQL enforces a partial unique index on `(dedup_key) WHERE status <> 'resolved'`, incrementing `occurrence_count` and auto-resolving when the check recovers."
