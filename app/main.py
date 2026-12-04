"""
BrandForge AI — Backend Application
FastAPI application with configurable CORS, health, status, AI-test, and brand strategy endpoints.
Supports NVIDIA NIM (OpenAI-compatible) and OpenRouter.
"""

import os
import logging
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, field_validator
from dotenv import load_dotenv

from app.api.v1.brand import router as brand_router
from app.api.v1.automations import router as automations_router
from app.api.v1.content import router as content_router
from app.api.v1.integrations import router as integrations_router
from app.services.log_security import install_secret_redaction_logging

# ---------------------------------------------------------------------------
# Load environment variables from .env (if the file exists).
# ---------------------------------------------------------------------------
load_dotenv()

# ---------------------------------------------------------------------------
# Logging — write INFO-level messages to stdout with secret redaction enforced.
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
install_secret_redaction_logging()
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Application version — single source of truth.
# ---------------------------------------------------------------------------
APP_VERSION = "0.1.0"
APP_NAME = "BrandForge AI"
APP_OFFICIAL_NAME = "BrandForge AI – Automation Suite"
APP_DESCRIPTOR = "AI-Powered Automation Suite"
APP_TAGLINE = "Your Brand. Powered by AI. Automated for Growth."
DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"

# ---------------------------------------------------------------------------
# Safe development defaults for CORS origins
# ---------------------------------------------------------------------------
DEFAULT_DEV_CORS_ORIGINS: List[str] = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]


def parse_cors_origins(raw_origins: Optional[str]) -> List[str]:
    """
    Parses a comma-separated string of CORS origins, stripping whitespace
    and filtering empty entries.
    """
    if not raw_origins:
        return []
    return [origin.strip() for origin in raw_origins.split(",") if origin.strip()]


def get_cors_origins() -> List[str]:
    """
    Resolves the list of allowed CORS origins based on the environment and configuration.
    - If CORS_ORIGINS is set: parses, trims, filters empty entries, and validates.
    - If CORS_ORIGINS is not set:
      - In production (ENVIRONMENT=production): requires explicit configuration; fails fast.
      - In development/testing: falls back to safe localhost development defaults.
    - Enforces that wildcard '*' is never used when credentials are enabled.
    """
    env = os.getenv("ENVIRONMENT", "").strip().lower()
    is_prod = env in ("production", "prod")
    raw = os.getenv("CORS_ORIGINS")

    if raw is not None:
        origins = parse_cors_origins(raw)
        if is_prod and not origins:
            raise RuntimeError(
                "CORS_ORIGINS must be configured with at least one valid origin when ENVIRONMENT=production."
            )
        if "*" in origins:
            raise RuntimeError(
                "Wildcard origin '*' cannot be used in CORS_ORIGINS when credentials are enabled (allow_credentials=True). "
                "Specify explicit origins instead (e.g. CORS_ORIGINS=https://app.yourdomain.com)."
            )
        return origins

    if is_prod:
        raise RuntimeError(
            "CORS_ORIGINS must be configured when ENVIRONMENT=production. "
            "Specify explicit allowed origins (e.g. CORS_ORIGINS=https://app.yourdomain.com)."
        )

    return list(DEFAULT_DEV_CORS_ORIGINS)


def validate_cors_config() -> None:
    """
    Validates CORS configuration during application startup.
    Fails fast with RuntimeError in production if CORS_ORIGINS is missing or invalid.
    """
    get_cors_origins()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ensure SQLite tables exist, validate security configurations, and initialize background scheduler."""
    from app.database import Base, engine, get_database_url
    from app.services.crypto import validate_token_encryption_config
    from app.services.instagram_oauth import get_instagram_config_status
    from app.services.scheduler import scheduler_service

    # Fail fast on startup in production if security prerequisites are not satisfied
    install_secret_redaction_logging()
    validate_token_encryption_config()
    validate_cors_config()

    ig_status = get_instagram_config_status()
    if ig_status["configured"]:
        logger.info("Instagram OAuth configuration detected (App ID and App Secret present).")
    else:
        logger.warning(
            "Instagram OAuth not fully configured (missing: %s).",
            ", ".join(ig_status["missing_fields"]),
        )

    if get_database_url().startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
    scheduler_service.start()
    try:
        yield
    finally:
        scheduler_service.stop()


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class AIRequest(BaseModel):
    """Request body for the /api/v1/ai-test endpoint."""

    message: str

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("message must not be blank or whitespace only")
        return stripped


class AIResponse(BaseModel):
    """Successful response from /api/v1/ai-test."""

    model: str
    answer: str


# ---------------------------------------------------------------------------
# Helper: build an OpenAI-compatible client (NVIDIA NIM or OpenRouter).
# Called lazily (only when the endpoint is hit) — never at startup.
# ---------------------------------------------------------------------------

def _get_ai_client():
    """
    Return an openai.OpenAI client configured for NVIDIA NIM or OpenRouter.
    Raises HTTPException(503) when API key is not set.
    """
    from openai import OpenAI  # imported here to keep startup fast

    api_key = (
        os.getenv("NVIDIA_API_KEY", "").strip()
        or os.getenv("OPENROUTER_API_KEY", "").strip()
    )
    if not api_key:
        logger.warning("AI provider API key (NVIDIA_API_KEY / OPENROUTER_API_KEY) is not configured.")
        raise HTTPException(
            status_code=503,
            detail=(
                "OpenRouter / NVIDIA is not configured. "
                "Set NVIDIA_API_KEY (or OPENROUTER_API_KEY) in your .env file."
            ),
        )

    if os.getenv("NVIDIA_API_KEY", "").strip():
        base_url = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
    else:
        base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()

    return OpenAI(
        api_key=api_key,
        base_url=base_url,
    )


def _get_openrouter_client():
    """
    Return OpenAI client for NVIDIA NIM or OpenRouter.
    Backward compatible entrypoint.
    """
    return _get_ai_client()


# ---------------------------------------------------------------------------
# Route registration helper
# ---------------------------------------------------------------------------

def _register_routes(app_instance: FastAPI) -> None:
    """Registers root and utility endpoints on the given FastAPI application instance."""

    @app_instance.get("/", summary="Application root")
    def root():
        """Return the application name, status, and version."""
        return {
            "app": APP_NAME,
            "status": "running",
            "version": APP_VERSION,
        }

    @app_instance.get("/health", summary="Health check")
    def health():
        """Return a simple healthy status — used by monitoring tools."""
        return {"status": "healthy"}

    @app_instance.get("/api/v1/status", summary="Application status")
    def api_status():
        """
        Return the app version and provider configuration status.
        Never returns the actual API key or secret values.
        """
        from app.services.instagram_oauth import get_instagram_config_status

        nv_key_set = bool(os.getenv("NVIDIA_API_KEY", "").strip())
        nv_model_set = bool(os.getenv("NVIDIA_MODEL", "").strip())
        or_key_set = bool(os.getenv("OPENROUTER_API_KEY", "").strip())
        or_model_set = bool(os.getenv("OPENROUTER_MODEL", "").strip())

        active_provider = "nvidia" if nv_key_set else ("openrouter" if or_key_set else "nvidia")
        active_model = (
            os.getenv("NVIDIA_MODEL", "").strip()
            or os.getenv("OPENROUTER_MODEL", "").strip()
            or None
        )

        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "active_provider": active_provider,
            "nvidia": {
                "api_key_configured": nv_key_set,
                "model_configured": nv_model_set,
                "base_url": os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip(),
                "model": os.getenv("NVIDIA_MODEL", "").strip() if nv_model_set else None,
            },
            "openrouter": {
                "api_key_configured": or_key_set or nv_key_set,
                "model_configured": or_model_set or nv_model_set,
                "model": active_model,
            },
            "instagram": get_instagram_config_status(),
        }

    @app_instance.post("/api/v1/ai-test", response_model=AIResponse, summary="Test AI integration")
    def ai_test(request: AIRequest):
        """
        Send a message to the AI provider and return the model's response.
        Validates input, handles missing config, and never exposes keys.
        """
        if os.getenv("OPENROUTER_API_KEY") and not os.getenv("NVIDIA_API_KEY"):
            model = (
                os.getenv("OPENROUTER_MODEL", "").strip()
                or os.getenv("NVIDIA_MODEL", "").strip()
            )
        else:
            model = (
                os.getenv("NVIDIA_MODEL", "").strip()
                or os.getenv("OPENROUTER_MODEL", "").strip()
            )
        if not model:
            logger.warning("AI model identifier is not configured.")
            raise HTTPException(
                status_code=503,
                detail=(
                    "AI model is not configured. "
                    "Set NVIDIA_MODEL (or OPENROUTER_MODEL) in your .env file."
                ),
            )

        client = _get_openrouter_client()

        try:
            logger.info("Sending request to AI provider. Model: %s", model)
            completion = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": request.message}],
            )
            answer = completion.choices[0].message.content or ""
            logger.info("AI provider responded successfully.")
            return AIResponse(model=model, answer=answer)

        except HTTPException:
            raise

        except Exception as exc:
            logger.error("AI provider call failed: %s", exc)
            raise HTTPException(
                status_code=502,
                detail="The AI provider returned an error. Check your credentials and model name.",
            ) from exc


# ---------------------------------------------------------------------------
# Application Factory
# ---------------------------------------------------------------------------

def create_app(cors_origins: Optional[List[str]] = None) -> FastAPI:
    """
    Initializes and configures the FastAPI application instance:
    - Resolves and attaches CORS origins middleware (CORS_ORIGINS).
    - Mounts modular routers (brand, automations, content, integrations).
    - Registers root, health, and status utility endpoints.
    """
    app_instance = FastAPI(
        title=APP_OFFICIAL_NAME,
        description=(
            f"{APP_DESCRIPTOR}: {APP_TAGLINE} "
            "Multi-agent brand strategy engine, autonomous workflows, and multi-platform publishing."
        ),
        version=APP_VERSION,
        lifespan=lifespan,
    )

    resolved_origins = cors_origins if cors_origins is not None else get_cors_origins()

    app_instance.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "Accept"],
        expose_headers=["Content-Disposition"],
    )

    # Mount API routers
    app_instance.include_router(brand_router, prefix="/api/v1/brand", tags=["Brand Strategy"])
    app_instance.include_router(automations_router, prefix="/api/v1", tags=["Automations"])
    app_instance.include_router(content_router, prefix="/api/v1", tags=["Content & Calendar"])
    app_instance.include_router(integrations_router, prefix="/api/v1", tags=["Integrations"])

    # Register root routes
    _register_routes(app_instance)

    return app_instance


# ---------------------------------------------------------------------------
# Default application instance for Uvicorn and module imports
# ---------------------------------------------------------------------------
app = create_app()
