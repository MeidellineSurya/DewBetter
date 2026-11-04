"""Access and refresh tokens (DECISION_LOG.md D-017).

Access token: a signed JWT, valid for 15 minutes by default. The API checks the signature
and expiry without a database lookup for the token itself.

Refresh token: a random string with no meaning of its own, valid for 30 days by default.
The server stores only its SHA-256 hash, and each one can be used once.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

from app.config import get_settings

ALGORITHM = "HS256"
ACCESS_TOKEN_TYPE = "access"


class InvalidTokenError(Exception):
    """The token is malformed, expired, wrongly signed, or the wrong type."""


def create_access_token(user_id: uuid.UUID, ttl: timedelta | None = None) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    ttl = ttl if ttl is not None else timedelta(minutes=settings.access_token_ttl_minutes)
    claims = {
        "sub": str(user_id),
        "type": ACCESS_TOKEN_TYPE,
        "iat": now,
        "exp": now + ttl,
    }
    return jwt.encode(claims, settings.jwt_secret.get_secret_value(), algorithm=ALGORITHM)


def decode_access_token(token: str) -> uuid.UUID:
    """Return the user ID in a valid access token, or raise InvalidTokenError."""
    try:
        claims = jwt.decode(
            token,
            get_settings().jwt_secret.get_secret_value(),
            # Pinning the algorithm blocks "alg: none" and algorithm-swap attacks.
            algorithms=[ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.PyJWTError as error:
        raise InvalidTokenError(str(error)) from error

    if claims["type"] != ACCESS_TOKEN_TYPE:
        raise InvalidTokenError("Not an access token")
    try:
        return uuid.UUID(claims["sub"])
    except ValueError as error:
        raise InvalidTokenError("Malformed subject") from error


def new_refresh_token() -> str:
    """256 bits of randomness, URL-safe."""
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """SHA-256, not argon2: the token is already 256 random bits, so it can't be guessed or
    looked up in a dictionary. Slow hashing only helps with low-entropy secrets like passwords."""
    return hashlib.sha256(token.encode()).hexdigest()
