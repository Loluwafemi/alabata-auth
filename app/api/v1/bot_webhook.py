### app/api/v1/bot_webhook.py
from aiogram.types import Update
from fastapi import APIRouter, Depends, Request

from app.bot import bot, dispatcher
from app.core.dependencies import limiter
from app.core.security import require_telegram_secret

router = APIRouter(prefix="/api/v1/telegram", tags=["telegram-bot"])


@router.post("/bot-webhook", dependencies=[Depends(require_telegram_secret)])
@limiter.limit("30/minute")
async def bot_webhook(request: Request):
    """Receives Telegram Bot API updates. Runs in webhook mode only — no
    polling process. Each invocation is a self-contained serverless call:
    the Bot/Dispatcher objects are recreated from stateless config, updates
    are fed straight into aiogram's dispatcher, which delegates to command
    handlers in app/bot.py that share telegram_service with the REST API."""
    payload = await request.json()
    update = Update.model_validate(payload)
    await dispatcher.feed_webhook_update(bot, update)
    return {"ok": True}