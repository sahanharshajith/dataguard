# ADR 0013: Publish container images to GitHub Container Registry via GitHub Actions CD

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Phase 11 requires continuous delivery alongside CI (`ci.yml`) so built images for `backend`, `frontend`, and `airflow` are published automatically on every merge to `main` or release tag without managing external Docker Hub credentials.

## Decision
Add `.github/workflows/cd.yml` triggered on `push` to `main`, semver tags (`v*.*.*`), and `workflow_dispatch`:
- Build and push `dataguard-backend`, `dataguard-frontend`, and `dataguard-airflow` in a parallel Buildx matrix to `ghcr.io/<owner>/dataguard-<service>`.
- Authenticate using GitHub's built-in `GITHUB_TOKEN` with least-privilege `packages: write`.
- Tag images with `latest` (on `main`), `sha-<commit>`, branch, and semver tags, using GitHub Actions layer cache (`type=gha`).

## Consequences
- Zero external registry secrets to rotate; images are tied directly to the GitHub repository.
- Fast rebuilds via GHA layer caching.
- `frontend/Dockerfile` currently runs `npm run dev`; a multi-stage production `next start` Dockerfile should replace it before deploying the published frontend image to production.
