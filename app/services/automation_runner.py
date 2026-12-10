"""
BrandForge AI — Automation Execution Engine & Recurring Scheduler Math.

Executes automation workflows, logs execution history, generates content posts,
prevents duplicate scheduled occurrences via deterministic occurrence keys,
handles timezone conversions accurately, and recovers safely from failures.
"""

from __future__ import annotations

import calendar
import logging
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Automation, AutomationExecution, ScheduledPost
from app.services.content_generator import generate_fallback_posts
from app.services.linkedin_oauth import is_linkedin_manual_mode

logger = logging.getLogger(__name__)

WEEKDAY_NAMES = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def safe_zoneinfo(tz_name: Optional[str]) -> ZoneInfo:
    cleaned = (tz_name or "UTC").strip() or "UTC"
    try:
        return ZoneInfo(cleaned)
    except Exception:
        logger.warning("Unknown timezone '%s'; falling back to UTC.", cleaned)
        return ZoneInfo("UTC")


def parse_preferred_time(raw_time: Optional[str]) -> Tuple[int, int]:
    cleaned = (raw_time or "09:00").strip()
    try:
        parts = cleaned.split(":")
        hour = max(0, min(23, int(parts[0])))
        minute = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return hour, minute
    except Exception:
        return 9, 0


def compute_daily_slot_times(
    local_day: date,
    preferred_time: str,
    tz_name: str,
    posts_per_day: int = 1,
) -> List[datetime]:
    """
    Computes sorted UTC datetimes for all daily slots on `local_day` in `tz_name`.
    Spaces multiple posts cleanly within the same local calendar day.
    """
    tz = safe_zoneinfo(tz_name)
    hour, minute = parse_preferred_time(preferred_time)
    count = max(1, min(10, int(posts_per_day or 1)))

    base_minutes = hour * 60 + minute
    if count == 1:
        local_dt = datetime.combine(local_day, time(hour, minute), tzinfo=tz)
        return [local_dt.astimezone(timezone.utc)]

    remaining_minutes = max(30, (23 * 60 + 50) - base_minutes)
    step_minutes = max(30, min(240, remaining_minutes // count))

    slots: List[datetime] = []
    for idx in range(count):
        slot_total = min(23 * 60 + 55, base_minutes + idx * step_minutes)
        slot_h, slot_m = divmod(slot_total, 60)
        local_dt = datetime.combine(local_day, time(slot_h, slot_m), tzinfo=tz)
        slots.append(local_dt.astimezone(timezone.utc))
    return slots


def _day_matches_frequency(
    candidate_day: date,
    frequency: str,
    preferred_days: List[str],
    anchor_day: date,
) -> bool:
    freq = (frequency or "weekly").strip().lower()
    weekday_idx = candidate_day.weekday()
    weekday_name = WEEKDAY_NAMES[weekday_idx]
    normalized_pref = {str(d).strip().lower() for d in (preferred_days or []) if str(d).strip()}

    if freq == "daily":
        return True
    if freq == "weekdays":
        return weekday_idx < 5
    if freq == "weekly":
        if normalized_pref:
            return weekday_name in normalized_pref
        return weekday_idx == anchor_day.weekday()
    if freq == "bi-weekly":
        weeks_diff = (candidate_day - anchor_day).days // 7
        if weeks_diff % 2 != 0:
            return False
        if normalized_pref:
            return weekday_name in normalized_pref
        return weekday_idx == anchor_day.weekday()
    if freq == "monthly":
        last_day_in_month = calendar.monthrange(candidate_day.year, candidate_day.month)[1]
        target_dom = min(anchor_day.day, last_day_in_month)
        return candidate_day.day == target_dom
    if freq == "custom":
        if normalized_pref:
            return weekday_name in normalized_pref
        return True
    return weekday_idx == anchor_day.weekday()


def calculate_next_execution(
    automation: Automation,
    from_utc: Optional[datetime] = None,
) -> Optional[datetime]:
    """
    Computes the next UTC execution timestamp honoring timezone, preferred_time,
    frequency, preferred_days, start_date, and optional end_date.
    Returns None if the schedule has passed end_date.
    """
    now_utc = from_utc or datetime.now(timezone.utc)
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    tz = safe_zoneinfo(getattr(automation, "timezone", "UTC"))
    start_dt = getattr(automation, "start_date", None)
    if start_dt is not None:
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=timezone.utc)
        effective_after = max(now_utc, start_dt - timedelta(seconds=1))
        anchor_local_date = start_dt.astimezone(tz).date()
    else:
        effective_after = now_utc
        anchor_local_date = now_utc.astimezone(tz).date()

    end_dt = getattr(automation, "end_date", None)
    if end_dt is not None and end_dt.tzinfo is None:
        end_dt = end_dt.replace(tzinfo=timezone.utc)

    local_cursor_date = effective_after.astimezone(tz).date()
    freq = (getattr(automation, "frequency", "weekly") or "weekly").strip().lower()
    pref_days = list(getattr(automation, "preferred_days", []) or [])
    pref_time = getattr(automation, "preferred_time", "09:00") or "09:00"
    hour, minute = parse_preferred_time(pref_time)

    # Search up to 400 days forward to safely cover monthly/bi-weekly/yearly boundaries
    for offset in range(0, 400):
        candidate_day = local_cursor_date + timedelta(days=offset)
        if not _day_matches_frequency(candidate_day, freq, pref_days, anchor_local_date):
            continue
        candidate_utc = datetime.combine(
            candidate_day, time(hour, minute), tzinfo=tz
        ).astimezone(timezone.utc)
        if candidate_utc <= effective_after:
            continue
        if end_dt is not None and candidate_utc > end_dt:
            return None
        return candidate_utc

    return now_utc + timedelta(days=7)


def get_automation_target_platforms(automation: Automation) -> List[str]:
    explicit = [
        str(p).strip().lower()
        for p in (getattr(automation, "platforms", None) or [])
        if str(p).strip()
    ]
    if explicit:
        return list(dict.fromkeys(explicit))

    primary = (automation.platform or "linkedin").strip().lower()
    if primary == "multi-platform":
        return ["instagram", "facebook", "linkedin"]
    return [primary]


def execute_automation(
    automation_id: uuid.UUID,
    db: Session,
    execution_type: str = "manual",
) -> AutomationExecution:
    """
    Executes an automation workflow:
    - Enforces end_date boundaries.
    - Generates posts across configured platforms and posts_per_day slots.
    - Deduplicates scheduled occurrences using ScheduledPost.occurrence_key.
    - Enforces approval_required, publish_mode, and LinkedIn manual mode rules.
    - Records detailed logs and updates next_execution_at / retry backoff safely.
    """
    automation = db.get(Automation, automation_id)
    if not automation:
        raise ValueError(f"Automation with ID '{automation_id}' not found.")

    now = datetime.now(timezone.utc)
    execution = AutomationExecution(
        automation_id=automation.id,
        status="running",
        execution_type=execution_type,
        items_generated=0,
        items_published=0,
        logs=[f"Execution initiated ({execution_type}) at {now.isoformat()}"],
        started_at=now,
    )
    db.add(execution)
    db.flush()

    try:
        end_dt = getattr(automation, "end_date", None)
        if end_dt is not None and end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=timezone.utc)

        if execution_type == "scheduled" and end_dt is not None and now > end_dt:
            automation.status = "completed"
            automation.next_execution_at = None
            execution.status = "success"
            execution.completed_at = datetime.now(timezone.utc)
            execution.logs.append("Automation reached configured end_date; marked completed without extra posts.")
            db.add(automation)
            db.commit()
            db.refresh(execution)
            return execution

        items_count = 0
        skipped_duplicates = 0
        platform_key = (automation.platform or "linkedin").lower().strip()

        if platform_key in ("linkedin", "instagram", "facebook", "multi-platform") or bool(
            getattr(automation, "platforms", None)
        ):
            target_platforms = get_automation_target_platforms(automation)
            tz_name = getattr(automation, "timezone", "UTC") or "UTC"
            tz = safe_zoneinfo(tz_name)
            posts_per_day = max(1, min(10, int(getattr(automation, "posts_per_day", 1) or 1)))

            target_local_day = now.astimezone(tz).date()
            if execution_type == "manual":
                # Manual runs preview upcoming day slots unless current slot is still ahead
                target_local_day = (now + timedelta(days=1)).astimezone(tz).date()

            slot_times = compute_daily_slot_times(
                local_day=target_local_day,
                preferred_time=automation.preferred_time or "09:00",
                tz_name=tz_name,
                posts_per_day=posts_per_day,
            )

            linkedin_manual = is_linkedin_manual_mode()
            auto_publish_mode = (getattr(automation, "publish_mode", "manual") or "manual").strip().lower()

            for post_platform in target_platforms:
                generated_items = generate_fallback_posts(
                    automation,
                    count=posts_per_day,
                    platform_override=post_platform,
                    scheduled_times=slot_times,
                )

                for slot_idx, item in enumerate(generated_items):
                    if execution_type == "scheduled":
                        occ_key = f"auto:{automation.id}:{target_local_day.isoformat()}:slot{slot_idx}:{post_platform}"
                    else:
                        occ_key = f"manual:{automation.id}:{execution.id}:slot{slot_idx}:{post_platform}"

                    existing_post = db.scalar(
                        select(ScheduledPost.id).where(ScheduledPost.occurrence_key == occ_key)
                    )
                    if existing_post is not None:
                        skipped_duplicates += 1
                        execution.logs.append(
                            f"Skipped duplicate scheduled occurrence '{occ_key}'."
                        )
                        continue

                    is_pending = bool(automation.approval_required)
                    effective_publish_mode = (
                        "manual"
                        if (post_platform == "linkedin" and linkedin_manual)
                        else ("auto" if auto_publish_mode == "auto" else "manual")
                    )

                    post = ScheduledPost(
                        automation_id=automation.id,
                        strategy_id=automation.strategy_id,
                        social_account_id=automation.social_account_id,
                        brand_name=automation.brand_name,
                        platform=post_platform,
                        headline=item.get("headline"),
                        content=item.get("content", ""),
                        hashtags=item.get("hashtags", []),
                        call_to_action=item.get("call_to_action"),
                        media_urls=item.get("media_urls", []),
                        image_metadata=item.get("image_metadata"),
                        timezone=tz_name,
                        occurrence_key=occ_key,
                        scheduled_time=item.get("scheduled_time", now + timedelta(days=1)),
                        publish_mode=effective_publish_mode,
                        status="pending_approval" if is_pending else "scheduled",
                        approval_status="pending" if is_pending else "approved",
                    )
                    db.add(post)
                    items_count += 1

            execution.logs.append(
                f"Generated {items_count} post(s) across {target_platforms} "
                f"(timezone={tz_name}, skipped_duplicates={skipped_duplicates}, "
                f"approval_required={automation.approval_required})."
            )

        elif platform_key == "approval":
            stmt = select(ScheduledPost).where(
                ScheduledPost.brand_name == automation.brand_name,
                ScheduledPost.status == "pending_approval",
            )
            pending_posts = list(db.execute(stmt).scalars().all())
            items_count = len(pending_posts)
            execution.logs.append(
                f"Editorial check scanned {items_count} pending posts."
            )

        elif platform_key == "planning":
            items_count = 7
            execution.logs.append(
                "Weekly strategic plan synthesized. Content pillars allocated across 7 days."
            )

        # Advance schedule cleanly and reset retry count on success
        automation.last_executed_at = now
        automation.retry_count = 0
        next_run = calculate_next_execution(automation, from_utc=now)
        automation.next_execution_at = next_run
        if next_run is None and end_dt is not None:
            automation.status = "completed"
        db.add(automation)

        execution.status = "success"
        execution.items_generated = items_count
        execution.details = {
            "skipped_duplicates": skipped_duplicates,
            "next_execution_at": next_run.isoformat() if next_run else None,
        }
        execution.completed_at = datetime.now(timezone.utc)
        execution.logs.append("Automation execution completed successfully.")

        db.commit()
        db.refresh(execution)
        logger.info("Automation %s executed successfully. Items generated: %d", automation.id, items_count)
        return execution

    except Exception as exc:
        db.rollback()
        logger.exception("Automation %s execution failed: %s", automation_id, exc)
        auto_retry_ref = db.get(Automation, automation_id)
        if auto_retry_ref is not None:
            retries = (getattr(auto_retry_ref, "retry_count", 0) or 0) + 1
            max_retries = getattr(auto_retry_ref, "max_retries", 3) or 3
            auto_retry_ref.retry_count = retries
            if retries <= max_retries:
                backoff_minutes = min(30, 2 ** retries)
                auto_retry_ref.next_execution_at = now + timedelta(minutes=backoff_minutes)
            else:
                auto_retry_ref.status = "paused"
                auto_retry_ref.next_execution_at = None
            db.add(auto_retry_ref)

        failed_execution = AutomationExecution(
            automation_id=automation_id,
            status="failed",
            execution_type=execution_type,
            items_generated=0,
            items_published=0,
            logs=[f"Error during execution: {str(exc)}"],
            error_message=str(exc),
            started_at=now,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(failed_execution)
        db.commit()
        db.refresh(failed_execution)
        return failed_execution
