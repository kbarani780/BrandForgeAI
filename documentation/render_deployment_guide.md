# BrandForge AI – Render Deployment Guide (Phase 1)

This guide defines the Render Blueprint and manual setup steps for hosting the BrandForge AI backend, dedicated scheduler worker, and managed PostgreSQL database while keeping the frontend on Vercel.

---

## 1. Proposed Architecture

- **Frontend (existing):** Vercel (`https://brand-forge-ai-weld.vercel.app` initially, or `https://app.<approved-domain>` once a custom domain is configured).
- **Web API (`brandforge-api`):** Render Docker Web Service (`./Dockerfile`) running Uvicorn behind Render's TLS reverse proxy with `--proxy-headers`, `ENABLE_BACKGROUND_SCHEDULER=false`, `RUN_MIGRATIONS_ON_STARTUP=false`, OpenAPI/Swagger disabled, and `GET /health/ready` health checks.
- **Scheduler Worker (`brandforge-worker`):** Render Docker Background Worker (`python -m app.worker`, `ENABLE_BACKGROUND_SCHEDULER=true`, no HTTP port) using a PostgreSQL advisory lock (`pg_try_advisory_lock`) plus atomic SQL post locks so only one sweep runs at a time.
- **Database (`brandforge-db`):** Render Managed PostgreSQL 16 (`basic-256mb` minimum for persistent storage; Free Postgres expires after 30 days with no backups).

---

## 2. Service Definitions (`render.yaml`)

| Service | Type | Plan | Build / Image | Pre-Deploy / Start Command | Health Check |
|---|---|---|---|---|---|
| `brandforge-api` | Web Service (`docker`) | `starter` | `./Dockerfile` | Pre-Deploy: `alembic upgrade head`<br>Start: default entrypoint (`uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers`) | `GET /health/ready` |
| `brandforge-worker` | Background Worker (`docker`) | `starter` | `./Dockerfile` | Start (`dockerCommand`): `python -m app.worker` | N/A (no public port) |
| `brandforge-db` | Managed PostgreSQL 16 | `basic-256mb` | Render Managed | Managed Postgres 16 | Managed internal check |

---

## 3. Stable Meta OAuth Callback Plan

Once `brandforge-api` (and optional custom domain `api.<approved-domain>`) is active:

1. **Production Callback URIs (environment variables on `brandforge-api`):**
   - `FACEBOOK_REDIRECT_URI=https://api.<approved-domain>/api/v1/integrations/facebook/callback`
   - `INSTAGRAM_REDIRECT_URI=https://api.<approved-domain>/api/v1/integrations/instagram/callback`
   - *(Before attaching a custom domain, you can temporarily use `https://<render-api-service>.onrender.com/api/v1/integrations/{facebook,instagram}/callback`.)*
2. **Frontend Return URLs:**
   - `FACEBOOK_FRONTEND_REDIRECT_URL=https://brand-forge-ai-weld.vercel.app/integrations` *(or `https://app.<approved-domain>/integrations`)*
   - `INSTAGRAM_FRONTEND_REDIRECT_URL=https://brand-forge-ai-weld.vercel.app/integrations`
3. **Manual Meta Developer Console Actions (Required ONLY after deployment & approval):**
   - Register the exact HTTPS callback URLs under **Valid OAuth Redirect URIs** for both Facebook Login for Business (`1162632833214582`) and Instagram (`2251632666237044`).
   - Do **not** remove existing local/tunnel entries until production verification succeeds.

---

## 4. Settings Requiring Manual Configuration After Approval

1. Review `render.yaml` and create the Render workspace/Blueprint services only after explicit approval.
2. Enter secret environment variables marked `sync: false` in Render Dashboard (never commit them to Git):
   - `TOKEN_ENCRYPTION_SECRET` (fresh 44-char Fernet key)
   - `CORS_ORIGINS`
   - `NVIDIA_API_KEY`
   - `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_CONFIG_ID`, `INSTAGRAM_REDIRECT_URI`, `INSTAGRAM_FRONTEND_REDIRECT_URL`
   - `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`, `FACEBOOK_CONFIG_ID`, `FACEBOOK_REDIRECT_URI`, `FACEBOOK_FRONTEND_REDIRECT_URL`
3. Update Vercel `NEXT_PUBLIC_API_BASE_URL` when connecting the authenticated workspace in Phase 2/deploying frontend updates.
4. Register custom DNS CNAME/ALIAS records (`app.<approved-domain>` -> Vercel, `api.<approved-domain>` -> Render) if a custom domain is approved.

---

## 5. Local Development & Rollback

- **Local workflow stays unchanged:** `docker compose up -d --build` continues running `brandforge-postgres`, `brandforge-backend` (with `RUN_MIGRATIONS_ON_STARTUP=true` and `ENABLE_BACKGROUND_SCHEDULER=true` by default), and `brandforge-frontend` locally with zero impact from `render.yaml`.
- **Rollback on Render:**
  1. Re-deploy or roll back the previous working commit/image in Render Dashboard (`brandforge-api` and `brandforge-worker`).
  2. If a schema migration must be reversed, run `alembic downgrade <target_revision>` manually from a one-off Render shell against a verified database snapshot before restoring the previous image.
