"""Encryption at rest (app/security/crypto.py), with keys made for the test."""

import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from app.config import get_settings
from app.security.crypto import DecryptionError, decrypt, encrypt


def use_keys(monkeypatch: pytest.MonkeyPatch, *keys: str) -> None:
    monkeypatch.setattr(get_settings(), "encryption_keys", SecretStr(",".join(keys)))


def test_round_trip_and_no_two_alike(monkeypatch: pytest.MonkeyPatch) -> None:
    use_keys(monkeypatch, Fernet.generate_key().decode())
    first, second = encrypt("secret"), encrypt("secret")
    assert decrypt(first) == decrypt(second) == "secret"
    assert first != second and "secret" not in first


def test_replacing_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    use_keys(monkeypatch, old)
    stored = encrypt("secret")
    use_keys(monkeypatch, new, old)  # the new key in front; the old one still reads
    assert decrypt(stored) == "secret"
    use_keys(monkeypatch, new)  # the old key retired: the person must connect again
    with pytest.raises(DecryptionError):
        decrypt(stored)


def test_an_altered_value_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    use_keys(monkeypatch, Fernet.generate_key().decode())
    stored = encrypt("secret")
    flipped = stored[:-6] + ("A" if stored[-6] != "A" else "B") + stored[-5:]
    with pytest.raises(DecryptionError):
        decrypt(flipped)
