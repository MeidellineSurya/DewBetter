"""Application settings.

Values come from environment variables, then backend/.env, then the defaults below.
Pydantic validates types at startup, so a malformed value fails fast instead of mid-request.
"""

from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Only usable when APP_ENV is dev or test; see the validator below.
DEV_JWT_SECRET = "dev-only-insecure-jwt-secret-never-use-in-production"

# Environments with no accounts or stored notes to protect, so no signing secret or encryption
# keys are needed: development, tests, and the public demo, which stores nothing (D-071). The
# full API refuses to start as the demo (app/main.py).
NO_SECRETS_NEEDED = ("dev", "test", "demo")

# Google's real endpoints. Only a dev or test run may point elsewhere (a fake Google).
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_CALENDAR_API_URL = "https://www.googleapis.com/calendar/v3"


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

    # --- OCR cleanup model (DECISION_LOG.md D-036, D-037) ---
    # "model": the fine-tuned model, served by Ollama, turns a photo's OCR text into the
    # ingredient list, with the rule-based splitter as the fallback if it fails.
    # "splitter": the rule-based splitter only (Phase 5); no Ollama needed.
    ocr_cleanup: Literal["model", "splitter"] = "model"
    ollama_url: str = "http://127.0.0.1:11434"
    cleanup_model: str = "dewbetter-cleanup:q8_0"
    # A slow or stuck model falls back to the splitter after this long.
    cleanup_timeout_seconds: float = Field(default=20, gt=0)
    # Longest answer allowed, in tokens. A long real label's list is about 400; a model stuck
    # in a repetition loop is cut off here and its reply falls back to the splitter.
    cleanup_max_tokens: int = Field(default=768, ge=64)
    # Ollama's repetition penalty; 1.0 turns it off. Measured in D-038.
    cleanup_repeat_penalty: float = Field(default=1.0, ge=1.0, le=2.0)
    # How long Ollama keeps the model in memory after a request (Ollama duration syntax).
    cleanup_keep_alive: str = "30m"

    # --- Routine planner (DECISION_LOG.md D-054, D-055) ---
    # "assistant": the planning model in Ollama, with the rules planner if it fails.
    # "rules": the rules planner only; no Ollama needed.
    planner: Literal["assistant", "rules"] = "assistant"
    planner_model: str = "qwen2.5:7b"
    # Most model replies one plan may take. A week of 5 products takes about 15 to 25.
    planner_max_model_calls: int = Field(default=40, ge=1)
    planner_timeout_seconds: float = Field(default=120, gt=0)  # one reply, including loading
    planner_context_tokens: int = Field(default=16384, ge=2048)
    # Longest reply, in tokens. A thought and a tool call take about 100; a model stuck
    # repeating itself is cut off here instead of running until the timeout.
    planner_max_reply_tokens: int = Field(default=400, ge=64)
    planner_keep_alive: str = "10m"

    # --- Limits (DECISION_LOG.md D-058) ---
    # Rate limits per address, account and user (app/security/rate_limit.py). Turn them off for
    # repeated end-to-end test runs, which create many accounts from one address.
    rate_limits_enabled: bool = True
    # Largest request body, except the photo upload (max_upload_bytes). The biggest real one,
    # a product with a long ingredient list, is under 30 KB.
    max_json_body_bytes: int = Field(default=256 * 1024, gt=0)

    # --- Encryption at rest (DECISION_LOG.md D-051, D-057) ---
    # Fernet keys, comma separated, that encrypt Google tokens and people's free-text notes in
    # the database. The first encrypts; all of them decrypt, so a key is replaced by putting
    # the new one in front and running `make rotate-keys`. There is no built-in default: a key
    # in the source code would not protect anything. `make encryption-key` adds one to .env.
    # TOKEN_ENCRYPTION_KEYS, its name before Phase 11, still works.
    encryption_keys: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("encryption_keys", "token_encryption_keys")
    )

    # --- Google Calendar (DECISION_LOG.md D-051, D-052) ---
    # From the Google Cloud console. Calendar features answer 503 until both are set, along
    # with encryption_keys.
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # Must match the console's "Authorized redirect URIs" exactly.
    google_redirect_uri: str = "http://localhost:8000/calendar/google/callback"
    # How long a person has to finish Google's consent screen.
    google_connect_ttl_minutes: int = Field(default=10, ge=1)
    google_timeout_seconds: float = Field(default=15, gt=0)
    # The app's own addresses Google's answer may be handed to, by prefix.
    app_return_prefixes: tuple[str, ...] = ("dewbetter://",)
    google_auth_url: str = GOOGLE_AUTH_URL
    google_token_url: str = GOOGLE_TOKEN_URL
    google_revoke_url: str = GOOGLE_REVOKE_URL
    google_calendar_api_url: str = GOOGLE_CALENDAR_API_URL

    @property
    def allowed_return_prefixes(self) -> tuple[str, ...]:
        """Expo Go's exp:// addresses count only while developing."""
        if self.app_env in ("dev", "test"):
            return (*self.app_return_prefixes, "exp://")
        return self.app_return_prefixes

    @property
    def google_configured(self) -> bool:
        return bool(self.google_client_id and self.google_client_secret and self.encryption_keys)

    @model_validator(mode="after")
    def _real_google_outside_dev(self) -> "Settings":
        """A deployment must not be able to send people's tokens to a stand-in for Google."""
        if self.app_env in ("dev", "test"):
            return self
        real = (GOOGLE_AUTH_URL, GOOGLE_TOKEN_URL, GOOGLE_REVOKE_URL, GOOGLE_CALENDAR_API_URL)
        used = (
            self.google_auth_url,
            self.google_token_url,
            self.google_revoke_url,
            self.google_calendar_api_url,
        )
        if used != real:
            raise ValueError("Google's endpoints can only be replaced when APP_ENV is dev or test.")
        return self

    @model_validator(mode="after")
    def _encryption_outside_dev(self) -> "Settings":
        """A deployment can't store notes without its encryption keys."""
        if self.app_env not in NO_SECRETS_NEEDED and self.encryption_keys is None:
            raise ValueError("Set ENCRYPTION_KEYS: run `make encryption-key`, or see .env.example.")
        return self

    @model_validator(mode="after")
    def _real_secret_outside_dev(self) -> "Settings":
        """Refuse to start a non-dev environment with the built-in or a weak signing secret."""
        if self.app_env in NO_SECRETS_NEEDED:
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
