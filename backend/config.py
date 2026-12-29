"""All settings, read from the environment or .env. Nothing else reads env vars."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore")

    app_env: str = "development"

    # Required: the app stops at startup and names whichever is missing.
    gemini_api_key: str
    shopify_store_url: str
    shopify_client_id: str
    shopify_client_secret: str  # also signs webhooks

    chat_model: str = "gemini-3.1-flash-lite"
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 3072

    shopify_api_version: str = "2026-07"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None

    rate_limit_chat: str = "20/minute"
    photo_max_bytes: int = 5_000_000  # the chat page sends about 100 kB
    session_max: int = 1000
    session_ttl: int = 3600
    session_max_messages: int = 20
    live_cache_ttl: int = 15

    logfire_token: str | None = None


settings = Settings()
