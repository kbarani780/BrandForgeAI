# BrandForge AI — Phase 6A: Authentication & Multi-Brand Authorization Architecture Audit

**Audit Date:** 2026-12-18  
**Scope:** Read-only architecture audit of authentication, role-based access control (RBAC), multi-brand authorization, existing data migration, and phased implementation roadmap.  
**Execution Mode:** Read-only inspection (zero source, migration, database, Docker, social-account, or Git changes).

---

## 1. Current Security Assessment

**Overall Posture: CRITICAL GAP FOR PUBLIC / MULTI-USER DEPLOYMENT (Acceptable Only on Trusted Loopback/Private Network)**

BrandForge AI currently operates as a **single-tenant, unauthenticated application**:
- **Backend (`app/main.py`, `app/api/v1/*.py`):** There is no `User` model, no session/JWT middleware, and no authentication dependency (`Depends(...)`) on any `/api/v1/*` router. All 80 endpoints across the 7 modular routers only inject `db: Session = Depends(get_db)`.
- **Existing Protections (Partial):**
  - `app/main.py`: `SecurityHeadersMiddleware` sets `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and production `Content-Security-Policy`; `CORSMiddleware` enforces explicit `CORS_ORIGINS` (no `*` with `allow_credentials=True`) in production; OpenAPI/Swagger (`/docs`, `/redoc`, `/openapi.json`) are disabled when `is_production()` is `True`.
  - `app/services/crypto.py`: Fernet encryption for stored OAuth tokens (`TOKEN_ENCRYPTION_SECRET` enforced at startup in production).
  - `app/api/v1/integrations.py`: OAuth callbacks (`Instagram`, `Facebook`, `LinkedIn`) validate `OAuthState` tokens and browser cookies to prevent login-CSRF on callbacks, though the OAuth *initiation* and *disconnect* endpoints themselves are unauthenticated.
  - `app/api/v1/approvals.py`: `_require_local_dev_mode()` (hardened in Phase 5B) fails closed and blocks unauthenticated approval configuration and mock-simulation mutations outside explicit local/test environments (`development`, `dev`, `local`, `test`, `testing`), and `POST /approvals/whatsapp/webhook` verifies `X-Hub-Signature-256` HMAC-SHA256 (disabled `503` in mock mode).
- **Frontend (`frontend/src/app/layout.tsx`, `frontend/src/lib/api.ts`):** No login page, no auth context, no session cookie/token handling (`apiFetch` does not pass `credentials: 'include'` or `Authorization` headers), and no route guards.

**Risk:** If exposed on a public internet URL without an external identity-aware proxy, any unauthenticated caller can read brand strategies, generate/edit/publish/delete social posts, trigger AI chat and image generation (consuming NVIDIA/GetPronto quotas), disconnect or initiate OAuth integrations, and view WhatsApp approval previews.

---

## 2. Unprotected API Endpoint Categories

Inspection of `app/api/v1/*.py` and `app/main.py` identified **80 router endpoints** plus utility routes:

| Router / File | Endpoint Count | Current Protection | Risk if Exposed Publicly |
|---|---:|---|---|
| `app/api/v1/brand.py` (`/api/v1/brand/*`) | 9 | None | Anyone can create, list, read, export PDF, or delete `BrandStrategy` records. |
| `app/api/v1/content.py` (`/api/v1/content/*`) | 14 | None | Anyone can create, edit, approve, reject, schedule, manually mark published, or trigger live publishing of `ScheduledPost` records. |
| `app/api/v1/automations.py` (`/api/v1/automations/*`) | 10 | None | Anyone can create, pause, resume, delete, or manually trigger `Automation` workflows. |
| `app/api/v1/chat.py` (`/api/v1/chat/*`) | 9 | None | Anyone can list/read chat sessions, invoke AI orchestrator turns, or save content batches. |
| `app/api/v1/media.py` (`/api/v1/media/*`) | 12 | None | Anyone can generate AI images, upload/attach/delete `MediaAsset` files, or trigger R2 hosting. |
| `app/api/v1/integrations.py` (`/api/v1/integrations/*`) | 15 | Callback `OAuthState` only | Anyone can list connected `SocialAccount` records, initiate OAuth flows, or disconnect social accounts. |
| `app/api/v1/approvals.py` (`/api/v1/approvals/*`) | 11 | 6 routes gated by `_require_local_dev_mode()`; 1 webhook gated by `X-Hub-Signature-256`; 4 `GET` routes unprotected | Unauthenticated callers can enumerate brands, masked approver phones, `message_preview` draft copy, and approval audit events (`GET` routes). |
| `app/main.py` (`/`, `/health`, `/health/ready`, `/api/v1/status`, `/api/v1/ask`) | 5 | None | `/`, `/health`, `/health/ready` should stay public (minimal payload); `/api/v1/ask` (AI call) and `/api/v1/status` (config state) should be protected. |

---

## 3. Recommended Authentication Architecture

For the **FastAPI + Next.js 14 (App Router) + PostgreSQL** stack, the recommended architecture is **server-side opaque refresh sessions + short-lived JWT access tokens stored in `HttpOnly` cookies** (BFF / cookie-first pattern):

1. **Password Hashing:** `argon2-cffi` (Argon2id) via `pwdlib[argon2]` (preferred modern Python replacement for unmaintained `passlib`).
2. **Access & Refresh Token Model:**
   - **Access Token:** Short-lived JWT (15 minutes, HS256 or EdDSA/RS256 signed with `JWT_SECRET_KEY` distinct from `TOKEN_ENCRYPTION_SECRET`), containing `sub` (user UUID), `sid` (session UUID), `tv` (token version), and `exp`. Sent in an **`HttpOnly`, `Secure` (prod), `SameSite=Lax` cookie** (`bf_access_token`) — never stored in `localStorage` (eliminates XSS token theft).
   - **Refresh Session (`user_sessions` table):** Cryptographically random 256-bit opaque token (`secrets.token_urlsafe(32)`), stored **only as SHA-256 hash** in PostgreSQL with `expires_at` (e.g., 7–14 days), `revoked_at`, `user_agent_hash`, and `ip_prefix`. Sent in an `HttpOnly`, `Secure` (prod), `SameSite=Lax` cookie (`bf_refresh_token`) scoped to `/api/v1/auth`.
   - **Rotation & Revocation:** Refreshing rotates the refresh token and invalidates the previous hash; reuse of a rotated/revoked refresh token revokes the entire session family. Logout revokes `user_sessions.revoked_at`. Password change/reset increments `users.token_version` to immediately invalidate all active JWTs.
3. **CSRF Protection:**
   - Because `CORS_ORIGINS` already prohibits `*` with `allow_credentials=True` (`app/main.py:92`), combine `SameSite=Lax` cookies with **double-submit CSRF token** (`bf_csrf_token` readable cookie + `X-CSRF-Token` header verified on state-changing `POST`/`PUT`/`PATCH`/`DELETE` requests, exempting signature-verified external webhooks like `/approvals/whatsapp/webhook` and `/auth/login`).
4. **Registration, Email Verification & Password Reset:**
   - **Registration:** Open self-registration should be **disabled by default** (`ALLOW_PUBLIC_SIGNUP=false`) so strangers cannot register on a private/agency instance; initial Owner is provisioned via secure CLI/bootstrap, and Owners/Admins invite users via expiring single-use invite tokens.
   - **Email Verification & Password Reset:** Short-lived single-use random tokens (`secrets.token_urlsafe(32)`), stored as SHA-256 hashes in `auth_tokens` with purpose (`email_verify`, `password_reset`) and `expires_at` (30–60 min).
5. **Brute-Force Protection:**
   - Per-IP and per-email sliding-window rate limiting on `/auth/login`, `/auth/password-reset`, and `/auth/refresh`, plus progressive account lockout (`failed_login_attempts`, `locked_until` on `users` or `login_attempts` table) and uniform generic error messages (`"Invalid email or password"`).

---

## 4. Role-Permission Matrix

Role names alone **never** grant access to a brand's data; every brand-scoped action requires **both** a valid role capability **and** an active `BrandMembership` (except `Owner`, which has global tenant authority, and even then all queries must pass through the central authorization dependency).

| Capability / Resource | Owner (Global) | Admin (Assigned Brands) | Brand Manager (Assigned Brands) | Viewer (Assigned Brands) |
|---|---|---|---|---|
| Manage global app settings & system users | **Yes** | No | No | No |
| Create new brands (`BrandStrategy`) | **Yes** | **Yes** (auto-assigned as brand Admin) | No | No |
| Assign/remove users & roles on a brand | **Yes** | **Yes** (within assigned brands, cannot escalate to Owner) | No | No |
| View brand strategies & dashboards | **Yes** | **Yes** (assigned) | **Yes** (assigned) | **Yes** (assigned) |
| Edit/delete brand strategies | **Yes** | **Yes** (assigned) | **Yes** (assigned; delete optional) | No |
| AI chat workspace & content generation | **Yes** | **Yes** (assigned) | **Yes** (assigned) | Read-only (no mutations) |
| Create/edit/schedule posts | **Yes** | **Yes** (assigned) | **Yes** (assigned) | No |
| Approve / reject / publish posts | **Yes** | **Yes** (assigned) | **Yes** (assigned) | No |
| Manage automations (create/pause/run/delete) | **Yes** | **Yes** (assigned) | **Yes** (assigned) | No |
| Manage media library (upload/generate/delete) | **Yes** | **Yes** (assigned) | **Yes** (assigned) | View only |
| Connect / disconnect social OAuth accounts | **Yes** | **Yes** (assigned) | No (or configurable) | No |
| Configure WhatsApp primary approver & settings | **Yes** | **Yes** (assigned) | No | No |
| View WhatsApp approval requests & audit events | **Yes** | **Yes** (assigned) | **Yes** (assigned) | **Yes** (assigned) |

---

## 5. Multi-Brand Access Design

### Data Model Additions
1. `users`: `id (UUID PK)`, `email (unique, normalized lowercase)`, `password_hash`, `full_name`, `global_role ('owner' | 'member')`, `is_active`, `email_verified`, `token_version (int)`, `failed_login_attempts`, `locked_until`, `created_at`, `updated_at`.
2. `brand_memberships`: `id (UUID PK)`, `user_id (FK -> users.id CASCADE)`, `brand_id (FK -> brand_strategies.id CASCADE)`, `role ('admin' | 'brand_manager' | 'viewer')`, `created_by (FK -> users.id SET NULL)`, `created_at`, `updated_at`, with `UniqueConstraint("user_id", "brand_id")`.
3. `brand_strategies`: Add optional `owner_user_id (FK -> users.id SET NULL)` for provenance.
4. `auth_audit_logs`: Immutable log (`id`, `actor_user_id`, `brand_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `metadata_json`, `created_at`) for login, role changes, approver changes, OAuth connect/disconnect, and publish actions.

### Server-Side Authorization & Anti-IDOR Rules
- **FastAPI Dependencies:**
  - `get_current_user(request, db) -> User`: Verifies `bf_access_token` cookie, `User.is_active`, and `User.token_version`.
  - `require_owner(user) -> User`: Enforces `user.global_role == "owner"`.
  - `require_brand_role(brand_id, allowed_roles)`: Checks `user.global_role == "owner"` OR existence of `BrandMembership(user_id=user.id, brand_id=brand_id, role in allowed_roles)`. Raises `403` (or `404` to avoid ID enumeration) if unauthorized.
- **Cross-Brand ID Manipulation Protection:**
  - **Never** trust `brand_id` or `brand_name` from a request body without verifying `brand_id` membership.
  - For child resources (`ScheduledPost`, `Automation`, `MediaAsset`, `ChatSession`, `SocialAccount`, `WhatsAppApprovalRequest`), resolve the parent `strategy_id` / `brand_id` on the server from the database row and verify `require_brand_role` against that resolved `brand_id`.
  - **Scope `SocialAccount` and `MediaAsset` to `brand_id` (or `strategy_id`):** Currently `SocialAccount` and `MediaAsset` do not have a mandatory `strategy_id` FK. Adding nullable `strategy_id` (with backfill/assignment during migration) is essential so Brand Manager A cannot publish to Brand B's `SocialAccount` or attach/delete Brand B's `MediaAsset`.

---

## 6. Existing Data Migration Strategy

To protect the existing live records (currently 3 `brand_strategies`, 67 `scheduled_posts`, 19 `automations`, plus existing `social_accounts`, `media_assets`, and `chat_sessions`):

1. **Additive, Non-Destructive Schema Migration:** Add `users`, `user_sessions`, `auth_tokens`, `brand_memberships`, and `auth_audit_logs` tables, plus nullable `owner_user_id` on `brand_strategies` and nullable `strategy_id` on `social_accounts` / `media_assets` / `chat_sessions`. Zero existing rows are deleted or overwritten.
2. **Initial Owner Bootstrap (Fail-Closed):**
   - Provide an explicit CLI / one-time bootstrap command (or `INITIAL_OWNER_EMAIL` + `INITIAL_OWNER_PASSWORD` env-driven setup **only when `users` table count is `0`**).
   - Never auto-create a default password or assign records to the first arbitrary visitor who signs up.
3. **Existing Record Assignment:**
   - Assign `owner_user_id` on existing `brand_strategies` to the initial `Owner` account (and/or create `BrandMembership(role='admin')` for the Owner).
   - Any orphan `ScheduledPost`, `Automation`, `SocialAccount`, `MediaAsset`, or `ChatSession` without `strategy_id` remains visible **only to `Owner`** until explicitly linked to a `BrandStrategy`, preventing accidental exposure to newly invited non-Owner users.

---

## 7. Compatibility Risks & System/Background Job Isolation

| Feature / Area | Impact & Compatibility Risk | Required Design Adjustment |
|---|---|---|
| **Background Scheduler (`app/services/scheduler.py`)** | Runs in-process without any HTTP request or logged-in browser user. | Must continue operating with an internal system DB session (`SessionLocal()`), never requiring a `User` JWT. |
| **Automation Runner (`app/services/automation_runner.py`)** | Generates posts & triggers auto-publishing on schedule. | Runs in system context; generated `ScheduledPost` inherits `automation.strategy_id` and `automation.social_account_id`. |
| **Meta WhatsApp Webhook (`POST /approvals/whatsapp/webhook`)** | External server-to-server callback from Meta; has no user cookie. | Must bypass user/CSRF auth and rely exclusively on `X-Hub-Signature-256` HMAC + primary-approver phone verification. |
| **WhatsApp Approval Center (`app/api/v1/approvals.py`)** | Currently uses `_require_local_dev_mode()` to block production mutations. | Once Owner/Admin auth is active, replace `_require_local_dev_mode()` on `PUT /settings` and `PUT /primary-approver` with `require_brand_role(..., {"admin"})` (while keeping `/mock/*` gated to local/dev!). |
| **OAuth Callbacks (`integrations.py`)** | Browser redirect from Meta/LinkedIn returns to `/api/v1/integrations/*/callback`. | `SameSite=Lax` allows top-level GET redirects to carry `bf_access_token` cookie; bind `OAuthState` to `user_id` and `brand_id` at OAuth initiation. |
| **Frontend `apiFetch` & Media `<img>` Tags** | `apiFetch` (`frontend/src/lib/api.ts`) currently omits `credentials: 'include'`. Media URLs (`GET /api/v1/media/{asset_id}`) are loaded via `<img>` tags. | Add `credentials: 'include'` and `X-CSRF-Token` header to `apiFetch`; cookies are automatically sent by browser `<img>` requests on same-site/CORS-allowed origins (ensure public R2 URLs remain independent for Instagram/Facebook APIs). |
| **Dashboard, Strategies, Chat, Content, Calendar, LinkedIn** | All frontend pages assume immediate data load without a login gate. | Add `AuthProvider` + Next.js middleware/route guard redirecting `401` or unauthenticated users to `/login`. |

---

## 8. Recommended Dependencies

### Backend (`requirements.txt`)
- `pwdlib[argon2]>=0.2.1` (wraps `argon2-cffi` for Argon2id password hashing — actively maintained replacement for `passlib`).
- `pyjwt>=2.9.0` (standard JWT encoding/decoding; `cryptography` is already installed).
- `email-validator>=2.2.0` (for Pydantic `EmailStr` validation).
- `slowapi>=0.1.9` (or lightweight Redis/DB-backed rate limiter for auth endpoints).

### Frontend (`frontend/package.json`)
- **Zero new heavy auth frameworks required** if using FastAPI `HttpOnly` cookie sessions (`fetch(..., { credentials: 'include' })` + React `AuthContext` + Next.js App Router `/login` page). Keeping auth in FastAPI avoids split-brain session state between Next.js and FastAPI.

---

## 9. Phased Implementation Roadmap

- **Phase 6B — Authentication Foundation:**
  - *DB/Files:* `users`, `user_sessions`, `auth_tokens`, `auth_audit_logs` migration; `app/services/auth.py` (Argon2id, JWT, opaque refresh sessions, CSRF), `app/api/v1/auth.py` (`/login`, `/logout`, `/refresh`, `/me`, `/password-reset`).
  - *Risks:* Cookie `SameSite`/`Secure` misconfiguration between `localhost:3000` and `localhost:8000` in dev vs HTTPS in prod.
  - *Tests:* Password hashing, JWT expiry/revocation, refresh rotation & replay detection, rate limiting, CSRF checks.
- **Phase 6C — User & Role Management:**
  - *DB/Files:* `INITIAL_OWNER_*` CLI/bootstrap script; `app/api/v1/users.py` (invite user, list users, deactivate user, assign `brand_memberships`), `brand_strategies.owner_user_id` backfill.
  - *Risks:* Accidental privilege escalation (`Admin` promoting self to `Owner`).
  - *Tests:* Bootstrap idempotency, invite token expiry/single-use, role-escalation rejection.
- **Phase 6D — Brand-Level Authorization:**
  - *DB/Files:* `app/services/authorization.py` (`get_current_user`, `require_owner`, `require_brand_role`); wire into `brand.py`, `content.py`, `automations.py`, `chat.py`, `media.py`, `integrations.py`, `approvals.py`; add `strategy_id` scoping to `SocialAccount`, `MediaAsset`, `ChatSession`.
  - *Risks:* Missing an endpoint or child-resource IDOR (`post_id`, `asset_id`, `session_id`).
  - *Tests:* Automated route-matrix test asserting `401` unauthenticated and `403` cross-brand for every router.
- **Phase 6E — Frontend Protection:**
  - *Files:* `frontend/src/lib/api.ts` (`credentials: 'include'`, CSRF header, 401 redirect), `AuthContext`, `/login`, `/users` (Owner/Admin management), brand-role-aware UI hiding, `WhatsAppApprovalCenter.tsx` production auth integration.
  - *Risks:* Infinite redirect loops on `/login` or broken `<img>` media previews.
  - *Tests:* `eslint`, `tsc --noEmit`, `next build`, and unauthenticated-redirect checks.
- **Phase 6F — Integration & Background-Job Compatibility:**
  - *Files:* `OAuthState` user/brand binding in `integrations.py`; verify `scheduler.py` and `automation_runner.py` run user-independently; update `approvals.py` so Admin/Owner can configure `BrandApprover` in production while `/mock/*` stays dev-only.
  - *Risks:* Breaking OAuth redirects or scheduled background publishing.
  - *Tests:* OAuth state-binding tests, scheduler execution tests with auth enabled.
- **Phase 6G — Security & Regression Verification:**
  - Full backend + frontend test suite, IDOR/CSRF/brute-force penetration tests, backup + migration rehearsal, Docker runtime verification.

---

## 10. Critical Security Requirements Before Public Launch

1. **Zero Unauthenticated `/api/v1/*` Business Routes:** Every route except `/health`, `/health/ready`, `/api/v1/auth/*` (public login/reset), and signature-verified webhooks (`/api/v1/approvals/whatsapp/webhook`) must require `get_current_user`.
2. **Fail-Closed Startup Secrets:** Require `JWT_SECRET_KEY` (min 32 random bytes, distinct from `TOKEN_ENCRYPTION_SECRET`) at startup when `ENVIRONMENT=production`.
3. **Cookie & HTTPS Enforcement:** Enforce `HttpOnly`, `Secure`, `SameSite=Lax` cookies and HTTPS termination in production, with CSRF token validation on all cookie-authenticated mutations.
4. **Strict Cross-Brand Resource Scoping:** Every `ScheduledPost`, `Automation`, `SocialAccount`, `MediaAsset`, `ChatSession`, and `WhatsAppApprovalRequest` query must enforce `brand_id` membership on the server.
5. **Disabled Public Signup & Rate-Limited Auth:** Keep `ALLOW_PUBLIC_SIGNUP=false` by default and enforce rate limiting + account lockout on login/reset endpoints.
6. **Keep Mock Endpoints Dev-Only:** Never remove `_require_local_dev_mode()` from `/api/v1/approvals/whatsapp/mock/*`.
