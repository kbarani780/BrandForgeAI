"""
Test isolation: the suite must never read real credentials from .env or call live services.

``app`` modules call ``load_dotenv()`` (override=False), so any variable already present in the
process environment wins. We pre-set every key found in the project's .env files to an empty
string *before* the app is imported, and force safe defaults for the storage/image settings.
"""

import os
import tempfile
from pathlib import Path

from dotenv import dotenv_values

_ROOT = Path(__file__).resolve().parents[1]

for _name in (".env", ".env.example", ".env.render.example"):
    _file = _ROOT / _name
    if _file.exists():
        for _key in dotenv_values(_file, encoding="utf-8-sig"):
            os.environ.setdefault(_key, "")

_TMP = tempfile.mkdtemp(prefix="brandforge_tests_")
os.environ.update(
    {
        "ENVIRONMENT": "test",
        "DATABASE_URL": f"sqlite:///{Path(_TMP, 'default_test.db').as_posix()}",
        "MEDIA_STORAGE_PROVIDER": "local",
        "MEDIA_STORAGE_DIR": str(Path(_TMP, "media")),
        "GETPRONTO_API_KEY": "",
        "NVIDIA_API_KEY": "",
        "IMAGE_PROVIDER": "local_card",
        "IMAGE_AUTO_GENERATE": "false",
        "ENABLE_BACKGROUND_SCHEDULER": "false",
        "CORS_ORIGINS": "http://localhost:3000,http://127.0.0.1:3000",
        "FACEBOOK_OAUTH_SESSION_DIR": str(Path(_TMP, "fb_sessions")),
    }
)


def make_test_owner():
    """Returns a synthetic global Owner User for isolated route-level tests."""
    import uuid
    from datetime import datetime, timezone
    from app.database.models import User

    return User(
        id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
        email="test-owner@brandforge.ai",
        password_hash="not-used",
        full_name="Test Owner",
        global_role="owner",
        is_active=True,
        email_verified=True,
        token_version=1,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
