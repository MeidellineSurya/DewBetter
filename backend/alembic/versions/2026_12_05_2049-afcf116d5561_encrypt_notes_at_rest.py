"""encrypt notes at rest

Phase 11: people's free-text notes are stored encrypted, and every encrypted column refuses a
value that isn't (DECISION_LOG.md D-057). Written by hand: autogenerate doesn't see CHECK
constraints, and existing notes must be encrypted before the checks can be added.

Needs ENCRYPTION_KEYS (or TOKEN_ENCRYPTION_KEYS) if the database already holds notes.

Revision ID: afcf116d5561
Revises: 487efccc85aa
Create Date: 2026-12-05 20:49:10.402316

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.security.crypto import FERNET_PREFIX, decrypt, encrypt, encrypted_check


# revision identifiers, used by Alembic.
revision: str = 'afcf116d5561'
down_revision: Union[str, Sequence[str], None] = '487efccc85aa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Notes encrypted from now on. The Google columns were always encrypted; they only gain a check.
NOTES = [
    ("avoided_ingredients", "reason"),
    ("products", "notes"),
    ("product_conflicts", "note"),
]
GOOGLE = [
    ("google_connections", "refresh_token"),
    ("google_connections", "access_token"),
    ("google_connect_attempts", "code_verifier"),
]


def _check_name(table: str, column: str) -> str:
    return f"ck_{table}_{column}_encrypted"


def _rewrite(table: str, column: str, change, stored_encrypted: bool) -> None:
    """Rewrite every value in a column with `change`: the plain ones, or the encrypted ones."""
    connection = op.get_bind()
    match = "LIKE" if stored_encrypted else "NOT LIKE"
    rows = connection.execute(
        sa.text(
            f"SELECT id, {column} FROM {table} "
            f"WHERE {column} IS NOT NULL AND {column} {match} :prefix"
        ),
        {"prefix": f"{FERNET_PREFIX}%"},
    ).all()
    for row_id, value in rows:
        connection.execute(
            sa.text(f"UPDATE {table} SET {column} = :value WHERE id = :id"),
            {"value": change(value), "id": row_id},
        )


def upgrade() -> None:
    """Upgrade schema."""
    for table, column in NOTES:
        _rewrite(table, column, encrypt, stored_encrypted=False)
    for table, column in NOTES + GOOGLE:
        op.create_check_constraint(
            op.f(_check_name(table, column)), table, encrypted_check(column)
        )


def downgrade() -> None:
    """Downgrade schema."""
    for table, column in NOTES + GOOGLE:
        op.drop_constraint(op.f(_check_name(table, column)), table, type_="check")
    for table, column in NOTES:
        _rewrite(table, column, decrypt, stored_encrypted=True)
