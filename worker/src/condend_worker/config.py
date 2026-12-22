from __future__ import annotations

import os
import socket
from functools import lru_cache

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def default_worker_id() -> str:
    return f"worker-{socket.gethostname()}-{os.getpid()}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    environment: str = "development"
    log_level: str = "INFO"

    supabase_db_url: str | None = None
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None

    openwa_base_url: str | None = None
    openwa_api_key: str | None = None
    openwa_session_name: str | None = None
    openwa_session_id: str | None = None
    openwa_webhook_secret: str | None = None

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"

    port: int = Field(default=8000, ge=1, le=65535)
    worker_health_host: str = "0.0.0.0"
    worker_id: str = Field(default_factory=default_worker_id)
    worker_poll_interval_seconds: float = Field(default=2.0, ge=0.1, le=60)
    worker_lease_seconds: int = Field(default=60, ge=10, le=3600)
    worker_heartbeat_interval_seconds: float = Field(default=15.0, ge=1.0, le=600)
    worker_smoke_delay_seconds: float = Field(default=0.0, ge=0, le=30)

    rss_user_agent: str = "CondendBot/0.2 (RSS ingestion)"
    rss_request_timeout_seconds: float = Field(default=20.0, ge=1, le=120)
    rss_max_feed_bytes: int = Field(default=5_000_000, ge=10_000)
    rss_max_article_bytes: int = Field(default=8_000_000, ge=10_000)
    rss_max_redirects: int = Field(default=5, ge=0, le=10)
    rss_near_duplicate_lookback_days: int = Field(default=7, ge=1, le=90)
    ingestion_lease_seconds: int = Field(default=900, ge=60, le=7200)

    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_bucket_name: str | None = None
    r2_allowed_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    r2_cors_max_age_seconds: int = Field(default=3600, ge=0)
    r2_tmp_retention_days: int = Field(default=7, ge=1, le=365)
    r2_abort_multipart_days: int = Field(default=1, ge=1, le=30)
    storage_backend: str = "auto"
    local_storage_dir: str = ".worker-media"

    # -- Phase 4 media providers -----------------------------------------
    cf_account_id: str | None = None
    cf_api_token: str | None = None
    ai_horde_api_key: str = "0000000000"
    ai_horde_model: str = "AlbedoBase XL (SDXL)"
    ai_horde_timeout_seconds: int = Field(default=300, ge=30, le=1800)
    image_request_timeout_seconds: float = Field(default=90.0, ge=5, le=300)
    piper_executable: str | None = None
    piper_model_path: str | None = None
    music_track_urls: list[str] = Field(default_factory=list)
    music_local_root: str | None = None

    # -- Phase 4 rendering / orchestration -------------------------------
    render_fonts_dir: str | None = None
    render_font_path: str | None = None
    render_timeout_seconds: int = Field(default=1200, ge=30, le=3600)
    render_lease_seconds: int = Field(default=900, ge=30, le=3600)
    github_render_repository: str | None = None
    github_render_token: str | None = None
    github_render_ref: str = "main"
    northflank_api_base_url: str = "https://api.northflank.com/v1"
    northflank_api_token: str | None = None
    northflank_project_id: str | None = None
    northflank_render_job_id: str | None = None
    retention_check_interval_seconds: int = Field(default=3600, ge=0, le=86400)

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in VALID_LOG_LEVELS:
            raise ValueError(f"log_level must be one of {sorted(VALID_LOG_LEVELS)}")
        return level

    @field_validator("r2_allowed_origins")
    @classmethod
    def validate_origins(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            origin = raw.strip().rstrip("/")
            if not origin.startswith(("http://", "https://")) or origin == "*":
                raise ValueError("each R2 allowed origin must be an explicit http(s) origin")
            cleaned.append(origin)
        if not cleaned:
            raise ValueError("at least one R2 allowed origin is required")
        return cleaned

    @field_validator("storage_backend")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        backend = value.strip().lower()
        if backend not in {"auto", "r2", "local"}:
            raise ValueError("storage_backend must be one of auto, r2, local")
        return backend

    @model_validator(mode="after")
    def validate_lease_heartbeat(self) -> Settings:
        if self.worker_heartbeat_interval_seconds >= self.worker_lease_seconds:
            raise ValueError(
                "worker_heartbeat_interval_seconds must be lower than worker_lease_seconds"
            )
        if self.worker_heartbeat_interval_seconds >= self.render_lease_seconds:
            raise ValueError(
                "worker_heartbeat_interval_seconds must be lower than render_lease_seconds"
            )
        return self

    @property
    def r2_endpoint_url(self) -> str | None:
        if not self.r2_account_id:
            return None
        return f"https://{self.r2_account_id}.r2.cloudflarestorage.com"

    @property
    def r2_configured(self) -> bool:
        return all(
            (
                self.r2_account_id,
                self.r2_access_key_id,
                self.r2_secret_access_key,
                self.r2_bucket_name,
            )
        )

    @property
    def northflank_render_configured(self) -> bool:
        return all(
            (
                self.northflank_api_token,
                self.northflank_project_id,
                self.northflank_render_job_id,
            )
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
