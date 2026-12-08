"""plan wishes

The person's wishes for a plan, in their own words, and what was read from them, both
encrypted, with the same checks as the other encrypted columns (DECISION_LOG.md D-062).
Written by hand: autogenerate doesn't see CHECK constraints.

Revision ID: 02606a363a7e
Revises: afcf116d5561
Create Date: 2026-12-07 17:13:12.304003

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.security.crypto import encrypted_check


# revision identifiers, used by Alembic.
revision: str = '02606a363a7e'
down_revision: Union[str, Sequence[str], None] = 'afcf116d5561'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("plans", sa.Column("wishes", sa.Text(), nullable=True))
    op.add_column("plans", sa.Column("wishes_read", sa.Text(), nullable=True))
    for column in ("wishes", "wishes_read"):
        op.create_check_constraint(
            op.f(f"ck_plans_{column}_encrypted"), "plans", encrypted_check(column)
        )


def downgrade() -> None:
    """Downgrade schema."""
    for column in ("wishes", "wishes_read"):
        op.drop_constraint(op.f(f"ck_plans_{column}_encrypted"), "plans", type_="check")
    op.drop_column("plans", "wishes_read")
    op.drop_column("plans", "wishes")
