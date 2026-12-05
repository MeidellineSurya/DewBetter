"""Add a random ENCRYPTION_KEYS to backend/.env if it has none (DECISION_LOG.md D-051, D-057).

The key encrypts Google tokens and people's notes in the database. It is written to the file
and never printed. Keep a copy somewhere safe: without it, encrypted notes can't be read, and
everyone has to connect Google Calendar again.

    .venv/bin/python scripts/make_encryption_key.py

To replace a key instead, see scripts/rotate_encryption_keys.py.
"""

import re
from pathlib import Path

from cryptography.fernet import Fernet

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def main() -> None:
    text = ENV_FILE.read_text() if ENV_FILE.exists() else ""
    # TOKEN_ENCRYPTION_KEYS is the name used before Phase 11; the API still reads it.
    if re.search(r"^(TOKEN_)?ENCRYPTION_KEYS=\S", text, re.MULTILINE):
        print("An encryption key is already set; nothing changed.")
        return
    if text and not text.endswith("\n"):
        text += "\n"
    text += f"ENCRYPTION_KEYS={Fernet.generate_key().decode()}\n"
    ENV_FILE.write_text(text)
    ENV_FILE.chmod(0o600)  # readable by this user only
    print(f"Added ENCRYPTION_KEYS to {ENV_FILE}")


if __name__ == "__main__":
    main()
