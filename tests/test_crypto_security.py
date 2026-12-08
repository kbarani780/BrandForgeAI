"""
BrandForge AI — Cryptographic Token Encryption & Production Hardening Tests.

Tests:
1. Production with missing encryption secret (fails fast with RuntimeError).
2. Production with invalid encryption secret (fails fast with RuntimeError).
3. Production with valid Fernet key (succeeds, encrypts and decrypts).
4. Development mode without configured secret (logs warning, works with ephemeral dev key).
5. Development mode with secret passphrase (derives valid Fernet key).
6. Existing token compatibility (tokens encrypted with a known secret decrypt correctly).
7. Application lifespan fail-fast in production when TOKEN_ENCRYPTION_SECRET is missing or invalid.
8. Application lifespan startup success in production when valid secret is configured.
9. Token error shielding (exceptions do not leak secrets or tokens).
"""

import os
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.main import app
from app.services.crypto import (
    decrypt_token,
    encrypt_token,
    get_fernet_cipher,
    is_valid_fernet_key,
    validate_token_encryption_config,
)


class TestCryptoSecurityHardening:
    """Test suite for token encryption security hardening."""

    def test_fernet_key_validator(self):
        # Valid Fernet key (44 chars, 32 bytes base64)
        valid_key = Fernet.generate_key().decode("utf-8")
        assert is_valid_fernet_key(valid_key) is True

        # Invalid cases
        assert is_valid_fernet_key("") is False
        assert is_valid_fernet_key("short_secret") is False
        assert is_valid_fernet_key("not_base64_encoded_at_all_string_of_length_44_chars!") is False
        assert is_valid_fernet_key("A" * 44) is False  # 44 'A's decode to 33 bytes, not 32

    def test_production_missing_secret_raises_runtime_error(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.delenv("TOKEN_ENCRYPTION_SECRET", raising=False)

        with pytest.raises(RuntimeError) as exc_info:
            validate_token_encryption_config()
        assert "TOKEN_ENCRYPTION_SECRET must be configured" in str(exc_info.value)

        with pytest.raises(RuntimeError) as exc_info:
            encrypt_token("sensitive_oauth_token")
        assert "TOKEN_ENCRYPTION_SECRET must be configured" in str(exc_info.value)

    def test_production_invalid_secret_raises_runtime_error(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", "insecure-plain-text-passphrase")

        with pytest.raises(RuntimeError) as exc_info:
            validate_token_encryption_config()
        assert "TOKEN_ENCRYPTION_SECRET is invalid for production" in str(exc_info.value)

        with pytest.raises(RuntimeError) as exc_info:
            get_fernet_cipher()
        assert "TOKEN_ENCRYPTION_SECRET is invalid for production" in str(exc_info.value)

    def test_production_valid_secret_encrypts_and_decrypts(self, monkeypatch):
        valid_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", valid_key)

        # Startup check passes
        validate_token_encryption_config()

        # Encryption and decryption succeed
        raw_token = "EAABwzLixnjYBAK_valid_production_access_token_12345"
        encrypted = encrypt_token(raw_token)
        assert encrypted != raw_token
        assert raw_token not in encrypted

        decrypted = decrypt_token(encrypted)
        assert decrypted == raw_token

    def test_development_mode_fallback_works_with_warning(self, monkeypatch, caplog):
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.delenv("TOKEN_ENCRYPTION_SECRET", raising=False)

        raw_token = "dev_mode_token_sample_abc"
        with caplog.at_level("WARNING"):
            encrypted = encrypt_token(raw_token)
            assert encrypted != raw_token

            decrypted = decrypt_token(encrypted)
            assert decrypted == raw_token

        # Warning was logged informing developer
        assert any("TOKEN_ENCRYPTION_SECRET is not configured" in rec.message for rec in caplog.records)

    def test_development_mode_with_custom_secret(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", "custom_developer_passphrase_2026")

        raw_token = "custom_passphrase_token_123"
        encrypted = encrypt_token(raw_token)
        assert encrypted != raw_token
        assert decrypt_token(encrypted) == raw_token

    def test_token_encryption_and_decryption_compatibility(self, monkeypatch):
        # Known Fernet key
        fixed_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", fixed_key)

        # Pre-generate token using fixed key
        cipher = Fernet(fixed_key.encode("utf-8"))
        original = "IGQVJ_stored_token_from_previous_migration"
        ciphertext = cipher.encrypt(original.encode("utf-8")).decode("utf-8")

        # Decrypt using decrypt_token
        assert decrypt_token(ciphertext) == original

    def test_empty_token_returns_empty_string(self):
        assert encrypt_token("") == ""
        assert decrypt_token("") == ""

    def test_corrupted_token_raises_value_error_without_leaking_key(self, monkeypatch):
        valid_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", valid_key)

        with pytest.raises(ValueError) as exc_info:
            decrypt_token("gAAAAABcorrupted_not_a_valid_fernet_token")
        assert "Invalid or corrupted encrypted token." in str(exc_info.value)
        # Ensure secret key is not in exception message
        assert valid_key not in str(exc_info.value)

    def test_lifespan_startup_fails_in_production_if_secret_missing(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.delenv("TOKEN_ENCRYPTION_SECRET", raising=False)

        with pytest.raises(RuntimeError) as exc_info:
            with TestClient(app):
                pass
        assert "TOKEN_ENCRYPTION_SECRET must be configured" in str(exc_info.value)

    def test_lifespan_startup_succeeds_in_production_with_valid_key(self, monkeypatch):
        valid_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", valid_key)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://brandforge:testpass@db.internal:5432/brandforge")
        monkeypatch.setenv("CORS_ORIGINS", "https://production.brandforge.ai")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")

        with TestClient(app) as test_client:
            res = test_client.get("/health")
            assert res.status_code == 200
            assert res.json()["status"] == "healthy"
