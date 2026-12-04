"""
BrandForge AI — Cryptographic Token Encryption Service.

Encrypts and decrypts OAuth tokens at rest using AES-128/256 via Fernet.
Guarantees sensitive third-party tokens are never stored as plain text.

Security Invariants:
- In production (ENVIRONMENT=production), TOKEN_ENCRYPTION_SECRET is mandatory and must be a valid Fernet key.
- In development/testing, an ephemeral session key or derived development key is used with an explicit warning.
- Raw keys and decrypted secrets are never logged or exposed.
"""

import base64
import hashlib
import logging
import os
from typing import Optional
from cryptography.fernet import Fernet, InvalidToken

logger = logging.getLogger(__name__)

# Ephemeral in-memory key for local development / testing when TOKEN_ENCRYPTION_SECRET is unset
_DEV_EPHEMERAL_KEY: Optional[bytes] = None


def _get_dev_ephemeral_key() -> bytes:
    """Generates or returns a process-scoped ephemeral Fernet key for development/test mode."""
    global _DEV_EPHEMERAL_KEY
    if _DEV_EPHEMERAL_KEY is None:
        _DEV_EPHEMERAL_KEY = Fernet.generate_key()
    return _DEV_EPHEMERAL_KEY


def is_production() -> bool:
    """Returns True if the application is running in production mode."""
    env = os.getenv("ENVIRONMENT", "").strip().lower()
    return env in ("production", "prod")


def is_valid_fernet_key(key_str: str) -> bool:
    """
    Validates whether a string is a standard 32-byte URL-safe base64-encoded Fernet key.
    """
    if not key_str or not isinstance(key_str, str):
        return False
    raw = key_str.strip().encode("utf-8")
    if len(raw) != 44:
        return False
    try:
        decoded = base64.urlsafe_b64decode(raw)
        if len(decoded) != 32:
            return False
        Fernet(raw)
        return True
    except Exception:
        return False


def _derive_fernet_key(secret: str) -> bytes:
    """
    Derives a valid 32-byte URL-safe base64 Fernet key from any arbitrary secret string.
    If already a valid 44-char Fernet key, returns it directly.
    Otherwise, deterministically derives 32 bytes using SHA-256 for backward compatibility.
    """
    secret_bytes = secret.strip().encode("utf-8")
    try:
        if len(secret_bytes) == 44:
            decoded = base64.urlsafe_b64decode(secret_bytes)
            if len(decoded) == 32:
                return secret_bytes
    except Exception:
        pass

    digest = hashlib.sha256(secret_bytes).digest()
    return base64.urlsafe_b64encode(digest)


def validate_token_encryption_config() -> None:
    """
    Validates token encryption configuration during application startup.
    Fails fast with RuntimeError in production if TOKEN_ENCRYPTION_SECRET is missing or invalid.
    """
    if is_production():
        secret = os.getenv("TOKEN_ENCRYPTION_SECRET", "").strip()
        if not secret:
            logger.critical("Security check failed: TOKEN_ENCRYPTION_SECRET is missing in production.")
            raise RuntimeError(
                "TOKEN_ENCRYPTION_SECRET must be configured when ENVIRONMENT=production. "
                "Generate a key with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        if not is_valid_fernet_key(secret):
            logger.critical("Security check failed: TOKEN_ENCRYPTION_SECRET is invalid for production.")
            raise RuntimeError(
                "TOKEN_ENCRYPTION_SECRET is invalid for production. "
                "It must be a 32-byte URL-safe base64 Fernet key (44 characters). "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )


def get_fernet_cipher() -> Fernet:
    """
    Initializes a Fernet cipher instance based on environment rules.
    - In production: strictly requires a valid 32-byte Fernet key in TOKEN_ENCRYPTION_SECRET.
    - In development/test: uses TOKEN_ENCRYPTION_SECRET if set, or an ephemeral development key with a logged warning.
    """
    secret = os.getenv("TOKEN_ENCRYPTION_SECRET", "").strip()

    if is_production():
        if not secret:
            logger.critical("TOKEN_ENCRYPTION_SECRET is missing in production environment.")
            raise RuntimeError(
                "TOKEN_ENCRYPTION_SECRET must be configured when ENVIRONMENT=production. "
                "Generate a key with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        if not is_valid_fernet_key(secret):
            logger.critical("TOKEN_ENCRYPTION_SECRET is invalid in production environment.")
            raise RuntimeError(
                "TOKEN_ENCRYPTION_SECRET is invalid for production. "
                "It must be a 32-byte URL-safe base64 Fernet key (44 characters). "
                "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
            )
        return Fernet(secret.encode("utf-8"))

    # Development or testing mode
    if secret:
        key = _derive_fernet_key(secret)
        return Fernet(key)

    # In development/test with no secret configured: use process-scoped ephemeral key
    logger.warning(
        "TOKEN_ENCRYPTION_SECRET is not configured in %s environment. "
        "Using an ephemeral development key. Set TOKEN_ENCRYPTION_SECRET in .env for persistent token encryption across restarts.",
        os.getenv("ENVIRONMENT", "development") or "development",
    )
    return Fernet(_get_dev_ephemeral_key())


def encrypt_token(raw_token: str) -> str:
    """
    Encrypts a plaintext token into a secure ciphertext string.
    Never exposes raw tokens in return values or exceptions.
    """
    if not raw_token:
        return ""
    cipher = get_fernet_cipher()
    encrypted_bytes = cipher.encrypt(raw_token.encode("utf-8"))
    return encrypted_bytes.decode("utf-8")


def decrypt_token(encrypted_token: str) -> str:
    """
    Decrypts a ciphertext string back into the original plaintext token.
    Raises ValueError if decryption fails or ciphertext has been tampered with.
    Never exposes tokens or encryption keys in error messages.
    """
    if not encrypted_token:
        return ""
    cipher = get_fernet_cipher()
    try:
        decrypted_bytes = cipher.decrypt(encrypted_token.encode("utf-8"))
        return decrypted_bytes.decode("utf-8")
    except InvalidToken as exc:
        logger.error("Failed to decrypt OAuth token: invalid token or secret mismatch.")
        raise ValueError("Invalid or corrupted encrypted token.") from exc
