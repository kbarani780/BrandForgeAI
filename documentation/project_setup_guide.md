# BrandForge AI – Project Setup Guide (Windows & Docker)

**Official Product Name:** BrandForge AI – Automation Suite  
**Tagline:** *"Your Brand. Powered by AI. Automated for Growth."*

---

## 1. Prerequisites (Windows)

1. **Docker Desktop for Windows** (Docker Engine 24+ and Docker Compose v2.20+, WSL 2 backend enabled).
2. **PowerShell 5.1+** (built into Windows 10/11) or Windows Terminal.
3. **NVIDIA NIM API Key** from [build.nvidia.com](https://build.nvidia.com/) (or an OpenRouter API Key).
4. *(Optional for running local automated tests / frontend build outside containers)*:
   - **Python 3.12** with project virtual environment `.venv` (`pip install -r requirements.txt`)
   - **Node.js 20 LTS** and npm (`cd frontend && npm install`)

---

## 2. Environment Configuration (`.env`)

All runtime secrets live only in the project-root `.env` file (`C:\Users\Madhavan\Documents\BrandForgeAI\.env`), which is excluded from Git (`.gitignore`) and Docker build contexts (`.dockerignore`). **Never hardcode or share real keys.**

1. Copy the template if `.env` does not exist yet:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Generate a valid 32-byte URL-safe base64 Fernet encryption key for `TOKEN_ENCRYPTION_SECRET`:
   ```powershell
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
3. Verify your `.env` includes all required settings:
   - **Core Runtime:** `ENVIRONMENT=production`, `CORS_ORIGINS=http://localhost:3000,http://127.0.0.1:3000`, `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000`, `ENABLE_BACKGROUND_SCHEDULER=true`
   - **PostgreSQL:** `POSTGRES_USER=brandforge`, `POSTGRES_DB=brandforge`, `POSTGRES_PASSWORD=<strong-password>`, `POSTGRES_PORT_BIND=127.0.0.1:5432`
   - **Security:** `TOKEN_ENCRYPTION_SECRET=<generated-fernet-key>`
   - **AI Provider:** `NVIDIA_API_KEY=<your-key>`, `NVIDIA_BASE_URL=https://integrate.api.nvidia.com/v1`, `NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b`
   - **Instagram OAuth (Optional):** `INSTAGRAM_APP_ID`, `INSTAGRAM_APP_SECRET`, `INSTAGRAM_CONFIG_ID` (for Unified Login), `INSTAGRAM_REDIRECT_URI`, `INSTAGRAM_FRONTEND_REDIRECT_URL=http://localhost:3000/integrations`

---

## 3. Starting & Stopping with Docker Compose

Open PowerShell in `C:\Users\Madhavan\Documents\BrandForgeAI`:

### Build & Start All Services
```powershell
docker compose up -d --build
```

### Start Previously Built Services
```powershell
docker compose up -d
```

### Validate Compose Configuration & Check Container Health
```powershell
docker compose config --quiet
docker compose ps
```
All three containers should report **`Up (healthy)`**:
- `brandforge-postgres` (`postgres:16-alpine`, loopback `127.0.0.1:5432`)
- `brandforge-backend` (Python 3.12 + FastAPI + Uvicorn + APScheduler, port `8000`)
- `brandforge-frontend` (Node.js 20 Alpine + Next.js 14 production server, port `3000`)

### Inspect Service Logs Safely
```powershell
docker compose logs --tail 50 backend
```
*(Secret redaction filters mask `access_token`, `client_secret`, `code`, `state`, `Bearer` headers, and OAuth cookies.)*

### Stop Containers Safely (Preserves Database & Connected Accounts)
```powershell
docker compose down
```
> **Important:** Do **not** run `docker compose down -v` unless you want to erase the `postgres_data` volume (saved strategies, automations, scheduled posts, and connected accounts).

---

## 4. Local Application Endpoints

| Service | URL | Purpose |
| :--- | :--- | :--- |
| **Frontend Web UI** | [http://localhost:3000](http://localhost:3000) | Dashboard, Strategy Creator, History, Automations, Calendar, Integrations, Settings |
| **Backend Swagger Docs** | [http://localhost:8000/docs](http://localhost:8000/docs) | Interactive OpenAPI 3 UI *(enabled in `development`; disabled in `production`)* |
| **Health Probe** | [http://localhost:8000/health](http://localhost:8000/health) | Returns `{"status": "healthy"}` |
| **Safe Config Status** | [http://localhost:8000/api/v1/status](http://localhost:8000/api/v1/status) | Boolean AI provider & Instagram OAuth readiness (no secrets exposed) |
| **Instagram OAuth Status** | [http://localhost:8000/api/v1/integrations/instagram/status](http://localhost:8000/api/v1/integrations/instagram/status) | Auth mode (`unified_login` / `instagram_login`) & configured field flags |

---

## 5. Running Verification Suites Locally (Without Touching Live Social Accounts)

* **Backend Automated Tests (SQLite + Mocked HTTP/LLM Clients):**
  ```powershell
  .\.venv\Scripts\python.exe -m pytest tests --tb=short
  ```
* **Frontend Lint & Production Build:**
  ```powershell
  cd frontend
  npm run lint
  npm run build
  ```

---

## 6. Troubleshooting Guide

### A. Docker & Container Startup Errors
* **`permission denied while trying to connect to the docker API` / pipe error:** Docker Desktop is stopped or still booting. Launch Docker Desktop, wait until the whale icon shows running, and re-run `docker compose up -d`.
* **`backend` exits with `TOKEN_ENCRYPTION_SECRET must be configured when ENVIRONMENT=production`:** Ensure `TOKEN_ENCRYPTION_SECRET` in `.env` is a valid 44-character Fernet key.
* **`backend` exits with `CORS_ORIGINS must be configured when ENVIRONMENT=production`:** Ensure `CORS_ORIGINS` is set to explicit origins (e.g., `http://localhost:3000,http://127.0.0.1:3000`) and never `*`.

### B. Database & Alembic Migration Errors
* **Backend waits or fails connecting to Postgres:** Confirm `brandforge-postgres` is `healthy` (`docker compose ps`). Verify `POSTGRES_PASSWORD` and `POSTGRES_USER` match the credentials initialized inside `postgres_data`.
* **Checking current migration revision:**
  ```powershell
  docker exec brandforge-backend alembic current
  ```
  Expected head revision: `c4e8a91d2b10 (head)`.

### C. NVIDIA NIM API Errors
* **HTTP `503` (`OpenRouter / NVIDIA is not configured`):** Set `NVIDIA_API_KEY` and `NVIDIA_MODEL` in `.env` and recreate the backend (`docker compose up -d backend`). Confirm `GET http://localhost:8000/api/v1/status` reports `"api_key_configured": true`.
* **HTTP `502` (`upstream provider or validation error`):** Check internet connectivity from Docker (`docker logs --tail 30 backend`), verify `NVIDIA_MODEL=nvidia/nemotron-3.5-lightning-30b-a3b`, or check NVIDIA NIM key quota/validity.

### D. Instagram OAuth / Frontend Connectivity
* **Frontend cannot reach backend API:** Verify `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` in `.env` (must be accessible by your browser, not `http://backend:8000`) and rebuild frontend (`docker compose up -d --build frontend`).
* **Instagram OAuth callback unreachable from Meta:** Meta requires an HTTPS callback URI matching `INSTAGRAM_REDIRECT_URI` (e.g., via Cloudflare Tunnel pointing to `localhost:8000`) registered in the Meta Developer App Dashboard.
