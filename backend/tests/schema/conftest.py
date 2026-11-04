"""Fixtures for tests that need the real Postgres test database.

Once per test run, the test database's schema is wiped and rebuilt by running the Alembic
migrations. So these tests exercise the real migration, not Base.metadata.create_all().
Each test then runs inside a transaction that is rolled back afterwards, so tests never
see each other's rows.

Requires Postgres running with the dewbetter_test database (make db-setup).
"""

import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from tests.schema.helpers import run_alembic

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://dewbetter:dewbetter@localhost:5432/dewbetter_test",
)


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    url = make_url(TEST_DATABASE_URL)

    # These tests drop the whole schema. Never let them run against a real database.
    if not (url.database or "").endswith("_test"):
        pytest.exit(
            f"Refusing to run schema tests against database {url.database!r}: "
            "its name must end in _test, because these tests drop and recreate its schema.",
            returncode=2,
        )

    engine = create_engine(url)
    try:
        with engine.connect():
            pass
    except OperationalError as error:
        pytest.fail(
            f"Can't reach the test database at {url.render_as_string(hide_password=True)}. "
            f"Start Postgres and run `make db-setup`.\n{error.orig}",
            pytrace=False,
        )

    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    run_alembic(engine, "upgrade", "head")

    yield engine
    engine.dispose()


@pytest.fixture
def db(migrated_engine: Engine) -> Iterator[Session]:
    """A session whose changes are all rolled back when the test ends."""
    connection = migrated_engine.connect()
    outer_transaction = connection.begin()
    # create_savepoint: commits inside the test only release a savepoint,
    # so the outer rollback below still undoes everything.
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_transaction.rollback()
        connection.close()
