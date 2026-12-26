# BrandForge AI — Phase 5 Read-Only Code and Security Review

**Review Date:** 2026-12-18  
**Scope:** Locally implemented WhatsApp Approval Center (Phase 5)  
**Review Mode:** Read-only inspection (no project source files, database records, Alembic state, Docker containers, external APIs, or Git history modified)

---

## 1. Executive Summary

The Phase 5 WhatsApp Approval Center introduces per-brand primary approver management, cryptographically secure one-time approval tokens, atomic single-decision consumption, a mock notification provider with masked outbox display, a signature-verified Meta webhook endpoint, an Alembic migration, and a Settings UI panel (`WhatsAppApprovalCenter`).

The core security primitives—256-bit `secrets.token_urlsafe(32)` tokens, SHA-256 hash-only persistence, constant-time `hmac.compare_digest` verification, atomic conditional `UPDATE` locking on `WhatsAppApprovalRequest`, partial unique indexing for one active primary approver per brand, and strict separation from auto-publishing—are well-designed.

However, **several conditions must be addressed before production migration and before real WhatsApp integration**:
- **Production gate fail-open risk (HIGH):** `_require_local_dev_mode()` relies on `is_production()`, which only returns `True` for `ENVIRONMENT in ("production", "prod")`. If `ENVIRONMENT` is unset or set to another value (e.g., `staging`), unauthenticated mock simulation and approver-mutation endpoints remain accessible.
- **Schema drift in migration (MEDIUM):** `WhatsAppApprovalEvent.safe_metadata` uses `PortableJSON` (`JSONB` on PostgreSQL) in `app/database/models.py`, whereas `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py` defines `sa.JSON()`.
- **Concurrency & PostgreSQL column-length edge cases (MEDIUM / LOW):** Concurrent `set_primary_approver` or `get_or_create_settings` calls can raise unhandled `IntegrityError` (500), and `ScheduledPost.approved_by` (`String(100)`) can overflow on PostgreSQL when `BrandApprover.display_name` (`String(255)`) exceeds 81 characters.
- **Project-wide authentication gap:** BrandForge AI currently has no user/admin authentication on `/api/v1/*` routes, leaving read endpoints in `app/api/v1/approvals.py` unauthenticated in production.

---

## 2. Overall Assessment

**Assessment: PASS WITH CONDITIONS**

The architecture is sound for local development and mock testing, and no live WhatsApp calls or auto-publishing paths exist. Before running the Alembic migration on a live database or enabling real Meta WhatsApp Cloud API integration, the items listed in **Sections 8 and 9** must be resolved.

---

## 3. Detailed Findings

### HIGH

#### H-01: `_require_local_dev_mode()` does not fail closed when `ENVIRONMENT` is unset or non-standard
- **Files & Symbols:**
  - `app/api/v1/approvals.py`: `_require_local_dev_mode()`
  - `app/services/crypto.py`: `is_production()`
- **Observation:** `_require_local_dev_mode()` blocks mutation and mock endpoints only when `is_production()` returns `True`, and `is_production()` checks `os.getenv("ENVIRONMENT", "").strip().lower() in ("production", "prod")`.
- **Risk:** If `ENVIRONMENT` is omitted, empty, or set to a value such as `staging`, `preprod`, or `live`, `_require_local_dev_mode()` permits unauthenticated callers to replace primary approvers (`PUT /approvals/brands/{brand_id}/primary-approver`), toggle settings (`PUT /approvals/brands/{brand_id}/settings`), create approval requests (`POST /approvals/whatsapp/requests`), and simulate approvals (`POST /approvals/whatsapp/mock/simulate`).
- **Recommended Correction:** Change `_require_local_dev_mode()` to **fail closed** using an explicit allowlist of local/test environments (e.g., `ENVIRONMENT` must be in `{"development", "dev", "local", "test", "testing"}`), returning `403 Forbidden` for all other values including unset/empty.

---

### MEDIUM

#### M-01: Alembic migration schema drift on `whatsapp_approval_events.safe_metadata` (`JSON` vs `JSONB`)
- **Files & Symbols:**
  - `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py`: `upgrade()`
  - `app/database/models.py`: `WhatsAppApprovalEvent.safe_metadata`, `PortableJSON`
- **Observation:** `WhatsAppApprovalEvent.safe_metadata` is declared with `PortableJSON` (which compiles to `JSONB` on PostgreSQL), while the migration creates `sa.Column("safe_metadata", sa.JSON(), nullable=False)`.
- **Risk:** In PostgreSQL, the live column will be `json` rather than `jsonb`, causing schema drift against SQLAlchemy metadata (`alembic check` / autogenerate) and preventing `jsonb` indexing/operators.
- **Recommended Correction:** Update the migration to use `PortableJSON` (or `sa.JSON().with_variant(postgresql.JSONB(), "postgresql")`) before applying it to PostgreSQL.

#### M-02: Unhandled `IntegrityError` under concurrent `set_primary_approver` or `get_or_create_settings` calls
- **Files & Symbols:**
  - `app/services/brand_approval.py`: `BrandApprovalService.set_primary_approver()`, `BrandApprovalService.get_or_create_settings()`
  - `app/api/v1/approvals.py`: `set_brand_primary_approver()`, `update_brand_approval_settings()`
- **Observation:** Under PostgreSQL `READ COMMITTED`, two simultaneous `PUT /approvals/brands/{brand_id}/primary-approver` requests can both pass the `UPDATE` deactivation step before either commits, and then both attempt to `INSERT` an active primary approver, hitting `ix_brand_approvers_one_active_primary_per_brand`. Similarly, concurrent `get_or_create_settings()` calls can collide on `UniqueConstraint("brand_id")`. Neither `IntegrityError` is caught.
- **Risk:** Concurrent administrative updates result in unhandled `500 Internal Server Error` responses instead of deterministic conflict handling (`409 Conflict`) or retry/upsert semantics. In addition, `get_or_create_settings()` calls `db.commit()` internally (line 122), breaking single-transaction atomicity when invoked inside `set_primary_approver()`.
- **Recommended Correction:** Remove the inner `db.commit()` from `get_or_create_settings()` (use `flush()`), and catch `sqlalchemy.exc.IntegrityError` in `set_primary_approver()` (rolling back and raising `ApprovalPolicyError(..., status_code=409)` or using row-level locking on `BrandApprovalSettings` / `BrandStrategy`).

#### M-03: Unauthenticated read endpoints expose brand approval metadata and draft post previews in production
- **Files & Symbols:**
  - `app/api/v1/approvals.py`: `list_brand_approvals()`, `get_brand_approval_settings()`, `list_whatsapp_approval_requests()`, `list_whatsapp_approval_events()`
- **Observation:** These `GET` endpoints do not call `_require_local_dev_mode()` and have no authentication dependency.
- **Risk:** While raw tokens, token hashes, and full phone numbers are not returned, any unauthenticated caller in production can enumerate all brands, approver display names, masked phone numbers, `message_preview` (unpublished post copy), and approval audit history.
- **Distinction from Broader Project Auth:** All other `/api/v1/*` routers in BrandForge AI (`brand.py`, `content.py`, `automations.py`, `chat.py`, `integrations.py`, `media.py`) currently lack user/admin authentication. This is a project-wide prerequisite; however, `approvals.py` read endpoints should be gated behind the same admin/user auth middleware once introduced.

#### M-04: `ScheduledPost.strategy_id` is nullable and client-supplied on post creation without brand-ownership validation
- **Files & Symbols:**
  - `app/database/models.py`: `ScheduledPost.strategy_id` (`nullable=True`, `ondelete="SET NULL"`)
  - `app/api/v1/content.py`: `create_post()`
  - `app/services/chat_orchestrator.py`: `ScheduledPost(...)` creation sites
  - `app/services/brand_approval.py`: `ApprovalNotificationService.create_and_send_for_post()`
- **Observation:** `ApprovalNotificationService.create_and_send_for_post()` safely rejects posts where `post.strategy_id is None` (`400`) and `process_decision()` derives `brand_id` solely from the stored `WhatsAppApprovalRequest` (never from the client). However, `create_post()` accepts `payload.strategy_id` without verifying it matches `payload.brand_name` or an authorized tenant, and `strategy_id` can be `None` on manually or chat-created posts.
- **Risk:** Posts created without `strategy_id` cannot enter the WhatsApp approval workflow; and without API authentication, an untrusted client creating a post could bind it to another brand's `strategy_id`.
- **Recommended Correction:** Validate `strategy_id` existence and consistency with `brand_name` in `create_post()`, and enforce user-to-brand ownership once authentication is added.

#### M-05: Meta webhook endpoint payload schema is a mock-only contract
- **Files & Symbols:**
  - `app/api/v1/approvals.py`: `whatsapp_meta_webhook()`
  - `app/schemas/approval.py`: `MockApprovalActionRequest`
  - `app/services/whatsapp_provider.py`: `MetaWhatsAppProvider`
- **Observation:** `whatsapp_meta_webhook()` expects `MockApprovalActionRequest` (`{token, sender_phone_e164, action, reason}`) rather than Meta Cloud API's nested `entry[].changes[].value.messages[]` webhook payload, and `MetaWhatsAppProvider.send_approval_message()` is a disabled placeholder that does not receive `raw_token`.
- **Risk:** Enabling `WHATSAPP_PROVIDER=meta` and `WHATSAPP_ENABLED=true` before implementing the real Meta payload parser, webhook challenge (`GET` hub.verify_token), and secure button-action token transport will fail in production.
- **Recommended Correction:** Keep `WHATSAPP_PROVIDER=mock` and `WHATSAPP_ENABLED=false` until Phase 6 implements the Meta Cloud API adapter, `GET` webhook verification, and interactive button payload parsing.

---

### LOW

#### L-01: `ScheduledPost.approved_by` (`String(100)`) can overflow on PostgreSQL
- **Files & Symbols:**
  - `app/database/models.py`: `ScheduledPost.approved_by` (`String(100)`)
  - `app/services/brand_approval.py`: `BrandApprovalService.process_decision()` (line 358)
- **Observation:** `approver_label = f"{current_primary.display_name} (WhatsApp Primary)"` writes up to `255 + 19 = 274` characters into a `VARCHAR(100)` column.
- **Risk:** In SQLite tests this succeeds silently, but in PostgreSQL any `display_name` longer than 81 characters will raise `DataError` and abort the approval commit with HTTP 500.
- **Recommended Correction:** Truncate `approver_label` to 100 characters in `process_decision()` or widen `ScheduledPost.approved_by` in a migration.

#### L-02: `ON DELETE RESTRICT` on `whatsapp_approval_requests.primary_approver_id` may conflict with `BrandStrategy` cascade deletion
- **Files & Symbols:**
  - `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py`: lines 78–80
  - `app/database/models.py`: `WhatsAppApprovalRequest.primary_approver_id`
- **Observation:** Deleting a `BrandStrategy` cascades to both `brand_approvers` and `whatsapp_approval_requests`, while `whatsapp_approval_requests.primary_approver_id` uses `ondelete="RESTRICT"`.
- **Risk:** Depending on PostgreSQL foreign-key cascade evaluation order, deleting a `BrandStrategy` that has approval requests can fail with a foreign-key violation if `brand_approvers` is deleted before `whatsapp_approval_requests`.
- **Recommended Correction:** Verify `BrandStrategy` deletion behavior in PostgreSQL during migration testing, or use `ondelete="CASCADE"` / `SET NULL` (with nullable `primary_approver_id` if audit retention is desired).

#### L-03: Concurrent cross-channel post approval (`ScheduledPost` not row-locked in `process_decision`)
- **Files & Symbols:**
  - `app/services/brand_approval.py`: `BrandApprovalService.process_decision()`
- **Observation:** `process_decision()` atomically locks `WhatsAppApprovalRequest` via conditional `UPDATE`, but reads `ScheduledPost` via `db.get(ScheduledPost, req.post_id)` without `SELECT ... FOR UPDATE`.
- **Risk:** If a user approves or rejects the same post via the web UI (`content.py`) at the exact same instant a WhatsApp decision executes, both could read `post.status == "pending_approval"` and overwrite each other.
- **Recommended Correction:** Load `ScheduledPost` with `.with_for_update()` (on PostgreSQL) or use a conditional `UPDATE` checking `status` and `approval_status`.

#### L-04: Toggling `enabled=False` does not invalidate pending approval requests
- **Files & Symbols:**
  - `app/services/brand_approval.py`: `BrandApprovalService.toggle_approval_enabled()`, `process_decision()`
- **Observation:** `process_decision()` checks that the brand has a matching active verified primary approver, but does not check `BrandApprovalSettings.enabled`.
- **Risk:** If an admin disables WhatsApp approval for a brand, previously issued unexpired tokens can still complete.
- **Recommended Correction:** Decide whether disabling WhatsApp approval should reject or cancel pending requests; if so, check `settings.enabled` in `process_decision()` or cancel pending requests in `toggle_approval_enabled()`.

#### L-05: Frontend `MOCK MODE` badge is hardcoded and local-dev controls are not hidden in production
- **Files & Symbols:**
  - `frontend/src/components/WhatsAppApprovalCenter.tsx`: lines 146–149, 247–273, 407–415
- **Observation:** The UI renders a static `MOCK MODE (No Live WhatsApp)` badge and keeps mutation buttons clickable even when `brand.mock_mode` is `false` or the backend is in production (where mutations return 403 and display the error banner). Additionally, the `"Mark phone number as verified (local mock test)"` checkbox allows self-attestation.
- **Recommended Correction:** Disable/hide local-dev-only controls when `mock_mode` is `false` or production mode is detected, and remove the self-attestation `phone_verified` checkbox before real WhatsApp integration.

---

### INFORMATIONAL

- **I-01: Duplicate `text` import in `app/database/models.py`:** `text` is imported twice in `app/database/models.py` lines 27 and 29.
- **I-02: Redundant non-unique indexes in migration:** `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py` creates explicit `create_index` calls on `brand_approval_settings.brand_id`, `whatsapp_approval_requests.token_hash`, and `whatsapp_approval_requests.idempotency_key` in addition to `UniqueConstraint`s (harmless, slightly redundant in PostgreSQL).
- **I-03: `ApprovalTokenService` & masking hygiene:** Token generation (`secrets.token_urlsafe(32)`), SHA-256 hashing, `hmac.compare_digest`, UTC expiry, and `mask_phone_e164` are implemented cleanly with no raw token, token hash, or full phone number leakage in logs, outbox entries, or API responses.

---

## 4. Area-by-Area Verification Summary

| Area | Status | Key Notes |
|---|---|---|
| 1. Brand-to-approver mapping | **Conditional** | `create_and_send_for_post` and `process_decision` derive brand/approver from `post.strategy_id` and stored `req.brand_id`; `create_post` accepts unvalidated `strategy_id` (M-04) and `approved_by` can overflow on PG (L-01). |
| 2. Primary approver management | **Conditional** | Partial unique index `ix_brand_approvers_one_active_primary_per_brand` enforces 1 active primary per brand; `set_primary_approver` cancels pending requests; concurrent calls can raise unhandled `IntegrityError` (M-02). |
| 3. Approval token security | **Pass** | 256-bit `secrets.token_urlsafe(32)`, SHA-256 hash-only storage, `hmac.compare_digest`, UTC expiry, atomic one-time consumption, no token/phone leaks. |
| 4. Concurrent approval decisions | **Pass (with L-03)** | Conditional `UPDATE` on `WhatsAppApprovalRequest` (`status == 'pending' AND consumed_at IS NULL`) prevents double consumption; failed transitions roll back atomically; never auto-publishes. |
| 5. Production security | **Needs Fix (H-01)** | `_require_local_dev_mode()` blocks `ENVIRONMENT=production|prod`, but fails open if `ENVIRONMENT` is unset or non-standard (H-01). Read endpoints lack auth (M-03, project-wide). |
| 6. Alembic migration compatibility | **Needs Fix (M-01)** | Parent revision `f2c4d6e8a9b0` is correct; existing tables untouched; `safe_metadata` uses `sa.JSON()` instead of `JSONB` (`PortableJSON`) (M-01). |
| 7. Frontend review | **Pass (with L-05)** | `MOCK MODE` clearly labeled; no real WhatsApp illusion; errors/403s surfaced cleanly; no tokens or full phones exposed. |
| 8. Test coverage | **Conditional** | 14 test methods (28 scenarios) pass on SQLite, but lack real concurrency, PostgreSQL constraint tests, unset-`ENVIRONMENT` tests, and migration tests. |

---

## 5. Migration Compatibility Assessment (`a1b2c3d4e5f6_add_whatsapp_approval_tables.py`)

- **Revision Chain:** `down_revision = "f2c4d6e8a9b0"` matches `alembic/versions/f2c4d6e8a9b0_add_r2_public_media_hosting_fields.py`.
- **Existing Tables & Data:** Only creates 4 new tables (`brand_approval_settings`, `brand_approvers`, `whatsapp_approval_requests`, `whatsapp_approval_events`); does not alter or drop any existing tables or rows.
- **Constraints & Indexes:** Partial unique index `ix_brand_approvers_one_active_primary_per_brand` includes both `postgresql_where` and `sqlite_where`. Unique constraints on `brand_approval_settings.brand_id`, `whatsapp_approval_requests.token_hash`, and `whatsapp_approval_requests.idempotency_key` are valid.
- **Downgrade:** Drops the 4 new tables in reverse foreign-key dependency order cleanly.
- **Blocking Issue Before Migration:** Fix **M-01** (`sa.JSON()` -> `PortableJSON` / `JSONB` on PostgreSQL) and review **L-02** (`ondelete="RESTRICT"` vs `BrandStrategy` cascade delete).

---

## 6. Test Coverage Assessment (`tests/test_whatsapp_approvals.py`)

Existing tests cover primary approver policy, cross-brand decision rejection, expiry/replay/rotation invalidation, state transitions without auto-publishing, duplicate request prevention, mock provider outbox/failure simulation, webhook HMAC verification, and `ENVIRONMENT=production` gating on `/mock/simulate` and `PUT /settings`.

**Missing Test Coverage:**
1. **Concurrent approval decisions:** Multi-threaded/multi-session race test against PostgreSQL (or file-backed DB) verifying `consume_res.rowcount == 0` under simultaneous requests.
2. **Concurrent primary approver changes:** Simultaneous `set_primary_approver` calls verifying `ix_brand_approvers_one_active_primary_per_brand` and clean `409` handling.
3. **Cross-brand & malformed mapping cases:** `post.strategy_id is None` (`400`), `post.strategy_id != req.brand_id` (`409`), non-existent `post_id`/`brand_id` (`404`), and invalid UUID path params (`400`).
4. **Expired/reused tokens via HTTP endpoints:** Testing expired/reused/cancelled tokens through `/mock/simulate` and `/webhook`, plus `WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES` invalid value handling.
5. **Production-mode & fail-closed env tests:** Testing `ENVIRONMENT=""`, `ENVIRONMENT="staging"`, `ENVIRONMENT="prod"`, and verifying `403` on all local-dev-gated endpoints (`PUT /primary-approver`, `POST /whatsapp/requests`, `GET /mock/outbox`, `POST /mock/test-notification`).
6. **Alembic migration tests:** Automated `upgrade head` -> `downgrade` -> `upgrade head` and PostgreSQL partial-index/cascade-delete verification.

---

## 7. Must Fix Before Running Alembic Migration

1. **[M-01]** Align `whatsapp_approval_events.safe_metadata` in `alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py` with `PortableJSON` (`JSONB` on PostgreSQL).
2. **[L-02]** Verify/adjust `ondelete="RESTRICT"` on `whatsapp_approval_requests.primary_approver_id` so `BrandStrategy` cascade deletion cannot fail in PostgreSQL.
3. **[L-01]** Truncate `approver_label` to 100 chars in `BrandApprovalService.process_decision()` (or widen `ScheduledPost.approved_by`) to prevent PostgreSQL `VARCHAR(100)` overflow.
4. **[H-01]** Make `_require_local_dev_mode()` fail closed on unset or non-dev `ENVIRONMENT` values before deploying code alongside the migrated schema.
5. **[M-02]** Catch `IntegrityError` in `set_primary_approver()` / `get_or_create_settings()` and remove the premature `db.commit()` inside `get_or_create_settings()`.

---

## 8. Must Fix Before Real Meta WhatsApp Integration

1. **Project-wide Admin/User Authentication (M-03, M-04):** Implement authentication and brand-ownership authorization on all `/api/v1/approvals/*` management/read endpoints and `create_post()` before removing `_require_local_dev_mode()`.
2. **Real Meta Cloud API Adapter & Webhook Contract (M-05):** Implement `MetaWhatsAppProvider.send_approval_message()` (using interactive button/template payloads without logging raw tokens), `GET /approvals/whatsapp/webhook` verification challenge, and Meta webhook JSON payload parsing.
3. **Phone Verification Flow (L-05):** Replace the UI self-attestation `phone_verified` checkbox with real OTP/WhatsApp verification.
4. **Cross-Channel Row Locking (L-03) & Disable Semantics (L-04):** Lock `ScheduledPost` in `process_decision()` and enforce `BrandApprovalSettings.enabled` during decision processing.
5. **Expanded Automated Tests:** Add PostgreSQL concurrency, fail-closed environment, and Meta webhook payload tests.

---

## 9. Confirmation of Read-Only Execution

- **Project source, config, migration, frontend, and test files:** None modified, created, deleted, or formatted (only this report `PHASE5_READ_ONLY_SECURITY_REVIEW.md` was created as requested).
- **Database & Alembic:** No migrations applied; no live database connections or queries executed.
- **Docker & Services:** No containers restarted or rebuilt; no WhatsApp messages or Meta API calls sent; no posts published, approved, or modified.
- **Git:** No commits, pushes, or branch changes performed.
