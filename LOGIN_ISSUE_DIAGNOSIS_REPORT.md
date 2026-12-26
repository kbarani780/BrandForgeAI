# BrandForge AI — Login Issue Diagnosis Report

**Date:** 2026-12-18  
**Symptom:** Login page displays `"Invalid email or password."` (`POST /api/v1/auth/login` → `401 Unauthorized`).

---

## 1. Root Cause

**No user or Owner account exists in PostgreSQL yet (`users` table count = `0`).**

- `ALLOW_PUBLIC_SIGNUP=false` and `ALLOW_OWNER_BOOTSTRAP=false` are active in production, so no account is created automatically and no hardcoded/default password exists.
- When login was attempted, the frontend reached the backend properly, and `authenticate_user()` in `app/services/auth.py` found no matching user row, returning the uniform `401` `"Invalid email or password."` response and recording `login_failed_unknown_email` in `auth_audit_logs`.

---

## 2. Diagnostic Evidence (Observed)

1. **PostgreSQL `users` & `auth_audit_logs`:**
   - `SELECT count(*) FROM users;` → **`0` rows**.
   - `auth_audit_logs` → 2 `login_failed_unknown_email` entries (`2026-12-18 08:08:31+00` and `2026-12-18 09:36:59+00`, `ip_prefix=172.19.0.0`).
2. **Backend Logs (`brandforge-backend`):**
   - `GET /api/v1/auth/config` → `200 OK`
   - `OPTIONS /api/v1/auth/login` → `200 OK`
   - `POST /api/v1/auth/login` → `401 Unauthorized`
3. **Auth, Hashing, JWT & Rate-Limit Configuration:**
   - `is_production = True`
   - `JWT_SECRET_KEY` length = `64` characters (valid, distinct from `TOKEN_ENCRYPTION_SECRET`).
   - Argon2id password hashing (`pwdlib`) verified working (`$argon2...`).
   - No account lockout or IP rate limiting is blocking login.
4. **End-to-End Verification (Rolled-Back PostgreSQL Transaction):**
   - Verified `bootstrap_owner_and_backfill_brands()` → `POST /api/v1/auth/login` (`200`, `bf_access_token`, `bf_refresh_token`, `bf_csrf_token` set) → `GET /api/v1/auth/me` (`200`, `global_role="owner"`) → `POST /api/v1/auth/logout` (`200`) → `GET /api/v1/auth/me` (`401`) inside an isolated rolled-back PostgreSQL transaction (`LOGIN_SESSION_ME_LOGOUT_VERIFIED=PASS`).
   - Confirmed `users` remains `0` rows and all existing brands, posts, automations, and social accounts were untouched.

---

## 3. Resolution — Create Your Initial Owner Account

Run the official interactive CLI bootstrap procedure from `BRANDFORGE_AI_FINAL_COMPLETION_REPORT.md` (Section 18) inside the `brandforge-backend` container:

```powershell
docker compose exec -it backend python -c "
from getpass import getpass
from app.database import SessionLocal
from app.services.authorization import bootstrap_owner_and_backfill_brands
import os
os.environ['ALLOW_OWNER_BOOTSTRAP'] = 'true'
email = input('Owner email: ').strip()
name = input('Owner full name: ').strip() or 'BrandForge Owner'
pw = getpass('Owner password (min 10 chars): ')
db = SessionLocal()
try:
    owner = bootstrap_owner_and_backfill_brands(db, email=email, password=pw, full_name=name)
    print('Created Owner:', owner.email)
finally:
    db.close()
"
```

Then open **`http://localhost:3000/login`** (use `localhost`, not `127.0.0.1`, so `Secure` cookies are accepted over local HTTP) and sign in with the email and password you just entered.
