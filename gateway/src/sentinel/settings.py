"""Runtime settings from the environment.

Policy lives in `config/*.yaml` (mounted read-only) and is validated with Pydantic at start-up,
so a bad config fails the container instead of a request. Day 3 adds the YAML models.
"""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SENTINEL_")

    config_dir: Path = Path("/config")
    redis_url: str = "redis://redis:6379/0"
    presidio_url: str = "http://presidio-analyzer:3000"
    otlp_endpoint: str = "http://otel-collector:4317"
