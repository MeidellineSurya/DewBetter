import pytest
from pydantic import ValidationError

from app.config import Settings


def test_dev_runs_with_the_built_in_jwt_secret() -> None:
    Settings(app_env="dev")


def test_production_refuses_the_built_in_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="production")


def test_production_refuses_a_short_jwt_secret() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(app_env="production", jwt_secret="too-short")


def test_production_accepts_a_long_random_jwt_secret() -> None:
    Settings(app_env="production", jwt_secret="x" * 48)


def test_production_cannot_use_a_stand_in_for_google() -> None:
    with pytest.raises(ValidationError, match="Google's endpoints"):
        Settings(
            app_env="production",
            jwt_secret="x" * 48,
            google_token_url="http://localhost:9000/token",
        )
