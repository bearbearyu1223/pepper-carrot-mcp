"""Server configuration, loaded from `PCC_*` environment variables / `.env`.

The only required-in-spirit value is `PCC_API_BASE_URL` — the deployed backend
this server proxies. Everything else has a sensible default.
"""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PCC_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # The deployed Pepper & Carrot backend this server is a thin adapter over.
    api_base_url: str = "https://pepper-carrot-ai-flipbook-workshop.fly.dev"

    # Per-request timeouts. `ask` runs a real generation, so it gets a longer one.
    http_timeout: float = 15.0
    ask_timeout: float = 120.0

    # Default reading context for `ask` when the caller omits it. None → the
    # latest ingested episode at its last page (maximally-permissive context;
    # wiki answers are position-independent anyway). See tools.ask.
    default_episode: str | None = None

    # Upper bound on the `search` tool's `k` (clamped, not rejected).
    k_max: int = 20

    # Bind address when served over Streamable HTTP.
    host: str = "0.0.0.0"
    port: int = 8080


_config: Config | None = None


def get_config() -> Config:
    """Singleton accessor — use everywhere instead of constructing `Config()`."""
    global _config
    if _config is None:
        _config = Config()
    return _config
