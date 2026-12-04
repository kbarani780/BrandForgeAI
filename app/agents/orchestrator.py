"""
BrandForge AI — Brand Strategy Multi-Agent Orchestrator.

Sequentially orchestrates the specialist agents:
1. MarketResearchAgent -> analyzes market, audience, and competitors.
2. BrandPersonaAgent -> defines identity, mission, archetype, and tone of voice.
3. PositioningAgent -> generates positioning statement, UVP, taglines, and messaging pillars.
4. CriticAgent -> audits the complete strategy, computes a quality score, and provides recommendations.
5. Assembles all deliverables into a unified BrandStrategyReport.
"""

import logging
from typing import Any, Optional

from app.agents.brand_persona import BrandPersonaAgent
from app.agents.critic import CriticAgent
from app.agents.market_research import MarketResearchAgent
from app.agents.positioning import PositioningAgent
from app.schemas.brand import BrandBrief, BrandStrategyReport

logger = logging.getLogger(__name__)


class BrandStrategyOrchestrator:
    """
    Coordinates multi-agent collaboration to transform a BrandBrief into a complete BrandStrategyReport.
    """

    def __init__(
        self,
        market_research_agent: Optional[MarketResearchAgent] = None,
        brand_persona_agent: Optional[BrandPersonaAgent] = None,
        positioning_agent: Optional[PositioningAgent] = None,
        critic_agent: Optional[CriticAgent] = None,
        model: Optional[str] = None,
        client: Optional[Any] = None,
    ) -> None:
        """
        Initialize orchestrator with optional agent injection for easy testing and configuration.
        """
        self.market_research_agent = market_research_agent or MarketResearchAgent(
            model=model, client=client
        )
        self.brand_persona_agent = brand_persona_agent or BrandPersonaAgent(
            model=model, client=client
        )
        self.positioning_agent = positioning_agent or PositioningAgent(
            model=model, client=client
        )
        self.critic_agent = critic_agent or CriticAgent(
            model=model, client=client
        )

    async def generate_strategy(self, brief: BrandBrief) -> BrandStrategyReport:
        """
        Execute the complete autonomous strategy generation pipeline.

        :param brief: Validated BrandBrief input.
        :return: Comprehensive, verified BrandStrategyReport.
        """
        logger.info("Initiating brand strategy workflow for: %s", brief.brand_name)

        # Stage 1: Market Research
        logger.info("Stage 1: Running Market Research Specialist...")
        market_research = await self.market_research_agent.analyze(brief)

        # Stage 2: Brand Persona & Voice
        logger.info("Stage 2: Running Brand Persona Specialist...")
        brand_persona = await self.brand_persona_agent.craft_persona(
            brief, market_research=market_research
        )

        # Stage 3: Positioning & Messaging
        logger.info("Stage 3: Running Positioning Specialist...")
        positioning = await self.positioning_agent.develop_positioning(
            brief, market_research=market_research, persona=brand_persona
        )

        # Stage 4: Strategy Review & Quality Audit
        logger.info("Stage 4: Running Critic & Quality Reviewer...")
        quality_review = await self.critic_agent.review_strategy(
            brief=brief,
            market_research=market_research,
            persona=brand_persona,
            positioning=positioning,
        )

        # Stage 5: Final Report Synthesis
        logger.info("Stage 5: Synthesizing final BrandStrategyReport...")
        report = BrandStrategyReport(
            original_brief=brief,
            market_research=market_research,
            brand_persona=brand_persona,
            positioning=positioning,
            quality_review=quality_review,
        )

        logger.info(
            "Brand strategy pipeline completed for '%s'. Score: %.1f/10. Approved: %s",
            brief.brand_name,
            quality_review.overall_score,
            quality_review.approved,
        )

        return report

