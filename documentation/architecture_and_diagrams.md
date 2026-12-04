# BrandForge AI – Automation Suite: Architecture and Technical Diagrams

> **"Your Brand. Powered by AI. Automated for Growth."**

This document contains formal technical diagrams and architecture models for **BrandForge AI – Automation Suite**, illustrating the multi-tier containerized deployment, multi-agent AI pipeline, database schema, and content state machine.

---

## 1. Overall System Architecture

The following diagram illustrates the three-tier system architecture: the Next.js 14 presentation layer, the FastAPI application and orchestration layer, and the PostgreSQL data persistence layer.

```mermaid
graph TD
    User["End-User / Web Browser"]

    subgraph Presentation_Layer ["Presentation Layer (Client)"]
        NextJS["Next.js 14 App Router UI<br/>(Port 3000)<br/>• Dashboard & Telemetry<br/>• Strategy Creator (/create)<br/>• Strategy Explorer (/strategies)<br/>• Automations Center (/automations)<br/>• Content Calendar (/calendar)<br/>• Integrations Hub (/integrations)"]
    end

    subgraph Application_Layer ["Application & Intelligence Layer (FastAPI Backend, Port 8000)"]
        FastAPI["FastAPI REST API Gateway<br/>• Pydantic v2 Validation<br/>• Configurable CORS Middleware<br/>• OpenAPI / Swagger Documentation"]
        
        Orchestrator["BrandStrategyOrchestrator<br/>(Sequential Multi-Agent Coordinator)"]
        
        LifecycleEngine["Content Lifecycle Engine<br/>• State Machine Validation<br/>• Editorial Approval / Rejection<br/>• Manual Publishing Preparation"]
        
        Scheduler["APScheduler Background Service<br/>• Scheduled Job Poller (30s interval)<br/>• Publishing Lock Guardrails"]
        
        ExportService["Document Export Service<br/>• ReportLab PDF Generator<br/>• Markdown & JSON Compilers"]
        
        CryptoService["Crypto Service<br/>• Fernet AES-128/256 At-Rest Encryption<br/>• Token Decryption on Demand"]
        
        PublisherManager["Platform Publisher Manager<br/>• Instagram Publisher (Meta Graph v21.0)<br/>• Facebook Publisher (Meta Graph v21.0)<br/>• LinkedIn Publisher (UGC Posts API)"]
    end

    subgraph AI_Provider ["External AI Cloud"]
        NVIDIA["NVIDIA NIM Cloud API<br/>Model: nvidia/nemotron-3.5-lightning-30b-a3b<br/>(OpenAI-Compatible Chat Completions)"]
    end

    subgraph Persistence_Layer ["Data Persistence Layer (Port 5432)"]
        PostgreSQL[("PostgreSQL 16 Alpine Database<br/>• brand_strategies<br/>• automations<br/>• automation_executions<br/>• scheduled_posts<br/>• social_accounts")]
        PGData[("Docker Persistent Volume<br/>postgres_data")]
    end

    User -->|"HTTP / HTTPS (Port 3000)"| NextJS
    NextJS -->|"REST API Calls (JSON / Port 8000)"| FastAPI
    
    FastAPI --> Orchestrator
    FastAPI --> LifecycleEngine
    FastAPI --> ExportService
    FastAPI --> CryptoService
    FastAPI --> PublisherManager
    
    Orchestrator -->|"HTTPS REST (Bearer Key)"| NVIDIA
    Scheduler --> LifecycleEngine
    Scheduler --> PublisherManager
    
    FastAPI -->|"SQLAlchemy 2.0 (psycopg v3)"| PostgreSQL
    PostgreSQL --- PGData
```

---

## 2. Four-Agent Sequential Workflow Architecture

The AI strategy generation pipeline consists of four specialist agents executed sequentially by the central `BrandStrategyOrchestrator`. Each specialist agent builds upon the verified outputs of its predecessors.

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Client
    participant Orch as BrandStrategyOrchestrator
    participant MRA as Market Research Agent
    participant BPA as Brand Persona Agent
    participant PosA as Positioning Agent
    participant Critic as Critic Agent
    participant LLM as NVIDIA Nemotron 3.5 Lightning
    participant DB as PostgreSQL Database

    User->>Orch: POST /api/v1/brand/strategy (BrandBrief)
    Note over Orch: Validates Brief Input

    rect rgb(240, 248, 255)
        Note over Orch, MRA: Stage 1: Market Research
        Orch->>MRA: analyze(brief)
        MRA->>LLM: Prompt (Market, Competitors, Audience Gaps)
        LLM-->>MRA: Raw JSON Response
        MRA->>MRA: Strip Fences & Validate Pydantic Schema
        MRA-->>Orch: MarketResearch Object
    end

    rect rgb(255, 250, 240)
        Note over Orch, BPA: Stage 2: Persona & Voice
        Orch->>BPA: craft_persona(brief, market_research)
        BPA->>LLM: Prompt (Archetype, Voice Traits, Core Values)
        LLM-->>BPA: Raw JSON Response
        BPA->>BPA: Strip Fences & Validate Pydantic Schema
        BPA-->>Orch: BrandPersona Object
    end

    rect rgb(240, 255, 240)
        Note over Orch, PosA: Stage 3: Positioning & UVP
        Orch->>PosA: develop_positioning(brief, market_research, persona)
        PosA->>LLM: Prompt (UVP, Statement, Elevator Pitch, Pillars)
        LLM-->>PosA: Raw JSON Response
        PosA->>PosA: Strip Fences & Validate Pydantic Schema
        PosA-->>Orch: Positioning Object
    end

    rect rgb(255, 240, 245)
        Note over Orch, Critic: Stage 4: Quality & Coherence Audit
        Orch->>Critic: review_strategy(brief, market_research, persona, positioning)
        Critic->>LLM: Audit Prompt (Score 0-10, Approval, Strengths, Recommendations)
        LLM-->>Critic: Raw JSON Response
        Critic->>Critic: Strip Fences & Validate Pydantic Schema
        Critic-->>Orch: QualityReview Object
    end

    rect rgb(245, 245, 245)
        Note over Orch, DB: Stage 5: Synthesis & Persistence
        Orch->>Orch: Assemble BrandStrategyReport
        Orch->>DB: INSERT into brand_strategies (Brief, Report JSON, Critic Score)
        DB-->>Orch: Persisted Record (UUID)
    end

    Orch-->>User: HTTP 200 OK (Full BrandStrategyReport)
```

---

## 3. Database Entity-Relationship (ER) Diagram

The relational database architecture is built with SQLAlchemy 2.0 and supports both PostgreSQL 16 (production) and SQLite (testing). The `PortableJSON` type maps to native `JSONB` on PostgreSQL and `JSON` text on SQLite.

```mermaid
erDiagram
    BRAND_STRATEGIES ||--o{ AUTOMATIONS : "generates (1:N)"
    BRAND_STRATEGIES ||--o{ SCHEDULED_POSTS : "associated with (1:N)"
    AUTOMATIONS ||--o{ AUTOMATION_EXECUTIONS : "logs (1:N)"
    AUTOMATIONS ||--o{ SCHEDULED_POSTS : "produces (1:N)"

    BRAND_STRATEGIES {
        uuid id PK
        varchar_255 brand_name "Indexed"
        varchar_255 industry
        text product_or_service
        text target_audience
        varchar_255 geographic_market
        jsonb business_goals
        jsonb competitors
        text additional_context
        jsonb strategy_report "Full Synthesized Report"
        float critic_score
        boolean critic_approved
        timestamptz created_at
        timestamptz updated_at
    }

    AUTOMATIONS {
        uuid id PK
        uuid strategy_id FK "References brand_strategies(id) ON DELETE CASCADE"
        varchar_255 brand_name "Indexed"
        varchar_255 name
        varchar_50 platform "linkedin, instagram, facebook, approval, planning"
        text description
        varchar_50 frequency "daily, weekly, biweekly, monthly"
        jsonb preferred_days
        varchar_10 preferred_time "HH:MM format"
        varchar_50 timezone "Defaults to UTC"
        varchar_100 content_type
        text brand_voice
        text target_audience
        varchar_50 content_language
        jsonb hashtag_preferences
        boolean approval_required
        varchar_50 status "active, paused, completed"
        timestamptz next_execution_at
        timestamptz last_executed_at
        timestamptz created_at
        timestamptz updated_at
    }

    AUTOMATION_EXECUTIONS {
        uuid id PK
        uuid automation_id FK "References automations(id) ON DELETE CASCADE"
        varchar_50 status "running, success, failed, partial"
        varchar_50 execution_type "manual, scheduled"
        integer items_generated
        integer items_published
        jsonb logs "Array of log entries"
        jsonb details
        text error_message
        timestamptz started_at
        timestamptz completed_at
    }

    SCHEDULED_POSTS {
        uuid id PK
        uuid automation_id FK "References automations(id) ON DELETE SET NULL"
        uuid strategy_id FK "References brand_strategies(id) ON DELETE SET NULL"
        varchar_255 brand_name "Indexed"
        varchar_50 platform "Indexed (linkedin, instagram, facebook)"
        varchar_255 headline
        text content
        jsonb hashtags
        varchar_255 call_to_action
        jsonb media_urls
        timestamptz scheduled_time "Indexed (Target Publishing Time in UTC)"
        varchar_50 status "Indexed (draft, pending_approval, scheduled, publishing, published, failed, rejected)"
        varchar_50 approval_status "Indexed (pending, approved, rejected)"
        varchar_100 approved_by
        timestamptz approved_at
        text rejection_reason
        timestamptz published_at
        varchar_255 platform_post_id
        varchar_500 platform_post_url
        varchar_50 publish_mode "auto, manual"
        varchar_50 publication_method "automated, manual"
        varchar_100 manual_published_by
        text manual_notes
        text error_message
        timestamptz created_at
        timestamptz updated_at
    }

    SOCIAL_ACCOUNTS {
        uuid id PK
        varchar_50 platform "Indexed (linkedin, instagram, facebook)"
        varchar_255 account_name
        varchar_255 account_id
        text access_token "Fernet Encrypted"
        text refresh_token "Fernet Encrypted"
        timestamptz token_expires_at
        boolean is_active
        varchar_50 account_type "professional, creator, personal, member, page"
        boolean publishing_supported
        jsonb verified_scopes
    }
```

---

## 4. Content Lifecycle State Machine

The content management engine implements a strict finite state machine (FSM) governed by `app/services/content_lifecycle.py`. State transitions are strictly validated to prevent invalid editorial progressions or duplicate publishing.

```mermaid
stateDiagram-v2
    [*] --> draft : Manual Creation
    [*] --> pending_approval : Automation Generation

    draft --> pending_approval : Submit for Review
    draft --> approved : Direct Editor Sign-off
    draft --> scheduled : Set Future Publishing Slot

    pending_approval --> approved : Editorial Approval
    pending_approval --> rejected : Editorial Rejection (Reason Required)
    pending_approval --> draft : Revert to Draft
    pending_approval --> scheduled : Approve with Schedule

    rejected --> draft : Revise Content with Feedback

    approved --> scheduled : Queue in Calendar Slot
    approved --> publishing : Trigger Immediate Auto Dispatch
    approved --> published : Direct Manual Confirmation
    approved --> rejected : Revoke Approval
    approved --> draft : Edit Content

    scheduled --> publishing : Scheduled Time Reached (Auto Mode)
    scheduled --> published : Explicit Manual Confirmation (Manual Mode)
    scheduled --> scheduled : Reschedule / Update Slot
    scheduled --> draft : Unschedule / Edit Content
    scheduled --> rejected : Cancel / Reject

    publishing --> published : Platform Confirms 200/201 (Post ID Stored)
    publishing --> failed : Platform Error / Network Failure

    failed --> publishing : Retry Publishing
    failed --> draft : Return to Draft for Revisions
    failed --> scheduled : Reschedule for Later

    published --> [*] : Lifecycle Complete
```

---

## 5. Docker Containerized Deployment Architecture

The application is deployed using Docker Compose across three isolated services operating on a secure internal bridge network (`brandforge-network`).

```mermaid
graph TB
    subgraph Host_Machine ["Host Machine (Developer / Production Server)"]
        Browser["End-User Web Browser<br/>http://localhost:3000"]
        APIClient["API Client / Postman / Swagger<br/>http://localhost:8000/docs"]

        subgraph Docker_Compose ["Docker Compose Environment"]
            subgraph Internal_Network ["Docker Bridge Network (brandforge-network)"]
                
                subgraph Frontend_Container ["Container: brandforge-frontend"]
                    NodeJS["Node.js 20 Alpine Runner<br/>User: nextjs (UID 1001)<br/>Next.js 14 Production Server<br/>Listening on 0.0.0.0:3000"]
                    WgetProbe["Healthcheck: wget spider http://localhost:3000/"]
                end

                subgraph Backend_Container ["Container: brandforge-backend"]
                    Entrypoint["docker-entrypoint.sh<br/>1. alembic upgrade head<br/>2. exec uvicorn app.main:app"]
                    PythonApp["Python 3.12-slim Application<br/>User: brandforge (UID 1001)<br/>FastAPI + APScheduler<br/>Listening on 0.0.0.0:8000"]
                    CurlProbe["Healthcheck: curl -f http://localhost:8000/health"]
                end

                subgraph Postgres_Container ["Container: brandforge-postgres"]
                    PGServer["PostgreSQL 16 Alpine Server<br/>User: postgres<br/>Database: brandforge<br/>Listening on 0.0.0.0:5432"]
                    PGReadyProbe["Healthcheck: pg_isready -U brandforge -d brandforge"]
                end

            end

            subgraph Persistent_Storage ["Host Volume Storage"]
                Volume["Volume: brandforgeai_postgres_data<br/>/var/lib/postgresql/data"]
            end
        end
    end

    Browser -->|"Host Port 3000:3000"| NodeJS
    Browser -->|"Client Fetch (NEXT_PUBLIC_API_BASE_URL: 8000)"| PythonApp
    APIClient -->|"Host Port 8000:8000"| PythonApp

    NodeJS -->|"Container Internal DNS (http://backend:8000)"| PythonApp
    Entrypoint --> PythonApp
    PythonApp -->|"TCP 5432 (postgresql+psycopg://postgres:5432)"| PGServer
    PGServer --- Volume

    PGReadyProbe -.->|"Health Status: Healthy"| Entrypoint
    CurlProbe -.->|"Health Status: Healthy"| NodeJS
```
