"""Alembic migration environment.

Differences from the generated template:
- The database URL comes from app settings, the same source the API uses.
- target_metadata is the app's Base.metadata, so `alembic revision --autogenerate`
  compares the models against the live database.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.config import get_settings
from app.db import Base

config = context.config

# Set up Python logging from the [loggers] sections of alembic.ini.
# disable_existing_loggers=False: when tests run migrations, don't silence the app's loggers.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata
database_url = get_settings().database_url


def run_migrations_offline() -> None:
    """Emit migration SQL to stdout without connecting (`alembic upgrade head --sql`)."""
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _run_with_connection(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # Detect column type changes (e.g. String(50) -> String(100)) during autogenerate.
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and apply migrations."""
    # Tests pass their own connection to the test database, so migrations never touch the
    # dev database during a test run.
    provided_connection = config.attributes.get("connection")
    if provided_connection is not None:
        _run_with_connection(provided_connection)
        return

    # NullPool: a migration run is one short-lived process, so pooling connections is pointless.
    engine = create_engine(database_url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        _run_with_connection(connection)


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
