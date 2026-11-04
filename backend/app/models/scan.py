import uuid

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.choices import ScanInputMethod
from app.models.common import TimestampMixin, one_of, uuid_primary_key


class Scan(TimestampMixin, Base):
    """One ingredient list a user submitted: OCR text from a label photo, or typed by hand.

    The photo itself is never stored, only the text (DECISION_LOG.md D-015).
    """

    __tablename__ = "scans"
    __table_args__ = (
        # The product must belong to the same user (D-014). "SET NULL (product_id)" is the
        # Postgres 15+ form that clears only product_id when the product is deleted; plain
        # SET NULL would also clear user_id, which must never be NULL.
        ForeignKeyConstraint(
            ["product_id", "user_id"],
            ["products.id", "products.user_id"],
            ondelete="SET NULL (product_id)",
        ),
        CheckConstraint(one_of("input_method", ScanInputMethod), name="input_method_valid"),
    )

    id: Mapped[uuid.UUID] = uuid_primary_key()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # The product this list was saved to, if any. The scan survives if the product is deleted.
    product_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    input_method: Mapped[str] = mapped_column(String(20))
    # Tesseract's output, or exactly what the user typed.
    raw_text: Mapped[str] = mapped_column(Text)
    # The cleaned ingredient list from the Phase 7 model. NULL until cleanup has run.
    cleaned_ingredients: Mapped[list[str] | None] = mapped_column(JSONB)
