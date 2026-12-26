"""
BrandForge AI — Background Scheduler & Timezone Management.

Handles:
- Timezone conversions (Asia/Kolkata default, stored as UTC).
- Reliable background publishing of due scheduled posts.
- Background execution of active automations.
- Recovery of stuck/missed jobs after backend restarts.
- Strict duplicate execution prevention.
"""

import asyncio
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo
import httpx
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.database.models import Automation, AutomationExecution, ScheduledPost, SocialAccount
from app.services.automation_runner import calculate_next_execution, execute_automation
from app.services.content_lifecycle import ContentStatus
from app.services.linkedin_oauth import is_linkedin_manual_mode
from app.services.publisher.account_selector import resolve_publishing_account
from app.services.publisher.manager import publishing_manager

logger = logging.getLogger(__name__)

DEFAULT_USER_TIMEZONE = "Asia/Kolkata"
DEFAULT_AUTOMATION_CATCHUP_GRACE_MINUTES = 15


def get_automation_catchup_grace_minutes() -> int:
    """
    Returns the configured catch-up grace window (in minutes) for scheduled automations.
    Automations overdue by more than this window (e.g. after backend downtime/restart)
    are skipped and fast-forwarded to their next valid schedule instead of executing late.
    """
    raw = os.getenv(
        "AUTOMATION_CATCHUP_GRACE_MINUTES",
        str(DEFAULT_AUTOMATION_CATCHUP_GRACE_MINUTES),
    ).strip()
    if not raw:
        return DEFAULT_AUTOMATION_CATCHUP_GRACE_MINUTES
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"AUTOMATION_CATCHUP_GRACE_MINUTES must be a positive integer, got '{raw}'."
        ) from exc
    if value <= 0:
        raise ValueError(
            f"AUTOMATION_CATCHUP_GRACE_MINUTES must be a positive integer, got {value}."
        )
    return value


def validate_scheduler_config() -> int:
    """Validates scheduler configuration at application startup."""
    grace = get_automation_catchup_grace_minutes()
    logger.info("Scheduler automation catch-up grace window: %d minute(s).", grace)
    return grace


def to_utc(dt: datetime, from_tz_name: str = DEFAULT_USER_TIMEZONE) -> datetime:
    """
    Converts a naive or localized datetime to UTC.
    If datetime is naive, assumes from_tz_name.
    """
    if dt.tzinfo is None:
        try:
            local_tz = ZoneInfo(from_tz_name)
        except Exception:
            local_tz = ZoneInfo(DEFAULT_USER_TIMEZONE)
        dt = dt.replace(tzinfo=local_tz)
    return dt.astimezone(timezone.utc)


def to_user_tz(dt: datetime, to_tz_name: str = DEFAULT_USER_TIMEZONE) -> datetime:
    """Converts a UTC datetime to user's localized timezone."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        user_tz = ZoneInfo(to_tz_name)
    except Exception:
        user_tz = ZoneInfo(DEFAULT_USER_TIMEZONE)
    return dt.astimezone(user_tz)


def recover_stuck_publishing_posts(db: Session, timeout_minutes: int = 5) -> int:
    """
    Recovers posts stuck in 'publishing' state after server crash or unexpected restart.
    Resets them to 'scheduled' if within schedule window, or 'failed' with restart log.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=timeout_minutes)
    stmt = select(ScheduledPost).where(
        ScheduledPost.status == ContentStatus.PUBLISHING.value,
        ScheduledPost.updated_at <= cutoff,
    )
    stuck_posts = list(db.execute(stmt).scalars().all())

    recovered_count = 0
    now = datetime.now(timezone.utc)
    for post in stuck_posts:
        logger.warning(
            "Found post ID %s stuck in 'publishing' (last updated %s). Recovering...",
            post.id,
            post.updated_at,
        )
        post.status = ContentStatus.FAILED.value
        post.error_message = (
            "Publishing was interrupted by an unexpected backend restart. Safe to retry."
        )
        post.updated_at = now
        db.add(post)
        recovered_count += 1

    if recovered_count > 0:
        db.commit()
        logger.info("Recovered %d stuck publishing post(s) after restart.", recovered_count)

    return recovered_count


async def process_due_scheduled_posts(
    db: Session,
    client: Optional[httpx.AsyncClient] = None,
) -> int:
    """
    Finds and dispatches due automatic scheduled posts that have reached their UTC scheduled time.
    Excludes manual-mode posts and unconnected/personal-only platforms at the SQL query level so
    they never starve eligible automatic posts, and prevents duplicates via atomic publishing locks.
    """
    now = datetime.now(timezone.utc)
    linkedin_manual = is_linkedin_manual_mode()
    eligible_platform_account_exists = exists(
        select(SocialAccount.id).where(
            func.lower(SocialAccount.platform) == func.lower(ScheduledPost.platform),
            SocialAccount.is_active == True,
            SocialAccount.access_token != "",
            SocialAccount.publishing_supported == True,
            func.lower(SocialAccount.account_type) != "personal",
        )
    )
    filters = [
        ScheduledPost.status == ContentStatus.SCHEDULED.value,
        ScheduledPost.scheduled_time <= now,
        func.lower(ScheduledPost.publish_mode) != "manual",
        or_(
            ScheduledPost.social_account_id.is_not(None),
            eligible_platform_account_exists,
        ),
    ]
    if linkedin_manual:
        filters.append(func.lower(ScheduledPost.platform) != "linkedin")

    stmt = (
        select(ScheduledPost)
        .where(*filters)
        .order_by(ScheduledPost.scheduled_time.asc())
        .limit(20)
    )
    due_posts = list(db.execute(stmt).scalars().all())

    processed_count = 0
    for post in due_posts:
        # Defense-in-depth check in case publish_mode was altered concurrently or LinkedIn is manual-only
        if (getattr(post, "publish_mode", "auto") or "auto").strip().lower() == "manual":
            continue
        if linkedin_manual and (getattr(post, "platform", "") or "").strip().lower() == "linkedin":
            continue

        resolution = resolve_publishing_account(post, db)
        if resolution.account is None:
            # If the post explicitly targets a social_account_id or account selection is ambiguous,
            # dispatch through publishing_manager so it fails safely and surfaces the error.
            if not (resolution.ambiguous or getattr(post, "social_account_id", None) is not None):
                logger.debug(
                    "Scheduler: post ID %s platform %s has no eligible automated publishing account. Retaining as scheduled post.",
                    post.id,
                    post.platform,
                )
                continue

        logger.info("Scheduler: dispatching due post ID %s (platform: %s)", post.id, post.platform)
        try:
            await publishing_manager.publish_post(post, db, client=client)
            processed_count += 1
        except Exception as exc:
            logger.exception("Scheduler failed to publish post ID %s: %s", post.id, exc)

    return processed_count


def is_scheduler_enabled() -> bool:
    """Checks whether the background scheduler is enabled via environment variable."""
    val = os.getenv("ENABLE_BACKGROUND_SCHEDULER", "true").strip().lower()
    return val not in ("false", "0", "no", "off", "disable", "disabled")


def process_due_automations(
    db: Session,
    now_utc: Optional[datetime] = None,
    grace_minutes: Optional[int] = None,
) -> int:
    """
    Finds and processes active automations that have reached their next_execution_at time.

    Catch-up protection:
    - On-time or within grace window (lateness <= AUTOMATION_CATCHUP_GRACE_MINUTES):
      acquires an atomic 5-minute lock and executes normally.
    - Stale (lateness > AUTOMATION_CATCHUP_GRACE_MINUTES, e.g. missed during downtime):
      skips execution (no post, media, AI, or publish calls), atomically advances
      next_execution_at to the next valid future occurrence, and records a 'skipped'
      AutomationExecution entry.
    """
    now = now_utc or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    else:
        now = now.astimezone(timezone.utc)

    if grace_minutes is not None:
        if isinstance(grace_minutes, bool) or not isinstance(grace_minutes, int) or grace_minutes <= 0:
            raise ValueError(
                f"grace_minutes must be a positive integer, got {grace_minutes!r}."
            )
        grace = grace_minutes
    else:
        grace = get_automation_catchup_grace_minutes()
    grace_cutoff = now - timedelta(minutes=grace)

    stmt = (
        select(Automation)
        .where(
            Automation.status == "active",
            Automation.next_execution_at <= now,
        )
        .order_by(Automation.next_execution_at.asc())
        .limit(10)
    )
    due_automations = list(db.execute(stmt).scalars().all())

    executed_count = 0
    for auto in due_automations:
        scheduled_at = auto.next_execution_at
        if scheduled_at is None:
            continue
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        else:
            scheduled_at = scheduled_at.astimezone(timezone.utc)

        if scheduled_at < grace_cutoff:
            # Stale missed occurrence: fast-forward to next future slot without executing
            lateness = now - scheduled_at
            try:
                next_run = calculate_next_execution(auto, from_utc=now)
                if next_run is not None and next_run <= now:
                    next_run = calculate_next_execution(auto, from_utc=now + timedelta(minutes=1))

                skip_stmt = (
                    update(Automation)
                    .where(
                        Automation.id == auto.id,
                        Automation.status == "active",
                        Automation.next_execution_at == auto.next_execution_at,
                    )
                    .values(next_execution_at=next_run, updated_at=now)
                    .execution_options(synchronize_session=False)
                )
                skip_res = db.execute(skip_stmt)
                if skip_res.rowcount == 0:
                    db.rollback()
                    continue

                lateness_minutes = int(lateness.total_seconds() // 60)
                skip_msg = (
                    f"Skipped stale automation occurrence scheduled for {scheduled_at.isoformat()} "
                    f"(actual={now.isoformat()}, lateness={lateness_minutes}m > grace={grace}m). "
                    f"Advanced next_execution_at to {next_run.isoformat() if next_run else 'None'}."
                )
                skip_record = AutomationExecution(
                    automation_id=auto.id,
                    status="skipped",
                    execution_type="scheduled",
                    items_generated=0,
                    items_published=0,
                    logs=[skip_msg],
                    details={
                        "reason": "stale_catchup_skipped",
                        "scheduled_for": scheduled_at.isoformat(),
                        "actual_time": now.isoformat(),
                        "lateness_seconds": int(lateness.total_seconds()),
                        "grace_minutes": grace,
                        "next_execution_at": next_run.isoformat() if next_run else None,
                    },
                    started_at=now,
                    completed_at=now,
                )
                db.add(skip_record)
                db.commit()
                logger.warning(
                    "Scheduler: skipped stale automation ID %s (scheduled=%s, actual=%s, lateness=%ds, next=%s)",
                    auto.id,
                    scheduled_at.isoformat(),
                    now.isoformat(),
                    int(lateness.total_seconds()),
                    next_run.isoformat() if next_run else None,
                )
            except Exception as exc:
                db.rollback()
                logger.exception("Scheduler failed to skip/advance stale automation %s: %s", auto.id, exc)
            continue

        # On-time or within grace window: atomic lock to prevent concurrent execution
        temp_lock_time = now + timedelta(minutes=5)
        try:
            lock_stmt = (
                update(Automation)
                .where(
                    Automation.id == auto.id,
                    Automation.status == "active",
                    Automation.next_execution_at == auto.next_execution_at,
                )
                .values(next_execution_at=temp_lock_time)
                .execution_options(synchronize_session=False)
            )
            lock_res = db.execute(lock_stmt)
            if lock_res.rowcount == 0:
                # Another worker already locked and is executing this automation
                db.rollback()
                continue
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.exception("Scheduler failed to lock automation %s: %s", auto.id, exc)
            continue

        logger.info("Scheduler: executing due automation ID %s ('%s')", auto.id, auto.name)
        try:
            execute_automation(auto.id, db, execution_type="scheduled")
            executed_count += 1
        except Exception as exc:
            db.rollback()
            logger.exception("Scheduler failed to execute automation %s: %s", auto.id, exc)

    return executed_count


class BackgroundScheduler:
    """Runs periodic sweep of due scheduled posts, crash recovery, and automation triggers."""

    def __init__(self, interval_seconds: int = 30) -> None:
        self.interval = interval_seconds
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def _loop(self) -> None:
        logger.info("BackgroundScheduler loop started (interval: %ds).", self.interval)
        loop_counter = 0
        while self._running:
            try:
                db = SessionLocal()
                try:
                    # Periodically run crash recovery every 10 cycles (~5 mins) to rescue hung publishing jobs
                    if loop_counter % 10 == 0:
                        recover_stuck_publishing_posts(db, timeout_minutes=5)
                    await process_due_scheduled_posts(db)
                    process_due_automations(db)
                finally:
                    db.close()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Error in BackgroundScheduler loop: %s", exc)

            loop_counter += 1
            await asyncio.sleep(self.interval)

    def start(self) -> None:
        if not is_scheduler_enabled():
            logger.info("BackgroundScheduler is disabled via ENABLE_BACKGROUND_SCHEDULER=false.")
            return

        if self._running:
            return
        self._running = True

        # Run startup recovery
        try:
            init_db = SessionLocal()
            try:
                recover_stuck_publishing_posts(init_db, timeout_minutes=5)
            finally:
                init_db.close()
        except Exception as exc:
            logger.error("Error during startup crash recovery: %s", exc)

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = asyncio.get_event_loop()
        self._task = loop.create_task(self._loop())

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        logger.info("BackgroundScheduler stopped.")


# Singleton background scheduler
scheduler_service = BackgroundScheduler(interval_seconds=30)

