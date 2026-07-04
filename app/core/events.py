### app/core/events.py
from fastapi import BackgroundTasks

from app.models.schemas import WebhookEventPayload
from app.services.webhook_service import dispatch_webhook
from app.utils.helpers import iso_now


def emit_event(
    background_tasks: BackgroundTasks,
    event_type: str,
    session_id: str,
    phone: str,
    data: dict | None = None,
) -> None:
    payload = WebhookEventPayload(
        event_type=event_type,
        session_id=session_id,
        phone=phone,
        timestamp=iso_now(),
        data=data or {},
    )
    background_tasks.add_task(dispatch_webhook, payload)