# Temporary WhatsApp Webhook Gateway (`127.0.0.1:8010`)

This guide documents how to run, stop, and verify the isolated local WhatsApp webhook gateway at [`scripts/whatsapp_webhook_gateway.py`](../scripts/whatsapp_webhook_gateway.py).

---

## 1. Purpose & Security Design

The gateway exposes **only** the WhatsApp Cloud API webhook path on loopback (`127.0.0.1:8010`) and forwards valid requests to the BrandForge AI backend (`http://127.0.0.1:8000/api/v1/approvals/whatsapp/webhook`):

- **Allowed routes:**
  - `GET /api/v1/approvals/whatsapp/webhook` (Meta webhook verification challenge)
  - `POST /api/v1/approvals/whatsapp/webhook` (Meta webhook event delivery)
- **Rejected routes & methods:**
  - All other paths (`/`, `/docs`, `/redoc`, `/openapi.json`, `/health`, `/api/v1/auth/login`, `/api/v1/approvals/whatsapp/status`, etc.) return `404 Not Found`.
  - All other HTTP methods (`PUT`, `PATCH`, `DELETE`, `OPTIONS`, `HEAD`) on `/api/v1/approvals/whatsapp/webhook` return `405 Method Not Allowed`.
- **Header allowlist:** Only `Content-Type`, `X-Hub-Signature-256`, and `X-Hub-Signature` are forwarded. `Authorization`, `Cookie`, and other unrelated headers are stripped.
- **Payload size limit:** Enforces a strict `256 KB` (`262,144` bytes) limit on `POST` bodies and returns `413` before forwarding oversized requests.
- **Safe logging:** `uvicorn` access logging is disabled (`access_log=False`) so `hub.verify_token` query parameters are never printed. Gateway logs record only HTTP method, path, upstream status code, and byte count—never secrets, signatures, tokens, message bodies, or personal data.

---

## 2. How to Start and Stop Locally

### Start (foreground terminal)

From `E:\BrandForgeAI`:

```powershell
E:\BrandForgeAI\.venv\Scripts\python.exe scripts\whatsapp_webhook_gateway.py
```

The gateway binds strictly to `http://127.0.0.1:8010`.

### Stop

Press `Ctrl+C` in the terminal running `whatsapp_webhook_gateway.py`.

---

## 3. Local Verification (No Tunnel / No Meta Calls)

With the BrandForge AI backend running on `127.0.0.1:8000` and the gateway running on `127.0.0.1:8010`:

1. **Verify non-webhook routes are blocked (`404`):**

```powershell
curl.exe -i http://127.0.0.1:8010/docs
curl.exe -i http://127.0.0.1:8010/api/v1/health
```

2. **Verify disallowed methods are blocked (`405`):**

```powershell
curl.exe -i -X PUT http://127.0.0.1:8010/api/v1/approvals/whatsapp/webhook
```

3. **Verify GET webhook forwarding:**
   - Send a `GET` request to `http://127.0.0.1:8010/api/v1/approvals/whatsapp/webhook?hub.mode=subscribe&hub.verify_token=<invalid>&hub.challenge=test123`.
   - Expect `403 Forbidden` from the backend (proving forwarding works while challenge verification remains enforced).

4. **Verify POST signature enforcement:**
   - Send an unsigned `POST` request to `http://127.0.0.1:8010/api/v1/approvals/whatsapp/webhook`.
   - Expect `503 Service Unavailable` when `WHATSAPP_PROVIDER=mock` / `WHATSAPP_ENABLED=false`, or `401 Unauthorized` when Meta mode is active without a valid `X-Hub-Signature-256`.

5. **Run automated gateway unit tests:**

```powershell
E:\BrandForgeAI\.venv\Scripts\python.exe -m pytest tests/test_whatsapp_webhook_gateway.py -v
```

---

## 4. Security Limitations

- **Loopback HTTP only:** The gateway serves plain HTTP on `127.0.0.1:8010`; TLS termination must be provided by the external tunnel if you later approve starting one.
- **No rate limiting at the gateway layer:** High-volume flood protection relies on the upstream tunnel/reverse proxy or additional middleware if exposed publicly.
- **Backend mock-mode gate:** While `WHATSAPP_PROVIDER=mock` and `WHATSAPP_ENABLED=false` in `.env`, `POST /api/v1/approvals/whatsapp/webhook` on the backend intentionally returns `503`.
- **Single-process local utility:** Intended strictly as a temporary development/testing gateway, not a production ingress proxy.
