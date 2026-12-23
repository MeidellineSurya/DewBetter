"""Encrypting values before they reach the database (DECISION_LOG.md D-051, D-057).

Fernet is authenticated symmetric encryption (AES-CBC plus HMAC) from the `cryptography`
package. The keys live in the environment, so a copy of the database alone is useless.

What is encrypted: Google tokens and the PKCE verifier (D-051), and the free text people write
about themselves: why they avoid an ingredient, their notes on a product, and their own
never-together notes (D-057), the wishes they give the planner and what was read from them
(D-062), and the planner's trace text, which can quote those wishes (D-065). Passwords and
DewBetter's refresh tokens are hashed instead, because they never need to be read back.

Every encrypted value starts "gAAAAA" (Fernet's version byte and a timestamp), and the database
refuses anything else in these columns, so a code path that forgot to encrypt fails loudly.
"""

import json
import logging

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.config import get_settings

logger = logging.getLogger(__name__)

FERNET_PREFIX = "gAAAAA"
# Every column stored encrypted, as (table, its primary key, column).
# scripts/rotate_encryption_keys.py re-encrypts all of them when a key is replaced.
ENCRYPTED_COLUMNS = (
    ("avoided_ingredients", "id", "reason"),
    ("products", "id", "notes"),
    ("product_conflicts", "id", "note"),
    ("google_connections", "user_id", "refresh_token"),
    ("google_connections", "user_id", "access_token"),
    ("google_connect_attempts", "id", "code_verifier"),
    ("plans", "id", "wishes"),
    ("plans", "id", "wishes_read"),
    ("plan_steps", "id", "text"),
)
UNREADABLE = "(This can’t be read: it was saved with an encryption key this server no longer has.)"


class DecryptionError(Exception):
    """The stored value was encrypted with a key this server no longer has, or was altered."""


def cipher() -> MultiFernet:
    keys = get_settings().encryption_keys
    if keys is None:
        raise RuntimeError("ENCRYPTION_KEYS is not set. Run `make encryption-key`.")
    # The first key encrypts; every key decrypts. That is how a key is replaced.
    return MultiFernet(
        [Fernet(key.strip()) for key in keys.get_secret_value().split(",") if key.strip()]
    )


def encrypt(plain: str) -> str:
    return cipher().encrypt(plain.encode()).decode()


def decrypt(stored: str) -> str:
    try:
        return cipher().decrypt(stored.encode()).decode()
    except InvalidToken as error:
        raise DecryptionError("stored value cannot be decrypted") from error


def encrypted_check(column: str) -> str:
    """SQL for a CHECK constraint: the column is empty or holds an encrypted value."""
    return f"{column} IS NULL OR {column} LIKE '{FERNET_PREFIX}%'"


class EncryptedText(TypeDecorator):
    """A text column stored encrypted, and read back as plain text.

    Only for values that are shown, never searched or compared in SQL: the stored form of the
    same text differs every time. A value that can't be decrypted (its key was retired) reads
    as a short explanation instead of failing the whole page.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:
        return None if value is None else encrypt(value)

    def process_result_value(self, value: str | None, dialect) -> str | None:
        if value is None:
            return None
        try:
            return decrypt(value)
        except DecryptionError:
            logger.warning("A stored value could not be decrypted with the current keys")
            return UNREADABLE


class EncryptedJSON(EncryptedText):
    """A JSON value stored encrypted: for structured data drawn from a person's own words,
    like the wishes read from what they wrote (D-062)."""

    cache_ok = True

    def process_bind_param(self, value, dialect) -> str | None:
        return None if value is None else super().process_bind_param(json.dumps(value), dialect)

    def process_result_value(self, value, dialect):
        text = super().process_result_value(value, dialect)
        if text is None or text == UNREADABLE:
            return None
        return json.loads(text)
