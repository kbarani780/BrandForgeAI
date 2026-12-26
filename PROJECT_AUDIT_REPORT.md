# BrandForge AI — Comprehensive Project Audit Report

**Audit Date:** 2026-12-17 (Asia/Kolkata)  
**Repository Path:** `E:\BrandForgeAI`  
**Git Branch & HEAD:** `main` @ `0d5cf11` (`Your branch is up to date with 'origin/main'`, working tree clean)  
**Audit Scope:** Strict read-only inspection of codebase, Git history, tests, builds, database schemas, and running Docker environment. No source files, database records, OAuth tokens, or environment variables were modified.

---

## A. Executive Summary

BrandForge AI is a full-stack AI brand strategy and social media automation platform built with **FastAPI + SQLAlchemy + Alembic + PostgreSQL/SQLite** on the backend and **Next.js 14 (App Router) + TypeScript + Tailwind CSS** on the frontend.

### Overall Health
- **Automated Checks:**
  - Backend test suite (`python -m pytest -q`): **302 passed, 6 warnings** in `28.96s` (isolated via `tests/conftest.py` using mocked clients and temp SQLite).
  - Backend syntax/import check (`python -m compileall -q app` & `import app.main`): **Passed** (0 errors).
  - Frontend ESLint (`npm run lint`): **Passed** (`No ESLint warnings or errors`).
  - Frontend TypeScript (`npx tsc --noEmit`): **Passed** (0 errors).
  - Frontend Production Build (`npm run build`): **Passed** (14/14 routes compiled).
- **Key Strengths:**
  - Solid 4-stage AI Brand Strategy pipeline (`MarketResearchAgent` → `BrandPersonaAgent` → `PositioningAgent` → `CriticAgent`) with Pydantic validation and 1 automatic self-correction retry.
  - Hardened token encryption at rest (Fernet), secret log redaction across `root`/`uvicorn`/`httpx`/`httpcore`, atomic SQL publishing locks (`ScheduledPost`), and single-use DB-backed `OAuthState` with `HttpOnly` `SameSite=Lax` browser binding.
  - Real Get Pronto presigned upload + confirm + public HTTPS verification workflow (`app/services/media_storage.py`).
- **Top Critical/High Risks:**
  1. **Critical:** Zero authentication/authorization on any `/api/v1/*` endpoint.
  2. **High:** Local `brandforge.db` SQLite file is 5 Alembic revisions behind `head` (`9153c8e14d25` vs `f2c4d6e8a9b0`) and fails at runtime with `no such column` on `ScheduledPost`/`MediaAsset`.
  3. **High:** Running Docker container `brandforge-backend` is running an older image build (`cloudflare` image provider) out of sync with `HEAD` (`0d5cf11`, `local_card` provider), and a scheduled Instagram post (`bc71966b-58c1-44d6-bc5e-08c4d643f6fc`) has a missing local image file (`404 Not Found`) and no public HTTPS URL.
  4. **High:** SSRF risk in `is_public_https_url` / `verify_public_media_url` (no DNS-to-private-IP check) and unverified `external_url` media registration.
  5. **High:** `POST /api/v1/integrations/accounts/connect` accepts unverified Instagram/LinkedIn tokens without live API verification.
  6. **High:** Ephemeral unshared local disk between `brandforge-api` and `brandforge-worker` in `render.yaml` if Get Pronto is unconfigured or fails.
  7. **High:** Frontend timezone/status bugs in `calendar/page.tsx` (local TZ grid vs IST `postsByDate`, rejected-post resubmit bug), `chat/page.tsx` (`InlinePostEditor` UTC/local TZ corruption, missing CTA input), and `automations/page.tsx` (missing custom `brand_name`/`target_audience`, local TZ date parsing).

---

## B. Current Project Structure

```text
E:\BrandForgeAI
├── alembic/
│   ├── env.py
│   └── versions/               # 8 Alembic revisions (32aa5ca712a5 -> f2c4d6e8a9b0)
├── app/
│   ├── agents/                 # base.py, market_research.py, brand_persona.py, positioning.py, critic.py, orchestrator.py
│   ├── api/v1/                 # brand.py, automations.py, content.py, integrations.py, media.py, chat.py
│   ├── database/               # base.py, database.py, models.py
│   ├── schemas/                # brand.py, automation.py, content.py
│   ├── services/
│   │   ├── publisher/          # base.py, account_selector.py, manager.py, instagram.py, facebook.py, linkedin.py
│   │   ├── automation_builder.py, automation_runner.py
│   │   ├── card_renderer.py, image_generator.py, media_storage.py
│   │   ├── chat_orchestrator.py, content_engine.py, content_generator.py, content_lifecycle.py
│   │   ├── crypto.py, export_service.py, log_security.py, oauth_state.py, scheduler.py
│   │   └── facebook_oauth.py, facebook_page.py, instagram_oauth.py, linkedin_oauth.py
│   ├── main.py                 # FastAPI app factory, lifespan, CORS, health/ready, AI test
│   └── worker.py               # Standalone background worker with PostgreSQL advisory lock
├── backups/                    # .env.bak_*, brandforge_pg_20261216_170838.sql
├── documentation/              # 9 markdown docs (architecture, setup, demo, viva, limitations, etc.)
├── frontend/
│   ├── src/
│   │   ├── app/                # page.tsx, dashboard, create, strategies, chat, calendar, library, automations, integrations, settings, privacy-policy
│   │   ├── components/         # AppShell, Header, Sidebar, PostImagePanel, StatCard, StrategyCard, CopyButton, EmptyState, ThemeContext, MobileNavContext
│   │   ├── lib/                # api.ts, clipboard.ts
│   │   └── types/              # index.ts
│   ├── Dockerfile, next.config.mjs, package.json, tsconfig.json
├── tests/                      # 24 test modules (302 tests) + conftest.py
├── uploads/media/              # Local media directory (host dir currently empty; Docker uses named volume media_uploads)
├── brandforge.db               # Stale local SQLite DB (at Alembic rev 9153c8e14d25)
├── docker-compose.yml, docker-entrypoint.sh, Dockerfile, render.yaml, requirements.txt
└── .env, .env.example, .env.render.example
```

---

## C. Git and Friend's Change Analysis

Commit history on `main` (oldest to newest):
1. `4a5f717` — *Initial commit: BrandForge AI Automation Suite* (116 files): Core 4-agent brand strategy pipeline, Next.js frontend, OAuth/publishing, scheduler, Docker setup, 163+ initial tests.
2. `845dea7` — *fix: verify Facebook Page OAuth and support long profile URLs*: Facebook Page OAuth verification and `Text` column migration (`c4e8a91d2b10`).
3. `b889875` — *feat: add public BrandForge AI privacy policy page*: Added `frontend/src/app/privacy-policy/page.tsx`.
4. `d147e48` — *feat: add LinkedIn manual publishing, Render production hardening, and sharing docs*: LinkedIn manual mode, `app/worker.py`, `render.yaml`, `STRICT_PRODUCTION_OAUTH_URLS`, `/health/ready`.
5. `e7dbe3f` — *feat: improve chat streaming, full-content copying, and automation suite*: Added `ChatSession`, `ChatMessage`, `MediaAsset`, `chat_orchestrator.py`, `/api/v1/chat/*`, `/api/v1/media/*`, `/library` page, recurring scheduling (`occurrence_key`), migrations `d7a9f2014c8b` and `e1b2c3d4f5a6`.
6. `0d5cf11` — *feat: fix rescheduling, add AI content/image editing, and integrate Get Pronto public media hosting* (45 files, +6,285 / -675 lines):
   - Replaced third-party image APIs (Cloudflare/OpenAI) with local Pillow card renderer (`app/services/card_renderer.py`) + `local_card` provider.
   - Added `app/services/media_storage.py` (Get Pronto presign/PUT/confirm + public HTTPS verification) and Alembic migration `f2c4d6e8a9b0`.
   - Added `app/services/content_engine.py`, AI content improvement endpoints, `PostImagePanel.tsx`, and test suites (`test_getpronto_public_media_hosting.py`, `test_local_cards_and_content_engine.py`, `test_reschedule_publish_and_improve.py`).

**Regression / Sync Observation:** The local Docker container `brandforge-backend` is still running a pre-`0d5cf11` build (evidenced by `get_image_provider_status()` returning `provider: "cloudflare"` in the running container while `HEAD` implements `local_card`).

---

## D. New and Modified Features (Classification of 20 Core Capabilities)

| # | Feature | Classification | Evidence & Notes |
|---|---------|---------------|------------------|
| 1 | Four-agent brand strategy pipeline | **WORKING** | `app/agents/orchestrator.py` (`BrandStrategyOrchestrator`) runs 4 sequential agents; covered by `test_orchestrator.py`, `test_specialist_agents.py`, `test_brand_api.py`. |
| 2 | Brand strategy generation and export | **WORKING** | `POST /api/v1/brand/strategy` & `GET /api/v1/brand/strategy/{id}/export` (`pdf`, `json`, `markdown` via `export_service.py`). Live NVIDIA NIM call not verified in read-only audit. |
| 3 | AI chat and streaming responses | **PARTIALLY WORKING** | `app/api/v1/chat.py` + `chat_orchestrator.py` implement SSE streaming & session persistence; `frontend/src/lib/api.ts:818-840` has unhandled `JSON.parse` & duplicate fallback call; `chat/page.tsx` has `InlinePostEditor` TZ/CTA bugs. |
| 4 | Content draft generation | **WORKING** | `content_generator.py` & `content_engine.py` generate platform-tailored drafts via NVIDIA NIM + deterministic fallback; tested in `test_local_cards_and_content_engine.py`. |
| 5 | AI content improvement | **WORKING** | `POST /api/v1/content/posts/{post_id}/improve` & `content_engine.py`; tested in `test_reschedule_publish_and_improve.py`. |
| 6 | AI image generation and image editing | **PARTIALLY WORKING** | **Actual code (`HEAD`):** `local_card` (`brandforge-card-v1` via Pillow in `card_renderer.py`), NOT external AI. Editing/regeneration re-renders cards locally. **Running container:** older build using `cloudflare` (`@cf/black-forest-labs/flux-1-schnell`). |
| 7 | Media uploads and public hosting | **PARTIALLY WORKING** | `app/api/v1/media.py` supports file/base64/external URL uploads + `MediaAsset` persistence; `external_url` skips reachability/byte checks, `data_base64` lacks `max_length`, and `PostImageStatusResponse` omits `asset_id`. |
| 8 | Get Pronto integration | **PARTIALLY WORKING** | `app/services/media_storage.py` implements presign → PUT → confirm → public HTTPS verification (`test_getpronto_public_media_hosting.py` passes with mocks). Live Get Pronto API upload not verified (read-only); `render.yaml` lacks shared secret grouping for `GETPRONTO_API_KEY`. |
| 9 | Instagram OAuth and publishing | **PARTIALLY WORKING** | `instagram_oauth.py` & `publisher/instagram.py` implement Business/Unified Login OAuth and 4-step Graph API container publish (`test_instagram_oauth.py`, `test_instagram_publishing_hardening.py`). Live publish not tested; inspected post `bc71966b-...` is blocked by missing file (`404`) & missing public HTTPS URL. |
| 10 | Facebook OAuth and publishing | **PARTIALLY WORKING** | `facebook_oauth.py`, `facebook_page.py`, `publisher/facebook.py` (`test_facebook_oauth.py`, `test_facebook_integration.py`). Pending Page sessions are stored in local `/tmp` (breaks multi-instance), and image posts use `/{page_id}/feed` `link=` instead of `/{page_id}/photos`. |
| 11 | LinkedIn manual publishing | **WORKING** | Default `LINKEDIN_PUBLISHING_MODE=manual` prevents automated publishing in `scheduler.py` & `PublishingManager`, with copy/manual-mark endpoints (`test_linkedin_oauth.py`). |
| 12 | Content calendar and timezone handling | **PARTIALLY WORKING** | Backend `scheduler.py` (`to_utc`/`to_user_tz`, `Asia/Kolkata` default) works; frontend `calendar/page.tsx` mixes browser-local grid cells with IST `postsByDate`/`todayKey`, and `chat/page.tsx` corrupts `scheduled_time` across timezones. |
| 13 | Approval and rejection workflows | **PARTIALLY WORKING** | Backend transitions (`content_lifecycle.py`) work; frontend `calendar/page.tsx:588` ("Edit Draft & Resubmit" on rejected posts) fails to reset `status` from `rejected` back to `draft`. |
| 14 | Scheduling and background worker | **PARTIALLY WORKING** | `app/worker.py` uses PostgreSQL advisory locks; `BackgroundScheduler` in `scheduler.py` lacks advisory locks and `db.rollback()` on exceptions in `process_due_scheduled_posts`. |
| 15 | Automation workflows | **PARTIALLY WORKING** | Backend `automation_runner.py` + `occurrence_key` deduplication work (`test_automations.py`); frontend `automations/page.tsx` omits `brand_name` (custom)/`target_audience` inputs and parses dates in browser local TZ. |
| 16 | Database persistence and migrations | **PARTIALLY WORKING** | PostgreSQL + 8 Alembic migrations (`32aa5ca712a5` → `f2c4d6e8a9b0`) match `models.py`. Local `brandforge.db` SQLite is stuck at `9153c8e14d25` and crashes on `MediaAsset`/`ScheduledPost` queries. |
| 17 | API health and readiness | **WORKING** | `GET /health` returns `{"status":"healthy"}`; `GET /health/ready` checks DB connectivity (`SELECT 1`). |
| 18 | Frontend/backend integration | **PARTIALLY WORKING** | Core flows align, but `listScheduledPosts` sends ignored `strategy_id` & truncates at 50 posts, `PostImageStatusResponse` omits `asset_id`, and `settings/page.tsx` hardcodes AI status. |
| 19 | Render deployment readiness | **PARTIALLY WORKING** | `render.yaml` defines `brandforge-api`, `brandforge-worker`, and `brandforge-db` with `/health/ready` & `preDeployCommand: alembic upgrade head`, but lacks auth, shared media storage fallback, and `GETPRONTO_API_KEY` in `envVarGroups`. |
| 20 | Security, privacy, and multi-user readiness | **NOT IMPLEMENTED** (Auth/Multi-user) / **PARTIALLY WORKING** (Crypto/OAuth) | Token encryption, log redaction, CORS allowlisting, and OAuth state CSRF are strong, but **there is zero user authentication, authorization, or tenant isolation** anywhere in the API or DB. |

---

## E. Backend Audit

- **Entrypoint & Lifespan (`app/main.py`):** Configures `install_log_security_filters()`, CORS (`allow_origins` from `CORS_ORIGINS`, blocking `*` in production), `validate_token_encryption_config()`, `validate_oauth_callback_urls()`, optional SQLite `create_all`, and optional `BackgroundScheduler`.
- **API Routers (`app/api/v1/`):**
  - `brand.py`: Strategy generation, listing, retrieval, deletion, PDF/MD/JSON export.
  - `automations.py`: CRUD, pause/resume, manual run, execution history.
  - `content.py`: Scheduled post CRUD, approve/reject, reschedule, manual/auto publish, AI improve.
  - `integrations.py`: Social account listing, manual connect, disconnect, Instagram/Facebook/LinkedIn OAuth start & callbacks.
  - `media.py`: Upload (multipart/base64/external URL), generate, edit/regenerate, poll status, sync to Get Pronto, serve local bytes, delete.
  - `chat.py`: Chat session CRUD, synchronous message, SSE streaming message.
- **Key Gaps:** No auth/RBAC middleware; `list_posts` ignores `strategy_id`; `connect_account` skips live verification for Instagram/LinkedIn; `validate_oauth_callback_urls` skips LinkedIn URLs.

---

## F. Frontend Audit

- **Stack:** Next.js `14.2.35`, React 18, TypeScript, Tailwind CSS, `lucide-react`.
- **Pages (13 app routes + `_not-found`):** `/`, `/dashboard`, `/create`, `/strategies`, `/strategies/[strategy_id]`, `/chat`, `/calendar`, `/library`, `/automations`, `/integrations`, `/settings`, `/privacy-policy`.
- **Build & Static Analysis:** `next lint` (0 warnings/errors), `tsc --noEmit` (0 errors), `next build` (14/14 routes built).
- **Key Gaps:** Timezone mismatches in `calendar/page.tsx`, `chat/page.tsx`, and `automations/page.tsx`; rejected-post resubmit bug in `calendar/page.tsx`; missing `asset_id`/storage fields in `PostImagePanel.tsx`; client-only inquiry form on `/`; hardcoded AI status in `settings/page.tsx`; dark-mode-only styling on most workspace pages despite `ThemeContext`.

---

## G. AI Agents and Model Integrations

- **Pipeline (`app/agents/orchestrator.py`):** Sequential 4-agent pipeline (`MarketResearchAgent` → `BrandPersonaAgent` → `PositioningAgent` → `CriticAgent`) inheriting from `BaseAgent` (`app/agents/base.py`).
- **Provider & Model:** Uses `openai.AsyncOpenAI` pointed at **NVIDIA NIM** (`NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1`, `NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b`), with lazy client initialization, `temperature=0.3`, markdown/JSON fence stripping, Pydantic validation, and 1 automatic self-correction retry on validation/JSON failure.
- **Content & Chat (`content_generator.py`, `content_engine.py`, `chat_orchestrator.py`):** Uses NVIDIA NIM (`NVIDIA_API_KEY` / `NVIDIA_MODEL`) with deterministic template fallbacks when `NVIDIA_API_KEY` is absent or calls fail. Note: `content_generator.py:301-327` contains a dead/truncated duplicate `generate_posts_with_ai` shadowed at line 517.

---

## H. Image Generation and Media Storage

- **Actual Image Generation Provider in Current Code (`HEAD` `0d5cf11`):**
  - **Provider:** `local_card` (`app/services/image_generator.py` + `app/services/card_renderer.py`), **NOT** Cloudflare Workers AI or OpenAI.
  - **Model:** `"brandforge-card-v1"` (local Pillow-rendered branded graphic cards, `jpeg` format, 1024x1024 for Instagram, 1536x1024 for Facebook/LinkedIn).
  - **Configuration Variables:** `IMAGE_AUTO_GENERATE` (`true`/`false`), `IMAGE_PROVIDER` (status reports `local_card` or `none` if `IMAGE_AUTO_GENERATE=false`), `MEDIA_STORAGE_DIR` (defaults to `/app/uploads/media` or `uploads/media`).
  - **Local vs External & Fallback:** Completely **local** (in-process Pillow rendering; no third-party image API calls or quotas).
  - **Important Environment Drift Note:** The currently running `brandforge-backend` Docker container is running an older pre-`0d5cf11` image where `get_image_provider_status()` reports `provider: "cloudflare"`, `model: "@cf/black-forest-labs/flux-1-schnell"`.
- **Actual Media Hosting Provider:**
  - **Configured Provider:** `MEDIA_STORAGE_PROVIDER=getpronto` (`app/services/media_storage.py`), supporting **Get Pronto** (`https://api.getpronto.io/v1`) with **local disk fallback** (`local`).
  - **Public HTTPS URLs:** Supported via Get Pronto (`presign` → `PUT` → `confirm` → unauthenticated HTTPS verification) or `MEDIA_PUBLIC_BASE_URL` (must be public non-localhost HTTPS). When `GETPRONTO_API_KEY` is missing/fails and `MEDIA_PUBLIC_BASE_URL` is unset, assets remain `local_only` (`/api/v1/media/{asset_id}`), which **cannot** be auto-published to Instagram or Facebook.
- **Live Preflight Observation (`bc71966b-58c1-44d6-bc5e-08c4d643f6fc`):** Associated `MediaAsset` `8ed2aed9-d1e2-4986-8d3b-6792466841f9` has `public_upload_status="local_only"`, `public_https_url=null`, and its file `/app/uploads/media/8ed2aed9d1e249868d3b6792466841f9.jpg` is missing from the container volume (`HTTP 404`).

---

## I. Social Media Integrations

- **Instagram (`instagram_oauth.py`, `publisher/instagram.py`):** Supports Instagram Business Login (`graph.instagram.com`) and Meta Unified Login (`graph.facebook.com/v21.0`). Publishes via 4-step container flow (`POST /{id}/media` → poll `FINISHED` → `POST /{id}/media_publish` → `GET /{id}?fields=permalink`). Requires Professional (Creator/Business) account and a genuinely public HTTPS image URL.
- **Facebook (`facebook_oauth.py`, `facebook_page.py`, `publisher/facebook.py`):** OAuth selects Facebook Pages (`pages_show_list`, `pages_read_engagement`, `pages_manage_posts`). Pending Page selection sessions are stored on local temp disk (`/tmp/brandforge_fb_oauth_sessions`). Image posts send `link=url` to `/{page_id}/feed` rather than `POST /{page_id}/photos`.
- **LinkedIn (`linkedin_oauth.py`, `publisher/linkedin.py`):** OIDC + `w_member_social`. Defaults to `LINKEDIN_PUBLISHING_MODE=manual`, blocking automated scheduler/API publishing and providing copy/manual-mark workflows.

---

## J. Database and Migrations

- **ORM Models (`app/database/models.py`):** 9 tables (`brand_strategies`, `automations`, `automation_executions`, `scheduled_posts`, `social_accounts`, `oauth_states`, `media_assets`, `chat_sessions`, `chat_messages`).
- **Alembic Migrations (`alembic/versions/`):** 8 sequential migrations from `32aa5ca712a5` to `f2c4d6e8a9b0` (`head`). Migration chain matches `models.py` for PostgreSQL.
- **Local SQLite Drift:** `E:\BrandForgeAI\brandforge.db` is at `alembic_version = '9153c8e14d25'` (5 revisions behind `head`) and lacks columns such as `scheduled_posts.social_account_id` and `media_assets.storage_provider`.

---

## K. Docker and Deployment

- **Local Docker (`docker-compose.yml`):** Runs `brandforge-postgres` (`postgres:16-alpine`), `brandforge-backend` (FastAPI + in-process `BackgroundScheduler` + `media_uploads` volume), and `brandforge-frontend` (Next.js). Currently `brandforge-backend` is running an older image predating commit `0d5cf11`.
- **Render (`render.yaml`):** Blueprint defines `brandforge-db` (Postgres 16), `brandforge-api` (`preDeployCommand: alembic upgrade head`, `ENABLE_BACKGROUND_SCHEDULER=false`, health check `/health/ready`), and `brandforge-worker` (`python -m app.worker` with Postgres advisory lock).
- **Frontend (`frontend/Dockerfile`):** Copies full `node_modules` (including `devDependencies`) into final image instead of using `output: 'standalone'` or `npm prune --omit=dev`.

---

## L. Test Results

| Check | Command | Result | Details |
|-------|---------|--------|---------|
| Backend Test Suite | `.venv\Scripts\python.exe -m pytest -q` | **PASS** | **302 passed, 6 warnings** in `28.96s` (note: running `.venv\Scripts\pytest.exe` directly fails collection without `PYTHONPATH=.` due to `No module named 'app'`). |
| Python Syntax/Import | `.venv\Scripts\python.exe -m compileall -q app` & `import app.main` | **PASS** | Exit code `0`, `app.main imported ok`. |
| Frontend ESLint | `npm run lint` (in `frontend/`) | **PASS** | `✔ No ESLint warnings or errors`. |
| Frontend TypeScript | `npx tsc --noEmit` (in `frontend/`) | **PASS** | Exit code `0`, 0 errors. |
| Frontend Prod Build | `npm run build` (in `frontend/`) | **PASS** | Exit code `0`, 14/14 routes compiled. |

---

## M. Bugs and Risks (Prioritized)

### Critical
1. **No Authentication or Authorization on Any API Endpoint**
   - **Location:** `app/main.py` (`create_app`, L375–420) and all routers in `app/api/v1/*.py`
   - **Explanation & Evidence:** Every `/api/v1/*` route (reading strategies/accounts/chat, publishing posts, connecting/disconnecting social accounts, triggering LLM calls, deleting data) is publicly accessible without auth.
   - **Recommended Fix:** Add FastAPI authentication (`Depends(...)` / JWT or session auth) and user/tenant ownership checks across all sensitive read and mutating routes.

### High
2. **Local SQLite `brandforge.db` Schema Drift (`alembic_version = 9153c8e14d25` vs `head` `f2c4d6e8a9b0`)**
   - **Location:** `brandforge.db`, `app/main.py` (`lifespan`, L214–215), `app/database/models.py` (`MediaAsset` L382–437, `ScheduledPost`)
   - **Explanation & Evidence:** Querying `ScheduledPost` or `MediaAsset` against `brandforge.db` raises `sqlite3.OperationalError: no such column` because `create_all` does not `ALTER` existing tables.
   - **Recommended Fix:** Run `alembic upgrade head` on local SQLite (or recreate `brandforge.db` via Alembic) and avoid relying on `create_all` for existing DBs.

3. **Running Docker Container Out of Sync with `HEAD` & Missing Media File on Scheduled Post**
   - **Location:** `brandforge-backend` container, `app/services/image_generator.py`, `/app/uploads/media/`
   - **Explanation & Evidence:** `brandforge-backend` reports `IMAGE_PROVIDER=cloudflare` (`@cf/black-forest-labs/flux-1-schnell`) from a pre-`0d5cf11` image, while `HEAD` uses `local_card`. Post `bc71966b-58c1-44d6-bc5e-08c4d643f6fc` points to `/api/v1/media/8ed2aed9-d1e2-4986-8d3b-6792466841f9`, whose file is missing from `/app/uploads/media/` (`HTTP 404`) and has `public_https_url=null`.
   - **Recommended Fix:** Rebuild Docker images from `HEAD` and restore/regenerate missing media + upload to public HTTPS hosting.

4. **SSRF Risk & Unverified `external_url` in Media Service**
   - **Location:** `app/services/image_generator.py` (`is_public_https_url` L151–185, `verify_public_media_url` L192–249), `app/api/v1/media.py` (`upload_media_asset` L250–288)
   - **Explanation & Evidence:** `is_public_https_url` only parses the URL string without resolving DNS, leaving `verify_public_media_url` vulnerable to DNS-to-private-IP / wildcard DNS (`nip.io`) SSRF. `upload_media_asset` trusts `external_url` without calling `verify_public_media_url` or inspecting image bytes.
   - **Recommended Fix:** Resolve DNS A/AAAA records and block private/loopback/link-local IPs before outbound `httpx` requests, and validate `external_url` via `verify_public_media_url`.

5. **Unverified Tokens Accepted by `POST /api/v1/integrations/accounts/connect`**
   - **Location:** `app/api/v1/integrations.py` (`connect_account`, L1145–1263)
   - **Explanation & Evidence:** Only `facebook` verifies credentials live; `instagram` and `linkedin` trust caller-supplied `account_id`, `access_token`, `account_type`, `publishing_supported`, and `verified_scopes`.
   - **Recommended Fix:** Verify Instagram/LinkedIn tokens against their `/me` / `/v2/userinfo` endpoints before persisting `is_active=True`.

6. **Ephemeral Unshared Local Media Fallback Between `brandforge-api` and `brandforge-worker` on Render**
   - **Location:** `render.yaml` (L37–148), `app/services/image_generator.py` (`save_media_asset_bytes`, L624–732)
   - **Explanation & Evidence:** Separate containers have no shared disk; if Get Pronto fails on `brandforge-worker`, locally saved images cannot be served by `brandforge-api`. Also `GETPRONTO_API_KEY` is not in `envVarGroups`.
   - **Recommended Fix:** Put `GETPRONTO_API_KEY` in `brandforge-shared-secrets` and fail/alert loudly on worker if public object storage is unavailable.

7. **Frontend Calendar Timezone Mismatch & Rejected-Post Resubmit Bug**
   - **Location:** `frontend/src/app/calendar/page.tsx` (L562–588, L656–658, L844–922)
   - **Explanation & Evidence:** Grid cells use browser local time while `postsByDate`/`todayKey` use `Asia/Kolkata`, shifting dates/today highlights outside IST. `openEditModal` sets `editorOriginalStatus` to `"draft"` after overriding `post.status`, so `PUT` omits `status: "draft"` and leaves rejected posts `"rejected"`.
   - **Recommended Fix:** Compute grid `dateKey`s in `Asia/Kolkata` and preserve the original `"rejected"` status in `editorOriginalStatus`.

8. **Frontend Chat `InlinePostEditor` Timezone Corruption & Missing CTA Input**
   - **Location:** `frontend/src/app/chat/page.tsx` (`InlinePostEditor`, L122–232, L790–797)
   - **Explanation & Evidence:** Slices UTC ISO strings into `datetime-local` and parses back with `new Date(scheduledTime).toISOString()` (browser local TZ), shifting `scheduled_time` on save. `cta` state has no rendered `<input>`.
   - **Recommended Fix:** Format/parse `scheduled_time` using the selected workspace `timezone` and render a CTA `<input>`.

9. **Frontend Automations Modal Missing Fields & Local-TZ Date Parsing**
   - **Location:** `frontend/src/app/automations/page.tsx` (L45, L203, L215–254, L652–1094)
   - **Explanation & Evidence:** Create modal hardcodes `target_audience` and lacks `brand_name` for custom brands; `start_date`/`end_date` use browser local TZ; Edit modal resets non-listed timezones.
   - **Recommended Fix:** Add custom `brand_name` and `target_audience` inputs, parse dates in `newForm.timezone`, and preserve existing IANA timezone options.

### Medium
10. **`listScheduledPosts` Sends Ignored `strategy_id` & Truncates Calendar at 50 Posts** (`frontend/src/lib/api.ts:361-377`, `app/api/v1/content.py:137-168`, `calendar/page.tsx`) — Add `strategy_id` filter to `list_posts` and pass `limit: 200` / paginate.
11. **`parseErrorMessage` Hardcodes Strategy-Specific 404/422 Messages** (`frontend/src/lib/api.ts:71-76`) — Generalize fallback error strings.
12. **`streamChatMessage` Unhandled `JSON.parse` & Duplicate Turn on Null `response.body`** (`frontend/src/lib/api.ts:818-840`) — Add `try/catch` and throw `ApiError` instead of re-calling `sendChatMessage`.
13. **`PostImagePanel` / `PostImageStatusResponse` Missing `asset_id` & Storage Fields** (`app/api/v1/media.py:185-205`, `frontend/src/components/PostImagePanel.tsx:95,174-190`) — Include `asset_id` and storage fields in status response and state sync.
14. **Dead/Truncated Duplicate `generate_posts_with_ai`** (`app/services/content_generator.py:301-327` vs `L517-646`) — Remove dead definition at L301–327.
15. **Missing `db.rollback()` in `process_due_scheduled_posts` Exception Handler** (`app/services/scheduler.py:155-161`) — Add `db.rollback()` in `except Exception`.
16. **Facebook Image Posts Use `/{page_id}/feed` `link=` Instead of `/{page_id}/photos`** (`app/services/publisher/facebook.py:150-192`) — Use `/{page_id}/photos` for native image posts.
17. **Facebook Pending Page Sessions Stored in Local Temp Disk** (`app/services/facebook_oauth.py:588-650`) — Move pending sessions to DB for multi-instance compatibility.
18. **`BackgroundScheduler._loop` Lacks PostgreSQL Advisory Lock** (`app/services/scheduler.py:226-247`) — Reuse `_advisory_sweep_lock` from `app/worker.py`.
19. **`validate_oauth_callback_urls` Omits LinkedIn URLs** (`app/main.py:130-159`) — Validate `LINKEDIN_*` URLs when `LINKEDIN_PUBLISHING_MODE=api`.
20. **Unbounded `data_base64` in `MediaUploadRequest`** (`app/api/v1/media.py:114-130`) — Add `max_length=12_000_000`.
21. **Personal IG/FB Connect Modal Requires Token & Hides Multiple Accounts** (`frontend/src/app/integrations/page.tsx:294,351-355,1029-1067`) — Support tokenless personal/manual mode and render all active accounts per platform.
22. **Client-Only Landing Contact Form & Hardcoded Settings Status** (`frontend/src/app/page.tsx:170-185`, `frontend/src/app/settings/page.tsx:48-118`) — Wire settings to backend status endpoints.
23. **Outdated `documentation/*.md`** (`documentation/known_limitations.md:43`, `production_environment_variables.md`, `documentation_audit_report.md`) — Update docs to reflect `MediaAsset`, Get Pronto, `local_card`, and 302 tests.

### Low
24. **`Pillow` Not Explicitly Listed in `requirements.txt` & Stale OpenRouter Comment** (`requirements.txt:7,25`, `app/services/card_renderer.py:21`).
25. **Unused `DashboardStats` & Non-Existent `ScheduledPost.scheduled_at` Type** (`frontend/src/types/index.ts:99-104,188`).
26. **`frontend/Dockerfile` Copies `devDependencies`** (`frontend/Dockerfile:15-16,49-51`, `frontend/next.config.mjs`).
27. **`frontend/.env.example` (`127.0.0.1`) vs `.env.local.example` (`localhost`) Mismatch**.
28. **Hardcoded Vercel URL / Personal Email in `privacy-policy/page.tsx` & Missing Light-Mode Variants Across Workspace Pages**.

---

## N. Missing or Incomplete Features

- User authentication, login/registration, and multi-tenant data isolation (`user_id` ownership).
- Automated LinkedIn publishing (currently gated to `manual` mode pending LinkedIn app approval).
- Live backend diagnostics wired into `frontend/src/app/settings/page.tsx`.
- Backend endpoint for the landing page contact/demo inquiry form.

---

## O. Security and Production Readiness

- **Strong:** Fernet encryption for OAuth tokens, startup secret validation in production, comprehensive log redaction, single-use DB `OAuthState` with `HttpOnly` cookie binding, path-traversal checks in `get_media_file`, and strict CORS allowlisting.
- **Blocking Production Gaps:** Missing API authentication/authorization, SSRF DNS validation gap on media URLs, unverified `connect_account` tokens for IG/LinkedIn, and local temp-file Facebook OAuth sessions.

---

## P. Recommended Next Steps

1. **Immediate (Before Any Public Deployment):** Add API authentication/authorization and fix SSRF DNS validation + `connect_account` token verification.
2. **Environment Sync:** Rebuild `brandforge-backend` Docker image from `HEAD` (`0d5cf11`), run `alembic upgrade head` on any SQLite DB in use, and restore/regenerate missing media for post `bc71966b-58c1-44d6-bc5e-08c4d643f6fc` with Get Pronto public hosting.
3. **Frontend Fixes:** Fix `calendar/page.tsx` (IST grid + rejected resubmit), `chat/page.tsx` (timezone + CTA), `automations/page.tsx` (custom brand/audience + TZ), `PostImagePanel.tsx` (`asset_id`), and `lib/api.ts` (`streamChatMessage`, `listScheduledPosts`).
4. **Backend Hardening:** Add `db.rollback()` in `scheduler.py`, remove dead `generate_posts_with_ai`, move FB pending sessions to DB, and fix `FacebookPublisher` photo posting.

---

## Q. Exact Files to Modify for Each Recommended Fix

| Fix Area | Exact Files to Modify |
|----------|-----------------------|
| API Auth & Multi-User Isolation | `app/main.py`, `app/database/models.py`, new `alembic/versions/*.py`, `app/api/v1/{brand,automations,content,integrations,media,chat}.py`, `frontend/src/lib/api.ts` |
| Local SQLite Schema Sync | `brandforge.db` (via `alembic upgrade head`), `app/main.py` |
| SSRF & Media Upload Validation | `app/services/image_generator.py`, `app/api/v1/media.py` |
| `connect_account` & LinkedIn OAuth URL Validation | `app/api/v1/integrations.py`, `app/main.py` |
| Render Shared Secrets & Facebook Multi-Instance OAuth | `render.yaml`, `app/services/facebook_oauth.py` |
| Scheduler Rollback & Advisory Lock | `app/services/scheduler.py`, `app/worker.py` |
| Dead Code & Facebook Native Photo Publish | `app/services/content_generator.py`, `app/services/publisher/facebook.py` |
| Frontend Calendar, Chat, Automations, Integrations, API Client | `frontend/src/app/calendar/page.tsx`, `frontend/src/app/chat/page.tsx`, `frontend/src/app/automations/page.tsx`, `frontend/src/app/integrations/page.tsx`, `frontend/src/components/PostImagePanel.tsx`, `frontend/src/lib/api.ts`, `frontend/src/types/index.ts`, `app/api/v1/content.py`, `app/api/v1/media.py` |
| Packaging, Dependencies & Docs | `requirements.txt`, `frontend/Dockerfile`, `frontend/next.config.mjs`, `frontend/.env.example`, `documentation/{known_limitations,production_environment_variables,documentation_audit_report,final_year_project_report,viva_preparation_qa}.md` |
