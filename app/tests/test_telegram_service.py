### app/tests/test_telegram_service.py
from unittest.mock import patch

import pytest

from app.services import telegram_service
from app.services.telegram_service import TelegramServiceError
from app.tests.fakes import FakeSessionStore


def _wrong_code(code: str) -> str:
    """Guarantees a code that never accidentally equals the real one."""
    return "0" * len(code) if code != "0" * len(code) else "1" * len(code)


@pytest.mark.asyncio
async def test_start_login_creates_pending_session_and_returns_code():
    store = FakeSessionStore()
    session_id, masked, code = await telegram_service.start_login(
        store, owner_id="111", phone_number="+2348012345678", telegram_chat_id="111"
    )
    assert session_id.startswith("sess_")
    assert masked == "+234***5678"
    assert code.isdigit()

    record = await store.get(session_id)
    assert record["status"] == "pending"
    assert record["otp_hash"] != code  # plaintext code is never stored


@pytest.mark.asyncio
async def test_complete_login_succeeds_with_correct_code():
    store = FakeSessionStore()
    session_id, _masked, code = await telegram_service.start_login(
        store, owner_id="111", phone_number="+2348012345678", telegram_chat_id="111"
    )
    expires_at, session_token = await telegram_service.complete_login(store, session_id, code)

    assert expires_at
    assert session_token
    record = await store.get(session_id)
    assert record["status"] == "verified"
    assert "otp_hash" not in record


@pytest.mark.asyncio
async def test_complete_login_rejects_wrong_code():
    store = FakeSessionStore()
    session_id, _masked, code = await telegram_service.start_login(
        store, owner_id="111", phone_number="+2348012345678", telegram_chat_id="111"
    )
    with pytest.raises(TelegramServiceError, match="Incorrect code"):
        await telegram_service.complete_login(store, session_id, _wrong_code(code))

    record = await store.get(session_id)
    assert record["status"] == "pending"  # still awaiting a correct attempt


@pytest.mark.asyncio
async def test_complete_login_missing_session_raises():
    store = FakeSessionStore()
    with pytest.raises(TelegramServiceError, match="Session not found"):
        await telegram_service.complete_login(store, "sess_does_not_exist", "123456")


@pytest.mark.asyncio
async def test_complete_login_already_verified_raises():
    store = FakeSessionStore()
    session_id, _masked, code = await telegram_service.start_login(
        store, owner_id="111", phone_number="+2348012345678", telegram_chat_id="111"
    )
    await telegram_service.complete_login(store, session_id, code)

    with pytest.raises(TelegramServiceError, match="not awaiting verification"):
        await telegram_service.complete_login(store, session_id, code)


@pytest.mark.asyncio
async def test_too_many_wrong_attempts_locks_out_and_deletes_session():
    with patch("app.services.telegram_service.settings.otp_max_attempts", 3):
        store = FakeSessionStore()
        session_id, _masked, code = await telegram_service.start_login(
            store, owner_id="111", phone_number="+2348012345678", telegram_chat_id="111"
        )
        wrong = _wrong_code(code)

        for _ in range(2):
            with pytest.raises(TelegramServiceError, match="Incorrect code"):
                await telegram_service.complete_login(store, session_id, wrong)

        with pytest.raises(TelegramServiceError, match="Too many incorrect attempts"):
            await telegram_service.complete_login(store, session_id, wrong)

        assert await store.get(session_id) is None  # session fully removed


@pytest.mark.asyncio
async def test_list_and_drop_sessions():
    store = FakeSessionStore()
    session_id, _masked, _code = await telegram_service.start_login(
        store, owner_id="222", phone_number="+2348012345678", telegram_chat_id="222"
    )

    sessions = await telegram_service.list_sessions(store, "222")
    assert len(sessions) == 1
    assert sessions[0]["session_id"] == session_id

    count = await telegram_service.drop_session(store, "222", session_id)
    assert count == 1
    assert await telegram_service.list_sessions(store, "222") == []


@pytest.mark.asyncio
async def test_sessions_are_scoped_per_owner():
    store = FakeSessionStore()
    await telegram_service.start_login(
        store, owner_id="333", phone_number="+2348012345678", telegram_chat_id="333"
    )
    await telegram_service.start_login(
        store, owner_id="444", phone_number="+2348099999999", telegram_chat_id="444"
    )

    assert len(await telegram_service.list_sessions(store, "333")) == 1
    assert len(await telegram_service.list_sessions(store, "444")) == 1