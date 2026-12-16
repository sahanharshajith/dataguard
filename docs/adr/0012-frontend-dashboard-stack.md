# ADR 0012: Build the frontend with Next.js 16, shadcn/ui, Recharts, and next-themes

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
DataGuard requires a clean, responsive dashboard covering 6 functional views (Overview, Datasets & Details, Pipelines, Quality Issues, Alerts, Configuration) with interactive charts and seamless Light/Dark mode switching.

## Decision
Build `frontend/` with:
- **Next.js 16 (App Router) + React 19 + TypeScript 5** for structured routing and compile-time type safety.
- **Tailwind CSS v4 + shadcn/ui (Base UI primitives)** for accessible, theme-token-driven components (`bg-card`, `text-foreground`, etc.).
- **next-themes** (`attribute="class"`, `defaultTheme="system"`) for instant Light/Dark/System switching.
- **Recharts** for theme-aware bar and area charts (alerts by category, datasets by layer, quality score history, volume trends).
- A single centralized API client (`frontend/src/lib/api.ts` + `lib/types.ts`) so components never call `fetch()` directly.

## Consequences
- Consistent Light and Dark mode styling across all 7 pages and charts using CSS variables.
- Offline/CI builds succeed reliably after removing `next/font/google` network fetches and wrapping dynamic URL hooks (`usePathname`, `useParams`, `useSearchParams`) in `<Suspense>`.
- No client-side query cache library (such as TanStack Query) is used yet; each navigation fetches fresh data (`cache: "no-store"`).
