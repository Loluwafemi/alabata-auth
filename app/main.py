### app/main.py
import logging

import structlog
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.api.v1 import bot_webhook, qr, telegram
from app.config import get_settings
from app.core.dependencies import get_redis, limiter
from app.models.schemas import ErrorResponse, HealthResponse
from app.storage.session_store import SessionStore

settings = get_settings()

logging.basicConfig(level=settings.log_level)
structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.JSONRenderer(),
    ]
)
logger = structlog.get_logger()

app = FastAPI(title="Telegram Session Manager API", version="1.0.0")

# Allows the alabata-realtors form pages to call this API directly from the
# browser if needed. Server-to-server calls (Next.js API routes calling
# this service) work regardless of CORS -- this only matters for
# client-side fetches made straight from a browser tab.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key", "X-Telegram-Bot-Api-Secret-Token"],
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.include_router(telegram.router)
app.include_router(bot_webhook.router)
app.include_router(qr.router)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.error("unhandled_exception", path=str(request.url), error=str(exc))
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=ErrorResponse(error="internal_error", detail="An unexpected error occurred").model_dump(),
    )


@app.get("/health", response_model=HealthResponse)
async def health():
    store = SessionStore(get_redis())
    reachable = await store.ping()
    return HealthResponse(
        status="ok" if reachable else "degraded",
        storage="ok" if reachable else "unreachable",
    )