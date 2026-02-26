"""Configuration management using Pydantic Settings.

This module provides centralized configuration management for the
Autonomous Wealth Agent API, including environment variable handling
and validation.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables.

    Attributes:
        app_name: Name of the application.
        app_version: Current version of the application.
        environment: Deployment environment (development/staging/production).
        debug: Enable debug mode for detailed logging.
        log_level: Logging level for the application.
        request_timeout: Timeout for external API requests in seconds.
        yfinance_cache_ttl: Cache TTL for yfinance data in seconds.
        max_history_days: Maximum days of historical data to fetch.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="Autonomous Wealth Agent API")
    app_version: str = Field(default="1.0.0")
    environment: Literal["development", "staging", "production"] = Field(
        default="development"
    )
    debug: bool = Field(default=False)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = Field(
        default="INFO",
        description="Logging level for the application.",
    )

    @field_validator("debug", mode="before")
    @classmethod
    def parse_debug(cls, v: object) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("true", "1", "yes", "on")
        return False

    request_timeout: int = Field(default=30, ge=5, le=120)
    yfinance_cache_ttl: int = Field(default=300, ge=60, le=3600)
    max_history_days: int = Field(default=365, ge=30, le=730)

    # Abacus.AI (LLM) - set for local/dev; get key from https://abacus.ai/app profile → API Keys
    abacus_api_key: str | None = Field(default=None, description="Abacus.AI API key for LLM analysis")


@lru_cache
def get_settings() -> Settings:
    """Get cached application settings.

    Returns:
        Settings: Application settings instance.
    """
    return Settings()
