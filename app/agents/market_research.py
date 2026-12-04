"""
BrandForge AI — Market Research Specialist Agent.

Analyzes the industry landscape, customer insights, competitor analysis,
opportunities, and industry-specific challenges from a BrandBrief.
"""

from typing import Any, Optional
from app.agents.base import BaseAgent
from app.schemas.brand import BrandBrief, MarketResearchOutput

DEFAULT_SYSTEM_PROMPT = """You are an elite Market Research Strategist and Competitive Intelligence Specialist.
Your objective is to conduct thorough, data-informed market research and competitive analysis based on the provided brand brief.

You analyze:
1. Current industry market dynamics, growth vectors, and macroeconomic/microeconomic trends.
2. Target audience behavior, psychographics, pain points, motivations, and unmet needs.
3. Competitor positioning, moats, market gaps, and vulnerabilities.
4. Strategic market opportunities that the brand can exploit.
5. Market challenges, headwinds, and barriers to entry.
6. Key assumptions and limitations in your research.

Provide substantive, realistic, and highly actionable market intelligence.
"""


class MarketResearchAgent(BaseAgent[MarketResearchOutput]):
    """Specialist agent dedicated to market and competitive research."""

    def __init__(
        self,
        model: Optional[str] = None,
        client: Optional[Any] = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        super().__init__(
            name="Market Research Specialist",
            system_prompt=system_prompt,
            output_schema=MarketResearchOutput,
            model=model,
            client=client,
        )

    async def analyze(self, brief: BrandBrief, **kwargs: Any) -> MarketResearchOutput:
        """
        Execute market research analysis from a validated BrandBrief.
        """
        prompt = (
            f"Analyze the following brand brief and deliver structured market research:\n\n"
            f"- Brand Name: {brief.brand_name}\n"
            f"- Industry: {brief.industry}\n"
            f"- Product/Service: {brief.product_or_service}\n"
            f"- Target Audience: {brief.target_audience}\n"
            f"- Geographic Market: {brief.geographic_market}\n"
            f"- Business Goals: {', '.join(brief.business_goals)}\n"
            f"- Known Competitors: {', '.join(brief.competitors) if brief.competitors else 'None specified'}\n"
            f"- Additional Context: {brief.additional_context or 'None provided'}\n"
        )
        return await self.execute(prompt, **kwargs)

