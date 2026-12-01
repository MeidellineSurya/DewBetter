"""Add a random TOKEN_ENCRYPTION_KEYS to backend/.env if it has none (DECISION_LOG.md D-051).

The key encrypts Google tokens in the database. It is written to the file and never printed.
Losing it is not a disaster: everyone just has to connect Google Calendar again.

    .venv/bin/python scripts/make_calendar_key.py
"""

import re
from pathlib import Path

from cryptography.fernet import Fernet

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def main() -> None:
    text = ENV_FILE.read_text() if ENV_FILE.exists() else ""
    if re.search(r"^TOKEN_ENCRYPTION_KEYS=\S", text, re.MULTILINE):
        print("TOKEN_ENCRYPTION_KEYS is already set; nothing changed.")
        return
    if text and not text.endswith("\n"):
        text += "\n"
    text += f"TOKEN_ENCRYPTION_KEYS={Fernet.generate_key().decode()}\n"
    ENV_FILE.write_text(text)
    ENV_FILE.chmod(0o600)  # readable by this user only
    print(f"Added TOKEN_ENCRYPTION_KEYS to {ENV_FILE}")


if __name__ == "__main__":
    main()
