"""Application configuration loaded cleanly from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

from pydantic import Field, computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "AEGIS GRAPH AUDITOR"
    app_env: Literal["development", "staging", "production", "test"] = "development"
    app_debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:5173,http://localhost:3000,http://localhost:8080"

    # Security & Auth
    jwt_secret_key: str = Field(..., min_length=32)
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    csrf_secret_key: str = Field(..., min_length=16)
    rate_limit_login_per_minute: int = 10
    rate_limit_api_per_minute: int = 120
    max_failed_login_attempts: int = 5
    account_lockout_minutes: int = 15

    # PostgreSQL
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    postgres_db: str = "aegis_auditor"
    postgres_user: str = "aegis_user"
    postgres_password: str = Field(..., min_length=1)

    # Neo4j
    neo4j_uri: str = "bolt://neo4j:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: str = Field(..., min_length=1)
    neo4j_database: str = "neo4j"

    # Redis
    redis_host: str = "redis"
    redis_port: int = 6379
    redis_password: str = Field(default="")
    redis_db_broker: int = 0
    redis_db_result: int = 1
    redis_db_cache: int = 2

    # Ollama Local AI
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_llm_model: str = "llama3.1:8b"
    ollama_embedding_model: str = "bge-m3"
    ollama_embedding_dim: int = 1024
    ollama_request_timeout_seconds: int = 120

    # Document storage & ingestion limits
    storage_root: str = "/var/lib/aegis/storage"
    max_upload_size_mb: int = 50
    max_extracted_zip_size_mb: int = 200
    max_zip_compression_ratio: int = 100
    default_chunk_size: int = 900
    default_chunk_overlap: int = 150
    embedding_batch_size: int = 16
    enable_ocr: bool = True
    ocr_languages: str = "spa+eng"
    antivirus_provider: Literal["none", "clamav"] = "none"
    clamav_host: str = "clamav"
    clamav_port: int = 3310

    @computed_field  # type: ignore[prop-decorator]
    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url_async(self) -> str:
        user = quote_plus(self.postgres_user)
        pwd = quote_plus(self.postgres_password)
        return (
            f"postgresql+asyncpg://{user}:{pwd}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url_sync(self) -> str:
        user = quote_plus(self.postgres_user)
        pwd = quote_plus(self.postgres_password)
        return (
            f"postgresql+psycopg://{user}:{pwd}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def _redis_url(self, db: int) -> str:
        if self.redis_password:
            pwd = quote_plus(self.redis_password)
            return f"redis://:{pwd}@{self.redis_host}:{self.redis_port}/{db}"
        return f"redis://{self.redis_host}:{self.redis_port}/{db}"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_broker_url(self) -> str:
        return self._redis_url(self.redis_db_broker)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_result_url(self) -> str:
        return self._redis_url(self.redis_db_result)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def redis_cache_url(self) -> str:
        return self._redis_url(self.redis_db_cache)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def storage_root_path(self) -> Path:
        return Path(self.storage_root).resolve()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
