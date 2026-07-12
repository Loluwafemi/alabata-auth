### app/tests/fakes.py
"""In-memory double for SessionStore, used by unit tests that exercise the
real control flow in telegram_service (attempt counting, lockout, expiry
branching) without needing a live Redis instance."""


class FakeSessionStore:
    def __init__(self):
        self._sessions: dict[str, dict] = {}
        self._owners: dict[str, set[str]] = {}

    async def save_pending(self, session_id, owner_id, phone_number, telegram_chat_id, otp_hash):
        self._sessions[session_id] = {
            "owner_id": owner_id,
            "phone_number": phone_number,
            "telegram_chat_id": telegram_chat_id,
            "status": "pending",
            "otp_hash": otp_hash,
            "otp_attempts": "0",
            "created_at": "2026-01-01T00:00:00+00:00",
        }
        self._owners.setdefault(owner_id, set()).add(session_id)

    async def get(self, session_id):
        record = self._sessions.get(session_id)
        return dict(record) if record is not None else None

    async def increment_attempts(self, session_id):
        record = self._sessions.get(session_id)
        if record is None:
            return 0
        record["otp_attempts"] = str(int(record.get("otp_attempts", "0")) + 1)
        return int(record["otp_attempts"])

    async def mark_verified(self, session_id, encrypted_session_token):
        record = self._sessions[session_id]
        record["status"] = "verified"
        record["session_token"] = encrypted_session_token
        record.pop("otp_hash", None)
        expires_at = "2026-02-01T00:00:00+00:00"
        record["expires_at"] = expires_at
        return expires_at

    async def delete_pending(self, session_id):
        record = self._sessions.pop(session_id, None)
        if record and record.get("owner_id"):
            self._owners.get(record["owner_id"], set()).discard(session_id)

    async def list_for_owner(self, owner_id):
        ids = self._owners.get(owner_id, set())
        result = []
        for sid in ids:
            record = self._sessions.get(sid)
            if record:
                r = dict(record)
                r["session_id"] = sid
                result.append(r)
        return result

    async def delete(self, session_id, owner_id):
        record = self._sessions.get(session_id)
        if record is None or record.get("owner_id") != owner_id:
            return False
        del self._sessions[session_id]
        self._owners.get(owner_id, set()).discard(session_id)
        return True

    async def delete_all_for_owner(self, owner_id):
        ids = list(self._owners.get(owner_id, set()))
        for sid in ids:
            self._sessions.pop(sid, None)
        self._owners[owner_id] = set()
        return len(ids)