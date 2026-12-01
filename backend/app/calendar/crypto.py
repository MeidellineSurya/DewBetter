"""Encrypting Google tokens before they reach the database (DECISION_LOG.md D-051).

Fernet is authenticated symmetric encryption (AES-CBC plus HMAC) from the `cryptography`
package. The keys live in the environment, so a copy of the database alone is useless.
"""

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from app.config import get_settings


class TokenDecryptionError(Exception):
    """The stored value was encrypted with a key this server no longer has, or was altered."""


def _cipher() -> MultiFernet:
    keys = get_settings().token_encryption_keys
    if keys is None:
        raise RuntimeError("TOKEN_ENCRYPTION_KEYS is not set")
    # The first key encrypts; every key decrypts. That is how a key is rotated.
    return MultiFernet(
        [Fernet(key.strip()) for key in keys.get_secret_value().split(",") if key.strip()]
    )


def encrypt(plain: str) -> str:
    return _cipher().encrypt(plain.encode()).decode()


def decrypt(stored: str) -> str:
    try:
        return _cipher().decrypt(stored.encode()).decode()
    except InvalidToken as error:
        raise TokenDecryptionError("stored token cannot be decrypted") from error
