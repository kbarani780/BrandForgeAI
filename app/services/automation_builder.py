"""
BrandForge AI — Automation Workflow Builder.

Converts a synthesized BrandStrategy into 6 persistent, configurable
social media automation workflows.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Automation, BrandStrategy
from app.services.linkedin_oauth import is_linkedin_manual_mode

logger = logging.getLogger(__name__)


def extract_strategy_metadata(strategy: BrandStrategy) -> Dict[str, Any]:
    """
    Extracts brand voice, hashtags, and audience cues from the strategy report.
    """
    report = strategy.strategy_report or {}
    persona = report.get("brand_persona") or {}
    positioning = report.get("positioning") or {}

    # Extract tone of voice
    tone = persona.get("tone_of_voice")
    if isinstance(tone, list):
        voice_desc = ", ".join(str(t) for t in tone)
    elif isinstance(tone, str) and tone.strip():
        voice_desc = tone.strip()
    else:
        voice_desc = "Professional, Authoritative & Insightful"

    # Clean hashtag candidates
    brand_tag = f"#{strategy.brand_name.replace(' ', '').replace('-', '')}"
    industry_tag = f"#{strategy.industry.replace(' ', '').replace('-', '')}"
    base_hashtags = [brand_tag, industry_tag, "#PersonalBranding", "#Leadership", "#Growth"]

    return {
        "voice": voice_desc,
        "audience": strategy.target_audience,
        "hashtags": base_hashtags,
        "industry": strategy.industry,
    }


def build_automations_from_strategy(
    strategy: BrandStrategy,
    db: Session,
) -> List[Automation]:
    """
    Builds and persists the 6 standard BrandForge AI automations for a given strategy.
    Idempotent: if automations already exist for this strategy, returns them.
    """
    # Check if automations already exist for this strategy
    existing_stmt = select(Automation).where(Automation.strategy_id == strategy.id)
    existing_automations = list(db.execute(existing_stmt).scalars().all())

    if existing_automations and len(existing_automations) >= 6:
        logger.info(
            "Found %d existing automations for strategy %s; returning existing records.",
            len(existing_automations),
            strategy.id,
        )
        return existing_automations

    meta = extract_strategy_metadata(strategy)
    now = datetime.now(timezone.utc)
    tomorrow = now + timedelta(days=1)

    # Define the 6 core workflows
    linkedin_manual = is_linkedin_manual_mode()
    specs = [
        {
            "name": f"{strategy.brand_name} LinkedIn Thought Leadership",
            "platform": "linkedin",
            "description": (
                "Autonomous generation of in-depth LinkedIn articles, frameworks, and perspective posts (Manual Copy & Post publishing)."
                if linkedin_manual
                else "Autonomous generation and publishing of in-depth LinkedIn articles, frameworks, and perspective posts."
            ),
            "frequency": "weekly",
            "preferred_days": ["Tuesday", "Thursday", "Saturday"],
            "preferred_time": "08:30",
            "timezone": "UTC",
            "content_type": "Thought Leadership & Industry Insights",
            "brand_voice": meta["voice"],
            "target_audience": meta["audience"],
            "hashtag_preferences": meta["hashtags"] + ["#LinkedInTopVoices", "#Innovation"],
            "approval_required": True,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=8, minute=30, second=0, microsecond=0),
        },
        {
            "name": f"{strategy.brand_name} Instagram Visual Authority",
            "platform": "instagram",
            "description": "Visual carousel concepts, punchy caption hooks, and micro-lesson breakdowns tailored for Instagram audiences.",
            "frequency": "weekly",
            "preferred_days": ["Monday", "Wednesday", "Friday", "Sunday"],
            "preferred_time": "12:00",
            "timezone": "UTC",
            "content_type": "Visual Carousels & Micro-Lessons",
            "brand_voice": f"{meta['voice']} (Visual & Punchy)",
            "target_audience": meta["audience"],
            "hashtag_preferences": meta["hashtags"] + ["#ContentCreator", "#LearnEveryday"],
            "approval_required": True,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=12, minute=0, second=0, microsecond=0),
        },
        {
            "name": f"{strategy.brand_name} Facebook Community Growth",
            "platform": "facebook",
            "description": "Interactive questions, value-packed community essays, and case studies driving engagement.",
            "frequency": "weekly",
            "preferred_days": ["Tuesday", "Friday"],
            "preferred_time": "17:30",
            "timezone": "UTC",
            "content_type": "Community Discussions & Case Studies",
            "brand_voice": f"{meta['voice']} (Conversational & Warm)",
            "target_audience": meta["audience"],
            "hashtag_preferences": meta["hashtags"][:3],
            "approval_required": True,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=17, minute=30, second=0, microsecond=0),
        },
        {
            "name": f"{strategy.brand_name} Daily Content Generator",
            "platform": "multi-platform",
            "description": "Autonomous multi-format content engine generating daily drafts across platforms into your review queue.",
            "frequency": "daily",
            "preferred_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
            "preferred_time": "06:00",
            "timezone": "UTC",
            "content_type": "Omnichannel Daily Drafting",
            "brand_voice": meta["voice"],
            "target_audience": meta["audience"],
            "hashtag_preferences": meta["hashtags"],
            "approval_required": True,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=6, minute=0, second=0, microsecond=0),
        },
        {
            "name": f"{strategy.brand_name} Editorial Approval Workflow",
            "platform": "approval",
            "description": "Verifies drafted posts against brand guidelines, checks quality, and flags content for 1-click human sign-off.",
            "frequency": "daily",
            "preferred_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
            "preferred_time": "18:00",
            "timezone": "UTC",
            "content_type": "Quality Review & Policy Guardrails",
            "brand_voice": "Editorial & Objective",
            "target_audience": "Internal Content Team",
            "hashtag_preferences": [],
            "approval_required": False,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=18, minute=0, second=0, microsecond=0),
        },
        {
            "name": f"{strategy.brand_name} Weekly Content Planning",
            "platform": "planning",
            "description": "Weekly macro-planning engine generating content pillars, upcoming themes, and scheduling slots for the next 7 days.",
            "frequency": "weekly",
            "preferred_days": ["Sunday"],
            "preferred_time": "20:00",
            "timezone": "UTC",
            "content_type": "Content Pillar & Theme Planning",
            "brand_voice": "Strategic & Visionary",
            "target_audience": meta["audience"],
            "hashtag_preferences": meta["hashtags"],
            "approval_required": False,
            "start_date": tomorrow,
            "next_execution_at": tomorrow.replace(hour=20, minute=0, second=0, microsecond=0),
        },
    ]

    existing_names = {a.name for a in existing_automations}
    created_automations: List[Automation] = list(existing_automations)

    for spec in specs:
        if spec["name"] in existing_names:
            continue

        auto = Automation(
            strategy_id=strategy.id,
            brand_name=strategy.brand_name,
            name=spec["name"],
            platform=spec["platform"],
            description=spec["description"],
            status="active",
            frequency=spec["frequency"],
            preferred_days=spec["preferred_days"],
            preferred_time=spec["preferred_time"],
            timezone=spec["timezone"],
            content_type=spec["content_type"],
            brand_voice=spec["brand_voice"],
            target_audience=spec["target_audience"],
            content_language="English",
            hashtag_preferences=spec["hashtag_preferences"],
            approval_required=spec["approval_required"],
            start_date=spec["start_date"],
            next_execution_at=spec["next_execution_at"],
        )
        db.add(auto)
        created_automations.append(auto)

    db.commit()
    for auto in created_automations:
        db.refresh(auto)

    logger.info("Created %d automations for strategy %s", len(created_automations), strategy.id)
    return created_automations

