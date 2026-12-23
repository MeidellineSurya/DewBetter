"""encrypt plan step text

The planner's trace text is stored encrypted, with the same check as the other encrypted
columns (DECISION_LOG.md D-065): the wishes step quotes what the person wrote, which plans.wishes
already keeps encrypted. Written by hand: autogenerate doesn't see CHECK constraints, and
existing steps must be encrypted before the check can be added.

Needs ENCRYPTION_KEYS (or TOKEN_ENCRYPTION_KEYS) if the database already holds plan steps.

Revision ID: 9dcbce7e03e5
Revises: 02606a363a7e
Create Date: 2026-12-23 15:53:42.204569

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.security.crypto import FERNET_PREFIX, decrypt, encrypt, encrypted_check


# revision identifiers, used by Alembic.
revision: str = '9dcbce7e03e5'
down_revision: Union[str, Sequence[str], None] = '02606a363a7e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

CHECK = "ck_plan_steps_text_encrypted"


def _rewrite(change, stored_encrypted: bool) -> None:
    """Rewrite every step's text with `change`: the plain ones, or the encrypted ones."""
    connection = op.get_bind()
    match = "LIKE" if stored_encrypted else "NOT LIKE"
    rows = connection.execute(
        sa.text(f"SELECT id, text FROM plan_steps WHERE text IS NOT NULL AND text {match} :prefix"),
        {"prefix": f"{FERNET_PREFIX}%"},
    ).all()
    for row_id, value in rows:
        connection.execute(
            sa.text("UPDATE plan_steps SET text = :value WHERE id = :id"),
            {"value": change(value), "id": row_id},
        )


def upgrade() -> None:
    """Upgrade schema."""
    _rewrite(encrypt, stored_encrypted=False)
    op.create_check_constraint(op.f(CHECK), "plan_steps", encrypted_check("text"))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(op.f(CHECK), "plan_steps", type_="check")
    _rewrite(decrypt, stored_encrypted=True)
