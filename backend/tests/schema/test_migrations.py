from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.db import Base
from tests.schema.helpers import run_alembic


def test_migration_creates_every_model_table(migrated_engine: Engine) -> None:
    tables = set(inspect(migrated_engine).get_table_names())

    assert set(Base.metadata.tables) <= tables


def test_models_and_migrations_are_in_sync(migrated_engine: Engine) -> None:
    """Fails when a model changes without a matching migration.

    Alembic does not compare CHECK constraints, so the constraint tests in this folder
    are what prove those exist in the migrated database.
    """
    with migrated_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        differences = compare_metadata(context, Base.metadata)

    assert differences == []


def test_downgrade_to_empty_then_upgrade_again(migrated_engine: Engine) -> None:
    run_alembic(migrated_engine, "downgrade", "base")
    assert set(inspect(migrated_engine).get_table_names()) == {"alembic_version"}

    run_alembic(migrated_engine, "upgrade", "head")
    assert set(Base.metadata.tables) <= set(inspect(migrated_engine).get_table_names())
