# 05 – Application Architecture (Diagrams 17–18)

This document covers the internal architecture of the **FastAPI backend** (all 29 endpoints, dependency injection, and error handling) and the **Next.js 16 frontend** (all 7 routes, layout shell, API client, and Light/Dark theming).

---

## Diagram 17: Backend API Architecture

### Purpose
Shows how HTTP requests flow through FastAPI middleware, Pydantic validation, dependency injection (`get_db`), routers, services, and error handlers, followed by the complete 29-endpoint inventory.

### Diagram

```mermaid
flowchart LR
    REQ["HTTP Request\n(JSON)"]
    CORS["CORSMiddleware\n(allow_origins=CORS_ORIGINS\nGET/POST/PUT/PATCH/DELETE)"]
    VAL["Pydantic v2 Validation\n(app/schemas/*.py)\nInvalid -> 422"]
    DI["Depends(get_db)\n1 SQLAlchemy Session / req\nclosed in finally"]

    subgraph Routers["6 FastAPI Routers (29 Endpoints)"]
        R1["health.py (2)"]
        R2["datasets.py (12)"]
        R3["quality.py (7)"]
        R4["pipelines.py (3)"]
        R5["alerts.py (4)"]
        R6["dashboard.py (1)"]
    end

    SVC["Services & Engines\nmonitoring_service, alert_service,\nquality/*, observability/*"]
    ERR["Error Mapping\nNot found -> 404\nIntegrityError / state -> 409\nDB / Airflow down -> 503"]
    RES["HTTP JSON Response\n(response_model)"]

    REQ --> CORS --> VAL --> Routers
    DI -.->|"injected"| Routers
    Routers --> SVC --> RES
    Routers & SVC -.-> ERR --> RES
```

### Complete Endpoint Inventory (29 Endpoints across 6 Routers)

| Method | Path | Router File | Purpose |
|---|---|---|---|
| `GET` | `/health` | `backend/app/api/health.py` | Liveness check (no DB call) |
| `GET` | `/health/db` | `backend/app/api/health.py` | Readiness check (`SELECT 1`; `503` if DB unreachable) |
| `GET` | `/api/datasets` | `backend/app/api/datasets.py` | List datasets (optional `?layer=` filter) |
| `POST` | `/api/datasets` | `backend/app/api/datasets.py` | Register a dataset + default monitoring config (`201`, `409` on duplicate) |
| `GET` | `/api/datasets/{dataset_id}` | `backend/app/api/datasets.py` | Fetch one dataset with its monitoring config |
| `PATCH` | `/api/datasets/{dataset_id}` | `backend/app/api/datasets.py` | Update dataset metadata or toggle `monitoring_enabled` |
| `DELETE` | `/api/datasets/{dataset_id}` | `backend/app/api/datasets.py` | Delete dataset and cascade its history (`204`) |
| `GET` | `/api/datasets/{dataset_id}/config` | `backend/app/api/datasets.py` | Get (or auto-create) 1:1 `DatasetMonitoringConfig` |
| `PUT` | `/api/datasets/{dataset_id}/config` | `backend/app/api/datasets.py` | Update freshness/volume thresholds (`422` if `threshold < expected`) |
| `POST` | `/api/datasets/{dataset_id}/check` | `backend/app/api/datasets.py` | Run quality + freshness + volume + schema checks and emit/resolve alerts |
| `GET` | `/api/datasets/{dataset_id}/freshness` | `backend/app/api/datasets.py` | List recent `FreshnessCheck` rows (`?limit=20`) |
| `GET` | `/api/datasets/{dataset_id}/volume` | `backend/app/api/datasets.py` | List recent `VolumeCheck` rows (`?limit=20`) |
| `GET` | `/api/datasets/{dataset_id}/schema` | `backend/app/api/datasets.py` | Get latest `DatasetSchema` snapshot with ordered columns |
| `GET` | `/api/datasets/{dataset_id}/schema/changes` | `backend/app/api/datasets.py` | List detected `SchemaChange` rows (`?limit=50`) |
| `GET` | `/api/quality/datasets/{dataset_id}/rules` | `backend/app/api/quality.py` | List `QualityRule`s for a dataset |
| `POST` | `/api/quality/datasets/{dataset_id}/rules` | `backend/app/api/quality.py` | Create a quality rule (`201`, `409` on duplicate name) |
| `PATCH` | `/api/quality/rules/{rule_id}` | `backend/app/api/quality.py` | Update rule fields or enable/disable |
| `DELETE` | `/api/quality/rules/{rule_id}` | `backend/app/api/quality.py` | Delete a quality rule (`204`) |
| `POST` | `/api/quality/datasets/{dataset_id}/validate` | `backend/app/api/quality.py` | Trigger quality validation only (without observability checks) |
| `GET` | `/api/quality/datasets/{dataset_id}/runs` | `backend/app/api/quality.py` | List recent `QualityValidationRun`s (`?limit=20`) |
| `GET` | `/api/quality/runs/{run_id}` | `backend/app/api/quality.py` | Get one validation run with its `QualityRuleResult`s |
| `POST` | `/api/pipelines/sync` | `backend/app/api/pipelines.py` | Sync Airflow DAGs/runs/tasks and raise/resolve pipeline alerts (`503` if Airflow down) |
| `GET` | `/api/pipelines` | `backend/app/api/pipelines.py` | List synced Airflow DAGs |
| `GET` | `/api/pipelines/{pipeline_id}/runs` | `backend/app/api/pipelines.py` | List recent `PipelineRun`s with nested `PipelineTask`s (`?limit=20`) |
| `GET` | `/api/alerts` | `backend/app/api/alerts.py` | List alerts filtered by `status`, `severity`, `category`, `dataset_id` |
| `GET` | `/api/alerts/{alert_id}` | `backend/app/api/alerts.py` | Get one alert with its append-only `AlertEvent` timeline |
| `POST` | `/api/alerts/{alert_id}/acknowledge` | `backend/app/api/alerts.py` | Acknowledge an open alert (`409` if already resolved) |
| `POST` | `/api/alerts/{alert_id}/resolve` | `backend/app/api/alerts.py` | Resolve an open or acknowledged alert |
| `GET` | `/api/dashboard/overview` | `backend/app/api/dashboard.py` | Aggregated KPI counts and average quality score |

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `app/main.py` | App creation, CORS, router registration | FastAPI | `backend/app/main.py` |
| `app/core/config.py` | Typed env-var settings (`@lru_cache`) | `pydantic-settings` | `backend/app/core/config.py` |
| `app/db/session.py` | `SessionLocal` and `get_db()` generator | SQLAlchemy 2 | `backend/app/db/session.py` |
| `app/schemas/*.py` | Strict input validation and ORM-to-JSON serialization | Pydantic v2 | `backend/app/schemas/` |
| `app/api/*.py` | 6 domain routers (29 endpoints) | FastAPI | `backend/app/api/` |

### How they communicate
- JSON over HTTP/1.1; `CORSMiddleware` allows `settings.cors_origins` (default `http://localhost:3000`).
- Tests override `app.dependency_overrides[get_db]` to inject either mocks (`tests/backend/test_api_routes.py`) or a savepoint-wrapped PostgreSQL session (`tests/integration/test_e2e_monitoring.py`).

### Data flow
1. FastAPI validates path/query/body against Pydantic schemas (returning `422` on invalid enums or bounds).
2. Router executes service or SQLAlchemy query using the injected `Session`.
3. `IntegrityError` maps to `409 Conflict`; missing records map to `404 Not Found`; unreachable DB/Airflow maps to `503 Service Unavailable`.

### Why it is designed this way
Using FastAPI `Depends(get_db)` and `response_model` guarantees consistent session cleanup, automatic OpenAPI docs at `/docs`, and testable dependency injection ([ADR 0007](../adr/0007-backend-modular-monolith.md)).

### Known limitations
- No pagination cursors yet (list endpoints use `?limit=` capped at `200`).
- No authentication middleware (postponed).

### Source of truth
`backend/app/main.py`, `backend/app/api/*.py`, `backend/app/schemas/*.py`, `backend/app/db/session.py`, `backend/app/core/config.py`.

---

## Diagram 18: Frontend Component Architecture

### Purpose
Shows the Next.js 16 App Router structure: root layout, theme provider, pinned sidebar shell, all 7 pages, shared UI components, and the centralized typed API client.

### Diagram

```mermaid
flowchart TB
    ROOT["app/layout.tsx\nRootLayout"]
    THEME["ThemeProvider (next-themes)\nattribute='class', default='system'"]
    SHELL["AppShell (components/layout/app-shell.tsx)\nPinned left sidebar (md:sticky h-screen)\nMobile Sheet drawer + h-16 header\nLive /health pill + ThemeToggle"]

    subgraph Routes["App Router Pages (7 Client Pages)"]
        P_OV["/ (Overview)\n6 KPI cards + 2 Recharts BarCharts"]
        P_DS["/datasets\nSearch, layer filter, Register Dialog"]
        P_DD["/datasets/[id]\n4 Tabs: Quality, Freshness, Volume, Schema\n+ 2 Recharts AreaCharts (Suspense)"]
        P_PL["/pipelines\nSync Airflow + DAG runs/tasks"]
        P_QA["/quality\nRun Validation + rule results"]
        P_AL["/alerts\nFilters + Event timeline Dialog + Ack/Resolve"]
        P_CF["/config\nThreshold form + Rule CRUD (Suspense)"]
    end

    subgraph Shared["Shared Components & Lib"]
        UI["shadcn/ui (14 primitives)\nBase UI + Tailwind v4 CSS vars"]
        BADGE["StatusBadge\n(Light/Dark semantic tones)"]
        API["lib/api.ts + lib/types.ts\napi.* helpers + ApiError + AbortController"]
    end

    BE["FastAPI Backend\nNEXT_PUBLIC_API_URL (http://localhost:8000)"]

    ROOT --> THEME --> SHELL --> Routes
    Routes --> UI & BADGE & API
    SHELL --> UI & API
    API -->|"fetch (cache: no-store)"| BE
```

### Components

| Name | Responsibility | Technology | Source File |
|---|---|---|---|
| `RootLayout` | HTML shell, `suppressHydrationWarning`, wraps `ThemeProvider` & `AppShell` | Next.js 16 App Router | `frontend/src/app/layout.tsx` |
| `ThemeProvider` & `ThemeToggle` | Persistent Light / Dark / System switching via `.dark` class | `next-themes`, Lucide | `frontend/src/components/theme-provider.tsx`, `theme-toggle.tsx` |
| `AppShell` | Pinned desktop sidebar, mobile `Sheet`, top navbar (`h-16`), `/health` pill | React 19, Base UI | `frontend/src/components/layout/app-shell.tsx` |
| 7 Route Pages | Full UI for Overview, Datasets, Dataset Details, Pipelines, Quality, Alerts, Config | Next.js 16, Recharts | `frontend/src/app/**/page.tsx` |
| `StatusBadge` | Consistent color-coded badges for layers, severities, and statuses in Light & Dark | Tailwind v4 | `frontend/src/components/status-badge.tsx` |
| `lib/api.ts` & `lib/types.ts` | Single `fetch` boundary (`apiGet`/`Post`/`Put`/`Patch`/`Delete`), `ApiError`, TS types | TypeScript 5 | `frontend/src/lib/api.ts`, `frontend/src/lib/types.ts` |
| `components/ui/*` | 14 shadcn/ui primitives styled with CSS variables | shadcn/ui (Base UI) | `frontend/src/components/ui/*.tsx` |

### How they communicate
- Components never call `fetch()` directly; every request goes through `api.*` in `frontend/src/lib/api.ts` with `AbortController` cleanup in `useEffect`.
- Dynamic hook consumers (`usePathname`, `useParams`, `useSearchParams`) are wrapped in `<React.Suspense>` to satisfy Next.js 16 `cacheComponents: true` static prerendering.

### Data flow
1. Page mounts → `useEffect` calls `api.*` with an `AbortSignal`.
2. Loading renders shadcn `<Skeleton>` placeholders; errors render a semantic `border-destructive/50` banner with retry.
3. Mutations (`POST`/`PUT`/`PATCH`/`DELETE`) update local state or increment `refreshKey` to re-fetch cleanly without triggering React 19 `set-state-in-effect` warnings.

### Why it is designed this way
Using CSS variables (`--background`, `--card`, `--chart-1`, etc.) across shadcn/ui and Recharts ensures clicking Light or Dark mode updates every surface, badge, and chart tooltip instantly ([ADR 0012](../adr/0012-frontend-dashboard-stack.md)).

### Known limitations
- `frontend/src/components/ServiceStatusCard.tsx` remains from the Phase 4 scaffold and is no longer imported by `app/page.tsx`.
- No client-side caching library (like TanStack Query); each route fetches fresh data (`cache: "no-store"`).

### Source of truth
`frontend/src/app/`, `frontend/src/components/`, `frontend/src/lib/api.ts`, `frontend/src/lib/types.ts`, `frontend/next.config.ts`, `frontend/package.json`.

---

## How to Explain This in an Interview

- **Explain the single API boundary:** "No React component calls `fetch()` directly. Everything goes through `frontend/src/lib/api.ts`, which centralizes `NEXT_PUBLIC_API_URL`, `AbortController` cancellation, and FastAPI `detail` error parsing."
- **Explain Next.js 16 + Base UI details you solved:** "Next.js 16's `cacheComponents` requires `<Suspense>` around `usePathname`/`useParams`/`useSearchParams`, and we removed `next/font/google` so `npm run build` works reliably in offline/CI environments."
- **Explain FastAPI DI & testing:** "Because every router uses `Depends(get_db)`, our tests can swap the session cleanly—mocking it for fast unit tests and injecting a savepoint-rolled-back PostgreSQL session for real integration tests."
