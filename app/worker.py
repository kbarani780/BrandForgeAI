"""
BrandForge AI — Dedicated Background Scheduler Worker.

Runs scheduled post dispatching, crash recovery, and automation execution
outside the FastAPI web process for horizontally scalable deployments (e.g. Render).
Uses a PostgreSQL session advisory lock when running against PostgreSQL so at most
one worker sweeps at a time during overlapping rolling deploys.
"""

import asyncio
import logging
import os
import signal
from contextlib import contextmanager
from typing import Iterator, Tuple

from dotenv import load_dotenv
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import Base, SessionLocal, engine, get_database_url
from app.database.database import validate_database_config
from app.services.crypto import validate_token_encryption_config
from app.services.log_security import install_secret_redaction_logging, sanitize_exception_message
from app.services.scheduler import (
    is_scheduler_enabled,
    process_due_automations,
    process_due_scheduled_posts,
    recover_stuck_publishing_posts,
)

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
install_secret_redaction_logging()
logger = logging.getLogger(__name__)

# Stable 64-bit integer advisory lock key for BrandForge AI scheduler sweeps
SCHEDULER_ADVISORY_LOCK_ID = 847291042


def get_worker_interval_seconds() -> int:
    raw = os.getenv("SCHEDULER_INTERVAL_SECONDS", "30").strip()
    if not raw:
        return 30
    try:
        return max(5, int(raw))
    except ValueError:
        logger.warning("Invalid SCHEDULER_INTERVAL_SECONDS value; defaulting to 30s.")
        return 30


@contextmanager
def _advisory_sweep_lock(bind_or_session) -> Iterator[bool]:
    """
    Acquires a non-blocking PostgreSQL session-level advisory lock on a dedicated,
    pinned AUTOCOMMIT connection outside the ORM session so db.commit(), db.rollback(),
    or transaction errors inside the sweep never release, switch, or abort the lock connection.
    On non-PostgreSQL engines (e.g. SQLite tests), yields True directly.
    """
    if isinstance(bind_or_session, Session):
        bind = bind_or_session.get_bind()
    elif isinstance(getattr(getattr(bind_or_session, "dialect", None), "name", None), str):
        bind = bind_or_session
    elif hasattr(bind_or_session, "get_bind"):
        bind = bind_or_session.get_bind()
    else:
        bind = getattr(bind_or_session, "bind", bind_or_session)

    dialect = getattr(getattr(bind, "dialect", None), "name", "")
    if dialect != "postgresql":
        yield True
        return

    lock_conn = bind.connect().execution_options(isolation_level="AUTOCOMMIT")
    acquired = False
    unlock_failed = False
    try:
        acquired = bool(
            lock_conn.execute(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
            ).scalar()
        )
        yield acquired
    finally:
        if acquired:
            try:
                unlocked = bool(
                    lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:lock_id)"),
                        {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
                    ).scalar()
                )
                if not unlocked:
                    unlock_failed = True
                    logger.warning(
                        "PostgreSQL advisory lock %s did not report released; invalidating connection.",
                        SCHEDULER_ADVISORY_LOCK_ID,
                    )
            except Exception as exc:
                unlock_failed = True
                logger.warning(
                    "Failed to release scheduler advisory lock: %s",
                    sanitize_exception_message(exc),
                )

        if unlock_failed:
            try:
                lock_conn.invalidate()
            except Exception:
                pass
        try:
            lock_conn.close()
        except Exception:
            pass


async def run_worker_cycle(
    session_factory=SessionLocal,
    *,
    run_recovery: bool = False,
) -> Tuple[int, int, int]:
    """
    Executes one guarded scheduler sweep cycle using an isolated ORM session
    and a separate pinned advisory-lock connection.
    Returns (recovered_count, published_count, automations_count).
    """
    db = session_factory()
    try:
        bind = db.get_bind() if hasattr(db, "get_bind") else getattr(db, "bind", None)
        with _advisory_sweep_lock(bind) as acquired:
            if not acquired:
                logger.debug("Worker sweep skipped: another scheduler instance holds the lock.")
                return 0, 0, 0

            recovered = recover_stuck_publishing_posts(db, timeout_minutes=5) if run_recovery else 0
            published = await process_due_scheduled_posts(db)
            automations = process_due_automations(db)
            return recovered, published, automations
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        db.close()


async def run_worker(stop_event: asyncio.Event | None = None) -> None:
    """
    Validates production configuration and runs the periodic scheduler loop
    until stop_event (or SIGINT/SIGTERM) triggers a graceful shutdown.
    """
    install_secret_redaction_logging()
    validate_token_encryption_config()
    validate_database_config()

    if not is_scheduler_enabled():
        logger.warning(
            "Background worker started with ENABLE_BACKGROUND_SCHEDULER=false; exiting cleanly."
        )
        return

    if get_database_url().startswith("sqlite"):
        Base.metadata.create_all(bind=engine)

    interval = get_worker_interval_seconds()
    shutdown_event = stop_event or asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, shutdown_event.set)
        except (NotImplementedError, RuntimeError):
            # Fallback for platforms where event-loop signal handlers aren't supported (e.g. Windows)
            signal.signal(sig, lambda *_args: shutdown_event.set())

    logger.info("BrandForge AI scheduler worker started (interval: %ds).", interval)
    cycle = 0
    while not shutdown_event.is_set():
        try:
            await run_worker_cycle(run_recovery=(cycle % 10 == 0))
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error("Worker sweep error: %s", sanitize_exception_message(exc))

        cycle += 1
        try:
            await asyncio.wait_for(shutdown_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

    logger.info("BrandForge AI scheduler worker stopped gracefully.")


def main() -> None:
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
