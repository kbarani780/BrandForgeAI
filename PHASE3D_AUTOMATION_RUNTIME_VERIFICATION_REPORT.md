# BrandForge AI – Phase 3D: Controlled Automation Runtime Verification Report

**Executed:** 2026-12-17 16:12 IST (`Asia/Kolkata`)  
**Environment:** Local Docker `brandforge-backend` (`sha256:19d0afa3...`) + `brandforge-postgres` (PostgreSQL 16)  
**Result:** **PASS — Both Test A (stale catch-up skip) and Test B (on-time execution lock) passed with zero side effects and full cleanup.**

---

## 1. Isolation & Safety Setup

- Confirmed `currently_due_active = 0` in `brandforge-postgres` prior to testing.
- Executed `Test A` and `Test B` inside `brandforge-backend` against real PostgreSQL 16 using an isolated outer transaction (`conn.begin()` + SQLAlchemy `Session(bind=conn, join_transaction_mode="create_savepoint")`), which was rolled back in `finally`.
- This prevented the live `BackgroundScheduler` loop (`PID 1`) from seeing or racing with any test record, and guaranteed all existing automations, posts, media assets, and execution logs remained untouched.
- External HTTP/AI/media calls (`httpx.AsyncClient.post`) and social publishing (`publishing_manager.publish_post`) were mocked to fail immediately if invoked.

---

## 2. Test A — Stale Automation (> 15-Minute Grace Window)

- **Setup:** Isolated active `Automation` (`brand_name="[TEST-3D]"`, `frequency="daily"`, `preferred_time="09:00"`, `timezone="UTC"`, `next_execution_at = now - 45 minutes` = `2026-12-17T09:56:00+00:00`, `now = 2026-12-17T10:41:00+00:00`). Live env `AUTOMATION_CATCHUP_GRACE_MINUTES=15`.
- **Results:**
  - `process_due_automations(db, now_utc=now)` sweep 1 returned `0` executed; sweep 2 returned `0` executed.
  - **Provider Call Counts:** `execute_automation = 0`, `ai_or_http = 0`, `publish = 0`.
  - **Posts / Media Delta:** `scheduled_posts = 0`, `media_assets = 0`.
  - **Automation State:** `status = "active"`, `next_execution_at` advanced to `2026-12-18T09:00:00+00:00`.
  - **Execution Record:** `1` `AutomationExecution` row created with `status = "skipped"` and `details["reason"] = "stale_catchup_skipped"`.
  - **Log Emitted:** `Scheduler: skipped stale automation ID 3c0fc15d-4dd5-4bdc-a2c6-e2459c5d0ecf (scheduled=2026-12-17T09:56:00+00:00, actual=2026-12-17T10:41:00+00:00, lateness=2700s, next=2026-12-18T09:00:00+00:00)`.

---

## 3. Test B — On-Time Automation (Inside 15-Minute Grace Window)

- **Setup:** Isolated active `Automation` (`brand_name="[TEST-3D]"`, `frequency="daily"`, `preferred_time="09:00"`, `timezone="UTC"`, `next_execution_at = now - 5 minutes` = `2026-12-17T10:36:00+00:00`, `now = 2026-12-17T10:41:00+00:00`).
- **Results:**
  - `process_due_automations(db, now_utc=now)` returned `1` executed.
  - **Provider Call Counts:** `mock_execute = 1`, `ai_or_http = 0`, `publish = 0`.
  - **Lock Verification:** Inside `mock_execute`, `automation.next_execution_at` was observed at `2026-12-17T10:46:00+00:00` (`now + 5 minutes`), confirming the atomic 5-minute lock was acquired.
  - **Recalculation Verification:** After mocked execution, `automation.next_execution_at` was recalculated to `2026-12-18T09:00:00+00:00` (`> 2026-12-17T10:46:00+00:00`), confirming the temporary lock timestamp was not treated as a scheduled occurrence.

---

## 4. Cleanup & Post-Test Database Verification

- Outer transaction rolled back cleanly; verified via `psql`:
  - `SELECT count(*) FROM automations WHERE brand_name = '[TEST-3D]'` → **`0`**.
  - All 9 PostgreSQL table counts match pre-test baseline:
    - `scheduled_posts`: `58`
    - `automation_executions`: `54`
    - `automations`: `19`
    - `chat_messages`: `21`
    - `media_assets`: `16`
    - `brand_strategies`: `3`
    - `chat_sessions`: `3`
    - `social_accounts`: `2`
    - `oauth_states`: `0`
- **Failures:** None (`0` failures).
