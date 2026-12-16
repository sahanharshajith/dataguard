# ADR 0009: Enforce alert deduplication with a PostgreSQL partial unique index

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
Repeated failed checks for the same ongoing problem (e.g., a stale table or failing quality rule) can flood operators with duplicate alerts. Checking for duplicates only in Python code is vulnerable to race conditions, while a full `UNIQUE(dedup_key)` constraint would block reopening an alert after a previous incident was resolved.

## Decision
Enforce deduplication at both the database and service layers:
- Define a partial unique index `uq_alerts_active_dedup_key` on `alerts (dedup_key) WHERE status <> 'resolved'` (`backend/app/models/alert.py`, migration `abc6d3f58d70`).
- In `backend/app/services/alert_service.py`, `raise_or_update_alert()` updates the active alert (`occurrence_count += 1`, `last_detected_at = now`) and appends an `AlertEvent(event_type='occurrence')` instead of inserting a duplicate row.
- Passing checks call `resolve_by_dedup_key()` to auto-resolve active incidents.

## Consequences
- Guarantees at most one unresolved alert per ongoing incident even under concurrent checks.
- Preserves full historical resolved alerts and allows future regressions with the same `dedup_key` to open a new alert.
- Relies on PostgreSQL partial index support (not portable to databases without filtered unique indexes).
