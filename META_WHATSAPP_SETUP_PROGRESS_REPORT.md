# BrandForge AI — Meta WhatsApp Business Platform Setup Progress Report

**Date:** 2026-12-18  
**Project Directory:** `E:\BrandForgeAI`  
**Active BrandForge Mode:** `WHATSAPP_PROVIDER=mock`, `WHATSAPP_ENABLED=false` (preserved; zero live WhatsApp messages sent)

---

## 1. Completed Inspection Summary (Meta Developer Console)

- **Meta App:** **BrandForge AI** (`App ID: 1506678148008646`) — **Unpublished** (Development/Testing mode), `0` required actions. Existing Instagram (`Manage messaging & content on Instagram`) and Facebook (`Manage everything on your Page`) use cases remain untouched.
- **WhatsApp Use Case:** **Connect with customers through WhatsApp** (`WHATSAPP_BUSINESS_MESSAGING`) is saved and active.
  - Permissions **`whatsapp_business_management`**, **`whatsapp_business_messaging`**, and **`business_management`** are all **Ready for testing**.
- **Business Portfolio:** Linked to Business Portfolio ID **`1691298479050749`**.
- **WhatsApp Business Account (WABA):** Meta-provided test WABA / Messaging Account ID **`2177982166137284`** is provisioned.
- **Test Phone Number:** Meta-provided sandbox test number **`+1 (555) 650-2639`** (`Claim a WhatsApp test number` = **Completed**), with **Phone Number ID `1521779397684320`**.
  - **Recipient Allowlist (`To`):** No recipient number selected yet (`Select a recipient number`).
- **Business Verification:** Not started (`Step 3. Business verification` shows `Start business verification` — optional for sandbox testing, required for production scaling / display name).

---

## 2. Required Configuration Values (Meta-Provided vs. User-Created)

| Variable | Source | Status / Value |
|---|---|---|
| `WHATSAPP_PHONE_NUMBER_ID` | **Meta-provided** (`Step 1. Try it out`) | `1521779397684320` |
| `WHATSAPP_BUSINESS_ACCOUNT_ID` | **Meta-provided** (`Step 1. Try it out`, Messaging account ID) | `2177982166137284` |
| `WHATSAPP_GRAPH_API_VERSION` | **Meta-provided** (`Step 1. Try it out` cURL uses `v25.0`; BrandForge defaults to `v21.0`) | Set `v25.0` (or `v21.0`) in `.env` |
| `WHATSAPP_ACCESS_TOKEN` | **Meta-provided** (`Step 1. Try it out → Generate token` for 24h test token, or **Business Settings → System Users** for permanent token) | **Awaiting your approval / generation** (never paste in chat) |
| `WHATSAPP_APP_SECRET` | **Meta-provided** (`App Settings → Basic → App Secret → Show`) | **Awaiting manual copy into `.env`** (never paste in chat) |
| `WHATSAPP_WEBHOOK_VERIFY_TOKEN` | **User-created** (generate your own 32+ char random secret string) | **Awaiting creation** in `.env` & Meta Webhook config |

---

## 3. BrandForge Integration & Webhook Readiness (`E:\BrandForgeAI`)

Inspected `app/services/whatsapp_provider.py`, `app/api/v1/approvals.py`, `app/services/brand_approval.py`, `frontend/src/components/WhatsAppApprovalCenter.tsx`, `.env.example`, `docker-compose.yml`, and `WHATSAPP_CLOUD_API_SETUP_GUIDE.md`:

- **Readiness:** BrandForge AI already implements all required Meta Cloud API components:
  - `MetaWhatsAppProvider` targeting `https://graph.facebook.com/{WHATSAPP_GRAPH_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages` (matches Meta's `Step 1. Try it out` cURL format).
  - `GET /api/v1/approvals/whatsapp/webhook` for Meta's `hub.mode=subscribe`, `hub.verify_token`, and `hub.challenge` verification.
  - `POST /api/v1/approvals/whatsapp/webhook` with `X-Hub-Signature-256` HMAC-SHA256 verification using `WHATSAPP_APP_SECRET`, 256 KB size cap (`413`), persistent `whatsapp_webhook_events` (`wamid`) deduplication, and interactive/text decision routing.
  - `WHATSAPP_PROVIDER=mock` and `WHATSAPP_ENABLED=false` remain active until you add credentials and explicitly approve switching to live mode.

### Webhook Configuration Requirements (When Ready)
1. **Public HTTPS Callback URL:** `https://<your-public-domain>/api/v1/approvals/whatsapp/webhook` (Meta rejects `http://localhost`; requires Render HTTPS URL or an approved HTTPS tunnel).
2. **GET Verification:** Meta sends `hub.mode`, `hub.verify_token`, and `hub.challenge`; BrandForge verifies `WHATSAPP_WEBHOOK_VERIFY_TOKEN` in constant time.
3. **POST Notifications & Signature:** Meta signs every POST with `X-Hub-Signature-256` using `WHATSAPP_APP_SECRET`.
4. **Webhook Field Subscription:** Subscribe to the **`messages`** field in **WhatsApp → Configuration → Webhook**.

---

## 4. Remaining Manual Steps & Blockers (Awaiting Your Approval)

1. **Add Test Recipient Number:** In Meta Console (`Step 1. Try it out → To → Select a recipient number → Manage phone number list`), add your Primary Approver's WhatsApp number and complete the OTP verification.
2. **Generate Access Token (Your Decision):** Click **Generate token** in `Step 1. Try it out` (24h temporary token) or create a System User permanent token in Meta Business Settings.
3. **Populate `E:\BrandForgeAI\.env` Locally:** Add `WHATSAPP_PHONE_NUMBER_ID=1521779397684320`, `WHATSAPP_BUSINESS_ACCOUNT_ID=2177982166137284`, `WHATSAPP_GRAPH_API_VERSION=v25.0`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_APP_SECRET`, and your own `WHATSAPP_WEBHOOK_VERIFY_TOKEN` (keep `WHATSAPP_PROVIDER=mock` and `WHATSAPP_ENABLED=false` until webhook is ready).
4. **Public HTTPS Webhook & `messages` Subscription:** Requires a public HTTPS URL (e.g., Render or an approved tunnel) before Meta's **Verify and Save** webhook check can succeed.
5. **Production Scaling (Optional Later):** Complete `Step 3. Business verification` and App Review if messaging external non-tester numbers.
