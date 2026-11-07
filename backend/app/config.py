"""Application settings.

Values come from environment variables, then backend/.env, then the defaults below.
Pydantic validates types at startup, so a malformed value fails fast instead of mid-request.
"""

from functools import lru_cache

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Only usable when APP_ENV is dev or test; see the validator below.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-never-use-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "dev"

    # Dev-only default. Real deployments set DATABASE_URL in the environment.
    database_url: str = "postgresql+psycopg://dewbetter:dewbetter@localhost:5432/dewbetter"

    # How many recent samples per pipeline stage GET /metrics/latency computes p50/p95 over.
    latency_window_size: int = 1000

    # Signs access tokens (HS256). SecretStr keeps it out of logs and error messages.
    jwt_secret: SecretStr = SecretStr(DEV_JWT_SECRET)
    access_token_ttl_minutes: int = Field(default=15, ge=1)
    refresh_token_ttl_days: int = Field(default=30, ge=1)

    # --- OCR (DECISION_LOG.md D-022, D-023) ---
    # The tesseract binary: a name found on PATH, or a full path.
    tesseract_cmd: str = "tesseract"
    ocr_language: str = "eng"
    # Tesseract page segmentation mode. 3 = fully automatic layout analysis, Tesseract's
    # default. To be tuned against real label photos in Phase 7.
    ocr_page_segmentation_mode: int = Field(default=3, ge=0, le=13)
    ocr_timeout_seconds: float = Field(default=30, gt=0)
    # Upload limits. Phone photos are typically 2 to 8 MB and 12 to 48 megapixels.
    max_upload_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    max_image_pixels: int = Field(default=50_000_000, gt=0)
    # Larger photos are shrunk to this longest side before OCR.
    ocr_max_side_px: int = Field(default=4000, ge=500)

    # --- Ingredient matching (DECISION_LOG.md D-027) ---
    # Lowest cosine similarity accepted for a fuzzy match. Chosen from the measurements in
    # docs/matching-evaluation.md; below it, an entry is reported as unmatched.
    fuzzy_match_threshold: float = Field(default=0.75, gt=0, le=1)

    @model_validator(mode="after")
    def _real_secret_outside_dev(self) -> "Settings":
        """Refuse to start a non-dev environment with the built-in or a weak signing secret."""
        if self.app_env in ("dev", "test"):
            return self
        secret = self.jwt_secret.get_secret_value()
        if secret == DEV_JWT_SECRET or len(secret) < 32:
            raise ValueError(
                "Set JWT_SECRET to a random value of at least 32 characters, e.g. "
                '`python -c "import secrets; print(secrets.token_urlsafe(48))"`. '
                "The built-in secret is only allowed when APP_ENV is dev or test."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Read settings once per process and reuse them."""
    return Settings()
