"""Application settings loaded from environment variables / .env."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Database
    database_url: str = (
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5432/architectai_bd"
    )
    test_database_url: str | None = None
    e2e_database_url: str | None = None

    # LLM provider (OpenAI-compatible)
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-6-luna"
    llm_context_window_tokens: int | None = None
    llm_context_safety_margin_tokens: int | None = None
    llm_provider: str = "openai"  # openai | fake

    # Workflow defaults
    approval_mode: str = "AUTOMATIC"
    execution_max_workers: int = 2
    recovery_stale_seconds: int = 120
    graceful_shutdown_seconds: float = 10.0
    queue_reconcile_interval_seconds: float = 30.0
    queue_max_attempts: int = 5

    # API security
    jwt_secret: str | None = None
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:3000,http://127.0.0.1:5500"
    )
    auth_cookie_secure: bool | None = None
    auth_cookie_samesite: str = "lax"
    auth_cookie_name: str = "architectai_refresh"
    auth_cookie_path: str = "/api/v1/auth"
    auth_cookie_domain: str | None = None
    csrf_cookie_name: str = "architectai_csrf"
    csrf_cookie_path: str = "/"
    csrf_cookie_domain: str | None = None
    csrf_header_name: str = "X-CSRF-Token"
    auth_return_refresh_token: bool | None = None
    login_max_failures: int = 10
    login_failure_window_seconds: int = 900
    refresh_reuse_grace_seconds: int = 10

    # Runtime
    env: str = "development"
    log_level: str = "INFO"
    app_version: str = "0.3.0"

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def cookie_secure(self) -> bool:
        if self.auth_cookie_secure is not None:
            return self.auth_cookie_secure
        return self.env.lower() == "production"

    @property
    def cookie_samesite(self) -> str:
        value = self.auth_cookie_samesite.strip().lower()
        if value not in {"lax", "strict", "none"}:
            raise ValueError("AUTH_COOKIE_SAMESITE must be lax, strict or none.")
        if value == "none" and not self.cookie_secure:
            raise ValueError(
                "SameSite=None requires secure cookies; enable HTTPS and "
                "AUTH_COOKIE_SECURE."
            )
        return value

    @property
    def return_refresh_token(self) -> bool:
        if self.env.lower() == "production":
            return False
        return self.auth_return_refresh_token is not False

    @property
    def require_origin(self) -> bool:
        return self.env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
