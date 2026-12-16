# 04 – Database Architecture (Diagrams 15–16)

This document describes the **PostgreSQL `dataguard` metadata database** directly from the single Alembic migration `backend/migrations/versions/20261114_2113_abc6d3f58d70_create_platform_tables.py` (revision `abc6d3f58d70`) and the 15 SQLAlchemy models in `backend/app/models/`.

---

## Diagram 15: Entity Relationship Diagram (All 15 Tables)

### Purpose
Provides a birds-eye view of all 15 PostgreSQL tables and their foreign-key cardinalities without column clutter, showing how `datasets` and `pipelines` anchor the entire metadata model.

### Diagram

```mermaid
erDiagram
    datasets ||--o| dataset_monitoring_config : "1:1 thresholds"
    datasets ||--o{ dataset_schemas : "versioned snapshots"
    dataset_schemas ||--o{ dataset_columns : "contains columns"
    datasets ||--o{ schema_changes : "drift history"
    dataset_schemas ||--o{ schema_changes : "from_schema_id (nullable)"
    dataset_schemas ||--o{ schema_changes : "to_schema_id"

    datasets ||--o{ quality_rules : "configured rules"
    datasets ||--o{ quality_validation_runs : "validation runs"
    quality_validation_runs ||--o{ quality_rule_results : "per-rule results"
    quality_rules ||--o{ quality_rule_results : "evaluated in"

    datasets ||--o{ freshness_checks : "freshness history"
    datasets ||--o{ volume_checks : "volume history"

    pipelines ||--o{ pipeline_runs : "DAG runs"
    pipeline_runs ||--o{ pipeline_tasks : "task instances"

    datasets ||--o{ alerts : "dataset incidents"
    pipelines ||--o{ alerts : "pipeline incidents"
    quality_rules ||--o{ alerts : "rule incidents (SET NULL)"
    alerts ||--o{ alert_events : "append-only timeline"
```

### Components

| Domain Group | Tables (15 total) | Responsibility | Source File |
|---|---|---|---|
| Dataset Management | `datasets`, `dataset_monitoring_config` | Monitored table catalog and 1:1 threshold settings | `backend/app/models/dataset.py` |
| Schema Tracking | `dataset_schemas`, `dataset_columns`, `schema_changes` | SHA-256 versioned snapshots, column definitions, diffs | `backend/app/models/schema_tracking.py` |
| Quality Engine | `quality_rules`, `quality_validation_runs`, `quality_rule_results` | Rule definitions, run scores, per-rule outcomes | `backend/app/models/quality.py` |
| Observability | `freshness_checks`, `volume_checks` | Historical freshness and row-count measurements | `backend/app/models/observability.py` |
| Pipeline Monitoring | `pipelines`, `pipeline_runs`, `pipeline_tasks` | Synced Airflow DAGs, runs, and task instances | `backend/app/models/pipeline.py` |
| Alerting | `alerts`, `alert_events` | Deduplicated incidents and append-only audit log | `backend/app/models/alert.py` |

### How they communicate
- All foreign keys except `alerts.rule_id` (`ON DELETE SET NULL`) use `ON DELETE CASCADE`, so deleting a dataset or pipeline cleanly removes its dependent history while deleting a rule preserves past alerts.
- Every foreign key column leads an index (explicitly created because PostgreSQL does not auto-index foreign keys).

### Data flow
1. Configuration writes populate `datasets`, `dataset_monitoring_config`, and `quality_rules`.
2. Monitoring runs append time-series rows to `quality_validation_runs`, `quality_rule_results`, `freshness_checks`, `volume_checks`, `dataset_schemas`/`dataset_columns`/`schema_changes`, and upsert `pipelines`/`pipeline_runs`/`pipeline_tasks`.
3. Alerting upserts `alerts` and appends `alert_events`.

### Why it is designed this way
Using `BIGINT` identity PKs, UTC `timestamptz`, `VARCHAR + CHECK` instead of native PostgreSQL `ENUM`s, and explicit naming conventions (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`) makes Alembic migrations predictable and testable ([docs/database-design.md](../database-design.md)).

### Known limitations
- No `users` table (`owner_name`, `owner_email`, `acknowledged_by`, `actor` are plain `VARCHAR(255)` strings because authentication is postponed).
- Deleting a dataset cascades to all its check and alert history (the UI encourages toggling `monitoring_enabled = false` instead).

### Source of truth
`backend/migrations/versions/20261114_2113_abc6d3f58d70_create_platform_tables.py`, `backend/app/models/*.py`.

---

## Diagram 16: PostgreSQL Schema Diagram (Columns, Types & Constraints)

### Purpose
Documents every column, data type, primary key (`PK`), foreign key (`FK`), unique key (`UK`), and database-enforced `CHECK` constraint across all 15 tables, split into three readable logical groups.

### Diagram (Group A – Datasets, Config & Schema Tracking)

```mermaid
erDiagram
    datasets {
        bigint id PK
        varchar name UK "NOT NULL (uq layer,name)"
        varchar layer UK "CHECK raw|staging|analytics"
        text description
        varchar source_type "CHECK api|database|csv|application"
        varchar source_name
        varchar owner_name
        varchar owner_email
        varchar location "NOT NULL"
        boolean monitoring_enabled "DEFAULT true"
        timestamptz created_at
        timestamptz updated_at
    }

    dataset_monitoring_config {
        bigint dataset_id PK,FK "CASCADE"
        int expected_refresh_minutes "DEFAULT 1440, >0"
        int freshness_threshold_minutes "DEFAULT 2880, >=expected"
        varchar timestamp_column
        numeric volume_change_threshold_pct "DEFAULT 50, >0"
        int volume_history_window "DEFAULT 7, >0"
        bigint volume_min_rows "DEFAULT 1, >=0"
        timestamptz updated_at
    }

    dataset_schemas {
        bigint id PK
        bigint dataset_id FK "uq(dataset_id,version)"
        int version "CHECK >=1"
        char schema_hash "CHAR(64) SHA-256"
        timestamptz captured_at
    }

    dataset_columns {
        bigint id PK
        bigint schema_id FK "uq(schema_id,name) & (schema_id,position)"
        int position "CHECK >=1"
        varchar name
        varchar data_type
        boolean is_nullable
    }

    schema_changes {
        bigint id PK
        bigint dataset_id FK
        bigint from_schema_id FK "nullable"
        bigint to_schema_id FK
        varchar change_type "CHECK 5 types"
        varchar column_name
        text old_value
        text new_value
        timestamptz detected_at
    }

    datasets ||--o| dataset_monitoring_config : ""
    datasets ||--o{ dataset_schemas : ""
    dataset_schemas ||--o{ dataset_columns : ""
    datasets ||--o{ schema_changes : ""
    dataset_schemas ||--o{ schema_changes : ""
```

### Diagram (Group B – Quality Engine & Observability Checks)

```mermaid
erDiagram
    quality_rules {
        bigint id PK
        bigint dataset_id FK "uq(dataset_id,name)"
        varchar name
        varchar rule_type "CHECK 8 rule types"
        varchar column_name "nullable"
        jsonb params "DEFAULT '{}'"
        varchar dimension "CHECK 4 dimensions"
        varchar severity "CHECK low|medium|high|critical"
        boolean is_enabled "DEFAULT true"
        timestamptz created_at
        timestamptz updated_at
    }

    quality_validation_runs {
        bigint id PK
        bigint dataset_id FK
        varchar trigger_type "CHECK scheduled|manual|pipeline"
        varchar status "CHECK running|succeeded|failed"
        timestamptz started_at
        timestamptz finished_at
        int rules_total "DEFAULT 0"
        int rules_passed "passed+failed<=total"
        int rules_failed "DEFAULT 0"
        numeric quality_score "0..100"
        numeric completeness_score "0..100"
        numeric uniqueness_score "0..100"
        numeric validity_score "0..100"
        numeric consistency_score "0..100"
        jsonb scoring_weights
        text error_message
    }

    quality_rule_results {
        bigint id PK
        bigint run_id FK "uq(run_id,rule_id)"
        bigint rule_id FK
        varchar status "CHECK passed|failed|error"
        bigint checked_rows
        bigint failed_rows "CHECK <=checked_rows"
        numeric failed_percent "0..100"
        jsonb details "DEFAULT '{}'"
        timestamptz created_at
    }

    freshness_checks {
        bigint id PK
        bigint dataset_id FK
        timestamptz checked_at
        timestamptz last_data_at "nullable"
        int age_minutes "CHECK >=0"
        varchar status "CHECK fresh|warning|stale|unknown"
        int expected_refresh_minutes "CHECK >0"
        int threshold_minutes
    }

    volume_checks {
        bigint id PK
        bigint dataset_id FK
        timestamptz checked_at
        bigint row_count "CHECK >=0"
        numeric baseline_row_count "nullable"
        numeric change_pct "nullable"
        varchar status "CHECK normal|spike|drop|empty|unknown"
        numeric threshold_pct
    }

    quality_validation_runs ||--o{ quality_rule_results : ""
    quality_rules ||--o{ quality_rule_results : ""
```

### Diagram (Group C – Pipelines & Alerts)

```mermaid
erDiagram
    pipelines {
        bigint id PK
        varchar dag_id UK
        text description
        boolean is_active "DEFAULT true"
        timestamptz created_at
    }

    pipeline_runs {
        bigint id PK
        bigint pipeline_id FK "uq(pipeline_id,airflow_run_id)"
        varchar airflow_run_id
        varchar status "CHECK queued|running|success|failed"
        timestamptz logical_date
        timestamptz started_at
        timestamptz ended_at "CHECK >=started_at"
        int duration_seconds "CHECK >=0"
    }

    pipeline_tasks {
        bigint id PK
        bigint pipeline_run_id FK "uq(pipeline_run_id,task_id)"
        varchar task_id
        varchar status "CHECK 7 task statuses"
        int try_number "DEFAULT 1, CHECK >=1"
        int max_tries
        timestamptz started_at
        timestamptz ended_at
        int duration_seconds "CHECK >=0"
    }

    alerts {
        bigint id PK
        varchar category "CHECK 5 categories"
        varchar severity "CHECK 4 severities"
        varchar status "CHECK open|acknowledged|resolved"
        varchar title
        text description
        bigint dataset_id FK "has_target with pipeline_id"
        bigint pipeline_id FK "nullable"
        bigint rule_id FK "ON DELETE SET NULL"
        varchar dedup_key "partial uq WHERE status<>resolved"
        timestamptz first_detected_at
        timestamptz last_detected_at
        int occurrence_count "DEFAULT 1, CHECK >=1"
        timestamptz acknowledged_at "required if acknowledged"
        varchar acknowledged_by
        timestamptz resolved_at "matches status=resolved"
        timestamptz created_at
    }

    alert_events {
        bigint id PK
        bigint alert_id FK
        varchar event_type "CHECK opened|occurrence|acknowledged|resolved"
        varchar actor "DEFAULT 'system'"
        text message
        timestamptz created_at
    }

    pipelines ||--o{ pipeline_runs : ""
    pipeline_runs ||--o{ pipeline_tasks : ""
    pipelines ||--o{ alerts : ""
    alerts ||--o{ alert_events : ""
```

### Components

| Table | Column Count | Key Constraints / Indexes | Source File |
|---|---|---|---|
| `datasets` | 12 | `uq_datasets_layer_name`, `ck_datasets_layer_valid`, `ck_datasets_source_type_valid` | `backend/app/models/dataset.py` |
| `dataset_monitoring_config` | 8 | PK=`dataset_id`, `ck_dataset_monitoring_config_freshness_gte_expected` | `backend/app/models/dataset.py` |
| `dataset_schemas` | 5 | `uq_dataset_schemas_dataset_id_version`, `CHAR(64)` `schema_hash` | `backend/app/models/schema_tracking.py` |
| `dataset_columns` | 6 | `uq_dataset_columns_schema_id_name`, `uq_dataset_columns_schema_id_position` | `backend/app/models/schema_tracking.py` |
| `schema_changes` | 9 | 3 indexes (`dataset_id+detected_at`, `from_schema_id`, `to_schema_id`) | `backend/app/models/schema_tracking.py` |
| `quality_rules` | 11 | `uq_quality_rules_dataset_id_name`, `JSONB` `params` | `backend/app/models/quality.py` |
| `quality_validation_runs` | 17 | 5 score range `CHECK`s (`0..100`), `rules_counts_consistent` | `backend/app/models/quality.py` |
| `quality_rule_results` | 9 | `uq_quality_rule_results_run_id_rule_id`, `failed_lte_checked` | `backend/app/models/quality.py` |
| `freshness_checks` | 8 | `ix_freshness_checks_dataset_id_checked_at`, `age_nonneg` | `backend/app/models/observability.py` |
| `volume_checks` | 8 | `ix_volume_checks_dataset_id_checked_at`, `row_count_nonneg` | `backend/app/models/observability.py` |
| `pipelines` | 5 | `uq_pipelines_dag_id` | `backend/app/models/pipeline.py` |
| `pipeline_runs` | 8 | `uq_pipeline_runs_pipeline_id_airflow_run_id`, `ended_after_started` | `backend/app/models/pipeline.py` |
| `pipeline_tasks` | 9 | `uq_pipeline_tasks_pipeline_run_id_task_id`, `try_number_positive` | `backend/app/models/pipeline.py` |
| `alerts` | 17 | `uq_alerts_active_dedup_key` (partial unique), `has_target`, `resolved_at_matches_status` | `backend/app/models/alert.py` |
| `alert_events` | 6 | `ix_alert_events_alert_id_created_at`, `actor` default `'system'` | `backend/app/models/alert.py` |

### How they communicate
- SQLAlchemy models (`backend/app/models/`) and Alembic (`backend/migrations/`) are verified to stay in exact sync by `tests/integration/test_db_migrations.py` (`test_models_and_migrations_are_in_sync`).

### Data flow
1. `alembic upgrade head` applies migration `abc6d3f58d70` to create all 15 tables, constraints, and indexes.
2. Application services write via SQLAlchemy `Session`; PostgreSQL enforces all invariants on `flush()`/`commit()`.

### Why it is designed this way
Enforcing data integrity at the database level (19 real PostgreSQL constraint tests in `tests/integration/test_db_constraints.py`) guarantees that neither bugs in application code nor direct SQL tools can corrupt state.

### Known limitations
- Check history tables (`freshness_checks`, `volume_checks`, `quality_validation_runs`, `alert_events`) grow append-only with no retention/archival job yet.

### Source of truth
`backend/migrations/versions/20261114_2113_abc6d3f58d70_create_platform_tables.py`, `backend/app/models/*.py`, `tests/integration/test_db_constraints.py`, `tests/integration/test_db_migrations.py`.

---

## How to Explain This in an Interview

- **Explain `VARCHAR + CHECK` vs PostgreSQL `ENUM`:** "Altering a native Postgres ENUM in Alembic is painful and irreversible. Storing `VARCHAR` with a `CHECK` constraint generated from Python `StrEnum`s (`app/db/checks.py`) keeps Python and PostgreSQL in sync and makes migrations trivial."
- **Explain the partial unique index on `alerts`:** "`uq_alerts_active_dedup_key` enforces uniqueness on `dedup_key` only `WHERE status <> 'resolved'`. That gives race-free deduplication while allowing resolved alerts to stay in the table for historical reporting."
- **Mention automated drift testing:** "`test_models_and_migrations_are_in_sync` runs Alembic's autogenerate diff in CI against a real PostgreSQL container and fails the PR if a model changed without a migration."
