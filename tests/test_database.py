"""
BrandForge AI — Unit Tests for Database Foundation.

Verifies:
- Isolated SQLite test database creation.
- BrandStrategy model CRUD operations (Create, Read, Update, Delete).
- Portable JSON serialization for strategy reports and goals.
- UTC timestamp creation and updates.
- Zero network or production database access during tests.
"""

import uuid
from datetime import datetime, timezone
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.database.base import Base
from app.database.models import BrandStrategy


@pytest.fixture
def db_session():
    """
    Creates an isolated in-memory SQLite database and yields a test session.
    Automatically creates all tables and drops them after each test.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    session: Session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


class TestDatabaseOperations:
    def test_database_connection(self, db_session: Session):
        """Verify engine can connect and execute a basic query."""
        result = db_session.execute(select(1)).scalar()
        assert result == 1

    def test_create_brand_strategy_record(self, db_session: Session):
        """Verify creating and persisting a BrandStrategy entity."""
        record = BrandStrategy(
            brand_name="AuraFlow",
            industry="Health & Wellness",
            product_or_service="Smart Hydration Device",
            target_audience="Athletes",
            geographic_market="India",
            business_goals=["Market leadership", "10k units in Y1"],
            competitors=["Larq"],
            additional_context="Focus on sustainability.",
            critic_score=8.5,
            critic_approved=True,
        )
        db_session.add(record)
        db_session.commit()
        db_session.refresh(record)

        assert isinstance(record.id, uuid.UUID)
        assert record.brand_name == "AuraFlow"
        assert record.business_goals == ["Market leadership", "10k units in Y1"]
        assert record.competitors == ["Larq"]
        assert record.critic_score == 8.5
        assert record.critic_approved is True
        assert record.created_at is not None
        assert record.updated_at is not None

    def test_read_saved_record(self, db_session: Session):
        """Verify reading a saved entity by its primary key UUID."""
        strategy_id = uuid.uuid4()
        record = BrandStrategy(
            id=strategy_id,
            brand_name="NovaPeak",
            industry="DevOps",
            product_or_service="Autonomous AI SRE",
            target_audience="SREs",
            geographic_market="Global",
            business_goals=["Zero outages"],
        )
        db_session.add(record)
        db_session.commit()

        # Query back
        fetched = db_session.get(BrandStrategy, strategy_id)
        assert fetched is not None
        assert fetched.id == strategy_id
        assert fetched.brand_name == "NovaPeak"
        assert fetched.industry == "DevOps"

    def test_update_record(self, db_session: Session):
        """Verify modifying fields and committing updates."""
        record = BrandStrategy(
            brand_name="DraftBrand",
            industry="Tech",
            product_or_service="Draft Service",
            target_audience="Founders",
            geographic_market="Global",
            business_goals=["Launch MVP"],
            critic_score=6.0,
            critic_approved=False,
        )
        db_session.add(record)
        db_session.commit()
        db_session.refresh(record)

        original_updated_at = record.updated_at

        # Update scores
        record.critic_score = 9.2
        record.critic_approved = True
        record.brand_name = "FinalBrand"
        db_session.commit()
        db_session.refresh(record)

        assert record.critic_score == 9.2
        assert record.critic_approved is True
        assert record.brand_name == "FinalBrand"

    def test_delete_record(self, db_session: Session):
        """Verify entity deletion in an isolated database."""
        record = BrandStrategy(
            brand_name="ToDelete",
            industry="Retail",
            product_or_service="Temporary",
            target_audience="General",
            geographic_market="Local",
            business_goals=["Test delete"],
        )
        db_session.add(record)
        db_session.commit()
        record_id = record.id

        # Delete entity
        db_session.delete(record)
        db_session.commit()

        deleted = db_session.get(BrandStrategy, record_id)
        assert deleted is None

    def test_json_strategy_report_serialization(self, db_session: Session):
        """Verify storing and retrieving complete JSON structured reports."""
        mock_report_json = {
            "original_brief": {
                "brand_name": "ForgeAI",
                "industry": "Marketing Tech",
            },
            "market_research": {
                "market_overview": "Rapidly expanding market.",
            },
            "brand_persona": {
                "brand_archetype": "The Sage",
                "mission": "Empower founders.",
            },
            "positioning": {
                "unique_value_proposition": "Fastest brand strategy engine.",
            },
            "quality_review": {
                "overall_score": 9.0,
                "approved": True,
            },
        }

        record = BrandStrategy(
            brand_name="ForgeAI",
            industry="Marketing Tech",
            product_or_service="Brand Strategy Engine",
            target_audience="Entrepreneurs",
            geographic_market="Global",
            business_goals=["Scale worldwide"],
            strategy_report=mock_report_json,
        )
        db_session.add(record)
        db_session.commit()
        db_session.refresh(record)

        assert record.strategy_report is not None
        assert record.strategy_report["brand_persona"]["brand_archetype"] == "The Sage"
        assert record.strategy_report["quality_review"]["overall_score"] == 9.0

    def test_utc_timestamps(self, db_session: Session):
        """Verify created_at and updated_at are properly recorded in UTC."""
        record = BrandStrategy(
            brand_name="TimestampTest",
            industry="Testing",
            product_or_service="Time Service",
            target_audience="Devs",
            geographic_market="Global",
            business_goals=["Test timestamps"],
        )
        db_session.add(record)
        db_session.commit()
        db_session.refresh(record)

        assert isinstance(record.created_at, datetime)
        assert isinstance(record.updated_at, datetime)
        # Verify timestamps are close to current UTC time
        now_utc = datetime.now(timezone.utc)
        diff = abs((now_utc - record.created_at.replace(tzinfo=timezone.utc)).total_seconds())
        assert diff < 10.0

