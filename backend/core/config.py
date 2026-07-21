"""
core/config.py — Application settings from environment variables.

Uses pydantic-settings for validation and autocomplete.
"""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── App ────────────────────────────────────────────────────────────────
    app_name: str = "Shopify-Agent"
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = True

    # ── Shopify ────────────────────────────────────────────────────────────
    shopify_store_domain: str = "test-store-sicheen.myshopify.com"
    shopify_access_token: str = ""
    shopify_api_key: str = ""
    shopify_api_secret: str = ""
    shopify_api_version: str = "2024-10"
    shopify_storefront_token: str = ""

    # ── Gemini ─────────────────────────────────────────────────────────────
    gemini_api_key: str = ""

    # ── Qdrant ─────────────────────────────────────────────────────────────
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection: str = "shopify_products"

    # ── CORS ───────────────────────────────────────────────────────────────
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ── Embedding ──────────────────────────────────────────────────────────
    embedding_model: str = "gemini-embedding-001"
    embedding_dim: int = 3072

    # ── Bridge cache ───────────────────────────────────────────────────────
    bridge_cache_ttl: int = 15
    bridge_cache_max: int = 500

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "allow"  # don't fail on extra env vars


settings = Settings()
