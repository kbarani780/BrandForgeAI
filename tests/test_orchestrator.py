"""
BrandForge AI — Unit Tests for Multi-Agent Orchestrator.

Verifies:
- End-to-end orchestration pipeline execution.
- Correct context passing across sequential specialist agents.
- Comprehensive BrandStrategyReport assembly.
- All orchestration tests run with injected mock agents (zero network requests).
"""

from unittest.mock import AsyncMock
import pytest

from app.agents import (
    BrandPersonaAgent,
    BrandStrategyOrchestrator,
    CriticAgent,
    MarketResearchAgent,
    PositioningAgent,
)
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    BrandStrategyReport,
    CriticOutput,
    MarketResearchOutput,
    PositioningOutput,
)


@pytest.fixture
def sample_brief():
    return BrandBrief(
        brand_name="NovaPeak",
        industry="Enterprise SaaS",
        product_or_service="Autonomous AI DevOps Agent",
        target_audience="Site Reliability Engineers and VP of Infrastructure",
        geographic_market="Global",
        business_goals=["Accelerate incident response by 80%", "Reach $5M ARR"],
        competitors=["Datadog", "PagerDuty"],
        additional_context="Focus on enterprise-grade security and SOC2 compliance.",
    )


@pytest.mark.asyncio
async def test_orchestrator_pipeline_flow(sample_brief):
    mock_research = MarketResearchOutput(
        market_overview="DevOps automation market surging.",
        target_audience_insights=["SREs face severe alert fatigue."],
        competitor_analysis=["Incumbents alert but don't resolve."],
        market_opportunities=["Autonomous remediation."],
        market_challenges=["Enterprise trust in automated changes."],
        assumptions_and_limitations=["Assumes standard Kubernetes environments."],
    )

    mock_persona = BrandPersonaOutput(
        mission="Eliminate production downtime with autonomous intelligence.",
        vision="Self-healing cloud infrastructure for every company.",
        core_values=["Rock-Solid Reliability", "Radical Transparency", "Velocity"],
        brand_personality=["Vigilant", "Calm", "Technically Brilliant"],
        brand_archetype="The Guardian",
        tone_of_voice="Precise, composed, and authoritative",
        voice_guidelines=["Never use hyperbole", "Lead with concrete SLA metrics"],
    )

    mock_positioning = PositioningOutput(
        positioning_statement="For modern SRE teams, NovaPeak is the autonomous agent that heals outages before they impact users.",
        unique_value_proposition="Zero-touch incident remediation in under 30 seconds.",
        key_differentiators=["Autonomous root-cause healing", "SOC2 Type II verified"],
        elevator_pitch="NovaPeak replaces manual incident triage with an autonomous AI engineer.",
        taglines=["Keep Infrastructure Flowing.", "Autonomous Reliability."],
        messaging_pillars=["Instant Resolution", "Enterprise Trust", "Alert Peace"],
    )

    mock_critic = CriticOutput(
        overall_score=9.3,
        strengths=["Tight alignment with SRE pain points", "Clear guardian archetype"],
        weaknesses=["Need more detail on change-management audit logs"],
        recommendations=["Highlight auditability in pitch"],
        approved=True,
    )

    mock_research_agent = MarketResearchAgent()
    mock_research_agent.analyze = AsyncMock(return_value=mock_research)

    mock_persona_agent = BrandPersonaAgent()
    mock_persona_agent.craft_persona = AsyncMock(return_value=mock_persona)

    mock_positioning_agent = PositioningAgent()
    mock_positioning_agent.develop_positioning = AsyncMock(return_value=mock_positioning)

    mock_critic_agent = CriticAgent()
    mock_critic_agent.review_strategy = AsyncMock(return_value=mock_critic)

    orchestrator = BrandStrategyOrchestrator(
        market_research_agent=mock_research_agent,
        brand_persona_agent=mock_persona_agent,
        positioning_agent=mock_positioning_agent,
        critic_agent=mock_critic_agent,
    )

    report = await orchestrator.generate_strategy(sample_brief)

    assert isinstance(report, BrandStrategyReport)
    assert report.original_brief.brand_name == "NovaPeak"
    assert report.market_research.market_overview == mock_research.market_overview
    assert report.brand_persona.brand_archetype == "The Guardian"
    assert report.positioning.unique_value_proposition == mock_positioning.unique_value_proposition
    assert report.quality_review.overall_score == 9.3
    assert report.quality_review.approved is True

    # Check that agents were called in proper sequence with proper arguments
    mock_research_agent.analyze.assert_awaited_once_with(sample_brief)
    mock_persona_agent.craft_persona.assert_awaited_once_with(sample_brief, market_research=mock_research)
    mock_positioning_agent.develop_positioning.assert_awaited_once_with(
        sample_brief, market_research=mock_research, persona=mock_persona
    )
    mock_critic_agent.review_strategy.assert_awaited_once_with(
        brief=sample_brief,
        market_research=mock_research,
        persona=mock_persona,
        positioning=mock_positioning,
    )

