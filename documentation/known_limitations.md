# BrandForge AI – Known Limitations & Scope Boundaries

**Official Product Name:** BrandForge AI – Automation Suite  
**Release Readiness Verdict:** **Demo Ready** and **Private Deployment Ready** *(Not Public Production Ready)*

This document outlines the verified operational boundaries, platform policy constraints, and architectural scope of BrandForge AI to maintain full technical and academic transparency.

---

## 1. Authentication & Multi-Tenancy Boundaries

* **Single-Workspace Architecture:** User registration, password/JWT authentication, role-based access control (RBAC), and multi-tenant data isolation are **not** implemented.
* **Exposure Restriction:** Do not expose port `8000` (FastAPI) or port `3000` (Next.js) directly to the public internet without placing an external authentication gateway / VPN / private reverse-proxy access control in front of it.

---

## 2. AI Strategy & Market Research Scope

* **Parametric LLM Synthesis vs. Empirical Research:** Insights produced by `MarketResearchAgent` (market trends, audience pain points, competitor comparisons) are synthesized from the user-submitted `BrandBrief` and NVIDIA Nemotron's parametric training knowledge. They serve as structured strategic hypotheses and **do not** represent live web-scraped telemetry, financial audits, or verified primary survey research.
* **Upstream Latency & Determinism:** Live strategy generation requires outbound internet access to NVIDIA NIM (`integrate.api.nvidia.com`) and a valid `NVIDIA_API_KEY`.

---

## 3. Social Media Integration & Publishing Constraints

### Instagram (Meta Graph API v21.0)
* **Professional Accounts Only for Auto-Publishing:** Automated container creation (`POST /{ig-user-id}/media`) and publishing (`POST /{ig-user-id}/media_publish`) support **Instagram Professional (Business or Creator)** accounts only. Standard personal Instagram accounts are explicitly restricted by Meta policy and are automatically routed to BrandForge's manual **Copy & Post** workflow.
* **Public HTTPS Media Requirement:** Automated Instagram feed publishing requires a publicly reachable HTTPS JPEG image URL (`image_url`) that Meta's servers can fetch without authentication or bot-blocking.
* **Meta App Review & Development Mode:** Public multi-user onboarding requires Meta App Review approval (`instagram_content_publish`, `instagram_basic`) and switching the Meta App to Live Mode. In Development Mode, only app admins, developers, and assigned testers can authenticate.
* **Live Feed Verification Status:** While the `@southcultentertainment` Professional account is connected via Unified Login with `instagram_content_publish` granted, and container-status polling + permalink lookup have been implemented and verified with mocked HTTP transports, live feed publishing to Meta remains held until explicit user approval.

### Facebook & LinkedIn
* **Facebook Pages:** Facebook Pages OAuth + Page picker and verification (`FacebookPublisher` for Pages only; personal profiles routed to manual Copy & Post) are implemented and active (`Taromeka`), verified via mocked adapter tests; live external posting remains held until explicit approval.
* **LinkedIn (Manual Publishing Mode Active):** LinkedIn operates by default in **Manual Publishing Mode** (`LINKEDIN_PUBLISHING_MODE=manual`) using **Copy Post**, **Open LinkedIn** (`https://www.linkedin.com/feed/`), and explicit **I Have Published This Post** confirmation (`publication_method="manual"`), because creating a LinkedIn Developer App currently requires a verified Company Page. The full LinkedIn OAuth 2.0 + Posts API implementation (`w_member_social`) is preserved behind `LINKEDIN_PUBLISHING_MODE=api` and verified with mocked HTTP tests.

### Token Expiration & Refresh Governance
* Short-lived / long-lived user OAuth tokens are subject to third-party Meta validity windows (typically 60 days for standalone Instagram Login). Expired or revoked tokens fail safely with descriptive errors and require user re-authorization.

---

## 4. Infrastructure, Media & Scheduler Constraints

* **External Media Links:** Scheduled posts reference external media URLs (`media_urls`) rather than storing binary uploads in AWS S3 or Google Cloud Storage.
* **Single-Scheduler Concurrency:** Background job sweeps run via an in-process `APScheduler` / asyncio loop every 30 seconds (`app/services/scheduler.py`). Atomic SQL `UPDATE` locks prevent duplicate execution on a single backend instance, but horizontal scaling with multiple backend replicas requires setting `ENABLE_BACKGROUND_SCHEDULER=false` on extra web containers (or migrating to Celery + Redis distributed locks).
* **HTTPS Tunnel for Local OAuth Callbacks:** Meta OAuth callbacks require an HTTPS URL. During local Docker evaluation, an external HTTPS tunnel (such as Cloudflare Tunnel) must be running and matched to `INSTAGRAM_REDIRECT_URI` if executing a fresh OAuth login handshake.

* **Images are branded cards, not AI art:** BrandForge draws each post image locally (gradient, headline, brand name, kicker/tagline) with Pillow — no image API. Nemotron writes text only. Upload a photo or use the Content Library when a real photograph is needed.
* **Automation copy is template-based:** scheduled automations build posts from the saved strategy without an AI call, so they are varied and non-repeating but less free-form than Chat generation (which uses Nemotron).
