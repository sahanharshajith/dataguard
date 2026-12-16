# 06 – Deployment & Delivery (Diagrams 19–20)

This document explains how DataGuard runs locally in Docker Compose and how GitHub Actions CI/CD tests, validates, and publishes container images.

---

## Diagram 19: Deployment Architecture

### Purpose
Shows the Docker Compose runtime topology: startup order, healthchecks, host port bindings, named/anonymous/bind volumes, environment variable groups, and GHCR image targets.

### Diagram

```mermaid
flowchart TB
    subgraph EnvGroups["Environment Variable Groups (.env / .env.example)"]
        E_PG["PostgreSQL:\nPOSTGRES_USER, POSTGRES_PASSWORD,\nPOSTGRES_DB, POSTGRES_HOST_PORT"]
        E_AF["Airflow:\nAIRFLOW_DB_*, AIRFLOW_ADMIN_*,\nAIRFLOW_JWT_SECRET, AIRFLOW_PORT"]
        E_APP["App Ports:\nBACKEND_PORT, FRONTEND_PORT"]
    end

    subgraph Runtime["Docker Compose Stack"]
        PG["postgres (postgres:16)\nPort: 127.0.0.1:5433->5432\nHealth: pg_isready (5s)"]
        INIT["airflow-init (one-shot)\nBuilds: dataguard-airflow:3.3.1\nMigrate + user + pool warehouse=1"]
        AF_API["airflow-api-server\nPort: 127.0.0.1:8081->8080\nHealth: /api/v2/monitor/health"]
        AF_SCH["airflow-scheduler\nHealth: :8974/health"]
        AF_DAG["airflow-dag-processor\nHealth: airflow jobs check"]
        BE["backend (dataguard-backend)\nPort: 127.0.0.1:8000->8000\nHealth: /health"]
        FE["frontend (dataguard-frontend)\nPort: 127.0.0.1:3000->3000\nHealth: wget 127.0.0.1:3000/"]
    end

    subgraph Storage["Volumes & Mounts"]
        V_PG[("pgdata (named)")]
        V_WH[("warehouse (named)\n/data/warehouse")]
        V_LOG[("airflow-logs (named)")]
        B_LAND[("./data/landing (bind)")]
        B_CODE[("./backend/app, ./frontend,\n./airflow/dags, ./pipelines (binds)")]
    end

    GHCR["GHCR (ghcr.io/<owner>/dataguard-*)\nbackend | frontend | airflow"]

    PG -->|"1. healthy"| INIT & BE
    INIT -->|"2. completed_successfully"| AF_API & AF_SCH & AF_DAG
    BE -->|"3. healthy"| FE

    PG --> V_PG
    BE & AF_SCH --> V_WH
    AF_API & AF_SCH & AF_DAG --> V_LOG
    AF_SCH --> B_LAND
    BE & FE & AF_SCH & AF_DAG --> B_CODE
    E_PG & E_AF & E_APP -.->|"injected"| Runtime
    Runtime -.->|"published by cd.yml"| GHCR
```

### Components

| Service | Image / Build Context | Host Port (Compose default) | Healthcheck | Startup Dependency |
|---|---|---|---|---|
| `postgres` | `postgres:16` | `127.0.0.1:${POSTGRES_HOST_PORT:-5433}:5432` | `pg_isready` every 5s | None |
| `airflow-init` | `./docker/airflow` → `dataguard-airflow:3.3.1` | None (exits 0) | None (`restart: "no"`) | `postgres` (`service_healthy`) |
| `airflow-api-server` | `dataguard-airflow:3.3.1` | `127.0.0.1:${AIRFLOW_PORT:-8081}:8080` | `curl /api/v2/monitor/health` | `postgres` + `airflow-init` |
| `airflow-scheduler` | `dataguard-airflow:3.3.1` | None | `curl :8974/health` | `postgres` + `airflow-init` |
| `airflow-dag-processor` | `dataguard-airflow:3.3.1` | None | `airflow jobs check` | `postgres` + `airflow-init` |
| `backend` | `./backend` (`dataguard-backend`) | `127.0.0.1:${BACKEND_PORT:-8000}:8000` | `GET /health` | `postgres` (`service_healthy`) |
| `frontend` | `./frontend` (`dataguard-frontend`) | `127.0.0.1:${FRONTEND_PORT:-3000}:3000` | `wget 127.0.0.1:3000/` | `backend` (`service_healthy`) |

### How they communicate
- Internal container DNS resolves `postgres:5432`, `airflow-api-server:8080`, and `backend:8000`.
- Browser traffic hits `127.0.0.1:3000` (Next.js), `127.0.0.1:8000` (FastAPI via `NEXT_PUBLIC_API_URL`), and `127.0.0.1:8081` (Airflow UI).

### Data flow
1. `postgres` boots and initializes `dataguard` and `airflow` databases.
2. `airflow-init` runs DB migrations, creates the admin login, and creates the 1-slot `warehouse` pool.
3. `backend` and the 3 Airflow services start; `frontend` starts once `backend` reports healthy.

### Why it is designed this way
- Placing `build:` only on `airflow-init` avoids Docker Compose Bake's parallel image-export conflict when 4 services share `image: dataguard-airflow:3.3.1`.
- Setting `WATCHPACK_POLLING: "true"` on `frontend` enables reliable file watching on Windows bind mounts.
- Mounting `/app/node_modules` and `/app/.next` as anonymous volumes isolates container Linux binaries from the Windows host (note: use `--renew-anon-volumes` after `package.json` changes).

### Known limitations
- Both `backend` (`--reload`) and `frontend` (`npm run dev`) run in development mode in `docker-compose.yml` and `frontend/Dockerfile`.
- Alembic migrations for `dataguard` are applied manually (`docker compose exec backend alembic upgrade head`) rather than by an init container.

### Source of truth
`docker-compose.yml`, `.env.example`, `backend/Dockerfile`, `frontend/Dockerfile`, `docker/airflow/Dockerfile`.

---

## Diagram 20: CI / CD Workflow

### Purpose
Shows the automated GitHub Actions pipelines for pull requests (`ci.yml`), main/tag container publishing (`cd.yml`), and weekly dependency updates (`dependabot.yml`).

### Diagram

```mermaid
flowchart LR
    DEV["Developer\nfeature/* branch"]
    DEP["Dependabot (weekly)\ngithub-actions, npm,\ndocker, docker-compose"]
    PR["Pull Request -> main"]

    subgraph CI["ci.yml (on pull_request & push to main)"]
        J_BE["Job 1: Backend tests\nPython 3.12 + Postgres 16 service\npip install requirements-dev.txt\npytest -v (172 unit + integration)"]
        J_DK["Job 2: Docker Compose smoke\ndocker compose config --quiet\nbuild backend & frontend\nup postgres & backend\nalembic upgrade head\ncurl /health/db & /api/dashboard/overview"]
        J_FE["Job 3: Frontend lint & build\nNode 24 + npm ci\nnpm run lint && npm run build"]
    end

    MERGE["Merge to main\n(Create a merge commit)"]

    subgraph CD["cd.yml (on push to main, v*.*.*, manual)"]
        P_BE["Build & Push\nghcr.io/<owner>/dataguard-backend"]
        P_FE["Build & Push\nghcr.io/<owner>/dataguard-frontend"]
        P_AF["Build & Push\nghcr.io/<owner>/dataguard-airflow"]
    end

    DEV -->|"git push"| PR
    DEP -.->|"opens PR"| PR
    PR --> J_BE & J_DK & J_FE
    J_BE & J_DK & J_FE -->|"all green"| MERGE
    MERGE --> P_BE & P_FE & P_AF
```

### Components

| Workflow / Config | Trigger | Jobs / Ecosystems | Source File |
|---|---|---|---|
| `ci.yml` | `pull_request`, `push` (`main`) | 3 parallel jobs: `backend` (pytest + Postgres 16), `docker` (Compose smoke + Alembic + `/health/db` + `/api/dashboard/overview`), `frontend` (`npm run lint` + `npm run build`) | `.github/workflows/ci.yml` |
| `cd.yml` | `push` (`main`, `v*.*.*`), `workflow_dispatch` | Matrix publish of `backend`, `frontend`, `airflow` images to GHCR with GHA build cache | `.github/workflows/cd.yml` |
| `dependabot.yml` | Weekly | `github-actions`, `npm` (`/frontend`), `docker` (`/backend`, `/frontend`, `/docker/airflow`), `docker-compose` (`/`) | `.github/dependabot.yml` |

### How they communicate
- `ci.yml` uses least-privilege `permissions: contents: read` and `cancel-in-progress: true` per branch.
- `cd.yml` uses `permissions: contents: read, packages: write` and authenticates to `ghcr.io` with `${{ secrets.GITHUB_TOKEN }}`.

### Data flow
1. Opening or updating a PR triggers all 3 CI jobs in parallel against ephemeral GitHub-hosted `ubuntu-latest` runners.
2. After CI passes and the PR is merged with a merge commit into `main`, `ci.yml` re-runs on `main` and `cd.yml` builds & pushes all 3 images to GHCR tagged with `latest`, `sha-<commit>`, and semver tags.

### Why it is designed this way
Running real PostgreSQL migrations and integration tests in CI catches model/migration drift and constraint bugs before merge, while omitting Airflow containers from CI keeps runs fast ([ADR 0005](../adr/0005-continuous-integration.md), [ADR 0013](../adr/0013-cd-ghcr-container-publishing.md)).

### Known limitations
- `cd.yml` publishes `frontend/Dockerfile`, which currently runs `npm run dev` as its `CMD` rather than a multi-stage production `next start` image.
- `dependabot.yml` does not yet include a `pip` ecosystem entry for `backend/requirements.txt`.

### Source of truth
`.github/workflows/ci.yml`, `.github/workflows/cd.yml`, `.github/dependabot.yml`, `docs/development.md`.

---

## How to Explain This in an Interview

- **Explain the CI strategy:** "Every PR runs three parallel jobs: full pytest (including real PostgreSQL integration and Alembic drift checks), a Docker Compose smoke test that runs migrations and hits `/health/db` and `/api/dashboard/overview`, and Next.js lint + TypeScript production build."
- **Explain the CD pipeline:** "Merging to `main` or pushing a `v*.*.*` tag triggers a Buildx matrix job that builds and publishes `backend`, `frontend`, and `airflow` images to GHCR using `GITHUB_TOKEN` with least-privilege `packages: write`."
- **Be candid about local-vs-prod Dockerfiles:** "Right now `frontend/Dockerfile` runs `npm run dev` for fast local iteration; converting it to a multi-stage `next build` + `next start` image is a clean next step before cloud deployment."
