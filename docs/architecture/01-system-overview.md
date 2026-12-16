# 01 – System Overview (Diagrams 1–4)

This document zooms into DataGuard from the outside in: who uses it (**C4 Level 1**), its architectural layers (**High-Level Architecture**), its runtime Docker containers (**C4 Level 2**), and the internal modules of the FastAPI backend (**C4 Level 3**).

---

## Diagram 1: System Context (C4 Level 1)

### Purpose
Shows the human actors and external systems that interact with DataGuard. It establishes the system boundary: DataGuard observes data and pipelines, while Airflow executes the ETL workloads and GitHub/GHCR handles CI/CD.

### Diagram

```mermaid
flowchart LR
    DE["Data Engineer\n(Configures rules, triages alerts)"]
    DA["Data Analyst\n(Checks dataset trust & freshness)"]
    DO["Data Owner\n(Reviews quality scores)"]

    DG["DataGuard Platform\n(Next.js UI + FastAPI Backend + PostgreSQL)"]

    GEN["E-Commerce Data Generator\n(pipelines/generator)"]
    AF["Apache Airflow 3\n(Orchestrates RAW->STAGING->ANALYTICS)"]
    DUCK[("DuckDB Warehouse\n/data/warehouse/ecommerce.duckdb")]
    GH["GitHub & GHCR\n(CI tests + Container Registry)"]

    OL["OpenLineage / Marquez\n(planned)"]
    PROM["Prometheus / Grafana\n(planned)"]

    DE -->|"Configures rules, runs checks,\nacknowledges/resolves alerts (HTTP)"| DG
    DA -->|"Inspects quality, freshness,\nschema & volume (HTTP)"| DG
    DO -->|"Reviews overview KPIs (HTTP)"| DG

    GEN -->|"Writes CSV batches"| AF
    AF -->|"Writes raw/staging/analytics"| DUCK
    DG -->|"Reads tables & metadata\n(read_only=True)"| DUCK
    DG -->|"Polls DAGs, runs & tasks\n(GET /api/v2/*)"| AF
    GH -->|"Runs CI & publishes images"| DG

    DG -.->|"Lineage events (planned)"| OL
    DG -.->|"Metrics scrape (planned)"| PROM

    style OL stroke-dasharray: 5 5
    style PROM stroke-dasharray: 5 5
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| Data Engineer / Analyst / Owner | Primary human actors consuming the web dashboard | Web Browser | `docs/requirements.md` |
| DataGuard Platform | Validates datasets, tracks freshness/volume/schema, syncs Airflow runs, manages alerts | Next.js 16, FastAPI, PostgreSQL 16 | `docker-compose.yml` |
| E-Commerce Data Generator | Produces deterministic CSV batches (`clean`, `dirty`, `schema_drift`, `volume_drop`, `late`) | Python 3.12 | `pipelines/generator/generate.py` |
| Apache Airflow 3 | Schedules and executes the 3-DAG e-commerce pipeline | Apache Airflow 3.3.1 (LocalExecutor) | `airflow/dags/` |
| DuckDB Warehouse | Stores `raw`, `staging`, and `analytics` schemas in one file | DuckDB (`>=1.1,<2.0`) | `pipelines/etl/warehouse.py` |
| GitHub & GHCR | Runs automated tests/builds on PRs and publishes Docker images on `main` | GitHub Actions, GHCR | `.github/workflows/ci.yml`, `.github/workflows/cd.yml` |

### How they communicate
- **Users → DataGuard:** Synchronous HTTP/JSON via the browser (`http://localhost:3000` → `http://localhost:8000`). No authentication in the MVP.
- **DataGuard → DuckDB:** In-process file access (`duckdb.connect(..., read_only=True)`) over a shared Docker volume.
- **DataGuard → Airflow:** Synchronous REST over HTTP (`POST /auth/token` for Bearer JWT, then read-only `GET /api/v2/*`).
- **Airflow → DuckDB:** Direct write access serialized by Airflow's 1-slot `warehouse` pool.

### Data flow
1. The generator writes CSV batches to `/data/landing`.
2. Airflow ingests CSVs into `raw.*` and transforms them into `staging.*` and `analytics.*` in DuckDB.
3. Users trigger checks or Airflow syncs from the DataGuard dashboard.
4. DataGuard reads DuckDB and Airflow, persists check results and alerts in PostgreSQL, and renders them in the UI.

### Why it is designed this way
Keeping DataGuard strictly read-only toward both DuckDB and Airflow guarantees that a bug in monitoring can never corrupt business data or alter pipeline schedules ([ADR 0006](../adr/0006-duckdb-warehouse-layers.md), [ADR 0011](../adr/0011-read-only-airflow-rest-integration.md)).

### Known limitations
- No user authentication or RBAC in the MVP (`actor` is a plain string).
- Alerting is in-app only; email/Slack/webhook notifications are postponed.
- Checks are triggered via API/UI rather than an internal background scheduler.

### Source of truth
`docs/requirements.md`, `docker-compose.yml`, `airflow/dags/`, `pipelines/generator/generate.py`, `.github/workflows/ci.yml`, `.github/workflows/cd.yml`.

---

## Diagram 2: High-Level Architecture

### Purpose
Groups DataGuard into four horizontal architectural layers (Presentation, Application, Orchestration, and Storage) to clarify responsibilities and dependency direction.

### Diagram

```mermaid
flowchart TB
    subgraph Presentation["Presentation Layer"]
        UI["Next.js 16 Dashboard\n(7 pages, shadcn/ui, Recharts,\nLight/Dark theme)"]
    end

    subgraph Application["Application Layer (FastAPI Modular Monolith)"]
        API["REST Routers\n(29 endpoints across 6 routers)"]
        SVC["Services\n(monitoring_service, alert_service)"]
        ENG["Quality & Observability Engines\n(GX runner, scorer, freshness,\nvolume, schema, Airflow sync)"]
        INT["Integrations\n(duckdb_client, airflow_client)"]
    end

    subgraph Orchestration["Orchestration Layer (Apache Airflow 3)"]
        DAGS["4 DAGs\n(generate -> ingest -> transform + smoke)"]
        ETL["pipelines/ Package\n(generator + RAW/STAGING/ANALYTICS SQL)"]
    end

    subgraph Storage["Storage Layer"]
        PG_DG[("PostgreSQL: dataguard DB\n(15 platform tables)")]
        PG_AF[("PostgreSQL: airflow DB\n(Airflow metadata)")]
        DUCK[("DuckDB File\n(raw / staging / analytics)")]
        LAND[("Landing Zone\n(data/landing CSVs)")]
    end

    UI -->|"HTTP JSON"| API
    API --> SVC
    SVC --> ENG
    ENG --> INT
    SVC --> PG_DG
    ENG --> PG_DG
    INT -->|"read_only=True"| DUCK
    INT -->|"REST GET /api/v2/*"| DAGS

    DAGS --> ETL
    DAGS --> PG_AF
    ETL --> LAND
    ETL -->|"write (pool=warehouse)"| DUCK
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| Next.js Dashboard | Interactive web UI for all 6 functional areas | Next.js 16.4.5, React 19.3, Tailwind v4 | `frontend/src/app/` |
| FastAPI Application | REST API, validation, observability, and alerting | FastAPI, Pydantic v2, SQLAlchemy 2 | `backend/app/main.py` |
| Apache Airflow 3 | DAG scheduling, task execution, and retries | Airflow 3.3.1 (LocalExecutor) | `airflow/dags/` |
| `pipelines/` Package | Pure Python/SQL data generation and DuckDB ETL | Python 3.12, DuckDB | `pipelines/` |
| PostgreSQL 16 | Separate `dataguard` and `airflow` databases | PostgreSQL 16 | `docker/postgres/init/01-create-airflow-db.sh` |
| DuckDB + Landing Zone | Analytical warehouse file and immutable CSV history | DuckDB, host bind mount | `docker-compose.yml` |

### How they communicate
- **Presentation → Application:** Browser `fetch` via centralized `frontend/src/lib/api.ts` using `NEXT_PUBLIC_API_URL`.
- **Application → Storage:** SQLAlchemy 2 (`psycopg` v3) to PostgreSQL; `duckdb.connect(read_only=True)` to DuckDB.
- **Orchestration → Storage:** `psycopg2` to Airflow's PostgreSQL DB; `duckdb.connect(read_only=False)` to DuckDB.

### Data flow
1. Requests flow downward from UI → Routers → Services → Engines/Integrations → Storage.
2. Pipeline data flows from Landing CSVs → Airflow/ETL → DuckDB, which the Application layer then reads.

### Why it is designed this way
Separating the Presentation, Application, Orchestration, and Storage layers allows each tier to be tested independently (172 pytest tests + `npm run build`) and swapped later without rewriting the others ([ADR 0002](../adr/0002-technology-stack.md), [ADR 0007](../adr/0007-backend-modular-monolith.md)).

### Known limitations
- The `backend/app/repositories/` package is currently an empty placeholder; queries execute directly via SQLAlchemy `Session` inside routers and services (see [design-vs-as-built.md](design-vs-as-built.md)).

### Source of truth
`backend/app/main.py`, `frontend/src/lib/api.ts`, `pipelines/`, `airflow/dags/`, `docker-compose.yml`.

---

## Diagram 3: Container Diagram (C4 Level 2)

### Purpose
Shows every runtime container defined in `docker-compose.yml`, its exposed host ports, shared volumes, and startup dependencies.

### Diagram

```mermaid
flowchart TB
    Browser["User Browser"]

    subgraph ComposeNet["Docker Compose Default Network"]
        FE["frontend\nNext.js 16 (node:24-alpine)\n127.0.0.1:3000 -> 3000"]
        BE["backend\nFastAPI + Uvicorn (python:3.12-slim)\n127.0.0.1:8000 -> 8000"]
        PG[("postgres\nPostgreSQL 16\n127.0.0.1:5433 -> 5432")]

        AF_INIT["airflow-init (one-shot)\ndataguard-airflow:3.3.1\nDB migrate + admin user + warehouse pool"]
        AF_API["airflow-api-server\ndataguard-airflow:3.3.1\n127.0.0.1:8081 -> 8080"]
        AF_SCH["airflow-scheduler\ndataguard-airflow:3.3.1\nLocalExecutor (health :8974)"]
        AF_DAG["airflow-dag-processor\ndataguard-airflow:3.3.1\nParses /opt/airflow/dags"]

        VOL_PG[("Named Vol: pgdata")]
        VOL_WH[("Named Vol: warehouse\n/data/warehouse")]
        VOL_LOG[("Named Vol: airflow-logs")]
        BIND_LAND[("Host Bind: ./data/landing\n/data/landing")]
    end

    Browser -->|"HTTP :3000"| FE
    Browser -->|"HTTP :8000 (CORS)"| BE
    Browser -->|"HTTP :8081"| AF_API

    FE -.->|"depends_on: healthy"| BE
    BE -->|"SQL (psycopg)"| PG
    BE -->|"read_only=True"| VOL_WH
    BE -->|"HTTP :8080/api/v2"| AF_API

    PG --> VOL_PG
    AF_INIT -->|"migrate"| PG
    AF_API & AF_SCH & AF_DAG -->|"depends_on: completed"| AF_INIT
    AF_API & AF_SCH & AF_DAG -->|"SQL (psycopg2)"| PG
    AF_API & AF_SCH & AF_DAG --> VOL_LOG
    AF_SCH -->|"write (pool=warehouse)"| VOL_WH
    AF_SCH --> BIND_LAND
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `postgres` | Hosts `dataguard` and `airflow` databases | `postgres:16` | `docker-compose.yml` (L34–55) |
| `backend` | FastAPI API, quality engine, observability, alerting | `python:3.12-slim` + Uvicorn | `backend/Dockerfile`, `docker-compose.yml` (L57–87) |
| `frontend` | Next.js 16 dashboard (`npm run dev`) | `node:24-alpine` | `frontend/Dockerfile`, `docker-compose.yml` (L89–113) |
| `airflow-init` | One-shot DB migration, admin user creation, `warehouse` pool (`1` slot) | `dataguard-airflow:3.3.1` | `docker/airflow/Dockerfile`, `docker-compose.yml` (L115–136) |
| `airflow-api-server` | Airflow 3 web UI and `/api/v2` + `/execution/` API | `dataguard-airflow:3.3.1` | `docker-compose.yml` (L138–150) |
| `airflow-scheduler` | Schedules and executes tasks via `LocalExecutor` | `dataguard-airflow:3.3.1` | `docker-compose.yml` (L152–162) |
| `airflow-dag-processor` | Parses DAG files from `./airflow/dags` | `dataguard-airflow:3.3.1` | `docker-compose.yml` (L164–174) |

### How they communicate
- All 7 services share Docker Compose's bridge network and resolve each other by service name (`postgres`, `backend`, `airflow-api-server`).
- Host ports are bound strictly to `127.0.0.1` so local services are not exposed on LAN interfaces.
- `warehouse` volume permissions are aligned (`uid 50000`, group `0`, mode `775`) in both `backend/Dockerfile` and `docker/airflow/Dockerfile` so `appuser` in `backend` can read files written by `airflow`.

### Data flow
1. `postgres` starts and runs `01-create-airflow-db.sh` on first boot.
2. `airflow-init` runs migrations and creates the `warehouse` pool; then the 3 Airflow daemons start.
3. `backend` starts once `postgres` is healthy; `frontend` starts once `backend` is healthy.

### Why it is designed this way
Airflow 3 requires separate `api-server`, `scheduler`, and `dag-processor` processes; `build:` is placed only on `airflow-init` so Docker Compose Bake builds `dataguard-airflow:3.3.1` once instead of colliding across 4 parallel builds ([ADR 0004](../adr/0004-airflow-localexecutor.md)).

### Known limitations
- No Airflow `triggerer` service (deferrable operators are unused; the Airflow Home UI shows a red Triggerer badge, which is expected).
- `frontend` runs `npm run dev` inside Docker for live reload rather than a production `next start` build.

### Source of truth
`docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker/airflow/Dockerfile`, `docker/postgres/init/01-create-airflow-db.sh`.

---

## Diagram 4: Component Diagram (C4 Level 3 – Backend)

### Purpose
Breaks down `backend/app/` into its actual Python packages and modules, showing how HTTP requests flow through routers, services, quality/observability engines, integrations, and SQLAlchemy models.

### Diagram

```mermaid
flowchart TB
    MAIN["main.py\n(FastAPI app + CORS)"]

    subgraph Routers["app/api/ (6 Routers)"]
        R_H["health.py"]
        R_DS["datasets.py"]
        R_QA["quality.py"]
        R_PL["pipelines.py"]
        R_AL["alerts.py"]
        R_DB["dashboard.py"]
    end

    SCH["app/schemas/\n(Pydantic v2 I/O models)"]

    subgraph Services["app/services/"]
        S_MON["monitoring_service.py\n(run_dataset_checks,\nsync_and_alert_pipelines)"]
        S_ALT["alert_service.py\n(raise_or_update,\nacknowledge, resolve)"]
    end

    subgraph Quality["app/quality/"]
        Q_SVC["service.py"]
        Q_RUN["runner.py\n(GX + DuckDB SQL)"]
        Q_SCR["scoring.py\n(4D weights)"]
    end

    subgraph Obs["app/observability/"]
        O_FR["freshness.py"]
        O_VL["volume.py"]
        O_SC["schema_tracker.py"]
        O_AF["airflow_sync.py"]
    end

    subgraph Integrations["app/integrations/"]
        I_DUCK["duckdb_client.py\n(read_only + lock retry)"]
        I_AF["airflow_client.py\n(httpx + JWT)"]
    end

    subgraph DataLayer["app/db/ & app/models/"]
        DB_SESS["session.py\n(get_db)"]
        MODELS["models/\n(15 ORM models + enums.py)"]
    end

    MAIN --> R_H & R_DS & R_QA & R_PL & R_AL & R_DB
    R_DS & R_QA & R_PL & R_AL & R_DB --> SCH
    R_DS & R_PL --> S_MON
    R_QA --> Q_SVC
    R_AL --> S_ALT
    R_H & R_DB --> DB_SESS

    S_MON --> Q_SVC & O_FR & O_VL & O_SC & O_AF & S_ALT
    Q_SVC --> Q_RUN & Q_SCR & I_DUCK
    O_FR & O_VL & O_SC --> I_DUCK
    O_AF --> I_AF

    Q_SVC & O_FR & O_VL & O_SC & O_AF & S_ALT --> MODELS
    MODELS --> DB_SESS
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `main.py` | Creates FastAPI app, configures CORS, includes 6 routers | FastAPI, CORSMiddleware | `backend/app/main.py` |
| `app/api/` | HTTP routing, query/body validation, HTTP error mapping | FastAPI `APIRouter` | `backend/app/api/*.py` |
| `app/schemas/` | Request/response serialization with `from_attributes=True` | Pydantic v2 | `backend/app/schemas/*.py` |
| `app/services/` | Cross-detector orchestration and deduplicated alert lifecycle | Python, SQLAlchemy | `backend/app/services/monitoring_service.py`, `alert_service.py` |
| `app/quality/` | GX/SQL rule execution, 4D scoring, validation run persistence | Great Expectations, DuckDB | `backend/app/quality/runner.py`, `scoring.py`, `service.py` |
| `app/observability/` | Freshness, volume, schema drift, and Airflow sync | DuckDB, httpx, SQLAlchemy | `backend/app/observability/*.py` |
| `app/integrations/` | Read-only DuckDB connector and Airflow REST client | DuckDB, httpx | `backend/app/integrations/duckdb_client.py`, `airflow_client.py` |
| `app/db/` & `app/models/` | Engine/session factory, `Base`, `in_enum`, 15 ORM models | SQLAlchemy 2, psycopg 3 | `backend/app/db/`, `backend/app/models/` |

### How they communicate
- FastAPI injects a per-request SQLAlchemy `Session` via `Depends(get_db)` (`backend/app/db/session.py`), always closed in `finally`.
- Settings are loaded once via `@lru_cache def get_settings()` (`backend/app/core/config.py`).

### Data flow
1. HTTP request enters `main.py` → matched router validates payload via `app/schemas/`.
2. Router calls either `monitoring_service`, `quality.service`, `alert_service`, or queries `models/` directly.
3. Quality/observability engines call `duckdb_client` or `airflow_client`, persist results to PostgreSQL, and return ORM objects serialized back through `app/schemas/`.

### Why it is designed this way
A modular monolith gives clear domain boundaries (`quality/`, `observability/`, `services/`, `integrations/`) without microservice network overhead or distributed transactions ([ADR 0007](../adr/0007-backend-modular-monolith.md)).

### Known limitations
- `backend/app/repositories/` is an empty package; if query logic grows complex, introducing explicit repository classes is straightforward.
- `GET /api/dashboard/overview` runs per-dataset scalar subqueries in a loop; acceptable for dozens of datasets, would need a single window-function SQL query at large scale.

### Source of truth
`backend/app/main.py`, `backend/app/api/`, `backend/app/schemas/`, `backend/app/services/`, `backend/app/quality/`, `backend/app/observability/`, `backend/app/integrations/`, `backend/app/db/`, `backend/app/models/`.

---

## How to Explain This in an Interview

- **Zoom in cleanly:** Walk from C4 L1 (actors & boundaries) → L2 (7 Docker containers & shared `warehouse` volume) → L3 (FastAPI routers, services, engines, integrations).
- **Explain the `warehouse` volume permissions:** Both `backend/Dockerfile` and `docker/airflow/Dockerfile` pre-create `/data/warehouse` with `uid 50000` and mode `775` so whichever container initializes the Docker volume first, Airflow can write and `appuser` in the backend can read.
- **Be honest about modular-monolith pragmatism:** Mention that `repositories/` was planned as a separate layer, but SQLAlchemy 2 queries stayed clean enough inside services/routers for the MVP—and explain when you would extract repositories.
