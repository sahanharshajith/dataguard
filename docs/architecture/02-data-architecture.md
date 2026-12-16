# 02 – Data Architecture (Diagrams 5–8)

This document explains how data moves through DataGuard from external entities down to the three-layer DuckDB warehouse (`raw` → `staging` → `analytics`) and the 3-DAG Apache Airflow pipeline.

---

## Diagram 5: Data Flow Diagram – Level 0 (Context DFD)

### Purpose
Treats the entire DataGuard platform as a single process (`P0`) to show every data flow entering and leaving the system boundary.

### Diagram

```mermaid
flowchart LR
    EXT_ENG["Data Engineer / Analyst / Owner"]
    EXT_SRC["E-Commerce Batch Generator"]
    EXT_AF["Apache Airflow 3"]

    P0(("0. DataGuard Platform\n(Validate, Observe, Alert)"))

    EXT_ENG -->|"Dataset registration, rules,\nthresholds, check triggers,\nalert ack/resolve"| P0
    P0 -->|"Quality scores, freshness,\nvolume, schema drift,\npipeline status, alerts"| EXT_ENG

    EXT_SRC -->|"CSV batches + batch.json\n(via Airflow into DuckDB)"| EXT_AF
    EXT_AF -->|"Warehouse tables (DuckDB)\n+ DAG/run/task JSON (REST)"| P0
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| Data Engineer / Analyst / Owner | Configures datasets/rules and reviews health & alerts | Browser | `frontend/src/app/` |
| DataGuard Platform (`P0`) | Runs checks, computes scores, tracks drift, manages alerts | FastAPI + PostgreSQL + Next.js | `backend/app/`, `frontend/src/` |
| E-Commerce Batch Generator | Produces 5 deterministic test scenarios | Python 3.12 | `pipelines/generator/generate.py` |
| Apache Airflow 3 | Loads CSVs into DuckDB and exposes run metadata via REST | Airflow 3.3.1 | `airflow/dags/` |

### How they communicate
- Human inputs/outputs flow over HTTP/JSON via the Next.js UI (`:3000`) and FastAPI (`:8000`).
- Warehouse data flows via shared Docker volume (`/data/warehouse/ecommerce.duckdb`); pipeline metadata flows via HTTP REST (`GET /api/v2/*`).

### Data flow
1. Users configure datasets, monitoring thresholds, and quality rules.
2. Source CSVs are loaded by Airflow into DuckDB.
3. DataGuard reads DuckDB tables and Airflow REST endpoints, then surfaces scores, drift, and alerts back to users.

### Why it is designed this way
A Level 0 DFD gives stakeholders and interviewers an immediate view of DataGuard's inputs and outputs without implementation clutter.

### Known limitations
- DataGuard does not push alerts externally (no email/Slack/webhooks in MVP); users pull status from the dashboard or API.

### Source of truth
`docs/requirements.md`, `backend/app/api/`, `airflow/dags/`, `pipelines/generator/generate.py`.

---

## Diagram 6: Data Flow Diagram – Level 1

### Purpose
Decomposes `P0` into its core sub-processes (`P1`–`P6`) and data stores (`D1`–`D4`), showing exactly which process reads and writes which store.

### Diagram

```mermaid
flowchart TB
    USER["User (Dashboard / API)"]

    P1(("1. Dataset & Rule\nManagement"))
    P2(("2. Data Quality\nValidation"))
    P3(("3. Observability\nChecks\n(Freshness/Volume/Schema)"))
    P4(("4. Airflow Pipeline\nSync"))
    P5(("5. Alert\nDeduplication &\nLifecycle"))
    P6(("6. Dashboard\nAggregation"))

    D1[("D1: PostgreSQL\ndatasets, config,\nquality_rules")]
    D2[("D2: PostgreSQL\nruns, results, checks,\nschemas, pipelines")]
    D3[("D3: PostgreSQL\nalerts, alert_events")]
    D4[("D4: DuckDB\nraw / staging / analytics")]
    AF["External: Airflow\nREST API (/api/v2)"]

    USER -->|"CRUD"| P1
    P1 <--> D1

    USER -->|"POST /check or /validate"| P2 & P3
    D1 -->|"rules & config"| P2 & P3
    D4 -->|"read_only=True"| P2 & P3
    P2 -->|"runs & results"| D2
    P3 -->|"freshness, volume, schema"| D2

    USER -->|"POST /pipelines/sync"| P4
    AF -->|"GET dags/runs/tasks"| P4
    P4 -->|"upserts"| D2

    P2 & P3 & P4 -->|"failures / recoveries"| P5
    P5 <--> D3
    USER -->|"ack / resolve"| P5

    D1 & D2 & D3 --> P6
    P6 -->|"overview KPIs & tables"| USER
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `P1` Dataset & Rule Management | CRUD for datasets, monitoring config, and quality rules | FastAPI + SQLAlchemy | `backend/app/api/datasets.py`, `quality.py` |
| `P2` Data Quality Validation | Executes GX/SQL rules and computes 4D quality scores | Great Expectations, DuckDB | `backend/app/quality/service.py`, `runner.py`, `scoring.py` |
| `P3` Observability Checks | Runs freshness, volume, and schema drift checks | DuckDB + SQLAlchemy | `backend/app/observability/freshness.py`, `volume.py`, `schema_tracker.py` |
| `P4` Airflow Pipeline Sync | Pulls DAGs, runs, and task instances from Airflow | httpx + SQLAlchemy | `backend/app/observability/airflow_sync.py` |
| `P5` Alert Deduplication & Lifecycle | Opens, increments, acknowledges, and resolves alerts | SQLAlchemy + PG index | `backend/app/services/alert_service.py`, `monitoring_service.py` |
| `P6` Dashboard Aggregation | Aggregates KPIs for the Overview page | FastAPI + SQLAlchemy | `backend/app/api/dashboard.py` |

### How they communicate
- All sub-processes run inside the FastAPI process and share a single PostgreSQL `Session` per HTTP request.
- `D4` (DuckDB) is strictly read-only; `D1`–`D3` are tables inside the `dataguard` PostgreSQL database.

### Data flow
1. `P1` stores dataset definitions, thresholds, and quality rules in `D1`.
2. `P2` and `P3` read `D1` + `D4`, write check history to `D2`, and send failures/recoveries to `P5`.
3. `P4` reads Airflow REST API, upserts pipeline history into `D2`, and notifies `P5` of failed/recovered DAG runs.
4. `P5` maintains deduplicated incidents in `D3`; `P6` reads `D1`–`D3` to serve the dashboard.

### Why it is designed this way
Keeping configuration (`D1`), check history (`D2`), and alerts (`D3`) inside one PostgreSQL database enables transactional commits and foreign-key cascades (`ON DELETE CASCADE`) without distributed coordination.

### Known limitations
- `P2`, `P3`, and `P4` run synchronously within HTTP request handlers; very large tables would benefit from background workers.

### Source of truth
`backend/app/api/`, `backend/app/services/`, `backend/app/quality/`, `backend/app/observability/`.

---

## Diagram 7: ETL / ELT Pipeline Architecture

### Purpose
Shows how synthetic e-commerce data is generated into landing CSVs and moved through the 3 chained Airflow DAGs into the single DuckDB warehouse file.

### Diagram

```mermaid
flowchart LR
    subgraph Landing["Host Bind: ./data/landing (/data/landing)"]
        CSV["<date>_<scenario>/\ncustomers.csv, products.csv,\norders.csv, order_items.csv,\npayments.csv, batch.json"]
    end

    subgraph DAG1["DAG 1: ecommerce_generate_batch"]
        T1A["generate\n(params: scenario, as_of)"]
        T1B["trigger_ingestion\n(TriggerDagRunOperator)"]
        T1A --> T1B
    end

    subgraph DAG2["DAG 2: ecommerce_ingestion"]
        T2A["load_raw\n(pool: warehouse)"]
        T2B["trigger_transform\n(TriggerDagRunOperator)"]
        T2A --> T2B
    end

    subgraph DAG3["DAG 3: ecommerce_transform"]
        T3A["staging\n(pool: warehouse)"]
        T3B["analytics\n(pool: warehouse)"]
        T3A --> T3B
    end

    POOL[["Airflow Pool: warehouse\n(1 slot = single DuckDB writer)"]]
    DUCK[("DuckDB\n/data/warehouse/ecommerce.duckdb")]

    T1A -->|"generate_batch()"| CSV
    T1B -.->|"conf: {batch_id}"| T2A
    CSV -->|"read_csv(all_varchar=true)"| T2A
    T2B -.->|"triggers"| T3A

    T2A & T3A & T3B -.->|"acquires slot"| POOL
    T2A -->|"raw.*"| DUCK
    T3A -->|"staging.*"| DUCK
    T3B -->|"analytics.*"| DUCK
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `ecommerce_generate_batch` | Generates 1 of 5 scenarios (`clean`, `dirty`, `schema_drift`, `volume_drop`, `late`) and triggers ingestion | Airflow 3 TaskFlow + `TriggerDagRunOperator` | `airflow/dags/ecommerce_generate_batch.py` |
| `ecommerce_ingestion` | Loads landing CSVs into `raw.*` in one DuckDB transaction and triggers transform | Airflow 3 TaskFlow + `pipelines.etl.raw` | `airflow/dags/ecommerce_ingestion.py`, `pipelines/etl/raw.py` |
| `ecommerce_transform` | Runs SQL files for `staging.*` then `analytics.*` | Airflow 3 TaskFlow + `pipelines.etl` | `airflow/dags/ecommerce_transform.py`, `pipelines/etl/staging.py`, `analytics.py` |
| `warehouse` Pool | Serializes all DuckDB write tasks to 1 concurrent slot | Airflow Pool (`airflow pools set warehouse 1`) | `docker-compose.yml` (L124) |
| Landing Zone | Immutable per-batch CSVs + `batch.json` ground-truth manifest | Host bind mount `./data/landing` | `pipelines/generator/generate.py` |

### How they communicate
- DAG 1 passes `batch_id` to DAG 2 via XCom templating (`conf={"batch_id": "{{ ti.xcom_pull(task_ids='generate') }}"}`), with `wait_for_completion=False`.
- All 3 DAGs have `schedule=None`, `max_active_runs=1`, `is_paused_upon_creation=False`, and `retries=1` (`retry_delay=10s`).

### Data flow
1. User triggers `ecommerce_generate_batch` in Airflow UI with a `scenario` (and optional ISO `as_of` date).
2. `generate` writes 5 CSVs + `batch.json` to `/data/landing/<date>_<scenario>/` and triggers `ecommerce_ingestion`.
3. `load_raw` acquires the `warehouse` pool slot, replaces `raw.*` atomically (`BEGIN`/`COMMIT`), and triggers `ecommerce_transform`.
4. `staging` builds `staging.*`, then `analytics` builds `analytics.*` in dependency order.

### Why it is designed this way
Splitting the pipeline into 3 small DAGs lets you re-run ingestion or transformation independently (e.g., reloading an existing `batch_id`), while keeping business logic in `pipelines/` lets pytest test all ETL layers in-memory without Airflow ([ADR 0006](../adr/0006-duckdb-warehouse-layers.md)).

### Known limitations
- `TriggerDagRunOperator` uses `wait_for_completion=False`, so DAG 1 turns green before DAG 2/3 finish.
- Because `raw.*` replaces the previous batch, DuckDB holds only the latest batch; historical batches live in `data/landing/`.

### Source of truth
`airflow/dags/ecommerce_generate_batch.py`, `airflow/dags/ecommerce_ingestion.py`, `airflow/dags/ecommerce_transform.py`, `pipelines/etl/raw.py`, `pipelines/etl/staging.py`, `pipelines/etl/analytics.py`, `docker-compose.yml`.

---

## Diagram 8: RAW – STAGING – ANALYTICS Warehouse Layers

### Purpose
Details the 14 DuckDB tables across the three medallion schemas, their metadata columns, load/replace semantics, and SQL transformations.

### Diagram

```mermaid
flowchart LR
    subgraph RAW["Schema: raw (5 tables - all VARCHAR + _batch_id, _loaded_at)"]
        R_C["raw.customers"]
        R_P["raw.products"]
        R_O["raw.orders\n(keeps dupes, bad text,\n& extra coupon_code)"]
        R_OI["raw.order_items"]
        R_PM["raw.payments"]
    end

    subgraph STAGING["Schema: staging (5 tables - TRY_CAST, TRIM/LOWER/UPPER, deduped)"]
        S_C["staging.customers"]
        S_P["staging.products"]
        S_O["staging.orders\n(QUALIFY ROW_NUMBER\nPARTITION BY order_id)"]
        S_OI["staging.order_items"]
        S_PM["staging.payments"]
    end

    subgraph ANALYTICS["Schema: analytics (4 tables - business-ready)"]
        A_FO["analytics.fct_orders\n(with is_valid flag)"]
        A_DC["analytics.dim_customers"]
        A_DP["analytics.dim_products"]
        A_DS["analytics.daily_sales"]
    end

    R_C -->|"customers.sql"| S_C
    R_P -->|"products.sql"| S_P
    R_O -->|"orders.sql"| S_O
    R_OI -->|"order_items.sql"| S_OI
    R_PM -->|"payments.sql"| S_PM

    S_O & S_C & S_OI & S_PM -->|"fct_orders.sql"| A_FO
    S_C & A_FO -->|"dim_customers.sql"| A_DC
    S_P & S_OI & A_FO -->|"dim_products.sql"| A_DP
    A_FO -->|"daily_sales.sql"| A_DS
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `raw.*` (5 tables) | Exact text copy (`all_varchar=true`) + `_batch_id`, `_loaded_at`; atomic `CREATE OR REPLACE TABLE` inside `BEGIN`/`COMMIT` | DuckDB SQL | `pipelines/etl/raw.py` |
| `staging.*` (5 tables) | `TRY_CAST` types, trims/cases text, deduplicates `orders` via `QUALIFY ROW_NUMBER()`, keeps invalid rows, drops unexpected columns | DuckDB SQL | `pipelines/etl/staging.py`, `pipelines/etl/sql/staging/*.sql` |
| `analytics.*` (4 tables) | Builds `fct_orders` (with `is_valid` boolean), then `dim_customers`, `dim_products`, `daily_sales` in dependency order | DuckDB SQL | `pipelines/etl/analytics.py`, `pipelines/etl/sql/analytics/*.sql` |

### How they communicate
- All transformations run inside the same DuckDB connection (`ecommerce.duckdb`), reading from the upstream schema and replacing tables (`DROP TABLE IF EXISTS ...; CREATE TABLE ... AS SELECT ...`).
- Every table across all 3 schemas carries `_batch_id` (`VARCHAR`) and `_loaded_at` (`TIMESTAMP` UTC) for lineage and freshness checks.

### Data flow
1. `load_batch_to_raw()` loads all 5 CSVs as `VARCHAR` so bad dates/numbers never abort ingestion; `late` scenario stamps `_loaded_at` from `batch.json` (~3 days in the past).
2. `build_staging()` executes 5 SQL files: converts types with `TRY_CAST` (unparseable values become `NULL`), standardizes text, deduplicates `orders` (5,025 → 5,000 in `dirty`), and ignores unexpected columns like `coupon_code` in `schema_drift`.
3. `build_analytics()` executes 4 SQL files in strict order: `fct_orders` flags invalid orders (`is_valid = FALSE` for 155 rows in `dirty`), and `dim_customers`/`dim_products`/`daily_sales` aggregate only valid orders.

### Why it is designed this way
Preserving bad values in `raw` and flagging (rather than silently dropping) invalid rows in `staging`/`analytics` ensures DataGuard's quality rules, schema tracker, volume detector, and freshness detector have real signals to catch ([ADR 0006](../adr/0006-duckdb-warehouse-layers.md)).

### Known limitations
- `staging` and `analytics` SQL scripts use `DROP TABLE IF EXISTS` + `CREATE TABLE` per table without wrapping all 5/4 tables in a single multi-table transaction (unlike `raw.py`, which wraps all 5 tables in `BEGIN`/`COMMIT`).

### Source of truth
`pipelines/etl/raw.py`, `pipelines/etl/staging.py`, `pipelines/etl/analytics.py`, `pipelines/etl/sql/staging/*.sql`, `pipelines/etl/sql/analytics/*.sql`, `docs/pipelines.md`.

---

## How to Explain This in an Interview

- **Explain why RAW loads everything as `VARCHAR`:** "If the loader casts types on ingest, one bad date string crashes the whole pipeline. Loading as text in `raw`, using `TRY_CAST` in `staging`, and flagging `is_valid` in `analytics` keeps the pipeline resilient while letting DataGuard surface the exact bad rows."
- **Highlight the 5 planted scenarios:** `clean` (control), `dirty` (155 invalid orders + 25 dupes), `schema_drift` (`coupon_code` in `raw.orders`), `volume_drop` (600 vs 5,000 rows), and `late` (`_loaded_at` 3 days old) — each maps directly to a specific DataGuard detector.
- **Explain the `warehouse` pool:** "DuckDB only allows one writer at a time, so putting `load_raw`, `staging`, and `analytics` in a 1-slot Airflow pool prevents write-lock collisions."
