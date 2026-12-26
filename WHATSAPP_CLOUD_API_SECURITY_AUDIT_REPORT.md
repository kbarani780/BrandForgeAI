# BrandForge AI — Meta WhatsApp Cloud API Read-Only Security Audit Report

**Audit Date:** 2026-12-18  
**Project Directory:** `E:\BrandForgeAI`  
**Audit Scope:** Read-only security and reliability review of Phases 3–10 (`whatsapp_provider.py`, `brand_approval.py`, `approval_tokens.py`, `log_security.py`, `approvals.py`, `models.py`, Alembic migration `a1b2c3d4e5f6`, `WhatsAppApprovalCenter.tsx`, `api.ts`, tests, `.env.example`, `docker-compose.yml`, and docs).

---

## 1. Executive Summary & Overall Security Verdict

### **Overall Security Verdict: PASS WITH CONDITIONS**

The core cryptographic, authorization, and approval-state-machine controls are solid: webhook `X-Hub-Signature-256` HMAC verification, constant-time `hub.verify_token` challenge validation, 256-bit SHA-256-hashed one-time approval tokens, atomic single-use token consumption, primary-approver-only enforcement, cross-brand isolation, RBAC/CSRF protection, and separation between approval and publishing are all implemented and verified in local mocked tests.

However, **live Meta Cloud API activation should not proceed until the High and Medium findings below are addressed**—most notably, `wamid` deduplication is currently in-memory rather than persisted in PostgreSQL, `POST /approvals/whatsapp/webhook` lacks an explicit body size cap, and `_require_local_dev_mode()` still blocks production Brand Admins from configuring approvers or triggering requests even after Phase 6 RBAC was added.

---

## 2. Findings by Severity

### High
1. **In-memory `wamid` deduplication is not persistent or multi-worker safe**
   - **Location:** `app/api/v1/approvals.py:453-470`, `598-601`, `619-630`
   - **Detail:** `_PROCESSED_WAMIDS` is a process-local `List[str]` capped at `2048` entries. It resets on backend restart and is not shared across multiple worker processes. While `BrandApprovalService.process_decision` (`app/services/brand_approval.py:307-360`) still blocks executing the same approval token twice via atomic `UPDATE ... WHERE status='pending'`, persistent DB-level `wamid` deduplication (e.g., a `whatsapp_webhook_events` table with `wamid` as primary key / unique constraint) is required to prevent duplicate error/audit processing across restarts and workers.

### Medium
2. **No explicit request body size limit before reading webhook payload**
   - **Location:** `app/api/v1/approvals.py:534`
   - **Detail:** `raw_body = await request.body()` buffers the entire request body in memory before `verify_meta_webhook_signature()` or `json.loads()` runs. A malicious caller could send a multi-megabyte payload to `/api/v1/approvals/whatsapp/webhook`.
   - **Recommendation:** Enforce a `Content-Length` / `len(raw_body)` ceiling (e.g., `262144` bytes / 256 KB) and return `413 Payload Too Large` before parsing JSON.

3. **`_require_local_dev_mode()` blocks production Brand Admins even with Phase 6 RBAC active**
   - **Location:** `app/api/v1/approvals.py:70-85`, `180`, `204`, `235`
   - **Detail:** `PUT /approvals/brands/{brand_id}/settings`, `PUT /approvals/brands/{brand_id}/primary-approver`, and `POST /approvals/whatsapp/requests` still gate on `_require_local_dev_mode()` (`403` when `ENVIRONMENT=production`), even though Phase 6 already added `get_current_user` + `require_brand_admin` / `require_resource_brand_access` + double-submit CSRF. In production, Brand Admins cannot enable WhatsApp approvals, set approvers, or send requests until this legacy Phase 5 gate is removed or scoped only to `/approvals/whatsapp/mock/*`.

4. **HTTP `429` retry logic does not honor `Retry-After` header**
   - **Location:** `app/services/whatsapp_provider.py:424-431`
   - **Detail:** On HTTP `429`, `MetaWhatsAppProvider` sleeps using fixed exponential backoff (`min(2.0, 0.25 * (2 ** (retries_used - 1)))`) without checking `resp.headers.get("Retry-After")`.

5. **Non-idempotent `POST /messages` retried on `5xx` and network timeouts + 24h template requirement**
   - **Location:** `app/services/whatsapp_provider.py:322-358`, `405-431`
   - **Detail:**
     - If Meta accepts a `POST /{phone_number_id}/messages` request and a timeout occurs reading the response, retrying can send a duplicate WhatsApp message to the approver.
     - When `approval_token` is supplied without `template_name`, `MetaWhatsAppProvider` sends a session `interactive` message (`type: "interactive"`). Outside a 24-hour customer-service window, Meta rejects session messages (`131047`) unless an approved template (`brandforge_post_approval`) is used.

### Low
6. **`validate_whatsapp_config()` does not fail fast on missing `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, or `WHATSAPP_WEBHOOK_VERIFY_TOKEN`**
   - **Location:** `app/services/whatsapp_provider.py:495-512`
   - **Detail:** Startup validation checks `meta_webhook_secret_configured` when `WHATSAPP_PROVIDER=meta` and `WHATSAPP_ENABLED=true`, but does not fail fast if `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, or `WHATSAPP_WEBHOOK_VERIFY_TOKEN` is blank (though runtime calls fail closed individually).

---

## 3. 24-Point Security Checklist

| # | Security Check | Result | Supporting File & Lines |
|---|---|---|---|
| 1 | Webhook signature uses raw body & HMAC-SHA256 with app secret | **PASS** | `app/api/v1/approvals.py:534-539`, `app/services/whatsapp_provider.py:130-151` |
| 2 | Invalid, missing, malformed, or forged signatures rejected (`401`) | **PASS** | `app/services/whatsapp_provider.py:136-151`, `app/api/v1/approvals.py:535-539` |
| 3 | Webhook GET verification uses constant-time token comparison | **PASS** | `app/services/whatsapp_provider.py:154-169`, `app/api/v1/approvals.py:510-520` |
| 4 | Verify tokens, app secrets, access tokens & approval tokens never in logs/responses | **PASS** | `app/services/whatsapp_provider.py:85-127`, `app/services/log_security.py:12-17`, `app/schemas/approval.py:1-5` |
| 5 | Duplicate `wamid` prevented via persistent DB-level idempotency (incl. concurrent) | **FAIL** | `app/api/v1/approvals.py:453-470` (in-memory `_PROCESSED_WAMIDS` list only; no DB table/constraint) |
| 6 | Replayed messages cannot execute an approval decision twice | **PASS** | `app/services/brand_approval.py:307-360` (atomic `UPDATE ... WHERE status='pending' AND consumed_at IS NULL`) |
| 7 | Incoming phone numbers normalized & matched against brand's primary approver | **PASS** | `app/api/v1/approvals.py:603-608`, `app/services/brand_approval.py:293-296`, `335-350` |
| 8 | WhatsApp sender cannot approve/reject another brand's request | **PASS** | `app/services/brand_approval.py:335-350`, `tests/test_whatsapp_cloud_api.py:271-278` |
| 9 | Approval commands require valid, unexpired, unused, one-time token | **PASS** | `app/services/approval_tokens.py:59-79`, `app/services/brand_approval.py:298-360` |
| 10 | Plain-text commands cannot bypass token validation | **PASS** | `app/api/v1/approvals.py:487-495` (regex requires 10–256 char token + `process_decision` verifies SHA-256 hash) |
| 11 | Approve, Reject & Request Changes produce immutable audit events | **PASS** | `app/services/brand_approval.py:385-434` (`WhatsAppApprovalEvent`) |
| 12 | Approval never automatically publishes a post | **PASS** | `app/services/brand_approval.py:380-435`, `tests/test_whatsapp_cloud_api.py:242-246` |
| 13 | Approval and publishing remain separate workflows | **PASS** | `app/services/brand_approval.py:9`, `app/services/content_lifecycle.py` |
| 14 | Meta API requests use HTTPS, safe timeouts, bounded retries | **PARTIAL / PASS WITH NOTE** | `app/services/whatsapp_provider.py:293-296`, `362-431` (HTTPS + 15s timeout + max 2 retries; note `5xx`/timeout retries on `POST /messages` are non-idempotent) |
| 15 | HTTP 429 & 5xx handling respects retry limits & `Retry-After` | **FAIL** | `app/services/whatsapp_provider.py:424-431` (bounded retries present, but `Retry-After` header is not parsed) |
| 16 | Provider fails closed if disabled or required configuration missing | **PASS** | `app/services/whatsapp_provider.py:265-282`, `app/api/v1/approvals.py:528-532` |
| 17 | Test Connection is Owner-only and cannot expose credentials | **PASS** | `app/api/v1/approvals.py:503-508`, `app/services/whatsapp_provider.py:442-487` |
| 18 | Endpoints enforce auth, RBAC, CSRF & brand isolation | **PASS** | `app/api/v1/approvals.py:140-370`, `app/services/auth.py:640-650` (note: `_require_local_dev_mode()` still blocks prod mutations) |
| 19 | Webhook endpoints exempted from session auth only due to Meta HMAC/token checks | **PASS** | `app/api/v1/approvals.py:510-539` |
| 20 | Message templates, consent/opt-in & WhatsApp policy documented | **PASS** | `documentation/whatsapp_message_templates.md`, `WHATSAPP_CLOUD_API_SETUP_GUIDE.md` |
| 21 | Settings UI does not expose secrets or unauthorized activation controls | **PASS** | `frontend/src/components/WhatsAppApprovalCenter.tsx:185-232` (masked IDs only; Owner-only Test Connection) |
| 22 | Docker forwards only necessary WhatsApp vars; no secrets to frontend | **PASS** | `docker-compose.yml:84-94` (backend only; `frontend` receives only `NEXT_PUBLIC_API_BASE_URL`) |
| 23 | Error handling does not leak tokens, phone numbers, content, or stack traces | **PASS** | `app/services/whatsapp_provider.py:194-224`, `389-422`, `app/services/log_security.py:12-27` |
| 24 | Webhook payload size & parsing bounded and robust against malformed input | **FAIL** | `app/api/v1/approvals.py:534-543` (JSON parsing is safe, but no max body size limit before `await request.body()`) |

*(Items requiring live Meta verification once credentials & public HTTPS are configured: real `GET` webhook handshake from Meta servers, real `X-Hub-Signature-256` delivery, real template approval & 24h window behavior — **NEEDS MANUAL VERIFICATION**.)*

---

## 4. Test Review & Execution Results

### Executed Local Mocked Tests
- **Command:** `.\.venv\Scripts\python.exe -m pytest tests\test_whatsapp_approvals.py tests\test_whatsapp_cloud_api.py -v`
- **Result:** **31 passed, 0 failed** (`tests/test_whatsapp_approvals.py`: 24 tests; `tests/test_whatsapp_cloud_api.py`: 7 tests; all network calls mocked via `httpx.MockTransport`, zero real WhatsApp messages sent).
- **Environment Verified:** `WHATSAPP_PROVIDER=mock`, `WHATSAPP_ENABLED=false` preserved.

### Missing Automated Tests Identified
1. Concurrent duplicate `wamid` race-condition test on `POST /approvals/whatsapp/webhook`.
2. Oversized payload (`> 256 KB`) and malformed non-JSON body test on `POST /approvals/whatsapp/webhook`.
3. `Retry-After` header honoring test for HTTP `429` in `MetaWhatsAppProvider`.
4. `MetaWhatsAppProvider.test_connection()` unit tests (`200 OK` and `401` error cases).
5. `validate_whatsapp_config()` test for missing `WHATSAPP_ACCESS_TOKEN` / `WHATSAPP_PHONE_NUMBER_ID` / `WHATSAPP_WEBHOOK_VERIFY_TOKEN` when `WHATSAPP_PROVIDER=meta` and `WHATSAPP_ENABLED=true`.

---

## 5. Recommended Fixes (Require User Approval Before Implementation)
1. Add a persistent `whatsapp_webhook_events` table (with `wamid` unique primary key + Alembic migration) for cross-restart, multi-worker `wamid` idempotency.
2. Enforce a 256 KB body size limit in `POST /approvals/whatsapp/webhook` before buffering/parsing JSON.
3. Parse `Retry-After` on HTTP `429` in `MetaWhatsAppProvider`, and clarify/gate `POST /messages` retry policy on timeouts.
4. Scope `_require_local_dev_mode()` strictly to `/approvals/whatsapp/mock/*` so authenticated production Brand Admins / Owners can manage real WhatsApp approvals when ready.
5. Add the 5 missing negative/concurrency/connection tests to `tests/test_whatsapp_cloud_api.py`.

---

## 6. Live Meta Configuration Prerequisites (Not Yet Verified)
- Create a Meta Business App + WhatsApp Business Account in [Meta for Developers](https://developers.facebook.com/).
- Populate `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_BUSINESS_ACCOUNT_ID`, `WHATSAPP_APP_SECRET`, and `WHATSAPP_WEBHOOK_VERIFY_TOKEN` in `E:\BrandForgeAI\.env`.
- Expose a public HTTPS endpoint for `/api/v1/approvals/whatsapp/webhook` and complete Meta's `GET` verification + `messages` subscription.
- Submit and obtain Meta approval for the 4 templates in `documentation/whatsapp_message_templates.md`.
