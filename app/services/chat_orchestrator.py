"""
BrandForge AI — Conversational Workspace Orchestrator.

Translates natural-language commands into real BrandForge AI backend operations:
- Brand strategy creation (with multi-turn clarifying questions & BrandStrategyOrchestrator).
- Multi-day social content & visual prompt/image generation (previewed before saving).
- Recurring schedule automation creation (with timezone, frequency, posts/day & confirmation).
- Querying scheduled posts, pending approvals, and failed publishing attempts.
- Inline post editing, post approval, pause/resume automation, brand tone updates,
  and post image generation/attachment.

All consequential actions (saving recurring workflows, saving generated batches,
publishing, deleting, pausing/resuming, changing brand tone) present clear summaries
and require explicit confirmation before mutating data.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents import (
    AgentConfigurationError,
    AgentOutputValidationError,
    AgentProviderError,
    BrandStrategyOrchestrator,
)
from app.database.models import (
    Automation,
    BrandStrategy,
    ChatMessage,
    ChatSession,
    MediaAsset,
    ScheduledPost,
    SocialAccount,
)
from app.schemas.brand import BrandBrief
from app.services.automation_runner import (
    calculate_next_execution,
    compute_daily_slot_times,
    safe_zoneinfo,
)
from app.services.content_generator import (
    generate_batch_posts_with_ai,
    generate_chat_completion,
    generate_posts_with_ai,
    get_ai_provider_config,
    stream_chat_completion,
)
from app.services.content_lifecycle import ContentStatus, InvalidStateTransitionError, transition_post
from app.services.image_generator import (
    build_asset_access_urls,
    build_pending_image_metadata,
    extract_brand_visual_context,
    get_image_provider_status,
    get_platform_image_spec,
    image_generation_service,
    is_image_auto_generate_enabled,
    is_public_https_url,
    schedule_post_image_generation,
)
from app.services.linkedin_oauth import is_linkedin_manual_mode
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import DEFAULT_USER_TIMEZONE

logger = logging.getLogger(__name__)

WORD_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "ten": 10,
    "fourteen": 14,
}


def _extract_platforms(
    text: str, explicit_platforms: Optional[List[str]] = None
) -> List[str]:
    """
    Extracts target platforms from prompt text (preserving mention order) or explicit UI selection.
    Ignores negated platform mentions (e.g. 'not LinkedIn', 'without LinkedIn') and never injects
    an unrequested default platform such as LinkedIn.
    """
    low = text.lower()
    # Strip negated platform mentions so e.g. "not LinkedIn" or "do not add LinkedIn" never selects it
    cleaned_low = re.sub(
        r"\b(?:not|no|without|exclude|excluding|skip|don't\s+(?:include|add|use)|do\s+not\s+(?:include|add|use)|never\s+(?:include|add|use))\s+(?:instagram|ig|facebook|fb|linkedin)\b",
        " ",
        low,
    )
    matches: List[Tuple[int, str]] = []
    patterns = (
        ("instagram", r"\b(?:instagram|ig)\b"),
        ("facebook", r"\b(?:facebook|fb)\b"),
        ("linkedin", r"\blinkedin\b"),
    )
    for canonical, pat in patterns:
        m = re.search(pat, cleaned_low)
        if m:
            matches.append((m.start(), canonical))
    if matches:
        matches.sort(key=lambda item: item[0])
        return [name for _, name in matches]

    if explicit_platforms:
        allowed = {"instagram", "facebook", "linkedin"}
        cleaned: List[str] = []
        for p in explicit_platforms:
            norm = str(p or "").strip().lower()
            if norm in allowed and norm not in cleaned:
                cleaned.append(norm)
        return cleaned
    return []


def _wants_explicit_scheduling(text: str) -> bool:
    """
    Returns True only when the user explicitly requests scheduling a draft/post
    (and does not negate scheduling with phrases like 'do not schedule').
    """
    low = text.lower()
    if re.search(r"\b(?:do\s+not|don't|not|never|without)\s+schedule\b", low):
        return False
    if _extract_time_24h(text):
        return True
    return bool(re.search(r"\bschedule\b", low))


def _wants_pending_approval(text: str) -> bool:
    """
    Returns True only when the user explicitly requests saving posts as Pending Approval.
    Respects negations such as 'not pending approval' or 'save as drafts, not pending approval'.
    """
    low = text.lower()
    negated_patterns = (
        r"\b(?:not|no|without|instead of|rather than|don't|do not|never)\s+(?:save\s+(?:them\s+)?as\s+)?(?:pending[\s_]+approval|for[\s_]+approval|awaiting[\s_]+approval)\b",
        r"\bsave\s+(?:them\s+)?as\s+drafts?\s*,?\s*(?:not|instead of)\b",
    )
    if any(re.search(pat, low) for pat in negated_patterns):
        return False

    explicit_phrases = (
        "pending approval",
        "pending_approval",
        "for approval",
        "submit for approval",
        "queue for approval",
        "send for approval",
        "save as pending",
        "awaiting approval",
        "needs approval",
        "with approval",
    )
    return any(phrase in low for phrase in explicit_phrases)


def _wants_text_only_or_no_image(text: str) -> bool:
    """Returns True when user explicitly requests text-only posts or disables image generation."""
    low = (text or "").lower()
    return bool(
        re.search(
            r"\b(?:text[-\s]+only|without\s+(?:an?\s+)?images?|no\s+images?|skip\s+images?|disable\s+images?|don't\s+generate\s+(?:an?\s+)?image|do\s+not\s+generate\s+(?:an?\s+)?image)\b",
            low,
        )
    )


def _wants_force_regenerate(text: str) -> bool:
    """Returns True when user explicitly asks to regenerate or replace an existing visual."""
    low = (text or "").lower()
    return bool(re.search(r"\b(?:regenerate|re-generate|replace|new\s+image|remake|redo)\b", low))


def _extract_per_platform_count(text: str) -> int:
    m = re.search(r"\b([1-5])\s+(?:instagram|ig|facebook|fb|linkedin)?\s*(?:posts?|drafts?|captions?)\b", text, re.IGNORECASE)
    if m:
        return max(1, min(5, int(m.group(1))))
    return 1


def _extract_time_24h(text: str) -> Optional[str]:
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, re.IGNORECASE)
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or "0")
        meridiem = m.group(3).lower()
        if meridiem == "pm" and hour != 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return f"{hour:02d}:{minute:02d}"

    m24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if m24:
        return f"{int(m24.group(1)):02d}:{int(m24.group(2)):02d}"
    return None


def _extract_day_count(text: str, default: int = 7) -> int:
    m = re.search(r"\b(\d{1,2})\s*days?\b", text, re.IGNORECASE)
    if m:
        return max(1, min(14, int(m.group(1))))
    for word, val in WORD_NUMBERS.items():
        if re.search(rf"\b{word}\s+days?\b", text, re.IGNORECASE):
            return val
    return default


def _extract_timezone(text: str, fallback: str = DEFAULT_USER_TIMEZONE) -> str:
    tz_map = {
        "ist": "Asia/Kolkata",
        "kolkata": "Asia/Kolkata",
        "india": "Asia/Kolkata",
        "est": "America/New_York",
        "edt": "America/New_York",
        "new york": "America/New_York",
        "pst": "America/Los_Angeles",
        "pacific": "America/Los_Angeles",
        "utc": "UTC",
        "gmt": "UTC",
        "london": "Europe/London",
    }
    low = text.lower()
    for alias, zone in tz_map.items():
        if re.search(rf"\b{re.escape(alias)}\b", low):
            return zone
    iana = re.search(r"\b([A-Za-z]+/[A-Za-z_]+)\b", text)
    if iana:
        try:
            ZoneInfo(iana.group(1))
            return iana.group(1)
        except Exception:
            pass
    return fallback


def _extract_tone(text: str) -> Optional[str]:
    m = re.search(
        r"(?:tone|voice)\s+(?:to|as)\s+([a-zA-Z0-9,\s&-]{3,50})",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).strip(" .,!?")
    return None


RECENT_HISTORY_LIMIT = 6


def _resolve_active_strategy(
    db: Session, session: ChatSession, user_text: Optional[str] = None
) -> Optional[BrandStrategy]:
    if user_text:
        # Project only (id, brand_name) so we never pull heavy strategy_report JSONB blobs for every strategy
        brand_rows = db.execute(
            select(BrandStrategy.id, BrandStrategy.brand_name).order_by(BrandStrategy.created_at.desc())
        ).all()
        low_text = user_text.lower()
        for strat_id, raw_name in brand_rows:
            name = (raw_name or "").strip()
            if name and re.search(rf"\b{re.escape(name.lower())}\b", low_text):
                matched = db.get(BrandStrategy, strat_id)
                if matched:
                    return matched

    if session.strategy_id:
        strat = db.get(BrandStrategy, session.strategy_id)
        if strat:
            return strat
    if session.brand_name:
        strat = db.scalar(
            select(BrandStrategy)
            .where(func.lower(BrandStrategy.brand_name) == session.brand_name.strip().lower())
            .order_by(BrandStrategy.created_at.desc())
        )
        if strat:
            return strat
    return db.scalar(select(BrandStrategy).order_by(BrandStrategy.created_at.desc()))


def _load_recent_chat_history(
    db: Session,
    session_id: uuid.UUID,
    *,
    limit: int = RECENT_HISTORY_LIMIT,
    exclude_message_id: Optional[uuid.UUID] = None,
) -> List[Dict[str, str]]:
    """
    Fetch only the most recent `limit` messages (role + content) for conversational
    context without pulling excessive historical payloads on every turn.
    """
    stmt = select(ChatMessage.id, ChatMessage.role, ChatMessage.content).where(
        ChatMessage.session_id == session_id
    )
    if exclude_message_id is not None:
        stmt = stmt.where(ChatMessage.id != exclude_message_id)
    rows = db.execute(stmt.order_by(ChatMessage.created_at.desc()).limit(limit)).all()
    history: List[Dict[str, str]] = []
    for _, role, content in reversed(rows):
        if role in ("user", "assistant") and (content or "").strip():
            history.append({"role": role, "content": (content or "").strip()[:1500]})
    return history


def _build_general_assistant_messages(
    db: Session,
    session: ChatSession,
    active_strategy: Optional[BrandStrategy],
    user_text: str,
    *,
    exclude_message_id: Optional[uuid.UUID] = None,
) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    brand_label = active_strategy.brand_name if active_strategy else "No brand selected yet"
    total_posts = db.scalar(select(func.count(ScheduledPost.id))) or 0
    active_autos = db.scalar(select(func.count(Automation.id)).where(Automation.status == "active")) or 0

    brand_details = f"Active Brand: {brand_label}."
    if active_strategy:
        persona = (active_strategy.strategy_report or {}).get("brand_persona") or {}
        positioning = (active_strategy.strategy_report or {}).get("positioning") or {}
        tone = persona.get("tone_of_voice") or "Balanced & Clear"
        taglines = positioning.get("taglines") or []
        pillars = positioning.get("messaging_pillars") or []
        brand_details = (
            f"Active Brand: {active_strategy.brand_name} (Industry: {active_strategy.industry}, "
            f"Market: {active_strategy.geographic_market}). "
            f"Audience: {active_strategy.target_audience}. "
            f"Tone of Voice: {tone}. "
            + (f"Primary Tagline: {taglines[0]}. " if taglines else "")
            + (f"Messaging Pillars: {', '.join(str(p) for p in pillars[:4])}. " if pillars else "")
        )

    system_prompt = (
        "You are BrandForge AI, an expert brand strategist and social media automation copilot. "
        f"{brand_details} "
        f"Workspace state: {active_autos} active automations and {total_posts} posts in queue.\n"
        "Respond clearly and thoroughly using clean Markdown headings, paragraphs, and bulleted or numbered lists "
        "when helpful. Never invent real published URLs or fake analytics. Keep advice practical, structured, "
        "and tailored to the active brand."
    )

    history = _load_recent_chat_history(
        db,
        session.id,
        limit=RECENT_HISTORY_LIMIT,
        exclude_message_id=exclude_message_id,
    )
    messages = [{"role": "system", "content": system_prompt}, *history, {"role": "user", "content": user_text}]
    meta = {
        "brand_label": brand_label,
        "active_automations": active_autos,
        "total_posts": total_posts,
    }
    return messages, meta


def _fallback_general_assistant_reply(meta: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    brand_label = meta["brand_label"]
    active_autos = meta["active_automations"]
    total_posts = meta["total_posts"]
    reply_text = (
        f"I'm ready to manage **{brand_label}** (`{active_autos}` active automations, `{total_posts}` posts in queue). "
        "Try asking me to:\n"
        "- *Create a brand strategy for my new business*\n"
        "- *Schedule Instagram posts every day at 9 AM*\n"
        "- *Generate seven days of social media content*\n"
        "- *Show pending approvals*, *Edit tomorrow's post*, or *Generate an image for tomorrow's post*"
    )
    payload = {
        "type": "assistant_help",
        "active_brand": brand_label,
        "active_automations": active_autos,
        "total_posts": total_posts,
    }
    return reply_text, payload


def _find_target_post(
    db: Session,
    session: ChatSession,
    text: str,
    target_platforms: Optional[List[str]] = None,
) -> Optional[ScheduledPost]:
    low = text.lower()
    ctx = dict(session.context_json or {})
    brand_filter = session.brand_name
    platforms = target_platforms if target_platforms is not None else _extract_platforms(text)

    # Check explicit UUID in text
    uuid_match = re.search(
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
        low,
    )
    if uuid_match:
        try:
            found = db.get(ScheduledPost, uuid.UUID(uuid_match.group(0)))
            if found:
                return found
        except ValueError:
            pass

    tz = safe_zoneinfo(ctx.get("timezone") or DEFAULT_USER_TIMEZONE)
    now_local = datetime.now(timezone.utc).astimezone(tz)

    if "tomorrow" in low:
        tomorrow_date = (now_local + timedelta(days=1)).date()
        stmt = select(ScheduledPost).where(ScheduledPost.status != ContentStatus.PUBLISHED.value)
        if brand_filter:
            stmt = stmt.where(func.lower(ScheduledPost.brand_name) == brand_filter.lower())
        if platforms:
            stmt = stmt.where(func.lower(ScheduledPost.platform).in_(platforms))
        posts = list(db.execute(stmt.order_by(ScheduledPost.scheduled_time.asc())).scalars().all())
        for p in posts:
            st = p.scheduled_time
            if st is None:
                continue
            if st.tzinfo is None:
                st = st.replace(tzinfo=timezone.utc)
            if st.astimezone(tz).date() == tomorrow_date:
                return p
        if posts:
            return posts[0]

    focused_id = ctx.get("focused_post_id")
    if focused_id:
        try:
            focused = db.get(ScheduledPost, uuid.UUID(str(focused_id)))
            if focused and (
                not platforms or (focused.platform or "").lower() in platforms
            ):
                return focused
        except ValueError:
            pass

    stmt = select(ScheduledPost).order_by(ScheduledPost.scheduled_time.asc())
    if brand_filter:
        stmt = stmt.where(func.lower(ScheduledPost.brand_name) == brand_filter.lower())
    if platforms:
        stmt = stmt.where(func.lower(ScheduledPost.platform).in_(platforms))
    if "approve" in low or "pending" in low:
        pending = db.scalar(
            stmt.where(ScheduledPost.status == ContentStatus.PENDING_APPROVAL.value)
        )
        if pending:
            return pending
    return db.scalar(stmt.where(ScheduledPost.status != ContentStatus.PUBLISHED.value)) or db.scalar(stmt)


def _serialize_post_card(post: ScheduledPost) -> Dict[str, Any]:
    return {
        "id": str(post.id),
        "brand_name": post.brand_name,
        "platform": post.platform,
        "headline": post.headline,
        "content": post.content,
        "hashtags": post.hashtags or [],
        "call_to_action": post.call_to_action,
        "media_urls": post.media_urls or [],
        "image_metadata": post.image_metadata,
        "created_at": post.created_at.isoformat() if post.created_at else None,
        "scheduled_time": post.scheduled_time.isoformat() if post.scheduled_time else None,
        "scheduled_at": post.scheduled_time.isoformat() if post.scheduled_time else None,
        "timezone": post.timezone,
        "status": post.status,
        "approval_status": post.approval_status,
        "publish_mode": post.publish_mode,
        "platform_post_url": post.platform_post_url,
        "error_message": post.error_message,
    }


def _parse_brief_fields(text: str, existing: Dict[str, Any]) -> Dict[str, Any]:
    fields = dict(existing)
    # Key-value parsing e.g. "Brand: EcoPulse, Industry: CleanTech, Product: ..., Audience: ..."
    patterns = {
        "brand_name": r"(?:brand(?:\s+name)?|company|business)\s*[:=-]\s*([^\n,;]+)",
        "industry": r"(?:industry|niche|sector)\s*[:=-]\s*([^\n,;]+)",
        "product_or_service": r"(?:product|service|offering|offerings)\s*[:=-]\s*([^\n;]+)",
        "target_audience": r"(?:audience|target(?:\s+audience)?|customers)\s*[:=-]\s*([^\n;]+)",
        "geographic_market": r"(?:market|location|region|geography)\s*[:=-]\s*([^\n,;]+)",
        "business_goals": r"(?:goals?|objective)\s*[:=-]\s*([^\n]+)",
    }
    for key, pat in patterns.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            fields[key] = m.group(1).strip()

    # Handle shorthand "Create a brand strategy for EcoPulse Robotics in CleanTech"
    if "brand_name" not in fields:
        m = re.search(
            r"(?:brand\s+strategy|strategy)\s+(?:for|about)\s+([A-Z][A-Za-z0-9\s&-]{1,40})",
            text,
        )
        if m:
            candidate = m.group(1).strip()
            if "my new business" not in candidate.lower() and "my business" not in candidate.lower():
                fields["brand_name"] = candidate
    return fields


def _detect_intent(
    text: str,
    ctx: Dict[str, Any],
    resolved_platforms: Optional[List[str]] = None,
) -> str:
    low = text.strip().lower()

    if ctx.get("pending_confirmation"):
        if low in ("confirm", "yes", "yes please", "save", "proceed", "ok", "okay", "do it", "approve"):
            return "confirm_pending_action"
        if low in ("cancel", "no", "stop", "abort", "nevermind"):
            return "cancel_pending_action"

    if ctx.get("pending_slot_collection") == "brand_strategy":
        return "create_brand_strategy"

    is_create_verb = bool(
        re.search(r"\b(create|generate|write|draft|compose|make|prepare|build)\b", low)
    )
    is_read_verb = bool(
        re.search(r"\b(show|list|view|display|find|get|check|what|which)\b", low)
    )
    has_day_count = bool(
        re.search(
            r"\b(\d{1,2}|one|two|three|four|five|six|seven|ten|fourteen)\s*days?\b",
            low,
        )
    )
    is_recurring_request = any(
        kw in low for kw in ("every day", "daily", "weekdays", "weekday", "workflow", "automation", "recurring")
    ) or ("schedule" in low and ("at " in low or bool(_extract_time_24h(text)) or "weekly" in low or "monthly" in low) and "draft" not in low)

    if "failed" in low and ("publish" in low or "post" in low or "attempt" in low) and not is_create_verb:
        return "list_failed_posts"
    if "pending" in low and "approval" in low and not is_create_verb:
        return "list_pending_approvals"
    if is_read_verb and "draft" in low and not is_create_verb:
        return "list_draft_posts"
    if is_read_verb and "scheduled" in low and not is_create_verb:
        return "list_scheduled_posts"
    if ("pause" in low or "stop" in low) and ("automation" in low or "workflow" in low or "schedule" in low):
        return "pause_automation"
    if ("resume" in low or "start" in low or "enable" in low or "activate" in low) and (
        "automation" in low or "workflow" in low or "schedule" in low
    ):
        return "resume_automation"
    if ("change" in low or "update" in low or "set" in low) and ("tone" in low or "voice" in low):
        return "change_brand_tone"
    if (
        "generate" in low
        and ("image" in low or "visual" in low or "picture" in low)
        and not any(re.search(rf"\b{noun}\b", low) for noun in ("draft", "drafts", "caption", "captions"))
        and not (resolved_platforms and re.search(r"\b(post|posts)\b", low))
    ):
        return "generate_post_image"
    if re.search(r"\bedit\b", low) and "post" in low and not is_create_verb:
        return "edit_post"
    if re.search(r"\bapprove\b", low) and "post" in low and not is_create_verb:
        return "approve_post"
    if re.search(r"\bpublish\b", low) and "post" in low and not is_create_verb:
        return "publish_post_request"
    if re.search(r"\bdelete\b", low) and ("post" in low or "automation" in low):
        return "delete_request"
    if "brand strategy" in low or ("create" in low and "strategy" in low):
        return "create_brand_strategy"

    if is_recurring_request and not has_day_count:
        return "schedule_recurring_automation"

    if is_create_verb and has_day_count:
        return "generate_content_batch"

    content_nouns = ("post", "posts", "draft", "drafts", "caption", "captions", "content", "carousel", "reel")
    if is_create_verb and (
        any(re.search(rf"\b{noun}\b", low) for noun in content_nouns)
        or bool(resolved_platforms)
    ):
        return "create_platform_drafts"

    if "schedule" in low or "workflow" in low or "automation" in low:
        return "schedule_recurring_automation"
    return "general_assistant"


async def _execute_chat_turn_events(
    db: Session,
    session: ChatSession,
    user_text: str,
    *,
    attachment_asset_id: Optional[uuid.UUID] = None,
    requested_platforms: Optional[List[str]] = None,
    stream_ai_tokens: bool = False,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Shared core execution flow for both non-streaming and SSE-streaming chat endpoints.
    Yields event dicts:
      - {"type": "user_message", "user_message": ChatMessage}
      - {"type": "status", "label": str}
      - {"type": "delta", "text": str}
      - {"type": "complete", "user_message": ChatMessage, "assistant_message": ChatMessage, "timings": dict}
    """
    backend_start = time.perf_counter()
    ai_ms = 0.0
    first_token_ms: Optional[float] = None
    now = datetime.now(timezone.utc)
    ctx = dict(session.context_json or {})
    if "timezone" not in ctx:
        ctx["timezone"] = DEFAULT_USER_TIMEZONE

    user_msg = ChatMessage(
        session_id=session.id,
        role="user",
        content=user_text.strip(),
        structured_payload=(
            {"attachment_asset_id": str(attachment_asset_id)} if attachment_asset_id else None
        ),
        created_at=now,
    )
    db.add(user_msg)
    db.commit()
    db.refresh(user_msg)
    yield {"type": "user_message", "user_message": user_msg}

    active_strategy = _resolve_active_strategy(db, session, user_text=user_text)
    if active_strategy and not session.strategy_id:
        session.strategy_id = active_strategy.id
        session.brand_name = active_strategy.brand_name

    # If user attached an image directly in chat alongside a post command, link context
    if attachment_asset_id is not None:
        ctx["last_uploaded_asset_id"] = str(attachment_asset_id)

    resolved_platforms = _extract_platforms(user_text, requested_platforms)
    intent = _detect_intent(user_text, ctx, resolved_platforms)
    reply_text = ""
    payload: Dict[str, Any] = {"type": "text"}

    yield {"type": "status", "label": "Thinking..."}

    if intent == "confirm_pending_action":
        pending = ctx.get("pending_confirmation")
        reply_text, payload, updated_ctx = await execute_confirmed_action(
            db, session, pending, ctx
        )
        ctx = updated_ctx

    elif intent == "cancel_pending_action":
        ctx.pop("pending_confirmation", None)
        reply_text = "Cancelled. No changes were saved or published."
        payload = {"type": "status", "status": "cancelled"}

    elif intent == "create_brand_strategy":
        collected = _parse_brief_fields(user_text, ctx.get("brief_fields") or {})
        required = ("brand_name", "industry", "product_or_service", "target_audience")
        missing = [k for k in required if not collected.get(k)]
        if missing:
            ctx["pending_slot_collection"] = "brand_strategy"
            ctx["brief_fields"] = collected
            labels = {
                "brand_name": "Brand Name",
                "industry": "Industry",
                "product_or_service": "Product or Service",
                "target_audience": "Target Audience",
            }
            missing_list = ", ".join(labels[m] for m in missing)
            reply_text = (
                "I can build a complete four-agent brand strategy right here. "
                f"To get started, please share: **{missing_list}**.\n\n"
                "You can reply in one message like:\n"
                "`Brand: EcoPulse Robotics, Industry: CleanTech, Product: Solar weeding robots, Audience: Organic farm owners, Market: India & North America`"
            )
            payload = {
                "type": "clarifying_question",
                "missing_fields": missing,
                "collected_fields": collected,
            }
        else:
            ctx.pop("pending_slot_collection", None)
            ctx.pop("brief_fields", None)
            goals_raw = collected.get("business_goals") or "Build trusted brand authority and consistent audience growth"
            goals = [g.strip() for g in re.split(r"[;\n]+", goals_raw) if g.strip()]
            brief = BrandBrief(
                brand_name=collected["brand_name"][:255],
                industry=collected["industry"][:255],
                product_or_service=collected["product_or_service"],
                target_audience=collected["target_audience"],
                geographic_market=collected.get("geographic_market", "Global"),
                business_goals=goals,
                competitors=[],
                additional_context="Created via BrandForge AI Chat Workspace.",
            )
            yield {"type": "status", "label": "Running 4-agent brand strategy pipeline..."}
            ai_t0 = time.perf_counter()
            try:
                report = await BrandStrategyOrchestrator().generate_strategy(brief)
                ai_ms = (time.perf_counter() - ai_t0) * 1000.0
                new_strategy = BrandStrategy(
                    brand_name=brief.brand_name,
                    industry=brief.industry,
                    product_or_service=brief.product_or_service,
                    target_audience=brief.target_audience,
                    geographic_market=brief.geographic_market,
                    business_goals=brief.business_goals,
                    competitors=brief.competitors,
                    additional_context=brief.additional_context,
                    strategy_report=report.model_dump(),
                    critic_score=report.quality_review.overall_score if report.quality_review else None,
                    critic_approved=report.quality_review.approved if report.quality_review else None,
                )
                db.add(new_strategy)
                db.commit()
                db.refresh(new_strategy)
                session.strategy_id = new_strategy.id
                session.brand_name = new_strategy.brand_name
                session.title = f"{new_strategy.brand_name} Workspace"
                reply_text = (
                    f"Brand strategy created and saved for **{new_strategy.brand_name}** "
                    f"(Critic Score: **{new_strategy.critic_score}/10**)."
                )
                payload = {
                    "type": "strategy_created",
                    "strategy_id": str(new_strategy.id),
                    "brand_name": new_strategy.brand_name,
                    "industry": new_strategy.industry,
                    "critic_score": new_strategy.critic_score,
                    "tone_of_voice": report.brand_persona.tone_of_voice if report.brand_persona else None,
                    "tagline": (report.positioning.taglines[0] if report.positioning and report.positioning.taglines else None),
                }
            except AgentConfigurationError as exc:
                ai_ms = (time.perf_counter() - ai_t0) * 1000.0
                reply_text = (
                    f"Cannot run live multi-agent strategy synthesis yet: {exc}. "
                    "Set `NVIDIA_API_KEY` in `.env` or create a strategy offline from the UI form once configured."
                )
                payload = {"type": "error", "detail": str(exc)}
            except (AgentProviderError, AgentOutputValidationError) as exc:
                ai_ms = (time.perf_counter() - ai_t0) * 1000.0
                reply_text = f"The AI strategy pipeline failed: {exc}"
                payload = {"type": "error", "detail": str(exc)}

    elif intent == "create_platform_drafts":
        if not resolved_platforms:
            reply_text = (
                "Which platform(s) should I create drafts for — **Instagram**, **Facebook**, or **LinkedIn**?\n\n"
                "For example: *Create an Instagram draft and a Facebook draft*."
            )
            payload = {"type": "clarifying_question", "missing_fields": ["platforms"]}
        else:
            save_as_pending = _wants_pending_approval(user_text)
            target_status = (
                ContentStatus.PENDING_APPROVAL.value if save_as_pending else ContentStatus.DRAFT.value
            )
            tz_name = _extract_timezone(user_text, ctx.get("timezone") or DEFAULT_USER_TIMEZONE)
            ctx["timezone"] = tz_name
            tz = safe_zoneinfo(tz_name)
            per_platform = _extract_per_platform_count(user_text)

            brand_name = (
                active_strategy.brand_name
                if active_strategy
                else (session.brand_name or "BrandForge AI")
            )
            target_audience = (
                active_strategy.target_audience
                if active_strategy
                else "Primary target audience"
            )
            tone = "Engaging & Brand-Aligned"
            if active_strategy and active_strategy.strategy_report:
                persona = active_strategy.strategy_report.get("brand_persona") or {}
                if persona.get("tone_of_voice"):
                    tone = str(persona["tone_of_voice"])

            explicit_schedule = _wants_explicit_scheduling(user_text)
            target_day = (now + timedelta(days=1)).astimezone(tz).date()
            slot_times = (
                compute_daily_slot_times(target_day, _extract_time_24h(user_text) or "09:00", tz_name, per_platform)
                if explicit_schedule
                else []
            )
            plat_summary = ", ".join(p.title() for p in resolved_platforms)
            yield {"type": "status", "label": f"Generating {plat_summary} drafts..."}

            slot_specs: List[Dict[str, Any]] = []
            for plat_idx, plat in enumerate(resolved_platforms):
                for item_idx in range(per_platform):
                    sched_dt: Optional[datetime] = None
                    if explicit_schedule and slot_times:
                        sched_dt = slot_times[item_idx % len(slot_times)] + timedelta(minutes=plat_idx * 15)
                    slot_specs.append(
                        {
                            "platform": plat,
                            "scheduled_time": sched_dt,
                            "day_label": f"{plat.title()} Draft {item_idx + 1}",
                        }
                    )

            gen_items, call_ai_ms = await generate_batch_posts_with_ai(
                brand_name=brand_name,
                brand_voice=tone,
                target_audience=target_audience,
                content_type="Platform Social Post",
                hashtag_preferences=[f"#{brand_name.replace(' ', '')}", "#BrandForgeAI"],
                slot_specs=slot_specs,
                strategy_id=active_strategy.id if active_strategy else None,
                db=db,
                attach_images=False,
            )
            ai_ms += call_ai_ms

            text_only_requested = _wants_text_only_or_no_image(user_text)
            attached_asset = db.get(MediaAsset, attachment_asset_id) if attachment_asset_id else None
            img_status = get_image_provider_status()
            auto_img_eligible = (
                attached_asset is None
                and not text_only_requested
                and is_image_auto_generate_enabled()
                and bool(img_status.get("configured"))
            )
            pending_jobs: List[Tuple[uuid.UUID, str, str]] = []

            created_posts: List[ScheduledPost] = []
            for idx, item in enumerate(gen_items):
                plat = str(item.get("platform") or slot_specs[idx]["platform"]).lower()
                raw_sched = item.get("scheduled_time") if explicit_schedule else None
                if isinstance(raw_sched, str):
                    raw_sched = datetime.fromisoformat(raw_sched)

                post_media_urls = list(item.get("media_urls", []))
                post_img_meta = dict(item.get("image_metadata") or {}) if item.get("image_metadata") else None
                if attached_asset is not None:
                    if attached_asset.provider == "external_url" and attached_asset.public_url:
                        chosen_url = attached_asset.public_url
                        pub_https = chosen_url if is_public_https_url(chosen_url) else None
                        preview_url = chosen_url
                    else:
                        urls = build_asset_access_urls(attached_asset.id)
                        preview_url = urls["preview_url"] or f"/api/v1/media/{attached_asset.id}"
                        pub_https = urls["public_https_url"]
                        chosen_url = pub_https or preview_url
                    spec = get_platform_image_spec(plat)
                    post_media_urls = [chosen_url]
                    post_img_meta = {
                        "status": "attached",
                        "job_status": "completed",
                        "provider": attached_asset.provider,
                        "asset_id": str(attached_asset.id),
                        "preview_url": preview_url,
                        "public_https_url": pub_https,
                        "requires_public_https_for_auto_publish": plat in ("instagram", "facebook"),
                        "platform_ready_for_auto_publish": bool(pub_https and is_public_https_url(pub_https)),
                        "dimensions": {
                            "width": attached_asset.width or spec["width"],
                            "height": attached_asset.height or spec["height"],
                            "aspect_ratio": spec["aspect_ratio"],
                            "format": attached_asset.mime_type.split("/")[-1],
                            "validated": bool(attached_asset.width and attached_asset.height),
                        },
                        "prompt": attached_asset.prompt or (post_img_meta or {}).get("prompt"),
                        "message": "Attached image from chat composer.",
                    }
                elif text_only_requested and post_img_meta is not None:
                    post_img_meta["status"] = "skipped"
                    post_img_meta["job_status"] = "skipped"
                    post_img_meta["message"] = "Text-only content requested; automatic image generation skipped."

                post = ScheduledPost(
                    strategy_id=active_strategy.id if active_strategy else None,
                    brand_name=brand_name,
                    platform=plat,
                    headline=item.get("headline"),
                    content=item.get("content", ""),
                    hashtags=item.get("hashtags", []),
                    call_to_action=item.get("call_to_action"),
                    media_urls=post_media_urls,
                    image_metadata=post_img_meta,
                    timezone=tz_name,
                    scheduled_time=raw_sched if explicit_schedule else None,
                    publish_mode="manual",
                    status=target_status,
                    approval_status="pending",
                )
                db.add(post)
                db.flush()
                if auto_img_eligible and not post.media_urls:
                    job_id = str(uuid.uuid4())
                    concept = str((post_img_meta or {}).get("prompt") or "") or None
                    post.image_metadata = build_pending_image_metadata(
                        post=post,
                        job_id=job_id,
                        visual_concept=concept,
                        brand_voice=tone,
                    )
                    pending_jobs.append((post.id, job_id, tone))
                created_posts.append(post)

            db.commit()
            for post in created_posts:
                db.refresh(post)

            for job_post_id, job_id, voice_label in pending_jobs:
                schedule_post_image_generation(
                    job_post_id,
                    job_id=job_id,
                    brand_voice=voice_label,
                )

            if created_posts:
                ctx["focused_post_id"] = str(created_posts[0].id)

            status_label = "Pending Approval" if save_as_pending else "Draft"
            img_status_note = (
                f" Generating tailored {img_status.get('provider', 'AI').upper()} visuals in the background."
                if pending_jobs
                else ""
            )
            reply_text = (
                f"Created **{len(created_posts)} {status_label}** post(s) for **{plat_summary}** "
                f"(Brand: **{brand_name}**). Existing posts were untouched.{img_status_note}"
            )
            payload = {
                "type": "post_list",
                "title": f"Created {plat_summary} {status_label}s",
                "posts": [_serialize_post_card(p) for p in created_posts],
            }

    elif intent == "generate_content_batch":
        if not active_strategy:
            reply_text = (
                "No active brand strategy is selected yet. Say **Create a brand strategy for ...** "
                "or select an existing brand from the sidebar first."
            )
            payload = {"type": "clarifying_question", "missing_fields": ["brand_strategy"]}
        else:
            days = _extract_day_count(user_text, default=7)
            platforms = resolved_platforms or ["instagram", "facebook"]
            save_as_pending = _wants_pending_approval(user_text)
            tz_name = _extract_timezone(user_text, ctx.get("timezone") or DEFAULT_USER_TIMEZONE)
            ctx["timezone"] = tz_name
            tz = safe_zoneinfo(tz_name)
            start_day = (now + timedelta(days=1)).astimezone(tz).date()

            tone = "Professional & Engaging"
            if active_strategy.strategy_report:
                persona = active_strategy.strategy_report.get("brand_persona") or {}
                if persona.get("tone_of_voice"):
                    tone = str(persona["tone_of_voice"])

            yield {"type": "status", "label": f"Generating {days}-day content plan..."}

            slot_specs = []
            for day_offset in range(days):
                target_day = start_day + timedelta(days=day_offset)
                plat = platforms[day_offset % len(platforms)]
                slot_dt = compute_daily_slot_times(target_day, "09:00", tz_name, 1)[0]
                slot_specs.append(
                    {
                        "platform": plat,
                        "scheduled_time": slot_dt,
                        "day_label": f"Day {day_offset + 1} ({target_day.isoformat()})",
                    }
                )

            gen_list, call_ai_ms = await generate_batch_posts_with_ai(
                brand_name=active_strategy.brand_name,
                brand_voice=tone,
                target_audience=active_strategy.target_audience,
                content_type="Strategic Value & Authority",
                hashtag_preferences=[f"#{active_strategy.brand_name.replace(' ', '')}", "#BrandForgeAI"],
                slot_specs=slot_specs,
                strategy_id=active_strategy.id,
                db=db,
                attach_images=False,
            )
            ai_ms += call_ai_ms

            preview_posts: List[Dict[str, Any]] = []
            for idx, item in enumerate(gen_list):
                slot_dt = slot_specs[idx]["scheduled_time"]
                item["scheduled_time"] = slot_dt.isoformat()
                item["timezone"] = tz_name
                item["brand_name"] = active_strategy.brand_name
                item["strategy_id"] = str(active_strategy.id)
                item["publish_mode"] = "manual"
                preview_posts.append(item)

            img_status = get_image_provider_status()
            conf_id = str(uuid.uuid4())
            target_label = "Pending Approval" if save_as_pending else "Drafts"
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "save_content_batch",
                "summary": f"Save {len(preview_posts)} generated posts ({days} days) for {active_strategy.brand_name} as {target_label}",
                "payload": {
                    "posts": preview_posts,
                    "save_as_pending_approval": save_as_pending,
                },
            }
            img_note = (
                "Branded card images are drawn for each post."
                if img_status["configured"]
                else "Note: Image generation is turned off (`IMAGE_PROVIDER=none`)—only captions and brand visual prompts were created. You can upload images or pick from Content Library after saving."
            )
            reply_text = (
                f"Prepared a **{days}-day social content plan** ({len(preview_posts)} posts for {', '.join(p.title() for p in platforms)}) for "
                f"**{active_strategy.brand_name}** starting tomorrow ({start_day.isoformat()}, {tz_name}). "
                f"{img_note}\n\nReview the previews below and confirm to save them as **{target_label}**."
            )
            payload = {
                "type": "content_batch_preview",
                "days": days,
                "timezone": tz_name,
                "image_provider_configured": img_status["configured"],
                "posts": preview_posts,
                "confirmation": ctx["pending_confirmation"],
            }

    elif intent == "schedule_recurring_automation":
        if not active_strategy:
            reply_text = (
                "Please select a brand in the sidebar or create a brand strategy first so I know which brand this recurring schedule belongs to."
            )
            payload = {"type": "clarifying_question", "missing_fields": ["brand_strategy"]}
        else:
            platforms = resolved_platforms
            if not platforms:
                reply_text = "Which platform(s) should this recurring workflow target — **Instagram**, **Facebook**, **LinkedIn**, or a combination?"
                payload = {"type": "clarifying_question", "missing_fields": ["platforms"]}
            else:
                low = user_text.lower()
                freq = "daily"
                pref_days: List[str] = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
                if "weekday" in low:
                    freq = "weekdays"
                    pref_days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
                elif "weekly" in low and "bi-weekly" not in low:
                    freq = "weekly"
                    pref_days = ["Monday"]
                elif "custom" in low:
                    freq = "custom"

                pref_time = _extract_time_24h(user_text) or "09:00"
                tz_name = _extract_timezone(user_text, ctx.get("timezone") or DEFAULT_USER_TIMEZONE)
                ctx["timezone"] = tz_name
                auto_mode = "auto" if ("auto publish" in low or "automatic publish" in low) else "manual"
                approval_required = False if ("without approval" in low or "auto approve" in low) else True
                if "linkedin" in platforms and is_linkedin_manual_mode() and len(platforms) == 1:
                    auto_mode = "manual"

                tone = "Professional & Consistent"
                if active_strategy.strategy_report:
                    persona = active_strategy.strategy_report.get("brand_persona") or {}
                    if persona.get("tone_of_voice"):
                        tone = str(persona["tone_of_voice"])

                schedule_spec = {
                    "strategy_id": str(active_strategy.id),
                    "brand_name": active_strategy.brand_name,
                    "name": f"{active_strategy.brand_name} {freq.title()} {' & '.join(p.title() for p in platforms)}",
                    "platform": platforms[0],
                    "platforms": platforms,
                    "frequency": freq,
                    "preferred_days": pref_days,
                    "preferred_time": pref_time,
                    "timezone": tz_name,
                    "posts_per_day": 1,
                    "publish_mode": auto_mode,
                    "approval_required": approval_required,
                    "content_type": "Daily Brand Storytelling",
                    "brand_voice": tone,
                    "target_audience": active_strategy.target_audience,
                    "hashtag_preferences": [f"#{active_strategy.brand_name.replace(' ', '')}", "#Growth"],
                }
                conf_id = str(uuid.uuid4())
                linkedin_note = (
                    " (LinkedIn runs in Manual Copy & Post reminder mode because LinkedIn API app mode is disabled.)"
                    if ("linkedin" in platforms and is_linkedin_manual_mode())
                    else ""
                )
                ctx["pending_confirmation"] = {
                    "confirmation_id": conf_id,
                    "action_type": "create_automation",
                    "summary": (
                        f"Create {freq} automation for {', '.join(p.title() for p in platforms)} "
                        f"at {pref_time} ({tz_name}), mode={auto_mode}, human_approval={approval_required}.{linkedin_note}"
                    ),
                    "payload": schedule_spec,
                }
                reply_text = (
                    f"Here is your recurring schedule summary for **{active_strategy.brand_name}** — "
                    "review the timing, timezone, and approval safety mode, then click **Confirm** to save it."
                )
                payload = {
                    "type": "schedule_confirmation",
                    "schedule": schedule_spec,
                    "confirmation": ctx["pending_confirmation"],
                }

    elif intent == "list_scheduled_posts":
        stmt = (
            select(ScheduledPost)
            .where(ScheduledPost.status == ContentStatus.SCHEDULED.value)
            .order_by(ScheduledPost.scheduled_time.asc())
            .limit(15)
        )
        if session.brand_name:
            stmt = stmt.where(func.lower(ScheduledPost.brand_name) == session.brand_name.lower())
        if resolved_platforms:
            stmt = stmt.where(func.lower(ScheduledPost.platform).in_(resolved_platforms))
        posts = list(db.execute(stmt).scalars().all())
        if posts:
            ctx["focused_post_id"] = str(posts[0].id)
            reply_text = f"Found **{len(posts)} scheduled post(s)** in the queue."
        else:
            reply_text = "You currently have **0 scheduled posts**" + (
                f" for {', '.join(p.title() for p in resolved_platforms)}." if resolved_platforms else "."
            )
        payload = {
            "type": "post_list",
            "title": "Scheduled Posts",
            "posts": [_serialize_post_card(p) for p in posts],
        }

    elif intent == "list_draft_posts":
        stmt = (
            select(ScheduledPost)
            .where(ScheduledPost.status == ContentStatus.DRAFT.value)
            .order_by(ScheduledPost.created_at.desc())
            .limit(15)
        )
        if session.brand_name:
            stmt = stmt.where(func.lower(ScheduledPost.brand_name) == session.brand_name.lower())
        if resolved_platforms:
            stmt = stmt.where(func.lower(ScheduledPost.platform).in_(resolved_platforms))
        posts = list(db.execute(stmt).scalars().all())
        if posts:
            ctx["focused_post_id"] = str(posts[0].id)
            reply_text = f"Found **{len(posts)} draft post(s)**."
        else:
            reply_text = "No matching drafts found" + (
                f" for {', '.join(p.title() for p in resolved_platforms)}." if resolved_platforms else "."
            )
        payload = {
            "type": "post_list",
            "title": "Draft Posts",
            "posts": [_serialize_post_card(p) for p in posts],
        }

    elif intent == "list_pending_approvals":
        stmt = (
            select(ScheduledPost)
            .where(ScheduledPost.status == ContentStatus.PENDING_APPROVAL.value)
            .order_by(ScheduledPost.scheduled_time.asc())
            .limit(15)
        )
        if session.brand_name:
            stmt = stmt.where(func.lower(ScheduledPost.brand_name) == session.brand_name.lower())
        if resolved_platforms:
            stmt = stmt.where(func.lower(ScheduledPost.platform).in_(resolved_platforms))
        posts = list(db.execute(stmt).scalars().all())
        if posts:
            ctx["focused_post_id"] = str(posts[0].id)
            reply_text = f"You have **{len(posts)} post(s) awaiting human approval**."
        else:
            reply_text = "No posts are currently awaiting approval" + (
                f" for {', '.join(p.title() for p in resolved_platforms)}." if resolved_platforms else "."
            )
        payload = {
            "type": "post_list",
            "title": "Pending Approvals",
            "posts": [_serialize_post_card(p) for p in posts],
        }

    elif intent == "list_failed_posts":
        stmt = (
            select(ScheduledPost)
            .where(ScheduledPost.status == ContentStatus.FAILED.value)
            .order_by(ScheduledPost.updated_at.desc())
            .limit(15)
        )
        if session.brand_name:
            stmt = stmt.where(func.lower(ScheduledPost.brand_name) == session.brand_name.lower())
        if resolved_platforms:
            stmt = stmt.where(func.lower(ScheduledPost.platform).in_(resolved_platforms))
        posts = list(db.execute(stmt).scalars().all())
        if posts:
            ctx["focused_post_id"] = str(posts[0].id)
            reply_text = f"Found **{len(posts)} failed publishing attempt(s)** with recorded error details."
        else:
            reply_text = "Great news — there are **0 failed publishing attempts**."
        payload = {
            "type": "post_list",
            "title": "Failed Publishing Attempts",
            "posts": [_serialize_post_card(p) for p in posts],
        }

    elif intent == "edit_post":
        post = _find_target_post(db, session, user_text, target_platforms=resolved_platforms or None)
        if not post:
            reply_text = "I could not find an editable post matching your request. Generate or schedule content first."
            payload = {"type": "error", "detail": "No editable post found."}
        else:
            ctx["focused_post_id"] = str(post.id)
            sched_label = post.scheduled_time.isoformat() if post.scheduled_time else "Not scheduled"
            reply_text = (
                f"Loaded **{post.platform.title()}** post scheduled for "
                f"`{sched_label}`. Edit the headline, caption, hashtags, or schedule below and save."
            )
            payload = {
                "type": "post_editor",
                "post": _serialize_post_card(post),
            }

    elif intent in ("pause_automation", "resume_automation"):
        target_status = "paused" if intent == "pause_automation" else "active"
        from_status = "active" if target_status == "paused" else "paused"
        stmt = select(Automation).where(Automation.status == from_status)
        if session.brand_name:
            stmt = stmt.where(func.lower(Automation.brand_name) == session.brand_name.lower())
        if "daily" in user_text.lower():
            daily_stmt = stmt.where(func.lower(Automation.frequency) == "daily")
            matches = list(db.execute(daily_stmt).scalars().all()) or list(db.execute(stmt).scalars().all())
        else:
            matches = list(db.execute(stmt).scalars().all())

        if not matches:
            reply_text = f"No **{from_status}** automation workflows were found to { 'pause' if target_status == 'paused' else 'resume' }."
            payload = {"type": "status", "status": "none_found"}
        else:
            conf_id = str(uuid.uuid4())
            action_verb = "Pause" if target_status == "paused" else "Resume"
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "set_automation_status",
                "summary": f"{action_verb} {len(matches)} automation workflow(s): " + ", ".join(m.name for m in matches[:3]),
                "payload": {
                    "automation_ids": [str(m.id) for m in matches],
                    "target_status": target_status,
                },
            }
            reply_text = (
                f"Ready to **{action_verb.lower()} {len(matches)} workflow(s)**: "
                + ", ".join(f"**{m.name}**" for m in matches[:4])
                + ". Confirm to apply this change."
            )
            payload = {
                "type": "action_confirmation",
                "confirmation": ctx["pending_confirmation"],
            }

    elif intent == "approve_post":
        post = _find_target_post(db, session, user_text, target_platforms=resolved_platforms or None)
        if not post:
            reply_text = "No post found to approve. Ask me to **Show pending approvals** first."
            payload = {"type": "status", "status": "none_found"}
        elif post.status == ContentStatus.PUBLISHED.value:
            reply_text = "This post is already published and cannot be altered."
            payload = {"type": "post_card", "post": _serialize_post_card(post)}
        else:
            ctx["focused_post_id"] = str(post.id)
            conf_id = str(uuid.uuid4())
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "approve_post",
                "summary": f"Approve {post.platform.title()} post ('{post.headline or post.content[:40]}...') and mark it Scheduled",
                "payload": {"post_id": str(post.id)},
            }
            reply_text = "Confirm below to approve this post and move it to **Scheduled** (it will still respect your manual vs automatic publish mode)."
            payload = {
                "type": "post_card_confirm",
                "post": _serialize_post_card(post),
                "confirmation": ctx["pending_confirmation"],
            }

    elif intent == "publish_post_request":
        post = _find_target_post(db, session, user_text, target_platforms=resolved_platforms or None)
        if not post:
            reply_text = "No post selected to publish."
            payload = {"type": "status", "status": "none_found"}
        elif post.platform == "linkedin" and is_linkedin_manual_mode():
            reply_text = (
                "LinkedIn is in **Manual Publishing Mode** (`LINKEDIN_PUBLISHING_MODE=manual`). "
                "Automatic LinkedIn publishing is disabled—use **Copy Post** and **Open LinkedIn** in the Calendar to publish manually."
            )
            payload = {"type": "post_card", "post": _serialize_post_card(post)}
        else:
            ctx["focused_post_id"] = str(post.id)
            conf_id = str(uuid.uuid4())
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "publish_post",
                "summary": f"Publish {post.platform.title()} post immediately to connected account",
                "payload": {"post_id": str(post.id)},
            }
            reply_text = (
                f"Publishing a live post to **{post.platform.title()}** is consequential. "
                "Please review the content and click **Confirm** to execute publication (connected Professional/Page eligibility checks will run)."
            )
            payload = {
                "type": "post_card_confirm",
                "post": _serialize_post_card(post),
                "confirmation": ctx["pending_confirmation"],
            }

    elif intent == "change_brand_tone":
        new_tone = _extract_tone(user_text)
        if not active_strategy:
            reply_text = "No active brand strategy selected to update tone."
            payload = {"type": "error", "detail": "No active strategy."}
        elif not new_tone:
            reply_text = "What tone would you like to apply (for example: **professional**, **bold & direct**, or **warm & conversational**)?"
            payload = {"type": "clarifying_question", "missing_fields": ["tone"]}
        else:
            conf_id = str(uuid.uuid4())
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "change_brand_tone",
                "summary": f"Update {active_strategy.brand_name} tone of voice to '{new_tone}' across strategy persona and active automations",
                "payload": {"strategy_id": str(active_strategy.id), "new_tone": new_tone},
            }
            reply_text = f"Confirm below to update **{active_strategy.brand_name}**'s brand tone to **{new_tone}**."
            payload = {
                "type": "action_confirmation",
                "confirmation": ctx["pending_confirmation"],
            }

    elif intent == "generate_post_image":
        post = _find_target_post(db, session, user_text, target_platforms=resolved_platforms or None)
        if not post:
            reply_text = "No upcoming post was found to attach an image to. Generate or create a post first."
            payload = {"type": "error", "detail": "No target post found."}
        else:
            ctx["focused_post_id"] = str(post.id)
            strat_ctx = extract_brand_visual_context(
                db.get(BrandStrategy, post.strategy_id) if post.strategy_id else active_strategy
            )
            existing_meta = post.image_metadata if isinstance(post.image_metadata, dict) else {}
            existing_concept = str(existing_meta.get("prompt") or "") or None
            force_regen = _wants_force_regenerate(user_text)

            img_res = await image_generation_service.generate_for_post(
                db,
                brand_name=post.brand_name,
                platform=post.platform,
                topic=post.headline or post.content[:140],
                brand_voice=str(strat_ctx.get("brand_voice") or "Brand-Consistent Editorial"),
                strategy_id=post.strategy_id or (active_strategy.id if active_strategy else None),
                post_id=post.id,
                target_audience=strat_ctx.get("target_audience"),
                caption_context=post.content,
                visual_concept=existing_concept,
                brand_identity=strat_ctx.get("brand_identity"),
                brand_colors=strat_ctx.get("brand_colors"),
                campaign_context=strat_ctx.get("campaign_context"),
                force_regenerate=force_regen,
            )
            if not img_res.reused_existing:
                if img_res.status == "generated" and (img_res.public_https_url or img_res.preview_url):
                    post.media_urls = [img_res.public_https_url or img_res.preview_url]  # type: ignore[list-item]
                post.image_metadata = img_res.to_metadata()
                post.updated_at = datetime.now(timezone.utc)
                db.add(post)
                db.commit()
                db.refresh(post)

            if img_res.status == "generated":
                reply_text = f"Generated and attached visual for **{post.platform.title()}** post ({img_res.dimensions.get('width')}x{img_res.dimensions.get('height')})."
            elif img_res.reused_existing:
                reply_text = (
                    f"This **{post.platform.title()}** post already has a visual attached. "
                    "Click **Regenerate** or ask me to regenerate the image if you want a new version."
                )
            else:
                reply_text = (
                    f"{img_res.message}\n\n"
                    f"**Recommended spec for {post.platform.title()}:** `{img_res.dimensions.get('width')}x{img_res.dimensions.get('height')}` ({img_res.dimensions.get('aspect_ratio')}).\n"
                    "Use **Retry Generation**, **Upload Image**, or pick an asset from your **Content Library** below."
                )
            payload = {
                "type": "image_generation_result",
                "post": _serialize_post_card(post),
                "image_result": img_res.to_metadata(),
            }

    elif intent == "delete_request":
        post = _find_target_post(db, session, user_text, target_platforms=resolved_platforms or None)
        if not post:
            reply_text = "Specify which post or automation you want to delete."
            payload = {"type": "clarifying_question", "missing_fields": ["target"]}
        else:
            conf_id = str(uuid.uuid4())
            ctx["pending_confirmation"] = {
                "confirmation_id": conf_id,
                "action_type": "delete_post",
                "summary": f"Permanently delete {post.platform.title()} post ('{post.headline or post.content[:40]}')",
                "payload": {"post_id": str(post.id)},
            }
            reply_text = "Deletion is permanent. Please confirm if you want me to delete this post."
            payload = {
                "type": "action_confirmation",
                "confirmation": ctx["pending_confirmation"],
            }

    else:
        messages_for_ai, meta = _build_general_assistant_messages(
            db,
            session,
            active_strategy,
            user_text,
            exclude_message_id=user_msg.id,
        )
        if get_ai_provider_config() is None:
            reply_text, payload = _fallback_general_assistant_reply(meta)
        else:
            yield {"type": "status", "label": "Generating response..."}
            try:
                if stream_ai_tokens:
                    async for ev in stream_chat_completion(messages_for_ai):
                        if ev["type"] == "delta":
                            yield {"type": "delta", "text": ev["text"]}
                        elif ev["type"] == "done":
                            reply_text = ev["text"].strip()
                            ai_ms += float(ev.get("ai_ms") or 0.0)
                            first_token_ms = ev.get("first_token_ms")
                else:
                    reply_text, gen_ai_ms = await generate_chat_completion(messages_for_ai)
                    ai_ms += gen_ai_ms

                if not reply_text:
                    reply_text, payload = _fallback_general_assistant_reply(meta)
                else:
                    payload = {
                        "type": "assistant_response",
                        "active_brand": meta["brand_label"],
                    }
            except Exception as exc:
                logger.warning("General assistant AI completion failed (%s); falling back to workspace help.", exc)
                reply_text, payload = _fallback_general_assistant_reply(meta)

    session.context_json = ctx
    session.updated_at = datetime.now(timezone.utc)
    db.add(session)

    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=reply_text,
        intent=intent,
        structured_payload=payload,
        created_at=datetime.now(timezone.utc),
    )
    db.add(assistant_msg)
    db.commit()
    db.refresh(user_msg)
    db.refresh(assistant_msg)

    backend_ms = round((time.perf_counter() - backend_start) * 1000.0, 1)
    timings = {
        "intent": intent,
        "backend_ms": backend_ms,
        "ai_ms": round(ai_ms, 1),
        "first_token_ms": first_token_ms,
    }
    logger.info(
        "Chat turn completed: session=%s intent=%s backend_ms=%.1f ai_ms=%.1f first_token_ms=%s",
        session.id,
        intent,
        backend_ms,
        round(ai_ms, 1),
        first_token_ms,
    )
    yield {
        "type": "complete",
        "user_message": user_msg,
        "assistant_message": assistant_msg,
        "timings": timings,
    }


async def handle_chat_message_with_timings(
    db: Session,
    session: ChatSession,
    user_text: str,
    attachment_asset_id: Optional[uuid.UUID] = None,
    requested_platforms: Optional[List[str]] = None,
) -> Tuple[ChatMessage, ChatMessage, Dict[str, Any]]:
    """
    Processes a chat message non-streaming and returns (user_message, assistant_message, timings).
    """
    final_event: Optional[Dict[str, Any]] = None
    async for event in _execute_chat_turn_events(
        db,
        session,
        user_text,
        attachment_asset_id=attachment_asset_id,
        requested_platforms=requested_platforms,
        stream_ai_tokens=False,
    ):
        if event.get("type") == "complete":
            final_event = event
    if not final_event:
        raise RuntimeError("Chat orchestrator did not produce a completion event.")
    return (
        final_event["user_message"],
        final_event["assistant_message"],
        final_event["timings"],
    )


async def handle_chat_message(
    db: Session,
    session: ChatSession,
    user_text: str,
    attachment_asset_id: Optional[uuid.UUID] = None,
    requested_platforms: Optional[List[str]] = None,
) -> Tuple[ChatMessage, ChatMessage]:
    """
    Processes a user message, executes read queries or prepares rich previews/confirmations,
    updates session context, and persists both user and assistant ChatMessage records.
    """
    user_msg, assistant_msg, _ = await handle_chat_message_with_timings(
        db,
        session,
        user_text,
        attachment_asset_id=attachment_asset_id,
        requested_platforms=requested_platforms,
    )
    return user_msg, assistant_msg


async def handle_chat_message_stream(
    db: Session,
    session: ChatSession,
    user_text: str,
    attachment_asset_id: Optional[uuid.UUID] = None,
    requested_platforms: Optional[List[str]] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Streams chat orchestration events (user_message, status, delta, complete) for SSE responses.
    """
    async for event in _execute_chat_turn_events(
        db,
        session,
        user_text,
        attachment_asset_id=attachment_asset_id,
        requested_platforms=requested_platforms,
        stream_ai_tokens=True,
    ):
        yield event


async def execute_confirmed_action(
    db: Session,
    session: ChatSession,
    pending: Optional[Dict[str, Any]],
    ctx: Dict[str, Any],
) -> Tuple[str, Dict[str, Any], Dict[str, Any]]:
    """Executes an explicitly confirmed pending action from chat context."""
    new_ctx = dict(ctx)
    new_ctx.pop("pending_confirmation", None)

    if not pending:
        return "There is no pending action awaiting confirmation.", {"type": "status", "status": "noop"}, new_ctx

    action_type = pending.get("action_type")
    data = pending.get("payload") or {}

    if action_type == "create_automation":
        spec = data
        auto = Automation(
            strategy_id=uuid.UUID(spec["strategy_id"]) if spec.get("strategy_id") else None,
            brand_name=spec["brand_name"],
            name=spec["name"],
            platform=spec["platform"],
            platforms=spec.get("platforms", [spec["platform"]]),
            status="active",
            frequency=spec["frequency"],
            preferred_days=spec.get("preferred_days", []),
            preferred_time=spec["preferred_time"],
            timezone=spec["timezone"],
            posts_per_day=int(spec.get("posts_per_day", 1)),
            publish_mode=spec.get("publish_mode", "manual"),
            content_type=spec.get("content_type", "Daily Brand Storytelling"),
            brand_voice=spec.get("brand_voice", "Professional"),
            target_audience=spec.get("target_audience", "Target Audience"),
            hashtag_preferences=spec.get("hashtag_preferences", []),
            approval_required=bool(spec.get("approval_required", True)),
        )
        auto.next_execution_at = calculate_next_execution(auto)
        db.add(auto)
        db.commit()
        db.refresh(auto)
        return (
            f"Saved recurring workflow **{auto.name}**! Next scheduled run: "
            f"`{auto.next_execution_at.isoformat() if auto.next_execution_at else 'Not scheduled'}` ({auto.timezone}).",
            {
                "type": "automation_saved",
                "automation_id": str(auto.id),
                "next_execution_at": auto.next_execution_at.isoformat() if auto.next_execution_at else None,
                "timezone": auto.timezone,
            },
            new_ctx,
        )

    if action_type == "save_content_batch":
        saved_cards: List[Dict[str, Any]] = []
        save_pending = bool(data.get("save_as_pending_approval", False))
        target_status = (
            ContentStatus.PENDING_APPROVAL.value if save_pending else ContentStatus.DRAFT.value
        )
        target_label = "Pending Approval" if save_pending else "Drafts"
        img_status = get_image_provider_status()
        auto_img = is_image_auto_generate_enabled() and bool(img_status.get("configured"))
        batch_jobs: List[Tuple[uuid.UUID, str]] = []
        created_batch_posts: List[ScheduledPost] = []
        for item in data.get("posts", []):
            sched_dt = datetime.fromisoformat(item["scheduled_time"])
            item_meta = dict(item.get("image_metadata") or {}) if item.get("image_metadata") else None
            post = ScheduledPost(
                strategy_id=uuid.UUID(item["strategy_id"]) if item.get("strategy_id") else None,
                brand_name=item["brand_name"],
                platform=item["platform"],
                headline=item.get("headline"),
                content=item["content"],
                hashtags=item.get("hashtags", []),
                call_to_action=item.get("call_to_action"),
                media_urls=item.get("media_urls", []),
                image_metadata=item_meta,
                timezone=item.get("timezone"),
                scheduled_time=sched_dt,
                publish_mode=item.get("publish_mode", "manual"),
                status=target_status,
                approval_status="pending",
            )
            db.add(post)
            db.flush()
            if auto_img and not post.media_urls:
                job_id = str(uuid.uuid4())
                post.image_metadata = build_pending_image_metadata(
                    post=post,
                    job_id=job_id,
                    visual_concept=str((item_meta or {}).get("prompt") or "") or None,
                )
                batch_jobs.append((post.id, job_id))
            created_batch_posts.append(post)
        db.commit()
        for post in created_batch_posts:
            db.refresh(post)
            saved_cards.append(_serialize_post_card(post))
        for job_post_id, job_id in batch_jobs:
            schedule_post_image_generation(job_post_id, job_id=job_id)
        if saved_cards:
            new_ctx["focused_post_id"] = saved_cards[0]["id"]
        return (
            f"Saved **{len(saved_cards)} posts** as **{target_label}**.",
            {"type": "post_list", "title": f"Saved Batch ({target_label})", "posts": saved_cards},
            new_ctx,
        )

    if action_type == "set_automation_status":
        target_status = data["target_status"]
        updated_names: List[str] = []
        for raw_id in data.get("automation_ids", []):
            auto = db.get(Automation, uuid.UUID(raw_id))
            if auto:
                auto.status = target_status
                if target_status == "active":
                    auto.next_execution_at = calculate_next_execution(auto)
                db.add(auto)
                updated_names.append(auto.name)
        db.commit()
        return (
            f"Updated {len(updated_names)} automation(s) to **{target_status}**: {', '.join(updated_names)}.",
            {"type": "status", "status": target_status, "updated": updated_names},
            new_ctx,
        )

    if action_type == "approve_post":
        post = db.get(ScheduledPost, uuid.UUID(data["post_id"]))
        if not post:
            return "Post no longer exists.", {"type": "error"}, new_ctx
        try:
            transition_post(post, ContentStatus.SCHEDULED.value, approved_by="Chat Workspace User")
            db.add(post)
            db.commit()
            db.refresh(post)
            sched_label = post.scheduled_time.isoformat() if post.scheduled_time else "Not scheduled"
            return (
                f"Approved and scheduled **{post.platform.title()}** post for `{sched_label}`.",
                {"type": "post_card", "post": _serialize_post_card(post)},
                new_ctx,
            )
        except InvalidStateTransitionError as exc:
            return f"Cannot approve post: {exc}", {"type": "error", "detail": str(exc)}, new_ctx

    if action_type == "publish_post":
        post = db.get(ScheduledPost, uuid.UUID(data["post_id"]))
        if not post:
            return "Post not found.", {"type": "error"}, new_ctx
        result = await publishing_manager.publish_post(post, db)
        db.refresh(post)
        if result.success:
            return (
                f"Published post to **{post.platform.title()}**! URL: {result.platform_post_url or 'Recorded'}",
                {"type": "post_card", "post": _serialize_post_card(post)},
                new_ctx,
            )
        return (
            f"Publishing did not complete: {result.error_message}",
            {"type": "post_card", "post": _serialize_post_card(post)},
            new_ctx,
        )

    if action_type == "change_brand_tone":
        strategy = db.get(BrandStrategy, uuid.UUID(data["strategy_id"]))
        new_tone = data["new_tone"]
        if not strategy:
            return "Strategy not found.", {"type": "error"}, new_ctx
        report_copy = dict(strategy.strategy_report or {})
        persona = dict(report_copy.get("brand_persona") or {})
        persona["tone_of_voice"] = new_tone
        report_copy["brand_persona"] = persona
        strategy.strategy_report = report_copy
        strategy.updated_at = datetime.now(timezone.utc)
        db.add(strategy)

        autos = list(
            db.execute(select(Automation).where(Automation.strategy_id == strategy.id)).scalars().all()
        )
        for a in autos:
            a.brand_voice = new_tone
            db.add(a)
        db.commit()
        return (
            f"Updated **{strategy.brand_name}** tone of voice to **{new_tone}** across the brand persona and {len(autos)} automation(s).",
            {"type": "status", "status": "tone_updated", "new_tone": new_tone},
            new_ctx,
        )

    if action_type == "delete_post":
        post = db.get(ScheduledPost, uuid.UUID(data["post_id"]))
        if not post:
            return "Post was already deleted.", {"type": "status"}, new_ctx
        db.delete(post)
        db.commit()
        new_ctx.pop("focused_post_id", None)
        return "Post permanently deleted.", {"type": "status", "status": "deleted"}, new_ctx

    return "Unknown pending action.", {"type": "error"}, new_ctx
