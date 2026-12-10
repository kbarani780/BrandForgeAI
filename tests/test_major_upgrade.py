"""
BrandForge AI — Major Product Upgrade Test Suite.

Covers:
1. Recurring scheduling, timezone conversion (Asia/Kolkata -> UTC), multi-slot posts_per_day,
   end_date completion, and occurrence_key duplicate prevention.
2. Configurable image generation (honest unavailable feedback when key missing, mocked
   provider generation, base64 upload magic-byte validation, Content Library listing/serving).
3. Conversational chat-first backend APIs (session CRUD, clarifying questions, recurring
   schedule confirmation, 3/7-day batch generation preview + confirm, inline post editing,
   pause/resume confirmation, tone update, failed/pending/scheduled queries, and safeguards).
4. Alembic migration upgrade verification on isolated temporary SQLite database.
"""

from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import (
    Automation,
    Base,
    BrandStrategy,
    MediaAsset,
    ScheduledPost,
    get_db,
)
from app.main import app
from app.services.automation_runner import (
    calculate_next_execution,
    compute_daily_slot_times,
    execute_automation,
)
from app.services.image_generator import (
    get_image_provider_status,
    image_generation_service,
    is_public_https_url,
)

client = TestClient(app)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Valid minimal 1x1 PNG bytes
VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\xf8\x0f\x00"
    b"\x01\x01\x01\x00\x18\xdd\x8d\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


@pytest.fixture(autouse=True)
def setup_upgrade_db(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("IMAGE_PROVIDER", "none")
    monkeypatch.delenv("IMAGE_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "manual")

    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


@pytest.fixture
def seed_strategy(setup_upgrade_db):
    db = setup_upgrade_db
    strat = BrandStrategy(
        brand_name="EcoPulse Robotics",
        industry="CleanTech",
        product_or_service="Autonomous solar weeding micro-robots",
        target_audience="Organic farm owners",
        geographic_market="India & North America",
        business_goals=["Grow pilot signups", "Educate organic growers"],
        competitors=["Naio Technologies"],
        strategy_report={
            "brand_persona": {
                "mission": "Chemical-free weeding for every farm.",
                "vision": "Zero-herbicide agriculture.",
                "core_values": ["Transparency", "Sustainability"],
                "brand_personality": ["Practical", "Innovative"],
                "brand_archetype": "Sage",
                "tone_of_voice": "Practical & Grounded",
                "voice_guidelines": ["Use concrete numbers"],
            },
            "positioning": {
                "positioning_statement": "For organic growers, EcoPulse delivers solar precision.",
                "unique_value_proposition": "Solar weeding without soil compaction.",
                "key_differentiators": ["Zero diesel", "Lightweight chassis"],
                "elevator_pitch": "Autonomous solar weeding built for small farms.",
                "taglines": ["Farming Powered by Sun"],
                "messaging_pillars": ["Soil Health", "Autonomous ROI"],
            },
        },
        critic_score=8.7,
        critic_approved=True,
    )
    db.add(strat)
    db.commit()
    db.refresh(strat)
    return strat


class TestRecurringSchedulingAndTimezones:
    def test_timezone_slot_computation_ist_to_utc(self):
        local_day = datetime(2026, 12, 10, tzinfo=timezone.utc).date()
        slots = compute_daily_slot_times(local_day, "09:00", "Asia/Kolkata", posts_per_day=2)
        assert len(slots) == 2
        # 09:00 IST == 03:30 UTC
        assert slots[0].hour == 3 and slots[0].minute == 30
        assert slots[1] > slots[0]

    def test_create_recurring_automation_and_deduplicate_occurrences(self, setup_upgrade_db, seed_strategy):
        db = setup_upgrade_db
        res = client.post(
            "/api/v1/automations",
            json={
                "strategy_id": str(seed_strategy.id),
                "brand_name": seed_strategy.brand_name,
                "name": "Daily IG & LinkedIn Engine",
                "platform": "instagram",
                "platforms": ["instagram", "linkedin"],
                "frequency": "daily",
                "preferred_days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
                "preferred_time": "09:00",
                "timezone": "Asia/Kolkata",
                "posts_per_day": 2,
                "publish_mode": "manual",
                "content_type": "Product Tips",
                "brand_voice": "Practical",
                "target_audience": "Organic farm owners",
                "approval_required": True,
            },
        )
        assert res.status_code == 201
        auto_data = res.json()
        assert auto_data["platforms"] == ["instagram", "linkedin"]
        assert auto_data["posts_per_day"] == 2
        assert auto_data["timezone"] == "Asia/Kolkata"
        auto_id = uuid.UUID(auto_data["id"])

        # Execute scheduled run once -> 2 platforms * 2 posts/day = 4 posts
        exec1 = execute_automation(auto_id, db, execution_type="scheduled")
        assert exec1.status == "success"
        assert exec1.items_generated == 4

        # Second scheduled run on the exact same day must NOT create duplicates
        exec2 = execute_automation(auto_id, db, execution_type="scheduled")
        assert exec2.status == "success"
        assert exec2.items_generated == 0
        assert exec2.details["skipped_duplicates"] == 4

        total_posts = db.execute(
            select(ScheduledPost).where(ScheduledPost.automation_id == auto_id)
        ).scalars().all()
        assert len(total_posts) == 4
        # LinkedIn stays in manual publish_mode
        assert all(p.publish_mode == "manual" for p in total_posts)
        assert all(p.status == "pending_approval" for p in total_posts)

    def test_weekdays_and_end_date_completion(self, setup_upgrade_db, seed_strategy):
        db = setup_upgrade_db
        # Friday Dec 11, 2026 10:00 UTC -> next weekday run at 09:00 UTC must skip Sat/Sun to Monday Dec 14
        auto = Automation(
            strategy_id=seed_strategy.id,
            brand_name=seed_strategy.brand_name,
            name="Weekday Workflow",
            platform="instagram",
            platforms=["instagram"],
            frequency="weekdays",
            preferred_time="09:00",
            timezone="UTC",
            target_audience="Growers",
            end_date=datetime(2026, 12, 13, 23, 59, tzinfo=timezone.utc),
        )
        db.add(auto)
        db.commit()

        from_fri = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc)
        # Monday Dec 14 is past end_date Dec 13 -> returns None
        assert calculate_next_execution(auto, from_utc=from_fri) is None

        # Without end_date -> lands on Monday Dec 14 09:00 UTC
        auto.end_date = None
        next_run = calculate_next_execution(auto, from_utc=from_fri)
        assert next_run is not None
        assert next_run.weekday() == 0  # Monday
        assert next_run.day == 14


class TestImageGenerationAndMediaLibrary:
    def test_unconfigured_image_provider_is_honest(self):
        status_info = get_image_provider_status()
        assert status_info["configured"] is False
        assert "Nemotron" in status_info["text_model_note"]

        res = client.post(
            "/api/v1/media/generate",
            json={
                "brand_name": "EcoPulse Robotics",
                "platform": "instagram",
                "topic": "Solar field trial",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "unavailable"
        assert body["asset"] is None
        assert body["dimensions"]["width"] == 1024
        assert body["dimensions"]["height"] == 1024
        assert "upload" in body["message"].lower()

    def test_upload_valid_png_attach_and_serve(self, setup_upgrade_db, seed_strategy):
        db = setup_upgrade_db
        post = ScheduledPost(
            strategy_id=seed_strategy.id,
            brand_name=seed_strategy.brand_name,
            platform="instagram",
            headline="Solar Trial",
            content="Precision solar weeding in action.",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="pending_approval",
            approval_status="pending",
        )
        db.add(post)
        db.commit()
        db.refresh(post)

        b64 = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
        up_res = client.post(
            "/api/v1/media/upload",
            json={
                "filename": "field-photo.png",
                "mime_type": "image/png",
                "data_base64": f"data:image/png;base64,{b64}",
                "brand_name": seed_strategy.brand_name,
                "platform_target": "instagram",
                "post_id": str(post.id),
            },
        )
        assert up_res.status_code == 201
        asset = up_res.json()
        assert asset["provider"] == "uploaded"

        # Serve image bytes back
        fetch_res = client.get(f"/api/v1/media/{asset['id']}")
        assert fetch_res.status_code == 200
        assert fetch_res.content == VALID_PNG_BYTES

        # Reject invalid magic bytes
        bad_res = client.post(
            "/api/v1/media/upload",
            json={
                "filename": "fake.png",
                "mime_type": "image/png",
                "data_base64": base64.b64encode(b"not-a-real-png-header").decode("ascii"),
            },
        )
        assert bad_res.status_code == 400

    @pytest.mark.asyncio
    async def test_mocked_openai_image_provider_generates_and_saves(self, setup_upgrade_db, monkeypatch):
        db = setup_upgrade_db
        monkeypatch.setenv("IMAGE_PROVIDER", "openai")
        monkeypatch.setenv("IMAGE_API_KEY", "sk-test-dummy-image-key")
        monkeypatch.setenv("IMAGE_MODEL", "gpt-image-1")

        b64 = base64.b64encode(VALID_PNG_BYTES).decode("ascii")
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json.return_value = {"data": [{"b64_json": b64}]}

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post = AsyncMock(return_value=mock_resp)

        res = await image_generation_service.generate_for_post(
            db,
            brand_name="EcoPulse Robotics",
            platform="instagram",
            topic="Autonomous solar weeding",
            client=mock_client,
        )
        assert res.status == "generated"
        assert res.provider == "openai"
        assert res.asset_id is not None
        assert res.public_https_url is None  # no MEDIA_PUBLIC_BASE_URL set
        assert is_public_https_url("https://cdn.example.com/img.jpg") is True
        assert is_public_https_url("http://localhost:8000/api/v1/media/123") is False


class TestChatFirstConversationalWorkflows:
    def test_chat_schedule_confirmation_and_batch_and_edit_and_safeguards(self, setup_upgrade_db, seed_strategy):
        db = setup_upgrade_db

        # 1. Create session bound to brand
        sess_res = client.post(
            "/api/v1/chat/sessions",
            json={"strategy_id": str(seed_strategy.id), "timezone": "Asia/Kolkata"},
        )
        assert sess_res.status_code == 201
        sess_id = sess_res.json()["id"]

        # 2. Ask to schedule Instagram daily at 9 AM -> MUST pause for confirmation first
        sched_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Schedule Instagram posts every day at 9 AM IST",
            },
        )
        assert sched_turn.status_code == 200
        assistant_payload = sched_turn.json()["assistant_message"]["structured_payload"]
        assert assistant_payload["type"] == "schedule_confirmation"
        conf_id = assistant_payload["confirmation"]["confirmation_id"]
        assert db.execute(select(Automation)).scalars().all() == []

        # Confirm -> creates real Automation
        conf_res = client.post(
            "/api/v1/chat/confirm",
            json={"session_id": sess_id, "confirmation_id": conf_id, "confirm": True},
        )
        assert conf_res.status_code == 200
        assert conf_res.json()["structured_payload"]["type"] == "automation_saved"
        autos = db.execute(select(Automation)).scalars().all()
        assert len(autos) == 1
        assert autos[0].timezone == "Asia/Kolkata"
        assert autos[0].preferred_time == "09:00"

        # 3. Generate 7 days of content with explicit pending approval request
        batch_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Generate seven days of social media content for pending approval",
            },
        )
        assert batch_turn.status_code == 200
        batch_payload = batch_turn.json()["assistant_message"]["structured_payload"]
        assert batch_payload["type"] == "content_batch_preview"
        assert len(batch_payload["posts"]) == 7

        batch_conf = client.post(
            "/api/v1/chat/confirm",
            json={
                "session_id": sess_id,
                "confirmation_id": batch_payload["confirmation"]["confirmation_id"],
                "confirm": True,
            },
        )
        assert batch_conf.status_code == 200
        saved_posts = db.execute(select(ScheduledPost)).scalars().all()
        assert len(saved_posts) == 7
        assert all(p.status == "pending_approval" for p in saved_posts)

        # 4. Show pending approvals & edit tomorrow's post inline
        pending_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show pending approvals"},
        )
        assert pending_turn.status_code == 200
        assert len(pending_turn.json()["assistant_message"]["structured_payload"]["posts"]) == 7

        edit_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Edit tomorrow's post"},
        )
        assert edit_turn.status_code == 200
        edit_payload = edit_turn.json()["assistant_message"]["structured_payload"]
        assert edit_payload["type"] == "post_editor"
        target_post_id = edit_payload["post"]["id"]

        save_edit = client.post(
            "/api/v1/chat/edit-post",
            json={
                "session_id": sess_id,
                "post_id": target_post_id,
                "headline": "Updated Tomorrow Headline",
                "content": "Refined solar precision caption directly from chat.",
            },
        )
        assert save_edit.status_code == 200
        assert save_edit.json()["structured_payload"]["post"]["headline"] == "Updated Tomorrow Headline"

        # 5. Approve this post via chat + confirm
        app_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Approve this post"},
        )
        app_conf = client.post(
            "/api/v1/chat/confirm",
            json={
                "session_id": sess_id,
                "confirmation_id": app_turn.json()["assistant_message"]["structured_payload"]["confirmation"]["confirmation_id"],
                "confirm": True,
            },
        )
        assert app_conf.status_code == 200
        assert app_conf.json()["structured_payload"]["post"]["status"] == "scheduled"

        # 6. Show scheduled posts & failed publishing attempts
        sched_list = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show my scheduled posts"},
        )
        assert len(sched_list.json()["assistant_message"]["structured_payload"]["posts"]) == 1

        failed_list = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show failed publishing attempts"},
        )
        assert failed_list.json()["assistant_message"]["structured_payload"]["posts"] == []

        # 7. Pause & resume automation via confirmation
        pause_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Pause my daily automation"},
        )
        pause_conf = client.post(
            "/api/v1/chat/confirm",
            json={
                "session_id": sess_id,
                "confirmation_id": pause_turn.json()["assistant_message"]["structured_payload"]["confirmation"]["confirmation_id"],
                "confirm": True,
            },
        )
        assert pause_conf.json()["structured_payload"]["status"] == "paused"

        resume_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Resume my content workflow"},
        )
        resume_conf = client.post(
            "/api/v1/chat/confirm",
            json={
                "session_id": sess_id,
                "confirmation_id": resume_turn.json()["assistant_message"]["structured_payload"]["confirmation"]["confirmation_id"],
                "confirm": True,
            },
        )
        assert resume_conf.json()["structured_payload"]["status"] == "active"

        # 8. Change brand tone via confirmation
        tone_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Change my brand tone to professional"},
        )
        tone_conf = client.post(
            "/api/v1/chat/confirm",
            json={
                "session_id": sess_id,
                "confirmation_id": tone_turn.json()["assistant_message"]["structured_payload"]["confirmation"]["confirmation_id"],
                "confirm": True,
            },
        )
        assert tone_conf.json()["structured_payload"]["new_tone"] == "professional"

        # 9. Clarifying question when creating strategy without details
        clarify_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Create a brand strategy for my new business"},
        )
        assert clarify_turn.json()["assistant_message"]["structured_payload"]["type"] == "clarifying_question"

    def test_instagram_and_facebook_drafts_never_reuse_linkedin_pending_post(
        self, setup_upgrade_db, seed_strategy
    ):
        db = setup_upgrade_db

        # Seed pre-existing LinkedIn pending_approval post (exact regression setup)
        linkedin_post = ScheduledPost(
            strategy_id=seed_strategy.id,
            brand_name=seed_strategy.brand_name,
            platform="linkedin",
            headline="Existing LinkedIn Thought Leadership",
            content="Pre-existing LinkedIn post awaiting review.",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
        )
        db.add(linkedin_post)
        db.commit()
        db.refresh(linkedin_post)

        sess_res = client.post(
            "/api/v1/chat/sessions",
            json={"strategy_id": str(seed_strategy.id), "timezone": "Asia/Kolkata"},
        )
        assert sess_res.status_code == 201
        sess_id = sess_res.json()["id"]

        # 1. Explicit Instagram + Facebook draft request -> creates 1 IG + 1 FB as 'draft' (not 'pending_approval', not 'linkedin')
        draft_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create an Instagram draft and a Facebook draft",
            },
        )
        assert draft_turn.status_code == 200
        draft_msg = draft_turn.json()["assistant_message"]
        assert draft_msg["intent"] == "create_platform_drafts"
        created_posts = draft_msg["structured_payload"]["posts"]
        assert len(created_posts) == 2
        assert [p["platform"] for p in created_posts] == ["instagram", "facebook"]
        assert all(p["status"] == "draft" for p in created_posts)
        assert all(p["id"] != str(linkedin_post.id) for p in created_posts)

        # 2. Request with "pending approval" phrasing MUST still create new IG post, NOT return existing LinkedIn post!
        ig_pending_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create an Instagram post and save as pending approval",
            },
        )
        assert ig_pending_turn.status_code == 200
        ig_msg = ig_pending_turn.json()["assistant_message"]
        assert ig_msg["intent"] == "create_platform_drafts"
        ig_created = ig_msg["structured_payload"]["posts"]
        assert len(ig_created) == 1
        assert ig_created[0]["platform"] == "instagram"
        assert ig_created[0]["status"] == "pending_approval"
        assert ig_created[0]["id"] != str(linkedin_post.id)

        # 3. Querying pending Instagram approvals returns only Instagram, never LinkedIn
        list_ig_pending = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Show pending Instagram approvals",
            },
        )
        assert list_ig_pending.status_code == 200
        ig_pending_posts = list_ig_pending.json()["assistant_message"]["structured_payload"]["posts"]
        assert len(ig_pending_posts) == 1
        assert ig_pending_posts[0]["platform"] == "instagram"

        # 4. Frontend explicit platform parameter creates Facebook draft without LinkedIn fallback
        fb_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create a post",
                "platforms": ["facebook"],
            },
        )
        assert fb_turn.status_code == 200
        fb_created = fb_turn.json()["assistant_message"]["structured_payload"]["posts"]
        assert len(fb_created) == 1
        assert fb_created[0]["platform"] == "facebook"
        assert fb_created[0]["status"] == "draft"

        # 5. Request without any platform asks clarifying question instead of defaulting to LinkedIn
        no_plat_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create a draft post for my brand",
            },
        )
        assert no_plat_turn.status_code == 200
        assert no_plat_turn.json()["assistant_message"]["structured_payload"]["type"] == "clarifying_question"

        # 6. Verify existing LinkedIn pending_approval post was completely preserved
        db.refresh(linkedin_post)
        assert linkedin_post.status == "pending_approval"
        assert linkedin_post.platform == "linkedin"

        # 7. Verify legacy multi-platform automation target helper does not collapse to LinkedIn only
        from app.services.automation_runner import get_automation_target_platforms

        legacy_auto = Automation(
            brand_name=seed_strategy.brand_name,
            name="Legacy Multi",
            platform="multi-platform",
            platforms=[],
            target_audience="Growers",
        )
        assert get_automation_target_platforms(legacy_auto) == ["instagram", "facebook", "linkedin"]

    def test_careerlaunch_exact_prompt_and_stale_linkedin_focus(
        self, setup_upgrade_db, seed_strategy, monkeypatch
    ):
        monkeypatch.delenv("IMAGE_API_KEY", raising=False)
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
        db = setup_upgrade_db

        # Seed a second brand strategy (CareerLaunch) alongside seed_strategy (EcoPulse Robotics)
        career_strategy = BrandStrategy(
            brand_name="CareerLaunch",
            industry="Career Development & Education",
            product_or_service="AI career coaching and resume portfolio builder",
            target_audience="Early-career professionals and university graduates",
            geographic_market="Global",
            business_goals=["Increase student signups"],
            competitors=[],
            strategy_report={
                "brand_persona": {"tone_of_voice": "Encouraging & Practical"},
            },
        )
        db.add(career_strategy)
        db.commit()
        db.refresh(career_strategy)

        # Seed an existing LinkedIn pending_approval post for CareerLaunch
        linkedin_post = ScheduledPost(
            strategy_id=career_strategy.id,
            brand_name="CareerLaunch",
            platform="linkedin",
            headline="Existing CareerLaunch LinkedIn Post",
            content="Pre-existing LinkedIn pending approval post.",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
        )
        db.add(linkedin_post)
        db.commit()
        db.refresh(linkedin_post)

        # Start a session attached to the OTHER brand (seed_strategy) with stale LinkedIn focused_post_id
        sess_res = client.post(
            "/api/v1/chat/sessions",
            json={"strategy_id": str(seed_strategy.id), "timezone": "Asia/Kolkata"},
        )
        assert sess_res.status_code == 201
        sess_id = sess_res.json()["id"]

        # Trigger list_pending_approvals first so ctx["focused_post_id"] points to a LinkedIn post
        client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show pending approvals"},
        )

        # Exact user prompt: must create 2 drafts (IG + FB) for CareerLaunch as 'draft', NOT pending_approval
        exact_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": (
                    "Create separate Instagram and Facebook drafts for CareerLaunch. "
                    "Save them as drafts, not pending approval. Do not schedule or publish."
                ),
            },
        )
        assert exact_turn.status_code == 200
        assistant_msg = exact_turn.json()["assistant_message"]
        assert assistant_msg["intent"] == "create_platform_drafts"
        assert "awaiting human approval" not in assistant_msg["content"].lower()

        posts = assistant_msg["structured_payload"]["posts"]
        assert len(posts) == 2
        ig_post, fb_post = posts[0], posts[1]
        assert ig_post["platform"] == "instagram"
        assert fb_post["platform"] == "facebook"
        assert ig_post["brand_name"] == "CareerLaunch"
        assert fb_post["brand_name"] == "CareerLaunch"
        assert ig_post["status"] == "draft"
        assert fb_post["status"] == "draft"
        assert ig_post["scheduled_time"] is None
        assert fb_post["scheduled_time"] is None
        assert ig_post["scheduled_at"] is None
        assert fb_post["scheduled_at"] is None
        assert ig_post["created_at"] is not None
        assert fb_post["created_at"] is not None
        assert "encouraging & practical" not in ig_post["content"].lower()
        assert "encouraging & practical" not in fb_post["content"].lower()
        assert ig_post["id"] != fb_post["id"]
        assert ig_post["id"] != str(linkedin_post.id)
        assert fb_post["id"] != str(linkedin_post.id)
        assert ig_post["content"] != fb_post["content"]
        assert ig_post["call_to_action"] != fb_post["call_to_action"]

        # Missing image provider does not block text drafts and does not fake image URLs
        assert ig_post["media_urls"] == []
        assert fb_post["media_urls"] == []
        assert ig_post["image_metadata"]["status"] == "unavailable"
        assert fb_post["image_metadata"]["status"] == "unavailable"
        assert ig_post["image_metadata"]["prompt"]
        assert fb_post["image_metadata"]["prompt"]

        # Persisted and retrievable by explicit platform filter via Content API
        ig_list = client.get("/api/v1/content/posts", params={"platform": "instagram", "status": "draft"}).json()
        fb_list = client.get("/api/v1/content/posts", params={"platform": "facebook", "status": "draft"}).json()
        assert any(p["id"] == ig_post["id"] for p in ig_list)
        assert any(p["id"] == fb_post["id"] for p in fb_list)
        assert all(p["platform"] == "instagram" for p in ig_list)
        assert all(p["platform"] == "facebook" for p in fb_list)

        # Listing pending approvals still works when explicitly requested
        pending_turn = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show pending approvals"},
        )
        assert pending_turn.status_code == 200
        assert pending_turn.json()["assistant_message"]["intent"] == "list_pending_approvals"

        # Negated LinkedIn mention ("not LinkedIn") must NOT create a LinkedIn post
        neg_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create Instagram and Facebook drafts for CareerLaunch, not LinkedIn.",
            },
        )
        assert neg_turn.status_code == 200
        neg_posts = neg_turn.json()["assistant_message"]["structured_payload"]["posts"]
        assert [p["platform"] for p in neg_posts] == ["instagram", "facebook"]
        assert all(p["scheduled_time"] is None for p in neg_posts)

        # Explicit scheduling still sets scheduled_time when requested
        sched_turn = client.post(
            "/api/v1/chat/message",
            json={
                "session_id": sess_id,
                "message": "Create an Instagram draft for CareerLaunch and schedule it at 10:30 AM",
            },
        )
        assert sched_turn.status_code == 200
        sched_posts = sched_turn.json()["assistant_message"]["structured_payload"]["posts"]
        assert len(sched_posts) == 1
        assert sched_posts[0]["platform"] == "instagram"
        assert sched_posts[0]["scheduled_time"] is not None

        # Existing LinkedIn pending_approval post remains completely unchanged
        db.refresh(linkedin_post)
        assert linkedin_post.status == "pending_approval"
        assert linkedin_post.platform == "linkedin"
        assert linkedin_post.brand_name == "CareerLaunch"

    @pytest.mark.asyncio
    async def test_single_call_batch_generation_and_long_visual_prompt_preserved(self, monkeypatch):
        from app.services.content_generator import generate_batch_posts_with_ai
        import json as _json

        monkeypatch.setenv("NVIDIA_API_KEY", "test-fake-nvidia-key")
        monkeypatch.setenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")

        long_visual_prompt = (
            "Detailed studio editorial image of an organic solar farm at dawn " + ("x" * 600) + " end-of-prompt."
        )
        fake_posts = [
            {
                "platform": "instagram" if idx % 2 == 0 else "facebook",
                "headline": f"Day {idx + 1} Headline",
                "content": f"Day {idx + 1} multi-paragraph caption.\n\nSecond paragraph.",
                "hashtags": ["#EcoPulse", "#Solar"],
                "call_to_action": "Learn more today.",
                "visual_prompt": long_visual_prompt,
            }
            for idx in range(7)
        ]
        mock_choice = MagicMock()
        mock_choice.message.content = _json.dumps(fake_posts)
        mock_completion = MagicMock()
        mock_completion.choices = [mock_choice]

        mock_create = AsyncMock(return_value=mock_completion)
        mock_client = MagicMock()
        mock_client.chat.completions.create = mock_create

        slot_specs = [
            {"platform": "instagram" if i % 2 == 0 else "facebook", "scheduled_time": None, "day_label": f"Day {i + 1}"}
            for i in range(7)
        ]

        posts, ai_ms = await generate_batch_posts_with_ai(
            brand_name="EcoPulse Robotics",
            brand_voice="Practical",
            target_audience="Organic growers",
            content_type="Weekly Plan",
            hashtag_preferences=["#EcoPulse"],
            slot_specs=slot_specs,
            client=mock_client,
        )

        # Must invoke Nemotron ONCE for all 7 posts instead of 7 sequential calls
        assert mock_create.await_count == 1
        assert len(posts) == 7
        assert ai_ms >= 0.0
        # Visual prompt >500 chars must not be truncated
        assert posts[0]["image_metadata"]["prompt"] == long_visual_prompt

    def test_chat_timing_logs_and_streaming_endpoint(self, setup_upgrade_db, seed_strategy, caplog, monkeypatch):
        import logging

        caplog.set_level(logging.INFO)
        sess_res = client.post(
            "/api/v1/chat/sessions",
            json={"strategy_id": str(seed_strategy.id), "timezone": "Asia/Kolkata"},
        )
        assert sess_res.status_code == 201
        sess_id = sess_res.json()["id"]

        # 1. Verify /api/v1/chat/message returns timings and logs duration
        res = client.post(
            "/api/v1/chat/message",
            json={"session_id": sess_id, "message": "Show scheduled posts"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["timings"]["intent"] == "list_scheduled_posts"
        assert body["timings"]["backend_ms"] >= 0
        assert any("Chat turn completed" in rec.message for rec in caplog.records)

        # 2. Verify /api/v1/chat/message/stream streams SSE events progressively with mocked AI
        monkeypatch.setenv("NVIDIA_API_KEY", "test-fake-nvidia-key")
        monkeypatch.setenv("NVIDIA_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")

        async def fake_stream_ai(*args, **kwargs):
            yield {"type": "delta", "text": "# Positioning Idea\n\n"}
            yield {"type": "delta", "text": "- Lead with soil health\n- Show solar ROI"}
            yield {
                "type": "done",
                "text": "# Positioning Idea\n\n- Lead with soil health\n- Show solar ROI",
                "ai_ms": 12.5,
                "first_token_ms": 4.2,
            }

        with patch("app.services.chat_orchestrator.stream_chat_completion", side_effect=fake_stream_ai):
            with client.stream(
                "POST",
                "/api/v1/chat/message/stream",
                json={"session_id": sess_id, "message": "Give me positioning ideas for Instagram"},
            ) as stream_res:
                assert stream_res.status_code == 200
                raw_sse = "".join(stream_res.iter_text())

        assert "event: user_message" in raw_sse
        assert "event: status" in raw_sse
        assert "event: delta" in raw_sse
        assert "event: done" in raw_sse
        assert "Lead with soil health" in raw_sse

        # 3. Verify GET /sessions/{id}?limit=2 bounds loaded history chronologically
        detail_res = client.get(f"/api/v1/chat/sessions/{sess_id}?limit=2")
        assert detail_res.status_code == 200
        loaded_msgs = detail_res.json()["messages"]
        assert len(loaded_msgs) == 2
        assert loaded_msgs[0]["role"] == "user"
        assert loaded_msgs[1]["role"] == "assistant"
        assert "Lead with soil health" in loaded_msgs[1]["content"]


class TestAlembicMigrationRoundTrip:
    def test_alembic_upgrade_head_on_temp_sqlite(self, tmp_path, monkeypatch):
        from alembic import command
        from alembic.config import Config

        db_file = tmp_path / "alembic_check.db"
        db_url = f"sqlite:///{db_file.as_posix()}"
        monkeypatch.setenv("DATABASE_URL", db_url)

        cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        cfg.set_main_option("sqlalchemy.url", db_url)
        command.upgrade(cfg, "head")

        check_engine = create_engine(db_url)
        insp = inspect(check_engine)
        tables = set(insp.get_table_names())
        assert {"media_assets", "chat_sessions", "chat_messages"}.issubset(tables)

        auto_cols = {c["name"] for c in insp.get_columns("automations")}
        assert {"platforms", "end_date", "posts_per_day", "publish_mode", "retry_count"}.issubset(auto_cols)

        post_cols = {c["name"] for c in insp.get_columns("scheduled_posts")}
        assert {"occurrence_key", "image_metadata", "timezone", "retry_count", "next_retry_at"}.issubset(post_cols)
        check_engine.dispose()
