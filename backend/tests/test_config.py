import pytest
from cryptography.fernet import Fernet
from pydantic import ValidationError

from app.config import Settings as RealSettings

KEY = Fernet.generate_key().decode()


def Settings(**values) -> RealSettings:  # noqa: N802 - stands in for the class
    """Settings from these values and the environment only, never backend/.env, so the tests
    don't depend on whoever runs them."""
    return RealSettings(_env_file=None, **values)


def test_dev_runs_with_the_built_in_jwt_secret() -> None:
    Settings(app_env="dev")


def test_production_refuses_the_built_in_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="production", encryption_keys=KEY)


def test_production_refuses_a_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="production", jwt_secret="too-short", encryption_keys=KEY)


def test_production_accepts_a_long_random_jwt_secret() -> None:
    Settings(app_env="production", jwt_secret="x" * 48, encryption_keys=KEY)


def test_production_needs_encryption_keys() -> None:
    with pytest.raises(ValidationError, match="ENCRYPTION_KEYS"):
        Settings(app_env="production", jwt_secret="x" * 48)


def test_the_keys_old_name_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TOKEN_ENCRYPTION_KEYS", KEY)
    assert Settings().encryption_keys.get_secret_value() == KEY


def test_production_cannot_use_a_stand_in_for_google() -> None:
    with pytest.raises(ValidationError, match="Google's endpoints"):
        Settings(
            app_env="production",
            jwt_secret="x" * 48,
            encryption_keys=KEY,
            google_token_url="http://localhost:9000/token",
        )


def test_the_demo_needs_no_jwt_secret_or_encryption_keys() -> None:
    """The public demo stores nothing and has no accounts (D-071)."""
    Settings(app_env="demo")


def test_the_demo_still_cannot_use_a_stand_in_for_google() -> None:
    with pytest.raises(ValidationError, match="Google's endpoints"):
        Settings(app_env="demo", google_token_url="http://localhost:9000/token")


def test_the_full_api_refuses_to_start_in_the_demo_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without a signing secret or encryption keys, the full API must not run as the demo."""
    from app.config import get_settings
    from app.main import create_app

    monkeypatch.setattr(get_settings(), "app_env", "demo")
    with pytest.raises(RuntimeError, match="APP_ENV=demo"):
        create_app()
