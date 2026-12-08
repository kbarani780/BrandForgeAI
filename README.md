# BrandForge AI – Automation Suite

> **"Your Brand. Powered by AI. Automated for Growth."**

**BrandForge AI – Automation Suite** is an AI-powered platform that turns a structured brand brief into a complete brand strategy, six customizable content workflows, an approval-gated content calendar, and multi-platform publishing pipelines. It is designed for students, job seekers, working professionals, freelancers, creators, and business owners—requiring zero connected social accounts to create strategies, manage schedules, and publish manually.

## Core Features

* **Four-Agent Brand Strategy Pipeline:** Generates market research, brand persona, positioning/messaging, and an independent critic score (0–10) from a structured brand brief.
* **Strategy Management & Exports:** Browse strategy history with search/filters, inspect detailed reports, and export strategies as **JSON**, **Markdown**, or **PDF** (ReportLab).
* **Automation Center:** Builds six tailored content workflows per strategy (LinkedIn, Instagram, Facebook, Daily Drafting, Editorial Approval, Weekly Planning) with manual **Run Now** execution and run logs.
* **Approval-Gated Content Lifecycle & Calendar:** Enforces a strict finite state machine (`draft` -> `pending_approval` -> `approved` -> `scheduled` -> `published`, plus `rejected` with required feedback) across Month, Week, and List calendar views.
* **Manual & Connected Social Publishing:** Supports **1-click Manual Copy & Post** across all platforms with zero connected accounts, plus OAuth integrations for **Instagram Professional (Business/Creator)** accounts and **Facebook Pages**.

---

## Brand Identity

* **Official Product Name:** BrandForge AI – Automation Suite
* **Short Product Name:** BrandForge AI
* **Product Descriptor:** AI-Powered Automation Suite
* **Tagline:** *"Your Brand. Powered by AI. Automated for Growth."*

---

## Four-Agent AI Architecture

Brand strategy synthesis is coordinated sequentially by `BrandStrategyOrchestrator` (`app/agents/orchestrator.py`), using **NVIDIA NIM** (`nvidia/nemotron-3.5-lightning-30b-a3b` via OpenAI-compatible Chat Completions) as the underlying LLM (with OpenRouter fallback support):

1. **`MarketResearchAgent` (`app/agents/market_research.py`)**: Synthesizes industry trends, target audience insights, competitive gaps, and strategic opportunities as structured analytical hypotheses.
2. **`BrandPersonaAgent` (`app/agents/brand_persona.py`)**: Defines brand archetype, mission, vision, core values, tone of voice, and communication guidelines.
3. **`PositioningAgent` (`app/agents/positioning.py`)**: Crafts the Unique Value Proposition (UVP), Moore-style positioning statement, elevator pitch, taglines, and messaging pillars.
4. **`CriticAgent` (`app/agents/critic.py`)**: Independently audits the combined strategy for coherence and differentiation, producing a 0–10 score, approval flag, strengths, weaknesses, and recommendations.

Each agent output is parsed and strictly validated into Pydantic v2 schemas before persistence in PostgreSQL.

---

## Technology Stack

* **Backend**: Python 3.12, FastAPI, SQLAlchemy 2.0 (`psycopg` v3), Alembic, Pydantic v2, APScheduler, ReportLab (PDF), Cryptography (Fernet AES-128-CBC + HMAC-SHA256), `httpx`.
* **Frontend**: Next.js 14 (App Router), React, TypeScript, Tailwind CSS, Lucide React.
* **AI Inference**: NVIDIA NIM (`nvidia/nemotron-3.5-lightning-30b-a3b`), OpenRouter fallback.
* **Database**: PostgreSQL 16 Alpine (containerized runtime) and SQLite (unit/integration testing).
* **Containerization**: Docker, Docker Compose, non-root runtime containers (`brandforge` UID 1001, `nextjs` UID 1001).

---

## Prerequisites for Windows

1. **Docker Desktop for Windows** (with WSL 2 backend enabled) and Docker Compose v2.20+.
2. **PowerShell 5.1+** or Windows Terminal.
3. **NVIDIA NIM API Key** (or OpenRouter API Key) for live AI strategy generation.
4. *(Optional, for running local tests/builds outside Docker)*: **Python 3.12** (`.venv`) and **Node.js 20 LTS** + npm.

---

## Environment Variable Setup

Copy `.env.example` to `.env` in the project root (`BrandForgeAI/.env`) and populate the placeholders locally. **Never commit `.env` or share secrets.** *(Optional cloud Blueprint template `.env.render.example` is also provided for Render evaluation, containing placeholders only.)*

```powershell
Copy-Item .env.example .env
```

Generate a 32-byte URL-safe base64 Fernet encryption key (required when `ENVIRONMENT=production`):

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Key environment variables (set values only in `.env`, never in code):

| Variable | Purpose | Safe Local / Example Value |
| :--- | :--- | :--- |
| `ENVIRONMENT` | Runtime security mode (`development`, `test`, `production`) | `production` |
| `CORS_ORIGINS` | Comma-separated allowed browser origins | `http://localhost:3000,http://127.0.0.1:3000` |
| `POSTGRES_USER` / `POSTGRES_DB` | PostgreSQL user and database name | `brandforge` |
| `POSTGRES_PASSWORD` | PostgreSQL password | *(set strong password in `.env`)* |
| `TOKEN_ENCRYPTION_SECRET` | Fernet key for social OAuth tokens at rest | *(generated 44-char key in `.env`)* |
| `NVIDIA_API_KEY` | NVIDIA NIM inference credential | *(set API key in `.env`)* |
| `NVIDIA_BASE_URL` | NVIDIA NIM API base URL | `https://integrate.api.nvidia.com/v1` |
| `NVIDIA_MODEL` | Active Nemotron model identifier | `nvidia/nemotron-3.5-lightning-30b-a3b` |
| `NEXT_PUBLIC_API_BASE_URL` | Browser-reachable backend URL (baked at build time) | `http://localhost:8000` |
| `ENABLE_BACKGROUND_SCHEDULER` | Enables in-process APScheduler job runner | `true` |
| `INSTAGRAM_APP_ID` / `INSTAGRAM_APP_SECRET` | Meta App credentials for Instagram OAuth | *(set Meta App creds in `.env`)* |
| `INSTAGRAM_CONFIG_ID` | Meta Unified Login for Business config ID (optional) | *(set if using Unified Login)* |
| `INSTAGRAM_REDIRECT_URI` | OAuth callback URL matching Meta Dashboard | `http://localhost:8000/api/v1/integrations/instagram/callback` |
| `INSTAGRAM_FRONTEND_REDIRECT_URL` | Frontend redirect target after OAuth | `http://localhost:3000/integrations` |

---

## Installation Steps

1. **Clone the private repository and enter the project directory:**
   ```powershell
   git clone https://github.com/kbarani780/BrandForgeAI.git
   cd BrandForgeAI
   ```
2. **Create your local environment file:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Populate `POSTGRES_PASSWORD`, `TOKEN_ENCRYPTION_SECRET`, `CORS_ORIGINS`, and `NVIDIA_API_KEY` in `.env` (see **Environment Variable Setup** below).
3. *(Optional, for running local tests/lint outside Docker)* **Set up Python & Node dependencies:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   cd frontend
   npm install
   cd ..
   ```

---

## Docker Startup & Shutdown Commands

Run all commands from the project root directory (`BrandForgeAI`):

* **Build and start all containers (PostgreSQL, FastAPI backend, Next.js frontend):**
  ```powershell
  docker compose up -d --build
  ```
* **Start existing built containers without rebuilding:**
  ```powershell
  docker compose up -d
  ```
* **Check container health status:**
  ```powershell
  docker compose ps
  ```
* **View backend logs (tokens/codes/secrets are redacted):**
  ```powershell
  docker compose logs -f backend
  ```
* **Gracefully stop containers while preserving PostgreSQL data & connected accounts:**
  ```powershell
  docker compose down
  ```
  > **Warning:** Never run `docker compose down -v` unless you intentionally want to wipe the `postgres_data` database volume, saved strategies, scheduled posts, and connected accounts.

---

## Local Service URLs

* **Frontend Web UI (Dashboard):** [http://localhost:3000/dashboard](http://localhost:3000/dashboard) (Landing page: [http://localhost:3000](http://localhost:3000))
* **Backend Swagger / OpenAPI Docs:** [http://localhost:8000/docs](http://localhost:8000/docs) *(enabled when `ENVIRONMENT=development`; disabled when `ENVIRONMENT=production`)*
* **Backend Health Check:** [http://localhost:8000/health](http://localhost:8000/health)
* **Backend Safe Config Status:** [http://localhost:8000/api/v1/status](http://localhost:8000/api/v1/status)
* **PostgreSQL Loopback Port:** `127.0.0.1:5432` (isolated from public network interfaces)

---

## Social Publishing Requirements & Known Limitations

* **Zero Accounts Required & Manual Publishing Workflow:** Strategy creation, editing, exports, automation planning, calendar scheduling, and **Manual Copy & Post** work with zero connected social accounts. For manual publishing (including LinkedIn Manual Mode and personal Instagram/Facebook profiles), open a post in the Content Calendar, click **Copy Post**, paste it into the target social app manually, and confirm **I Have Published This Post** (`publication_method="manual"`).
* **Instagram Automated Publishing:** Supports **Instagram Professional (Business or Creator)** accounts via Meta Graph API v21.0 (`POST /{ig-user-id}/media` -> `status_code` polling -> `POST /{ig-user-id}/media_publish` -> `permalink` lookup). Requires a publicly accessible HTTPS JPEG image URL and `instagram_content_publish` permission. Personal Instagram accounts use manual Copy & Post. External public user onboarding requires Meta App Review / Live Mode.
* **Facebook & LinkedIn:** Facebook Pages OAuth + Page verification is enabled (`FacebookPublisher`, Pages only; personal profiles use manual Copy & Post), with live external publishing held until explicit approval. LinkedIn defaults to **LinkedIn Manual Publishing Mode** (`LINKEDIN_PUBLISHING_MODE=manual`) via **Copy Post**, **Open LinkedIn** (`https://www.linkedin.com/feed/`), and **I Have Published This Post** confirmation (OAuth 2.0 + Posts API code is implemented and preserved behind `LINKEDIN_PUBLISHING_MODE=api`, pending an approved LinkedIn Developer App).
* **Deployment Boundary:** BrandForge AI is **Demo Ready** and **Private Deployment Ready** (single-workspace). It is **not Public Production Ready** because user authentication (JWT/OAuth2), RBAC, and multi-tenant data isolation are not yet implemented.

See full details in:
* [documentation/final_demo_script.md](documentation/final_demo_script.md)
* [documentation/project_setup_guide.md](documentation/project_setup_guide.md)
* [documentation/known_limitations.md](documentation/known_limitations.md)

---

## Running Tests & Quality Checks

Run tests locally (using SQLite and mocked HTTP/LLM transports—no live social accounts or external API calls are triggered):

* **Backend Automated Tests (pytest):**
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

## Concise Troubleshooting

1. **Docker fails to start / pipe permission error:** Ensure Docker Desktop is running and WSL 2 engine is healthy, then retry `docker compose up -d`.
2. **Backend exits immediately on startup (`TOKEN_ENCRYPTION_SECRET` / `CORS_ORIGINS` error):** When `ENVIRONMENT=production`, both variables are mandatory in `.env`. Generate a valid 44-character Fernet key and set explicit comma-separated origins (never `*`).
3. **Database connection refused or schema mismatch:** Check `docker compose ps` to confirm `brandforge-postgres` is `healthy`. `docker-entrypoint.sh` automatically runs `alembic upgrade head`; inspect `docker compose logs backend` for SQL migration errors.
4. **Strategy creation fails with HTTP `503` or `502`:** Verify `NVIDIA_API_KEY` and `NVIDIA_MODEL` are populated in `.env` and `GET http://localhost:8000/api/v1/status` shows `"api_key_configured": true`.
5. **Frontend loads on `localhost:3000` but cannot reach API:** Confirm `NEXT_PUBLIC_API_BASE_URL=http://localhost:8000` in `.env` (must be reachable by your browser, not `http://backend:8000`). Rebuild frontend if changed (`docker compose up -d --build frontend`).
