"""
Tests for Get Pronto public media hosting (presign -> binary PUT -> confirm),
reconciliation on uncertain confirm, SHA-256 duplicate upload protection,
existing asset & batch sync, missing historical files, image replacement,
local fallback, and Instagram/Facebook publishing preparation.
"""

import base64
import struct
import zlib
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import MediaAsset, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.crypto import encrypt_token
from app.services.image_generator import save_media_asset_bytes
from app.services.media_storage import (
    PublicUploadResult,
    get_media_storage_config,
    get_media_storage_status,
    upload_bytes_to_getpronto,
)
from app.services.publisher.facebook import FacebookPublisher
from app.services.publisher.instagram import InstagramPublisher
from app.services.publisher.manager import publishing_manager


def _make_valid_png(width: int = 1024, height: int = 1024) -> bytes:
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    raw_scanline = b"\x00" + b"\x11\x22\x33"
    idat_data = zlib.compress(raw_scanline)
    idat_crc = zlib.crc32(b"IDAT" + idat_data) & 0xFFFFFFFF
    idat = struct.pack(">I", len(idat_data)) + b"IDAT" + idat_data + struct.pack(">I", idat_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return sig + ihdr + idat + iend


@pytest.fixture(name="test_db")
def fixture_test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(name="client")
def fixture_client(test_db):
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    yield TestClient(app)
    app.dependency_overrides.clear()


def _set_getpronto_env(monkeypatch):
    monkeypatch.setenv("MEDIA_STORAGE_PROVIDER", "getpronto")
    monkeypatch.setenv("GETPRONTO_API_KEY", "gp_test_secret_key_never_leak")
    monkeypatch.setenv("GETPRONTO_BASE_URL", "https://api.getpronto.io/v1")
    monkeypatch.setenv("GETPRONTO_FOLDER", "brandforge")


class TestGetProntoPresignUploadConfirm:
    def test_missing_api_key_and_safe_status(self, monkeypatch):
        monkeypatch.setenv("MEDIA_STORAGE_PROVIDER", "getpronto")
        monkeypatch.delenv("GETPRONTO_API_KEY", raising=False)
        cfg = get_media_storage_config()
        assert cfg["configured"] is False
        assert "GETPRONTO_API_KEY" in (cfg["config_error"] or "")

        _set_getpronto_env(monkeypatch)
        status_info = get_media_storage_status()
        assert status_info["storage_provider"] == "getpronto"
        assert status_info["storage_configured"] is True
        assert "gp_test_secret_key_never_leak" not in str(status_info)

    def test_successful_presign_binary_put_confirm_and_url_validation(self, monkeypatch):
        _set_getpronto_env(monkeypatch)
        calls = []
        captured_presign = {}

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, str(request.url)))
            if request.url.path.endswith("/upload/presign"):
                assert request.headers.get("Authorization") == "ApiKey gp_test_secret_key_never_leak"
                import json as _json

                captured_presign.update(_json.loads(request.content.decode("utf-8")))
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://upload.getpronto.io/signed/abc123",
                        "pendingUploadId": "pend_abc123",
                    },
                )
            if "upload.getpronto.io" in str(request.url) and request.method == "PUT":
                assert "Authorization" not in request.headers
                assert request.headers.get("Content-Type") == "image/png"
                return httpx.Response(200)
            if request.url.path.endswith("/upload/confirm"):
                assert request.headers.get("Authorization") == "ApiKey gp_test_secret_key_never_leak"
                import json as _json

                body = _json.loads(request.content.decode("utf-8"))
                assert body["pendingUploadId"] == "pend_abc123"
                return httpx.Response(
                    200,
                    json={
                        "file": {
                            "id": "file_abc123",
                            "secureUrl": "https://cdn.getpronto.io/brandforge/abc123.png",
                            "rawUrl": "https://cdn.getpronto.io/raw/abc123.png",
                        }
                    },
                )
            if "cdn.getpronto.io" in str(request.url) and request.method == "HEAD":
                assert "Authorization" not in request.headers
                return httpx.Response(200, headers={"content-type": "image/png"})
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
            res = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                storage_key_hint="brandforge/hash123.png",
                client=http_client,
            )

        assert res.ok is True
        assert res.storage_provider == "getpronto"
        assert res.storage_key == "brandforge/hash123.png"
        assert res.public_url == "https://cdn.getpronto.io/brandforge/abc123.png"
        assert captured_presign["filename"] == "post.png"
        assert captured_presign["mimetype"] == "image/png"
        assert captured_presign["folderName"] == "brandforge"
        assert captured_presign["customFilename"] == "hash123.png"
        assert [c[0] for c in calls] == ["POST", "PUT", "POST", "HEAD"]

    def test_invalid_credentials_401_and_quota_402(self, monkeypatch):
        _set_getpronto_env(monkeypatch)

        def auth_fail_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "Invalid API key gp_test_secret_key_never_leak"})

        with httpx.Client(transport=httpx.MockTransport(auth_fail_handler)) as http_client:
            res_401 = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                client=http_client,
            )
        assert res_401.ok is False
        assert "401" in (res_401.error_message or "")
        assert "gp_test_secret_key_never_leak" not in (res_401.error_message or "")

        def quota_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(402, json={"error": "Free plan quota exceeded"})

        with httpx.Client(transport=httpx.MockTransport(quota_handler)) as http_client:
            res_402 = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                client=http_client,
            )
        assert res_402.ok is False
        assert "quota" in (res_402.error_message or "").lower()

    def test_confirm_timeout_returns_uncertain_without_repeating_presign(self, monkeypatch):
        _set_getpronto_env(monkeypatch)
        presign_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal presign_count
            if request.url.path.endswith("/upload/presign"):
                presign_count += 1
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://upload.getpronto.io/signed/xyz",
                        "pendingUploadId": "pend_xyz",
                    },
                )
            if "upload.getpronto.io" in str(request.url) and request.method == "PUT":
                return httpx.Response(200)
            if request.url.path.endswith("/upload/confirm"):
                raise httpx.ReadTimeout("Confirm timed out")
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
            res = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                client=http_client,
            )

        assert res.ok is False
        assert res.uncertain is True
        assert presign_count == 1
        assert "timed out" in (res.error_message or "").lower()

    def test_failed_confirmation_invalid_url_and_unauthenticated_probe_failure(self, monkeypatch):
        _set_getpronto_env(monkeypatch)

        def bad_url_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/upload/presign"):
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://upload.getpronto.io/signed/bad",
                        "pendingUploadId": "pend_bad",
                    },
                )
            if request.method == "PUT":
                return httpx.Response(200)
            if request.url.path.endswith("/upload/confirm"):
                return httpx.Response(
                    200,
                    json={"file": {"id": "file_bad", "secureUrl": "http://localhost/bad.png"}},
                )
            return httpx.Response(500)

        with httpx.Client(transport=httpx.MockTransport(bad_url_handler)) as http_client:
            res = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                client=http_client,
            )
        assert res.ok is False
        assert "valid public https" in (res.error_message or "").lower()

        def unreachable_cdn_handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/upload/presign"):
                return httpx.Response(
                    200,
                    json={
                        "uploadUrl": "https://upload.getpronto.io/signed/unreach",
                        "pendingUploadId": "pend_unreach",
                    },
                )
            if request.method == "PUT":
                return httpx.Response(200)
            if request.url.path.endswith("/upload/confirm"):
                return httpx.Response(
                    200,
                    json={"file": {"id": "file_u", "secureUrl": "https://cdn.getpronto.io/brandforge/private.png"}},
                )
            if "cdn.getpronto.io" in str(request.url):
                return httpx.Response(403)
            return httpx.Response(404)

        with httpx.Client(transport=httpx.MockTransport(unreachable_cdn_handler)) as http_client:
            res2 = upload_bytes_to_getpronto(
                filename="post.png",
                data=_make_valid_png(),
                content_type="image/png",
                client=http_client,
            )
        assert res2.ok is False
        assert "403" in (res2.error_message or "")


class TestSyncReplacementAndMetaPreparation:
    def test_duplicate_upload_protection_and_persistence(self, test_db, tmp_path, monkeypatch):
        monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path))
        _set_getpronto_env(monkeypatch)
        png_bytes = _make_valid_png(1024, 1024)
        upload_calls = 0

        def fake_upload(*, filename, data, content_type, storage_key_hint=None, **kwargs):
            nonlocal upload_calls
            upload_calls += 1
            return PublicUploadResult(
                ok=True,
                storage_provider="getpronto",
                storage_key=storage_key_hint,
                public_url=f"https://cdn.getpronto.io/{storage_key_hint}",
            )

        with patch("app.services.media_storage.upload_bytes_to_getpronto", side_effect=fake_upload):
            a1 = save_media_asset_bytes(
                test_db,
                data=png_bytes,
                filename="one.png",
                mime_type="image/png",
                provider="cloudflare",
                platform_target="instagram",
                brand_name="Acme",
                width=1024,
                height=1024,
            )
            a2 = save_media_asset_bytes(
                test_db,
                data=png_bytes,
                filename="one-retry.png",
                mime_type="image/png",
                provider="cloudflare",
                platform_target="instagram",
                brand_name="Acme",
                width=1024,
                height=1024,
            )

        assert upload_calls == 1
        assert a1.storage_provider == "getpronto"
        assert a1.public_upload_status == "public_ready"
        assert a1.public_uploaded_at is not None
        assert a2.public_url == a1.public_url

        test_db.expire_all()
        reloaded = test_db.get(MediaAsset, a1.id)
        assert reloaded is not None
        assert reloaded.public_url == a1.public_url
        assert reloaded.storage_key == a1.storage_key

    def test_sync_existing_and_missing_historical_file_and_batch(self, client, test_db, tmp_path, monkeypatch):
        monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path))
        _set_getpronto_env(monkeypatch)

        local_file = tmp_path / "hist.png"
        local_file.write_bytes(_make_valid_png(1024, 1024))

        existing_asset = MediaAsset(
            filename="hist.png",
            storage_path=str(local_file),
            storage_provider="local",
            public_upload_status="local_only",
            mime_type="image/png",
            width=1024,
            height=1024,
            provider="uploaded",
        )
        missing_asset = MediaAsset(
            filename="missing.png",
            storage_path=str(tmp_path / "does_not_exist.png"),
            storage_provider="local",
            public_upload_status="local_only",
            mime_type="image/png",
            width=1024,
            height=1024,
            provider="uploaded",
        )
        test_db.add_all([existing_asset, missing_asset])
        test_db.commit()
        test_db.refresh(existing_asset)
        test_db.refresh(missing_asset)

        with patch(
            "app.services.media_storage.upload_bytes_to_getpronto",
            return_value=PublicUploadResult(
                ok=True,
                storage_provider="getpronto",
                storage_key="brandforge/hist.png",
                public_url="https://cdn.getpronto.io/brandforge/hist.png",
            ),
        ):
            batch_resp = client.post("/api/v1/media/sync-public-batch", json={"limit": 10})

        assert batch_resp.status_code == 200, batch_resp.text
        batch_data = batch_resp.json()
        assert batch_data["processed"] == 2
        assert batch_data["synced"] == 1
        assert batch_data["failed"] == 1

        test_db.expire_all()
        assert test_db.get(MediaAsset, existing_asset.id).public_upload_status == "public_ready"
        assert local_file.is_file()  # Original local file preserved
        missing_refreshed = test_db.get(MediaAsset, missing_asset.id)
        assert missing_refreshed.public_upload_status == "failed"
        assert "missing" in (missing_refreshed.last_sync_error or "").lower()

    def test_image_replacement_preserves_old_image_on_failure(self, client, test_db, tmp_path, monkeypatch):
        monkeypatch.setenv("MEDIA_STORAGE_DIR", str(tmp_path))
        _set_getpronto_env(monkeypatch)
        png_b64 = base64.b64encode(_make_valid_png(1024, 1024)).decode("ascii")

        post = ScheduledPost(
            brand_name="Acme",
            platform="instagram",
            content="Replacement test",
            media_urls=["https://cdn.getpronto.io/brandforge/original.png"],
            image_metadata={
                "status": "generated",
                "public_upload_status": "public_ready",
                "public_https_url": "https://cdn.getpronto.io/brandforge/original.png",
            },
            status="approved",
            approval_status="approved",
            publish_mode="auto",
        )
        test_db.add(post)
        test_db.commit()
        test_db.refresh(post)

        with patch(
            "app.services.image_generator.image_generation_service.generate_for_post"
        ) as mock_gen:
            from app.services.image_generator import ImageGenerationResult

            mock_gen.return_value = ImageGenerationResult(
                status="failed",
                provider="cloudflare",
                message="Image generation failed",
                error_code="service_error",
            )
            resp = client.post(
                f"/api/v1/media/posts/{post.id}/generate",
                json={"force_regenerate": True, "async_mode": False},
            )
        assert resp.status_code == 200
        test_db.expire_all()
        refreshed = test_db.get(ScheduledPost, post.id)
        assert refreshed.media_urls == ["https://cdn.getpronto.io/brandforge/original.png"]

        # Valid replacement upload updates post
        with patch(
            "app.services.media_storage.upload_bytes_to_getpronto",
            return_value=PublicUploadResult(
                ok=True,
                storage_provider="getpronto",
                storage_key="brandforge/replacement.png",
                public_url="https://cdn.getpronto.io/brandforge/replacement.png",
            ),
        ):
            up = client.post(
                "/api/v1/media/upload",
                json={
                    "filename": "new.png",
                    "mime_type": "image/png",
                    "data_base64": png_b64,
                    "post_id": str(post.id),
                    "platform_target": "instagram",
                },
            )
        assert up.status_code == 201
        test_db.expire_all()
        assert test_db.get(ScheduledPost, post.id).media_urls == [
            "https://cdn.getpronto.io/brandforge/replacement.png"
        ]

    @pytest.mark.asyncio
    async def test_instagram_and_facebook_publishing_preparation_with_getpronto_url(self, test_db):
        ig_acc = SocialAccount(
            platform="instagram",
            account_name="Acme IG",
            account_id="17841400000111",
            access_token=encrypt_token("ig_token_xyz_12345"),
            is_active=True,
            account_type="business",
            publishing_supported=True,
        )
        fb_acc = SocialAccount(
            platform="facebook",
            account_name="Acme FB",
            account_id="999000111",
            access_token=encrypt_token("fb_token_xyz_12345"),
            is_active=True,
            account_type="page",
            publishing_supported=True,
            verified_scopes=["pages_manage_posts"],
        )
        test_db.add_all([ig_acc, fb_acc])
        test_db.commit()
        test_db.refresh(ig_acc)
        test_db.refresh(fb_acc)

        ig_post = ScheduledPost(
            brand_name="Acme",
            platform="instagram",
            content="IG GetPronto check",
            media_urls=["https://cdn.getpronto.io/brandforge/ig.png"],
            image_metadata={
                "status": "generated",
                "public_upload_status": "public_ready",
                "public_https_url": "https://cdn.getpronto.io/brandforge/ig.png",
                "dimensions": {"width": 1024, "height": 1024, "format": "png", "validated": True},
            },
            status="approved",
            approval_status="approved",
            publish_mode="auto",
            social_account_id=ig_acc.id,
            scheduled_time=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        fb_post = ScheduledPost(
            brand_name="Acme",
            platform="facebook",
            content="FB GetPronto check",
            media_urls=["https://cdn.getpronto.io/brandforge/fb.png"],
            image_metadata={
                "status": "generated",
                "public_upload_status": "public_ready",
                "public_https_url": "https://cdn.getpronto.io/brandforge/fb.png",
                "dimensions": {"width": 1536, "height": 1024, "format": "png", "validated": True},
            },
            status="approved",
            approval_status="approved",
            publish_mode="auto",
            social_account_id=fb_acc.id,
            scheduled_time=datetime.now(timezone.utc) + timedelta(minutes=10),
        )
        test_db.add_all([ig_post, fb_post])
        test_db.commit()

        def meta_and_media_handler(request: httpx.Request) -> httpx.Response:
            url_str = str(request.url)
            if "cdn.getpronto.io" in url_str:
                return httpx.Response(200, headers={"content-type": "image/png"})
            if "/media_publish" in url_str:
                return httpx.Response(200, json={"id": "ig_pub_1"})
            if url_str.endswith("/media") or "/media?" in url_str:
                return httpx.Response(200, json={"id": "creation_1"})
            if "creation_1" in url_str:
                return httpx.Response(200, json={"status_code": "FINISHED"})
            if "ig_pub_1" in url_str:
                return httpx.Response(200, json={"permalink": "https://instagram.com/p/1"})
            if "/feed" in url_str:
                return httpx.Response(200, json={"id": "999000111_555"})
            if "999000111_555" in url_str:
                return httpx.Response(200, json={"permalink_url": "https://facebook.com/555"})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(meta_and_media_handler)) as mock_client:
            ig_res = await InstagramPublisher().publish(
                ig_post, ig_acc, client=mock_client, verify_media_reachability=True, poll_interval_seconds=0.0
            )
            fb_res = await FacebookPublisher().publish(
                fb_post, fb_acc, client=mock_client, verify_media_reachability=True
            )

        assert ig_res.success is True
        assert ig_res.platform_post_id == "ig_pub_1"
        assert fb_res.success is True
        assert fb_res.platform_post_id == "999000111_555"
