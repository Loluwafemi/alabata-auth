### app/api/v1/telegram.py
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from redis.asyncio import Redis

from app.bot import deliver_otp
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
from app.utils.helpers import mask_phone

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram"], dependencies=[Depends(require_api_key)])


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
    telegram_chat_id = await store.get_chat_id_for_phone(body.phone_number)
    if not telegram_chat_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "This phone number hasn't been linked to a Telegram account yet. "
                "Message the bot with /link <phone_number> first, then try again."
            ),
        )

    session_id, masked, code = await telegram_service.start_login(
        store, owner_id=telegram_chat_id, phone_number=body.phone_number, telegram_chat_id=telegram_chat_id
    )

    try:
        await deliver_otp(int(telegram_chat_id), code)
    except Exception as exc:  # noqa: BLE001
        await store.delete_pending(session_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Could not deliver code via Telegram: {exc}",
        ) from exc

    emit_event(background_tasks, "session.created", session_id, body.phone_number)
    emit_event(background_tasks, "session.otp.sent", session_id, body.phone_number)
    return CreateSessionResponse(session_id=session_id, phone_masked=masked, status="otp_sent")


@router.post("/verify-otp", response_model=VerifyOTPResponse)
@limiter.limit("10/minute")
async def verify_otp_endpoint(
    request: Request,
    body: VerifyOTPRequest,
    background_tasks: BackgroundTasks,
    store: SessionStore = Depends(get_store),
):
    try:
        expires_at, session_token = await telegram_service.complete_login(store, body.session_id, body.code)
    except TelegramServiceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    record = await store.get(body.session_id)
    phone = record.get("phone_number", "") if record else ""
    telegram_chat_id = record.get("telegram_chat_id", "") if record else ""
    emit_event(background_tasks, "session.verified", body.session_id, phone)

    return VerifyOTPResponse(
        session_id=body.session_id,
        status="verified",
        phone_masked=mask_phone(phone),
        telegram_chat_id=telegram_chat_id,
        expires_at=expires_at,
        session_token=session_token,
    )


@router.get("/sessions", response_model=SessionListResponse)
async def list_sessions(telegram_chat_id: int, store: SessionStore = Depends(get_store)):
    sessions = await telegram_service.list_sessions(store, str(telegram_chat_id))
    return SessionListResponse(sessions=[SessionInfo(**s) for s in sessions])


@router.post("/cleanup", response_model=CleanupResponse)
async def cleanup(store: SessionStore = Depends(get_store)):
    swept = await store.sweep_expired()
    return CleanupResponse(swept=swept)