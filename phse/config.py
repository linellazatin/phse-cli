"""Configuration for Philippine Securities Engine (phse) CLI"""

import os
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, field_validator


class Settings(BaseModel, frozen=True):
    """Application settings. Loaded from env vars with defaults."""

    # PSE Edge base URL
    pse_base_url: str = "https://edge.pse.com.ph"

    # HTTP settings
    request_timeout: float = 30.0
    max_retries: int = 3
    throttle_delay: float = 0.5  # seconds between requests

    # Cache settings
    cache_dir: Path = Path.home() / ".phse-cli" / "cache"
    cache_ttl_seconds: int = 3600  # 1 hour for live data
    cache_ttl_eod_seconds: int = 86400  # 24 hours for EOD data

    # Market hours (Asia/Manila)
    market_open_hour: int = 9
    market_open_minute: int = 30
    market_close_hour: int = 15
    market_close_minute: int = 0

    @field_validator("pse_base_url")
    @classmethod
    def _validate_pse_base_url(cls, value: str) -> str:
        """Require HTTPS for the PSE endpoint; loopback HTTP is allowed for local dev."""
        parsed = urlparse(value)
        if parsed.scheme == "https" and parsed.hostname:
            return value
        if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1", "::1"):
            return value
        raise ValueError("pse_base_url must use https (http only for loopback hosts)")

    @property
    def db_path(self) -> Path:
        return self.cache_dir / "phse.db"


def get_settings() -> Settings:
    """Return settings, loading from environment if available."""
    settings = Settings()
    if os.environ.get("PSE_BASE_URL"):
        settings = Settings(
            pse_base_url=os.environ["PSE_BASE_URL"],
        )
    return settings
