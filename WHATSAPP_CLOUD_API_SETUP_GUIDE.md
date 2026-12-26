# BrandForge AI — Meta WhatsApp Cloud API Setup Guide

## 1. Prerequisites & Account Setup
1. Sign in at [developers.facebook.com](https://developers.facebook.com/).
2. Click **My Apps → Create App → Other → Business** and link your Meta Business Portfolio.
3. Add the **WhatsApp** product from the App Dashboard.
4. Under **WhatsApp → API Setup**, select or create a **WhatsApp Business Account (WABA)** and configure either the Meta **Test Number** (for sandbox testing) or a dedicated **Business Phone Number**.
5. Record these non-code values for your local `.env` (never commit `.env` to Git):
   - **Phone Number ID** (`WHATSAPP_PHONE_NUMBER_ID`)
   - **WhatsApp Business Account ID** (`WHATSAPP_BUSINESS_ACCOUNT_ID`)
   - **App Secret** from **App Settings → Basic** (`WHATSAPP_APP_SECRET`)
   - **Access Token** (`WHATSAPP_ACCESS_TOKEN` — use a 24h temporary token for quick tests or a **System User** permanent token with `whatsapp_business_messaging` and `whatsapp_business_management` for production)
   - **Webhook Verify Token** (`WHATSAPP_WEBHOOK_VERIFY_TOKEN` — a 32+ char random string you generate)

---

## 2. Environment Configuration (`E:\BrandForgeAI\.env`)
Keep `WHATSAPP_PROVIDER=mock` and `WHATSAPP_ENABLED=false` during local development. When ready for live Meta Cloud API testing:

```env
WHATSAPP_PROVIDER=meta
WHATSAPP_ENABLED=true
WHATSAPP_GRAPH_API_VERSION=v21.0
WHATSAPP_ACCESS_TOKEN=your_meta_access_token
WHATSAPP_PHONE_NUMBER_ID=your_phone_number_id
WHATSAPP_BUSINESS_ACCOUNT_ID=your_waba_id
WHATSAPP_APP_SECRET=your_meta_app_secret
WHATSAPP_WEBHOOK_VERIFY_TOKEN=your_random_verify_token
WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES=60
```

---

## 3. Webhook Setup (Requires Public HTTPS)
1. Expose your backend over HTTPS (e.g. Render backend URL or a temporary tunnel pointing to `http://localhost:8000`).
2. In **Meta App Dashboard → WhatsApp → Configuration → Webhook → Edit**:
   - **Callback URL:** `https://<your-public-domain>/api/v1/approvals/whatsapp/webhook`
   - **Verify Token:** exact value of `WHATSAPP_WEBHOOK_VERIFY_TOKEN`
3. Click **Verify and Save** (`GET /api/v1/approvals/whatsapp/webhook` validates `hub.mode=subscribe` and `hub.verify_token` in constant time and returns `hub.challenge`).
4. Subscribe to the **`messages`** webhook field.

---

## 4. Template Submission
Submit the 4 Utility templates documented in [whatsapp_message_templates.md](documentation/whatsapp_message_templates.md) in **Meta WhatsApp Manager → Message Templates** before initiating notifications outside a 24-hour customer-service window.

---

## 5. Local Testing (Mock Mode)
- Run `.\.venv\Scripts\python.exe -m pytest tests/test_whatsapp_approvals.py tests/test_whatsapp_cloud_api.py -v` to test E.164 normalization, `MetaWhatsAppProvider` Graph API payloads, rate-limit/5xx retries, `GET`/`POST` webhook verification, interactive button replies, duplicate `wamid` suppression, and RBAC without sending real WhatsApp messages.
- Use **Settings → Brand WhatsApp Approval Center** to test mock notifications and inspect masked status.

---

## 6. Production Activation Checklist
- [ ] Business Verification completed in Meta Business Settings.
- [ ] `whatsapp_business_messaging` and `whatsapp_business_management` approved in App Review (if messaging non-tester numbers).
- [ ] System User permanent token generated and stored in `.env` / Render secret env vars.
- [ ] `WHATSAPP_APP_SECRET` and `WHATSAPP_WEBHOOK_VERIFY_TOKEN` configured.
- [ ] Webhook subscribed to `messages` over HTTPS.
- [ ] Owner runs **Test Connection** in **Settings → Brand WhatsApp Approval Center**.
- [ ] Switch `WHATSAPP_PROVIDER=meta` and `WHATSAPP_ENABLED=true`.

---

## 7. Security & Known Limitations
- **Security:** `X-Hub-Signature-256` HMAC verification, constant-time token checks, SHA-256 hashed one-time expiring approval tokens, E.164 phone validation, primary-approver-only enforcement, brand-level RBAC, 256 KB webhook payload limit (`413`), persistent `whatsapp_webhook_events` (`wamid`) deduplication, and `log_security.py` secret redaction. WhatsApp approval never auto-publishes posts.
- **Ambiguous Timeouts & Non-Idempotent Delivery:** `MetaWhatsAppProvider` retries only pre-transmission connection errors (`ConnectTimeout`/`ConnectError`) and explicit `429` (honoring `Retry-After`) or `5xx` responses. Post-transmission read/write timeouts (`ambiguous_timeout`) are **not** automatically retried so approvers do not receive duplicate WhatsApp messages.
- **24-Hour Window & Templates:** Business-initiated messages outside an open 24-hour customer-service window require a Meta-approved template (`WHATSAPP_APPROVAL_TEMPLATE_NAME` / `brandforge_post_approval`).
- **Limitations:** Meta Sandbox requires recipient numbers to be added to the tester allowlist.
