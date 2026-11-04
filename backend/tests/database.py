"""Where the test database lives, and a helper to run Alembic against it."""

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine

BACKEND_DIR = Path(__file__).resolve().parents[1]

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://dewbetter:dewbetter@localhost:5432/dewbetter_test",
)


def run_alembic(engine: Engine, action: str, revision: str) -> None:
    """Run `alembic upgrade|downgrade <revision>` on the given engine's database."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    with engine.begin() as connection:
        # alembic/env.py uses this connection instead of the dev DATABASE_URL.
        config.attributes["connection"] = connection
        getattr(command, action)(config, revision)
