"""
BrandForge AI — Database Engine and Session Management.

Manages connection pooling, session lifecycle, and dependency injection.
Defaults to local SQLite if DATABASE_URL is not set, and supports PostgreSQL via psycopg.
"""

import logging
import os
from typing import Generator, Optional, Tuple
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

logger = logging.getLogger(__name__)

DEFAULT_SQLITE_URL = "sqlite:///./brandforge.db"


def _is_production() -> bool:
    return os.getenv("ENVIRONMENT", "").strip().lower() in ("production", "prod")


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return max(minimum, int(raw))
    except ValueError:
        logger.warning("Invalid integer for %s; falling back to %d.", name, default)
        return default


def normalize_database_url(url: str) -> str:
    """
    Normalizes managed PaaS PostgreSQL URLs (postgres://, postgresql://)
    to SQLAlchemy's explicit psycopg v3 driver scheme (postgresql+psycopg://).
    """
    cleaned = (url or "").strip()
    if cleaned.startswith("postgres://"):
        return "postgresql+psycopg://" + cleaned[len("postgres://"):]
    if cleaned.startswith("postgresql://"):
        return "postgresql+psycopg://" + cleaned[len("postgresql://"):]
    return cleaned


def get_database_url() -> str:
    """
    Resolve the database connection URL from the environment.
    Defaults to a safe local SQLite file if DATABASE_URL is not configured.
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return DEFAULT_SQLITE_URL
    return normalize_database_url(url)


def validate_database_config() -> str:
    """
    Validates database configuration during application or worker startup.
    In production (ENVIRONMENT=production), requires an explicit PostgreSQL DATABASE_URL
    and prohibits falling back to local SQLite.
    """
    raw_url = os.getenv("DATABASE_URL", "").strip()
    normalized = normalize_database_url(raw_url) if raw_url else ""

    if _is_production():
        if not normalized:
            logger.critical("Security/config check failed: DATABASE_URL is missing in production.")
            raise RuntimeError(
                "DATABASE_URL must be configured with a PostgreSQL connection string when ENVIRONMENT=production."
            )
        if not normalized.startswith("postgresql"):
            logger.critical("Config check failed: non-PostgreSQL DATABASE_URL rejected in production.")
            raise RuntimeError(
                "DATABASE_URL must point to PostgreSQL (not SQLite) when ENVIRONMENT=production."
            )

    return normalized or DEFAULT_SQLITE_URL


def create_db_engine(db_url: str | None = None):
    """
    Build an SQLAlchemy engine configured for PostgreSQL or SQLite.
    Connection is lazy and does not ping network on creation.
    """
    target_url = normalize_database_url(db_url) if db_url else get_database_url()
    connect_args = {}

    if target_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
        return create_engine(
            target_url,
            connect_args=connect_args,
            pool_pre_ping=True,
        )

    ssl_mode = os.getenv("DB_SSL_MODE", "").strip()
    if ssl_mode and "sslmode=" not in target_url:
        connect_args["sslmode"] = ssl_mode

    return create_engine(
        target_url,
        connect_args=connect_args,
        pool_pre_ping=True,
        pool_size=_env_int("DB_POOL_SIZE", 5, minimum=1),
        max_overflow=_env_int("DB_MAX_OVERFLOW", 10, minimum=0),
        pool_recycle=_env_int("DB_POOL_RECYCLE", 1800, minimum=30),
        pool_timeout=_env_int("DB_POOL_TIMEOUT", 30, minimum=1),
    )


def check_database_readiness(db: Optional[Session] = None) -> Tuple[bool, Optional[str]]:
    """
    Executes a lightweight SELECT 1 readiness check against the configured database.
    Returns (True, None) on success or (False, sanitized_error) without exposing credentials.
    """
    if db is not None:
        try:
            db.execute(text("SELECT 1")).scalar()
            return True, None
        except Exception as exc:
            from app.services.log_security import sanitize_exception_message

            return False, sanitize_exception_message(exc)

    local_db = SessionLocal()
    try:
        local_db.execute(text("SELECT 1")).scalar()
        return True, None
    except Exception as exc:
        from app.services.log_security import sanitize_exception_message

        return False, sanitize_exception_message(exc)
    finally:
        local_db.close()


# Application-level engine and session factory
engine = create_db_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator[Session, None, None]:
    """
    FastAPI dependency that yields a database session and guarantees cleanup.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

