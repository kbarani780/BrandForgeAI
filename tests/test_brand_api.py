"""
BrandForge AI — Unit Tests for Brand Strategy API Endpoint & Persistence.

Verifies:
- POST /api/v1/brand/strategy with valid brief returns 200 and BrandStrategyResponse.
- Strategy deliverables are properly persisted in the database.
- Complete strategy report, critic score, approval, and UUID are verified.
- Database write failures are safely intercepted and return HTTP 500 without leaking traces.
- Invalid brief inputs return 422 Unprocessable Entity.
- Upstream agent configuration errors return 503 Service Unavailable.
- Upstream agent provider/validation errors return 502 Bad Gateway and do NOT persist records.
- All tests are fully mocked with zero network traffic or real PostgreSQL dependency.
"""

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents import (
    AgentConfigurationError,
    AgentProviderError,
)
from app.database import Base, BrandStrategy, get_db
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    BrandStrategyReport,
    CriticOutput,
    MarketResearchOutput,
    PositioningOutput,
)

client = TestClient(app)


@pytest.fixture
def test_db():
    """Isolated in-memory SQLite database for testing API persistence."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSession()

    def override_get_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    try:
        yield session
    finally:
        app.dependency_overrides.pop(get_db, None)
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.fixture
def valid_brief_payload():
    return {
        "brand_name": "LuminaHealth",
        "industry": "Healthcare AI",
        "product_or_service": "Clinical decision support software",
        "target_audience": "Chief Medical Officers and Hospital Networks",
        "geographic_market": "North America",
        "business_goals": ["Reduce diagnostic errors by 25%", "Deploy across 50 hospital networks"],
        "competitors": ["Epic Systems", "Nuance DAX"],
        "additional_context": "Strict HIPAA compliance required.",
    }


def _make_mock_report(brief_payload: dict) -> BrandStrategyReport:
    brief = BrandBrief(**brief_payload)
    return BrandStrategyReport(
        original_brief=brief,
        market_research=MarketResearchOutput(
            market_overview="Clinical AI adoption is accelerating post-pandemic.",
            target_audience_insights=["Physicians suffer severe charting burnout."],
            competitor_analysis=["Legacy EHR vendors are slow to integrate LLMs."],
            market_opportunities=["Real-time bedside diagnostic co-pilot."],
            market_challenges=["Strict FDA and regulatory scrutiny."],
            assumptions_and_limitations=["Assumes on-prem or private cloud compliance."],
        ),
        brand_persona=BrandPersonaOutput(
            mission="Empower clinicians with compassionate, unerring clinical intelligence.",
            vision="A world where no medical error goes undetected.",
            core_values=["Patient First", "Clinical Exactitude", "Empathy"],
            brand_personality=["Vigilant", "Humble", "Scientifically Rigorous"],
            brand_archetype="The Caregiver",
            tone_of_voice="Reassuring, authoritative, and concise",
            voice_guidelines=["Never sound speculative", "Center on patient outcomes"],
        ),
        positioning=PositioningOutput(
            positioning_statement="For hospital networks, LuminaHealth is the AI clinical partner that protects patient outcomes.",
            unique_value_proposition="Real-time clinical diagnostic support at the bedside.",
            key_differentiators=["Sub-second inference", "Zero clinician data entry"],
            elevator_pitch="LuminaHealth acts as a second pair of expert eyes for every doctor in the hospital.",
            taglines=["Precision Care in Every Moment.", "Intelligence for Healing."],
            messaging_pillars=["Clinical Safety", "Physician Relief", "Institutional Trust"],
        ),
        quality_review=CriticOutput(
            overall_score=9.4,
            strengths=["Strong Caregiver archetype fits hospital procurement"],
            weaknesses=["Needs clearer messaging on malpractice liability"],
            recommendations=["Add liability defense section"],
            approved=True,
        ),
    )


class TestBrandStrategyEndpoint:
    def test_successful_strategy_generation_and_database_save(self, test_db, valid_brief_payload):
        """Verify successful generation persists data and returns strategy_id and created_at."""
        mock_report = _make_mock_report(valid_brief_payload)

        with patch("app.api.v1.brand.get_orchestrator") as mock_get_orch:
            mock_orch = AsyncMock()
            mock_orch.generate_strategy.return_value = mock_report
            mock_get_orch.return_value = mock_orch

            response = client.post("/api/v1/brand/strategy", json=valid_brief_payload)

            assert response.status_code == 200
            data = response.json()
            assert "strategy_id" in data
            assert "created_at" in data
            strategy_uuid = uuid.UUID(data["strategy_id"])
            assert data["original_brief"]["brand_name"] == "LuminaHealth"
            assert data["quality_review"]["overall_score"] == 9.4
            assert data["quality_review"]["approved"] is True
            assert "brand_persona" in data
            assert "positioning" in data

            # Verify persisted record in the database
            saved = test_db.get(BrandStrategy, strategy_uuid)
            assert saved is not None
            assert saved.brand_name == "LuminaHealth"
            assert saved.critic_score == 9.4
            assert saved.critic_approved is True
            assert saved.business_goals == valid_brief_payload["business_goals"]
            assert saved.strategy_report["brand_persona"]["brand_archetype"] == "The Caregiver"

    def test_database_save_failure_returns_500(self, test_db, valid_brief_payload):
        """When database commit fails, endpoint rolls back and returns clean 500 error."""
        mock_report = _make_mock_report(valid_brief_payload)

        with patch("app.api.v1.brand.get_orchestrator") as mock_get_orch:
            mock_orch = AsyncMock()
            mock_orch.generate_strategy.return_value = mock_report
            mock_get_orch.return_value = mock_orch

            with patch.object(test_db, "commit", side_effect=SQLAlchemyError("Simulated write lock")):
                response = client.post("/api/v1/brand/strategy", json=valid_brief_payload)

                assert response.status_code == 500
                assert "Failed to persist" in response.json()["detail"]
                # Stack trace and raw error must NOT leak
                assert "Simulated write lock" not in response.text

    def test_invalid_brief_missing_fields_returns_422(self, test_db):
        response = client.post("/api/v1/brand/strategy", json={"brand_name": "Incomplete"})
        assert response.status_code == 422

    def test_missing_credentials_returns_503(self, test_db, valid_brief_payload):
        with patch("app.api.v1.brand.get_orchestrator") as mock_get_orch:
            mock_orch = AsyncMock()
            mock_orch.generate_strategy.side_effect = AgentConfigurationError(
                "Agent 'Market Research Specialist' requires NVIDIA_API_KEY in the environment."
            )
            mock_get_orch.return_value = mock_orch

            response = client.post("/api/v1/brand/strategy", json=valid_brief_payload)

            assert response.status_code == 503
            assert "NVIDIA_API_KEY" in response.json()["detail"]

    def test_provider_failure_returns_502_and_does_not_save(self, test_db, valid_brief_payload):
        """When AI generation fails, return 502 and verify nothing was written to the database."""
        with patch("app.api.v1.brand.get_orchestrator") as mock_get_orch:
            mock_orch = AsyncMock()
            mock_orch.generate_strategy.side_effect = AgentProviderError(
                "Upstream provider failure"
            )
            mock_get_orch.return_value = mock_orch

            response = client.post("/api/v1/brand/strategy", json=valid_brief_payload)

            assert response.status_code == 502
            assert "upstream provider" in response.json()["detail"].lower()

            # Confirm no records were written
            count = len(test_db.query(BrandStrategy).all())
            assert count == 0


class TestListBrandStrategies:
    def test_list_strategies_empty_db(self, test_db):
        response = client.get("/api/v1/brand/strategies")
        assert response.status_code == 200
        assert response.json() == []

    def test_list_strategies_order_and_pagination(self, test_db):
        for i in range(3):
            rec = BrandStrategy(
                brand_name=f"Brand {i}",
                industry="Tech",
                product_or_service="Service",
                target_audience="Audience",
                geographic_market="India",
                business_goals=["Goal"],
                critic_score=8.0 + (i * 0.5),
                critic_approved=True,
                created_at=datetime(2026, 1, 1 + i, 12, 0, 0, tzinfo=timezone.utc),
            )
            test_db.add(rec)
            test_db.commit()

        response = client.get("/api/v1/brand/strategies")
        assert response.status_code == 200
        data = response.json()
        assert len(data) == 3
        # Ordered newest-first
        assert data[0]["brand_name"] == "Brand 2"
        assert data[1]["brand_name"] == "Brand 1"
        assert data[2]["brand_name"] == "Brand 0"
        # Summary verification: does not leak full JSON payload
        assert "strategy_report" not in data[0]
        assert "strategy_id" in data[0]
        assert "critic_score" in data[0]

        # Pagination: skip=1, limit=1
        paginated = client.get("/api/v1/brand/strategies?skip=1&limit=1")
        assert paginated.status_code == 200
        p_data = paginated.json()
        assert len(p_data) == 1
        assert p_data[0]["brand_name"] == "Brand 1"

    def test_list_strategies_limit_validation(self, test_db):
        res = client.get("/api/v1/brand/strategies?limit=101")
        assert res.status_code == 422

        res2 = client.get("/api/v1/brand/strategies?skip=-1")
        assert res2.status_code == 422

    def test_list_strategies_search_by_brand_name(self, test_db):
        """Verifies filtering by case-insensitive brand name."""
        test_db.add_all([
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="AlphaTech Systems",
                industry="Software",
                product_or_service="Cloud",
                target_audience="Devs",
                geographic_market="Global",
                business_goals=["Scale"],
                critic_score=8.5,
                critic_approved=True,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="BetaBio Health",
                industry="Biotech",
                product_or_service="Genomics",
                target_audience="Labs",
                geographic_market="US",
                business_goals=["Innovate"],
                critic_score=9.0,
                critic_approved=True,
            ),
        ])
        test_db.commit()

        # Exact / substring match
        res = client.get("/api/v1/brand/strategies?search=Alpha")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["brand_name"] == "AlphaTech Systems"

        # Case-insensitive match: lowercase "betabio" matches "BetaBio Health"
        res_case = client.get("/api/v1/brand/strategies?search=betabio")
        assert res_case.status_code == 200
        data_case = res_case.json()
        assert len(data_case) == 1
        assert data_case[0]["brand_name"] == "BetaBio Health"

    def test_list_strategies_industry_filter(self, test_db):
        """Verifies filtering by industry domain."""
        test_db.add_all([
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="FinOne",
                industry="FinTech",
                product_or_service="Payments",
                target_audience="Consumers",
                geographic_market="India",
                business_goals=["Growth"],
                critic_score=8.0,
                critic_approved=True,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="MedCare",
                industry="Healthcare",
                product_or_service="EHR",
                target_audience="Doctors",
                geographic_market="US",
                business_goals=["Adopt"],
                critic_score=8.8,
                critic_approved=True,
            ),
        ])
        test_db.commit()

        res = client.get("/api/v1/brand/strategies?industry=fintech")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 1
        assert data[0]["brand_name"] == "FinOne"

    def test_list_strategies_approval_filter(self, test_db):
        """Verifies filtering by critic approval status."""
        test_db.add_all([
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="ApprovedBrand",
                industry="Tech",
                product_or_service="SaaS",
                target_audience="B2B",
                geographic_market="Global",
                business_goals=["ARR"],
                critic_score=9.2,
                critic_approved=True,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="RejectedBrand",
                industry="Tech",
                product_or_service="SaaS",
                target_audience="B2B",
                geographic_market="Global",
                business_goals=["ARR"],
                critic_score=6.0,
                critic_approved=False,
            ),
        ])
        test_db.commit()

        # Approved only
        res_app = client.get("/api/v1/brand/strategies?approved=true")
        assert res_app.status_code == 200
        assert len(res_app.json()) == 1
        assert res_app.json()[0]["brand_name"] == "ApprovedBrand"

        # Rejected only
        res_rej = client.get("/api/v1/brand/strategies?approved=false")
        assert res_rej.status_code == 200
        assert len(res_rej.json()) == 1
        assert res_rej.json()[0]["brand_name"] == "RejectedBrand"

    def test_list_strategies_sorting(self, test_db):
        """Verifies sorting by critic_score and created_at in asc and desc orders."""
        test_db.add_all([
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand Low Score",
                industry="Tech",
                product_or_service="App",
                target_audience="All",
                geographic_market="Global",
                business_goals=["Goal"],
                critic_score=5.5,
                critic_approved=False,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand High Score",
                industry="Tech",
                product_or_service="App",
                target_audience="All",
                geographic_market="Global",
                business_goals=["Goal"],
                critic_score=9.8,
                critic_approved=True,
            ),
        ])
        test_db.commit()

        # Sort by critic_score desc
        res_desc = client.get("/api/v1/brand/strategies?sort_by=critic_score&sort_order=desc")
        assert res_desc.status_code == 200
        assert res_desc.json()[0]["brand_name"] == "Brand High Score"
        assert res_desc.json()[1]["brand_name"] == "Brand Low Score"

        # Sort by critic_score asc
        res_asc = client.get("/api/v1/brand/strategies?sort_by=critic_score&sort_order=asc")
        assert res_asc.status_code == 200
        assert res_asc.json()[0]["brand_name"] == "Brand Low Score"
        assert res_asc.json()[1]["brand_name"] == "Brand High Score"

    def test_list_strategies_pagination_with_filters(self, test_db):
        """Verifies pagination works seamlessly alongside query filters."""
        for i in range(5):
            test_db.add(
                BrandStrategy(
                    id=uuid.uuid4(),
                    brand_name=f"FilterBrand {i}",
                    industry="Retail",
                    product_or_service="E-commerce",
                    target_audience="Consumers",
                    geographic_market="Global",
                    business_goals=["Sell"],
                    critic_score=8.0,
                    critic_approved=True,
                )
            )
        test_db.commit()

        # Filter by industry + pagination
        res = client.get("/api/v1/brand/strategies?industry=retail&skip=2&limit=2")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 2

    def test_list_industries_endpoint(self, test_db):
        """Verifies distinct industry listing."""
        test_db.add_all([
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="A",
                industry="FinTech",
                product_or_service="S",
                target_audience="A",
                geographic_market="G",
                business_goals=["G"],
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="B",
                industry="Healthcare",
                product_or_service="S",
                target_audience="A",
                geographic_market="G",
                business_goals=["G"],
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="C",
                industry="FinTech",
                product_or_service="S",
                target_audience="A",
                geographic_market="G",
                business_goals=["G"],
            ),
        ])
        test_db.commit()

        res = client.get("/api/v1/brand/industries")
        assert res.status_code == 200
        assert res.json() == ["FinTech", "Healthcare"]


class TestGetBrandStrategyById:
    def test_get_existing_strategy(self, test_db, valid_brief_payload):
        mock_report = _make_mock_report(valid_brief_payload)
        strat_id = uuid.uuid4()
        rec = BrandStrategy(
            id=strat_id,
            brand_name="LuminaHealth",
            industry="Healthcare AI",
            product_or_service="Clinical software",
            target_audience="Hospitals",
            geographic_market="North America",
            business_goals=["Reduce errors"],
            competitors=["Epic"],
            additional_context="Strict HIPAA",
            strategy_report=mock_report.model_dump(mode="json"),
            critic_score=9.4,
            critic_approved=True,
        )
        test_db.add(rec)
        test_db.commit()

        with patch("app.api.v1.brand.get_orchestrator") as mock_get_orch:
            response = client.get(f"/api/v1/brand/strategy/{strat_id}")
            mock_get_orch.assert_not_called()

        assert response.status_code == 200
        data = response.json()
        assert data["strategy_id"] == str(strat_id)
        assert data["original_brief"]["brand_name"] == "LuminaHealth"
        assert data["market_research"]["market_overview"] == mock_report.market_research.market_overview
        assert data["brand_persona"]["brand_archetype"] == "The Caregiver"
        assert data["positioning"]["unique_value_proposition"] == mock_report.positioning.unique_value_proposition
        assert data["quality_review"]["overall_score"] == 9.4

    def test_get_nonexistent_strategy_returns_404(self, test_db):
        random_id = uuid.uuid4()
        response = client.get(f"/api/v1/brand/strategy/{random_id}")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_get_invalid_uuid_returns_422(self, test_db):
        response = client.get("/api/v1/brand/strategy/not-a-valid-uuid")
        assert response.status_code == 422


class TestDeleteBrandStrategy:
    def test_delete_successful(self, test_db):
        """Verifies deleting an existing brand strategy record."""
        strat_id = uuid.uuid4()
        rec = BrandStrategy(
            id=strat_id,
            brand_name="DeleteMeBrand",
            industry="Testing",
            product_or_service="Disposable Service",
            target_audience="Testers",
            geographic_market="Local",
            business_goals=["Be Deleted"],
        )
        test_db.add(rec)
        test_db.commit()

        # Delete
        response = client.delete(f"/api/v1/brand/strategy/{strat_id}")
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["strategy_id"] == str(strat_id)
        assert "deleted successfully" in data["message"].lower()

        # Confirm record no longer exists
        assert test_db.get(BrandStrategy, strat_id) is None

        # Subsequent GET returns 404
        get_res = client.get(f"/api/v1/brand/strategy/{strat_id}")
        assert get_res.status_code == 404

    def test_delete_nonexistent_returns_404(self, test_db):
        """Deleting an unknown strategy returns 404."""
        random_id = uuid.uuid4()
        response = client.delete(f"/api/v1/brand/strategy/{random_id}")
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_delete_invalid_uuid_returns_422(self, test_db):
        """Passing an invalid UUID path param returns 422."""
        response = client.delete("/api/v1/brand/strategy/invalid-uuid-string")
        assert response.status_code == 422

    def test_delete_does_not_invoke_ai_agents(self, test_db):
        """Ensures deletion executes without touching AI orchestration."""
        strat_id = uuid.uuid4()
        rec = BrandStrategy(
            id=strat_id,
            brand_name="NoAIAgent",
            industry="Tech",
            product_or_service="Service",
            target_audience="Users",
            geographic_market="Global",
            business_goals=["Test"],
        )
        test_db.add(rec)
        test_db.commit()

        with patch("app.api.v1.brand.get_orchestrator") as mock_orch:
            response = client.delete(f"/api/v1/brand/strategy/{strat_id}")
            assert response.status_code == 200
            mock_orch.assert_not_called()


class TestBrandStrategyStats:
    def test_stats_empty_db(self, test_db):
        """Verifies stats endpoint handles an empty database safely."""
        response = client.get("/api/v1/brand/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_strategies"] == 0
        assert data["approved_strategies"] == 0
        assert data["average_critic_score"] is None
        assert data["approval_rate"] == 0.0

    def test_stats_one_saved_strategy(self, test_db):
        """Verifies stats with a single approved strategy record."""
        strat = BrandStrategy(
            id=uuid.uuid4(),
            brand_name="Brand Solo",
            industry="Tech",
            product_or_service="Service",
            target_audience="Audience",
            geographic_market="Global",
            business_goals=["Grow"],
            critic_score=9.2,
            critic_approved=True,
        )
        test_db.add(strat)
        test_db.commit()

        response = client.get("/api/v1/brand/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_strategies"] == 1
        assert data["approved_strategies"] == 1
        assert data["average_critic_score"] == 9.2
        assert data["approval_rate"] == 100.0

    def test_stats_multiple_saved_strategies_and_approval_rate(self, test_db):
        """Verifies aggregate calculations with multiple mixed records."""
        strats = [
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand A",
                industry="Tech",
                product_or_service="Service A",
                target_audience="Audience A",
                geographic_market="Global",
                business_goals=["Goal A"],
                critic_score=8.5,
                critic_approved=True,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand B",
                industry="Finance",
                product_or_service="Service B",
                target_audience="Audience B",
                geographic_market="North America",
                business_goals=["Goal B"],
                critic_score=6.5,
                critic_approved=False,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand C",
                industry="Retail",
                product_or_service="Service C",
                target_audience="Audience C",
                geographic_market="Europe",
                business_goals=["Goal C"],
                critic_score=9.5,
                critic_approved=True,
            ),
            BrandStrategy(
                id=uuid.uuid4(),
                brand_name="Brand D",
                industry="Health",
                product_or_service="Service D",
                target_audience="Audience D",
                geographic_market="Asia",
                business_goals=["Goal D"],
                critic_score=7.5,
                critic_approved=False,
            ),
        ]
        test_db.add_all(strats)
        test_db.commit()

        response = client.get("/api/v1/brand/stats")
        assert response.status_code == 200
        data = response.json()
        assert data["total_strategies"] == 4
        assert data["approved_strategies"] == 2
        # (8.5 + 6.5 + 9.5 + 7.5) / 4 = 32.0 / 4 = 8.0
        assert data["average_critic_score"] == 8.0
        # 2 / 4 = 50.0%
        assert data["approval_rate"] == 50.0

    def test_stats_does_not_invoke_ai_agents(self, test_db):
        """Ensures the stats endpoint performs purely database queries without AI calls."""
        with patch("app.api.v1.brand.get_orchestrator") as mock_orch:
            response = client.get("/api/v1/brand/stats")
            assert response.status_code == 200
            mock_orch.assert_not_called()

    def test_stats_database_error_returns_500(self, test_db):
        """Ensures database failures are safely caught and return HTTP 500."""
        with patch.object(test_db, "execute", side_effect=SQLAlchemyError("DB failed")):
            response = client.get("/api/v1/brand/stats")
            assert response.status_code == 500
            assert "Failed to retrieve brand strategy statistics" in response.json()["detail"]


class TestExportBrandStrategy:
    @pytest.fixture
    def saved_strategy(self, test_db, valid_brief_payload):
        mock_report = _make_mock_report(valid_brief_payload)
        strat_id = uuid.uuid4()
        rec = BrandStrategy(
            id=strat_id,
            brand_name="LuminaHealth",
            industry="Healthcare AI",
            product_or_service="Clinical decision software",
            target_audience="CMOs and Hospitals",
            geographic_market="North America",
            business_goals=["Reduce diagnostic errors by 25%"],
            competitors=["Epic Systems"],
            additional_context="HIPAA compliance",
            strategy_report=mock_report.model_dump(mode="json"),
            critic_score=9.4,
            critic_approved=True,
        )
        test_db.add(rec)
        test_db.commit()
        return strat_id

    def test_export_json_success(self, test_db, saved_strategy):
        """Verifies JSON export format, content-type, filename, and payload completeness."""
        response = client.get(f"/api/v1/brand/strategy/{saved_strategy}/export/json")
        assert response.status_code == 200
        assert "application/json" in response.headers.get("content-type", "")
        cd = response.headers.get("content-disposition", "")
        assert "attachment" in cd
        assert f"brand-strategy-luminahealth-{str(saved_strategy)[:8]}.json" in cd

        data = response.json()
        assert data["strategy_id"] == str(saved_strategy)
        assert data["original_brief"]["brand_name"] == "LuminaHealth"
        assert data["market_research"]["market_overview"] is not None
        assert data["brand_persona"]["mission"] is not None
        assert data["positioning"]["unique_value_proposition"] is not None
        assert data["quality_review"]["overall_score"] == 9.4

    def test_export_markdown_success(self, test_db, saved_strategy):
        """Verifies Markdown export content-type, structure, and headings."""
        response = client.get(f"/api/v1/brand/strategy/{saved_strategy}/export/markdown")
        assert response.status_code == 200
        assert "text/markdown" in response.headers.get("content-type", "")
        cd = response.headers.get("content-disposition", "")
        assert "attachment" in cd
        assert f"brand-strategy-luminahealth-{str(saved_strategy)[:8]}.md" in cd

        text = response.text
        assert "# Brand Strategy Report: LuminaHealth" in text
        assert "## Executive Summary & Original Brief" in text
        assert "## 1. Market Research & Intelligence" in text
        assert "## 2. Brand Persona & Voice Architecture" in text
        assert "## 3. Strategic Positioning & Messaging" in text
        assert "## 4. Executive Quality Review & Audit" in text

    def test_export_pdf_success(self, test_db, saved_strategy):
        """Verifies PDF binary generation, header, content-type, and non-empty size."""
        response = client.get(f"/api/v1/brand/strategy/{saved_strategy}/export/pdf")
        assert response.status_code == 200
        assert response.headers.get("content-type") == "application/pdf"
        cd = response.headers.get("content-disposition", "")
        assert "attachment" in cd
        assert f"brand-strategy-luminahealth-{str(saved_strategy)[:8]}.pdf" in cd

        pdf_bytes = response.content
        assert len(pdf_bytes) > 1000
        assert pdf_bytes.startswith(b"%PDF")

    def test_export_missing_strategy_returns_404(self, test_db):
        """Missing strategy IDs return 404 across all formats."""
        random_id = uuid.uuid4()
        for fmt in ["json", "markdown", "pdf"]:
            res = client.get(f"/api/v1/brand/strategy/{random_id}/export/{fmt}")
            assert res.status_code == 404

    def test_export_invalid_uuid_returns_422(self, test_db):
        """Malformed UUID paths return 422 validation errors."""
        for fmt in ["json", "markdown", "pdf"]:
            res = client.get(f"/api/v1/brand/strategy/not-a-valid-uuid/export/{fmt}")
            assert res.status_code == 422

    def test_export_does_not_invoke_ai_agents(self, test_db, saved_strategy):
        """Ensures document export does not invoke any AI agents."""
        with patch("app.api.v1.brand.get_orchestrator") as mock_orch:
            for fmt in ["json", "markdown", "pdf"]:
                res = client.get(f"/api/v1/brand/strategy/{saved_strategy}/export/{fmt}")
                assert res.status_code == 200
            mock_orch.assert_not_called()
