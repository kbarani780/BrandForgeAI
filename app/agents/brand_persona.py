"""
BrandForge AI — Brand Persona & Voice Specialist Agent.

Defines the brand's core purpose, values, personality, archetypes, and tone of voice,
synthesizing input from the brand brief and preceding market research findings.
"""

from typing import Any, Optional
from app.agents.base import BaseAgent
from app.schemas.brand import BrandBrief, BrandPersonaOutput, MarketResearchOutput

DEFAULT_SYSTEM_PROMPT = """You are a Master Brand Identity Designer and Voice Architect.
Your objective is to craft an authentic, distinctive, and emotionally resonant brand persona and voice system.

You define:
1. Inspiring Mission: The fundamental reason the brand exists today and who it serves.
2. Compelling Vision: The ambitious, forward-looking world the brand is building.
3. Core Values: Non-negotiable principles that drive the brand's culture and decisions.
4. Brand Personality: Distinctive human characteristics that bring the brand to life.
5. Brand Archetype: The primary Carl Jung archetype (e.g., Creator, Sage, Hero, Rebel, Ruler, Caregiver, Explorer) that anchors the brand narrative.
6. Tone of Voice: The distinctive acoustic and emotional texture of communication across touchpoints.
7. Actionable Voice Guidelines: Concrete do's and don'ts that ensure consistent messaging.

Ensure that the persona reflects customer insights and market opportunities.
"""


class BrandPersonaAgent(BaseAgent[BrandPersonaOutput]):
    """Specialist agent dedicated to brand identity, archetype, and voice."""

    def __init__(
        self,
        model: Optional[str] = None,
        client: Optional[Any] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        super().__init__(
            name="Brand Persona Specialist",
            system_prompt=system_prompt,
            output_schema=BrandPersonaOutput,
            model=model,
            client=client,
        )

    async def craft_persona(
        self,
        brief: BrandBrief,
        market_research: Optional[MarketResearchOutput] = None,
        **kwargs: Any,
    ) -> BrandPersonaOutput:
        """
        Execute persona and voice creation synthesizing the brief and market research.
        """
        prompt = (
            f"Develop the brand persona and voice framework for:\n\n"
            f"- Brand Name: {brief.brand_name}\n"
            f"- Industry: {brief.industry}\n"
            f"- Product/Service: {brief.product_or_service}\n"
            f"- Target Audience: {brief.target_audience}\n"
            f"- Geographic Market: {brief.geographic_market}\n"
            f"- Core Goals: {', '.join(brief.business_goals)}\n"
            f"- Additional Context: {brief.additional_context or 'None provided'}\n\n"
        )

        if market_research:
            prompt += (
                "--- Context from Market Research ---\n"
                f"- Market Overview: {market_research.market_overview}\n"
                f"- Audience Insights: {'; '.join(market_research.target_audience_insights)}\n"
                f"- Opportunities: {'; '.join(market_research.market_opportunities)}\n"
            )

        return await self.execute(prompt, **kwargs)

