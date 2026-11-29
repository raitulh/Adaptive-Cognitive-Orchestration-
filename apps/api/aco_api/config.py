from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ACO Control Plane"
    app_env: str = "development"
    secret_key: str = "dev-only-change-me-before-deploying-please"
    database_url: str = "postgresql+asyncpg://aco:aco@localhost:5432/aco"
    redis_url: str | None = None
    cors_origins: str = "http://localhost:3000"
    session_cookie_name: str = "aco_session"
    refresh_cookie_name: str = "aco_refresh"
    csrf_cookie_name: str = "aco_csrf"
    session_ttl_hours: int = 168
    remember_session_ttl_hours: int = 720
    refresh_ttl_days: int = 30
    require_email_verification: bool = True
    frontend_url: str = "http://localhost:3000"
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str = "noreply@example.com"
    smtp_use_tls: bool = True
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str | None = None
    gemini_api_key: str | None = None
    ollama_base_url: str = "http://localhost:11434"
    encryption_key: str | None = None
    s3_endpoint_url: str | None = None
    s3_bucket: str = "aco-artifacts"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    execution_poll_seconds: float = 1.0
    worker_id: str = "aco-worker-local"
    worker_max_concurrency: int = 4
    otel_exporter_otlp_endpoint: str | None = None
    rate_limit_per_minute: int = 120
    auth_rate_limit_per_minute: int = 20
    max_request_bytes: int = 2_097_152

    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def effective_encryption_key(self) -> str:
        return self.encryption_key or self.secret_key


@lru_cache
def get_settings() -> Settings:
    return Settings()
