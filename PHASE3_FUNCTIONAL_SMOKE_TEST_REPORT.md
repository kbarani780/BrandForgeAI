# BrandForge AI – Phase 3: Functional Smoke Test Report

**Executed:** 2026-12-17 15:16–15:26 IST (`Asia/Kolkata`)  
**Repository:** `E:\BrandForgeAI` (`main` @ `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`)  
**Mode:** Strict read-only smoke test (single clearly labelled test draft created; no publishing, scheduling, approvals, automation execution, media uploads, social account changes, migrations, code edits, deployments, or Docker restarts).

---

## Executive Summary

| Area | Status | Summary |
|---|---|---|
| **1. Initial Safety Checks** | **PASS (with baseline note)** | Containers healthy, Git `main` @ `0d5cf119...`, Alembic `f2c4d6e8a9b0`, volumes attached. Note: 3 active automations ran at `09:43:15Z` on container startup prior to testing, raising `scheduled_posts` from 54→57, `automation_executions` from 51→54, and `media_assets` from 11→14. |
| **2. Frontend Checks** | **PASS (with warnings)** | All 8 tested routes (`/`, `/dashboard`, `/strategies`, `/automations`, `/calendar`, `/library`, `/chat`, `/settings`) returned HTTP `200` with `0` console errors, `0` uncaught exceptions, and `0` failed API requests. Minor `404` on `/favicon.ico` and `9` `net::ERR_BLOCKED_BY_ORB` image errors on `/library`. |
| **3. Backend & AI Checks** | **PASS** | `/health` and `/health/ready` returned `200`. `/api/v1/status` confirmed NVIDIA NIM configured (`nvidia/nemotron-3.5-lightning-30b-a3b`). Minimal `POST /api/v1/ai-test` (`"Reply with OK"`) returned `"OK"` (consumed minimal provider credits/tokens). |
| **4. Safe Draft Test** | **PASS** | Created 1 test draft (`id: 8b38161b-9440-4add-8212-a8823bf0260f`, `brand_name: "[TEST] Phase 3 Smoke Test"`, `status: "draft"`, `approval_status: "pending"`, `generate_image: false`). Verified in `GET /api/v1/content/posts?status=draft` and `/calendar` UI List View (Draft filter). |
| **5. Media Checks** | **PASS (with pre-existing warning)** | All 5 pre-existing local `.jpg` files on `/app/uploads/media` returned HTTP `200` via `/api/v1/media/{id}`. Get Pronto storage configured and active (`storage_provider: "getpronto"`, `storage_configured: true`). 6 older `local` `media_assets` records still lack files on disk. |
| **6. Automation & Scheduler Checks** | **PASS** | Single `uvicorn` process (`PID 1`), single `BackgroundScheduler` loop (`interval: 30s`), no separate worker container. 19 automations total: `13` active, `6` paused (CareerLaunch automations remain paused). |
| **7. Social Integration Checks** | **PASS (with OAuth URL warning)** | Facebook (`Taromeka`, verified) and Instagram (`@southcultentertainment`, active) connected. LinkedIn active in Manual Publishing Mode (`LINKEDIN_CLIENT_ID`/`SECRET` unset). Ephemeral Quick Tunnel (`trycloudflare.com`) OAuth warning remains in logs. |
| **8. Final Verification** | **PASS** | Final `scheduled_posts` count is `58` (`57` pre-test + `1` test draft). All other 8 table counts match Phase 3 start counts. Git HEAD and working tree source files untouched. |

---

## 1. Initial Safety Checks

- **Docker Containers (`docker ps`):**
  - `brandforge-frontend`: `Up 3 minutes (healthy)` (`127.0.0.1:3000->3000/tcp`)
  - `brandforge-backend`: `Up 3 minutes (healthy)` (`127.0.0.1:8000->8000/tcp`)
  - `brandforge-postgres`: `Up 3 minutes (healthy)` (`127.0.0.1:5432->5432/tcp`)
- **Git State:** Branch `main`, `HEAD` at `0d5cf119ffc9010a490e908f9c5e206feb9b75cc`.
- **PostgreSQL Migration Version:** `alembic_version.version_num = f2c4d6e8a9b0`.
- **Attached Volumes (`docker inspect`):**
  - `brandforge-postgres`: `brandforgeai_postgres_data` mounted at `/var/lib/postgresql/data` (`rw`).
  - `brandforge-backend`: `brandforgeai_media_uploads` mounted at `/app/uploads` (`rw`).
- **Pre-Test Database Counts:**
  - `scheduled_posts`: `57` (+3 vs Phase 2B baseline `54` due to 3 due active automations executing at `2026-12-17 09:43:15Z` on container startup)
  - `automation_executions`: `54` (+3 vs Phase 2B baseline `51`)
  - `automations`: `19`
  - `chat_messages`: `21`
  - `media_assets`: `14` (+3 vs Phase 2B baseline `11`, generated for the 3 startup automation posts)
  - `brand_strategies`: `3`
  - `chat_sessions`: `3`
  - `social_accounts`: `2`
  - `oauth_states`: `0`

---

## 2. Frontend Checks

Verified via HTTP `GET` checks and headless Google Chrome (`--headless=new` via CDP) across all requested routes:

| Route | HTTP Status | Console Errors | Uncaught Exceptions | HTTP >= 400 / Failed Requests |
|---|---|---|---|---|
| `/` | `200` | `0` | `0` | `1` (`GET /favicon.ico` → `404 Not Found`) |
| `/dashboard` | `200` | `0` | `0` | `0` |
| `/strategies` | `200` | `0` | `0` | `0` |
| `/automations` | `200` | `0` | `0` | `0` |
| `/calendar` | `200` | `0` | `0` | `0` |
| `/library` | `200` | `0` | `0` | `9` (`net::ERR_BLOCKED_BY_ORB` on `Image` requests) |
| `/chat` | `200` | `0` | `0` | `0` |
| `/settings` | `200` | `0` | `0` | `0` |

Additional routes `/integrations` and `/create` also returned HTTP `200` on direct check. Frontend container logs (`brandforge-frontend`) showed clean Next.js `14.2.35` startup with no runtime errors.

---

## 3. Backend and AI Checks

- **`GET /health`:** `200 OK` → `{"status":"healthy"}`
- **`GET /health/ready`:** `200 OK` → `{"status":"ready","database":"connected"}`
- **`GET /api/v1/status`:** `200 OK` → `active_provider: "nvidia"`, `api_key_configured: true`, `model_configured: true`, `base_url: "https://integrate.api.nvidia.com/v1"`, `model: "nvidia/nemotron-3.5-lightning-30b-a3b"`. No secrets or keys exposed.
- **Minimal Live AI Connectivity Test (`POST /api/v1/ai-test`):**
  - Payload: `{"message":"Reply with OK"}`
  - Response: `{"model":"nvidia/nemotron-3.5-lightning-30b-a3b","answer":"OK"}`
  - **Credit Consumption:** Yes — this single minimal inference request consumed a negligible amount of NVIDIA NIM API credits/tokens.

---

## 4. Safe Draft Test

- **Test Brand / Content:** Created without linking to any real `strategy_id`, `automation_id`, or `social_account_id`, using `brand_name: "[TEST] Phase 3 Smoke Test"` and `generate_image: false` to avoid media creation.
- **Created Post Details (`POST /api/v1/content/posts`):**
  - **Post ID:** `8b38161b-9440-4add-8212-a8823bf0260f`
  - **Platform:** `linkedin`
  - **Headline:** `[TEST] Phase 3 Functional Smoke Test Draft`
  - **Status:** `draft`
  - **Approval Status:** `pending`
  - **Scheduled Time:** `null`
- **Verification:**
  - Confirmed present in `GET /api/v1/content/posts?status=draft&limit=50`.
  - Confirmed visible in `/calendar` UI when switched to List View and filtered to `draft`.
  - Note: Default `GET /api/v1/content/posts` without filters uses `limit=50`, so with 58 total posts the new draft appears when filtering by `status=draft`.
  - Not scheduled, approved, submitted for approval, or published. No pre-existing posts were edited or deleted.

---

## 5. Media Checks

- **Get Pronto & Image Provider Status (`GET /api/v1/media/status`):**
  - `provider`: `"local_card"`, `model`: `"brandforge-card-v1"`, `configured`: `true`, `available`: `true`, `auto_generate_enabled`: `true`.
  - `storage_provider`: `"getpronto"`, `storage_configured`: `true`, `storage_public_domain_configured`: `true`, `public_media_https_configured`: `true`, `storage_configuration_error`: `null`.
- **Media Assets & Local JPG Verification:**
  - `14` total `media_assets` rows in PostgreSQL (`8` with `.jpg` files present in `/app/uploads/media`: the `5` pre-existing files from Dec 16 + `3` generated by the startup automation run at `09:43Z`).
  - All `5` pre-existing local `.jpg` files returned HTTP `200` via `GET /api/v1/media/{id}`:
    - `91731e25-6dbd-46ee-bc55-6084afd3b391` → `200`
    - `5b2f5806-54bd-4bd5-91ed-164356900ffe` → `200`
    - `e4fee03c-9949-4dee-862a-24e890b428cf` → `200`
    - `e536efc2-2dcc-48de-8299-4b6fcaf160e0` → `200`
    - `47cd42d8-de6b-4121-bd57-38f365b8e79b` → `200`
- **Warning:** `/library` produced `9` `net::ERR_BLOCKED_BY_ORB` `Image` errors in headless Chrome (expected for older `media_assets` records missing files on disk or pointing to stale/cross-origin URLs).

---

## 6. Automation and Scheduler Checks

- **Single Scheduler Verification:**
  - `brandforge-backend` runs a single `uvicorn` process (`PID 1`: `/usr/local/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips=127.0.0.1`).
  - No separate `brandforge-worker` container is running.
  - Logs confirm `BackgroundScheduler loop started (interval: 30s)` started once in the current container lifecycle.
- **Automation Counts (`GET /api/v1/automations`):**
  - `19` total automations: **`13` active**, **`6` paused**.
  - All `6` paused `CareerLaunch` automations (`f648b287...`, `378dab18...`, `420c86c8...`, `8a645ead...`, `8b8337ef...`, `37b0b137...`) remain `paused` and did not execute.
- **Recent Execution History (`automation_executions`):**
  - Most recent 3 executions (`a65238fd...`, `754bcd8e...`, `bcd5aa26...`) ran at `2026-12-17 09:43:15Z` (`status: success`, `execution_type: scheduled`, `items_generated: 1`, `items_published: 0`).

---

## 7. Social Integration Checks

Inspected via read-only endpoints (`/api/v1/integrations/accounts`, `/instagram/status`, `/facebook/status`, `/linkedin/status`):

- **Facebook:** Connected — Account `Taromeka` (`id: ba4efc20-aa5f-4361-8028-f61640c746d4`, `account_type: page`, `is_active: true`, `publishing_supported: true`, `verification_status: verified`, `missing_permissions: []`). OAuth `configured: true` (`facebook_login_for_business`, Graph API `v21.0`).
- **Instagram:** Connected — Account `@southcultentertainment` (`id: 1a5dc76d-b4f1-4ac9-860a-1d291d74ccd0`, `account_type: professional`, `is_active: true`, `publishing_supported: true`, `missing_permissions: []`). OAuth `configured: true` (`unified_login`).
- **LinkedIn:** `configured: false`, `oauth_configured: false`, `manual_mode: true`, `manual_publishing_available: true` (`LINKEDIN_CLIENT_ID` and `LINKEDIN_CLIENT_SECRET` not configured; active in Manual Publishing Mode).
- **Warning:** Backend startup logs emit the expected `Production OAuth URL warning` for ephemeral `*.trycloudflare.com` redirect URIs and `http://localhost:3000/integrations` frontend redirect URLs.

---

## 8. Final Verification & Baseline Comparison

| Table | Phase 2B Baseline | Phase 3 Start | Phase 3 End | Delta (During Phase 3) | Notes |
|---|---:|---:|---:|---:|---|
| `scheduled_posts` | 54 | 57 | **58** | **+1** | +3 from `09:43Z` startup automations (pre-test); +1 from test draft `8b38161b-9440-4add-8212-a8823bf0260f` |
| `automation_executions` | 51 | 54 | **54** | **0** | +3 from `09:43Z` startup automations (pre-test) |
| `automations` | 19 | 19 | **19** | **0** | Unchanged (`13` active, `6` paused) |
| `chat_messages` | 21 | 21 | **21** | **0** | Unchanged |
| `media_assets` | 11 | 14 | **14** | **0** | +3 from `09:43Z` startup automations (pre-test) |
| `brand_strategies` | 3 | 3 | **3** | **0** | Unchanged |
| `chat_sessions` | 3 | 3 | **3** | **0** | Unchanged |
| `social_accounts` | 2 | 2 | **2** | **0** | Unchanged |
| `oauth_states` | 0 | 0 | **0** | **0** | Unchanged |

### Untested Features (Skipped per Strict Restrictions)
- Live social publishing (Facebook, Instagram, LinkedIn)
- Post scheduling, approval, rejection, and AI post improvement mutations
- Manual automation execution, pausing, activating, or editing
- Media upload, AI image generation mutation, Get Pronto sync mutation, and media deletion
- OAuth connect/reconnect/token-refresh flows and Settings updates
- Chat message generation (to avoid mutating `chat_sessions`/`chat_messages` and unnecessary AI credit usage)
