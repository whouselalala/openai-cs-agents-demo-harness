from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or ``.env``."""

    app_name: str = "Airline Multi-Agent Harness"
    app_env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./data/harness.db"
    agent_mode: Literal["deterministic", "openai"] = "deterministic"
    domain_backend: Literal["local", "mcp"] = "local"
    openai_model: str = "gpt-5-nano"
    openai_session_db_path: str = "./data/openai_sessions.db"
    mcp_server_url: str = "http://127.0.0.1:8001/mcp"
    mcp_shared_secret: str = "change-me-in-production"
    mcp_host: str = "0.0.0.0"
    mcp_port: int = Field(default=8001, ge=1, le=65535)
    mcp_timeout_seconds: float = Field(default=10.0, gt=0, le=60)
    cors_origins: str = "http://localhost:3000,http://localhost:8000"
    max_tool_retries: int = Field(default=2, ge=0, le=5)
    tool_timeout_seconds: float = Field(default=8.0, gt=0, le=60)
    enable_tracing: bool = False
    log_level: str = "INFO"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
