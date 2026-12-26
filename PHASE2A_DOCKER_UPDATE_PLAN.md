# BrandForge AI – Phase 2A: Safe Docker Update Preparation Plan

**Prepared:** 2026-12-17 13:08 IST (`Asia/Kolkata`)  
**Repository:** `E:\BrandForgeAI` (`main` @ `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`)  
**Status:** Backups created and verified. **No Docker builds, restarts, migrations, or source edits have been executed.**

---

## Pre-Update Inspection Summary

1. **Docker Compose Services (`docker-compose.yml`):**
   - `postgres` (`brandforge-postgres`, `postgres:16-alpine`, port `127.0.0.1:5432:5432`)
   - `backend` (`brandforge-backend`, built from `./Dockerfile`, port `127.0.0.1:8000:8000`, `depends_on: postgres (healthy)`)
   - `frontend` (`brandforge-frontend`, built from `./frontend/Dockerfile`, port `127.0.0.1:3000:3000`, `depends_on: backend (healthy)`)
2. **PostgreSQL Named Volume:** `brandforgeai_postgres_data` → mounted at `/var/lib/postgresql/data` in `brandforge-postgres`.
3. **Media Uploads Named Volume:** `brandforgeai_media_uploads` → mounted at `/app/uploads` in `brandforge-backend`.
4. **PostgreSQL Database Size & Table Counts:**
   - Size: **`9,375 kB`** (`9,600,023` bytes)
   - Alembic Version: **`f2c4d6e8a9b0`** (`head`)
   - Table Counts: `scheduled_posts`: 54, `automation_executions`: 51, `automations`: 19, `chat_messages`: 21, `media_assets`: 11, `brand_strategies`: 3, `chat_sessions`: 3, `social_accounts`: 2, `oauth_states`: 0.
5. **Media Volume Size & File Count:**
   - Size: **`2,236,729` bytes** (`~2.13 MB` in `/app/uploads`)
   - File Count: **`5` files** in `/app/uploads/media`
6. **Current Docker Image IDs & Uptime:**
   - `brandforgeai-backend:latest` — `sha256:02b8cc03f6ce90aa571b5bc0650db157dc5b4ac5b4e8cd38a8c6bb6db60802d7` (Created `2026-12-16 17:26:35 +0530 IST`, container started `2026-12-17T06:59:45Z`)
   - `brandforgeai-frontend:latest` — `sha256:75425ebddd675df8d4e7d5532b0837c980fe7a1d94b9cb39b6cd184e4cd591e6` (Created `2026-12-16 17:00:59 +0530 IST`, container started `2026-12-17T06:59:29Z`)
   - `postgres:16-alpine` — `sha256:f2f98726820d0342055351c6e9d36e705f5bfffb3dd53ff556325114b08afb6d`
7. **Git Status & HEAD:**
   - Branch `main` matches `origin/main` at `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`.
   - Working tree has no modified tracked files (only untracked audit reports `PROJECT_AUDIT_REPORT.md` and `PHASE1_RUNTIME_REPORT.md`).

---

## Step 1 – Backups Created & Verified

All backups were created in a new folder without modifying or overwriting any existing backups or `.env` files:

**Backup Folder:** `E:\BrandForgeAI\backups\pre_update_20261217_1308\`

| Backup Artifact | Contents | Verified Size |
|---|---|---|
| `brandforge_pg_backup.sql` | Full PostgreSQL `pg_dump` (`--no-owner --no-acl`, UTF-8) | `270,542` bytes |
| `media_uploads_backup.tar` | Full `/app/uploads` tar archive (`tar -cpf -`, preserving filenames, directory structure, and POSIX permissions/ownership for all 5 files) | `2,242,560` bytes |
| `docker-compose.yml.bak` | Copy of current `docker-compose.yml` | `4,884` bytes |
| `docker_state_snapshot.txt` | Secret-free snapshot of `docker images`, `docker inspect` (IDs, mounts, status), and `docker volume ls` | `2,307` bytes |

---

## Step 2 – Update Readiness Verification

- **Git Working Tree:** Clean for all tracked files (`main` == `origin/main` @ `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`).
- **PostgreSQL Schema:** Already at Alembic `head` (`f2c4d6e8a9b0`); **no additional database migration is required** for `HEAD`.
- **Persistent Volumes:** `docker-compose.yml` binds `postgres_data` (`brandforgeai_postgres_data`) and `media_uploads` (`brandforgeai_media_uploads`) as persistent named volumes.
- **Backend Environment:** Existing `.env` variables are compatible with `HEAD` (`IMAGE_PROVIDER=local_card` / `IMAGE_AUTO_GENERATE=true`, `MEDIA_STORAGE_PROVIDER=getpronto`, `GETPRONTO_API_KEY` set, `ENABLE_BACKGROUND_SCHEDULER=true`).
- **Frontend Environment Check:** `frontend/Dockerfile` only bakes `NEXT_PUBLIC_API_BASE_URL` at build time (`docker-compose.yml:102` passes `${NEXT_PUBLIC_API_BASE_URL:-http://localhost:8000}`), and `NEXT_PUBLIC_API_BASE_URL` is already set in `.env`. **No additional frontend environment configuration is required.**

---

## Step 3 – Exact Update Commands (DO NOT EXECUTE YET)

Once approved, run these PowerShell commands from `E:\BrandForgeAI`:

```powershell
# 1. Rebuild ONLY backend and frontend images from current HEAD source (no volume or DB changes)
docker compose build backend frontend

# 2. Replace ONLY backend and frontend containers without touching postgres or named volumes
docker compose up -d --no-deps backend frontend

# 3. Watch container health until both backend and frontend report (healthy)
docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
```

### Expected Downtime & Restart Sequence
1. `docker compose build backend frontend` runs while the existing containers stay **online** (**0 seconds downtime** during build).
2. `docker compose up -d --no-deps backend frontend`:
   - `brandforge-postgres` is **untouched** (`--no-deps` ensures it is not recreated or restarted).
   - `brandforge-backend` is stopped, recreated with the new image while re-attaching `brandforgeai_media_uploads`, runs `alembic upgrade head` (no-op since already at `f2c4d6e8a9b0`), and starts `uvicorn` + `BackgroundScheduler`. Expected API downtime: **~5–15 seconds**.
   - `brandforge-frontend` is stopped and recreated with the new Next.js build. Expected UI downtime: **~5–10 seconds**.

---

## Step 4 – Post-Update Read-Only Verification Plan

After the update is approved and executed, run these read-only checks:

1. **Backend Health & Readiness:**
   ```powershell
   Invoke-RestMethod http://localhost:8000/health
   Invoke-RestMethod http://localhost:8000/health/ready
   ```
2. **Frontend Availability:**
   ```powershell
   (Invoke-WebRequest -UseBasicParsing http://localhost:3000/).StatusCode
   ```
3. **PostgreSQL Connectivity & Alembic Version:**
   ```powershell
   docker exec brandforge-backend python -c "import os; from sqlalchemy import create_engine, text; c=create_engine(os.getenv('DATABASE_URL')).connect(); print('alembic:', c.execute(text('SELECT version_num FROM alembic_version')).fetchall()); print('posts:', c.execute(text('SELECT count(*) FROM scheduled_posts')).scalar())"
   ```
4. **Image Provider & Get Pronto Storage Status:**
   ```powershell
   docker exec brandforge-backend python -c "import json; from app.services.image_generator import get_image_provider_status; from app.services.media_storage import get_media_storage_status; print(json.dumps(get_image_provider_status(), indent=2)); print(json.dumps(get_media_storage_status(), indent=2))"
   ```
   *(Expected after update: `provider: "local_card"`, `model: "brandforge-card-v1"`, `storage_provider: "getpronto"`, `storage_configured: true`.)*
5. **Media Asset Counts & File Availability:**
   ```powershell
   docker exec brandforge-backend python -c "import os; from pathlib import Path; from sqlalchemy import create_engine, text; c=create_engine(os.getenv('DATABASE_URL')).connect(); rows=c.execute(text('SELECT id, storage_path, public_upload_status FROM media_assets')).fetchall(); print('total:', len(rows), 'on_disk:', sum(1 for r in rows if r.storage_path and Path(r.storage_path).exists()))"
   ```
6. **Scheduler Status & Duplicate Scheduler Protection:**
   ```powershell
   docker logs brandforge-backend --tail 50
   docker exec brandforge-backend python -c "from app.services.scheduler import is_scheduler_enabled; print('scheduler_enabled:', is_scheduler_enabled())"
   docker ps --format "table {{.Names}}\t{{.Status}}"
   ```
   *(Confirm `BackgroundScheduler loop started (interval: 30s)`, single `uvicorn` worker, and no separate `brandforge-worker` container running concurrently.)*
