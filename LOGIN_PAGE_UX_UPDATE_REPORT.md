# BrandForge AI — Login Page UX Update Report

**Date:** 2026-12-18  
**Scope:** Beginner-friendly login experience, registration-availability awareness, step-by-step onboarding guide, and account/login FAQ without altering authentication security controls or live data.

---

## 1. Files Changed

| File | Purpose |
|---|---|
| `app/api/v1/auth.py` | Added read-only `GET /api/v1/auth/config` returning `{"public_signup_enabled": is_public_signup_allowed()}` so the frontend reads registration availability from the backend rather than hardcoding it. |
| `tests/test_auth_foundation.py` | Extended `test_public_signup_disabled_by_default_and_enabled_via_flag` to assert `GET /api/v1/auth/config` returns `False` by default and `True` when `ALLOW_PUBLIC_SIGNUP=true`. |
| `frontend/src/lib/api.ts` | Added `fetchAuthPublicConfig()` calling `GET /api/v1/auth/config`. |
| `frontend/src/app/login/page.tsx` | Redesigned `/login` with responsive desktop/mobile layout: prominent sign-in card (**Welcome to BrandForge AI** / *Your Brand. Powered by AI. Automated for Growth.*, email, password with accessible show/hide toggle, Forgot Password link, Sign In button, dynamic registration/invitation-only notice), visually separate **"New to BrandForge AI? How to get started"** 5-step guide, **Login & Account Help** FAQ (5 Q&As), and links to `/accept-invite`, `/forgot-password`, `/reset-password`, `/verify-email`, and `/register` (only when enabled). Remember-me was omitted because session lifetimes are enforced server-side via `HttpOnly` cookies. |
| `frontend/src/app/register/page.tsx` | Updated `/register` to query `fetchAuthPublicConfig()`: when `public_signup_enabled` is `false`, hides the registration form and displays an invitation-only notice with the **"Have an invitation? Accept your invitation"** link (`/accept-invite`); when `true`, renders the registration form and explains email verification. |

---

## 2. Verification & Test Results

1. **ESLint (`npm --prefix frontend run lint`):** Passed (`No ESLint warnings or errors`).
2. **TypeScript (`.\frontend\node_modules\.bin\tsc.cmd --noEmit -p frontend/tsconfig.json`):** Passed (exit code 0).
3. **Next.js Production Build (`npm --prefix frontend run build`):** Passed (`21/21` static pages compiled, including `/login` and `/register`).
4. **Backend Auth & Full Test Suite:**
   - `.\.venv\Scripts\python.exe -m pytest tests/test_auth_foundation.py -v` → **8 passed** (including `GET /api/v1/auth/config` with `ALLOW_PUBLIC_SIGNUP=false` and `true`).
   - `.\.venv\Scripts\python.exe -m pytest tests -q` → **359 passed** in `50.68s` (confirming no backend auth behavior changed).
5. **Live Local Docker Verification (`docker compose up -d --build --no-deps backend frontend`):**
   - `GET http://127.0.0.1:8000/api/v1/auth/config` → `{"public_signup_enabled":false}`.
   - `GET http://127.0.0.1:3000/login` → `200 OK` (verified `Welcome to BrandForge AI`, `New to BrandForge AI`, and `How do I create an account` rendered).
   - `GET /register`, `/accept-invite`, `/forgot-password`, `/reset-password`, `/verify-email` → all `200 OK`.

---

## 3. Safety Confirmation

- No live user accounts, database records, social integrations, or publishing settings were modified.
- All authentication security controls (`HttpOnly` cookies, `ALLOW_PUBLIC_SIGNUP=false`, CSRF, rate limiting, and RBAC) remain unchanged.
