# BrandForge AI – Registration & Login Live Mock Test Report

**Date:** 2026-12-23  
**Project Directory:** `E:\BrandForgeAI`  
**Live Endpoints Tested:** `http://127.0.0.1:8000` (FastAPI Backend), `http://127.0.0.1:3000` (Next.js Frontend), `brandforge-postgres` (PostgreSQL 16)

---

## 1. Root Cause of Issues Found During Diagnosis

1. **Running Docker containers had stale image builds:** Before rebuilding, `GET /api/v1/auth/email/resend-verification` and the updated `/register` page (`Confirm Password`, Terms/Privacy checkboxes) were not yet present in the running `brandforge-backend` and `brandforge-frontend` containers. Rebuilding and recreating `backend` and `frontend` (`docker compose up -d --build backend frontend`) resolved this.
2. **Next.js App Router `<Suspense>` SSR output on `/verify-email`:** Because `/verify-email` uses `useSearchParams()` inside a `<Suspense>` boundary, the static SSR HTML renders the fallback (`"Loading email verification..."`) and hydrates the form client-side.
3. **`Secure` cookie behavior over plain HTTP in `ENVIRONMENT=production`:** With `ENVIRONMENT=production` in `.env`, `set_auth_cookies` sets `HttpOnly; Secure; SameSite=lax` on `bf_access_token` and `bf_refresh_token`. Python's `urllib.request.HTTPCookieProcessor` does not send `Secure` cookies over non-HTTPS `http://127.0.0.1:8000`, whereas modern browsers treat `localhost` as a potentially trustworthy origin and production deployments terminate TLS over HTTPS.

---

## 2. Files Inspected and Modified

### Inspected
- `app/api/v1/auth.py`, `app/services/auth.py`, `app/schemas/auth.py`, `app/services/email_provider.py`
- `app/database/models.py`, `.env`, `docker-compose.yml`
- `frontend/src/app/register/page.tsx`, `frontend/src/app/login/page.tsx`, `frontend/src/app/verify-email/page.tsx`, `frontend/src/lib/api.ts`

### Modified / Created
- No application source files needed modification during Phases 6–9 (all issues were environment/container build and test-harness behavior).
- Created temporary scratch verification script in conversation scratch directory (`live_mock_verify.py`) and this report (`E:\BrandForgeAI\REGISTRATION_LOGIN_MOCK_TEST_REPORT.md`).

---

## 3. Registration Test Results (Live Stack)

- `GET /api/v1/auth/config` returned `200` (`{"public_signup_enabled": true}`): **PASS**
- Invalid email (`422`), weak password (`422`), password mismatch (`422`), missing Terms acceptance (`422`), missing Privacy Policy acceptance (`422`), role escalation attempt `global_role="owner"` (`422`): **PASS**
- Valid registration (`POST /api/v1/auth/register` for synthetic `mock.reg.test@example.com`): **PASS** (`201`, `global_role="member"`, `email_verified=false`, zero `Set-Cookie` headers, zero `brand_memberships`).
- Duplicate registration (`POST /api/v1/auth/register` with same email): **PASS** (`409`).
- Unverified login blocked (`403`) and unauthenticated `GET /api/v1/auth/me` rejected (`401`): **PASS**.

---

## 4. Email Verification Test Results (Live Stack)

- Invalid verification token (`POST /api/v1/auth/email/verify`): **PASS** (`400`).
- Resend verification (`POST /api/v1/auth/email/resend-verification`) for synthetic unverified user and non-existent email returned identical `200` generic messages (no email enumeration), and PostgreSQL confirmed the prior `email_verify` token was marked consumed (`1` active, `1` consumed): **PASS**.
- Expired synthetic verification token: **PASS** (`400`).
- Valid synthetic verification token: **PASS** (`200`, `email_verified` updated to `true`).
- Reused verification token: **PASS** (`400`).

---

## 5. Login and Session Test Results (Live Stack)

- Incorrect password (`401`) and incorrect email (`401`): **PASS**.
- Valid login (`POST /api/v1/auth/login`): **PASS** (`200`, `email_verified=true`, `bf_access_token` and `bf_refresh_token` issued with `HttpOnly; Secure; SameSite=lax`).
- `GET /api/v1/auth/me`: **PASS** (`200`, returned synthetic user profile).
- Protected endpoint (`GET /api/v1/brand/strategies`): **PASS** (`200`, returned `[]` — zero access to existing brands).
- CSRF enforcement on `POST /api/v1/auth/refresh` and `POST /api/v1/auth/logout` without `X-CSRF-Token`: **PASS** (`403`).
- Refresh-token rotation (`POST /api/v1/auth/refresh` with `X-CSRF-Token`): **PASS** (`200`, new `bf_refresh_token` issued).
- Logout (`POST /api/v1/auth/logout` with `X-CSRF-Token`) and subsequent `GET /api/v1/auth/me`: **PASS** (`200` logout, `401` on `/me`).
- Replay of rotated/revoked refresh token: **PASS** (`401`).
- Account lockout after 5 failed password attempts: **PASS** (`429` on 6th attempt).

---

## 6. Frontend Browser Test Results

- **Limitation:** Headless browser automation (Playwright) is not installed in this environment (`no-python-playwright`), so interactive DOM clicks/client-side JS execution in a real browser were **NOT TESTED** via Playwright.
- **Strongest available frontend checks performed:**
  - Live HTTP SSR checks against `http://127.0.0.1:3000/register`, `/login`, and `/verify-email` all returned `200` with expected rendered content (**PASS**).
  - Full Next.js production build (`npm run build`), TypeScript (`npx tsc --noEmit`), and ESLint (`npm run lint`) passed with zero errors (**PASS**).

---

## 7. Backend and Frontend Regression Results

- **Full backend test suite (`.venv\Scripts\python.exe -m pytest tests -q`):** **409 passed, 0 failed** (7 warnings) — includes `tests/test_public_registration.py`, `tests/test_auth_foundation.py`, `tests/test_brand_authorization.py`, `tests/test_user_role_management.py`, `tests/test_phase6f_integration_compatibility.py`, and all existing domain/integration tests.
- **Frontend ESLint (`npm run lint`):** **PASS** (0 warnings/errors).
- **Frontend TypeScript (`npx tsc --noEmit`):** **PASS** (exit code 0).
- **Frontend Production Build (`npm run build`):** **PASS** (all 21 routes compiled).

---

## 8. Database Integrity Before and After Cleanup

Only the synthetic test user (`mock.reg.test@example.com`) and its `auth_audit_logs` / `auth_tokens` / `user_sessions` rows were removed.

| Table | Before Test | After Cleanup |
| :--- | :---: | :---: |
| `users` | 1 | 1 |
| `user_sessions` | 2 | 2 |
| `auth_tokens` | 0 | 0 |
| `brand_strategies` | 3 | 3 |
| `brand_memberships` | 3 | 3 |
| `scheduled_posts` | 69 | 69 |

---

## 9. Real Emails Sent

**Zero (0).** `EMAIL_PROVIDER=mock` was active throughout all tests; no external SMTP connections or real emails were sent.

---

## 10. Existing User Accounts Modified

**Zero (0).** The existing Owner account, its sessions, roles, password, and brand memberships were not modified.

---

## 11. Remaining Limitations & Recommended Next Steps

1. **Browser Automation:** Install Playwright in a dev/CI environment if automated headless-browser UI regression tests are desired for `/register`, `/login`, and `/verify-email`.
2. **Production SMTP:** Configure `EMAIL_PROVIDER=smtp`, `APP_PUBLIC_URL`, `EMAIL_FROM`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, and `SMTP_PASSWORD` in `.env` when ready to deliver real verification emails.
