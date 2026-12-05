"""Re-encrypt every encrypted value with the first key in ENCRYPTION_KEYS (DECISION_LOG.md D-057).

Replacing a key:
    1. Put a new key in front: ENCRYPTION_KEYS=<new>,<old>   (make encryption-key prints how)
    2. Restart the API, then run:  .venv/bin/python scripts/rotate_encryption_keys.py
    3. Remove the old key from ENCRYPTION_KEYS and restart the API again.

Values encrypted with a key that is no longer listed can't be read; they're counted and left
as they are. Nothing is printed except counts.
"""

import sys
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cryptography.fernet import InvalidToken  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.security.crypto import ENCRYPTED_COLUMNS, cipher  # noqa: E402


def rotate_all(db: Session) -> dict[str, tuple[int, int]]:
    """For each column, (values re-encrypted, values that couldn't be read). Commits."""
    keys = cipher()
    counts = {}
    for table, key, column in ENCRYPTED_COLUMNS:
        rows = db.execute(
            text(f"SELECT {key}, {column} FROM {table} WHERE {column} IS NOT NULL")
        ).all()
        done = unreadable = 0
        for row_id, value in rows:
            try:
                rotated = keys.rotate(value.encode()).decode()
            except InvalidToken:
                unreadable += 1
                continue
            db.execute(
                text(f"UPDATE {table} SET {column} = :value WHERE {key} = :id"),
                {"value": rotated, "id": row_id},
            )
            done += 1
        counts[f"{table}.{column}"] = (done, unreadable)
    db.commit()
    return counts


def main() -> None:
    with SessionLocal() as db:
        for name, (done, unreadable) in rotate_all(db).items():
            note = f", {unreadable} unreadable (their key is gone)" if unreadable else ""
            print(f"{name}: {done} re-encrypted{note}")


if __name__ == "__main__":
    main()
