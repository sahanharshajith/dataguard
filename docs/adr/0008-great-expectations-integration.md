# ADR 0008: Run Great Expectations behind a hybrid runner module

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
DataGuard supports 8 quality rule types (`not_null`, `unique`, `data_type`, `accepted_values`, `numeric_range`, `schema`, `referential_integrity`, `custom_sql`). Great Expectations (GX Core) excels at declarative single-table expectations on Pandas DataFrames, but does not natively support cross-table foreign-key joins or arbitrary SQL on DataFrames. Furthermore, GX's internal result objects contain Pandas `<NA>` and NumPy types that cannot be serialized directly to PostgreSQL `JSONB`.

## Decision
Encapsulate validation inside `backend/app/quality/runner.py` (`execute_rules`):
- Map the 6 single-table rule types to ephemeral GX expectations (`gx.get_context(mode="ephemeral")`).
- Execute `referential_integrity` (`LEFT JOIN`) and `custom_sql` (validated `SELECT`-only) directly against DuckDB.
- Isolate per-rule exceptions into `RuleResultStatus.ERROR` so one broken rule never aborts a run.
- Normalize all result metadata through `_to_json_safe()` before storing in PostgreSQL `JSONB`.

## Consequences
- Routers, services, and the database remain decoupled from GX's internal API.
- All 8 rule types return a single normalized `RuleExecutionResult` contract.
- Loading tables into Pandas DataFrames for GX limits single-table size to available backend container memory.
