"""
BrandForge AI — Critic & Quality Review Specialist Agent.

Performs rigorous brand strategy critique, scoring consistency, differentiation,
and market readiness, and providing actionable optimization recommendations.
"""

from typing import Any, Optional
from app.agents.base import BaseAgent
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    CriticOutput,
    MarketResearchOutput,
    PositioningOutput,
)

DEFAULT_SYSTEM_PROMPT = """You are a Veteran Brand Strategy Director and Executive Auditor.
Your objective is to provide a rigorous, objective critique of the entire proposed brand strategy.

You evaluate:
1. Alignment: Does the strategy faithfully serve the original brief and business goals?
2. Defensibility: Are the differentiators truly distinctive or generic industry boilerplate?
3. Resonance: Will the persona and tone appeal directly to the target audience?
4. Coherence: Do the market research, persona, and positioning tell a single, unified story?

Scoring Guidelines:
- overall_score: Float between 0.0 and 10.0.
  - 8.5 to 10.0: World-class, differentiated, and market-ready.
  - 7.0 to 8.4: Strong with minor areas for refinement.
  - Under 7.0: Weak, generic, or has major inconsistencies.
- approved: True if overall_score >= 7.5, False otherwise.
- strengths: Specific standout aspects of the strategy.
- weaknesses: Clear gaps, clichés, or unaddressed risks.
- recommendations: Actionable, step-by-step enhancements.
"""


class CriticAgent(BaseAgent[CriticOutput]):
    """Specialist agent dedicated to auditing and quality-reviewing brand strategies."""

    def __init__(
        self,
        model: Optional[str] = None,
        client: Optional[Any] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        super().__init__(
            name="Critic & Quality Reviewer",
            system_prompt=system_prompt,
            output_schema=CriticOutput,
            model=model,
            client=client,
        )

    async def review_strategy(
        self,
        brief: BrandBrief,
        market_research: Optional[MarketResearchOutput] = None,
        persona: Optional[BrandPersonaOutput] = None,
        positioning: Optional[PositioningOutput] = None,
        **kwargs: Any,
    ) -> CriticOutput:
        """
        Evaluate and score the complete or partial brand strategy deliverables.
        """
        prompt = (
            f"Audit the following brand strategy deliverables against the original brief:\n\n"
            f"=== ORIGINAL BRIEF ===\n"
            f"- Brand Name: {brief.brand_name}\n"
            f"- Industry: {brief.industry}\n"
            f"- Offering: {brief.product_or_service}\n"
            f"- Target Audience: {brief.target_audience}\n"
            f"- Business Goals: {', '.join(brief.business_goals)}\n\n"
        )

        if market_research:
            prompt += (
                f"=== MARKET RESEARCH ===\n"
                f"- Overview: {market_research.market_overview}\n"
                f"- Opportunities: {'; '.join(market_research.market_opportunities)}\n"
                f"- Challenges: {'; '.join(market_research.market_challenges)}\n\n"
            )

        if persona:
            prompt += (
                f"=== BRAND PERSONA ===\n"
                f"- Mission: {persona.mission}\n"
                f"- Archetype: {persona.brand_archetype}\n"
                f"- Tone: {persona.tone_of_voice}\n"
                f"- Core Values: {', '.join(persona.core_values)}\n\n"
            )

        if positioning:
            prompt += (
                f"=== POSITIONING & MESSAGING ===\n"
                f"- UVP: {positioning.unique_value_proposition}\n"
                f"- Positioning Statement: {positioning.positioning_statement}\n"
                f"- Differentiators: {'; '.join(positioning.key_differentiators)}\n"
                f"- Taglines: {'; '.join(positioning.taglines)}\n"
            )

        return await self.execute(prompt, **kwargs)

