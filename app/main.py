"""
BrandForge AI — Backend Application
FastAPI application with configurable CORS, health, status, AI-test, and brand strategy endpoints.
Supports NVIDIA NIM (OpenAI-compatible) and OpenRouter.
"""

import os
import logging
import urllib.parse
from contextlib import asynccontextmanager
from typing import List, Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator
from dotenv import load_dotenv
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.brand import router as brand_router
from app.api.v1.automations import router as automations_router
from app.api.v1.chat import router as chat_router
from app.api.v1.content import router as content_router
from app.api.v1.integrations import router as integrations_router
from app.api.v1.media import router as media_router
from app.database.database import check_database_readiness, get_db, validate_database_config
from app.services.crypto import is_production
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


def _is_unstable_or_insecure_prod_url(raw_url: str) -> Optional[str]:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return "not set (falling back to localhost default)"
    parsed = urllib.parse.urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return f"scheme '{parsed.scheme or 'none'}' is not HTTPS"
    if host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return f"host '{host}' points to localhost"
    if host.endswith(".trycloudflare.com"):
        return f"host '{host}' is an ephemeral Quick Tunnel"
    return None


def validate_oauth_callback_urls() -> List[str]:
    """
    Audits OAuth callback and frontend redirect URLs in production.
    Logs warnings for localhost/HTTP/ephemeral tunnel URLs, and raises RuntimeError
    when STRICT_PRODUCTION_OAUTH_URLS=true.
    """
    if not is_production():
        return []

    url_vars = (
        "FACEBOOK_REDIRECT_URI",
        "INSTAGRAM_REDIRECT_URI",
        "FACEBOOK_FRONTEND_REDIRECT_URL",
        "INSTAGRAM_FRONTEND_REDIRECT_URL",
    )
    issues: List[str] = []
    for var_name in url_vars:
        reason = _is_unstable_or_insecure_prod_url(os.getenv(var_name, ""))
        if reason:
            issues.append(f"{var_name} ({reason})")

    if issues:
        msg = "Production OAuth URL warning — non-permanent URL(s): " + "; ".join(issues)
        strict = os.getenv("STRICT_PRODUCTION_OAUTH_URLS", "").strip().lower() in ("1", "true", "yes")
        if strict:
            logger.critical(msg)
            raise RuntimeError(msg)
        logger.warning(msg)

    return issues


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Applies defensive HTTP security headers on every response."""

    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("X-XSS-Protection", "0")

        forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        is_https = forwarded_proto == "https" or request.url.scheme.lower() == "https"
        if is_production():
            # Production serves API JSON/redirects only (docs disabled); lock down framing & resource loading.
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            if is_https:
                response.headers.setdefault(
                    "Strict-Transport-Security",
                    "max-age=31536000; includeSubDomains",
                )

        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")

        return response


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
    validate_database_config()
    validate_oauth_callback_urls()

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
        """Return a simple healthy status — lightweight liveness probe."""
        return {"status": "healthy"}

    @app_instance.get("/health/ready", summary="Readiness check")
    def health_ready(db: Session = Depends(get_db)):
        """Verify database connectivity before marking the service ready for traffic."""
        ok, err_detail = check_database_readiness(db)
        if not ok:
            logger.error("Readiness check failed: %s", err_detail)
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "unavailable"},
            )
        return {"status": "ready", "database": "connected"}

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
    - Disables public OpenAPI/Swagger endpoints in production.
    - Resolves and attaches CORS origins middleware (CORS_ORIGINS) and security headers.
    - Mounts modular routers (brand, automations, content, integrations).
    - Registers root, health, readiness, and status utility endpoints.
    """
    prod_mode = is_production()
    app_instance = FastAPI(
        title=APP_OFFICIAL_NAME,
        description=(
            f"{APP_DESCRIPTOR}: {APP_TAGLINE} "
            "Multi-agent brand strategy engine, autonomous workflows, and multi-platform publishing."
        ),
        version=APP_VERSION,
        lifespan=lifespan,
        docs_url=None if prod_mode else "/docs",
        redoc_url=None if prod_mode else "/redoc",
        openapi_url=None if prod_mode else "/openapi.json",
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
    app_instance.add_middleware(SecurityHeadersMiddleware)

    # Mount API routers
    app_instance.include_router(brand_router, prefix="/api/v1/brand", tags=["Brand Strategy"])
    app_instance.include_router(automations_router, prefix="/api/v1", tags=["Automations"])
    app_instance.include_router(content_router, prefix="/api/v1", tags=["Content & Calendar"])
    app_instance.include_router(integrations_router, prefix="/api/v1", tags=["Integrations"])
    app_instance.include_router(media_router, prefix="/api/v1", tags=["Media & Content Library"])
    app_instance.include_router(chat_router, prefix="/api/v1", tags=["Chat Workspace"])

    # Register root routes
    _register_routes(app_instance)

    return app_instance


# ---------------------------------------------------------------------------
# Default application instance for Uvicorn and module imports
# ---------------------------------------------------------------------------
app = create_app()
