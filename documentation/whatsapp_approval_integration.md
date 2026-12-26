# BrandForge AI — Brand-Based WhatsApp Approval Center (Mock Mode)

**Status:** Locally implemented in **MOCK MODE** (`WHATSAPP_PROVIDER=mock`, `WHATSAPP_ENABLED=false`).  
**Live Meta WhatsApp Cloud API:** Disabled — no real WhatsApp messages are sent.

---

## 1. Architecture & Primary Approver Policy

Each brand (`BrandStrategy`) has **at most one active primary WhatsApp approver** (`brand_approvers`).

- **Single Primary Approver Rule:** Only the designated, active, phone-verified primary approver for the post's `brand_id` (`ScheduledPost.strategy_id`) can approve, reject, or request changes.
- **Cross-Brand Isolation:** Approvers from Brand A cannot act on Brand B's posts (`403 Forbidden`).
- **Approver Rotation Invalidation:** Designating or changing a brand's primary approver atomically cancels all outstanding `pending` approval requests for that brand and logs `cancelled_approver_changed` events.
- **Single State Machine:** All post status transitions reuse `app/services/content_lifecycle.py:transition_post()`. Approval and publishing remain strictly separated.

---

## 2. Database Tables (`alembic/versions/a1b2c3d4e5f6_add_whatsapp_approval_tables.py`)

1. `brand_approval_settings`: Per-brand `approval_channel` (`whatsapp`), `approval_policy` (`primary`), and `enabled` flag (`brand_id` unique FK → `brand_strategies.id`).
2. `brand_approvers`: Approver `display_name`, `phone_number_e164`, `phone_verified`, `is_primary`, `active`, with a partial unique index (`ix_brand_approvers_one_active_primary_per_brand`) enforcing one active primary approver per brand.
3. `whatsapp_approval_requests`: Binds `brand_id`, `post_id`, `primary_approver_id`, `status` (`pending`, `approved`, `rejected`, `changes_requested`, `expired`, `cancelled`), `token_hash` (SHA-256 hex digest only — never raw tokens), `expires_at`, `consumed_at`, `idempotency_key`, `message_preview`, and `delivery_status`.
4. `whatsapp_approval_events`: Immutable audit trail (`request_id`, `brand_id`, `post_id`, `actor_approver_id`, `action`, `event_timestamp`, `safe_metadata`).

---

## 3. Approval Lifecycle

1. **Request Creation (`ApprovalNotificationService.create_and_send_for_post`):**
   - Validates `post.strategy_id`, `post.status in ('draft', 'pending_approval')`, `post.approval_status == 'pending'`, brand approval `enabled == True`, and an active verified primary approver.
   - Prevents duplicate notifications for an existing active non-expired `pending` request.
   - Generates a 256-bit random token (`secrets.token_urlsafe(32)`), stores only its SHA-256 `token_hash`, formats a masked preview, and dispatches via `MockWhatsAppProvider`.
2. **Decision Processing (`BrandApprovalService.process_decision`):**
   - Constant-time token hash verification (`hmac.compare_digest`).
   - Checks `status == 'pending'`, `expires_at > now`, and exact primary approver phone match.
   - Atomically consumes the request (`WHERE id = ... AND status = 'pending' AND consumed_at IS NULL`) to prevent concurrent/replay decisions.
   - Transitions post via `transition_post()`:
     - `approve` → `scheduled` (if `scheduled_time` set) or `approved`, preserving `scheduled_time` and `publish_mode` without publishing.
     - `reject` → `rejected` with feedback reason.
     - `request_changes` → `draft` with `approval_status = 'pending'`.

---

## 4. Mock Mode & Future Meta WhatsApp Cloud API Integration

- **Mock Mode (`WHATSAPP_PROVIDER=mock`, `WHATSAPP_ENABLED=false`):**
  - `MockWhatsAppProvider` records outgoing messages in an in-memory outbox with masked recipient numbers (`+91******3210`) and never makes external HTTP requests.
- **Future Meta Webhook (`POST /api/v1/approvals/whatsapp/webhook`):**
  - Returns `503 Service Unavailable` while `WHATSAPP_PROVIDER != "meta"` or `WHATSAPP_ENABLED != true`.
  - When enabled, verifies `X-Hub-Signature-256` (`sha256=<hmac>`) using `WHATSAPP_META_APP_SECRET` and rejects invalid signatures with `401 Unauthorized`.

---

## 5. Security Model & Authentication Prerequisite

- **No Raw Tokens or Secrets Exposed:** API responses mask phone numbers (`phone_masked`) and omit `token_hash`, raw tokens, and provider secrets.
- **Authentication Prerequisite:** BrandForge AI currently does not have user/admin authentication on API routes. Therefore, configuration mutations (`PUT /approvals/brands/{brand_id}/settings`, `PUT /approvals/brands/{brand_id}/primary-approver`), test notifications, and mock simulations are gated by `_require_local_dev_mode()`, returning `403 Forbidden` when `ENVIRONMENT=production`. **Admin authentication must be implemented before enabling configuration routes in production.**

---

## 6. Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `WHATSAPP_PROVIDER` | `mock` | `mock` (local outbox) or `meta` (future Cloud API) |
| `WHATSAPP_ENABLED` | `false` | Enables live provider/webhook when `true` |
| `WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES` | `60` | One-time approval token expiry in minutes |
| `WHATSAPP_META_APP_SECRET` | *(empty)* | Meta App Secret for `X-Hub-Signature-256` verification |

---

## 7. Local Testing & Future Production Rollout Checklist

- **Run isolated approval tests:** `pytest tests/test_whatsapp_approvals.py -v`
- **Future Production Rollout Checklist:**
  1. Implement admin authentication and protect `/api/v1/approvals/brands/*` configuration routes.
  2. Apply Alembic migration `a1b2c3d4e5f6` (`alembic upgrade head`).
  3. Configure Meta WhatsApp Business Account (WABA), verified phone number, `WHATSAPP_META_APP_SECRET`, and `WHATSAPP_PROVIDER=meta`, `WHATSAPP_ENABLED=true`.
  4. Register the permanent HTTPS webhook URL `/api/v1/approvals/whatsapp/webhook` in Meta App Dashboard.
