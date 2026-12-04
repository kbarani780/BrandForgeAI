"""
BrandForge AI — Unit Tests for Pydantic Schemas.
"""

import pytest
from pydantic import ValidationError

from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    BrandStrategyReport,
    CriticOutput,
    MarketResearchOutput,
    PositioningOutput,
)


class TestBrandBriefSchema:
    def test_valid_brand_brief(self):
        brief = BrandBrief(
            brand_name="ForgeCraft",
            industry="Productivity Software",
            product_or_service="AI Task Automator",
            target_audience="Small business owners and freelancers",
            geographic_market="North America and Europe",
            business_goals=["Reach $1M ARR", "Achieve 10k MAU"],
            competitors=["Asana", "Monday.com"],
            additional_context="Focus on high privacy and zero data retention.",
        )
        assert brief.brand_name == "ForgeCraft"
        assert len(brief.business_goals) == 2
        assert brief.competitors == ["Asana", "Monday.com"]
        assert brief.additional_context is not None

    def test_brand_brief_defaults(self):
        brief = BrandBrief(
            brand_name="MinimalBrand",
            industry="Retail",
            product_or_service="Apparel",
            target_audience="Young Adults",
            geographic_market="Global",
            business_goals=["Brand awareness"],
        )
        assert brief.competitors == []
        assert brief.additional_context is None

    def test_missing_required_fields_raises_validation_error(self):
        with pytest.raises(ValidationError):
            BrandBrief(
                brand_name="TestBrand",
                # missing industry, product_or_service, target_audience, geographic_market, business_goals
            )

    def test_blank_string_fields_raise_validation_error(self):
        with pytest.raises(ValidationError):
            BrandBrief(
                brand_name="   ",
                industry="Tech",
                product_or_service="SaaS",
                target_audience="Devs",
                geographic_market="Global",
                business_goals=["Growth"],
            )

    def test_empty_business_goals_raises_validation_error(self):
        with pytest.raises(ValidationError):
            BrandBrief(
                brand_name="ValidName",
                industry="Tech",
                product_or_service="SaaS",
                target_audience="Devs",
                geographic_market="Global",
                business_goals=[],
            )

        with pytest.raises(ValidationError):
            BrandBrief(
                brand_name="ValidName",
                industry="Tech",
                product_or_service="SaaS",
                target_audience="Devs",
                geographic_market="Global",
                business_goals=["   "],
            )


class TestSpecialistSchemas:
    def test_valid_market_research_output(self):
        res = MarketResearchOutput(
            market_overview="Rapidly growing market driven by AI adoption.",
            target_audience_insights=["High willingness to pay for automation."],
            competitor_analysis=["Incumbents are bloated and slow."],
            market_opportunities=["Underserved freelancer segment."],
            market_challenges=["High customer acquisition costs."],
            assumptions_and_limitations=["Assumes stable cloud API pricing."],
        )
        assert "Rapidly growing" in res.market_overview
        assert len(res.target_audience_insights) == 1

    def test_valid_brand_persona_output(self):
        persona = BrandPersonaOutput(
            mission="Empower creators everywhere.",
            vision="A world where every idea finds its voice.",
            core_values=["Integrity", "Simplicity", "Speed"],
            brand_personality=["Innovative", "Approachable", "Bold"],
            brand_archetype="The Creator",
            tone_of_voice="Confident, crisp, and helpful",
            voice_guidelines=["Avoid jargon", "Use active voice"],
        )
        assert persona.brand_archetype == "The Creator"
        assert len(persona.core_values) == 3

    def test_valid_positioning_output(self):
        pos = PositioningOutput(
            positioning_statement="For modern creators, Forge is the platform that streamlines workflow.",
            unique_value_proposition="10x faster brand execution.",
            key_differentiators=["Autonomous agents", "Zero manual prompt tuning"],
            elevator_pitch="We give entrepreneurs a virtual branding team in minutes.",
            taglines=["Forge your identity.", "Branding made effortless."],
            messaging_pillars=["Speed", "Clarity", "Authority"],
        )
        assert len(pos.taglines) == 2
        assert pos.unique_value_proposition.startswith("10x")

    def test_critic_output_validation(self):
        critic = CriticOutput(
            overall_score=8.5,
            strengths=["Clear differentiators", "Actionable tone guidelines"],
            weaknesses=["Competitor moat could be stronger"],
            recommendations=["Add case studies to positioning"],
            approved=True,
        )
        assert critic.overall_score == 8.5
        assert critic.approved is True

    def test_critic_output_score_out_of_bounds_raises_error(self):
        with pytest.raises(ValidationError):
            CriticOutput(
                overall_score=11.0,  # exceeds 10.0
                strengths=["Great"],
                weaknesses=[],
                recommendations=[],
                approved=True,
            )

        with pytest.raises(ValidationError):
            CriticOutput(
                overall_score=-1.0,  # below 0.0
                strengths=["Great"],
                weaknesses=[],
                recommendations=[],
                approved=False,
            )


class TestBrandStrategyReportSchema:
    def test_brand_strategy_report_assembly(self):
        brief = BrandBrief(
            brand_name="TestBrand",
            industry="SaaS",
            product_or_service="Analytics",
            target_audience="CTOs",
            geographic_market="US",
            business_goals=["Scale up"],
        )
        report = BrandStrategyReport(original_brief=brief)
        assert report.original_brief.brand_name == "TestBrand"
        assert report.market_research is None
        assert report.brand_persona is None
        assert report.positioning is None
        assert report.quality_review is None

