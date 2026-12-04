"""
BrandForge AI — Database Engine and Session Management.

Manages connection pooling, session lifecycle, and dependency injection.
Defaults to local SQLite if DATABASE_URL is not set, and supports PostgreSQL via psycopg.
"""

import os
from typing import Generator
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

DEFAULT_SQLITE_URL = "sqlite:///./brandforge.db"


def get_database_url() -> str:
    """
    Resolve the database connection URL from the environment.
    Defaults to a safe local SQLite file if DATABASE_URL is not configured.
    """
    url = os.getenv("DATABASE_URL", "").strip()
    if not url:
        return DEFAULT_SQLITE_URL
    return url


def create_db_engine(db_url: str | None = None):
    """
    Build an SQLAlchemy engine configured for PostgreSQL or SQLite.
    Connection is lazy and does not ping network on creation.
    """
    target_url = db_url or get_database_url()
    connect_args = {}

    if target_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False

    return create_engine(
        target_url,
        connect_args=connect_args,
        pool_pre_ping=True,
    )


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

