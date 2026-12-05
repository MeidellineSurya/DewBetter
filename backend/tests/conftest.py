"""Fixtures shared by every test.

Database fixtures: once per test run, the test database's schema is wiped and rebuilt by
running the Alembic migrations, so tests exercise the real migration rather than
Base.metadata.create_all(). Each test then runs inside a transaction that is rolled back
afterwards, so tests never see each other's rows. Tests that don't ask for `db` never touch
Postgres. Requires Postgres running with the dewbetter_test database (make db-setup).
"""

from collections.abc import Iterator
from pathlib import Path

import httpx2 as httpx
import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.agent import loop
from app.calendar import google
from app.config import get_settings
from app.ingredients import cleanup
from app.ingredients.importer import LoadReport, load
from app.ingredients.rules import get_rules
from app.main import create_app
from app.observability.timing import REGISTRY, latency_window
from app.security.rate_limit import limiter
from tests import google as fake
from tests.database import TEST_DATABASE_URL, run_alembic
from tests.google import FakeGoogle
from tests.ingredients import write_sample_snapshot
from tests.ollama import FakeOllama


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def empty_latency_window() -> Iterator[None]:
    """The rolling window is process-global; start every test with it empty."""
    latency_window.clear()
    yield
    latency_window.clear()


def sample_value(name: str, labels: dict[str, str]) -> float:
    """Current value of one Prometheus sample, treating a missing series as 0.

    Prometheus counters can't be reset, so tests compare before/after values instead.
    """
    return REGISTRY.get_sample_value(name, labels) or 0.0


@pytest.fixture(scope="session")
def migrated_engine() -> Iterator[Engine]:
    url = make_url(TEST_DATABASE_URL)

    # These tests drop the whole schema. Never let them run against a real database.
    if not (url.database or "").endswith("_test"):
        pytest.exit(
            f"Refusing to run database tests against {url.database!r}: "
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
    # create_savepoint: commits inside the test, including the API's own db.commit() calls,
    # only release a savepoint, so the outer rollback below still undoes everything.
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer_transaction.rollback()
        connection.close()


@pytest.fixture(scope="session")
def cosing_sample(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Paths of a small sample of the real CosIng snapshot (see tests/ingredients.py)."""
    return write_sample_snapshot(tmp_path_factory.mktemp("cosing"))


@pytest.fixture
def ingredient_db(db: Session, cosing_sample: tuple[Path, Path]) -> LoadReport:
    """The sample ingredient database and rules.toml, loaded by the real importer."""
    inventory, annex = cosing_sample
    report = load(db, get_rules(), inventory_path=inventory, annex_path=annex)
    db.flush()
    return report


@pytest.fixture(autouse=True)
def rule_based_cleanup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach a real Ollama: scans use the rule-based splitter unless a test asks
    for the fake_ollama fixture."""
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "splitter")


@pytest.fixture
def fake_ollama(monkeypatch: pytest.MonkeyPatch) -> FakeOllama:
    """Model mode, with Ollama replaced by a fake that records requests (tests/ollama.py)."""
    fake = FakeOllama()
    monkeypatch.setattr(cleanup, "transport", httpx.MockTransport(fake.handle))
    monkeypatch.setattr(get_settings(), "ocr_cleanup", "model")
    return fake


def _no_network(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"a test tried to reach {request.url.host}")


@pytest.fixture(autouse=True)
def rules_planner_only(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach a real planning model: plans are made by the rules planner unless a
    test turns the assistant on and scripts Ollama (tests/agent/script.py)."""
    monkeypatch.setattr(get_settings(), "planner", "rules")
    monkeypatch.setattr(loop, "transport", httpx.MockTransport(_no_network))


@pytest.fixture(autouse=True)
def empty_rate_limits() -> Iterator[None]:
    """The rate limiter's counts are process-global; every test starts with none."""
    limiter.clear()
    yield
    limiter.clear()


@pytest.fixture(autouse=True)
def test_encryption_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A fresh encryption key for every test, never the real one in backend/.env."""
    key = SecretStr(Fernet.generate_key().decode())
    monkeypatch.setattr(get_settings(), "encryption_keys", key)


@pytest.fixture(autouse=True)
def no_real_google(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach the real Google or see the real client in backend/.env: calendar
    features are off unless a test asks for the fake_google fixture."""
    settings = get_settings()
    monkeypatch.setattr(google, "transport", httpx.MockTransport(_no_network))
    monkeypatch.setattr(settings, "google_client_id", None)
    monkeypatch.setattr(settings, "google_client_secret", None)


@pytest.fixture
def fake_google(monkeypatch: pytest.MonkeyPatch, no_real_google: None) -> FakeGoogle:
    """Calendar features on, with Google replaced by a fake (tests/google.py)."""
    google_stand_in = FakeGoogle()
    settings = get_settings()
    monkeypatch.setattr(google, "transport", httpx.MockTransport(google_stand_in.handle))
    monkeypatch.setattr(google, "sleep", lambda seconds: None)
    monkeypatch.setattr(settings, "google_client_id", fake.CLIENT_ID)
    monkeypatch.setattr(settings, "google_client_secret", SecretStr(fake.CLIENT_SECRET))
    monkeypatch.setattr(settings, "google_redirect_uri", fake.REDIRECT_URI)
    return google_stand_in
