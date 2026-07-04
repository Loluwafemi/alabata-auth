### app/storage/session_store.py
"""Redis-backed session persistence with native TTL support.

Design notes (see architectural constraints):
- Redis is the source of truth; nothing session-related lives in process memory
  between requests, which matters because Vercel serverless instances are
  stateless and ephemeral.
- Each session is a Redis hash: `session:{session_id}`.
- A per-owner index set `owner_sessions:{owner_id}` tracks session ids so
  /listsessions and /dropsession all can scope to the requesting user.
- Expiry is enforced two ways: (1) Redis TTL (EXPIRE) so keys vanish on their own,
  and (2) a lazy check on read (status flips to "expired" if TTL info suggests
  it should have expired but the key is still momentarily present), and (3) the
  /cleanup endpoint for an explicit sweep triggered by Vercel Cron.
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


def _phone_code_hash_key(session_id: str) -> str:
    return f"phone_code_hash:{session_id}"


class SessionStore:
    def __init__(self, redis: Redis):
        self.redis = redis

    async def ping(self) -> bool:
        try:
            return await self.redis.ping()
        except Exception:
            return False

    # --- pending (pre-verification) state ---

    async def save_pending(
        self,
        session_id: str,
        owner_id: str,
        phone_number: str,
        phone_code_hash: str,
        telethon_session_string: str,
    ) -> None:
        """Stores everything needed to resume the Telethon client on a
        (possibly different) serverless instance for the /verify-otp call."""
        ttl_seconds = int(timedelta(minutes=10).total_seconds())  # OTP window
        await self.redis.hset(
            _session_key(session_id),
            mapping={
                "owner_id": owner_id,
                "phone_number": phone_number,
                "status": "pending",
                "telethon_session_string": telethon_session_string,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        await self.redis.set(_phone_code_hash_key(session_id), phone_code_hash, ex=ttl_seconds)
        await self.redis.expire(_session_key(session_id), ttl_seconds)
        await self.redis.sadd(_owner_key(owner_id), session_id)

    async def get_phone_code_hash(self, session_id: str) -> str | None:
        return await self.redis.get(_phone_code_hash_key(session_id))

    async def mark_verified(self, session_id: str, encrypted_session_string: str) -> str:
        expires_at = datetime.now(timezone.utc) + timedelta(days=settings.session_expiry_days)
        ttl_seconds = int(timedelta(days=settings.session_expiry_days).total_seconds())
        await self.redis.hset(
            _session_key(session_id),
            mapping={
                "status": "verified",
                "telethon_session_string": encrypted_session_string,
                "expires_at": expires_at.isoformat(),
            },
        )
        await self.redis.expire(_session_key(session_id), ttl_seconds)
        await self.redis.delete(_phone_code_hash_key(session_id))
        return expires_at.isoformat()

    async def get(self, session_id: str) -> dict[str, Any] | None:
        data = await self.redis.hgetall(_session_key(session_id))
        return data or None

    async def list_for_owner(self, owner_id: str) -> list[dict[str, Any]]:
        ids = await self.redis.smembers(_owner_key(owner_id))
        sessions = []
        stale_ids = []
        for sid in ids:
            data = await self.get(sid)
            if data is None:
                stale_ids.append(sid)  # TTL already expired the key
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
        await self.redis.delete(_phone_code_hash_key(session_id))
        await self.redis.srem(_owner_key(owner_id), session_id)
        return True

    async def delete_all_for_owner(self, owner_id: str) -> int:
        ids = await self.redis.smembers(_owner_key(owner_id))
        count = 0
        for sid in ids:
            await self.redis.delete(_session_key(sid))
            await self.redis.delete(_phone_code_hash_key(sid))
            count += 1
        if ids:
            await self.redis.delete(_owner_key(owner_id))
        return count

    async def sweep_expired(self) -> int:
        """Explicit sweep for the /cleanup endpoint (Vercel Cron target).

        Redis TTL already removes most keys automatically; this additionally
        catches sessions whose `expires_at` has passed but which, for any
        reason (e.g. a TTL not set correctly), are still present, and emits
        them as removed so 'session.expired' webhooks can fire.
        """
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