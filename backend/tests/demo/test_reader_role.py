"""The demo's database role can read the two ingredient tables and nothing else (D-071).

Each test creates a real role in the test database's server, connects as it, and drops it.
Postgres enforces what the role can do, whatever the demo's code does.
"""

import secrets
from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.demo.reader_role import READABLE_TABLES, create_reader_role
from app.mcp_server.checks import check_names
from tests.database import TEST_DATABASE_URL


def drop_role(connection: Connection, role: str) -> None:
    exists = connection.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
    ).first()
    if not exists:  # creating it failed; don't hide that error behind this one
        return
    database = connection.exec_driver_sql("SELECT current_database()").scalar_one()
    for statement in (
        f'REVOKE ALL ON {", ".join(READABLE_TABLES)} FROM "{role}"',
        f'REVOKE ALL ON SCHEMA public FROM "{role}"',
        f'REVOKE ALL ON DATABASE "{database}" FROM "{role}"',
        f'DROP ROLE "{role}"',
    ):
        connection.exec_driver_sql(statement)


def connect_as(role: str, password: str) -> Engine:
    return create_engine(make_url(TEST_DATABASE_URL).set(username=role, password=password))


@pytest.fixture
def reader(migrated_engine: Engine) -> Iterator[Engine]:
    role, password = f"demo_reader_test_{secrets.token_hex(4)}", secrets.token_urlsafe(24)
    with migrated_engine.begin() as connection:
        create_reader_role(connection, role, password)
    engine = connect_as(role, password)
    yield engine
    engine.dispose()
    with migrated_engine.begin() as connection:
        drop_role(connection, role)


@pytest.mark.parametrize("table", READABLE_TABLES)
def test_the_reader_can_read_the_ingredient_tables(reader: Engine, table: str) -> None:
    with reader.connect() as connection:
        connection.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_the_check_runs_as_the_reader(reader: Engine) -> None:
    with Session(reader) as db:
        assert check_names(db, ["AQUA"])["flags"] == []


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO ingredients (inci_name) VALUES ('X')",
        "UPDATE ingredients SET inci_name = 'X'",
        "DELETE FROM ingredient_interactions",
        "TRUNCATE ingredients",
    ],
)
def test_the_reader_cannot_change_the_ingredient_tables(reader: Engine, statement: str) -> None:
    """Even with read-only sessions turned off, which the role itself could do, Postgres
    refuses: the role has no privilege to write."""
    with reader.connect() as connection:
        connection.execute(text("SET default_transaction_read_only = off"))
        connection.commit()
        with pytest.raises(DBAPIError, match="permission denied"):
            connection.execute(text(statement))


@pytest.mark.parametrize("table", ["users", "skin_profiles", "scans", "products", "plans"])
def test_the_reader_cannot_read_peoples_tables(reader: Engine, table: str) -> None:
    with reader.connect() as connection, pytest.raises(DBAPIError, match="permission denied"):
        connection.execute(text(f"SELECT * FROM {table}"))


@pytest.mark.parametrize(
    "statement", ["CREATE TABLE notes (body text)", "CREATE TEMPORARY TABLE notes (body text)"]
)
def test_the_reader_cannot_create_tables(reader: Engine, statement: str) -> None:
    with reader.connect() as connection:
        connection.execute(text("SET default_transaction_read_only = off"))
        connection.commit()
        with pytest.raises(DBAPIError, match="permission denied"):
            connection.execute(text(statement))


def test_the_readers_sessions_are_read_only(reader: Engine) -> None:
    with reader.connect() as connection:
        assert connection.execute(text("SHOW default_transaction_read_only")).scalar_one() == "on"


def test_creating_the_role_again_resets_its_password(migrated_engine: Engine) -> None:
    """The rebuild runs it on every deploy."""
    role = f"demo_reader_test_{secrets.token_hex(4)}"
    first, second = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    try:
        with migrated_engine.begin() as connection:
            create_reader_role(connection, role, first)
            create_reader_role(connection, role, second)
        engine = connect_as(role, second)
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM ingredients LIMIT 1"))
        engine.dispose()
    finally:
        with migrated_engine.begin() as connection:
            drop_role(connection, role)


@pytest.mark.parametrize("role", ["", "Robert'); DROP TABLE users;--", "1demo", "demo reader"])
def test_a_role_name_that_isnt_a_plain_name_is_refused(migrated_engine: Engine, role: str) -> None:
    with migrated_engine.begin() as connection, pytest.raises(ValueError, match="role name"):
        create_reader_role(connection, role, "x" * 24)
