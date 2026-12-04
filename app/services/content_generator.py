"""
BrandForge AI — Content Generation Engine.

Generates platform-specific social media posts, headlines, captions,
and calls to action aligned with the brand strategy.
"""

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.database.models import Automation

logger = logging.getLogger(__name__)

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"


def generate_fallback_posts(
    automation: Automation,
    count: int = 1,
) -> List[Dict[str, Any]]:
    """
    Generates high quality, realistic fallback posts when Nemotron is unavailable or in offline tests.
    """
    now = datetime.now(timezone.utc)
    posts = []

    platform = (automation.platform or "linkedin").lower()
    brand_name = automation.brand_name
    voice = automation.brand_voice
    audience = automation.target_audience
    hashtags = automation.hashtag_preferences or ["#PersonalBranding", "#Growth"]

    for i in range(count):
        scheduled_at = now + timedelta(days=i + 1, hours=2)

        if platform == "linkedin":
            headline = f"3 Lessons {brand_name} Learned Transforming Strategy into Execution"
            content = (
                f"Most professionals in our industry focus on activity rather than leverage.\n\n"
                f"When building {brand_name}, we realized that consistency without positioning is just noise.\n\n"
                f"Here are 3 core principles we follow:\n"
                f"1. Audience-first alignment: Know who you are serving ({audience}).\n"
                f"2. Clarity over cleverness: Speak directly to the core problem.\n"
                f"3. Systems scale: Build automated workflows so you can focus on high-impact insights.\n\n"
                f"What is the single biggest bottleneck in your current workflow?"
            )
            cta = "Drop your perspective in the comments below."
            media = ["https://images.unsplash.com/photo-1557804506-669a67965ba0?w=800"]

        elif platform == "instagram":
            headline = f"The 4 Pillars of {brand_name}"
            content = (
                f"Stop overcomplicating your strategy. Save this for your next project 📌\n\n"
                f"Here is how {brand_name} delivers real impact for {audience}:\n\n"
                f"👉 Slide 1: Define the core differentiator.\n"
                f"👉 Slide 2: Clarify your target market.\n"
                f"👉 Slide 3: Build repeatable systems.\n"
                f"👉 Slide 4: Measure what truly matters.\n\n"
                f"Double tap if this resonates with your journey! ✨"
            )
            cta = "Save this post and share with someone who needs clarity today."
            media = ["https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=800"]

        elif platform == "facebook":
            headline = f"Community Spotlight: Growing with {brand_name}"
            content = (
                f"Hey everyone! 👋 We wanted to take a moment to reflect on what makes our community of {audience} unique.\n\n"
                f"Building {brand_name} has shown us that true growth happens when we openly share both our wins and our learning moments.\n\n"
                f"We're opening the floor: What is one goal you are committing to this quarter?"
            )
            cta = "Comment below with your #1 priority this month!"
            media = []

        else:
            headline = f"{brand_name} Strategic Insight"
            content = (
                f"A quick reminder for {audience}:\n\n"
                f"The difference between good execution and exceptional leadership comes down to focused discipline.\n\n"
                f"At {brand_name}, we prioritize delivering consistent value and maintaining an authentic voice."
            )
            cta = "Follow along for daily actionable insights."
            media = []

        posts.append({
            "headline": headline,
            "content": content,
            "hashtags": hashtags,
            "call_to_action": cta,
            "media_urls": media,
            "scheduled_time": scheduled_at,
        })

    return posts


async def generate_posts_with_ai(
    automation: Automation,
    count: int = 1,
) -> List[Dict[str, Any]]:
    """
    Attempts to generate platform-specific posts via NVIDIA Nemotron; falls back to deterministic generator on failure.
    """
    api_key = os.getenv("NVIDIA_API_KEY", "").strip() or os.getenv("OPENROUTER_API_KEY", "").strip()
    if not api_key:
        return generate_fallback_posts(automation, count=count)

    base_url = (
        os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
        if os.getenv("NVIDIA_API_KEY", "").strip()
        else os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").strip()
    )
    model = (
        os.getenv("NVIDIA_MODEL", "nvidia/nemotron-4-340b-instruct").strip()
        if os.getenv("NVIDIA_API_KEY", "").strip()
        else os.getenv("OPENROUTER_MODEL", "nvidia/nemotron-4-340b-instruct").strip()
    )

    system_prompt = (
        "You are an expert social media strategist and brand copywriter. "
        "Generate realistic, high-engagement social media posts tailored to the brand guidelines. "
        "Respond ONLY with a valid JSON array of post objects containing: "
        "headline (string or null), content (string), hashtags (array of strings), "
        "call_to_action (string)."
    )

    user_prompt = (
        f"Brand Name: {automation.brand_name}\n"
        f"Platform: {automation.platform}\n"
        f"Content Focus: {automation.content_type}\n"
        f"Brand Voice: {automation.brand_voice}\n"
        f"Target Audience: {automation.target_audience}\n"
        f"Preferred Hashtags: {', '.join(automation.hashtag_preferences or [])}\n"
        f"Count: {count}\n\n"
        f"Generate {count} distinct ready-to-publish posts as a JSON array."
    )

    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        completion = await client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.7,
            max_tokens=1500,
        )
        response_text = completion.choices[0].message.content or ""

        cleaned = response_text.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1].rsplit("```", 1)[0].strip()

        parsed = json.loads(cleaned)
        if isinstance(parsed, dict) and "posts" in parsed:
            parsed = parsed["posts"]

        if not isinstance(parsed, list):
            raise ValueError("Expected JSON array of posts")

        now = datetime.now(timezone.utc)
        results = []
        for i, item in enumerate(parsed):
            scheduled_at = now + timedelta(days=i + 1, hours=2)
            results.append({
                "headline": item.get("headline"),
                "content": item.get("content", ""),
                "hashtags": item.get("hashtags", automation.hashtag_preferences or []),
                "call_to_action": item.get("call_to_action"),
                "media_urls": [],
                "scheduled_time": scheduled_at,
            })
        return results

    except Exception as exc:
        logger.warning(
            "Nemotron post generation failed or offline (%s); using deterministic generator.",
            exc,
        )
        return generate_fallback_posts(automation, count=count)
