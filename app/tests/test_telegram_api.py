### app/tests/test_telegram_api.py
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient, ASGITransport

from app.main import app

API_KEY_HEADERS = {"X-API-Key": "test-secret-key"}


@pytest.fixture(autouse=True)
def _patch_settings():
    with patch("app.core.security.settings.api_secret_key", "test-secret-key"):
        yield


@pytest.mark.asyncio
async def test_create_session_requires_api_key():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/telegram/create-session", json={"phone_number": "+2348012345678"}
        )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_create_session_success():
    with patch(
        "app.api.v1.telegram.telegram_service.start_login",
        new=AsyncMock(return_value=("sess_abc123", "+234***5678")),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/create-session",
                json={"phone_number": "+2348012345678"},
                headers=API_KEY_HEADERS,
            )
    assert response.status_code == 200
    body = response.json()
    assert body["session_id"] == "sess_abc123"
    assert body["phone_masked"] == "+234***5678"
    assert body["status"] == "otp_sent"


@pytest.mark.asyncio
async def test_verify_otp_invalid_session():
    from app.services.telegram_service import TelegramServiceError

    with patch(
        "app.api.v1.telegram.telegram_service.complete_login",
        new=AsyncMock(side_effect=TelegramServiceError("Session not found or already expired")),
    ):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.post(
                "/api/v1/telegram/verify-otp",
                json={"session_id": "sess_missing", "code": "12345"},
                headers=API_KEY_HEADERS,
            )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_health_endpoint():
    with patch("app.storage.session_store.SessionStore.ping", new=AsyncMock(return_value=True)):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"