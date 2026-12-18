"""Password hashing, JWT access tokens and refresh-token helpers."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from ..config import get_settings

logger = logging.getLogger(__name__)

_hasher = PasswordHasher()
_DEV_SECRET = "architectai-dev-secret-change-me"
_warned_about_secret = False


def jwt_secret() -> str:
    global _warned_about_secret
    settings = get_settings()
    if settings.jwt_secret:
        return settings.jwt_secret
    if settings.env.lower() == "production":
        raise RuntimeError(
            "JWT_SECRET must be configured when ENV=production."
        )
    if not _warned_about_secret:
        logger.warning(
            "JWT_SECRET is not set; using an insecure development fallback. "
            "Configure JWT_SECRET before deploying."
        )
        _warned_about_secret = True
    return _DEV_SECRET


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    settings = get_settings()
    issued_at = datetime.now(timezone.utc)
    expires_in = settings.access_token_ttl_minutes * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "iat": int(issued_at.timestamp()),
        "exp": int((issued_at + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, jwt_secret(), algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(token: str) -> dict[str, Any]:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            jwt_secret(),
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as error:
        raise ValueError("Invalid or expired access token.") from error
    if payload.get("type") != "access":
        raise ValueError("The token is not an access token.")
    if not payload.get("sub"):
        raise ValueError("The token has no subject.")
    return payload


def new_refresh_token() -> tuple[str, str]:
    """Return (raw token, sha256 hash). Only the hash is stored."""
    raw = secrets.token_urlsafe(48)
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def refresh_expiry() -> datetime:
    settings = get_settings()
    return datetime.now(timezone.utc) + timedelta(
        days=settings.refresh_token_ttl_days
    )


def new_csrf_token() -> str:
    """Signed double-submit token: nonce plus HMAC signature.

    Cookies injected by an attacker cannot carry a valid signature, so a forged
    cookie value is rejected even if header and cookie match.
    """
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(
        _csrf_key(), nonce.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return f"{nonce}.{signature}"


def verify_csrf_token(token: str) -> bool:
    if not token or "." not in token:
        return False
    nonce, signature = token.rsplit(".", 1)
    expected = hmac.new(
        _csrf_key(), nonce.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(signature, expected)


def _csrf_key() -> bytes:
    return hmac.new(
        jwt_secret().encode("utf-8"),
        b"architectai-csrf-v1",
        hashlib.sha256,
    ).digest()


def constant_time_equal(first: str, second: str) -> bool:
    return hmac.compare_digest(first, second)
