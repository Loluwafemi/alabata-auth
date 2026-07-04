### app/services/telegram_service.py
"""Shared logic used by BOTH the REST endpoints and the bot commands, so
there is exactly one implementation of "create session" / "verify otp" /
"list sessions" / "drop session(s)". Both callers just supply an owner_id:
- REST callers: the API key holder is treated as a single owner scope (see
  README for how to extend this to per-API-key owners).
- Bot callers: the Telegram user id of the requester.
"""
from telethon import TelegramClient
from telethon.sessions import StringSession

from app.config import get_settings
from app.core.security import decrypt_session_string, encrypt_session_string
from app.storage.session_store import SessionStore
from app.utils.helpers import generate_id, mask_phone

settings = get_settings()


class TelegramServiceError(Exception):
    pass


async def start_login(store: SessionStore, owner_id: str, phone_number: str) -> tuple[str, str]:
    """Sends the OTP. Returns (session_id, masked_phone).

    The Telethon client is created, used once to send the code, then
    discarded — its StringSession (pre-auth) and the phone_code_hash are
    persisted so /verify-otp can rebuild an equivalent client even on a
    different serverless instance.
    """
    session_id = generate_id("sess")
    client = TelegramClient(StringSession(), settings.api_id, settings.api_hash)
    await client.connect()
    try:
        sent = await client.send_code_request(phone_number)
    finally:
        pre_auth_session_string = client.session.save()
        await client.disconnect()

    await store.save_pending(
        session_id=session_id,
        owner_id=owner_id,
        phone_number=phone_number,
        phone_code_hash=sent.phone_code_hash,
        telethon_session_string=pre_auth_session_string,
    )
    return session_id, mask_phone(phone_number)


async def complete_login(store: SessionStore, session_id: str, code: str) -> str:
    """Verifies the OTP and stores the fully-authed session string, encrypted.
    Returns the ISO8601 expiry timestamp."""
    record = await store.get(session_id)
    if record is None:
        raise TelegramServiceError("Session not found or already expired")
    if record.get("status") != "pending":
        raise TelegramServiceError("Session is not awaiting verification")

    phone_code_hash = await store.get_phone_code_hash(session_id)
    if not phone_code_hash:
        raise TelegramServiceError("OTP window has expired, please request a new code")

    client = TelegramClient(
        StringSession(record["telethon_session_string"]), settings.api_id, settings.api_hash
    )
    await client.connect()
    try:
        await client.sign_in(
            phone=record["phone_number"], code=code, phone_code_hash=phone_code_hash
        )
        authed_session_string = client.session.save()
    finally:
        await client.disconnect()

    encrypted = encrypt_session_string(authed_session_string)
    expires_at = await store.mark_verified(session_id, encrypted)
    return expires_at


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