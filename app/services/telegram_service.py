### app/services/telegram_service.py
"""Shared logic for creating and verifying bot-delivered OTP sessions, used
by BOTH the REST endpoints and the bot commands -- exactly one
implementation, same webhook events regardless of path.
"""
import secrets

from app.config import get_settings
from app.core.security import encrypt_secret
from app.services.otp_service import generate_otp, hash_otp, verify_otp
from app.storage.session_store import SessionStore
from app.utils.helpers import generate_id, mask_phone

settings = get_settings()


class TelegramServiceError(Exception):
    """Raised for any user-facing OTP flow failure."""


async def start_login(
    store: SessionStore,
    owner_id: str,
    phone_number: str,
    telegram_chat_id: str,
) -> tuple[str, str, str]:
    """Creates a pending session and generates the OTP.

    Returns (session_id, masked_phone, otp_code). Also (re)writes the
    phone_number -> telegram_chat_id link every time -- this keeps the
    lookup fresh regardless of whether the session was initiated by the bot
    (which already knows its own chat_id) or by REST (which resolved
    telegram_chat_id via this same lookup moments earlier).
    """
    session_id = generate_id("sess")
    code = generate_otp()
    otp_hash = hash_otp(session_id, code)

    await store.save_pending(
        session_id=session_id,
        owner_id=owner_id,
        phone_number=phone_number,
        telegram_chat_id=telegram_chat_id,
        otp_hash=otp_hash,
    )
    await store.link_phone(phone_number, telegram_chat_id)

    return session_id, mask_phone(phone_number), code


async def complete_login(store: SessionStore, session_id: str, code: str) -> tuple[str, str]:
    """Verifies the OTP. Returns (expires_at, session_token)."""
    record = await store.get(session_id)
    if record is None:
        raise TelegramServiceError("Session not found or already expired")
    if record.get("status") != "pending":
        raise TelegramServiceError("Session is not awaiting verification")

    stored_hash = record.get("otp_hash")
    if not stored_hash:
        raise TelegramServiceError("OTP window has expired, please request a new code")

    if not verify_otp(session_id, code, stored_hash):
        attempts = await store.increment_attempts(session_id)
        if attempts >= settings.otp_max_attempts:
            await store.delete_pending(session_id)
            raise TelegramServiceError(
                "Too many incorrect attempts. Please request a new code."
            )
        raise TelegramServiceError("Incorrect code")

    session_token = secrets.token_urlsafe(32)
    encrypted_token = encrypt_secret(session_token)
    expires_at = await store.mark_verified(session_id, encrypted_token)
    return expires_at, session_token


async def list_sessions(store: SessionStore, owner_id: str) -> list[dict]:
    records = await store.list_for_owner(owner_id)
    return [
        {
            "session_id": r["session_id"],
            "phone_masked": mask_phone(r.get("phone_number", "")),
            "status": r.get("status", "unknown"),
            "created_at": r.get("created_at", ""),
            "expires_at": r.get("expires_at", ""),
        }
        for r in records
    ]


async def drop_session(store: SessionStore, owner_id: str, session_id_or_all: str) -> int:
    if session_id_or_all == "all":
        return await store.delete_all_for_owner(owner_id)
    deleted = await store.delete(session_id_or_all, owner_id)
    return 1 if deleted else 0