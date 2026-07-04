### app/services/webhook_service.py
import asyncio
import json
import logging

import httpx

from app.config import get_settings
from app.core.security import sign_payload
from app.models.schemas import WebhookEventPayload

logger = logging.getLogger("webhook_service")
settings = get_settings()

MAX_ATTEMPTS = 3
BACKOFF_SECONDS = [1, 2, 4]  # bounded/short — must complete before the
                              # serverless function freezes (see README)


async def dispatch_webhook(payload: WebhookEventPayload) -> None:
    """Fired as a FastAPI BackgroundTask. Retries a short, bounded number of
    times with exponential backoff — kept short deliberately since Vercel
    freezes the function once the response is sent and background tasks
    finish (or the freeze cuts them off)."""
    if not settings.webhook_url:
        logger.info("No WEBHOOK_URL configured, skipping dispatch for %s", payload.event_type)
        return

    body = payload.model_dump_json().encode()
    headers = {"Content-Type": "application/json"}
    if settings.webhook_secret:
        headers["X-Webhook-Signature"] = sign_payload(body, settings.webhook_secret)

    last_error: Exception | None = None
    async with httpx.AsyncClient(timeout=5.0) as client:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = await client.post(settings.webhook_url, content=body, headers=headers)
                response.raise_for_status()
                logger.info(
                    "Webhook %s delivered on attempt %s (status %s)",
                    payload.event_type,
                    attempt,
                    response.status_code,
                )
                return
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.warning(
                    "Webhook %s attempt %s/%s failed: %s",
                    payload.event_type,
                    attempt,
                    MAX_ATTEMPTS,
                    exc,
                )
                if attempt < MAX_ATTEMPTS:
                    await asyncio.sleep(BACKOFF_SECONDS[attempt - 1])

    logger.error(
        "Webhook %s permanently failed after %s attempts for session %s: %s",
        payload.event_type,
        MAX_ATTEMPTS,
        payload.session_id,
        last_error,
    )