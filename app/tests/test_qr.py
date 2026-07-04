### app/tests/test_qr.py
from httpx import AsyncClient, ASGITransport
from unittest.mock import patch
import pytest

from app.main import app

API_KEY_HEADERS = {"X-API-Key": "test-secret-key"}


@pytest.fixture(autouse=True)
def _patch_settings():
    with patch("app.core.security.settings.api_secret_key", "test-secret-key"):
        yield


@pytest.mark.asyncio
async def test_generate_qr_returns_png():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/qr/generate",
            json={"url": "https://example.com", "size": 5},
            headers=API_KEY_HEADERS,
        )
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content[:8] == b"\x89PNG\r\n\x1a\n"  # PNG magic bytes


@pytest.mark.asyncio
async def test_generate_qr_requires_api_key():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/qr/generate", json={"url": "https://example.com"})
    assert response.status_code == 401