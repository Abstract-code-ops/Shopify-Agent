from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routers import health, chat

def create_app() -> FastAPI:
    app = FastAPI(title="Shopify-Agent - FastAPI SSE Skeleton")
    # CORS for local dev; tighten for production
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # include routers
    app.include_router(health.router, prefix="/health", tags=["health"])
    app.include_router(chat.router, prefix="/chat", tags=["chat"])
    return app

app = create_app()