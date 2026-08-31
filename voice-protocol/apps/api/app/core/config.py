"""Application configuration.

Every runtime knob is an environment variable so the same image can run as API,
media worker, GPU transcription worker or analysis worker.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Environment = Literal["local", "staging", "production", "test"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- General -----------------------------------------------------------
    environment: Environment = "local"
    service_name: str = "api"
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"
    debug: bool = False

    # --- Security ----------------------------------------------------------
    secret_key: str = "dev-insecure-secret-change-me"
    access_token_ttl_seconds: int = 60 * 60 * 12
    magic_link_ttl_seconds: int = 60 * 15
    # Shared secret used by the Next.js server (never the browser) to exchange a
    # verified OAuth identity for an API token.
    internal_auth_secret: str = "dev-insecure-internal-secret"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])
    trusted_hosts: list[str] = Field(default_factory=lambda: ["*"])
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 300
    rate_limit_window_seconds: int = 60
    max_request_body_bytes: int = 2 * 1024 * 1024

    # --- Database ----------------------------------------------------------
    database_url: str = "postgresql+psycopg://voice:voice@localhost:5432/voice_protocol"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800
    db_echo: bool = False

    # --- Redis / broker ----------------------------------------------------
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    task_always_eager: bool = False
    # Queue names let deployments pin transcription/diarization to GPU nodes
    # while the API and media workers stay on cheap CPU instances.
    queue_media: str = "media"
    queue_transcription: str = "transcription_cpu"
    queue_diarization: str = "diarization_cpu"
    queue_analysis: str = "analysis"
    queue_maintenance: str = "maintenance"
    task_max_retries: int = 3
    task_retry_backoff_seconds: int = 30

    # --- Object storage ----------------------------------------------------
    s3_endpoint: str | None = "http://localhost:9000"
    s3_public_endpoint: str | None = None
    s3_bucket: str = "voice-protocol"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_region: str = "us-east-1"
    s3_use_path_style: bool = True
    presign_upload_ttl_seconds: int = 60 * 15
    presign_download_ttl_seconds: int = 60 * 10
    max_upload_size_gb: float = 5.0

    # --- Media -------------------------------------------------------------
    ffmpeg_binary: str = "ffmpeg"
    ffprobe_binary: str = "ffprobe"
    normalized_sample_rate: int = 16000
    normalized_channels: int = 1
    speaker_sample_min_seconds: float = 5.0
    speaker_sample_max_seconds: float = 15.0

    # --- Transcription -----------------------------------------------------
    whisper_model: str = "large-v3"
    whisper_device: str = "auto"
    whisper_compute_type: str = "auto"
    whisper_beam_size: int = 5
    whisper_language: str | None = None
    whisper_vad_filter: bool = True
    whisper_vad_min_silence_ms: int = 500
    whisper_word_timestamps: bool = True
    whisper_download_root: str | None = None

    # --- Diarization -------------------------------------------------------
    diarization_model: str = "pyannote/speaker-diarization-community-1"
    diarization_device: str = "auto"
    hf_token: str | None = None

    # --- LLM ---------------------------------------------------------------
    llm_base_url: str = "http://localhost:1234/v1"
    llm_api_key: str = "not-needed"
    llm_model: str = "gpt-4o-mini"
    llm_timeout: float = 180.0
    llm_max_retries: int = 3
    llm_temperature: float = 0.1
    llm_max_output_tokens: int = 4096
    llm_context_tokens: int = 32000
    llm_chunk_tokens: int = 6000
    llm_api_style: Literal["openai", "azure"] = "openai"
    azure_openai_api_version: str = "2024-08-01-preview"

    # --- Retention ---------------------------------------------------------
    default_retention_recording_days: int | None = None
    default_retention_everything_days: int | None = None
    retention_sweep_interval_seconds: int = 3600

    # --- Observability -----------------------------------------------------
    sentry_dsn: str | None = None
    sentry_traces_sample_rate: float = 0.0
    metrics_enabled: bool = True
    otel_enabled: bool = False
    otel_exporter_otlp_endpoint: str | None = None

    @field_validator("cors_origins", "trusted_hosts", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            if value.startswith("["):
                return value
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @property
    def broker_url(self) -> str:
        return self.celery_broker_url or self.redis_url

    @property
    def result_backend(self) -> str:
        return self.celery_result_backend or self.redis_url

    @property
    def max_upload_size_bytes(self) -> int:
        return int(self.max_upload_size_gb * 1024**3)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def sync_database_url(self) -> str:
        """Driver URL for blocking workers/migrations."""
        url = self.database_url
        if url.startswith("postgresql+asyncpg://"):
            return url.replace("postgresql+asyncpg://", "postgresql+psycopg://", 1)
        if url.startswith("sqlite+aiosqlite://"):
            return url.replace("sqlite+aiosqlite://", "sqlite://", 1)
        return url

    @property
    def async_database_url(self) -> str:
        """Driver URL for the async FastAPI app."""
        url = self.database_url
        if url.startswith("postgresql+psycopg://"):
            return url.replace("postgresql+psycopg://", "postgresql+asyncpg://", 1)
        if url.startswith("postgresql://"):
            return url.replace("postgresql://", "postgresql+asyncpg://", 1)
        if url.startswith("sqlite://") and "aiosqlite" not in url:
            return url.replace("sqlite://", "sqlite+aiosqlite://", 1)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
