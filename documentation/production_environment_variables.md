# BrandForge AI – Production Environment Variables

Reference template: [.env.render.example](../.env.render.example). Never commit real secret values or paste tokens into source files.

---

## 1. Core Application & Security Variables

| Variable | Web Service | Worker | Required in Prod | Description & Validation Rules |
|---|---|---|---|---|
| `ENVIRONMENT` | `production` | `production` | Yes | Enables strict validation, HTTPS security headers, CSP (`default-src 'none'; frame-ancestors 'none'`), and disables `/docs`, `/redoc`, `/openapi.json`. |
| `TOKEN_ENCRYPTION_SECRET` | `sync: false` | `sync: false` | Yes | Valid 32-byte URL-safe base64 Fernet key (44 chars). Startup fails fast if missing or invalid. |
| `CORS_ORIGINS` | `sync: false` | — | Yes | Comma-separated exact HTTPS frontend origins (e.g. `https://brand-forge-ai-weld.vercel.app`). Wildcard `*` is rejected. |
| `FORWARDED_ALLOW_IPS` | `*` | — | Optional | Trusted reverse-proxy hops passed to Uvicorn `--forwarded-allow-ips` behind Render's TLS terminator. |
| `RUN_MIGRATIONS_ON_STARTUP` | `false` | `false` | Yes (Render) | Prevents concurrent replicas/workers from running Alembic on boot. Local Compose defaults to `true`. |

---

## 2. Database Configuration

| Variable | Web Service | Worker | Required in Prod | Description & Validation Rules |
|---|---|---|---|---|
| `DATABASE_URL` | From `brandforge-db` | From `brandforge-db` | Yes | PostgreSQL connection string (`postgres://`, `postgresql://`, or `postgresql+psycopg://` — normalized automatically). SQLite URLs and empty values fail fast in production. |
| `DB_SSL_MODE` | Optional (`require`) | Optional (`require`) | Optional | Passed as libpq `sslmode` when connecting externally and `sslmode=` is not already in `DATABASE_URL`. |
| `DB_POOL_SIZE` | `5` | `5` | Optional | SQLAlchemy persistent connection pool size (default `5`). |
| `DB_MAX_OVERFLOW` | `10` | `10` | Optional | Maximum overflow connections above `DB_POOL_SIZE` (default `10`). |
| `DB_POOL_RECYCLE` | `1800` | `1800` | Optional | Seconds before recycling pooled connections (default `1800`). |
| `DB_POOL_TIMEOUT` | `30` | `30` | Optional | Pool checkout wait timeout in seconds (default `30`). |

---

## 3. Scheduler & Worker Configuration

| Variable | Web Service | Worker | Required in Prod | Description |
|---|---|---|---|---|
| `ENABLE_BACKGROUND_SCHEDULER` | `false` | `true` | Yes | Keeps scheduling disabled in web replicas (`brandforge-api`) and enabled only in `brandforge-worker`. |
| `SCHEDULER_INTERVAL_SECONDS` | — | `30` | Optional | Sweep interval in seconds (`>= 5`, default `30`). |
| `AUTOMATION_CATCHUP_GRACE_MINUTES` | — | `15` | Optional | Positive integer (default `15`). Active automations overdue by more than this window after downtime/restart are skipped and fast-forwarded to their next future schedule instead of executing late. Does not affect scheduled-post publishing. |

---

## 4. AI Provider Variables

| Variable | Web Service | Worker | Required | Description |
|---|---|---|---|---|
| `NVIDIA_API_KEY` | `sync: false` | `sync: false` | Yes (for AI) | NVIDIA NIM API credential. Stored in Render secret store only. |
| `NVIDIA_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Same | Yes | OpenAI-compatible AI endpoint base URL. |
| `NVIDIA_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | Same | Yes | Model identifier used by strategy & content agents. |

---

## 5. Meta OAuth Configuration (Instagram & Facebook)

| Variable | Web Service | Worker | Validation / Notes |
|---|---|---|---|
| `STRICT_PRODUCTION_OAUTH_URLS` | `true` | — | Fails fast on startup if any OAuth redirect/frontend URL uses `http://`, `localhost`, or `*.trycloudflare.com`. |
| `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_CONFIG_ID` | `sync: false` | Optional | Meta App ID, App Secret, and Unified Login Config ID. Never expose in frontend or logs. |
| `INSTAGRAM_REDIRECT_URI` | `sync: false` | — | Permanent HTTPS callback: `https://api.<approved-domain>/api/v1/integrations/instagram/callback`. |
| `INSTAGRAM_FRONTEND_REDIRECT_URL` | `sync: false` | — | Deployed Vercel integrations URL: `https://brand-forge-ai-weld.vercel.app/integrations`. |
| `INSTAGRAM_SCOPES` | Default scopes | — | Default: `instagram_business_basic,instagram_business_content_publish`. |
| `FACEBOOK_APP_ID`, `FACEBOOK_APP_SECRET`, `FACEBOOK_CONFIG_ID` | `sync: false` | Optional | Falls back to `INSTAGRAM_APP_*` when sharing a unified Meta App. |
| `FACEBOOK_REDIRECT_URI` | `sync: false` | — | Permanent HTTPS callback: `https://api.<approved-domain>/api/v1/integrations/facebook/callback`. |
| `FACEBOOK_FRONTEND_REDIRECT_URL` | `sync: false` | — | Deployed Vercel integrations URL: `https://brand-forge-ai-weld.vercel.app/integrations`. |
| `FACEBOOK_SCOPES` | Default scopes | — | Default: `pages_show_list,pages_read_engagement,pages_manage_posts`. |
| `LINKEDIN_PUBLISHING_MODE` | `manual` *(default)* | `manual` | `manual` enforces Copy Post & Open LinkedIn workflow (`oauth_enabled=false`); `api` enables OAuth 2.0 + Posts API when an approved LinkedIn Developer App is configured. |

---

## 6. Local vs. Production Separation Summary

- **Local Development (`.env` + `docker-compose.yml`):** `ENVIRONMENT=development`, local `brandforge-postgres`, `RUN_MIGRATIONS_ON_STARTUP=true`, `ENABLE_BACKGROUND_SCHEDULER=true`, OpenAPI `/docs` enabled, local `localhost` / Cloudflare tunnel callbacks untouched.
- **Render Production (`render.yaml`):** `ENVIRONMENT=production`, Managed PostgreSQL 16 required, `RUN_MIGRATIONS_ON_STARTUP=false` (migrations run once via `preDeployCommand`), separate web/worker roles, Swagger/OpenAPI disabled, `STRICT_PRODUCTION_OAUTH_URLS=true`.
