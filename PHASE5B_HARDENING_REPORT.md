# BrandForge AI — Phase 5B: Pre-Migration Hardening Report

**Date:** 2026-12-18  
**Scope:** Implementation of pre-migration security, concurrency, schema, and test hardening fixes from `PHASE5_READ_ONLY_SECURITY_REVIEW.md`.

---

## 1. Changed Files & Reasons

| File | Reason |
|---|---|
| `app/api/v1/approvals.py` | Made `_require_local_dev_mode()` **fail closed** using an explicit local/test environment allowlist (`development`, `dev`, `local`, `test`, `testing`), blocking unset, unknown, staging, and production values (`H-01`). |
| `app/services/whatsapp_provider.py` | Added `validate_whatsapp_config()` to fail fast at startup on unsupported `WHATSAPP_PROVIDER`, missing `WHATSAPP_META_APP_SECRET` when Meta mode is enabled, or invalid `WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES` (`H-01`). |
| `app/main.py` | Registered `validate_whatsapp_config()` in the FastAPI `lifespan` startup validation sequence (`H-01`). |
| `app/services/brand_approval.py` | Fixed premature `db.commit()` in `get_or_create_settings()` (`commit: bool = True` + savepoint `IntegrityError` handling); added `BrandStrategy` row locking (`with_for_update()`) and `IntegrityError -> 409` handling in `set_primary_approver()` (`M-02`); added `ScheduledPost` row locking (`with_for_update()`) in `process_decision()` (`L-03`); truncated `ScheduledPost.approved_by` safely to 100 chars (`L-01`). |
| `app/database/models.py` | Updated `WhatsAppApprovalRequest.primary_approver_id` to `nullable=True` with `ondelete="SET NULL"` (`L-02`) and removed duplicate `text` import (`I-01`). |
| `app/schemas/approval.py` | Updated `ApprovalRequestResponse.primary_approver_id` to `Optional[uuid.UUID] = None` to match `SET NULL` (`L-02`). |
| `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py` | Aligned `whatsapp_approval_events.safe_metadata` with `PortableJSON` (`sa.JSON().with_variant(postgresql.JSONB(), "postgresql")`) (`M-01`), and updated `whatsapp_approval_requests.primary_approver_id` to `nullable=True` with `ondelete="SET NULL"` (`L-02`). |
| `app/api/v1/content.py` | Added existence validation for client-supplied `payload.strategy_id` in `create_post()` (`M-04`). |
| `frontend/src/components/WhatsAppApprovalCenter.tsx` | Driven the `MOCK MODE` / `LIVE PROVIDER CONFIGURED` header badge from backend `mock_mode` state (`L-05`). |
| `tests/test_whatsapp_approvals.py` | Added `TestPhase5BHardening` (8 new isolated tests covering fail-closed env gates, startup validation, missing/invalid `strategy_id`, `approved_by` truncation, partial unique index & `IntegrityError` handling, concurrent approve/reject race, HTTP expired/reused tokens, and Alembic upgrade/downgrade). |

---

## 2. Finding Status Matrix

| ID | Original Severity | Summary | Final Status | Notes |
|---|---|---|---|---|
| **H-01** | HIGH | `_require_local_dev_mode()` fail-open on unset/non-prod `ENVIRONMENT` | **Fixed in Phase 5B** | Allowlist-based fail-closed check + `validate_whatsapp_config()` startup check. |
| **M-01** | MEDIUM | `safe_metadata` `JSON` vs `JSONB` mismatch in migration | **Fixed in Phase 5B** | Uses `sa.JSON().with_variant(postgresql.JSONB(), "postgresql")`. |
| **M-02** | MEDIUM | Unhandled `IntegrityError` & premature commit in `set_primary_approver()` / `get_or_create_settings()` | **Fixed in Phase 5B** | Single-transaction boundary, savepoint + `with_for_update()` + `409 Conflict` on race. |
| **M-03** | MEDIUM | Unauthenticated read endpoints in `approvals.py` | **Deferred (Separate Phase)** | Project-wide user/admin authentication is not yet implemented across `/api/v1/*`; tracked for dedicated Auth phase before production WhatsApp rollout. |
| **M-04** | MEDIUM | Nullable / unvalidated `strategy_id` on `create_post()` | **Partially Fixed / Deferred** | `create_post()` now validates `strategy_id` exists (`404`); full user-to-brand ownership enforcement is deferred to the project-wide Auth phase. |
| **M-05** | MEDIUM | Meta webhook uses mock payload schema & `MetaWhatsAppProvider` is placeholder | **Deferred (Phase 6)** | Real Meta Cloud API webhook remains disabled (`503`) unless `WHATSAPP_PROVIDER=meta` and `WHATSAPP_ENABLED=true`. |
| **L-01** | LOW | `ScheduledPost.approved_by` (`String(100)`) PostgreSQL overflow | **Fixed in Phase 5B** | Safely truncated to 100 chars while preserving `" (WhatsApp Primary)"` suffix and full name in `WhatsAppApprovalEvent.safe_metadata`. |
| **L-02** | LOW | `ondelete="RESTRICT"` on `primary_approver_id` conflicts with `BrandStrategy` cascade | **Fixed in Phase 5B** | Changed to `nullable=True, ondelete="SET NULL"` so `BrandStrategy` cascade deletes cleanly without dropping unrelated audit records. |
| **L-03** | LOW | `ScheduledPost` not row-locked in `process_decision()` | **Fixed in Phase 5B** | Added `.with_for_update()` when loading `ScheduledPost`. |
| **L-04** | LOW | Toggling `enabled=False` does not block in-flight tokens | **Deferred (Documented)** | Preserves in-flight decisions for already-issued tokens; can be tightened in Phase 6 if immediate revocation on disable is desired. |
| **L-05** | LOW | Hardcoded `MOCK MODE` badge & local-dev UI controls | **Partially Fixed / Deferred** | Badge now reflects `mock_mode` from backend; hiding/disabling mutation buttons and removing self-attestation `phone_verified` checkbox deferred to Auth / Phase 6. |

---

## 3. Security, Database & Transaction Improvements

1. **Fail-Closed Production Gate:** `_require_local_dev_mode()` now denies requests unless `ENVIRONMENT` is explicitly one of `{"development", "dev", "local", "test", "testing"}`. Missing, empty, `staging`, `unknown`, `prod`, and `production` values all return `403 Forbidden`.
2. **Startup Fail-Fast:** `validate_whatsapp_config()` runs in `app/main.py` lifespan to reject invalid `WHATSAPP_PROVIDER`, missing `WHATSAPP_META_APP_SECRET` when Meta is enabled, or invalid `WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES`.
3. **Transaction Atomicity & Concurrency:**
   - `get_or_create_settings(..., commit=False)` uses a nested savepoint (`begin_nested()`) so concurrent inserts fall back cleanly without committing the caller's outer transaction.
   - `set_primary_approver()` locks the `BrandStrategy` row (`with_for_update()`), deactivates prior approvers, inserts the new primary approver, and cancels pending requests in a single transaction, converting any `IntegrityError` into `409 Conflict`.
   - `process_decision()` locks `ScheduledPost` with `with_for_update()` in addition to the atomic conditional `UPDATE` on `WhatsAppApprovalRequest`.
4. **FK Deletion Policy (`L-02`):** `whatsapp_approval_requests.primary_approver_id` uses `nullable=True, ondelete="SET NULL"`. This prevents `BrandStrategy` cascade deletion from failing on FK evaluation order while preserving audit rows if an approver record is ever removed.

---

## 4. Verification Results

All checks ran against isolated test infrastructure (no live PostgreSQL database or external APIs touched):

1. **Focused WhatsApp Approval Tests:**
   - Command: `.\.venv\Scripts\python.exe -m pytest tests/test_whatsapp_approvals.py -v`
   - Result: **24 passed** (16 existing + 8 new `TestPhase5BHardening` tests) in `6.00s`.
2. **Full Backend Test Suite:**
   - Command: `.\.venv\Scripts\python.exe -m pytest tests -q`
   - Result: **341 passed** in `27.57s`. *(Note: Running bare `pytest` without `tests` fails collection due to duplicate test filenames under `backups/phase3b/`; targeting `tests/` avoids `backups/`.)*
3. **Python Compile & Import Checks:**
   - Command: `.\.venv\Scripts\python.exe -m compileall -q app alembic tests; .\.venv\Scripts\python.exe -c "import app.main; print('app.main import OK')"`
   - Result: **Passed** (`app.main import OK`, exit code 0).
4. **Frontend ESLint:**
   - Command: `npm --prefix frontend run lint`
   - Result: **Passed** (`No ESLint warnings or errors`).
5. **TypeScript Type Check:**
   - Command: `.\frontend\node_modules\.bin\tsc.cmd --noEmit -p frontend/tsconfig.json`
   - Result: **Passed** (exit code 0).
6. **Frontend Production Build:**
   - Command: `npm --prefix frontend run build`
   - Result: **Passed** (`14/14` static pages generated, 0 errors).

---

## 5. Remaining Risks

- **Project-wide Authentication (`M-03`, `M-04`):** BrandForge AI still lacks user/admin authentication on `/api/v1/*` routes. Production mutation/mock endpoints in `approvals.py` remain blocked by `_require_local_dev_mode()` until auth is implemented, while read endpoints remain unauthenticated.
- **PostgreSQL Runtime Verification:** Concurrency and Alembic migration tests ran against isolated SQLite databases; PostgreSQL-specific `JSONB`, `FOR UPDATE`, and partial-index behavior will be verified when the migration is applied in Phase 5C.

---

## 6. Git Status & Safety Confirmation

- All pre-existing user modifications (`.env.example`, `app/services/scheduler.py`, `documentation/*`, `frontend/src/app/settings/page.tsx`, `frontend/src/lib/api.ts`, `tests/test_content_automation.py`, `backups/`, and prior phase reports) were preserved.
- **Confirmed:** No Alembic migration was applied to any live database; no live PostgreSQL records were modified; no Docker containers were restarted or rebuilt; no real WhatsApp messages or Meta API calls were sent; no posts were published, approved, or altered; and no `git commit` or `git push` was executed.
