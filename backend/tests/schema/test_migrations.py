from datetime import date, time

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, inspect, text
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers every model on Base.metadata)
from app.db import Base
from app.models import Plan
from app.models.choices import PlanStatus
from app.security.crypto import FERNET_PREFIX, decrypt
from tests.database import run_alembic
from tests.schema.helpers import make_user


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


def test_existing_plan_steps_are_encrypted_and_decrypted_again(migrated_engine: Engine) -> None:
    """D-065: steps written before the migration hold plain text. Upgrading encrypts them;
    downgrading gives the plain text back."""
    before = "02606a363a7e"  # the revision before plan step text was encrypted
    words = "Read the wishes: I'm away on Tuesday"

    def stored() -> str:
        with migrated_engine.connect() as connection:
            return connection.execute(text("SELECT text FROM plan_steps")).scalar_one()

    run_alembic(migrated_engine, "downgrade", before)
    try:
        with Session(migrated_engine) as db:
            user = make_user(db, "migration@example.com")
            plan = Plan(
                user_id=user.id,
                first_day=date(2026, 12, 28),
                status=PlanStatus.DRAFTING,
                time_zone="Europe/Paris",
                morning_time=time(7),
                evening_time=time(21),
            )
            db.add(plan)
            db.flush()
            db.execute(
                text(
                    "INSERT INTO plan_steps (plan_id, position, kind, text) "
                    "VALUES (:p, 1, 'note', :t)"
                ),
                {"p": plan.id, "t": words},
            )
            db.commit()

        run_alembic(migrated_engine, "upgrade", "head")
        assert stored().startswith(FERNET_PREFIX) and decrypt(stored()) == words

        run_alembic(migrated_engine, "downgrade", before)
        assert stored() == words
    finally:
        run_alembic(migrated_engine, "upgrade", "head")
        with migrated_engine.begin() as connection:
            connection.execute(text("DELETE FROM users WHERE email = 'migration@example.com'"))
