### app/tests/test_webhooks.py
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.models.schemas import WebhookEventPayload
from app.services.webhook_service import dispatch_webhook


def _make_payload():
    return WebhookEventPayload(
        event_type="session.verified",
        session_id="sess_test123",
        phone="+2348012345678",
        timestamp="2026-07-04T00:00:00+00:00",
        data={},
    )


@pytest.mark.asyncio
async def test_dispatch_succeeds_first_try():
    payload = _make_payload()
    mock_response = AsyncMock()
    mock_response.raise_for_status = lambda: None
    mock_response.status_code = 200

    with patch("app.services.webhook_service.settings.webhook_url", "https://receiver.example.com"):
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock(return_value=mock_response)) as mock_post:
            await dispatch_webhook(payload)
    assert mock_post.call_count == 1


@pytest.mark.asyncio
async def test_dispatch_retries_then_gives_up():
    payload = _make_payload()

    with patch("app.services.webhook_service.settings.webhook_url", "https://receiver.example.com"):
        with patch("app.services.webhook_service.BACKOFF_SECONDS", [0, 0, 0]):
            with patch.object(
                httpx.AsyncClient, "post", new=AsyncMock(side_effect=httpx.ConnectError("boom"))
            ) as mock_post:
                await dispatch_webhook(payload)  # should not raise — logs and returns
    assert mock_post.call_count == 3


@pytest.mark.asyncio
async def test_dispatch_skips_when_no_url_configured():
    payload = _make_payload()
    with patch("app.services.webhook_service.settings.webhook_url", None):
        with patch.object(httpx.AsyncClient, "post", new=AsyncMock()) as mock_post:
            await dispatch_webhook(payload)
    assert mock_post.call_count == 0