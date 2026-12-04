"""
BrandForge AI — Unit Tests for Specialist Agents.

Verifies:
- MarketResearchAgent prompt composition and output parsing.
- BrandPersonaAgent synthesis of brief and research into persona models.
- PositioningAgent construction of positioning and narrative messaging.
- CriticAgent strategy auditing, scoring, and approval evaluations.
- All specialist agents run purely against mocked clients without network calls.
"""

import json
from unittest.mock import AsyncMock, MagicMock
import pytest

from app.agents import (
    BrandPersonaAgent,
    CriticAgent,
    MarketResearchAgent,
    PositioningAgent,
)
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    CriticOutput,
    MarketResearchOutput,
    PositioningOutput,
)


def _make_mock_response(payload: dict):
    mock_message = MagicMock()
    mock_message.content = json.dumps(payload)
    mock_choice = MagicMock()
    mock_choice.message = mock_message
    mock_completion = MagicMock()
    mock_completion.choices = [mock_choice]
    return mock_completion


@pytest.fixture
def sample_brief():
    return BrandBrief(
        brand_name="AuraFlow",
        industry="Health & Wellness",
        product_or_service="Smart Hydration Device",
        target_audience="Endurance athletes and active professionals",
        geographic_market="North America",
        business_goals=["Establish brand category leadership", "Acquire 25k units in Y1"],
        competitors=["HydroFlask", "Larq"],
        additional_context="Focus on sustainability and medical-grade sensors.",
    )


@pytest.mark.asyncio
class TestSpecialistAgents:
    async def test_market_research_agent(self, sample_brief):
        expected_output = {
            "market_overview": "Smart hydration is expanding at 18% CAGR.",
            "target_audience_insights": ["Athletes track biometrics closely", "Need seamless sync with Apple Health"],
            "competitor_analysis": ["Larq dominates UV cleaning", "HydroFlask leads lifestyle aesthetic"],
            "market_opportunities": ["Real-time electrolyte tracking gap"],
            "market_challenges": ["Sensor manufacturing costs"],
            "assumptions_and_limitations": ["Assumes reliable Bluetooth LE connectivity"],
        }

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=_make_mock_response(expected_output)
        )

        agent = MarketResearchAgent(
            model="openai/gpt-4o-mini",
            client=mock_client,
        )

        result = await agent.analyze(sample_brief)

        assert isinstance(result, MarketResearchOutput)
        assert result.market_overview == expected_output["market_overview"]
        assert len(result.target_audience_insights) == 2
        mock_client.chat.completions.create.assert_awaited_once()

    async def test_brand_persona_agent(self, sample_brief):
        research = MarketResearchOutput(
            market_overview="Growing wellness market",
            target_audience_insights=["High performance focus"],
            competitor_analysis=["Incumbents lack smart sensing"],
            market_opportunities=["Smart hydration gap"],
            market_challenges=["Hardware margins"],
            assumptions_and_limitations=["Sufficient sensor supply"],
        )

        expected_persona = {
            "mission": "Empower human performance through precision hydration.",
            "vision": "A world where every athlete operates at biological peak.",
            "core_values": ["Scientific Rigor", "Pure Performance", "Clean Design"],
            "brand_personality": ["Disciplined", "Visionary", "Precise"],
            "brand_archetype": "The Hero",
            "tone_of_voice": "Authoritative, crisp, and motivating",
            "voice_guidelines": ["Lead with metrics", "Avoid flowery hype"],
        }

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=_make_mock_response(expected_persona)
        )

        agent = BrandPersonaAgent(
            model="openai/gpt-4o-mini",
            client=mock_client,
        )

        result = await agent.craft_persona(sample_brief, market_research=research)

        assert isinstance(result, BrandPersonaOutput)
        assert result.brand_archetype == "The Hero"
        assert len(result.core_values) == 3
        mock_client.chat.completions.create.assert_awaited_once()

    async def test_positioning_agent(self, sample_brief):
        expected_pos = {
            "positioning_statement": "For endurance athletes, AuraFlow is the intelligent vessel that optimizes cellular hydration.",
            "unique_value_proposition": "Biometric-calibrated hydration in real time.",
            "key_differentiators": ["Medical sensor array", "Dynamic LED coaching"],
            "elevator_pitch": "AuraFlow turns hydration into a performance metric with medical-grade precision.",
            "taglines": ["Flow at Your Peak.", "Intelligent Hydration."],
            "messaging_pillars": ["Precision Science", "Sustained Endurance", "Zero Guesswork"],
        }

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=_make_mock_response(expected_pos)
        )

        agent = PositioningAgent(
            model="openai/gpt-4o-mini",
            client=mock_client,
        )

        result = await agent.develop_positioning(sample_brief)

        assert isinstance(result, PositioningOutput)
        assert result.unique_value_proposition == expected_pos["unique_value_proposition"]
        assert len(result.taglines) == 2
        mock_client.chat.completions.create.assert_awaited_once()

    async def test_critic_agent(self, sample_brief):
        expected_review = {
            "overall_score": 9.1,
            "strengths": ["Cohesive scientific positioning", "Clear differentiator against Larq"],
            "weaknesses": ["Price sensitivity in non-athlete consumer tiers"],
            "recommendations": ["Clarify battery life in the positioning statement"],
            "approved": True,
        }

        mock_client = MagicMock()
        mock_client.chat.completions.create = AsyncMock(
            return_value=_make_mock_response(expected_review)
        )

        agent = CriticAgent(
            model="openai/gpt-4o-mini",
            client=mock_client,
        )

        result = await agent.review_strategy(sample_brief)

        assert isinstance(result, CriticOutput)
        assert result.overall_score == 9.1
        assert result.approved is True
        assert len(result.strengths) == 2
        mock_client.chat.completions.create.assert_awaited_once()

