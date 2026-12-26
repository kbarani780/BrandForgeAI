# Phase 1: Project Synchronization & Runtime Safety Verification Report

**Inspection Date:** 2026-12-17 12:55 IST (`Asia/Kolkata`)  
**Project Path:** `E:\BrandForgeAI`  
**Mode:** Strict read-only inspection (no files edited, no DB writes/migrations, no Docker changes, no secrets exposed)

---

## 1. Git Branch, HEAD, Working Tree, and Remote Sync

- **Branch:** `main` (tracking `origin/main`)
- **HEAD Commit:** `0d5cf119ffc9010a490e908f9c5e206feb9b75cc` (`0d5cf11`)
- **`origin/main` Commit:** `0d5cf119ffc9010a490e908f9c5e206feb9b75cc` — **local `main` matches `origin/main`**.
- **Working Tree Status:** Clean with respect to tracked files (`?? PROJECT_AUDIT_REPORT.md` is the only untracked file, created by the prior audit step).

---

## 2. Latest Five Commits (Author, Date, Message, Changed-File Summary)

All 5 recent commits were authored by **`Barani kumar <kbarani780@gmail.com>`** (your friend's/collaborator's account):

1. **`0d5cf11`** — `Wed Dec 16 21:55:03 2026 +0530`  
   **Message:** `feat: fix rescheduling, add AI content/image editing, and integrate Get Pronto public media hosting`  
   **Summary:** 45 files changed (`+6,285 / -675`). Replaced external image generation with local Pillow card renderer (`app/services/card_renderer.py`), added `app/services/content_engine.py`, `app/services/media_storage.py` (Get Pronto), `PostImagePanel.tsx`, Alembic migration `f2c4d6e8a9b0`, and new test suites. *(Most recent major change.)*
2. **`e7dbe3f`** — `Thu Dec 10 22:36:33 2026 +0530`  
   **Message:** `feat: improve chat streaming, full-content copying, and automation suite`  
   **Summary:** 41 files changed (`+9,451 / -429`). Added AI chat (`/chat`, `chat_orchestrator.py`), media library (`/library`, `media.py`), recurring scheduling (`occurrence_key`), and migrations `d7a9f2014c8b`, `e1b2c3d4f5a6`.
3. **`d147e48`** — `Tue Dec 8 13:02:52 2026 +0530`  
   **Message:** `feat: add LinkedIn manual publishing, Render production hardening, and sharing docs`  
   **Summary:** 37 files changed (`+3,647 / -278`). Added LinkedIn manual mode, `app/worker.py`, `render.yaml`, `/health/ready`, and OAuth production URL validation.
4. **`b889875`** — `Sat Dec 5 23:21:50 2026 +0530`  
   **Message:** `feat: add public BrandForge AI privacy policy page`  
   **Summary:** 3 files changed (`+346 / -2`). Added `frontend/src/app/privacy-policy/page.tsx`.
5. **`845dea7`** — `Fri Dec 4 21:23:05 2026 +0530`  
   **Message:** `fix: verify Facebook Page OAuth and support long profile URLs`  
   **Summary:** 7 files changed (`+523 / -34`). Added Facebook Page OAuth verification and `c4e8a91d2b10` migration widening URL columns to `Text`.

---

## 3. Running Docker Backend & Frontend vs. Source Code at `HEAD`

| Container | Image & ID | Image Created | Container Started (UTC) | Status |
|-----------|------------|---------------|-------------------------|--------|
| `/brandforge-backend` | `brandforgeai-backend:latest` (`sha256:02b8cc03f6ce...`) | `2026-12-16 17:26:35 +0530 IST` | `2026-12-17T06:59:45Z` | `Up` (healthy) |
| `/brandforge-frontend` | `brandforgeai-frontend:latest` (`sha256:75425ebddd67...`) | `2026-12-16 17:00:59 +0530 IST` | `2026-12-17T06:59:29Z` | `Up` (healthy) |
| `/brandforge-postgres` | `postgres:16-alpine` (`sha256:f2f98726820d...`) | `2026-11-19 03:02:50 +0530 IST` | `2026-12-17T06:59:29Z` | `Up` (healthy) |

**Version Differences (`brandforge-backend` vs `HEAD` `0d5cf11`):**  
Both `brandforgeai-backend` and `brandforgeai-frontend` were built on **Dec 16 ~17:00–17:26 IST**, roughly **4.5 hours before** commit `0d5cf11` (`21:55:03 IST`) was committed. Comparing all `.py` files in `/app/app` inside `brandforge-backend` against `E:\BrandForgeAI\app` at `HEAD`:
- **43 files** are identical.
- **2 files exist in `HEAD` but are missing in the running container:**
  - `app/services/card_renderer.py`
  - `app/services/content_engine.py`
- **7 files have different content between the running container and `HEAD`:**
  - `app/agents/base.py`
  - `app/api/v1/media.py`
  - `app/main.py`
  - `app/services/automation_runner.py`
  - `app/services/chat_orchestrator.py`
  - `app/services/content_generator.py`
  - `app/services/image_generator.py` (container runs `cloudflare` / `@cf/black-forest-labs/flux-1-schnell`; `HEAD` runs `local_card` / `brandforge-card-v1`).
- Likewise, `brandforge-frontend` was built before `0d5cf11`'s UI updates (`PostImagePanel.tsx`, `calendar/page.tsx`, `chat/page.tsx`, `library/page.tsx`, `lib/api.ts`).

---

## 4. Docker Compose Persistent Volumes & Mount Locations

From `docker-compose.yml` and `docker inspect`:
- **`brandforgeai_postgres_data`** (Docker named volume)  
  - **Mounted in:** `/brandforge-postgres` → `/var/lib/postgresql/data`  
  - **Host Docker path:** `/var/lib/docker/volumes/brandforgeai_postgres_data/_data`
- **`brandforgeai_media_uploads`** (Docker named volume)  
  - **Mounted in:** `/brandforge-backend` → `/app/uploads` (used for `/app/uploads/media`)  
  - **Host Docker path:** `/var/lib/docker/volumes/brandforgeai_media_uploads/_data`
- Note: Host directory `E:\BrandForgeAI\uploads\media` is **not** bind-mounted into Docker and is currently empty.

---

## 5. PostgreSQL Database Migration Version (Read-Only)

- **Alembic Version in PostgreSQL (`alembic_version`):** `f2c4d6e8a9b0` (**at `HEAD`**).
- **Tables (10):** `alembic_version`, `automation_executions` (51), `automations` (19), `brand_strategies` (3), `chat_messages` (21), `chat_sessions` (3), `media_assets` (11), `oauth_states` (0), `scheduled_posts` (54), `social_accounts` (2).

---

## 6. SQLite Database (`brandforge.db`) Migration Version (Read-Only)

- **Alembic Version in `E:\BrandForgeAI\brandforge.db` (`alembic_version`):** `9153c8e14d25` (**5 revisions behind `HEAD`** `f2c4d6e8a9b0`).
- **Row counts:** `brand_strategies`: 3, `automations`: 12, `scheduled_posts`: 4, `social_accounts`: 0, `media_assets`: 0.
- **Schema drift:** Missing `scheduled_posts.social_account_id` and `media_assets` public-hosting columns (`storage_provider`, `storage_key`, `public_upload_status`, `public_uploaded_at`, `last_sync_error`).

---

## 7. Database Actually Used by the Running Application

- **Running `brandforge-backend` uses PostgreSQL:**  
  `DATABASE_URL = postgresql+psycopg://***@postgres:5432/brandforge` (connected to `brandforge-postgres` container).
- `brandforge.db` on the host is **not** used by the Docker stack; it is only touched if running backend scripts/uvicorn directly on the host without `DATABASE_URL` set.

---

## 8. Media Records and File Availability (Read-Only)

In PostgreSQL `media_assets` (**11 total rows**):
- **On disk (`/app/uploads/media/`):** **5 files present**, **6 files missing**.
- **By `public_upload_status`:**
  - `public_ready`: **2** (`47cd42d8-...` and `e4fee03c-...`, both on disk and hosted on `https://api.getpronto.io/v1/file/...`)
  - `failed`: **4** (1 on disk: `e536efc2-...`; 3 missing on disk including `0edebf33-...`, `77790e47-...`, plus 1 older)
  - `local_only`: **5** (1 on disk: `5b2f5806-...`; **4 missing on disk**: `8ed2aed9-...` [linked to post `bc71966b-58c1-44d6-bc5e-08c4d643f6fc`], `bda82fd3-...`, `c89e92f7-...`, `ff6550ff-...`)
- Missing local files return `HTTP 404` from `GET /api/v1/media/{asset_id}`.

---

## 9. Get Pronto Configuration Check (No Secrets Displayed)

- **`MEDIA_STORAGE_PROVIDER`:** `getpronto`
- **`GETPRONTO_API_KEY`:** Configured (`set = True`, length `39` chars; value redacted)
- **`GETPRONTO_BASE_URL`:** `https://api.getpronto.io/v1`
- **`GETPRONTO_FOLDER`:** `brandforge`
- **`get_media_storage_status()`:** `storage_configured = True`, `storage_public_domain_configured = True`, `configuration_error = None`.

---

## 10. Differences Between Source Code (`HEAD`), Docker Runtime, Env Config, and DB Schema

1. **Code vs. Docker Runtime:** Running `brandforge-backend` and `brandforge-frontend` are built from pre-`0d5cf11` code (9 backend `.py` files missing or different, including `cloudflare` image generation in runtime vs `local_card` in `HEAD`).
2. **Docker DB vs. Host SQLite:** PostgreSQL is at `head` (`f2c4d6e8a9b0`) with 54 posts and 2 social accounts; host `brandforge.db` is stale at `9153c8e14d25` and incompatible with `HEAD` ORM models.
3. **Media DB vs. Volume Disk:** 6 of 11 `media_assets` rows in PostgreSQL reference `/app/uploads/media/*.jpg` files that do not exist in `brandforgeai_media_uploads`.
4. **Env Config (`MEDIA_PUBLIC_BASE_URL`):** Unset (`""`) in `brandforge-backend`, so any `local_only` or `failed` Get Pronto asset only has a relative `/api/v1/media/{id}` URL.

---

## 11. Scheduler & Separate Worker Status

- **Scheduler Enabled:** **Yes** — `ENABLE_BACKGROUND_SCHEDULER=true`, `is_scheduler_enabled() == True`, and `brandforge-backend` startup logs confirm `INFO: BackgroundScheduler loop started (interval: 30s).`
- **Separate Worker Running:** **No** — `docker ps` shows only `brandforge-backend`, `brandforge-frontend`, and `brandforge-postgres` (no `brandforge-worker` container), and `/proc` inside `brandforge-backend` shows only PID 1 (`uvicorn app.main:app ...`).

---

## 12. Discrepancies That Could Cause Data Loss, Duplicate Publishing, or Incorrect Scheduling

1. **Missing Media Files (`6/11` `media_assets` missing on disk):** Causes `404 Not Found` on local preview/download and blocks publishing for posts whose `public_upload_status` is `local_only` or `failed`.
2. **Host vs. Container Code Drift (`brandforge-backend` running pre-`0d5cf11`):** Running container still uses `cloudflare` image generation and lacks `0d5cf11` rescheduling/content/image fixes; rebuilding without verifying volume preservation or running `alembic` safely could affect runtime behavior.
3. **Stale Host `brandforge.db`:** Running any script or backend process on the host without `DATABASE_URL` pointing to Postgres will hit `sqlite3.OperationalError: no such column`.
4. **In-Process `BackgroundScheduler` Without Advisory Lock:** Currently safe with 1 `uvicorn` worker, but scaling `--workers > 1` with `ENABLE_BACKGROUND_SCHEDULER=true` would run duplicate scheduler loops concurrently (unlike `app/worker.py`, which uses `pg_try_advisory_lock`).
5. **Ephemeral Quick Tunnel OAuth URLs in Container Startup Warning:** `FACEBOOK_REDIRECT_URI` and `INSTAGRAM_REDIRECT_URI` point to `*.trycloudflare.com` quick tunnels, which break OAuth callbacks whenever the tunnel restarts.
