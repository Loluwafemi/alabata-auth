### app/storage/session_store.py
"""Redis-backed session persistence with native TTL support.

Session lifecycle now (no Telethon):
1. save_pending: creates a session hash holding the OTP hash, TTL'd to the
   OTP window (otp_ttl_minutes).
2. increment_attempts / delete_pending: support wrong-code lockout.
3. mark_verified: flips status, stores the encrypted session_token, drops
   the otp_hash, extends TTL to session_expiry_days.
"""
from datetime import datetime, timedelta, timezone
from typing import Any

from redis.asyncio import Redis

from app.config import get_settings

settings = get_settings()


def _session_key(session_id: str) -> str:
    return f"session:{session_id}"


def _owner_key(owner_id: str) -> str:
    return f"owner_sessions:{owner_id}"


class SessionStore:
    def __init__(self, redis: Redis):
        self.redis = redis

    async def ping(self) -> bool:
        try:
            return await self.redis.ping()
        except Exception:
            return False

    async def save_pending(
        self,
        session_id: str,
        owner_id: str,
        phone_number: str,
        telegram_chat_id: str,
        otp_hash: str,
    ) -> None:
        ttl_seconds = int(timedelta(minutes=settings.otp_ttl_minutes).total_seconds())
        await self.redis.hset(
            _session_key(session_id),
            mapping={
                "owner_id": owner_id,
                "phone_number": phone_number,
                "telegram_chat_id": telegram_chat_id,
                "status": "pending",
                "otp_hash": otp_hash,
                "otp_attempts": 0,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        await self.redis.expire(_session_key(session_id), ttl_seconds)
        await self.redis.sadd(_owner_key(owner_id), session_id)

    async def get(self, session_id: str) -> dict[str, Any] | None:
        data = await self.redis.hgetall(_session_key(session_id))
        return data or None

    async def increment_attempts(self, session_id: str) -> int:
        return await self.redis.hincrby(_session_key(session_id), "otp_attempts", 1)

    async def mark_verified(self, session_id: str, encrypted_session_token: str) -> str:
        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_expiry_days)
        ttl_seconds = int(timedelta(days=settings.session_expiry_days).total_seconds())
        await self.redis.hset(
            _session_key(session_id),
            mapping={
                "status": "verified",
                "session_token": encrypted_session_token,
                "expires_at": expires_at.isoformat(),
            },
        )
        await self.redis.hdel(_session_key(session_id), "otp_hash")
        await self.redis.expire(_session_key(session_id), ttl_seconds)
        return expires_at.isoformat()

    async def delete_pending(self, session_id: str) -> None:
        """Removes a session outright -- used both for OTP-delivery rollback
        and for wrong-code lockout."""
        record = await self.get(session_id)
        await self.redis.delete(_session_key(session_id))
        if record and record.get("owner_id"):
            await self.redis.srem(_owner_key(record["owner_id"]), session_id)

    async def list_for_owner(self, owner_id: str) -> list[dict[str, Any]]:
        ids = await self.redis.smembers(_owner_key(owner_id))
        sessions = []
        stale_ids = []
        for sid in ids:
            data = await self.get(sid)
            if data is None:
                stale_ids.append(sid)
                continue
            data["session_id"] = sid
            sessions.append(data)
        if stale_ids:
            await self.redis.srem(_owner_key(owner_id), *stale_ids)
        return sessions

    async def delete(self, session_id: str, owner_id: str) -> bool:
        data = await self.get(session_id)
        if data is None or data.get("owner_id") != owner_id:
            return False
        await self.redis.delete(_session_key(session_id))
        await self.redis.srem(_owner_key(owner_id), session_id)
        return True

    async def delete_all_for_owner(self, owner_id: str) -> int:
        ids = await self.redis.smembers(_owner_key(owner_id))
        count = 0
        for sid in ids:
            await self.redis.delete(_session_key(sid))
            count += 1
        if ids:
            await self.redis.delete(_owner_key(owner_id))
        return count

    async def sweep_expired(self) -> int:
        swept = 0
        cursor = 0
        now = datetime.now(timezone.utc)
        while True:
            cursor, keys = await self.redis.scan(cursor=cursor, match="session:*", count=100)
            for key in keys:
                data = await self.redis.hgetall(key)
                if not data:
                    continue
                expires_at = data.get("expires_at")
                if expires_at and datetime.fromisoformat(expires_at) < now:
                    session_id = key.split("session:", 1)[1]
                    owner_id = data.get("owner_id", "")
                    await self.redis.delete(key)
                    await self.redis.srem(_owner_key(owner_id), session_id)
                    swept += 1
            if cursor == 0:
                break
        return swept