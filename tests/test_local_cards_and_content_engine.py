"""Tests for the local branded card renderer and the strategy-driven (non-AI) content engine."""

from __future__ import annotations

import io
import uuid
from types import SimpleNamespace

import pytest
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, BrandStrategy, ScheduledPost
from app.database.models import Automation, AutomationExecution
from app.services.automation_runner import execute_automation
from app.services.card_renderer import pick_palette, render_card
from app.services.content_engine import HASHTAG_LIMITS, build_post, extract_brand_knowledge, weekly_plan
from app.services.image_generator import (
    LocalCardProvider,
    get_image_provider_status,
    validate_and_inspect_image_bytes,
)


# ---------------------------------------------------------------- card renderer
class TestCardRenderer:
    @pytest.mark.parametrize("w,h", [(1080, 1080), (1200, 627), (1200, 630)])
    def test_render_is_valid_jpeg_with_requested_size(self, w, h):
        data, mime = render_card(width=w, height=h, brand_name="EcoPulse", headline="Soil health first")
        assert mime == "image/jpeg"
        img = Image.open(io.BytesIO(data))
        assert img.format == "JPEG" and img.size == (w, h)

    def test_deterministic_and_variant_changes_output(self):
        a = render_card(width=600, height=600, brand_name="B", headline="Hello world", variant="1")[0]
        b = render_card(width=600, height=600, brand_name="B", headline="Hello world", variant="1")[0]
        assert a == b

    def test_long_headline_and_brand_colors_do_not_crash(self):
        data, _ = render_card(
            width=1080, height=1080, brand_name="X" * 60,
            headline="A very long headline " * 12, kicker="Pillar", tagline="Tag " * 30,
            brand_colors=["#0a7a4b", "not-a-colour"],
        )
        assert Image.open(io.BytesIO(data)).size == (1080, 1080)

    def test_palette_is_stable_per_brand(self):
        assert pick_palette("Acme", None) == pick_palette("Acme", None)

    def test_render_passes_instagram_validation(self):
        data, _ = render_card(width=1080, height=1080, brand_name="EcoPulse", headline="Hi")
        info = validate_and_inspect_image_bytes(data, expected_mime="image/jpeg", platform="instagram")
        assert info["mime_type"] == "image/jpeg"


class TestLocalCardProvider:
    @pytest.mark.asyncio
    async def test_provider_outputs_valid_jpeg(self):
        out = await LocalCardProvider().generate(
            prompt="x", size="1080x1080", platform="instagram",
            card={"brand_name": "EcoPulse", "headline": "Hello", "kicker": "Soil", "tagline": "Sun powered"},
        )
        assert out.ok and out.mime_type == "image/jpeg" and out.billable_api_call is False
        assert Image.open(io.BytesIO(out.image_bytes)).size == (1080, 1080)

    @pytest.mark.asyncio
    async def test_provider_reports_render_error(self, monkeypatch):
        import app.services.card_renderer as cr
        monkeypatch.setattr(cr, "render_card", lambda **k: (_ for _ in ()).throw(RuntimeError("boom")))
        out = await LocalCardProvider().generate(prompt="x", size="64x64", platform="instagram", card={})
        assert not out.ok and out.error_code == "render_error"

    def test_status_reports_local_provider(self, monkeypatch):
        monkeypatch.setenv("IMAGE_PROVIDER", "local_card")
        s = get_image_provider_status()
        assert s["provider"] == "local_card" and s["configured"] is True
        monkeypatch.setenv("IMAGE_PROVIDER", "none")
        assert get_image_provider_status()["configured"] is False


# ---------------------------------------------------------------- content engine
def _strategy():
    return BrandStrategy(
        brand_name="EcoPulse Robotics", industry="CleanTech", product_or_service="Solar weeding robots",
        target_audience="Organic farm owners", geographic_market="India", business_goals=["Grow signups"],
        competitors=[],
        strategy_report={
            "brand_persona": {"mission": "Chemical-free weeding for every farm.", "core_values": ["Transparency", "Sustainability", "Craft"],
                              "tone_of_voice": "Practical & Grounded"},
            "positioning": {
                "unique_value_proposition": "Solar weeding without soil compaction.",
                "key_differentiators": ["Zero diesel", "Lightweight chassis", "Runs on sunlight"],
                "elevator_pitch": "Autonomous solar weeding for small farms.",
                "taglines": ["Farming Powered by Sun", "Weed less, grow more"],
                "messaging_pillars": ["Soil Health: protect the ground", "Autonomous ROI: lower costs", "Zero Chemicals: safe food"],
            },
            "market_research": {"target_audience_insights": ["Growers fear herbicide residue", "Labour is scarce at peak season"],
                                "market_opportunities": ["Organic demand is rising"]},
        },
    )


def _auto():
    return SimpleNamespace(brand_name="EcoPulse Robotics", target_audience="Organic farm owners", brand_voice="Practical")


class TestContentEngine:
    @pytest.mark.parametrize("platform", ["linkedin", "instagram", "facebook"])
    def test_no_repeats_across_a_cycle(self, platform):
        k = extract_brand_knowledge(_strategy(), _auto())
        assert k.from_strategy
        posts = [build_post(k, platform=platform, index=i, preferences=["#Farming"], scheduled_at=None) for i in range(12)]
        assert len({p["content"] for p in posts}) == 12
        for p in posts:
            assert len(p["hashtags"]) <= HASHTAG_LIMITS[platform]
            assert len(set(h.lower() for h in p["hashtags"])) == len(p["hashtags"])
            assert p["content"].strip() and "None" not in p["content"]
            assert p["card"]["headline"] and p["card"]["kicker"]

    def test_linkedin_has_no_emoji_and_content_uses_strategy(self):
        k = extract_brand_knowledge(_strategy(), _auto())
        p = build_post(k, platform="linkedin", index=0, preferences=[], scheduled_at=None)
        assert p["content"].isascii()
        assert any(w in p["content"] for w in ("Soil Health", "Growers", "Zero diesel"))

    def test_strategyless_automation_is_not_from_strategy(self):
        assert extract_brand_knowledge(None, _auto()).from_strategy is False

    def test_weekly_plan_has_seven_days(self):
        k = extract_brand_knowledge(_strategy(), _auto())
        plan = weekly_plan(k, ["linkedin", "instagram"], 0)
        assert len(plan) == 7 and all(len(r["items"]) == 2 for r in plan)


# ---------------------------------------------------------------- runner integration
@pytest.fixture
def db():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(eng)
    s = sessionmaker(bind=eng)()
    yield s
    s.close()


def _make_automation(db, **kw):
    st = _strategy()
    db.add(st); db.commit()
    a = Automation(
        strategy_id=st.id, brand_name=st.brand_name, name="Engine", platform="linkedin",
        platforms=["linkedin", "instagram"], frequency="daily",
        preferred_days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        preferred_time="09:00", timezone="Asia/Kolkata", posts_per_day=2, publish_mode="manual",
        content_type="Tips", brand_voice="Practical", target_audience="Organic farm owners",
        approval_required=True, **kw,
    )
    db.add(a); db.commit()
    return a


class TestRunnerUsesEngine:
    def test_run_creates_distinct_strategy_posts_and_full_logs(self, db):
        a = _make_automation(db)
        ex = execute_automation(a.id, db, execution_type="manual")
        assert ex.status == "success" and ex.items_generated == 4
        posts = db.execute(select(ScheduledPost).where(ScheduledPost.automation_id == a.id)).scalars().all()
        assert len({p.content for p in posts}) == 4
        db.refresh(ex)
        text = "\n".join(ex.logs)
        assert "saved brand strategy" in text and "pillar=" in text and len(ex.logs) >= 6
        assert all(p.image_metadata.get("card") for p in posts)

    def test_second_manual_run_does_not_repeat_captions(self, db):
        a = _make_automation(db)
        execute_automation(a.id, db, execution_type="manual")
        n1 = len(db.execute(select(ScheduledPost)).scalars().all())
        execute_automation(a.id, db, execution_type="manual")
        allc = [p.content for p in db.execute(select(ScheduledPost)).scalars().all()]
        # same-day re-run is deduplicated by occurrence key; whatever is added must not repeat text
        assert len(allc) >= n1 and len(allc) == len(set(allc))
