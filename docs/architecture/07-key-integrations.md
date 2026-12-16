# 07 – Key Integrations & Core Mechanics

This document explains the four technical pillars that interviewers ask about most: how **Great Expectations** is wrapped, how the **4-dimension quality score** is calculated (with a worked numeric example), how **Airflow** is observed safely, and how **DuckDB** lock contention is handled.

---

## 1. Great Expectations Integration (`backend/app/quality/runner.py`)

### How GX is wrapped and invoked
DataGuard does **not** expose Great Expectations objects to routers, services, or the database. Instead, `backend/app/quality/runner.py` wraps GX behind a clean function interface:
- `execute_rules(rules, *, con, df, schema, table) -> list[RuleExecutionResult]`
- Each GX rule creates an ephemeral in-memory context (`gx.get_context(mode="ephemeral")`), registers the table's Pandas DataFrame as a whole-dataframe batch, validates one expectation, and extracts `element_count`, `unexpected_count`, `partial_unexpected_list[:10]`, and `observed_value`.
- **Error isolation:** Every rule executes inside `try ... except Exception`, returning `RuleResultStatus.ERROR` with `details={"error": str(exc)}` so a single broken rule never aborts the rest of the validation run.
- **JSONB safety:** `_to_json_safe()` recursively converts Pandas `<NA>`, `Decimal`, `numpy` scalars, and timestamps into plain JSON types before storing `details` into PostgreSQL `JSONB`.

### Mapping of all 8 `RuleType` values

| `RuleType` (`app/models/enums.py`) | Execution Engine | Mapping / Implementation | Required `params` keys |
|---|---|---|---|
| `not_null` | Great Expectations | `ExpectColumnValuesToNotBeNull(column)` | *(none)* |
| `unique` | Great Expectations | `ExpectColumnValuesToBeUnique(column)` | *(none)* |
| `data_type` | Great Expectations | `ExpectColumnValuesToBeOfType(column, type_)` | `expected_type` |
| `accepted_values` | Great Expectations | `ExpectColumnValuesToBeInSet(column, value_set)` | `allowed_values` |
| `numeric_range` | Great Expectations | `ExpectColumnValuesToBeBetween(column, min_value, max_value)` | `min_value`, `max_value` (optional) |
| `schema` | Great Expectations | `ExpectTableColumnsToMatchSet(column_set, exact_match)` | `expected_columns`, `exact_match` (default `False`) |
| `referential_integrity` | DuckDB SQL | `LEFT JOIN` child non-null values to `ref_schema.ref_table.ref_column`; counts unmatched rows | `ref_schema`, `ref_table`, `ref_column` |
| `custom_sql` | DuckDB SQL | Validates query starts with `SELECT`, then counts rows in `SELECT COUNT(*) FROM (<sql>)` | `sql` |

### How results are stored
`backend/app/quality/service.py` persists:
1. One `QualityValidationRun` row (`status`: `running` → `succeeded` or `failed`) with `rules_total`, `rules_passed`, `rules_failed`, 5 score columns, and `scoring_weights`.
2. One `QualityRuleResult` row per evaluated rule (`status`, `checked_rows`, `failed_rows`, `failed_percent`, `details`).

*(See [ADR 0008](../adr/0008-great-expectations-integration.md).)*

---

## 2. Four-Dimension Weighted Quality Score (`backend/app/quality/scoring.py`)

### Formula
All arithmetic uses Python `Decimal` rounded to 2 decimal places (`ROUND_HALF_UP`).

1. **Per-rule score ($s_r \in [0, 100]$):**
   - If `status == error`: $s_r = 0.00$
   - Else if `failed_percent` is present: $s_r = \max(0.00,\ 100.00 - \text{failed\_percent})$
   - Else: $100.00$ if `passed`, $0.00$ if `failed`

2. **Per-dimension score ($D_d$ for $d \in \{\text{completeness}, \text{uniqueness}, \text{validity}, \text{consistency}\}$):**
   $$D_d = \frac{1}{|R_d|} \sum_{r \in R_d} s_r \quad (\text{or } \text{NULL if } R_d = \emptyset)$$

3. **Overall `quality_score` ($Q$):**
   Default weights are equal: $w_d = 0.25$ for each of the 4 dimensions (customizable per run via `weights`). Only **active** dimensions ($D_d \neq \text{NULL}$ and $w_d > 0$) are included, and weights are renormalized so datasets with fewer than 4 configured dimensions can still score `100.00`:
   $$Q = \frac{\sum_{d \in \text{active}} D_d \cdot w_d}{\sum_{d \in \text{active}} w_d}$$

### Worked Numeric Example (`dirty` batch on `staging.orders`, 5,000 rows)
Suppose `staging.orders` has 3 rules configured:
- **Rule 1 (`completeness`):** `customer_id_not_null` → 40 missing out of 5,000 rows → `failed_percent = 0.80%` → $s_1 = 99.20$
- **Rule 2 (`validity`):** `order_total_non_negative` → 45 failed out of 5,000 rows → `failed_percent = 0.90%` → $s_2 = 99.10$
- **Rule 3 (`validity`):** `status_accepted_values` → 0 failed → `failed_percent = 0.00%` → $s_3 = 100.00$

**Dimension scores:**
- `completeness_score` $= 99.20$
- `validity_score` $= (99.10 + 100.00) / 2 = 99.55$
- `uniqueness_score` $= \text{NULL}$ (no rules configured)
- `consistency_score` $= \text{NULL}$ (no rules configured)

**Overall score (equal weights $0.25$ each for the 2 active dimensions, weight sum $= 0.50$):**
$$Q = \frac{(99.20 \times 0.25) + (99.55 \times 0.25)}{0.25 + 0.25} = \frac{24.80 + 24.8875}{0.50} = 99.38$$

If Rule 2 had crashed with `status = error` instead, $s_2 = 0.00$, pulling `validity_score` down to $(0.00 + 100.00)/2 = 50.00$ and overall $Q$ down to $(99.20 + 50.00)/2 = 74.60$.

---

## 3. Safe Read-Only Airflow Access (`backend/app/integrations/airflow_client.py`)

- **Why REST instead of reading Airflow's DB:** Airflow's internal tables change across minor releases, and direct DB credentials risk accidental writes. DataGuard uses only Airflow 3's documented `/api/v2/` REST endpoints ([ADR 0011](../adr/0011-read-only-airflow-rest-integration.md)).
- **Authentication:** `AirflowClient` exchanges `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` at `POST /auth/token` for a Bearer JWT, caches it on the client instance, and automatically re-authenticates once if an endpoint returns `401 Unauthorized`.
- **Read-only surface:** Only three `GET` endpoints are ever called:
  1. `GET /api/v2/dags?limit=100`
  2. `GET /api/v2/dags/{dag_id}/dagRuns?limit=25&order_by=-start_date`
  3. `GET /api/v2/dags/{dag_id}/dagRuns/{dag_run_id}/taskInstances`
- **Fault handling:** Network errors or non-2xx responses raise `AirflowUnavailableError`, which `POST /api/pipelines/sync` translates cleanly into HTTP `503 Service Unavailable`.
- **Idempotency:** `backend/app/observability/airflow_sync.py` upserts on `dag_id`, `(pipeline_id, airflow_run_id)`, and `(pipeline_run_id, task_id)`, clamps `try_number >= 1` and `duration_seconds >= 0`, and maps Airflow states like `scheduled` / `deferred` into DataGuard's `TaskStatus` enum.

---

## 4. Safe Read-Only DuckDB Access & Lock Handling (`backend/app/integrations/duckdb_client.py`)

- **The DuckDB single-writer constraint:** A DuckDB file allows either **one writer** OR **many concurrent readers**, never both at the same time.
- **Writer side (Airflow):** All write tasks (`load_raw`, `staging`, `analytics`) share Airflow's `warehouse` pool with `1` slot (created by `airflow-init` in `docker-compose.yml`), guaranteeing two Airflow tasks never collide.
- **Reader side (FastAPI backend):** `open_warehouse()` opens `/data/warehouse/ecommerce.duckdb` strictly with `read_only=True` inside a `@contextmanager` that always calls `con.close()` in `finally` ([ADR 0010](../adr/0010-duckdb-readonly-lock-retry.md)).
- **Lock retry & backoff:** If Airflow is mid-write, DuckDB raises `duckdb.IOException("Could not set lock on file")`. `open_warehouse()` retries up to `3` times with linear backoff (`0.5s`, `1.0s`, `1.5s`). If still locked, it raises `WarehouseLockedError` (subclass of `WarehouseUnavailableError`):
  - `quality/service.py` records `QualityValidationRun(status='failed', error_message=...)`
  - `freshness.py` records `FreshnessCheck(status='unknown')`
  - `volume.py` records `VolumeCheck(row_count=0, status='unknown')` (excluded from baselines)
  - `schema_tracker.py` returns `[]` cleanly
- **SQL injection defense:** Every schema, table, and column name interpolated into DuckDB SQL passes through `validate_identifier()` (`^[A-Za-z_][A-Za-z0-9_]*$`).

---

## How to Explain This in an Interview

- **Explain the hybrid GX + DuckDB SQL split:** "We use Great Expectations for standard single-column/table rules where it shines, and read-only DuckDB SQL for cross-table `referential_integrity` and `custom_sql`—all behind one unified `RuleExecutionResult` contract."
- **Walk through the DuckDB lock solution:** "DuckDB doesn't allow simultaneous readers and writers on one file. We solved it on both sides: a 1-slot Airflow pool serializes writers, and our backend `open_warehouse()` context manager uses `read_only=True` with retry/backoff and graceful degradation."
- **Explain weight renormalization:** "If a dataset only has completeness and validity rules configured, renormalizing active weights means a 100%-passing table still scores `100.00` instead of an artificial `50.00`."
