# BrandForge AI – Migrations & Background Worker Guide

---

## 1. Separating Database Migrations from Startup

Running `alembic upgrade head` automatically inside every web or worker container startup risks concurrent DDL locks when multiple replicas deploy together.

### Render Production Command (Run Once Before Rollout)
Render's `preDeployCommand` on `brandforge-api` executes migrations once per deployment before new instances receive traffic:

```sh
alembic upgrade head
```

Both `brandforge-api` and `brandforge-worker` set:

```sh
RUN_MIGRATIONS_ON_STARTUP=false
```

In [docker-entrypoint.sh](../docker-entrypoint.sh), setting `RUN_MIGRATIONS_ON_STARTUP=false` bypasses `alembic upgrade head` on container boot and starts the target process (`uvicorn` or `python -m app.worker`) directly.

### Local Docker Compose Preservation
Local `docker-compose.yml` leaves `RUN_MIGRATIONS_ON_STARTUP` unset, so [docker-entrypoint.sh](../docker-entrypoint.sh) defaults to `RUN_MIGRATIONS_ON_STARTUP=true` and applies pending migrations cleanly at local container startup.

### Safe Rollback Workflow
1. Always take or verify a Managed PostgreSQL backup/snapshot before deploying schema migrations.
2. Check current revision: `alembic current`
3. Revert one revision only if needed and reversible: `alembic downgrade <revision_id>`
4. Never delete database volumes or run destructive resets against live data.

---

## 2. Dedicated Scheduler Worker (`app/worker.py`)

### Build & Start Commands on Render
- **Web Service (`brandforge-api`):**
  - Build: Docker (`./Dockerfile`)
  - Start: Default entrypoint (`uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}"`)
  - `ENABLE_BACKGROUND_SCHEDULER=false`
- **Background Worker (`brandforge-worker`):**
  - Build: Docker (`./Dockerfile`)
  - Start (`dockerCommand`): `python -m app.worker`
  - `ENABLE_BACKGROUND_SCHEDULER=true`
  - Public HTTP ports: None

### Concurrency & Duplicate-Publishing Safeguards
1. **Single Worker Design:** Only 1 `brandforge-worker` instance runs scheduled sweeps.
2. **PostgreSQL Advisory Lock:** At the start of each sweep cycle, [app/worker.py](../app/worker.py) acquires non-blocking `pg_try_advisory_lock(847291042)` when running on PostgreSQL so overlapping deployments cannot run two sweeps simultaneously, releasing the lock in `finally`.
3. **Existing Publishing Locks Preserved:**
   - `PublishingManager.publish_post` rejects `PUBLISHED` / already-recorded `platform_post_id` posts, enforces `approval_status == "approved"`, and claims posts atomically (`UPDATE scheduled_posts SET status='publishing' WHERE ...`).
   - `FacebookPublisher` and `InstagramPublisher` halt without blind retries on uncertain network timeouts.
   - `recover_stuck_publishing_posts` runs every 10 cycles (~5 minutes) to rescue posts left in `publishing` state after an unexpected crash.

### Automation Catch-Up Protection (`AUTOMATION_CATCHUP_GRACE_MINUTES`)
- **What it does:** Prevents overdue active automations from bursting immediately after backend downtime or container restarts.
- **Default & Configuration:** `AUTOMATION_CATCHUP_GRACE_MINUTES=15` (positive integer, validated at startup). Increase it if you want a wider catch-up window after brief restarts, or lower it (e.g., `5`) for stricter skip behavior; restart the backend/worker to apply changes.
- **After Downtime:** On each sweep (including startup cycle 0), if an active automation's `next_execution_at` is older than `now - AUTOMATION_CATCHUP_GRACE_MINUTES`, `process_due_automations` skips content/image/AI generation, fast-forwards `next_execution_at` to the next valid future occurrence (preserving daily/weekly recurrence, `preferred_time`, `preferred_days`, `timezone`, and DST), and records an `AutomationExecution` row with `status="skipped"`.
- **Automation Generation vs. Scheduled-Post Publishing:** Catch-up protection applies **only** to `process_due_automations` (generating new content). `process_due_scheduled_posts` (publishing already-approved `scheduled` posts) is unaffected and continues running normally even when stale automations are skipped.
- **Troubleshooting Skipped Automations:** Inspect `automation_executions` where `status = 'skipped'` (or backend logs for `Scheduler: skipped stale automation ID ...`) to see the original scheduled time, actual time, lateness in seconds, and the next scheduled occurrence.

---

## 3. Health Checks (`/health` vs `/health/ready`)

- **Liveness (`GET /health`):** Returns `200 {"status": "healthy"}` immediately without querying PostgreSQL (confirms the ASGI process is alive).
- **Readiness (`GET /health/ready`):** Executes `SELECT 1` against PostgreSQL via `check_database_readiness(db)`. Returns `200 {"status": "ready", "database": "connected"}` when reachable, or `503 {"status": "not_ready", "database": "unavailable"}` without exposing connection strings or credentials. Used as Render's `healthCheckPath`.
