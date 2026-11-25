import uuid

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.choices import CleanupMethod, ScanInputMethod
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
        CheckConstraint(one_of("cleanup_method", CleanupMethod), name="cleanup_method_valid"),
        # A cleaned list always says how it was made, and a method always comes with a list.
        CheckConstraint(
            "(cleaned_ingredients IS NULL) = (cleanup_method IS NULL)", name="cleanup_recorded"
        ),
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
    # The ingredient list taken from raw_text, stored so reading a scan never reruns the
    # model (D-037). NULL only for scans saved before Phase 7.
    cleaned_ingredients: Mapped[list[str] | None] = mapped_column(JSONB)
    # How cleaned_ingredients was made: the model, the splitter, or the splitter as a fallback.
    cleanup_method: Mapped[str | None] = mapped_column(String(20))
