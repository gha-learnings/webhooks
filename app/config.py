from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    pagerduty_routing_key: str = Field(
        ...,
        description="PagerDuty Events API v2 routing/integration key",
    )
    pagerduty_events_url: str = "https://events.pagerduty.com/v2/enqueue"

    webhook_secret: str | None = None

    enable_poller: bool = True
    poll_interval_seconds: int = Field(default=60, ge=15)
    github_status_api_base: str = "https://www.githubstatus.com/api/v2"

    # none < minor < major < critical
    min_impact: str = "minor"
    include_maintenance: bool = False
    ignore_component_updates: bool = True

    host: str = "0.0.0.0"
    port: int = 8000


@lru_cache
def get_settings() -> Settings:
    return Settings()