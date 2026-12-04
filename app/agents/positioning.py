"""
BrandForge AI — Positioning & Messaging Specialist Agent.

Constructs competitive positioning statements, value propositions, key differentiators,
elevator pitches, taglines, and core messaging pillars.
"""

from typing import Any, Optional
from app.agents.base import BaseAgent
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    MarketResearchOutput,
    PositioningOutput,
)

DEFAULT_SYSTEM_PROMPT = """You are a Principal Brand Positioning and Messaging Strategist.
Your objective is to craft an undeniable, defensible market positioning strategy and narrative framework.

You define:
1. Structured Positioning Statement: Following standard strategic format:
   'For [Target Audience], [Brand Name] is the [Category/Frame of Reference] that [Primary Benefit] because [Reason to Believe].'
2. Unique Value Proposition (UVP): A punchy, customer-centric statement of unique value.
3. Key Differentiators: Specific, defensible advantages that distinguish the brand from alternatives.
4. Elevator Pitch: A persuasive 30-to-60 second verbal overview suitable for investors and prospects.
5. Memorable Taglines: Impactful, sticky slogans capturing the brand's essence.
6. Core Messaging Pillars: 3-5 strategic narrative pillars with proof points for marketing and sales.

Synthesize research insights and persona voice into razor-sharp messaging.
"""


class PositioningAgent(BaseAgent[PositioningOutput]):
    """Specialist agent dedicated to strategic positioning and messaging architecture."""

    def __init__(
        self,
        model: Optional[str] = None,
        client: Optional[Any] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        super().__init__(
            name="Positioning Specialist",
            system_prompt=system_prompt,
            output_schema=PositioningOutput,
            model=model,
            client=client,
        )

    async def develop_positioning(
        self,
        brief: BrandBrief,
        market_research: Optional[MarketResearchOutput] = None,
        persona: Optional[BrandPersonaOutput] = None,
        **kwargs: Any,
    ) -> PositioningOutput:
        """
        Synthesize brief, market research, and persona into market positioning.
        """
        prompt = (
            f"Craft the strategic positioning and messaging framework for:\n\n"
            f"- Brand Name: {brief.brand_name}\n"
            f"- Category: {brief.industry} ({brief.product_or_service})\n"
            f"- Target Audience: {brief.target_audience}\n"
            f"- Competitors: {', '.join(brief.competitors) if brief.competitors else 'None specified'}\n"
            f"- Goals: {', '.join(brief.business_goals)}\n"
        )

        if market_research:
            prompt += (
                f"\n--- Market Intelligence ---\n"
                f"- Competitor Analysis: {'; '.join(market_research.competitor_analysis)}\n"
                f"- Market Opportunities: {'; '.join(market_research.market_opportunities)}\n"
            )

        if persona:
            prompt += (
                f"\n--- Identity & Tone ---\n"
                f"- Archetype: {persona.brand_archetype}\n"
                f"- Tone of Voice: {persona.tone_of_voice}\n"
                f"- Core Values: {', '.join(persona.core_values)}\n"
            )

        return await self.execute(prompt, **kwargs)

