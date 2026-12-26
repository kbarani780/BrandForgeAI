# BrandForge AI — Phase 6F: Integration & Background-Job Compatibility Report

**Date:** 2026-12-18  
**Scope:** Compatibility and security verification of Social OAuth (Instagram, Facebook, LinkedIn), Background Scheduler & Automations, Social Publishing, WhatsApp Approval Center, Media, and Chat under Phase 6B–6E authentication and brand-level authorization.

---

## 1. Changed Files

| File | Reason |
|---|---|
| `app/schemas/content.py` | Added optional `strategy_id: Optional[uuid.UUID] = None` to `SocialAccountConnect` and `FacebookOAuthSelectRequest` so social accounts can be bound to a specific brand. |
| `app/api/v1/integrations.py` | Enforced `require_brand_admin(db, current_user, strategy_id)` on `instagram_authorize`, `facebook_authorize`, `linkedin_authorize`, `select_facebook_oauth_page`, and `connect_account` (or `is_owner` when `strategy_id` is omitted); blocked cross-brand hijacking of existing `SocialAccount` records on reconnect; persisted `strategy_id` on newly connected accounts. |
| `app/api/v1/content.py` | Enforced cross-brand `social_account_id` validation on `create_post()` and `publish_post_endpoint()` so a user cannot attach or publish using another brand's `SocialAccount`. |
| `app/api/v1/automations.py` | Enforced cross-brand `social_account_id` validation on `create_automation()` so an automation cannot target another brand's `SocialAccount`. |
| `tests/test_phase6f_integration_compatibility.py` | Added 4 isolated integration compatibility tests covering OAuth scoping, cross-brand social account isolation, cookie-free background scheduler + 15-minute catch-up grace window, Viewer write restrictions + LinkedIn manual publishing boundary, and WhatsApp/Media/Chat isolation. |

---

## 2. Integration Compatibility Results

- **Instagram, Facebook & LinkedIn OAuth:** `/authorize` requires `get_current_user` + `require_brand_admin` (when `strategy_id` is provided) or `is_owner` (when unassigned). `/callback` routes remain accessible on external provider redirects and rely on `OAuthState` single-use CSRF state + `bf_oauth_bind` browser cookie binding.
- **Background Scheduler & Automations:** `process_due_automations()` and `process_due_scheduled_posts()` in `app/services/scheduler.py` execute in a trusted internal `SessionLocal()` context with zero dependency on HTTP requests or browser cookies.
- **Social Publishing & LinkedIn Manual Mode:** `Viewer` is blocked (`403`) from `/publish` and `/manual-publish`, while `Brand Manager` and `Admin` can publish/confirm within their assigned brands.
- **Media & Chat:** `MediaAsset` and `ChatSession` endpoints enforce `require_resource_brand_access` and `filter_by_accessible_brands` consistently.

---

## 3. OAuth Security Findings

- **Cryptographic State & Browser Binding:** `create_oauth_state()` and `verify_and_consume_state()` remain single-use and cookie-bound (`OAUTH_BINDING_COOKIE_NAME`).
- **Cross-Brand Account Protection:** Brand Admins cannot initiate OAuth without specifying a `strategy_id` they administer (`403`), cannot connect an account to another brand (`403`), and cannot overwrite an existing `SocialAccount` belonging to a different brand (`403`).
- **Encryption at Rest & Failure Safety:** `encrypt_token()` (Fernet) continues encrypting all stored tokens; callback failures return safe redirects without creating partial `SocialAccount` records.

---

## 4. Background-Job Security Findings

- **Cookie-Free Trusted Execution:** `scheduler.py` and `automation_runner.py` operate independently of browser cookies and user JWTs.
- **Brand Isolation:** Generated `ScheduledPost` records inherit `automation.strategy_id` and `automation.social_account_id` from the owning `Automation`.
- **15-Minute Catch-Up & Concurrency Locks:** `get_automation_catchup_grace_minutes()` (`15` minutes default) and atomic `UPDATE` locks in `scheduler.py` remain intact; single-scheduler-instance guard is unchanged.

---

## 5. Social Publishing Authorization Results

- **Cross-Brand Account Binding Blocked:** Passing another brand's `social_account_id` to `create_post()`, `create_automation()`, or `publish_post_endpoint()` is rejected with `403 Forbidden`.
- **Role Boundaries:** `Viewer` is restricted to read-only (`manual-prep` `200`, `manual-publish` / `publish` `403`); `Brand Manager`, `Admin`, and `Owner` can publish within their authorized scope.
- **Approval vs. Publishing Separation:** Approving a post never triggers automatic publication.

---

## 6. WhatsApp Compatibility

- `PUT /approvals/brands/{brand_id}/settings` and `PUT /approvals/brands/{brand_id}/primary-approver` require `require_brand_admin` (plus `_require_local_dev_mode()`).
- Mock endpoints (`/approvals/whatsapp/mock/*`) remain blocked (`403`) in production/staging/unset environments.
- `POST /approvals/whatsapp/webhook` remains disabled (`503`) in mock mode and enforces `X-Hub-Signature-256` HMAC verification.

---

## 7. Verification & Test Results

1. **Focused Phase 6F Compatibility Tests:** `.\.venv\Scripts\python.exe -m pytest tests/test_phase6f_integration_compatibility.py -v` → **4 passed** in `4.12s`.
2. **Full Backend Test Suite:** `.\.venv\Scripts\python.exe -m pytest tests -q` → **359 passed** in `37.33s`.
3. **Python Compile & Import Checks:** `compileall` and `import app.main` → **Passed** (`app.main import OK`).
4. **Frontend ESLint:** `npm --prefix frontend run lint` → **Passed** (`No ESLint warnings or errors`).
5. **TypeScript Type Check:** `.\frontend\node_modules\.bin\tsc.cmd --noEmit -p frontend/tsconfig.json` → **Passed** (exit code 0).
6. **Frontend Production Build:** `npm --prefix frontend run build` → **17/17** static pages compiled (final trace completing).

---

## 8. Remaining Security Risks

- **OAuth Callback `strategy_id` Persistence:** When a Brand Admin initiates OAuth with `?strategy_id=...`, `/authorize` enforces `require_brand_admin` before redirecting, while the callback currently relies on `OAuthState` (which does not yet store `strategy_id` in a DB column) for Instagram/LinkedIn; for Facebook Page selection (`/facebook/oauth/select`), `strategy_id` is explicitly validated and bound. Binding `strategy_id` directly onto `OAuthState` can be added in a future migration if Brand Admins use direct Instagram/LinkedIn OAuth callbacks.
- **Orphan Legacy Records (`strategy_id=None`):** Unassigned legacy `SocialAccount`, `MediaAsset`, and `ChatSession` rows remain restricted to `Owner` until assigned to a brand.

---

## 9. Confirmation of Live-Environment Safety

Confirmed: No live PostgreSQL migrations were applied, no Docker containers were restarted or rebuilt, no real WhatsApp messages were sent, no social media posts were published, no live automations were executed, no social accounts were modified, no external Meta/Instagram/Facebook/LinkedIn APIs were called, and no Git commits or pushes occurred.
