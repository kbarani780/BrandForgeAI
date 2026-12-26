# BrandForge AI — Phase 6D: Brand-Level Authorization Report

**Date:** 2026-12-18  
**Scope:** Enforcement of authentication (`get_current_user`) and brand-scoped RBAC (`admin`, `brand_manager`, `viewer`, plus global `owner`) across all `/api/v1/*` business routers.

---

## 1. Files Modified & Created

| File | Changes |
|---|---|
| `app/services/authorization.py` | Added `require_brand_read()`, `require_brand_write()`, `require_brand_admin()`, `require_resource_brand_access()`, and `filter_by_accessible_brands()`. |
| `app/api/v1/brand.py` | Enforced `get_current_user`, brand-list filtering, `require_brand_read` on strategy/export reads, `require_brand_admin` on deletion, and `owner`/Brand-Admin check + automatic `BrandMembership` creation on `POST /generate`. |
| `app/api/v1/content.py` | Enforced `get_current_user`, `filter_by_accessible_brands` on stats/lists, and `_get_authorized_post()` (`viewer+` for reads, `brand_manager+` for create/edit/approve/reject/schedule/publish/delete). |
| `app/api/v1/automations.py` | Enforced `get_current_user`, `filter_by_accessible_brands` on stats/lists, `require_brand_write` on `build`, and `_get_authorized_automation()` (`viewer+` for reads, `brand_manager+` for mutations/runs). |
| `app/api/v1/chat.py` | Enforced `get_current_user`, `filter_by_accessible_brands` on session lists, and `require_resource_brand_access` on session reads, brand switching (both source and target brands), messages/streaming, confirmations, and inline post edits. |
| `app/api/v1/media.py` | Enforced `get_current_user`, `filter_by_accessible_brands` on asset lists and batch sync, and `require_resource_brand_access` on uploads, generation, post image status/removal, attachment, file serving, deletion, and R2 sync. |
| `app/api/v1/integrations.py` | Enforced `get_current_user` on status, OAuth initiation, Facebook page-selection session routes, account listing (`filter_by_accessible_brands`), Owner-only direct `connect_account`, and `require_resource_brand_access(..., ("admin",))` on `disconnect_account`. Public OAuth callbacks (`/instagram/callback`, `/facebook/callback`, `/linkedin/callback`) remain protected by `OAuthState` + browser cookie binding. |
| `app/api/v1/approvals.py` | Enforced `get_current_user` on all 10 non-webhook endpoints, `filter_by_accessible_brands` on lists, `require_brand_read` on settings/requests/events, `require_brand_admin` on settings/primary-approver/test-notification, and `require_resource_brand_access` on approval request creation (while keeping `_require_local_dev_mode()` and signature-verified `/webhook` intact). |
| `app/main.py` | Added `get_current_user` to `/api/v1/status` and `/api/v1/ai-test` (keeping `/`, `/health`, `/health/ready` public). |
| `tests/conftest.py` & existing route test fixtures | Added `make_test_owner()` and wired `app.dependency_overrides[get_current_user]` into existing isolated route test fixtures so legacy tests run with an authenticated Owner context. |
| `tests/test_brand_authorization.py` | Added 3 comprehensive tests verifying unauthenticated `401` across all routers, cross-brand IDOR `403` and list isolation, and `viewer` / `brand_manager` / `admin` role boundaries. |

---

## 2. Verification Results

- **Full Backend Test Suite:** `.\.venv\Scripts\python.exe -m pytest tests -q` → **355 passed** in `30.41s` (0 failures).
- **Live DB / Docker:** Untouched in Phase 6D.

---

## 3. Next Phase

**Phase 6E — Frontend Protection:**
- Update `frontend/src/lib/api.ts` (`credentials: 'include'`, `X-CSRF-Token` header on mutations, `401` redirect handling), add `AuthContext` + `/login` + `/users` (Owner/Admin user & brand-membership management UI), and update `WhatsAppApprovalCenter.tsx` and navigation for role-aware access.
