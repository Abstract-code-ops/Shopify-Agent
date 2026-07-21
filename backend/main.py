"""
main.py — FastAPI application entry point.

Configures CORS from environment variables,
includes chat, health, and webhook routers.
"""

import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routers import health, chat
from backend.ingestion.webhook_handler import router as webhook_router


def create_app() -> FastAPI:
    app = FastAPI(
        title="Shopify-Agent",
        description="Semantic product search + chat for Shopify stores",
        version="0.2.0",
    )

    # ── CORS ────────────────────────────────────────────────────────────
    # Read allowed origins from env var, comma-separated.
    # Defaults to localhost:3000 (Next.js dev server).
    cors_origins_str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    )
    cors_origins = [
        o.strip() for o in cors_origins_str.split(",") if o.strip()
    ]

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Routers ─────────────────────────────────────────────────────────
    app.include_router(health.router, prefix="/health", tags=["health"])
    app.include_router(chat.router, prefix="/chat", tags=["chat"])
    app.include_router(webhook_router, prefix="", tags=["webhooks"])

    return app


app = create_app()
