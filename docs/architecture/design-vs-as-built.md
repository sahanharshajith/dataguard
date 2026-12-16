# Design vs. As-Built Audit

This document compares the original architectural decisions proposed before implementation (D1–D6) and claims in earlier docs against the **actual code in the repository**. Where they differ, the implementation is the source of truth.

---

## 1. Original Design Decisions (D1–D6)

| ID | Original Design Decision | As-Built Status | Evidence & Reason for Deviation |
|---|---|---|---|
| **D1** | Monitoring checks are triggered through the backend API; only the backend writes to PostgreSQL. | **Matches** (for `dataguard` DB) | All checks (`POST /api/datasets/{id}/check`, `POST /api/quality/datasets/{id}/validate`, `POST /api/pipelines/sync`) are triggered via FastAPI, and only the backend writes to the `dataguard` database. Airflow writes only to its own isolated `airflow` database on the same PostgreSQL server (`docker/postgres/init/01-create-airflow-db.sh`). |
| **D2** | The backend is a modular monolith (`routes -> services -> repositories -> integrations`). | **Deviates (no repository classes)** | `backend/app/repositories/__init__.py` exists as an empty placeholder, but no repository modules were created. Routers (`backend/app/api/*.py`), services (`backend/app/services/*.py`), and engines (`backend/app/quality/`, `backend/app/observability/`) issue SQLAlchemy 2 queries directly via `Session`. Reason: SQLAlchemy 2's `select()` syntax kept data access concise for an MVP without adding boilerplate wrapper classes. |
| **D3** | One PostgreSQL server with two databases (`dataguard`, `airflow`). | **Matches** | `docker/postgres/init/01-create-airflow-db.sh` creates role `airflow` and database `airflow` on first boot alongside `dataguard` (`POSTGRES_DB`). Recorded in [ADR 0003](../adr/0003-shared-postgres-separate-databases.md). |
| **D4** | DuckDB warehouse on a shared Docker volume; Airflow writes, the backend opens it read-only. | **Matches** | Named volume `warehouse` is mounted at `/data/warehouse` in `backend` and all 4 Airflow services (`docker-compose.yml`). Airflow serializes writes with `pool="warehouse"` (1 slot), and `backend/app/integrations/duckdb_client.py` opens the file with `read_only=True` plus 3-attempt lock retry. |
| **D5** | Airflow is observed through its REST API with read-only access. | **Matches** | `backend/app/integrations/airflow_client.py` authenticates via `POST /auth/token` and calls only read-only `GET /api/v2/dags`, `dagRuns`, and `taskInstances`. |
| **D6** | Great Expectations runs inside the backend behind our own wrapper class. | **Deviates (module functions + hybrid SQL)** | GX runs inside the backend behind **module-level functions** (`execute_rules`, `_run_gx_rule`, `_build_gx_expectation`) in `backend/app/quality/runner.py` rather than a wrapper class. In addition, 2 of the 8 `RuleType`s (`referential_integrity` and `custom_sql`) bypass GX and execute directly in DuckDB SQL because GX's Pandas engine does not support cross-table joins. |

---

## 2. Other Discrepancies Between Earlier Docs & As-Built Code

| Area | Earlier Doc Claim | Actual Code Behavior | Source Files |
|---|---|---|---|
| **Rule `params` validation (DB4)** | `docs/database-design.md` (L15, L115) states `params` JSONB is "validated by Pydantic per rule type". | `QualityRuleCreate.params` is typed as `dict[str, Any]` (`default_factory=dict`); no per-rule-type Pydantic sub-models exist yet. Invalid/missing params are caught at runtime in `runner.py` and recorded as `RuleResultStatus.ERROR`. | `docs/database-design.md`, `backend/app/schemas/quality.py`, `backend/app/quality/runner.py` |
| **Host ports (`Airflow` & `Postgres`)** | `README.md` (L126) lists Airflow at `http://localhost:8080` and `.env.example` sets `AIRFLOW_PORT=8080`, `POSTGRES_HOST_PORT=5432`. | `docker-compose.yml` defaults `AIRFLOW_PORT` to `8081` (`127.0.0.1:${AIRFLOW_PORT:-8081}:8080`) and `POSTGRES_HOST_PORT` to `5433` (`127.0.0.1:${POSTGRES_HOST_PORT:-5433}:5432`). Actual ports depend on `.env`. | `README.md`, `.env.example`, `docker-compose.yml` |
| **ADR 0003 & ADR 0004 status** | `docs/adr/0004-airflow-localexecutor.md` had `Status: Proposed` and referenced `ADR 0003`, which was missing. | `LocalExecutor` is implemented and running; `ADR 0003` has now been written (`docs/adr/0003-shared-postgres-separate-databases.md`). *(Per ground rules, existing ADR 0004 was not rewritten.)* | `docs/adr/0004-airflow-localexecutor.md`, `docker-compose.yml` |
| **Python dependency pinning & CD (ADR 0005)** | `docs/adr/0005-continuous-integration.md` (L20–21) notes Python pinning and CD were deferred to Phase 11b. | CD is now implemented (`.github/workflows/cd.yml`), while `backend/requirements.txt` still uses version ranges (`>=`, `<`) rather than exact lockfile pins. | `docs/adr/0005-continuous-integration.md`, `backend/requirements.txt`, `.github/workflows/cd.yml` |
| **Frontend container CMD** | `.github/workflows/cd.yml` publishes `frontend/Dockerfile` as a container image to GHCR. | `frontend/Dockerfile` ends with `CMD ["npm", "run", "dev", "--", "--hostname", "0.0.0.0"]` (development server), not a multi-stage production `next start` image. | `frontend/Dockerfile`, `.github/workflows/cd.yml` |
| **Unused scaffold component** | Phase 4 created `ServiceStatusCard.tsx` for the starter `/` page. | Phase 9 replaced `frontend/src/app/page.tsx` with the full Overview dashboard; `ServiceStatusCard.tsx` remains in `frontend/src/components/` unused. | `frontend/src/components/ServiceStatusCard.tsx`, `frontend/src/app/page.tsx` |
| **Dependabot ecosystems** | `docs/adr/0005-continuous-integration.md` lists Dependabot for Actions, npm, Docker, Compose. | `.github/dependabot.yml` covers those 4 ecosystems but does not include `pip` for `backend/requirements.txt`. | `.github/dependabot.yml` |
