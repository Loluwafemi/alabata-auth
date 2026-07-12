### app/services/otp_service.py
"""Generates, hashes, and verifies one-time passcodes for the bot-delivered
OTP flow. This replaces the previous Telethon-based approach entirely --
Telegram's own login-code delivery is not used anywhere. This service mints
its own numeric code; app/bot.py is responsible for delivering it as a
normal bot message."""
import hashlib
import hmac
import secrets

from app.config import get_settings

settings = get_settings()


def generate_otp(length: int | None = None) -> str:
    """Cryptographically random numeric OTP, e.g. '482913'."""
    length = length or settings.otp_length
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp(session_id: str, code: str) -> str:
    """HMACs the code together with the session_id as a per-session salt, so
    identical codes across different sessions never produce the same hash,
    and the raw code is never persisted anywhere."""
    message = f"{session_id}:{code}".encode()
    return hmac.new(settings.api_secret_key.encode(), message, hashlib.sha256).hexdigest()


def verify_otp(session_id: str, code: str, stored_hash: str) -> bool:
    candidate = hash_otp(session_id, code)
    return hmac.compare_digest(candidate, stored_hash)