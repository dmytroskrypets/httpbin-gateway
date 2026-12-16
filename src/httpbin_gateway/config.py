"""Runtime configuration, read from ``GATEWAY_*`` environment variables."""

from typing import Literal

import httpx
from pydantic import Field, HttpUrl, PositiveFloat
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GATEWAY_", frozen=True)

    upstream_url: HttpUrl = HttpUrl("http://localhost:8080")

    connect_timeout: PositiveFloat = 3.0
    read_timeout: PositiveFloat = 10.0
    write_timeout: PositiveFloat = 10.0
    pool_timeout: PositiveFloat = 3.0

    max_connections: int = Field(default=100, ge=1)
    max_keepalive_connections: int = Field(default=20, ge=0)

    # Bodies are parsed in memory before being forwarded, so they must be bounded.
    max_request_body_bytes: int = Field(default=1024 * 1024, ge=0)

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @property
    def timeout(self) -> httpx.Timeout:
        return httpx.Timeout(
            connect=self.connect_timeout,
            read=self.read_timeout,
            write=self.write_timeout,
            pool=self.pool_timeout,
        )

    @property
    def limits(self) -> httpx.Limits:
        return httpx.Limits(
            max_connections=self.max_connections,
            max_keepalive_connections=self.max_keepalive_connections,
        )
