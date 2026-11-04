"""Application settings.

Values come from environment variables, then backend/.env, then the defaults below.
Pydantic validates types at startup, so a malformed value fails fast instead of mid-request.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"

    # Dev-only default. Real deployments set DATABASE_URL in the environment.
    database_url: str = "postgresql+psycopg://dewbetter:dewbetter@localhost:5432/dewbetter"

    # How many recent samples per pipeline stage GET /metrics/latency computes p50/p95 over.
    latency_window_size: int = 1000


@lru_cache
def get_settings() -> Settings:
    """Read settings once per process and reuse them."""
    return Settings()
