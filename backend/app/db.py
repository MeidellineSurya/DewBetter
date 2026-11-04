"""Database engine, session factory, and the declarative Base that every model inherits from.

Sync SQLAlchemy on purpose: see DECISION_LOG.md D-005.
"""

from collections.abc import Iterator

from sqlalchemy import MetaData, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

# Explicit constraint names, so Alembic autogenerate produces stable, reviewable migrations
# instead of database-chosen names that differ between machines.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    # column_0_N_name joins every column, so multi-column constraints get unambiguous names.
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# create_engine does not connect yet; the first query does.
# pool_pre_ping discards pooled connections the server has dropped (e.g. after a Postgres restart).
# connect_timeout keeps /health/ready from hanging when the database host is unreachable.
engine: Engine = create_engine(
    get_settings().database_url,
    pool_pre_ping=True,
    connect_args={"connect_timeout": 3},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_engine() -> Engine:
    """FastAPI dependency for code that needs the engine itself, like the readiness check.

    Tests override this to point at a different database.
    """
    return engine
