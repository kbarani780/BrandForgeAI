# BrandForge AI – Phase 4: End-to-End Scheduled Publishing Test Report

**Executed:** 2026-12-17 16:19–16:28 IST (`Asia/Kolkata`)  
**Repository:** `E:\BrandForgeAI` (`main` @ `0d5cf119ffc9010a490e908f9c5e206feb9b75cc` + Phase 3B/3C local Docker backend)  
**Result:** **PASS — Instagram and Facebook published automatically on schedule with confirmed platform IDs and permalinks; LinkedIn remained in Manual Publishing Mode (`Copy & Post`).**

---

## 1. Pre-Test Investigation Findings

- **Single Scheduler Confirmed:** `brandforge-backend` runs a single `uvicorn` process (`PID 1`) and a single `BackgroundScheduler` loop (`interval: 30s`).
- **Scheduled-Post Eligibility (`process_due_scheduled_posts` in `app/services/scheduler.py`):**
  - Selects posts where `status == 'scheduled'`, `scheduled_time <= now`, `lower(publish_mode) != 'manual'`, and either `social_account_id IS NOT NULL` or an eligible active non-personal `SocialAccount` exists.
  - Excludes `linkedin` when `is_linkedin_manual_mode()` is `True`.
  - Requires `approval_status == 'approved'` in `PublishingManager.publish_post()`.
- **Why Pre-Existing `scheduled` Posts Did Not Auto-Publish:**
  - All `9` pre-existing `scheduled` rows in PostgreSQL have `publish_mode = 'manual'`, so `process_due_scheduled_posts()` intentionally excluded them. No scheduler or publisher bug was present.
- **Connected Accounts Verified:**
  - Instagram: `1a5dc76d-b4f1-4ac9-860a-1d291d74ccd0` (`@southcultentertainment`, `professional`, `is_active=true`, `publishing_supported=true`, `missing_permissions=[]`).
  - Facebook: `ba4efc20-aa5f-4361-8028-f61640c746d4` (`Taromeka`, `page`, `is_active=true`, `publishing_supported=true`, `missing_permissions=[]`).
  - LinkedIn: Active in Manual Publishing Mode (`LINKEDIN_CLIENT_ID`/`SECRET` not configured).

---

## 2. Classification of Test Results

### 1) Automatically Published (Verified on Platform)
- **Instagram (`78cbdd8c-7a1c-4420-aa69-2b4bdb40a95c`):**
  - **Brand / Label:** `[SCHEDULER TEST] Instagram`
  - **Publishing Mode:** `auto`
  - **Scheduled Time:** `2026-12-17 16:24:00 IST` (`2026-12-17 10:54:00+00` UTC)
  - **Published Time:** `2026-12-17 16:24:24 IST` (`2026-12-17 10:54:24.50426+00` UTC)
  - **Status:** `published` (`approval_status = approved`, `retry_count = 0`, `error_message = null`)
  - **Platform Post ID:** `18119397455133884`
  - **Permalink:** `https://www.instagram.com/p/DhDAqs9Endg/`
- **Facebook (`e02d9015-11de-4380-a8bb-3745b872ad4d`):**
  - **Brand / Label:** `[SCHEDULER TEST] Facebook`
  - **Publishing Mode:** `auto`
  - **Scheduled Time:** `2026-12-17 16:25:00 IST` (`2026-12-17 10:55:00+00` UTC)
  - **Published Time:** `2026-12-17 16:25:32 IST` (`2026-12-17 10:55:32.141025+00` UTC)
  - **Status:** `published` (`approval_status = approved`, `retry_count = 0`, `error_message = null`)
  - **Platform Post ID:** `1467515493105802_122118142137546106`
  - **Permalink:** `https://www.facebook.com/122115480489546106/posts/122118142137546106`

### 2) Scheduled But Not Published
- None among the automatic test posts.

### 3) Manual-Only (Expected Behavior Verified)
- **LinkedIn (`0164165e-a48b-4f70-adfb-06297b2b1475`):**
  - **Brand / Label:** `[SCHEDULER TEST] LinkedIn`
  - **Publishing Mode:** `manual`
  - **Scheduled Time:** `2026-12-17 16:26:00 IST` (`2026-12-17 10:56:00+00` UTC)
  - **Status After Due Time:** `scheduled` (`approval_status = approved`, `published_at = null`, `platform_post_id = null`, `error_message = null`)
  - **Copy & Post Verification:** `GET /api/v1/content/posts/0164165e-a48b-4f70-adfb-06297b2b1475/manual-prep` returned `200 OK` with formatted copy text, `platform_url: "https://www.linkedin.com/feed/"`, and message `"Content prepared for manual copy. Status remains unchanged until explicit user confirmation."`
  - **Limitation:** Automatic LinkedIn publishing is disabled until an approved LinkedIn Developer App (`LINKEDIN_CLIENT_ID`, `LINKEDIN_CLIENT_SECRET`, `LINKEDIN_PUBLISHING_MODE=api`) is configured.

### 4) Failed or Uncertain
- **None.**

---

## 3. Scheduler Logs Observed

```text
INFO: Scheduler: dispatching due post ID 78cbdd8c-7a1c-4420-aa69-2b4bdb40a95c (platform: instagram)
INFO: Post ID 78cbdd8c-7a1c-4420-aa69-2b4bdb40a95c published successfully to instagram. Media ID: 18119397455133884
INFO: Scheduler: dispatching due post ID e02d9015-11de-4380-a8bb-3745b872ad4d (platform: facebook)
INFO: Post ID e02d9015-11de-4380-a8bb-3745b872ad4d published successfully to facebook. Media ID: 1467515493105802_122118142137546106
```

---

## 4. Source Files Changed & Tests Executed

- **Source Files Changed in Phase 4:** None (`0` files modified; no defects were found in scheduled-post publishing).
- **Timezone Conversion Confirmed:** Passing `timezone="Asia/Kolkata"` with local naive timestamps (`16:24:00`, `16:25:00`, `16:26:00`) stored exact UTC equivalents (`10:54:00Z`, `10:55:00Z`, `10:56:00Z`) in PostgreSQL.
- **Remaining Limitations:**
  - LinkedIn remains in Manual Publishing Mode (`Copy & Post`).
  - Pre-existing `scheduled` posts with `publish_mode = 'manual'` will not auto-publish unless explicitly switched to `auto` by the user.
