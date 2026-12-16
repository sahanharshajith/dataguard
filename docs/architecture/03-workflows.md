# 03 – Core Workflows (Diagrams 9–14)

This document traces the runtime behavior of all six operational workflows: data quality validation, Airflow orchestration & sync, freshness monitoring, schema change detection, volume anomaly detection, and alert deduplication & lifecycle.

---

## Diagram 9: Data Quality Validation Workflow

### Purpose
Traces a validation request from FastAPI through rule loading, read-only DuckDB access (with lock retry), Great Expectations / SQL execution, 4-dimension scoring, PostgreSQL persistence, and alert emission.

### Diagram

```mermaid
sequenceDiagram
    autonumber
    participant UI as Next.js / Client
    participant API as FastAPI Router
    participant MON as monitoring_service
    participant QSVC as quality/service.py
    participant DUCK as duckdb_client.py
    participant RUN as quality/runner.py
    participant SCR as quality/scoring.py
    participant ALT as alert_service.py
    participant PG as PostgreSQL

    UI->>API: POST /api/datasets/{id}/check (or /api/quality/datasets/{id}/validate)
    API->>MON: run_dataset_checks(db, dataset)
    MON->>QSVC: run_dataset_validation(db, dataset)
    QSVC->>PG: SELECT enabled QualityRule rows
    QSVC->>PG: INSERT QualityValidationRun (status='running')
    QSVC->>DUCK: open_warehouse(read_only=True, retries=3)
    alt DuckDB locked or missing
        DUCK-->>QSVC: raise WarehouseLockedError / WarehouseUnavailableError
        QSVC->>PG: UPDATE run (status='failed', error_message)
    else DuckDB opened
        QSVC->>DUCK: read_table_df(con, schema, table)
        QSVC->>RUN: execute_rules(rules, con, df, schema, table)
        Note over RUN: 6 rule types -> GX ephemeral context<br/>referential_integrity & custom_sql -> DuckDB SQL<br/>per-rule exceptions -> status='error'
        RUN-->>QSVC: list[RuleExecutionResult] (JSONB-safe details)
        QSVC->>PG: INSERT QualityRuleResult rows
        QSVC->>SCR: compute_scores(rules, results, weights)
        SCR-->>QSVC: QualityScores (overall + 4 dimensions)
        QSVC->>PG: UPDATE run (status='succeeded', scores, counts)
    end
    MON->>ALT: Failed/error rules -> raise_or_update_alert("quality:{ds}:{rule}")<br/>Passed rules -> resolve_by_dedup_key(...)
    ALT->>PG: Upsert Alert + INSERT AlertEvent
    MON-->>API: DatasetCheckSummaryOut
    API-->>UI: 200 OK JSON
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `datasets.py` / `quality.py` | Accepts `POST /check` or `POST /validate` | FastAPI | `backend/app/api/datasets.py`, `backend/app/api/quality.py` |
| `monitoring_service.py` | Runs validation + observability checks and emits alerts | Python | `backend/app/services/monitoring_service.py` |
| `quality/service.py` | Manages `QualityValidationRun` lifecycle and DB commits | SQLAlchemy | `backend/app/quality/service.py` |
| `duckdb_client.py` | Opens DuckDB `read_only=True` with lock retry | DuckDB | `backend/app/integrations/duckdb_client.py` |
| `quality/runner.py` | Executes GX expectations & DuckDB SQL; sanitizes `details` for JSONB | Great Expectations, Pandas | `backend/app/quality/runner.py` |
| `quality/scoring.py` | Computes 4 dimension scores + weighted `quality_score` | Python `Decimal` | `backend/app/quality/scoring.py` |

### How they communicate
- Synchronous in-process Python calls inside one FastAPI worker thread; DuckDB is closed cleanly via `@contextmanager` before PostgreSQL commits finish.

### Data flow
1. Load enabled `QualityRule`s and create a `running` `QualityValidationRun`.
2. Open DuckDB read-only (up to 3 attempts on lock error) and load the table into a Pandas DataFrame.
3. Run each rule independently (isolating errors); sanitize pandas `<NA>`/`Decimal`/numpy types via `_to_json_safe()`.
4. Persist `QualityRuleResult`s, compute scores, update the run to `succeeded`, and raise/auto-resolve alerts.

### Why it is designed this way
Sanitizing GX output (`_to_json_safe`) prevents `psycopg` JSONB serialization crashes on `<NA>` values (caught by our Phase 10 integration tests), and catching `WarehouseUnavailableError` ensures a concurrent Airflow write never returns an unhandled 500 error ([ADR 0008](../adr/0008-great-expectations-integration.md), [ADR 0010](../adr/0010-duckdb-readonly-lock-retry.md)).

### Known limitations
- `read_table_df` loads the full table into memory for GX Pandas validation; very large tables would need GX's SQL execution engine or sampling.

### Source of truth
`backend/app/quality/service.py`, `backend/app/quality/runner.py`, `backend/app/quality/scoring.py`, `backend/app/integrations/duckdb_client.py`, `backend/app/services/monitoring_service.py`.

---

## Diagram 10: Airflow DAG & Sync Workflow

### Purpose
Shows how the 4 Airflow DAGs execute and chain together, and how DataGuard pulls their status into PostgreSQL via `POST /api/pipelines/sync`.

### Diagram

```mermaid
flowchart TB
    subgraph Airflow["Apache Airflow 3 (LocalExecutor)"]
        SMOKE["dataguard_smoke_test\n(say_hello >> check_message)"]
        D1["ecommerce_generate_batch\nparams: scenario, as_of\ngenerate >> trigger_ingestion"]
        D2["ecommerce_ingestion\nparams: batch_id\nload_raw [pool=warehouse] >> trigger_transform"]
        D3["ecommerce_transform\nstaging [pool=warehouse] >> analytics [pool=warehouse]"]
        D1 -.->|"TriggerDagRunOperator\n(conf: batch_id)"| D2
        D2 -.->|"TriggerDagRunOperator"| D3
    end

    API_AF["airflow-api-server\nPOST /auth/token\nGET /api/v2/dags, dagRuns, taskInstances"]

    subgraph DataGuard["DataGuard Backend"]
        EP["POST /api/pipelines/sync"]
        SYNC["airflow_sync.py\n_upsert_pipeline / _upsert_run / _upsert_task"]
        ALT["monitoring_service.py\nLatest run failed -> raise alert\nLatest run success -> resolve alert"]
        PG[("PostgreSQL\npipelines, pipeline_runs,\npipeline_tasks, alerts")]
    end

    D1 & D2 & D3 & SMOKE -->|"writes metadata"| API_AF
    EP --> SYNC
    SYNC -->|"Bearer JWT (read-only)"| API_AF
    SYNC -->|"idempotent upsert"| PG
    SYNC --> ALT --> PG
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| 4 Airflow DAGs | Smoke test + 3 chained e-commerce ETL DAGs (`retries=1`, `retry_delay=10s`) | Airflow 3 TaskFlow API | `airflow/dags/*.py` |
| `AirflowClient` | Authenticates via `/auth/token`, auto-refreshes on `401`, calls `GET /api/v2/*` | `httpx.Client` (10s timeout) | `backend/app/integrations/airflow_client.py` |
| `airflow_sync.py` | Upserts `Pipeline`, `PipelineRun`, `PipelineTask`; clamps `try_number >= 1` & `duration >= 0` | SQLAlchemy | `backend/app/observability/airflow_sync.py` |
| `sync_and_alert_pipelines` | Raises `pipeline` alert if latest run is `failed`, auto-resolves if `success` | Python | `backend/app/services/monitoring_service.py` |

### How they communicate
- `AirflowClient` calls `http://airflow-api-server:8080/auth/token` with `AIRFLOW_ADMIN_USER`/`AIRFLOW_ADMIN_PASSWORD`, then uses `Authorization: Bearer <token>` on read-only `GET` endpoints.

### Data flow
1. Airflow executes DAGs and persists state in the `airflow` PostgreSQL database.
2. User clicks **Sync Airflow** (`POST /api/pipelines/sync`).
3. `sync_airflow_pipelines` lists DAGs, fetches up to 25 recent runs per DAG and their task instances, and upserts them into DataGuard's PostgreSQL tables.
4. `sync_and_alert_pipelines` checks each pipeline's latest run and opens/resolves `dedup_key="pipeline:{pipeline.id}"`.

### Why it is designed this way
Polling Airflow's REST API decouples DataGuard from Airflow's internal database schema (which changes between Airflow versions) and enforces strict read-only separation ([ADR 0011](../adr/0011-read-only-airflow-rest-integration.md)).

### Known limitations
- Sync is on-demand (`POST /api/pipelines/sync`) rather than on a background timer.
- If Airflow is unreachable, `POST /api/pipelines/sync` returns HTTP `503`.

### Source of truth
`airflow/dags/`, `backend/app/integrations/airflow_client.py`, `backend/app/observability/airflow_sync.py`, `backend/app/services/monitoring_service.py`, `backend/app/api/pipelines.py`.

---

## Diagram 11: Freshness Monitoring Workflow

### Purpose
Shows how DataGuard measures dataset age from DuckDB and classifies it as `fresh`, `warning`, `stale`, or `unknown`.

### Diagram

```mermaid
flowchart TD
    START["check_dataset_freshness(db, dataset)"]
    CFG["Load config (or defaults):\nexpected=1440m, threshold=2880m,\ntimestamp_column='_loaded_at'"]
    QUERY["DuckDB read_only:\nSELECT MAX(ts_col) FROM schema.table"]
    ERR{"DuckDB error\nor NULL result?"}
    UNK["status = unknown\nlast_data_at = NULL, age_minutes = NULL"]
    AGE["age_minutes = max(0, floor((now - last_data_at) / 60))"]
    D1{"age <= expected?"}
    D2{"age <= threshold?"}
    FRESH["status = fresh\n-> resolve_by_dedup_key('freshness:{id}')"]
    WARN["status = warning\n-> raise MEDIUM alert ('freshness:{id}')"]
    STALE["status = stale\n-> raise HIGH alert ('freshness:{id}')"]
    SAVE["INSERT FreshnessCheck into PostgreSQL"]

    START --> CFG --> QUERY --> ERR
    ERR -->|"Yes"| UNK --> SAVE
    ERR -->|"No"| AGE --> D1
    D1 -->|"Yes"| FRESH --> SAVE
    D1 -->|"No"| D2
    D2 -->|"Yes"| WARN --> SAVE
    D2 -->|"No"| STALE --> SAVE
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `check_dataset_freshness` | Queries `MAX(ts_col)`, normalizes UTC, persists `FreshnessCheck` | DuckDB + SQLAlchemy | `backend/app/observability/freshness.py` |
| `classify_freshness` | Pure threshold classifier (`fresh`/`warning`/`stale`/`unknown`) | Python | `backend/app/observability/freshness.py` |
| `DatasetMonitoringConfig` | Stores per-dataset `expected_refresh_minutes`, `freshness_threshold_minutes`, `timestamp_column` | PostgreSQL | `backend/app/models/dataset.py` |

### How they communicate
- In-process DuckDB query + SQLAlchemy insert into `freshness_checks`, followed by alert emission in `monitoring_service.py`.

### Data flow
1. Read per-dataset freshness thresholds and `timestamp_column` (default `_loaded_at`).
2. Query `MAX(timestamp_column)` in DuckDB and normalize naive timestamps/dates to UTC.
3. Compute `age_minutes` (clamped `>= 0` to satisfy `ck_freshness_checks_age_nonneg`).
4. Persist `FreshnessCheck` with a snapshot of the thresholds in force, then open or resolve `freshness:{dataset_id}` alert.

### Why it is designed this way
Storing `expected_refresh_minutes` and `threshold_minutes` on every `FreshnessCheck` row preserves historical context even if a user later edits the thresholds on `/config`.

### Known limitations
- Relies on a monotonically updated timestamp column (`_loaded_at`); tables without one require configuring `timestamp_column` explicitly.

### Source of truth
`backend/app/observability/freshness.py`, `backend/app/models/observability.py`, `backend/app/services/monitoring_service.py`.

---

## Diagram 12: Schema Change Detection Workflow

### Purpose
Shows how DataGuard snapshots table structure, avoids duplicate snapshots using SHA-256 hashing, detects 5 change types (including a likely-rename heuristic), and raises alerts.

### Diagram

```mermaid
flowchart TD
    START["check_dataset_schema(db, dataset)"]
    DESC["DuckDB read_only:\nDESCRIBE schema.table -> list[ColumnSpec]"]
    FAIL{"DuckDB error\nor empty?"}
    RET0["Return [] (no crash)"]
    HASH["Compute SHA-256 schema_hash\n(sorted by position)"]
    PREV["SELECT latest DatasetSchema\n(ORDER BY version DESC LIMIT 1)"]
    SAME{"latest exists AND\nlatest.schema_hash == new_hash?"}
    SNAP["INSERT DatasetSchema (version + 1)\n+ INSERT DatasetColumn rows"]
    FIRST{"First snapshot\n(latest is None)?"}
    DIFF["diff_columns(old_cols, new_cols):\n1 removed + 1 added same type -> column_renamed\nelse column_removed / column_added\ntype_changed / nullability_changed"]
    SAVE_CH["INSERT SchemaChange rows\n-> raise MEDIUM alert per change\n('schema:{ds}:{type}:{col}')"]

    START --> DESC --> FAIL
    FAIL -->|"Yes"| RET0
    FAIL -->|"No"| HASH --> PREV --> SAME
    SAME -->|"Yes"| RET0
    SAME -->|"No"| SNAP --> FIRST
    FIRST -->|"Yes"| RET0
    FIRST -->|"No"| DIFF --> SAVE_CH
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `inspect_duckdb_columns` | Runs `DESCRIBE` and maps rows to `ColumnSpec` | DuckDB | `backend/app/observability/schema_tracker.py` |
| `compute_schema_hash` | Deterministic 64-char SHA-256 over column definitions | `hashlib.sha256` | `backend/app/observability/schema_tracker.py` |
| `diff_columns` | Computes added, removed, renamed, type-changed, and nullability-changed diffs | Python | `backend/app/observability/schema_tracker.py` |
| `check_dataset_schema` | Persists `DatasetSchema`, `DatasetColumn`, and `SchemaChange` | SQLAlchemy | `backend/app/observability/schema_tracker.py` |

### How they communicate
- Reads DuckDB via `open_warehouse()`; persists snapshots and diffs in PostgreSQL (`dataset_schemas`, `dataset_columns`, `schema_changes`).

### Data flow
1. `DESCRIBE` extracts `(position, name, data_type, is_nullable)` for every column.
2. SHA-256 hash short-circuits immediately if the schema is unchanged.
3. On change, a new `DatasetSchema` (`version = prev + 1`) and its `DatasetColumn`s are saved, `diff_columns` identifies differences, and `SchemaChange` rows + `MEDIUM` alerts are written.

### Why it is designed this way
Comparing a 64-byte SHA-256 hash avoids writing redundant snapshots on every check, while versioned `dataset_columns` rows give full historical schema lineage.

### Known limitations
- The `column_renamed` heuristic triggers only when exactly 1 column is removed and 1 column is added with the exact same `data_type`.
- Schema alerts are not auto-resolved automatically because schema drift requires human review/acknowledgement.

### Source of truth
`backend/app/observability/schema_tracker.py`, `backend/app/models/schema_tracking.py`, `backend/app/services/monitoring_service.py`.

---

## Diagram 13: Volume Anomaly Detection Workflow

### Purpose
Shows how DataGuard compares a table's current row count against its rolling baseline in PostgreSQL to detect `empty`, `drop`, `spike`, or `normal` volume.

### Diagram

```mermaid
flowchart TD
    START["check_dataset_volume(db, dataset)"]
    CFG["Load config (or defaults):\nthreshold_pct=50%, window=7, min_rows=1"]
    CNT["DuckDB read_only:\nSELECT COUNT(*) FROM schema.table"]
    ERR{"DuckDB error?"}
    UNK["INSERT VolumeCheck\n(row_count=0, status=unknown)\n(excluded from future baselines)"]
    HIST["SELECT last N VolumeCheck.row_count\nWHERE status <> 'unknown'"]
    BASE["baseline = avg(recent_counts)\nchange_pct = ((row_count - baseline) / baseline) * 100"]
    C1{"row_count == 0?"}
    C2{"row_count < min_rows\nOR change_pct <= -threshold?"}
    C3{"change_pct >= threshold?"}
    EMPTY["status = empty -> CRITICAL alert"]
    DROP["status = drop -> HIGH alert"]
    SPIKE["status = spike -> HIGH alert"]
    NORM["status = normal -> resolve alert"]
    SAVE["INSERT VolumeCheck into PostgreSQL"]

    START --> CFG --> CNT --> ERR
    ERR -->|"Yes"| UNK
    ERR -->|"No"| HIST --> BASE --> C1
    C1 -->|"Yes"| EMPTY --> SAVE
    C1 -->|"No"| C2
    C2 -->|"Yes"| DROP --> SAVE
    C2 -->|"No"| C3
    C3 -->|"Yes"| SPIKE --> SAVE
    C3 -->|"No"| NORM --> SAVE
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `check_dataset_volume` | Counts rows in DuckDB, computes rolling baseline from PostgreSQL history, persists `VolumeCheck` | DuckDB + SQLAlchemy | `backend/app/observability/volume.py` |
| `classify_volume` | Pure threshold classifier (`empty`/`drop`/`spike`/`normal`) | Python `Decimal` | `backend/app/observability/volume.py` |

### How they communicate
- Queries DuckDB for `COUNT(*)`, queries PostgreSQL `volume_checks` for the rolling window, inserts the new `VolumeCheck`, and emits/resolves `volume:{dataset_id}` alerts.

### Data flow
1. Count rows in DuckDB; on lock/error, save `status='unknown'` so future baselines are not skewed by `0`.
2. Fetch up to `volume_history_window` previous non-`unknown` counts and calculate the mean baseline and signed `change_pct`.
3. Classify status, save `VolumeCheck`, and open (`empty`/`drop`/`spike`) or resolve (`normal`) the volume alert.

### Why it is designed this way
Because DuckDB replaces tables on each batch, DataGuard tracks volume history in PostgreSQL—and excluding `unknown` checks prevents temporary lock errors from poisoning the rolling baseline.

### Known limitations
- Uses a simple rolling mean rather than seasonality-aware or ML anomaly detection (postponed to Phase 12).
- The very first check has no baseline (`baseline_row_count = NULL`) and is classified as `normal` as long as `row_count >= volume_min_rows`.

### Source of truth
`backend/app/observability/volume.py`, `backend/app/models/observability.py`, `backend/app/services/monitoring_service.py`.

---

## Diagram 14: Alert Generation, Deduplication & Management

### Purpose
Shows both the deduplication sequence (how repeated failures update one active alert via `uq_alerts_active_dedup_key`) and the alert state machine (`open` → `acknowledged` → `resolved`) with append-only `AlertEvent` audit history.

### Diagram (Part A – Deduplication Sequence)

```mermaid
sequenceDiagram
    autonumber
    participant MON as monitoring_service
    participant ALT as alert_service
    participant PG as PostgreSQL (alerts + alert_events)

    MON->>ALT: raise_or_update_alert(dedup_key, severity, title, ...)
    ALT->>PG: SELECT Alert WHERE dedup_key = ? AND status <> 'resolved'
    alt No active alert
        ALT->>PG: INSERT Alert (status='open', occurrence_count=1)
        Note over PG: Enforced by partial unique index:<br/>uq_alerts_active_dedup_key (WHERE status <> 'resolved')
        ALT->>PG: INSERT AlertEvent (event_type='opened', actor='system')
    else Active alert exists (open or acknowledged)
        ALT->>PG: UPDATE Alert (occurrence_count += 1, last_detected_at=now, severity, title)
        ALT->>PG: INSERT AlertEvent (event_type='occurrence', actor='system')
    end
```

### Diagram (Part B – Alert Lifecycle State Machine)

```mermaid
stateDiagram-v2
    [*] --> open: raise_or_update_alert() [new dedup_key]\nAlertEvent: opened
    open --> open: raise_or_update_alert() [same dedup_key]\noccurrence_count++ / AlertEvent: occurrence
    open --> acknowledged: POST /api/alerts/{id}/acknowledge\nacknowledged_at, acknowledged_by / AlertEvent: acknowledged
    acknowledged --> acknowledged: raise_or_update_alert() [same dedup_key]\noccurrence_count++ / AlertEvent: occurrence
    open --> resolved: POST /resolve OR resolve_by_dedup_key()\nresolved_at set / AlertEvent: resolved
    acknowledged --> resolved: POST /resolve OR resolve_by_dedup_key()\nresolved_at set / AlertEvent: resolved
    resolved --> [*]: New failure with same dedup_key\ncreates a NEW open Alert row
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `alert_service.py` | `raise_or_update_alert`, `resolve_by_dedup_key`, `acknowledge_alert`, `resolve_alert` | SQLAlchemy | `backend/app/services/alert_service.py` |
| `alerts.py` (API) | `GET /api/alerts`, `GET /{id}`, `POST /{id}/acknowledge`, `POST /{id}/resolve` | FastAPI | `backend/app/api/alerts.py` |
| `Alert` & `AlertEvent` | Stores incidents and append-only audit events | PostgreSQL | `backend/app/models/alert.py` |

### How they communicate
- Detectors call `alert_service` in-process; users triage alerts via `/api/alerts/*` from the Next.js `/alerts` page.

### Data flow
1. Detector produces a deterministic `dedup_key` (e.g., `quality:{ds}:{rule}`, `freshness:{ds}`, `volume:{ds}`, `schema:{ds}:{type}:{col}`, `pipeline:{id}`).
2. `raise_or_update_alert` looks up any non-resolved row for that key and either inserts a new `open` alert or increments `occurrence_count` on the active one, appending an `AlertEvent`.
3. Users acknowledge (`open` → `acknowledged`) or resolve (`resolved_at = now`); attempting to acknowledge a `resolved` alert raises `ValueError` → HTTP `409 Conflict`.
4. Passing checks call `resolve_by_dedup_key` to auto-resolve active incidents.

### Why it is designed this way
Combining application-level lookup with PostgreSQL's partial unique index `uq_alerts_active_dedup_key` guarantees zero duplicate active alerts even under concurrency, while allowing past resolved incidents to remain in history and future regressions to open fresh alerts ([ADR 0009](../adr/0009-alert-deduplication-partial-unique-index.md)).

### Known limitations
- In-app alerting only; external notification channels (email/Slack/webhooks) are postponed.
- `acknowledge_alert` rejects resolved alerts (`409`), while `resolve_alert` is idempotent on already-resolved alerts.

### Source of truth
`backend/app/services/alert_service.py`, `backend/app/api/alerts.py`, `backend/app/models/alert.py`, `tests/backend/test_alert_service.py`, `tests/integration/test_db_constraints.py`.

---

## How to Explain This in an Interview

- **Walk through one full incident lifecycle:** "When `dirty` lands in DuckDB and checks run, Great Expectations catches missing `customer_id`s, `quality/service.py` scores the dataset, and `alert_service.py` opens one alert with `dedup_key='quality:1:1'`. Running checks again increments `occurrence_count` to 2 instead of creating a second alert. When `clean` lands and checks pass, `resolve_by_dedup_key` auto-resolves it and logs a `resolved` event."
- **Highlight defensive failure modes:** Every workflow degrades gracefully—DuckDB locks retry then record `failed`/`unknown`, Airflow outages return `503`, and broken quality rules become `error` without stopping sibling rules.
