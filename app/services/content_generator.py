"""
BrandForge AI — Content Generation Engine.

Generates platform-specific social media posts, headlines, captions,
hashtags, calls to action, and brand-consistent visual prompts using
NVIDIA Nemotron (with deterministic fallback when offline/unconfigured).

Note: Nemotron generates text & visual prompts only. Actual binary image
generation is handled separately by app.services.image_generator.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.database.models import Automation
from app.services.image_generator import (
    build_brand_visual_prompt,
    get_image_provider_status,
    get_platform_image_spec,
    image_generation_service,
)

logger = logging.getLogger(__name__)

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_AI_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"
DEFAULT_AI_TIMEOUT_SECONDS = 45.0

_SHARED_ASYNC_CLIENTS: Dict[Tuple[str, str, float], Any] = {}


def get_ai_timeout_seconds() -> float:
    """Resolve configurable AI request timeout in seconds."""
    raw = os.getenv("AI_REQUEST_TIMEOUT_SECONDS", "").strip()
    if not raw:
        return DEFAULT_AI_TIMEOUT_SECONDS
    try:
        return max(5.0, float(raw))
    except ValueError:
        logger.warning("Invalid AI_REQUEST_TIMEOUT_SECONDS='%s'; using %.1fs.", raw, DEFAULT_AI_TIMEOUT_SECONDS)
        return DEFAULT_AI_TIMEOUT_SECONDS


def get_ai_provider_config() -> Optional[Tuple[str, str, str]]:
    """
    Resolve (api_key, base_url, model) for NVIDIA NIM. Returns None if no API key is set.
    """
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not api_key:
        return None

    base_url = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
    model = os.getenv("NVIDIA_MODEL", DEFAULT_AI_MODEL).strip() or DEFAULT_AI_MODEL
    return api_key, base_url, model


def get_shared_async_openai_client(
    api_key: str,
    base_url: str,
    timeout_seconds: Optional[float] = None,
) -> Any:
    """
    Returns a pooled AsyncOpenAI client keyed by (api_key, base_url, timeout) so
    repeated chat/content requests reuse existing HTTP/TLS connections instead of
    creating fresh sockets on every turn.
    """
    timeout_val = timeout_seconds if timeout_seconds is not None else get_ai_timeout_seconds()
    cache_key = (api_key, base_url, timeout_val)
    cached = _SHARED_ASYNC_CLIENTS.get(cache_key)
    if cached is not None:
        return cached

    from openai import AsyncOpenAI

    client = AsyncOpenAI(
        api_key=api_key,
        base_url=base_url,
        timeout=httpx.Timeout(timeout_val, connect=10.0),
        max_retries=1,
    )
    _SHARED_ASYNC_CLIENTS[cache_key] = client
    return client


def _strip_json_markdown_fences(raw_text: str) -> str:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _normalize_hashtags(raw_tags: Any, fallback_tags: List[str]) -> List[str]:
    if isinstance(raw_tags, list):
        cleaned = [str(t).strip() for t in raw_tags if str(t).strip()]
    elif isinstance(raw_tags, str):
        cleaned = [t.strip().strip(",") for t in re.split(r"[\s,]+", raw_tags) if t.strip().strip(",")]
    else:
        cleaned = []
    if not cleaned:
        cleaned = list(fallback_tags)
    return [t if t.startswith("#") else f"#{t}" for t in cleaned]


def _normalize_ai_post_item(
    *,
    item: Dict[str, Any],
    brand_name: str,
    platform: str,
    brand_voice: str,
    default_hashtags: List[str],
    scheduled_at: Optional[datetime],
) -> Dict[str, Any]:
    headline = item.get("headline") or item.get("title")
    raw_content = (
        item.get("content")
        or item.get("caption")
        or item.get("body")
        or item.get("text")
        or ""
    )
    cta = item.get("call_to_action") or item.get("cta")
    hashtags = _normalize_hashtags(item.get("hashtags"), default_hashtags)
    visual_prompt = str(item.get("visual_prompt") or item.get("image_prompt") or "").strip()

    img_meta = _build_default_image_metadata(
        brand_name=brand_name,
        platform=platform,
        topic=str(headline or raw_content[:120]),
        brand_voice=brand_voice,
    )
    if visual_prompt:
        img_meta["prompt"] = visual_prompt

    return {
        "platform": platform,
        "headline": str(headline).strip() if headline is not None else None,
        "content": str(raw_content).strip(),
        "hashtags": hashtags,
        "call_to_action": str(cta).strip() if cta is not None else None,
        "media_urls": [],
        "image_metadata": img_meta,
        "scheduled_time": scheduled_at,
    }


def _build_default_image_metadata(
    *,
    brand_name: str,
    platform: str,
    topic: str,
    brand_voice: str,
) -> Dict[str, Any]:
    """Builds honest image metadata (never faking a generated image)."""
    provider_status = get_image_provider_status()
    spec = get_platform_image_spec(
        platform,
        output_format=provider_status.get("output_format") or "png",
    )
    prompt = build_brand_visual_prompt(
        brand_name=brand_name,
        platform=platform,
        topic=topic,
        brand_voice=brand_voice,
    )
    msg = (
        "Image provider is configured; generate or attach a visual asset."
        if provider_status["configured"]
        else (
            provider_status.get("configuration_error")
            or "No image generation provider API key is configured. NVIDIA Nemotron generated "
            "the caption and visual prompt only—upload an image or choose an existing asset."
        )
    )
    return {
        "status": "pending_generation" if provider_status["configured"] else "unavailable",
        "job_status": "pending" if provider_status["configured"] else "unavailable",
        "provider": provider_status["provider"],
        "model": provider_status.get("model"),
        "error_code": None,
        "asset_id": None,
        "preview_url": None,
        "public_https_url": None,
        "requires_public_https_for_auto_publish": platform in ("instagram", "facebook"),
        "platform_ready_for_auto_publish": False,
        "dimensions": {
            "width": spec["width"],
            "height": spec["height"],
            "aspect_ratio": spec["aspect_ratio"],
            "format": spec["format"],
            "validated": False,
        },
        "prompt": prompt,
        "visual_style": f"{brand_voice} editorial",
        "message": msg,
    }


def generate_fallback_posts(
    automation: Automation,
    count: int = 1,
    platform_override: Optional[str] = None,
    scheduled_times: Optional[List[datetime]] = None,
) -> List[Dict[str, Any]]:
    """
    Generates high-quality deterministic posts when Nemotron is unavailable or in offline tests.
    Never invents fake AI-generated images.
    """
    now = datetime.now(timezone.utc)
    posts: List[Dict[str, Any]] = []

    platform = (platform_override or automation.platform or "linkedin").lower().strip()
    brand_name = automation.brand_name
    voice = automation.brand_voice
    category = getattr(automation, "content_type", "Thought Leadership") or "Thought Leadership"
    audience = automation.target_audience
    hashtags = list(automation.hashtag_preferences or ["#PersonalBranding", "#Growth"])

    for i in range(count):
        scheduled_at = (
            scheduled_times[i]
            if scheduled_times and i < len(scheduled_times)
            else now + timedelta(days=i + 1, hours=2)
        )

        if platform == "linkedin":
            headline = f"{brand_name}: 3 Practical Ways to Build Momentum"
            content = (
                f"Most teams focus on posting volume instead of clear positioning.\n\n"
                f"At {brand_name}, our {category.lower()} approach helps {audience} turn strategy into steady, measurable progress:\n\n"
                f"1. Lead with one clear promise for your audience.\n"
                f"2. Keep messaging consistent across every touchpoint.\n"
                f"3. Build repeatable systems that protect quality.\n\n"
                f"What is the top priority for your team this week?"
            )
            cta = "Share your perspective in the comments below."

        elif platform == "instagram":
            headline = f"{brand_name}: {category} Guide"
            content = (
                f"Save this breakdown for your next milestone ✨\n\n"
                f"Three habits {brand_name} recommends for {audience}:\n\n"
                f"👉 Focus on one clear goal at a time.\n"
                f"👉 Keep every visual and caption aligned with your story.\n"
                f"👉 Turn small daily wins into lasting momentum.\n\n"
                f"Which habit are you putting into practice this week?"
            )
            cta = "Save this post or share it with someone who needs it today."

        elif platform == "facebook":
            headline = f"{brand_name} Community Check-In: {category}"
            content = (
                f"Hello everyone! 👋\n\n"
                f"At {brand_name}, we love hearing what {audience} are working on right now. "
                f"Consistency and clear next steps make all the difference when building real momentum.\n\n"
                f"What milestone are you aiming for this week?"
            )
            cta = "Drop your goal in the comments—we would love to cheer you on!"

        else:
            headline = f"{brand_name}: {category} Spotlight"
            content = (
                f"Consistent value beats noisy bursts every time.\n\n"
                f"At {brand_name}, we help {audience} focus on clear, practical steps that compound over time."
            )
            cta = "Follow along for regular actionable insights."

        img_meta = _build_default_image_metadata(
            brand_name=brand_name,
            platform=platform,
            topic=headline,
            brand_voice=voice,
        )

        posts.append(
            {
                "platform": platform,
                "headline": headline,
                "content": content,
                "hashtags": hashtags,
                "call_to_action": cta,
                "media_urls": [],
                "image_metadata": img_meta,
                "scheduled_time": scheduled_at,
            }
        )

    return posts


async def generate_posts_with_ai(
    automation: Automation,
    count: int = 1,
    platform_override: Optional[str] = None,
    scheduled_times: Optional[List[datetime]] = None,
    db: Optional[Session] = None,
    attach_images: bool = False,
) -> List[Dict[str, Any]]:
    """
    Generates platform-specific posts via NVIDIA Nemotron; falls back to deterministic generator
    when API key is unset or upstream fails.
    Optionally invokes configurable ImageGenerationService when attach_images=True and db is provided.
    """
    platform = (platform_override or automation.platform or "linkedin").lower().strip()
    api_key = os.getenv("NVIDIA_API_KEY", "").strip()

    if not api_key:
        results = generate_fallback_posts(
            automation,
            count=count,
            platform_override=platform,
            scheduled_times=scheduled_times,
        )
    else:
        base_url = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
        model = os.getenv("NVIDIA_MODEL", DEFAULT_AI_MODEL).strip() or DEFAULT_AI_MODEL

PLATFORM_COPY_GUIDANCE: Dict[str, str] = {
    "instagram": (
        "Write an Instagram-first caption: strong visual hook in the first line, "
        "scannable short paragraphs, save/share-oriented CTA, and 5-8 relevant hashtags."
    ),
    "facebook": (
        "Write a Facebook community-first post: conversational opening hook, "
        "relatable storytelling, comment/discussion-inviting CTA, and 2-4 relevant hashtags."
    ),
    "linkedin": (
        "Write a LinkedIn thought-leadership post: crisp professional hook, "
        "structured takeaways, perspective-sharing CTA, and 3-5 relevant hashtags."
    ),
}


async def generate_batch_posts_with_ai(
    *,
    brand_name: str,
    brand_voice: str,
    target_audience: str,
    content_type: str,
    hashtag_preferences: Optional[List[str]],
    slot_specs: List[Dict[str, Any]],
    strategy_id: Optional[Any] = None,
    db: Optional[Session] = None,
    attach_images: bool = False,
    client: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], float]:
    """
    Generates multiple posts across one or more platforms/days in a SINGLE AI request
    instead of N sequential round trips, reducing multi-day/multi-platform chat latency
    while keeping full platform-specific copy quality and complete visual prompts.

    Returns (posts_list, ai_duration_ms).
    """
    if not slot_specs:
        return [], 0.0

    default_tags = list(hashtag_preferences or ["#PersonalBranding", "#Growth"])
    config = get_ai_provider_config()
    now = datetime.now(timezone.utc)
    ai_ms = 0.0

    def _fallback_for_slot(idx: int, spec: Dict[str, Any]) -> Dict[str, Any]:
        plat = str(spec.get("platform") or "instagram").lower().strip()
        pseudo_auto = Automation(
            strategy_id=strategy_id,
            brand_name=brand_name,
            name=f"{brand_name} {plat.title()}",
            platform=plat,
            content_type=content_type,
            brand_voice=brand_voice,
            target_audience=target_audience,
            hashtag_preferences=default_tags,
        )
        sched = spec.get("scheduled_time")
        return generate_fallback_posts(
            pseudo_auto,
            count=1,
            platform_override=plat,
            scheduled_times=[sched] if sched is not None else None,
        )[0]

    if config is None and client is None:
        results = [_fallback_for_slot(i, spec) for i, spec in enumerate(slot_specs)]
        if all("scheduled_time" not in s or s["scheduled_time"] is None for s in slot_specs):
            for r in results:
                r["scheduled_time"] = None
        return results, 0.0

    unique_platforms = list(
        dict.fromkeys(str(s.get("platform") or "instagram").lower().strip() for s in slot_specs)
    )
    platform_rules = "\n".join(
        f"- {p}: {PLATFORM_COPY_GUIDANCE.get(p, f'Write a native {p} post with hook, CTA, and hashtags.')}"
        for p in unique_platforms
    )
    slots_outline = "\n".join(
        f"{idx + 1}. platform={str(s.get('platform') or 'instagram').lower().strip()}"
        + (f", label={s['day_label']}" if s.get("day_label") else "")
        for idx, s in enumerate(slot_specs)
    )

    system_prompt = (
        "You are an expert social media strategist and brand copywriter. "
        "Generate complete, realistic, platform-native social media posts matching the ordered slots. "
        "Use Brand Voice as internal writing style guidance only—never paste or echo the brand voice "
        "description into any caption. Write complete, untruncated headlines, multi-paragraph captions, "
        "CTAs, relevant hashtags, and detailed visual_prompt descriptions. "
        "Respond ONLY with a valid JSON array matching the exact slot count and order. "
        "Each JSON object must contain: platform (string), headline (string or null), content (string), "
        "hashtags (array of strings), call_to_action (string), visual_prompt (string)."
    )
    user_prompt = (
        f"Brand Name: {brand_name}\n"
        f"Content Focus / Category: {content_type}\n"
        f"Brand Voice / Tone: {brand_voice}\n"
        f"Target Audience: {target_audience}\n"
        f"Preferred Hashtags: {', '.join(default_tags)}\n\n"
        f"Platform Style Rules:\n{platform_rules}\n\n"
        f"Ordered Slots ({len(slot_specs)} total):\n{slots_outline}\n\n"
        f"Return a JSON array with exactly {len(slot_specs)} distinct posts in this exact order."
    )

    t0 = time.perf_counter()
    results: List[Dict[str, Any]] = []
    try:
        if client is not None:
            active_client = client
            model = os.getenv("NVIDIA_MODEL", DEFAULT_AI_MODEL).strip() or DEFAULT_AI_MODEL
        else:
            assert config is not None
            api_key, base_url, model = config
            active_client = get_shared_async_openai_client(api_key, base_url)

        completion = await active_client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=min(3600, max(1600, len(slot_specs) * 520)),
        )
        ai_ms = (time.perf_counter() - t0) * 1000.0
        response_text = completion.choices[0].message.content or ""
        cleaned = _strip_json_markdown_fences(response_text)
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and "posts" in parsed:
            parsed = parsed["posts"]
        if not isinstance(parsed, list) or not parsed:
            raise ValueError("Expected non-empty JSON array of posts")

        logger.info(
            "Batch AI post generation completed: slots=%d model=%s ai_ms=%.1f",
            len(slot_specs),
            model,
            ai_ms,
        )

        for idx, spec in enumerate(slot_specs):
            plat = str(spec.get("platform") or "instagram").lower().strip()
            sched = spec.get("scheduled_time")
            if idx < len(parsed) and isinstance(parsed[idx], dict):
                normalized = _normalize_ai_post_item(
                    item=parsed[idx],
                    brand_name=brand_name,
                    platform=plat,
                    brand_voice=brand_voice,
                    default_hashtags=default_tags,
                    scheduled_at=sched,
                )
                if normalized["content"]:
                    results.append(normalized)
                    continue
            fb_item = _fallback_for_slot(idx, spec)
            if sched is None:
                fb_item["scheduled_time"] = None
            results.append(fb_item)
    except Exception as exc:
        ai_ms = (time.perf_counter() - t0) * 1000.0
        logger.warning(
            "Batch Nemotron post generation failed after %.1fms (%s); using deterministic generator.",
            ai_ms,
            exc,
        )
        results = [_fallback_for_slot(i, spec) for i, spec in enumerate(slot_specs)]
        if all("scheduled_time" not in s or s["scheduled_time"] is None for s in slot_specs):
            for r in results:
                r["scheduled_time"] = None

    if attach_images and db is not None:
        for post_dict in results:
            img_res = await image_generation_service.generate_for_post(
                db,
                brand_name=brand_name,
                platform=post_dict["platform"],
                topic=str(post_dict.get("headline") or post_dict.get("content", "")[:120]),
                brand_voice=brand_voice,
                strategy_id=strategy_id,
            )
            post_dict["image_metadata"] = img_res.to_metadata()
            if img_res.status == "generated" and (img_res.public_https_url or img_res.preview_url):
                post_dict["media_urls"] = [img_res.public_https_url or img_res.preview_url]

    return results, round(ai_ms, 1)


async def generate_posts_with_ai(
    automation: Automation,
    count: int = 1,
    platform_override: Optional[str] = None,
    scheduled_times: Optional[List[datetime]] = None,
    db: Optional[Session] = None,
    attach_images: bool = False,
) -> List[Dict[str, Any]]:
    """
    Generates platform-specific posts via NVIDIA Nemotron; falls back to deterministic generator
    when API key is unset or upstream fails.
    Optionally invokes configurable ImageGenerationService when attach_images=True and db is provided.
    """
    platform = (platform_override or automation.platform or "linkedin").lower().strip()
    config = get_ai_provider_config()

    if config is None:
        results = generate_fallback_posts(
            automation,
            count=count,
            platform_override=platform,
            scheduled_times=scheduled_times,
        )
    else:
        api_key, base_url, model = config
        system_prompt = (
            "You are an expert social media strategist and brand copywriter. "
            "Generate realistic, engaging social media posts aligned with the brand tone and platform format. "
            "Use the Brand Voice as internal writing style guidance only—never paste or echo the brand voice "
            "description into the caption. Write complete, untruncated headlines and natural, platform-native captions and CTAs. "
            "Respond ONLY with a valid JSON array of post objects containing: "
            "headline (string or null), content (string), hashtags (array of strings), "
            "call_to_action (string), visual_prompt (string describing a suitable brand-consistent image)."
        )

        platform_guidance = PLATFORM_COPY_GUIDANCE.get(
            platform,
            f"Write a native {platform} post with a tailored hook, CTA, and hashtags.",
        )

        user_prompt = (
            f"Brand Name: {automation.brand_name}\n"
            f"Platform: {platform}\n"
            f"Platform Style Guidance: {platform_guidance}\n"
            f"Content Focus / Category: {automation.content_type}\n"
            f"Brand Voice / Tone: {automation.brand_voice}\n"
            f"Target Audience: {automation.target_audience}\n"
            f"Preferred Hashtags: {', '.join(automation.hashtag_preferences or [])}\n"
            f"Count: {count}\n\n"
            f"Generate {count} distinct ready-to-review posts as a JSON array."
        )

        t0 = time.perf_counter()
        try:
            client = get_shared_async_openai_client(api_key, base_url)
            completion = await client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.7,
                max_tokens=1800,
            )
            ai_ms = (time.perf_counter() - t0) * 1000.0
            logger.info(
                "AI post generation completed: platform=%s count=%d model=%s ai_ms=%.1f",
                platform,
                count,
                model,
                ai_ms,
            )
            response_text = completion.choices[0].message.content or ""
            cleaned = _strip_json_markdown_fences(response_text)

            parsed = json.loads(cleaned)
            if isinstance(parsed, dict) and "posts" in parsed:
                parsed = parsed["posts"]

            if not isinstance(parsed, list) or not parsed:
                raise ValueError("Expected non-empty JSON array of posts")

            now = datetime.now(timezone.utc)
            results = []
            default_tags = list(automation.hashtag_preferences or ["#PersonalBranding", "#Growth"])
            for i, item in enumerate(parsed[:count]):
                scheduled_at = (
                    scheduled_times[i]
                    if scheduled_times and i < len(scheduled_times)
                    else now + timedelta(days=i + 1, hours=2)
                )
                results.append(
                    _normalize_ai_post_item(
                        item=item if isinstance(item, dict) else {},
                        brand_name=automation.brand_name,
                        platform=platform,
                        brand_voice=automation.brand_voice,
                        default_hashtags=default_tags,
                        scheduled_at=scheduled_at,
                    )
                )
        except Exception as exc:
            ai_ms = (time.perf_counter() - t0) * 1000.0
            logger.warning(
                "Nemotron post generation failed after %.1fms (%s); using deterministic generator.",
                ai_ms,
                exc,
            )
            results = generate_fallback_posts(
                automation,
                count=count,
                platform_override=platform,
                scheduled_times=scheduled_times,
            )

    if attach_images and db is not None:
        for post_dict in results:
            img_res = await image_generation_service.generate_for_post(
                db,
                brand_name=automation.brand_name,
                platform=platform,
                topic=str(post_dict.get("headline") or post_dict.get("content", "")[:120]),
                brand_voice=automation.brand_voice,
                strategy_id=getattr(automation, "strategy_id", None),
            )
            post_dict["image_metadata"] = img_res.to_metadata()
            if img_res.status == "generated" and (img_res.public_https_url or img_res.preview_url):
                post_dict["media_urls"] = [img_res.public_https_url or img_res.preview_url]

    return results


async def stream_chat_completion(
    messages: List[Dict[str, str]],
    *,
    temperature: float = 0.6,
    max_tokens: int = 1400,
    timeout_seconds: Optional[float] = None,
    client: Optional[Any] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """
    Streams conversational chat deltas asynchronously from NVIDIA NIM.
    Yields dicts:
      {"type": "delta", "text": "..."}
      {"type": "done", "text": "...", "ai_ms": float, "first_token_ms": float}
    """
    config = get_ai_provider_config()
    if config is None and client is None:
        return

    if client is not None:
        active_client = client
        model = os.getenv("NVIDIA_MODEL", DEFAULT_AI_MODEL).strip() or DEFAULT_AI_MODEL
    else:
        assert config is not None
        api_key, base_url, model = config
        active_client = get_shared_async_openai_client(api_key, base_url, timeout_seconds=timeout_seconds)

    t0 = time.perf_counter()
    first_token_ms: Optional[float] = None
    chunks: List[str] = []

    stream = await active_client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        stream=True,
    )
    async for chunk in stream:
        delta_text = ""
        try:
            choices = getattr(chunk, "choices", None) or []
            if choices:
                delta = getattr(choices[0], "delta", None)
                delta_text = getattr(delta, "content", None) or ""
        except Exception:
            delta_text = ""
        if delta_text:
            if first_token_ms is None:
                first_token_ms = (time.perf_counter() - t0) * 1000.0
            chunks.append(delta_text)
            yield {"type": "delta", "text": delta_text}

    total_ms = (time.perf_counter() - t0) * 1000.0
    logger.info(
        "AI streaming completion finished: model=%s chars=%d first_token_ms=%.1f ai_ms=%.1f",
        model,
        sum(len(c) for c in chunks),
        first_token_ms or total_ms,
        total_ms,
    )
    yield {
        "type": "done",
        "text": "".join(chunks),
        "ai_ms": round(total_ms, 1),
        "first_token_ms": round(first_token_ms or total_ms, 1),
    }


async def generate_chat_completion(
    messages: List[Dict[str, str]],
    *,
    temperature: float = 0.6,
    max_tokens: int = 1400,
    timeout_seconds: Optional[float] = None,
    client: Optional[Any] = None,
) -> Tuple[str, float]:
    """
    Non-streaming async helper sharing the exact same pooled client and timeout as
    streaming chat completions. Returns (full_text, ai_duration_ms).
    """
    config = get_ai_provider_config()
    if config is None and client is None:
        return "", 0.0

    if client is not None:
        active_client = client
        model = os.getenv("NVIDIA_MODEL", DEFAULT_AI_MODEL).strip() or DEFAULT_AI_MODEL
    else:
        assert config is not None
        api_key, base_url, model = config
        active_client = get_shared_async_openai_client(api_key, base_url, timeout_seconds=timeout_seconds)

    t0 = time.perf_counter()
    completion = await active_client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
    total_ms = (time.perf_counter() - t0) * 1000.0
    text = (completion.choices[0].message.content or "").strip()
    logger.info("AI completion finished: model=%s chars=%d ai_ms=%.1f", model, len(text), total_ms)
    return text, round(total_ms, 1)


async def improve_post_content(
    *,
    brand_name: str,
    platform: str,
    headline: Optional[str],
    content: str,
    hashtags: Optional[List[str]] = None,
    call_to_action: Optional[str] = None,
    focus: str = "all",
    brand_voice: str = "Professional & Authoritative",
    custom_instruction: Optional[str] = None,
    client: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Improves a post's headline, caption, hashtags, and CTA for grammar, clarity,
    engagement, and brand voice using the configured LLM, with a safe deterministic fallback.
    """
    clean_hashtags = _normalize_hashtags(hashtags or [], [])
    focus_key = (focus or "all").strip().lower()
    focus_guidance = {
        "grammar": "Fix grammar, spelling, punctuation, and sentence flow while preserving the core message.",
        "clarity": "Make the post sharper, easier to scan, and more concise without losing key value.",
        "engagement": "Strengthen the opening hook, readability, and call-to-action to boost engagement.",
        "brand_voice": f"Align tone and vocabulary with the brand voice: {brand_voice}.",
        "all": f"Improve grammar, clarity, engagement hook, CTA, and alignment with brand voice ({brand_voice}).",
    }.get(focus_key, f"Improve grammar, clarity, engagement, and brand voice ({brand_voice}).")

    extra_note = f"\nAdditional user instruction: {custom_instruction.strip()}" if custom_instruction and custom_instruction.strip() else ""
    messages = [
        {
            "role": "system",
            "content": (
                "You are an expert social media editor. Return ONLY valid JSON with keys: "
                '"headline" (string or null), "content" (string), "hashtags" (array of #strings), '
                '"call_to_action" (string or null), "summary" (short 1-sentence explanation of improvements).'
            ),
        },
        {
            "role": "user",
            "content": (
                f"Brand: {brand_name}\n"
                f"Platform: {platform}\n"
                f"Goal: {focus_guidance}{extra_note}\n\n"
                f"Current Headline: {headline or ''}\n"
                f"Current Caption:\n{content}\n\n"
                f"Current CTA: {call_to_action or ''}\n"
                f"Current Hashtags: {', '.join(clean_hashtags)}\n"
            ),
        },
    ]

    try:
        raw_text, _ = await generate_chat_completion(
            messages,
            temperature=0.5,
            max_tokens=900,
            client=client,
        )
        if raw_text:
            parsed = json.loads(_strip_json_markdown_fences(raw_text))
            if isinstance(parsed, dict) and str(parsed.get("content") or "").strip():
                improved_content = str(parsed["content"]).strip()
                improved_headline = (
                    str(parsed["headline"]).strip()
                    if parsed.get("headline") is not None and str(parsed["headline"]).strip()
                    else headline
                )
                improved_cta = (
                    str(parsed["call_to_action"]).strip()
                    if parsed.get("call_to_action") is not None and str(parsed["call_to_action"]).strip()
                    else call_to_action
                )
                improved_tags = _normalize_hashtags(parsed.get("hashtags"), clean_hashtags)
                summary = str(parsed.get("summary") or "Improved grammar, clarity, and engagement.").strip()
                return {
                    "headline": improved_headline,
                    "content": improved_content,
                    "hashtags": improved_tags,
                    "call_to_action": improved_cta,
                    "summary": summary,
                    "used_ai": True,
                }
    except Exception as exc:
        logger.warning("AI post improvement fell back to deterministic polish: %s", exc)

    # Deterministic fallback when AI provider is unconfigured or unavailable
    polished_content = re.sub(r"[ \t]+", " ", (content or "").strip())
    polished_content = re.sub(r"\n{3,}", "\n\n", polished_content)
    polished_headline = headline.strip() if isinstance(headline, str) and headline.strip() else None
    polished_cta = call_to_action.strip() if isinstance(call_to_action, str) and call_to_action.strip() else None
    return {
        "headline": polished_headline,
        "content": polished_content,
        "hashtags": clean_hashtags,
        "call_to_action": polished_cta,
        "summary": "Cleaned formatting and normalized hashtags (AI provider unavailable; original voice preserved).",
        "used_ai": False,
    }
