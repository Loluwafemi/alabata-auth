### app/api/v1/telegram.py
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from redis.asyncio import Redis

from app.core.dependencies import get_redis, limiter
from app.core.events import emit_event
from app.core.security import require_api_key
from app.models.schemas import (
    CleanupResponse,
    CreateSessionRequest,
    CreateSessionResponse,
    SessionInfo,
    SessionListResponse,
    VerifyOTPRequest,
    VerifyOTPResponse,
)
from app.services import telegram_service
from app.services.telegram_service import TelegramServiceError
from app.storage.session_store import SessionStore
from fastapi import Request

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"], dependencies=[Depends(require_api_key)])

# REST-created sessions are scoped under a fixed owner namespace, distinct
# from per-Telegram-user bot scoping. See README for extending this to
# per-API-key owner ids if multiple REST clients need isolation.
REST_OWNER_ID = "rest-api"


def get_store(redis: Redis = Depends(get_redis)) -> SessionStore:
    return SessionStore(redis)


@router.post("/create-session", response_model=CreateSessionResponse)
@limiter.limit("5/minute")
async def create_session(
    request: Request,
    body: CreateSessionRequest,
    background_tasks: BackgroundTasks,
    store: SessionStore = Depends(get_store),
):
    session_id, masked = await telegram_service.start_login(store, REST_OWNER_ID, body.phone_number)
    emit_event(background_tasks, "session.created", session_id, body.phone_number)
    emit_event(background_tasks, "session.otp.sent", session_id, body.phone_number)
    return CreateSessionResponse(session_id=session_id, phone_masked=masked, status="otp_sent")


@router.post("/verify-otp", response_model=VerifyOTPResponse)
@limiter.limit("10/minute")
async def verify_otp(
    request: Request,
    body: VerifyOTPRequest,
    background_tasks: BackgroundTasks,
    store: SessionStore = Depends(get_store),
):
    try:
        expires_at = await telegram_service.complete_login(store, body.session_id, body.code)
    except TelegramServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    record = await store.get(body.session_id)
    phone = record.get("phone_number", "") if record else ""
    emit_event(background_tasks, "session.verified", body.session_id, phone)
    return VerifyOTPResponse(session_id=body.session_id, status="verified", expires_at=expires_at)


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(store: SessionStore = Depends(get_store)):
    sessions = await telegram_service.list_sessions(store, REST_OWNER_ID)
    return SessionListResponse(sessions=[SessionInfo(**s) for s in sessions])


@router.post("/cleanup", response_model=CleanupResponse)
async def cleanup(store: SessionStore = Depends(get_store)):
    """Target for Vercel Cron (see vercel.json). Also safe to call manually."""
    swept = await store.sweep_expired()
    return CleanupResponse(swept=swept)