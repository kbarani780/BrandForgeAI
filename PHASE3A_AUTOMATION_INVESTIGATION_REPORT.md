# BrandForge AI – Phase 3A: Automation Execution Investigation Report

**Investigated:** 2026-12-17 15:30–15:35 IST (`Asia/Kolkata`)  
**Repository:** `E:\BrandForgeAI` (`main` @ `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`)  
**Mode:** Strictly read-only investigation (no mutations to automations, posts, media, DB records, config, source code, or containers).

---

## 1. Three Automation Executions Identified

Confirmed from `automation_executions` joined with `automations`:

1. **Execution `bcd5aa26-3378-4282-b1b8-c9ef319dda7d`**
   - **Automation ID:** `c7ae6c14-15b1-4233-90e9-6252ac1a3ae7`
   - **Automation Name:** `CloudScale AI LinkedIn Thought Leadership`
   - **Schedule:** `weekly`, `preferred_time = 08:30`, `timezone = UTC`
   - **Advanced `next_execution_at`:** `2026-12-19 08:30:00+00`

2. **Execution `754bcd8e-59f7-4f1f-9b3c-6f003dd93f92`**
   - **Automation ID:** `a2d49030-004b-4673-afb7-2dc31a756e10`
   - **Automation Name:** `Alex Chen (Aspiring Software Engineer) LinkedIn Thought Leadership`
   - **Schedule:** `weekly`, `preferred_time = 08:30`, `timezone = UTC`
   - **Advanced `next_execution_at`:** `2026-12-19 08:30:00+00`

3. **Execution `a65238fd-e4ee-4d65-bc42-0bf8fc61d6ef`**
   - **Automation ID:** `8e820f63-4967-4d49-b13b-5d6127036491`
   - **Automation Name:** `CareerLaunch Daily Instagram`
   - **Schedule:** `daily`, `preferred_time = 15:05`, `timezone = Asia/Kolkata` (`09:35:00 UTC`)
   - **Advanced `next_execution_at`:** `2026-12-18 09:35:00+00`

---

## 2. Execution Timing, Status, Trigger Type, Errors, and Logs

| Execution ID | Started At (UTC) | Completed At (UTC) | Status | Trigger Type | Items Generated / Published | Error Message |
|---|---|---|---|---|---|---|
| `bcd5aa26-3378-4282-b1b8-c9ef319dda7d` | `2026-12-17 09:43:15.730386+00` | `2026-12-17 09:43:15.797916+00` | `success` | `scheduled` | `1` / `0` | `null` |
| `754bcd8e-59f7-4f1f-9b3c-6f003dd93f92` | `2026-12-17 09:43:15.854055+00` | `2026-12-17 09:43:15.877169+00` | `success` | `scheduled` | `1` / `0` | `null` |
| `a65238fd-e4ee-4d65-bc42-0bf8fc61d6ef` | `2026-12-17 09:43:15.929178+00` | `2026-12-17 09:43:15.948420+00` | `success` | `scheduled` | `1` / `0` | `null` |

### Exact Execution Logs (`automation_executions.logs`)
- **`bcd5aa26-3378-4282-b1b8-c9ef319dda7d` (`CloudScale AI LinkedIn Thought Leadership`):**
  1. `Execution initiated (scheduled) at 2026-12-17T09:43:15.730386+00:00`
  2. `Content source: saved brand strategy; platforms=['linkedin']; posts_per_day=1; day=2026-12-17.`
  3. `Created linkedin post for slot 1 (pillar='Community-First Platform Engineering', format='opportunity', status=pending_approval, scheduled=2026-12-17T08:30:00+00:00).`
  4. `Generated 1 post(s) across ['linkedin'] (timezone=UTC, skipped_duplicates=0, approval_required=True).`
  5. `Automation execution completed successfully.`
- **`754bcd8e-59f7-4f1f-9b3c-6f003dd93f92` (`Alex Chen (Aspiring Software Engineer) LinkedIn Thought Leadership`):**
  1. `Execution initiated (scheduled) at 2026-12-17T09:43:15.854055+00:00`
  2. `Content source: saved brand strategy; platforms=['linkedin']; posts_per_day=1; day=2026-12-17.`
  3. `Created linkedin post for slot 1 (pillar='Curated Open-Source Reputation Capital', format='values', status=pending_approval, scheduled=2026-12-17T08:30:00+00:00).`
  4. `Generated 1 post(s) across ['linkedin'] (timezone=UTC, skipped_duplicates=0, approval_required=True).`
  5. `Automation execution completed successfully.`
- **`a65238fd-e4ee-4d65-bc42-0bf8fc61d6ef` (`CareerLaunch Daily Instagram`):**
  1. `Execution initiated (scheduled) at 2026-12-17T09:43:15.929178+00:00`
  2. `Content source: saved brand strategy; platforms=['instagram']; posts_per_day=1; day=2026-12-17.`
  3. `Created instagram post for slot 1 (pillar='AI-Powered Optimization', format='tagline', status=pending_approval, scheduled=2026-12-17T09:35:00+00:00).`
  4. `Generated 1 post(s) across ['instagram'] (timezone=Asia/Kolkata, skipped_duplicates=0, approval_required=True).`
  5. `Automation execution completed successfully.`

---

## 3. Scheduled Posts Created by These Executions

| Post ID | Automation ID | Brand | Platform | Status | Approval Status | Scheduled Time (UTC) | Publish Mode |
|---|---|---|---|---|---|---|---|
| `ea80c441-dec4-4fab-97db-79ec706bebff` | `c7ae6c14-15b1-4233-90e9-6252ac1a3ae7` | `CloudScale AI` | `linkedin` | `pending_approval` | `pending` | `2026-12-17 08:30:00+00` | `manual` |
| `c1491766-bf25-4728-9e25-5a6f10bd29c7` | `a2d49030-004b-4673-afb7-2dc31a756e10` | `Alex Chen (Aspiring Software Engineer)` | `linkedin` | `pending_approval` | `pending` | `2026-12-17 08:30:00+00` | `manual` |
| `180e6f73-2319-47e4-abe5-c330f7c3aa3b` | `8e820f63-4967-4d49-b13b-5d6127036491` | `CareerLaunch` | `instagram` | `pending_approval` | `pending` | `2026-12-17 09:35:00+00` | `manual` |

All three posts have `published_at = NULL`, `platform_post_id = NULL`, `platform_post_url = NULL`, and `error_message = NULL`.

---

## 4. Three New Media Asset Records & Accessibility

All three images were generated locally via `local_card` (`1536x1024` for LinkedIn, `1024x1024` for Instagram) and uploaded to Get Pronto (`storage_provider = "getpronto"`, `public_upload_status = "public_ready"`, `last_sync_error = NULL`):

| Media Asset ID | Associated Post ID | Brand / Platform | Local File (`/app/uploads/media/...`) | Local `/api/v1/media/{id}` | Get Pronto `public_url` (`HEAD`) |
|---|---|---|---|---|---|
| `540e61df-644d-49a9-9b50-592413958b41` | `ea80c441-dec4-4fab-97db-79ec706bebff` | `CloudScale AI` / `linkedin` | `540e61df644d49a99b50592413958b41.jpg` | `200 OK` | `200 OK` (`.../d9a5ab72...jpg`) |
| `b1068a95-94cc-4bc3-b60a-57b96713bc35` | `c1491766-bf25-4728-9e25-5a6f10bd29c7` | `Alex Chen (Aspiring Software Engineer)` / `linkedin` | `b1068a9594cc4bc3b60a57b96713bc35.jpg` | `200 OK` | `200 OK` (`.../c43dedaa...jpg`) |
| `5189ed09-907b-42bb-b73e-6b09ad97910b` | `180e6f73-2319-47e4-abe5-c330f7c3aa3b` | `CareerLaunch` / `instagram` | `5189ed09907b42bbb73e6b09ad97910b.jpg` | `200 OK` | `200 OK` (`.../6cb8964d...jpg`) |

---

## 5. Verification: Were Any Posts Published or External Social APIs Called?

**Confirmed Fact:** **No post was published, and no external social publishing API was called.**
- Database evidence:
  - In `automation_executions`, all 3 executions recorded `items_published = 0`.
  - In `scheduled_posts`, all 3 created posts have `status = 'pending_approval'`, `approval_status = 'pending'`, `publish_mode = 'manual'`, `published_at = NULL`, `platform_post_id = NULL`, and `platform_post_url = NULL`.
  - Querying `scheduled_posts` for any post with `published_at >= '2026-12-17 00:00:00+00'` or `status = 'published'` updated since `09:40:00Z` returned `0` rows.
- Log evidence:
  - `docker logs brandforge-backend` contains `0` entries for `publish_post`, `graph.facebook.com`, `graph.instagram.com`, or `api.linkedin.com`.
  - `app/services/automation_runner.py` (`execute_automation`) always records `items_published = 0`; it only creates `ScheduledPost` records, and `process_due_scheduled_posts` only dispatches posts with `status == 'scheduled'` and `publish_mode != 'manual'`.
- Note on external HTTP calls: The only external HTTP calls made by these runs were Get Pronto media CDN uploads for the 3 generated JPEG images.

---

## 6. Why the Scheduler Ran These Automations at Startup & Recurrence Risk

### Confirmed Facts (from `app/main.py` and `app/services/scheduler.py`)
1. `app/main.py` (`lifespan`) calls `scheduler_service.start()` during FastAPI startup.
2. `BackgroundScheduler._loop()` (`app/services/scheduler.py:226-247`) executes its first sweep **immediately on cycle 0** (`await asyncio.sleep(self.interval)` is at the **end** of the `while self._running:` loop, line 246).
3. `process_due_automations(db)` (`app/services/scheduler.py:171-215`) queries:
   ```python
   select(Automation).where(
       Automation.status == "active",
       Automation.next_execution_at <= now,
   )
   ```
   There is **no staleness / catch-up window** (no lower bound on `next_execution_at`), and **no startup grace period**.
4. When `brandforge-backend` started at `2026-12-17 09:43:15 UTC`:
   - `c7ae6c14...` (`08:30 UTC`) and `a2d49030...` (`08:30 UTC`) were ~73 minutes past their `08:30 UTC` slot.
   - `8e820f63...` (`15:05 Asia/Kolkata` = `09:35 UTC`) was ~8 minutes past its `09:35 UTC` slot.
   - Because all three were `active` with `next_execution_at <= 09:43:15Z`, `process_due_automations` immediately executed all three on startup.

### Will This Recur After a Restart?
- **Confirmed Fact:** **Yes.** Any time `brandforge-backend` restarts (with `ENABLE_BACKGROUND_SCHEDULER=true`, the default), `BackgroundScheduler._loop()` will immediately run `process_due_automations` on cycle 0 and execute up to 10 `active` automations whose `next_execution_at <= now`.
- Those specific 3 automations will not re-run immediately right now only because their `next_execution_at` was advanced to `2026-12-18 09:35:00+00` and `2026-12-19 08:30:00+00`. However, any active automation whose `next_execution_at` passes while the container is stopped will immediately catch up on the next startup.

### Unknowns / Assumptions
- **Unknown:** Why `brandforge-backend` was restarted at `09:43Z` (between the Phase 2B report at `13:16 IST` / `07:46Z` and Phase 3 start at `15:16 IST` / `09:46Z`). The container logs show two startup sequences, indicating a container restart/recreation occurred at `09:43Z` prior to Phase 3.

---

## 7. Safest Way to Prevent Unintended Catch-Up While Preserving Normal Publishing

Based on inspecting `app/services/scheduler.py` (`BackgroundScheduler._loop`, `process_due_automations`, `process_due_scheduled_posts`) and `app/services/automation_runner.py`:

1. **Add a Staleness / Catch-Up Grace Window in `process_due_automations` (Primary Fix):**
   - Introduce a configurable window (e.g., `AUTOMATION_CATCHUP_GRACE_MINUTES`, default `15` minutes).
   - For any `active` automation with `next_execution_at < now - timedelta(minutes=grace_minutes)`:
     - **Skip execution** of the missed window.
     - **Fast-forward `automation.next_execution_at`** to the next future occurrence using the existing `calculate_next_execution_at` helper in `automation_runner.py` (and commit), logging that the stale missed window was skipped.
   - Automations within the grace window (`now - grace_minutes <= next_execution_at <= now`) continue to execute normally.
2. **Add an Optional Startup Delay in `BackgroundScheduler._loop()` (Secondary Safeguard):**
   - Sleep `SCHEDULER_STARTUP_DELAY_SECONDS` (e.g., `10–30s`) before entering the first sweep in `_loop()` so the app is fully ready and health checks settle before any background work runs.
3. **Preserve `process_due_scheduled_posts` Unchanged:**
   - Keep `process_due_scheduled_posts(db)` intact so user-approved, `scheduled`, non-manual posts (`status == 'scheduled'`, `publish_mode != 'manual'`) continue to publish normally on schedule (and even recover/publish if a brief restart occurs).
