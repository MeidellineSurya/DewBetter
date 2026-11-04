"""Password hashing with argon2id (DECISION_LOG.md D-018).

argon2-cffi's defaults follow RFC 9106's low-memory profile: 3 passes over 64 MiB with
4 lanes. Each hash also embeds its own random salt and parameters, so old hashes keep
verifying after the defaults change, and needs_rehash() says when to upgrade one.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

_hasher = PasswordHasher()

# Verified against when the email doesn't exist, so a login for an unknown email costs the
# same time as one with a wrong password. Otherwise response time reveals who has an account.
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def burn_verification_time(password: str) -> None:
    """Do the work of a real verification and discard the result."""
    verify_password(password, _DUMMY_HASH)


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)
