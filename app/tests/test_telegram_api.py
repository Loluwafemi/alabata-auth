### app/tests/test_telegram_api.py
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app

API_KEY_HEADERS = {"X-API-Key": "test-secret-key"}
VALID_BODY = {"phone_number": "+2348012345678", "telegram_chat_id": 999888777}


@pytest.fixture(autouse=True)
def _patch_settings():
    with patch("app.core.security.settings.api_secret_key", "test-secret-key"):
        yield


@pytest.mark.asyncio
async def test_create_session_requires_api_key():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/telegram/create-session", json=VALID_BODY)
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_session_success():
    with patch(
        "app.api.v1.telegram.telegram_service.start_login",
        new=AsyncMock(return_value=("sess_abc123", "+234***5678", "482913")),
    ), patch(
        "app.api.v1.telegram.deliver_otp",
        new=AsyncMock(),
    ) as mock_deliver:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/create-session", json=VALID_BODY, headers=API_KEY_HEADERS
            )

    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == "sess_abc123"
    assert body["phone_masked"] == "+234***5678"
    assert body["status"] == "otp_sent"
    mock_deliver.assert_awaited_once_with(999888777, "482913")


@pytest.mark.asyncio
async def test_create_session_rolls_back_on_delivery_failure():
    with patch(
        "app.api.v1.telegram.telegram_service.start_login",
        new=AsyncMock(return_value=("sess_abc123", "+234***5678", "482913")),
    ), patch(
        "app.api.v1.telegram.deliver_otp",
        new=AsyncMock(side_effect=Exception("Forbidden: bot can't initiate conversation")),
    ), patch(
        "app.storage.session_store.SessionStore.delete_pending", new=AsyncMock()
    ) as mock_delete:
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/create-session", json=VALID_BODY, headers=API_KEY_HEADERS
            )

    assert response.status_code == 502
    mock_delete.assert_awaited_once_with("sess_abc123")


@pytest.mark.asyncio
async def test_verify_otp_success_returns_phone_masked_in_one_response():
    """The whole point of the current shape: no follow-up GET /sessions
    call should be needed to learn the phone number -- it comes back
    directly on verify."""
    with patch(
        "app.api.v1.telegram.telegram_service.complete_login",
        new=AsyncMock(return_value=("2026-08-01T00:00:00+00:00", "opaque-token-xyz")),
    ), patch(
        "app.storage.session_store.SessionStore.get",
        new=AsyncMock(return_value={"phone_number": "+2348012345678"}),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/verify-otp",
                json={"session_id": "sess_abc123", "code": "482913"},
                headers=API_KEY_HEADERS,
            )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "verified"
    assert body["session_token"] == "opaque-token-xyz"
    assert body["phone_masked"] == "+234***5678"
    assert body["expires_at"] == "2026-08-01T00:00:00+00:00"


@pytest.mark.asyncio
async def test_verify_otp_handles_missing_record_gracefully():
    """If the record vanished between complete_login and the re-fetch (e.g.
    a race with expiry sweep), phone_masked should degrade to a masked
    empty string rather than raising."""
    with patch(
        "app.api.v1.telegram.telegram_service.complete_login",
        new=AsyncMock(return_value=("2026-08-01T00:00:00+00:00", "opaque-token-xyz")),
    ), patch(
        "app.storage.session_store.SessionStore.get",
        new=AsyncMock(return_value=None),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/verify-otp",
                json={"session_id": "sess_abc123", "code": "482913"},
                headers=API_KEY_HEADERS,
            )

    assert response.status_code == 200
    assert response.json()["phone_masked"] == "***"


@pytest.mark.asyncio
async def test_verify_otp_invalid_session():
    from app.services.telegram_service import TelegramServiceError

    with patch(
        "app.api.v1.telegram.telegram_service.complete_login",
        new=AsyncMock(side_effect=TelegramServiceError("Incorrect code")),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/verify-otp",
                json={"session_id": "sess_missing", "code": "00000"},
                headers=API_KEY_HEADERS,
            )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_cors_allows_configured_origin_preflight():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.options(
            "/api/v1/telegram/verify-otp",
            headers={
                "Origin": "https://alabata-realtors.vercel.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Content-Type,X-API-Key",
            },
        )
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == "https://alabata-realtors.vercel.app"


@pytest.mark.asyncio
async def test_health_endpoint():
    with patch("app.storage.session_store.SessionStore.ping", new=AsyncMock(return_value=True)):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"