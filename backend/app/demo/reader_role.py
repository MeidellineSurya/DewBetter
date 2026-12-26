"""The demo app's own database role (DECISION_LOG.md D-071).

It can log in and read the two ingredient tables, nothing else. So even a bug in the demo, or
someone who gets the demo to run SQL, can't change those tables or read the full app's tables.
Postgres enforces this, whatever the demo's code does:
- SELECT on `ingredients` and `ingredient_interactions` only
- no temporary tables: TEMPORARY on the database is taken from PUBLIC, which every role has
- sessions are read-only by default, a second layer the role could turn off but not get past

Run by the deploy after the migrations and the CosIng load, as the database's owner:
    DEMO_READER_PASSWORD=... python -m app.demo.reader_role demo_reader
DATABASE_URL must be the owner's connection there. Running it again resets the password.
"""

import os
import re
import sys

from psycopg import sql
from sqlalchemy import Connection, create_engine, text

from app.config import get_settings

READABLE_TABLES = ("ingredients", "ingredient_interactions")
PLAIN_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")


def create_reader_role(connection: Connection, role: str, password: str) -> None:
    """Create the role, or reset it if it exists, so it can only read the two tables."""
    if not PLAIN_NAME.fullmatch(role):
        raise ValueError("The role name must be lowercase letters, digits and underscores.")
    exists = connection.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
    ).first()
    database = connection.execute(text("SELECT current_database()")).scalar_one()
    who, db = sql.Identifier(role), sql.Identifier(database)
    tables = sql.SQL(", ").join(sql.Identifier(table) for table in READABLE_TABLES)
    if exists:
        # Only the password: an owner that isn't a superuser may not touch the other attributes,
        # so they're checked below instead.
        create = sql.SQL("ALTER ROLE {} LOGIN PASSWORD {}").format(who, sql.Literal(password))
    else:
        create = sql.SQL(
            "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
        ).format(who, sql.Literal(password))
    statements = [
        create,
        sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(db),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(who),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(db, who),
        sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(who),
        sql.SQL("GRANT SELECT ON {} TO {}").format(tables, who),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only = on").format(who),
    ]
    raw = connection.connection.driver_connection  # psycopg quotes names and the password
    for statement in statements:
        connection.exec_driver_sql(statement.as_string(raw))
    powers = connection.execute(
        text("SELECT rolsuper OR rolcreatedb OR rolcreaterole FROM pg_roles WHERE rolname = :role"),
        {"role": role},
    ).scalar_one()
    if powers:
        raise RuntimeError(f"The role {role} can do more than read: remove it and run this again.")


def main() -> int:
    if len(sys.argv) != 2 or not os.environ.get("DEMO_READER_PASSWORD"):
        usage = "Usage: DEMO_READER_PASSWORD=... python -m app.demo.reader_role ROLE"
        print(usage, file=sys.stderr)
        return 2
    engine = create_engine(get_settings().database_url)
    with engine.begin() as connection:
        create_reader_role(connection, sys.argv[1], os.environ["DEMO_READER_PASSWORD"])
    print(f"The role {sys.argv[1]} can now read {', '.join(READABLE_TABLES)} and nothing else.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
